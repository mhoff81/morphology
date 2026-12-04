#!/usr/bin/env python3
"""Paper-3 R4 downstream analyses."""
from __future__ import annotations

import math
import random
import statistics
from collections import Counter, defaultdict

import numpy as np
from scipy import stats as sps

import r4_core as core


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def variability_value(row):
    value = row.get("relative_dispersion")
    if value is None:
        return None, "relative_dispersion_unavailable"
    return float(value), "robust_sd_over_abs_median"


def eligible_variability_rows(variability_rows, metric):
    rows = [row for row in variability_rows
            if row["metric"] == metric and row["eligibility"] == "ELIGIBLE"]
    result = []
    for row in rows:
        value, scale = variability_value(row)
        if value is None:
            continue
        result.append({**row, "variability": value,
                       "variability_scale": scale})
    result.sort(key=lambda row: row["asset_id"])
    return result


def class_counts(rows):
    return {name: sum(1 for row in rows
                      if row["morphology_class"] == name)
            for name in core.CLASS_ORDER}


def design_matrix(rows, include_length=True, include_morphology=False,
                  include_incidence=False, include_orbit=False,
                  classes=None):
    columns = [[1.0] * len(rows)]
    labels = ["intercept"]
    if include_length:
        values, _mean, _sd = core.zscore(
            [row["log_length"] for row in rows])
        columns.append(list(values))
        labels.append("log_length_z")
    if include_morphology:
        present = classes or [name for name in core.CLASS_ORDER
                              if any(row["morphology_class"] == name
                                     for row in rows)]
        if not present:
            return np.column_stack(columns), labels
        reference = present[0]
        for name in present[1:]:
            columns.append([1.0 if row["morphology_class"] == name else 0.0
                            for row in rows])
            labels.append(f"morphology_{name}_vs_{reference}")
    if include_incidence:
        values, _mean, _sd = core.zscore(
            [row["incidence_mid_deg"] for row in rows])
        columns.append(list(values))
        labels.append("incidence_z")
    if include_orbit:
        columns.append([1.0 if row["orbit_direction"] == "DESCENDING" else 0.0
                        for row in rows])
        labels.append("orbit_DESCENDING")
    return np.column_stack(columns), labels


def model_fit(rows, y, **kwargs):
    X, labels = design_matrix(rows, **kwargs)
    fit = core.ols_hc3(X, y)
    fit["labels"] = labels
    return fit


def log_variability(rows):
    return np.asarray([math.log1p(row["variability"]) for row in rows],
                      dtype=float)


def coefficient_for(fit, label):
    if not fit.get("estimable"):
        return None
    try:
        index = fit["labels"].index(label)
    except ValueError:
        return None
    return {
        "term": label,
        "beta": fit["beta"][index],
        "se_hc3": fit["se_hc3"][index],
        "ci_low": fit["ci_low"][index],
        "ci_high": fit["ci_high"][index],
        "p": fit["p_hc3"][index],
    }


def bootstrap_coefficient(rows, y, label, seed_material, replicates=1000,
                          **kwargs):
    rng = random.Random(core.seed_int(seed_material))
    n = len(rows)
    out = []
    for _ in range(replicates):
        indices = [rng.randrange(n) for _ in range(n)]
        sample_rows = [rows[index] for index in indices]
        sample_y = np.asarray([y[index] for index in indices], dtype=float)
        fit = model_fit(sample_rows, sample_y, **kwargs)
        record = coefficient_for(fit, label)
        if record is not None and math.isfinite(record["beta"]):
            out.append(record["beta"])
    if not out:
        return {"low": None, "high": None, "median": None,
                "valid_replicates": 0}
    out.sort()
    return {
        "low": out[int(0.025 * (len(out) - 1))],
        "high": out[int(0.975 * (len(out) - 1))],
        "median": out[int(0.5 * (len(out) - 1))],
        "valid_replicates": len(out),
    }


def summarize_values(values):
    if not values:
        return {"n": 0}
    summary = core.describe(values)
    return {
        "n": summary["n"],
        "median": summary["median"],
        "q1": summary["q1"],
        "q3": summary["q3"],
        "iqr": summary["iqr"],
        "min": summary["min"],
        "max": summary["max"],
    }


# ---------------------------------------------------------------------------
# population eligibility
# ---------------------------------------------------------------------------
def build_population_eligibility(assets, observations, variability_rows):
    status_counts = Counter(row["ocv_status"] for row in observations)
    raw_status_counts = Counter(row["raw_ocv_status"] for row in observations)
    metric_counts = {}
    for metric in core.ALL_METRICS:
        metric_counts[metric] = sum(
            core.metric_availability(asset, metric) for asset in assets)
    class_asset_counts = Counter(asset["morphology_class"] for asset in assets)
    distribution = {}
    for metric in core.ALL_METRICS:
        rows = [row for row in variability_rows if row["metric"] == metric]
        counts = Counter(row["eligibility"] for row in rows)
        distribution[metric] = {
            "eligible": counts.get("ELIGIBLE", 0),
            "limited_evidence": counts.get("LIMITED_EVIDENCE", 0),
            "insufficient_observations":
                counts.get("INSUFFICIENT_OBSERVATIONS", 0),
            "available_observations": metric_counts[metric],
        }
    any_full = sorted(
        asset["asset_id"] for asset in assets
        if core.metric_availability(asset, "P") > 0)
    complete_case = sorted(
        asset["asset_id"] for asset in assets
        if core.metric_availability(asset, "P") >= core.MIN_DISTRIBUTION_N)
    return {
        "schema": "paper3-r4-population-eligibility/1",
        "analysis_id": core.ANALYSIS_ID,
        "population_a": {
            "records": len(observations),
            "assets": len(assets),
            "status_counts": dict(sorted(status_counts.items())),
            "raw_status_counts": dict(sorted(raw_status_counts.items())),
        },
        "population_b": {
            "qualified_spatial_observations": core.EXPECTED_QUALIFIED,
            "per_metric": {metric: metric_counts[metric]
                           for metric in core.SPATIAL_BEHAVIOURAL_CONTRACT},
        },
        "population_c": {
            "full_ocv_observations": metric_counts["P"],
            "per_metric": {metric: metric_counts[metric]
                           for metric in core.ALL_METRICS},
            "assets_with_full_ocv": len(any_full),
            "assets_with_distribution_eligible_p": len(complete_case),
            "complete_case_asset_ids": complete_case,
        },
        "metric_eligibility": distribution,
        "morphology_asset_counts": {
            name: class_asset_counts.get(name, 0)
            for name in core.CLASS_ORDER},
        "geometry_group_counts": dict(sorted(Counter(
            asset["geometry_group_count"] for asset in assets).items())),
        "notes": [
            "All 238 assets remain in population accounting.",
            "Missing OCV values are not imputed and are never replaced by zero.",
            "Population C is the complete six-dimensional subset; it is not "
            "the whole population.",
        ],
    }


# ---------------------------------------------------------------------------
# variance decomposition
# ---------------------------------------------------------------------------
def variance_components(groups):
    groups = [np.asarray(group, dtype=float) for group in groups if len(group)]
    k = len(groups)
    total_n = sum(len(group) for group in groups)
    if k < 2 or total_n <= k:
        return None
    means = [float(group.mean()) for group in groups]
    grand = sum(float(group.sum()) for group in groups) / total_n
    ss_between = sum(len(group) * (mean - grand) ** 2
                     for group, mean in zip(groups, means))
    ss_within = sum(float(((group - mean) ** 2).sum())
                    for group, mean in zip(groups, means))
    df_between = k - 1
    df_within = total_n - k
    ms_between = ss_between / df_between
    ms_within = ss_within / df_within if df_within > 0 else 0.0
    n0 = ((total_n - sum(len(group) ** 2 for group in groups) / total_n) /
          (k - 1)) if k > 1 else 0.0
    sigma_between = max(0.0, (ms_between - ms_within) / n0) if n0 > 0 else 0.0
    sigma_within = max(0.0, ms_within)
    total = sigma_between + sigma_within
    icc = sigma_between / total if total > 0 else None
    reliability = (sigma_between / (sigma_between + sigma_within / n0)
                   if total > 0 and n0 > 0 else None)
    return {
        "assets": k,
        "observations": total_n,
        "grand_mean": grand,
        "ss_between": ss_between,
        "ss_within": ss_within,
        "df_between": df_between,
        "df_within": df_within,
        "ms_between": ms_between,
        "ms_within": ms_within,
        "n0": n0,
        "sigma_between_squared": sigma_between,
        "sigma_within_squared": sigma_within,
        "sigma_total_squared": total,
        "between_sd": math.sqrt(sigma_between),
        "within_sd": math.sqrt(sigma_within),
        "icc": icc,
        "reliability_of_asset_mean": reliability,
        "between_share_of_total": (sigma_between / total
                                   if total > 0 else None),
        "within_share_of_total": (sigma_within / total
                                  if total > 0 else None),
    }


