"""Deterministic figures for the morphology identifiability experiment."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from core import CLASS_INDEX, CLASS_ORDER, PRIMARY_FEATURES, file_sha256


def figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none", "svg.hashsalt": "identifiability-v1",
        "font.family": "DejaVu Sans", "font.size": 9,
        "axes.grid": True, "grid.alpha": 0.25,
        "axes.spines.top": False, "axes.spines.right": False,
        "figure.dpi": 110})
    return plt


def save_figure(plt, fig, figures: Path, name: str) -> dict:
    path = figures / name
    fig.savefig(path, format="svg", bbox_inches="tight",
                metadata={"Date": None})
    plt.close(fig)
    return {"name": name, "bytes": path.stat().st_size,
            "sha256": file_sha256(path)}


def plot_confusion(plt, matrix, title, filename, figures, labels=CLASS_ORDER):
    fig, ax = plt.subplots(figsize=(6.0, 5.2))
    image = ax.imshow(matrix, cmap="Blues", aspect="auto")
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=7)
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=7)
    ax.set_xlabel("Predicted class")
    ax.set_ylabel("True class")
    for i in range(len(labels)):
        for j in range(len(labels)):
            ax.text(j, i, str(int(matrix[i][j])), ha="center", va="center",
                    fontsize=7, color="black")
    ax.set_title(title, fontsize=10)
    fig.colorbar(image, ax=ax, label="Assets")
    fig.tight_layout()
    return save_figure(plt, fig, figures, filename)


def generate_figures(rows, models, permutation, incremental, ablations,
                     geometry, figures: Path, calibration) -> dict:
    plt = figure_environment()
    results = {}
    labels = CLASS_ORDER
    x = np.arange(len(labels))

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    all_counts = [sum(1 for row in rows if row["morphology_class"] == c)
                  for c in labels]
    complete_counts = [
        sum(1 for row in rows if row["morphology_class"] == c
            and row["feature_available"]) for c in labels]
    width = 0.36
    ax.bar(x - width / 2, all_counts, width, label="All assets",
           color="#9dc3e6")
    ax.bar(x + width / 2, complete_counts, width,
           label="Complete A/F/S/D", color="#2e75b6")
    for xi, values in zip(x, zip(all_counts, complete_counts)):
        ax.text(xi - width / 2, values[0] + 0.4, str(values[0]),
                ha="center", fontsize=7)
        ax.text(xi + width / 2, values[1] + 0.4, str(values[1]),
                ha="center", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylabel("Assets")
    ax.set_title("FIG1  Class distribution and A/F/S/D feature eligibility",
                 fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig01"] = save_figure(
        plt, fig, figures, "fig01_class_and_feature_eligibility.svg")

    fig, axes = plt.subplots(2, 2, figsize=(9.6, 6.6))
    for ax, feature in zip(axes.ravel(), PRIMARY_FEATURES):
        data = [[row[feature] for row in rows
                 if row["morphology_class"] == c and row[feature] is not None]
                for c in labels]
        ax.boxplot(data, tick_labels=[
            f"{c}\n(n={len(d)})" for c, d in zip(labels, data)],
            patch_artist=True,
            boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
            medianprops={"color": "#c00000", "linewidth": 1.3})
        ax.set_title(feature.replace("_median", ""), fontsize=9)
        ax.tick_params(axis="x", labelrotation=30, labelsize=6)
    fig.suptitle("FIG2  A/F/S/D medians by morphology (complete cohort)",
                 fontsize=10)
    fig.tight_layout()
    results["fig02"] = save_figure(
        plt, fig, figures, "fig02_feature_distributions.svg")

    results["fig03"] = plot_confusion(
        plt, models["M2"]["metrics"]["confusion_matrix"],
        "FIG3  OCV-only confusion matrix (M2)",
        "fig03_ocv_only_confusion.svg", figures)
    results["fig04"] = plot_confusion(
        plt, models["M1"]["metrics"]["confusion_matrix"],
        "FIG4  Geometry-only confusion matrix (M1)",
        "fig04_geometry_only_confusion.svg", figures)
    results["fig05"] = plot_confusion(
        plt, models["M3"]["metrics"]["confusion_matrix"],
        "FIG5  Combined-model confusion matrix (M3)",
        "fig05_combined_confusion.svg", figures)

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    names = ["M0", "M1", "M2", "M3", "M4", "M5"]
    values = [models[name]["metrics"]["balanced_accuracy"] for name in names]
    lows = [models[name]["bootstrap"]["balanced_accuracy"]["low"]
            for name in names]
    highs = [models[name]["bootstrap"]["balanced_accuracy"]["high"]
             for name in names]
    ax.bar(names, values, color="#4f81bd",
           yerr=[np.asarray(values) - np.asarray(lows),
                 np.asarray(highs) - np.asarray(values)], capsize=3)
    ax.axhline(1 / 6, color="#c00000", linestyle="--", linewidth=1,
               label="Uniform chance (1/6)")
    ax.set_ylim(0, 1)
    ax.set_ylabel("Balanced accuracy (OOF, 95% bootstrap CI)")
    ax.set_title("FIG6  Balanced accuracy by predictor set", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig06"] = save_figure(
        plt, fig, figures, "fig06_balanced_accuracy_comparison.svg")

    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    width = 0.36
    ax.bar(np.arange(len(names)) - width / 2,
           [models[n]["metrics"]["macro_f1"] for n in names], width,
           label="Macro-F1", color="#70ad47")
    ax.bar(np.arange(len(names)) + width / 2,
           [models[n]["metrics"]["top2_accuracy"] for n in names], width,
           label="Top-2 accuracy", color="#f4b183")
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names)
    ax.set_ylim(0, 1)
    ax.set_ylabel("Score (OOF)")
    ax.set_title("FIG7  Macro-F1 and top-2 accuracy", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig07"] = save_figure(
        plt, fig, figures, "fig07_macro_f1_top2.svg")

    fig, ax = plt.subplots(figsize=(7.0, 4.6))
    for model_name, color in (("M2", "#4f81bd"), ("M3", "#c00000")):
        bins = calibration[model_name]["reliability_bins"]
        xvals = [item["mean_confidence"] for item in bins
                 if item["mean_confidence"] is not None]
        yvals = [item["accuracy"] for item in bins
                 if item["accuracy"] is not None]
        ax.plot(xvals, yvals, marker="o", markersize=3, label=model_name,
                color=color)
    ax.plot([0, 1], [0, 1], linestyle="--", color="gray", linewidth=1)
    ax.set_xlabel("Mean predicted confidence")
    ax.set_ylabel("Observed accuracy")
    ax.set_title("FIG8  Probability calibration (OOF)", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig08"] = save_figure(
        plt, fig, figures, "fig08_probability_calibration.svg")

    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    metric_names = ["balanced_accuracy", "macro_f1", "top2_accuracy"]
    values = [incremental["models"]["M3_vs_M1"][m]["difference"]
              for m in metric_names]
    lows = [incremental["models"]["M3_vs_M1"][m]["low"] for m in metric_names]
    highs = [incremental["models"]["M3_vs_M1"][m]["high"] for m in metric_names]
    ax.bar(metric_names, values, color="#f4b183",
           yerr=[np.asarray(values) - np.asarray(lows),
                 np.asarray(highs) - np.asarray(values)], capsize=3)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_ylabel("M3 - M1 (OOF, 95% bootstrap CI)")
    ax.set_title("FIG9  Incremental OCV information beyond geometry/length",
                 fontsize=10)
    ax.tick_params(axis="x", labelrotation=15)
    fig.tight_layout()
    results["fig09"] = save_figure(
        plt, fig, figures, "fig09_incremental_information.svg")

    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    ablation_names = list(ablations["ocv_only_leave_one_out"].keys())
    deltas = [ablations["ocv_only_leave_one_out"][name]["delta_ba"]
              for name in ablation_names]
    lows = [ablations["ocv_only_leave_one_out"][name]["delta_ba_ci"][0]
            for name in ablation_names]
    highs = [ablations["ocv_only_leave_one_out"][name]["delta_ba_ci"][1]
             for name in ablation_names]
    ax.bar(ablation_names, deltas, color="#f4b183",
           yerr=[np.asarray(deltas) - np.asarray(lows),
                 np.asarray(highs) - np.asarray(deltas)], capsize=3)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_ylabel("Delta balanced accuracy (remove - full M2)")
    ax.set_title("FIG10  OCV feature ablation effects", fontsize=10)
    ax.tick_params(axis="x", labelrotation=20)
    fig.tight_layout()
    results["fig10"] = save_figure(
        plt, fig, figures, "fig10_feature_ablation.svg")

    fig, ax = plt.subplots(figsize=(5.6, 4.6))
    matrix = np.asarray(models["M3"]["metrics"]["confusion_matrix"])
    indices = [CLASS_INDEX["TRUSS"], CLASS_INDEX["BOX_GIRDER"]]
    sub = matrix[np.ix_(indices, indices)]
    image = ax.imshow(sub, cmap="Purples", aspect="auto")
    for i in range(2):
        for j in range(2):
            ax.text(j, i, str(int(sub[i][j])), ha="center", va="center",
                    fontsize=10)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["TRUSS", "BOX_GIRDER"])
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["TRUSS", "BOX_GIRDER"])
    ax.set_xlabel("Predicted")
    ax.set_ylabel("True")
    ax.set_title("FIG11  TRUSS vs BOX_GIRDER confusion (M3)", fontsize=10)
    fig.colorbar(image, ax=ax, label="Assets")
    fig.tight_layout()
    results["fig11"] = save_figure(
        plt, fig, figures, "fig11_truss_box_confusion.svg")

    fig, axes = plt.subplots(2, 2, figsize=(9.6, 6.6))
    strata_specs = [
        ("orbit_direction", "Orbit direction", axes[0, 0]),
        ("incidence_band", "Incidence band", axes[0, 1]),
        ("orientation_band", "Bridge-orientation band", axes[1, 0]),
        ("availability_band", "Availability band", axes[1, 1])]
    for key, title, ax in strata_specs:
        data = geometry["stratified_performance"].get(key, {})
        names = list(data.keys())
        values = [data[name]["balanced_accuracy"] for name in names]
        ns = [data[name]["n"] for name in names]
        ax.bar(range(len(names)), values, color="#9dc3e6")
        for i, (value, n) in enumerate(zip(values, ns)):
            if value is not None:
                ax.text(i, value + 0.02, f"n={n}", ha="center", fontsize=7)
        ax.set_xticks(range(len(names)))
        ax.set_xticklabels(names, rotation=20, fontsize=7)
        ax.set_ylim(0, 1)
        ax.set_title(title, fontsize=9)
        ax.set_ylabel("Balanced accuracy")
    fig.suptitle("FIG12  Geometry-stratified OOF performance (M3)",
                 fontsize=10)
    fig.tight_layout()
    results["fig12"] = save_figure(
        plt, fig, figures, "fig12_geometry_stratified.svg")

    fig, ax = plt.subplots(figsize=(8.0, 4.2))
    plotted = False
    for key, label, color in (
            ("delta_balanced_accuracy_m2_m0", "M2 - M0", "#4f81bd"),
            ("delta_balanced_accuracy_m3_m1", "M3 - M1", "#c00000")):
        distribution = permutation["tests"][key]["distribution"]
        ax.hist(distribution, bins=30, alpha=0.45, label=label, color=color)
        ax.axvline(permutation["tests"][key]["observed"], color=color,
                   linewidth=1.5)
        plotted = True
    ax.set_xlabel("Delta balanced accuracy under label permutation")
    ax.set_ylabel("Permutation count")
    ax.set_title("FIG13  Asset-level permutation null distributions",
                 fontsize=10)
    if plotted:
        ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig13"] = save_figure(
        plt, fig, figures, "fig13_permutation_nulls.svg")
    return results
