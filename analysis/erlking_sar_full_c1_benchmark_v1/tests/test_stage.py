"""Artifact checks for the full twelve-product C1 benchmark stage."""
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
    assert load("input_inventory.json")["input_integrity"] == "PASS"


def test_t02_twelve_products():
    assert load("frozen_workload.json")["products"] == 12


def test_t03_workload_identity():
    assert load("frozen_workload.json")["product_set_unchanged"] is True


def test_t04_native_executor():
    assert load("execution_mode.json")["legacy_process_materializer"] is False


def test_t05_c1_admission():
    assert load("worker_configuration.json")[
        "MAX_CONCURRENT_SOURCE_PRODUCTS"] == 1


def test_t06_compute_bound():
    assert load("worker_utilization.json")["compute_peak_active"] <= 8


def test_t07_persistence_bound():
    assert load("worker_utilization.json")[
        "persistence_peak_active"] <= 4


def test_t08_io_bound():
    assert load("worker_utilization.json")["sar_io_limit"] == 1


def test_t09_source_identity():
    assert load("source_identity_validation.json")[
        "products_pinned"] == 12


def test_t10_annotation_identity():
    assert load("support_validation.json")[
        "annotation_mismatch_reuse"] is False


def test_t11_support_isolation():
    assert load("support_validation.json")["acquisition_specific"] is True


def test_t12_empty_mask():
    assert load("scientific_processing.json")["empty_masks"] > 0


def test_t13_ocv_parity():
    assert load("scientific_regression.json")[
        "scientific_result_identical"] is True


def test_t14_sparse_parity():
    assert load("sparse_evidence_validation.json")[
        "artifact_bytes_identical_to_reference"] is True


def test_t15_go_evidence():
    assert load("sparse_evidence_validation.json")["go_authority"] is True


def test_t16_ledger():
    assert load("evidence_budget.json")["budget_bytes"] == 2_000_000_000


def test_t17_index():
    assert load("evidence_budget.json")["index_entries"] == \
        load("evidence_budget.json")["committed_entries"]


def test_t18_scientific_checkpoint():
    assert load("validation.json")["gates"]["G11_checkpoint_resume"] in (
        "PARTIAL", True)


def test_t19_evidence_checkpoint():
    assert load("sparse_evidence_validation.json")["checkpoints"] == 255


def test_t20_resume():
    assert load("resume_validation.json")["index_reconciled"] is True


def test_t21_eviction():
    assert all(p["source_evicted"] for p in
               load("product_lifecycle.json")["products"])


def test_t22_failed_root():
    assert load("execution_safety.json")["failed_roots_retained"] is False


def test_t23_memory():
    assert load("memory_safety.json")["oom"] is False


def test_t24_disk():
    assert load("disk_safety.json")["failed_root_accumulation"] is False


def test_t25_phase_timing():
    assert load("phase_timing.json")["result"] == "PARTIAL"


def test_t26_product_throughput():
    assert load("throughput.json")["products_per_hour"] > 0


def test_t27_observation_throughput():
    assert load("throughput.json")["observations"] == 314


def test_t28_failure_accounting():
    assert load("failure_accounting.json")["technical_failures"] == 0


def test_t29_p_inputs():
    assert load("p_los_compatibility.json")["p_inputs_unchanged"] is True


def test_t30_los():
    assert load("p_los_compatibility.json")["result"] == "PASS"


def test_t31_determinism():
    assert load("determinism_report.json")["result"] == "PASS"


def test_t32_c2_unauthorized():
    assert load("c2_approval_boundary.json")["C2_authorized"] is False


def test_t33_frozen():
    assert load("validation.json")["gates"]["G20_frozen"] is True


def test_manifest_hashes():
    manifest = load("manifest.json")
    for name, record in manifest["artifacts"].items():
        assert (STAGE / name).stat().st_size == record["bytes"]
        assert sha(STAGE / name) == record["sha256"]
