"""Independent read-only decoder for S_REFERENCE_SPARSE_EVIDENCE_V1.

This module deliberately does not import the writer.  It parses the binary
layout directly with struct, json and numpy, reconstructs the support-cell
coordinates from the delta-varint stream, verifies the payload SHA-256 and all
identity/status invariants, and provides exact set-containment lookup.  It never
computes S, never interpolates, and never substitutes zero for missing samples.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import numpy as np

MAGIC = b"SPSV1\x00\x00\x00"
SCHEMA_VERSION = 1
HEADER = struct.Struct("<8sHHIIBBBBIIII32s")
HEADER_LENGTH = HEADER.size  # 72

COORD_DELTA_ULEB128 = 1
INTENSITY_UINT32_LE = 1
VALIDITY_BITMAP_STATUS = 1

STATUS_INVALID_SAMPLE = 0
STATUS_MISSING_SAMPLE = 1

CELL_VALID_ZERO = "VALID_ZERO_INTENSITY"
CELL_VALID_NONZERO = "VALID_NONZERO_INTENSITY"
CELL_INVALID = "INVALID_SAMPLE"
CELL_MISSING = "MISSING_SAMPLE"

REQUIRED_IDENTITY_FIELDS = (
    "evidence_id", "asset_id", "asset_geometry_sha256", "acquisition_id",
    "source_product_id", "measurement_component_id", "annotation_sha256",
    "annotation_geometry_sha256", "channel_id", "polarization", "subswath",
    "burst_identity", "native_window_origin", "native_window_dimensions",
    "measurement_support_id", "support_cells_sha256",
    "support_artifact_sha256", "support_artifact_location",
    "support_retention_guarantee", "qualified_mask_identity",
    "evidence_contract_version", "coverage_contract",
)


class LookupError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _uleb(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise LookupError("EVIDENCE_ENCODING_INVALID", "truncated varint")
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, offset
        shift += 7
        if shift > 63:
            raise LookupError("EVIDENCE_ENCODING_INVALID", "varint too long")


def _bit(bitmap: bytes, index: int) -> int:
    return (bitmap[index >> 3] >> (index & 7)) & 1


def _unpack2(stream: bytes, index: int) -> int:
    return (stream[index >> 2] >> ((index & 3) * 2)) & 0x3


def decode_bytes(data: bytes, expected_sha256: str | None = None) -> dict:
    if len(data) < HEADER_LENGTH:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "short header")
    (magic, version, header_length, metadata_length, count,
     coord_codec, intensity_codec, validity_codec, flags,
     origin_line, origin_bin, height, width, payload_sha) = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad magic")
    if version != SCHEMA_VERSION or header_length != HEADER_LENGTH:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad version/header")
    if (coord_codec != COORD_DELTA_ULEB128
            or intensity_codec != INTENSITY_UINT32_LE
            or validity_codec != VALIDITY_BITMAP_STATUS):
        raise LookupError("EVIDENCE_ENCODING_INVALID", "unsupported codec")
    if flags != 0:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "unexpected flags")
    if width <= 0 or height <= 0 or count < 0:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad dimensions")
    payload = data[HEADER_LENGTH:]
    if _sha(payload) != payload_sha.hex():
        raise LookupError("EVIDENCE_HASH_MISMATCH", "payload sha mismatch")
    artifact_sha = _sha(data)
    if expected_sha256 and artifact_sha != expected_sha256:
        raise LookupError("EVIDENCE_HASH_MISMATCH", "artifact sha mismatch")
    metadata_end = metadata_length
    if metadata_end > len(payload):
        raise LookupError("EVIDENCE_ENCODING_INVALID", "metadata length")
    metadata = json.loads(payload[:metadata_end].decode("utf-8"))
    missing = [f for f in REQUIRED_IDENTITY_FIELDS
               if metadata.get(f) in (None, "", [])]
    if missing:
        raise LookupError("EVIDENCE_SOURCE_IDENTITY_MISMATCH",
                          "missing " + ",".join(missing))
    if metadata.get("support_cell_count") != count:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "count/metadata mismatch")
    if list(metadata.get("native_window_origin", [])) != [origin_line, origin_bin]:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "origin mismatch")
    if list(metadata.get("native_window_dimensions", [])) != [height, width]:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "dimension mismatch")
    # coordinates
    offset = metadata_end
    cells = []
    previous = 0
    for _ in range(count):
        delta, offset = _uleb(payload, offset)
        linear = previous + delta
        if linear < previous:
            raise LookupError("SUPPORT_CELL_ORDER_INVALID", "unsorted")
        previous = linear
        row, col = divmod(linear, width)
        if row >= height or col >= width:
            raise LookupError("SUPPORT_CELL_OUT_OF_WINDOW", f"({row},{col})")
        cells.append((row, col))
        previous = linear
    # intensity
    intensity_bytes = payload[offset:offset + count * 4]
    if len(intensity_bytes) != count * 4:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "truncated intensity")
    intensity = np.frombuffer(intensity_bytes, dtype="<u4").astype("<u4")
    offset += count * 4
    # validity bitmap
    bitmap_len = (count + 7) // 8
    bitmap = payload[offset:offset + bitmap_len]
    if len(bitmap) != bitmap_len:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "truncated validity")
    offset += bitmap_len
    flags = [_bit(bitmap, i) for i in range(count)]
    invalid_count = count - sum(flags)
    # invalid status stream
    status_len = (invalid_count * 2 + 7) // 8
    status_stream = payload[offset:offset + status_len]
    if len(status_stream) != status_len:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "truncated status")
    offset += status_len
    if offset != len(payload):
        raise LookupError("EVIDENCE_ENCODING_INVALID", "trailing payload bytes")
    statuses = []
    invalid_index = 0
    for flag, value in zip(flags, intensity.tolist()):
        if flag:
            statuses.append(CELL_VALID_ZERO if int(value) == 0 else CELL_VALID_NONZERO)
        else:
            code = _unpack2(status_stream, invalid_index)
            invalid_index += 1
            if code == STATUS_INVALID_SAMPLE:
                statuses.append(CELL_INVALID)
            elif code == STATUS_MISSING_SAMPLE:
                statuses.append(CELL_MISSING)
            else:
                raise LookupError("EVIDENCE_ENCODING_INVALID", "reserved status")
    # status/intensity invariants
    for (r, c), flag, value, status in zip(cells, flags, intensity.tolist(), statuses):
        if flag and status == CELL_VALID_ZERO and int(value) != 0:
            raise LookupError("EVIDENCE_ENCODING_INVALID", "valid zero mismatch")
        if flag and status == CELL_VALID_NONZERO and int(value) <= 0:
            raise LookupError("EVIDENCE_ENCODING_INVALID", "valid nonzero mismatch")
        if not flag and int(value) != 0:
            raise LookupError("EVIDENCE_ENCODING_INVALID",
                              "non-valid cell has non-zero payload")
    return {
        "metadata": metadata,
        "cells": cells,
        "intensity": intensity,
        "validity": np.asarray(flags, dtype="u1"),
        "statuses": statuses,
        "width": width,
        "height": height,
        "origin_line": origin_line,
        "origin_bin": origin_bin,
        "payload_sha256": payload_sha.hex(),
        "artifact_sha256": artifact_sha,
        "bytes": len(data),
        "count": count,
    }


def decode(path: Path, expected_sha256: str | None = None) -> dict:
    return decode_bytes(Path(path).read_bytes(), expected_sha256)


def _cell_set(decoded: dict) -> set[tuple[int, int]]:
    return set(decoded["cells"])


def lookup(decoded: dict, reference_cells, expected_identity: dict | None = None) -> dict:
    """Exact set-containment lookup of native support-cell intensities.

    No interpolation, no bounding-box acceptance, no zero substitution.
    """
    meta = decoded["metadata"]
    for field in ("support_artifact_sha256", "support_artifact_location",
                  "support_retention_guarantee", "support_cells_sha256"):
        if not meta.get(field):
            raise LookupError("BLOCKED_SUPPORT_DEPENDENCY", f"missing {field}")
    expected_identity = expected_identity or {}
    for field in ("evidence_id", "asset_id", "acquisition_id", "source_product_id",
                  "annotation_sha256", "measurement_support_id",
                  "support_cells_sha256"):
        if expected_identity.get(field) and expected_identity[field] != meta.get(field):
            raise LookupError("EVIDENCE_SOURCE_IDENTITY_MISMATCH",
                              f"{field} differs")
    requested = []
    seen = set()
    for cell in reference_cells:
        if isinstance(cell, dict):
            key = (int(cell["row"]), int(cell["col"]))
        else:
            key = (int(cell[0]), int(cell[1]))
        if key in seen:
            raise LookupError("REFERENCE_INVALID", "duplicate requested cell")
        seen.add(key)
        requested.append(key)
    retained = _cell_set(decoded)
    outside = [c for c in requested if c not in retained]
    if outside:
        raise LookupError("REFERENCE_OUTSIDE_EVIDENCE_DOMAIN",
                          f"{len(outside)} requested cells not retained")
    index = {cell: i for i, cell in enumerate(decoded["cells"])}
    values = []
    statuses = []
    incomplete = []
    for cell in requested:
        i = index[cell]
        if int(decoded["validity"][i]) != 1:
            incomplete.append(cell)
            continue
        status = decoded["statuses"][i]
        if status not in (CELL_VALID_ZERO, CELL_VALID_NONZERO):
            incomplete.append(cell)
            continue
        values.append(int(decoded["intensity"][i]))
        statuses.append(status)
    if incomplete:
        raise LookupError("REFERENCE_INTENSITY_INCOMPLETE",
                          f"{len(incomplete)} requested cells unavailable")
    return {
        "evidence_id": meta["evidence_id"],
        "native_cells": [{"row": r, "col": c} for r, c in requested],
        "intensity": values,
        "status": statuses,
        "count": len(values),
        "contains_exact_support_subset": True,
        "interpolation_used": False,
        "zero_substitution_used": False,
    }


def sufficiency(decoded: dict) -> dict:
    valid = int(sum(1 for value in decoded["validity"] if value))
    total = decoded["count"]
    return {
        "support_cell_count": total,
        "valid_samples": valid,
        "invalid_samples": sum(1 for s in decoded["statuses"] if s == CELL_INVALID),
        "missing_samples": sum(1 for s in decoded["statuses"] if s == CELL_MISSING),
        "valid_zero_samples": sum(1 for s in decoded["statuses"] if s == CELL_VALID_ZERO),
        "valid_nonzero_samples": sum(1 for s in decoded["statuses"] if s == CELL_VALID_NONZERO),
        "status": ("EVIDENCE_COMPLETE" if valid == total and total > 0
                   else "EVIDENCE_EMPTY_SUPPORT" if total == 0
                   else "EVIDENCE_PARTIAL"),
    }
