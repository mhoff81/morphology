from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))
ERLKING_SCRIPTS = Path("/home/projects/erlking_mvp/paper3/scripts")
if str(ERLKING_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(ERLKING_SCRIPTS))

import asset_dimension_audit as audit  # noqa: E402


def line_wkt(points):
    return "MULTILINESTRING ((" + ",".join(
        f"{lon} {lat}" for lon, lat in points) + "))"


def asset(asset_id="asset:a", class_name="ARCH", documented=10.0,
          geometry=9.0, incidence=40.0, **extra):
    value = {
        "asset_id": asset_id,
        "morphology_class": class_name,
        "documented_length_m": documented,
        "geometry_centerline_length_m": geometry,
        "geometry_topology_status": "SINGLE_SEGMENT",
        "geometry_topology_flag": "CONSISTENT",
        "geometry_component_count": 1,
        "geometry_zero_length_segment_count": 0,
        "geometry_duplicate_segment_count": 0,
        "incidence_mid_deg": incidence,
        "n_sample_elements": 4.0,
        "support_half_width_range_m": 4.0 * 2.329562,
        "nearest_neighbor_distance_m": 25.0,
        "range_pixel_spacing_m": 2.329562,
        "width_status": "UNKNOWN",
        "width_m": None,
        "height_status": "UNKNOWN",
        "h_deck_m": None,
        "h_clearance_m": None,
        "h_structure_m": None,
        "h_ground_status": "UNRESOLVED_AT_ASSET_SCALE",
        "h_ground_m": None,
        "h_ground_nearest_grid_m": 100.0,
        "h_ground_nearest_grid_distance_m": 4000.0,
        "h_ground_vertical_datum": "UNSPECIFIED",
        "r1": {
            "assessability_numerator": "10",
            "assessability_denominator": "20",
            "echo_qualification_numerator": "5",
            "echo_qualification_denominator": "10",
            "full_ocv_availability_numerator": "2",
            "full_ocv_availability_denominator": "20",
            "partial_availability_numerator": "3",
            "partial_availability_denominator": "20",
            "no_qualified_echo_numerator": "5",
            "no_qualified_echo_denominator": "10",
            "not_assessable_numerator": "10",
            "not_assessable_denominator": "20",
        },
        "r2": {
            "A_median": 1.0, "D_median": 0.5, "F_median": 1.0,
            "S_median": 0.5, "P_median": 0.1, "gamma2_median": 0.5,
            "support_cells_median": "5", "length_m": str(documented),
        },
    }
    value.update(extra)
    return value


def test_short_bridge_length_is_positive_and_single_segment():
    wkt = line_wkt([(9.0, 50.0), (9.0001, 50.0)])
    metrics = audit.geometry_metrics(wkt)
    assert metrics["geometry_component_count"] == 1
    assert metrics["geometry_segment_count"] == 1
    assert metrics["centerline_length_m"] > 0
    assert metrics["geometry_status"] == "SINGLE_SEGMENT"


def test_multi_span_and_curved_centerline():
    wkt = line_wkt([(9.0, 50.0), (9.0001, 50.0), (9.0002, 50.0001),
                    (9.0003, 50.0)])
    metrics = audit.geometry_metrics(wkt)
    assert metrics["geometry_segment_count"] == 3
    assert metrics["geometry_status"] == "MULTI_SEGMENT"
    assert metrics["centerline_length_m"] > metrics["endpoint_chord_m"]
    assert metrics["curvature_ratio"] > 1.0


def test_disconnected_and_parallel_components_are_not_merged():
    wkt = ("MULTILINESTRING ((9.0 50.0,9.0001 50.0),"
           "(9.0010 50.0,9.0011 50.0))")
    metrics = audit.geometry_metrics(wkt)
    assert metrics["geometry_component_count"] == 2
    assert metrics["geometry_status"] == "MULTI_COMPONENT"
    # The length is the sum of the two components; the topology is preserved.
    assert metrics["centerline_length_m"] > 0
    assert metrics["centerline_length_m"] == pytest.approx(
        sum(metrics["segment_lengths_m"]))


def test_zero_length_segment_and_degenerate_geometry():
    wkt = line_wkt([(9.0, 50.0), (9.0, 50.0)])
    metrics = audit.geometry_metrics(wkt)
    assert metrics["geometry_zero_length_segment_count"] == 1
    assert metrics["centerline_length_m"] == 0.0
    assert metrics["geometry_status"] == "DEGENERATE_ZERO_LENGTH"


def test_anisotropic_orientation_dependent_sampling():
    # Parallel to range: spacing equals range spacing.
    n_range, rho_range = audit.projected_sample_count(
        [10.0], [90.0], 90.0, 2.0, 10.0)
    assert rho_range == pytest.approx(2.0)
    assert n_range == pytest.approx(5.0)
    # Parallel to azimuth: spacing equals azimuth spacing.
    n_azimuth, rho_azimuth = audit.projected_sample_count(
        [10.0], [0.0], 90.0, 2.0, 10.0)
    assert rho_azimuth == pytest.approx(10.0)
    assert n_azimuth == pytest.approx(1.0)
    # Intermediate orientation is anisotropic and bounded by the two spacings.
    _n, rho_diagonal = audit.projected_sample_count(
        [10.0], [45.0], 90.0, 2.0, 10.0)
    assert 2.0 < rho_diagonal < 10.0