def build_variance_decomposition(assets):
    by_metric = {}
    per_asset_counts = {}
    for metric in core.ALL_METRICS:
        groups = []
        asset_ids = []
        for asset in assets:
            values = [value for _ts, _acq, value, _status
                      in core.metric_values(asset, metric)]
            if len(values) >= 2:
                groups.append(values)
                asset_ids.append(asset["asset_id"])
        point = variance_components(groups)
        per_asset_counts[metric] = {
            "eligible_assets": len(groups),
            "eligible_observations": sum(len(group) for group in groups),
        }
        if point is None:
            by_metric[metric] = {
                "metric": metric,
                "estimable": False,
                **per_asset_counts[metric],
            }
            continue
        rng = random.Random(core.seed_int(
            f"r4-variance-{metric}-bootstrap"))
        iccs = []
        between = []
        within = []
        for _ in range(1000):
            indices = [rng.randrange(len(groups))
                       for _ in range(len(groups))]
            sample = [groups[index] for index in indices]
            result = variance_components(sample)
            if result is None:
                continue
            if result["icc"] is not None:
                iccs.append(result["icc"])
            between.append(result["sigma_between_squared"])
            within.append(result["sigma_within_squared"])
        iccs.sort()
        between.sort()
        within.sort()

        def interval(values):
            if not values:
                return {"low": None, "high": None}
            return {"low": values[int(0.025 * (len(values) - 1))],
                    "high": values[int(0.975 * (len(values) - 1))]}

        by_metric[metric] = {
            "metric": metric,
            "estimable": True,
            **point,
            **per_asset_counts[metric],
            "icc_ci": interval(iccs),
            "sigma_between_squared_ci": interval(between),
            "sigma_within_squared_ci": interval(within),
            "uncertainty_method": (
                "asset-level bootstrap; repeated observations are never "
                "treated as independent assets"),
        }
    return {
        "schema": "paper3-r4-variance-decomposition/1",
        "analysis_id": core.ANALYSIS_ID,
        "model": (
            "one-way random-effects variance components with unequal "
            "observation counts (method of moments; n0 adjustment)"),
        "assumptions": [
            "asset random intercepts are exchangeable",
            "within-asset residuals are independent and identically "
            "distributed conditional on the asset intercept",
            "repeated acquisitions are not independent assets",
        ],
        "by_metric": by_metric,
        "interpretation": (
            "Within-asset variation is temporal variability, not structural "
            "change. ICC is the between-asset share of total variance."),
    }


# ---------------------------------------------------------------------------
# D-specific analysis
# ---------------------------------------------------------------------------
def build_density_analysis(assets, variability_rows, differences,
                           dependence, stationarity):
    d_rows = eligible_variability_rows(variability_rows, "D")
    d_values = [row["variability"] for row in d_rows]
    between_medians = [row["median"] for row in
                       [r for r in variability_rows
                        if r["metric"] == "D" and r["median"] is not None]]
    within = core.describe(d_values) if d_values else {"n": 0}
    between = core.describe(between_medians) if between_medians else {"n": 0}
    d_differences = [row for row in differences if row["metric"] == "D"]
    change_summary = core.describe([row["absolute_change"]
                                    for row in d_differences]) if \
        d_differences else {"n": 0}
    change_rate = core.describe([row["rate_per_year"]
                                 for row in d_differences
                                 if row["rate_per_year"] is not None]) if any(
        row["rate_per_year"] is not None for row in d_differences) else {
            "n": 0}
    dependence_d = dependence["by_metric"]["D"]
    stationarity_d = stationarity["by_metric"]["D"]
    length_spearman = core.spearman(
        [row["log_length"] for row in d_rows],
        [row["variability"] for row in d_rows]) if len(d_rows) >= 3 else {
            "rho": None, "p": None, "n": len(d_rows)}
    length_fit = model_fit(d_rows, log_variability(d_rows),
                           include_length=True)
    length_coefficient = coefficient_for(length_fit, "log_length_z")
    residual_fit = core.ols_hc3(
        np.column_stack([[1.0] * len(d_rows),
                         [row["log_length"] for row in d_rows]]),
        np.asarray([row["median"] for row in d_rows], dtype=float)) \
        if len(d_rows) >= 3 else {"estimable": False}
    residual_variability = []
    if residual_fit.get("estimable"):
        for row, residual in zip(d_rows, residual_fit["residual"]):
            residual_variability.append({
                "asset_id": row["asset_id"],
                "within_dispersion": row["variability"],
                "median_after_length": float(residual),
            })
    classes = {}
    for name in core.CLASS_ORDER:
        subset = [row["variability"] for row in d_rows
                  if row["morphology_class"] == name]
        classes[name] = summarize_values(subset)
    orbit = {}
    for direction in ("ASCENDING", "DESCENDING"):
        subset = [row["variability"] for row in d_rows
                  if row["orbit_direction"] == direction]
        orbit[direction] = summarize_values(subset)
    class_tests = core.kruskal([
        [row["variability"] for row in d_rows
         if row["morphology_class"] == name]
        for name in core.CLASS_ORDER])
    residual_ratio = None
    if within.get("n", 0) >= 2 and between.get("n", 0) >= 2 and \
            between.get("median") not in (None, 0):
        residual_ratio = within["median"] / abs(between["median"])
    return {
        "schema": "paper3-r4-density-temporal-analysis/1",
        "analysis_id": core.ANALYSIS_ID,
        "primary_question": (
            "Does D exhibit meaningful within-asset temporal variability "
            "independently of its cross-sectional association with bridge "
            "length?"),
        "within_asset_variability": within,
        "between_asset_level_variability": between,
        "within_over_between_ratio": residual_ratio,
        "d_change_magnitude": change_summary,
        "d_rate_per_year": change_rate,
        "d_temporal_dependence": dependence_d,
        "d_stationarity": stationarity_d,
        "d_variability_vs_length": {
            "spearman": length_spearman,
            "model": core.clean_fit(length_fit),
            "log_length_coefficient": length_coefficient,
            "interpretation": (
                "Cross-sectional length association at the asset level; this "
                "is not a within-asset temporal effect."),
        },
        "d_median_after_length_adjustment": {
            "model_estimable": bool(residual_fit.get("estimable")),
            "n_assets": len(d_rows),
            "note": (
                "Residual asset medians after regressing median D on logged "
                "documented length are reported descriptively."),
        },
        "d_variability_vs_morphology": {
            "by_class": classes,
            "kruskal": class_tests,
        },
        "d_variability_vs_geometry": {
            "by_orbit": orbit,
            "orbit_test": core.mannwhitney(
                [row["variability"] for row in d_rows
                 if row["orbit_direction"] == "ASCENDING"],
                [row["variability"] for row in d_rows
                 if row["orbit_direction"] == "DESCENDING"]),
            "incidence_spearman": core.spearman(
                [row["incidence_mid_deg"] for row in d_rows],
                [row["variability"] for row in d_rows])
            if len(d_rows) >= 3 else {"rho": None, "p": None,
                                      "n": len(d_rows)},
        },
        "limitations": [
            "D remains a cross-sectionally length-associated dimension.",
            "Within-asset D variability is not interpreted as damage.",
            "Paper 2 event labels are not used to tune this analysis.",
            "Unlabelled Paper 3 observations do not establish event detection.",
        ],
    }


