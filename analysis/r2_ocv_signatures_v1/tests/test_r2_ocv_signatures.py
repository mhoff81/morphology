from __future__ import annotations

import json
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

import r2_ocv_signatures as r2  # noqa: E402


MAPPING = {
    "asset:a": {"asset_id": "asset:a", "structure_class": "ARCH",
                "structure_family": "ARCH", "material_class": "STEEL",
                "length_m": 20.0, "bridge_azimuth_deg": 90.0},
    "asset:b": {"asset_id": "asset:b", "structure_class": "TRUSS",
                "structure_family": "TRUSS", "material_class": "STEEL",
                "length_m": 80.0, "bridge_azimuth_deg": 0.0},
}


def make_record(asset="asset:a", a=2, d=0.5, f=1, s=0.5, p=None,
                gamma2=0.5, full=False, support=10,
                timestamp="2025-01-01T00:00:00Z"):
    return {
        "asset_id": asset,
        "morphology_class": MAPPING[asset]["structure_class"],
        "observation_key": f"{asset}|track:ASCENDING:1:IW1|{timestamp}",
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "acquisition_id": f"acq:{timestamp}",
        "orbit_direction": "ASCENDING",
        "relative_orbit": 1,
        "subswath": "IW1",
        "incidence_mid_deg": 40.0,
        "support_cells": support,
        "bridge_length_m": MAPPING[asset]["length_m"],
        "bridge_azimuth_deg": MAPPING[asset]["bridge_azimuth_deg"],
        "full_ocv": full,
        "metrics": {"A": a, "D": d, "F": f, "S": s, "P": p,
                    "gamma2": gamma2},
        "persistence_set": "set" if full else "",
    }


def build(records_b, records_c):
    return r2.build_asset_rows(records_b, records_c, MAPPING)


def test_missing_ocv_dimension_is_not_imputed():
    records_b = [make_record(asset="asset:a", p=None, full=False)]
    records_c = []
    rows = build(records_b, records_c)
    asset = next(row for row in rows if row["asset_id"] == "asset:a")
    assert asset["P_n"] == 0
    assert asset["P_median"] is None
    assert asset["mv_P_median"] is None
    assert asset["complete_case"] is False
    assert asset["mv_complete"] is False
    assert asset["A_median"] == pytest.approx(2)


def test_partial_availability_p_only_from_full_population():
    records_b = [
        make_record(asset="asset:a", p=None, full=False,
                    timestamp="2025-01-01T00:00:00Z"),
        make_record(asset="asset:a", p=0.25, full=True,
                    timestamp="2025-02-01T00:00:00Z"),
    ]
    records_c = [records_b[1]]
    rows = build(records_b, records_c)
    asset = next(row for row in rows if row["asset_id"] == "asset:a")
    assert asset["P_n"] == 1
    assert asset["P_median"] == pytest.approx(0.25)
    assert asset["mv_P_median"] == pytest.approx(0.25)
    assert asset["complete_case"] is True


def test_complete_case_selection_requires_full_ocv():
    records_b = [
        make_record(asset="asset:a", full=False, p=None,
                    timestamp="2025-01-01T00:00:00Z"),
        make_record(asset="asset:b", full=True, p=0.5,
                    timestamp="2025-01-02T00:00:00Z"),
    ]
    records_c = [records_b[1]]
    rows = build(records_b, records_c)
    a = next(row for row in rows if row["asset_id"] == "asset:a")
    b = next(row for row in rows if row["asset_id"] == "asset:b")
    assert a["complete_case"] is False
    assert b["complete_case"] is True


def test_asset_level_aggregation_and_unequal_acquisition_counts():
    records = []
    for index in range(9):
        records.append(make_record(
            asset="asset:a", a=2, timestamp=f"2025-01-{index + 1:02d}T00:00:00Z"))
    records.append(make_record(asset="asset:a", a=20,
                               timestamp="2025-02-01T00:00:00Z"))
    records.append(make_record(asset="asset:b", a=10,
                               timestamp="2025-03-01T00:00:00Z"))
    records_c = [record for record in records if record["full_ocv"]]
    rows = build(records, records_c)
    a = next(row for row in rows if row["asset_id"] == "asset:a")
    b = next(row for row in rows if row["asset_id"] == "asset:b")
    assert a["A_n"] == 10
    assert a["A_median"] == pytest.approx(2)
    assert b["A_n"] == 1
    # Equal-asset median across two assets is 6; observation-weighted is 2.
    assert np.median([a["A_median"], b["A_median"]]) == pytest.approx(6)
    assert np.median([2] * 9 + [20, 10]) == pytest.approx(2)


