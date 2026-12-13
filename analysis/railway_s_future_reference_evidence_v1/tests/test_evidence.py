"""Tests for S_REFERENCE_EVIDENCE_V1 persistence, decoding and lookup."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import numpy as np
import pytest

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
import sys
sys.path.insert(0, str(STAGE / "code"))
import evidence_format as fmt  # noqa: E402
import independent_evidence_decoder as ind  # noqa: E402

POP = RESEARCH / "data" / "21_corrected_ocv_population"


def identity(**overrides):
    base = {
        "asset_id": "study-bridge:test",
        "asset_geometry_sha256": "a" * 64,
        "acquisition_id": "acq:test",
        "source_product_id": "product-test",
        "source_product_manifest_sha256": "b" * 64,
        "measurement_component_id": "c" * 64,
        "annotation_sha256": "d" * 64,
        "annotation_geometry_sha256": "e" * 64,
        "channel_id": "ASCENDING:1:IW1:VV",
        "polarization": "VV",
        "subswath": "IW1",
        "burst_identity": "123",
        "native_window_origin": [10, 20],
        "native_window_dimensions": [2, 3],
        "measurement_support_id": "support-test",
        "support_cells_sha256": "f" * 64,
        "qualified_mask_identity": "mask-test",
        "intensity_domain_identity": "domain-test",
        "intensity_encoding": "|z|^2=I^2+Q^2;uint32_le;exact",
        "scientific_contract_version": "OCV_S_REFERENCE_EVIDENCE_V1",
        "evidence_contract_version": "S_REFERENCE_EVIDENCE_V1",
    }
    base.update(overrides)
    return base


def make(tmp_path, intensity, validity=None, **overrides):
    intensity = np.asarray(intensity, dtype=np.uint32)
    if validity is None:
        validity = np.ones_like(intensity, dtype=np.uint8)
    meta = fmt.build_metadata(identity(**overrides), zero_fill_count=0,
                              max_intensity=int(intensity.max(initial=0)))
    path = tmp_path / "e.srefv1"
    info = fmt.write_artifact(path, meta, intensity, np.asarray(validity, dtype=np.uint8))
    return path, info, meta


def test_identity_requires_all_fields():
    bad = identity()
    del bad["annotation_sha256"]
    with pytest.raises(ValueError, match="EVIDENCE_SOURCE_IDENTITY_MISMATCH"):
        fmt.build_metadata(bad, zero_fill_count=0, max_intensity=0)


def test_lossless_serialization_roundtrip(tmp_path):
    intensity = np.array([[0, 1, 2], [3, 4, 0x7FFFFFFF]], dtype=np.uint32)
    path, info, meta = make(tmp_path, intensity)
    decoded = ind.decode(path)
    assert np.array_equal(decoded["intensity"], intensity)
    assert decoded["file_sha256"] == info["file_sha256"]


def test_native_coordinate_lookup(tmp_path):
    intensity = np.arange(6, dtype=np.uint32).reshape(2, 3)
    path, _, _ = make(tmp_path, intensity)
    decoded = ind.decode(path)
    out = ind.lookup(decoded, {"line_start": 10, "line_end": 12,
                               "bin_start": 20, "bin_end": 23})
    assert out["native_line_start"] == 10 and out["native_bin_start"] == 20
    assert np.array_equal(np.array(out["intensity"]), intensity)


def test_reference_outside_domain_fails_closed(tmp_path):
    path, _, _ = make(tmp_path, np.zeros((2, 3), dtype=np.uint32))
    decoded = ind.decode(path)
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, {"line_start": 10, "line_end": 13,
                             "bin_start": 20, "bin_end": 23})
    assert exc.value.code == "REFERENCE_OUTSIDE_EVIDENCE_DOMAIN"


def test_invalid_sample_fails_closed(tmp_path):
    validity = np.ones((2, 3), dtype=np.uint8)
    validity[0, 1] = 0
    path, _, _ = make(tmp_path, np.zeros((2, 3), dtype=np.uint32), validity)
    decoded = ind.decode(path)
    assert int(np.count_nonzero(decoded["validity"] == 0)) == 1
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, {"line_start": 10, "line_end": 12,
                             "bin_start": 20, "bin_end": 23})
    assert exc.value.code == "REFERENCE_INTENSITY_INCOMPLETE"


def test_wrong_acquisition_rejected(tmp_path):
    path, _, _ = make(tmp_path, np.zeros((2, 3), dtype=np.uint32))
    decoded = ind.decode(path)
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, {"line_start": 10, "line_end": 11,
                             "bin_start": 20, "bin_end": 21,
                             "expected_identity": {"acquisition_id": "acq:other"}})
    assert exc.value.code == "EVIDENCE_SOURCE_IDENTITY_MISMATCH"


def test_wrong_support_and_annotation_rejected(tmp_path):
    path, _, _ = make(tmp_path, np.zeros((2, 3), dtype=np.uint32))
    decoded = ind.decode(path)
    for field, value in (("measurement_support_id", "support-other"),
                         ("annotation_sha256", "0" * 64)):
        with pytest.raises(ind.LookupError) as exc:
            ind.lookup(decoded, {"line_start": 10, "line_end": 11,
                                 "bin_start": 20, "bin_end": 21,
                                 "expected_identity": {field: value}})
        assert exc.value.code == "EVIDENCE_SOURCE_IDENTITY_MISMATCH"


def test_payload_hash_mismatch(tmp_path):
    path, _, _ = make(tmp_path, np.zeros((2, 3), dtype=np.uint32))
    data = bytearray(path.read_bytes())
    data[-1] ^= 0xFF
    bad = tmp_path / "bad.srefv1"
    bad.write_bytes(bytes(data))
    with pytest.raises(ind.LookupError) as exc:
        ind.decode(bad)
    assert exc.value.code == "EVIDENCE_HASH_MISMATCH"


def test_independent_manual_fixture(tmp_path):
    # Build the artifact by hand (not with the writer) and decode it.
    meta = {"evidence_id": "ev:manual", "native_window_origin": [0, 0],
            "native_window_dimensions": [1, 2], "acquisition_id": "acq:manual"}
    meta_bytes = json.dumps(meta, sort_keys=True, separators=(",", ":")).encode()
    intensity = np.array([7, 9], dtype="<u4").tobytes()
    validity = np.array([1, 1], dtype="u1").tobytes()
    payload = meta_bytes + intensity + validity
    header = ind.HEADER.pack(ind.MAGIC, 1, ind.HEADER_LENGTH, len(meta_bytes),
                             2, 1, 0, 0, 1, 1, b"\0\0",
                             hashlib.sha256(payload).digest())
    path = tmp_path / "manual.srefv1"
    path.write_bytes(header + payload)
    decoded = ind.decode(path)
    assert np.array_equal(decoded["intensity"], np.array([[7, 9]]))


def test_intensity_exactness_from_complex():
    # I/Q -> |z|^2, including zero and maximum.
    import struct as _s
    vals = [(0, 0), (32767, 32767), (-32768, -32768), (1, 2)]
    raw = b"".join(_s.pack("<hh", i, q) for i, q in vals)
    decoded = fmt.intensity_from_complex(raw, 2, 2)
    expected = [i * i + q * q for i, q in vals]
    assert list(decoded["intensity"].reshape(-1)) == expected
    assert decoded["max_intensity"] == 2 * 32768 * 32768


def test_sufficiency_classification(tmp_path):
    path, _, _ = make(tmp_path, np.ones((2, 3), dtype=np.uint32))
    assert ind.sufficiency(ind.decode(path))["status"] == \
        "EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN"
    validity = np.ones((2, 3), dtype=np.uint8)
    validity[0, 0] = 0
    path2, _, _ = make(tmp_path / "p", np.ones((2, 3), dtype=np.uint32), validity)
    assert ind.sufficiency(ind.decode(path2))["status"] == "EVIDENCE_PARTIAL"


def test_real_evidence_run_ok():
    run = json.loads((STAGE / "results" / "evidence_run.json").read_text())
    assert len(run["targets"]) == 3
    for target in run["targets"]:
        assert target["deterministic_rebuild"] is True
        assert target["independent_decode"]["intensity_equal_to_raw_recompute"] is True
        assert target["lookup"]["values_equal"] is True
        assert target["lookup"]["post_eviction_ok"] is True
        assert target["raw_evicted"] is True
        assert target["sufficiency"]["status"] == \
            "EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN"


def test_real_evidence_artifacts_decode_exactly():
    run = json.loads((STAGE / "results" / "evidence_run.json").read_text())
    for target in run["targets"]:
        decoded = ind.decode(Path(target["evidence_path"]))
        assert decoded["file_sha256"] == target["artifact"]["file_sha256"]
        assert decoded["payload_sha256"] == target["artifact"]["payload_sha256"]
        assert decoded["metadata"]["evidence_id"] == target["evidence_id"]


def test_no_s_computation():
    run = json.loads((STAGE / "results" / "evidence_run.json").read_text())
    assert run["s_computed"] is False
    assert run["railway_s_geometry_defined"] is False


def test_deterministic_serialization(tmp_path):
    intensity = np.arange(12, dtype=np.uint32).reshape(3, 4)
    a = fmt.build_artifact(
        fmt.build_metadata(identity(), zero_fill_count=0, max_intensity=11),
        intensity, np.ones((3, 4), dtype=np.uint8))[1]["file_sha256"]
    b = fmt.build_artifact(
        fmt.build_metadata(identity(), zero_fill_count=0, max_intensity=11),
        intensity, np.ones((3, 4), dtype=np.uint8))[1]["file_sha256"]
    assert a == b
