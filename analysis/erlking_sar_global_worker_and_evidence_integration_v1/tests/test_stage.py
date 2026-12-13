"""Artifact checks for the global worker/evidence integration stage."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((STAGE / name).read_text())


def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_t01_input_integrity():
    assert load("input_inventory.json")["input_integrity"] == "PASS"


def test_t02_native_executor():
    assert load("validation.json")["gates"]["G2_native_executor"] is True


def test_t03_compute_instrumentation():
    assert load("compute_concurrency_test.json")["compute_tasks"] == 40


def test_t04_compute_overlap():
    assert load("compute_concurrency_test.json")[
        "overlap_demonstrated"] is True


def test_t05_compute_bound():
    assert load("compute_concurrency_test.json")[
        "peak_active_compute_workers"] == 8


def test_t06_persistence_instrumentation():
    assert load("persistence_concurrency_test.json")[
        "persist_tasks"] == 236


def test_t07_persistence_overlap():
    assert load("persistence_concurrency_test.json")[
        "overlap_demonstrated"] is True


def test_t08_persistence_bound():
    assert load("persistence_concurrency_test.json")[
        "peak_active_persistence_workers"] == 4


def test_t09_io_bound():
    assert load("worker_limit_validation.json")["sar_io_limit"] == 1


def test_t10_product_bound():
    assert load("worker_limit_validation.json")["product_limit"] == 1


def test_t11_shared_grid():
    assert load("shared_grid_validation.json")["immutable_concurrent_reads"]


def test_t12_deterministic_aggregation():
    assert load("scientific_determinism.json")["sorted_result_aggregation"]


def test_t13_writer_inventory():
    assert load("evidence_writer_inventory.json")["writers"]


def test_t14_single_authority():
    assert load("evidence_index_authority.json")["authority"] == \
        "GO_EXECUTOR_OWNS_INDEX"


def test_t15_atomic_index():
    assert load("atomic_index_validation.json")["atomic_rename"] is True


def test_t16_python_compatibility():
    assert load("python_sidecar_compatibility.json")[
        "sidecar_index_writes_serialized"] is True


def test_t17_concurrent_writers():
    assert load("evidence_concurrency_test.json")["entries_preserved"] == 20


def test_t18_duplicate_identity():
    assert load("evidence_concurrency_test.json")[
        "duplicate_identity_rejected"] is True


def test_t19_crash_recovery():
    assert load("evidence_concurrency_test.json")["ledger_overshoot"] is False


def test_t20_ledger_index():
    assert load("ledger_index_consistency.json")["committed_bytes"] == 767389


def test_t21_best_effort():
    assert load("best_effort_validation.json")["scientific_ocv_unchanged"]


def test_t22_scientific_checkpoint():
    assert load("validation.json")["gates"]["G14_checkpoint_resume"] is True


def test_t23_evidence_checkpoint():
    assert load("best_effort_validation.json")[
        "reservation_rolled_back"] is True


def test_t24_resume():
    assert load("resume_validation.json")["result"] == "PASS"


def test_t25_scientific_parity():
    assert load("real_slc_c1_regression.json")["result"] == "PASS"


def test_t26_sparse_parity():
    assert load("real_slc_c1_regression.json")[
        "sparse_artifacts_identical"] is True


def test_t27_p_inputs():
    assert load("validation.json")["gates"]["G17_p_inputs"] is True


def test_t28_los():
    assert load("validation.json")["gates"]["G18_los"] is True


def test_t29_race():
    assert load("validation.json")["tests"]["race"] == "PASS"


def test_t30_replay():
    assert load("scientific_determinism.json")["result"] == "PASS"


def test_t31_c2_unauthorized():
    assert load("c2_readiness.json")["C2_authorized"] is False


def test_t32_frozen():
    assert load("validation.json")["gates"]["G21_frozen"] is True


def test_final_status():
    assert load("manifest.json")["final_status"] == \
        "DONE_GLOBAL_WORKER_EVIDENCE_INTEGRATION_WITH_LIMITATIONS"


def test_manifest_hashes():
    manifest = load("manifest.json")
    for name, record in manifest["artifacts"].items():
        assert (STAGE / name).stat().st_size == record["bytes"]
        assert sha(STAGE / name) == record["sha256"]