# ---------------------------------------------------------------------------
# morphology
# ---------------------------------------------------------------------------
def build_morphology_analysis(variability_rows):
    by_metric = {}
    for metric in core.ALL_METRICS:
        rows = eligible_variability_rows(variability_rows, metric)
        classes = {}
        for name in core.CLASS_ORDER:
            subset = [row["variability"] for row in rows
                      if row["morphology_class"] == name]
            summary = summarize_values(subset)
            if summary.get("n", 0) >= 2:
                summary["median_ci"] = core.bootstrap_median(
                    subset, f"r4-morph-{metric}-{name}")
            else:
                summary["median_ci"] = {"low": None, "high": None,
                                        "median": None,
                                        "valid_replicates": 0}
            classes[name] = summary
        tests = core.kruskal([
            [row["variability"] for row in rows
             if row["morphology_class"] == name]
            for name in core.CLASS_ORDER])
        pairwise = []
        present = [name for name in core.CLASS_ORDER
                   if classes[name].get("n", 0) >= 2]
        for index, left in enumerate(present):
            for right in present[index + 1:]:
                a = [row["variability"] for row in rows
                     if row["morphology_class"] == left]
                b = [row["variability"] for row in rows
                     if row["morphology_class"] == right]
                test = core.mannwhitney(a, b)
                difference = core.bootstrap_median_difference(
                    a, b, f"r4-morph-{metric}-{left}-{right}")
                pairwise.append({
                    "left": left, "right": right,
                    "n_left": len(a), "n_right": len(b),
                    "median_difference_left_minus_right": difference,
                    "cliffs_delta": core.cliffs_delta(a, b),
                    "mann_whitney_p": test["p"],
                })
        y = log_variability(rows)
        v0 = model_fit(rows, y, include_length=True)
        v1 = model_fit(rows, y, include_length=True,
                       include_morphology=True)
        incremental = core.partial_f_test(v0, v1)
        by_metric[metric] = {
            "metric": metric,
            "eligible_assets": len(rows),
            "class_counts": class_counts(rows),
            "by_class": classes,
            "kruskal": tests,
            "pairwise": pairwise,
            "length_only_model": core.clean_fit(v0),
            "length_plus_morphology_model": core.clean_fit(v1),
            "morphology_incremental_over_length": incremental,
            "small_class_note": (
                "BEAM (16) and BOX_GIRDER (22) are the smallest classes; no "
                "classes are merged."),
        }
    return {
        "schema": "paper3-r4-morphology-temporal-variability/1",
        "analysis_id": core.ANALYSIS_ID,
        "primary_variability_measure": (
            "robust_sd / abs(median) within asset, log1p-transformed for "
            "regression"),
        "by_metric": by_metric,
        "causal_limit": (
            "Morphology associations are observational and not causal. "
            "Small classes limit precision."),
    }


# ---------------------------------------------------------------------------
# length effects
# ---------------------------------------------------------------------------
def build_length_effects(variability_rows):
    by_metric = {}
    for metric in core.ALL_METRICS:
        rows = eligible_variability_rows(variability_rows, metric)
        if len(rows) < 5:
            by_metric[metric] = {
                "metric": metric, "eligible_assets": len(rows),
                "estimable": False}
            continue
        y = log_variability(rows)
        v0 = model_fit(rows, y, include_length=True)
        v1 = model_fit(rows, y, include_length=True,
                       include_morphology=True)
        v2 = model_fit(rows, y, include_length=True,
                       include_morphology=True, include_incidence=True,
                       include_orbit=True)
        v0_v1 = core.partial_f_test(v0, v1)
        v1_v2 = core.partial_f_test(v1, v2)
        coefficient = coefficient_for(v0, "log_length_z")
        ci = bootstrap_coefficient(
            rows, y, "log_length_z", f"r4-length-{metric}",
            replicates=1000, include_length=True)
        raw_spearman = core.spearman(
            [row["log_length"] for row in rows],
            [row["variability"] for row in rows])
        by_metric[metric] = {
            "metric": metric,
            "eligible_assets": len(rows),
            "class_counts": class_counts(rows),
            "raw_spearman": raw_spearman,
            "V0_log_length": core.clean_fit(v0),
            "V1_length_plus_morphology": core.clean_fit(v1),
            "V2_length_morphology_geometry": core.clean_fit(v2),
            "V1_incremental_over_V0": v0_v1,
            "V2_incremental_over_V1": v1_v2,
            "log_length_coefficient_V0": coefficient,
            "log_length_coefficient_bootstrap_ci": ci,
            "direction_note": (
                "A positive coefficient indicates greater variability at "
                "longer documented bridges; a negative coefficient indicates "
                "the opposite. No stability direction is assumed a priori."),
        }
    return {
        "schema": "paper3-r4-length-temporal-effects/1",
        "analysis_id": core.ANALYSIS_ID,
        "predictor": "log(documented DB InfraGO bridge length)",
        "models": {
            "V0": "temporal variability ~ log(length)",
            "V1": "temporal variability ~ log(length) + morphology",
            "V2": "temporal variability ~ log(length) + morphology + "
                  "incidence + orbit direction",
        },
        "response": "log1p(within-asset robust_sd / abs(median))",
        "by_metric": by_metric,
        "interpretation": (
            "Incremental explanatory variation is reported; no causal length "
            "effect is claimed."),
    }


# ---------------------------------------------------------------------------
# small bridge sensitivity
# ---------------------------------------------------------------------------
def build_small_bridge_sensitivity(variability_rows):
    strata = [
        ("S0_ALL", 0.0),
        ("S1_GE_20M", 20.0),
        ("S2_GE_50M", 50.0),
    ]
    by_metric = {}
    for metric in core.ALL_METRICS:
        all_rows = eligible_variability_rows(variability_rows, metric)
        result = {}
        for name, minimum in strata:
            rows = [row for row in all_rows
                    if row["documented_length_m"] >= minimum]
            summary = summarize_values([row["variability"] for row in rows])
            class_counts_stratum = class_counts(rows)
            model = None
            incremental = None
            coefficient = None
            if len(rows) >= 5:
                y = log_variability(rows)
                v0 = model_fit(rows, y, include_length=True)
                v1 = model_fit(rows, y, include_length=True,
                               include_morphology=True)
                model = core.clean_fit(v0)
                incremental = core.partial_f_test(v0, v1)
                coefficient = coefficient_for(v0, "log_length_z")
            identifiable = (
                sum(1 for count in class_counts_stratum.values()
                    if count >= 3) >= 2 and len(rows) >= 8)
            result[name] = {
                "minimum_length_m": minimum,
                "remaining_assets": len(rows),
                "class_counts": class_counts_stratum,
                "variability": summary,
                "log_length_model": model,
                "morphology_incremental": incremental,
                "log_length_coefficient": coefficient,
                "comparison_identifiable": identifiable,
            }
        by_metric[metric] = result
    return {
        "schema": "paper3-r4-small-bridge-sensitivity/1",
        "analysis_id": core.ANALYSIS_ID,
        "predefined_strata": {name: minimum for name, minimum in strata},
        "small_bridge_population_accounting": {
            "documented_lt_20m": sum(
                1 for row in variability_rows
                if row["metric"] == "A" and row["documented_length_m"] < 20),
            "documented_lt_50m": sum(
                1 for row in variability_rows
                if row["metric"] == "A" and row["documented_length_m"] < 50),
        },
        "by_metric": by_metric,
        "notes": [
            "Small bridges are excluded only from the relevant sensitivity "
            "stratum, never from population accounting.",
            "Sparse morphology classes are not merged.",
        ],
    }


# ---------------------------------------------------------------------------
# geometry
# ---------------------------------------------------------------------------
def build_geometry_effects(variability_rows):
    by_metric = {}
    for metric in core.ALL_METRICS:
        rows = eligible_variability_rows(variability_rows, metric)
        if len(rows) < 5:
            by_metric[metric] = {
                "metric": metric, "eligible_assets": len(rows),
                "estimable": False}
            continue
        ascending = [row["variability"] for row in rows
                     if row["orbit_direction"] == "ASCENDING"]
        descending = [row["variability"] for row in rows
                      if row["orbit_direction"] == "DESCENDING"]
        y = log_variability(rows)
        v0 = model_fit(rows, y, include_length=True)
        v_incidence = model_fit(rows, y, include_length=True,
                                include_incidence=True)
        v_orbit = model_fit(rows, y, include_length=True,
                            include_orbit=True)
        v_geometry = model_fit(rows, y, include_length=True,
                               include_incidence=True, include_orbit=True)
        relative_groups = defaultdict(list)
        for row in rows:
            relative_groups[str(row.get("relative_orbit", ""))].append(
                row["variability"])
        relative_orbit = {
            key: summarize_values(values)
            for key, values in sorted(relative_groups.items())
            if len(values) >= 3 and key != ""
        }
        by_metric[metric] = {
            "metric": metric,
            "eligible_assets": len(rows),
            "by_orbit": {
                "ASCENDING": summarize_values(ascending),
                "DESCENDING": summarize_values(descending),
            },
            "orbit_test": core.mannwhitney(ascending, descending),
            "orbit_cliffs_delta": core.cliffs_delta(ascending, descending),
            "incidence_spearman": core.spearman(
                [row["incidence_mid_deg"] for row in rows],
                [row["variability"] for row in rows]),
            "V0_length": core.clean_fit(v0),
            "V_plus_incidence": core.clean_fit(v_incidence),
            "V_plus_orbit": core.clean_fit(v_orbit),
            "V_plus_incidence_orbit": core.clean_fit(v_geometry),
            "incidence_incremental": core.partial_f_test(v0, v_incidence),
            "orbit_incremental": core.partial_f_test(v0, v_orbit),
            "geometry_incremental": core.partial_f_test(v0, v_geometry),
            "relative_orbit_groups": relative_orbit,
        }
    return {
        "schema": "paper3-r4-geometry-temporal-effects/1",
        "analysis_id": core.ANALYSIS_ID,
        "known_limitation": (
            "Each asset has one observation-geometry group. Geometry "
            "associations are predominantly between assets; within-asset "
            "ASC/DESC effects are not inferred."),
        "by_metric": by_metric,
        "causal_limit": (
            "ASC/DESC differences are not attributed to orbit direction alone."),
    }


