"""Analytical stages for the morphology identifiability experiment."""
from __future__ import annotations

import math
import random
import statistics
import sys
from collections import Counter, defaultdict

import numpy as np
from scipy import stats as sps

from core import (
    BOOTSTRAP_REPLICATES, CLASS_INDEX, CLASS_ORDER, INNER_FOLDS, K,
    LDA_GRID, LOGISTIC_GRID, MIN_OBSERVATION_THRESHOLDS, OCV_FEATURES,
    OUTER_FOLDS, PERMUTATION_REPLICATES, PRIMARY_FEATURES,
    bootstrap_delta, bootstrap_metric, classification_metrics,
    cross_validate, fit_predict, outer_fold_pairs, seed_from,
    select_hyperparameter, _median,
)


def permutation_test(rows, labels, observed, seed_material,
                     replicates=PERMUTATION_REPLICATES):
    rng = random.Random(seed_from(seed_material))
    observed_stats = {
        "delta_balanced_accuracy_m2_m0":
            observed["M2"]["metrics"]["balanced_accuracy"] -
            observed["M0"]["metrics"]["balanced_accuracy"],
        "delta_balanced_accuracy_m3_m1":
            observed["M3"]["metrics"]["balanced_accuracy"] -
            observed["M1"]["metrics"]["balanced_accuracy"],
        "delta_log_loss_m1_m3":
            observed["M1"]["metrics"]["log_loss"] -
            observed["M3"]["metrics"]["log_loss"],
    }
    null = defaultdict(list)
    for permutation in range(replicates):
        permuted = list(labels)
        rng.shuffle(permuted)
        pairs, _folds = outer_fold_pairs(
            permuted, OUTER_FOLDS, f"{seed_material}|perm{permutation}")
        results = {}
        for model in ("M0", "M1", "M2", "M3"):
            if model == "M0":
                results[model] = cross_validate(
                    rows, "M1", "prior", [], pairs,
                    f"{seed_material}|perm{permutation}|M0", labels=permuted)
            else:
                feature_set = {"M1": "M1", "M2": "M2", "M3": "M3"}[model]
                results[model] = cross_validate(
                    rows, feature_set, "logistic", LOGISTIC_GRID, pairs,
                    f"{seed_material}|perm{permutation}|{model}",
                    labels=permuted)
        null["delta_balanced_accuracy_m2_m0"].append(
            results["M2"]["metrics"]["balanced_accuracy"] -
            results["M0"]["metrics"]["balanced_accuracy"])
        null["delta_balanced_accuracy_m3_m1"].append(
            results["M3"]["metrics"]["balanced_accuracy"] -
            results["M1"]["metrics"]["balanced_accuracy"])
        null["delta_log_loss_m1_m3"].append(
            results["M1"]["metrics"]["log_loss"] -
            results["M3"]["metrics"]["log_loss"])
    output = {"schema": "paper3-identifiability-permutation-tests/1",
              "permutations": replicates,
              "seed_material": seed_material,
              "null_hypothesis":
                  "Morphology labels are exchangeable across assets; the complete "
                  "nested asset-level training/evaluation procedure is rerun under "
                  "the permuted labels.",
              "tests": {}}
    for key, value in observed_stats.items():
        distribution = null[key]
        exceed = sum(1 for item in distribution if item >= value)
        output["tests"][key] = {
            "observed": value,
            "permutation_mean": float(np.mean(distribution)),
            "permutation_sd": float(np.std(distribution, ddof=1))
            if len(distribution) > 1 else 0.0,
            "empirical_p": (exceed + 1) / (replicates + 1),
            "distribution": [float(item) for item in distribution],
        }
    output["bonferroni_alpha_two_primary_tests"] = 0.05 / 2
    return output


