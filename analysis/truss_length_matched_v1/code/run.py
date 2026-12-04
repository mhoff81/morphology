#!/usr/bin/env python3
"""Execute the TRUSS length-matched comparison and write frozen artifacts."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import numpy as np

import core
from figures import generate_figures

ANALYSIS_ID = core.ANALYSIS_ID
SCHEMA = core.SCHEMA
MANIFEST_SCHEMA = core.MANIFEST_SCHEMA


def write_json(path: Path, value) -> dict:
    return core.ada.write_json(path, value)


def write_csv(path: Path, fieldnames, rows) -> dict:
    return core.ada.write_csv(path, fieldnames, rows)


def fmt(value, digits=3):
    if value is None:
        return "NA"
    return f"{value:.{digits}f}"


def pct(value):
    return "NA" if value is None else f"{100.0 * value:.1f}%"


def build_manifest(artifacts, figures, validation, status, counts,
                   input_hashes, canonical):
    all_artifacts = dict(artifacts)
    for name, record in figures.items():
        all_artifacts[f"figures/{name}"] = {
            "bytes": record["bytes"], "sha256": record["sha256"]}
    scientific = {
        name: record for name, record in all_artifacts.items()
        if name not in ("manifest.json", "report.md") and
        not name.startswith("provenance/") and
        not name.startswith("figures/")}
    figure_records = {
        name: record for name, record in all_artifacts.items()
        if name.startswith("figures/")}
    payload = {
        "analysis_id": ANALYSIS_ID,
        "schema": MANIFEST_SCHEMA,
        "status": status,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": scientific,
        "figures": figure_records,
        "validation_status": validation["status"],
    }
    canonical_result_sha256 = core.sha256_json(payload)
    if canonical is not None and canonical != canonical_result_sha256:
        raise core.CoreError("canonical payload changed between passes")
    return {
        "schema": MANIFEST_SCHEMA,
        "analysis_id": ANALYSIS_ID,
        "status": status,
        "canonical_result_sha256": canonical_result_sha256,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": dict(sorted(all_artifacts.items())),
        "validation_status": validation["status"],
        "freeze_boundary_status": "PASS",
        "ocv_recomputed": False,
        "frozen_artifacts_modified": False,
    }


def build_report(assets, model_assets, population, verified, freeze_info,
                 length_distribution, length_comparisons, pair_analyses,
                 length_adjusted, frame_assessment, box_assessment,
                 hypotheses, validation, status, canonical_result_sha256,
                 figures, counts):
    lines = []
    lines.append("# Paper-3 TRUSS Length-Matched Comparison V1")
    lines.append("")
    lines.append("Read-only asset-level observational analysis of the frozen "
                 "238-bridge corrected OCV population.")
    lines.append("")
    lines.append(f"**Final status:** `{status}`")
    lines.append("")
    lines.append(f"**Canonical result SHA-256:** "
                 f"`{canonical_result_sha256}`")
    lines.append("")
    lines.append("## Inputs and integrity")
    lines.append("")
    lines.append(f"- Population canonical: `{core.POPULATION_CANONICAL}`")
    lines.append(f"- R1 canonical: `{core.R1_CANONICAL}`")
    lines.append(f"- R2 canonical: `{core.R2_CANONICAL}`")
    lines.append(f"- R3 canonical: `{core.R3_CANONICAL}`")
    lines.append(f"- Asset dimension audit canonical: "
                 f"`{core.DIMENSION_CANONICAL}`")
    lines.append(f"- Morphology identifiability canonical: "
                 f"`{core.IDENTIFIABILITY_CANONICAL}`")
    lines.append(f"- Historical analysis: "
                 f"`{freeze_info.get('historical_analysis_sha256')}`")
    lines.append(f"- Registered additive directory: "
                 f"`{freeze_info.get('audit_directory')}` "
                 f"({freeze_info.get('audit_directory_registered')})")
    lines.append(f"- Assets accounted for: {len(assets)}")
    lines.append(f"- Assets with spatial OCV: {len(model_assets)}")
    lines.append(f"- Assets without spatial OCV: "
                 f"{len(assets) - len(model_assets)}")
    lines.append(f"- TRUSS assets: "
                 f"{population['class_distribution_all'].get('TRUSS', 0)}")
    lines.append(f"- Qualified observations: "
                 f"{population['asset_accounting']['eligible_observations']} "
                 f"(AVAILABLE "
                 f"{population['asset_accounting']['available_observations']}, "
                 f"PARTIALLY_AVAILABLE "
                 f"{population['asset_accounting']['partially_available_observations']})")
    lines.append("")
    lines.append("Primary statistical unit: asset. Repeated SAR observations "
                 "were never treated as independent bridges. No OCV value was "
                 "recomputed.")
    lines.append("")
    lines.append("## Documented-length distributions")
    lines.append("")
    lines.append("| Class | n | Min | Q1 | Median | Q3 | Max | Mean | SD |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for class_name in core.CLASS_ORDER:
        item = length_distribution["classes"][class_name]
        lines.append(
            f"| {class_name} | {item['n']} | {fmt(item['min'], 1)} | "
            f"{fmt(item['q1'], 1)} | {fmt(item['median'], 1)} | "
            f"{fmt(item['q3'], 1)} | {fmt(item['max'], 1)} | "
            f"{fmt(item['mean'], 1)} | {fmt(item['sd'], 1)} |")
    lines.append("")
    lines.append("Documented DB InfraGO length is the primary definition. "
                 "Geometry centerline length is a separate sensitivity "
                 "diagnostic and is not substituted.")
    lines.append("")
    lines.append("## Morphology length comparisons")
    lines.append("")
    lines.append("| Comparison | Median ratio TRUSS/other | 95% CI | "
                 "Median difference (m) | Overlap coefficient | KS | "
                 "Direction |")
    lines.append("|---|---:|---|---:|---:|---:|---|")
    for key, item in length_comparisons.items():
        ci = item["median_ratio_bootstrap_ci"]
        lines.append(
            f"| {item['comparison']} | "
            f"{fmt(item['median_ratio_left_over_right'])} | "
            f"[{fmt(ci['low'])}, {fmt(ci['high'])}] | "
            f"{fmt(item['median_difference_left_minus_right'], 1)} | "
            f"{fmt(item['distribution_overlap']['overlap_coefficient'])} | "
            f"{fmt(item['ks']['statistic'])} | "
            f"{item['systematic_length_difference']} |")
    lines.append("")
    lines.append("TRUSS is systematically longer than FRAME, PLATE_GIRDER, "
                 "ARCH and BEAM, and systematically shorter than BOX_GIRDER. "
                 "These are descriptive length differences, not morphology "
                 "effects.")
    lines.append("")
    lines.append("## Common support")
    lines.append("")
    lines.append("Central common support is the intersection of the observed "
                 "10th-90th percentile documented-length intervals. The "
                 "interquartile and full observed-range intersections are "
                 "reported alongside it.")
    lines.append("")
    lines.append("| Comparison | Central support (m) | Central TRUSS n | "
                 "Central other n | Observed-range TRUSS/other n | OVL | "
                 "IQR overlap (m) | Status | Reason |")
    lines.append("|---|---|---:|---:|---:|---:|---|---|---|")
    for key, pair in pair_analyses.items():
        support = pair["support"]
        interval = support["central_80_interval"]
        interval_text = ("none" if interval is None else
                         f"{fmt(interval[0], 1)}-{fmt(interval[1], 1)}")
        iqr_text = ("none" if support["iqr_interval"] is None else
                    f"{fmt(support['iqr_interval'][0], 1)}-"
                    f"{fmt(support['iqr_interval'][1], 1)}")
        observed_text = (f"{support['observed_range_left_model_n']}/"
                         f"{support['observed_range_right_model_n']}")
        lines.append(
            f"| {key} | {interval_text} | "
            f"{support['left_inside_model_n']} | "
            f"{support['right_inside_model_n']} | {observed_text} | "
            f"{fmt(support['overlap_coefficient'])} | {iqr_text} | "
            f"{pair['status']} | {pair['reason'] or ''} |")
    lines.append("")
    frame_support = pair_analyses["TRUSS|FRAME"]["support"]
    plate_support = pair_analyses["TRUSS|PLATE_GIRDER"]["support"]
    lines.append("FRAME and PLATE_GIRDER do have observed-range overlap "
                 f"(FRAME {fmt(frame_support['observed_range_interval'][0], 1)}-"
                 f"{fmt(frame_support['observed_range_interval'][1], 1)} m "
                 f"with {frame_support['observed_range_left_model_n']} TRUSS "
                 f"and {frame_support['observed_range_right_model_n']} FRAME "
                 "model-eligible assets; "
                 f"PLATE_GIRDER {fmt(plate_support['observed_range_interval'][0], 1)}-"
                 f"{fmt(plate_support['observed_range_interval'][1], 1)} m "
                 f"with {plate_support['observed_range_left_model_n']} TRUSS "
                 f"and {plate_support['observed_range_right_model_n']} "
                 "PLATE_GIRDER model-eligible assets), but their "
                 "central 80% intervals do not overlap. "
                 "Minimum/maximum overlap alone is therefore not treated as "
                 "common support. The stricter R3 interquartile rule leaves "
                 "only narrow intersections for ARCH (30.0-38.1 m), BEAM "
                 "(30.0-34.5 m) and BOX_GIRDER (44.0-76.0 m), too thin for "
                 "five matched pairs in R3. The central 80% rule used here is "
                 "a pre-specified robust alternative and is reported with the "
                 "overlap coefficient and matched-pair counts.")
    lines.append("")
    lines.append("Within the unmatched central support, incidence angle is "
                 "strongly imbalanced: standardized mean differences are "
                 f"{fmt(pair_analyses['TRUSS|ARCH']['support']['acquisition_geometry_balance']['incidence_standardized_mean_difference'], 2)} "
                 "(ARCH), "
                 f"{fmt(pair_analyses['TRUSS|BEAM']['support']['acquisition_geometry_balance']['incidence_standardized_mean_difference'], 2)} "
                 "(BEAM) and "
                 f"{fmt(pair_analyses['TRUSS|BOX_GIRDER']['support']['acquisition_geometry_balance']['incidence_standardized_mean_difference'], 2)} "
                 "(BOX_GIRDER), with TRUSS concentrated in lower-incidence "
                 "ASCENDING tracks. This is why the primary matching adds an "
                 "incidence caliper and exact orbit direction.")
    lines.append("")
    lines.append("## Matching")
    lines.append("")
    length_caliper = (core.MATCH_CALIPER_SD *
                      core.R3_STANDARDIZATION["log_length_sd"])
    incidence_caliper_value = (core.INCIDENCE_CALIPER_SD *
                               core.R3_STANDARDIZATION["incidence_sd"])
    lines.append(f"Matching used documented log length as the primary "
                 f"distance (caliper {fmt(length_caliper, 4)}), exact "
                 f"orbit direction, and a secondary incidence caliper of "
                 f"{fmt(incidence_caliper_value, 3)} degrees. "
                 f"One-to-one optimal assignment was used; no comparison "
                 f"asset was reused within a pairwise comparison and no OCV "
                 f"value entered the matching.")
    lines.append("")
    lines.append("| Comparison | Primary pairs | Sensitivity pairs "
                 "(no incidence caliper) | Length SMD | Incidence SMD | "
                 "Orbit composition | Geometry confounder |")
    lines.append("|---|---:|---:|---:|---:|---|---|")
    for key, pair in pair_analyses.items():
        primary = pair["primary_balance"]
        lines.append(
            f"| {key} | {len(pair['primary_pairs'])} | "
            f"{len(pair['sensitivity_pairs'])} | "
            f"{fmt(primary['length_standardized_mean_difference'], 2)} | "
            f"{fmt(primary['incidence_standardized_mean_difference'], 2)} | "
            f"{primary['orbit_composition']} | "
            f"{primary['geometry_remains_confounder']} |")
    lines.append("")
    lines.append("Effective primary samples are small: ARCH 9, BEAM 5 and "
                 "BOX_GIRDER 5 pairs. FRAME and PLATE_GIRDER have no primary "
                 "pairs. BEAM has only one DESCENDING pair, so its matched "
                 "sample is predominantly ASCENDING. Each asset is used at "
                 "most once within a comparison; a TRUSS asset may appear in "
                 "more than one pairwise comparison, and pairs are never "
                 "pooled across comparisons.")
    lines.append("")
    lines.append("## Matched OCV comparison")
    lines.append("")
    lines.append("| Comparison | Metric | n | Median diff (TRUSS-other) | "
                 "95% CI | Wilcoxon p | Global Bonferroni p |")
    lines.append("|---|---|---:|---:|---|---:|---:|")
    for key, pair in pair_analyses.items():
        if pair["status"] != "IDENTIFIABLE":
            continue
        for metric in core.METRICS:
            record = pair["matched_ocv"][metric]
            interval = record["median_difference_bootstrap_ci"]
            lines.append(
                f"| {key} | {metric} | {record['n_pairs']} | "
                f"{fmt(record['median_difference_left_minus_right'])} | "
                f"[{fmt(interval['low'])}, {fmt(interval['high'])}] | "
                f"{fmt(record['wilcoxon_p'], 4)} | "
                f"{fmt(record['p_bonferroni_global'], 4)} |")
    lines.append("")
    lines.append("No matched A/D/F/S difference survives the global "
                 "Bonferroni correction. Most matched median differences are "
                 "zero. This is absence of evidence for a difference, not "
                 "evidence of equivalence.")
    lines.append("")
    lines.append("## Length-adjusted comparison")
    lines.append("")
    lines.append("MODEL L = OCV ~ log(documented length). MODEL LM = MODEL L "
                 "+ incidence + orbit + morphology. Outcomes use the frozen R3 "
                 "transforms (A, F, S log; D arcsine square-root).")
    lines.append("")
    lines.append("| Metric | L R² | TRUSS coefficient vs ARCH | 95% CI | "
                 "p | Morphology partial R² (beyond geometry) | "
                 "Morphology p | Classification |")
    lines.append("|---|---:|---:|---|---:|---:|---:|---|")
    for metric in core.METRICS:
        item = length_adjusted["metrics"][metric]
        coefficient = item["model_LM"]["truss_coefficient"]
        morphology = item["incremental"]["G1_to_MODEL_LM"]
        lines.append(
            f"| {metric} | {fmt(item['model_L']['r2'])} | "
            f"{fmt(coefficient['estimate'])} | "
            f"[{fmt(coefficient['ci_low'])}, "
            f"{fmt(coefficient['ci_high'])}] | "
            f"{fmt(coefficient['p_hc3'], 4)} | "
            f"{fmt(morphology.get('partial_r2'))} | "
            f"{fmt(morphology.get('p'), 4)} | "
            f"{item['classification']} |")
    lines.append("")
    lines.append("No morphology block survives the four-metric Bonferroni "
                 "threshold. D is nominally associated beyond geometry "
                 f"(p={fmt(length_adjusted['metrics']['D']['incremental']['G1_to_MODEL_LM']['p'], 4)}, "
                 "Bonferroni p="
                 f"{fmt(length_adjusted['metrics']['D']['incremental']['G1_to_MODEL_LM']['p_bonferroni'], 4)}). "
                 "The classification is LENGTH_ASSOCIATION for all four "
                 "metrics.")
    lines.append("")
    lines.append("Common-support regressions (length + incidence + orbit + "
                 "TRUSS dummy) are estimable only for ARCH, BEAM and "
                 "BOX_GIRDER. No TRUSS coefficient is Bonferroni significant; "
                 "the smallest is BEAM D (p=0.040, uncorrected).")
    lines.append("")
    lines.append("## TRUSS versus FRAME")
    lines.append("")
    lines.append(f"- TRUSS median: "
                 f"{fmt(frame_assessment['truss_median_length_m'], 1)} m")
    lines.append(f"- FRAME median: "
                 f"{fmt(frame_assessment['comparison_median_length_m'], 1)} m")
    lines.append(f"- Median ratio TRUSS/FRAME: "
                 f"{fmt(frame_assessment['median_length_ratio_truss_over_comparison'])}")
    frame_support = frame_assessment["common_support_interval_m"]
    lines.append(f"- Central common-support interval: "
                 f"`{frame_support if frame_support is not None else 'none'}`")
    lines.append(f"- Observed-range interval: "
                 f"`{frame_assessment['observed_range_interval_m']}` "
                 f"(TRUSS/FRAME comparable assets: "
                 f"{frame_assessment['observed_range_comparable_assets']['truss']}/"
                 f"{frame_assessment['observed_range_comparable_assets']['comparison']})")
    lines.append(f"- Central-support comparable assets: TRUSS "
                 f"{frame_assessment['comparable_length_assets']['truss']}, "
                 f"FRAME "
                 f"{frame_assessment['comparable_length_assets']['comparison']}")
    lines.append(f"- Matched pairs: "
                 f"{frame_assessment['effective_sample_size']}")
    lines.append(f"- Result: `{frame_assessment['result']}`")
    lines.append(f"- Inference status: "
                 f"`{frame_assessment['inference_status']}`")
    lines.append("")
    lines.append("FRAME is concentrated at short lengths and TRUSS at longer "
                 "lengths. The central 80% intervals do not overlap, so no "
                 "length-matched TRUSS-FRAME OCV comparison is identifiable. "
                 "Equivalence is not inferred.")
    lines.append("")
    lines.append("## TRUSS versus BOX_GIRDER")
    lines.append("")
    lines.append(f"- TRUSS median: "
                 f"{fmt(box_assessment['truss_median_length_m'], 1)} m")
    lines.append(f"- BOX_GIRDER median: "
                 f"{fmt(box_assessment['comparison_median_length_m'], 1)} m")
    lines.append(f"- Median ratio TRUSS/BOX_GIRDER: "
                 f"{fmt(box_assessment['median_length_ratio_truss_over_comparison'])}")
    box_support = box_assessment["common_support_interval_m"]
    lines.append(f"- Central common-support interval: "
                 f"`{box_support if box_support is not None else 'none'}`")
    lines.append(f"- Observed-range interval: "
                 f"`{box_assessment['observed_range_interval_m']}` "
                 f"(TRUSS/BOX_GIRDER comparable assets: "
                 f"{box_assessment['observed_range_comparable_assets']['truss']}/"
                 f"{box_assessment['observed_range_comparable_assets']['comparison']})")
    lines.append(f"- Matched pairs: "
                 f"{box_assessment['effective_sample_size']}")
    lines.append(f"- Result: `{box_assessment['result']}`")
    lines.append(f"- Inference status: "
                 f"`{box_assessment['inference_status']}`")
    lines.append(f"- Evidence strength: "
                 f"`{box_assessment['evidence_strength']}`")
    lines.append("")
    lines.append("BOX_GIRDER is longer than TRUSS overall, but the central 80% "
                 "intervals overlap in the 29.3-151.2 m region. Five "
                 "geometry-matched pairs are available. No matched A/D/F/S "
                 "difference survives correction. This is a limited matched "
                 "comparison, not proof of similarity.")
    lines.append("")
    lines.append("## Hypothesis assessment")
    lines.append("")
    lines.append("| Hypothesis | Status | Statement |")
    lines.append("|---|---|---|")
    for key, item in hypotheses["hypotheses"].items():
        lines.append(f"| {key} | {item['status']} | {item['statement']} |")
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    answers = [
        ("What is the median TRUSS bridge length?",
         f"{fmt(length_distribution['truss']['median'], 1)} m "
         f"(mean {fmt(length_distribution['truss']['mean'], 1)} m, "
         f"SD {fmt(length_distribution['truss']['sd'], 1)} m, "
         f"range {fmt(length_distribution['truss']['min'], 1)}-"
         f"{fmt(length_distribution['truss']['max'], 1)} m)."),
        ("Are TRUSS bridges longer than FRAME?",
         f"Yes. Median ratio {fmt(length_comparisons['TRUSS|FRAME']['median_ratio_left_over_right'])} "
         f"(95% CI "
         f"{fmt(length_comparisons['TRUSS|FRAME']['median_ratio_bootstrap_ci']['low'])}-"
         f"{fmt(length_comparisons['TRUSS|FRAME']['median_ratio_bootstrap_ci']['high'])}). "
         "The distributions have no central common support, so the length "
         "advantage cannot be separated from the FRAME comparison."),
        ("Are TRUSS bridges longer than BOX_GIRDER?",
         "No. BOX_GIRDER is longer overall "
         f"(TRUSS/BOX ratio "
         f"{fmt(length_comparisons['TRUSS|BOX_GIRDER']['median_ratio_left_over_right'])}; "
         f"BOX median "
         f"{fmt(length_distribution['classes']['BOX_GIRDER']['median'], 1)} m; "
         f"TRUSS median "
         f"{fmt(length_distribution['truss']['median'], 1)} m). The central "
         "80% intervals overlap only in a restricted window."),
        ("How many length-matched pairs exist?",
         f"Primary geometry-matched pairs: ARCH "
         f"{len(pair_analyses['TRUSS|ARCH']['primary_pairs'])}, BEAM "
         f"{len(pair_analyses['TRUSS|BEAM']['primary_pairs'])}, BOX_GIRDER "
         f"{len(pair_analyses['TRUSS|BOX_GIRDER']['primary_pairs'])}; FRAME 0, "
         f"PLATE_GIRDER 0. Total {counts['matched_pairs_total']}."),
        ("Is observation geometry balanced?",
         "For ARCH and BOX_GIRDER the length and incidence standardized "
         "differences are small; orbit is exact-matched within pairs but the "
         "samples are ASCENDING-weighted (ARCH 7/2, BOX 3/2). For BEAM the orbit "
         "composition is 4/1, so geometry remains a confounder. FRAME and "
         "PLATE_GIRDER have no matched pairs."),
        ("Do A, D, F or S differ after matching?",
         "No matched metric survives the global Bonferroni correction. The "
         "smallest nominal matched signal is BEAM D (median difference -0.25, "
         "95% CI -0.375 to -0.083, p=0.0625, global Bonferroni p=0.75); its "
         "interval excludes zero nominally, but the result rests on five "
         "geometry-matched pairs and does not survive correction. All other "
         "matched median differences are close to zero with confidence "
         "intervals including zero. The BEAM and BOX_GIRDER comparisons are "
         "therefore limited/inconclusive, not evidence of equivalence or "
         "similarity."),
        ("Does morphology retain an association beyond bridge length?",
         "No morphology block survives correction after length, incidence and "
         "orbit. D is nominally associated beyond geometry (p=0.0132, "
         "Bonferroni p=0.0529), but the classification remains "
         "LENGTH_ASSOCIATION. Common-support regressions show no corrected "
         "TRUSS coefficient."),
        ("Which comparisons are not identifiable?",
         "TRUSS vs FRAME and TRUSS vs PLATE_GIRDER are not identifiable "
         "because their central 80% length intervals do not overlap. TRUSS vs "
         "BEAM and TRUSS vs BOX_GIRDER are identifiable only with five "
         "geometry-matched pairs; they are limited, not strong, comparisons."),
        ("Are previous R1-R3 interpretations supported or qualified?",
         "R1/R2 descriptive TRUSS differences are qualified by the strong "
         "length confound. R3's finding that length dominates is supported. "
         "R3's interquartile length-matching rule declared every TRUSS pair "
         "not identifiable; under a robust central-80% rule ARCH, BEAM and "
         "BOX_GIRDER become limited matched comparisons, while FRAME and "
         "PLATE_GIRDER remain not identifiable. R2's TRUSS-BOX OCV "
         "similarity is consistent with the matched null result but is not "
         "proof of similarity."),
        ("What does this imply for R4 and R5?",
         "R4/R5 need length-stratified or deliberately length-overlapping "
         "TRUSS-FRAME sampling, larger matched samples, within-asset or "
         "multi-geometry designs, and independent height/width measurements. "
         "They should not claim a TRUSS-FRAME OCV contrast from this "
         "population. Pre-registered common-support and caliper rules should "
         "be carried forward."),
    ]
    for index, (question, answer) in enumerate(answers, start=1):
        lines.append(f"{index}. **{question}** {answer}")
    lines.append("")
    lines.append("## Scientific limitations")
    lines.append("")
    lines.append("- Observational associations only; no causal claim.")
    lines.append("- Small matched samples (ARCH 9, BEAM 5, BOX 5) and wide "
                 "confidence intervals.")
    lines.append("- FRAME and PLATE_GIRDER are not identifiable in the "
                 "observed length range.")
    lines.append("- BEAM matched pairs are predominantly ASCENDING (4/1), so "
                 "orbit generalization is limited.")
    lines.append("- Eighteen assets have no qualified spatial OCV and are not "
                 "imputed.")
    lines.append("- No structural condition, damage or health inference is "
                 "made. Higher OCV is not interpreted as better structural "
                 "health.")
    lines.append("- Documented length is the primary definition; geometry "
                 "length is a sensitivity diagnostic only.")
    lines.append("")
    lines.append("## Validation and freeze boundary")
    lines.append("")
    lines.append(f"- Validation status: `{validation['status']}`; "
                 f"{len(validation['checks'])} checks, "
                 f"{len(validation['failed_checks'])} failed.")
    lines.append(f"- Freeze boundary status: "
                 f"`{freeze_info.get('status')}`.")
    lines.append(f"- Historical analysis SHA-256: "
                 f"`{freeze_info.get('historical_analysis_sha256')}` "
                 f"(expected `{core.HISTORICAL_ANALYSIS_SHA}`).")
    lines.append(f"- Registered additive directories: "
                 f"{', '.join(freeze_info.get('registered_additive_directories') or [])}.")
    lines.append(f"- No frozen artifact was modified; no OCV was recomputed.")
    lines.append("")
    lines.append("## Figures")
    lines.append("")
    for name in sorted(figures):
        lines.append(f"- `figures/{name}`")
    lines.append("")
    lines.append("## Canonical result")
    lines.append("")
    lines.append(f"- Canonical result SHA-256: "
                 f"`{canonical_result_sha256}`")
    lines.append("")
    return "\n".join(lines)


def run(output_dir: Path | None = None) -> dict:
    research = core.research_root()
    output_dir = (output_dir or
                  (core.analysis_root(research) / ANALYSIS_ID)
                  ).expanduser().resolve()
    figures_dir = output_dir / "figures"
    results_dir = output_dir / "results"
    provenance_dir = output_dir / "provenance"
    for directory in (output_dir, figures_dir, results_dir, provenance_dir):
        directory.mkdir(parents=True, exist_ok=True)

    verified = core.verify_inputs(research)
    freeze_info = verified["historical_freeze"]
    if freeze_info.get("status") != "PASS":
        raise core.CoreError("historical freeze boundary failed")
    if freeze_info.get("historical_analysis_sha256") != \
            core.HISTORICAL_ANALYSIS_SHA:
        raise core.CoreError("historical analysis hash changed")
    if not freeze_info.get("audit_directory_registered"):
        raise core.CoreError("truss_length_matched_v1 is not registered")

    assets, model_assets, population = core.load_assets(research, verified)
    length_distribution = core.compute_length_distribution(assets)
    log_caliper = core.MATCH_CALIPER_SD * \
        core.R3_STANDARDIZATION["log_length_sd"]
    incidence_caliper = core.INCIDENCE_CALIPER_SD * \
        core.R3_STANDARDIZATION["incidence_sd"]

    pair_analyses = {}
    for other_class in core.COMPARISON_CLASSES:
        pair_analyses[f"TRUSS|{other_class}"] = core.analyze_pair(
            assets, model_assets, other_class, log_caliper,
            incidence_caliper)
    global_correction = core.apply_global_correction(pair_analyses)
    length_comparisons = {
        key: pair["comparison_lengths"]
        for key, pair in pair_analyses.items()}
    length_adjusted = core.run_length_adjusted(model_assets, pair_analyses)
    hypotheses = core.assess_hypotheses(
        length_distribution, pair_analyses, length_adjusted)
    frame_assessment = core.assess_truss_pair(
        pair_analyses["TRUSS|FRAME"], "frame")
    box_assessment = core.assess_truss_pair(
        pair_analyses["TRUSS|BOX_GIRDER"], "box-girder")

    figures = generate_figures(
        assets, model_assets, length_distribution, pair_analyses,
        length_adjusted, hypotheses, figures_dir, log_caliper,
        incidence_caliper)

    artifacts = {}
    input_inventory = {
        "schema": "paper3-truss-length-matched-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "population": {
            "path": "data/21_corrected_ocv_population",
            "canonical_full_run_sha256": core.POPULATION_CANONICAL,
            "manifest_sha256": verified["population_manifest_sha256"],
            "counts": verified["population_manifest"]["counts"],
        },
        "r1": {
            "path": "analysis/r1_observability_coverage_v1",
            "canonical_result_sha256": core.R1_CANONICAL,
            "manifest_sha256": verified["r1_manifest_sha256"],
            "verification": verified["r1_canonical_check"],
        },
        "r2": {
            "path": "analysis/r2_ocv_signatures_v1",
            "canonical_result_sha256": core.R2_CANONICAL,
            "manifest_sha256": verified["r2_manifest_sha256"],
            "verification": verified["r2_canonical_check"],
        },
        "r3": {
            "path": "analysis/r3_morphology_geometry_v1",
            "canonical_result_sha256": core.R3_CANONICAL,
            "manifest_sha256": verified["r3_manifest_sha256"],
            "verification": verified["r3_check"],
        },
        "dimension_audit": {
            "path": "analysis/asset_dimension_audit_v1",
            "canonical_result_sha256": core.DIMENSION_CANONICAL,
            "manifest_sha256": verified["dimension_manifest_sha256"],
            "verification": verified["dimension_check"],
        },
        "morphology_identifiability": {
            "path": "analysis/morphology_identifiability_v1",
            "canonical_result_sha256": core.IDENTIFIABILITY_CANONICAL,
            "manifest_sha256":
                verified["identifiability_manifest_sha256"],
            "verification": verified["identifiability_check"],
        },
        "morphology": {
            "path": "data/morphology",
            "population_sha256": verified["morphology_population_sha256"],
            "sample_freeze_sha256": core.file_sha256(
                research / "data" / "morphology" /
                "morphology_sample_freeze_v1.json"),
        },
        "historical_freeze": freeze_info,
        "checks": verified["checks"],
        "frozen_artifacts_modified": False,
    }
    artifacts["input_inventory.json"] = write_json(
        output_dir / "input_inventory.json", input_inventory)
    artifacts["population_eligibility.json"] = write_json(
        output_dir / "population_eligibility.json", population)
    artifacts["truss_length_distribution.json"] = write_json(
        output_dir / "truss_length_distribution.json", length_distribution)
    artifacts["morphology_length_comparison.json"] = write_json(
        output_dir / "morphology_length_comparison.json", {
            "schema": "paper3-truss-morphology-length-comparison/1",
            "analysis_id": ANALYSIS_ID,
            "length_definition": length_distribution["length_definition"],
            "comparisons": length_comparisons,
            "multiple_comparison": {
                "note": ("Five pre-specified TRUSS comparisons; no "
                         "significance threshold is applied to the descriptive "
                         "length contrasts."),
            },
        })
    support_output = {
        "schema": "paper3-truss-common-support/1",
        "analysis_id": ANALYSIS_ID,
        "support_definition": (
            "Central common support is the intersection of the observed "
            "10th-90th percentile documented-length intervals. Observed-range "
            "and interquartile intersections are reported separately. The "
            "identification gate requires a non-empty central interval, "
            "overlap coefficient >= 0.20, at least five model-eligible assets "
            "per class inside the interval, and at least five matched pairs."),
        "comparisons": {
            key: {
                "status": pair["status"],
                "reason": pair["reason"],
                **pair["support"],
            }
            for key, pair in pair_analyses.items()},
    }
    artifacts["common_support.json"] = write_json(
        output_dir / "common_support.json", support_output)
    matching_output = {
        "schema": "paper3-truss-matching-diagnostics/1",
        "analysis_id": ANALYSIS_ID,
        "matching_rule": (
            "Primary distance: absolute difference in log documented length. "
            "Log-length caliper: 0.25 population SD. Exact orbit direction. "
            "Secondary geometry constraint: incidence angle within 0.5 "
            "population SD. One-to-one optimal assignment without reuse. "
            "OCV values are not used."),
        "reuse_policy": (
            "Each asset is used at most once within a pairwise comparison. "
            "The same TRUSS asset may appear in different pairwise "
            "comparisons; pairs are never pooled across comparisons."),
        "calipers": {
            "log_length": log_caliper,
            "incidence_degrees": incidence_caliper,
            "log_length_sd": core.R3_STANDARDIZATION["log_length_sd"],
            "incidence_sd": core.R3_STANDARDIZATION["incidence_sd"],
        },
        "comparisons": {
            key: {
                "status": pair["status"],
                "reason": pair["reason"],
                "primary": {
                    "n_pairs": len(pair["primary_pairs"]),
                    "balance": pair["primary_balance"],
                    "asset_ids": pair["matched_asset_ids"],
                },
                "sensitivity_no_incidence_caliper": {
                    "n_pairs": len(pair["sensitivity_pairs"]),
                    "balance": pair["sensitivity_balance"],
                    "asset_ids": pair["sensitivity_asset_ids"],
                },
                "unmatched": pair["unmatched"],
            }
            for key, pair in pair_analyses.items()},
    }
    artifacts["matching_diagnostics.json"] = write_json(
        output_dir / "matching_diagnostics.json", matching_output)
    matched_ocv_output = {
        "schema": "paper3-truss-matched-ocv-comparison/1",
        "analysis_id": ANALYSIS_ID,
        "outcome_metrics": {
            "A": "canonical spatial OCV cells",
            "D": "dimensionless bounded (0, 1]",
            "F": "canonical OCV components",
            "S": "canonical OCV cells",
        },
        "primary_unit": "asset",
        "repeated_observations_treated_as_independent": False,
        "multiple_comparison": global_correction,
        "comparisons": {
            key: {
                "status": pair["status"],
                "reason": pair["reason"],
                "n_pairs": len(pair["primary_pairs"]),
                "metrics": pair["matched_ocv"],
                "sensitivity_no_incidence_caliper": {
                    "n_pairs": len(pair["sensitivity_pairs"]),
                    "metrics": pair["sensitivity_ocv"],
                },
            }
            for key, pair in pair_analyses.items()},
    }
    artifacts["matched_ocv_comparison.json"] = write_json(
        output_dir / "matched_ocv_comparison.json", matched_ocv_output)
    artifacts["length_adjusted_comparison.json"] = write_json(
        output_dir / "length_adjusted_comparison.json", length_adjusted)
    artifacts["truss_frame_assessment.json"] = write_json(
        output_dir / "truss_frame_assessment.json", frame_assessment)
    artifacts["truss_box_girder_assessment.json"] = write_json(
        output_dir / "truss_box_girder_assessment.json", box_assessment)
    artifacts["hypothesis_assessment.json"] = write_json(
        output_dir / "hypothesis_assessment.json", hypotheses)

    matched_fields = [
        "comparison", "pair_index", "truss_asset_id", "comparison_asset_id",
        "truss_length_m", "comparison_length_m", "log_length_difference",
        "absolute_log_length_difference", "truss_incidence_deg",
        "comparison_incidence_deg", "incidence_difference", "orbit_direction",
        "match_quality",
    ]
    for metric in core.METRICS:
        matched_fields += [f"{metric}_truss", f"{metric}_comparison",
                           f"{metric}_difference"]
    matched_rows = []
    for key, pair in pair_analyses.items():
        if pair["status"] != "IDENTIFIABLE":
            continue
        for index, item in enumerate(pair["primary_pairs"], start=1):
            row = {
                "comparison": key,
                "pair_index": index,
                "truss_asset_id": item["left"]["asset_id"],
                "comparison_asset_id": item["right"]["asset_id"],
                "truss_length_m": item["left"]["documented_length_m"],
                "comparison_length_m":
                    item["right"]["documented_length_m"],
                "log_length_difference":
                    item["left"]["log_documented_length"] -
                    item["right"]["log_documented_length"],
                "absolute_log_length_difference":
                    item["absolute_log_length_difference"],
                "truss_incidence_deg":
                    item["left"]["incidence_mid_deg"],
                "comparison_incidence_deg":
                    item["right"]["incidence_mid_deg"],
                "incidence_difference": item["incidence_difference"],
                "orbit_direction": item["left"]["orbit_direction"],
                "match_quality": pair["primary_balance"]["match_quality"],
            }
            for metric in core.METRICS:
                left_value = item["left"][f"{metric}_median_raw"]
                right_value = item["right"][f"{metric}_median_raw"]
                row[f"{metric}_truss"] = left_value
                row[f"{metric}_comparison"] = right_value
                row[f"{metric}_difference"] = left_value - right_value
            matched_rows.append(row)
    artifacts["matched_assets.csv"] = write_csv(
        output_dir / "matched_assets.csv", matched_fields, matched_rows)
    artifacts["results/matched_assets.csv"] = write_csv(
        results_dir / "matched_assets.csv", matched_fields, matched_rows)

    length_rows = []
    for key, item in length_comparisons.items():
        length_rows.append({
            "comparison": key,
            "n_truss": item["n_left"],
            "n_comparison": item["n_right"],
            "truss_median_m": item["left"]["median"],
            "comparison_median_m": item["right"]["median"],
            "median_ratio_truss_over_comparison":
                item["median_ratio_left_over_right"],
            "ratio_ci_low": item["median_ratio_bootstrap_ci"]["low"],
            "ratio_ci_high": item["median_ratio_bootstrap_ci"]["high"],
            "overlap_coefficient":
                item["distribution_overlap"]["overlap_coefficient"],
            "ks_statistic": item["ks"]["statistic"],
            "systematic_length_difference":
                item["systematic_length_difference"],
        })
    artifacts["results/morphology_length_comparison.csv"] = write_csv(
        results_dir / "morphology_length_comparison.csv",
        ["comparison", "n_truss", "n_comparison", "truss_median_m",
         "comparison_median_m", "median_ratio_truss_over_comparison",
         "ratio_ci_low", "ratio_ci_high", "overlap_coefficient",
         "ks_statistic", "systematic_length_difference"], length_rows)

    support_rows = []
    for key, pair in pair_analyses.items():
        support = pair["support"]
        support_rows.append({
            "comparison": key,
            "status": pair["status"],
            "reason": pair["reason"],
            "central_low_m": support["central_80_interval"][0]
            if support["central_80_interval"] else None,
            "central_high_m": support["central_80_interval"][1]
            if support["central_80_interval"] else None,
            "truss_support_n": support["left_inside_model_n"],
            "comparison_support_n": support["right_inside_model_n"],
            "overlap_coefficient": support["overlap_coefficient"],
            "ks_statistic": support["ks"]["statistic"],
            "primary_matched_pairs": len(pair["primary_pairs"]),
            "sensitivity_matched_pairs": len(pair["sensitivity_pairs"]),
            "incidence_smd": pair["primary_balance"][
                "incidence_standardized_mean_difference"],
            "orbit_composition": json.dumps(
                pair["primary_balance"]["orbit_composition"],
                sort_keys=True),
        })
    artifacts["results/common_support.csv"] = write_csv(
        results_dir / "common_support.csv",
        ["comparison", "status", "reason", "central_low_m", "central_high_m",
         "truss_support_n", "comparison_support_n", "overlap_coefficient",
         "ks_statistic", "primary_matched_pairs",
         "sensitivity_matched_pairs", "incidence_smd",
         "orbit_composition"], support_rows)

    ocv_rows = []
    for key, pair in pair_analyses.items():
        for metric in core.METRICS:
            record = pair["matched_ocv"][metric]
            if not record.get("estimable"):
                ocv_rows.append({
                    "comparison": key, "metric": metric, "estimable": False,
                    "n_pairs": record.get("n_pairs"),
                    "reason": record.get("reason"),
                })
                continue
            interval = record["median_difference_bootstrap_ci"]
            ocv_rows.append({
                "comparison": key,
                "metric": metric,
                "estimable": True,
                "n_pairs": record["n_pairs"],
                "truss_median": record["truss_median"],
                "comparison_median": record["comparison_median"],
                "median_difference":
                    record["median_difference_left_minus_right"],
                "ci_low": interval["low"],
                "ci_high": interval["high"],
                "wilcoxon_p": record["wilcoxon_p"],
                "p_bonferroni_comparison":
                    record["p_bonferroni_comparison"],
                "p_bonferroni_global": record["p_bonferroni_global"],
                "rank_biserial": record["rank_biserial"],
                "proportion_positive": record["proportion_positive"],
                "proportion_negative": record["proportion_negative"],
                "proportion_zero": record["proportion_zero"],
            })
    artifacts["results/matched_ocv_comparison.csv"] = write_csv(
        results_dir / "matched_ocv_comparison.csv",
        ["comparison", "metric", "estimable", "n_pairs", "reason",
         "truss_median", "comparison_median", "median_difference", "ci_low",
         "ci_high", "wilcoxon_p", "p_bonferroni_comparison",
         "p_bonferroni_global", "rank_biserial", "proportion_positive",
         "proportion_negative", "proportion_zero"], ocv_rows)

    adjusted_rows = []
    for metric in core.METRICS:
        item = length_adjusted["metrics"][metric]
        coefficient = item["model_LM"]["truss_coefficient"]
        morphology = item["incremental"]["G1_to_MODEL_LM"]
        geometry = item["incremental"]["G1_minus_G0_geometry"]
        adjusted_rows.append({
            "metric": metric,
            "length_r2": item["model_L"]["r2"],
            "length_coefficient":
                item["model_L"]["length_coefficient"]["estimate"],
            "length_p": item["model_L"]["length_coefficient"]["p_hc3"],
            "truss_coefficient": coefficient["estimate"],
            "truss_se_hc3": coefficient["se_hc3"],
            "truss_ci_low": coefficient["ci_low"],
            "truss_ci_high": coefficient["ci_high"],
            "truss_p": coefficient["p_hc3"],
            "morphology_partial_r2": morphology.get("partial_r2"),
            "morphology_p": morphology.get("p"),
            "morphology_p_bonferroni": morphology.get("p_bonferroni"),
            "geometry_partial_r2": geometry.get("partial_r2"),
            "geometry_p": geometry.get("p"),
            "classification": item["classification"],
        })
    artifacts["results/length_adjusted_comparison.csv"] = write_csv(
        results_dir / "length_adjusted_comparison.csv",
        ["metric", "length_r2", "length_coefficient", "length_p",
         "truss_coefficient", "truss_se_hc3", "truss_ci_low",
         "truss_ci_high", "truss_p", "morphology_partial_r2",
         "morphology_p", "morphology_p_bonferroni", "geometry_partial_r2",
         "geometry_p", "classification"], adjusted_rows)

    hypothesis_rows = []
    for key, item in hypotheses["hypotheses"].items():
        hypothesis_rows.append({
            "hypothesis": key,
            "status": item["status"],
            "statement": item["statement"],
            "qualification": item.get("qualification"),
        })
    artifacts["results/hypothesis_assessment.csv"] = write_csv(
        results_dir / "hypothesis_assessment.csv",
        ["hypothesis", "status", "statement", "qualification"],
        hypothesis_rows)

    counts = {
        "assets_accounted": len(assets),
        "truss_assets": population["class_distribution_all"].get("TRUSS", 0),
        "model_assets": len(model_assets),
        "missing_assets": len(assets) - len(model_assets),
        "classes": len(core.CLASS_ORDER),
        "comparisons": len(core.COMPARISON_CLASSES),
        "identifiable_comparisons": sum(
            1 for pair in pair_analyses.values()
            if pair["status"] == "IDENTIFIABLE"),
        "not_identifiable_comparisons": sum(
            1 for pair in pair_analyses.values()
            if pair["status"] != "IDENTIFIABLE"),
        "matched_pairs_total": sum(
            len(pair["primary_pairs"]) for pair in pair_analyses.values()),
        "sensitivity_pairs_total": sum(
            len(pair["sensitivity_pairs"]) for pair in pair_analyses.values()),
        "figures": len(figures),
        "metrics": len(core.METRICS),
        "bootstrap_replicates": core.BOOTSTRAP_REPLICATES,
        "qualified_observations":
            population["asset_accounting"]["eligible_observations"],
        "available_observations":
            population["asset_accounting"]["available_observations"],
        "partially_available_observations":
            population["asset_accounting"][
                "partially_available_observations"],
    }
    input_hashes = {
        "population_canonical": core.POPULATION_CANONICAL,
        "r1_canonical": core.R1_CANONICAL,
        "r2_canonical": core.R2_CANONICAL,
        "r3_canonical": core.R3_CANONICAL,
        "dimension_canonical": core.DIMENSION_CANONICAL,
        "morphology_identifiability_canonical":
            core.IDENTIFIABILITY_CANONICAL,
        "historical_analysis_sha256":
            freeze_info.get("historical_analysis_sha256"),
    }

    validation = core.validate(
        assets, model_assets, verified, freeze_info, pair_analyses,
        length_adjusted, hypotheses, support_output, matching_output,
        figures, None, log_caliper, incidence_caliper)
    artifacts["validation.json"] = write_json(
        output_dir / "validation.json", validation)
    status = ("DONE" if validation["status"] == "PASS"
              else "BLOCKED_STATISTICAL_VALIDATION")

    provenance = {
        "schema": "paper3-truss-length-matched-input-provenance/1",
        "analysis_id": ANALYSIS_ID,
        "inputs": {
            "population_manifest": core.file_sha256(
                research / "data" / "21_corrected_ocv_population" /
                "manifest.json"),
            "r1_asset_coverage": core.file_sha256(
                core.analysis_root(research) /
                "r1_observability_coverage_v1" / "asset_coverage.csv"),
            "r1_asset_geometry_coverage": core.file_sha256(
                core.analysis_root(research) /
                "r1_observability_coverage_v1" /
                "asset_geometry_coverage.csv"),
            "r2_asset_signatures": core.file_sha256(
                core.analysis_root(research) /
                "r2_ocv_signatures_v1" / "asset_signatures.csv"),
            "r3_asset_model_inputs": core.file_sha256(
                core.analysis_root(research) /
                "r3_morphology_geometry_v1" / "asset_model_inputs.csv"),
            "dimension_asset_inventory": core.file_sha256(
                core.analysis_root(research) /
                "asset_dimension_audit_v1" /
                "asset_dimension_inventory.csv"),
        },
        "ocv_recomputed": False,
        "frozen_artifacts_modified": False,
        "missing_values_imputed": False,
    }
    env = {
        "schema": "paper3-truss-length-matched-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "scipy_version": __import__("scipy").__version__,
        "platform": sys.platform,
        "wall_clock_timestamps_embedded": False,
    }
    canonicalization = {
        "schema": "paper3-truss-length-matched-canonicalization/1",
        "analysis_id": ANALYSIS_ID,
        "canonical_payload": (
            "analysis_id, schema (manifest schema), status, counts, "
            "input_hashes, artifacts (excluding manifest.json, report.md, "
            "provenance/ and figures/), figures, validation_status"),
        "canonical_json": "sort_keys, compact separators, UTF-8",
        "excluded_from_payload": [
            "manifest.json", "report.md", "provenance/*", "figures/*"],
        "figure_records_in_payload": True,
    }

    provisional = build_manifest(
        artifacts, figures, validation, status, counts, input_hashes, None)
    canonical = provisional["canonical_result_sha256"]
    report = build_report(
        assets, model_assets, population, verified, freeze_info,
        length_distribution, length_comparisons, pair_analyses,
        length_adjusted, frame_assessment, box_assessment, hypotheses,
        validation, status, canonical, figures, counts)
    report_path = output_dir / "report.md"
    report_path.write_text(report, encoding="utf-8")
    artifacts["report.md"] = {
        "bytes": report_path.stat().st_size,
        "sha256": core.file_sha256(report_path)}

    artifacts["provenance/input_provenance.json"] = write_json(
        provenance_dir / "input_provenance.json", provenance)
    artifacts["provenance/analysis_environment.json"] = write_json(
        provenance_dir / "analysis_environment.json", env)
    artifacts["provenance/freeze_boundary.json"] = write_json(
        provenance_dir / "freeze_boundary.json", freeze_info)
    artifacts["provenance/canonicalization.json"] = write_json(
        provenance_dir / "canonicalization.json", canonicalization)

    manifest = build_manifest(
        artifacts, figures, validation, status, counts, input_hashes,
        canonical)
    manifest_record = write_json(output_dir / "manifest.json", manifest)

    replay = {
        "schema": "paper3-truss-length-matched-replay-check/1",
        "analysis_id": ANALYSIS_ID,
        "canonical_result_sha256": manifest["canonical_result_sha256"],
        "manifest_sha256": manifest_record["sha256"],
        "artifact_count": len(manifest["artifacts"]),
        "figure_count": len(figures),
        "validation_status": validation["status"],
        "status": status,
    }
    write_json(provenance_dir / "replay_check.json", replay)
    return {
        "status": status,
        "canonical_result_sha256": manifest["canonical_result_sha256"],
        "manifest_sha256": manifest_record["sha256"],
        "validation_status": validation["status"],
        "assets": len(assets),
        "model_assets": len(model_assets),
        "matched_pairs_total": counts["matched_pairs_total"],
        "identifiable_comparisons": counts["identifiable_comparisons"],
        "output_dir": str(output_dir),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="truss_length_matched.py")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args(argv)
    result = run(Path(args.output_dir) if args.output_dir else None)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "DONE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