def test_small_class_bootstrap_is_unavailable_not_fabricated():
    result = r2.bootstrap_median_diff([1.0], [2.0], "small")
    assert result["difference"] is None
    assert result["low"] is None
    assert result["high"] is None
    assert r2.summarize([])["n"] == 0


def test_zero_variance_metric_standardization():
    matrix = np.column_stack([
        np.linspace(0, 1, 10),
        np.ones(10),
        np.linspace(1, 2, 10),
        np.linspace(2, 3, 10),
        np.linspace(3, 4, 10),
        np.linspace(4, 5, 10),
    ])
    standardized, params = r2.robust_standardization(matrix)
    assert "D" in params["zero_variance_dimensions"]
    assert np.isfinite(standardized).all()


def test_singular_covariance_has_finite_fallback():
    x = np.linspace(0, 1, 9)
    matrix = np.column_stack([x, x, x, x, x, x])
    covariance, info = r2.shrink_covariance(matrix)
    assert covariance.shape == (6, 6)
    assert info["rank"] == 6
    assert np.isfinite(info["condition_number"])


def test_geometry_confounding_status_labels():
    unadjusted = {"p": 0.001, "epsilon_squared": 0.2}
    adjusted = {"partial_r2": 0.15, "p": 0.001}
    assert r2.association_status(unadjusted, adjusted)["label"] == \
        "GEOMETRY_ADJUSTED_ASSOCIATION"
    assert r2.association_status(unadjusted, {"partial_r2": 0.001,
                                              "p": 0.9})["label"] == \
        "UNADJUSTED_ASSOCIATION"
    assert r2.association_status({"p": 0.5, "epsilon_squared": 0.0},
                                 {"partial_r2": 0.0, "p": 0.9})["label"] == \
        "INCONCLUSIVE"


def test_design_matrix_contains_geometry_and_class():
    rows = [
        {**MAPPING["asset:a"],
         "morphology_class": MAPPING["asset:a"]["structure_class"],
         "orbit_direction": "ASCENDING", "incidence_mid_deg": 40.0,
         "subswath": "IW1", "support_cells_median": 10.0},
        {**MAPPING["asset:b"],
         "morphology_class": MAPPING["asset:b"]["structure_class"],
         "orbit_direction": "DESCENDING", "incidence_mid_deg": 45.0,
         "subswath": "IW2", "support_cells_median": 20.0},
    ]
    matrix, names, centers = r2.design_matrix(rows, reduced=False)
    assert "class:TRUSS" in names
    assert "log_length" in names
    assert "direction_desc" in names
    assert "log_support" in names
    assert matrix.shape[0] == 2


def test_asset_level_permutation_is_deterministic():
    rng = np.random.default_rng(7)
    matrix = np.vstack([
        rng.normal(0, 1, size=(8, 3)),
        rng.normal(1, 1, size=(8, 3)),
    ])
    labels = ["A"] * 8 + ["B"] * 8
    first = r2.permanova(matrix, labels, "test|permanova")
    second = r2.permanova(matrix, labels, "test|permanova")
    assert first == second
    assert 0 <= first["p"] <= 1
    assert first["n"] == 16
    assert first["seed_material"] == "test|permanova"


def test_bootstrap_reproducibility():
    left = [1.0, 2.0, 3.0, 4.0]
    right = [2.0, 3.0, 4.0, 5.0]
    first = r2.bootstrap_median_diff(left, right, "test|bootstrap")
    second = r2.bootstrap_median_diff(left, right, "test|bootstrap")
    assert first == second
    assert first["low"] <= first["high"]


def test_manifest_ordering_is_deterministic():
    assert r2.sha256_json({"b": 1, "a": 2}) == r2.sha256_json({"a": 2, "b": 1})
    assert r2.canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'
    assert r2.canonical_json({"x": np.float64(1.5)}) == '{"x":1.5}'


def test_freeze_boundary_registration_integrity():
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    hashes = repro.preserved_hashes(DEFAULT_RESEARCH_ROOT)
    assert hashes["historical_analysis"]["sha256"] == \
        "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"
    assert "r2_ocv_signatures_v1" in repro.RELOCATED_ANALYSIS_STAGES
    assert "r1_observability_coverage_v1" in repro.RELOCATED_ANALYSIS_STAGES
    assert "unknown_future_analysis" not in repro.RELOCATED_ANALYSIS_STAGES
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    assert relocated["status"] == "PASS"
