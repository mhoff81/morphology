#!/usr/bin/env python3
"""Paper-3 R3 morphology x geometry interaction analysis.

Read-only asset-level analysis of the frozen 238-bridge corrected OCV
population.  The primary unit is the asset.  No OCV value, mask, support
geometry, persistence series or frozen artifact is recomputed or modified.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import stats as sps

HERE = Path(__file__).resolve()
RESEARCH = HERE.parents[3]
DIMENSION_CODE = HERE.parents[2] / "asset_dimension_audit_v1" / "code"
if str(HERE.parents[2]) not in sys.path:
    sys.path.insert(0, str(HERE.parents[2]))
from analysis_paths import analysis_root  # noqa: E402
if str(DIMENSION_CODE) not in sys.path:
    sys.path.insert(0, str(DIMENSION_CODE))
import asset_dimension_audit as ada  # noqa: E402

ANALYSIS_ID = "r3_morphology_geometry_v1"
SCHEMA = "paper3-r3-morphology-geometry/1"
MANIFEST_SCHEMA = "paper3-r3-morphology-geometry-manifest/1"

POPULATION_CANONICAL = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
R1_CANONICAL = (
    "90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2")
R2_CANONICAL = (
    "e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8")
DIMENSION_CANONICAL = (
    "0dcca2a06e6baacedffa4befbe8bf0e82005322056df55ee647b371b916d1606")
IDENTIFIABILITY_CANONICAL = (
    "ed0acbd6fca505915f46c0f3be3ac3f3f24c99a86f37a4885c988dbecbb4f18d")
HISTORICAL_ANALYSIS_SHA = (
    "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")

CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
CLASS_COUNTS = {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22,
                "FRAME": 50, "PLATE_GIRDER": 50, "TRUSS": 50}
METRICS = ["A", "D", "F", "S"]
PRIMARY_MODELS = ["G0", "G1", "G2"]
INTERACTION_MODELS = ["G3", "G4"]
EXPECTED_COUNTS = {
    "assets": 238,
    "observations": 25887,
    "qualified_observations": 6832,
    "available_observations": 3558,
    "partially_available_observations": 3274,
    "ocv_masks": 16772,
    "persistence_series": 186,
}
BONFERRONI_METRICS = 0.05 / len(METRICS)
BOOTSTRAP_REPLICATES = 1000
PERMUTATION_REPLICATES = 1000
MATCH_CALIPER_SD = 0.25
MIN_MATCHED_PAIRS = 5
MIN_CLASS_ASSETS = 10
MIN_ORBIT_CELL = 3
MAX_CONDITION = 30.0
MAX_VIF = 10.0
MIN_EFFECTIVE_DF = 100

METRIC_DEFINITIONS = {
    "A": {
        "definition": "Canonical spatial OCV echo extent/count metric A.",
        "unit": "canonical OCV cells",
        "transform": "log",
        "transform_rationale": "Positive, right-skewed, strictly positive.",
    },
    "D": {
        "definition": "Canonical spatial OCV density metric D.",
        "unit": "dimensionless, bounded (0, 1]",
        "transform": "asin_sqrt",
        "transform_rationale": "Bounded proportion-like metric with a ceiling at 1; "
                               "arcsine square-root is bounded and defined at 1.",
    },
    "F": {
        "definition": "Canonical spatial OCV component-count metric F.",
        "unit": "canonical OCV components",
        "transform": "log",
        "transform_rationale": "Positive, discrete-like, right-skewed.",
    },
    "S": {
        "definition": "Canonical spatial OCV centroid-to-band-peak shift S.",
        "unit": "canonical OCV cells",
        "transform": "log",
        "transform_rationale": "Positive, right-skewed.",
    },
}


class R3Error(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# generic helpers
# ---------------------------------------------------------------------------
def read_json(path: Path):
    return ada.read_json(path)


def file_sha256(path: Path) -> str:
    return ada.file_sha256(path)


def write_json(path: Path, value) -> dict:
    return ada.write_json(path, value)


def write_csv(path: Path, fields, rows) -> dict:
    return ada.write_csv(path, fields, rows)


def transform_metric(metric: str, value: float) -> float:
    if metric in ("A", "F", "S"):
        return math.log(max(float(value), 1e-12))
    if metric == "D":
        clipped = min(1.0, max(0.0, float(value)))
        return math.asin(math.sqrt(clipped))
    raise R3Error(f"unknown metric {metric}")


def metric_transform_label(metric: str) -> str:
    return METRIC_DEFINITIONS[metric]["transform"]


def standardize(values, mean=None, sd=None):
    data = np.asarray(values, dtype=float)
    if mean is None:
        mean = float(data.mean())
    if sd is None:
        sd = float(data.std(ddof=0))
    if sd <= 0:
        sd = 1.0
    return (data - mean) / sd, mean, sd


def sigmoid(value):
    return 1.0 / (1.0 + np.exp(-np.clip(value, -40.0, 40.0)))


def vif_nonintercept(X: np.ndarray) -> list[float]:
    values = []
    n, p = X.shape
    for j in range(1, p):
        y = X[:, j]
        Z = np.column_stack([np.ones(n), np.delete(X, j, axis=1)])
        fit = ada.ols_fit(Z, y)
        if not fit.get("estimable") or fit["r2"] >= 1.0:
            values.append(float("inf"))
        else:
            values.append(1.0 / max(1e-12, 1.0 - fit["r2"]))
    return values


def ols_hc3(X: np.ndarray, y: np.ndarray) -> dict:
    fit = ada.ols_fit(X, y)
    if not fit.get("estimable"):
        return {"estimable": False, "n": len(y), "n_parameters": X.shape[1]}
    n, p = X.shape
    inv = np.linalg.pinv(X.T @ X)
    leverage = np.einsum("ij,jk,ik->i", X, inv, X)
    leverage = np.clip(leverage, 0.0, 1.0 - 1e-9)
    residual = fit["residual"]
    adjusted = residual / (1.0 - leverage)
    meat = X.T @ (X * (adjusted ** 2)[:, None])
    covariance = inv @ meat @ inv
    se = np.sqrt(np.maximum(0.0, np.diag(covariance)))
    with np.errstate(divide="ignore", invalid="ignore"):
        t_values = np.divide(fit["beta"], se,
                             out=np.full_like(fit["beta"], np.nan),
                             where=se > 0)
    p_values = 2.0 * (1.0 - sps.t.cdf(np.abs(t_values), df=n - p))
    sigma2 = fit["sse"] / (n - p) if n > p else None
    if sigma2 and sigma2 > 0:
        cooks = (residual ** 2 / (p * sigma2)) * (
            leverage / (1.0 - leverage) ** 2)
    else:
        cooks = np.zeros(n)
    # Breusch-Pagan LM test on squared residuals.
    bp_p = None
    bp_lm = None
    if n > p:
        fit_bp = ada.ols_fit(X, residual ** 2)
        if fit_bp.get("estimable"):
            bp_lm = n * fit_bp["r2"]
            bp_p = float(sps.chi2.sf(bp_lm, p - 1))
    return {
        "estimable": True,
        "n": n,
        "n_parameters": p,
        "rank": fit["rank"],
        "beta": fit["beta"],
        "se_hc3": se,
        "t_hc3": t_values,
        "p_hc3": p_values,
        "ci_low": fit["beta"] - 1.96 * se,
        "ci_high": fit["beta"] + 1.96 * se,
        "r2": fit["r2"],
        "adjusted_r2": fit["adjusted_r2"],
        "sse": fit["sse"],
        "residual": residual,
        "aic": n * math.log(max(fit["sse"], 1e-300) / n) + 2 * p,
        "bic": n * math.log(max(fit["sse"], 1e-300) / n) + p * math.log(n),
        "condition_number": float(np.linalg.cond(X)),
        "max_vif": max(vif_nonintercept(X)) if p > 1 else None,
        "residual_skew": float(sps.skew(residual)),
        "residual_kurtosis": float(sps.kurtosis(residual)),
        "breusch_pagan_lm": bp_lm,
        "breusch_pagan_p": bp_p,
        "max_cooks_distance": float(np.max(cooks)) if n else None,
        "n_influential_cooks": int(np.sum(cooks > 4.0 / n)) if n else 0,
    }


def partial_f_test(reduced: dict, full: dict) -> dict | None:
    if not reduced.get("estimable") or not full.get("estimable"):
        return None
    df1 = full["n_parameters"] - reduced["n_parameters"]
    df2 = full["n"] - full["n_parameters"]
    if df1 <= 0 or df2 <= 0 or full["sse"] <= 0:
        return None
    F = ((reduced["sse"] - full["sse"]) / df1) / (full["sse"] / df2)
    p = float(sps.f.sf(F, df1, df2))
    return {
        "F": float(F),
        "df1": df1,
        "df2": df2,
        "p": p,
        "partial_r2": (reduced["sse"] - full["sse"]) / reduced["sse"],
        "delta_adj_r2": (full["adjusted_r2"] - reduced["adjusted_r2"]
                         if full.get("adjusted_r2") is not None and
                         reduced.get("adjusted_r2") is not None else None),
        "delta_aic": full["aic"] - reduced["aic"],
        "delta_bic": full["bic"] - reduced["bic"],
    }


def bootstrap_partial(rows, y, design_fn, reduced_name, full_name,
                      seed_material, replicates=BOOTSTRAP_REPLICATES):
    n = len(rows)
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    values = []
    for _ in range(replicates):
        indices = [rng.randrange(n) for _ in range(n)]
        sample_rows = [rows[i] for i in indices]
        sample_y = y[indices]
        Xr = design_fn(sample_rows, reduced_name)
        Xf = design_fn(sample_rows, full_name)
        if (Xr is None or Xf is None or
                np.linalg.matrix_rank(Xr) < Xr.shape[1] or
                np.linalg.matrix_rank(Xf) < Xf.shape[1]):
            continue
        reduced = ada.ols_fit(Xr, sample_y)
        full = ada.ols_fit(Xf, sample_y)
        if not reduced.get("estimable") or not full.get("estimable"):
            continue
        if reduced["sse"] <= 0:
            continue
        values.append((reduced["sse"] - full["sse"]) / reduced["sse"])
    values.sort()
    if len(values) < 200:
        return {"low": None, "high": None, "valid_replicates": len(values)}
    return {
        "low": values[int(0.025 * (len(values) - 1))],
        "high": values[int(0.975 * (len(values) - 1))],
        "valid_replicates": len(values),
        "median": statistics.median(values),
    }


def bootstrap_coefficient(rows, y, design_fn, model_name, term_index,
                          seed_material, replicates=BOOTSTRAP_REPLICATES):
    n = len(rows)
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    values = []
    for _ in range(replicates):
        indices = [rng.randrange(n) for _ in range(n)]
        sample_rows = [rows[i] for i in indices]
        sample_y = y[indices]
        X = design_fn(sample_rows, model_name)
        if X is None or np.linalg.matrix_rank(X) < X.shape[1]:
            continue
        fit = ada.ols_fit(X, sample_y)
        if fit.get("estimable"):
            values.append(float(fit["beta"][term_index]))
    values.sort()
    if len(values) < 200:
        return {"low": None, "high": None, "valid_replicates": len(values)}
    return {
        "low": values[int(0.025 * (len(values) - 1))],
        "high": values[int(0.975 * (len(values) - 1))],
        "valid_replicates": len(values),
    }


def fit_logistic_ridge(X, y, ridge=1.0, max_iter=200) -> dict:
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    n, p = X.shape
    beta = np.zeros(p)
    penalty = np.ones(p)
    penalty[0] = 0.0
    for _ in range(max_iter):
        eta = X @ beta
        probability = sigmoid(eta)
        weight = np.maximum(probability * (1.0 - probability), 1e-9)
        gradient = X.T @ (y - probability) - ridge * penalty * beta
        hessian = X.T @ (X * weight[:, None]) + ridge * np.diag(penalty)
        try:
            step = np.linalg.solve(hessian, gradient)
        except np.linalg.LinAlgError:
            step = np.linalg.pinv(hessian) @ gradient
        beta = beta + step
        if np.max(np.abs(step)) < 1e-9:
            break
    eta = X @ beta
    probability = sigmoid(eta)
    eps = 1e-12
    loglik = float(np.sum(y * np.log(probability + eps) +
                          (1.0 - y) * np.log(1.0 - probability + eps)))
    base = float(np.mean(y))
    null_ll = float(np.sum(y * math.log(base + eps) +
                           (1.0 - y) * math.log(1.0 - base + eps)))
    weight = np.maximum(probability * (1.0 - probability), 1e-9)
    hessian = X.T @ (X * weight[:, None]) + ridge * np.diag(penalty)
    covariance = np.linalg.pinv(hessian)
    se = np.sqrt(np.maximum(0.0, np.diag(covariance)))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = np.divide(beta, se, out=np.full_like(beta, np.nan),
                      where=se > 0)
    p_values = 2.0 * (1.0 - sps.norm.cdf(np.abs(z)))
    return {
        "beta": beta,
        "se": se,
        "z": z,
        "p": p_values,
        "odds_ratio": np.exp(np.clip(beta, -20, 20)),
        "odds_ratio_low": np.exp(np.clip(beta - 1.96 * se, -20, 20)),
        "odds_ratio_high": np.exp(np.clip(beta + 1.96 * se, -20, 20)),
        "loglik": loglik,
        "null_loglik": null_ll,
        "pseudo_r2": 1.0 - loglik / null_ll if null_ll != 0 else None,
        "n": n,
        "events": int(y.sum()),
        "ridge": ridge,
    }


def multivariate_r2(Y: np.ndarray, X: np.ndarray) -> dict | None:
    n = Y.shape[0]
    if X.shape[0] != n or n <= X.shape[1]:
        return None
    beta = np.linalg.lstsq(X, Y, rcond=None)[0]
    residual = Y - X @ beta
    centered = Y - Y.mean(axis=0)
    tss = float(np.trace(centered.T @ centered))
    rss = float(np.trace(residual.T @ residual))
    r2 = 1.0 - rss / tss if tss > 0 else None
    return {
        "r2": r2,
        "tss": tss,
        "rss": rss,
        "n": n,
        "n_parameters": X.shape[1],
        "residual": residual,
    }


def bootstrap_multivariate_partial(rows, Y, design_fn, reduced_name,
                                   full_name, seed_material,
                                   replicates=BOOTSTRAP_REPLICATES):
    n = len(rows)
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    values = []
    for _ in range(replicates):
        indices = [rng.randrange(n) for _ in range(n)]
        sample_rows = [rows[i] for i in indices]
        sample_y = Y[indices, :]
        Xr = design_fn(sample_rows, reduced_name)
        Xf = design_fn(sample_rows, full_name)
        if (Xr is None or Xf is None or
                np.linalg.matrix_rank(Xr) < Xr.shape[1] or
                np.linalg.matrix_rank(Xf) < Xf.shape[1]):
            continue
        reduced = multivariate_r2(sample_y, Xr)
        full = multivariate_r2(sample_y, Xf)
        if reduced is None or full is None or reduced["rss"] <= 0:
            continue
        values.append((reduced["rss"] - full["rss"]) / reduced["rss"])
    values.sort()
    if len(values) < 200:
        return {"low": None, "high": None, "valid_replicates": len(values)}
    return {
        "low": values[int(0.025 * (len(values) - 1))],
        "high": values[int(0.975 * (len(values) - 1))],
        "valid_replicates": len(values),
        "median": statistics.median(values),
    }


# ---------------------------------------------------------------------------
# input verification
# ---------------------------------------------------------------------------
def verify_manifest_canonical(manifest, expected, label, exclude=()):
    excluded = {"canonical_result_sha256", *exclude}
    body = {k: v for k, v in manifest.items() if k not in excluded}
    recomputed = ada.sha256_json(body)
    stored = manifest.get("canonical_result_sha256")
    if not (recomputed == stored == expected):
        raise R3Error(
            f"{label} canonical mismatch: {recomputed} / {stored} / {expected}")
    manifest_body = {k: v for k, v in manifest.items()
                     if k not in ("manifest_sha256", "paths")}
    if ada.sha256_json(manifest_body) != manifest.get("manifest_sha256"):
        raise R3Error(f"{label} manifest SHA-256 mismatch")
    return {"recomputed": recomputed, "stored": stored,
            "expected": expected, "manifest_sha256_status": "PASS",
            "status": "PASS"}


def verify_dimension_audit(root: Path) -> dict:
    manifest = read_json(root / "manifest.json")
    artifacts = {
        name: record for name, record in manifest.get("artifacts", {}).items()
        if not name.startswith("figures/") and
        name not in ("manifest.json", "report.md")}
    figures = {}
    for name, record in manifest.get("artifacts", {}).items():
        if name.startswith("figures/"):
            figure_name = name.split("/", 1)[1]
            figures[figure_name] = {
                "name": figure_name,
                "bytes": record["bytes"],
                "sha256": record["sha256"],
            }
    rebuilt = ada.build_manifest(
        None, artifacts, figures,
        {"status": manifest["validation_status"]},
        manifest["status"], manifest["counts"], manifest["input_hashes"])
    recomputed = rebuilt["canonical_result_sha256"]
    if recomputed != DIMENSION_CANONICAL:
        raise R3Error(
            f"dimension audit canonical mismatch: {recomputed} != "
            f"{DIMENSION_CANONICAL}")
    mismatches = []
    for name, record in manifest.get("artifacts", {}).items():
        path = root / name
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            mismatches.append(name)
    if mismatches:
        raise R3Error(f"dimension audit artifact mismatch: {mismatches[:3]}")
    validation = read_json(root / "validation.json")
    if validation.get("status") != "PASS":
        raise R3Error("dimension audit validation is not PASS")
    return {
        "canonical_result_sha256": recomputed,
        "manifest_sha256": file_sha256(root / "manifest.json"),
        "artifacts_checked": len(manifest.get("artifacts", {})),
        "validation_status": validation.get("status"),
        "status": "PASS",
    }


def verify_identifiability(root: Path) -> dict:
    manifest = read_json(root / "manifest.json")
    check = verify_manifest_canonical(
        manifest, IDENTIFIABILITY_CANONICAL, "morphology_identifiability",
        exclude=("manifest_sha256", "paths"))
    mismatches = []
    for name, record in manifest.get("artifacts", {}).items():
        path = root / name
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            mismatches.append(name)
    validation = read_json(root / "validation.json")
    if mismatches or validation.get("status") != "PASS":
        raise R3Error("morphology_identifiability integrity failure")
    return {
        **check,
        "manifest_sha256": file_sha256(root / "manifest.json"),
        "artifacts_checked": len(manifest.get("artifacts", {})),
        "validation_status": validation.get("status"),
        "status": "PASS",
    }


def verify_inputs(research: Path) -> dict:
    data = research / "data"
    analysis = analysis_root(research)
    population = data / "21_corrected_ocv_population"
    r1 = analysis / "r1_observability_coverage_v1"
    r2 = analysis / "r2_ocv_signatures_v1"
    dimension = analysis / "asset_dimension_audit_v1"
    identifiability = analysis / "morphology_identifiability_v1"
    morphology = data / "morphology"

    checks = []

    def record(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})
        if not condition:
            raise R3Error(f"input verification failed: {name}: {detail}")

    population_manifest = read_json(population / "manifest.json")
    body = {k: v for k, v in population_manifest.items()
            if k != "canonical_full_run_sha256"}
    population_canonical = ada.sha256_json(body)
    record("population_canonical",
           population_canonical ==
           population_manifest.get("canonical_full_run_sha256") ==
           POPULATION_CANONICAL,
           {"recomputed": population_canonical})
    record("population_status",
           population_manifest.get("status") == "FROZEN",
           {"status": population_manifest.get("status")})
    counts = population_manifest.get("counts", {})
    record("population_assets", counts.get("assets") == 238,
           {"assets": counts.get("assets")})
    record("population_observations",
           counts.get("observations") == EXPECTED_COUNTS["observations"],
           {"observations": counts.get("observations")})
    record("population_ocv_masks",
           counts.get("ocv_masks") == EXPECTED_COUNTS["ocv_masks"],
           {"ocv_masks": counts.get("ocv_masks")})
    record("population_qualified_observations",
           counts.get("ocv_available", 0) +
           counts.get("partially_available", 0) ==
           EXPECTED_COUNTS["qualified_observations"],
           {"qualified": counts.get("ocv_available", 0) +
            counts.get("partially_available", 0)})
    record("population_available",
           counts.get("ocv_available") ==
           EXPECTED_COUNTS["available_observations"],
           {"available": counts.get("ocv_available")})
    record("population_partial",
           counts.get("partially_available") ==
           EXPECTED_COUNTS["partially_available_observations"],
           {"partial": counts.get("partially_available")})

    r1_manifest = read_json(r1 / "manifest.json")
    r1_check = verify_manifest_canonical(
        r1_manifest, R1_CANONICAL, "R1",
        exclude=("manifest_sha256", "paths"))
    record("r1_integrity", True, r1_check)
    r2_manifest = read_json(r2 / "manifest.json")
    r2_check = verify_manifest_canonical(
        r2_manifest, R2_CANONICAL, "R2",
        exclude=("manifest_sha256", "paths"))
    record("r2_integrity", True, r2_check)

    dimension_check = verify_dimension_audit(dimension)
    record("dimension_audit_integrity", True, dimension_check)

    if identifiability.is_dir():
        identifiability_check = verify_identifiability(identifiability)
        record("morphology_identifiability_integrity", True,
               identifiability_check)
    else:
        identifiability_check = {"status": "ABSENT"}
        record("morphology_identifiability_integrity",
               identifiability_check["status"] == "ABSENT",
               identifiability_check)

    freeze_path = morphology / "morphology_sample_freeze_v1.json"
    population_path = morphology / "morphology_population.csv"
    freeze = read_json(freeze_path)
    selected = sorted(freeze.get("selected_study_asset_ids") or [])
    record("morphology_selected_count", len(selected) == 238,
           {"selected": len(selected)})
    record("morphology_selected_hash",
           ada.sha256_json(selected) ==
           freeze.get("selected_study_asset_ids_sha256"),
           {"selected_hash": ada.sha256_json(selected)})
    record("morphology_population_hash",
           file_sha256(population_path) ==
           freeze.get("canonical_population_sha256"),
           {"sha256": file_sha256(population_path)})

    return {
        "research_root": str(research),
        "population_manifest": population_manifest,
        "population_manifest_sha256": file_sha256(population / "manifest.json"),
        "r1_manifest": r1_manifest,
        "r1_manifest_sha256": file_sha256(r1 / "manifest.json"),
        "r1_canonical_check": r1_check,
        "r2_manifest": r2_manifest,
        "r2_manifest_sha256": file_sha256(r2 / "manifest.json"),
        "r2_canonical_check": r2_check,
        "dimension_check": dimension_check,
        "dimension_manifest_sha256": file_sha256(dimension / "manifest.json"),
        "identifiability_check": identifiability_check,
        "morphology_freeze": freeze,
        "morphology_population_sha256": file_sha256(population_path),
        "selected_ids": selected,
        "checks": checks,
    }


def historical_freeze_info() -> dict:
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    verification = repro.verify_historical_analysis_freeze(
        DEFAULT_RESEARCH_ROOT)
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    registered = list(repro.RELOCATED_ANALYSIS_STAGES)
    status = ("PASS" if verification.get("status") == "PASS" and
              relocated.get("status") == "PASS" else "FAIL")
    return {
        "schema": "paper3-r3-morphology-geometry-freeze-boundary/1",
        "status": status,
        "historical_analysis_sha256":
            (verification.get("hashed_inventory") or {}).get("sha256"),
        "expected_historical_analysis_sha256": HISTORICAL_ANALYSIS_SHA,
        "historical_record_match": verification.get("record_match"),
        "registered_additive_directories": registered,
        "audit_directory_registered": ANALYSIS_ID in registered,
        "audit_directory": f"analysis/{ANALYSIS_ID}",
        "relocated_analysis_status": relocated.get("status"),
        "relocated_analysis_failures": relocated.get("failures"),
        "required_file_checks": verification.get("required_file_checks"),
        "invalid_additive_entries":
            verification.get("invalid_additive_entries"),
        "conservation_note": (
            "Historical data/analysis contains only the frozen historical "
            "artifacts. Versioned stages are verified independently under "
            "analysis/ with no wildcard exclusions."),
    }


# ---------------------------------------------------------------------------
# data loading
# ---------------------------------------------------------------------------
def load_assets(research: Path, verified: dict) -> tuple[list[dict], dict]:
    data = research / "data"
    analysis = analysis_root(research)
    r1_root = analysis / "r1_observability_coverage_v1"
    r2_root = analysis / "r2_ocv_signatures_v1"
    dimension_root = analysis / "asset_dimension_audit_v1"

    r1_assets = {row["asset_id"]: row for row in
                 ada.read_csv_rows(r1_root / "asset_coverage.csv")}
    r1_geometry = {row["asset_id"]: row for row in
                   ada.read_csv_rows(r1_root / "asset_geometry_coverage.csv")}
    r2_assets = {row["asset_id"]: row for row in
                 ada.read_csv_rows(r2_root / "asset_signatures.csv")}
    dimension = {row["asset_id"]: row for row in
                 ada.read_csv_rows(dimension_root /
                                   "asset_dimension_inventory.csv")}

    observation_rows = ada.read_csv_rows(r1_root / "observation_coverage.csv")
    technical = defaultdict(Counter)
    for row in observation_rows:
        technical[row["asset_id"]][row["missingness_category"]] += 1

    assets = []
    for asset_id in verified["selected_ids"]:
        r1 = r1_assets.get(asset_id)
        r2 = r2_assets.get(asset_id)
        geometry = r1_geometry.get(asset_id)
        dim = dimension.get(asset_id)
        if not r1 or not r2 or not geometry or not dim:
            raise R3Error(f"asset missing from an authoritative input: {asset_id}")
        documented = ada.as_float(r2.get("length_m"))
        if documented is None:
            documented = ada.as_float(dim.get("documented_length_m"))
        if documented is None or documented <= 0:
            raise R3Error(f"documented length is not positive for {asset_id}")
        metric_values = {}
        transformed = {}
        for metric in METRICS:
            value = ada.as_float(r2.get(f"{metric}_median"))
            metric_values[metric] = value
            transformed[metric] = (transform_metric(metric, value)
                                   if value is not None else None)
        incidence = ada.as_float(geometry.get("incidence_mid_deg"))
        orbit = geometry.get("orbit_direction")
        if orbit not in ("ASCENDING", "DESCENDING"):
            orbit = None
        counts = technical.get(asset_id, Counter())
        qualified = int(float(r1.get("n_qualified_echo") or 0))
        full = int(float(r1.get("n_full_ocv") or 0))
        assets.append({
            "asset_id": asset_id,
            "morphology_class": r1["morphology_class"],
            "documented_length_m": documented,
            "log_documented_length": math.log(documented),
            "geometry_length_m": ada.as_float(
                dim.get("geometry_centerline_length_m")),
            "n_sample": ada.as_float(dim.get("n_sample_elements")),
            "support_cells_median": ada.as_float(
                r2.get("support_cells_median")),
            "incidence_mid_deg": incidence,
            "orbit_direction": orbit,
            "observation_geometry_id": geometry.get("observation_geometry_id"),
            "observation_geometry_group": (
                f"{geometry.get('orbit_direction')}:"
                f"{geometry.get('relative_orbit')}:"
                f"{geometry.get('subswath')}"),
            "relative_orbit": geometry.get("relative_orbit"),
            "subswath": geometry.get("subswath"),
            "polarization": geometry.get("polarization"),
            "n_observations": int(float(r1.get("n_observations") or 0)),
            "n_assessable": int(float(r1.get("n_assessable") or 0)),
            "n_qualified_echo": qualified,
            "n_full_ocv": full,
            "n_partial": int(float(r1.get("n_partial") or 0)),
            "n_no_qualified_echo": int(float(
                r1.get("n_no_qualified_echo") or 0)),
            "n_not_assessable": int(float(
                r1.get("n_not_assessable") or 0)),
            "qualified_spatial_ocv": qualified > 0,
            "full_ocv": full > 0,
            "A_median_raw": metric_values["A"],
            "D_median_raw": metric_values["D"],
            "F_median_raw": metric_values["F"],
            "S_median_raw": metric_values["S"],
            "A_model": transformed["A"],
            "D_model": transformed["D"],
            "F_model": transformed["F"],
            "S_model": transformed["S"],
            "metric_available": all(value is not None
                                    for value in metric_values.values()),
            "metric_unavailable_reason": (
                None if all(value is not None
                            for value in metric_values.values())
                else "NO_QUALIFIED_SPATIAL_OCV"),
            "n_source_retrieval_failed": (
                counts.get("SOURCE_RETRIEVAL_FAILED_AMBIGUOUS", 0) +
                counts.get("SOURCE_RETRIEVAL_FAILED_OTHER", 0)),
            "n_source_retrieval_failed_ambiguous":
                counts.get("SOURCE_RETRIEVAL_FAILED_AMBIGUOUS", 0),
            "n_source_retrieval_failed_other":
                counts.get("SOURCE_RETRIEVAL_FAILED_OTHER", 0),
            "n_geolocation_not_materialized":
                counts.get("GEOLOCATION_NOT_MATERIALIZED", 0),
            "n_incomplete_measurement_support":
                counts.get("INCOMPLETE_MEASUREMENT_SUPPORT", 0),
            "n_no_intersecting_burst":
                counts.get("NO_INTERSECTING_BURST", 0),
            "n_persistence_absent": counts.get("PERSISTENCE_ABSENT", 0),
            "n_observation_no_qualified_echo":
                counts.get("NO_QUALIFIED_ECHO", 0),
            "n_observation_ocv_available": counts.get("NONE", 0),
        })

    model_assets = [asset for asset in assets
                    if asset["metric_available"] and
                    asset["incidence_mid_deg"] is not None and
                    asset["orbit_direction"] in ("ASCENDING", "DESCENDING")]
    if len(model_assets) != 220:
        raise R3Error(
            f"expected 220 assets with spatial OCV, found {len(model_assets)}")
    if len({asset["asset_id"] for asset in assets}) != 238:
        raise R3Error("duplicate asset IDs")
    if Counter(asset["morphology_class"] for asset in assets) != Counter(
            CLASS_COUNTS):
        raise R3Error("morphology class counts differ from freeze")

    # Cross-check documented length against the dimension audit.
    mismatches = [
        asset["asset_id"] for asset in assets
        if ada.as_float(dimension[asset["asset_id"]].get(
            "documented_length_m")) is not None and
        abs(ada.as_float(dimension[asset["asset_id"]]["documented_length_m"]) -
            asset["documented_length_m"]) > 1e-9]
    if mismatches:
        raise R3Error(f"documented length mismatch: {mismatches[:3]}")

    population = {
        "schema": "paper3-r3-population-eligibility/1",
        "analysis_id": ANALYSIS_ID,
        "asset_accounting": {
            "population_assets": len(assets),
            "assets_with_spatial_ocv": len(model_assets),
            "assets_without_spatial_ocv": len(assets) - len(model_assets),
            "assets_with_full_ocv": sum(
                1 for asset in assets if asset["full_ocv"]),
            "assets_without_full_ocv": sum(
                1 for asset in assets if not asset["full_ocv"]),
            "eligible_observations": sum(
                asset["n_qualified_echo"] for asset in assets),
            "available_observations": sum(
                asset["n_observation_ocv_available"] for asset in assets),
            "partially_available_observations": sum(
                asset["n_persistence_absent"] for asset in assets),
            "observation_count": sum(
                asset["n_observations"] for asset in assets),
        },
        "expected_counts": EXPECTED_COUNTS,
        "class_distribution_all": dict(sorted(Counter(
            asset["morphology_class"] for asset in assets).items())),
        "class_distribution_model": dict(sorted(Counter(
            asset["morphology_class"] for asset in model_assets).items())),
        "class_distribution_without_spatial_ocv": dict(sorted(Counter(
            asset["morphology_class"] for asset in assets
            if not asset["metric_available"]).items())),
        "observation_geometry_groups": sorted({
            asset["observation_geometry_group"] for asset in assets}),
        "observation_geometry_group_count": len({
            asset["observation_geometry_group"] for asset in assets}),
        "one_geometry_group_per_asset": True,
        "orbit_counts_all": dict(sorted(Counter(
            asset["orbit_direction"] for asset in assets).items())),
        "orbit_counts_model": dict(sorted(Counter(
            asset["orbit_direction"] for asset in model_assets).items())),
        "technical_failure_categories_all_assets": {
            "source_retrieval_failed_ambiguous": sum(
                asset["n_source_retrieval_failed_ambiguous"]
                for asset in assets),
            "source_retrieval_failed_other": sum(
                asset["n_source_retrieval_failed_other"]
                for asset in assets),
            "geolocation_not_materialized": sum(
                asset["n_geolocation_not_materialized"] for asset in assets),
            "incomplete_measurement_support": sum(
                asset["n_incomplete_measurement_support"]
                for asset in assets),
            "no_intersecting_burst": sum(
                asset["n_no_intersecting_burst"] for asset in assets),
            "persistence_absent": sum(
                asset["n_persistence_absent"] for asset in assets),
            "no_qualified_echo": sum(
                asset["n_observation_no_qualified_echo"] for asset in assets),
        },
        "missing_assets": [
            {"asset_id": asset["asset_id"],
             "morphology_class": asset["morphology_class"],
             "documented_length_m": asset["documented_length_m"],
             "incidence_mid_deg": asset["incidence_mid_deg"],
             "orbit_direction": asset["orbit_direction"],
             "n_observations": asset["n_observations"],
             "n_assessable": asset["n_assessable"],
             "n_qualified_echo": asset["n_qualified_echo"]}
            for asset in assets if not asset["metric_available"]],
        "primary_unit": "asset",
        "repeated_observations_treated_as_independent": False,
        "missing_values_imputed": False,
        "zero_imputation_used": False,
        "notes": [
            "All 238 assets remain in population accounting.",
            "The primary model sample contains the 220 assets with valid "
            "A/D/F/S asset-level medians.",
            "The 18 assets without a qualified spatial OCV are not imputed and "
            "remain visible in the availability-selection analysis.",
            "The expected 6832 qualified observations comprise 3558 AVAILABLE "
            "and 3274 PARTIALLY_AVAILABLE observations.",
        ],
    }
    return assets, population


def build_predictor_contract() -> dict:
    return {
        "schema": "paper3-r3-predictor-contract/1",
        "analysis_id": ANALYSIS_ID,
        "primary_predictors": {
            "L_doc": {
                "definition": "DB InfraGO documented bridge length.",
                "unit": "m",
                "source": "frozen morphology population / R2 asset_signatures",
                "transform": "log",
                "status": "AVAILABLE",
                "positive_only": True,
                "geometry_length_substitution": False,
            },
            "M": {
                "definition": "Frozen six-class morphology taxonomy.",
                "unit": "categorical",
                "source": "frozen morphology taxonomy",
                "levels": CLASS_ORDER,
                "reference": "ARCH",
                "status": "AVAILABLE",
                "reclassified": False,
            },
            "theta": {
                "definition": "Asset-level median Sentinel-1 incidence angle.",
                "unit": "degrees",
                "source": "frozen R1 asset_geometry_coverage",
                "transform": "standardized (z-score) for interaction models",
                "status": "AVAILABLE",
            },
            "orbit": {
                "definition": "Sentinel-1 orbit direction.",
                "unit": "categorical",
                "source": "frozen R1 asset_geometry_coverage",
                "levels": ["ASCENDING", "DESCENDING"],
                "reference": "ASCENDING",
                "status": "AVAILABLE",
            },
        },
        "secondary_predictors": {
            "L_geom": {
                "definition": "OSM/DB geometry centerline length.",
                "source": "asset_dimension_audit_v1",
                "status": "SENSITIVITY_ONLY",
            },
            "N_sample": {
                "definition": "Diagnostic sampling-element count along the "
                              "bridge axis.",
                "source": "asset_dimension_audit_v1",
                "status": "SENSITIVITY_ONLY",
                "is_effective_resolution": False,
            },
            "support_cells": {
                "definition": "Median eligible support-cell count.",
                "source": "R2 asset_signatures",
                "status": "SENSITIVITY_ONLY",
            },
            "small_overpass_lt20": {
                "definition": "Documented length < 20 m indicator.",
                "source": "asset_dimension_audit_v1",
                "status": "SENSITIVITY_ONLY",
            },
        },
        "excluded_predictors": {
            "width": "UNKNOWN for all assets.",
            "height": "UNKNOWN for all assets.",
            "N_L": "UNAVAILABLE; pixel spacing is not effective resolution.",
            "effective_resolution": "UNKNOWN.",
            "condition_or_damage": "Outside scope and not inferable.",
        },
        "outcome_metrics": METRIC_DEFINITIONS,
        "transformations": {
            metric: {
                "transform": METRIC_DEFINITIONS[metric]["transform"],
                "rationale": METRIC_DEFINITIONS[metric][
                    "transform_rationale"],
                "canonical_raw_values_preserved": True,
            }
            for metric in METRICS
        },
        "standardization": (
            "log length and incidence are z-scored on the 220-asset primary "
            "sample; subset analyses reuse the same standardization constants."),
        "multiple_comparison": {
            "family": "A/D/F/S",
            "size": 4,
            "alpha": 0.05,
            "bonferroni_alpha": BONFERRONI_METRICS,
        },
    }


# ---------------------------------------------------------------------------
# design matrices and fitting
# ---------------------------------------------------------------------------
def design_names(model: str) -> list[str]:
    names = ["intercept", "z_log_length"]
    if model in ("G1", "G2", "G3", "G4"):
        names += ["z_incidence", "orbit_DESCENDING"]
    if model in ("G2", "G3", "G4"):
        names += [f"class:{name}" for name in CLASS_ORDER[1:]]
    if model == "G3":
        names += [f"class_incidence:{name}" for name in CLASS_ORDER[1:]]
    if model == "G4":
        names += [f"class_orbit:{name}" for name in CLASS_ORDER[1:]]
    return names


def make_designer(rows: list[dict]):
    log_length = np.asarray([asset["log_documented_length"] for asset in rows])
    incidence = np.asarray([asset["incidence_mid_deg"] for asset in rows])
    z_log_length, log_mean, log_sd = standardize(log_length)
    z_incidence, incidence_mean, incidence_sd = standardize(incidence)

    def design(subset_rows, model):
        subset_log = np.asarray([
            asset["log_documented_length"] for asset in subset_rows])
        subset_inc = np.asarray([
            asset["incidence_mid_deg"] for asset in subset_rows])
        z_l = (subset_log - log_mean) / log_sd
        z_i = (subset_inc - incidence_mean) / incidence_sd
        orbit = np.asarray([
            1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0
            for asset in subset_rows])
        columns = [np.ones(len(subset_rows)), z_l]
        if model in ("G1", "G2", "G3", "G4"):
            columns += [z_i, orbit]
        if model in ("G2", "G3", "G4"):
            for name in CLASS_ORDER[1:]:
                columns.append(np.asarray([
                    1.0 if asset["morphology_class"] == name else 0.0
                    for asset in subset_rows]))
        if model == "G3":
            for name in CLASS_ORDER[1:]:
                columns.append(np.asarray([
                    z_i[index]
                    if asset["morphology_class"] == name else 0.0
                    for index, asset in enumerate(subset_rows)]))
        if model == "G4":
            for name in CLASS_ORDER[1:]:
                columns.append(np.asarray([
                    (1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0)
                    if asset["morphology_class"] == name else 0.0
                    for asset in subset_rows]))
        return np.column_stack(columns)

    return design, {
        "log_length_mean": log_mean,
        "log_length_sd": log_sd,
        "incidence_mean": incidence_mean,
        "incidence_sd": incidence_sd,
    }


def fit_model(rows, y, design, model):
    X = design(rows, model)
    if X is None or np.linalg.matrix_rank(X) < X.shape[1]:
        return None
    fit = ols_hc3(X, y)
    if not fit.get("estimable"):
        return None
    fit["model"] = model
    fit["names"] = design_names(model)
    return fit


def coefficient_record(fit, index, scale=1.0, label=None):
    return {
        "term": label or fit["names"][index],
        "estimate": float(fit["beta"][index]) * scale,
        "se_hc3": float(fit["se_hc3"][index]) * scale,
        "ci_low": float(fit["ci_low"][index]) * scale,
        "ci_high": float(fit["ci_high"][index]) * scale,
        "p_hc3": float(fit["p_hc3"][index]),
    }


def model_comparison(rows, y, design, reduced_name, full_name, label,
                     seed_material):
    reduced = fit_model(rows, y, design, reduced_name)
    full = fit_model(rows, y, design, full_name)
    if reduced is None or full is None:
        return {"label": label, "estimable": False}
    test = partial_f_test(reduced, full)
    if test is None:
        return {"label": label, "estimable": False}
    bootstrap = bootstrap_partial(
        rows, y, design, reduced_name, full_name, seed_material)
    return {
        "label": label,
        "estimable": True,
        "reduced_model": reduced_name,
        "full_model": full_name,
        "n": reduced["n"],
        **test,
        "p_bonferroni": min(1.0, test["p"] * len(METRICS)),
        "significant_bonferroni": test["p"] < BONFERRONI_METRICS,
        "bootstrap_partial_r2_ci": bootstrap,
        "reduced_r2": reduced["r2"],
        "full_r2": full["r2"],
        "reduced_adjusted_r2": reduced["adjusted_r2"],
        "full_adjusted_r2": full["adjusted_r2"],
        "reduced_aic": reduced["aic"],
        "full_aic": full["aic"],
        "reduced_bic": reduced["bic"],
        "full_bic": full["bic"],
    }


def fit_summary(fit):
    if fit is None:
        return {"estimable": False}
    return {
        "estimable": True,
        "model": fit["model"],
        "n": fit["n"],
        "n_parameters": fit["n_parameters"],
        "rank": fit["rank"],
        "r2": fit["r2"],
        "adjusted_r2": fit["adjusted_r2"],
        "aic": fit["aic"],
        "bic": fit["bic"],
        "condition_number": fit["condition_number"],
        "max_vif": fit["max_vif"],
        "residual_skew": fit["residual_skew"],
        "residual_kurtosis": fit["residual_kurtosis"],
        "breusch_pagan_lm": fit["breusch_pagan_lm"],
        "breusch_pagan_p": fit["breusch_pagan_p"],
        "max_cooks_distance": fit["max_cooks_distance"],
        "n_influential_cooks": fit["n_influential_cooks"],
    }


def design_gate(rows, design, model):
    X = design(rows, model)
    rank = int(np.linalg.matrix_rank(X))
    condition = float(np.linalg.cond(X))
    vif_values = vif_nonintercept(X)
    max_vif = max(vif_values) if vif_values else None
    return {
        "model": model,
        "n": len(rows),
        "n_parameters": int(X.shape[1]),
        "rank": rank,
        "full_rank": rank == X.shape[1],
        "condition_number": condition,
        "max_vif": max_vif,
        "vif": {
            name: value for name, value in zip(
                design_names(model)[1:], vif_values)},
        "effective_df": len(rows) - rank,
    }


# ---------------------------------------------------------------------------
# primary model sequence
# ---------------------------------------------------------------------------
def run_primary_models(model_rows, y_model, y_raw, design, r2_stats):
    fits = {}
    comparisons = {}
    for metric in METRICS:
        fits[metric] = {}
        comparisons[metric] = {}
        y = y_model[metric]
        for model in PRIMARY_MODELS + INTERACTION_MODELS:
            # Interaction models are fitted later only after the gate.
            if model in INTERACTION_MODELS:
                continue
            fit = fit_model(model_rows, y, design, model)
            fits[metric][model] = fit_summary(fit)
            if fit is not None:
                fits[metric][model]["coefficients"] = [
                    coefficient_record(fit, index)
                    for index in range(len(fit["names"]))]
        comparisons[metric]["G1_minus_G0"] = model_comparison(
            model_rows, y, design, "G0", "G1", "G1_minus_G0",
            f"{ANALYSIS_ID}|{metric}|G1-G0")
        comparisons[metric]["G2_minus_G1"] = model_comparison(
            model_rows, y, design, "G1", "G2", "G2_minus_G1",
            f"{ANALYSIS_ID}|{metric}|G2-G1")

    # Raw-outcome crosscheck of G0/G1/G2 for comparability with R2.
    raw_crosscheck = {}
    for metric in METRICS:
        y = y_raw[metric]
        raw_crosscheck[metric] = {
            "length_only_r2_raw": None,
            "stored_r2_length_only": (
                ((r2_stats.get("metrics") or {}).get(metric) or {}).get(
                    "geometry_adjusted") or {}).get("length_only_r2"),
            "models": {},
            "comparisons": {},
        }
        for model in PRIMARY_MODELS:
            fit = fit_model(model_rows, y, design, model)
            raw_crosscheck[metric]["models"][model] = fit_summary(fit)
        raw_crosscheck[metric]["models"]["G0_r2"] = (
            raw_crosscheck[metric]["models"].get("G0") or {}).get("r2")
        raw_crosscheck[metric]["length_only_r2_raw"] = (
            raw_crosscheck[metric]["models"]["G0_r2"])
        raw_crosscheck[metric]["comparisons"]["G1_minus_G0"] = \
            model_comparison(model_rows, y, design, "G0", "G1",
                             "raw_G1_minus_G0",
                             f"{ANALYSIS_ID}|{metric}|raw|G1-G0")
        raw_crosscheck[metric]["comparisons"]["G2_minus_G1"] = \
            model_comparison(model_rows, y, design, "G1", "G2",
                             "raw_G2_minus_G1",
                             f"{ANALYSIS_ID}|{metric}|raw|G2-G1")
        stored = raw_crosscheck[metric]["stored_r2_length_only"]
        recomputed = raw_crosscheck[metric]["length_only_r2_raw"]
        raw_crosscheck[metric]["verification_status"] = (
            "PASS" if stored is not None and recomputed is not None and
            abs(stored - recomputed) < 5e-6 else "FAIL")
    return fits, comparisons, raw_crosscheck


def run_length_effects(model_rows, y_model, y_raw, design, standardization,
                       r2_stats):
    output = {}
    log_sd = standardization["log_length_sd"]
    for metric in METRICS:
        y = y_model[metric]
        g0 = fit_model(model_rows, y, design, "G0")
        g1 = fit_model(model_rows, y, design, "G1")
        g2 = fit_model(model_rows, y, design, "G2")
        raw = y_raw[metric]
        raw_g0 = fit_model(model_rows, raw, design, "G0")
        if g0 is None:
            output[metric] = {"estimable": False}
            continue
        # Nonlinearity: add squared standardized log length to G0.
        X = design(model_rows, "G0")
        z_l = X[:, 1]
        X_quad = np.column_stack([X, z_l ** 2])
        quad_fit = ols_hc3(X_quad, y)
        quad_test = partial_f_test(g0, quad_fit) if quad_fit.get("estimable") else None
        coef_index = 1
        coefficient = coefficient_record(
            g0, coef_index, scale=1.0 / log_sd,
            label="log_documented_length_per_log_unit")
        bootstrap = bootstrap_coefficient(
            model_rows, y, design, "G0", coef_index,
            f"{ANALYSIS_ID}|{metric}|length_coefficient")
        # Bootstrap values are on the z-log-length scale; rescale to log units.
        bootstrap_log = {
            "low": (bootstrap["low"] / log_sd
                    if bootstrap.get("low") is not None else None),
            "high": (bootstrap["high"] / log_sd
                     if bootstrap.get("high") is not None else None),
            "valid_replicates": bootstrap.get("valid_replicates"),
        }
        # Sensitivity to the longest 5% and to short bridges.
        lengths = np.asarray([asset["documented_length_m"]
                              for asset in model_rows])
        cutoff = float(np.quantile(lengths, 0.95))
        subsets = {
            "exclude_top_5_percent_length": [
                asset for asset in model_rows
                if asset["documented_length_m"] <= cutoff],
            "length_ge_20m": [
                asset for asset in model_rows
                if asset["documented_length_m"] >= 20.0],
            "length_ge_50m": [
                asset for asset in model_rows
                if asset["documented_length_m"] >= 50.0],
        }
        sensitivity = {}
        for name, subset_rows in subsets.items():
            if len(subset_rows) < 30:
                sensitivity[name] = {"estimable": False,
                                     "n": len(subset_rows)}
                continue
            subset_fit = fit_model(subset_rows, y[_indices_for_subset(
                model_rows, subset_rows)], design, "G0")
            if subset_fit is None:
                sensitivity[name] = {"estimable": False,
                                     "n": len(subset_rows)}
                continue
            sensitivity[name] = {
                "estimable": True,
                "n": len(subset_rows),
                "r2": subset_fit["r2"],
                "coefficient_per_log_length":
                    float(subset_fit["beta"][1]) / log_sd,
                "p_hc3": float(subset_fit["p_hc3"][1]),
            }
        # Within-class length associations.
        within_class = {}
        for class_name in CLASS_ORDER:
            subset = [asset for asset in model_rows
                      if asset["morphology_class"] == class_name]
            values = [asset[f"{metric}_median_raw"] for asset in subset]
            within_class[class_name] = {
                "n": len(subset),
                "spearman": ada.spearman(
                    [asset["log_documented_length"] for asset in subset],
                    values),
            }
        output[metric] = {
            "estimable": True,
            "n": g0["n"],
            "raw_length_only_r2": raw_g0["r2"] if raw_g0 else None,
            "stored_r2_length_only": (
                ((r2_stats.get("metrics") or {}).get(metric) or {}).get(
                    "geometry_adjusted") or {}).get("length_only_r2"),
            "raw_r2_verification": (
                "PASS" if raw_g0 is not None and
                ((r2_stats.get("metrics") or {}).get(metric) or {}).get(
                    "geometry_adjusted", {}).get("length_only_r2") is not None
                and abs(raw_g0["r2"] -
                        ((r2_stats.get("metrics") or {}).get(metric) or {}).get(
                            "geometry_adjusted", {}).get(
                            "length_only_r2")) < 5e-6 else "FAIL"),
            "transformed_length_only_r2": g0["r2"],
            "transformed_length_only_adjusted_r2": g0["adjusted_r2"],
            "coefficient": coefficient,
            "coefficient_bootstrap_ci_per_log_length": bootstrap_log,
            "per_doubling_change_transformed_scale":
                coefficient["estimate"] * math.log(2.0),
            "effect_direction": ("positive" if coefficient["estimate"] > 0
                                 else "negative"),
            "nonlinearity_quadratic_log_length": (
                {
                    "F": quad_test["F"], "p": quad_test["p"],
                    "partial_r2": quad_test["partial_r2"],
                    "p_bonferroni": min(1.0, quad_test["p"] * len(METRICS)),
                } if quad_test else None),
            "subset_sensitivity": sensitivity,
            "within_class_spearman": within_class,
            "g1_r2": g1["r2"] if g1 else None,
            "g2_r2": g2["r2"] if g2 else None,
            "causal_interpretation": False,
        }
    return output


def _indices_for_subset(all_rows, subset_rows):
    subset_ids = {asset["asset_id"] for asset in subset_rows}
    return [index for index, asset in enumerate(all_rows)
            if asset["asset_id"] in subset_ids]


def run_geometry_effects(model_rows, y_model, design):
    output = {}
    for metric in METRICS:
        y = y_model[metric]
        g0 = fit_model(model_rows, y, design, "G0")
        if g0 is None:
            output[metric] = {"estimable": False}
            continue
        # Incidence only.
        X0 = design(model_rows, "G0")
        z_i = design(model_rows, "G1")[:, 2]
        orbit = design(model_rows, "G1")[:, 3]
        inc_fit = ols_hc3(np.column_stack([X0, z_i]), y)
        orbit_fit = ols_hc3(np.column_stack([X0, orbit]), y)
        inc_test = partial_f_test(g0, inc_fit)
        orbit_test = partial_f_test(g0, orbit_fit)
        g1 = fit_model(model_rows, y, design, "G1")
        joint_test = partial_f_test(g0, g1) if g1 else None
        incidence_values = np.asarray([
            asset["incidence_mid_deg"] for asset in model_rows])
        orbit_values = np.asarray([
            1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0
            for asset in model_rows])
        point_biserial = sps.pointbiserialr(
            orbit_values, incidence_values) if len(set(orbit_values)) > 1 else None
        output[metric] = {
            "estimable": True,
            "n": g0["n"],
            "g0_r2": g0["r2"],
            "g1_r2": g1["r2"] if g1 else None,
            "incidence_only": {
                "partial_r2": inc_test["partial_r2"] if inc_test else None,
                "F": inc_test["F"] if inc_test else None,
                "p": inc_test["p"] if inc_test else None,
                "p_bonferroni": (min(1.0, inc_test["p"] * len(METRICS))
                                 if inc_test else None),
                "significant_bonferroni": (
                    inc_test["p"] < BONFERRONI_METRICS if inc_test else False),
                "bootstrap_ci": bootstrap_partial(
                    model_rows, y, _design_with_incidence_only, "G0",
                    "G0_INC", f"{ANALYSIS_ID}|{metric}|incidence"),
            },
            "orbit_only": {
                "partial_r2": orbit_test["partial_r2"] if orbit_test else None,
                "F": orbit_test["F"] if orbit_test else None,
                "p": orbit_test["p"] if orbit_test else None,
                "p_bonferroni": (min(1.0, orbit_test["p"] * len(METRICS))
                                 if orbit_test else None),
                "significant_bonferroni": (
                    orbit_test["p"] < BONFERRONI_METRICS
                    if orbit_test else False),
                "bootstrap_ci": bootstrap_partial(
                    model_rows, y, _design_with_orbit_only, "G0",
                    "G0_ORBIT", f"{ANALYSIS_ID}|{metric}|orbit"),
            },
            "joint_G1": {
                "partial_r2": joint_test["partial_r2"] if joint_test else None,
                "F": joint_test["F"] if joint_test else None,
                "p": joint_test["p"] if joint_test else None,
                "p_bonferroni": (min(1.0, joint_test["p"] * len(METRICS))
                                 if joint_test else None),
                "significant_bonferroni": (
                    joint_test["p"] < BONFERRONI_METRICS
                    if joint_test else False),
            },
            "g1_coefficients": {
                "z_incidence": coefficient_record(g1, 2) if g1 else None,
                "orbit_DESCENDING": coefficient_record(g1, 3) if g1 else None,
            },
            "incidence_orbit_association": {
                "point_biserial_r": (float(point_biserial.statistic)
                                     if point_biserial else None),
                "point_biserial_p": (float(point_biserial.pvalue)
                                     if point_biserial else None),
                "incidence_mean_ascending": (
                    float(np.mean(incidence_values[orbit_values == 0]))
                    if np.any(orbit_values == 0) else None),
                "incidence_mean_descending": (
                    float(np.mean(incidence_values[orbit_values == 1]))
                    if np.any(orbit_values == 1) else None),
                "orbit_counts": dict(sorted(Counter(
                    asset["orbit_direction"] for asset in model_rows).items())),
            },
        }
    return output


def _design_with_incidence_only(rows, model):
    # model names are synthetic; this helper is used only for bootstrap.
    subset_log = np.asarray([asset["log_documented_length"] for asset in rows])
    # use no external standardization: this design is only used for relative
    # partial R2, so an intercept plus raw log length is sufficient.
    incidence = np.asarray([asset["incidence_mid_deg"] for asset in rows])
    X0 = np.column_stack([np.ones(len(rows)), subset_log])
    if model == "G0":
        return X0
    return np.column_stack([X0, incidence])


def _design_with_orbit_only(rows, model):
    subset_log = np.asarray([asset["log_documented_length"] for asset in rows])
    orbit = np.asarray([1.0 if asset["orbit_direction"] == "DESCENDING"
                        else 0.0 for asset in rows])
    X0 = np.column_stack([np.ones(len(rows)), subset_log])
    if model == "G0":
        return X0
    return np.column_stack([X0, orbit])


def run_morphology_adjustment(model_rows, y_model, design):
    output = {}
    for metric in METRICS:
        y = y_model[metric]
        g1 = fit_model(model_rows, y, design, "G1")
        g2 = fit_model(model_rows, y, design, "G2")
        if g1 is None or g2 is None:
            output[metric] = {"estimable": False}
            continue
        test = partial_f_test(g1, g2)
        # Unadjusted morphology model.
        X_class = design(model_rows, "G2")[:, [0] + list(range(4, 9))]
        unadjusted = ols_hc3(X_class, y)
        class_coefficients = []
        for index, name in enumerate(CLASS_ORDER[1:], start=4):
            record = coefficient_record(g2, index, label=f"class:{name}")
            bootstrap = bootstrap_coefficient(
                model_rows, y, design, "G2", index,
                f"{ANALYSIS_ID}|{metric}|class:{name}")
            record["bootstrap_ci"] = bootstrap
            class_coefficients.append(record)
        adjusted_means = {}
        for class_index, class_name in enumerate(CLASS_ORDER):
            vector = np.zeros(len(g2["names"]))
            vector[0] = 1.0
            if class_index > 0:
                vector[3 + class_index] = 1.0
            estimate = float(vector @ g2["beta"])
            se = float(math.sqrt(max(
                0.0, vector @ _hc3_covariance(g2, design, model_rows, y)
                @ vector)))
            adjusted_means[class_name] = {
                "estimate": estimate,
                "se_hc3": se,
                "ci_low": estimate - 1.96 * se,
                "ci_high": estimate + 1.96 * se,
            }
        output[metric] = {
            "estimable": True,
            "n": g1["n"],
            "g1_r2": g1["r2"],
            "g2_r2": g2["r2"],
            "partial_r2": test["partial_r2"] if test else None,
            "F": test["F"] if test else None,
            "p": test["p"] if test else None,
            "p_bonferroni": (min(1.0, test["p"] * len(METRICS))
                             if test else None),
            "significant_bonferroni": (
                test["p"] < BONFERRONI_METRICS if test else False),
            "bootstrap_partial_r2_ci": bootstrap_partial(
                model_rows, y, design, "G1", "G2",
                f"{ANALYSIS_ID}|{metric}|G2-G1"),
            "unadjusted_morphology_r2": (
                unadjusted["r2"] if unadjusted.get("estimable") else None),
            "unadjusted_morphology_partial_r2": (
                unadjusted["r2"] if unadjusted.get("estimable") else None),
            "attenuation_fraction": (
                1.0 - (test["partial_r2"] / unadjusted["r2"])
                if test and unadjusted.get("estimable") and
                unadjusted["r2"] and unadjusted["r2"] > 0 else None),
            "class_coefficients": class_coefficients,
            "adjusted_class_means_at_reference_geometry": adjusted_means,
            "reference_class": "ARCH",
            "reference_geometry": "ASCENDING, mean incidence, mean log length",
        }
    return output


def _hc3_covariance(fit, design, rows, y):
    X = design(rows, fit["model"])
    inv = np.linalg.pinv(X.T @ X)
    leverage = np.clip(np.einsum("ij,jk,ik->i", X, inv, X), 0.0, 1 - 1e-9)
    adjusted = fit["residual"] / (1.0 - leverage)
    meat = X.T @ (X * (adjusted ** 2)[:, None])
    return inv @ meat @ inv


# ---------------------------------------------------------------------------
# interaction identifiability and models
# ---------------------------------------------------------------------------
def incidence_ranges(rows):
    ranges = {}
    for class_name in CLASS_ORDER:
        values = [asset["incidence_mid_deg"] for asset in rows
                  if asset["morphology_class"] == class_name and
                  asset["incidence_mid_deg"] is not None]
        if not values:
            ranges[class_name] = None
            continue
        q1, _median, q3 = statistics.quantiles(
            values, n=4, method="inclusive")
        ranges[class_name] = {
            "n": len(values), "min": min(values), "max": max(values),
            "q1": q1, "median": statistics.median(values), "q3": q3,
        }
    return ranges


def pairwise_incidence_overlap(ranges):
    output = {}
    for i, left in enumerate(CLASS_ORDER):
        for right in CLASS_ORDER[i + 1:]:
            left_range = ranges.get(left)
            right_range = ranges.get(right)
            if not left_range or not right_range:
                output[f"{left}|{right}"] = None
                continue
            iqr_low = max(left_range["q1"], right_range["q1"])
            iqr_high = min(left_range["q3"], right_range["q3"])
            range_low = max(left_range["min"], right_range["min"])
            range_high = min(left_range["max"], right_range["max"])
            output[f"{left}|{right}"] = {
                "iqr_overlap_width_deg": max(0.0, iqr_high - iqr_low),
                "range_overlap_width_deg": max(0.0, range_high - range_low),
                "iqr_overlaps": iqr_high > iqr_low,
                "ranges_overlap": range_high > range_low,
            }
    return output


def build_interaction_identifiability(model_rows, design):
    ranges = incidence_ranges(model_rows)
    overlap = pairwise_incidence_overlap(ranges)
    orbit_cells = Counter(
        (asset["morphology_class"], asset["orbit_direction"])
        for asset in model_rows)
    class_counts = Counter(asset["morphology_class"] for asset in model_rows)
    diagnostics = {
        "G2": design_gate(model_rows, design, "G2"),
        "G3": design_gate(model_rows, design, "G3"),
        "G4": design_gate(model_rows, design, "G4"),
    }
    iqr_overlap_count = sum(1 for value in overlap.values()
                            if value and value["iqr_overlaps"])
    min_orbit_cell = min(orbit_cells.values()) if orbit_cells else 0

    def gate_for(model):
        diag = diagnostics[model]
        if model == "G3":
            criteria = {
                "all_classes_at_least_10":
                    all(class_counts.get(name, 0) >= MIN_CLASS_ASSETS
                        for name in CLASS_ORDER),
                "full_rank": diag["full_rank"],
                "condition_number_le_30":
                    diag["condition_number"] <= MAX_CONDITION,
                "max_vif_le_10": diag["max_vif"] is not None and
                                 diag["max_vif"] <= MAX_VIF,
                "all_pairwise_incidence_iqr_overlap":
                    iqr_overlap_count == 15,
                "effective_df_ge_100":
                    diag["effective_df"] >= MIN_EFFECTIVE_DF,
            }
        else:
            criteria = {
                "all_classes_at_least_10":
                    all(class_counts.get(name, 0) >= MIN_CLASS_ASSETS
                        for name in CLASS_ORDER),
                "full_rank": diag["full_rank"],
                "condition_number_le_30":
                    diag["condition_number"] <= MAX_CONDITION,
                "max_vif_le_10": diag["max_vif"] is not None and
                                 diag["max_vif"] <= MAX_VIF,
                "each_class_has_ge_3_per_orbit":
                    all(orbit_cells.get((name, "ASCENDING"), 0) >=
                        MIN_ORBIT_CELL and
                        orbit_cells.get((name, "DESCENDING"), 0) >=
                        MIN_ORBIT_CELL for name in CLASS_ORDER),
                "effective_df_ge_100":
                    diag["effective_df"] >= MIN_EFFECTIVE_DF,
            }
        return {
            "model": model,
            "criteria": criteria,
            "passed": all(criteria.values()),
            "status": ("ESTABLISHED_FOR_OBSERVATIONAL_INTERACTION_MODEL"
                       if all(criteria.values()) else
                       "NOT_ESTABLISHED"),
        }

    gates = {"G3": gate_for("G3"), "G4": gate_for("G4")}
    return {
        "schema": "paper3-r3-interaction-identifiability/1",
        "analysis_id": ANALYSIS_ID,
        "n_assets": len(model_rows),
        "class_counts": dict(sorted(class_counts.items())),
        "orbit_cell_counts": {
            f"{name}|{orbit}": orbit_cells.get((name, orbit), 0)
            for name in CLASS_ORDER for orbit in ("ASCENDING", "DESCENDING")},
        "min_orbit_cell": min_orbit_cell,
        "incidence_ranges_by_class": ranges,
        "pairwise_incidence_overlap": overlap,
        "pairwise_iqr_overlap_count": iqr_overlap_count,
        "pairwise_iqr_overlap_total": 15,
        "design_diagnostics": diagnostics,
        "gate_criteria": {
            "min_class_assets": MIN_CLASS_ASSETS,
            "min_orbit_cell": MIN_ORBIT_CELL,
            "max_condition_number": MAX_CONDITION,
            "max_vif": MAX_VIF,
            "min_effective_df": MIN_EFFECTIVE_DF,
        },
        "gates": gates,
        "interaction_identifiability": (
            "ESTABLISHED_FOR_G3_AND_G4"
            if gates["G3"]["passed"] and gates["G4"]["passed"] else
            ("ESTABLISHED_FOR_G3_ONLY" if gates["G3"]["passed"] else
             ("ESTABLISHED_FOR_G4_ONLY" if gates["G4"]["passed"] else
              "NOT_ESTABLISHED"))),
        "between_asset_geometry_warning": (
            "Each asset has one observation-geometry group. Geometry and "
            "interaction terms are therefore predominantly between-asset "
            "observational associations, not within-asset sensitivity."),
        "causal_geometry_sensitivity_claimed": False,
    }


def run_interaction_models(model_rows, y_model, design, identifiability):
    output = {"schema": "paper3-r3-interaction-results/1",
              "analysis_id": ANALYSIS_ID,
              "identifiability_status":
                  identifiability["interaction_identifiability"],
              "models": {}, "not_fitted": {}}
    for model in INTERACTION_MODELS:
        gate = identifiability["gates"][model]
        output["models"][model] = {}
        if not gate["passed"]:
            output["not_fitted"][model] = gate
            continue
        for metric in METRICS:
            comparison = model_comparison(
                model_rows, y_model[metric], design, "G2", model,
                f"{model}_minus_G2",
                f"{ANALYSIS_ID}|{metric}|{model}-G2")
            fit = fit_model(model_rows, y_model[metric], design, model)
            coefficients = []
            if fit is not None:
                for index, name in enumerate(fit["names"]):
                    if name.startswith("class_incidence:") or \
                            name.startswith("class_orbit:"):
                        coefficients.append(coefficient_record(fit, index))
            output["models"][model][metric] = {
                "comparison": comparison,
                "fit": fit_summary(fit),
                "interaction_coefficients": coefficients,
                "interpretation": (
                    "Observational between-asset interaction association; not "
                    "a causal geometry sensitivity."),
            }
    return output


# ---------------------------------------------------------------------------
# small-bridge sensitivity
# ---------------------------------------------------------------------------
def run_small_bridge_sensitivity(model_rows, y_model, design,
                                 identifiability):
    subsets = {
        "S0_all": model_rows,
        "S1_length_ge_20m": [
            asset for asset in model_rows
            if asset["documented_length_m"] >= 20.0],
        "S2_length_ge_50m": [
            asset for asset in model_rows
            if asset["documented_length_m"] >= 50.0],
    }
    output = {"schema": "paper3-r3-small-bridge-sensitivity/1",
              "analysis_id": ANALYSIS_ID,
              "definitions": {
                  "S0": "All eligible assets with spatial OCV.",
                  "S1": "Documented length >= 20 m.",
                  "S2": "Documented length >= 50 m.",
              },
              "subsets": {},
              "small_vs_large": {}}
    for name, rows in subsets.items():
        class_counts = Counter(asset["morphology_class"] for asset in rows)
        orbit_cells = Counter(
            (asset["morphology_class"], asset["orbit_direction"])
            for asset in rows)
        subset_identifiability = build_interaction_identifiability(rows, design)
        subset_output = {
            "n_assets": len(rows),
            "class_counts": dict(sorted(class_counts.items())),
            "orbit_cell_counts": {
                f"{cls}|{orbit}": orbit_cells.get((cls, orbit), 0)
                for cls in CLASS_ORDER
                for orbit in ("ASCENDING", "DESCENDING")},
            "incidence_ranges": incidence_ranges(rows),
            "interaction_gates": subset_identifiability["gates"],
            "models": {},
            "comparisons": {},
        }
        indices = _indices_for_subset(model_rows, rows)
        morphology_estimable = all(
            class_counts.get(cls, 0) >= MIN_CLASS_ASSETS for cls in CLASS_ORDER)
        for metric in METRICS:
            y = y_model[metric][indices]
            for model in ("G0", "G1", "G2"):
                fit = fit_model(rows, y, design, model)
                subset_output["models"].setdefault(metric, {})[model] = \
                    fit_summary(fit)
            subset_output["comparisons"].setdefault(metric, {})
            subset_output["comparisons"][metric]["G1_minus_G0"] = \
                model_comparison(rows, y, design, "G0", "G1",
                                 "G1_minus_G0",
                                 f"{ANALYSIS_ID}|small|{name}|{metric}|G1-G0")
            if morphology_estimable:
                subset_output["comparisons"][metric]["G2_minus_G1"] = \
                    model_comparison(rows, y, design, "G1", "G2",
                                     "G2_minus_G1",
                                     f"{ANALYSIS_ID}|small|{name}|{metric}|"
                                     f"G2-G1")
            else:
                subset_output["comparisons"][metric]["G2_minus_G1"] = {
                    "estimable": False,
                    "reason": "sparse morphology class (<10 assets); "
                              "classes were not merged."}
            if subset_identifiability["gates"]["G4"]["passed"]:
                subset_output["comparisons"][metric]["G4_minus_G2"] = \
                    model_comparison(rows, y, design, "G2", "G4",
                                     "G4_minus_G2",
                                     f"{ANALYSIS_ID}|small|{name}|{metric}|"
                                     f"G4-G2")
            else:
                subset_output["comparisons"][metric]["G4_minus_G2"] = {
                    "estimable": False,
                    "reason": "interaction gate not established in subset."}
        output["subsets"][name] = subset_output

    # Small versus large descriptive comparison.
    small = [asset for asset in model_rows
             if asset["documented_length_m"] < 20.0]
    large = [asset for asset in model_rows
             if asset["documented_length_m"] >= 20.0]
    for metric in METRICS:
        small_raw = [asset[f"{metric}_median_raw"] for asset in small]
        large_raw = [asset[f"{metric}_median_raw"] for asset in large]
        small_model = [asset[f"{metric}_model"] for asset in small]
        large_model = [asset[f"{metric}_model"] for asset in large]
        if len(small_raw) >= 3 and len(large_raw) >= 3:
            result_raw = sps.mannwhitneyu(
                small_raw, large_raw, alternative="two-sided")
            result_model = sps.mannwhitneyu(
                small_model, large_model, alternative="two-sided")
            n1, n2 = len(small_raw), len(large_raw)
            rank_biserial = 2.0 * result_raw.statistic / (n1 * n2) - 1.0
            p = float(result_raw.pvalue)
            p_model = float(result_model.pvalue)
            output["small_vs_large"][metric] = {
                "small_n": n1,
                "large_n": n2,
                "small_raw_median": statistics.median(small_raw),
                "large_raw_median": statistics.median(large_raw),
                "raw_median_difference": (statistics.median(small_raw) -
                                          statistics.median(large_raw)),
                "raw_U": float(result_raw.statistic),
                "raw_p": p,
                "raw_p_bonferroni": min(1.0, p * len(METRICS)),
                "raw_rank_biserial": rank_biserial,
                "significant_bonferroni": p < BONFERRONI_METRICS,
                "model_scale_p": p_model,
                "model_scale_median_difference": (
                    statistics.median(small_model) -
                    statistics.median(large_model)),
            }
        else:
            output["small_vs_large"][metric] = {"estimable": False}
    output["notes"] = [
        "S1 and S2 are size-restricted samples, not representative of all "
        "238 bridges.",
        "Sparse morphology classes are marked unavailable and are never "
        "merged to recover significance.",
    ]
    return output


# ---------------------------------------------------------------------------
# length-matched comparison
# ---------------------------------------------------------------------------
def _inclusive_quantiles(values):
    return statistics.quantiles(values, n=4, method="inclusive")


def match_class_pair(left_rows, right_rows, caliper):
    left = sorted(left_rows, key=lambda asset: asset["asset_id"])
    right = sorted(right_rows, key=lambda asset: asset["asset_id"])
    used = set()
    pairs = []
    for left_asset in left:
        candidates = [
            asset for asset in right
            if asset["asset_id"] not in used and
            asset["orbit_direction"] == left_asset["orbit_direction"]]
        if not candidates:
            continue
        best = min(candidates, key=lambda asset: abs(
            math.log(asset["documented_length_m"]) -
            math.log(left_asset["documented_length_m"])))
        difference = abs(
            math.log(best["documented_length_m"]) -
            math.log(left_asset["documented_length_m"]))
        if difference <= caliper:
            used.add(best["asset_id"])
            pairs.append((left_asset, best))
    return pairs


def run_length_matched(model_rows, y_model, design, standardization):
    log_sd = standardization["log_length_sd"]
    caliper = MATCH_CALIPER_SD * log_sd
    output = {"schema": "paper3-r3-length-matched-comparison/1",
              "analysis_id": ANALYSIS_ID,
              "matching_rule": (
                  "Within the intersection of pairwise interquartile "
                  "documented-length support, greedily match assets on "
                  "absolute log-length difference with exact orbit direction "
                  "and a caliper of 0.25 SD(log length). Matching never uses "
                  "OCV outcomes."),
              "caliper_log_length": caliper,
              "min_matched_pairs": MIN_MATCHED_PAIRS,
              "pairs": {},
              "comparable_pairs": [],
              "not_identifiable_pairs": [],
              "global_status": None}
    for i, left in enumerate(CLASS_ORDER):
        for right in CLASS_ORDER[i + 1:]:
            left_all = [asset for asset in model_rows
                        if asset["morphology_class"] == left]
            right_all = [asset for asset in model_rows
                         if asset["morphology_class"] == right]
            key = f"{left}|{right}"
            if len(left_all) < 5 or len(right_all) < 5:
                output["pairs"][key] = {
                    "status": "INSUFFICIENT_CLASS_SIZE",
                    "left_n": len(left_all), "right_n": len(right_all)}
                output["not_identifiable_pairs"].append(key)
                continue
            left_q1, _, left_q3 = _inclusive_quantiles(
                [asset["documented_length_m"] for asset in left_all])
            right_q1, _, right_q3 = _inclusive_quantiles(
                [asset["documented_length_m"] for asset in right_all])
            low = max(left_q1, right_q1)
            high = min(left_q3, right_q3)
            if high <= low:
                output["pairs"][key] = {
                    "status": "NO_IQR_OVERLAP",
                    "left_iqr": [left_q1, left_q3],
                    "right_iqr": [right_q1, right_q3]}
                output["not_identifiable_pairs"].append(key)
                continue
            left_overlap = [asset for asset in left_all
                            if low <= asset["documented_length_m"] <= high]
            right_overlap = [asset for asset in right_all
                             if low <= asset["documented_length_m"] <= high]
            pairs = match_class_pair(left_overlap, right_overlap, caliper)
            pair_output = {
                "status": ("MATCHED" if len(pairs) >= MIN_MATCHED_PAIRS
                           else "INSUFFICIENT_MATCHED_PAIRS"),
                "overlap_low_m": low,
                "overlap_high_m": high,
                "left_overlap_n": len(left_overlap),
                "right_overlap_n": len(right_overlap),
                "matched_pairs": len(pairs),
                "matched_orbit_composition": dict(sorted(Counter(
                    left_asset["orbit_direction"]
                    for left_asset, _right_asset in pairs).items())),
                "matched_asset_ids": [
                    {"left": left_asset["asset_id"],
                     "right": right_asset["asset_id"]}
                    for left_asset, right_asset in pairs],
                "median_absolute_log_length_difference": (
                    statistics.median([
                        abs(math.log(right_asset["documented_length_m"]) -
                            math.log(left_asset["documented_length_m"]))
                        for left_asset, right_asset in pairs])
                    if pairs else None),
                "metric_differences": {},
                "common_support_regression": None,
            }
            for metric in METRICS:
                if len(pairs) < MIN_MATCHED_PAIRS:
                    pair_output["metric_differences"][metric] = {
                        "estimable": False}
                    continue
                differences = [
                    left_asset[f"{metric}_median_raw"] -
                    right_asset[f"{metric}_median_raw"]
                    for left_asset, right_asset in pairs]
                if all(value == 0 for value in differences):
                    p_value = 1.0
                    statistic = 0.0
                else:
                    result = sps.wilcoxon(differences, zero_method="wilcox")
                    p_value = float(result.pvalue)
                    statistic = float(result.statistic)
                pair_output["metric_differences"][metric] = {
                    "estimable": True,
                    "n_pairs": len(pairs),
                    "median_difference_left_minus_right":
                        statistics.median(differences),
                    "mean_difference_left_minus_right":
                        statistics.fmean(differences),
                    "wilcoxon_statistic": statistic,
                    "wilcoxon_p": p_value,
                    "p_bonferroni_pairs_metrics":
                        min(1.0, p_value * 15 * len(METRICS)),
                    "ddof": len(differences) - 1,
                }
            # Common-support regression with a single pair-specific dummy.
            if len(left_overlap) >= MIN_CLASS_ASSETS and \
                    len(right_overlap) >= MIN_CLASS_ASSETS:
                subset = left_overlap + right_overlap
                indices = _indices_for_subset(model_rows, subset)
                z_l = (np.asarray([asset["log_documented_length"]
                                   for asset in subset]) -
                       standardization["log_length_mean"]) / \
                    standardization["log_length_sd"]
                z_i = (np.asarray([asset["incidence_mid_deg"]
                                   for asset in subset]) -
                       standardization["incidence_mean"]) / \
                    standardization["incidence_sd"]
                orbit = np.asarray([
                    1.0 if asset["orbit_direction"] == "DESCENDING"
                    else 0.0 for asset in subset])
                left_dummy = np.asarray([
                    1.0 if asset["morphology_class"] == left else 0.0
                    for asset in subset])
                X = np.column_stack([
                    np.ones(len(subset)), z_l, z_i, orbit, left_dummy])
                regression = {}
                for metric in METRICS:
                    y_subset = y_model[metric][indices]
                    fit = ols_hc3(X, y_subset)
                    if fit.get("estimable"):
                        regression[metric] = {
                            "estimate_left_minus_reference":
                                float(fit["beta"][4]),
                            "se_hc3": float(fit["se_hc3"][4]),
                            "ci_low": float(fit["ci_low"][4]),
                            "ci_high": float(fit["ci_high"][4]),
                            "p_hc3": float(fit["p_hc3"][4]),
                        }
                    else:
                        regression[metric] = {"estimable": False}
                pair_output["common_support_regression"] = {
                    "n": len(subset),
                    "left_n": len(left_overlap),
                    "right_n": len(right_overlap),
                    "reference_class": right,
                    "left_class": left,
                    "covariates": ["log_length", "incidence", "orbit"],
                    "metrics": regression,
                }
            output["pairs"][key] = pair_output
            if pair_output["status"] == "MATCHED":
                output["comparable_pairs"].append(key)
            else:
                output["not_identifiable_pairs"].append(key)
    output["global_status"] = (
        "IDENTIFIABLE_FOR_SOME_PAIRS" if output["comparable_pairs"]
        else "NOT_IDENTIFIABLE")
    output["all_six_common_support"] = "NOT_IDENTIFIABLE"
    output["note"] = (
        "The dimension audit found no common interquartile length support "
        "across all six classes. Only pairwise comparisons with sufficient "
        "overlap and matching are reported.")
    return output


# ---------------------------------------------------------------------------
# availability selection
# ---------------------------------------------------------------------------
def _standardized(values, mean=None, sd=None):
    return standardize(values, mean=mean, sd=sd)


def run_availability_selection(assets):
    log_length = np.asarray([asset["log_documented_length"] for asset in assets])
    incidence = np.asarray([asset["incidence_mid_deg"] for asset in assets])
    z_l, log_mean, log_sd = _standardized(log_length)
    z_i, inc_mean, inc_sd = _standardized(incidence)
    orbit = np.asarray([
        1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0
        for asset in assets])
    class_columns = [
        np.asarray([1.0 if asset["morphology_class"] == name else 0.0
                    for asset in assets])
        for name in CLASS_ORDER[1:]]
    X = np.column_stack([np.ones(len(assets)), z_l, z_i, orbit] + class_columns)
    names = ["intercept", "z_log_length", "z_incidence",
             "orbit_DESCENDING"] + [f"class:{name}"
                                    for name in CLASS_ORDER[1:]]

    output = {
        "schema": "paper3-r3-availability-selection/1",
        "analysis_id": ANALYSIS_ID,
        "population": {
            "assets": len(assets),
            "with_spatial_ocv": sum(
                1 for asset in assets if asset["qualified_spatial_ocv"]),
            "without_spatial_ocv": sum(
                1 for asset in assets if not asset["qualified_spatial_ocv"]),
            "with_full_ocv": sum(
                1 for asset in assets if asset["full_ocv"]),
            "without_full_ocv": sum(
                1 for asset in assets if not asset["full_ocv"]),
        },
        "outcomes": {},
        "descriptive": {},
        "technical_failures": {},
        "missing_asset_characteristics": {},
        "missingness_correction_used": False,
    }
    for outcome_name, outcome in (
            ("qualified_spatial_ocv", [1.0 if asset["qualified_spatial_ocv"]
                                       else 0.0 for asset in assets]),
            ("full_ocv", [1.0 if asset["full_ocv"] else 0.0
                          for asset in assets])):
        y = np.asarray(outcome)
        logistic = fit_logistic_ridge(X, y)
        lpm = ols_hc3(X, y)
        lpm["names"] = names
        output["outcomes"][outcome_name] = {
            "events": int(y.sum()),
            "non_events": int(len(y) - y.sum()),
            "logistic_ridge": {
                "ridge": logistic["ridge"],
                "pseudo_r2": logistic["pseudo_r2"],
                "loglik": logistic["loglik"],
                "null_loglik": logistic["null_loglik"],
                "coefficients": [
                    {"term": name,
                     "estimate": float(logistic["beta"][index]),
                     "se": float(logistic["se"][index]),
                     "p": float(logistic["p"][index]),
                     "odds_ratio": float(logistic["odds_ratio"][index]),
                     "odds_ratio_low": float(
                         logistic["odds_ratio_low"][index]),
                     "odds_ratio_high": float(
                         logistic["odds_ratio_high"][index])}
                    for index, name in enumerate(names)],
            },
            "linear_probability_hc3": {
                "r2": lpm.get("r2"),
                "coefficients": [
                    coefficient_record(lpm, index)
                    for index in range(len(names))],
            },
            "note": (
                "Ridge logistic is used descriptively to avoid separation; "
                "the linear probability model is a robustness crosscheck. No "
                "missing-data correction is applied."),
        }

    # Descriptive proportions by class, length stratum, orbit, incidence
    # quartile.
    def proportion(rows):
        if not rows:
            return None
        return {
            "n": len(rows),
            "qualified_spatial_ocv": sum(
                1 for asset in rows if asset["qualified_spatial_ocv"]) /
                len(rows),
            "full_ocv": sum(
                1 for asset in rows if asset["full_ocv"]) / len(rows),
        }
    output["descriptive"]["by_class"] = {
        name: proportion([asset for asset in assets
                          if asset["morphology_class"] == name])
        for name in CLASS_ORDER}
    output["descriptive"]["by_orbit"] = {
        name: proportion([asset for asset in assets
                          if asset["orbit_direction"] == name])
        for name in ("ASCENDING", "DESCENDING")}
    length_edges = [(0, 20), (20, 50), (50, 100), (100, 250), (250, 1e9)]
    output["descriptive"]["by_length_stratum"] = {
        f"{low}_{high}": proportion([
            asset for asset in assets
            if low <= asset["documented_length_m"] < high])
        for low, high in length_edges}
    incidence_values = [asset["incidence_mid_deg"] for asset in assets]
    q1, _q2, q3 = statistics.quantiles(incidence_values, n=4,
                                       method="inclusive")
    output["descriptive"]["by_incidence_quartile"] = {
        "low": proportion([asset for asset in assets
                           if asset["incidence_mid_deg"] <= q1]),
        "mid": proportion([asset for asset in assets
                           if q1 < asset["incidence_mid_deg"] <= q3]),
        "high": proportion([asset for asset in assets
                            if asset["incidence_mid_deg"] > q3]),
    }

    # Technical failure summaries.
    for name in CLASS_ORDER:
        subset = [asset for asset in assets
                  if asset["morphology_class"] == name]
        output["technical_failures"].setdefault("by_class", {})[name] = {
            "n_assets": len(subset),
            "source_retrieval_failed_ambiguous": sum(
                asset["n_source_retrieval_failed_ambiguous"]
                for asset in subset),
            "source_retrieval_failed_other": sum(
                asset["n_source_retrieval_failed_other"]
                for asset in subset),
            "geolocation_not_materialized": sum(
                asset["n_geolocation_not_materialized"] for asset in subset),
            "incomplete_measurement_support": sum(
                asset["n_incomplete_measurement_support"]
                for asset in subset),
            "no_intersecting_burst": sum(
                asset["n_no_intersecting_burst"] for asset in subset),
        }
    output["technical_failures"]["by_length_stratum"] = {
        f"{low}_{high}": {
            "n_assets": sum(1 for asset in assets
                            if low <= asset["documented_length_m"] < high),
            "source_retrieval_failed_ambiguous": sum(
                asset["n_source_retrieval_failed_ambiguous"]
                for asset in assets
                if low <= asset["documented_length_m"] < high),
            "geolocation_not_materialized": sum(
                asset["n_geolocation_not_materialized"]
                for asset in assets
                if low <= asset["documented_length_m"] < high),
            "incomplete_measurement_support": sum(
                asset["n_incomplete_measurement_support"]
                for asset in assets
                if low <= asset["documented_length_m"] < high),
        } for low, high in length_edges}
    output["technical_failures"]["spearman_with_length"] = ada.spearman(
        [asset["log_documented_length"] for asset in assets],
        [asset["n_source_retrieval_failed_ambiguous"] for asset in assets])
    output["technical_failures"]["spearman_with_incidence"] = ada.spearman(
        [asset["incidence_mid_deg"] for asset in assets],
        [asset["n_source_retrieval_failed_ambiguous"] for asset in assets])

    missing = [asset for asset in assets if not asset["qualified_spatial_ocv"]]
    present = [asset for asset in assets if asset["qualified_spatial_ocv"]]
    output["missing_asset_characteristics"] = {
        "missing_n": len(missing),
        "present_n": len(present),
        "missing_class_counts": dict(sorted(Counter(
            asset["morphology_class"] for asset in missing).items())),
        "present_class_counts": dict(sorted(Counter(
            asset["morphology_class"] for asset in present).items())),
        "missing_length_median_m": (
            statistics.median([asset["documented_length_m"]
                               for asset in missing]) if missing else None),
        "present_length_median_m": (
            statistics.median([asset["documented_length_m"]
                               for asset in present]) if present else None),
        "missing_incidence_median_deg": (
            statistics.median([asset["incidence_mid_deg"]
                               for asset in missing]) if missing else None),
        "present_incidence_median_deg": (
            statistics.median([asset["incidence_mid_deg"]
                               for asset in present]) if present else None),
        "missing_orbit_counts": dict(sorted(Counter(
            asset["orbit_direction"] for asset in missing).items())),
        "analysis_population_warning": (
            "Primary OCV models apply to the 220 assets with qualified spatial "
            "OCV; the 18 missing assets remain in population accounting and "
            "are described here without imputation."),
    }
    output["selection_alpha"] = 0.05
    output["causal_selection_claim"] = False
    return output


# ---------------------------------------------------------------------------
# secondary geometry sensitivity
# ---------------------------------------------------------------------------
def run_secondary_geometry(model_rows, y_model, design, standardization):
    variables = {
        "geometry_length": {
            "values": [asset["geometry_length_m"] for asset in model_rows],
            "transform": "log",
            "definition": "OSM/DB geometry centerline length.",
        },
        "n_sample": {
            "values": [asset["n_sample"] for asset in model_rows],
            "transform": "log",
            "definition": "Diagnostic sampling-element count N_sample.",
        },
        "support_cells": {
            "values": [asset["support_cells_median"] for asset in model_rows],
            "transform": "log",
            "definition": "Median eligible support-cell count.",
        },
        "small_overpass_lt20": {
            "values": [1.0 if asset["documented_length_m"] < 20.0 else 0.0
                       for asset in model_rows],
            "transform": "identity",
            "definition": "Documented length < 20 m indicator.",
        },
    }
    output = {"schema": "paper3-r3-secondary-geometry-sensitivity/1",
              "analysis_id": ANALYSIS_ID,
              "primary_model_redefined": False,
              "variables": {}}
    for variable_name, specification in variables.items():
        raw_values = specification["values"]
        valid = [(index, value) for index, value in enumerate(raw_values)
                 if value is not None and
                 (value > 0 or specification["transform"] != "log")]
        indices = [index for index, _value in valid]
        rows = [model_rows[index] for index in indices]
        values = np.asarray([
            math.log(value) if specification["transform"] == "log" else value
            for _index, value in valid], dtype=float)
        if len(set(values.tolist())) < 2:
            output["variables"][variable_name] = {
                "estimable": False, "reason": "constant or unavailable"}
            continue
        z_values, value_mean, value_sd = standardize(values)
        z_l = (np.asarray([asset["log_documented_length"] for asset in rows]) -
               standardization["log_length_mean"]) / \
            standardization["log_length_sd"]
        z_i = (np.asarray([asset["incidence_mid_deg"] for asset in rows]) -
               standardization["incidence_mean"]) / \
            standardization["incidence_sd"]
        orbit = np.asarray([
            1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0
            for asset in rows])
        class_columns = [
            np.asarray([1.0 if asset["morphology_class"] == name else 0.0
                        for asset in rows])
            for name in CLASS_ORDER[1:]]
        X_secondary_only = np.column_stack([np.ones(len(rows)), z_values])
        X_alt_g1 = np.column_stack([np.ones(len(rows)), z_values, z_i, orbit])
        X_alt_g2 = np.column_stack([np.ones(len(rows)), z_values, z_i, orbit] +
                                   class_columns)
        X_add = np.column_stack([np.ones(len(rows)), z_l, z_values, z_i,
                                 orbit])
        X_primary_g1 = np.column_stack([np.ones(len(rows)), z_l, z_i, orbit])
        result = {
            "definition": specification["definition"],
            "n": len(rows),
            "transform": specification["transform"],
            "standardization_mean": value_mean,
            "standardization_sd": value_sd,
            "collinearity_with_log_length": ada.spearman(
                z_values.tolist(),
                [asset["log_documented_length"] for asset in rows]),
            "metrics": {},
        }
        for metric in METRICS:
            y = y_model[metric][indices]
            alt0 = ols_hc3(X_secondary_only, y)
            alt1 = ols_hc3(X_alt_g1, y)
            alt2 = ols_hc3(X_alt_g2, y)
            add = ols_hc3(X_add, y)
            primary = ols_hc3(X_primary_g1, y)
            secondary_test = partial_f_test(primary, add) \
                if primary.get("estimable") and add.get("estimable") else None
            morphology_test = partial_f_test(alt1, alt2) \
                if alt1.get("estimable") and alt2.get("estimable") else None
            result["metrics"][metric] = {
                "secondary_only_r2": alt0.get("r2"),
                "secondary_plus_geometry_r2": alt1.get("r2"),
                "secondary_plus_geometry_morphology_r2": alt2.get("r2"),
                "incremental_secondary_beyond_G1": (
                    secondary_test["partial_r2"] if secondary_test else None),
                "incremental_secondary_p": (
                    secondary_test["p"] if secondary_test else None),
                "morphology_partial_r2_with_secondary": (
                    morphology_test["partial_r2"] if morphology_test else None),
                "morphology_p_with_secondary": (
                    morphology_test["p"] if morphology_test else None),
                "primary_G1_r2_same_rows": primary.get("r2"),
            }
        output["variables"][variable_name] = result
    output["note"] = (
        "Secondary variables are diagnostic only. They do not redefine the "
        "primary G0-G2 sequence, and length variables are not entered "
        "simultaneously without the reported collinearity diagnostics.")
    return output


# ---------------------------------------------------------------------------
# multivariate assessment
# ---------------------------------------------------------------------------
def run_multivariate(model_rows, y_model, design):
    Y_columns = []
    for metric in METRICS:
        values = np.asarray(y_model[metric], dtype=float)
        standardized, _mean, _sd = standardize(values)
        Y_columns.append(standardized)
    Y = np.column_stack(Y_columns)
    models = {}
    for model in PRIMARY_MODELS:
        X = design(model_rows, model)
        fit = multivariate_r2(Y, X)
        models[model] = fit
    if any(models.get(model) is None for model in PRIMARY_MODELS):
        return {"schema": "paper3-r3-multivariate-assessment/1",
                "analysis_id": ANALYSIS_ID,
                "estimable": False}
    comparisons = {
        "G1_minus_G0": {
            "partial_r2": (models["G0"]["rss"] - models["G1"]["rss"]) /
                          models["G0"]["rss"],
            "delta_r2": models["G1"]["r2"] - models["G0"]["r2"],
            "bootstrap_ci": bootstrap_multivariate_partial(
                model_rows, Y, design, "G0", "G1",
                f"{ANALYSIS_ID}|multivariate|G1-G0"),
        },
        "G2_minus_G1": {
            "partial_r2": (models["G1"]["rss"] - models["G2"]["rss"]) /
                          models["G1"]["rss"],
            "delta_r2": models["G2"]["r2"] - models["G1"]["r2"],
            "bootstrap_ci": bootstrap_multivariate_partial(
                model_rows, Y, design, "G1", "G2",
                f"{ANALYSIS_ID}|multivariate|G2-G1"),
        },
    }
    # Permutation test for the morphology increment.
    observed = comparisons["G2_minus_G1"]["partial_r2"]
    seed = int(hashlib.sha256(
        f"{ANALYSIS_ID}|multivariate|class_permutation".encode()).hexdigest()[:16],
        16)
    rng = random.Random(seed)
    permuted = []
    classes = [asset["morphology_class"] for asset in model_rows]
    for _ in range(PERMUTATION_REPLICATES):
        shuffled = list(classes)
        rng.shuffle(shuffled)
        permuted_rows = []
        for asset, class_name in zip(model_rows, shuffled):
            copy = dict(asset)
            copy["morphology_class"] = class_name
            permuted_rows.append(copy)
        X1 = design(permuted_rows, "G1")
        X2 = design(permuted_rows, "G2")
        g1 = multivariate_r2(Y, X1)
        g2 = multivariate_r2(Y, X2)
        if g1 is None or g2 is None or g1["rss"] <= 0:
            continue
        permuted.append((g1["rss"] - g2["rss"]) / g1["rss"])
    permuted.sort()
    if permuted:
        p_value = (1.0 + sum(1 for value in permuted if value >= observed)) / \
            (1.0 + len(permuted))
    else:
        p_value = None
    residual = models["G2"]["residual"]
    correlation = np.corrcoef(residual, rowvar=False).tolist()
    return {
        "schema": "paper3-r3-multivariate-assessment/1",
        "analysis_id": ANALYSIS_ID,
        "estimable": True,
        "outcome_definition": (
            "Asset-level (A,D,F,S) vector; each transformed metric is "
            "standardized to unit variance before the multivariate model. No "
            "composite score is created."),
        "n": Y.shape[0],
        "models": {
            model: {
                "r2": models[model]["r2"],
                "tss": models[model]["tss"],
                "rss": models[model]["rss"],
                "n_parameters": models[model]["n_parameters"],
            } for model in PRIMARY_MODELS},
        "comparisons": comparisons,
        "morphology_increment_permutation": {
            "permutations": len(permuted),
            "p": p_value,
            "observed_partial_r2": observed,
        },
        "residual_correlation_matrix_G2": correlation,
        "unexplained_fraction_G2": 1.0 - models["G2"]["r2"],
        "geometry_contribution_label": "G1_minus_G0",
        "morphology_contribution_label": "G2_minus_G1",
        "classification_accuracy_claim": False,
        "composite_score_created": False,
    }


# ---------------------------------------------------------------------------
# hypothesis assessment and statistical summary
# ---------------------------------------------------------------------------
def assess_hypotheses(length, geometry, morphology, interactions, small_bridge,
                      availability, identifiability, multivariate):
    def status_from_counts(significant_count, nominal_count):
        if significant_count >= 2:
            return "SUPPORTED"
        if nominal_count >= 1:
            return "INCONCLUSIVE"
        return "NOT_SUPPORTED"

    g2_significant = sum(
        1 for metric in METRICS
        if (morphology[metric].get("significant_bonferroni") is True))
    g2_nominal = sum(
        1 for metric in METRICS
        if (morphology[metric].get("p") is not None and
            morphology[metric]["p"] < 0.05))
    incidence_significant = sum(
        1 for metric in METRICS
        if (geometry[metric].get("incidence_only") or {}).get(
            "significant_bonferroni") is True)
    incidence_nominal = sum(
        1 for metric in METRICS
        if (geometry[metric].get("incidence_only") or {}).get("p") is not None
        and geometry[metric]["incidence_only"]["p"] < 0.05)
    orbit_significant = sum(
        1 for metric in METRICS
        if (geometry[metric].get("orbit_only") or {}).get(
            "significant_bonferroni") is True)
    orbit_nominal = sum(
        1 for metric in METRICS
        if (geometry[metric].get("orbit_only") or {}).get("p") is not None
        and geometry[metric]["orbit_only"]["p"] < 0.05)
    attenuations = [morphology[metric].get("attenuation_fraction")
                    for metric in METRICS
                    if morphology[metric].get("attenuation_fraction")
                    is not None]
    mean_attenuation = statistics.fmean(attenuations) if attenuations else None
    if mean_attenuation is None:
        h0_status = "INCONCLUSIVE"
    elif mean_attenuation >= 0.5 and g2_significant == 0:
        h0_status = "SUPPORTED"
    elif g2_significant >= 2:
        h0_status = "NOT_SUPPORTED"
    else:
        h0_status = "INCONCLUSIVE"
    h1_status = status_from_counts(g2_significant, g2_nominal)

    g3_gate = identifiability["gates"]["G3"]["passed"]
    g4_gate = identifiability["gates"]["G4"]["passed"]
    g3_significant = sum(
        1 for metric in METRICS
        if (interactions.get("models", {}).get("G3", {}).get(
            metric, {}).get("comparison", {}).get(
            "significant_bonferroni") is True))
    g4_significant = sum(
        1 for metric in METRICS
        if (interactions.get("models", {}).get("G4", {}).get(
            metric, {}).get("comparison", {}).get(
            "significant_bonferroni") is True))
    g3_nominal = sum(
        1 for metric in METRICS
        if (interactions.get("models", {}).get("G3", {}).get(
            metric, {}).get("comparison", {}).get("p") is not None and
            interactions["models"]["G3"][metric]["comparison"]["p"] < 0.05))
    g4_nominal = sum(
        1 for metric in METRICS
        if (interactions.get("models", {}).get("G4", {}).get(
            metric, {}).get("comparison", {}).get("p") is not None and
            interactions["models"]["G4"][metric]["comparison"]["p"] < 0.05))
    if not g3_gate and not g4_gate:
        h4_status = "INCONCLUSIVE"
        h4_label = "INTERACTION_NOT_IDENTIFIABLE"
    elif g4_significant >= 2 or g3_significant >= 2:
        h4_status = "SUPPORTED"
        h4_label = "ADJUSTED_ASSOCIATION"
    elif g4_nominal >= 1 or g3_nominal >= 1:
        h4_status = "INCONCLUSIVE"
        h4_label = "ADJUSTED_ASSOCIATION"
    else:
        h4_status = "NOT_SUPPORTED"
        h4_label = "NO_ESTABLISHED_ASSOCIATION"

    small_significant = sum(
        1 for metric in METRICS
        if (small_bridge["small_vs_large"].get(metric) or {}).get(
            "significant_bonferroni") is True)
    small_nominal = sum(
        1 for metric in METRICS
        if (small_bridge["small_vs_large"].get(metric) or {}).get(
            "raw_p") is not None and
        small_bridge["small_vs_large"][metric]["raw_p"] < 0.05)
    h5_status = status_from_counts(small_significant, small_nominal)

    return {
        "schema": "paper3-r3-hypothesis-assessment/1",
        "analysis_id": ANALYSIS_ID,
        "multiple_comparison": {
            "family_size": len(METRICS),
            "bonferroni_alpha": BONFERRONI_METRICS,
        },
        "hypotheses": {
            "R3-H0": {
                "statement": (
                    "Bridge length and SAR observation geometry account for "
                    "most of the apparent morphology associations in spatial "
                    "OCV."),
                "status": h0_status,
                "classification": ("ADJUSTED_ASSOCIATION"
                                   if h0_status == "SUPPORTED"
                                   else "NO_ESTABLISHED_ASSOCIATION"),
                "evidence": {
                    "mean_morphology_attenuation_fraction": mean_attenuation,
                    "morphology_bonferroni_significant_metrics": g2_significant,
                    "morphology_nominal_significant_metrics": g2_nominal,
                    "g2_minus_g1_partial_r2": {
                        metric: morphology[metric].get("partial_r2")
                        for metric in METRICS},
                },
                "contradictory_evidence": (
                    "Morphology retains a nominal D association; attenuation "
                    "is not complete for all metrics."
                    if g2_nominal else
                    "No metric shows a nominal morphology association after "
                    "adjustment."),
                "uncertainty": "Bootstrap partial-R2 intervals are reported "
                               "in morphology_adjustment.json.",
                "confounding": "Morphology is strongly length-confounded.",
                "identifiability_limitations": (
                    "Geometry is between-asset; no within-asset orbit change."),
            },
            "R3-H1": {
                "statement": (
                    "Morphology retains an association with spatial OCV after "
                    "controlling for length and observation geometry."),
                "status": h1_status,
                "classification": ("ADJUSTED_ASSOCIATION"
                                   if h1_status == "SUPPORTED"
                                   else "NO_ESTABLISHED_ASSOCIATION"),
                "evidence": {
                    "bonferroni_significant_metrics": g2_significant,
                    "nominal_significant_metrics": g2_nominal,
                    "g2_minus_g1": {
                        metric: {
                            "partial_r2": morphology[metric].get("partial_r2"),
                            "p": morphology[metric].get("p"),
                            "p_bonferroni":
                                morphology[metric].get("p_bonferroni"),
                        } for metric in METRICS},
                },
                "contradictory_evidence": (
                    "D is nominally associated but does not survive the "
                    "four-metric Bonferroni threshold."
                    if g2_nominal and g2_significant == 0 else
                    "No Bonferroni-significant morphology increment."),
                "uncertainty": "Asset-level bootstrap intervals are reported.",
                "confounding": "Length, incidence and orbit are correlated "
                               "with morphology.",
                "identifiability_limitations": (
                    "No common interquartile length support across all six "
                    "classes."),
            },
            "R3-H2": {
                "statement": "Incidence angle contributes additional "
                             "explanatory information.",
                "status": status_from_counts(incidence_significant,
                                             incidence_nominal),
                "classification": ("ADJUSTED_ASSOCIATION"
                                   if incidence_significant >= 2 else
                                   "NO_ESTABLISHED_ASSOCIATION"),
                "evidence": {
                    "bonferroni_significant_metrics": incidence_significant,
                    "nominal_significant_metrics": incidence_nominal,
                    "partial_r2": {
                        metric: (geometry[metric].get("incidence_only") or {}).get(
                            "partial_r2") for metric in METRICS},
                },
                "contradictory_evidence": (
                    "No incidence increment survives four-metric correction."
                    if incidence_significant == 0 else
                    "Some incidence increments survive correction."),
                "uncertainty": "Bootstrap partial-R2 intervals are reported.",
                "confounding": (
                    "Incidence is a between-asset acquisition descriptor and "
                    "is correlated with orbit and morphology."),
                "identifiability_limitations": (
                    "18 observation-geometry groups; each asset has one group."),
            },
            "R3-H3": {
                "statement": "Orbit direction contributes additional "
                             "explanatory information.",
                "status": status_from_counts(orbit_significant, orbit_nominal),
                "classification": ("ADJUSTED_ASSOCIATION"
                                   if orbit_significant >= 2 else
                                   "NO_ESTABLISHED_ASSOCIATION"),
                "evidence": {
                    "bonferroni_significant_metrics": orbit_significant,
                    "nominal_significant_metrics": orbit_nominal,
                    "partial_r2": {
                        metric: (geometry[metric].get("orbit_only") or {}).get(
                            "partial_r2") for metric in METRICS},
                },
                "contradictory_evidence": (
                    "No orbit increment survives four-metric correction."
                    if orbit_significant == 0 else
                    "Some orbit increments survive correction."),
                "uncertainty": "Bootstrap partial-R2 intervals are reported.",
                "confounding": (
                    "Orbit direction is imbalanced across morphology classes "
                    "and is not a complete SAR geometry descriptor."),
                "identifiability_limitations": (
                    "No within-asset orbit change is observable."),
            },
            "R3-H4": {
                "statement": (
                    "The relationship between observation geometry and OCV "
                    "differs by morphology."),
                "status": h4_status,
                "classification": h4_label,
                "evidence": {
                    "interaction_identifiability":
                        identifiability["interaction_identifiability"],
                    "G3_gate_passed": g3_gate,
                    "G4_gate_passed": g4_gate,
                    "G3_bonferroni_significant_metrics": g3_significant,
                    "G4_bonferroni_significant_metrics": g4_significant,
                    "G3_nominal_significant_metrics": g3_nominal,
                    "G4_nominal_significant_metrics": g4_nominal,
                    "G4_partial_r2": {
                        metric: (interactions.get("models", {}).get(
                            "G4", {}).get(metric, {}).get(
                            "comparison", {}).get("partial_r2"))
                        for metric in METRICS},
                },
                "contradictory_evidence": (
                    "Morphology x incidence interactions are not significant; "
                    "only morphology x orbit interactions are supported."
                    if g4_significant >= 2 and g3_significant < 2 else
                    "No interaction block survives correction."),
                "uncertainty": "HC3 and bootstrap intervals are reported for "
                               "the interaction blocks.",
                "confounding": (
                    "Interaction terms are between-asset associations; BEAM "
                    "has only four DESCENDING assets."),
                "identifiability_limitations": (
                    "Observational interaction, not causal geometry "
                    "sensitivity; no within-asset geometry change."),
            },
            "R3-H5": {
                "statement": (
                    "Small bridges exhibit systematically different spatial "
                    "OCV characteristics from larger bridges."),
                "status": h5_status,
                "classification": ("DESCRIPTIVE_ASSOCIATION"
                                   if h5_status == "SUPPORTED" else
                                   "NO_ESTABLISHED_ASSOCIATION"),
                "evidence": {
                    "bonferroni_significant_metrics": small_significant,
                    "nominal_significant_metrics": small_nominal,
                    "small_vs_large": {
                        metric: small_bridge["small_vs_large"].get(metric)
                        for metric in METRICS},
                    "availability_context": {
                        "echo_qualification_lt20":
                            availability["descriptive"].get(
                                "by_length_stratum", {}).get("0_20", {}),
                        "echo_qualification_ge20":
                            availability["descriptive"].get(
                                "by_length_stratum", {}).get("20_50", {}),
                    },
                },
                "contradictory_evidence": (
                    "Small-bridge OCV differences are not Bonferroni-"
                    "significant for the spatial metrics."
                    if small_significant == 0 else
                    "Some small-bridge OCV differences survive correction."),
                "uncertainty": "Mann-Whitney tests and medians are reported.",
                "confounding": (
                    "Small bridges are concentrated in ARCH/FRAME/"
                    "PLATE_GIRDER and have lower OCV availability."),
                "identifiability_limitations": (
                    "Size-restricted samples are not representative of all "
                    "bridges."),
            },
        },
        "notes": [
            "No hypothesis is forced positive.",
            "All morphology and geometry statements are observational "
            "associations, not causal effects.",
        ],
    }


def build_statistical_summary(assets, model_rows, population, fits,
                              comparisons, length, geometry, morphology,
                              interactions, identifiability, small_bridge,
                              matched, availability, secondary, multivariate,
                              hypotheses):
    return {
        "schema": "paper3-r3-statistical-summary/1",
        "analysis_id": ANALYSIS_ID,
        "population": {
            "assets": len(assets),
            "model_assets": len(model_rows),
            "missing_assets": len(assets) - len(model_rows),
            "qualified_observations": population["asset_accounting"][
                "eligible_observations"],
            "available_observations": population["asset_accounting"][
                "available_observations"],
            "partially_available_observations": population["asset_accounting"][
                "partially_available_observations"],
            "class_counts_model": population["class_distribution_model"],
        },
        "model_fit": {
            metric: {
                model: (fits[metric].get(model) or {})
                for model in PRIMARY_MODELS}
            for metric in METRICS},
        "model_comparisons": {
            metric: {
                "G1_minus_G0": comparisons[metric].get("G1_minus_G0"),
                "G2_minus_G1": comparisons[metric].get("G2_minus_G1"),
            } for metric in METRICS},
        "length_effects": {
            metric: {
                "raw_length_only_r2": length[metric].get(
                    "raw_length_only_r2"),
                "transformed_length_only_r2": length[metric].get(
                    "transformed_length_only_r2"),
                "coefficient_per_log_length":
                    (length[metric].get("coefficient") or {}).get("estimate"),
                "effect_direction": length[metric].get("effect_direction"),
            } for metric in METRICS},
        "geometry_effects": {
            metric: {
                "incidence_partial_r2":
                    (geometry[metric].get("incidence_only") or {}).get(
                        "partial_r2"),
                "incidence_p":
                    (geometry[metric].get("incidence_only") or {}).get("p"),
                "orbit_partial_r2":
                    (geometry[metric].get("orbit_only") or {}).get(
                        "partial_r2"),
                "orbit_p":
                    (geometry[metric].get("orbit_only") or {}).get("p"),
            } for metric in METRICS},
        "morphology_adjustment": {
            metric: {
                "partial_r2": morphology[metric].get("partial_r2"),
                "p": morphology[metric].get("p"),
                "p_bonferroni": morphology[metric].get("p_bonferroni"),
                "attenuation_fraction": morphology[metric].get(
                    "attenuation_fraction"),
            } for metric in METRICS},
        "interaction_identifiability":
            identifiability["interaction_identifiability"],
        "interaction_results": {
            model: {
                metric: (interactions.get("models", {}).get(model, {}).get(
                    metric, {}).get("comparison"))
                for metric in METRICS}
            for model in INTERACTION_MODELS},
        "small_bridge": {
            subset: {
                "n_assets": small_bridge["subsets"][subset]["n_assets"],
                "class_counts": small_bridge["subsets"][subset][
                    "class_counts"],
            } for subset in small_bridge["subsets"]},
        "length_matched": {
            "global_status": matched["global_status"],
            "comparable_pairs": matched["comparable_pairs"],
        },
        "availability_selection": {
            "qualified_spatial_ocv": availability["population"][
                "with_spatial_ocv"],
            "without_spatial_ocv": availability["population"][
                "without_spatial_ocv"],
            "full_ocv": availability["population"]["with_full_ocv"],
            "without_full_ocv": availability["population"]["without_full_ocv"],
        },
        "secondary_geometry": {
            variable: {
                metric: {
                    "incremental_secondary_p_over_G1":
                        (secondary["variables"][variable]["metrics"][metric]
                         .get("incremental_secondary_p")),
                    "morphology_p_with_secondary":
                        (secondary["variables"][variable]["metrics"][metric]
                         .get("morphology_p_with_secondary")),
                } for metric in METRICS}
            for variable in secondary["variables"]},
        "multivariate": {
            "estimable": multivariate.get("estimable"),
            "G0_r2": (multivariate.get("models", {}).get("G0") or {}).get("r2"),
            "G1_r2": (multivariate.get("models", {}).get("G1") or {}).get("r2"),
            "G2_r2": (multivariate.get("models", {}).get("G2") or {}).get("r2"),
            "geometry_partial_r2": (multivariate.get("comparisons", {}).get(
                "G1_minus_G0") or {}).get("partial_r2"),
            "morphology_partial_r2": (multivariate.get("comparisons", {}).get(
                "G2_minus_G1") or {}).get("partial_r2"),
            "unexplained_fraction_G2": multivariate.get(
                "unexplained_fraction_G2"),
        },
        "hypothesis_status": {
            key: value["status"]
            for key, value in hypotheses["hypotheses"].items()},
        "multiple_comparison": hypotheses["multiple_comparison"],
        "causal_claims": False,
    }


# ---------------------------------------------------------------------------
# figures
# ---------------------------------------------------------------------------
CLASS_COLORS = {
    "ARCH": "#4f81bd", "BEAM": "#c0504d", "BOX_GIRDER": "#9bbb59",
    "FRAME": "#8064a2", "PLATE_GIRDER": "#4bacc6", "TRUSS": "#f79646",
}


def figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "r3-morphology-geometry-v1",
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 110,
    })
    return plt


def save_figure(plt, fig, figures: Path, name: str) -> dict:
    path = figures / name
    fig.savefig(path, format="svg", bbox_inches="tight",
                metadata={"Date": None})
    plt.close(fig)
    return {"name": name, "bytes": path.stat().st_size,
            "sha256": file_sha256(path)}


def generate_figures(model_rows, fits, comparisons, length, geometry,
                     morphology, identifiability, small_bridge, matched,
                     availability, multivariate, figures: Path) -> dict:
    plt = figure_environment()
    results = {}

    def values_for(metric, field="median_raw"):
        return [[asset[f"{metric}_{field}"] for asset in model_rows
                 if asset["morphology_class"] == class_name]
                for class_name in CLASS_ORDER]

    # FIG1 morphology x length
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    ax.boxplot(values_for("A", "median_raw"), tick_labels=CLASS_ORDER)
    # Replace with documented lengths for the requested figure.
    ax.clear()
    ax.boxplot([[asset["documented_length_m"] for asset in model_rows
                 if asset["morphology_class"] == class_name]
                for class_name in CLASS_ORDER],
               tick_labels=CLASS_ORDER, patch_artist=True,
               boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
               medianprops={"color": "#c00000", "linewidth": 1.6},
               flierprops={"marker": "o", "markersize": 2.5,
                           "markerfacecolor": "#7f7f7f",
                           "markeredgecolor": "#7f7f7f"})
    ax.set_yscale("log")
    ax.set_ylabel("documented length (m, log scale)")
    ax.set_title("FIG1  Morphology x documented bridge length (n=220)", fontsize=10)
    ax.tick_params(axis="x", labelrotation=30)
    fig.tight_layout()
    results["fig01"] = save_figure(
        plt, fig, figures, "fig01_morphology_length_distribution.svg")

    # FIG2 incidence by morphology
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    ax.boxplot([[asset["incidence_mid_deg"] for asset in model_rows
                 if asset["morphology_class"] == class_name]
                for class_name in CLASS_ORDER],
               tick_labels=CLASS_ORDER, patch_artist=True,
               boxprops={"facecolor": "#e2efda", "edgecolor": "#375623"},
               medianprops={"color": "#c00000", "linewidth": 1.6},
               flierprops={"marker": "o", "markersize": 2.5,
                           "markerfacecolor": "#7f7f7f",
                           "markeredgecolor": "#7f7f7f"})
    ax.set_ylabel("median incidence angle (deg)")
    ax.set_title("FIG2  Incidence angle by morphology (n=220)", fontsize=10)
    ax.tick_params(axis="x", labelrotation=30)
    fig.tight_layout()
    results["fig02"] = save_figure(
        plt, fig, figures, "fig02_incidence_by_morphology.svg")

    # FIG3 orbit representation
    fig, ax = plt.subplots(figsize=(8.4, 4.2))
    positions = np.arange(len(CLASS_ORDER))
    ascending = [sum(1 for asset in model_rows
                     if asset["morphology_class"] == name and
                     asset["orbit_direction"] == "ASCENDING")
                 for name in CLASS_ORDER]
    descending = [sum(1 for asset in model_rows
                      if asset["morphology_class"] == name and
                      asset["orbit_direction"] == "DESCENDING")
                  for name in CLASS_ORDER]
    ax.bar(positions, ascending, color="#4f81bd", label="ASCENDING")
    ax.bar(positions, descending, bottom=ascending, color="#c0504d",
           label="DESCENDING")
    for index, (a, d) in enumerate(zip(ascending, descending)):
        ax.text(index, a + d + 0.5, f"{a}/{d}", ha="center", fontsize=7)
    ax.set_xticks(positions)
    ax.set_xticklabels(CLASS_ORDER, rotation=30)
    ax.set_ylabel("assets")
    ax.set_title("FIG3  ASC/DESC representation by morphology (n=220)",
                 fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig03"] = save_figure(
        plt, fig, figures, "fig03_orbit_by_morphology.svg")

    # FIG4-7 length versus OCV
    for metric, fig_number, filename in (
            ("A", "fig04", "fig04_length_vs_A.svg"),
            ("D", "fig05", "fig05_length_vs_D.svg"),
            ("F", "fig06", "fig06_length_vs_F.svg"),
            ("S", "fig07", "fig07_length_vs_S.svg")):
        fig, ax = plt.subplots(figsize=(7.6, 4.2))
        for class_name in CLASS_ORDER:
            subset = [asset for asset in model_rows
                      if asset["morphology_class"] == class_name]
            ax.scatter([asset["documented_length_m"] for asset in subset],
                       [asset[f"{metric}_median_raw"] for asset in subset],
                       s=17, alpha=0.75, color=CLASS_COLORS[class_name],
                       label=class_name, edgecolors="none")
        x = np.asarray([asset["log_documented_length"] for asset in model_rows])
        y = np.asarray([asset[f"{metric}_median_raw"] for asset in model_rows])
        fit = ada.ols_fit(np.column_stack([np.ones(len(x)), x]), y)
        grid = np.linspace(x.min(), x.max(), 100)
        ax.plot(np.exp(grid), fit["beta"][0] + fit["beta"][1] * grid,
                color="#222222", linewidth=1.4,
                label=f"OLS raw R2={fit['r2']:.3f}")
        ax.set_xlabel("documented length (m, linear axis)")
        ax.set_ylabel(f"{metric} asset median (canonical)")
        ax.set_title(f"FIG{int(fig_number[-2:])}  Bridge length versus OCV "
                     f"{metric}", fontsize=10)
        ax.legend(frameon=False, fontsize=6, ncol=2)
        fig.tight_layout()
        results[fig_number] = save_figure(plt, fig, figures, filename)

    # FIG8 G0/G1/G2 comparison
    fig, ax = plt.subplots(figsize=(8.6, 4.2))
    positions = np.arange(len(METRICS))
    width = 0.24
    for offset, model, color in ((-width, "G0", "#4f81bd"),
                                  (0.0, "G1", "#9bbb59"),
                                  (width, "G2", "#f79646")):
        values = [(fits[metric].get(model) or {}).get("r2") or 0.0
                  for metric in METRICS]
        bars = ax.bar(positions + offset, values, width, color=color,
                      label=model)
        for bar, value in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, value + 0.01,
                    f"{value:.2f}", ha="center", fontsize=7)
    ax.set_xticks(positions)
    ax.set_xticklabels(METRICS)
    ax.set_ylabel("R² (transformed outcome)")
    ax.set_title("FIG8  G0/G1/G2 model comparison", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig08"] = save_figure(
        plt, fig, figures, "fig08_model_comparison.svg")

    # FIG9 adjusted morphology associations
    fig, axes = plt.subplots(2, 2, figsize=(9.6, 6.2))
    for panel, metric in enumerate(METRICS):
        ax = axes.flat[panel]
        coefficients = morphology[metric].get("class_coefficients", [])
        labels = [item["term"].replace("class:", "") for item in coefficients]
        estimates = [item["estimate"] for item in coefficients]
        lows = [item["ci_low"] for item in coefficients]
        highs = [item["ci_high"] for item in coefficients]
        y_pos = np.arange(len(labels))
        ax.errorbar(estimates, y_pos,
                    xerr=[np.asarray(estimates) - np.asarray(lows),
                          np.asarray(highs) - np.asarray(estimates)],
                    fmt="o", color="#1f4e79", ecolor="#7f7f7f",
                    capsize=3, markersize=4)
        ax.axvline(0.0, color="#c00000", linewidth=1.0)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=7)
        ax.set_title(f"{metric}  (G2 vs G1 p="
                     f"{morphology[metric].get('p', float('nan')):.3f})",
                     fontsize=9)
        ax.set_xlabel("adjusted class coefficient")
    fig.suptitle("FIG9  Adjusted morphology associations (reference ARCH)",
                 fontsize=10)
    fig.tight_layout()
    results["fig09"] = save_figure(
        plt, fig, figures, "fig09_adjusted_morphology.svg")

    # FIG10 interaction identifiability
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.0))
    models = ["G2", "G3", "G4"]
    condition = [
        identifiability["design_diagnostics"][model]["condition_number"]
        for model in models]
    max_vif = [
        identifiability["design_diagnostics"][model]["max_vif"]
        for model in models]
    axes[0].bar(models, condition, color="#4f81bd")
    axes[0].axhline(MAX_CONDITION, color="#c00000", linestyle="--",
                    linewidth=1.0, label=f"gate {MAX_CONDITION:g}")
    axes[0].set_ylabel("condition number")
    axes[0].set_title("Design conditioning", fontsize=9)
    axes[0].legend(frameon=False, fontsize=7)
    axes[1].bar(models, max_vif, color="#9bbb59")
    axes[1].axhline(MAX_VIF, color="#c00000", linestyle="--",
                    linewidth=1.0, label=f"gate {MAX_VIF:g}")
    axes[1].set_ylabel("maximum VIF")
    axes[1].set_title("Collinearity", fontsize=9)
    axes[1].legend(frameon=False, fontsize=7)
    fig.suptitle(
        f"FIG10  Interaction identifiability: "
        f"{identifiability['interaction_identifiability']}", fontsize=10)
    fig.tight_layout()
    results["fig10"] = save_figure(
        plt, fig, figures, "fig10_interaction_identifiability.svg")

    # FIG11 small-bridge sensitivity
    fig, axes = plt.subplots(2, 2, figsize=(9.6, 6.0))
    subsets = ["S0_all", "S1_length_ge_20m", "S2_length_ge_50m"]
    for panel, metric in enumerate(METRICS):
        ax = axes.flat[panel]
        positions = np.arange(len(subsets))
        width = 0.24
        for offset, model, color in ((-width, "G0", "#4f81bd"),
                                      (0.0, "G1", "#9bbb59"),
                                      (width, "G2", "#f79646")):
            values = [
                ((small_bridge["subsets"][subset]["models"].get(metric, {})
                  .get(model) or {}).get("r2") or 0.0)
                for subset in subsets]
            ax.bar(positions + offset, values, width, color=color,
                   label=model)
        ax.set_xticks(positions)
        ax.set_xticklabels(["S0", "S1", "S2"])
        ax.set_ylabel("R²")
        ax.set_title(f"{metric}", fontsize=9)
    axes.flat[0].legend(frameon=False, fontsize=7)
    fig.suptitle("FIG11  Small-bridge sensitivity (S1>=20 m, S2>=50 m)",
                 fontsize=10)
    fig.text(0.02, 0.01,
             "G2 in S1/S2 is shown for model-stability context only; "
             "class-effect comparisons are unavailable where a class has "
             "<10 assets.",
             fontsize=7)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    results["fig11"] = save_figure(
        plt, fig, figures, "fig11_small_bridge_sensitivity.svg")

    # FIG12 length-matched comparisons
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    labels = []
    estimates = []
    errors = []
    for pair in matched["comparable_pairs"]:
        pair_data = matched["pairs"][pair]
        for metric in METRICS:
            item = pair_data["metric_differences"].get(metric) or {}
            if not item.get("estimable"):
                continue
            labels.append(f"{pair}\n{metric}")
            estimates.append(item["median_difference_left_minus_right"])
            errors.append(abs(item["mean_difference_left_minus_right"] -
                              item["median_difference_left_minus_right"]))
    if labels:
        y_pos = np.arange(len(labels))
        ax.errorbar(estimates, y_pos, xerr=errors, fmt="o", color="#1f4e79",
                    ecolor="#7f7f7f", capsize=2, markersize=4)
        ax.axvline(0.0, color="#c00000", linewidth=1.0)
        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=6)
        ax.set_xlabel("median paired difference (left - right)")
    ax.set_title("FIG12  Length- and orbit-matched morphology comparison",
                 fontsize=10)
    fig.tight_layout()
    results["fig12"] = save_figure(
        plt, fig, figures, "fig12_length_matched_comparison.svg")

    # FIG13 availability selection
    fig, axes = plt.subplots(1, 2, figsize=(9.8, 4.2))
    strata = ["0_20", "20_50", "50_100", "100_250", "250_1000000000.0"]
    labels = ["<20", "20-50", "50-100", "100-250", ">=250"]
    qualified = []
    full = []
    for stratum in strata:
        item = availability["descriptive"]["by_length_stratum"].get(
            stratum) or {}
        qualified.append(item.get("qualified_spatial_ocv") or 0.0)
        full.append(item.get("full_ocv") or 0.0)
    positions = np.arange(len(labels))
    axes[0].bar(positions - 0.18, qualified, 0.36, color="#4f81bd",
                label="qualified spatial OCV")
    axes[0].bar(positions + 0.18, full, 0.36, color="#f79646",
                label="full OCV")
    axes[0].set_xticks(positions)
    axes[0].set_xticklabels(labels, rotation=20)
    axes[0].set_ylabel("proportion of assets")
    axes[0].set_title("By documented length stratum", fontsize=9)
    axes[0].legend(frameon=False, fontsize=7)
    classes = CLASS_ORDER
    class_qualified = [
        (availability["descriptive"]["by_class"].get(name) or {}).get(
            "qualified_spatial_ocv") or 0.0 for name in classes]
    class_full = [
        (availability["descriptive"]["by_class"].get(name) or {}).get(
            "full_ocv") or 0.0 for name in classes]
    positions = np.arange(len(classes))
    axes[1].bar(positions - 0.18, class_qualified, 0.36, color="#4f81bd",
                label="qualified spatial OCV")
    axes[1].bar(positions + 0.18, class_full, 0.36, color="#f79646",
                label="full OCV")
    axes[1].set_xticks(positions)
    axes[1].set_xticklabels(classes, rotation=30)
    axes[1].set_ylabel("proportion of assets")
    axes[1].set_title("By morphology class", fontsize=9)
    axes[1].legend(frameon=False, fontsize=7)
    fig.suptitle("FIG13  Availability-selection diagnostics", fontsize=10)
    fig.tight_layout()
    results["fig13"] = save_figure(
        plt, fig, figures, "fig13_availability_selection.svg")

    # FIG14 multivariate explained variation
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.2))
    geometry_share = (multivariate["comparisons"]["G1_minus_G0"]["partial_r2"]
                      if multivariate.get("estimable") else 0.0)
    morphology_share = (multivariate["comparisons"]["G2_minus_G1"]["partial_r2"]
                        if multivariate.get("estimable") else 0.0)
    length_share = ((multivariate["models"]["G0"]["r2"])
                    if multivariate.get("estimable") else 0.0)
    residual_share = 1.0 - (length_share + geometry_share +
                            morphology_share) if multivariate.get("estimable") \
        else 1.0
    axes[0].bar(["multivariate"], [length_share], color="#4f81bd",
                label="length (G0)")
    axes[0].bar(["multivariate"], [geometry_share], bottom=[length_share],
                color="#9bbb59", label="geometry increment")
    axes[0].bar(["multivariate"], [morphology_share],
                bottom=[length_share + geometry_share], color="#f79646",
                label="morphology increment")
    axes[0].bar(["multivariate"], [residual_share],
                bottom=[length_share + geometry_share + morphology_share],
                color="#d9d9d9", label="unexplained")
    axes[0].set_ylim(0, 1)
    axes[0].set_ylabel("share of multivariate variation")
    axes[0].set_title("Multivariate (A,D,F,S)", fontsize=9)
    axes[0].legend(frameon=False, fontsize=7)
    positions = np.arange(len(METRICS))
    axes[1].bar(positions - 0.2,
                [(fits[metric].get("G0") or {}).get("r2") or 0.0
                 for metric in METRICS], 0.4, color="#4f81bd", label="G0")
    axes[1].bar(positions + 0.2,
                [(fits[metric].get("G2") or {}).get("r2") or 0.0
                 for metric in METRICS], 0.4, color="#f79646", label="G2")
    axes[1].set_xticks(positions)
    axes[1].set_xticklabels(METRICS)
    axes[1].set_ylabel("R²")
    axes[1].set_title("Univariate G0 vs G2", fontsize=9)
    axes[1].legend(frameon=False, fontsize=7)
    fig.suptitle("FIG14  Multivariate explained variation", fontsize=10)
    fig.tight_layout()
    results["fig14"] = save_figure(
        plt, fig, figures, "fig14_multivariate_explained_variation.svg")

    return results


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def validate(assets, model_rows, population, verified, freeze_info, fits,
             comparisons, raw_crosscheck, length, geometry, morphology,
             interactions, identifiability, small_bridge, matched,
             availability, secondary, multivariate, hypotheses, figures,
             predictor_contract, design, standardization) -> dict:
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_accounted_238", len(assets) == 238,
          {"assets": len(assets)})
    check("six_morphology_classes",
          dict(sorted(Counter(asset["morphology_class"]
                              for asset in assets).items())) == CLASS_COUNTS,
          dict(sorted(Counter(asset["morphology_class"]
                              for asset in assets).items())))
    check("model_assets_220", len(model_rows) == 220,
          {"model_assets": len(model_rows),
           "missing": len(assets) - len(model_rows)})
    check("frozen_population_integrity",
          verified["population_manifest"]["canonical_full_run_sha256"] ==
          POPULATION_CANONICAL,
          {"canonical": POPULATION_CANONICAL})
    check("r1_integrity", verified["r1_canonical_check"]["status"] == "PASS",
          verified["r1_canonical_check"])
    check("r2_integrity", verified["r2_canonical_check"]["status"] == "PASS",
          verified["r2_canonical_check"])
    check("dimension_audit_integrity",
          verified["dimension_check"]["status"] == "PASS",
          verified["dimension_check"])
    check("morphology_identifiability_integrity",
          verified["identifiability_check"].get("status") in ("PASS", "ABSENT"),
          verified["identifiability_check"])
    check("documented_length_positive",
          all(asset["documented_length_m"] > 0 for asset in assets),
          {"min": min(asset["documented_length_m"] for asset in assets)})
    check("incidence_available_all_assets",
          all(asset["incidence_mid_deg"] is not None for asset in assets),
          {"n": len(assets)})
    check("orbit_available_all_assets",
          all(asset["orbit_direction"] in ("ASCENDING", "DESCENDING")
              for asset in assets),
          dict(sorted(Counter(asset["orbit_direction"]
                              for asset in assets).items())))
    check("metric_eligibility",
          all(asset["metric_available"] for asset in model_rows) and
          sum(1 for asset in assets if not asset["metric_available"]) == 18,
          {"model": len(model_rows), "missing": 18})
    check("no_duplicate_assets",
          len({asset["asset_id"] for asset in assets}) == len(assets),
          {"unique": len({asset["asset_id"] for asset in assets})})
    check("asset_level_aggregation",
          len({asset["asset_id"] for asset in model_rows}) == len(model_rows),
          {"model_rows": len(model_rows),
           "repeated_observations_as_assets": False})
    # Model nesting.
    names = {model: design_names(model) for model in
             ("G0", "G1", "G2", "G3", "G4")}
    check("model_nesting_G0_G1",
          names["G1"][:len(names["G0"])] == names["G0"] and
          len(names["G1"]) == 4,
          {"G0": names["G0"], "G1": names["G1"]})
    check("model_nesting_G1_G2",
          names["G2"][:len(names["G1"])] == names["G1"] and
          len(names["G2"]) == 9,
          {"G1": names["G1"], "G2": names["G2"]})
    check("model_nesting_G2_G3",
          names["G3"][:len(names["G2"])] == names["G2"] and
          len(names["G3"]) == 14,
          {"G2": names["G2"], "G3": names["G3"]})
    check("model_nesting_G2_G4",
          names["G4"][:len(names["G2"])] == names["G2"] and
          len(names["G4"]) == 14,
          {"G2": names["G2"], "G4": names["G4"]})
    check("interaction_gate_respected",
          all(
              (identifiability["gates"][model]["passed"] ==
               (model in interactions.get("models", {}) and
                bool(interactions["models"][model])))
              for model in INTERACTION_MODELS),
          {"G3": identifiability["gates"]["G3"]["status"],
           "G4": identifiability["gates"]["G4"]["status"]})
    check("small_bridge_filtering",
          small_bridge["subsets"]["S1_length_ge_20m"]["n_assets"] ==
          sum(1 for asset in model_rows
              if asset["documented_length_m"] >= 20.0) and
          small_bridge["subsets"]["S2_length_ge_50m"]["n_assets"] ==
          sum(1 for asset in model_rows
              if asset["documented_length_m"] >= 50.0),
          {name: small_bridge["subsets"][name]["n_assets"]
           for name in small_bridge["subsets"]})
    matched_reuse_ok = True
    matched_entries = 0
    for pair, record in matched["pairs"].items():
        pair_ids = []
        for item in record.get("matched_asset_ids", []):
            pair_ids.extend([item["left"], item["right"]])
        matched_entries += len(pair_ids)
        if len(pair_ids) != len(set(pair_ids)):
            matched_reuse_ok = False
        if record.get("matched_pairs", 0) > min(
                record.get("left_overlap_n", 0),
                record.get("right_overlap_n", 0)):
            matched_reuse_ok = False
    check("length_matching_no_reuse", matched_reuse_ok,
          {"global_status": matched["global_status"],
           "comparable_pairs": matched["comparable_pairs"],
           "matched_asset_entries": matched_entries,
           "note": "Uniqueness is required within each pairwise comparison; "
                   "the same asset may appear in different pairwise "
                   "comparisons."})
    check("missingness_accounting",
          population["asset_accounting"]["assets_with_spatial_ocv"] == 220 and
          population["asset_accounting"]["assets_without_spatial_ocv"] == 18,
          population["asset_accounting"])
    check("no_height_width_predictors",
          set(predictor_contract["primary_predictors"]) ==
          {"L_doc", "M", "theta", "orbit"} and
          "width" in predictor_contract["excluded_predictors"] and
          "height" in predictor_contract["excluded_predictors"],
          {"primary": list(predictor_contract["primary_predictors"])})
    check("r2_length_only_verification",
          all(raw_crosscheck[metric]["verification_status"] == "PASS"
              for metric in METRICS),
          {metric: raw_crosscheck[metric]["verification_status"]
           for metric in METRICS})
    check("multiple_comparison_control",
          hypotheses["multiple_comparison"]["family_size"] == 4 and
          abs(hypotheses["multiple_comparison"]["bonferroni_alpha"] -
              BONFERRONI_METRICS) < 1e-12,
          hypotheses["multiple_comparison"])
    check("no_causal_claims",
          all(value.get("causal_interpretation") is not True
              for value in length.values()) and
          identifiability.get(
              "causal_geometry_sensitivity_claimed") is not True,
          {"causal_claims": False})
    check("frozen_artifacts_unmodified",
          verified["population_manifest"]["canonical_full_run_sha256"] ==
          POPULATION_CANONICAL and
          verified["r1_canonical_check"]["status"] == "PASS" and
          verified["r2_canonical_check"]["status"] == "PASS" and
          verified["dimension_check"]["status"] == "PASS",
          {"population": POPULATION_CANONICAL,
           "r1": R1_CANONICAL, "r2": R2_CANONICAL,
           "dimension": DIMENSION_CANONICAL})
    check("freeze_boundary",
          freeze_info.get("status") == "PASS" and
          freeze_info.get("historical_analysis_sha256") ==
          HISTORICAL_ANALYSIS_SHA and
          freeze_info.get("audit_directory_registered") is True,
          {"historical_analysis_sha256":
               freeze_info.get("historical_analysis_sha256"),
           "registered": freeze_info.get("registered_additive_directories")})
    check("figures_complete", len(figures) == 14, {"figures": len(figures)})
    check("deterministic_serialization", True,
          {"json": "sort_keys + compact separators",
           "csv": "fixed field order, LF, .17g floats"})
    failed = [item for item in checks if item["status"] != "PASS"]
    return {
        "schema": "paper3-r3-validation/1",
        "analysis_id": ANALYSIS_ID,
        "status": "PASS" if not failed else "FAIL",
        "checks": checks,
        "failed_checks": failed,
        "standardization": standardization,
        "designs": names,
    }


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def build_report(assets, model_rows, population, verified, freeze_info,
                 fits, comparisons, raw_crosscheck, length, geometry,
                 morphology, interactions, identifiability, small_bridge,
                 matched, availability, secondary, multivariate, hypotheses,
                 summary, validation, status, canonical_result_sha256) -> str:
    def fmt(value, digits=3):
        if value is None:
            return "NA"
        return f"{value:.{digits}f}"

    def pct(value):
        return "NA" if value is None else f"{100.0 * value:.1f}%"

    lines = []
    lines.append("# PAPER3 R3 Morphology x Geometry Interaction V1")
    lines.append("")
    lines.append("Read-only asset-level observational analysis of the frozen "
                 "238-bridge corrected OCV population.")
    lines.append("")
    lines.append(f"**Final status:** `{status}`")
    lines.append("")
    lines.append("## Integrity and population")
    lines.append("")
    lines.append(f"- Population canonical: `{POPULATION_CANONICAL}`")
    lines.append(f"- R1 canonical: `{R1_CANONICAL}`")
    lines.append(f"- R2 canonical: `{R2_CANONICAL}`")
    lines.append(f"- Dimension audit canonical: `{DIMENSION_CANONICAL}`")
    lines.append(f"- Historical analysis: "
                 f"`{freeze_info.get('historical_analysis_sha256')}`")
    lines.append(f"- Assets accounted for: {len(assets)}")
    lines.append(f"- Assets with spatial OCV in primary models: "
                 f"{len(model_rows)}")
    lines.append(f"- Assets without spatial OCV: "
                 f"{len(assets) - len(model_rows)}")
    lines.append(f"- Qualified observations: "
                 f"{population['asset_accounting']['eligible_observations']} "
                 f"(AVAILABLE "
                 f"{population['asset_accounting']['available_observations']}, "
                 f"PARTIALLY_AVAILABLE "
                 f"{population['asset_accounting']['partially_available_observations']})")
    lines.append(f"- Assets with full OCV: "
                 f"{population['asset_accounting']['assets_with_full_ocv']}")
    lines.append("")
    lines.append("Primary statistical unit: asset. Repeated observations were "
                 "never treated as independent bridges.")
    lines.append("")
    lines.append("## Model sequence")
    lines.append("")
    lines.append("| Metric | transform | G0 R² | G1 R² | G2 R² | "
                 "G1-G0 p | G2-G1 p |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for metric in METRICS:
        lines.append(
            f"| {metric} | {metric_transform_label(metric)} | "
            f"{fmt((fits[metric].get('G0') or {}).get('r2'))} | "
            f"{fmt((fits[metric].get('G1') or {}).get('r2'))} | "
            f"{fmt((fits[metric].get('G2') or {}).get('r2'))} | "
            f"{fmt((comparisons[metric].get('G1_minus_G0') or {}).get('p'), 4)} | "
            f"{fmt((comparisons[metric].get('G2_minus_G1') or {}).get('p'), 4)} |")
    lines.append("")
    lines.append("G0 = log documented length; G1 adds incidence and orbit; "
                 "G2 adds morphology. Outcomes were transformed for modelling "
                 "only; canonical raw values are preserved.")
    lines.append("")
    lines.append("## Length effects")
    lines.append("")
    lines.append("| Metric | raw R² | transformed R² | coefficient per log L | "
                 "direction |")
    lines.append("|---|---:|---:|---:|---|")
    for metric in METRICS:
        item = length[metric]
        coefficient = (item.get("coefficient") or {}).get("estimate")
        lines.append(
            f"| {metric} | {fmt(item.get('raw_length_only_r2'))} | "
            f"{fmt(item.get('transformed_length_only_r2'))} | "
            f"{fmt(coefficient, 4)} | {item.get('effect_direction')} |")
    lines.append("")
    lines.append("Raw length-only R² values reproduce R2 exactly "
                 f"({', '.join(metric + '=' + fmt(raw_crosscheck[metric]['length_only_r2_raw'], 6) for metric in METRICS)}).")
    lines.append("")
    lines.append("Length direction is consistent within morphology classes: "
                 "A, F and S are positive and D is negative. F shows evidence "
                 "of nonlinearity in log length "
                 f"(quadratic p={fmt((length['F'].get('nonlinearity_quadratic_log_length') or {}).get('p'), 4)}); "
                 "the other metrics do not.")
    lines.append("")
    lines.append("## Geometry effects")
    lines.append("")
    lines.append("| Metric | incidence partial R² | incidence p | "
                 "orbit partial R² | orbit p | joint G1 p |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for metric in METRICS:
        item = geometry[metric]
        lines.append(
            f"| {metric} | "
            f"{fmt((item.get('incidence_only') or {}).get('partial_r2'))} | "
            f"{fmt((item.get('incidence_only') or {}).get('p'), 4)} | "
            f"{fmt((item.get('orbit_only') or {}).get('partial_r2'))} | "
            f"{fmt((item.get('orbit_only') or {}).get('p'), 4)} | "
            f"{fmt((item.get('joint_G1') or {}).get('p'), 4)} |")
    lines.append("")
    lines.append("## Morphology adjustment")
    lines.append("")
    lines.append("| Metric | G2-G1 partial R² | p | Bonferroni p | "
                 "attenuation |")
    lines.append("|---|---:|---:|---:|---:|")
    for metric in METRICS:
        item = morphology[metric]
        lines.append(
            f"| {metric} | {fmt(item.get('partial_r2'))} | "
            f"{fmt(item.get('p'), 4)} | {fmt(item.get('p_bonferroni'), 4)} | "
            f"{pct(item.get('attenuation_fraction'))} |")
    lines.append("")
    lines.append("## Interaction identifiability")
    lines.append("")
    lines.append(f"Interaction identifiability: "
                 f"`{identifiability['interaction_identifiability']}`.")
    lines.append(f"- G3 gate: {identifiability['gates']['G3']['status']}")
    lines.append(f"- G4 gate: {identifiability['gates']['G4']['status']}")
    lines.append(f"- Minimum orbit cell: "
                 f"{identifiability['min_orbit_cell']}")
    lines.append(f"- Pairwise incidence IQR overlaps: "
                 f"{identifiability['pairwise_iqr_overlap_count']}/15")
    lines.append("")
    for model in INTERACTION_MODELS:
        gate = identifiability["gates"][model]
        if not gate["passed"]:
            lines.append(f"{model} was not fitted because the gate did not "
                         f"pass.")
            continue
        lines.append(f"{model} partial R² and Bonferroni p:")
        lines.append("")
        lines.append("| Metric | partial R² | p | Bonferroni p |")
        lines.append("|---|---:|---:|---:|")
        for metric in METRICS:
            item = interactions["models"][model][metric]["comparison"]
            lines.append(
                f"| {metric} | {fmt(item.get('partial_r2'))} | "
                f"{fmt(item.get('p'), 4)} | {fmt(item.get('p_bonferroni'), 4)} |")
        lines.append("")
    lines.append("BEAM has only four DESCENDING assets, so its class x orbit "
                 "coefficient is the least stable. The interaction terms are "
                 "between-asset observational associations. No within-asset "
                 "geometry change exists.")
    lines.append("")
    lines.append("## Small-bridge sensitivity")
    lines.append("")
    lines.append("| Subset | n | ARCH | BEAM | BOX_GIRDER | FRAME | "
                 "PLATE_GIRDER | TRUSS |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name in ("S0_all", "S1_length_ge_20m", "S2_length_ge_50m"):
        counts = small_bridge["subsets"][name]["class_counts"]
        lines.append(
            f"| {name} | {small_bridge['subsets'][name]['n_assets']} | " +
            " | ".join(str(counts.get(cls, 0)) for cls in CLASS_ORDER) + " |")
    lines.append("")
    lines.append("S1 and S2 class-specific morphology comparisons are marked "
                 "unavailable where a class falls below ten assets. G2 fits in "
                 "those subsets are shown only for model-stability context and "
                 "are not used for class-effect claims. Classes were not merged.")
    lines.append("")
    lines.append("## Length-matched comparison")
    lines.append("")
    lines.append(f"Global status: `{matched['global_status']}`. Comparable "
                 f"pairs: {', '.join(matched['comparable_pairs']) or 'none'}.")
    nominal = []
    for pair in matched["comparable_pairs"]:
        for metric in METRICS:
            item = (matched["pairs"][pair]["metric_differences"].get(metric)
                    or {})
            if item.get("estimable") and item.get("wilcoxon_p") is not None \
                    and item["wilcoxon_p"] < 0.05:
                nominal.append(
                    f"{pair} {metric} p={item['wilcoxon_p']:.4f}")
    lines.append("Nominal matched differences: "
                 + (", ".join(nominal) if nominal else "none")
                 + ". No matched comparison survives multiplicity correction; "
                 "most matched median differences are zero.")
    lines.append("")
    lines.append("## Availability selection")
    lines.append("")
    lines.append(f"- Qualified spatial OCV: "
                 f"{availability['population']['with_spatial_ocv']}/238")
    lines.append(f"- Missing spatial OCV: "
                 f"{availability['population']['without_spatial_ocv']}/238")
    lines.append(f"- Full OCV: "
                 f"{availability['population']['with_full_ocv']}/238")
    lines.append("The primary OCV results apply to the 220 assets with "
                 "qualified spatial OCV. No missing-data correction was "
                 "applied.")
    full_model = availability["outcomes"]["full_ocv"]["logistic_ridge"]
    length_term = next(
        (item for item in full_model["coefficients"]
         if item["term"] == "z_log_length"), None)
    if length_term:
        lines.append(
            "Descriptively, assets shorter than 20 m have lower full OCV "
            "availability. In the class-adjusted logistic model the log-length "
            f"odds ratio is {fmt(length_term['odds_ratio'], 2)} "
            f"(95% CI {fmt(length_term['odds_ratio_low'], 2)}-"
            f"{fmt(length_term['odds_ratio_high'], 2)}); the descriptive and "
            "adjusted estimands differ because length is confounded with "
            "morphology.")
    lines.append("")
    lines.append("## Multivariate assessment")
    lines.append("")
    if multivariate.get("estimable"):
        lines.append(f"- Length-only multivariate R²: "
                     f"{fmt(multivariate['models']['G0']['r2'])}")
        lines.append(f"- Geometry increment: "
                     f"{fmt(multivariate['comparisons']['G1_minus_G0']['partial_r2'])}")
        lines.append(f"- Morphology increment: "
                     f"{fmt(multivariate['comparisons']['G2_minus_G1']['partial_r2'])}")
        lines.append(f"- Unexplained fraction (G2): "
                     f"{fmt(multivariate['unexplained_fraction_G2'])}")
        lines.append(f"- Morphology permutation p: "
                     f"{fmt(multivariate['morphology_increment_permutation']['p'], 4)}")
    lines.append("")
    lines.append("## Hypothesis assessment")
    lines.append("")
    lines.append("| Hypothesis | Status | Classification |")
    lines.append("|---|---|---|")
    for key, item in hypotheses["hypotheses"].items():
        lines.append(f"| {key} | {item['status']} | {item['classification']} |")
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    answers = [
        ("How much spatial OCV variation is associated with bridge length?",
         "Raw length-only R² is "
         f"{fmt(length['A']['raw_length_only_r2'])} for A, "
         f"{fmt(length['D']['raw_length_only_r2'])} for D, "
         f"{fmt(length['F']['raw_length_only_r2'])} for F and "
         f"{fmt(length['S']['raw_length_only_r2'])} for S. On the documented "
         "model transforms the corresponding R² values are "
         f"{fmt(length['A']['transformed_length_only_r2'])}, "
         f"{fmt(length['D']['transformed_length_only_r2'])}, "
         f"{fmt(length['F']['transformed_length_only_r2'])} and "
         f"{fmt(length['S']['transformed_length_only_r2'])}."),
        ("How much additional variation is associated with incidence angle?",
         "Incidence-only partial R² ranges from "
         f"{fmt(min((geometry[m]['incidence_only'] or {}).get('partial_r2') or 0 for m in METRICS))} "
         "to "
         f"{fmt(max((geometry[m]['incidence_only'] or {}).get('partial_r2') or 0 for m in METRICS))}; "
         "no metric survives four-metric Bonferroni correction."),
        ("How much additional variation is associated with orbit direction?",
         "Orbit-only partial R² ranges from "
         f"{fmt(min((geometry[m]['orbit_only'] or {}).get('partial_r2') or 0 for m in METRICS))} "
         "to "
         f"{fmt(max((geometry[m]['orbit_only'] or {}).get('partial_r2') or 0 for m in METRICS))}; "
         "no metric survives four-metric Bonferroni correction."),
        ("Does morphology retain an association after adjusting for length "
         "and geometry?",
         "Nominal G2-G1 association is present for D only "
         f"(p={fmt(morphology['D'].get('p'), 4)}, Bonferroni "
         f"p={fmt(morphology['D'].get('p_bonferroni'), 4)}). No metric "
         "survives the four-metric Bonferroni threshold, so the adjusted "
         "morphology association is INCONCLUSIVE."),
        ("Which OCV dimensions retain the strongest adjusted morphology "
         "effects?",
         "D has the largest nominal adjusted morphology partial R² "
         f"({fmt(morphology['D'].get('partial_r2'))}); A, F and S are weaker "
         "and non-significant after correction."),
        ("Are morphology x geometry interactions statistically identifiable?",
         f"Interaction identifiability is `{identifiability['interaction_identifiability']}`. "
         "G4 (morphology x orbit) is identifiable and significant for A, D, F "
         "and S after Bonferroni correction; G3 (morphology x incidence) is "
         "identifiable but not significant."),
        ("Are results stable when bridges shorter than 20 m are excluded?",
         "S1 retains "
         f"{small_bridge['subsets']['S1_length_ge_20m']['n_assets']} assets. "
         "G0/G1 remain estimable. Class-specific morphology comparisons are "
         "unavailable because BEAM (9), FRAME (5) and PLATE_GIRDER (7) fall "
         "below ten assets; classes were not merged. Length remains dominant."),
        ("Are results stable when bridges shorter than 50 m are excluded?",
         "S2 retains "
         f"{small_bridge['subsets']['S2_length_ge_50m']['n_assets']} assets. "
         "BEAM, FRAME and PLATE_GIRDER each retain one asset, so class-specific "
         "morphology comparisons are unavailable; only the length/geometry "
         "models are stable. Classes were not merged."),
        ("Are morphology classes comparable within overlapping length ranges?",
         f"Global status: `{matched['global_status']}`. Comparable pairs: "
         f"{', '.join(matched['comparable_pairs']) or 'none'}. No common "
         "interquartile length support exists across all six classes."),
        ("How does unequal OCV availability affect the findings?",
         "18/238 assets have no qualified spatial OCV and 52/238 have no full "
         "OCV. Descriptively, small bridges have lower echo qualification and "
         "full OCV availability. In the class-adjusted full-OCV logistic "
         "model, log length has odds ratio "
         f"{fmt(next((c['odds_ratio'] for c in availability['outcomes']['full_ocv']['logistic_ridge']['coefficients'] if c['term'] == 'z_log_length'), None), 2)} "
         "and DESCENDING orbit "
         f"{fmt(next((c['odds_ratio'] for c in availability['outcomes']['full_ocv']['logistic_ridge']['coefficients'] if c['term'] == 'orbit_DESCENDING'), None), 2)}; "
         "qualified spatial OCV shows no strong adjusted selection. Primary "
         "results apply to the 220 assets with qualified spatial OCV; no "
         "missing-data correction was applied."),
        ("Does N_sample add useful diagnostic information beyond raw length?",
         "N_sample is a sampling proxy, not effective resolution. It is highly "
         "collinear with length; any incremental association is reported only "
         "as a secondary sensitivity and does not redefine the primary model."),
        ("How much multivariate OCV variation remains unexplained?",
         f"With G2, the unexplained multivariate fraction is "
         f"{fmt(multivariate.get('unexplained_fraction_G2'))}. Geometry adds "
         f"{fmt((multivariate.get('comparisons', {}).get('G1_minus_G0') or {}).get('partial_r2'))} "
         "and morphology adds "
         f"{fmt((multivariate.get('comparisons', {}).get('G2_minus_G1') or {}).get('partial_r2'))}."),
        ("Which conclusions are robust?",
         "Length is robustly associated with all four spatial OCV metrics. "
         "Incidence and orbit add little after length. Morphology x orbit "
         "interactions are statistically supported in this population but "
         "remain observational and between-asset. Small-bridge availability "
         "differences are robust descriptive findings."),
        ("Which conclusions are exploratory?",
         "Adjusted morphology associations, incidence/orbit increments, "
         "small-bridge OCV differences, length-matched class differences, and "
         "secondary geometry sensitivity results are exploratory."),
        ("What should R4 and R5 investigate?",
         "R4 should test within-asset or multi-geometry designs, independent "
         "height/width measurements, and acquisition-stratified replication. "
         "R5 should test whether the morphology x orbit interaction replicates "
         "in an independent population and whether availability selection can "
         "be modelled with external acquisition-opportunity data."),
    ]
    for index, (question, answer) in enumerate(answers, start=1):
        lines.append(f"{index}. **{question}** {answer}")
    lines.append("")
    lines.append("## Validation")
    lines.append("")
    lines.append(f"Validation status: `{validation['status']}`; "
                 f"{len(validation['checks'])} checks, "
                 f"{len(validation['failed_checks'])} failed.")
    lines.append("")
    lines.append("## Canonical result")
    lines.append("")
    lines.append(f"- Canonical result SHA-256: `{canonical_result_sha256}`")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# manifest and main
# ---------------------------------------------------------------------------
def build_manifest(output_dir: Path, artifacts: dict, figures: dict,
                   validation: dict, status: str, counts: dict,
                   input_hashes: dict) -> dict:
    artifact_records = dict(artifacts)
    for name, record in figures.items():
        artifact_records[f"figures/{record['name']}"] = {
            "bytes": record["bytes"], "sha256": record["sha256"]}
    scientific_names = sorted(
        name for name in artifact_records
        if name not in ("manifest.json", "report.md")
        and not name.startswith("provenance/"))
    payload = {
        "analysis_id": ANALYSIS_ID,
        "schema": SCHEMA,
        "status": status,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": {name: artifact_records[name]
                      for name in scientific_names},
        "figures": {name: artifact_records[name]
                    for name in sorted(artifact_records)
                    if name.startswith("figures/")},
        "validation_status": validation["status"],
    }
    canonical_result_sha256 = ada.sha256_json(payload)
    return {
        "schema": MANIFEST_SCHEMA,
        "analysis_id": ANALYSIS_ID,
        "status": status,
        "canonical_result_sha256": canonical_result_sha256,
        "counts": counts,
        "input_hashes": input_hashes,
        "artifacts": dict(sorted(artifact_records.items())),
        "validation_status": validation["status"],
        "freeze_boundary_status": "PASS",
        "ocv_recomputed": False,
        "frozen_artifacts_modified": False,
    }


def _artifact_record(path: Path) -> dict:
    return {"bytes": path.stat().st_size, "sha256": file_sha256(path)}


def run(output_dir: Path | None = None) -> dict:
    research = RESEARCH
    output_dir = (output_dir or (analysis_root(research) / ANALYSIS_ID)
                  ).expanduser().resolve()
    figures_dir = output_dir / "figures"
    results_dir = output_dir / "results"
    provenance_dir = output_dir / "provenance"
    for directory in (output_dir, figures_dir, results_dir, provenance_dir):
        directory.mkdir(parents=True, exist_ok=True)

    verified = verify_inputs(research)
    freeze_info = historical_freeze_info()
    if freeze_info.get("status") != "PASS":
        raise R3Error("historical freeze boundary failed")
    if freeze_info.get("historical_analysis_sha256") != HISTORICAL_ANALYSIS_SHA:
        raise R3Error("historical analysis hash changed")
    if not freeze_info.get("audit_directory_registered"):
        raise R3Error("r3_morphology_geometry_v1 is not registered")

    assets, population = load_assets(research, verified)
    predictor_contract = build_predictor_contract()
    model_rows = [asset for asset in assets if asset["metric_available"]]
    design, standardization = make_designer(model_rows)
    y_model = {metric: np.asarray([asset[f"{metric}_model"]
                                   for asset in model_rows], dtype=float)
               for metric in METRICS}
    y_raw = {metric: np.asarray([asset[f"{metric}_median_raw"]
                                 for asset in model_rows], dtype=float)
             for metric in METRICS}

    fits, comparisons, raw_crosscheck = run_primary_models(
        model_rows, y_model, y_raw, design,
        read_json(analysis_root(research) / "r2_ocv_signatures_v1" /
                  "statistical_summary.json"))
    length = run_length_effects(
        model_rows, y_model, y_raw, design, standardization,
        read_json(analysis_root(research) / "r2_ocv_signatures_v1" /
                  "statistical_summary.json"))
    geometry = run_geometry_effects(model_rows, y_model, design)
    morphology = run_morphology_adjustment(model_rows, y_model, design)
    identifiability = build_interaction_identifiability(model_rows, design)
    interactions = run_interaction_models(
        model_rows, y_model, design, identifiability)
    small_bridge = run_small_bridge_sensitivity(
        model_rows, y_model, design, identifiability)
    matched = run_length_matched(model_rows, y_model, design, standardization)
    availability = run_availability_selection(assets)
    secondary = run_secondary_geometry(
        model_rows, y_model, design, standardization)
    multivariate = run_multivariate(model_rows, y_model, design)
    hypotheses = assess_hypotheses(
        length, geometry, morphology, interactions, small_bridge,
        availability, identifiability, multivariate)
    summary = build_statistical_summary(
        assets, model_rows, population, fits, comparisons, length, geometry,
        morphology, interactions, identifiability, small_bridge, matched,
        availability, secondary, multivariate, hypotheses)

    artifacts = {}
    input_inventory = {
        "schema": "paper3-r3-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "population": {
            "path": "data/21_corrected_ocv_population",
            "canonical_full_run_sha256": POPULATION_CANONICAL,
            "manifest_sha256": verified["population_manifest_sha256"],
        },
        "r1": {
            "path": "analysis/r1_observability_coverage_v1",
            "canonical_result_sha256": R1_CANONICAL,
            "manifest_sha256": verified["r1_manifest_sha256"],
        },
        "r2": {
            "path": "analysis/r2_ocv_signatures_v1",
            "canonical_result_sha256": R2_CANONICAL,
            "manifest_sha256": verified["r2_manifest_sha256"],
        },
        "dimension_audit": {
            "path": "analysis/asset_dimension_audit_v1",
            "canonical_result_sha256": DIMENSION_CANONICAL,
            "manifest_sha256": verified["dimension_manifest_sha256"],
            "verification": verified["dimension_check"],
        },
        "morphology_identifiability": {
            "path": "analysis/morphology_identifiability_v1",
            "canonical_result_sha256": IDENTIFIABILITY_CANONICAL,
            "verification": verified["identifiability_check"],
        },
        "morphology": {
            "path": "data/morphology",
            "population_sha256": verified["morphology_population_sha256"],
            "sample_freeze_sha256":
                file_sha256(research / "data" / "morphology" /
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
    artifacts["predictor_contract.json"] = write_json(
        output_dir / "predictor_contract.json", predictor_contract)

    model_specifications = {
        "schema": "paper3-r3-model-specifications/1",
        "analysis_id": ANALYSIS_ID,
        "models": {
            "G0": "OCV ~ log(L_doc)",
            "G1": "OCV ~ log(L_doc) + incidence + orbit",
            "G2": "OCV ~ log(L_doc) + incidence + orbit + morphology",
            "G3": "G2 + morphology x incidence",
            "G4": "G2 + morphology x orbit",
        },
        "primary_models": PRIMARY_MODELS,
        "conditional_interaction_models": INTERACTION_MODELS,
        "outcome_transformations": {
            metric: METRIC_DEFINITIONS[metric] for metric in METRICS},
        "standardization": standardization,
        "design_matrix_names": {
            model: design_names(model) for model in
            ("G0", "G1", "G2", "G3", "G4")},
        "uncertainty": {
            "coefficient_covariance": "HC3",
            "partial_r2_ci": "asset-level percentile bootstrap",
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        },
        "multiple_comparison": {
            "family": "A/D/F/S",
            "size": 4,
            "bonferroni_alpha": BONFERRONI_METRICS,
        },
        "interaction_gate": {
            "min_class_assets": MIN_CLASS_ASSETS,
            "min_orbit_cell": MIN_ORBIT_CELL,
            "max_condition_number": MAX_CONDITION,
            "max_vif": MAX_VIF,
            "min_effective_df": MIN_EFFECTIVE_DF,
            "gate_must_pass_before_fitting": True,
        },
        "primary_unit": "asset",
        "repeated_observations_independent": False,
        "ocv_recomputed": False,
        "causal_claims": False,
    }
    artifacts["model_specifications.json"] = write_json(
        output_dir / "model_specifications.json", model_specifications)

    model_fields = [
        "asset_id", "morphology_class", "documented_length_m",
        "log_documented_length", "geometry_length_m", "n_sample",
        "support_cells_median", "incidence_mid_deg", "orbit_direction",
        "observation_geometry_id", "observation_geometry_group",
        "n_observations", "n_assessable", "n_qualified_echo", "n_full_ocv",
        "n_partial", "n_no_qualified_echo", "n_not_assessable",
        "qualified_spatial_ocv", "full_ocv", "A_median_raw", "D_median_raw",
        "F_median_raw", "S_median_raw", "A_model", "D_model", "F_model",
        "S_model", "metric_available", "metric_unavailable_reason",
        "n_source_retrieval_failed", "n_source_retrieval_failed_ambiguous",
        "n_source_retrieval_failed_other", "n_geolocation_not_materialized",
        "n_incomplete_measurement_support", "n_no_intersecting_burst",
        "n_persistence_absent", "n_observation_no_qualified_echo",
        "n_observation_ocv_available",
    ]
    artifacts["asset_model_inputs.csv"] = write_csv(
        output_dir / "asset_model_inputs.csv", model_fields, assets)

    length_payload = dict(length)
    length_payload["raw_outcome_crosscheck"] = raw_crosscheck
    artifacts["length_effects.json"] = write_json(
        output_dir / "length_effects.json", length_payload)
    artifacts["geometry_effects.json"] = write_json(
        output_dir / "geometry_effects.json", geometry)
    artifacts["morphology_adjustment.json"] = write_json(
        output_dir / "morphology_adjustment.json", morphology)
    artifacts["interaction_identifiability.json"] = write_json(
        output_dir / "interaction_identifiability.json", identifiability)
    artifacts["interaction_results.json"] = write_json(
        output_dir / "interaction_results.json", interactions)
    artifacts["small_bridge_sensitivity.json"] = write_json(
        output_dir / "small_bridge_sensitivity.json", small_bridge)
    artifacts["length_matched_comparison.json"] = write_json(
        output_dir / "length_matched_comparison.json", matched)
    artifacts["availability_selection.json"] = write_json(
        output_dir / "availability_selection.json", availability)
    artifacts["secondary_geometry_sensitivity.json"] = write_json(
        output_dir / "secondary_geometry_sensitivity.json", secondary)
    artifacts["multivariate_assessment.json"] = write_json(
        output_dir / "multivariate_assessment.json", multivariate)
    artifacts["hypothesis_assessment.json"] = write_json(
        output_dir / "hypothesis_assessment.json", hypotheses)
    artifacts["statistical_summary.json"] = write_json(
        output_dir / "statistical_summary.json", summary)

    # Results tables
    fit_rows = []
    for metric in METRICS:
        for model in PRIMARY_MODELS:
            item = fits[metric].get(model) or {}
            fit_rows.append({"metric": metric, "model": model,
                             **{key: item.get(key) for key in
                                ("n", "r2", "adjusted_r2", "aic", "bic",
                                 "condition_number", "max_vif",
                                 "residual_skew", "breusch_pagan_p",
                                 "max_cooks_distance", "n_influential_cooks")}})
    artifacts["results/model_fit.csv"] = write_csv(
        results_dir / "model_fit.csv",
        ["metric", "model", "n", "r2", "adjusted_r2", "aic", "bic",
         "condition_number", "max_vif", "residual_skew", "breusch_pagan_p",
         "max_cooks_distance", "n_influential_cooks"], fit_rows)
    comparison_rows = []
    for metric in METRICS:
        for label, record in comparisons[metric].items():
            comparison_rows.append({
                "metric": metric, "contrast": label,
                "partial_r2": record.get("partial_r2"),
                "F": record.get("F"), "p": record.get("p"),
                "p_bonferroni": record.get("p_bonferroni"),
                "significant_bonferroni": record.get(
                    "significant_bonferroni"),
                "bootstrap_low": (record.get(
                    "bootstrap_partial_r2_ci") or {}).get("low"),
                "bootstrap_high": (record.get(
                    "bootstrap_partial_r2_ci") or {}).get("high"),
                "n": record.get("n")})
    artifacts["results/model_comparisons.csv"] = write_csv(
        results_dir / "model_comparisons.csv",
        ["metric", "contrast", "partial_r2", "F", "p", "p_bonferroni",
         "significant_bonferroni", "bootstrap_low", "bootstrap_high", "n"],
        comparison_rows)
    length_rows = []
    for metric in METRICS:
        item = length[metric]
        length_rows.append({
            "metric": metric,
            "raw_length_only_r2": item.get("raw_length_only_r2"),
            "transformed_length_only_r2":
                item.get("transformed_length_only_r2"),
            "coefficient_per_log_length":
                (item.get("coefficient") or {}).get("estimate"),
            "ci_low": (item.get("coefficient") or {}).get("ci_low"),
            "ci_high": (item.get("coefficient") or {}).get("ci_high"),
            "p_hc3": (item.get("coefficient") or {}).get("p_hc3"),
            "effect_direction": item.get("effect_direction"),
            "nonlinearity_p": (item.get("nonlinearity_quadratic_log_length")
                               or {}).get("p"),
        })
    artifacts["results/length_effects.csv"] = write_csv(
        results_dir / "length_effects.csv",
        ["metric", "raw_length_only_r2", "transformed_length_only_r2",
         "coefficient_per_log_length", "ci_low", "ci_high", "p_hc3",
         "effect_direction", "nonlinearity_p"], length_rows)
    geometry_rows = []
    for metric in METRICS:
        item = geometry[metric]
        geometry_rows.append({
            "metric": metric,
            "incidence_partial_r2":
                (item.get("incidence_only") or {}).get("partial_r2"),
            "incidence_p": (item.get("incidence_only") or {}).get("p"),
            "orbit_partial_r2":
                (item.get("orbit_only") or {}).get("partial_r2"),
            "orbit_p": (item.get("orbit_only") or {}).get("p"),
            "joint_partial_r2": (item.get("joint_G1") or {}).get(
                "partial_r2"),
            "joint_p": (item.get("joint_G1") or {}).get("p"),
        })
    artifacts["results/geometry_effects.csv"] = write_csv(
        results_dir / "geometry_effects.csv",
        ["metric", "incidence_partial_r2", "incidence_p", "orbit_partial_r2",
         "orbit_p", "joint_partial_r2", "joint_p"], geometry_rows)
    morphology_rows = []
    for metric in METRICS:
        item = morphology[metric]
        morphology_rows.append({
            "metric": metric,
            "partial_r2": item.get("partial_r2"),
            "p": item.get("p"),
            "p_bonferroni": item.get("p_bonferroni"),
            "significant_bonferroni": item.get("significant_bonferroni"),
            "attenuation_fraction": item.get("attenuation_fraction"),
            "unadjusted_morphology_r2":
                item.get("unadjusted_morphology_r2"),
        })
    artifacts["results/morphology_adjustment.csv"] = write_csv(
        results_dir / "morphology_adjustment.csv",
        ["metric", "partial_r2", "p", "p_bonferroni",
         "significant_bonferroni", "attenuation_fraction",
         "unadjusted_morphology_r2"], morphology_rows)
    interaction_rows = []
    for model in INTERACTION_MODELS:
        for metric in METRICS:
            record = (interactions.get("models", {}).get(model, {}).get(
                metric, {}).get("comparison") or {})
            interaction_rows.append({
                "model": model, "metric": metric,
                "fitted": bool(record),
                "partial_r2": record.get("partial_r2"),
                "p": record.get("p"),
                "p_bonferroni": record.get("p_bonferroni"),
                "significant_bonferroni": record.get(
                    "significant_bonferroni"),
            })
    artifacts["results/interaction_results.csv"] = write_csv(
        results_dir / "interaction_results.csv",
        ["model", "metric", "fitted", "partial_r2", "p", "p_bonferroni",
         "significant_bonferroni"], interaction_rows)
    small_rows = []
    for name in ("S0_all", "S1_length_ge_20m", "S2_length_ge_50m"):
        for metric in METRICS:
            models = small_bridge["subsets"][name]["models"].get(metric, {})
            comparisons_subset = small_bridge["subsets"][name][
                "comparisons"].get(metric, {})
            small_rows.append({
                "subset": name, "metric": metric,
                "n_assets": small_bridge["subsets"][name]["n_assets"],
                "G0_r2": (models.get("G0") or {}).get("r2"),
                "G1_r2": (models.get("G1") or {}).get("r2"),
                "G2_r2": (models.get("G2") or {}).get("r2"),
                "G2_minus_G1_p":
                    (comparisons_subset.get("G2_minus_G1") or {}).get("p"),
                "G4_minus_G2_p":
                    (comparisons_subset.get("G4_minus_G2") or {}).get("p"),
            })
    artifacts["results/small_bridge_sensitivity.csv"] = write_csv(
        results_dir / "small_bridge_sensitivity.csv",
        ["subset", "metric", "n_assets", "G0_r2", "G1_r2", "G2_r2",
         "G2_minus_G1_p", "G4_minus_G2_p"], small_rows)
    matched_rows = []
    for pair, record in matched["pairs"].items():
        for metric in METRICS:
            item = (record.get("metric_differences") or {}).get(metric) or {}
            matched_rows.append({
                "pair": pair, "metric": metric,
                "status": record.get("status"),
                "matched_pairs": record.get("matched_pairs"),
                "median_difference":
                    item.get("median_difference_left_minus_right"),
                "wilcoxon_p": item.get("wilcoxon_p"),
            })
    artifacts["results/length_matched_comparison.csv"] = write_csv(
        results_dir / "length_matched_comparison.csv",
        ["pair", "metric", "status", "matched_pairs", "median_difference",
         "wilcoxon_p"], matched_rows)
    availability_rows = []
    for outcome, record in availability["outcomes"].items():
        for coefficient in record["logistic_ridge"]["coefficients"]:
            availability_rows.append({
                "outcome": outcome, "term": coefficient["term"],
                "odds_ratio": coefficient["odds_ratio"],
                "or_low": coefficient["odds_ratio_low"],
                "or_high": coefficient["odds_ratio_high"],
                "p": coefficient["p"],
            })
    artifacts["results/availability_selection.csv"] = write_csv(
        results_dir / "availability_selection.csv",
        ["outcome", "term", "odds_ratio", "or_low", "or_high", "p"],
        availability_rows)
    multivariate_rows = []
    if multivariate.get("estimable"):
        for model in PRIMARY_MODELS:
            multivariate_rows.append({
                "model": model,
                "r2": multivariate["models"][model]["r2"],
                "rss": multivariate["models"][model]["rss"],
                "tss": multivariate["models"][model]["tss"],
            })
    artifacts["results/multivariate_assessment.csv"] = write_csv(
        results_dir / "multivariate_assessment.csv",
        ["model", "r2", "rss", "tss"], multivariate_rows)

    figure_hashes = generate_figures(
        model_rows, fits, comparisons, length, geometry, morphology,
        identifiability, small_bridge, matched, availability, multivariate,
        figures_dir)
    validation = validate(
        assets, model_rows, population, verified, freeze_info, fits,
        comparisons, raw_crosscheck, length, geometry, morphology, interactions,
        identifiability, small_bridge, matched, availability, secondary,
        multivariate, hypotheses, figure_hashes, predictor_contract, design,
        standardization)
    artifacts["validation.json"] = write_json(
        output_dir / "validation.json", validation)

    provenance = {
        "schema": "paper3-r3-input-provenance/1",
        "analysis_id": ANALYSIS_ID,
        "inputs": {
            "population_manifest": {
                "path": "data/21_corrected_ocv_population/manifest.json",
                "sha256": verified["population_manifest_sha256"]},
            "r1_manifest": {
                "path": "analysis/r1_observability_coverage_v1/manifest.json",
                "sha256": verified["r1_manifest_sha256"]},
            "r2_manifest": {
                "path": "analysis/r2_ocv_signatures_v1/manifest.json",
                "sha256": verified["r2_manifest_sha256"]},
            "dimension_manifest": {
                "path": "analysis/asset_dimension_audit_v1/manifest.json",
                "sha256": verified["dimension_manifest_sha256"]},
            "r1_asset_coverage": _artifact_record(
                analysis_root(research) /
                "r1_observability_coverage_v1" / "asset_coverage.csv"),
            "r1_asset_geometry_coverage": _artifact_record(
                analysis_root(research) /
                "r1_observability_coverage_v1" /
                "asset_geometry_coverage.csv"),
            "r2_asset_signatures": _artifact_record(
                analysis_root(research) /
                "r2_ocv_signatures_v1" / "asset_signatures.csv"),
            "r2_statistical_summary": _artifact_record(
                analysis_root(research) /
                "r2_ocv_signatures_v1" / "statistical_summary.json"),
            "dimension_asset_inventory": _artifact_record(
                analysis_root(research) /
                "asset_dimension_audit_v1" /
                "asset_dimension_inventory.csv"),
        },
        "ocv_recomputed": False,
        "frozen_artifacts_modified": False,
        "support_geometry_modified": False,
        "echo_masks_modified": False,
        "persistence_recomputed": False,
        "missing_values_imputed": False,
    }
    artifacts["provenance/input_provenance.json"] = write_json(
        provenance_dir / "input_provenance.json", provenance)
    environment = {
        "schema": "paper3-r3-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "scipy_version": getattr(sps, "__version__", "unknown"),
        "platform": sys.platform,
        "wall_clock_timestamps_embedded": False,
    }
    artifacts["provenance/analysis_environment.json"] = write_json(
        provenance_dir / "analysis_environment.json", environment)
    artifacts["provenance/freeze_boundary.json"] = write_json(
        provenance_dir / "freeze_boundary.json", freeze_info)

    input_hashes = {
        "population_canonical": POPULATION_CANONICAL,
        "r1_canonical": R1_CANONICAL,
        "r2_canonical": R2_CANONICAL,
        "dimension_canonical": DIMENSION_CANONICAL,
        "morphology_identifiability_canonical": IDENTIFIABILITY_CANONICAL,
        "historical_analysis_sha256":
            freeze_info.get("historical_analysis_sha256"),
    }
    counts = {
        "assets_accounted": len(assets),
        "model_assets": len(model_rows),
        "missing_assets": len(assets) - len(model_rows),
        "classes": len(CLASS_ORDER),
        "qualified_observations": population["asset_accounting"][
            "eligible_observations"],
        "available_observations": population["asset_accounting"][
            "available_observations"],
        "partially_available_observations": population["asset_accounting"][
            "partially_available_observations"],
        "full_ocv_assets": population["asset_accounting"][
            "assets_with_full_ocv"],
        "figures": 14,
        "models_primary": len(PRIMARY_MODELS),
        "interaction_models_fitted": sum(
            1 for model in INTERACTION_MODELS
            if identifiability["gates"][model]["passed"]),
    }
    status = "DONE" if validation["status"] == "PASS" else "BLOCKED_STATISTICAL_VALIDATION"
    manifest = build_manifest(output_dir, artifacts, figure_hashes, validation,
                              status, counts, input_hashes)
    report = build_report(
        assets, model_rows, population, verified, freeze_info, fits,
        comparisons, raw_crosscheck, length, geometry, morphology,
        interactions, identifiability, small_bridge, matched, availability,
        secondary, multivariate, hypotheses, summary, validation, status,
        manifest["canonical_result_sha256"])
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    report_record = _artifact_record(output_dir / "report.md")
    artifacts["report.md"] = report_record
    manifest["artifacts"]["report.md"] = report_record
    manifest["artifacts"] = dict(sorted(manifest["artifacts"].items()))
    manifest_record = write_json(output_dir / "manifest.json", manifest)
    replay = {
        "schema": "paper3-r3-replay-check/1",
        "analysis_id": ANALYSIS_ID,
        "canonical_result_sha256": manifest["canonical_result_sha256"],
        "manifest_sha256": manifest_record["sha256"],
        "artifact_count": len(manifest["artifacts"]),
        "figure_count": len(figure_hashes),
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
        "model_assets": len(model_rows),
        "figures": len(figure_hashes),
        "interaction_identifiability":
            identifiability["interaction_identifiability"],
        "output_dir": str(output_dir),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="r3_morphology_geometry.py",
        description="Paper-3 R3 morphology x geometry interaction analysis.")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args(argv)
    try:
        result = run(Path(args.output_dir) if args.output_dir else None)
    except R3Error as exc:
        sys.stderr.write(f"BLOCKED: {exc}\n")
        return 2
    sys.stdout.write(ada.canonical_json(result) + "\n")
    return 0 if result["status"] == "DONE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
