#!/usr/bin/env python3
"""Deterministic SVG figures for R4."""
from __future__ import annotations

from collections import Counter

import numpy as np

import r4_core as core


def figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "r4-temporal-ocv-variability-v1",
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 110,
    })
    return plt


def save_figure(plt, fig, figures_dir, name):
    path = figures_dir / name
    fig.savefig(path, format="svg", bbox_inches="tight",
                metadata={"Date": None})
    plt.close(fig)
    return {"name": name, "bytes": path.stat().st_size,
            "sha256": core.file_sha256(path)}


def _metric_values(variability_rows, metric, field="relative_dispersion"):
    return [row[field] for row in variability_rows
            if row["metric"] == metric and row.get(field) is not None]


def _boxplot(ax, values_by_group, labels, ylabel, title):
    data = [values for values in values_by_group if values]
    positions = [index + 1 for index, values in enumerate(values_by_group)
                 if values]
    if not data:
        ax.text(0.5, 0.5, "no eligible observations", ha="center",
                va="center", transform=ax.transAxes)
        ax.set_title(title)
        return
    ax.boxplot(data, positions=positions, widths=0.6, showfliers=False)
    ax.set_xticks(positions)
    ax.set_xticklabels([labels[index] for index in range(len(labels))
                        if values_by_group[index]], rotation=25, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)


