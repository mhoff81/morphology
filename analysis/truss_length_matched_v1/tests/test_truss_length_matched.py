from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
CODE = HERE.parent / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

_SPEC = importlib.util.spec_from_file_location(
    "truss_length_matched_core", CODE / "core.py")
core = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(core)


def make_asset(asset_id, class_name, length, incidence=35.0,
               orbit="ASCENDING", a=3.0, d=0.5, f=1.0, s=0.5,
               available=True):
    return {
        "asset_id": asset_id,
        "morphology_class": class_name,
        "documented_length_m": float(length),
        "log_documented_length": math.log(float(length)),
        "geometry_length_m": float(length) * 0.9,
        "n_sample": 1.0,
        "support_cells_median": 25.0,
        "incidence_mid_deg": incidence,
        "orbit_direction": orbit,
        "observation_geometry_id": f"track:{orbit}:1:IW1",
        "relative_orbit": 1,
        "subswath": "IW1",
        "polarization": "VV",
        "n_observations": 10,
        "n_assessable": 8,
        "n_qualified_echo": 2 if available else 0,
        "n_full_ocv": 1 if available else 0,
        "n_partial": 1 if available else 0,
        "n_no_qualified_echo": 6 if available else 0,
        "n_not_assessable": 2,
        "qualified_spatial_ocv": available,
        "full_ocv": available,
        "A_median_raw": a if available else None,
        "D_median_raw": d if available else None,
        "F_median_raw": f if available else None,
        "S_median_raw": s if available else None,
        "A_model": core.transform_metric("A", a) if available else None,
        "D_model": core.transform_metric("D", d) if available else None,
        "F_model": core.transform_metric("F", f) if available else None,
        "S_model": core.transform_metric("S", s) if available else None,
        "metric_available": available,
        "metric_unavailable_reason": None if available else "NO_OCV",
    }


def test_non_overlapping_length_distributions_are_not_identifiable():
    truss = [make_asset(f"t{i}", "TRUSS", 100 + i) for i in range(10)]
    frame = [make_asset(f"f{i}", "FRAME", 1 + i * 0.5) for i in range(10)]
    support = core.common_support(truss, frame, truss, frame)
    assert support["central_80_empty"] is True
    assert support["central_80_interval"] is None
    pair = core.analyze_pair(truss + frame, truss + frame, "FRAME",
                             0.34, 1.59)
    assert pair["status"] == "NOT_IDENTIFIABLE"
    assert pair["reason"] == "NO_CENTRAL_80_OVERLAP"
    assert pair["primary_pairs"] == []


def test_min_max_overlap_alone_is_not_common_support():
    truss = [make_asset(f"t{i}", "TRUSS", 50 + i) for i in range(10)]
    truss += [make_asset("t_low", "TRUSS", 1.0),
              make_asset("t_high", "TRUSS", 100.0)]
    frame = [make_asset(f"f{i}", "FRAME", 1 + i * 0.5) for i in range(10)]
    frame += [make_asset("f_high", "FRAME", 100.0)]
    support = core.common_support(truss, frame, truss, frame)
    assert support["observed_range_interval"] == [1.0, 100.0]
    assert support["observed_range_left_all_n"] > 0
    assert support["observed_range_right_all_n"] > 0
    assert support["central_80_empty"] is True


def test_sparse_matching_is_not_estimable():
    left = [make_asset(f"t{i}", "TRUSS", 50 + i * 10, incidence=35.0)
            for i in range(8)]
    right = [make_asset(f"f{i}", "FRAME",
                        50 + i * 10 if i < 3 else 200 + i * 10,
                        incidence=35.0) for i in range(8)]
    pairs = core.match_assets(left, right, 0.34, 1.59)
    assert len(pairs) == 3
    metrics = core.matched_metrics(pairs, "synthetic")
    assert all(not metrics[metric]["estimable"]
               for metric in core.METRICS)
    pair = core.analyze_pair(left + right, left + right, "FRAME",
                             0.34, 1.59)
    assert pair["status"] == "NOT_IDENTIFIABLE"


def test_matching_has_no_duplicate_assets():
    left = [make_asset(f"t{i}", "TRUSS", 50 + (i % 3) * 0.1)
            for i in range(10)]
    right = [make_asset(f"f{i}", "FRAME", 50 + (i % 3) * 0.1)
             for i in range(10)]
    pairs = core.match_assets(left, right, 0.34, 1.59)
    left_ids = [pair["left"]["asset_id"] for pair in pairs]
    right_ids = [pair["right"]["asset_id"] for pair in pairs]
    assert len(left_ids) == len(set(left_ids))
    assert len(right_ids) == len(set(right_ids))
    assert len(pairs) <= min(len(left), len(right))


def test_matching_is_deterministic():
    left = [make_asset(f"t{i}", "TRUSS", 40 + i * 2) for i in range(12)]
    right = [make_asset(f"f{i}", "FRAME", 41 + i * 2) for i in range(12)]
    first = core.match_assets(left, right, 0.34, 1.59)
    second = core.match_assets(left, right, 0.34, 1.59)
    assert [(pair["left"]["asset_id"], pair["right"]["asset_id"])
            for pair in first] == \
        [(pair["left"]["asset_id"], pair["right"]["asset_id"])
         for pair in second]


