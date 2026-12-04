from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))
ERLKING_SCRIPTS = Path("/home/projects/erlking_mvp/paper3/scripts")
if str(ERLKING_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(ERLKING_SCRIPTS))

import r3_morphology_geometry as r3  # noqa: E402


def make_asset(index, class_name="ARCH", length=10.0, incidence=35.0,
               orbit="ASCENDING", a=3.0, d=0.5, f=1.0, s=0.5,
               qualified=True, full=True):
    return {
        "asset_id": f"asset:{index}",
        "morphology_class": class_name,
        "documented_length_m": length,
        "log_documented_length": math.log(length),
        "geometry_length_m": length * 0.9,
        "n_sample": max(1.0, length / 3.0),
        "support_cells_median": 25.0,
        "incidence_mid_deg": incidence,
        "orbit_direction": orbit,
        "observation_geometry_id": f"track:{orbit}:1:IW1",
        "observation_geometry_group": f"{orbit}:1:IW1",
        "n_observations": 100,
        "n_assessable": 50 if qualified else 0,
        "n_qualified_echo": 10 if qualified else 0,
        "n_full_ocv": 5 if full else 0,
        "n_partial": 5 if qualified else 0,
        "n_no_qualified_echo": 40 if qualified else 0,
        "n_not_assessable": 50,
        "qualified_spatial_ocv": qualified,
        "full_ocv": full,
        "A_median_raw": a,
        "D_median_raw": d,
        "F_median_raw": f,
        "S_median_raw": s,
        "A_model": r3.transform_metric("A", a),
        "D_model": r3.transform_metric("D", d),
        "F_model": r3.transform_metric("F", f),
        "S_model": r3.transform_metric("S", s),
        "metric_available": qualified,
        "metric_unavailable_reason": None if qualified else
            "NO_QUALIFIED_SPATIAL_OCV",
        "n_source_retrieval_failed": 0,
        "n_source_retrieval_failed_ambiguous": 0,
        "n_source_retrieval_failed_other": 0,
        "n_geolocation_not_materialized": 0,
        "n_incomplete_measurement_support": 0,
        "n_no_intersecting_burst": 0,
        "n_persistence_absent": 5 if qualified and not full else 0,
        "n_observation_no_qualified_echo": 0,
        "n_observation_ocv_available": 5 if full else 0,
    }


def make_rows(count=60):
    classes = r3.CLASS_ORDER
    rows = []
    for index in range(count):
        class_name = classes[index % len(classes)]
        length = 5.0 + (index % 12) * 5.0
        incidence = 30.0 + (index % 7) * 1.3
        orbit = "DESCENDING" if index % 2 else "ASCENDING"
        rows.append(make_asset(
            index, class_name=class_name, length=length, incidence=incidence,
            orbit=orbit, a=2.0 + (index % 9),
            d=0.2 + 0.08 * (index % 9), f=1.0 + (index % 4),
            s=0.5 + 0.1 * (index % 7)))
    return rows


def test_log_and_asin_sqrt_transformations_preserve_raw():
    assert r3.transform_metric("A", 4.0) == pytest.approx(math.log(4.0))
    assert r3.transform_metric("F", 2.0) == pytest.approx(math.log(2.0))
    assert r3.transform_metric("S", 0.5) == pytest.approx(math.log(0.5))
    assert r3.transform_metric("D", 1.0) == pytest.approx(math.pi / 2.0)
    assert r3.transform_metric("D", 0.25) == pytest.approx(
        math.asin(0.5))


def test_design_nesting_and_column_counts():
    rows = make_rows(60)
    design, standardization = r3.make_designer(rows)
    assert design(rows, "G0").shape[1] == 2
    assert design(rows, "G1").shape[1] == 4
    assert design(rows, "G2").shape[1] == 9
    assert design(rows, "G3").shape[1] == 14
    assert design(rows, "G4").shape[1] == 14
    assert r3.design_names("G1")[:2] == r3.design_names("G0")
    assert r3.design_names("G2")[:4] == r3.design_names("G1")
    assert r3.design_names("G3")[:9] == r3.design_names("G2")
    assert r3.design_names("G4")[:9] == r3.design_names("G2")