def generate_figures(coverage_rows, eligibility, variability_rows, variance,
                     morphology, length, geometry, cadence, spatial,
                     dependence, stationarity, readiness, departure,
                     figures_dir):
    plt = figure_environment()
    result = {}
    metrics = core.ALL_METRICS

    # FIG1 temporal coverage
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
    qualified = [row["qualified_observation_count"]
                 for row in coverage_rows]
    axes[0].hist(qualified, bins=24, color="#4C78A8", edgecolor="white")
    axes[0].set_xlabel("qualified spatial OCV observations per asset")
    axes[0].set_ylabel("assets")
    axes[0].set_title(f"Temporal coverage (n={len(coverage_rows)} assets)")
    spans = [row["observation_span_days"] for row in coverage_rows]
    axes[1].hist(spans, bins=20, color="#72B7B2", edgecolor="white")
    axes[1].set_xlabel("observation span (days)")
    axes[1].set_ylabel("assets")
    axes[1].set_title("Observation spans")
    result["fig01"] = save_figure(
        plt, fig, figures_dir, "fig01_temporal_observation_coverage.svg")

    # FIG2 eligible observations by OCV dimension
    fig, ax = plt.subplots(figsize=(8.4, 3.6))
    x = np.arange(len(metrics))
    eligible = [eligibility["metric_eligibility"][metric]["eligible"]
                for metric in metrics]
    limited = [eligibility["metric_eligibility"][metric]["limited_evidence"]
               for metric in metrics]
    insufficient = [
        eligibility["metric_eligibility"][metric][
            "insufficient_observations"] for metric in metrics]
    ax.bar(x, eligible, label="ELIGIBLE", color="#4C78A8")
    ax.bar(x, limited, bottom=eligible, label="LIMITED_EVIDENCE",
           color="#F2CF5B")
    ax.bar(x, insufficient,
           bottom=np.asarray(eligible) + np.asarray(limited),
           label="INSUFFICIENT", color="#B8B8B8")
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel("assets")
    ax.set_title("Study-design eligibility by OCV dimension")
    ax.legend(frameon=False, fontsize=8)
    result["fig02"] = save_figure(
        plt, fig, figures_dir, "fig02_eligible_observations_by_dimension.svg")

    # FIG3 within-asset variability distributions
    fig, ax = plt.subplots(figsize=(8.4, 3.6))
    _boxplot(ax, [_metric_values(variability_rows, metric)
                  for metric in metrics], metrics,
             "within-asset robust dispersion (relative)",
             "Within-asset temporal variability")
    result["fig03"] = save_figure(
        plt, fig, figures_dir, "fig03_within_asset_variability.svg")

    # FIG4-FIG9 per dimension
    for index, metric in enumerate(metrics, start=4):
        rows = [row for row in variability_rows
                if row["metric"] == metric and
                row.get("relative_dispersion") is not None]
        fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
        by_class = [
            [row["relative_dispersion"] for row in rows
             if row["morphology_class"] == name]
            for name in core.CLASS_ORDER]
        _boxplot(axes[0], by_class, core.CLASS_ORDER,
                 "relative dispersion", f"{metric}: by morphology")
        if rows:
            axes[1].scatter(
                [row["documented_length_m"] for row in rows],
                [row["relative_dispersion"] for row in rows],
                s=12, alpha=0.65, color="#4C78A8")
        axes[1].set_xscale("log")
        axes[1].set_xlabel("documented length (m, log scale)")
        axes[1].set_ylabel("relative dispersion")
        axes[1].set_title(
            f"{metric}: variability versus length (n={len(rows)})")
        result[f"fig{index:02d}"] = save_figure(
            plt, fig, figures_dir,
            f"fig{index:02d}_temporal_variability_{metric}.svg")

    # FIG10 within versus between
    fig, ax = plt.subplots(figsize=(8.4, 3.4))
    icc = [variance["by_metric"][metric].get("icc") for metric in metrics]
    positions = [index + 1 for index, value in enumerate(icc)
                 if value is not None]
    values = [value for value in icc if value is not None]
    if values:
        ax.bar(positions, values, color="#4C78A8")
        lows = [variance["by_metric"][metric]["icc_ci"]["low"]
                for metric in metrics
                if variance["by_metric"][metric].get("icc") is not None]
        highs = [variance["by_metric"][metric]["icc_ci"]["high"]
                 for metric in metrics
                 if variance["by_metric"][metric].get("icc") is not None]
        errors = [[value - low if low is not None else 0 for value, low in
                   zip(values, lows)],
                  [high - value if high is not None else 0 for value, high in
                   zip(values, highs)]]
        ax.errorbar(positions, values, yerr=errors, fmt="none",
                    ecolor="#222222", capsize=3)
    ax.set_xticks(range(1, len(metrics) + 1))
    ax.set_xticklabels(metrics)
    ax.set_ylim(0, 1)
    ax.set_ylabel("intraclass correlation")
    ax.set_title("Within- versus between-asset variation")
    result["fig10"] = save_figure(
        plt, fig, figures_dir, "fig10_within_between_variation.svg")

    # FIG11 morphology versus variability
    fig, ax = plt.subplots(figsize=(8.8, 3.6))
    matrix = []
    for metric in metrics:
        row = []
        for name in core.CLASS_ORDER:
            values = [item["relative_dispersion"]
                      for item in variability_rows
                      if item["metric"] == metric and
                      item["morphology_class"] == name and
                      item.get("relative_dispersion") is not None]
            row.append(float(np.median(values)) if values else np.nan)
        matrix.append(row)
    image = ax.imshow(np.asarray(matrix, dtype=float), aspect="auto",
                      cmap="viridis")
    ax.set_xticks(range(len(core.CLASS_ORDER)))
    ax.set_xticklabels(core.CLASS_ORDER, rotation=25, ha="right")
    ax.set_yticks(range(len(metrics)))
    ax.set_yticklabels(metrics)
    fig.colorbar(image, ax=ax, label="median relative dispersion")
    ax.set_title("Morphology and temporal variability")
    result["fig11"] = save_figure(
        plt, fig, figures_dir, "fig11_morphology_variability.svg")

    # FIG12 bridge length versus temporal variability (D focus)
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
    for axis_index, metric in enumerate(("D", "S")):
        rows = [row for row in variability_rows
                if row["metric"] == metric and
                row.get("relative_dispersion") is not None]
        axes[axis_index].scatter(
            [row["documented_length_m"] for row in rows],
            [row["relative_dispersion"] for row in rows],
            s=12, alpha=0.65, color="#4C78A8")
        axes[axis_index].set_xscale("log")
        axes[axis_index].set_xlabel("documented length (m, log scale)")
        axes[axis_index].set_ylabel("relative dispersion")
        rho = (length["by_metric"].get(metric, {}).get("raw_spearman") or
               {}).get("rho")
        axes[axis_index].set_title(
            f"{metric}: length association rho={rho:.3f}"
            if rho is not None else f"{metric}: length association")
    result["fig12"] = save_figure(
        plt, fig, figures_dir, "fig12_length_variability.svg")

    # FIG13 cadence and availability
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
    d_rows = [row for row in variability_rows
              if row["metric"] == "D" and
              row.get("relative_dispersion") is not None]
    axes[0].scatter(
        [row["valid_observation_count"] for row in d_rows],
        [row["relative_dispersion"] for row in d_rows],
        s=12, alpha=0.65, color="#4C78A8")
    axes[0].set_xlabel("qualified observations")
    axes[0].set_ylabel("D relative dispersion")
    axes[0].set_title("Cadence versus measured variability")
    ratio = (cadence["by_metric"].get("D", {}).get(
        "downsampling_sensitivity") or {}).get("median_subsample_over_full")
    axes[1].bar([0], [ratio if ratio is not None else 0.0],
                color="#F58518")
    axes[1].axhline(1.0, color="#222222", linewidth=1)
    axes[1].set_xticks([0])
    axes[1].set_xticklabels(["D"])
    axes[1].set_ylabel("subsample / full variability")
    axes[1].set_title("Downsampling sensitivity")
    result["fig13"] = save_figure(
        plt, fig, figures_dir, "fig13_cadence_availability.svg")

    # FIG14 spatial versus behavioural
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
    differences = [row["spatial_median_relative_dispersion"] -
                   row["behavioural_median_relative_dispersion"]
                   for row in spatial.get("paired_rows", [])]
    axes[0].hist(differences, bins=20, color="#72B7B2", edgecolor="white")
    axes[0].axvline(0.0, color="#222222", linewidth=1)
    axes[0].set_xlabel("spatial minus behavioural dispersion")
    axes[0].set_ylabel("complete-case assets")
    axes[0].set_title("Paired spatial versus behavioural")
    counts = [
        spatial["complete_case_selection"].get(
            "morphology_counts_complete", {}).get(name, 0)
        for name in core.CLASS_ORDER]
    axes[1].bar(range(len(core.CLASS_ORDER)), counts, color="#4C78A8")
    axes[1].set_xticks(range(len(core.CLASS_ORDER)))
    axes[1].set_xticklabels(core.CLASS_ORDER, rotation=25, ha="right")
    axes[1].set_ylabel("assets")
    axes[1].set_title("Complete-case morphology composition")
    result["fig14"] = save_figure(
        plt, fig, figures_dir, "fig14_spatial_behavioural.svg")

    # FIG15 dependence and stationarity
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 3.4))
    dependence_counts = [1 if dependence["by_metric"][metric][
        "temporal_dependence"] == "ESTABLISHED" else 0 for metric in metrics]
    axes[0].bar(range(len(metrics)), dependence_counts, color="#4C78A8")
    axes[0].set_xticks(range(len(metrics)))
    axes[0].set_xticklabels(metrics)
    axes[0].set_ylabel("established (0/1)")
    axes[0].set_title("Temporal dependence")
    possible = [stationarity["by_metric"][metric][
        "classification_counts"].get("POSSIBLE_NONSTATIONARITY", 0)
        for metric in metrics]
    axes[1].bar(range(len(metrics)), possible, color="#F58518")
    axes[1].set_xticks(range(len(metrics)))
    axes[1].set_xticklabels(metrics)
    axes[1].set_ylabel("assets")
    axes[1].set_title("Possible nonstationarity")
    result["fig15"] = save_figure(
        plt, fig, figures_dir, "fig15_dependence_stationarity.svg")

    # FIG16 R5 readiness
    fig, ax = plt.subplots(figsize=(7.2, 3.4))
    labels = ["READY_FOR_R5", "LIMITED_TEMPORAL_EVIDENCE",
              "INSUFFICIENT_TEMPORAL_EVIDENCE"]
    values = [readiness["classification_counts"].get(label, 0)
              for label in labels]
    ax.bar(range(len(labels)), values, color=["#54A24B", "#F2CF5B",
                                              "#B8B8B8"])
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_ylabel("assets")
    ax.set_title("R5 temporal-readiness assessment")
    result["fig16"] = save_figure(
        plt, fig, figures_dir, "fig16_r5_readiness.svg")
    return result
