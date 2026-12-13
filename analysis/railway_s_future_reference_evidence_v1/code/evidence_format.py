"""S_REFERENCE_EVIDENCE_V1 writer.

Durable, versioned, exact intensity evidence.  Intensity is the native SLC
power |z|^2 = I^2 + Q^2 for CInt16 I/Q samples, stored as exact little-endian
uint32 (max 2*32768^2 = 2^31 < 2^32, so no overflow).  The validity array is one
uint8 per pixel (1 = valid intensity present, 0 = unavailable).  No timestamps
are included in the canonical artifact.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import sys
from pathlib import Path

import numpy as np

MAGIC = b"SREFV1\x00\x00"
SCHEMA_VERSION = 1
HEADER_LENGTH = 72
HEADER = struct.Struct("<8s7I2B2s32s")
INTENSITY_DTYPE = 1  # uint32 little-endian
VALIDITY_DTYPE = 1   # uint8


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


def build_artifact(metadata: dict, intensity: np.ndarray,
                   validity: np.ndarray) -> tuple[bytes, dict]:
    if intensity.ndim != 2 or validity.ndim != 2:
        raise ValueError("intensity and validity must be 2-D")
    if intensity.shape != validity.shape:
        raise ValueError("intensity/validity shape mismatch")
    height, width = intensity.shape
    if sys.byteorder != "little":
        raise RuntimeError("EVIDENCE_ENCODING_INVALID: host is not little-endian")
    intensity_u32 = np.ascontiguousarray(intensity, dtype="<u4")
    if intensity_u32.shape != (height, width):
        raise ValueError("intensity dtype conversion changed shape")
    if int(intensity_u32.max(initial=0)) > 0xFFFFFFFF:
        raise ValueError("EVIDENCE_ENCODING_INVALID: intensity exceeds uint32")
    validity_u8 = np.ascontiguousarray(validity, dtype="u1")
    metadata_bytes = canonical_json(metadata).encode()
    intensity_bytes = intensity_u32.tobytes(order="C")
    validity_bytes = validity_u8.tobytes(order="C")
    payload = metadata_bytes + intensity_bytes + validity_bytes
    payload_sha = sha256_bytes(payload)
    header = HEADER.pack(
        MAGIC, SCHEMA_VERSION, HEADER_LENGTH, len(metadata_bytes),
        width, height,
        int(metadata["native_window_origin"][0]),
        int(metadata["native_window_origin"][1]),
        INTENSITY_DTYPE, VALIDITY_DTYPE, b"\x00\x00",
        bytes.fromhex(payload_sha))
    artifact = header + payload
    return artifact, {
        "file_sha256": sha256_bytes(artifact),
        "payload_sha256": payload_sha,
        "bytes": len(artifact),
        "metadata_bytes": len(metadata_bytes),
        "intensity_bytes": len(intensity_bytes),
        "validity_bytes": len(validity_bytes),
        "width": width,
        "height": height,
    }


def write_artifact(path: Path, metadata: dict, intensity: np.ndarray,
                   validity: np.ndarray) -> dict:
    artifact, info = build_artifact(metadata, intensity, validity)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(artifact)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)
    if sha256_file(path) != info["file_sha256"]:
        raise RuntimeError("EVIDENCE_HASH_MISMATCH: persisted file changed")
    return {"path": str(path), **info}


def intensity_from_complex(raw: bytes, width: int, height: int) -> dict:
    """Decode CInt16 I/Q raw bytes to exact uint32 intensity."""
    expected = width * height * 4
    if len(raw) != expected:
        raise ValueError(
            f"raw window bytes {len(raw)} != expected {expected}")
    samples = np.frombuffer(raw, dtype="<i2")
    if samples.size != width * height * 2:
        raise ValueError("raw sample count mismatch")
    samples = samples.reshape(-1, 2)
    i = samples[:, 0].astype(np.int64)
    q = samples[:, 1].astype(np.int64)
    power = i * i + q * q
    if int(power.max(initial=0)) > 0xFFFFFFFF:
        raise ValueError("EVIDENCE_ENCODING_INVALID: |z|^2 exceeds uint32")
    intensity = power.reshape(height, width).astype("<u4")
    zero_fill = int(np.count_nonzero((i == 0) & (q == 0)))
    return {
        "intensity": intensity,
        "validity": np.ones((height, width), dtype="u1"),
        "zero_fill_count": zero_fill,
        "max_intensity": int(power.max(initial=0)),
        "min_intensity": int(power.min(initial=0)),
    }


def evidence_id(identity: dict) -> str:
    return "ev:" + sha256_bytes(canonical_json(identity).encode())[:32]


REQUIRED_IDENTITY_FIELDS = (
    "asset_id", "asset_geometry_sha256", "acquisition_id",
    "source_product_id", "source_product_manifest_sha256",
    "measurement_component_id", "annotation_sha256",
    "annotation_geometry_sha256", "channel_id", "polarization", "subswath",
    "burst_identity", "native_window_origin", "native_window_dimensions",
    "measurement_support_id", "support_cells_sha256",
    "qualified_mask_identity", "intensity_domain_identity",
    "intensity_encoding", "scientific_contract_version",
    "evidence_contract_version",
)


def validate_identity(identity: dict) -> None:
    missing = [name for name in REQUIRED_IDENTITY_FIELDS
               if identity.get(name) in (None, "", [])]
    if missing:
        raise ValueError(
            "EVIDENCE_SOURCE_IDENTITY_MISMATCH: missing identity fields "
            + ",".join(missing))


def build_metadata(identity: dict, *, zero_fill_count: int,
                   max_intensity: int) -> dict:
    validate_identity(identity)
    eid = evidence_id(identity)
    metadata = dict(identity)
    metadata.update({
        "evidence_id": eid,
        "evidence_contract_version": "S_REFERENCE_EVIDENCE_V1",
        "intensity_encoding": "|z|^2=I^2+Q^2;uint32_le;exact",
        "intensity_dtype": "uint32_le",
        "validity_dtype": "uint8",
        "validity_encoding": "1=valid,0=unavailable",
        "zero_fill_count": zero_fill_count,
        "max_intensity": max_intensity,
        "native_window_dimensions": list(identity["native_window_dimensions"]),
        "native_window_origin": list(identity["native_window_origin"]),
    })
    return metadata
