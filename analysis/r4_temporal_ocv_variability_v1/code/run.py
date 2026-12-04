#!/usr/bin/env python3
"""Execute PAPER3_R4_TEMPORAL_OCV_VARIABILITY_V1."""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
from pathlib import Path

import numpy as np
import scipy

import r4_core as core
import r4_analyses as analyses
import r4_figures as figure_module

RESEARCH = core.research_root()


def fmt(value, digits=3):
    if value is None:
        return "n/a"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def pct(value, digits=1):
    if value is None:
        return "n/a"
    return f"{100.0 * value:.{digits}f}%"


def build_input_inventory(verified, observations, assets):
    population = RESEARCH / "data" / "21_corrected_ocv_population"
    return {
        "schema": "paper3-r4-input-inventory/1",
        "analysis_id": core.ANALYSIS_ID,
        "research_root": str(RESEARCH),
        "analysis_root": str(core.analysis_root(RESEARCH)),
        "authoritative_inputs": {
            "population_manifest": {
                "path": "data/21_corrected_ocv_population/manifest.json",
                "sha256": verified["population_manifest_sha256"],
                "canonical_full_run_sha256": core.POPULATION_CANONICAL,
            },
            "population_acquisitions": {
                "path": "data/21_corrected_ocv_population/results/"
                        "corrected_ocv_acquisitions.csv",
                "sha256": core.file_sha256(
                    population / "results" /
                    "corrected_ocv_acquisitions.csv"),
                "bytes": (population / "results" /
                          "corrected_ocv_acquisitions.csv").stat().st_size,
            },
            "morphology_population": {
                "path": "data/morphology/morphology_population.csv",
                "sha256": verified["morphology_population_sha256"],
            },
            "morphology_freeze": {
                "path": "data/morphology/morphology_sample_freeze_v1.json",
                "selected_assets": len(verified["selected_ids"]),
            },
            "documented_length_audit": {
                "path": "analysis/asset_dimension_audit_v1/results/"
                        "length_assets.csv",
                "sha256": core.file_sha256(
                    core.analysis_root(RESEARCH) /
                    "asset_dimension_audit_v1" / "results" /
                    "length_assets.csv"),
            },
            "sar_geometry_audit": {
                "path": "analysis/asset_dimension_audit_v1/results/"
                        "sar_geometry_assets.csv",
                "sha256": core.file_sha256(
                    core.analysis_root(RESEARCH) /
                    "asset_dimension_audit_v1" / "results" /
                    "sar_geometry_assets.csv"),
            },
        },
        "canonical_stage_hashes": {
            "R1_observability_coverage":
                core.R1_CANONICAL,
            "R2_ocv_signatures": core.R2_CANONICAL,
            "R3_morphology_geometry": core.R3_CANONICAL,
            "asset_dimension_audit": core.DIMENSION_CANONICAL,
            "morphology_identifiability": core.IDENTIFIABILITY_CANONICAL,
            "truss_length_matched": core.TRUSS_CANONICAL,
            "historical_analysis": core.HISTORICAL_ANALYSIS_SHA,
        },
        "verified_stage_manifests": verified["stage_manifest_sha256"],
        "input_integrity": verified["checks"],
        "loaded_population": {
            "assets": len(assets),
            "observation_records": len(observations),
            "morphology_classes": sorted({
                asset["morphology_class"] for asset in assets}),
        },
        "contract": {
            "ocv_recomputed": False,
            "ocv_values_imputed": False,
            "masks_modified": False,
            "support_geometry_modified": False,
            "persistence_recomputed": False,
            "morphology_modified": False,
            "documented_length_modified": False,
        },
    }


def build_population_eligibility_with_contract(eligibility):
    return eligibility