def confusion_diagnostics(models, rows, labels, r2_pairwise):
    output = {"schema": "paper3-identifiability-confusion/1",
              "matrices": {}, "pair_diagnostics": {}}
    for model in ("M1", "M2", "M3", "M4", "M5"):
        metrics = models[model]["metrics"]
        output["matrices"][model] = {
            "labels": CLASS_ORDER,
            "confusion_matrix": metrics["confusion_matrix"],
            "per_class_recall": metrics["per_class_recall"]}
    pairs = [("TRUSS", "BOX_GIRDER"), ("ARCH", "FRAME"),
             ("FRAME", "PLATE_GIRDER")]
    probabilities = models["M3"]["probabilities"]
    predictions = probabilities.argmax(axis=1)
    y = np.asarray([CLASS_INDEX[label] for label in labels])
    for left, right in pairs:
        left_index, right_index = CLASS_INDEX[left], CLASS_INDEX[right]
        left_mask = y == left_index
        right_mask = y == right_index
        pair = {
            "left": left, "right": right,
            "n_left": int(left_mask.sum()), "n_right": int(right_mask.sum()),
            "true_left_predicted_right": int(
                (predictions[left_mask] == right_index).sum()),
            "true_right_predicted_left": int(
                (predictions[right_mask] == left_index).sum()),
            "left_to_right_rate": float(
                (predictions[left_mask] == right_index).mean())
            if left_mask.any() else None,
            "right_to_left_rate": float(
                (predictions[right_mask] == left_index).mean())
            if right_mask.any() else None,
            "mean_probability_of_right_when_left": float(
                probabilities[left_mask, right_index].mean())
            if left_mask.any() else None,
            "mean_probability_of_left_when_right": float(
                probabilities[right_mask, left_index].mean())
            if right_mask.any() else None,
            "geometry": {}, "ocv_overlap": {}}
        for class_name, mask in ((left, left_mask), (right, right_mask)):
            subset = [rows[i] for i in range(len(rows)) if mask[i]]
            pair["geometry"][class_name] = {
                "n": len(subset),
                "median_length_m": _median(
                    [row["length_m"] for row in subset]),
                "median_incidence_mid_deg": _median(
                    [row["incidence_mid_deg"] for row in subset]),
                "orbit_direction_counts": dict(Counter(
                    row["orbit_direction"] for row in subset)),
                "subswath_counts": dict(Counter(
                    row["subswath"] for row in subset))}
        key = f"{left}|{right}"
        reverse = f"{right}|{left}"
        if key in r2_pairwise:
            pair["ocv_overlap"] = r2_pairwise[key]
        elif reverse in r2_pairwise:
            pair["ocv_overlap"] = r2_pairwise[reverse]
        output["pair_diagnostics"][key] = pair
    return output


def build_model_specifications():
    return {
        "schema": "paper3-identifiability-model-specifications/1",
        "primary_unit": "asset",
        "outer_cv": {"folds": OUTER_FOLDS, "stratified": True,
                     "group": "asset", "seed": "identifiability|outer"},
        "inner_cv": {"folds": INNER_FOLDS, "stratified": True,
                     "group": "asset", "selection_metric": "log_loss"},
        "models": {
            "M0": {"description": "empirical class-prior baseline",
                   "hyperparameters": []},
            "M1": {"description": "geometry + bridge length",
                   "features": "geometry_only"},
            "M2": {"description": "A/F/S/D medians only",
                   "features": "A,F,S,D"},
            "M3": {"description": "A/F/S/D + geometry + length",
                   "features": "A,F,S,D,geometry"},
            "M4": {"description": "A/F/S/D medians and IQRs",
                   "features": "A,F,S,D,A_iqr,F_iqr,S_iqr,D_iqr"},
            "M5": {"description": "M4 + geometry + length",
                   "features": "M4,geometry"}},
        "classifiers": {
            "logistic": {
                "type": "regularized multinomial logistic regression",
                "regularization": "L2 on coefficients, intercept unpenalized",
                "lambda_grid": LOGISTIC_GRID,
                "class_weighting": "balanced within training fold",
                "optimizer": "L-BFGS-B, deterministic"},
            "lda": {
                "type": "shrinkage linear discriminant analysis",
                "shrinkage_grid": LDA_GRID,
                "priors": "uniform across classes present in training fold",
                "covariance": "diagonal shrinkage"}},
        "preprocessing": {
            "imputation": "training-fold median (defensive; no OCV imputation)",
            "scaling": "training-fold standardization for continuous features",
            "categorical_encoding": "training-fold one-hot for relative orbit",
            "leakage_rule": "all preprocessing fitted inside training folds only"},
        "metrics": ["balanced_accuracy", "macro_f1", "top2_accuracy",
                    "multiclass_log_loss", "multiclass_brier",
                    "ece_10bin", "confusion_matrix", "per_class_recall"],
        "metrics_note": "No raw accuracy is used as a primary metric.",
        "permutation": {
            "permutations": PERMUTATION_REPLICATES, "unit": "asset labels",
            "null": "labels exchangeable across assets; complete nested procedure rerun",
            "seed": "identifiability|permutation"},
        "bootstrap": {"replicates": BOOTSTRAP_REPLICATES, "unit": "asset"},
        "software": {"python": sys.version.split()[0],
                     "numpy": np.__version__,
                     "scipy": __import__("scipy").__version__,
                     "matplotlib": __import__("matplotlib").__version__}}


