"""Artifact checks for the native materializer extraction stage."""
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


def test_t02_module_boundary():
    assert load("module_integration_decision.json")["selected"] == "OPTION_C"


def test_t03_native_library():
    assert load("native_materializer_contract.json")["result"] == "PASS"


def test_t04_no_child_materializer():
    data = load("native_execution_validation.json")
    assert data["NATIVE_MATERIALIZER_ACTIVE"] is True
    assert data["CHILD_PROCESS_MATERIALIZER"] is False


def test_t05_legacy_cli():
    assert load("legacy_cli_compatibility.json")["result"].startswith("PASS")


def test_t06_compute_hot_path():
    data = load("compute_hot_path_validation.json")
    assert data["compute_tasks"] == 40
    assert data["compute_peak_active"] <= 8


def test_t07_persistence_hot_path():
    data = load("persistence_hot_path_validation.json")
    assert data["persist_tasks"] == 236
    assert data["persist_peak_active"] <= 4


def test_t08_io_bound():
    assert load("sar_io_integration.json")["workers"] == 1


def test_t09_ownership():
    assert load("product_ownership_validation.json")["result"] == "PASS"


def test_t10_lease_fencing():
    assert load("product_ownership_validation.json")["fencing"] is True


def test_t11_source_identity():
    assert load("sar_io_integration.json")["product_pinned"] is True


def test_t12_support_isolation():
    assert load("support_identity_validation.json")[
        "annotation_mismatch_reuse"] is False


def test_t13_grid_lifetime():
    assert load("grid_lifetime_validation.json")["complex128"] is True


def test_t14_barrier():
    assert load("consumer_barrier_validation.json")[
        "terminal_consumers_required"] is True


def test_t15_sparse_capture():
    assert load("sparse_integration_validation.json")["artifacts"] == 34


def test_t16_index_atomicity():
    data = load("evidence_index_integration.json")
    assert data["go_atomic_index"] is True
    assert data["result"] == "PASS_WITH_LIMITATION"


def test_t17_python_go_index():
    assert load("evidence_index_integration.json")[
        "python_sidecar_serialized_by_go_lock"] is True


def test_t18_shared_budget():
    assert load("evidence_ledger_validation.json")["shared_ledger"] is True


def test_t19_scientific_checkpoint():
    assert load("scientific_checkpoint_validation.json")["result"] == "PASS"


def test_t20_evidence_checkpoint():
    assert load("evidence_checkpoint_validation.json")["result"] == "PASS"


def test_t21_eviction():
    assert load("consumer_barrier_validation.json")[
        "active_source_evicted"] is False


def test_t22_failed_root():
    assert load("failure_isolation.json")["ownership_released"] is True


def test_t23_failure_isolation():
    assert load("failure_isolation.json")["typed_failures"] is True


def test_t24_cancellation():
    assert load("resume_validation.json")["result"] == "PASS"


def test_t25_resume():
    assert load("resume_validation.json")["result"] == "PASS"


def test_t26_ocv_parity():
    assert load("scientific_regression.json")["result"] == "PASS"


def test_t27_byte_parity():
    data = load("canonical_byte_parity.json")
    assert data["artifact_files"] == 170
    assert data["sparse_artifacts"] == 34
    assert data["result"] == "PASS"


def test_t28_p_inputs():
    assert load("validation.json")["gates"]["G16_p_inputs"] is True


def test_t29_los():
    assert load("los_compatibility.json")["result"] == "PASS"


def test_t30_determinism():
    assert load("determinism_report.json")["result"] == "PASS"


def test_t31_c2_unauthorized():
    assert load("concurrency_architecture_validation.json")[
        "C2_authorized"] is False


def test_t32_frozen():
    assert load("validation.json")["gates"]["G20_frozen"] is True


def test_final_status():
    assert load("manifest.json")["final_status"] == \
        "DONE_NATIVE_MATERIALIZER_EXTRACTION_WITH_LIMITATIONS"


def test_manifest_hashes():
    manifest = load("manifest.json")
    for name, record in manifest["artifacts"].items():
        assert (STAGE / name).stat().st_size == record["bytes"]
        assert sha(STAGE / name) == record["sha256"]
