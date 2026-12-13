import hashlib
import json
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
RESEARCH = STAGE.parents[1]
V2 = RESEARCH / "analysis" / "railway_corrected_ocv_population_v2_continuation"
PRIV = Path("/home/projects/railway_v2_failure_recovery_v1_private")


def load(name):
    return json.loads((STAGE / name).read_text())


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def test_T01_final_v2_integrity():
    manifest = json.loads((V2 / "manifest.json").read_text())
    validation = json.loads((V2 / "validation.json").read_text())
    assert manifest["canonical_result_sha256"] == (
        "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16")
    assert validation["final_status"] == \
        "DONE_CORRECTED_POPULATION_WITH_LIMITATIONS"


def test_T02_complete_failure_accounting():
    inventory = load("failure_inventory.json")
    assert inventory["terminal_failed_products"] == 1221
    assert len(inventory["products"]) == 1221


def test_T03_transient_vs_deterministic():
    taxonomy = load("failure_taxonomy.json")
    assert taxonomy["taxonomy_counts"].get("RESOURCE_LIMIT_EXCEEDED") == 1111
    assert taxonomy["cause_class_counts"].get(
        "TRANSIENT_OPERATIONAL_FAILURE", 0) >= 1080


def test_T04_source_identity_mismatch():
    taxonomy = load("failure_taxonomy.json")
    assert taxonomy["taxonomy_counts"].get("SOURCE_IDENTITY_MISMATCH") == 16


def test_T05_product_pinned_source_selection():
    access = load("source_access_validation.json")
    assert access["product_pinned_resolution"] is True
    assert access["substitute_product_with_same_burst"] is False


def test_T06_annotation_mismatch_support_defect():
    support = load("support_failure_analysis.json")
    assert support["v2_support_acquisition_mismatch"] == 5178
    assert "supportKey" in support["root_cause"]["code"][0]
    assert support["probe_before"]["ocv"] == 0
    assert support["probe_after"]["ocv"] == 6


def test_T07_burst_resolution_failure():
    inventory = load("failure_inventory.json")
    identity = [item for item in inventory["products"]
                if item["failure_category"] == "SOURCE_IDENTITY_MISMATCH"]
    assert len(identity) == 16
    assert all("burst" in item["failure_message"] or
               "SOURCE_IDENTITY_MISMATCH" in item["failure_message"]
               for item in identity)


def test_T08_incomplete_support():
    ocv = load("ocv_availability_analysis.json")
    assert ocv["incomplete_support"] == 2045


def test_T09_empty_qualified_mask():
    ocv = load("ocv_availability_analysis.json")
    assert ocv["empty_qualified_masks"] == 1893


def test_T10_mask_not_attempted():
    ocv = load("ocv_availability_analysis.json")
    assert ocv["support_acquisition_mismatch"] == 5178
    assert ocv["support_not_attempted"] == 1387


def test_T11_corrected_ocv_availability():
    ocv = load("ocv_availability_analysis.json")
    assert ocv["ocv_computed"] == 1827
    assert ocv["ocv_computation_failures"] == 0


def test_T12_p_series_grouping_recovery():
    p_zero = load("p_zero_root_cause.json")
    assert p_zero["v2_strict_grouping"]["groups_with_ge2"] == 0
    assert p_zero["recovered_p_series"] > 0


def test_T13_paper2_denominator_and_golden():
    regression = load("p_regression.json")
    assert regression["all_expected_match"] is True
    assert regression["all_reference_match"] is True


def test_T14_eligible_empty_mask_date():
    p_zero = load("p_zero_root_cause.json")
    assert p_zero["corrected_pilot_grouping"][
        "empty_observations_in_denominator"] > 0


def test_T15_p_dependency_barrier():
    series = load("results/recovered_p_series.json")["series"]
    assert any(item["n_used"] < 2 and item["status"] == "NOT_ASSESSABLE"
               for item in series)
    assert any(item["n_used"] >= 2 and item["status"] == "ASSESSABLE"
               for item in series)


def test_T16_sparse_sidecar_invocation():
    s = load("s_evidence_root_cause.json")
    assert s["cause"] == "SIDECAR_NOT_INVOKED"
    assert s["S"] is None and s["S_STATUS"] == "NOT_ASSESSABLE"


def test_T17_sparse_evidence_budget():
    s = load("s_evidence_root_cause.json")
    assert s["budget_bytes"] <= s["MAX_DURABLE_S_EVIDENCE_BYTES"] == 2_000_000_000


def test_T18_evidence_checkpoint_recovery():
    s = load("s_evidence_root_cause.json")
    assert s["recovered"] is False
    assert s["v2_sparse_evidence_artifacts"] == 0


def test_T19_duplicate_recovered_observation():
    merge = load("recovered_population.json")
    keys = [(row["asset_id"], row["acquisition_id"],
             row["observation_geometry_id"])
            for row in merge["recovered_observations"]]
    assert len(keys) == len(set(keys))


def test_T20_conflicting_recovered_observation():
    merge = load("recovered_population.json")
    assert all("conflict" in item["reason"].lower()
               for item in merge["conflicts"])
    assert merge["original_v2_values_overwritten"] is False


def test_T21_selective_recovery_plan():
    plan = load("targeted_recovery_plan.json")
    assert plan["recoverable_products"] < 2380
    assert plan["selected_batch_products"] < plan["recoverable_products"]
    assert plan["reprocess_all_2380_automatically"] is False


def test_T22_worker_concurrency_safety():
    resource = load("resource_preflight.json")
    assert resource["worker_configuration"]["MAX_CONCURRENT_SOURCE_PRODUCTS"] == 1
    assert resource["worker_configuration"]["OCV_COMPUTE_WORKERS"] == 8


def test_T23_temporary_slc_eviction():
    batch = load("recovery_execution.json")["bounded_batch"]
    for item in batch.get("products", []):
        if item.get("state") == "RECOVERED":
            assert item.get("slc_bytes_after_eviction") == 0


def test_T24_scientific_golden_parity():
    regression = load("p_regression.json")
    assert regression["all_expected_match"] is True
    assert regression["all_reference_match"] is True
    assert regression["formula_changed"] is False


def test_T25_deterministic_serialization():
    value = {"b": [1, 2, 3], "a": {"x": "y"}}
    assert sha(value) == sha({"a": {"x": "y"}, "b": [1, 2, 3]})


def test_T26_freeze_boundary_integrity():
    inputs = load("input_inventory.json")
    assert inputs["v2"]["canonical_result_sha256"] == (
        "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16")
    assert inputs["registry"]["v2_execution_state"] == "FINALIZED"
    assert inputs["registry"]["active_exception_applied"] is False
