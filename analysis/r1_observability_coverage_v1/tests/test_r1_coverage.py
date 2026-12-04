from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

import r1_coverage as r1  # noqa: E402


MAPPING = {
    "asset:a": {"asset_id": "asset:a", "structure_class": "ARCH",
                "structure_family": "ARCH", "material_class": "STEEL",
                "length_m": 100.0, "bridge_azimuth_deg": 90.0},
    "asset:b": {"asset_id": "asset:b", "structure_class": "FRAME",
                "structure_family": "FRAME", "material_class": "UNAVAILABLE",
                "length_m": 40.0, "bridge_azimuth_deg": 0.0},
}


def make_record(asset="asset:a", geometry="track:ASCENDING:117:IW1",
                status="AVAILABLE", support=True, mask=None,
                persistence="", timestamp="2025-01-01T00:00:00Z",
                support_cells=10, mask_cells=2, incidence=40.0,
                limitations=None):
    if status == "NOT_ASSESSABLE":
        assessable = False
        full = partial = no_echo = False
    else:
        assessable = True
        full = status == "AVAILABLE"
        partial = status == "PARTIALLY_AVAILABLE"
        no_echo = status == "NO_QUALIFIED_ECHO"
    if mask is None:
        mask = "AVAILABLE" if assessable and not no_echo else (
            "NO_QUALIFIED_ECHO" if no_echo else "NOT_ATTEMPTED")
    record = {
        "asset_id": asset,
        "morphology_class": MAPPING[asset]["structure_class"],
        "structure_family": MAPPING[asset]["structure_family"],
        "material_class": MAPPING[asset]["material_class"],
        "bridge_length_m": MAPPING[asset]["length_m"],
        "bridge_azimuth_deg": MAPPING[asset]["bridge_azimuth_deg"],
        "observation_key": f"{asset}|{geometry}|{timestamp}",
        "observation_geometry_id": geometry,
        "acquisition_id": f"acq:{timestamp}",
        "acquisition_time": timestamp,
        "orbit_direction": "ASCENDING" if "ASC" in geometry else "DESCENDING",
        "relative_orbit": 117,
        "subswath": "IW1",
        "polarization": "VV",
        "support_status": "ACCEPTED" if assessable else "NOT_ATTEMPTED",
        "support_cell_count": support_cells if assessable else 0,
        "support_sha256": "support" if assessable else "",
        "mask_status": mask,
        "mask_cell_count": mask_cells if (assessable and not no_echo) else 0,
        "ocv_status_raw": "NOT_AVAILABLE" if no_echo else status,
        "ocv_status": status,
        "ocv_sha256": "ocv" if assessable else "",
        "source_product_id": "product",
        "geolocation_sha256": "geo",
        "persistence_set_sha256": persistence,
        "limitations": limitations or (["NO_QUALIFIED_ECHO"] if no_echo else []),
        "assessable": assessable,
        "qualified_echo": assessable and not no_echo,
        "full_ocv": full,
        "partial": partial,
        "no_echo": no_echo,
        "not_assessable": status == "NOT_ASSESSABLE",
        "eligible": True,
        "incidence_mid_deg": incidence,
        "incidence_near_deg": incidence,
        "incidence_far_deg": incidence,
        "qualified_support_fraction": (
            (mask_cells / support_cells)
            if assessable and support_cells > 0 else None),
    }
    record["missingness_category"] = r1.categorize_missingness(record)
    return record


def test_zero_denominator_rate_is_unavailable_not_zero():
    value = r1.rate(0, 0)
    assert value["rate"] is None
    assert value["availability"] == "UNAVAILABLE"
    assert value["denominator"] == 0


def test_status_alias_and_partial_semantics():
    assert r1.STATUS_ALIAS["NOT_AVAILABLE"] == "NO_QUALIFIED_ECHO"
    records = [make_record(status="PARTIALLY_AVAILABLE", persistence=""),
               make_record(status="AVAILABLE", persistence="set")]
    counts = r1.metric_counts(records)
    metrics = r1.metrics_from_counts(counts)
    assert counts["full"] == 1
    assert counts["partial"] == 1
    assert metrics["full_ocv_availability"]["denominator"] == 2
    assert metrics["partial_availability"]["denominator"] == 2
    assert metrics["echo_qualification"]["numerator"] == 2


def test_no_qualified_echo_is_assessable_valid_negative():
    record = make_record(status="NO_QUALIFIED_ECHO")
    assert record["assessable"] is True
    assert record["qualified_echo"] is False
    assert record["missingness_category"] == "NO_QUALIFIED_ECHO"
    assert record["missingness_category"] not in {
        "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS", "INCOMPLETE_MEASUREMENT_SUPPORT"}


def test_not_assessable_excluded_from_assessable_denominator():
    records = [make_record(status="AVAILABLE"),
               make_record(status="NOT_ASSESSABLE")]
    counts = r1.metric_counts(records)
    metrics = r1.metrics_from_counts(counts)
    assert counts["assessable"] == 1
    assert metrics["assessability"]["denominator"] == 2
    assert metrics["echo_qualification"]["denominator"] == 1
    assert metrics["not_assessable"]["numerator"] == 1


