import importlib.util
import json
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
CODE = STAGE / "code"
sys.path.insert(0, str(CODE))
spec = importlib.util.spec_from_file_location(
    "build_pretest", CODE / "build_pretest.py")
pretest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pretest)


def synthetic_item(**overrides):
    item = {
        "asset_id": "study-bridge:test",
        "geometry_version_id": "temp:geometry/0",
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "acquisition_id": "acq:test",
        "acquisition_time": "2026-01-01T00:00:00Z",
        "orbit_direction": "ASCENDING",
        "relative_orbit": "1",
        "subswath": "IW1",
        "polarization": "VV",
        "geometry_sha256": "a" * 64,
        "support_status": "ACCEPTED",
        "support_cell_count": 4,
        "support_sha256": "b" * 64,
        "mask_status": "AVAILABLE",
        "mask_cell_count": 2,
        "mask_sha256": "c" * 64,
        "n_masked": 2,
        "Gamma2": 0.9,
        "D": 1.0,
        "F": 1,
        "A": 2,
        "S": 0.5,
        "OCV_status": "AVAILABLE",
        "OCV_sha256": "d" * 64,
        "reproduction": {"A_pass": True, "D_pass": True, "F_pass": True,
                         "gamma2_pass": True},
        "window_specification_sha256": "e" * 64,
    }
    item.update(overrides)
    return item


def test_T01_completed_valid_observation():
    row = pretest.normalize_observation(
        synthetic_item(), "product", {"retrieved_source_sha256": "1" * 64},
        "a" * 64)
    assert row["OCV_COMPUTATION_STATUS"] == "COMPUTED"
    assert row["COMPUTATIONAL_VALIDITY"] == "PASS"
    assert row["GEOMETRIC_ASSET_ASSOCIATION"] == "PASS"
    assert row["S"] is None and row["P"] is None


def test_T02_processing_pending_classification():
    pop = {"acquisitions": [{
        "AssetID": "study-bridge:test", "AcquisitionID": "acq:test",
        "ObservationGeometryID": "track:ASCENDING:1:IW1",
        "source_product_id": "product", "polarization": "VV",
        "subswath": "IW1",
    }]}
    accounting = pretest.build_population_accounting(pop, {
        "included_product_ids": [], "included_failure_product_ids": [],
        "failure_artifacts": {}, "observations": [],
    })
    assert accounting["observations"][0]["classification"] == \
        "PROCESSING_PENDING"


def test_T03_no_qualified_echo():
    row = pretest.normalize_observation(
        synthetic_item(mask_status="NO_QUALIFIED_ECHO",
                       OCV_status="NOT_AVAILABLE", mask_sha256=None,
                       A=None, D=None, F=None, Gamma2=None),
        "product", {}, "a" * 64)
    assert row["OCV_COMPUTATION_STATUS"] == "NOT_ASSESSABLE_EMPTY_MASK"
    assert row["S"] is None


def test_T04_incomplete_support():
    row = pretest.normalize_observation(
        synthetic_item(support_status="INCOMPLETE_MEASUREMENT_SUPPORT",
                       mask_status="INCOMPLETE_MEASUREMENT_SUPPORT",
                       OCV_status="NOT_ASSESSABLE", A=None, D=None, F=None,
                       Gamma2=None),
        "product", {}, "a" * 64)
    assert row["OCV_COMPUTATION_STATUS"] == \
        "NOT_ASSESSABLE_INCOMPLETE_SUPPORT"


def test_T05_terminal_source_failure_accounting():
    pop = {"acquisitions": [{
        "AssetID": "study-bridge:test", "AcquisitionID": "acq:test",
        "ObservationGeometryID": "track:ASCENDING:1:IW1",
        "source_product_id": "product", "polarization": "VV",
        "subswath": "IW1",
    }]}
    accounting = pretest.build_population_accounting(pop, {
        "included_product_ids": [], "included_failure_product_ids": ["product"],
        "failure_artifacts": {"product": {"failure_code": "SOURCE_UNAVAILABLE"}},
        "observations": [],
    })
    assert accounting["observations"][0]["classification"] == \
        "COMPLETED_TERMINAL_FAILURE"


def test_T06_missing_railway_s_is_not_zero():
    row = pretest.normalize_observation(
        synthetic_item(), "product", {}, "a" * 64)
    assert row["S"] is None
    assert row["S_STATUS"] == "NOT_ASSESSABLE"
    assert row["S_REASON"] == "REFERENCE_GEOMETRY_NOT_ESTABLISHED"