def analyze_primary(cohort, labels, folds, seed_material):
    models = {}
    for name, feature_set, model_type, grid in (
            ("M0", "M1", "prior", []),
            ("M1", "M1", "logistic", LOGISTIC_GRID),
            ("M2", "M2", "logistic", LOGISTIC_GRID),
            ("M3", "M3", "logistic", LOGISTIC_GRID),
            ("M4", "M4", "logistic", LOGISTIC_GRID),
            ("M5", "M5", "logistic", LOGISTIC_GRID)):
        cv = cross_validate(cohort, feature_set, model_type, grid, folds,
                            f"{seed_material}|{name}", labels=labels)
        y = np.asarray([CLASS_INDEX[label] for label in labels])
        bootstrap = {}
        for metric in ("balanced_accuracy", "macro_f1", "top2_accuracy",
                       "log_loss", "multiclass_brier"):
            bootstrap[metric] = bootstrap_metric(
                y, cv["probabilities"], metric,
                f"bootstrap|{name}|{metric}")
        models[name] = {
            "metrics": cv["metrics"], "bootstrap": bootstrap,
            "probabilities": cv["probabilities"],
            "selected_hyperparameters": cv["selected_hyperparameters"],
            "fold_metrics": cv["fold_metrics"],
            "coefficient_records": cv["coefficient_records"],
            "probability_row_sums": {
                "min": float(cv["probabilities"].sum(axis=1).min()),
                "max": float(cv["probabilities"].sum(axis=1).max())}}
    return models


def ablation_analysis(cohort, labels, folds, models, seed_material):
    output = {"schema": "paper3-identifiability-feature-contribution/1",
              "ocv_only_leave_one_out": {},
              "combined_leave_one_out": {},
              "feature_correlations": {},
              "coefficient_stability": {}}
    y = np.asarray([CLASS_INDEX[label] for label in labels])
    for feature in OCV_FEATURES:
        name = f"ocv_minus_{feature}"
        cv = cross_validate(cohort, name, "logistic", LOGISTIC_GRID, folds,
                            f"{seed_material}|{name}", labels=labels)
        delta = bootstrap_delta(
            y, cv["probabilities"], models["M2"]["probabilities"],
            "balanced_accuracy", f"ablation|{name}|ba")
        output["ocv_only_leave_one_out"][f"without_{feature}"] = {
            "metrics": cv["metrics"], "delta_ba": delta["difference"],
            "delta_ba_ci": [delta["low"], delta["high"]],
            "delta_ba_definition": "removed-model minus full-M2 balanced accuracy",
            "selected_hyperparameters": cv["selected_hyperparameters"]}
        name = f"combined_minus_{feature}"
        cv = cross_validate(cohort, name, "logistic", LOGISTIC_GRID, folds,
                            f"{seed_material}|{name}", labels=labels)
        delta = bootstrap_delta(
            y, cv["probabilities"], models["M3"]["probabilities"],
            "balanced_accuracy", f"ablation|{name}|ba")
        output["combined_leave_one_out"][f"without_{feature}"] = {
            "metrics": cv["metrics"], "delta_ba": delta["difference"],
            "delta_ba_ci": [delta["low"], delta["high"]],
            "delta_ba_definition": "removed-model minus full-M3 balanced accuracy",
            "selected_hyperparameters": cv["selected_hyperparameters"]}
    matrix = np.asarray([[row[name] for name in PRIMARY_FEATURES]
                         for row in cohort], dtype=float)
    correlation = np.eye(len(PRIMARY_FEATURES))
    for i in range(len(PRIMARY_FEATURES)):
        for j in range(len(PRIMARY_FEATURES)):
            if i == j:
                continue
            rho, p = sps.spearmanr(matrix[:, i], matrix[:, j])
            correlation[i, j] = rho
            output["feature_correlations"][
                f"{OCV_FEATURES[i]}|{OCV_FEATURES[j]}"] = {
                "spearman_rho": float(rho), "p": float(p), "n": len(matrix)}
    output["feature_correlation_matrix"] = correlation.tolist()
    for model_name in ("M2", "M3"):
        records = models[model_name]["coefficient_records"]
        if not records:
            continue
        collected = defaultdict(list)
        for record in records:
            coefficients = np.asarray(record["coefficients"], dtype=float)
            names = ["intercept"] + list(record["feature_names"])
            for row_index, name in enumerate(names):
                for class_index in range(coefficients.shape[1]):
                    collected[f"{name}|class{class_index}"].append(
                        float(coefficients[row_index, class_index]))
        output["coefficient_stability"][model_name] = {
            "n_outer_folds": len(records),
            "coefficients": {
                key: {"n": len(values),
                      "mean": float(np.mean(values)),
                      "sd": float(np.std(values, ddof=1))
                      if len(values) > 1 else 0.0}
                for key, values in sorted(collected.items())},
            "note": "Standardized-feature coefficients relative to the reference class; descriptive stability only. Relative-orbit vocabulary is fold-local, so only recurring terms are comparable."}
    return output


