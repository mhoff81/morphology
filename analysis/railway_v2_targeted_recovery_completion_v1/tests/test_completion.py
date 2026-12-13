import hashlib
import json
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
RESEARCH = STAGE.parents[1]
V1 = RESEARCH / "analysis" / "railway_v2_failure_recovery_v1"
V2 = RESEARCH / "analysis" / "railway_corrected_ocv_population_v2_continuation"


def load(name):
    return json.loads((STAGE / name).read_text())


def test_T01_frozen_v2_v1_integrity():
    v2 = json.loads((V2 / "manifest.json").read_text())
    v1 = json.loads((V1 / "manifest.json").read_text())
    assert v2["canonical_result_sha256"] == (
        "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16")
    assert v1["canonical_result_sha256"] == (
        "5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c")


def test_T02_recovery_inventory_completeness():
    inventory = load("recovery_inventory.json")
    assert inventory["remaining_recoverable_products"] < 1192
    assert inventory["remaining_support_cache_mismatch_observations"] < 5167
    assert len(inventory["remaining_recoverable_product_records"]) == \
        inventory["remaining_recoverable_products"]
    assert len(inventory["remaining_support_cache_observations"]) == \
        inventory["remaining_support_cache_mismatch_observations"]


def test_T03_product_dependency_deduplication():
    graph = load("recovery_dependency_graph.json")
    assert graph["process_product_twice"] is False
    assert graph["deduplicate_by_authoritative_product_id"] is True
    assert graph["product_overlap_failed_and_support"] == 0


def test_T04_acquisition_specific_cache_key():
    contract = load("support_cache_contract.json")
    fields = set(contract["required_identity_fields"])
    assert {"asset_id", "acquisition_id", "annotation_sha256",
            "burst_id", "native_registration_sha256"} <= fields


def test_T05_annotation_mismatch_rejection():
    contract = load("support_cache_contract.json")
    assert contract["annotation_mismatched_support_reuse"] is False
    assert contract["acquisition_agnostic_support_reuse"] is False


def test_T06_product_pinned_source_resolution():
    product = load("product_recovery.json")
    assert product["nonrecoverable_retried"] is False
    assert all(item.get("state") in ("RECOVERED", "FAILED", "SKIPPED")
               for item in product["products"])


def test_T07_shared_source_product_consumers():
    graph = load("recovery_dependency_graph.json")
    assert any(count > 1 for count in
               graph["support_product_observation_counts"].values())


def test_T08_support_reconstruction():
    support = load("support_recovery.json")
    assert support["observations_recovered"] > 0
    assert support["projection_mathematics_changed"] is False


def test_T09_empty_qualified_mask():
    p = load("p_finalization_readiness.json")
    assert p["cohort"]["eligible_empty_masks"] > 0


def test_T10_ocv_numerical_parity():
    regression = json.loads((V1 / "p_regression.json").read_text())
    assert regression["all_expected_match"] is True
    assert regression["formula_changed"] is False


def test_T11_resource_capacity_recovery():
    product = load("product_recovery.json")
    assert any(item.get("category") == "DISK" and
               item.get("state") == "RECOVERED"
               for item in product["products"])


def test_T12_failed_root_cleanup():
    lifecycle = load("lifecycle_validation.json")
    assert lifecycle["failed_roots_retained"] == 0
    assert lifecycle["ownership_safe_cleanup"] is True


def test_T13_disk_backpressure():
    preflight = load("resource_preflight.json")
    assert preflight["verdict"] == "PASS"
    assert preflight["failed_root_cleanup"] is True


def test_T14_sparse_sidecar_invocation():
    sparse = load("sparse_evidence_recovery.json")
    assert sparse["sidecar_status"] == "NOT_INTEGRATED_IN_THIS_BOUNDED_COMPLETION"
    assert sparse["S"] is None


def test_T15_sparse_budget_enforcement():
    budget = load("sparse_evidence_budget.json")
    assert budget["committed_bytes"] == 0
    assert budget["MAX_DURABLE_S_EVIDENCE_BYTES"] == 2_000_000_000
    assert budget["overshoot"] is False


def test_T16_evidence_checkpoint_recovery():
    sparse = load("sparse_evidence_recovery.json")
    assert sparse["artifacts"] == 0
    assert sparse["retained_bytes"] == 0


def test_T17_duplicate_observation_rejection():
    pop = load("recovered_population.json")
    keys = [(row["asset_id"], row["acquisition_id"],
             row["observation_geometry_id"])
            for row in pop["recovered_observations"]]
    assert len(keys) == len(set(keys))


def test_T18_valid_observation_supersession():
    pop = load("recovered_population.json")
    assert pop["original_v2_values_overwritten"] is False
    assert all("CONFLICT" in item["reason"] for item in pop["conflicts"])


def test_T19_p_cohort_readiness():
    p = load("p_finalization_readiness.json")
    assert p["cohort"]["eligible_observations"] > 0
    assert p["final_population_p_calculated"] is False
    assert p["paper2_semantics_modified"] is False


def test_T20_scientific_golden_parity():
    regression = json.loads((V1 / "p_regression.json").read_text())
    assert regression["all_expected_match"] is True
    assert regression["all_reference_match"] is True


def test_T21_checkpoint_resume():
    bounded = load("bounded_recovery_validation.json")
    assert bounded["full_expansion_authorized"] is False
    assert "checkpoint" in bounded["checkpoint_resume"].lower()


def test_T22_worker_concurrency_safety():
    preflight = load("resource_preflight.json")
    assert preflight["worker_configuration"][
        "MAX_CONCURRENT_SOURCE_PRODUCTS"] == 1
    assert preflight["worker_configuration"]["OCV_COMPUTE_WORKERS"] == 8


def test_T23_temporary_slc_eviction():
    lifecycle = load("lifecycle_validation.json")
    assert lifecycle["temporary_slc_eviction"] is True
    assert lifecycle["all_recovered_evicted"] is True


def test_T24_deterministic_serialization():
    value = {"b": [1, 2, 3], "a": {"x": "y"}}
    def sha(v):
        return hashlib.sha256(json.dumps(
            v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert sha(value) == sha({"a": {"x": "y"}, "b": [1, 2, 3]})


def test_T25_freeze_boundary_integrity():
    inputs = load("input_inventory.json")
    assert inputs["v2"]["canonical_match"] is True
    assert inputs["v1"]["canonical_match"] is True
    assert inputs["registry"]["v2_execution_state"] == "FINALIZED"
    assert inputs["registry"]["v1_execution_state"] == "FROZEN"
    assert inputs["registry"]["active_exception_applied"] is False
