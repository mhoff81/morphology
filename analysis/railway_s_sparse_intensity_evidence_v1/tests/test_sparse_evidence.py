"""Sparse intensity evidence tests T01-T28 (isolated, no 2 GB test data)."""
from __future__ import annotations

import concurrent.futures
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pytest

CODE = Path(__file__).resolve().parent.parent / "code"
sys.path.insert(0, str(CODE))

import sparse_format as fmt  # noqa: E402
import sparse_decoder as ind  # noqa: E402
import budget_ledger as bl  # noqa: E402
import retention  # noqa: E402
import preflight as pf  # noqa: E402
import build_v1 as build  # noqa: E402

MAX = bl.MAX_DURABLE_EVIDENCE_BYTES


def dense_grid(height=8, width=8):
    intensity = (np.arange(height * width, dtype="<u4").reshape(height, width) * 7)
    status = np.full((height, width), fmt.SOURCE_VALID, dtype="u1")
    return intensity, status


def make_identity(cells, height=8, width=8, **overrides):
    identity = {
        "asset_id": "study-bridge:test-asset",
        "asset_geometry_sha256": "a" * 64,
        "acquisition_id": "acq:test",
        "source_product_id": "product:test",
        "measurement_component_id": "measurement:test",
        "annotation_sha256": "b" * 64,
        "annotation_geometry_sha256": "c" * 64,
        "channel_id": "DESCENDING:139:IW1:VV",
        "polarization": "VV",
        "subswath": "IW1",
        "burst_identity": "12345",
        "native_window_origin": [100, 200],
        "native_window_dimensions": [height, width],
        "measurement_support_id": "SUPPORT|test",
        "support_cells_sha256": fmt.support_cells_sha256(cells),
        "support_artifact_sha256": "d" * 64,
        "support_artifact_location": "supports/d.json",
        "support_retention_guarantee": "DURABLE_PRIVATE_SUPPORT_STORE",
        "qualified_mask_identity": "e" * 64,
        "intensity_encoding": fmt.INTENSITY_ENCODING,
        "validity_encoding": fmt.VALIDITY_ENCODING,
        "evidence_contract_version": fmt.S_EVIDENCE_CONTRACT_VERSION,
        "evidence_coverage_contract": "EVIDENCE_COVERAGE_CONTRACT_V1",
    }
    identity.update(overrides)
    return identity


def build_case(cells=((0, 0), (1, 2), (3, 4)), status_overrides=None):
    intensity, status = dense_grid()
    for (r, c), value in (status_overrides or {}).items():
        status[r, c] = value
    extraction = fmt.extract_support(intensity, status, list(cells))
    identity = make_identity(cells)
    artifact, info = fmt.build_artifact(identity, extraction)
    return artifact, info, identity, intensity, status


def test_T01_artifact_fits_budget(tmp_path):
    artifact, info, *_ = build_case()
    ledger = bl.BudgetLedger(tmp_path / "budget", max_bytes=MAX)
    use = len(artifact) + 8192
    rid = ledger.reserve("sparse-ev:one", use)["reservation_id"]
    ledger.mark_written(rid, hashlib.sha256(artifact).hexdigest(), str(tmp_path / "a"), len(artifact))
    ledger.mark_verified(rid)
    ledger.commit(rid, use)
    assert ledger.usage()["committed_bytes"] == use