def test_T07_T08_p_series_pending():
    snapshot = {"observations": [
        pretest.normalize_observation(synthetic_item(), "product", {}, "a" * 64),
        pretest.normalize_observation(
            synthetic_item(acquisition_id="acq:test2",
                           acquisition_time="2026-02-01T00:00:00Z"),
            "product", {}, "a" * 64),
    ]}
    ready = pretest.build_p_series_readiness({}, snapshot)
    assert ready["P_status"] == "PENDING_FINALIZATION"
    assert ready["P_recomputed"] is False
    assert ready["zero_assessable_P_series_means_absence_of_persistence"] is False


def test_T09_repeated_observations_one_asset():
    snapshot = {"observations": [
        pretest.normalize_observation(synthetic_item(), "product", {}, "a" * 64),
        pretest.normalize_observation(
            synthetic_item(acquisition_id="acq:test2"), "product", {}, "a" * 64),
    ]}
    pop = pretest.load_population()
    r2 = pretest.build_r2(pop, snapshot)
    assert r2["asset_level_grouping"]["observations_treated_as_independent_bridges"] is False
    assert r2["asset_level_grouping"]["max_observations_per_asset"] >= 2


def test_T10_six_morphology_classes():
    pop = pretest.load_population()
    snapshot = {"observations": []}
    r2 = pretest.build_r2(pop, snapshot)
    assert r2["six_class_taxonomy_present"] is True
    assert len(r2["morphology_classes"]) == 6


def test_T11_length_morphology_confounding_verified():
    pop = pretest.load_population()
    r3 = pretest.build_r3(pop, {"observations": []})
    assert r3["phase_a_confounding"]["eta_squared_log_length"] is not None
    assert abs(r3["phase_a_confounding"]["eta_squared_log_length"] -
               0.5404758753513957) < 1e-12
    assert r3["phase_a_confounding"]["reported_rounded"] == 0.54


def test_T12_missing_orbit_covariate_detected():
    pop = pretest.load_population()
    r3 = pretest.build_r3(pop, {"observations": []})
    assert "missing_orbit_assets" in r3["design_diagnostics"]


def test_T13_T14_temporal_series_and_duplicates():
    item = pretest.normalize_observation(
        synthetic_item(), "product", {}, "a" * 64)
    accounting = {"observations": [{
        "asset_id": item["asset_id"], "acquisition_id": item["acquisition_id"],
        "observation_geometry_id": item["observation_geometry_id"],
        "classification": "COMPLETED_VALID",
    }]}
    pop = {"acquisitions": [{
        "AssetID": item["asset_id"], "AcquisitionID": item["acquisition_id"],
        "ObservationGeometryID": item["observation_geometry_id"],
        "subswath": "IW1", "polarization": "VV",
        "orbit_direction": "ASCENDING", "relative_orbit": "1",
    }]}
    r4 = pretest.build_r4(pop, accounting, {"observations": [item, item]})
    assert isinstance(r4["series_counts"], dict)
    assert r4["duplicate_acquisition_ids"] >= 1
    assert r4["partial_snapshot_treated_as_complete_history"] is False


def test_T15_unresolved_source_product():
    pop = {"acquisitions": [{
        "AssetID": "study-bridge:test", "AcquisitionID": "acq:test",
        "ObservationGeometryID": "track:ASCENDING:1:IW1",
        "source_product_id": "", "polarization": "", "subswath": "",
    }]}
    accounting = pretest.build_population_accounting(pop, {
        "included_product_ids": [], "included_failure_product_ids": [],
        "failure_artifacts": {}, "observations": [],
    })
    assert accounting["observations"][0]["classification"] == "SOURCE_UNRESOLVED"


def test_T16_T17_snapshot_mutation_and_duplicate_detection(tmp_path):
    record = {"a": 1, "b": 2}
    path = tmp_path / "cp.json"
    body = dict(record)
    body["checkpoint_sha256"] = pretest.sha256_json(record)
    path.write_text(json.dumps(body))
    ok, _ = pretest.verify_checkpoint(path)
    assert ok
    body["a"] = 3
    path.write_text(json.dumps(body))
    ok, _ = pretest.verify_checkpoint(path)
    assert not ok
    snapshot = {
        "observations": [{"observation_id": "x"}],
        "included_product_ids": ["p"],
        "included_failure_product_ids": [],
        "mutation_excluded_products": [],
        "scientific_contract_versions": [pretest.SCIENTIFIC_CONTRACT],
        "membership_sha256": "0" * 64,
        "excluded_products": [],
    }
    validation = pretest.snapshot_validation(snapshot)
    assert validation["checks"]["no_duplicate_observations"] is True


def test_T18_deterministic_serialization():
    value = {"b": [1, 2, 3], "a": {"x": "y"}}
    assert pretest.sha256_json(value) == pretest.sha256_json(
        {"a": {"x": "y"}, "b": [1, 2, 3]})
    assert pretest.sha256_json(value) != pretest.sha256_json(
        {"a": {"x": "y"}, "b": [1, 2, 4]})