def test_rank_deficient_interaction_is_not_estimated():
    rows = [make_asset(index, class_name="ARCH") for index in range(20)]
    design, _standardization = r3.make_designer(rows)
    y = np.asarray([row["A_model"] for row in rows])
    assert r3.fit_model(rows, y, design, "G2") is None


def test_sparse_classes_and_orbit_imbalance_fail_gate():
    rows = [make_asset(index, class_name=r3.CLASS_ORDER[index % 6],
                       orbit="ASCENDING")
            for index in range(30)]
    design, _standardization = r3.make_designer(rows)
    identifiability = r3.build_interaction_identifiability(rows, design)
    assert identifiability["gates"]["G3"]["passed"] is False
    assert identifiability["gates"]["G4"]["passed"] is False
    assert identifiability["interaction_identifiability"] == "NOT_ESTABLISHED"


def test_missing_spatial_ocv_is_accounted_not_imputed():
    rows = [make_asset(index, qualified=(index < 8),
                       full=(index < 5)) for index in range(10)]
    availability = r3.run_availability_selection(rows)
    assert availability["population"]["assets"] == 10
    assert availability["population"]["with_spatial_ocv"] == 8
    assert availability["population"]["without_spatial_ocv"] == 2
    assert availability["population"]["with_full_ocv"] == 5
    assert availability["missingness_correction_used"] is False


def test_small_bridge_filtering_and_sparse_class_marking(monkeypatch):
    monkeypatch.setattr(r3, "BOOTSTRAP_REPLICATES", 40)
    rows = make_rows(60)
    design, _standardization = r3.make_designer(rows)
    y_model = {metric: np.asarray([row[f"{metric}_model"] for row in rows])
               for metric in r3.METRICS}
    identifiability = r3.build_interaction_identifiability(rows, design)
    result = r3.run_small_bridge_sensitivity(
        rows, y_model, design, identifiability)
    assert result["subsets"]["S0_all"]["n_assets"] == 60
    assert result["subsets"]["S1_length_ge_20m"]["n_assets"] == sum(
        1 for row in rows if row["documented_length_m"] >= 20.0)
    assert result["subsets"]["S2_length_ge_50m"]["n_assets"] == sum(
        1 for row in rows if row["documented_length_m"] >= 50.0)
    # Ten assets per class in S0, but some classes fall below five in S2.
    assert result["subsets"]["S2_length_ge_50m"]["n_assets"] < 30


def test_model_comparison_and_collinearity(monkeypatch):
    monkeypatch.setattr(r3, "BOOTSTRAP_REPLICATES", 40)
    rows = make_rows(60)
    design, _standardization = r3.make_designer(rows)
    y = np.asarray([row["A_model"] for row in rows])
    comparison = r3.model_comparison(
        rows, y, design, "G0", "G1", "test", "test")
    assert comparison["estimable"] is True
    assert -1e-12 <= comparison["partial_r2"] <= 1.0
    assert 0.0 <= comparison["p"] <= 1.0
    X = design(rows, "G2")
    assert max(r3.vif_nonintercept(X)) >= 1.0


def test_common_support_matching_has_no_reuse():
    left = [make_asset(index, "ARCH", length=20.0 + index,
                       orbit="ASCENDING" if index % 2 else "DESCENDING")
            for index in range(8)]
    right = [make_asset(100 + index, "FRAME", length=20.0 + index,
                        orbit="ASCENDING" if index % 2 else "DESCENDING")
             for index in range(8)]
    pairs = r3.match_class_pair(left, right, caliper=0.5)
    left_ids = [pair[0]["asset_id"] for pair in pairs]
    right_ids = [pair[1]["asset_id"] for pair in pairs]
    assert len(left_ids) == len(set(left_ids))
    assert len(right_ids) == len(set(right_ids))
    assert all(pair[0]["orbit_direction"] == pair[1]["orbit_direction"]
               for pair in pairs)


