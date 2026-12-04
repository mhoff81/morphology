#!/usr/bin/env python3
"""Run the PAPER3 morphology identifiability experiment."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from core import (
    ANALYSIS_ID, BOOTSTRAP_REPLICATES, CLASS_INDEX, CLASS_ORDER,
    INNER_FOLDS, K, LDA_GRID, OUTER_FOLDS, PERMUTATION_REPLICATES,
    POPULATION_CANONICAL, PRIMARY_FEATURES, R1_CANONICAL, R2_CANONICAL,
    IdentifiabilityError, bootstrap_delta, build_features, cross_validate, file_sha256,
    jsonable, load_assets, outer_fold_pairs, primary_cohort, resolve_roots,
    sha256_json, verify_analysis_manifest, verify_population, write_csv,
    write_json, _median,
)
from analyses import (
    ablation_analysis, analyze_primary, build_model_specifications,
    confusion_diagnostics, geometry_analysis, hypothesis_assessment,
    permutation_test, selection_bias_analysis,
)
from figures import generate_figures


def historical_freeze_info() -> dict:
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    return {
        "sha256": repro.preserved_hashes(DEFAULT_RESEARCH_ROOT)[
            "historical_analysis"]["sha256"],
        "allowed_additive_dirs": list(
            repro.HISTORICAL_ANALYSIS_ALLOWED_ADDITIVE_DIRS),
    }


def validate(population, r1, r2, all_assets, cohort, models, folds,
             permutation, feature_available_count, freeze_hash) -> dict:
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name, "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_reconciled", len(all_assets) == 238,
          {"assets": len(all_assets)})
    check("classes_reconciled",
          dict(Counter(asset["morphology_class"] for asset in all_assets)) ==
          {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22, "FRAME": 50,
           "PLATE_GIRDER": 50, "TRUSS": 50},
          dict(Counter(asset["morphology_class"] for asset in all_assets)))
    check("feature_eligibility_accounted",
          feature_available_count + sum(
              1 for asset in all_assets if not asset["feature_available"]) == 238,
          {"complete": feature_available_count,
           "missing": 238 - feature_available_count})
    check("population_integrity",
          population["canonical_full_run_sha256"] == POPULATION_CANONICAL,
          {"canonical": population["canonical_full_run_sha256"]})
    check("r1_integrity", r1["status"] == "PASS", r1)
    check("r2_integrity", r2["status"] == "PASS", r2)
    check("asset_grouped_folds",
          sum(len(test) for _train, test in folds) == len(cohort),
          {"outer_folds": len(folds), "cohort": len(cohort)})
    check("no_asset_leakage",
          all(set(train).isdisjoint(test) for train, test in folds),
          {"disjoint": True})
    check("probability_normalization",
          all(np.allclose(models[name]["probabilities"].sum(axis=1), 1.0,
                          atol=1e-8) for name in models),
          {"models": list(models)})
    check("class_weighting_present",
          "balanced" in build_model_specifications()["classifiers"][
              "logistic"]["class_weighting"],
          {"weighting": "balanced within training fold"})
    check("permutation_complete",
          permutation["permutations"] > 0 and
          len(permutation["tests"]) == 3,
          {"permutations": permutation["permutations"],
           "tests": len(permutation["tests"])})
    check("historical_freeze_unchanged",
          freeze_hash ==
          "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d",
          {"historical_analysis_sha256": freeze_hash})
    check("no_frozen_modifications",
          population.get("source_hashes_unchanged", False),
          {"frozen_population": "unchanged"})
    failures = [item for item in checks if item["status"] != "PASS"]
    return {"schema": "paper3-identifiability-validation/1",
            "status": "PASS" if not failures else "FAIL",
            "checks": checks,
            "failed_checks": [item["check"] for item in failures]}


def build_report(models, incremental, confusion, ablation, calibration,
                 selection, geometry, permutation, hypotheses,
                 feature_available_count, all_assets) -> str:
    def pct(value):
        return "UNAVAILABLE" if value is None else f"{100.0 * value:.1f}%"

    def fmt(value, digits=3):
        return "UNAVAILABLE" if value is None else f"{value:.{digits}f}"

    def metric_line(name):
        metrics = models[name]["metrics"]
        return (f"| {name} | {pct(metrics['balanced_accuracy'])} | "
                f"{pct(metrics['macro_f1'])} | {pct(metrics['top2_accuracy'])} | "
                f"{fmt(metrics['log_loss'])} | {fmt(metrics['ece_10bin'])} |")

    lines = ["# PAPER3 Morphology Identifiability V1", ""]
    lines.append("Supervised, asset-level, leak-free experiment on the frozen "
                 "238-bridge population. This is a research experiment, not a "
                 "production morphology classifier.")
    lines.append("")
    lines.append("## Eligibility")
    lines.append("")
    lines.append(f"- Assets: {len(all_assets)}")
    lines.append(f"- Complete A/F/S/D feature vectors: {feature_available_count}")
    lines.append(f"- Assets without complete spatial vectors: "
                 f"{len(all_assets) - feature_available_count}")
    lines.append("- P and gamma2 were not used as primary predictors.")
    lines.append("")
    lines.append("## Model performance (out-of-fold, asset-level)")
    lines.append("")
    lines.append("| Model | Balanced accuracy | Macro-F1 | Top-2 | Log loss | ECE |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for name in ("M0", "M1", "M2", "M3", "M4", "M5"):
        lines.append(metric_line(name))
    lines.append("")
    lines.append("M0 = class priors; M1 = geometry + length; M2 = A/F/S/D; "
                 "M3 = A/F/S/D + geometry + length; M4/M5 = median+IQR "
                 "sensitivity models.")
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    lines.append(f"1. **How many assets have complete A/F/S/D vectors?** "
                 f"{feature_available_count} of 238.")
    lines.append(f"2. **OCV-only balanced accuracy (M2):** "
                 f"{pct(models['M2']['metrics']['balanced_accuracy'])}.")
    lines.append(f"3. **Geometry-only balanced accuracy (M1):** "
                 f"{pct(models['M1']['metrics']['balanced_accuracy'])}.")
    lines.append(f"4. **Combined-model balanced accuracy (M3):** "
                 f"{pct(models['M3']['metrics']['balanced_accuracy'])}.")
    ocv_supported = hypotheses["evidence"]["H1_M2_vs_M0"]["supported"]
    lines.append("5. **Does OCV outperform the class-prior baseline?** " +
                 ("Yes under the predeclared test." if ocv_supported
                  else "No defensible improvement over the class-prior baseline."))
    inc_supported = hypotheses["evidence"]["H2_M3_vs_M1"]["supported"]
    lines.append("6. **Does OCV add predictive information beyond geometry?** " +
                 ("Yes under the predeclared incremental test." if inc_supported
                  else "No established incremental value beyond geometry and length."))
    recalls = models["M3"]["metrics"]["per_class_recall"]
    ordered = sorted(recalls.items(), key=lambda item: item[1] or 0,
                     reverse=True)
    lines.append("7. **Most distinguishable classes:** " +
                 ", ".join(f"{name} (recall {pct(value)})"
                           for name, value in ordered[:3]) + ".")
    pair = confusion["pair_diagnostics"]
    lines.append("8. **Most confused classes:** " +
                 "; ".join(
                     f"{key}: {value['true_left_predicted_right']} "
                     f"{value['left']}->{value['right']} and "
                     f"{value['true_right_predicted_left']} "
                     f"{value['right']}->{value['left']}"
                     for key, value in pair.items()) + ".")
    ablations = ablation["ocv_only_leave_one_out"]
    strongest = sorted(ablations.items(),
                       key=lambda item: item[1]["delta_ba"] or 0)
    degradations = [name for name, value in strongest
                    if (value["delta_ba"] or 0) < 0]
    lines.append("9. **OCV dimensions contributing most:** " +
                 (("removing " + ", ".join(degradations[:2]) +
                   " produced the largest degradation (descriptive; features are correlated).")
                  if degradations else
                  "no leave-one-out removal produced a clear degradation "
                  "(descriptive; features are correlated)."))
    lines.append(f"10. **Are probabilities reasonably calibrated?** "
                 f"M2 ECE={fmt(models['M2']['metrics']['ece_10bin'])}; "
                 f"M3 ECE={fmt(models['M3']['metrics']['ece_10bin'])}. "
                 "Reliability curves are in the figure and calibration artifact.")
    direction = geometry["stratified_performance"]["orbit_direction"]
    lines.append("11. **Does performance vary with geometry?** " +
                 "; ".join(f"{name}: BA {pct(value['balanced_accuracy'])} "
                           f"(n={value['n']})"
                           for name, value in direction.items()) +
                 ". Cross-direction transfer results are reported separately.")
    lines.append("12. **Sensitivity to OCV availability:** " +
                 f"{selection['class_accounting']['BOX_GIRDER']['complete_feature_assets']}"
                 f"/{selection['class_accounting']['BOX_GIRDER']['total_assets']} "
                 "BOX_GIRDER assets have complete vectors; minimum-observation "
                 "sensitivity results are in selection_bias_analysis.json.")
    lines.append("13. **Is morphology identifiable from the spatial OCV vector?** " +
                 hypotheses["status"].replace("DONE_IDENTIFIABILITY_", "") +
                 " under the predeclared asset-level, leakage-free evaluation.")
    lines.append("14. **What remains unresolved?** Geometry confounding, "
                 "small-class power, availability selection, and the absence "
                 "of external validation; no causal or physical mechanism is "
                 "established.")
    lines.append("")
    lines.append("## Incremental information")
    lines.append("")
    for label, model_label in (("M2_vs_M0", "M2 vs M0"),
                               ("M3_vs_M1", "M3 vs M1")):
        value = incremental["models"][label]["balanced_accuracy"]
        lines.append(f"- {model_label} balanced-accuracy delta: "
                     f"{fmt(value['difference'])}, 95% CI "
                     f"[{fmt(value['low'])}, {fmt(value['high'])}]")
    lines.append(f"- Permutation p (M2-M0): "
                 f"{fmt(permutation['tests']['delta_balanced_accuracy_m2_m0']['empirical_p'])}")
    lines.append(f"- Permutation p (M3-M1): "
                 f"{fmt(permutation['tests']['delta_balanced_accuracy_m3_m1']['empirical_p'])}")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Observational design; no causal morphology effect.")
    lines.append("- Morphology is confounded with geometry and bridge length.")
    lines.append("- One geometry group per asset; geometry transfer is limited.")
    lines.append("- Small classes and unequal availability limit inference.")
    lines.append("- No external validation cohort.")
    lines.append("")
    lines.append("## Outputs")
    lines.append("")
    lines.append("All artifacts are in `analysis/morphology_identifiability_v1/`; "
                 "see `manifest.json` and `validation.json`.")
    lines.append("")
    return "\n".join(lines)


def run(args) -> dict:
    roots = resolve_roots(args)
    population = verify_population(roots["population_root"])
    r1 = verify_analysis_manifest(roots["r1_root"], R1_CANONICAL, "R1")
    r2 = verify_analysis_manifest(roots["r2_root"], R2_CANONICAL, "R2")
    all_assets, mapping = load_assets(roots["r2_root"])
    cohort = primary_cohort(all_assets)
    if len(cohort) != 220:
        raise IdentifiabilityError(
            f"complete spatial cohort is {len(cohort)}, expected 220")
    labels = [row["morphology_class"] for row in cohort]
    fold_pairs, folds = outer_fold_pairs(labels, OUTER_FOLDS,
                                         "identifiability|outer")
    feature_available_count = len(cohort)

    r2_manifest = json.loads((roots["r2_root"] / "manifest.json").read_text(
        encoding="utf-8"))
    metric_contract = json.loads(
        (roots["r2_root"] / "metric_contract.json").read_text(
            encoding="utf-8"))
    pairwise = json.loads(
        (roots["r2_root"] / "multivariate_signatures.json").read_text(
            encoding="utf-8")).get("pairwise", {})

    out = roots["output_root"]
    figures_dir = out / "figures"
    provenance_dir = out / "provenance"
    figures_dir.mkdir(parents=True, exist_ok=True)
    provenance_dir.mkdir(parents=True, exist_ok=True)

    source_paths = [
        roots["population_root"] / "manifest.json",
        roots["population_root"] / "results" / "corrected_ocv_acquisitions.csv",
        roots["r1_root"] / "manifest.json",
        roots["r1_root"] / "asset_signatures.csv"
        if (roots["r1_root"] / "asset_signatures.csv").is_file()
        else roots["r1_root"] / "observation_coverage.csv",
        roots["r2_root"] / "manifest.json",
        roots["r2_root"] / "asset_signatures.csv",
        roots["r2_root"] / "metric_contract.json",
    ]
    before_hashes = {str(path): file_sha256(path) for path in source_paths
                     if path.is_file()}

    models = analyze_primary(cohort, labels, fold_pairs, "identifiability")
    lda_models = {}
    for name, feature_set in (("M1", "M1"), ("M2", "M2"), ("M3", "M3")):
        lda_models[name] = cross_validate(
            cohort, feature_set, "lda", LDA_GRID,
            fold_pairs, f"lda|{name}", labels=labels)

    incremental = {"schema": "paper3-identifiability-incremental-information/1",
                   "models": {"M2_vs_M0": {}, "M3_vs_M1": {}}}
    y = np.asarray([CLASS_INDEX[label] for label in labels])
    for label, a, b in (("M2_vs_M0", "M2", "M0"),
                        ("M3_vs_M1", "M3", "M1")):
        for metric in ("balanced_accuracy", "macro_f1", "top2_accuracy",
                       "log_loss", "multiclass_brier"):
            if metric == "log_loss":
                delta = bootstrap_delta(
                    y, models[b]["probabilities"], models[a]["probabilities"],
                    metric, f"incremental|{label}|{metric}")
                definition = f"{b} minus {a} (positive = improvement)"
            else:
                delta = bootstrap_delta(
                    y, models[a]["probabilities"], models[b]["probabilities"],
                    metric, f"incremental|{label}|{metric}")
                definition = f"{a} minus {b}"
            delta["definition"] = definition
            incremental["models"][label][metric] = delta

    confusion = confusion_diagnostics(models, cohort, labels, pairwise)
    ablation = ablation_analysis(cohort, labels, fold_pairs, models,
                                 "identifiability|ablation")
    selection = selection_bias_analysis(all_assets, cohort, models, labels,
                                        fold_pairs, "identifiability")
    geometry = geometry_analysis(cohort, labels, models, "identifiability")
    calibration = {
        "schema": "paper3-identifiability-calibration/1",
        "M2": {"ece": models["M2"]["metrics"]["ece_10bin"],
               "brier": models["M2"]["metrics"]["multiclass_brier"],
               "reliability_bins": models["M2"]["metrics"]["reliability_bins"]},
        "M3": {"ece": models["M3"]["metrics"]["ece_10bin"],
               "brier": models["M3"]["metrics"]["multiclass_brier"],
               "reliability_bins": models["M3"]["metrics"]["reliability_bins"]},
        "note": "Reliability is descriptive; no post-hoc recalibration was fitted on test data."}
    permutation = permutation_test(
        cohort, labels, models, "identifiability|permutation",
        replicates=args.permutations)
    hypotheses = hypothesis_assessment(models, permutation, incremental,
                                       selection, ablation)
    freeze_info = historical_freeze_info()

    after_hashes = {str(path): file_sha256(path) for path in source_paths
                    if path.is_file()}
    population["source_hashes_before"] = before_hashes
    population["source_hashes_after"] = after_hashes
    population["source_hashes_unchanged"] = before_hashes == after_hashes

    input_inventory = {
        "schema": "paper3-identifiability-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "roots": {key: str(value) for key, value in roots.items()
                  if key != "output_root"},
        "population": population, "r1": r1, "r2": r2,
        "r2_counts": r2_manifest.get("counts"),
        "model_specifications": build_model_specifications(),
    }
    feature_contract = {
        "schema": "paper3-identifiability-feature-contract/1",
        "primary_features": ["A", "F", "S", "D"],
        "primary_feature_columns": PRIMARY_FEATURES,
        "secondary_features": ["A_iqr", "F_iqr", "S_iqr", "D_iqr"],
        "excluded_predictors": ["P", "gamma2", "R_G", "R_B", "R_E",
                                "PS_INSAR_V1", "LOS", "EGMS"],
        "definitions": {name: metric_contract["definitions"][name]
                        for name in ("A", "F", "S", "D")},
        "eligibility": {
            "population": "qualified OCV observations (Population B)",
            "complete_vector": "A, F, S, D medians all present",
            "missing_policy": "no imputation of OCV; asset marked unavailable"},
        "feature_materialization": "median over eligible qualified observations per asset",
        "geometry_predictors": [
            "log bridge length", "incidence angle", "orbit direction",
            "subswath dummies", "bridge orientation sin/cos(2*azimuth)",
            "log support cells", "relative-orbit one-hot (fold-local vocabulary)"],
        "forbidden_predictors": ["asset_id", "OSM way id", "coordinates",
                                 "acquisition product id"],
    }
    eligibility = {
        "schema": "paper3-identifiability-population-eligibility/1",
        "total_assets": 238,
        "complete_feature_assets": feature_available_count,
        "missing_feature_assets": 238 - feature_available_count,
        "class_accounting": selection["class_accounting"],
        "complete_vector_rule": "A, F, S, D medians all present in the frozen R2 asset signatures",
    }

    write_json(out / "input_inventory.json", input_inventory)
    write_json(out / "feature_contract.json", feature_contract)
    write_json(out / "population_eligibility.json", eligibility)
    write_json(out / "model_specifications.json", build_model_specifications())
    write_json(out / "model_results.json", {
        "schema": "paper3-identifiability-model-results/1",
        "primary_classifier": "logistic",
        "secondary_classifier": "lda",
        "models": {name: {
            "metrics": models[name]["metrics"],
            "bootstrap": models[name]["bootstrap"],
            "selected_hyperparameters": models[name]["selected_hyperparameters"],
            "fold_metrics": models[name]["fold_metrics"],
            "probability_row_sums": models[name]["probability_row_sums"]}
            for name in models},
        "lda_sensitivity": {name: {
            "metrics": lda_models[name]["metrics"],
            "selected_hyperparameters": lda_models[name]["selected_hyperparameters"],
            "fold_metrics": lda_models[name]["fold_metrics"]}
            for name in lda_models},
        "note": "All metrics are out-of-fold; no training predictions are used."})
    write_json(out / "confusion_matrices.json", confusion)
    write_json(out / "probability_calibration.json", calibration)
    write_json(out / "incremental_information.json", incremental)
    write_json(out / "feature_contribution.json", ablation)
    write_json(out / "selection_bias_analysis.json", selection)
    write_json(out / "geometry_generalization.json", geometry)
    write_json(out / "permutation_tests.json", permutation)
    write_json(out / "hypothesis_assessment.json", hypotheses)
    write_json(out / "cv_folds.json", {
        "schema": "paper3-identifiability-cv-folds/1",
        "outer_folds": OUTER_FOLDS, "inner_folds": INNER_FOLDS,
        "stratified_by": "morphology_class", "group": "asset",
        "seed": "identifiability|outer",
        "fold_membership": {
            asset["asset_id"]: next(
                fold_index for fold_index, fold in enumerate(folds)
                if i in fold)
            for i, asset in enumerate(cohort)},
        "folds": [{"fold": index,
                   "asset_ids": [cohort[i]["asset_id"] for i in fold]}
                  for index, fold in enumerate(folds)]})

    prediction_rows = []
    for model_name in ("M0", "M1", "M2", "M3", "M4", "M5"):
        probabilities = models[model_name]["probabilities"]
        for i, asset in enumerate(cohort):
            row = {"model": model_name, "asset_id": asset["asset_id"],
                   "morphology_class": asset["morphology_class"]}
            for class_index, class_name in enumerate(CLASS_ORDER):
                row[f"p_{class_name}"] = float(probabilities[i, class_index])
            row["predicted_class"] = CLASS_ORDER[int(probabilities[i].argmax())]
            row["top2_classes"] = "|".join(
                CLASS_ORDER[int(j)] for j in np.argsort(probabilities[i])[-2:])
            prediction_rows.append(row)
    write_csv(out / "out_of_fold_predictions.csv",
              ["model", "asset_id", "morphology_class"] +
              [f"p_{name}" for name in CLASS_ORDER] +
              ["predicted_class", "top2_classes"], prediction_rows)

    feature_rows = []
    for asset in all_assets:
        feature_rows.append({
            "asset_id": asset["asset_id"],
            "morphology_class": asset["morphology_class"],
            "structure_family": asset["structure_family"],
            "material_class": asset["material_class"],
            "length_m": asset["length_m"],
            "bridge_azimuth_deg": asset["bridge_azimuth_deg"],
            "orbit_direction": asset["orbit_direction"],
            "relative_orbit": asset["relative_orbit"],
            "subswath": asset["subswath"],
            "incidence_mid_deg": asset["incidence_mid_deg"],
            "support_cells_median": asset["support_cells_median"],
            "n_qualified_obs": asset["n_qualified_obs"],
            "n_full_obs": asset["n_full_obs"],
            "feature_available": asset["feature_available"],
            "A_median": asset["A_median"], "F_median": asset["F_median"],
            "S_median": asset["S_median"], "D_median": asset["D_median"],
            "A_iqr": asset["A_iqr"], "F_iqr": asset["F_iqr"],
            "S_iqr": asset["S_iqr"], "D_iqr": asset["D_iqr"]})
    write_csv(out / "asset_features.csv", [
        "asset_id", "morphology_class", "structure_family", "material_class",
        "length_m", "bridge_azimuth_deg", "orbit_direction", "relative_orbit",
        "subswath", "incidence_mid_deg", "support_cells_median",
        "n_qualified_obs", "n_full_obs", "feature_available",
        "A_median", "F_median", "S_median", "D_median",
        "A_iqr", "F_iqr", "S_iqr", "D_iqr"], feature_rows)

    figures = generate_figures(all_assets, models, permutation, incremental,
                               ablation, geometry, figures_dir, calibration)

    validation = validate(population, r1, r2, all_assets, cohort, models,
                          fold_pairs, permutation, feature_available_count,
                          freeze_info["sha256"])
    write_json(out / "validation.json", validation)
    with open(out / "report.md", "w", encoding="utf-8") as handle:
        handle.write(build_report(models, incremental, confusion, ablation,
                                  calibration, selection, geometry,
                                  permutation, hypotheses,
                                  feature_available_count, all_assets))

    artifact_names = [
        "input_inventory.json", "feature_contract.json",
        "population_eligibility.json", "asset_features.csv", "cv_folds.json",
        "model_specifications.json", "model_results.json",
        "out_of_fold_predictions.csv", "confusion_matrices.json",
        "probability_calibration.json", "incremental_information.json",
        "feature_contribution.json", "selection_bias_analysis.json",
        "geometry_generalization.json", "permutation_tests.json",
        "hypothesis_assessment.json", "validation.json", "report.md"]
    artifact_hashes = {
        name: {"bytes": (out / name).stat().st_size,
               "sha256": file_sha256(out / name)}
        for name in artifact_names}
    canonical_body = {
        "schema": "paper3-morphology-identifiability-manifest/1",
        "analysis_id": ANALYSIS_ID,
        "input": {
            "population_canonical_full_run_sha256": POPULATION_CANONICAL,
            "r1_canonical_result_sha256": R1_CANONICAL,
            "r2_canonical_result_sha256": R2_CANONICAL,
            "feature_contract_sha256":
                artifact_hashes["feature_contract.json"]["sha256"]},
        "counts": {"assets": 238,
                   "complete_feature_assets": feature_available_count,
                   "classes": 6, "outer_folds": OUTER_FOLDS,
                   "inner_folds": INNER_FOLDS,
                   "permutations": permutation["permutations"]},
        "artifacts": artifact_hashes, "figures": figures,
        "status": validation["status"]}
    canonical_result_sha256 = sha256_json(canonical_body)
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical_result_sha256
    manifest["manifest_sha256"] = sha256_json(manifest)
    manifest["paths"] = {
        "population_root": str(roots["population_root"]),
        "r1_root": str(roots["r1_root"]),
        "r2_root": str(roots["r2_root"]),
        "platform_root": str(roots["platform_root"])}
    write_json(out / "manifest.json", manifest)

    write_json(provenance_dir / "input_provenance.json", input_inventory)
    write_json(provenance_dir / "analysis_environment.json", {
        "schema": "paper3-identifiability-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "scipy": __import__("scipy").__version__,
        "matplotlib": __import__("matplotlib").__version__,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "permutation_replicates": args.permutations,
        "deterministic": True,
        "timestamps_in_canonical_outputs": False})
    write_json(provenance_dir / "freeze_boundary.json", {
        "schema": "paper3-identifiability-freeze-boundary/1",
        "historical_analysis_sha256": freeze_info["sha256"],
        "r1_canonical_result_sha256": R1_CANONICAL,
        "r2_canonical_result_sha256": R2_CANONICAL,
        "registered_additive_directories":
            freeze_info["allowed_additive_dirs"],
        "status": "PASS" if freeze_info["sha256"] ==
        "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"
        else "FAIL"})

    return {
        "status": "DONE" if validation["status"] == "PASS"
        else "BLOCKED_VALIDATION",
        "output_dir": str(out),
        "canonical_result_sha256": canonical_result_sha256,
        "manifest_sha256": manifest["manifest_sha256"],
        "validation_status": validation["status"],
        "hypothesis_status": hypotheses["status"],
        "counts": canonical_body["counts"],
        "figures": len(figures)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run.py")
    parser.add_argument("--research-root",
                        default="/home/projects/research/morphology")
    parser.add_argument("--platform-root",
                        default="/home/projects/observability-platform")
    parser.add_argument("--output-dir", default=".")
    parser.add_argument("--permutations", type=int,
                        default=PERMUTATION_REPLICATES)
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except IdentifiabilityError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(jsonable(result), indent=2, sort_keys=True))
    return 0 if result["status"] == "DONE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
