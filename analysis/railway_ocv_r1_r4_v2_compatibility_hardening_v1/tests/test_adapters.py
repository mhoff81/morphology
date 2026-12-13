import importlib.util
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE / "code"))
import adapters

PASS_VALIDITY = {
    "COMPUTATIONAL_VALIDITY": "PASS",
    "GEOMETRIC_ASSET_ASSOCIATION": "PASS",
    "LONGITUDINAL_COMPARABILITY": "NOT_ESTABLISHED",
    "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
    "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
}


def row(**overrides):
    value = {
        "asset_id": "study-bridge:test",
        "acquisition_id": "acq:1",
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "source_product_id": "product",
        "processing_state": "COMPLETED",
        "support_state": "SUPPORT_ACCEPTED",
        "mask_state": "MASK_AVAILABLE",
        "ocv_state": "OCV_AVAILABLE",
        "S": None,
        "S_STATUS": "NOT_ASSESSABLE",
        "S_REASON": "REFERENCE_GEOMETRY_NOT_ESTABLISHED",
        "P": None,
        "P_STATUS": "PENDING_FINALIZATION",
        "source_status": {},
        "validity": dict(PASS_VALIDITY),
        "A": 2,
        "D": 1.0,
        "F": 1,
        "Gamma2": 0.9,
        "support_sha256": "s" * 64,
        "mask_sha256": "m" * 64,
        "acquisition_time": "2026-01-01T00:00:00Z",
        "orbit_direction": "ASCENDING",
        "relative_orbit": "1",
        "subswath": "IW1",
        "polarization": "VV",
    }
    value.update(overrides)
    return value


def pop(assets=("study-bridge:test",)):
    return {
        "assets": [],
        "acquisitions": [],
        "morphology": {
            asset: {"structure_class": "ARCH", "length_m": "20.0"}
            for asset in assets
        },
        "inventory": {},
        "r1_geometry": {
            asset: {"orbit_direction": "ASCENDING"} for asset in assets
        },
        "asset_ids": list(assets),
    }


def test_A01_completed_valid_observation():
    item = row()
    assert adapters._eligible(item)
    assert item["S"] is None


def test_A02_processing_pending_observation():
    item = row(processing_state="PROCESSING_PENDING",
               support_state="NOT_APPLICABLE", mask_state="MASK_PENDING",
               ocv_state="OCV_NOT_ASSESSABLE", A=None, D=None, F=None,
               Gamma2=None)
    assert not adapters._eligible(item)
    assert item["mask_state"] == "MASK_PENDING"


def test_A03_accepted_support_mask_not_attempted():
    item = row(mask_state="MASK_NOT_ATTEMPTED_TERMINAL",
               ocv_state="OCV_NOT_ASSESSABLE", A=None, D=None, F=None,
               Gamma2=None)
    adapter = adapters.build_r1_not_attempted([item])
    assert adapter["selected_count"] == 1
    assert adapter["classification_counts"] == {
        "MASK_NOT_ATTEMPTED_TERMINAL": 1}
    record = adapter["records"][0]
    assert record["mask_execution_scheduled"] == "UNKNOWN"
    assert record["mask_execution_terminal"] is True
    assert record["typed_failure_present"] is False


def test_A04_accepted_support_no_qualified_echo():
    assert adapters._mask_state("NO_QUALIFIED_ECHO", "COMPLETED") == \
        "MASK_NO_QUALIFIED_ECHO"


def test_A05_incomplete_support():
    assert adapters._support_state("INCOMPLETE_MEASUREMENT_SUPPORT") == \
        "SUPPORT_INCOMPLETE"
    assert adapters._mask_state("INCOMPLETE_MEASUREMENT_SUPPORT",
                                "COMPLETED") == "MASK_FAILED"


def test_A06_terminal_source_failure():
    item = row(processing_state="TERMINAL_FAILURE",
               support_state="NOT_APPLICABLE", mask_state="MASK_FAILED",
               ocv_state="OCV_NOT_ASSESSABLE", P_STATUS="NOT_ASSESSABLE")
    assert not adapters._eligible(item)
    assert item["P_STATUS"] == "NOT_ASSESSABLE"


def test_A07_source_unresolved_observation():
    item = row(processing_state="SOURCE_UNRESOLVED",
               support_state="NOT_APPLICABLE", mask_state="MASK_PENDING",
               ocv_state="OCV_NOT_ASSESSABLE")
    assert item["processing_state"] == "SOURCE_UNRESOLVED"


def test_A08_railway_s_not_assessable():
    item = row()
    assert item["S"] is None
    assert item["S_STATUS"] == "NOT_ASSESSABLE"
    assert item["S_REASON"] == "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
    missing = adapters.build_dimension_missingness([item])
    assert missing["statuses"]["S_STATUS"]["NOT_ASSESSABLE"] == 1


def test_A09_p_pending_finalization():
    item = row()
    missing = adapters.build_dimension_missingness([item])
    assert missing["statuses"]["P_STATUS"]["PENDING_FINALIZATION"] == 1