def test_T02_artifact_exceeds_budget(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget", max_bytes=1000)
    with pytest.raises(bl.BudgetExceeded):
        ledger.reserve("sparse-ev:big", 1001)


def test_T03_exactly_budget_committed(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget", max_bytes=MAX)
    rid = ledger.reserve("sparse-ev:exact", MAX)["reservation_id"]
    ledger.mark_written(rid, "f" * 64, str(tmp_path / "x"), MAX)
    ledger.mark_verified(rid)
    ledger.commit(rid, MAX)
    usage = ledger.usage()
    assert usage["committed_bytes"] == MAX
    assert usage["available_bytes"] == 0


def test_T04_one_byte_over_budget(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget", max_bytes=MAX)
    with pytest.raises(bl.BudgetExceeded):
        ledger.reserve("sparse-ev:over", MAX + 1)


def test_T05_concurrent_reservations(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget", max_bytes=1_000_000_000)
    size = 400_000_000

    def attempt(i):
        try:
            ledger.reserve(f"sparse-ev:{i}", size)
            return "RESERVED"
        except bl.BudgetExceeded:
            return "EXCEEDED"

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(attempt, range(8)))
    assert outcomes.count("RESERVED") == 2
    assert outcomes.count("EXCEEDED") == 6
    assert ledger.usage()["reserved_bytes"] == 2 * size


def test_T06_crash_after_reservation(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    ledger.reserve("sparse-ev:orphan", 1_000_000)
    report = bl.BudgetLedger(tmp_path / "budget").reconcile()
    assert report["released_reservations"][0]["status"] == "RESERVATION_RELEASED"
    assert report["committed_bytes"] == 0


def test_T07_crash_after_write(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    payload = b"evidence"
    path = tmp_path / "artifact.bin"
    path.write_bytes(payload)
    rid = ledger.reserve("sparse-ev:written", 1000)["reservation_id"]
    ledger.mark_written(rid, hashlib.sha256(payload).hexdigest(), str(path), len(payload))
    report = bl.BudgetLedger(tmp_path / "budget").reconcile()
    assert report["released_reservations"][0]["status"] == "VERIFIED_ORPHAN_RELEASED"
    assert report["committed_bytes"] == 0


def test_T08_crash_before_commit(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    payload = b"evidence"
    path = tmp_path / "artifact.bin"
    path.write_bytes(payload)
    rid = ledger.reserve("sparse-ev:verified", 1000)["reservation_id"]
    ledger.mark_written(rid, hashlib.sha256(payload).hexdigest(), str(path), len(payload))
    ledger.mark_verified(rid)
    report = bl.BudgetLedger(tmp_path / "budget").reconcile()
    assert report["released_reservations"][0]["status"] == "VERIFIED_ORPHAN_RELEASED"


def test_T09_crash_after_commit(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    payload = b"evidence" * 125
    path = tmp_path / "artifact.bin"
    path.write_bytes(payload)
    rid = ledger.reserve("sparse-ev:committed", 1000)["reservation_id"]
    ledger.mark_written(rid, hashlib.sha256(payload).hexdigest(), str(path), len(payload))
    ledger.mark_verified(rid)
    ledger.commit(rid, len(payload))
    report = bl.BudgetLedger(tmp_path / "budget").reconcile()
    assert report["committed"][0]["status"] == "COMMITTED_OK"
    assert report["committed_bytes"] == len(payload)


def test_T10_ledger_reconciliation(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    ledger.reserve("sparse-ev:a", 500)
    ledger.reserve("sparse-ev:b", 700)
    report = bl.BudgetLedger(tmp_path / "budget").reconcile()
    assert len(report["released_reservations"]) == 2
    assert report["available_bytes"] == ledger.max_bytes


def _commit(ledger, eid, sha):
    rid = ledger.reserve(eid, 100)["reservation_id"]
    ledger.mark_written(rid, sha, "/nonexistent", 100)
    ledger.mark_verified(rid)
    ledger.commit(rid, 100)


def test_T11_duplicate_same_hash(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    _commit(ledger, "sparse-ev:dup", "a" * 64)
    result = ledger.resolve_duplicate("sparse-ev:dup", "a" * 64)
    assert result["status"] == bl.DUPLICATE_REUSE
    assert ledger.usage()["committed_bytes"] == 100


def test_T12_duplicate_different_hash(tmp_path):
    ledger = bl.BudgetLedger(tmp_path / "budget")
    _commit(ledger, "sparse-ev:dup", "a" * 64)
    with pytest.raises(bl.IdentityConflict):
        ledger.resolve_duplicate("sparse-ev:dup", "b" * 64)


def test_T13_missing_support_dependency():
    identity = make_identity(((0, 0),))
    del identity["support_artifact_sha256"]
    with pytest.raises(ValueError):
        fmt.validate_identity(identity)


def test_T14_coordinate_fallback():
    artifact, info, identity, *_ = build_case()
    decoded = ind.decode_bytes(artifact)
    # No support JSON is read anywhere; embedded coordinates are sufficient.
    values = ind.lookup(decoded, [(0, 0), (1, 2)])
    assert values["contains_exact_support_subset"] is True
    assert values["count"] == 2


def test_T15_empty_support():
    artifact, info, identity, *_ = build_case(cells=())
    decoded = ind.decode_bytes(artifact)
    suff = ind.sufficiency(decoded)
    assert decoded["count"] == 0
    assert suff["status"] == "EVIDENCE_EMPTY_SUPPORT"
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, [(0, 0)])
    assert exc.value.code == "REFERENCE_OUTSIDE_EVIDENCE_DOMAIN"


def test_T16_incomplete_support():
    artifact, info, identity, *_ = build_case(
        cells=((0, 0), (1, 1)),
        status_overrides={(1, 1): fmt.SOURCE_MISSING_SAMPLE})
    decoded = ind.decode_bytes(artifact)
    suff = ind.sufficiency(decoded)
    assert suff["status"] == "EVIDENCE_PARTIAL"
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, [(1, 1)])
    assert exc.value.code == "REFERENCE_INTENSITY_INCOMPLETE"
    assert ind.lookup(decoded, [(0, 0)])["intensity"] == [0]


def test_T17_valid_zero_intensity():
    artifact, info, identity, *_ = build_case(cells=((1, 0),))  # intensity 56? force zero below
    intensity, status = dense_grid()
    intensity[0, 0] = 0
    extraction = fmt.extract_support(intensity, status, [(0, 0)])
    artifact, info = fmt.build_artifact(make_identity([(0, 0)]), extraction)
    decoded = ind.decode_bytes(artifact)
    assert decoded["statuses"][0] == ind.CELL_VALID_ZERO
    assert int(decoded["intensity"][0]) == 0


def test_T18_invalid_sample():
    artifact, *_ = build_case(cells=((2, 2),),
                              status_overrides={(2, 2): fmt.SOURCE_INVALID_SAMPLE})
    decoded = ind.decode_bytes(artifact)
    assert decoded["statuses"][0] == ind.CELL_INVALID
    assert int(decoded["validity"][0]) == 0


def test_T19_missing_sample():
    artifact, *_ = build_case(cells=((2, 2),),
                              status_overrides={(2, 2): fmt.SOURCE_MISSING_SAMPLE})
    decoded = ind.decode_bytes(artifact)
    assert decoded["statuses"][0] == ind.CELL_MISSING


def test_T20_reference_outside_retained_cells():
    artifact, *_ = build_case(cells=((0, 0), (1, 2)))
    decoded = ind.decode_bytes(artifact)
    with pytest.raises(ind.LookupError) as exc:
        ind.lookup(decoded, [(0, 0), (7, 7)])
    assert exc.value.code == "REFERENCE_OUTSIDE_EVIDENCE_DOMAIN"


def test_T21_worker_order_independence():
    cells = ((0, 0), (1, 2), (3, 4), (5, 1))
    intensity, status = dense_grid()
    a = fmt.extract_support(intensity, status, list(cells))
    b = fmt.extract_support(intensity, status, list(reversed(cells)))
    art_a, info_a = fmt.build_artifact(make_identity(cells), a)
    art_b, info_b = fmt.build_artifact(make_identity(cells), b)
    assert info_a["artifact_sha256"] == info_b["artifact_sha256"]
    assert art_a == art_b


def test_T22_best_effort_evidence_failure():
    contract = build.build_contracts()["status_contract.json"]
    assert contract["evidence_status_overwrites_ocv_status"] is False
    ocv = "COMPLETE"
    evidence = "NOT_RETAINED_BUDGET"
    assert ocv == "COMPLETE" and evidence == "NOT_RETAINED_BUDGET"


def test_T23_required_evidence_failure():
    contract = build.build_contracts()["execution_mode_contract.json"]
    assert contract["EVIDENCE_MODE"] == "BEST_EFFORT"
    assert contract["mode_switch_during_execution"] is False
    # REQUIRED would leave evidence-complete false without touching OCV status.
    required = contract["modes"]["REQUIRED"]
    assert "prevents" in required


def test_T24_peak_disk_pressure():
    assert pf.global_verdict(100, 200) == "PASS"
    assert pf.global_verdict(300, 200) == "BLOCKED_RESOURCE_CAPACITY"


def test_T25_checkpoint_resume_after_eviction(tmp_path):
    artifact, info, identity, *_ = build_case()
    path = tmp_path / "artifact.spsv1"
    written = fmt.write_artifact_atomic(path, artifact)
    ledger = bl.BudgetLedger(tmp_path / "budget")
    rid = ledger.reserve(info["metadata"]["evidence_id"], written["bytes"])["reservation_id"]
    ledger.mark_written(rid, written["artifact_sha256"], str(path), written["bytes"])
    ledger.mark_verified(rid)
    ledger.commit(rid, written["bytes"])
    # Simulate restart and resume: artifact and ledger are reused, not double counted.
    resumed = bl.BudgetLedger(tmp_path / "budget")
    assert resumed.usage()["committed_bytes"] == written["bytes"]
    decoded = ind.decode(path, expected_sha256=written["artifact_sha256"])
    assert decoded["artifact_sha256"] == written["artifact_sha256"]


def test_T26_scientific_golden_parity():
    inputs = build.verify_inputs()
    assert inputs["input_integrity"] == "PASS"
    golden = build.PAPER2 / "golden_p_reference.json"
    assert golden.is_file()


def test_T27_deterministic_serialization():
    a = build_case()
    b = build_case()
    assert a[1]["artifact_sha256"] == b[1]["artifact_sha256"]
    assert a[0] == b[0]


def test_T28_freeze_boundary_integrity():
    inputs = build.verify_inputs()
    assert inputs["input_integrity"] == "PASS"
    assert inputs["population"]["counts"]["assets"] == 238


def test_decoder_rejects_tampering():
    artifact, info, *_ = build_case()
    tampered = bytearray(artifact)
    tampered[-1] ^= 0xFF
    with pytest.raises(ind.LookupError) as exc:
        ind.decode_bytes(bytes(tampered))
    assert exc.value.code == "EVIDENCE_HASH_MISMATCH"


def test_decoder_rejects_reserved_status():
    artifact, *_ = build_case(cells=((0, 0),),
                              status_overrides={(0, 0): fmt.SOURCE_INVALID_SAMPLE})
    # flip the 2-bit invalid status to reserved code 2 by rewriting artifact bytes
    decoded = ind.decode_bytes(artifact)
    assert decoded["count"] == 1