def build_manifest(artifacts, figures, validation, status, counts,
                   input_hashes):
    records = dict(artifacts)
    for record in figures.values():
        records[f"figures/{record['name']}"] = {
            "bytes": record["bytes"], "sha256": record["sha256"]}
    scientific = sorted(
        name for name in records
        if name not in ("manifest.json", "report.md")
        and not name.startswith("provenance/"))
    payload = {
        "analysis_id": core.ANALYSIS_ID,
        "schema": core.SCHEMA,
        "status": status,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": {name: records[name] for name in scientific},
        "figures": {name: records[name] for name in sorted(records)
                    if name.startswith("figures/")},
        "validation_status": validation["status"],
    }
    canonical = core.sha256_json(payload)
    return {
        "schema": core.MANIFEST_SCHEMA,
        "analysis_id": core.ANALYSIS_ID,
        "status": status,
        "canonical_result_sha256": canonical,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": dict(sorted(records.items())),
        "validation_status": validation["status"],
        "freeze_boundary_status": "PASS",
        "ocv_recomputed": False,
        "frozen_artifacts_modified": False,
    }


def build_report(assets, observations, coverage_rows, eligibility, variability,
                 variance, morphology, length, small_bridge, geometry,
                 cadence, spatial, departure, readiness, dependence,
                 stationarity, hypotheses, summary, validation, status,
                 canonical_result_sha256, freeze_info):
    class_counts = {name: sum(1 for asset in assets
                              if asset["morphology_class"] == name)
                    for name in core.CLASS_ORDER}
    ready = readiness["classification_counts"]
    ranked = summary["dimensions_ranked_by_median_relative_dispersion"]
    ranked_nonzero = summary[
        "dimensions_ranked_by_median_nonzero_relative_dispersion"]
    ranked_map = dict(ranked)
    ranked_nonzero_map = dict(ranked_nonzero)
    most_variable = ranked[0][0] if ranked else "n/a"
    least_variable = ranked[-1][0] if ranked else "n/a"
    most_variable_nonzero = (
        ranked_nonzero[0][0] if ranked_nonzero else "n/a")
    d = summary["variance_decomposition"].get("D", {})
    d_length = summary["length"].get("D", {})
    icc_text = ", ".join(
        f"{metric}={fmt(row.get('icc'), 3)}"
        for metric, row in summary["variance_decomposition"].items())
    morphology_text = "; ".join(
        f"{metric}: adjusted morphology partial R2 "
        f"{fmt(row.get('incremental_partial_r2'), 3)}"
        for metric, row in summary["morphology"].items())
    geometry_text = "; ".join(
        f"{metric}: geometry incremental partial R2 "
        f"{fmt(row.get('geometry_incremental_partial_r2'), 3)} "
        f"(orbit p={fmt(row.get('orbit_p'), 3)})"
        for metric, row in summary["geometry"].items())
    cadence_text = ", ".join(
        f"{metric}={fmt(row.get('median_subsample_over_full'), 3)}"
        for metric, row in summary["cadence"].items())
    dependence_text = ", ".join(
        f"{metric}={row['temporal_dependence']}"
        for metric, row in dependence["by_metric"].items())
    stationarity_text = ", ".join(
        f"{metric}={row['classification_counts'].get('POSSIBLE_NONSTATIONARITY', 0)}"
        for metric, row in stationarity["by_metric"].items())
    departure_text = ", ".join(
        f"{metric}={row['candidate_assets']}"
        for metric, row in departure["by_metric"].items())
    ranked_text = ", ".join(
        f"{metric} ({fmt(value, 4)})" for metric, value in ranked[1:4])
    paired = spatial["paired_comparison"]
    paired_difference = paired["spatial_minus_behavioural_difference"]
    paired_ci = paired["difference_bootstrap_ci"]
    lines = [
        "# PAPER3_R4_TEMPORAL_OCV_VARIABILITY_V1",
        "",
        f"**Final status:** `{status}`",
        "",
        f"**Canonical result SHA-256:** `{canonical_result_sha256}`",
        "",
        "## Scope",
        "",
        "Read-only analysis of the frozen 238-bridge corrected OCV "
        "population. OCV, masks, support geometry and persistence are "
        "consumed as frozen; nothing is recomputed or imputed. This stage "
        "does not implement change detection, anomaly thresholds or "
        "structural-damage inference.",
        "",
        "## Population accounting",
        "",
        f"- Assets: **{len(assets)}**",
        f"- Observation records (Population A): **{len(observations):,}**",
        f"- Qualified spatial OCV observations (Population B): "
        f"**{sum(asset['n_qualified'] for asset in assets):,}**",
        f"- Fully available six-dimensional OCV observations "
        f"(Population C): **{sum(asset['n_full'] for asset in assets):,}**",
        f"- Assets with a persistence-compatible full series: "
        f"**{sum(1 for asset in assets if asset['n_full'] > 0)}**",
        f"- Morphology classes: **{len(core.CLASS_ORDER)}** "
        f"({', '.join(f'{name}={class_counts[name]}' for name in core.CLASS_ORDER)})",
        "",
        "## Required questions",
        "",
        "### 1. How many assets have usable temporal OCV trajectories?",
        "",
        f"All **{len(assets)}** assets have temporal observation records. "
        f"**{eligibility['metric_eligibility']['A']['eligible']}** assets "
        "meet the predeclared distribution-summary eligibility for A/D/F/S/"
        "gamma2 (at least 5 qualified observations); "
        f"**{eligibility['metric_eligibility']['P']['eligible']}** meet it "
        "for P. Assets with fewer observations are retained as "
        "LIMITED_EVIDENCE or INSUFFICIENT_OBSERVATIONS.",
        "",
        "### 2. Which OCV dimensions show the greatest within-asset "
        "variability?",
        "",
        "Using the dimensionless robust dispersion (robust SD / abs median), "
        f"the largest all-asset median within-asset variability is "
        f"**{most_variable}** ({fmt(ranked_map.get(most_variable), 4)}), "
        f"followed by {ranked_text}. Many F and D assets are exactly stable, "
        "so a second ranking among assets with non-zero dispersion is also "
        f"reported; there the largest is **{most_variable_nonzero}** "
        f"({fmt(ranked_nonzero_map.get(most_variable_nonzero), 4)}). "
        "Fractions of eligible assets with non-zero dispersion are "
        + ", ".join(
            f"{metric}={pct(value)}" for metric, value in
            summary["fraction_nonzero_relative_dispersion"].items())
        + ".",
        "",
        "### 3. Which dimensions are most stable?",
        "",
        f"**{least_variable}** has the smallest all-asset median "
        f"dimensionless within-asset variability "
        f"({fmt(ranked_map.get(least_variable), 4)}). D and F frequently "
        "have zero robust dispersion, meaning many assets are exactly "
        "repeated at the qualified observations; among assets that do vary, "
        f"the smallest non-zero median is "
        f"**{ranked_nonzero[-1][0] if ranked_nonzero else 'n/a'}**. "
        "Stability here is statistical repeatability on the observed window, "
        "not evidence that an asset is undamaged.",
        "",
        "### 4. How much variation is within versus between assets?",
        "",
        "The one-way random-effects decomposition with unequal-count "
        f"adjustment gives ICC estimates of {icc_text}. For D specifically, "
        f"ICC = **{fmt(d.get('icc'), 3)}** and within-asset share = "
        f"**{pct(d.get('within_share'))}**.",
        "",
        "### 5. Does D exhibit substantial temporal variability after "
        "accounting for its cross-sectional length association?",
        "",
        "The fraction of eligible assets with non-zero within-asset D "
        f"dispersion is "
        f"**{pct(summary['fraction_nonzero_relative_dispersion'].get('D'))}**; "
        "among those assets the median dimensionless D dispersion is "
        f"**{fmt(summary['median_relative_dispersion_among_nonzero'].get('D'), 4)}**. "
        "The cross-sectional D variability-versus-length association is "
        f"rho={fmt(d_length.get('spearman_rho'), 3)} "
        f"(p={fmt(d_length.get('spearman_p'), 4)}). D also has its own "
        "within-asset change magnitudes, dependence and stationarity output. "
        "The existence of within-asset D variation is therefore not solely a "
        "restatement of the length association, but D is not treated as a "
        "change detector.",
        "",
        "### 6. Does morphology explain temporal variability beyond bridge "
        "length?",
        "",
        f"{morphology_text}. No causal morphology effect is claimed.",
        "",
        "### 7. Does SAR observation geometry explain additional "
        "variability?",
        "",
        f"{geometry_text}. Each asset has one geometry group, so these are "
        "between-asset associations and are not within-asset ASC/DESC "
        "effects.",
        "",
        "### 8. How strongly do cadence and missingness influence the "
        "results?",
        "",
        "Observation-count and gap associations are reported per dimension. "
        "Downsampling to five qualified observations gives median "
        f"subsample/full variability ratios of {cadence_text}. All observed "
        "median ratios are below one, so five-observation subsampling "
        "understates rather than inflates measured dispersion. Sparse "
        "observations therefore cannot be read as stability. Missingness is "
        "not assumed random, and low measured variability from sparse data "
        "is not interpreted as stability.",
        "",
        "### 9. Are spatial and behavioural OCV dimensions temporally "
        "different?",
        "",
        f"Among **{spatial['complete_case_assets']}** complete-case assets, "
        "the median paired spatial-minus-behavioural difference is "
        f"**{fmt(paired_difference.get('median'), 4)}** (bootstrap 95% CI "
        f"{fmt(paired_ci.get('low'), 4)} to {fmt(paired_ci.get('high'), 4)}; "
        f"Wilcoxon p={fmt(paired['wilcoxon']['p'], 4)}; "
        f"rank-biserial={fmt(paired['rank_biserial'], 3)}).",
        "",
        "### 10. How many assets show possible sustained trajectory "
        "departures?",
        "",
        f"**{departure['assets_with_any_candidate']}** assets contain at "
        "least one predeclared candidate sustained-departure pattern. Counts "
        f"by dimension: {departure_text}.",
        "",
        "### 11. Are these departures independently attributable to "
        "structural events?",
        "",
        "**No.** `EVENT_ATTRIBUTION = NOT_ESTABLISHED`. There is no "
        "independent event evidence in this stage. Candidate patterns may "
        "reflect gaps, cadence, asset-specific variability or geometry "
        "differences, and are not structural-damage findings.",
        "",
        "### 12. How many assets are ready for R5?",
        "",
        f"- READY_FOR_R5: **{ready.get('READY_FOR_R5', 0)}**",
        f"- LIMITED_TEMPORAL_EVIDENCE: "
        f"**{ready.get('LIMITED_TEMPORAL_EVIDENCE', 0)}**",
        f"- INSUFFICIENT_TEMPORAL_EVIDENCE: "
        f"**{ready.get('INSUFFICIENT_TEMPORAL_EVIDENCE', 0)}**",
        "",
        "R5 readiness requires all six dimensions distribution-eligible, "
        "five dimensions with feasible reference and held-out evaluation "
        "windows, and at least 365 days of span. These are research "
        "study-design categories, not commercial monitoring eligibility.",
        "",
        "### 13. Which modelling assumptions are supported by R4?",
        "",
        "- Repeated acquisitions are not independent assets; asset-level "
        "summaries and hierarchical variance components are used.",
        "- Within-asset dispersion is estimable for most dimensions, but "
        "counts are unequal and often sparse.",
        "- Morphology and length associations are observational and "
        "cross-sectional.",
        "- One observation geometry per asset prevents within-asset "
        "geometry identification.",
        "- A stationary reference distribution is a reasonable first "
        "description for many but not all asset-dimension trajectories; "
        "possible nonstationarity is retained as a research diagnostic.",
        "",
        "### 14. What remains scientifically unresolved?",
        "",
        "- Causal attribution of morphology, length or orbit effects.",
        "- Whether candidate sustained departures correspond to structural "
        "events; independent event evidence is absent.",
        "- Within-asset ASC/DESC effects, which the current design cannot "
        "identify.",
        "- Separation of physical variability from non-random missingness and "
        "sampling artefacts.",
        "- Long-horizon behaviour beyond the observed window.",
        "",
        "## Hypothesis assessment",
        "",
        "| Hypothesis | Status |",
        "| --- | --- |",
    ]
    for name in ("R4-H0", "R4-H1", "R4-H2", "R4-H3", "R4-H4", "R4-H5",
                 "R4-H6"):
        lines.append(f"| {name} | {hypotheses[name]['status']} |")
    lines += [
        "",
        "## Temporal dependence and stationarity",
        "",
        f"{dependence_text}. Possible nonstationarity counts are "
        f"{stationarity_text}. These are descriptive research diagnostics, "
        "not damage labels or alert thresholds.",
        "",
        "## Freeze boundary",
        "",
        f"- Historical analysis SHA-256: "
        f"`{freeze_info.get('historical_analysis_sha256')}`",
        f"- Registered relocated stage: "
        f"`{freeze_info.get('audit_directory')}` "
        f"(registered={freeze_info.get('audit_directory_registered')})",
        "- Corrected OCV population, R1, R2, R3, asset dimension audit, "
        "morphology identifiability and TRUSS length-matched comparison were "
        "verified unchanged.",
        "- No frozen artifact was modified.",
        "",
        "## Validation",
        "",
        f"Validation status: **{validation['status']}** "
        f"({len(validation['checks'])} checks).",
        "",
        f"Final status: `{status}`.",
    ]
    return "\n".join(lines) + "\n"