def geometry_analysis(cohort, labels, models, seed_material):
    output = {"schema": "paper3-identifiability-geometry-generalization/1",
              "stratified_performance": {}, "cross_direction": {}}
    probabilities = models["M3"]["probabilities"]
    y = np.asarray([CLASS_INDEX[label] for label in labels])
    incidence_values = np.asarray([row["incidence_mid_deg"] for row in cohort])
    azimuth_values = np.asarray([row["bridge_azimuth_deg"] for row in cohort])
    availability_values = np.asarray([row["n_qualified_obs"] for row in cohort])
    incidence_median = float(np.median(incidence_values))
    azimuth_median = float(np.median(azimuth_values))
    availability_median = float(np.median(availability_values))
    strata = {
        "orbit_direction": lambda row, i: row["orbit_direction"],
        "incidence_band": lambda row, i: (
            "low_incidence" if incidence_values[i] <= incidence_median
            else "high_incidence"),
        "orientation_band": lambda row, i: (
            "low_azimuth" if azimuth_values[i] <= azimuth_median
            else "high_azimuth"),
        "availability_band": lambda row, i: (
            "low_availability" if availability_values[i] <= availability_median
            else "high_availability")}
    for key, function in strata.items():
        groups = defaultdict(list)
        for i, row in enumerate(cohort):
            groups[function(row, i)].append(i)
        output["stratified_performance"][key] = {}
        for name, indices in sorted(groups.items()):
            metrics = classification_metrics(y[indices], probabilities[indices])
            output["stratified_performance"][key][name] = {
                "n": len(indices),
                "balanced_accuracy": metrics["balanced_accuracy"],
                "macro_f1": metrics["macro_f1"],
                "log_loss": metrics["log_loss"],
                "per_class_recall": metrics["per_class_recall"]}
    directions = {"ASCENDING": [], "DESCENDING": []}
    for i, row in enumerate(cohort):
        directions[row["orbit_direction"]].append(i)
    if all(len(value) >= 20 for value in directions.values()):
        for train_direction, test_direction in (("ASCENDING", "DESCENDING"),
                                                ("DESCENDING", "ASCENDING")):
            train = directions[train_direction]
            test = directions[test_direction]
            for model_name, feature_set in (("M1", "M1"), ("M2", "M2"),
                                            ("M3", "M3")):
                choice = select_hyperparameter(
                    cohort, train, labels, feature_set, "logistic",
                    LOGISTIC_GRID, f"cross|{train_direction}|{model_name}")
                trained_probabilities, _ = fit_predict(
                    cohort, train, test, feature_set, "logistic",
                    choice["hyperparameter"])
                metrics = classification_metrics(y[test], trained_probabilities)
                output["cross_direction"][
                    f"train_{train_direction}_test_{test_direction}|{model_name}"] = {
                    "n_train": len(train), "n_test": len(test),
                    "balanced_accuracy": metrics["balanced_accuracy"],
                    "macro_f1": metrics["macro_f1"],
                    "log_loss": metrics["log_loss"],
                    "selected_hyperparameter": choice["hyperparameter"],
                    "class_distribution_train": dict(Counter(
                        labels[i] for i in train)),
                    "class_distribution_test": dict(Counter(
                        labels[i] for i in test))}
    output["notes"] = [
        "Stratified performance uses the same OOF predictions; it is descriptive and not an independent validation split.",
        "Cross-direction transfer is a predeclared geometry-group split; class representation differs by direction.",
        "Do not claim geometry generalization where class/geometry overlap is inadequate."]
    return output