def test_matching_is_invariant_to_ocv_values():
    left = [make_asset(f"t{i}", "TRUSS", 40 + i * 2) for i in range(12)]
    right = [make_asset(f"f{i}", "FRAME", 41 + i * 2) for i in range(12)]
    original = core.match_assets(left, right, 0.34, 1.59)
    zeroed_left = [{**asset, "A_median_raw": 0.0, "D_median_raw": 0.0,
                    "F_median_raw": 0.0, "S_median_raw": 0.0}
                   for asset in left]
    zeroed_right = [{**asset, "A_median_raw": 0.0, "D_median_raw": 0.0,
                     "F_median_raw": 0.0, "S_median_raw": 0.0}
                    for asset in right]
    rerun = core.match_assets(zeroed_left, zeroed_right, 0.34, 1.59)
    assert [(pair["left"]["asset_id"], pair["right"]["asset_id"])
            for pair in original] == \
        [(pair["left"]["asset_id"], pair["right"]["asset_id"])
         for pair in rerun]


def test_geometry_imbalance_is_detected():
    pairs = []
    for index in range(6):
        left = make_asset(f"t{index}", "TRUSS", 50 + index,
                          incidence=30.0)
        right = make_asset(f"f{index}", "FRAME", 50 + index,
                           incidence=45.0)
        pairs.append({
            "left": left,
            "right": right,
            "absolute_log_length_difference": abs(
                left["log_documented_length"] -
                right["log_documented_length"]),
            "incidence_difference": abs(
                left["incidence_mid_deg"] - right["incidence_mid_deg"]),
        })
    balance = core.matching_balance(pairs)
    assert abs(balance["incidence_standardized_mean_difference"]) > 0.25
    assert balance["geometry_remains_confounder"] is True


def test_zero_length_is_rejected():
    assert core.validate_documented_length(10.0) == 10.0
    with pytest.raises(core.CoreError):
        core.validate_documented_length(0.0)
    with pytest.raises(core.CoreError):
        core.validate_documented_length(-2.0)


def test_missing_ocv_assets_are_not_in_matched_metrics():
    pairs = []
    for index in range(5):
        left = make_asset(f"t{index}", "TRUSS", 50 + index, available=True)
        right = make_asset(f"f{index}", "FRAME", 50 + index,
                           available=False)
        pairs.append({
            "left": left,
            "right": right,
            "absolute_log_length_difference": 0.0,
            "incidence_difference": 0.0,
        })
    metrics = core.matched_metrics(pairs, "synthetic")
    assert all(not metrics[metric]["estimable"]
               for metric in core.METRICS)
    assert all(metrics[metric]["reason"] == "INSUFFICIENT_MATCHED_PAIRS"
               for metric in core.METRICS)


def test_bootstrap_confidence_intervals_are_ordered_and_deterministic():
    values = [1.0, 2.0, 2.0, 4.0, 8.0, 16.0, 32.0]
    first = core.bootstrap_median(values, "seed", replicates=200)
    second = core.bootstrap_median(values, "seed", replicates=200)
    assert first == second
    assert first["low"] is not None
    assert first["low"] <= first["median"] <= first["high"]
    ratio_first = core.bootstrap_median_ratio(
        values, [1.0, 1.0, 2.0, 2.0, 3.0], "ratio", replicates=200)
    ratio_second = core.bootstrap_median_ratio(
        values, [1.0, 1.0, 2.0, 2.0, 3.0], "ratio", replicates=200)
    assert ratio_first == ratio_second
    assert ratio_first["low"] <= ratio_first["high"]
    differences = [1.0, -1.0, 0.0, 2.0, -2.0, 0.5]
    test = core.wilcoxon_signed_rank(differences)
    assert 0.0 <= test["p_value"] <= 1.0


def test_canonical_serialization_is_order_independent():
    first = {"b": [1, 2], "a": {"y": 2, "x": 1}}
    second = {"a": {"x": 1, "y": 2}, "b": [1, 2]}
    assert core.sha256_json(first) == core.sha256_json(second)
    assert core.sha256_json(first) == core.sha256_json(first)


def test_multiple_comparison_global_correction():
    pairs = []
    for index in range(6):
        left = make_asset(f"t{index}", "TRUSS", 50 + index, a=10.0)
        right = make_asset(f"f{index}", "FRAME", 50 + index, a=10.0)
        pairs.append({
            "left": left,
            "right": right,
            "absolute_log_length_difference": 0.0,
            "incidence_difference": 0.0,
        })
    metrics = core.matched_metrics(pairs, "synthetic", global_tests=12)
    for metric in core.METRICS:
        assert metrics[metric]["p_bonferroni_global"] is not None


def test_freeze_boundary_integrity():
    info = core.historical_freeze_info()
    assert info["status"] == "PASS"
    assert info["historical_analysis_sha256"] == \
        core.HISTORICAL_ANALYSIS_SHA
    assert core.ANALYSIS_ID in info["registered_additive_directories"]
    assert info["audit_directory_registered"] is True
    assert info["invalid_additive_entries"] == []
    assert info["relocated_analysis_status"] == "PASS"