# ---------------------------------------------------------------------------
# cadence and availability
# ---------------------------------------------------------------------------
def partial_spearman(rows, y_values, x_values):
    if len(rows) < 6:
        return {"rho": None, "p": None, "n": len(rows)}
    y_rank = core.percent_rank(y_values)
    x_rank = core.percent_rank(x_values)
    X, _labels = design_matrix(rows, include_length=True,
                               include_morphology=True)
    y_fit = core.ols_hc3(X, y_rank)
    x_fit = core.ols_hc3(X, x_rank)
    if not y_fit.get("estimable") or not x_fit.get("estimable"):
        return {"rho": None, "p": None, "n": len(rows)}
    return core.spearman(y_fit["residual"], x_fit["residual"])


def subsample_sensitivity(asset, metric):
    values = [value for _ts, _acq, value, _status
              in core.metric_values(asset, metric)]
    if len(values) < 10:
        return None
    full = core.relative_dispersion(values)["relative_dispersion"]
    if full is None:
        return None
    rng = random.Random(core.seed_int(
        f"r4-subsample-{asset['asset_id']}-{metric}"))
    replicates = []
    for _ in range(core.SUBSAMPLE_REPLICATES):
        sample = rng.sample(values, core.COUNT_SENSITIVITY_N)
        value = core.relative_dispersion(sample)["relative_dispersion"]
        if value is not None:
            replicates.append(value)
    if not replicates:
        return None
    return {
        "full": full,
        "subsample_median": float(np.median(replicates)),
        "ratio": (float(np.median(replicates)) / full
                  if full > core.NEAR_ZERO else None),
        "valid_replicates": len(replicates),
    }


def build_cadence_analysis(assets, variability_rows):
    by_metric = {}
    for metric in core.ALL_METRICS:
        rows = eligible_variability_rows(variability_rows, metric)
        if len(rows) < 5:
            by_metric[metric] = {
                "metric": metric, "eligible_assets": len(rows),
                "estimable": False}
            continue
        y = [row["variability"] for row in rows]
        fields = {
            "qualified_observation_count":
                [row["valid_observation_count"] for row in rows],
            "qualified_observation_density":
                [row["qualified_density"] for row in rows],
            "median_qualified_gap_days":
                [row["median_interval_days_qualified"] for row in rows],
            "maximum_qualified_gap_days":
                [row["max_gap_days_qualified"] for row in rows],
            "full_ocv_observation_count":
                [row["n_full"] for row in rows],
            "full_ocv_density": [row["full_density"] for row in rows],
            "persistence_series_count":
                [row["persistence_series_count"] for row in rows],
            "median_acquisition_interval_days":
                [row["median_interval_days_all"] for row in rows],
            "maximum_acquisition_gap_days":
                [row["max_gap_days_all"] for row in rows],
        }
        correlations = {}
        for name, values in fields.items():
            clean = [(row, value) for row, value in zip(rows, values)
                     if value is not None]
            clean_rows = [row for row, _value in clean]
            clean_values = [value for _row, value in clean]
            clean_y = [row["variability"] for row in clean_rows]
            correlations[name] = {
                "spearman": core.spearman(clean_values, clean_y),
                "partial_spearman_length_morphology": partial_spearman(
                    clean_rows, clean_y, clean_values),
            }
        strata = [
            ("5_to_9", 5, 9), ("10_to_19", 10, 19),
            ("20_to_39", 20, 39), ("40_plus", 40, None),
        ]
        count_strata = {}
        for name, low, high in strata:
            subset = [row["variability"] for row in rows
                      if row["valid_observation_count"] >= low and
                      (high is None or row["valid_observation_count"] <= high)]
            count_strata[name] = summarize_values(subset)
        count_test = core.kruskal([
            [row["variability"] for row in rows
             if row["valid_observation_count"] >= low and
             (high is None or row["valid_observation_count"] <= high)]
            for _name, low, high in strata])
        assets_by_id = {asset["asset_id"]: asset for asset in assets}
        subsamples = []
        for row in rows:
            asset = assets_by_id.get(row["asset_id"])
            if asset is not None:
                result = subsample_sensitivity(asset, metric)
                if result is not None:
                    subsamples.append(result)
        ratios = [item["ratio"] for item in subsamples
                  if item["ratio"] is not None]
        by_metric[metric] = {
            "metric": metric,
            "eligible_assets": len(rows),
            "correlations": correlations,
            "observation_count_strata": count_strata,
            "observation_count_kruskal": count_test,
            "downsampling_sensitivity": {
                "subsample_size": core.COUNT_SENSITIVITY_N,
                "replicates": core.SUBSAMPLE_REPLICATES,
                "assets_evaluated": len(subsamples),
                "median_subsample_over_full": (
                    float(np.median(ratios)) if ratios else None),
                "fraction_subsample_variability_larger": (
                    sum(1 for ratio in ratios if ratio > 1.0) / len(ratios)
                    if ratios else None),
                "interpretation": (
                    "Ratios above one indicate that sparse sampling inflates "
                    "measured dispersion relative to the full trajectory."),
            },
            "missingness_summary": {
                "median_qualified_density": float(np.median(
                    [row["qualified_density"] for row in rows
                     if row["qualified_density"] is not None])),
                "median_qualified_count": float(np.median(
                    [row["valid_observation_count"] for row in rows])),
            },
        }
    return {
        "schema": "paper3-r4-cadence-availability-effects/1",
        "analysis_id": core.ANALYSIS_ID,
        "distinctions": {
            "physical_or_observational_variability": (
                "variation in valid OCV values"),
            "sampling_variability": (
                "dependence of measured dispersion on observation count, "
                "cadence and gaps"),
            "technical_measurement_failure": (
                "NO_QUALIFIED_ECHO and NOT_ASSESSABLE records"),
        },
        "by_metric": by_metric,
        "notes": [
            "Missingness is not assumed random.",
            "Low measured variability from sparse observations is not "
            "interpreted as stability.",
            "R1 missingness semantics are preserved.",
        ],
    }


# ---------------------------------------------------------------------------
# spatial versus behavioural
# ---------------------------------------------------------------------------
def build_spatial_behaviour_analysis(assets, variability_rows,
                                     dependence, stationarity):
    index = {(row["asset_id"], row["metric"]): row
             for row in variability_rows}
    complete = []
    for asset in assets:
        asset_rows = {metric: index.get((asset["asset_id"], metric))
                      for metric in core.ALL_METRICS}
        if any(asset_rows[metric] is None for metric in core.ALL_METRICS):
            continue
        if any(asset_rows[metric]["valid_observation_count"] <
               core.MIN_DISTRIBUTION_N for metric in core.ALL_METRICS):
            continue
        spatial = []
        behavioural = []
        for metric in core.SPATIAL_METRICS:
            value, _scale = variability_value(asset_rows[metric])
            if value is not None:
                spatial.append(value)
        for metric in core.BEHAVIOURAL_METRICS:
            value, _scale = variability_value(asset_rows[metric])
            if value is not None:
                behavioural.append(value)
        if len(spatial) < 3 or len(behavioural) < 2:
            continue
        complete.append({
            "asset_id": asset["asset_id"],
            "morphology_class": asset["morphology_class"],
            "documented_length_m": asset["documented_length_m"],
            "spatial_median_relative_dispersion":
                float(np.median(spatial)),
            "behavioural_median_relative_dispersion":
                float(np.median(behavioural)),
            "spatial_dimensions_used": core.SPATIAL_METRICS,
            "behavioural_dimensions_used": core.BEHAVIOURAL_METRICS,
        })
    differences = [
        row["spatial_median_relative_dispersion"] -
        row["behavioural_median_relative_dispersion"]
        for row in complete]
    test = core.wilcoxon(differences)
    ci = core.bootstrap_median(
        differences, "r4-spatial-behavioural-difference")
    all_assets = {asset["asset_id"]: asset for asset in assets}
    complete_ids = {row["asset_id"] for row in complete}
    complete_lengths = [all_assets[asset_id]["documented_length_m"]
                        for asset_id in complete_ids]
    incomplete_lengths = [asset["documented_length_m"]
                          for asset_id, asset in all_assets.items()
                          if asset_id not in complete_ids]
    complete_qualified = [all_assets[asset_id]["n_qualified"]
                          for asset_id in complete_ids]
    incomplete_qualified = [asset["n_qualified"]
                            for asset_id, asset in all_assets.items()
                            if asset_id not in complete_ids]
    return {
        "schema": "paper3-r4-spatial-behaviour-variability/1",
        "analysis_id": core.ANALYSIS_ID,
        "complete_case_assets": len(complete),
        "complete_case_selection": {
            "population_assets": len(assets),
        "complete_case_assets": len(complete),
        "paired_rows": complete,
            "excluded_assets": len(assets) - len(complete),
            "length_mann_whitney": core.mannwhitney(
                complete_lengths, incomplete_lengths),
            "qualified_count_mann_whitney": core.mannwhitney(
                complete_qualified, incomplete_qualified),
            "morphology_counts_complete": class_counts(complete),
            "morphology_counts_all": {
                name: sum(1 for asset in assets
                          if asset["morphology_class"] == name)
                for name in core.CLASS_ORDER},
        },
        "paired_comparison": {
            "spatial_minus_behavioural_difference": summarize_values(
                differences),
            "difference_bootstrap_ci": ci,
            "wilcoxon": test,
            "rank_biserial": core.rank_biserial_paired(differences),
            "fraction_spatial_greater": (
                sum(1 for value in differences if value > 0) /
                len(differences) if differences else None),
        },
        "by_dimension": {
            metric: {
                "variance_decomposition_available": False,
                "dependence": dependence["by_metric"][metric],
                "stationarity": stationarity["by_metric"][metric],
            } for metric in core.ALL_METRICS},
        "notes": [
            "Paired comparisons use the complete six-dimensional assets "
            "with at least five observations per dimension.",
            "Complete-case selection is reported explicitly.",
            "R_G and R_B are not recalculated and their frozen pooled-orbit "
            "contract is unchanged.",
        ],
    }


