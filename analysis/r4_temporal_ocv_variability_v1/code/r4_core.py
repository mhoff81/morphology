#!/usr/bin/env python3
"""Paper-3 R4 temporal OCV variability analysis: core functions.

Read-only analysis of the frozen 238-bridge corrected OCV population.  OCV
values, masks, support geometry, persistence and every frozen artifact are
consumed exactly as materialized.  No value is recomputed or imputed.
"""
from __future__ import annotations

import csv
import datetime as dt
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

_HERE = Path(__file__).resolve()
_ANALYSIS_DIR = _HERE.parents[2]
_DIMENSION_CODE = _ANALYSIS_DIR / "asset_dimension_audit_v1" / "code"
for _path in (_ANALYSIS_DIR, _DIMENSION_CODE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
from analysis_paths import analysis_root  # noqa: E402
import asset_dimension_audit as ada  # noqa: E402

ANALYSIS_ID = "r4_temporal_ocv_variability_v1"
SCHEMA = "paper3-r4-temporal-ocv-variability/1"
MANIFEST_SCHEMA = "paper3-r4-temporal-ocv-variability-manifest/1"

POPULATION_CANONICAL = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
R1_CANONICAL = (
    "90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2")
R2_CANONICAL = (
    "e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8")
R3_CANONICAL = (
    "8cd54184a542119554306f0f8228bd88e235161dd9573dd60fe5decfecc5bd86")
DIMENSION_CANONICAL = (
    "0dcca2a06e6baacedffa4befbe8bf0e82005322056df55ee647b371b916d1606")
IDENTIFIABILITY_CANONICAL = (
    "ed0acbd6fca505915f46c0f3be3ac3f3f24c99a86f37a4885c988dbecbb4f18d")
TRUSS_CANONICAL = (
    "bc8d54bd7c827ff0448f5bcd853755772e3081051976cd7783b06dfb91f15123")
HISTORICAL_ANALYSIS_SHA = (
    "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")

CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
EXPECTED_CLASS_COUNTS = {
    "ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22, "FRAME": 50,
    "PLATE_GIRDER": 50, "TRUSS": 50,
}
SPATIAL_METRICS = ["A", "D", "F", "S"]
BEHAVIOURAL_METRICS = ["P", "gamma2"]
ALL_METRICS = ["A", "D", "F", "S", "P", "gamma2"]
SPATIAL_BEHAVIOURAL_CONTRACT = ["A", "D", "F", "S", "gamma2"]
QUALIFIED_STATUSES = ("AVAILABLE", "PARTIALLY_AVAILABLE")
FULL_STATUS = "AVAILABLE"
NO_ECHO_RAW = "NOT_AVAILABLE"
STATUS_MAP = {
    "AVAILABLE": "AVAILABLE",
    "PARTIALLY_AVAILABLE": "PARTIALLY_AVAILABLE",
    "NOT_AVAILABLE": "NO_QUALIFIED_ECHO",
    "NOT_ASSESSABLE": "NOT_ASSESSABLE",
}
CANONICAL_STATUSES = [
    "AVAILABLE", "PARTIALLY_AVAILABLE", "NO_QUALIFIED_ECHO", "NOT_ASSESSABLE"]

EXPECTED_ASSETS = 238
EXPECTED_OBSERVATIONS = 25887
EXPECTED_QUALIFIED = 6832
EXPECTED_FULL = 3558
EXPECTED_PERSISTENCE_SERIES = 186

# Predeclared study-design eligibility thresholds.  These are fixed before
# inspecting any temporal outcome pattern.
MIN_DISTRIBUTION_N = 5
MIN_CONFIRMATORY_N = 8
MIN_DEPENDENCE_N = 8
MIN_DEPENDENCE_SPAN_DAYS = 180.0
MIN_STATIONARITY_N = 5
MIN_DEPARTURE_N = 8
MIN_REFERENCE_N = 5
MIN_EVALUATION_N = 3
MIN_R5_SPAN_DAYS = 365.0
MIN_RATE_INTERVAL_DAYS = 1.0

# Predeclared diagnostic constants (not optimized on observed trajectories).
STATIONARITY_WINDOW_DAYS = 180.0
STATIONARITY_DRIFT_RHO = 0.50
STATIONARITY_SPLIT_MAD = 2.5
STATIONARITY_ROLLING_MAD = 4.0
STATIONARITY_DISPERSION_RATIO = 3.0
DEPARTURE_MAD_MULTIPLIER = 3.0
DEPARTURE_MIN_CONSECUTIVE = 2
DEPARTURE_SPLIT_MAD = 3.0
DEPARTURE_WINDOW_OBS = 3
DEPARTURE_WINDOW_RATIO = 3.0
COUNT_SENSITIVITY_N = 5
BOOTSTRAP_REPLICATES = 2000
SUBSAMPLE_REPLICATES = 200
PERMUTATION_REPLICATES = 200

NEAR_ZERO = 1e-12
RATE_YEAR_DAYS = 365.25


class R4Error(RuntimeError):
    pass


def research_root() -> Path:
    return Path(__file__).resolve().parents[3]


# ---------------------------------------------------------------------------
# serialization and hashing
# ---------------------------------------------------------------------------
def to_jsonable(value):
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    return value


def canonical_json(value) -> str:
    return json.dumps(to_jsonable(value), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = canonical_json(value).encode("utf-8")
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(payload)
    os.replace(staged, path)
    return {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def display(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (float, np.floating)):
        return format(float(value), ".17g")
    return str(value)


def write_csv(path: Path, fieldnames, rows) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({field: display(row.get(field))
                             for field in fieldnames})
    os.replace(staged, path)
    return {"bytes": path.stat().st_size, "sha256": file_sha256(path)}


def read_json(path: Path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def read_rows(path: Path):
    with open(path, "r", newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# ---------------------------------------------------------------------------
# deterministic numeric helpers
# ---------------------------------------------------------------------------
def number(value, default=None):
    if value is None or value == "":
        return default
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return result if math.isfinite(result) else default


def safe_div(numerator, denominator):
    if numerator is None or denominator is None:
        return None
    if abs(denominator) <= NEAR_ZERO:
        return None
    result = numerator / denominator
    return result if math.isfinite(result) else None


def quantile(values, percent):
    return float(np.percentile(np.asarray(values, dtype=float), percent,
                               method="linear"))


def describe(values):
    data = sorted(float(value) for value in values)
    if not data:
        return {"n": 0}
    if len(data) == 1:
        return {
            "n": 1, "min": data[0], "q1": data[0], "median": data[0],
            "q3": data[0], "max": data[0], "mean": data[0], "sd": 0.0,
            "iqr": 0.0, "mad": 0.0, "robust_sd": 0.0,
            "p10": data[0], "p90": data[0], "qrange": 0.0,
        }
    q1, _q2, q3 = statistics.quantiles(data, n=4, method="inclusive")
    median = statistics.median(data)
    mad = statistics.median([abs(value - median) for value in data])
    return {
        "n": len(data),
        "min": data[0],
        "q1": q1,
        "median": median,
        "q3": q3,
        "max": data[-1],
        "mean": statistics.fmean(data),
        "sd": statistics.stdev(data),
        "iqr": q3 - q1,
        "mad": mad,
        "robust_sd": 1.4826 * mad,
        "p10": quantile(data, 10.0),
        "p90": quantile(data, 90.0),
        "qrange": quantile(data, 90.0) - quantile(data, 10.0),
    }


def relative_dispersion(values):
    summary = describe(values)
    if summary["n"] < 2:
        return {"relative_dispersion": None, "relative_iqr": None,
                "coefficient_of_variation": None,
                "dispersion_scale": "insufficient"}
    median = summary["median"]
    if abs(median) > NEAR_ZERO:
        relative = safe_div(summary["robust_sd"], abs(median))
        rel_iqr = safe_div(summary["iqr"], abs(median))
        scale = "robust_sd_over_abs_median"
    else:
        relative = None
        rel_iqr = None
        scale = "undefined_zero_median"
    cv = safe_div(summary["sd"], summary["mean"]) if \
        summary["mean"] is not None and abs(summary["mean"]) > NEAR_ZERO else None
    return {
        "relative_dispersion": relative,
        "relative_iqr": rel_iqr,
        "coefficient_of_variation": cv,
        "dispersion_scale": scale,
    }


def percent_rank(values):
    data = np.asarray(values, dtype=float)
    return sps.rankdata(data) / len(data)


def spearman(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 3 or len(y) < 3:
        return {"rho": None, "p": None, "n": int(len(x))}
    if np.allclose(x, x[0]) or np.allclose(y, y[0]):
        return {"rho": None, "p": None, "n": int(len(x)),
                "reason": "constant_input"}
    result = sps.spearmanr(x, y)
    if not np.isfinite(result.statistic):
        return {"rho": None, "p": None, "n": int(len(x))}
    return {"rho": float(result.statistic), "p": float(result.pvalue),
            "n": int(len(x))}


def pearson(x, y):
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    if len(x) < 3 or len(y) < 3:
        return {"r": None, "p": None, "n": int(len(x))}
    result = sps.pearsonr(x, y)
    return {"r": float(result.statistic), "p": float(result.pvalue),
            "n": int(len(x))}


def cliffs_delta(left, right):
    a = list(left)
    b = list(right)
    if not a or not b:
        return None
    greater = sum(1 for x in a for y in b if x > y)
    less = sum(1 for x in a for y in b if x < y)
    return (greater - less) / (len(a) * len(b))


def rank_biserial_paired(differences):
    nonzero = [float(value) for value in differences if value != 0]
    if not nonzero:
        return 0.0
    ranks = sps.rankdata(np.abs(nonzero))
    positive = sum(rank for rank, value in zip(ranks, nonzero) if value > 0)
    negative = sum(rank for rank, value in zip(ranks, nonzero) if value < 0)
    total = positive + negative
    return (positive - negative) / total if total else 0.0


def kruskal(values_by_group):
    groups = [list(values) for values in values_by_group if len(values) >= 2]
    if len(groups) < 2:
        return {"H": None, "p": None, "epsilon_squared": None,
                "groups": len(groups)}
    result = sps.kruskal(*groups)
    n = sum(len(group) for group in groups)
    epsilon = ((result.statistic - len(groups) + 1) / (n - len(groups))
               if n > len(groups) else None)
    return {"H": float(result.statistic), "p": float(result.pvalue),
            "epsilon_squared": float(epsilon) if epsilon is not None else None,
            "groups": len(groups), "n": int(n)}


def mannwhitney(left, right):
    if len(left) < 2 or len(right) < 2:
        return {"U": None, "p": None}
    result = sps.mannwhitneyu(left, right, alternative="two-sided")
    return {"U": float(result.statistic), "p": float(result.pvalue)}


def wilcoxon(differences):
    data = [float(value) for value in differences]
    if not data:
        return {"statistic": None, "p": None, "method": "empty"}
    if all(value == 0.0 for value in data):
        return {"statistic": 0.0, "p": 1.0, "method": "all_zero"}
    try:
        result = sps.wilcoxon(data, zero_method="wilcox", method="auto")
        return {"statistic": float(result.statistic),
                "p": float(result.pvalue), "method": "wilcoxon"}
    except Exception:
        return {"statistic": None, "p": None, "method": "not_estimable"}


def seed_int(material: str) -> int:
    return int(hashlib.sha256(material.encode("utf-8")).hexdigest()[:16], 16)


def bootstrap_stat(values, statistic_fn, seed_material,
                   replicates=BOOTSTRAP_REPLICATES):
    data = list(values)
    if not data:
        return {"low": None, "high": None, "median": None,
                "valid_replicates": 0}
    rng = random.Random(seed_int(seed_material))
    out = []
    for _ in range(replicates):
        sample = [data[rng.randrange(len(data))] for _ in range(len(data))]
        value = statistic_fn(sample)
        if value is not None and math.isfinite(float(value)):
            out.append(float(value))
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


def bootstrap_median(values, seed_material, replicates=BOOTSTRAP_REPLICATES):
    return bootstrap_stat(values, lambda sample: statistics.median(sample),
                          seed_material, replicates)


def bootstrap_median_difference(left, right, seed_material,
                                replicates=BOOTSTRAP_REPLICATES):
    a = list(left)
    b = list(right)
    if not a or not b:
        return {"low": None, "high": None, "median": None,
                "valid_replicates": 0}
    rng = random.Random(seed_int(seed_material))
    out = []
    for _ in range(replicates):
        sa = [a[rng.randrange(len(a))] for _ in range(len(a))]
        sb = [b[rng.randrange(len(b))] for _ in range(len(b))]
        out.append(float(np.median(sa)) - float(np.median(sb)))
    out.sort()
    return {
        "low": out[int(0.025 * (len(out) - 1))],
        "high": out[int(0.975 * (len(out) - 1))],
        "median": out[int(0.5 * (len(out) - 1))],
        "valid_replicates": len(out),
    }


def ols_hc3(X, y):
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    fit = ada.ols_fit(X, y)
    if not fit.get("estimable"):
        return {"estimable": False, "n": int(len(y)),
                "n_parameters": int(X.shape[1])}
    n, p = X.shape
    if np.linalg.matrix_rank(X) < p:
        return {"estimable": False, "n": n, "n_parameters": p,
                "reason": "rank_deficient"}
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
    return {
        "estimable": True,
        "n": n,
        "n_parameters": p,
        "rank": int(np.linalg.matrix_rank(X)),
        "beta": [float(value) for value in fit["beta"]],
        "se_hc3": [float(value) for value in se],
        "t_hc3": [float(value) for value in t_values],
        "p_hc3": [float(value) for value in p_values],
        "ci_low": [float(value) for value in fit["beta"] - 1.96 * se],
        "ci_high": [float(value) for value in fit["beta"] + 1.96 * se],
        "r2": float(fit["r2"]),
        "adjusted_r2": (float(fit["adjusted_r2"])
                        if fit.get("adjusted_r2") is not None else None),
        "sse": float(fit["sse"]),
        "residual": residual,
    }


def partial_f_test(reduced, full):
    if not reduced.get("estimable") or not full.get("estimable"):
        return None
    df1 = full["n_parameters"] - reduced["n_parameters"]
    df2 = full["n"] - full["n_parameters"]
    if df1 <= 0 or df2 <= 0 or full["sse"] <= 0 or reduced["sse"] <= 0:
        return None
    F = ((reduced["sse"] - full["sse"]) / df1) / (full["sse"] / df2)
    return {
        "F": float(F), "df1": int(df1), "df2": int(df2),
        "p": float(sps.f.sf(F, df1, df2)),
        "partial_r2": float((reduced["sse"] - full["sse"]) / reduced["sse"]),
        "delta_r2": float(full["r2"] - reduced["r2"]),
        "delta_adjusted_r2": (
            float(full["adjusted_r2"] - reduced["adjusted_r2"])
            if full.get("adjusted_r2") is not None and
            reduced.get("adjusted_r2") is not None else None),
    }


def zscore(values, mean=None, sd=None):
    data = np.asarray(values, dtype=float)
    if mean is None:
        mean = float(data.mean())
    if sd is None:
        sd = float(data.std(ddof=0))
    if sd <= NEAR_ZERO:
        sd = 1.0
    return (data - mean) / sd, mean, sd


def fit_model(rows, y, terms):
    """Fit y ~ terms where terms is a list of (label, function(row)->float)."""
    X = np.column_stack([[1.0] * len(rows)] +
                        [[float(fn(row)) for row in rows]
                         for _label, fn in terms])
    fit = ols_hc3(X, y)
    labels = ["intercept"] + [label for label, _fn in terms]
    if not fit.get("estimable"):
        return {"estimable": False, "labels": labels,
                "n": int(len(rows)),
                "n_parameters": int(X.shape[1])}
    fit["labels"] = labels
    return fit


def coefficient_records(fit):
    if not fit.get("estimable"):
        return []
    records = []
    for index, label in enumerate(fit["labels"]):
        records.append({
            "term": label,
            "beta": fit["beta"][index],
            "se_hc3": fit["se_hc3"][index],
            "ci_low": fit["ci_low"][index],
            "ci_high": fit["ci_high"][index],
            "p": fit["p_hc3"][index],
        })
    return records


def clean_fit(fit):
    if not fit.get("estimable"):
        return {"estimable": False, "n": fit.get("n"),
                "n_parameters": fit.get("n_parameters"),
                "reason": fit.get("reason", "not_estimable")}
    return {
        "estimable": True,
        "n": fit["n"],
        "n_parameters": fit["n_parameters"],
        "rank": fit["rank"],
        "r2": fit["r2"],
        "adjusted_r2": fit["adjusted_r2"],
        "coefficients": coefficient_records(fit),
    }


# ---------------------------------------------------------------------------
# integrity verification
# ---------------------------------------------------------------------------
def verify_manifest_canonical(manifest, expected, label, exclude=()):
    excluded = {"canonical_result_sha256", *exclude}
    body = {key: value for key, value in manifest.items()
            if key not in excluded}
    recomputed = sha256_json(body)
    stored = manifest.get("canonical_result_sha256")
    manifest_body = {key: value for key, value in manifest.items()
                     if key not in ("manifest_sha256", "paths")}
    manifest_hash_ok = sha256_json(manifest_body) == manifest.get(
        "manifest_sha256")
    return {
        "label": label,
        "recomputed": recomputed,
        "stored": stored,
        "expected": expected,
        "canonical_match": recomputed == stored == expected,
        "manifest_hash_match": manifest_hash_ok,
        "status": "PASS" if (recomputed == stored == expected and
                             manifest_hash_ok) else "FAIL",
    }


def verify_artifacts(root: Path, manifest) -> dict:
    failures = []
    checked = 0
    for name, record in sorted((manifest.get("artifacts") or {}).items()):
        path = root / name
        checked += 1
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif file_sha256(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return {"artifacts_checked": checked, "failures": failures,
            "status": "PASS" if not failures else "FAIL"}


def historical_freeze_info(bootstrap=False):
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if not scripts.is_dir():
        return {"status": "FAIL", "error": "private scripts not available",
                "audit_directory_registered": False, "bootstrap": bootstrap}
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _ocv_reproducibility as repro
    from _research_paths import DEFAULT_RESEARCH_ROOT
    verification = repro.verify_historical_analysis_freeze(
        Path(DEFAULT_RESEARCH_ROOT))
    relocated = repro.verify_relocated_analysis_stages(
        Path(DEFAULT_RESEARCH_ROOT))
    registered = list(repro.RELOCATED_ANALYSIS_STAGES)
    status = ("PASS" if verification.get("status") == "PASS" and
              relocated.get("status") == "PASS" else "FAIL")
    if bootstrap and status != "PASS":
        failures = relocated.get("failures") or []
        unrelated = [item for item in failures
                     if item.get("stage") != ANALYSIS_ID]
        unexpected = [name for name in
                      (relocated.get("unexpected_analysis_dirs") or [])
                      if name != ANALYSIS_ID]
        if (verification.get("status") == "PASS" and not unrelated and
                not unexpected and not relocated.get("old_path_failures")):
            status = "PASS"
    return {
        "schema": "paper3-r4-temporal-ocv-variability-freeze-boundary/1",
        "status": status,
        "bootstrap_mode": bool(bootstrap),
        "historical_analysis_sha256":
            (verification.get("hashed_inventory") or {}).get("sha256"),
        "expected_historical_analysis_sha256": HISTORICAL_ANALYSIS_SHA,
        "historical_record_match": verification.get("record_match"),
        "registered_additive_directories": registered,
        "audit_directory": f"analysis/{ANALYSIS_ID}",
        "audit_directory_registered": ANALYSIS_ID in registered,
        "relocated_analysis_status": relocated.get("status"),
        "relocated_analysis_failures": relocated.get("failures"),
        "relocated_stage_count": relocated.get("stage_count"),
        "unexpected_analysis_dirs": relocated.get("unexpected_analysis_dirs"),
        "required_file_checks": verification.get("required_file_checks"),
        "invalid_additive_entries":
            verification.get("invalid_additive_entries"),
        "conservation_note": (
            "Historical data/analysis contains only frozen historical "
            "artifacts. Versioned stages are verified independently under "
            "analysis/ with no wildcard exclusions."),
    }


def verify_inputs(research: Path) -> dict:
    data = research / "data"
    analysis = analysis_root(research)
    population = data / "21_corrected_ocv_population"
    r1 = analysis / "r1_observability_coverage_v1"
    r2 = analysis / "r2_ocv_signatures_v1"
    r3 = analysis / "r3_morphology_geometry_v1"
    dimension = analysis / "asset_dimension_audit_v1"
    identifiability = analysis / "morphology_identifiability_v1"
    truss = analysis / "truss_length_matched_v1"
    morphology = data / "morphology"

    checks = []

    def record(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})
        if not condition:
            raise R4Error(f"input verification failed: {name}: {detail}")

    population_manifest = read_json(population / "manifest.json")
    body = {key: value for key, value in population_manifest.items()
            if key != "canonical_full_run_sha256"}
    population_canonical = sha256_json(body)
    record("population_canonical",
           population_canonical ==
           population_manifest.get("canonical_full_run_sha256") ==
           POPULATION_CANONICAL, {"recomputed": population_canonical})
    record("population_status",
           population_manifest.get("status") == "FROZEN",
           {"status": population_manifest.get("status")})
    counts = population_manifest.get("counts", {})
    record("population_assets", counts.get("assets") == EXPECTED_ASSETS,
           {"assets": counts.get("assets")})
    record("population_observations",
           counts.get("observations") == EXPECTED_OBSERVATIONS,
           {"observations": counts.get("observations")})
    record("population_ocv_masks", counts.get("ocv_masks") == 16772,
           {"ocv_masks": counts.get("ocv_masks")})
    record("population_qualified_observations",
           counts.get("ocv_available", 0) +
           counts.get("partially_available", 0) == EXPECTED_QUALIFIED,
           {"qualified": counts.get("ocv_available", 0) +
            counts.get("partially_available", 0)})
    record("population_available", counts.get("ocv_available") == 3558,
           {"available": counts.get("ocv_available")})
    record("population_partial",
           counts.get("partially_available") == 3274,
           {"partial": counts.get("partially_available")})
    record("population_persistence",
           counts.get("persistence_series") == EXPECTED_PERSISTENCE_SERIES,
           {"persistence_series": counts.get("persistence_series")})

    stage_checks = {}
    stages = (
        ("r1_observability_coverage_v1", r1, R1_CANONICAL, False),
        ("r2_ocv_signatures_v1", r2, R2_CANONICAL, False),
        ("morphology_identifiability_v1", identifiability,
         IDENTIFIABILITY_CANONICAL, False),
        ("r3_morphology_geometry_v1", r3, R3_CANONICAL, True),
        ("asset_dimension_audit_v1", dimension, DIMENSION_CANONICAL, True),
        ("truss_length_matched_v1", truss, TRUSS_CANONICAL, True),
    )
    for label, root, expected, requires_freeze in stages:
        manifest = read_json(root / "manifest.json")
        stored = manifest.get("canonical_result_sha256")
        manifest_hash_status = "NOT_DECLARED"
        if manifest.get("manifest_sha256") is not None:
            body = {key: value for key, value in manifest.items()
                    if key not in ("manifest_sha256", "paths")}
            manifest_hash_status = (
                "PASS" if sha256_json(body) == manifest["manifest_sha256"]
                else "FAIL")
        check = {
            "label": label,
            "stored": stored,
            "expected": expected,
            "canonical_match": stored == expected,
            "manifest_sha256_status": manifest_hash_status,
            "artifact_check": verify_artifacts(root, manifest),
            "validation_status": read_json(
                root / "validation.json").get("status"),
            "freeze_boundary_status": manifest.get(
                "freeze_boundary_status"),
        }
        check["status"] = "PASS" if (
            check["canonical_match"] and
            check["manifest_sha256_status"] != "FAIL" and
            check["artifact_check"]["status"] == "PASS" and
            check["validation_status"] == "PASS" and
            (not requires_freeze or
             check["freeze_boundary_status"] == "PASS")) else "FAIL"
        stage_checks[label] = check
        record(f"{label}_integrity", check["status"] == "PASS", check)

    freeze_path = morphology / "morphology_sample_freeze_v1.json"
    population_path = morphology / "morphology_population.csv"
    freeze = read_json(freeze_path)
    selected = sorted(freeze.get("selected_study_asset_ids") or [])
    record("morphology_selected_count", len(selected) == EXPECTED_ASSETS,
           {"selected": len(selected)})
    record("morphology_selected_hash",
           sha256_json(selected) ==
           freeze.get("selected_study_asset_ids_sha256"),
           {"selected_hash": sha256_json(selected)})
    record("morphology_population_hash",
           file_sha256(population_path) ==
           freeze.get("canonical_population_sha256"),
           {"sha256": file_sha256(population_path)})

    return {
        "research_root": str(research),
        "population_manifest": population_manifest,
        "population_manifest_sha256": file_sha256(
            population / "manifest.json"),
        "population_canonical": population_canonical,
        "stage_manifest_sha256": {
            label: file_sha256(
                (r1 if label == "r1_observability_coverage_v1" else
                 r2 if label == "r2_ocv_signatures_v1" else
                 r3 if label == "r3_morphology_geometry_v1" else
                 dimension if label == "asset_dimension_audit_v1" else
                 identifiability if label ==
                 "morphology_identifiability_v1" else truss) /
                "manifest.json")
            for label in stage_checks},
        "stage_checks": stage_checks,
        "morphology_freeze": freeze,
        "morphology_population_sha256": file_sha256(population_path),
        "selected_ids": selected,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# temporal contract and loading
# ---------------------------------------------------------------------------
def parse_timestamp(value):
    if not value:
        raise R4Error("missing acquisition timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def iso_timestamp(value):
    if value is None:
        return None
    return value.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def day_gaps(timestamps):
    if len(timestamps) < 2:
        return []
    ordered = sorted(timestamps)
    return [(right - left).total_seconds() / 86400.0
            for left, right in zip(ordered, ordered[1:])]


def gap_summary(timestamps):
    gaps = day_gaps(timestamps)
    if not gaps:
        return {"n": 0, "median": None, "maximum": None, "minimum": None}
    return {
        "n": len(gaps),
        "median": float(statistics.median(gaps)),
        "maximum": float(max(gaps)),
        "minimum": float(min(gaps)),
    }




def detect_duplicate_acquisitions(records):
    """Detect duplicate acquisition identities within the same asset."""
    seen = {}
    duplicates = []
    for record in sorted(records, key=lambda row: (
            row["asset_id"], row["timestamp"], row["acquisition_id"])):
        key = (record["asset_id"], record["acquisition_id"])
        if key in seen:
            duplicates.append({
                "asset_id": record["asset_id"],
                "acquisition_id": record["acquisition_id"],
                "timestamp": record["timestamp_text"],
                "first_timestamp": seen[key],
            })
        else:
            seen[key] = record["timestamp_text"]
    return duplicates


def build_temporal_contract():
    return {
        "schema": "paper3-r4-temporal-contract/1",
        "analysis_id": ANALYSIS_ID,
        "ocv_dimensions": ["A", "D", "F", "S", "P", "gamma2"],
        "ocv_contract": {
            "gamma2": "frozen OCV gamma2 metric; not interferometric coherence",
            "P": "frozen OCV persistence; not PS_INSAR persistence",
            "recomputed": False,
            "imputed": False,
        },
        "populations": {
            "A": {
                "description": "all observation records",
                "expected_count": EXPECTED_OBSERVATIONS,
                "used_for": ["availability", "cadence", "missingness",
                             "observation_opportunities"],
            },
            "B": {
                "description": "qualified spatial OCV observations",
                "statuses": list(QUALIFIED_STATUSES),
                "metrics": SPATIAL_BEHAVIOURAL_CONTRACT,
                "expected_count": EXPECTED_QUALIFIED,
            },
            "C": {
                "description": "fully available six-dimensional OCV",
                "statuses": [FULL_STATUS],
                "metrics": ALL_METRICS,
                "expected_count": EXPECTED_FULL,
            },
        },
        "status_semantics": {
            "raw_status_mapping": STATUS_MAP,
            "canonical_statuses": CANONICAL_STATUSES,
            "missing_values": "never imputed or replaced with zero",
        },
        "ordering": [
            "AssetID ascending",
            "timestamp ascending (UTC)",
            "AcquisitionID ascending",
        ],
        "timestamps": "canonical UTC acquisition timestamps",
        "duplicate_policy": (
            "duplicate asset acquisition identities are detected; conflicting "
            "records are not merged or averaged"),
        "interpolation": "none; no artificial regular time series",
        "geometry_group_policy": (
            "each asset currently has one observation-geometry group; "
            "within-asset ASC/DESC effects are not inferred"),
        "study_design_eligibility": {
            "distribution_summary": {
                "eligible_min_n": MIN_DISTRIBUTION_N,
                "limited_min_n": 2,
            },
            "consecutive_differences": {"eligible_min_n": 2},
            "temporal_dependence": {
                "eligible_min_n": MIN_DEPENDENCE_N,
                "eligible_min_span_days": MIN_DEPENDENCE_SPAN_DAYS,
                "limited_min_n": 4,
            },
            "stationarity": {"eligible_min_n": MIN_STATIONARITY_N},
            "sustained_departure": {
                "eligible_min_n": MIN_DEPARTURE_N,
                "limited_min_n": 4,
            },
            "r5_reference_window": {
                "min_reference_n": MIN_REFERENCE_N,
                "min_evaluation_n": MIN_EVALUATION_N,
                "min_span_days": MIN_R5_SPAN_DAYS,
            },
        },
        "predeclared_diagnostic_constants": {
            "stationarity_window_days": STATIONARITY_WINDOW_DAYS,
            "stationarity_drift_rho": STATIONARITY_DRIFT_RHO,
            "stationarity_split_mad": STATIONARITY_SPLIT_MAD,
            "stationarity_rolling_mad": STATIONARITY_ROLLING_MAD,
            "stationarity_dispersion_ratio": STATIONARITY_DISPERSION_RATIO,
            "departure_mad_multiplier": DEPARTURE_MAD_MULTIPLIER,
            "departure_min_consecutive": DEPARTURE_MIN_CONSECUTIVE,
            "departure_split_mad": DEPARTURE_SPLIT_MAD,
            "departure_window_observations": DEPARTURE_WINDOW_OBS,
            "departure_window_ratio": DEPARTURE_WINDOW_RATIO,
            "minimum_rate_interval_days": MIN_RATE_INTERVAL_DAYS,
            "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        },
        "normalization": {
            "primary_cross_dimension": (
                "robust_sd / abs(median) when abs(median) is not near zero"),
            "near_zero_threshold": NEAR_ZERO,
            "raw_values_preserved": True,
            "note": (
                "raw units are retained; unscaled dispersion is not compared "
                "across dimensions with incompatible units"),
        },
        "causal_limits": [
            "no change detection",
            "no anomaly thresholds",
            "no structural damage inference",
            "no event attribution without independent event evidence",
            "no production monitoring eligibility",
        ],
    }


def load_population_observations(research: Path):
    population = research / "data" / "21_corrected_ocv_population"
    rows = read_rows(population / "results" / "corrected_ocv_acquisitions.csv")
    records = []
    for raw in rows:
        timestamp = parse_timestamp(raw["timestamp"])
        records.append({
            "asset_id": raw["AssetID"],
            "geometry_version_id": raw["GeometryVersionID"],
            "observation_geometry_id": raw["ObservationGeometryID"],
            "acquisition_id": raw["AcquisitionID"],
            "timestamp": timestamp,
            "timestamp_text": iso_timestamp(timestamp),
            "orbit_direction": raw["orbit_direction"],
            "relative_orbit": raw["relative_orbit"],
            "subswath": raw["subswath"],
            "polarization": raw["polarization"],
            "source_product_id": raw["source_product_id"],
            "source_sha256": raw["source_sha256"],
            "geometry_sha256": raw["geometry_sha256"],
            "support_status": raw["support_status"],
            "mask_status": raw["mask_status"],
            "raw_ocv_status": raw["OCV_status"],
            "ocv_status": STATUS_MAP.get(raw["OCV_status"],
                                         raw["OCV_status"]),
            "values": {metric: number(raw.get(
                "Gamma2" if metric == "gamma2" else metric))
                       for metric in ALL_METRICS},
            "persistence_contributing_set_sha256":
                raw.get("persistence_contributing_set_sha256"),
            "ocv_sha256": raw["OCV_sha256"],
            "limitations": raw.get("limitations", ""),
        })
    records.sort(key=lambda row: (row["asset_id"], row["timestamp"],
                                  row["acquisition_id"]))
    return records


def load_asset_attributes(research: Path):
    analysis = analysis_root(research)
    dimension = analysis / "asset_dimension_audit_v1"
    r1 = analysis / "r1_observability_coverage_v1"
    lengths = {}
    for row in read_rows(dimension / "results" / "length_assets.csv"):
        lengths[row["asset_id"]] = {
            "morphology_class": row["morphology_class"],
            "documented_length_m": number(row["documented_length_m"]),
            "bridge_azimuth_deg": number(row["bridge_azimuth_deg"]),
            "geometry_centerline_length_m": number(
                row["geometry_centerline_length_m"]),
        }
    geometry = {}
    for row in read_rows(dimension / "results" / "sar_geometry_assets.csv"):
        geometry[row["asset_id"]] = {
            "observation_geometry_id": row["observation_geometry_id"],
            "orbit_direction": row["orbit_direction"],
            "relative_orbit": row["relative_orbit"],
            "subswath": row["subswath"],
            "polarization": row["polarization"],
            "incidence_mid_deg": number(row["incidence_mid_deg"]),
            "range_pixel_spacing_m": number(row["range_pixel_spacing_m"]),
            "azimuth_pixel_spacing_m": number(row["azimuth_pixel_spacing_m"]),
            "relative_orientation_deg": number(row["relative_orientation_deg"]),
        }
    r1_assets = {}
    for row in read_rows(r1 / "asset_coverage.csv"):
        r1_assets[row["asset_id"]] = {
            "persistence_series_count": int(row["persistence_series_count"]),
            "r1_n_observations": int(row["n_observations"]),
            "r1_n_qualified_echo": int(row["n_qualified_echo"]),
            "r1_n_full_ocv": int(row["n_full_ocv"]),
            "r1_assessability_rate": number(row["assessability_rate"]),
        }
    return lengths, geometry, r1_assets, r1


def build_asset_records(research: Path):
    observations = load_population_observations(research)
    duplicates = detect_duplicate_acquisitions(observations)
    if duplicates:
        raise R4Error(
            f"duplicate acquisition identities detected: {duplicates[:3]}")
    lengths, geometry, r1_assets, r1_root = load_asset_attributes(research)
    selected = read_json(
        research / "data" / "morphology" /
        "morphology_sample_freeze_v1.json")["selected_study_asset_ids"]
    selected_set = set(selected)
    by_asset = defaultdict(list)
    for record in observations:
        by_asset[record["asset_id"]].append(record)
    if set(by_asset) != selected_set:
        missing = sorted(selected_set - set(by_asset))
        extra = sorted(set(by_asset) - selected_set)
        raise R4Error(f"asset set mismatch: missing={missing[:3]} "
                      f"extra={extra[:3]}")
    assets = []
    for asset_id in sorted(by_asset):
        rows = sorted(by_asset[asset_id],
                      key=lambda row: (row["timestamp"],
                                       row["acquisition_id"]))
        if asset_id not in lengths or asset_id not in geometry:
            raise R4Error(f"missing asset attributes: {asset_id}")
        length = lengths[asset_id]
        geom = geometry[asset_id]
        qualified = [row for row in rows
                     if row["ocv_status"] in QUALIFIED_STATUSES]
        full = [row for row in rows if row["ocv_status"] == FULL_STATUS]
        all_times = [row["timestamp"] for row in rows]
        qualified_times = [row["timestamp"] for row in qualified]
        full_times = [row["timestamp"] for row in full]
        span = ((all_times[-1] - all_times[0]).total_seconds() / 86400.0
                if len(all_times) > 1 else 0.0)
        all_gaps = gap_summary(all_times)
        qualified_gaps = gap_summary(qualified_times)
        full_gaps = gap_summary(full_times)
        status_counts = Counter(row["ocv_status"] for row in rows)
        asset = {
            "asset_id": asset_id,
            "morphology_class": length["morphology_class"],
            "documented_length_m": length["documented_length_m"],
            "log_length": (math.log(length["documented_length_m"])
                           if length["documented_length_m"] and
                           length["documented_length_m"] > 0 else None),
            "bridge_azimuth_deg": length["bridge_azimuth_deg"],
            "geometry_centerline_length_m":
                length["geometry_centerline_length_m"],
            "observation_geometry_id": geom["observation_geometry_id"],
            "orbit_direction": geom["orbit_direction"],
            "relative_orbit": geom["relative_orbit"],
            "subswath": geom["subswath"],
            "polarization": geom["polarization"],
            "incidence_mid_deg": geom["incidence_mid_deg"],
            "range_pixel_spacing_m": geom["range_pixel_spacing_m"],
            "azimuth_pixel_spacing_m": geom["azimuth_pixel_spacing_m"],
            "relative_orientation_deg": geom["relative_orientation_deg"],
            "observations": rows,
            "n_observations": len(rows),
            "n_qualified": len(qualified),
            "n_full": len(full),
            "n_no_qualified_echo": status_counts.get("NO_QUALIFIED_ECHO", 0),
            "n_not_assessable": status_counts.get("NOT_ASSESSABLE", 0),
            "n_available": status_counts.get("AVAILABLE", 0),
            "n_partially_available": status_counts.get(
                "PARTIALLY_AVAILABLE", 0),
            "first_acquisition": all_times[0],
            "last_acquisition": all_times[-1],
            "span_days": span,
            "median_interval_days_all": all_gaps["median"],
            "max_gap_days_all": all_gaps["maximum"],
            "median_interval_days_qualified": qualified_gaps["median"],
            "max_gap_days_qualified": qualified_gaps["maximum"],
            "median_interval_days_full": full_gaps["median"],
            "max_gap_days_full": full_gaps["maximum"],
            "qualified_density": (len(qualified) / len(rows)
                                  if rows else None),
            "full_density": (len(full) / len(rows) if rows else None),
            "observation_density_per_year": (
                len(rows) / span * RATE_YEAR_DAYS if span > 0 else None),
            "qualified_density_per_year": (
                len(qualified) / span * RATE_YEAR_DAYS if span > 0 else None),
            "persistence_series_count":
                r1_assets.get(asset_id, {}).get("persistence_series_count", 0),
            "geometry_group_count": len({
                row["observation_geometry_id"] for row in rows}),
            "qualified_observations": qualified,
            "full_observations": full,
        }
        assets.append(asset)
    return assets, observations


def metric_values(asset, metric):
    """Return (timestamp, acquisition_id, value, status) valid observations."""
    if metric == "P":
        rows = asset["full_observations"]
    else:
        rows = asset["qualified_observations"]
    result = []
    for row in rows:
        value = row["values"].get(metric)
        if value is None:
            continue
        result.append((row["timestamp"], row["acquisition_id"], value,
                       row["ocv_status"]))
    result.sort(key=lambda item: (item[0], item[1]))
    return result


def metric_availability(asset, metric):
    values = metric_values(asset, metric)
    return len(values)


# ---------------------------------------------------------------------------
# coverage and variability
# ---------------------------------------------------------------------------
def build_temporal_coverage(assets):
    rows = []
    for asset in assets:
        rows.append({
            "asset_id": asset["asset_id"],
            "morphology_class": asset["morphology_class"],
            "observation_geometry_id": asset["observation_geometry_id"],
            "orbit_direction": asset["orbit_direction"],
            "relative_orbit": asset["relative_orbit"],
            "documented_length_m": asset["documented_length_m"],
            "first_acquisition": iso_timestamp(asset["first_acquisition"]),
            "last_acquisition": iso_timestamp(asset["last_acquisition"]),
            "observation_span_days": asset["span_days"],
            "total_observation_count": asset["n_observations"],
            "qualified_observation_count": asset["n_qualified"],
            "full_ocv_observation_count": asset["n_full"],
            "no_qualified_echo_count": asset["n_no_qualified_echo"],
            "not_assessable_count": asset["n_not_assessable"],
            "median_acquisition_interval_days":
                asset["median_interval_days_all"],
            "maximum_acquisition_gap_days": asset["max_gap_days_all"],
            "median_qualified_gap_days":
                asset["median_interval_days_qualified"],
            "maximum_qualified_gap_days":
                asset["max_gap_days_qualified"],
            "median_full_ocv_gap_days": asset["median_interval_days_full"],
            "maximum_full_ocv_gap_days": asset["max_gap_days_full"],
            "qualified_observation_density": asset["qualified_density"],
            "full_ocv_density": asset["full_density"],
            "temporal_observation_density_per_year":
                asset["observation_density_per_year"],
            "qualified_observation_density_per_year":
                asset["qualified_density_per_year"],
            "persistence_series_count": asset["persistence_series_count"],
            "geometry_group_count": asset["geometry_group_count"],
            "coverage_status": (
                "FULL_OCV" if asset["n_full"] >= MIN_DISTRIBUTION_N
                else "QUALIFIED_SPATIAL_OCV" if
                asset["n_qualified"] >= MIN_DISTRIBUTION_N
                else "LIMITED_TEMPORAL_EVIDENCE" if asset["n_qualified"] >= 2
                else "INSUFFICIENT_TEMPORAL_EVIDENCE"),
        })
    return rows


def variability_eligibility(n, metric):
    if n >= MIN_DISTRIBUTION_N:
        return "ELIGIBLE"
    if n >= 2:
        return "LIMITED_EVIDENCE"
    return "INSUFFICIENT_OBSERVATIONS"


def build_asset_variability(assets):
    rows = []
    for asset in assets:
        for metric in ALL_METRICS:
            values = metric_values(asset, metric)
            numbers = [value for _ts, _acq, value, _status in values]
            summary = describe(numbers)
            dispersion = relative_dispersion(numbers)
            eligibility = variability_eligibility(len(numbers), metric)
            row = {
                "asset_id": asset["asset_id"],
                "morphology_class": asset["morphology_class"],
                "documented_length_m": asset["documented_length_m"],
                "log_length": asset["log_length"],
                "orbit_direction": asset["orbit_direction"],
                "relative_orbit": asset["relative_orbit"],
                "incidence_mid_deg": asset["incidence_mid_deg"],
                "metric": metric,
                "n_full": asset["n_full"],
                "qualified_density": asset["qualified_density"],
                "full_density": asset["full_density"],
                "median_interval_days_all":
                    asset["median_interval_days_all"],
                "max_gap_days_all": asset["max_gap_days_all"],
                "median_interval_days_qualified":
                    asset["median_interval_days_qualified"],
                "max_gap_days_qualified":
                    asset["max_gap_days_qualified"],
                "persistence_series_count":
                    asset["persistence_series_count"],
                "valid_observation_count": len(numbers),
                "metric_availability": (
                    "AVAILABLE" if numbers else "UNAVAILABLE"),
                "first_valid_acquisition": (
                    iso_timestamp(values[0][0]) if values else None),
                "last_valid_acquisition": (
                    iso_timestamp(values[-1][0]) if values else None),
                "temporal_span_days": (
                    (values[-1][0] - values[0][0]).total_seconds() / 86400.0
                    if len(values) > 1 else 0.0),
                "eligibility": eligibility,
                "zero_variance": (len(numbers) >= 2 and
                                  max(numbers) == min(numbers)),
                "dispersion_scale": dispersion["dispersion_scale"],
                "relative_dispersion": dispersion["relative_dispersion"],
                "relative_iqr": dispersion["relative_iqr"],
                "coefficient_of_variation":
                    dispersion["coefficient_of_variation"],
            }
            for key in ("min", "q1", "median", "q3", "max", "mean", "sd",
                        "iqr", "mad", "robust_sd", "p10", "p90", "qrange"):
                row[key] = summary.get(key)
            rows.append(row)
    return rows


def build_temporal_differences(assets):
    rows = []
    for asset in assets:
        for metric in ALL_METRICS:
            values = metric_values(asset, metric)
            for previous, current in zip(values, values[1:]):
                prev_ts, prev_acq, prev_value, prev_status = previous
                curr_ts, curr_acq, curr_value, curr_status = current
                elapsed = (curr_ts - prev_ts).total_seconds() / 86400.0
                delta = curr_value - prev_value
                rate = (delta / elapsed * RATE_YEAR_DAYS
                        if elapsed >= MIN_RATE_INTERVAL_DAYS else None)
                rows.append({
                    "asset_id": asset["asset_id"],
                    "metric": metric,
                    "previous_acquisition_id": prev_acq,
                    "current_acquisition_id": curr_acq,
                    "previous_timestamp": iso_timestamp(prev_ts),
                    "current_timestamp": iso_timestamp(curr_ts),
                    "elapsed_days": elapsed,
                    "delta": delta,
                    "absolute_change": abs(delta),
                    "rate_per_year": rate,
                    "previous_ocv_status": prev_status,
                    "current_ocv_status": curr_status,
                    "observation_geometry_id":
                        asset["observation_geometry_id"],
                    "orbit_direction": asset["orbit_direction"],
                    "provenance": (
                        "corrected_ocv_acquisitions.csv; consecutive valid "
                        "observations; no interpolation"),
                })
    rows.sort(key=lambda row: (row["asset_id"], row["metric"],
                               row["previous_timestamp"],
                               row["current_timestamp"]))
    return rows


# ---------------------------------------------------------------------------
# temporal dependence
# ---------------------------------------------------------------------------
def lag_fisher_median(values):
    usable = [(rho, n) for rho, n in values
              if rho is not None and n is not None and n > 3]
    if not usable:
        return {"median_fisher_z": None, "n_assets": 0}
    weights = [n - 3 for _rho, n in usable]
    z_values = [math.atanh(max(-0.999999, min(0.999999, rho)))
                for rho, _n in usable]
    weighted = sum(z * weight for z, weight in zip(z_values, weights))
    total = sum(weights)
    return {"median_fisher_z": weighted / total if total else None,
            "n_assets": len(usable)}


def lag_pairs(values):
    x = [value for _ts, _acq, value, _status in values]
    gaps = [((b[0] - a[0]).total_seconds() / 86400.0)
            for a, b in zip(values, values[1:])]
    return x, gaps


def asset_dependence(values):
    n = len(values)
    if n < MIN_DEPENDENCE_N:
        return None
    x, gaps = lag_pairs(values)
    pairs_x = x[:-1]
    pairs_y = x[1:]
    lag = spearman(pairs_x, pairs_y)
    detrend_x = np.asarray(x, dtype=float)
    times = np.asarray([(ts - values[0][0]).total_seconds() / 86400.0
                        for ts, _a, _v, _s in values], dtype=float)
    slope, intercept = np.polyfit(times, detrend_x, 1)
    residual = detrend_x - (slope * times + intercept)
    detrended = spearman(residual[:-1], residual[1:])
    abs_delta = [abs(y - xvalue) for xvalue, y in zip(x[:-1], x[1:])]
    volatility = spearman(abs_delta[:-1], abs_delta[1:]) \
        if len(abs_delta) >= 3 else {"rho": None, "p": None, "n": 0}
    signs = [1 if y - xvalue > 0 else -1 if y - xvalue < 0 else 0
             for xvalue, y in zip(x[:-1], x[1:])]
    runs = runs_test(signs)
    gap_median = statistics.median(gaps) if gaps else None
    short = [(a, b) for a, b, gap in zip(x[:-1], x[1:], gaps)
             if gap <= gap_median]
    long = [(a, b) for a, b, gap in zip(x[:-1], x[1:], gaps)
            if gap > gap_median]
    gap_sensitivity = {
        "short_gap": (spearman([p[0] for p in short],
                               [p[1] for p in short])
                      if len(short) >= 3 else {"rho": None, "p": None,
                                               "n": len(short)}),
        "long_gap": (spearman([p[0] for p in long],
                              [p[1] for p in long])
                     if len(long) >= 3 else {"rho": None, "p": None,
                                             "n": len(long)}),
        "median_gap_days": gap_median,
    }
    return {
        "eligible": True,
        "n": n,
        "lag1_spearman": lag,
        "detrended_lag1_spearman": detrended,
        "volatility_clustering": volatility,
        "runs_test": runs,
        "gap_sensitivity": gap_sensitivity,
        "median_gap_days": gap_median,
    }


def runs_test(signs):
    data = [sign for sign in signs if sign != 0]
    n = len(data)
    if n < 4:
        return {"runs": None, "p": None, "n": n, "method": "too_few"}
    n_pos = sum(1 for sign in data if sign > 0)
    n_neg = n - n_pos
    if n_pos == 0 or n_neg == 0:
        return {"runs": 1, "p": None, "n": n, "method": "all_same_sign"}
    runs = 1 + sum(1 for left, right in zip(data, data[1:]) if left != right)
    mean = 1.0 + 2.0 * n_pos * n_neg / n
    variance = (2.0 * n_pos * n_neg * (2.0 * n_pos * n_neg - n) /
                (n * n * (n - 1.0)))
    if variance <= 0:
        return {"runs": runs, "p": None, "n": n, "method": "zero_variance"}
    z = (runs - mean) / math.sqrt(variance)
    return {"runs": runs, "p": float(2.0 * (1.0 - sps.norm.cdf(abs(z)))),
            "z": float(z), "n": n, "method": "normal_approximation"}


def build_temporal_dependence(assets):
    per_metric = {}
    per_asset = []
    for metric in ALL_METRICS:
        eligible = []
        for asset in assets:
            values = metric_values(asset, metric)
            result = asset_dependence(values)
            if result is None:
                continue
            eligible.append((asset, values, result))
            per_asset.append({
                "asset_id": asset["asset_id"],
                "metric": metric,
                "n": result["n"],
                "lag1_rho": result["lag1_spearman"]["rho"],
                "lag1_p": result["lag1_spearman"]["p"],
                "detrended_lag1_rho":
                    result["detrended_lag1_spearman"]["rho"],
                "volatility_clustering_rho":
                    result["volatility_clustering"]["rho"],
                "runs_test_p": result["runs_test"]["p"],
                "median_gap_days": result["median_gap_days"],
            })
        rhos = [result["lag1_spearman"]["rho"] for _a, _v, result in eligible
                if result["lag1_spearman"]["rho"] is not None]
        detrended = [result["detrended_lag1_spearman"]["rho"]
                     for _a, _v, result in eligible
                     if result["detrended_lag1_spearman"]["rho"] is not None]
        volatility = [result["volatility_clustering"]["rho"]
                      for _a, _v, result in eligible
                      if result["volatility_clustering"]["rho"] is not None]
        fisher = lag_fisher_median([(result["lag1_spearman"]["rho"],
                                     result["n"])
                                    for _a, _v, result in eligible])
        ci = bootstrap_median(rhos, f"r4-dependence-{metric}-lag1")
        detrended_ci = bootstrap_median(
            detrended, f"r4-dependence-{metric}-detrended")
        permutation_p = dependence_permutation_p(
            eligible, f"r4-dependence-{metric}-permutation")
        established = (
            len(eligible) >= 10 and permutation_p is not None and
            permutation_p < 0.05 and ci["median"] is not None and
            ci["median"] > 0)
        per_metric[metric] = {
            "metric": metric,
            "eligible_asset_count": len(eligible),
            "median_lag1_rho": float(np.median(rhos)) if rhos else None,
            "median_lag1_rho_ci": ci,
            "fraction_positive_lag1": (
                sum(1 for rho in rhos if rho > 0) / len(rhos)
                if rhos else None),
            "fisher_weighted_lag1": fisher,
            "median_detrended_lag1_rho":
                float(np.median(detrended)) if detrended else None,
            "median_detrended_lag1_rho_ci": detrended_ci,
            "median_volatility_clustering_rho":
                float(np.median(volatility)) if volatility else None,
            "permutation_p": permutation_p,
            "temporal_dependence": (
                "ESTABLISHED" if established else "NOT_ESTABLISHED"),
            "notes": (
                "Lag-1 association uses consecutive valid observations at "
                "their observed irregular intervals. Standard equally spaced "
                "autocorrelation formulas are not applied."),
        }
    return {
        "schema": "paper3-r4-temporal-dependence/1",
        "analysis_id": ANALYSIS_ID,
        "methods": {
            "lag1": "Spearman association of consecutive valid values",
            "detrended": "Spearman association after linear time detrending",
            "volatility_clustering": (
                "Spearman association of consecutive absolute changes"),
            "runs": "Wald-Wolfowitz runs test on change signs",
            "gap_sensitivity": (
                "lag association split at the asset median observed gap"),
            "uncertainty": "asset-level bootstrap of the median lag association",
            "randomization": (
                "within-asset permutation of values, pooled median lag "
                "association"),
        },
        "by_metric": per_metric,
        "per_asset": per_asset,
        "global_classification": (
            "ESTABLISHED for a metric when at least 10 assets are eligible, "
            "the permutation p-value is < 0.05, and the bootstrap median "
            "lag-1 association is positive; otherwise NOT_ESTABLISHED. "
            "A non-significant test is not interpreted as independence."),
    }


def dependence_permutation_p(eligible, seed_material,
                             replicates=PERMUTATION_REPLICATES):
    if not eligible:
        return None
    observed = [result["lag1_spearman"]["rho"] for _a, _v, result in eligible
                if result["lag1_spearman"]["rho"] is not None]
    if not observed:
        return None
    observed_median = float(np.median(observed))
    rng = random.Random(seed_int(seed_material))
    null = []
    for _ in range(replicates):
        values = []
        for _asset, data, _result in eligible:
            x = [value for _ts, _acq, value, _status in data]
            shuffled = list(x)
            rng.shuffle(shuffled)
            rho = spearman(shuffled[:-1], shuffled[1:])["rho"]
            if rho is not None:
                values.append(rho)
        if values:
            null.append(float(np.median(values)))
    if not null:
        return None
    extreme = sum(1 for value in null if value >= observed_median)
    return (extreme + 1.0) / (len(null) + 1.0)


# ---------------------------------------------------------------------------
# stationarity
# ---------------------------------------------------------------------------
def stationarity_diagnostic(values):
    n = len(values)
    if n < MIN_STATIONARITY_N:
        return {"classification": "INSUFFICIENT_EVIDENCE", "n": n}
    numbers = [value for _ts, _acq, value, _status in values]
    times = [(ts - values[0][0]).total_seconds() / 86400.0
             for ts, _a, _v, _s in values]
    summary = describe(numbers)
    mad = summary["mad"]
    trend = spearman(times, numbers)
    slope, intercept = np.polyfit(times, numbers, 1)
    half = n // 2
    first = numbers[:half]
    second = numbers[half:]
    split_shift = (statistics.median(second) - statistics.median(first)
                   if len(first) >= 2 and len(second) >= 2 else None)
    split_ratio = (abs(split_shift) / mad if split_shift is not None and
                   mad > NEAR_ZERO else None)
    windows = defaultdict(list)
    for timestamp, _acq, value, _status in values:
        offset = (timestamp - values[0][0]).total_seconds() / 86400.0
        windows[int(offset // STATIONARITY_WINDOW_DAYS)].append(value)
    window_medians = [statistics.median(group) for group in windows.values()
                      if len(group) >= 2]
    window_mads = [describe(group)["mad"] for group in windows.values()
                   if len(group) >= 2]
    window_range = (max(window_medians) - min(window_medians)
                    if len(window_medians) >= 2 else None)
    window_range_ratio = (window_range / mad if window_range is not None and
                          mad > NEAR_ZERO else None)
    max_window_mad = max(window_mads) if window_mads else None
    window_dispersion_ratio = (max_window_mad / mad if max_window_mad is not
                               None and mad > NEAR_ZERO else None)
    drift_flag = (trend["rho"] is not None and abs(trend["rho"]) >=
                  STATIONARITY_DRIFT_RHO and trend["p"] is not None and
                  trend["p"] < 0.05 and n >= MIN_CONFIRMATORY_N)
    split_flag = (split_ratio is not None and split_ratio >=
                  STATIONARITY_SPLIT_MAD and n >= MIN_CONFIRMATORY_N)
    rolling_flag = (window_range_ratio is not None and window_range_ratio >=
                    STATIONARITY_ROLLING_MAD and n >= MIN_CONFIRMATORY_N)
    dispersion_flag = (window_dispersion_ratio is not None and
                       window_dispersion_ratio >=
                       STATIONARITY_DISPERSION_RATIO and
                       n >= MIN_CONFIRMATORY_N)
    possible = drift_flag or split_flag or rolling_flag or dispersion_flag
    return {
        "classification": ("POSSIBLE_NONSTATIONARITY" if possible
                           else "APPROXIMATELY_STATIONARY"),
        "n": n,
        "trend_spearman_rho": trend["rho"],
        "trend_p": trend["p"],
        "slope_per_year": float(slope) * RATE_YEAR_DAYS,
        "split_half_median_shift": split_shift,
        "split_half_shift_over_mad": split_ratio,
        "window_count": len(window_medians),
        "rolling_median_range": window_range,
        "rolling_median_range_over_mad": window_range_ratio,
        "max_window_mad_over_mad": window_dispersion_ratio,
        "flags": {
            "drift": bool(drift_flag),
            "split_shift": bool(split_flag),
            "rolling_location": bool(rolling_flag),
            "rolling_dispersion": bool(dispersion_flag),
        },
    }


def build_stationarity(assets, variability_rows):
    variability = {(row["asset_id"], row["metric"]): row
                   for row in variability_rows}
    per_asset = []
    by_metric = {}
    for metric in ALL_METRICS:
        classifications = Counter()
        rhos = []
        shifts = []
        for asset in assets:
            values = metric_values(asset, metric)
            result = stationarity_diagnostic(values)
            if result["n"] < MIN_STATIONARITY_N:
                classifications["INSUFFICIENT_EVIDENCE"] += 1
                continue
            classifications[result["classification"]] += 1
            if result["trend_spearman_rho"] is not None:
                rhos.append(result["trend_spearman_rho"])
            if result["split_half_shift_over_mad"] is not None:
                shifts.append(result["split_half_shift_over_mad"])
            row = variability.get((asset["asset_id"], metric), {})
            per_asset.append({
                "asset_id": asset["asset_id"],
                "metric": metric,
                "morphology_class": asset["morphology_class"],
                "documented_length_m": asset["documented_length_m"],
                "classification": result["classification"],
                "n": result["n"],
                "relative_dispersion": row.get("relative_dispersion"),
                **{key: result.get(key) for key in (
                    "trend_spearman_rho", "trend_p", "slope_per_year",
                    "split_half_median_shift", "split_half_shift_over_mad",
                    "rolling_median_range", "rolling_median_range_over_mad",
                    "max_window_mad_over_mad")},
                "drift_flag": result.get("flags", {}).get("drift"),
                "split_shift_flag": result.get("flags", {}).get(
                    "split_shift"),
                "rolling_location_flag": result.get("flags", {}).get(
                    "rolling_location"),
                "rolling_dispersion_flag": result.get("flags", {}).get(
                    "rolling_dispersion"),
            })
        by_metric[metric] = {
            "metric": metric,
            "classification_counts": dict(sorted(classifications.items())),
            "eligible_asset_count": sum(
                count for name, count in classifications.items()
                if name != "INSUFFICIENT_EVIDENCE"),
            "median_trend_rho": float(np.median(rhos)) if rhos else None,
            "fraction_abs_trend_rho_ge_threshold": (
                sum(1 for rho in rhos if abs(rho) >= STATIONARITY_DRIFT_RHO) /
                len(rhos) if rhos else None),
            "median_split_shift_over_mad": (
                float(np.median(shifts)) if shifts else None),
        }
    return {
        "schema": "paper3-r4-stationarity-assessment/1",
        "analysis_id": ANALYSIS_ID,
        "predeclared_rules": {
            "window_days": STATIONARITY_WINDOW_DAYS,
            "drift_spearman_rho": STATIONARITY_DRIFT_RHO,
            "split_shift_mad": STATIONARITY_SPLIT_MAD,
            "rolling_location_mad": STATIONARITY_ROLLING_MAD,
            "rolling_dispersion_ratio": STATIONARITY_DISPERSION_RATIO,
            "minimum_confirmatory_n": MIN_CONFIRMATORY_N,
        },
        "by_metric": by_metric,
        "per_asset": per_asset,
        "interpretation": (
            "Research diagnostics only. POSSIBLE_NONSTATIONARITY is not a "
            "structural change, damage label, alert threshold or production "
            "decision."),
    }
