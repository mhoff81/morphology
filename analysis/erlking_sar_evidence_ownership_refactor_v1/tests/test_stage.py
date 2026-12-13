"""Artifact checks for the evidence ownership refactor stage."""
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


def test_t01_integrity():
    assert load("writer_inventory.json")["input_integrity"] == "PASS"


def test_t02_single_authority():
    assert load("ownership_contract.json")["python_index_writes"] is False


def test_t03_python_artifact_only():
    assert load("sidecar_contract.json")["writes_index"] is False


def test_t04_schema_validation():
    assert load("sidecar_result_validation.json")["result"] == "PASS"


def test_t05_path_traversal():
    assert load("sidecar_result_validation.json")[
        "path_traversal_rejected"] is True


def test_t06_symlink_escape():
    assert load("sidecar_result_validation.json")[
        "symlink_rejected"] is True


def test_t07_hash_verification():
    assert load("sidecar_result_validation.json")[
        "hash_mismatch_rejected"] is True


def test_t08_atomic_publication():
    assert load("evidence_commit_protocol.json")[
        "filesystem_atomicity_claimed"] is False


def test_t09_index_lock():
    assert load("index_authority_validation.json")["lock"] == "flock LOCK_EX"


def test_t10_index_atomic():
    assert load("index_authority_validation.json")["atomic_rename"] is True


def test_t11_ledger_reservation():
    assert load("ledger_validation.json")["reservations"] == 0


def test_t12_ledger_commit():
    assert load("ledger_validation.json")["committed_entries"] == 34


def test_t13_ledger_rollback():
    assert load("ledger_validation.json")["overshoot"] is False


def test_t14_lock_order():
    assert load("lock_order_validation.json")["circular_wait"] is False


def test_t15_duplicate_id():
    assert load("idempotency_validation.json")[
        "same_id_same_sha"] == "REUSE_EXISTING"


def test_t16_conflict_id():
    assert load("idempotency_validation.json")[
        "same_id_different_sha"] == "EVIDENCE_IDENTITY_CONFLICT"


def test_t17_crash_before_publication():
    assert load("crash_recovery_validation.json")["reconcile"] == "PASS"


def test_t18_crash_after_publication():
    assert load("crash_recovery_validation.json")[
        "lost_index_entry"] is False


def test_t19_crash_after_index():
    assert load("crash_recovery_validation.json")[
        "duplicate_evidence"] is False


def test_t20_crash_before_ledger():
    assert load("crash_recovery_validation.json")["leaked_budget"] is False


def test_t21_checkpoint_recovery():
    assert load("validation.json")["gates"]["G13_checkpoint_resume"] is True


def test_t22_cross_process():
    assert load("cross_process_validation.json")["lost_updates"] is False


def test_t23_best_effort():
    assert load("best_effort_validation.json")[
        "scientific_ocv_unchanged"] is True


def test_t24_scientific_parity():
    assert load("scientific_parity.json")["result"] == "PASS"


def test_t25_sparse_parity():
    assert load("scientific_parity.json")[
        "sparse_artifacts_identical"] is True


def test_t26_p_inputs():
    assert load("validation.json")["gates"]["G10_scientific_parity"] is True


def test_t27_los():
    assert load("validation.json")["tests"]["go_test"] == "PASS"


def test_t28_worker_parallelism():
    data = load("worker_regression.json")
    assert data["compute_peak"] > 1
    assert data["persistence_peak"] > 1


def test_t29_determinism():
    assert load("determinism_report.json")["result"] == "PASS"


def test_t30_frozen():
    assert load("validation.json")["gates"]["G15_frozen"] is True


def test_manifest_hashes():
    manifest = load("manifest.json")
    for name, record in manifest["artifacts"].items():
        assert (STAGE / name).stat().st_size == record["bytes"]
        assert sha(STAGE / name) == record["sha256"]
