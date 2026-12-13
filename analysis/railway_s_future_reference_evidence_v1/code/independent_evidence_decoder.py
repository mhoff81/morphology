"""Independent read-only decoder for S_REFERENCE_EVIDENCE_V1.

This module deliberately does not import the writer.  It parses the header with
struct, reads the arrays with numpy from explicit dtypes, verifies the payload
SHA-256, and provides reference-region lookup and sufficiency classification.
It never computes S.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import numpy as np

MAGIC = b"SREFV1\x00\x00"
SCHEMA_VERSION = 1
HEADER = struct.Struct("<8s7I2B2s32s")
HEADER_LENGTH = HEADER.size  # 72


class LookupError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode(path: Path) -> dict:
    data = Path(path).read_bytes()
    if len(data) < HEADER_LENGTH:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "short header")
    (magic, version, header_length, metadata_length, width, height,
     origin_line, origin_bin, intensity_dtype, validity_dtype,
     _reserved, payload_sha) = HEADER.unpack_from(data, 0)
    if magic != MAGIC:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad magic")
    if version != SCHEMA_VERSION or header_length != HEADER_LENGTH:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad version/header")
    if intensity_dtype != 1 or validity_dtype != 1:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "unsupported dtype")
    if width <= 0 or height <= 0:
        raise LookupError("EVIDENCE_ENCODING_INVALID", "bad dimensions")
    metadata_start = HEADER_LENGTH
    metadata_end = metadata_start + metadata_length
    intensity_end = metadata_end + width * height * 4
    validity_end = intensity_end + width * height
    if validity_end != len(data):
        raise LookupError("EVIDENCE_ENCODING_INVALID", "length mismatch")
    payload = data[HEADER_LENGTH:]
    if _sha256(payload) != payload_sha.hex():
        raise LookupError("EVIDENCE_HASH_MISMATCH", "payload sha mismatch")
    metadata = json.loads(data[metadata_start:metadata_end].decode())
    intensity = np.frombuffer(
        data, dtype="<u4", count=width * height,
        offset=metadata_end).reshape(height, width)
    validity = np.frombuffer(
        data, dtype="u1", count=width * height,
        offset=intensity_end).reshape(height, width)
    if metadata.get("native_window_dimensions") != [height, width]:
        raise LookupError("EVIDENCE_ENCODING_INVALID",
                          "metadata/header dimension mismatch")
    if list(metadata.get("native_window_origin", [])) != [origin_line, origin_bin]:
        raise LookupError("EVIDENCE_ENCODING_INVALID",
                          "metadata/header origin mismatch")
    return {
        "metadata": metadata,
        "intensity": intensity,
        "validity": validity,
        "width": width,
        "height": height,
        "origin_line": origin_line,
        "origin_bin": origin_bin,
        "payload_sha256": payload_sha.hex(),
        "file_sha256": _sha256(data),
        "bytes": len(data),
    }


def _domain(decoded: dict) -> tuple[int, int, int, int]:
    line0 = decoded["origin_line"]
    bin0 = decoded["origin_bin"]
    return line0, line0 + decoded["height"], bin0, bin0 + decoded["width"]


def lookup(decoded: dict, reference: dict) -> dict:
    """Read exact intensities for a native-coordinate reference rectangle.

    reference: {line_start, line_end, bin_start, bin_end} half-open in native
    coordinates, plus optional expected identity fields for compatibility.
    """
    line0, line1, bin0, bin1 = _domain(decoded)
    ls = int(reference["line_start"])
    le = int(reference["line_end"])
    bs = int(reference["bin_start"])
    be = int(reference["bin_end"])
    if ls < line0 or le > line1 or bs < bin0 or be > bin1 or le <= ls or be <= bs:
        raise LookupError(
            "REFERENCE_OUTSIDE_EVIDENCE_DOMAIN",
            f"ref [{ls},{le})x[{bs},{be}) domain "
            f"[{line0},{line1})x[{bin0},{bin1})")
    expected = reference.get("expected_identity") or {}
    meta = decoded["metadata"]
    for field in ("source_product_id", "acquisition_id", "annotation_sha256",
                  "measurement_support_id"):
        if expected.get(field) and expected[field] != meta.get(field):
            raise LookupError("EVIDENCE_SOURCE_IDENTITY_MISMATCH",
                              f"{field} differs")
    r0 = ls - line0
    r1 = le - line0
    c0 = bs - bin0
    c1 = be - bin0
    validity = decoded["validity"][r0:r1, c0:c1]
    if int(validity.min(initial=1)) == 0:
        raise LookupError("REFERENCE_INTENSITY_INCOMPLETE",
                          "reference contains unavailable samples")
    intensity = decoded["intensity"][r0:r1, c0:c1]
    return {
        "native_line_start": ls,
        "native_line_end": le,
        "native_bin_start": bs,
        "native_bin_end": be,
        "rows": r1 - r0,
        "cols": c1 - c0,
        "intensity": intensity.tolist(),
        "validity": validity.tolist(),
        "min_intensity": int(intensity.min(initial=0)),
        "max_intensity": int(intensity.max(initial=0)),
        "evidence_id": meta.get("evidence_id"),
    }


def sufficiency(decoded: dict) -> dict:
    valid = int(np.count_nonzero(decoded["validity"]))
    total = int(decoded["validity"].size)
    if valid == total:
        status = "EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN"
    elif valid > 0:
        status = "EVIDENCE_PARTIAL"
    else:
        status = "EVIDENCE_INVALID"
    return {
        "status": status,
        "valid_samples": valid,
        "total_samples": total,
        "missing_samples": total - valid,
        "retained_window": {
            "origin_line": decoded["origin_line"],
            "origin_bin": decoded["origin_bin"],
            "height": decoded["height"],
            "width": decoded["width"],
        },
    }