def test_multivariate_r2_and_covariance():
    rng = np.random.default_rng(3)
    n = 80
    X = np.column_stack([np.ones(n), rng.normal(size=n),
                         rng.normal(size=n)])
    latent = rng.normal(size=n)
    Y = np.column_stack([
        latent + rng.normal(scale=0.2, size=n),
        -0.5 * latent + rng.normal(scale=0.2, size=n),
        0.3 * latent + rng.normal(scale=0.2, size=n),
        0.1 * latent + rng.normal(scale=0.2, size=n),
    ])
    fit = r3.multivariate_r2(Y, X)
    assert fit is not None
    assert 0.0 <= fit["r2"] <= 1.0
    assert fit["tss"] > fit["rss"]


def test_logistic_ridge_is_finite():
    rng = np.random.default_rng(5)
    n = 120
    X = np.column_stack([np.ones(n), rng.normal(size=n),
                         rng.normal(size=n)])
    y = (rng.random(n) < 0.5).astype(float)
    fit = r3.fit_logistic_ridge(X, y)
    assert all(math.isfinite(value) for value in fit["odds_ratio"])
    assert 0.0 <= fit["pseudo_r2"] <= 1.0


def test_deterministic_serialization():
    assert r3.ada.canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert r3.ada.sha256_json({"b": 1, "a": 2}) == r3.ada.sha256_json(
        {"a": 2, "b": 1})
    assert "NaN" not in r3.ada.canonical_json({"x": float("nan")})


def test_freeze_boundary_registration_integrity():
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    hashes = repro.preserved_hashes(DEFAULT_RESEARCH_ROOT)
    assert hashes["historical_analysis"]["sha256"] == \
        r3.HISTORICAL_ANALYSIS_SHA
    assert r3.ANALYSIS_ID in repro.RELOCATED_ANALYSIS_STAGES
    assert "unknown_future_analysis" not in repro.RELOCATED_ANALYSIS_STAGES
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    assert relocated["status"] == "PASS"


def test_end_to_end_artifacts_and_counts(tmp_path):
    result = r3.run(tmp_path)
    assert result["status"] == "DONE"
    assert result["validation_status"] == "PASS"
    assert result["assets"] == 238
    assert result["model_assets"] == 220
    assert result["figures"] == 14
    assert result["interaction_identifiability"] in (
        "ESTABLISHED_FOR_G3_AND_G4", "ESTABLISHED_FOR_G3_ONLY",
        "ESTABLISHED_FOR_G4_ONLY", "NOT_ESTABLISHED")

    root = Path(result["output_dir"])
    required = [
        "input_inventory.json", "population_eligibility.json",
        "predictor_contract.json", "model_specifications.json",
        "asset_model_inputs.csv", "length_effects.json",
        "geometry_effects.json", "morphology_adjustment.json",
        "interaction_identifiability.json", "interaction_results.json",
        "small_bridge_sensitivity.json", "length_matched_comparison.json",
        "availability_selection.json", "secondary_geometry_sensitivity.json",
        "multivariate_assessment.json", "hypothesis_assessment.json",
        "statistical_summary.json", "validation.json", "manifest.json",
        "report.md",
    ]
    for name in required:
        assert (root / name).is_file(), name
    assert len(list((root / "figures").glob("*.svg"))) == 14

    rows = list(csv.DictReader(open(root / "asset_model_inputs.csv",
                                    encoding="utf-8")))
    assert len(rows) == 238
    assert sum(1 for row in rows if row["metric_available"] == "true") == 220
    assert sum(1 for row in rows if row["qualified_spatial_ocv"] == "true") == 220
    assert sum(1 for row in rows if row["full_ocv"] == "true") == 186

    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["status"] == "DONE"
    assert manifest["validation_status"] == "PASS"
    assert manifest["ocv_recomputed"] is False
    assert manifest["frozen_artifacts_modified"] is False
    assert len(manifest["canonical_result_sha256"]) == 64

    hypotheses = json.loads(
        (root / "hypothesis_assessment.json").read_text())
    assert set(hypotheses["hypotheses"]) == {
        "R3-H0", "R3-H1", "R3-H2", "R3-H3", "R3-H4", "R3-H5"}
    assert all(item["status"] in ("SUPPORTED", "NOT_SUPPORTED",
                                  "INCONCLUSIVE")
               for item in hypotheses["hypotheses"].values())