def selection_bias_analysis(all_assets, cohort, models, labels, folds,
                            seed_material):
    output = {"schema": "paper3-identifiability-selection-bias/1",
              "class_accounting": {},
              "minimum_observation_sensitivity": {},
              "high_low_availability": {},
              "geometry_completeness": {}}
    for class_name in CLASS_ORDER:
        class_assets = [asset for asset in all_assets
                        if asset["morphology_class"] == class_name]
        complete = [asset for asset in class_assets
                    if asset["feature_available"]]
        output["class_accounting"][class_name] = {
            "total_assets": len(class_assets),
            "complete_feature_assets": len(complete),
            "missing_feature_assets": len(class_assets) - len(complete),
            "median_eligible_observations": _median(
                [asset["n_qualified_obs"] for asset in class_assets]),
            "assets_with_full_ocv": sum(
                1 for asset in class_assets if (asset["n_full_obs"] or 0) > 0)}
    y = np.asarray([CLASS_INDEX[label] for label in labels])
    availability = np.asarray([row["n_qualified_obs"] for row in cohort])
    median_availability = float(np.median(availability))
    for band, mask in (("low_availability", availability <= median_availability),
                       ("high_availability", availability > median_availability)):
        indices = np.where(mask)[0]
        metrics = classification_metrics(y[indices],
                                         models["M3"]["probabilities"][indices])
        output["high_low_availability"][band] = {
            "n": len(indices),
            "balanced_accuracy": metrics["balanced_accuracy"],
            "macro_f1": metrics["macro_f1"],
            "log_loss": metrics["log_loss"],
            "per_class_counts": dict(Counter(labels[i] for i in indices))}
    for threshold in MIN_OBSERVATION_THRESHOLDS:
        subset = [row for row in cohort
                  if (row["n_qualified_obs"] or 0) >= threshold]
        if len(subset) < 20:
            output["minimum_observation_sensitivity"][str(threshold)] = {
                "n": len(subset), "status": "INSUFFICIENT"}
            continue
        subset_labels = [row["morphology_class"] for row in subset]
        subset_folds, _ = outer_fold_pairs(
            subset_labels, OUTER_FOLDS, f"{seed_material}|minobs{threshold}")
        cv_m2 = cross_validate(subset, "M2", "logistic", LOGISTIC_GRID,
                               subset_folds,
                               f"{seed_material}|minobs{threshold}|M2",
                               labels=subset_labels)
        cv_m3 = cross_validate(subset, "M3", "logistic", LOGISTIC_GRID,
                               subset_folds,
                               f"{seed_material}|minobs{threshold}|M3",
                               labels=subset_labels)
        output["minimum_observation_sensitivity"][str(threshold)] = {
            "n": len(subset),
            "class_counts": dict(Counter(subset_labels)),
            "M2": {"balanced_accuracy": cv_m2["metrics"]["balanced_accuracy"],
                   "macro_f1": cv_m2["metrics"]["macro_f1"],
                   "log_loss": cv_m2["metrics"]["log_loss"]},
            "M3": {"balanced_accuracy": cv_m3["metrics"]["balanced_accuracy"],
                   "macro_f1": cv_m3["metrics"]["macro_f1"],
                   "log_loss": cv_m3["metrics"]["log_loss"]}}
    complete_ids = {asset["asset_id"] for asset in cohort}
    for class_name in CLASS_ORDER:
        class_all = [asset for asset in all_assets
                     if asset["morphology_class"] == class_name]
        complete = [asset for asset in class_all
                    if asset["asset_id"] in complete_ids]
        missing = [asset for asset in class_all
                   if asset["asset_id"] not in complete_ids]
        output["geometry_completeness"][class_name] = {
            "complete": {
                "n": len(complete),
                "direction_counts": dict(Counter(
                    asset["orbit_direction"] for asset in complete)),
                "subswath_counts": dict(Counter(
                    asset["subswath"] for asset in complete)),
                "median_incidence": _median(
                    [asset["incidence_mid_deg"] for asset in complete])},
            "missing": {
                "n": len(missing),
                "direction_counts": dict(Counter(
                    asset["orbit_direction"] for asset in missing)),
                "subswath_counts": dict(Counter(
                    asset["subswath"] for asset in missing)),
                "median_incidence": _median(
                    [asset["incidence_mid_deg"] for asset in missing])}}
    output["notes"] = [
        "All 238 assets remain in population accounting; missing A/F/S/D vectors are not imputed.",
        "Minimum observation thresholds were predeclared before evaluating classification performance.",
        "High/low availability splits use the overall median eligible observation count.",
        "Complete-feature assets are not assumed representative of their full class."]
    return output