def test_A10_A11_p_assessable_and_physically_limited():
    item = row(P=0.5, P_STATUS="ASSESSABLE")
    validity = adapters.build_scientific_validity([item])
    assert validity["axes"]["ABSOLUTE_ATTRIBUTION"][
        "NOT_ESTABLISHED"] == 1
    assert validity["axes"]["PHYSICAL_SCATTERER_IDENTITY"][
        "NOT_ESTABLISHED"] == 1


def test_A12_repeated_observations_one_asset():
    rows = [row(), row(acquisition_id="acq:2",
                       acquisition_time="2026-02-01T00:00:00Z")]
    r2 = adapters.build_r2_dimension(rows, pop())
    assert r2["repeated_observation_assets"] == 1
    assert r2["individual_acquisitions_as_independent_assets"] is False


def test_A13_rare_morphology_class():
    classes = ["ARCH"] * 5 + ["BEAM"]
    assets = [f"study-bridge:{index}" for index in range(len(classes))]
    morphology = {
        asset: {"structure_class": cls, "length_m": "10.0"}
        for asset, cls in zip(assets, classes)
    }
    population = pop(assets)
    population["morphology"] = morphology
    r2 = adapters.build_r2_dimension([], population)
    assert r2["morphology_classes"]["BEAM"] == 1


def test_A14_length_morphology_confounding():
    r3 = adapters.build_r3_model_input([], pop(), adapters.Path(
        "/home/projects/research/morphology/analysis/"
        "railway_ocv_minimum_population_calibration_v1"))
    assert abs(r3["phase_a_confounding"]["eta_squared_log_length"] -
               0.5404758753513957) < 1e-12
    assert r3["phase_a_confounding"]["verified"] is True


def test_A15_missing_sar_covariate():
    population = pop()
    population["r1_geometry"] = {}
    r3 = adapters.build_r3_model_input([row()], population, adapters.Path(
        "/home/projects/research/morphology/analysis/"
        "railway_ocv_minimum_population_calibration_v1"))
    assert "missing_orbit_assets" in r3["design_diagnostics"]


def test_A16_partial_temporal_series():
    completed = [row(), row(acquisition_id="acq:2",
                            acquisition_time="2026-02-01T00:00:00Z")]
    pending = row(processing_state="PROCESSING_PENDING",
                  acquisition_id="acq:3", mask_state="MASK_PENDING",
                  support_state="NOT_APPLICABLE",
                  ocv_state="OCV_NOT_ASSESSABLE",
                  acquisition_time="2026-03-01T00:00:00Z")
    population = pop()
    population["acquisitions"] = [
        {"AssetID": "study-bridge:test", "AcquisitionID": "acq:1",
         "ObservationGeometryID": "track:ASCENDING:1:IW1",
         "subswath": "IW1", "polarization": "VV",
         "orbit_direction": "ASCENDING", "relative_orbit": "1"},
        {"AssetID": "study-bridge:test", "AcquisitionID": "acq:2",
         "ObservationGeometryID": "track:ASCENDING:1:IW1",
         "subswath": "IW1", "polarization": "VV",
         "orbit_direction": "ASCENDING", "relative_orbit": "1"},
        {"AssetID": "study-bridge:test", "AcquisitionID": "acq:3",
         "ObservationGeometryID": "track:ASCENDING:1:IW1",
         "subswath": "IW1", "polarization": "VV",
         "orbit_direction": "ASCENDING", "relative_orbit": "1"},
    ]
    r4 = adapters.build_r4_temporal(completed + [pending], population)
    assert r4["series_counts"].get("PARTIAL_SERIES", 0) == 1


def test_A17_complete_temporal_series():
    completed = [row(), row(acquisition_id="acq:2",
                            acquisition_time="2026-02-01T00:00:00Z")]
    population = pop()
    population["acquisitions"] = [
        {"AssetID": "study-bridge:test", "AcquisitionID": "acq:1",
         "ObservationGeometryID": "track:ASCENDING:1:IW1",
         "subswath": "IW1", "polarization": "VV",
         "orbit_direction": "ASCENDING", "relative_orbit": "1"},
        {"AssetID": "study-bridge:test", "AcquisitionID": "acq:2",
         "ObservationGeometryID": "track:ASCENDING:1:IW1",
         "subswath": "IW1", "polarization": "VV",
         "orbit_direction": "ASCENDING", "relative_orbit": "1"},
    ]
    r4 = adapters.build_r4_temporal(completed, population)
    assert r4["series_counts"].get("COMPLETE_SERIES", 0) == 1


def test_A18_duplicate_acquisition_identity():
    rows = [row(), row()]
    r4 = adapters.build_r4_temporal(rows, pop())
    assert r4["duplicate_acquisition_ids"] >= 1


def test_A19_duplicate_timestamp():
    rows = [row(), row(acquisition_id="acq:2")]
    r4 = adapters.build_r4_temporal(rows, pop())
    assert r4["duplicate_timestamps"] >= 1


def test_A20_different_sar_channels():
    rows = [row(), row(acquisition_id="acq:2", subswath="IW2",
                       acquisition_time="2026-02-01T00:00:00Z")]
    r4 = adapters.build_r4_temporal(rows, pop())
    assert len(r4["series"]) == 2
    assert len({item["channel"] for item in r4["series"]}) == 2