# ---------------------------------------------------------------------------
# sustained departure diagnostics
# ---------------------------------------------------------------------------
def departure_candidates(values):
    n = len(values)
    if n < core.MIN_DEPARTURE_N:
        return []
    numbers = [value for _ts, _acq, value, _status in values]
    reference_n = max(2, n // 3)
    reference = numbers[:reference_n]
    reference_median = statistics.median(reference)
    reference_mad = core.describe(reference)["mad"]
    reference_sd = 1.4826 * reference_mad
    threshold = core.DEPARTURE_MAD_MULTIPLIER * reference_sd
    candidates = []
    if reference_sd > core.NEAR_ZERO:
        run = []
        for index in range(reference_n, n):
            value = numbers[index]
            if abs(value - reference_median) > threshold:
                run.append(index)
            else:
                if len(run) >= core.DEPARTURE_MIN_CONSECUTIVE:
                    candidates.append(_candidate_record(
                        values, reference_n, run, reference_median,
                        reference_sd, "consecutive_reference_exceedance"))
                run = []
        if len(run) >= core.DEPARTURE_MIN_CONSECUTIVE:
            candidates.append(_candidate_record(
                values, reference_n, run, reference_median, reference_sd,
                "consecutive_reference_exceedance"))
    half = n // 2
    if half >= 3 and n - half >= 3:
        first = numbers[:half]
        second = numbers[half:]
        first_median = statistics.median(first)
        second_median = statistics.median(second)
        overall_mad = core.describe(numbers)["mad"]
        if overall_mad > core.NEAR_ZERO and abs(
                second_median - first_median) >= \
                core.DEPARTURE_SPLIT_MAD * overall_mad:
            candidates.append({
                "pattern": "split_half_level_shift",
                "start_index": half,
                "end_index": n - 1,
                "start_timestamp": core.iso_timestamp(values[half][0]),
                "end_timestamp": core.iso_timestamp(values[-1][0]),
                "duration_days": (
                    (values[-1][0] - values[half][0]).total_seconds() /
                    86400.0),
                "support_observations": n - half,
                "first_half_median": first_median,
                "second_half_median": second_median,
                "shift_over_mad": abs(second_median - first_median) /
                overall_mad,
                "direction": ("INCREASE" if second_median > first_median
                              else "DECREASE"),
            })
    if n >= core.DEPARTURE_WINDOW_OBS + 1:
        windows = [numbers[index:index + core.DEPARTURE_WINDOW_OBS]
                   for index in range(0, n - core.DEPARTURE_WINDOW_OBS + 1)]
        window_mads = [core.describe(window)["mad"] for window in windows]
        baseline = core.describe(numbers)["mad"]
        if baseline > core.NEAR_ZERO:
            maximum = max(window_mads)
            if maximum >= core.DEPARTURE_WINDOW_RATIO * baseline:
                index = window_mads.index(maximum)
                candidates.append({
                    "pattern": "local_dispersion_increase",
                    "start_index": index,
                    "end_index": index + core.DEPARTURE_WINDOW_OBS - 1,
                    "start_timestamp": core.iso_timestamp(values[index][0]),
                    "end_timestamp": core.iso_timestamp(
                        values[index + core.DEPARTURE_WINDOW_OBS - 1][0]),
                    "duration_days": (
                        (values[index + core.DEPARTURE_WINDOW_OBS - 1][0] -
                         values[index][0]).total_seconds() / 86400.0),
                    "support_observations": core.DEPARTURE_WINDOW_OBS,
                    "window_mad": maximum,
                    "baseline_mad": baseline,
                    "dispersion_ratio": maximum / baseline,
                })
    return candidates


def _candidate_record(values, reference_n, indices, reference_median,
                      reference_sd, pattern):
    deviations = [values[index][2] - reference_median for index in indices]
    direction = "INCREASE" if sum(deviations) > 0 else "DECREASE"
    return {
        "pattern": pattern,
        "start_index": indices[0],
        "end_index": indices[-1],
        "start_timestamp": core.iso_timestamp(values[indices[0]][0]),
        "end_timestamp": core.iso_timestamp(values[indices[-1]][0]),
        "duration_days": (
            (values[indices[-1]][0] - values[indices[0]][0]).total_seconds() /
            86400.0),
        "support_observations": len(indices),
        "reference_observations": reference_n,
        "reference_median": reference_median,
        "reference_robust_sd": reference_sd,
        "maximum_absolute_deviation": max(abs(value) for value in deviations),
        "direction": direction,
    }


def build_departure_diagnostics(assets, variability_rows):
    per_asset = []
    by_metric = {}
    for metric in core.ALL_METRICS:
        metric_candidates = []
        for asset in assets:
            values = core.metric_values(asset, metric)
            candidates = departure_candidates(values)
            if not candidates:
                continue
            row = {
                "asset_id": asset["asset_id"],
                "metric": metric,
                "morphology_class": asset["morphology_class"],
                "documented_length_m": asset["documented_length_m"],
                "valid_observation_count": len(values),
                "qualified_observation_count": asset["n_qualified"],
                "full_ocv_observation_count": asset["n_full"],
                "median_qualified_gap_days":
                    asset["median_interval_days_qualified"],
                "maximum_qualified_gap_days":
                    asset["max_gap_days_qualified"],
                "candidate_count": len(candidates),
                "candidate_patterns": sorted(
                    {candidate["pattern"] for candidate in candidates}),
                "candidates": candidates,
            }
            metric_candidates.append(row)
            per_asset.append(row)
        assets_with_candidates = sorted(
            {row["asset_id"] for row in metric_candidates})
        by_metric[metric] = {
            "metric": metric,
            "candidate_assets": len(assets_with_candidates),
            "candidate_asset_ids": assets_with_candidates,
            "candidate_records": len(metric_candidates),
            "patterns": dict(sorted(Counter(
                pattern for row in metric_candidates
                for pattern in row["candidate_patterns"]).items())),
        }
    candidate_ids = sorted({row["asset_id"] for row in per_asset})
    candidate_assets = [asset for asset in assets
                        if asset["asset_id"] in candidate_ids]
    non_candidate_assets = [asset for asset in assets
                            if asset["asset_id"] not in candidate_ids]
    return {
        "schema": "paper3-r4-departure-diagnostics/1",
        "analysis_id": core.ANALYSIS_ID,
        "predeclared_procedure": {
            "reference_fraction": "first third of valid observations",
            "reference_exceedance_mad_multiplier":
                core.DEPARTURE_MAD_MULTIPLIER,
            "minimum_consecutive_observations":
                core.DEPARTURE_MIN_CONSECUTIVE,
            "split_half_shift_mad": core.DEPARTURE_SPLIT_MAD,
            "local_window_observations": core.DEPARTURE_WINDOW_OBS,
            "local_dispersion_ratio": core.DEPARTURE_WINDOW_RATIO,
            "minimum_valid_observations": core.MIN_DEPARTURE_N,
        },
        "assets_with_any_candidate": len(candidate_ids),
        "candidate_asset_ids": candidate_ids,
        "by_metric": by_metric,
        "per_asset": per_asset,
        "cadence_sensitivity": {
            "candidate_median_qualified_count": (
                float(np.median([asset["n_qualified"]
                                 for asset in candidate_assets]))
                if candidate_assets else None),
            "non_candidate_median_qualified_count": (
                float(np.median([asset["n_qualified"]
                                 for asset in non_candidate_assets]))
                if non_candidate_assets else None),
            "candidate_median_max_gap_days": (
                float(np.median([asset["max_gap_days_qualified"]
                                 for asset in candidate_assets
                                 if asset["max_gap_days_qualified"]
                                 is not None]))
                if candidate_assets else None),
            "non_candidate_median_max_gap_days": (
                float(np.median([asset["max_gap_days_qualified"]
                                 for asset in non_candidate_assets
                                 if asset["max_gap_days_qualified"]
                                 is not None]))
                if non_candidate_assets else None),
        },
        "event_attribution": "NOT_ESTABLISHED",
        "alternative_explanations": [
            "observation gaps and irregular cadence",
            "asset-specific measurement variability",
            "between-asset geometry differences (one geometry per asset)",
            "multiple descriptive diagnostics across assets and dimensions",
        ],
        "limitations": [
            "Candidate departures are descriptive research patterns.",
            "No independent event evidence is available.",
            "No operational anomaly detector or intervention label is "
            "introduced.",
            "Sustained OCV changes are not interpreted as structural damage.",
        ],
    }


# ---------------------------------------------------------------------------
# R5 readiness
# ---------------------------------------------------------------------------
def build_r5_readiness(assets, variability_rows, dependence):
    index = {(row["asset_id"], row["metric"]): row
             for row in variability_rows}
    dependence_index = {(row["asset_id"], row["metric"]): row
                        for row in dependence["per_asset"]}
    asset_rows = []
    for asset in assets:
        eligible_dimensions = []
        dimension_details = {}
        reference_feasible = []
        evaluation_feasible = []
        for metric in core.ALL_METRICS:
            row = index.get((asset["asset_id"], metric))
            values = core.metric_values(asset, metric)
            if row is None or not values:
                dimension_details[metric] = {
                    "eligible": False, "reason": "no valid observations"}
                continue
            if row["eligibility"] != "ELIGIBLE":
                dimension_details[metric] = {
                    "eligible": False,
                    "reason": row["eligibility"],
                    "valid_observations": len(values),
                }
                continue
            eligible_dimensions.append(metric)
            times = [value[0] for value in values]
            span = (times[-1] - times[0]).total_seconds() / 86400.0
            split = times[0] + (times[-1] - times[0]) * 0.6
            reference = [value for value in values if value[0] <= split]
            evaluation = [value for value in values if value[0] > split]
            ref_ok = len(reference) >= core.MIN_REFERENCE_N
            eval_ok = len(evaluation) >= core.MIN_EVALUATION_N
            if ref_ok:
                reference_feasible.append(metric)
            if eval_ok:
                evaluation_feasible.append(metric)
            dep = dependence_index.get((asset["asset_id"], metric))
            dimension_details[metric] = {
                "eligible": True,
                "valid_observations": len(values),
                "span_days": span,
                "reference_observations": len(reference),
                "evaluation_observations": len(evaluation),
                "reference_feasible": ref_ok,
                "evaluation_feasible": eval_ok,
                "temporal_dependence_eligible": dep is not None,
                "relative_dispersion": row["relative_dispersion"],
            }
        all_six = len(eligible_dimensions) == len(core.ALL_METRICS)
        spatial_five = len(
            [metric for metric in eligible_dimensions
             if metric in core.SPATIAL_BEHAVIOURAL_CONTRACT]) >= 5
        if (all_six and len(reference_feasible) >= 5 and
                len(evaluation_feasible) >= 5 and
                asset["span_days"] >= core.MIN_R5_SPAN_DAYS):
            classification = "READY_FOR_R5"
        elif (len(eligible_dimensions) >= 1 and
              len(evaluation_feasible) >= 1):
            classification = "LIMITED_TEMPORAL_EVIDENCE"
        else:
            classification = "INSUFFICIENT_TEMPORAL_EVIDENCE"
        asset_rows.append({
            "asset_id": asset["asset_id"],
            "morphology_class": asset["morphology_class"],
            "documented_length_m": asset["documented_length_m"],
            "qualified_observation_count": asset["n_qualified"],
            "full_ocv_observation_count": asset["n_full"],
            "observation_span_days": asset["span_days"],
            "maximum_qualified_gap_days":
                asset["max_gap_days_qualified"],
            "eligible_dimension_count": len(eligible_dimensions),
            "eligible_dimensions": eligible_dimensions,
            "all_six_dimensions_eligible": all_six,
            "five_spatial_behavioural_dimensions_eligible": spatial_five,
            "reference_feasible_dimension_count": len(reference_feasible),
            "evaluation_feasible_dimension_count": len(evaluation_feasible),
            "classification": classification,
            "dimension_details": dimension_details,
        })
    counts = Counter(row["classification"] for row in asset_rows)
    return {
        "schema": "paper3-r4-r5-readiness/1",
        "analysis_id": core.ANALYSIS_ID,
        "criteria": {
            "ready": (
                "all six dimensions distribution-eligible, at least five "
                "dimensions with >=5 reference and >=3 held-out evaluation "
                "observations, and span >=365 days"),
            "limited": (
                "at least one eligible dimension with a feasible held-out "
                "evaluation subset"),
            "insufficient": "no eligible dimension with feasible evaluation",
            "minimum_reference_observations": core.MIN_REFERENCE_N,
            "minimum_evaluation_observations": core.MIN_EVALUATION_N,
            "minimum_span_days": core.MIN_R5_SPAN_DAYS,
            "reference_fraction": 0.6,
        },
        "classification_counts": {
            "READY_FOR_R5": counts.get("READY_FOR_R5", 0),
            "LIMITED_TEMPORAL_EVIDENCE":
                counts.get("LIMITED_TEMPORAL_EVIDENCE", 0),
            "INSUFFICIENT_TEMPORAL_EVIDENCE":
                counts.get("INSUFFICIENT_TEMPORAL_EVIDENCE", 0),
        },
        "assets": asset_rows,
        "note": (
            "These are research study-design categories, not commercial "
            "monitoring eligibility. Evaluation observations are not used to "
            "define future reference statistics."),
    }


# ---------------------------------------------------------------------------
# hypothesis assessment
# ---------------------------------------------------------------------------
def hypothesis(status, evidence, contradictory, effect, uncertainty,
               limitations, alternative):
    return {
        "status": status,
        "supporting_evidence": evidence,
        "contradictory_evidence": contradictory,
        "effect_sizes": effect,
        "uncertainty": uncertainty,
        "eligibility_limitations": limitations,
        "alternative_explanations": alternative,
    }


def build_hypotheses(variance, morphology, length, geometry, cadence,
                     spatial, departures):
    icc_values = {metric: row.get("icc")
                  for metric, row in variance["by_metric"].items()
                  if row.get("estimable")}
    usable_icc = [value for value in icc_values.values()
                  if value is not None]
    median_icc = float(np.median(usable_icc)) if usable_icc else None
    high_icc = [metric for metric, value in icc_values.items()
                if value is not None and value >= 0.5]
    morph_deltas = {
        metric: (row.get("morphology_incremental_over_length") or {}).get(
            "partial_r2")
        for metric, row in morphology["by_metric"].items()}
    morph_material = {
        metric: value for metric, value in morph_deltas.items()
        if value is not None and value >= 0.05}
    length_spearman = {
        metric: (row.get("raw_spearman") or {}).get("rho")
        for metric, row in length["by_metric"].items()
        if row.get("eligible_assets", 0) >= 5}
    geometry_delta = {
        metric: (row.get("geometry_incremental") or {}).get("partial_r2")
        for metric, row in geometry["by_metric"].items()}
    geometry_material = {
        metric: value for metric, value in geometry_delta.items()
        if value is not None and value >= 0.02}
    geometry_strong = {
        metric: value for metric, value in geometry_delta.items()
        if value is not None and value >= 0.05}
    morph_median = (float(np.median(list(morph_material.values())))
                    if morph_material else 0.0)
    cadence_rho = {}
    for metric, row in cadence["by_metric"].items():
        correlations = row.get("correlations") or {}
        values = []
        for name in ("qualified_observation_count",
                     "qualified_observation_density",
                     "median_qualified_gap_days",
                     "maximum_qualified_gap_days"):
            record = correlations.get(name) or {}
            rho = (record.get("spearman") or {}).get("rho")
            if rho is not None:
                values.append(abs(rho))
        cadence_rho[metric] = max(values) if values else None
    cadence_material = {
        metric: value for metric, value in cadence_rho.items()
        if value is not None and value >= 0.3}
    paired = spatial["paired_comparison"]
    spatial_effect = {
        "median_difference": (paired[
            "spatial_minus_behavioural_difference"] or {}).get("median"),
        "wilcoxon_p": paired["wilcoxon"]["p"],
        "rank_biserial": paired["rank_biserial"],
        "fraction_spatial_greater": paired["fraction_spatial_greater"],
    }
    spatial_supported = (
        spatial_effect["wilcoxon_p"] is not None and
        spatial_effect["wilcoxon_p"] < 0.05 and
        abs(spatial_effect["rank_biserial"] or 0) >= 0.33)
    departure_prevalence = departures["assets_with_any_candidate"]
    return {
        "schema": "paper3-r4-hypothesis-assessment/1",
        "analysis_id": core.ANALYSIS_ID,
        "R4-H0": hypothesis(
            "SUPPORTED" if (median_icc is not None and median_icc >= 0.5 and
                            morph_median < 0.25) else "INCONCLUSIVE",
            [
                f"Median ICC across dimensions is {median_icc:.3f}; "
                f"between-asset variation is the majority share for most "
                f"dimensions (ICC >= 0.5 for {len(high_icc)} of "
                f"{len(icc_values)}).",
                "The median adjusted morphology partial R2 is "
                f"{morph_median:.3f}, far below the asset-specific share.",
            ],
            ["Morphology still adds modest incremental variation for some "
             "dimensions."] if morph_material else [],
            {"icc_by_metric": icc_values,
             "morphology_incremental_over_length": morph_deltas},
            {"icc_uncertainty": "asset-level bootstrap intervals reported in "
                                "variance_decomposition.json"},
            ["ICC is for the observed window and does not separate stable "
             "asset effects from slow drift."],
            ["Unobserved asset characteristics and spatial heterogeneity."]),
        "R4-H1": hypothesis(
            "SUPPORTED" if len(morph_material) >= 1 else
            ("INCONCLUSIVE" if morph_deltas else "NOT_SUPPORTED"),
            [f"Adjusted morphology partial R2 >= 0.05 for "
             f"{sorted(morph_material)}."] if morph_material else
            ["No dimension reached the predeclared adjusted effect-size "
             "threshold."],
            ["Class contrasts are imprecise for BEAM and BOX_GIRDER."],
            {"adjusted_morphology_partial_r2": morph_deltas},
            {"method": "asset-level Mann-Whitney, Cliff's delta and "
                       "length-adjusted regression"},
            ["Sparse morphology classes; observational design."],
            ["Length and morphology are correlated in the sampled "
             "population."]),
        "R4-H2": hypothesis(
            "SUPPORTED" if any(value is not None and abs(value) >= 0.2
                               for value in length_spearman.values())
            else "NOT_SUPPORTED",
            ["Asset-level length association reached |rho| >= 0.2 for "
             f"{[m for m, v in length_spearman.items() if v is not None and abs(v) >= 0.2]}."],
            ["Length associations are cross-sectional and may be "
             "confounded."],
            {"length_spearman_by_metric": length_spearman},
            {"method": "bootstrap log-length coefficient intervals"},
            ["Documented length is not an experimental treatment."],
            ["Morphology, geometry and observation availability covary with "
             "length."]),
        "R4-H3": hypothesis(
            "SUPPORTED" if (len(geometry_material) >= 2 or
                            geometry_strong) else
            "INCONCLUSIVE" if geometry_delta else "NOT_SUPPORTED",
            [f"Geometry incremental R2 >= 0.02 for "
             f"{sorted(geometry_material)}."
             + (f" Only {sorted(geometry_material)} reached a small effect; "
                "this is not a broad geometry signal."
                if len(geometry_material) == 1 and not geometry_strong
                else "")] if geometry_material else
            ["No dimension reached the geometry incremental threshold."],
            ["One geometry group per asset prevents within-asset geometry "
             "identification."],
            {"geometry_incremental_partial_r2": geometry_delta},
            {"method": "HC3 regression and bootstrap intervals"},
            ["Geometry associations are between-asset associations."],
            ["Orbit direction, incidence and relative orbit are confounded "
             "with location and morphology."]),
        "R4-H4": hypothesis(
            "SUPPORTED" if len(cadence_material) >= 2 else
            "INCONCLUSIVE",
            [f"Absolute cadence/availability association >= 0.3 for "
             f"{sorted(cadence_material)}."] if cadence_material else
            ["Cadence associations are weak or not estimable."],
            ["Sparse sampling can inflate measured dispersion; this is a "
             "sampling effect, not physical variability."],
            {"maximum_absolute_cadence_rho": cadence_rho,
             "material_dimensions": sorted(cadence_material)},
            {"method": "Spearman, partial Spearman and downsampling"},
            ["Missingness may be non-random."],
            ["Low measured variability from sparse observations is not "
             "stability."]),
        "R4-H5": hypothesis(
            "SUPPORTED" if spatial_supported else "INCONCLUSIVE",
            ["Paired spatial versus behavioural comparison is reported with "
             "bootstrap uncertainty."],
            ["The result depends on the chosen dimensionless robust "
             "dispersion."],
            {"spatial_behavioural": spatial_effect},
            {"method": "paired Wilcoxon and asset-level bootstrap"},
            [f"Complete-case selection includes "
             f"{spatial['complete_case_assets']} of 238 assets."],
            ["Metric-specific measurement scales and missingness."]),
        "R4-H6": hypothesis(
            "SUPPORTED" if departure_prevalence > 0 else "NOT_SUPPORTED",
            [f"{departure_prevalence} assets contain at least one "
             "predeclared candidate sustained departure pattern."],
            ["No independent event evidence is available."],
            {"assets_with_any_candidate": departure_prevalence,
             "by_metric": {metric: row["candidate_assets"]
                           for metric, row in departures["by_metric"].items()}},
            {"method": "predefined descriptive diagnostics; no threshold "
                       "optimization"},
            ["Multiple descriptive diagnostics increase the chance of "
             "candidate patterns."],
            ["Observation gaps, asset-specific variability and between-asset "
             "geometry differences."]),
        "concept_separation": {
            "TEMPORAL_VARIABILITY": "dispersion of valid OCV values",
            "TEMPORAL_DEPENDENCE": "association between successive values",
            "POSSIBLE_NONSTATIONARITY": "descriptive evidence of drift or "
                                        "level/dispersion changes",
            "EVENT_ATTRIBUTION": "NOT_ESTABLISHED; no independent event "
                                 "evidence",
        },
        "summary": {
            "high_icc_dimensions": sorted(high_icc),
            "morphology_material_dimensions": sorted(morph_material),
            "geometry_material_dimensions": sorted(geometry_material),
            "cadence_material_dimensions": sorted(cadence_material),
            "spatial_behavioural_supported": spatial_supported,
            "departure_candidate_assets": departure_prevalence,
        },
    }


# ---------------------------------------------------------------------------
# statistical summary and validation
# ---------------------------------------------------------------------------
def build_statistical_summary(assets, observations, variability_rows,
                              variance, morphology, length, geometry,
                              cadence, spatial, departure, readiness,
                              dependence, stationarity, hypotheses):
    eligible_counts = {
        metric: sum(1 for row in variability_rows
                    if row["metric"] == metric and
                    row["eligibility"] == "ELIGIBLE")
        for metric in core.ALL_METRICS}
    median_dispersion = {}
    median_nonzero = {}
    fraction_nonzero = {}
    for metric in core.ALL_METRICS:
        rows = eligible_variability_rows(variability_rows, metric)
        values = [row["variability"] for row in rows]
        median_dispersion[metric] = (
            float(np.median(values)) if values else None)
        nonzero = [value for value in values if value > core.NEAR_ZERO]
        median_nonzero[metric] = (
            float(np.median(nonzero)) if nonzero else None)
        fraction_nonzero[metric] = (
            len(nonzero) / len(values) if values else None)
    ranked_all = sorted(
        ((metric, value) for metric, value in median_dispersion.items()
         if value is not None), key=lambda item: item[1], reverse=True)
    ranked_nonzero = sorted(
        ((metric, value) for metric, value in median_nonzero.items()
         if value is not None), key=lambda item: item[1], reverse=True)
    return {
        "schema": "paper3-r4-statistical-summary/1",
        "analysis_id": core.ANALYSIS_ID,
        "population": {
            "assets": len(assets),
            "observations": len(observations),
            "qualified_observations": sum(
                asset["n_qualified"] for asset in assets),
            "full_ocv_observations": sum(asset["n_full"] for asset in assets),
            "persistence_series": sum(
                asset["persistence_series_count"] for asset in assets),
        },
        "eligible_assets_by_dimension": eligible_counts,
        "median_relative_dispersion_by_dimension": median_dispersion,
        "fraction_nonzero_relative_dispersion": fraction_nonzero,
        "median_relative_dispersion_among_nonzero": median_nonzero,
        "dimensions_ranked_by_median_relative_dispersion": ranked_all,
        "dimensions_ranked_by_median_nonzero_relative_dispersion":
            ranked_nonzero,
        "variance_decomposition": {
            metric: {
                "icc": row.get("icc"),
                "icc_ci": row.get("icc_ci"),
                "within_share": row.get("within_share_of_total"),
                "between_share": row.get("between_share_of_total"),
            } for metric, row in variance["by_metric"].items()
            if row.get("estimable")},
        "temporal_dependence": {
            metric: row["temporal_dependence"]
            for metric, row in dependence["by_metric"].items()},
        "stationarity": {
            metric: row["classification_counts"]
            for metric, row in stationarity["by_metric"].items()},
        "morphology": {
            metric: {
                "kruskal_p": (row.get("kruskal") or {}).get("p"),
                "incremental_partial_r2": (
                    row.get("morphology_incremental_over_length") or {}
                ).get("partial_r2"),
            } for metric, row in morphology["by_metric"].items()},
        "length": {
            metric: {
                "spearman_rho": (row.get("raw_spearman") or {}).get("rho"),
                "spearman_p": (row.get("raw_spearman") or {}).get("p"),
                "V0_r2": (row.get("V0_log_length") or {}).get("r2"),
            } for metric, row in length["by_metric"].items()},
        "geometry": {
            metric: {
                "orbit_p": (row.get("orbit_test") or {}).get("p"),
                "incidence_rho": (
                    row.get("incidence_spearman") or {}).get("rho"),
                "geometry_incremental_partial_r2": (
                    row.get("geometry_incremental") or {}).get("partial_r2"),
            } for metric, row in geometry["by_metric"].items()},
        "cadence": {
            metric: {
                "median_subsample_over_full": (
                    row.get("downsampling_sensitivity") or {}).get(
                    "median_subsample_over_full"),
                "count_test_p": (
                    row.get("observation_count_kruskal") or {}).get("p"),
            } for metric, row in cadence["by_metric"].items()},
        "spatial_behavioural": spatial["paired_comparison"],
        "departure_candidates": {
            "assets_with_any_candidate":
                departure["assets_with_any_candidate"],
            "by_metric": {metric: row["candidate_assets"]
                          for metric, row in departure["by_metric"].items()},
        },
        "r5_readiness": readiness["classification_counts"],
        "hypothesis_statuses": {
            name: value["status"] for name, value in hypotheses.items()
            if name.startswith("R4-")},
    }


def validate(assets, observations, variability_rows, differences,
             coverage_rows, variance, readiness, hypotheses,
             freeze_info, verified, figures):
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_reconciled", len(assets) == core.EXPECTED_ASSETS,
          {"assets": len(assets)})
    check("observations_reconciled",
          len(observations) == core.EXPECTED_OBSERVATIONS,
          {"observations": len(observations)})
    check("qualified_reconciled",
          sum(asset["n_qualified"] for asset in assets) ==
          core.EXPECTED_QUALIFIED,
          {"qualified": sum(asset["n_qualified"] for asset in assets)})
    check("full_ocv_reconciled",
          sum(asset["n_full"] for asset in assets) == core.EXPECTED_FULL,
          {"full": sum(asset["n_full"] for asset in assets)})
    check("persistence_series_reconciled",
          sum(asset["persistence_series_count"] for asset in assets) ==
          core.EXPECTED_PERSISTENCE_SERIES,
          {"series": sum(asset["persistence_series_count"]
                         for asset in assets)})
    class_counts = Counter(asset["morphology_class"] for asset in assets)
    check("morphology_classes_reconciled",
          dict(class_counts) == core.EXPECTED_CLASS_COUNTS,
          {"classes": dict(sorted(class_counts.items()))})
    metric_counts = {
        metric: sum(core.metric_availability(asset, metric)
                    for asset in assets)
        for metric in core.ALL_METRICS}
    check("metric_eligibility_A",
          metric_counts["A"] == core.EXPECTED_QUALIFIED,
          {"A": metric_counts["A"]})
    check("metric_eligibility_D",
          metric_counts["D"] == core.EXPECTED_QUALIFIED,
          {"D": metric_counts["D"]})
    check("metric_eligibility_F",
          metric_counts["F"] == core.EXPECTED_QUALIFIED,
          {"F": metric_counts["F"]})
    check("metric_eligibility_S",
          metric_counts["S"] == core.EXPECTED_QUALIFIED,
          {"S": metric_counts["S"]})
    check("metric_eligibility_gamma2",
          metric_counts["gamma2"] == core.EXPECTED_QUALIFIED,
          {"gamma2": metric_counts["gamma2"]})
    check("metric_eligibility_P",
          metric_counts["P"] == core.EXPECTED_FULL,
          {"P": metric_counts["P"]})
    ordering_ok = True
    duplicate_count = 0
    timestamp_ok = True
    for asset in assets:
        seen = set()
        previous = None
        for row in asset["observations"]:
            if previous is not None and (row["timestamp"], row["acquisition_id"]) < previous:
                ordering_ok = False
            previous = (row["timestamp"], row["acquisition_id"])
            if row["acquisition_id"] in seen:
                duplicate_count += 1
            seen.add(row["acquisition_id"])
            if row["timestamp"].tzinfo is None:
                timestamp_ok = False
    check("acquisition_ordering", ordering_ok, {"ordering": ordering_ok})
    check("timestamp_handling", timestamp_ok,
          {"all_utc": timestamp_ok})
    check("no_duplicate_asset_acquisitions", duplicate_count == 0,
          {"duplicates": duplicate_count})
    expected_differences = sum(
        max(0, core.metric_availability(asset, metric) - 1)
        for asset in assets for metric in core.ALL_METRICS)
    check("difference_count",
          len(differences) == expected_differences,
          {"differences": len(differences),
           "expected": expected_differences})
    rates_ok = all(
        row["elapsed_days"] >= 0 and
        (row["rate_per_year"] is None or
         row["elapsed_days"] >= core.MIN_RATE_INTERVAL_DAYS)
        for row in differences)
    check("irregular_cadence_rate_safeguard", rates_ok,
          {"rates_ok": rates_ok})
    check("coverage_rows", len(coverage_rows) == len(assets),
          {"coverage_rows": len(coverage_rows)})
    check("no_interpolation_marker",
          all("no interpolation" in row["provenance"]
              for row in differences[:100]),
          {"sampled_differences": min(100, len(differences))})
    variance_ok = True
    for metric, row in variance["by_metric"].items():
        if row.get("estimable"):
            if row["icc"] is not None and not (0.0 <= row["icc"] <= 1.0):
                variance_ok = False
            if abs(row["sigma_between_squared"] +
                   row["sigma_within_squared"] -
                   row["sigma_total_squared"]) > 1e-9 * max(
                       1.0, row["sigma_total_squared"]):
                variance_ok = False
    check("variance_component_identity", variance_ok,
          {"variance_components_valid": variance_ok})
    readiness_counts = readiness["classification_counts"]
    check("r5_readiness_partition",
          sum(readiness_counts.values()) == len(assets),
          readiness_counts)
    check("hypothesis_set_complete",
          all(name in hypotheses for name in
              ["R4-H0", "R4-H1", "R4-H2", "R4-H3", "R4-H4", "R4-H5",
               "R4-H6"]), {"hypotheses": sorted(hypotheses)})
    check("figure_count", len(figures) == 16, {"figures": len(figures)})
    check("freeze_boundary",
          freeze_info.get("status") == "PASS" and
          freeze_info.get("historical_analysis_sha256") ==
          core.HISTORICAL_ANALYSIS_SHA,
          {"historical_analysis_sha256":
               freeze_info.get("historical_analysis_sha256"),
           "status": freeze_info.get("status")})
    check("input_integrity",
          all(item["status"] == "PASS" for item in verified["checks"]),
          {"checks": len(verified["checks"])})
    return {
        "schema": "paper3-r4-validation/1",
        "analysis_id": core.ANALYSIS_ID,
        "status": "PASS" if all(item["status"] == "PASS"
                                for item in checks) else "FAIL",
        "checks": checks,
    }
