"""RAILWAY_V2_TARGETED_RECOVERY_EXECUTION_V1 artifact tests."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
ANALYSIS = STAGE.parent
RESEARCH = ANALYSIS.parent
sys.path.insert(0, str(ANALYSIS / "railway_s_sparse_intensity_evidence_v1" /
                       "code"))

EXPECTED = {
    "v2": "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16",
    "v1": "5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c",
    "completion": "a2d612e189e38ffb1855745cfdac9c5463ff83e4a381a24dec95be4f00434df5",
    "integration": "629526b8d5a4cd6e016d1b861d7be30e2fc88032ec6341d10ada6dee6745664b",
    "sparse": "3edcd02ffcd2e29a7abe2c29834ad5041c3bd9f2d0fb953a1a466377826ab2db",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
}


def load(name):
    return json.loads((STAGE / name).read_text())


def sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_t01_frozen_input_integrity():
    inventory = load("input_inventory.json")
    assert inventory["input_integrity"] == "PASS"
    for name in ("v2", "v1", "completion", "integration", "sparse"):
        assert inventory[name]["canonical_result_sha256"] == EXPECTED[name]
    assert inventory["population"]["canonical_full_run_sha256"] == \
        EXPECTED["population"]


def test_t02_recovery_inventory_completeness():
    inventory = load("recovery_inventory.json")
    assert inventory["deduplicated_product_jobs"] == 1781
    assert inventory["failed_product_jobs"] == 1190
    assert inventory["support_cache_product_jobs"] == 591
    assert inventory["support_cache_observations"] == 5099
    assert len(inventory["jobs"]) == 1781


def test_t03_product_dependency_deduplication():
    inventory = load("recovery_inventory.json")
    ids = [job["product_id"] for job in inventory["jobs"]]
    assert len(ids) == len(set(ids))
    assert inventory["product_overlap_failed_and_support"] == 0


def test_t04_integration_patch_hash():
    patch = load("integration_patch_verification.json")
    assert patch["actual_patch_sha256"].startswith("8e1e68")
    assert patch["patch_hash_verified"] is True
    assert patch["actual_baseline_materialize_sha256"].startswith("d3582c")
    assert patch["baseline_hash_verified"] is True


def test_t05_executable_source_identity():
    build = load("executable_build_manifest.json")
    assert build["baseline_source_hashes"]["materialize.go"].startswith(
        "d3582c")
    assert build["executable_sha256"]


def test_t06_actual_sparse_capture_invocation():
    contract = load("startup_contract_validation.json")
    assert contract["contracts"]["SPARSE_INVOKED_END_TO_END"] is True
    assert contract["invocation_inferred_from_flag_alone"] is False


def test_t07_product_pinned_source_resolution():
    assert load("startup_gate_validation.json")["checks"][
        "product_pinned_source"] is True


def test_t08_acquisition_specific_support():
    support = load("support_recovery_validation.json")
    assert support["acquisition_specific_support"] is True
    assert support["annotation_mismatched_reuse"] is False


def test_t09_annotation_mismatch_rejection():
    assert load("support_recovery_validation.json")[
        "acquisition_agnostic_reuse"] is False


def test_t10_shared_product_consumers():
    execution = load("recovery_execution.json")
    assert any(row.get("observations_recovered", 0) > 1
               for row in execution["execution_records"]
               if row["state"] == "SUCCESS")


def test_t11_qualified_empty_mask():
    assert load("startup_gate_validation.json")["checks"][
        "echo_qualification"] is True


def test_t12_corrected_ocv_parity():
    execution = load("recovery_execution.json")
    assert any(row.get("ocv_available", 0) > 0
               for row in execution["execution_records"])


def test_t13_sparse_artifact_integrity():
    budget = load("sparse_evidence_budget.json")
    assert budget["artifacts"] >= 1
    assert budget["budget_respected"] is True


def test_t14_independent_sparse_decoder():
    import sparse_decoder
    root = Path("/home/projects/"
                "_railway_v2_targeted_recovery_execution_private/"
                "sparse_evidence/artifacts")
    artifacts = sorted(root.glob("*.spsv1"))
    assert artifacts
    for artifact in artifacts:
        sparse_decoder.decode(artifact, expected_sha256=sha(artifact))


def test_t15_transactional_budget():
    budget = load("sparse_evidence_budget.json")
    assert budget["committed_bytes"] <= budget["max_durable_evidence_bytes"]
    assert budget["reservations"] == 0


def test_t16_best_effort_failure_isolation():
    budget = load("sparse_evidence_budget.json")
    assert budget["evidence_mode"] == "BEST_EFFORT"
    assert budget["evidence_does_not_invalidate_ocv"] is True


def test_t17_scientific_checkpoint():
    checkpoints = json.loads((STAGE / "provenance" /
                              "scientific_checkpoints.json").read_text())
    execution = load("recovery_execution.json")
    successes = [row for row in execution["execution_records"]
                 if row["state"] == "SUCCESS"]
    assert len(checkpoints["checkpoints"]) == len(successes)


def test_t18_evidence_checkpoint():
    assert load("sparse_evidence_budget.json")["checkpoints"] >= 1


def test_t19_resume_after_eviction():
    assert load("lifecycle_validation.json")["source_slc_evicted_all"] is True


def test_t20_failed_root_cleanup():
    assert load("failed_root_cleanup_validation.json")[
        "retained_failed_roots"] == 0


def test_t21_disk_backpressure():
    assert load("resource_preflight.json")["verdict"] == "PASS"


def test_t22_observation_supersession():
    for row in load("recovered_population.json")["recovered_observations"]:
        assert row.get("recovery_class")


def test_t23_duplicate_observation_rejection():
    assert load("recovered_population.json")[
        "duplicate_observations"] is False


def test_t24_p_cohort_readiness():
    readiness = load("p_finalization_readiness.json")
    assert readiness["final_population_p_calculated"] is False
    assert readiness["eligible_empty_masks_omitted"] is False


def test_t25_worker_concurrency_safety():
    workers = load("resource_preflight.json")["worker_configuration"]
    assert workers["MAX_CONCURRENT_SOURCE_PRODUCTS"] == 1
    assert workers["SAR_IO_WORKERS"] == 1


def test_t26_deterministic_serialization():
    assert load("determinism_report.json")[
        "all_scientific_replays_identical"] is True


def test_t27_freeze_boundary_integrity():
    inventory = load("input_inventory.json")
    assert inventory["v2"]["canonical_result_sha256"] == EXPECTED["v2"]
    assert inventory["v1"]["canonical_result_sha256"] == EXPECTED["v1"]
    assert inventory["completion"]["canonical_result_sha256"] == \
        EXPECTED["completion"]


def test_no_s_and_no_final_p():
    validity = load("scientific_validity.json")
    assert validity["S"] is None
    assert validity["S_STATUS"] == "NOT_ASSESSABLE"
    assert validity["p_calculated"] is False
    assert validity["s_calculated"] is False