def test_technical_failure_is_distinct_from_valid_negative():
    failure = make_record(status="NOT_ASSESSABLE", limitations=[
        "SOURCE_RETRIEVAL_FAILED: catalogue burst source is ambiguous"])
    assert failure["missingness_category"] == "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS"
    assert failure["missingness_category"] != "NO_QUALIFIED_ECHO"


def test_duplicate_observation_keys_are_rejected():
    with pytest.raises(r1.R1Error):
        r1.assert_unique_keys([("a", "g", "acq"), ("a", "g", "acq")])


def test_missing_morphology_mapping_is_rejected():
    with pytest.raises(r1.R1Error):
        r1.assert_mapping_complete({"a": {}}, ["a", "b"])


def test_asset_weighting_not_observation_weighted():
    # asset:a has 9 assessable of 10; asset:b has 1 of 1.
    records = []
    for index in range(10):
        records.append(make_record(asset="asset:a",
                                   timestamp=f"2025-01-{index + 1:02d}T00:00:00Z",
                                   status="AVAILABLE" if index < 9 else "NOT_ASSESSABLE"))
    records.append(make_record(asset="asset:b", timestamp="2025-02-01T00:00:00Z",
                               status="AVAILABLE"))
    asset_rows, _ = r1.build_asset_tables(records, MAPPING)
    class_rows, _ = r1.build_class_tables(asset_rows, records)
    arch = next(row for row in class_rows if row["morphology_class"] == "ARCH")
    frame = next(row for row in class_rows if row["morphology_class"] == "FRAME")
    assert arch["assessability_median"] == pytest.approx(0.9)
    assert frame["assessability_median"] == pytest.approx(1.0)
    # Observation-weighted pooled rate would be 10/11; the class median is 0.9.
    assert arch["assessability_observation_weighted_rate"] == pytest.approx(0.9)


def test_geometry_groups_are_not_merged():
    records = [
        make_record(asset="asset:a", geometry="track:ASCENDING:117:IW1"),
        make_record(asset="asset:a", geometry="track:DESCENDING:15:IW1",
                    status="NOT_ASSESSABLE", timestamp="2025-02-01T00:00:00Z"),
    ]
    asset_rows, geometry_rows = r1.build_asset_tables(records, MAPPING)
    asset = next(row for row in asset_rows if row["asset_id"] == "asset:a")
    groups = [row for row in geometry_rows if row["asset_id"] == "asset:a"]
    assert asset["n_geometry_groups"] == 2
    assert len(groups) == 2
    assert asset["n_assessable"] == 1


def test_bootstrap_is_deterministic_and_asset_level():
    values = [0.1, 0.5, 0.9, 1.0]
    first = r1.bootstrap_mean_ci(values, "ARCH|assessability")
    second = r1.bootstrap_mean_ci(values, "ARCH|assessability")
    assert first == second
    assert first["replicates"] == r1.BOOTSTRAP_REPLICATES
    assert first["low"] <= first["high"]


def test_deterministic_serialization():
    assert r1.sha256_json({"b": 1, "a": 2}) == r1.sha256_json({"a": 2, "b": 1})
    assert r1.canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_bridge_azimuth_orientation():
    east_west = "MULTILINESTRING ((0 0, 1 0))"
    north_south = "MULTILINESTRING ((0 0, 0 1))"
    assert r1.bridge_azimuth_deg(east_west) == pytest.approx(90.0)
    assert r1.bridge_azimuth_deg(north_south) == pytest.approx(0.0, abs=1e-9)


def test_limitations_are_deduplicated():
    tokens = r1.parse_limitations("['NO_QUALIFIED_ECHO', 'NO_QUALIFIED_ECHO']")
    assert tokens == ["NO_QUALIFIED_ECHO"]


def test_class_aggregation_sums_and_missingness_composition():
    records = [
        make_record(asset="asset:a", status="AVAILABLE"),
        make_record(asset="asset:a", status="NO_QUALIFIED_ECHO",
                    timestamp="2025-02-01T00:00:00Z"),
        make_record(asset="asset:b", status="NOT_ASSESSABLE",
                    timestamp="2025-03-01T00:00:00Z"),
    ]
    asset_rows, _ = r1.build_asset_tables(records, MAPPING)
    class_rows, _ = r1.build_class_tables(asset_rows, records)
    assert sum(row["n_assets"] for row in class_rows) == 2
    assert sum(row["n_observations"] for row in class_rows) == len(records)
    arch = next(row for row in class_rows if row["morphology_class"] == "ARCH")
    assert arch["n_assets"] == 1
    assert arch["missingness_composition"] == {
        "NONE": 1, "NO_QUALIFIED_ECHO": 1}


def test_support_fraction_uses_eligible_cells_and_conditional_diagnostic():
    records = [
        make_record(status="AVAILABLE", support_cells=10, mask_cells=2),
        make_record(status="NO_QUALIFIED_ECHO", support_cells=10, mask_cells=0,
                    timestamp="2025-02-01T00:00:00Z"),
    ]
    summary = r1.support_summary(records)
    assert summary["eligible_support_cells"] == 20
    assert summary["qualified_echo_cells"] == 2
    assert summary["qualified_support_fraction"]["rate"] == pytest.approx(0.1)
    assert summary["median_observation_support_fraction"] == pytest.approx(0.1)
    assert summary[
        "median_observation_support_fraction_given_qualified_echo"] == \
        pytest.approx(0.2)
