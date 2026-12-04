#!/usr/bin/env python3
"""Deterministic SVG figures for the TRUSS length-matched comparison."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from core import (ANALYSIS_ID, CLASS_ORDER, COMPARISON_CLASSES, METRICS,
                  file_sha256)

CLASS_COLORS = {
    "ARCH": "#4e79a7",
    "BEAM": "#f28e2b",
    "BOX_GIRDER": "#59a14f",
    "FRAME": "#e15759",
    "PLATE_GIRDER": "#76b7b2",
    "TRUSS": "#b07aa1",
}
ORBIT_COLORS = {"ASCENDING": "#1f77b4", "DESCENDING": "#d62728"}


def figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "truss-length-matched-v1",
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 110,
    })
    return plt


def save_figure(plt, fig, figures_dir: Path, name: str) -> dict:
    path = figures_dir / name
    fig.savefig(path, format="svg", bbox_inches="tight",
                metadata={"Date": None})
    plt.close(fig)
    return {"name": name, "bytes": path.stat().st_size,
            "sha256": file_sha256(path)}


def _log10(values):
    return np.log10(np.asarray(values, dtype=float))


def _ticks(ax, low=0, high=3):
    ticks = list(range(low, high + 1))
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"$10^{{{tick}}}$" for tick in ticks])


def _rug(ax, values, y, color, alpha=0.6):
    if len(values) == 0:
        return
    ax.plot(np.asarray(values), np.full(len(values), y), marker="|",
            linestyle="none", color=color, alpha=alpha, markersize=7)


def generate_figures(assets, model_assets, length_distribution,
                     pair_analyses, length_adjusted, hypotheses,
                     figures_dir: Path, log_caliper, incidence_caliper):
    plt = figure_environment()
    results = {}

    def class_lengths(class_name, rows=None):
        source = rows if rows is not None else assets
        return [asset["documented_length_m"] for asset in source
                if asset["morphology_class"] == class_name]

    fig, ax = plt.subplots(figsize=(9.0, 4.6))
    data = [class_lengths(class_name) for class_name in CLASS_ORDER]
    positions = list(range(1, len(CLASS_ORDER) + 1))
    box = ax.boxplot(data, positions=positions, widths=0.52,
                     patch_artist=True, showfliers=False,
                     medianprops={"color": "#111111", "linewidth": 1.6},
                     whiskerprops={"color": "#555555"},
                     capprops={"color": "#555555"})
    for index, patch in enumerate(box["boxes"]):
        patch.set_facecolor(CLASS_COLORS[CLASS_ORDER[index]])
        patch.set_alpha(0.45)
        patch.set_edgecolor(CLASS_COLORS[CLASS_ORDER[index]])
    rng = np.random.default_rng(20261204)
    for index, class_name in enumerate(CLASS_ORDER):
        values = class_lengths(class_name)
        x = positions[index] + rng.uniform(-0.16, 0.16, size=len(values))
        ax.scatter(x, values, s=11, color=CLASS_COLORS[class_name],
                   edgecolor="none", alpha=0.8)
        ax.text(positions[index], max(values) * 1.25,
                f"n={len(values)}\nmed={np.median(values):.1f}",
                ha="center", va="bottom", fontsize=7)
    ax.set_yscale("log")
    ax.set_xticks(positions)
    ax.set_xticklabels(CLASS_ORDER, rotation=15)
    ax.set_ylabel("Documented length (m, log scale)")
    ax.set_title("FIG1  Bridge length by morphology (actual observations)")
    results["fig01_length_by_morphology.svg"] = save_figure(
        plt, fig, figures_dir, "fig01_length_by_morphology.svg")

    truss = np.asarray(class_lengths("TRUSS"))
    fig, ax = plt.subplots(figsize=(8.4, 4.4))
    bins = np.linspace(math.floor(np.log10(truss.min()) * 10) / 10,
                       math.ceil(np.log10(truss.max()) * 10) / 10, 15)
    ax.hist(_log10(truss), bins=bins, color=CLASS_COLORS["TRUSS"],
            alpha=0.55, edgecolor="white")
    _rug(ax, truss, -0.35, CLASS_COLORS["TRUSS"])
    median = length_distribution["truss"]["median"]
    q1 = length_distribution["truss"]["q1"]
    q3 = length_distribution["truss"]["q3"]
    for value, label, style in ((q1, "Q1", ":"), (median, "median", "-"),
                                (q3, "Q3", ":")):
        ax.axvline(math.log10(value), color="#111111", linestyle=style,
                   linewidth=1.3, label=f"{label} = {value:.1f} m")
    ax.set_xlabel("Documented length (m, log scale)")
    ax.set_ylabel("Number of TRUSS assets")
    ax.set_title(
        "FIG2  TRUSS documented-length distribution "
        f"(n={len(truss)}, mean={length_distribution['truss']['mean']:.1f} m, "
        f"SD={length_distribution['truss']['sd']:.1f} m)")
    _ticks(ax, 1, 3)
    ax.legend(frameon=False, fontsize=8)
    results["fig02_truss_length_distribution.svg"] = save_figure(
        plt, fig, figures_dir, "fig02_truss_length_distribution.svg")

    def overlap_figure(other, filename, title_prefix):
        pair = pair_analyses[f"TRUSS|{other}"]
        left = np.asarray(class_lengths("TRUSS"))
        right = np.asarray(class_lengths(other))
        fig, ax = plt.subplots(figsize=(8.8, 4.4))
        bins = np.linspace(0, math.log10(max(left.max(), right.max())) + 0.1,
                           22)
        ax.hist(_log10(left), bins=bins, density=True, histtype="stepfilled",
                alpha=0.35, color=CLASS_COLORS["TRUSS"], label="TRUSS")
        ax.hist(_log10(right), bins=bins, density=True,
                histtype="stepfilled", alpha=0.35,
                color=CLASS_COLORS[other], label=other)
        _rug(ax, left, -0.10, CLASS_COLORS["TRUSS"])
        _rug(ax, right, -0.16, CLASS_COLORS[other])
        support = pair["support"]
        if support["central_80_interval"] is not None:
            low, high = support["central_80_interval"]
            ax.axvspan(math.log10(low), math.log10(high), color="#999999",
                       alpha=0.18, label="central 80% support")
        for value, color in ((support["left_stats"]["p10"],
                              CLASS_COLORS["TRUSS"]),
                             (support["left_stats"]["p90"],
                              CLASS_COLORS["TRUSS"]),
                             (support["right_stats"]["p10"],
                              CLASS_COLORS[other]),
                             (support["right_stats"]["p90"],
                              CLASS_COLORS[other])):
            ax.axvline(math.log10(value), color=color, linestyle=":",
                       linewidth=1.0)
        annotation = (
            f"OVL={support['overlap_coefficient']:.2f}; "
            f"KS={support['ks']['statistic']:.2f}; "
            f"status={pair['status']}")
        if pair["status"] != "IDENTIFIABLE":
            annotation += f"\n{pair['reason']}"
        else:
            annotation += f"; primary matched pairs={len(pair['primary_pairs'])}"
        ax.text(0.02, 0.98, annotation, transform=ax.transAxes,
                ha="left", va="top", fontsize=8,
                bbox={"facecolor": "white", "alpha": 0.85,
                      "edgecolor": "#cccccc"})
        ax.set_xlabel("Documented length (m, log scale)")
        ax.set_ylabel("Density")
        ax.set_title(f"{title_prefix}: TRUSS vs {other} (actual observations)")
        _ticks(ax, 0, 3)
        ax.legend(frameon=False, fontsize=8, loc="upper right")
        results[filename] = save_figure(plt, fig, figures_dir, filename)

    overlap_figure("FRAME", "fig03_truss_frame_length_overlap.svg",
                   "FIG3  Length overlap")
    overlap_figure("BOX_GIRDER",
                   "fig04_truss_box_girder_length_overlap.svg",
                   "FIG4  Length overlap")

    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    labels = [f"TRUSS|{other}" for other in COMPARISON_CLASSES]
    truss_counts = [pair_analyses[label]["support"]["left_inside_model_n"]
                    for label in labels]
    other_counts = [pair_analyses[label]["support"]["right_inside_model_n"]
                    for label in labels]
    pair_counts = [len(pair_analyses[label]["primary_pairs"])
                   for label in labels]
    x = np.arange(len(labels))
    width = 0.26
    ax.bar(x - width, truss_counts, width, label="TRUSS in support",
           color=CLASS_COLORS["TRUSS"], alpha=0.8)
    ax.bar(x, other_counts, width, label="Comparison in support",
           color="#8c8c8c", alpha=0.8)
    ax.bar(x + width, pair_counts, width, label="Primary matched pairs",
           color="#2ca02c", alpha=0.8)
    ax.axhline(5, color="#d62728", linestyle="--", linewidth=1.1,
               label="minimum 5 pairs")
    for index, label in enumerate(labels):
        status = pair_analyses[label]["status"]
        ax.text(index, max(truss_counts[index], other_counts[index],
                           pair_counts[index]) + 1.2,
                "IDENT." if status == "IDENTIFIABLE" else "NOT IDENT.",
                ha="center", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels([label.replace("|", "\nvs ") for label in labels])
    ax.set_ylabel("Assets / matched pairs")
    ax.set_title("FIG5  Common-support asset counts and primary matched pairs")
    ax.legend(frameon=False, fontsize=8)
    results["fig05_common_support_counts.svg"] = save_figure(
        plt, fig, figures_dir, "fig05_common_support_counts.svg")

    identifiable = [other for other in COMPARISON_CLASSES
                    if pair_analyses[f"TRUSS|{other}"]["status"] ==
                    "IDENTIFIABLE"]
    fig, axes = plt.subplots(len(identifiable), 1,
                             figsize=(9.4, 2.8 * len(identifiable)),
                             squeeze=False)
    for axis, other in zip(axes[:, 0], identifiable):
        pair = pair_analyses[f"TRUSS|{other}"]
        pairs = pair["primary_pairs"]
        for index, item in enumerate(pairs):
            left_length = item["left"]["documented_length_m"]
            right_length = item["right"]["documented_length_m"]
            color = ORBIT_COLORS[item["left"]["orbit_direction"]]
            axis.plot([math.log10(right_length), math.log10(left_length)],
                      [index, index], color=color, linewidth=1.4, alpha=0.9)
            axis.scatter([math.log10(right_length)], [index], s=28,
                         color="white", edgecolor=color, zorder=3)
            axis.scatter([math.log10(left_length)], [index], s=28,
                         color=color, zorder=3)
        balance = pair["primary_balance"]
        axis.set_yticks(range(len(pairs)))
        axis.set_yticklabels([f"pair {i + 1}" for i in range(len(pairs))],
                             fontsize=7)
        axis.set_xlabel("Documented length (m, log scale)")
        axis.set_title(
            f"TRUSS vs {other}: n={len(pairs)}; "
            f"length SMD={balance['length_standardized_mean_difference']:.2f}; "
            f"incidence SMD={balance['incidence_standardized_mean_difference']:.2f}; "
            f"orbit={balance['orbit_composition']}; "
            f"unmatched TRUSS={len(pair['unmatched']['truss_ids'])}",
            fontsize=8)
        _ticks(axis, 1, 3)
    handles = [
        plt.Line2D([], [], color=ORBIT_COLORS["ASCENDING"], marker="o",
                   linestyle="-", label="ASCENDING pair"),
        plt.Line2D([], [], color=ORBIT_COLORS["DESCENDING"], marker="o",
                   linestyle="-", label="DESCENDING pair"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=2,
               frameon=False, fontsize=8)
    fig.suptitle("FIG6  Length-matching balance (open=comparison, filled=TRUSS)",
                 fontsize=10)
    fig.tight_layout(rect=(0, 0.04, 1, 0.96))
    results["fig06_length_matching_balance.svg"] = save_figure(
        plt, fig, figures_dir, "fig06_length_matching_balance.svg")

    metric_titles = {
        "A": "FIG7  Matched A comparison",
        "D": "FIG8  Matched D comparison",
        "F": "FIG9  Matched F comparison",
        "S": "FIG10  Matched S comparison",
    }
    metric_files = {
        "A": "fig07_matched_A.svg",
        "D": "fig08_matched_D.svg",
        "F": "fig09_matched_F.svg",
        "S": "fig10_matched_S.svg",
    }
    for metric in METRICS:
        fig, axes = plt.subplots(1, max(1, len(identifiable)),
                                 figsize=(3.5 * max(1, len(identifiable)),
                                          4.2), squeeze=False)
        for axis, other in zip(axes[0], identifiable):
            pair = pair_analyses[f"TRUSS|{other}"]
            pairs = pair["primary_pairs"]
            record = pair["matched_ocv"][metric]
            for index, item in enumerate(pairs):
                left_value = item["left"][f"{metric}_median_raw"]
                right_value = item["right"][f"{metric}_median_raw"]
                color = ORBIT_COLORS[item["left"]["orbit_direction"]]
                axis.plot([right_value, left_value], [index, index],
                          color=color, linewidth=1.4)
                axis.scatter([right_value], [index], s=28, color="white",
                             edgecolor=color, zorder=3)
                axis.scatter([left_value], [index], s=28, color=color,
                             zorder=3)
            axis.set_yticks(range(len(pairs)))
            axis.set_yticklabels([f"{i + 1}" for i in range(len(pairs))],
                                 fontsize=7)
            axis.set_xlabel(f"{metric} (canonical raw units)")
            interval = record.get("median_difference_bootstrap_ci", {})
            axis.set_title(
                f"TRUSS vs {other}\nn={len(pairs)}; "
                f"median diff={record.get('median_difference_left_minus_right'):.3f}; "
                f"95% CI [{interval.get('low'):.3f}, {interval.get('high'):.3f}]"
                if record.get("estimable") else
                f"TRUSS vs {other}\n{record.get('reason', 'NOT ESTIMABLE')}",
                fontsize=8)
            axis.axvline(np.median([item["left"][f"{metric}_median_raw"]
                                    for item in pairs]), color=CLASS_COLORS[
                                        "TRUSS"], linestyle=":", linewidth=1)
            axis.axvline(np.median([item["right"][f"{metric}_median_raw"]
                                    for item in pairs]), color=CLASS_COLORS[
                                        other], linestyle=":", linewidth=1)
        fig.suptitle(
            f"{metric_titles[metric]}  (raw canonical units; "
            "open=comparison, filled=TRUSS; FRAME and PLATE_GIRDER "
            "NOT_IDENTIFIABLE)", fontsize=9)
        fig.tight_layout(rect=(0, 0, 1, 0.93))
        results[metric_files[metric]] = save_figure(
            plt, fig, figures_dir, metric_files[metric])

    fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.2))
    axis = axes[0]
    y = np.arange(len(METRICS))
    estimates = []
    lows = []
    highs = []
    labels = []
    for metric in METRICS:
        coefficient = length_adjusted["metrics"][metric]["model_LM"][
            "truss_coefficient"]
        estimates.append(coefficient["estimate"])
        lows.append(coefficient["ci_low"])
        highs.append(coefficient["ci_high"])
        labels.append(
            f"{metric}  p={coefficient['p_hc3']:.3f}")
    for index, (estimate, low, high) in enumerate(zip(estimates, lows,
                                                       highs)):
        axis.plot([low, high], [index, index], color="#333333",
                  linewidth=1.5)
        axis.scatter([estimate], [index], color="#b07aa1", s=45, zorder=3)
    axis.axvline(0, color="#d62728", linestyle="--", linewidth=1)
    axis.set_yticks(y)
    axis.set_yticklabels(labels)
    axis.set_xlabel("TRUSS minus ARCH coefficient (model scale, 95% CI)")
    axis.set_title("MODEL LM: morphology coefficient\n"
                   "(length, incidence and orbit adjusted)")
    axis = axes[1]
    partial_r2 = []
    partial_low = []
    partial_high = []
    for metric in METRICS:
        comparison = length_adjusted["metrics"][metric]["incremental"][
            "G1_to_MODEL_LM"]
        bootstrap = comparison.get("bootstrap_partial_r2_ci") or {}
        partial_r2.append(comparison.get("partial_r2"))
        partial_low.append(bootstrap.get("low"))
        partial_high.append(bootstrap.get("high"))
    x = np.arange(len(METRICS))
    bars = axis.bar(x, partial_r2, color="#7f9fbf", alpha=0.85)
    for index, bar in enumerate(bars):
        low = partial_low[index]
        high = partial_high[index]
        if low is not None and high is not None:
            axis.plot([index, index], [low, high], color="#222222",
                      linewidth=1.4)
    axis.axhline(0, color="#555555", linewidth=0.8)
    axis.set_xticks(x)
    axis.set_xticklabels(METRICS)
    axis.set_ylabel("Partial R² (morphology block)")
    axis.set_title("Incremental morphology beyond length and geometry\n"
                   "bars = point estimate; lines = bootstrap 95% CI")
    fig.suptitle("FIG11  Length-adjusted morphology associations "
                 "(observational, not causal)", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    results["fig11_adjusted_morphology_effects.svg"] = save_figure(
        plt, fig, figures_dir, "fig11_adjusted_morphology_effects.svg")

    fig, axes = plt.subplots(1, 2, figsize=(12.0, 4.8),
                             gridspec_kw={"width_ratios": [2.3, 1.0]})
    axis = axes[0]
    axis.axis("off")
    columns = ["comparison", "median L\nratio", "OVL", "matched\npairs",
               "status", "ΔA", "ΔD", "ΔF", "ΔS", "geometry\nconfounder"]
    rows = []
    for other in COMPARISON_CLASSES:
        pair = pair_analyses[f"TRUSS|{other}"]
        comparison = pair["comparison_lengths"]
        differences = []
        for metric in METRICS:
            record = pair["matched_ocv"][metric]
            differences.append(
                f"{record['median_difference_left_minus_right']:.2f}"
                if record.get("estimable") else "NA")
        rows.append([
            f"TRUSS vs {other}",
            f"{comparison['median_ratio_left_over_right']:.2f}",
            f"{pair['support']['overlap_coefficient']:.2f}",
            str(len(pair["primary_pairs"])),
            pair["status"],
            *differences,
            ("yes" if pair["primary_balance"]["geometry_remains_confounder"]
             else "no") if pair["primary_balance"]["n_pairs"] else "NA",
        ])
    table = axis.table(cellText=rows, colLabels=columns, loc="center",
                       cellLoc="center")
    table.auto_set_font_size(False)
    table.set_fontsize(7)
    table.scale(1.0, 1.6)
    for (row, column), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor("#d9e2f3")
            cell.set_text_props(weight="bold")
        elif column == 4:
            cell.set_facecolor("#d9ead3" if rows[row - 1][4] ==
                               "IDENTIFIABLE" else "#f4cccc")
    axis.set_title("Matched evidence summary (raw canonical units)",
                   fontsize=9)
    axis2 = axes[1]
    axis2.axis("off")
    lines = ["Hypothesis assessment", ""]
    for key in ("H0", "H1", "H2", "H3"):
        item = hypotheses["hypotheses"][key]
        lines.append(f"{key}: {item['status']}")
    lines += ["", "FRAME / PLATE_GIRDER:", "NOT_IDENTIFIABLE",
              "ARCH / BEAM / BOX_GIRDER:", "IDENTIFIABLE (small n)",
              "", "No causality.", "No structural condition inference.",
              "Non-significance ≠ equivalence."]
    axis2.text(0.02, 0.98, "\n".join(lines), transform=axis2.transAxes,
               va="top", ha="left", fontsize=8.5,
               bbox={"facecolor": "#f7f7f7", "edgecolor": "#cccccc"})
    fig.suptitle("FIG12  Scientific evidence summary", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    results["fig12_evidence_summary.svg"] = save_figure(
        plt, fig, figures_dir, "fig12_evidence_summary.svg")

    return results