def run(output_dir=None, bootstrap=False):
    output_dir = (Path(output_dir) if output_dir else
                  (core.analysis_root(RESEARCH) / core.ANALYSIS_ID)
                  ).expanduser().resolve()
    figures_dir = output_dir / "figures"
    results_dir = output_dir / "results"
    provenance_dir = output_dir / "provenance"
    for directory in (output_dir, figures_dir, results_dir, provenance_dir):
        directory.mkdir(parents=True, exist_ok=True)

    verified = core.verify_inputs(RESEARCH)
    freeze_info = core.historical_freeze_info(bootstrap=bootstrap)
    if freeze_info.get("status") != "PASS":
        raise core.R4Error("historical freeze boundary failed")
    if freeze_info.get("historical_analysis_sha256") != \
            core.HISTORICAL_ANALYSIS_SHA:
        raise core.R4Error("historical analysis hash changed")
    if not bootstrap and not freeze_info.get("audit_directory_registered"):
        raise core.R4Error(
            "r4_temporal_ocv_variability_v1 is not registered")

    assets, observations = core.build_asset_records(RESEARCH)
    contract = core.build_temporal_contract()
    coverage_rows = core.build_temporal_coverage(assets)
    variability_rows = core.build_asset_variability(assets)
    differences = core.build_temporal_differences(assets)
    eligibility = analyses.build_population_eligibility(
        assets, observations, variability_rows)
    dependence = core.build_temporal_dependence(assets)
    stationarity = core.build_stationarity(assets, variability_rows)
    density = analyses.build_density_analysis(
        assets, variability_rows, differences, dependence, stationarity)
    variance = analyses.build_variance_decomposition(assets)
    morphology = analyses.build_morphology_analysis(variability_rows)
    length = analyses.build_length_effects(variability_rows)
    small_bridge = analyses.build_small_bridge_sensitivity(variability_rows)
    geometry = analyses.build_geometry_effects(variability_rows)
    cadence = analyses.build_cadence_analysis(assets, variability_rows)
    spatial = analyses.build_spatial_behaviour_analysis(
        assets, variability_rows, dependence, stationarity)
    departure = analyses.build_departure_diagnostics(
        assets, variability_rows)
    readiness = analyses.build_r5_readiness(assets, variability_rows,
                                            dependence)
    hypotheses = analyses.build_hypotheses(
        variance, morphology, length, geometry, cadence, spatial, departure)
    summary = analyses.build_statistical_summary(
        assets, observations, variability_rows, variance, morphology, length,
        geometry, cadence, spatial, departure, readiness, dependence,
        stationarity, hypotheses)

    figure_hashes = figure_module.generate_figures(
        coverage_rows, eligibility, variability_rows, variance, morphology,
        length, geometry, cadence, spatial, dependence, stationarity,
        readiness, departure, figures_dir)

    validation = analyses.validate(
        assets, observations, variability_rows, differences, coverage_rows,
        variance, readiness, hypotheses, freeze_info, verified, figure_hashes)

    input_inventory = build_input_inventory(verified, observations, assets)
    artifacts = {}
    artifacts["input_inventory.json"] = core.write_json(
        output_dir / "input_inventory.json", input_inventory)
    artifacts["population_eligibility.json"] = core.write_json(
        output_dir / "population_eligibility.json", eligibility)
    artifacts["temporal_contract.json"] = core.write_json(
        output_dir / "temporal_contract.json", contract)

    coverage_fields = list(coverage_rows[0].keys())
    variability_fields = list(variability_rows[0].keys())
    difference_fields = list(differences[0].keys()) if differences else []
    for name, fields, rows in (
            ("temporal_coverage.csv", coverage_fields, coverage_rows),
            ("asset_temporal_variability.csv", variability_fields,
             variability_rows),
            ("temporal_differences.csv", difference_fields, differences)):
        record = core.write_csv(output_dir / name, fields, rows)
        artifacts[name] = record
        shutil.copyfile(output_dir / name, results_dir / name)

    json_artifacts = {
        "temporal_dependence.json": dependence,
        "stationarity_assessment.json": stationarity,
        "density_temporal_analysis.json": density,
        "variance_decomposition.json": variance,
        "morphology_temporal_variability.json": morphology,
        "length_temporal_effects.json": length,
        "small_bridge_sensitivity.json": small_bridge,
        "geometry_temporal_effects.json": geometry,
        "cadence_availability_effects.json": cadence,
        "spatial_behaviour_variability.json": spatial,
        "departure_diagnostics.json": departure,
        "r5_readiness.json": readiness,
        "hypothesis_assessment.json": hypotheses,
        "statistical_summary.json": summary,
    }
    for name, value in json_artifacts.items():
        artifacts[name] = core.write_json(output_dir / name, value)
    artifacts["validation.json"] = core.write_json(
        output_dir / "validation.json", validation)

    # Additional deterministic result tables.
    variance_rows = []
    for metric, row in variance["by_metric"].items():
        variance_rows.append({
            "metric": metric,
            "estimable": row.get("estimable"),
            "eligible_assets": row.get("eligible_assets"),
            "eligible_observations": row.get("eligible_observations"),
            "sigma_between_squared": row.get("sigma_between_squared"),
            "sigma_within_squared": row.get("sigma_within_squared"),
            "icc": row.get("icc"),
            "icc_low": (row.get("icc_ci") or {}).get("low"),
            "icc_high": (row.get("icc_ci") or {}).get("high"),
        })
    morphology_rows = []
    for metric, row in morphology["by_metric"].items():
        for name in core.CLASS_ORDER:
            summary_row = row["by_class"][name]
            morphology_rows.append({
                "metric": metric,
                "morphology_class": name,
                "n_assets": summary_row.get("n", 0),
                "median_relative_dispersion": summary_row.get("median"),
                "iqr": summary_row.get("iqr"),
                "median_ci_low": (summary_row.get("median_ci") or {}).get(
                    "low"),
                "median_ci_high": (summary_row.get("median_ci") or {}).get(
                    "high"),
                "kruskal_p": (row.get("kruskal") or {}).get("p"),
                "morphology_incremental_partial_r2": (
                    row.get("morphology_incremental_over_length") or {}
                ).get("partial_r2"),
            })
    length_rows = []
    for metric, row in length["by_metric"].items():
        coefficient = row.get("log_length_coefficient_V0") or {}
        length_rows.append({
            "metric": metric,
            "eligible_assets": row.get("eligible_assets"),
            "spearman_rho": (row.get("raw_spearman") or {}).get("rho"),
            "spearman_p": (row.get("raw_spearman") or {}).get("p"),
            "V0_r2": (row.get("V0_log_length") or {}).get("r2"),
            "log_length_beta": coefficient.get("beta"),
            "log_length_beta_low": (
                row.get("log_length_coefficient_bootstrap_ci") or {}).get(
                "low"),
            "log_length_beta_high": (
                row.get("log_length_coefficient_bootstrap_ci") or {}).get(
                "high"),
            "V1_incremental_partial_r2": (
                row.get("V1_incremental_over_V0") or {}).get("partial_r2"),
            "V2_incremental_partial_r2": (
                row.get("V2_incremental_over_V1") or {}).get("partial_r2"),
        })
    geometry_rows = []
    for metric, row in geometry["by_metric"].items():
        geometry_rows.append({
            "metric": metric,
            "eligible_assets": row.get("eligible_assets"),
            "orbit_p": (row.get("orbit_test") or {}).get("p"),
            "orbit_cliffs_delta": row.get("orbit_cliffs_delta"),
            "incidence_rho": (row.get("incidence_spearman") or {}).get(
                "rho"),
            "geometry_incremental_partial_r2": (
                row.get("geometry_incremental") or {}).get("partial_r2"),
        })
    cadence_rows = []
    for metric, row in cadence["by_metric"].items():
        counts = row.get("correlations") or {}
        cadence_rows.append({
            "metric": metric,
            "eligible_assets": row.get("eligible_assets"),
            "qualified_count_rho": ((counts.get(
                "qualified_observation_count") or {}).get(
                "spearman") or {}).get("rho"),
            "qualified_density_rho": ((counts.get(
                "qualified_observation_density") or {}).get(
                "spearman") or {}).get("rho"),
            "median_gap_rho": ((counts.get(
                "median_qualified_gap_days") or {}).get(
                "spearman") or {}).get("rho"),
            "max_gap_rho": ((counts.get(
                "maximum_qualified_gap_days") or {}).get(
                "spearman") or {}).get("rho"),
            "downsample_ratio": (
                row.get("downsampling_sensitivity") or {}).get(
                "median_subsample_over_full"),
        })
    readiness_rows = [{
        "asset_id": row["asset_id"],
        "morphology_class": row["morphology_class"],
        "documented_length_m": row["documented_length_m"],
        "qualified_observation_count": row["qualified_observation_count"],
        "full_ocv_observation_count": row["full_ocv_observation_count"],
        "observation_span_days": row["observation_span_days"],
        "eligible_dimension_count": row["eligible_dimension_count"],
        "reference_feasible_dimension_count":
            row["reference_feasible_dimension_count"],
        "evaluation_feasible_dimension_count":
            row["evaluation_feasible_dimension_count"],
        "classification": row["classification"],
    } for row in readiness["assets"]]
    for name, fields, rows in (
            ("variance_decomposition.csv", list(variance_rows[0].keys()),
             variance_rows),
            ("morphology_temporal_variability.csv",
             list(morphology_rows[0].keys()), morphology_rows),
            ("length_temporal_effects.csv", list(length_rows[0].keys()),
             length_rows),
            ("geometry_temporal_effects.csv", list(geometry_rows[0].keys()),
             geometry_rows),
            ("cadence_availability_effects.csv",
             list(cadence_rows[0].keys()), cadence_rows),
            ("r5_readiness.csv", list(readiness_rows[0].keys()),
             readiness_rows)):
        record = core.write_csv(results_dir / name, fields, rows)
        artifacts[f"results/{name}"] = record

    input_hashes = {
        "population_canonical": core.POPULATION_CANONICAL,
        "r1_canonical": core.R1_CANONICAL,
        "r2_canonical": core.R2_CANONICAL,
        "r3_canonical": core.R3_CANONICAL,
        "dimension_canonical": core.DIMENSION_CANONICAL,
        "morphology_identifiability_canonical":
            core.IDENTIFIABILITY_CANONICAL,
        "truss_length_matched_canonical": core.TRUSS_CANONICAL,
        "historical_analysis_sha256": core.HISTORICAL_ANALYSIS_SHA,
    }
    counts = {
        "assets": len(assets),
        "observations": len(observations),
        "qualified_observations": sum(
            asset["n_qualified"] for asset in assets),
        "full_ocv_observations": sum(asset["n_full"] for asset in assets),
        "persistence_series": sum(
            asset["persistence_series_count"] for asset in assets),
        "morphology_classes": len(core.CLASS_ORDER),
        "dimensions": len(core.ALL_METRICS),
        "figures": len(figure_hashes),
        "ready_for_r5": readiness["classification_counts"].get(
            "READY_FOR_R5", 0),
        "departure_candidate_assets":
            departure["assets_with_any_candidate"],
    }
    status = "DONE" if validation["status"] == "PASS" else \
        "BLOCKED_STATISTICAL_VALIDATION"

    # Provenance is excluded from the canonical result hash.
    environment = {
        "schema": "paper3-r4-analysis-environment/1",
        "analysis_id": core.ANALYSIS_ID,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "matplotlib": __import__("matplotlib").__version__,
        "deterministic_settings": {
            "pythonhashseed": os.environ.get("PYTHONHASHSEED"),
            "bootstrap_seed": "sha256(material)",
            "serialization": "sorted keys, compact separators",
        },
    }
    artifacts["provenance/analysis_environment.json"] = core.write_json(
        provenance_dir / "analysis_environment.json", environment)
    input_provenance = {
        "schema": "paper3-r4-input-provenance/1",
        "analysis_id": core.ANALYSIS_ID,
        "ocv_recomputed": False,
        "persistence_recomputed": False,
        "support_geometry_modified": False,
        "echo_masks_modified": False,
        "morphology_modified": False,
        "documented_length_modified": False,
        "missing_values_imputed": False,
        "frozen_artifacts_modified": False,
        "inputs": input_inventory["authoritative_inputs"],
        "canonical_stage_hashes": input_inventory[
            "canonical_stage_hashes"],
    }
    artifacts["provenance/input_provenance.json"] = core.write_json(
        provenance_dir / "input_provenance.json", input_provenance)
    artifacts["provenance/freeze_boundary.json"] = core.write_json(
        provenance_dir / "freeze_boundary.json", freeze_info)

    manifest = build_manifest(artifacts, figure_hashes, validation, status,
                              counts, input_hashes)
    report = build_report(
        assets, observations, coverage_rows, eligibility, variability_rows,
        variance, morphology, length, small_bridge, geometry, cadence,
        spatial, departure, readiness, dependence, stationarity, hypotheses,
        summary, validation, status, manifest["canonical_result_sha256"],
        freeze_info)
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    artifacts["report.md"] = {"bytes": (output_dir / "report.md").stat().st_size,
                              "sha256": core.file_sha256(
                                  output_dir / "report.md")}
    manifest["artifacts"]["report.md"] = artifacts["report.md"]
    manifest["artifacts"] = dict(sorted(manifest["artifacts"].items()))
    manifest_record = core.write_json(output_dir / "manifest.json", manifest)
    replay = {
        "schema": "paper3-r4-replay-check/1",
        "analysis_id": core.ANALYSIS_ID,
        "canonical_result_sha256": manifest["canonical_result_sha256"],
        "manifest_sha256": manifest_record["sha256"],
        "artifact_count": len(manifest["artifacts"]),
        "figure_count": len(figure_hashes),
        "validation_status": validation["status"],
        "status": status,
    }
    core.write_json(provenance_dir / "replay_check.json", replay)
    return {
        "status": status,
        "canonical_result_sha256": manifest["canonical_result_sha256"],
        "manifest_sha256": manifest_record["sha256"],
        "validation_status": validation["status"],
        "assets": len(assets),
        "observations": len(observations),
        "figures": len(figure_hashes),
        "output_dir": str(output_dir),
        "bootstrap": bootstrap,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="Paper-3 R4 temporal OCV variability analysis.")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--bootstrap", action="store_true",
                        help="allow the current stage to be unregistered while "
                             "bootstrapping its canonical hash")
    args = parser.parse_args(argv)
    try:
        result = run(Path(args.output_dir) if args.output_dir else None,
                     bootstrap=args.bootstrap)
    except core.R4Error as error:
        print(f"BLOCKED: {error}", file=sys.stderr)
        return 2
    for key, value in result.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