def hypothesis_assessment(models, permutation, incremental, selection,
                          ablation):
    def ci_excludes_zero(ci):
        return ci[0] is not None and ci[1] is not None and (
            (ci[0] > 0 and ci[1] > 0) or (ci[0] < 0 and ci[1] < 0))

    m2m0 = permutation["tests"]["delta_balanced_accuracy_m2_m0"]
    m3m1 = permutation["tests"]["delta_balanced_accuracy_m3_m1"]
    m3m1_loss = permutation["tests"]["delta_log_loss_m1_m3"]
    m2_delta = incremental["models"]["M2_vs_M0"]["balanced_accuracy"]
    m3_delta = incremental["models"]["M3_vs_M1"]["balanced_accuracy"]
    ocv_only_supported = (
        m2_delta["difference"] > 0 and m2m0["empirical_p"] < 0.025 and
        ci_excludes_zero([m2_delta["low"], m2_delta["high"]]))
    incremental_supported = (
        m3_delta["difference"] > 0 and m3m1["empirical_p"] < 0.025 and
        ci_excludes_zero([m3_delta["low"], m3_delta["high"]]) and
        m3m1_loss["observed"] > 0)
    if ocv_only_supported and incremental_supported:
        status = "DONE_IDENTIFIABILITY_SUPPORTED"
    elif not incremental_supported:
        status = "DONE_IDENTIFIABILITY_NOT_ESTABLISHED"
    else:
        status = "INCONCLUSIVE_IDENTIFIABILITY"
    return {
        "schema": "paper3-identifiability-hypothesis-assessment/1",
        "H0": "The spatial OCV vector provides no out-of-sample morphology information beyond class prevalence and geometry/size predictors.",
        "H1": "The spatial OCV vector predicts morphology above the class-prior baseline.",
        "H2": "Adding OCV to geometry and bridge length improves out-of-sample prediction.",
        "H3": "Morphology information is concentrated in specific OCV dimensions.",
        "H4": "Predictive performance is limited by class overlap, geometry, or availability.",
        "evidence": {
            "H1_M2_vs_M0": {
                "delta_balanced_accuracy": m2_delta,
                "permutation_p": m2m0["empirical_p"],
                "supported": ocv_only_supported},
            "H2_M3_vs_M1": {
                "delta_balanced_accuracy": m3_delta,
                "permutation_p_balanced_accuracy": m3m1["empirical_p"],
                "delta_log_loss_M1_minus_M3": m3m1_loss,
                "supported": incremental_supported},
            "H3_feature_ablations": {
                "ocv_only_leave_one_out": ablation["ocv_only_leave_one_out"],
                "note": "Correlated-feature ablation effects are not causal importance."},
            "H4_limitations": {
                "availability_sensitivity":
                    selection["minimum_observation_sensitivity"],
                "high_low_availability": selection["high_low_availability"]}},
        "status": status,
        "bonferroni_alpha_two_primary_tests": 0.025,
        "note": "A non-significant difference is not proof of no information."}