def test_height_sensitivity_scenarios_and_support_geometry():
    rows = [asset("asset:a", incidence=45.0,
                  support_half_width_range_m=9.0,
                  nearest_neighbor_distance_m=15.0)]
    result, per_asset = audit.build_height_sensitivity(rows)
    at_5 = result["scenario_summary"]["5"]
    at_10 = result["scenario_summary"]["10"]
    at_20 = result["scenario_summary"]["20"]
    assert at_5["ground_range_displacement_m"]["median"] == pytest.approx(5.0)
    assert at_10["ground_range_displacement_m"]["median"] == pytest.approx(10.0)
    assert at_10["n_exceeds_support_half_width"] == 1
    assert at_20["n_displacement_exceeds_nearest_neighbor_distance"] == 1
    assert len(per_asset) == len(audit.HEIGHT_SCENARIOS_M)


def test_missing_width_is_not_fabricated():
    rows = [asset("asset:a"), asset("asset:b")]
    result = audit.build_width_analysis(
        rows, {"width_like_attributes": [], "height_like_attributes": []})
    assert result["assets_with_width"] == 0
    assert result["unknown_width_assets"] == 2
    assert result["width_status"] == "UNKNOWN"
    assert result["track_count_inference_used"] is False


def test_missing_height_and_vertical_datum_semantics():
    rows = [asset("asset:a"), asset("asset:b")]
    result = audit.build_height_analysis(
        rows, {"width_like_attributes": [], "height_like_attributes": []})
    assert result["h_deck_available_assets"] == 0
    assert result["h_clearance_available_assets"] == 0
    assert result["h_structure_available_assets"] == 0
    assert result["zero_imputation_used"] is False
    assert result["h_ground"]["vertical_datum"] == "UNSPECIFIED"
    assert result["h_ground"]["asset_scale_usable"] is False


def test_asset_level_aggregation_does_not_count_observations():
    rows = [
        asset("asset:a", "ARCH", 10.0, 9.0),
        asset("asset:b", "ARCH", 20.0, 18.0),
    ]
    summary, _tests = audit.build_morphology_summary(rows)
    arch = next(row for row in summary if row["morphology_class"] == "ARCH")
    assert arch["n_assets"] == 2
    # Both asset-level assessability rates are 0.5.
    assert arch["assessability_rate_asset_mean"] == pytest.approx(0.5)
    # The documented-length median is the median of two assets, not of
    # 40 observation rows.
    assert arch["documented_length_median_m"] == pytest.approx(15.0)


def test_distribution_overlap_identical_samples():
    overlap = audit.distribution_overlap([1, 2, 3, 4, 5],
                                         [1, 2, 3, 4, 5])
    assert overlap is not None
    assert overlap["overlap_coefficient"] == pytest.approx(1.0)


def test_deterministic_serialization():
    assert audit.canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert audit.sha256_json({"b": 1, "a": 2}) == audit.sha256_json(
        {"a": 2, "b": 1})
    assert "NaN" not in audit.canonical_json({"x": float("nan")})


def test_freeze_boundary_registration_integrity():
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    hashes = repro.preserved_hashes(DEFAULT_RESEARCH_ROOT)
    assert hashes["historical_analysis"]["sha256"] == \
        audit.HISTORICAL_ANALYSIS_SHA
    assert audit.ANALYSIS_ID in repro.RELOCATED_ANALYSIS_STAGES
    assert "unknown_future_analysis" not in repro.RELOCATED_ANALYSIS_STAGES
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    assert relocated["status"] == "PASS"


def test_end_to_end_artifacts_and_counts(tmp_path):
    result = audit.run(tmp_path)
    assert result["status"] == "DONE"
    assert result["validation_status"] == "PASS"
    assert result["assets"] == 238
    assert result["figures"] == 13

    root = Path(result["output_dir"])
    required = [
        "input_inventory.json", "asset_dimension_inventory.csv",
        "dimension_contract.json", "length_analysis.json",
        "width_analysis.json", "height_analysis.json",
        "sar_geometry_inventory.json", "effective_resolution.json",
        "height_sensitivity.json", "morphology_dimension_summary.csv",
        "small_overpass_analysis.json",
        "dimension_coverage_associations.json",
        "dimension_ocv_associations.json", "dimension_identifiability.json",
        "r3_dimension_readiness.json", "validation.json", "manifest.json",
        "report.md",
    ]
    for name in required:
        assert (root / name).is_file(), name
    assert len(list((root / "figures").glob("*.svg"))) == 13

    inventory = list(__import__("csv").DictReader(
        open(root / "asset_dimension_inventory.csv", encoding="utf-8")))
    assert len(inventory) == 238
    assert {row["morphology_class"] for row in inventory} == set(
        audit.CLASS_ORDER)
    assert all(row["width_status"] == "UNKNOWN" for row in inventory)
    assert all(row["height_status"] == "UNKNOWN" for row in inventory)
    assert all(row["n_effective_resolution_elements"] == ""
               for row in inventory)

    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["status"] == "DONE"
    assert manifest["validation_status"] == "PASS"
    assert manifest["ocv_recomputed"] is False
    assert manifest["frozen_artifacts_modified"] is False
    assert len(manifest["canonical_result_sha256"]) == 64
