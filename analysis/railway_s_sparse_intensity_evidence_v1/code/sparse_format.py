"""S_REFERENCE_SPARSE_EVIDENCE_V1 writer and exact support-cell extraction.

The sparse artifact stores exact native intensity |z|^2 = I^2 + Q^2 (uint32 LE)
only for the authoritative measurement-support cells of one acquisition-specific
OCV observation.  It never stores a complete native window and never computes S.

Binary layout (all integers little-endian):

  HEADER (72 bytes)
    magic                8s   b"SPSV1\\x00\\x00\\x00"
    schema_version       H    1
    header_length        H    72
    metadata_length      I
    support_cell_count   I
    coordinate_encoding  B    1 = delta ULEB128 over row-major linear index
    intensity_encoding   B    1 = uint32_le exact |z|^2
    validity_encoding    B    1 = LSB-first bitmap + 2-bit invalid status
    flags                B
    origin_line          I
    origin_bin           I
    window_height        I
    window_width         I
    payload_sha256      32s

  PAYLOAD
    canonical metadata JSON
    coordinate delta ULEB128 stream (exactly support_cell_count values)
    intensity uint32_le array (exactly support_cell_count values)
    validity bitmap (ceil(count/8) bytes, LSB-first)
    2-bit invalid-status stream (ceil(invalid_count*2/8) bytes, LSB-first)

Status semantics: a validity bit of 1 means the cell holds a valid intensity
(0 is a valid zero intensity).  A validity bit of 0 means the cell is not usable
and its 2-bit status distinguishes INVALID_SAMPLE (0) from MISSING_SAMPLE (1).
Reserved codes 2 and 3 are rejected by the decoder.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path

import numpy as np

MAGIC = b"SPSV1\x00\x00\x00"
SCHEMA_VERSION = 1
HEADER_LENGTH = 72
HEADER = struct.Struct("<8sHHIIBBBBIIII32s")

COORD_DELTA_ULEB128 = 1
INTENSITY_UINT32_LE = 1
VALIDITY_BITMAP_STATUS = 1

# Source pixel status used by the extractor for cells that are not valid
SOURCE_VALID = 1
SOURCE_INVALID_SAMPLE = 2
SOURCE_MISSING_SAMPLE = 3

# Sparse status codes packed 2 bits per invalid cell
STATUS_INVALID_SAMPLE = 0
STATUS_MISSING_SAMPLE = 1

INTENSITY_ENCODING = "|z|^2=I^2+Q^2;uint32_le;exact"
COORDINATE_ENCODING = "delta_uleb128_rowmajor_linear_index"
VALIDITY_ENCODING = ("bitmap_lsb_first:1=valid_intensity_present,0=not_usable;"
                     "2bit_invalid_status:0=INVALID_SAMPLE,1=MISSING_SAMPLE")
S_EVIDENCE_CONTRACT_VERSION = "S_REFERENCE_SPARSE_EVIDENCE_V1"
SCIENTIFIC_CONTRACT_VERSION = "OCV_S_REFERENCE_SPARSE_EVIDENCE_V1"

REQUIRED_IDENTITY_FIELDS = (
    "asset_id", "asset_geometry_sha256", "acquisition_id",
    "source_product_id", "measurement_component_id", "annotation_sha256",
    "annotation_geometry_sha256", "channel_id", "polarization", "subswath",
    "burst_identity", "native_window_origin", "native_window_dimensions",
    "measurement_support_id", "support_cells_sha256",
    "support_artifact_sha256", "support_artifact_location",
    "support_retention_guarantee", "qualified_mask_identity",
    "intensity_encoding", "validity_encoding",
    "evidence_contract_version", "evidence_coverage_contract",
)


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def uleb128_encode(value: int) -> bytes:
    if value < 0:
        raise ValueError("uleb128 requires non-negative integers")
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def uleb128_decode(data: bytes, offset: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise ValueError("truncated uleb128")
        byte = data[offset]
        offset += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, offset
        shift += 7
        if shift > 63:
            raise ValueError("uleb128 too long")


def evidence_id(identity: dict) -> str:
    payload = {k: identity[k] for k in REQUIRED_IDENTITY_FIELDS if k in identity}
    payload["evidence_contract_version"] = identity.get(
        "evidence_contract_version", S_EVIDENCE_CONTRACT_VERSION)
    return "sparse-ev:" + sha256_bytes(canonical_json(payload).encode())[:32]


def validate_identity(identity: dict) -> None:
    missing = [name for name in REQUIRED_IDENTITY_FIELDS
               if identity.get(name) in (None, "", [])]
    if missing:
        raise ValueError("EVIDENCE_SOURCE_IDENTITY_MISMATCH: missing "
                         + ",".join(missing))
    origin = identity["native_window_origin"]
    dims = identity["native_window_dimensions"]
    if len(origin) != 2 or len(dims) != 2:
        raise ValueError("EVIDENCE_SOURCE_IDENTITY_MISMATCH: window shape")


def normalize_cells(cells, width: int, height: int) -> list[tuple[int, int]]:
    normalized = []
    seen = set()
    for cell in cells:
        if isinstance(cell, dict):
            row, col = int(cell["row"]), int(cell["col"])
        else:
            row, col = int(cell[0]), int(cell[1])
        if not (0 <= row < height and 0 <= col < width):
            raise ValueError("SUPPORT_CELL_OUT_OF_WINDOW: "
                             f"({row},{col}) vs {height}x{width}")
        key = (row, col)
        if key in seen:
            raise ValueError("SUPPORT_IDENTITY_AMBIGUOUS: duplicate cell")
        seen.add(key)
        normalized.append(key)
    normalized.sort()
    return normalized


def support_cells_sha256(cells) -> str:
    ordered = []
    for cell in cells:
        if isinstance(cell, dict):
            ordered.append((int(cell["row"]), int(cell["col"])))
        else:
            ordered.append((int(cell[0]), int(cell[1])))
    ordered.sort()
    return sha256_bytes(canonical_json([[r, c] for r, c in ordered]).encode())


def _bitmap_set(bits: bytearray, index: int) -> None:
    bits[index >> 3] |= 1 << (index & 7)


def _pack2(stream: bytearray, index: int, value: int) -> None:
    shift = (index & 3) * 2
    stream[index >> 2] |= (value & 0x3) << shift


def extract_support(
    dense_intensity: np.ndarray,
    dense_status: np.ndarray,
    cells: list[tuple[int, int]],
) -> dict:
    """Extract exact support-cell intensity/status from a dense native window.

    dense_intensity: 2-D uint32 array, exact |z|^2.
    dense_status: 2-D uint8 array with SOURCE_VALID / SOURCE_INVALID_SAMPLE /
    SOURCE_MISSING_SAMPLE.
    cells: support (row, col) relative to the window origin.
    """
    intensity = np.asarray(dense_intensity)
    status = np.asarray(dense_status)
    if intensity.shape != status.shape or intensity.ndim != 2:
        raise ValueError("EVIDENCE_ENCODING_INVALID: dense shape mismatch")
    height, width = intensity.shape
    ordered = normalize_cells(cells, width, height)
    values = []
    flags = []
    invalid_statuses = []
    valid_count = 0
    zero_count = 0
    invalid_count = 0
    missing_count = 0
    for row, col in ordered:
        src = int(status[row, col])
        value = int(intensity[row, col])
        if src == SOURCE_VALID:
            if value < 0 or value > 0xFFFFFFFF:
                raise ValueError("EVIDENCE_ENCODING_INVALID: intensity range")
            values.append(value)
            flags.append(1)
            valid_count += 1
            if value == 0:
                zero_count += 1
        elif src in (SOURCE_INVALID_SAMPLE, SOURCE_MISSING_SAMPLE):
            values.append(0)
            flags.append(0)
            if src == SOURCE_INVALID_SAMPLE:
                invalid_statuses.append(STATUS_INVALID_SAMPLE)
                invalid_count += 1
            else:
                invalid_statuses.append(STATUS_MISSING_SAMPLE)
                missing_count += 1
        else:
            raise ValueError("EVIDENCE_ENCODING_INVALID: unknown source status")
    return {
        "cells": ordered,
        "intensity": np.asarray(values, dtype="<u4"),
        "validity_bits": flags,
        "invalid_statuses": invalid_statuses,
        "counts": {
            "support_cells": len(ordered),
            "valid": valid_count,
            "valid_zero": zero_count,
            "valid_nonzero": valid_count - zero_count,
            "invalid": invalid_count,
            "missing": missing_count,
        },
    }


def _encode_coordinates(cells, width: int) -> bytes:
    out = bytearray()
    previous = 0
    for row, col in cells:
        linear = row * width + col
        if linear < previous:
            raise ValueError("SUPPORT_CELL_ORDER_INVALID: not row-major sorted")
        out += uleb128_encode(linear - previous)
        previous = linear
    return bytes(out)


def _encode_validity(flags) -> bytes:
    bitmap = bytearray((len(flags) + 7) // 8)
    for index, flag in enumerate(flags):
        if flag:
            _bitmap_set(bitmap, index)
    return bytes(bitmap)


def _encode_invalid(statuses) -> bytes:
    stream = bytearray((len(statuses) * 2 + 7) // 8)
    for index, value in enumerate(statuses):
        _pack2(stream, index, value)
    return bytes(stream)


def build_artifact(identity: dict, extraction: dict) -> tuple[bytes, dict]:
    validate_identity(identity)
    cells = extraction["cells"]
    count = len(cells)
    width = int(identity["native_window_dimensions"][1])
    height = int(identity["native_window_dimensions"][0])
    eid = evidence_id(identity)
    metadata = dict(identity)
    metadata.update({
        "evidence_id": eid,
        "support_cell_count": count,
        "coordinate_encoding": COORDINATE_ENCODING,
        "intensity_encoding": INTENSITY_ENCODING,
        "intensity_dtype": "uint32_le",
        "validity_encoding": VALIDITY_ENCODING,
        "validity_bitmap_order": "cell order, bit 0 = first cell, LSB-first per byte",
        "invalid_status_order": "invalid cells in cell order, 2 bits, LSB-first",
        "padding_rule": "unused high bits in final byte are zero",
        "evidence_contract_version": S_EVIDENCE_CONTRACT_VERSION,
        "scientific_contract_version": SCIENTIFIC_CONTRACT_VERSION,
        "coverage_contract": "EVIDENCE_COVERAGE_CONTRACT_V1",
        "s_computed": False,
        "railway_s_geometry_defined": False,
        "counts": extraction["counts"],
    })
    metadata_bytes = canonical_json(metadata).encode()
    coord_bytes = _encode_coordinates(cells, width)
    intensity_bytes = np.ascontiguousarray(
        extraction["intensity"], dtype="<u4").tobytes(order="C")
    if len(intensity_bytes) != count * 4:
        raise ValueError("EVIDENCE_ENCODING_INVALID: intensity length")
    validity_bytes = _encode_validity(extraction["validity_bits"])
    invalid_bytes = _encode_invalid(extraction["invalid_statuses"])
    payload = (metadata_bytes + coord_bytes + intensity_bytes
               + validity_bytes + invalid_bytes)
    payload_sha = sha256_bytes(payload)
    header = HEADER.pack(
        MAGIC, SCHEMA_VERSION, HEADER_LENGTH, len(metadata_bytes), count,
        COORD_DELTA_ULEB128, INTENSITY_UINT32_LE, VALIDITY_BITMAP_STATUS, 0,
        int(identity["native_window_origin"][0]),
        int(identity["native_window_origin"][1]),
        height, width, bytes.fromhex(payload_sha))
    artifact = header + payload
    return artifact, {
        "artifact_sha256": sha256_bytes(artifact),
        "payload_sha256": payload_sha,
        "bytes": len(artifact),
        "metadata_bytes": len(metadata_bytes),
        "coordinate_bytes": len(coord_bytes),
        "intensity_bytes": len(intensity_bytes),
        "validity_bytes": len(validity_bytes),
        "invalid_status_bytes": len(invalid_bytes),
        "support_cell_count": count,
        "counts": extraction["counts"],
        "metadata": metadata,
    }


def write_artifact_atomic(path: Path, artifact: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(artifact)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)
    digest = sha256_file(path)
    if digest != sha256_bytes(artifact):
        raise RuntimeError("EVIDENCE_HASH_MISMATCH: persisted file changed")
    return {"path": str(path), "artifact_sha256": digest,
            "bytes": path.stat().st_size}


def intensity_from_complex_le(raw: bytes, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    """Decode little-endian CInt16 I/Q to exact uint32 |z|^2 and VALID status."""
    expected = width * height * 4
    if len(raw) != expected:
        raise ValueError(f"raw bytes {len(raw)} != expected {expected}")
    samples = np.frombuffer(raw, dtype="<i2").reshape(-1, 2)
    i = samples[:, 0].astype(np.int64)
    q = samples[:, 1].astype(np.int64)
    power = i * i + q * q
    if int(power.max(initial=0)) > 0xFFFFFFFF:
        raise ValueError("EVIDENCE_ENCODING_INVALID: |z|^2 exceeds uint32")
    intensity = power.reshape(height, width).astype("<u4")
    status = np.full((height, width), SOURCE_VALID, dtype="u1")
    return intensity, status
