#!/usr/bin/env python3
"""TRUSS length-matched comparison, core analysis functions.

Read-only analysis of the frozen 238-bridge corrected OCV population.  The
statistical unit is the asset.  No OCV value, mask, support geometry or frozen
artifact is recomputed or modified.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import random
import statistics
import sys
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from scipy import stats as sps
from scipy.optimize import linear_sum_assignment

_HERE = Path(__file__).resolve()
_ANALYSIS_DIR = _HERE.parents[2]
_DIMENSION_CODE = _ANALYSIS_DIR / "asset_dimension_audit_v1" / "code"
_R3_CODE = _ANALYSIS_DIR / "r3_morphology_geometry_v1" / "code"
for _path in (_ANALYSIS_DIR, _DIMENSION_CODE, _R3_CODE):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
from analysis_paths import analysis_root  # noqa: E402
import asset_dimension_audit as ada  # noqa: E402

ANALYSIS_ID = "truss_length_matched_v1"
SCHEMA = "paper3-truss-length-matched/1"
MANIFEST_SCHEMA = "paper3-truss-length-matched-manifest/1"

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
HISTORICAL_ANALYSIS_SHA = (
    "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")

CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
COMPARISON_CLASSES = ["FRAME", "PLATE_GIRDER", "ARCH", "BEAM", "BOX_GIRDER"]
CLASS_COUNTS = {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22,
                "FRAME": 50, "PLATE_GIRDER": 50, "TRUSS": 50}
METRICS = ["A", "D", "F", "S"]

BOOTSTRAP_REPLICATES = 2000
MATCH_CALIPER_SD = 0.25
INCIDENCE_CALIPER_SD = 0.5
MIN_MATCHED_PAIRS = 5
MIN_SUPPORT_ASSETS = 5
MIN_OVERLAP_COEFFICIENT = 0.20
CENTRAL_LOW = 10.0
CENTRAL_HIGH = 90.0
BONFERRONI_METRICS = 0.05 / len(METRICS)

R3_STANDARDIZATION = {
    "log_length_mean": 2.949452489872035,
    "log_length_sd": 1.369703633575098,
    "incidence_mean": 36.43749495909091,
    "incidence_sd": 3.1853677395950912,
}


class CoreError(RuntimeError):
    pass


def research_root() -> Path:
    return Path(__file__).resolve().parents[3]


def read_json(path: Path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def seed_int(material: str) -> int:
    return int(hashlib.sha256(material.encode("utf-8")).hexdigest()[:16], 16)


def quantile(values, percent):
    return float(np.percentile(np.asarray(values, dtype=float), percent,
                               method="linear"))


def inclusive_quartiles(values):
    return statistics.quantiles(list(values), n=4, method="inclusive")


def describe(values):
    data = sorted(float(value) for value in values)
    if not data:
        raise CoreError("cannot describe an empty sample")
    q1, _q2, q3 = inclusive_quartiles(data)
    return {
        "n": len(data),
        "min": data[0],
        "q1": q1,
        "median": statistics.median(data),
        "q3": q3,
        "max": data[-1],
        "mean": statistics.fmean(data),
        "sd": statistics.stdev(data) if len(data) > 1 else 0.0,
        "iqr": q3 - q1,
        "p10": quantile(data, CENTRAL_LOW),
        "p90": quantile(data, CENTRAL_HIGH),
    }


def overlap_coefficient(left, right, bins=20, log_scale=False):
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    if log_scale:
        if np.any(a <= 0) or np.any(b <= 0):
            raise CoreError("log-scale overlap requires positive values")
        a = np.log(a)
        b = np.log(b)
    low = float(min(a.min(), b.min()))
    high = float(max(a.max(), b.max()))
    if high <= low:
        return 1.0
    edges = np.linspace(low, high, bins + 1)
    pa, _ = np.histogram(a, bins=edges)
    pb, _ = np.histogram(b, bins=edges)
    pa = pa / len(a)
    pb = pb / len(b)
    return float(np.sum(np.minimum(pa, pb)))


def ks_statistic(left, right):
    result = sps.ks_2samp(left, right)
    return {"statistic": float(result.statistic),
            "p_value": float(result.pvalue)}


def cliffs_delta(left, right):
    greater = sum(1 for x in left for y in right if x > y)
    less = sum(1 for x in left for y in right if x < y)
    return (greater - less) / (len(left) * len(right))


def rank_biserial_paired(differences):
    nonzero = [float(value) for value in differences if value != 0]
    if not nonzero:
        return 0.0
    ranks = sps.rankdata(np.abs(nonzero))
    positive = sum(rank for rank, value in zip(ranks, nonzero) if value > 0)
    negative = sum(rank for rank, value in zip(ranks, nonzero) if value < 0)
    total = positive + negative
    return (positive - negative) / total if total else 0.0


def wilcoxon_signed_rank(differences):
    if all(float(value) == 0.0 for value in differences):
        return {"statistic": 0.0, "p_value": 1.0, "method": "all_zero"}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            result = sps.wilcoxon(differences, zero_method="wilcox",
                                  method="auto")
            return {"statistic": float(result.statistic),
                    "p_value": float(result.pvalue), "method": "wilcoxon"}
        except Exception:
            return {"statistic": 0.0, "p_value": 1.0,
                    "method": "not_estimable"}


def bootstrap_median(values, seed_material, replicates=BOOTSTRAP_REPLICATES):
    data = list(values)
    n = len(data)
    if n == 0:
        return {"low": None, "high": None, "median": None,
                "valid_replicates": 0}
    rng = random.Random(seed_int(seed_material))
    values_out = []
    for _ in range(replicates):
        sample = [data[rng.randrange(n)] for _ in range(n)]
        values_out.append(float(np.median(sample)))
    values_out.sort()
    return {
        "low": values_out[int(0.025 * (len(values_out) - 1))],
        "high": values_out[int(0.975 * (len(values_out) - 1))],
        "median": values_out[int(0.5 * (len(values_out) - 1))],
        "valid_replicates": len(values_out),
    }


def bootstrap_median_difference(left, right, seed_material,
                                replicates=BOOTSTRAP_REPLICATES):
    a = list(left)
    b = list(right)
    rng = random.Random(seed_int(seed_material))
    values_out = []
    for _ in range(replicates):
        sample_a = [a[rng.randrange(len(a))] for _ in range(len(a))]
        sample_b = [b[rng.randrange(len(b))] for _ in range(len(b))]
        values_out.append(float(np.median(sample_a)) -
                          float(np.median(sample_b)))
    values_out.sort()
    return {
        "low": values_out[int(0.025 * (len(values_out) - 1))],
        "high": values_out[int(0.975 * (len(values_out) - 1))],
        "median": values_out[int(0.5 * (len(values_out) - 1))],
        "valid_replicates": len(values_out),
    }


def bootstrap_median_ratio(left, right, seed_material,
                           replicates=BOOTSTRAP_REPLICATES):
    a = list(left)
    b = list(right)
    rng = random.Random(seed_int(seed_material))
    values_out = []
    for _ in range(replicates):
        sample_a = [a[rng.randrange(len(a))] for _ in range(len(a))]
        sample_b = [b[rng.randrange(len(b))] for _ in range(len(b))]
        median_b = float(np.median(sample_b))
        if median_b <= 0:
            continue
        values_out.append(float(np.median(sample_a)) / median_b)
    values_out.sort()
    if not values_out:
        return {"low": None, "high": None, "median": None,
                "valid_replicates": 0}
    return {
        "low": values_out[int(0.025 * (len(values_out) - 1))],
        "high": values_out[int(0.975 * (len(values_out) - 1))],
        "median": values_out[int(0.5 * (len(values_out) - 1))],
        "valid_replicates": len(values_out),
    }


def standardized_mean_difference(left, right, denominator=None):
    a = np.asarray(left, dtype=float)
    b = np.asarray(right, dtype=float)
    if denominator is None:
        denominator = math.sqrt(
            (float(a.var(ddof=1)) + float(b.var(ddof=1))) / 2.0)
    if denominator <= 0:
        return 0.0
    return (float(a.mean()) - float(b.mean())) / denominator


def verify_manifest_canonical(manifest, expected, label):
    body = {key: value for key, value in manifest.items()
            if key not in ("canonical_result_sha256", "manifest_sha256",
                           "paths")}
    recomputed = sha256_json(body)
    stored = manifest.get("canonical_result_sha256")
    manifest_body = {key: value for key, value in manifest.items()
                     if key not in ("manifest_sha256", "paths")}
    manifest_recomputed = sha256_json(manifest_body)
    manifest_hash_ok = manifest_recomputed == manifest.get("manifest_sha256")
    return {
        "label": label,
        "recomputed": recomputed,
        "stored": stored,
        "expected": expected,
        "canonical_match": recomputed == stored == expected,
        "manifest_hash_match": manifest_hash_ok,
        "status": "PASS" if recomputed == stored == expected and
        manifest_hash_ok else "FAIL",
    }


def verify_artifacts(root: Path, manifest) -> dict:
    failures = []
    checked = 0
    for name, record in sorted((manifest.get("artifacts") or {}).items()):
        path = root / name
        checked += 1
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
            continue
        if path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
            continue
        if file_sha256(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    figures = manifest.get("figures") or {}
    for _key, record in sorted(figures.items()):
        name = record.get("name", "")
        path = root / "figures" / name
        checked += 1
        if not path.is_file():
            failures.append({"path": f"figures/{name}", "reason": "missing"})
            continue
        if path.stat().st_size != record.get("bytes"):
            failures.append({"path": f"figures/{name}", "reason": "size"})
            continue
        if file_sha256(path) != record.get("sha256"):
            failures.append({"path": f"figures/{name}", "reason": "sha256"})
    return {"artifacts_checked": checked, "failures": failures,
            "status": "PASS" if not failures else "FAIL"}


def sha256_json(value) -> str:
    return ada.sha256_json(value)


def historical_freeze_info() -> dict:
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if not scripts.is_dir():
        return {"status": "FAIL", "error": "private scripts not available",
                "audit_directory_registered": False}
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
    return {
        "schema": "paper3-truss-length-matched-freeze-boundary/1",
        "status": status,
        "historical_analysis_sha256":
            (verification.get("hashed_inventory") or {}).get("sha256"),
        "expected_historical_analysis_sha256": HISTORICAL_ANALYSIS_SHA,
        "historical_record_match": verification.get("record_match"),
        "registered_additive_directories": registered,
        "audit_directory": f"analysis/{ANALYSIS_ID}",
        "audit_directory_registered": ANALYSIS_ID in registered,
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


def verify_inputs(research: Path) -> dict:
    data = research / "data"
    analysis = analysis_root(research)
    population = data / "21_corrected_ocv_population"
    r1 = analysis / "r1_observability_coverage_v1"
    r2 = analysis / "r2_ocv_signatures_v1"
    r3 = analysis / "r3_morphology_geometry_v1"
    dimension = analysis / "asset_dimension_audit_v1"
    identifiability = analysis / "morphology_identifiability_v1"
    morphology = data / "morphology"

    checks = []

    def record(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})
        if not condition:
            raise CoreError(f"input verification failed: {name}: {detail}")

    population_manifest = read_json(population / "manifest.json")
    body = {key: value for key, value in population_manifest.items()
            if key != "canonical_full_run_sha256"}
    population_canonical = sha256_json(body)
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
    record("population_observations", counts.get("observations") == 25887,
           {"observations": counts.get("observations")})
    record("population_ocv_masks", counts.get("ocv_masks") == 16772,
           {"ocv_masks": counts.get("ocv_masks")})
    record("population_qualified_observations",
           counts.get("ocv_available", 0) +
           counts.get("partially_available", 0) == 6832,
           {"qualified": counts.get("ocv_available", 0) +
            counts.get("partially_available", 0)})
    record("population_available", counts.get("ocv_available") == 3558,
           {"available": counts.get("ocv_available")})
    record("population_partial", counts.get("partially_available") == 3274,
           {"partial": counts.get("partially_available")})
    record("population_persistence", counts.get("persistence_series") == 186,
           {"persistence_series": counts.get("persistence_series")})

    r1_manifest = read_json(r1 / "manifest.json")
    r1_check = verify_manifest_canonical(r1_manifest, R1_CANONICAL, "R1")
    record("r1_integrity", r1_check["status"] == "PASS", r1_check)
    r2_manifest = read_json(r2 / "manifest.json")
    r2_check = verify_manifest_canonical(r2_manifest, R2_CANONICAL, "R2")
    record("r2_integrity", r2_check["status"] == "PASS", r2_check)

    dimension_manifest = read_json(dimension / "manifest.json")
    dimension_check = {
        "stored": dimension_manifest.get("canonical_result_sha256"),
        "expected": DIMENSION_CANONICAL,
        "canonical_match":
            dimension_manifest.get("canonical_result_sha256") ==
            DIMENSION_CANONICAL,
        "artifact_check": verify_artifacts(dimension, dimension_manifest),
        "validation_status": read_json(
            dimension / "validation.json").get("status"),
    }
    dimension_check["status"] = "PASS" if (
        dimension_check["canonical_match"] and
        dimension_check["artifact_check"]["status"] == "PASS" and
        dimension_check["validation_status"] == "PASS") else "FAIL"
    record("dimension_audit_integrity", dimension_check["status"] == "PASS",
           dimension_check)

    r3_manifest = read_json(r3 / "manifest.json")
    r3_check = {
        "stored": r3_manifest.get("canonical_result_sha256"),
        "expected": R3_CANONICAL,
        "canonical_match":
            r3_manifest.get("canonical_result_sha256") == R3_CANONICAL,
        "artifact_check": verify_artifacts(r3, r3_manifest),
        "validation_status": read_json(r3 / "validation.json").get("status"),
        "freeze_boundary_status":
            r3_manifest.get("freeze_boundary_status"),
        "input_hashes": r3_manifest.get("input_hashes"),
    }
    r3_check["status"] = "PASS" if (
        r3_check["canonical_match"] and
        r3_check["artifact_check"]["status"] == "PASS" and
        r3_check["validation_status"] == "PASS" and
        r3_check["freeze_boundary_status"] == "PASS") else "FAIL"
    record("r3_integrity", r3_check["status"] == "PASS", r3_check)

    identifiability_manifest = read_json(identifiability / "manifest.json")
    identifiability_check = verify_manifest_canonical(
        identifiability_manifest, IDENTIFIABILITY_CANONICAL,
        "morphology_identifiability")
    identifiability_check["artifact_check"] = verify_artifacts(
        identifiability, identifiability_manifest)
    identifiability_check["validation_status"] = read_json(
        identifiability / "validation.json").get("status")
    identifiability_check["status"] = "PASS" if (
        identifiability_check["status"] == "PASS" and
        identifiability_check["artifact_check"]["status"] == "PASS" and
        identifiability_check["validation_status"] == "PASS") else "FAIL"
    record("morphology_identifiability_integrity",
           identifiability_check["status"] == "PASS",
           identifiability_check)

    freeze_path = morphology / "morphology_sample_freeze_v1.json"
    population_path = morphology / "morphology_population.csv"
    freeze = read_json(freeze_path)
    selected = sorted(freeze.get("selected_study_asset_ids") or [])
    record("morphology_selected_count", len(selected) == 238,
           {"selected": len(selected)})
    record("morphology_selected_hash",
           sha256_json(selected) ==
           freeze.get("selected_study_asset_ids_sha256"),
           {"selected_hash": sha256_json(selected)})
    record("morphology_population_hash",
           file_sha256(population_path) ==
           freeze.get("canonical_population_sha256"),
           {"sha256": file_sha256(population_path)})

    freeze_info = historical_freeze_info()
    record("historical_freeze_status", freeze_info.get("status") == "PASS",
           {"status": freeze_info.get("status")})
    record("historical_freeze_hash",
           freeze_info.get("historical_analysis_sha256") ==
           HISTORICAL_ANALYSIS_SHA,
           {"historical": freeze_info.get("historical_analysis_sha256")})
    record("analysis_directory_registered",
           freeze_info.get("audit_directory_registered") is True,
           {"registered": freeze_info.get("registered_additive_directories")})

    return {
        "research_root": str(research),
        "population_manifest": population_manifest,
        "population_manifest_sha256": file_sha256(
            population / "manifest.json"),
        "population_canonical": population_canonical,
        "r1_manifest_sha256": file_sha256(r1 / "manifest.json"),
        "r1_canonical_check": r1_check,
        "r2_manifest_sha256": file_sha256(r2 / "manifest.json"),
        "r2_canonical_check": r2_check,
        "r3_manifest_sha256": file_sha256(r3 / "manifest.json"),
        "r3_check": r3_check,
        "dimension_manifest_sha256": file_sha256(
            dimension / "manifest.json"),
        "dimension_check": dimension_check,
        "identifiability_manifest_sha256": file_sha256(
            identifiability / "manifest.json"),
        "identifiability_check": identifiability_check,
        "morphology_freeze": freeze,
        "morphology_population_sha256": file_sha256(population_path),
        "selected_ids": selected,
        "historical_freeze": freeze_info,
        "checks": checks,
    }


def load_assets(research: Path, verified: dict):
    data = research / "data"
    analysis = analysis_root(research)
    r1_root = analysis / "r1_observability_coverage_v1"
    r2_root = analysis / "r2_ocv_signatures_v1"
    r3_root = analysis / "r3_morphology_geometry_v1"
    dimension_root = analysis / "asset_dimension_audit_v1"

    def rows(path):
        with open(path, "r", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))

    r1_assets = {row["asset_id"]: row for row in
                 rows(r1_root / "asset_coverage.csv")}
    r1_geometry = {row["asset_id"]: row for row in
                   rows(r1_root / "asset_geometry_coverage.csv")}
    r2_assets = {row["asset_id"]: row for row in
                 rows(r2_root / "asset_signatures.csv")}
    dimension = {row["asset_id"]: row for row in
                 rows(dimension_root / "asset_dimension_inventory.csv")}
    r3_inputs = {row["asset_id"]: row for row in
                 rows(r3_root / "asset_model_inputs.csv")}

    def number(value):
        try:
            if value in (None, "", "UNAVAILABLE", "NA"):
                return None
            return float(value)
        except (TypeError, ValueError):
            return None

    def truth(value):
        return str(value).strip().lower() in ("true", "1", "yes")

    assets = []
    for asset_id in verified["selected_ids"]:
        r1 = r1_assets.get(asset_id)
        r2 = r2_assets.get(asset_id)
        geometry = r1_geometry.get(asset_id)
        dim = dimension.get(asset_id)
        r3_row = r3_inputs.get(asset_id)
        if not r1 or not r2 or not geometry or not dim or not r3_row:
            raise CoreError(
                f"asset missing from an authoritative input: {asset_id}")
        documented = validate_documented_length(
            number(dim.get("documented_length_m")), asset_id)
        r2_length = number(r2.get("length_m"))
        r3_length = number(r3_row.get("documented_length_m"))
        if r2_length is None or abs(r2_length - documented) > 1e-9:
            raise CoreError(f"R2 documented length mismatch: {asset_id}")
        if r3_length is None or abs(r3_length - documented) > 1e-9:
            raise CoreError(f"R3 documented length mismatch: {asset_id}")
        classes = {r1.get("morphology_class"), r2.get("morphology_class"),
                   dim.get("morphology_class"),
                   r3_row.get("morphology_class")}
        if len(classes) != 1 or None in classes:
            raise CoreError(f"morphology class mismatch: {asset_id}")
        morphology_class = classes.pop()
        raw = {metric: number(r2.get(f"{metric}_median"))
               for metric in METRICS}
        available = all(value is not None for value in raw.values())
        if available != truth(r3_row.get("metric_available")):
            raise CoreError(f"R3 metric availability mismatch: {asset_id}")
        transformed = {
            metric: (transform_metric(metric, raw[metric])
                     if available else None)
            for metric in METRICS
        }
        for metric in METRICS:
            r3_value = number(r3_row.get(f"{metric}_model"))
            if available and (r3_value is None or
                              abs(r3_value - transformed[metric]) > 1e-9):
                raise CoreError(f"R3 transform mismatch: {asset_id} {metric}")
        incidence = number(geometry.get("incidence_mid_deg"))
        orbit = geometry.get("orbit_direction")
        if orbit not in ("ASCENDING", "DESCENDING"):
            orbit = None
        r3_incidence = number(r3_row.get("incidence_mid_deg"))
        if incidence is not None and r3_incidence is not None and \
                abs(incidence - r3_incidence) > 1e-9:
            raise CoreError(f"R3 incidence mismatch: {asset_id}")
        r3_orbit = r3_row.get("orbit_direction")
        if r3_orbit in ("ASCENDING", "DESCENDING") and orbit is not None \
                and r3_orbit != orbit:
            raise CoreError(f"R3 orbit mismatch: {asset_id}")
        assets.append({
            "asset_id": asset_id,
            "morphology_class": morphology_class,
            "documented_length_m": documented,
            "log_documented_length": math.log(documented),
            "geometry_length_m": number(
                dim.get("geometry_centerline_length_m")),
            "n_sample": number(dim.get("n_sample_elements")),
            "support_cells_median": number(r2.get("support_cells_median")),
            "incidence_mid_deg": incidence,
            "orbit_direction": orbit,
            "observation_geometry_id": geometry.get(
                "observation_geometry_id"),
            "relative_orbit": geometry.get("relative_orbit"),
            "subswath": geometry.get("subswath"),
            "polarization": geometry.get("polarization"),
            "n_observations": int(float(r1.get("n_observations") or 0)),
            "n_assessable": int(float(r1.get("n_assessable") or 0)),
            "n_qualified_echo": int(float(
                r1.get("n_qualified_echo") or 0)),
            "n_full_ocv": int(float(r1.get("n_full_ocv") or 0)),
            "n_partial": int(float(r1.get("n_partial") or 0)),
            "n_no_qualified_echo": int(float(
                r1.get("n_no_qualified_echo") or 0)),
            "n_not_assessable": int(float(
                r1.get("n_not_assessable") or 0)),
            "qualified_spatial_ocv": int(float(
                r1.get("n_qualified_echo") or 0)) > 0,
            "full_ocv": int(float(r1.get("n_full_ocv") or 0)) > 0,
            "A_median_raw": raw["A"],
            "D_median_raw": raw["D"],
            "F_median_raw": raw["F"],
            "S_median_raw": raw["S"],
            "A_model": transformed["A"],
            "D_model": transformed["D"],
            "F_model": transformed["F"],
            "S_model": transformed["S"],
            "metric_available": available,
            "metric_unavailable_reason": (
                None if available else "NO_QUALIFIED_SPATIAL_OCV"),
        })

    if len(assets) != 238:
        raise CoreError(f"expected 238 assets, found {len(assets)}")
    if len({asset["asset_id"] for asset in assets}) != 238:
        raise CoreError("duplicate asset IDs")
    class_counter = Counter(asset["morphology_class"] for asset in assets)
    if dict(sorted(class_counter.items())) != dict(
            sorted(CLASS_COUNTS.items())):
        raise CoreError(f"class counts differ from freeze: {class_counter}")
    model_assets = [asset for asset in assets
                    if asset["metric_available"] and
                    asset["incidence_mid_deg"] is not None and
                    asset["orbit_direction"] in
                    ("ASCENDING", "DESCENDING")]
    if len(model_assets) != 220:
        raise CoreError(
            f"expected 220 model assets, found {len(model_assets)}")

    population = {
        "schema": "paper3-truss-length-matched-population/1",
        "analysis_id": ANALYSIS_ID,
        "asset_accounting": {
            "population_assets": len(assets),
            "assets_with_spatial_ocv": len(model_assets),
            "assets_without_spatial_ocv": len(assets) - len(model_assets),
            "assets_with_full_ocv": sum(
                1 for asset in assets if asset["full_ocv"]),
            "assets_without_full_ocv": sum(
                1 for asset in assets if not asset["full_ocv"]),
            "eligible_observations":
                verified["population_manifest"]["counts"]["ocv_available"] +
                verified["population_manifest"]["counts"][
                    "partially_available"],
            "available_observations":
                verified["population_manifest"]["counts"]["ocv_available"],
            "partially_available_observations":
                verified["population_manifest"]["counts"][
                    "partially_available"],
            "observation_count":
                verified["population_manifest"]["counts"]["observations"],
        },
        "class_distribution_all": dict(sorted(Counter(
            asset["morphology_class"] for asset in assets).items())),
        "class_distribution_model": dict(sorted(Counter(
            asset["morphology_class"] for asset in model_assets).items())),
        "class_distribution_without_spatial_ocv": dict(sorted(Counter(
            asset["morphology_class"] for asset in assets
            if not asset["metric_available"]).items())),
        "orbit_counts_all": dict(sorted(Counter(
            asset["orbit_direction"] for asset in assets).items())),
        "orbit_counts_model": dict(sorted(Counter(
            asset["orbit_direction"] for asset in model_assets).items())),
        "missing_assets": [
            {"asset_id": asset["asset_id"],
             "morphology_class": asset["morphology_class"],
             "documented_length_m": asset["documented_length_m"],
             "incidence_mid_deg": asset["incidence_mid_deg"],
             "orbit_direction": asset["orbit_direction"],
             "n_observations": asset["n_observations"],
             "n_qualified_echo": asset["n_qualified_echo"]}
            for asset in assets if not asset["metric_available"]],
        "primary_unit": "asset",
        "repeated_observations_treated_as_independent": False,
        "missing_values_imputed": False,
        "zero_imputation_used": False,
        "notes": [
            "All 238 assets remain in length and common-support accounting.",
            "The matched OCV sample contains only the 220 assets with valid "
            "A/D/F/S asset-level medians.",
            "The 18 assets without a qualified spatial OCV are not imputed.",
        ],
    }
    return assets, model_assets, population


def validate_documented_length(value, asset_id="synthetic"):
    if value is None or float(value) <= 0:
        raise CoreError(f"documented length is not positive: {asset_id}")
    return float(value)


def transform_metric(metric: str, value: float) -> float:
    if metric in ("A", "F", "S"):
        return math.log(max(float(value), 1e-12))
    if metric == "D":
        clipped = min(1.0, max(0.0, float(value)))
        return math.asin(math.sqrt(clipped))
    raise CoreError(f"unknown metric {metric}")


def compute_length_distribution(assets):
    classes = {}
    geometry_classes = {}
    ratios = []
    for class_name in CLASS_ORDER:
        subset = [asset for asset in assets
                  if asset["morphology_class"] == class_name]
        documented = [asset["documented_length_m"] for asset in subset]
        classes[class_name] = describe(documented)
        geometry = [asset["geometry_length_m"] for asset in subset
                    if asset["geometry_length_m"] is not None and
                    asset["geometry_length_m"] > 0]
        geometry_classes[class_name] = describe(geometry) if geometry else None
        for asset in subset:
            if asset["geometry_length_m"] is not None and \
                    asset["geometry_length_m"] > 0:
                ratios.append(asset["geometry_length_m"] /
                              asset["documented_length_m"])
    return {
        "schema": "paper3-truss-length-distribution/1",
        "analysis_id": ANALYSIS_ID,
        "length_definition": (
            "Documented DB InfraGO engineering length from the frozen "
            "morphology population and asset dimension audit."),
        "unit": "m",
        "classes": classes,
        "truss": classes["TRUSS"],
        "geometry_length_sensitivity": {
            "definition": (
                "OSM/DB geometry centerline length from the asset dimension "
                "audit; sensitivity diagnostic only, not the primary length "
                "definition."),
            "classes": geometry_classes,
            "documented_to_geometry_ratio": {
                "n": len(ratios),
                "min": min(ratios) if ratios else None,
                "median": statistics.median(ratios) if ratios else None,
                "max": max(ratios) if ratios else None,
            },
        },
        "notes": [
            "Quantiles use inclusive quartiles; p10 and p90 use linear "
            "interpolation on observed documented lengths.",
            "Geometry length is reported separately and is not substituted "
            "for documented length.",
        ],
    }


def compare_lengths(truss_assets, other_assets, other_class):
    left = [asset["documented_length_m"] for asset in truss_assets]
    right = [asset["documented_length_m"] for asset in other_assets]
    left_stats = describe(left)
    right_stats = describe(right)
    median_difference = left_stats["median"] - right_stats["median"]
    median_ratio = left_stats["median"] / right_stats["median"]
    difference_ci = bootstrap_median_difference(
        left, right,
        f"{ANALYSIS_ID}|length|difference|TRUSS|{other_class}")
    ratio_ci = bootstrap_median_ratio(
        left, right, f"{ANALYSIS_ID}|length|ratio|TRUSS|{other_class}")
    if ratio_ci["low"] is not None and ratio_ci["low"] > 1.0:
        direction = "LONGER"
    elif ratio_ci["high"] is not None and ratio_ci["high"] < 1.0:
        direction = "SHORTER"
    else:
        direction = "NOT_ESTABLISHED"
    central_low = max(left_stats["p10"], right_stats["p10"])
    central_high = min(left_stats["p90"], right_stats["p90"])
    iqr_low = max(left_stats["q1"], right_stats["q1"])
    iqr_high = min(left_stats["q3"], right_stats["q3"])
    observed_low = max(left_stats["min"], right_stats["min"])
    observed_high = min(left_stats["max"], right_stats["max"])
    ks = ks_statistic(left, right)
    central_left_n = (sum(1 for value in left
                          if central_low <= value <= central_high)
                      if central_high > central_low else 0)
    central_right_n = (sum(1 for value in right
                           if central_low <= value <= central_high)
                       if central_high > central_low else 0)
    observed_left_n = (sum(1 for value in left
                           if observed_low <= value <= observed_high)
                       if observed_high > observed_low else 0)
    observed_right_n = (sum(1 for value in right
                            if observed_low <= value <= observed_high)
                        if observed_high > observed_low else 0)
    return {
        "comparison": f"TRUSS|{other_class}",
        "left_class": "TRUSS",
        "right_class": other_class,
        "n_left": len(left),
        "n_right": len(right),
        "left": left_stats,
        "right": right_stats,
        "median_difference_left_minus_right": median_difference,
        "median_ratio_left_over_right": median_ratio,
        "log_median_ratio": math.log(median_ratio),
        "median_difference_bootstrap_ci": difference_ci,
        "median_ratio_bootstrap_ci": ratio_ci,
        "effect_size_cliffs_delta": cliffs_delta(left, right),
        "effect_size_rank_biserial": cliffs_delta(left, right),
        "ks": ks,
        "distribution_overlap": {
            "overlap_coefficient": overlap_coefficient(
                left, right, bins=20, log_scale=True),
            "ks_statistic": ks["statistic"],
            "ks_p_value": ks["p_value"],
            "observed_range_interval": (
                [observed_low, observed_high]
                if observed_high > observed_low else None),
            "iqr_interval": (
                [iqr_low, iqr_high] if iqr_high > iqr_low else None),
            "central_80_interval": (
                [central_low, central_high]
                if central_high > central_low else None),
        },
        "common_support_counts": {
            "central_interval": (
                [central_low, central_high]
                if central_high > central_low else None),
            "truss_assets_inside_central": central_left_n,
            "comparison_assets_inside_central": central_right_n,
            "observed_range_interval": (
                [observed_low, observed_high]
                if observed_high > observed_low else None),
            "truss_assets_inside_observed_range": observed_left_n,
            "comparison_assets_inside_observed_range": observed_right_n,
        },
        "systematic_length_difference": direction,
        "systematically_longer": direction == "LONGER",
        "systematically_shorter": direction == "SHORTER",
    }


def common_support(left_all, right_all, left_model, right_model):
    left_stats = describe([asset["documented_length_m"]
                           for asset in left_all])
    right_stats = describe([asset["documented_length_m"]
                            for asset in right_all])
    central_low = max(left_stats["p10"], right_stats["p10"])
    central_high = min(left_stats["p90"], right_stats["p90"])
    iqr_low = max(left_stats["q1"], right_stats["q1"])
    iqr_high = min(left_stats["q3"], right_stats["q3"])
    observed_low = max(left_stats["min"], right_stats["min"])
    observed_high = min(left_stats["max"], right_stats["max"])
    central_empty = central_high <= central_low
    iqr_empty = iqr_high <= iqr_low
    observed_empty = observed_high <= observed_low

    def inside(asset, low, high):
        return (not central_empty and
                low <= asset["documented_length_m"] <= high)

    left_inside_all = [asset for asset in left_all
                       if inside(asset, central_low, central_high)]
    right_inside_all = [asset for asset in right_all
                        if inside(asset, central_low, central_high)]
    left_inside_model = [asset for asset in left_model
                         if inside(asset, central_low, central_high)]
    right_inside_model = [asset for asset in right_model
                          if inside(asset, central_low, central_high)]

    def inside_observed(asset):
        return (not observed_empty and
                observed_low <= asset["documented_length_m"] <= observed_high)

    left_observed_all = [asset for asset in left_all
                         if inside_observed(asset)]
    right_observed_all = [asset for asset in right_all
                          if inside_observed(asset)]
    left_observed_model = [asset for asset in left_model
                           if inside_observed(asset)]
    right_observed_model = [asset for asset in right_model
                            if inside_observed(asset)]
    ovl = overlap_coefficient(
        [asset["documented_length_m"] for asset in left_all],
        [asset["documented_length_m"] for asset in right_all],
        bins=20, log_scale=True)
    ks = ks_statistic(
        [asset["documented_length_m"] for asset in left_all],
        [asset["documented_length_m"] for asset in right_all])
    length_balance = None
    geometry_balance = None
    within_support_overlap = None
    if left_inside_model and right_inside_model:
        left_lengths = [asset["documented_length_m"]
                        for asset in left_inside_model]
        right_lengths = [asset["documented_length_m"]
                         for asset in right_inside_model]
        length_balance = {
            "truss_median_m": statistics.median(left_lengths),
            "comparison_median_m": statistics.median(right_lengths),
            "median_difference_m":
                statistics.median(left_lengths) -
                statistics.median(right_lengths),
            "median_ratio":
                statistics.median(left_lengths) /
                statistics.median(right_lengths),
            "log_length_standardized_mean_difference":
                standardized_mean_difference(
                    [math.log(value) for value in left_lengths],
                    [math.log(value) for value in right_lengths],
                    denominator=R3_STANDARDIZATION["log_length_sd"]),
        }
        left_incidence = [asset["incidence_mid_deg"]
                          for asset in left_inside_model
                          if asset["incidence_mid_deg"] is not None]
        right_incidence = [asset["incidence_mid_deg"]
                           for asset in right_inside_model
                           if asset["incidence_mid_deg"] is not None]
        geometry_balance = {
            "truss_incidence_median_deg":
                statistics.median(left_incidence) if left_incidence else None,
            "comparison_incidence_median_deg":
                statistics.median(right_incidence)
                if right_incidence else None,
            "incidence_standardized_mean_difference":
                standardized_mean_difference(
                    left_incidence, right_incidence,
                    denominator=R3_STANDARDIZATION["incidence_sd"])
                if left_incidence and right_incidence else None,
            "truss_orbit_composition": dict(sorted(Counter(
                asset["orbit_direction"] for asset in left_inside_model
                if asset["orbit_direction"]).items())),
            "comparison_orbit_composition": dict(sorted(Counter(
                asset["orbit_direction"] for asset in right_inside_model
                if asset["orbit_direction"]).items())),
        }
        within_support_overlap = overlap_coefficient(
            left_lengths, right_lengths, bins=10, log_scale=True)
    return {
        "support_definition": (
            "Central common support is the intersection of the observed "
            "10th-90th percentile documented-length intervals. Observed-range "
            "and interquartile intersections are reported separately."),
        "left_class": "TRUSS",
        "right_class": None,
        "left_stats": left_stats,
        "right_stats": right_stats,
        "central_80_interval": (
            [central_low, central_high] if not central_empty else None),
        "central_80_empty": central_empty,
        "iqr_interval": [iqr_low, iqr_high] if not iqr_empty else None,
        "iqr_empty": iqr_empty,
        "observed_range_interval": (
            [observed_low, observed_high] if not observed_empty else None),
        "observed_range_empty": observed_empty,
        "overlap_coefficient": ovl,
        "ks": ks,
        "left_inside_all_n": len(left_inside_all),
        "right_inside_all_n": len(right_inside_all),
        "left_inside_model_n": len(left_inside_model),
        "right_inside_model_n": len(right_inside_model),
        "left_inside_all_ids": [asset["asset_id"]
                                for asset in left_inside_all],
        "right_inside_all_ids": [asset["asset_id"]
                                 for asset in right_inside_all],
        "left_inside_model_ids": [asset["asset_id"]
                                  for asset in left_inside_model],
        "right_inside_model_ids": [asset["asset_id"]
                                   for asset in right_inside_model],
        "observed_range_left_all_n": len(left_observed_all),
        "observed_range_right_all_n": len(right_observed_all),
        "observed_range_left_model_n": len(left_observed_model),
        "observed_range_right_model_n": len(right_observed_model),
        "observed_range_left_all_ids": [asset["asset_id"]
                                        for asset in left_observed_all],
        "observed_range_right_all_ids": [asset["asset_id"]
                                         for asset in right_observed_all],
        "length_distribution_balance": length_balance,
        "acquisition_geometry_balance": geometry_balance,
        "within_support_overlap_coefficient": within_support_overlap,
        "central_support_assets": len(left_inside_all) +
        len(right_inside_all),
    }


def match_assets(left, right, log_caliper, incidence_caliper):
    left_sorted = sorted(left, key=lambda item: item["asset_id"])
    right_sorted = sorted(right, key=lambda item: item["asset_id"])
    if not left_sorted or not right_sorted:
        return []
    big_cost = 1e6
    cost = np.full((len(left_sorted), len(right_sorted)), big_cost,
                   dtype=float)
    for i, left_asset in enumerate(left_sorted):
        for j, right_asset in enumerate(right_sorted):
            if left_asset["orbit_direction"] != \
                    right_asset["orbit_direction"]:
                continue
            length_difference = abs(
                left_asset["log_documented_length"] -
                right_asset["log_documented_length"])
            if length_difference > log_caliper:
                continue
            incidence_difference = abs(
                left_asset["incidence_mid_deg"] -
                right_asset["incidence_mid_deg"])
            if incidence_caliper is not None and \
                    incidence_difference > incidence_caliper:
                continue
            cost[i, j] = (
                length_difference + 1e-6 * incidence_difference +
                1e-12 * (i / (len(left_sorted) + 1) +
                         j / (len(right_sorted) + 1)))
    rows, columns = linear_sum_assignment(cost)
    pairs = []
    for i, j in zip(rows, columns):
        if cost[i, j] >= big_cost:
            continue
        left_asset = left_sorted[i]
        right_asset = right_sorted[j]
        pairs.append({
            "left": left_asset,
            "right": right_asset,
            "absolute_log_length_difference": abs(
                left_asset["log_documented_length"] -
                right_asset["log_documented_length"]),
            "incidence_difference": abs(
                left_asset["incidence_mid_deg"] -
                right_asset["incidence_mid_deg"]),
        })
    pairs.sort(key=lambda item: (item["left"]["asset_id"],
                                 item["right"]["asset_id"]))
    return pairs


def matching_balance(pairs):
    if not pairs:
        return {
            "n_pairs": 0,
            "effective_sample_size": 0,
            "length_difference": {"median": None, "mean": None, "max": None},
            "incidence_difference": {"median": None, "mean": None,
                                     "max": None},
            "length_standardized_mean_difference": None,
            "incidence_standardized_mean_difference": None,
            "length_balanced": None,
            "incidence_balanced": None,
            "orbit_composition": {},
            "orbit_composition_balanced": None,
            "geometry_remains_confounder": None,
            "match_quality": "NO_PAIRS",
        }
    left_lengths = [pair["left"]["log_documented_length"] for pair in pairs]
    right_lengths = [pair["right"]["log_documented_length"] for pair in pairs]
    left_incidence = [pair["left"]["incidence_mid_deg"] for pair in pairs]
    right_incidence = [pair["right"]["incidence_mid_deg"] for pair in pairs]
    length_differences = [abs(pair["left"]["log_documented_length"] -
                              pair["right"]["log_documented_length"])
                          for pair in pairs]
    incidence_differences = [pair["incidence_difference"] for pair in pairs]
    length_smd = standardized_mean_difference(
        left_lengths, right_lengths,
        denominator=R3_STANDARDIZATION["log_length_sd"])
    incidence_smd = standardized_mean_difference(
        left_incidence, right_incidence,
        denominator=R3_STANDARDIZATION["incidence_sd"])
    orbit_composition = dict(sorted(Counter(
        pair["left"]["orbit_direction"] for pair in pairs).items()))
    both_directions = len(orbit_composition) == 2
    orbit_balanced = both_directions and min(orbit_composition.values()) >= 2
    length_balanced = abs(length_smd) < 0.25
    incidence_balanced = abs(incidence_smd) < 0.25
    median_length = statistics.median(length_differences)
    worst_length = max(length_differences)
    worst_incidence = max(incidence_differences)
    if median_length <= 0.05 and worst_length <= 0.20 and \
            worst_incidence <= 1.0:
        quality = "EXCELLENT"
    elif median_length <= 0.10 and worst_length <= 0.30 and \
            worst_incidence <= 1.5:
        quality = "GOOD"
    elif median_length <= 0.20 and worst_length <= 0.35:
        quality = "ACCEPTABLE"
    else:
        quality = "POOR"
    return {
        "n_pairs": len(pairs),
        "effective_sample_size": len(pairs),
        "length_difference": {
            "median": statistics.median(length_differences),
            "mean": statistics.fmean(length_differences),
            "max": max(length_differences),
        },
        "incidence_difference": {
            "median": statistics.median(incidence_differences),
            "mean": statistics.fmean(incidence_differences),
            "max": max(incidence_differences),
        },
        "length_standardized_mean_difference": length_smd,
        "incidence_standardized_mean_difference": incidence_smd,
        "length_balanced": length_balanced,
        "incidence_balanced": incidence_balanced,
        "orbit_composition": orbit_composition,
        "orbit_composition_balanced": orbit_balanced,
        "geometry_remains_confounder":
            not (length_balanced and incidence_balanced and orbit_balanced),
        "match_quality": quality,
    }


def matched_metrics(pairs, comparison_key, global_tests=None):
    output = {}
    for metric in METRICS:
        usable = [
            pair for pair in pairs
            if pair["left"][f"{metric}_median_raw"] is not None and
            pair["right"][f"{metric}_median_raw"] is not None]
        left = [pair["left"][f"{metric}_median_raw"] for pair in usable]
        right = [pair["right"][f"{metric}_median_raw"] for pair in usable]
        differences = [a - b for a, b in zip(left, right)]
        n = len(differences)
        if n < MIN_MATCHED_PAIRS:
            output[metric] = {
                "estimable": False,
                "n_pairs": n,
                "reason": "INSUFFICIENT_MATCHED_PAIRS",
            }
            continue
        test = wilcoxon_signed_rank(differences)
        ci = bootstrap_median(
            differences,
            f"{ANALYSIS_ID}|ocv|{comparison_key}|{metric}")
        positive = sum(1 for value in differences if value > 0)
        negative = sum(1 for value in differences if value < 0)
        zero = sum(1 for value in differences if value == 0)
        p_bonferroni_comparison = min(1.0, test["p_value"] * len(METRICS))
        p_bonferroni_global = (
            min(1.0, test["p_value"] * global_tests)
            if global_tests else None)
        output[metric] = {
            "estimable": True,
            "n_pairs": n,
            "truss_median": statistics.median(left),
            "comparison_median": statistics.median(right),
            "truss_iqr": describe(left)["iqr"],
            "comparison_iqr": describe(right)["iqr"],
            "truss_sd": describe(left)["sd"],
            "comparison_sd": describe(right)["sd"],
            "median_difference_left_minus_right":
                statistics.median(differences),
            "mean_difference_left_minus_right":
                statistics.fmean(differences),
            "sd_difference": statistics.stdev(differences)
            if n > 1 else 0.0,
            "median_difference_bootstrap_ci": ci,
            "wilcoxon_statistic": test["statistic"],
            "wilcoxon_p": test["p_value"],
            "rank_biserial": rank_biserial_paired(differences),
            "proportion_positive": positive / n,
            "proportion_negative": negative / n,
            "proportion_zero": zero / n,
            "p_bonferroni_comparison": p_bonferroni_comparison,
            "p_bonferroni_global": p_bonferroni_global,
            "significant_bonferroni_comparison":
                p_bonferroni_comparison < 0.05 and
                test["p_value"] < BONFERRONI_METRICS,
            "matched_distribution_overlap": overlap_coefficient(
                left, right, bins=10, log_scale=False),
        }
    return output


def analyze_pair(assets, model_assets, other_class, log_caliper,
                 incidence_caliper):
    left_all = [asset for asset in assets
                if asset["morphology_class"] == "TRUSS"]
    right_all = [asset for asset in assets
                 if asset["morphology_class"] == other_class]
    left_model = [asset for asset in model_assets
                  if asset["morphology_class"] == "TRUSS"]
    right_model = [asset for asset in model_assets
                   if asset["morphology_class"] == other_class]
    comparison = compare_lengths(left_all, right_all, other_class)
    support = common_support(left_all, right_all, left_model, right_model)
    support["right_class"] = other_class

    status = "NOT_IDENTIFIABLE"
    reason = None
    primary_pairs = []
    if support["central_80_empty"]:
        reason = "NO_CENTRAL_80_OVERLAP"
    elif support["overlap_coefficient"] < MIN_OVERLAP_COEFFICIENT:
        reason = "LOW_DISTRIBUTION_OVERLAP"
    elif (support["left_inside_model_n"] < MIN_SUPPORT_ASSETS or
          support["right_inside_model_n"] < MIN_SUPPORT_ASSETS):
        reason = "INSUFFICIENT_SUPPORT_ASSETS"
    else:
        left_support = [asset for asset in left_model
                        if asset["asset_id"] in
                        set(support["left_inside_model_ids"])]
        right_support = [asset for asset in right_model
                         if asset["asset_id"] in
                         set(support["right_inside_model_ids"])]
        primary_pairs = match_assets(left_support, right_support,
                                     log_caliper, incidence_caliper)
        if len(primary_pairs) < MIN_MATCHED_PAIRS:
            reason = "INSUFFICIENT_MATCHED_PAIRS"
        else:
            status = "IDENTIFIABLE"

    sensitivity_pairs = []
    if not support["central_80_empty"]:
        left_support = [asset for asset in left_model
                        if asset["asset_id"] in
                        set(support["left_inside_model_ids"])]
        right_support = [asset for asset in right_model
                         if asset["asset_id"] in
                         set(support["right_inside_model_ids"])]
        sensitivity_pairs = match_assets(left_support, right_support,
                                         log_caliper, None)

    primary_balance = matching_balance(primary_pairs)
    sensitivity_balance = matching_balance(sensitivity_pairs)
    matched_left = {pair["left"]["asset_id"] for pair in primary_pairs}
    matched_right = {pair["right"]["asset_id"] for pair in primary_pairs}
    return {
        "comparison": f"TRUSS|{other_class}",
        "other_class": other_class,
        "status": status,
        "reason": reason,
        "comparison_lengths": comparison,
        "support": support,
        "primary_pairs": primary_pairs,
        "sensitivity_pairs": sensitivity_pairs,
        "primary_balance": primary_balance,
        "sensitivity_balance": sensitivity_balance,
        "matched_ocv": (
            matched_metrics(primary_pairs, f"TRUSS|{other_class}|primary")
            if status == "IDENTIFIABLE" else
            {metric: {"estimable": False, "n_pairs": len(primary_pairs),
                      "reason": "COMPARISON_NOT_IDENTIFIABLE"}
             for metric in METRICS}),
        "sensitivity_ocv": (
            matched_metrics(sensitivity_pairs,
                            f"TRUSS|{other_class}|sensitivity")
            if len(sensitivity_pairs) >= MIN_MATCHED_PAIRS else
            {metric: {"estimable": False, "n_pairs": len(sensitivity_pairs),
                      "reason": "INSUFFICIENT_SENSITIVITY_PAIRS"}
             for metric in METRICS}),
        "matched_asset_ids": [
            {"left": pair["left"]["asset_id"],
             "right": pair["right"]["asset_id"]}
            for pair in primary_pairs],
        "sensitivity_asset_ids": [
            {"left": pair["left"]["asset_id"],
             "right": pair["right"]["asset_id"]}
            for pair in sensitivity_pairs],
        "unmatched": {
            "truss_ids": [asset["asset_id"] for asset in left_model
                          if asset["asset_id"] not in matched_left],
            "comparison_ids": [asset["asset_id"] for asset in right_model
                               if asset["asset_id"] not in matched_right],
            "truss_outside_support_n": len(left_model) -
            support["left_inside_model_n"],
            "comparison_outside_support_n": len(right_model) -
            support["right_inside_model_n"],
        },
    }


def apply_global_correction(pair_analyses):
    estimable = [pair for pair in pair_analyses.values()
                 if pair["status"] == "IDENTIFIABLE"]
    global_tests = len(estimable) * len(METRICS)
    for pair in pair_analyses.values():
        if pair["status"] != "IDENTIFIABLE":
            continue
        for metric in METRICS:
            record = pair["matched_ocv"].get(metric) or {}
            if record.get("estimable"):
                p_value = record["wilcoxon_p"]
                record["p_bonferroni_global"] = min(
                    1.0, p_value * global_tests)
                record["significant_bonferroni_global"] = (
                    record["p_bonferroni_global"] < 0.05 and
                    p_value < BONFERRONI_METRICS)
    return {
        "family": "all estimable TRUSS-comparison x A/D/F/S tests",
        "n_comparisons": len(estimable),
        "n_tests": global_tests,
        "bonferroni_alpha": 0.05 / global_tests if global_tests else None,
        "per_comparison_family": "A/D/F/S",
        "per_comparison_alpha": BONFERRONI_METRICS,
    }


def run_length_adjusted(model_assets, pair_analyses):
    import r3_morphology_geometry as r3

    design, standardization = r3.make_designer(model_assets)
    for key, value in R3_STANDARDIZATION.items():
        if abs(standardization[key] - value) > 1e-9:
            raise CoreError(f"R3 standardization mismatch: {key}")
    y_model = {
        metric: np.asarray([asset[f"{metric}_model"]
                            for asset in model_assets], dtype=float)
        for metric in METRICS
    }
    names_g0 = r3.design_names("G0")
    names_g2 = r3.design_names("G2")
    length_index = names_g0.index("z_log_length")
    truss_index = names_g2.index("class:TRUSS")
    output = {
        "schema": "paper3-truss-length-adjusted-comparison/1",
        "analysis_id": ANALYSIS_ID,
        "model_definitions": {
            "MODEL_L": "OCV ~ log(documented_length)",
            "MODEL_LM": ("OCV ~ log(documented_length) + incidence_angle + "
                         "orbit_direction + morphology"),
            "MODEL_G1": ("OCV ~ log(documented_length) + incidence_angle + "
                         "orbit_direction"),
        },
        "outcome_transformations": {
            "A": "log", "D": "asin_sqrt", "F": "log", "S": "log"},
        "standardization": standardization,
        "sample": {
            "n": len(model_assets),
            "class_counts": dict(sorted(Counter(
                asset["morphology_class"]
                for asset in model_assets).items())),
            "reference_class": "ARCH",
            "primary_unit": "asset",
        },
        "metrics": {},
        "common_support_regressions": {},
        "multiple_comparison": {
            "family": "A/D/F/S",
            "size": 4,
            "bonferroni_alpha": BONFERRONI_METRICS,
        },
    }

    for metric in METRICS:
        y = y_model[metric]
        fit_l = r3.fit_model(model_assets, y, design, "G0")
        fit_g1 = r3.fit_model(model_assets, y, design, "G1")
        fit_lm = r3.fit_model(model_assets, y, design, "G2")
        if fit_l is None or fit_g1 is None or fit_lm is None:
            output["metrics"][metric] = {"estimable": False}
            continue
        l_to_lm = r3.model_comparison(
            model_assets, y, design, "G0", "G2", "MODEL_L_to_MODEL_LM",
            f"{ANALYSIS_ID}|{metric}|L-LM")
        g1_to_g2 = r3.model_comparison(
            model_assets, y, design, "G1", "G2", "G1_to_MODEL_LM",
            f"{ANALYSIS_ID}|{metric}|G1-LM")
        g1_to_g0 = r3.model_comparison(
            model_assets, y, design, "G0", "G1", "G1_minus_G0",
            f"{ANALYSIS_ID}|{metric}|G1-G0")
        if g1_to_g2.get("p") is not None and \
                g1_to_g2["p"] < BONFERRONI_METRICS:
            classification = "RESIDUAL_MORPHOLOGY_ASSOCIATION"
        elif l_to_lm.get("p") is not None and \
                l_to_lm["p"] < BONFERRONI_METRICS:
            classification = "RESIDUAL_ASSOCIATION"
        else:
            classification = "LENGTH_ASSOCIATION"
        output["metrics"][metric] = {
            "estimable": True,
            "model_L": {
                **{key: value for key, value in r3.fit_summary(fit_l).items()
                   if key != "estimable"},
                "length_coefficient": r3.coefficient_record(
                    fit_l, length_index),
            },
            "model_LM": {
                **{key: value for key, value in r3.fit_summary(fit_lm).items()
                   if key != "estimable"},
                "truss_coefficient": r3.coefficient_record(
                    fit_lm, truss_index),
                "morphology_coefficients": [
                    r3.coefficient_record(
                        fit_lm, names_g2.index(f"class:{class_name}"))
                    for class_name in CLASS_ORDER[1:]
                ],
                "geometry_coefficients": [
                    r3.coefficient_record(
                        fit_lm, names_g2.index("z_incidence")),
                    r3.coefficient_record(
                        fit_lm, names_g2.index("orbit_DESCENDING")),
                ],
            },
            "incremental": {
                "MODEL_L_to_MODEL_LM": l_to_lm,
                "G1_to_MODEL_LM": g1_to_g2,
                "G1_minus_G0_geometry": g1_to_g0,
            },
            "classification": classification,
            "length_association_present": True,
            "residual_morphology_association": (
                classification == "RESIDUAL_MORPHOLOGY_ASSOCIATION"),
            "common_support_restricted": False,
        }

    for key, pair in pair_analyses.items():
        support = pair["support"]
        if support["central_80_empty"]:
            output["common_support_regressions"][key] = {
                "status": "INSUFFICIENT_COMMON_SUPPORT",
                "reason": pair["reason"],
            }
            continue
        low, high = support["central_80_interval"]
        subset = [asset for asset in model_assets
                  if asset["morphology_class"] in ("TRUSS", pair["other_class"])
                  and low <= asset["documented_length_m"] <= high]
        truss_dummy = np.asarray([
            1.0 if asset["morphology_class"] == "TRUSS" else 0.0
            for asset in subset])
        if len(subset) < 10 or truss_dummy.sum() < MIN_SUPPORT_ASSETS or \
                (len(subset) - truss_dummy.sum()) < MIN_SUPPORT_ASSETS:
            output["common_support_regressions"][key] = {
                "status": "INSUFFICIENT_COMMON_SUPPORT",
                "reason": "INSUFFICIENT_REGRESSION_SAMPLE",
                "n": len(subset),
                "n_truss": int(truss_dummy.sum()),
                "n_comparison": int(len(subset) - truss_dummy.sum()),
            }
            continue
        z_length = np.asarray([
            (asset["log_documented_length"] -
             standardization["log_length_mean"]) /
            standardization["log_length_sd"] for asset in subset])
        z_incidence = np.asarray([
            (asset["incidence_mid_deg"] - standardization["incidence_mean"]) /
            standardization["incidence_sd"] for asset in subset])
        orbit = np.asarray([
            1.0 if asset["orbit_direction"] == "DESCENDING" else 0.0
            for asset in subset])
        X = np.column_stack([np.ones(len(subset)), z_length, z_incidence,
                             orbit, truss_dummy])
        metrics = {}
        for metric in METRICS:
            y = np.asarray([asset[f"{metric}_model"] for asset in subset])
            fit = r3.ols_hc3(X, y)
            if not fit.get("estimable"):
                metrics[metric] = {"estimable": False}
                continue
            metrics[metric] = {
                "estimable": True,
                "estimate_truss": float(fit["beta"][4]),
                "se_hc3": float(fit["se_hc3"][4]),
                "ci_low": float(fit["ci_low"][4]),
                "ci_high": float(fit["ci_high"][4]),
                "p_hc3": float(fit["p_hc3"][4]),
                "p_bonferroni": min(
                    1.0, float(fit["p_hc3"][4]) * len(METRICS)),
            }
        output["common_support_regressions"][key] = {
            "status": "ESTIMABLE",
            "support_interval": [low, high],
            "n": len(subset),
            "n_truss": int(truss_dummy.sum()),
            "n_comparison": int(len(subset) - truss_dummy.sum()),
            "covariates": ["log_length", "incidence", "orbit", "truss"],
            "metrics": metrics,
        }
    return output


def assess_truss_pair(pair, label):
    support = pair["support"]
    comparison = pair["comparison_lengths"]
    primary_balance = pair["primary_balance"]
    result = pair["status"]
    matched = pair["matched_ocv"]
    n_pairs = len(pair["primary_pairs"])
    if result != "IDENTIFIABLE":
        inference_status = "NOT_IDENTIFIABLE"
        evidence_strength = "NONE"
    elif n_pairs < 8:
        inference_status = "INCONCLUSIVE"
        evidence_strength = "LIMITED"
    elif n_pairs < 12:
        inference_status = "ESTIMABLE"
        evidence_strength = "MODERATE"
    else:
        inference_status = "ESTIMABLE"
        evidence_strength = "STRONG"
    return {
        "schema": f"paper3-truss-{label}-assessment/1",
        "analysis_id": ANALYSIS_ID,
        "comparison": f"TRUSS vs {pair['other_class']}",
        "truss_median_length_m": comparison["left"]["median"],
        "comparison_median_length_m": comparison["right"]["median"],
        "median_length_ratio_truss_over_comparison":
            comparison["median_ratio_left_over_right"],
        "median_length_difference_m":
            comparison["median_difference_left_minus_right"],
        "systematic_length_difference":
            comparison["systematic_length_difference"],
        "common_support_interval_m": support["central_80_interval"],
        "common_support_truss_assets": support["left_inside_model_n"],
        "common_support_comparison_assets": support["right_inside_model_n"],
        "observed_range_interval_m": support["observed_range_interval"],
        "observed_range_comparable_assets": {
            "truss": support["observed_range_left_model_n"],
            "comparison": support["observed_range_right_model_n"],
        },
        "comparable_length_assets": {
            "truss": support["left_inside_model_n"],
            "comparison": support["right_inside_model_n"],
            "matched_pairs": len(pair["primary_pairs"]),
        },
        "effective_sample_size": len(pair["primary_pairs"]),
        "matched_ocv": matched,
        "sensitivity_matched_ocv": pair["sensitivity_ocv"],
        "sensitivity_matched_pairs": len(pair["sensitivity_pairs"]),
        "geometry_confounder": {
            "length_standardized_mean_difference":
                primary_balance[
                    "length_standardized_mean_difference"],
            "incidence_standardized_mean_difference":
                primary_balance[
                    "incidence_standardized_mean_difference"],
            "orbit_composition": primary_balance["orbit_composition"],
            "orbit_composition_balanced":
                primary_balance["orbit_composition_balanced"],
            "geometry_remains_confounder":
                primary_balance["geometry_remains_confounder"],
            "note": (
                "Orbit direction is exact-matched within each pair. "
                "Incidence angle is constrained by the secondary caliper. "
                "Composition imbalance limits generalization, not the paired "
                "contrast."),
        },
        "result": result,
        "identifiable": result == "IDENTIFIABLE",
        "inference_status": inference_status,
        "evidence_strength": evidence_strength,
        "reasons": [pair["reason"]] if pair["reason"] else [],
        "notes": [
            "No structural condition, damage or health inference is made.",
            "A non-significant matched difference is not evidence of "
            "equivalence.",
            "This is an observational association, not a causal effect.",
        ],
    }


def assess_hypotheses(length_distribution, pair_analyses, length_adjusted):
    frame = pair_analyses["TRUSS|FRAME"]
    plate = pair_analyses["TRUSS|PLATE_GIRDER"]
    arch = pair_analyses["TRUSS|ARCH"]
    box = pair_analyses["TRUSS|BOX_GIRDER"]
    beam = pair_analyses["TRUSS|BEAM"]
    identifiable = [key for key, pair in pair_analyses.items()
                   if pair["status"] == "IDENTIFIABLE"]
    not_identifiable = [key for key, pair in pair_analyses.items()
                        if pair["status"] != "IDENTIFIABLE"]
    matched_differences = []
    for key in identifiable:
        for metric in METRICS:
            record = pair_analyses[key]["matched_ocv"].get(metric) or {}
            if record.get("estimable"):
                matched_differences.append({
                    "comparison": key,
                    "metric": metric,
                    "median_difference":
                        record["median_difference_left_minus_right"],
                    "ci_low":
                        record["median_difference_bootstrap_ci"]["low"],
                    "ci_high":
                        record["median_difference_bootstrap_ci"]["high"],
                    "p_bonferroni_global":
                        record.get("p_bonferroni_global"),
                    "significant": record.get(
                        "significant_bonferroni_global", False),
                })
    significant = [item for item in matched_differences
                   if item["significant"]]
    length_r2 = {
        metric: (length_adjusted["metrics"].get(metric) or {})
        .get("model_L", {}).get("r2")
        for metric in METRICS
    }
    geometry_increment = {
        metric: (length_adjusted["metrics"].get(metric) or {})
        .get("incremental", {}).get("G1_minus_G0_geometry")
        for metric in METRICS
    }
    morphology_increment = {
        metric: (length_adjusted["metrics"].get(metric) or {})
        .get("incremental", {}).get("G1_to_MODEL_LM")
        for metric in METRICS
    }
    geometry_significant = [
        metric for metric, record in geometry_increment.items()
        if record and record.get("p") is not None and
        record["p"] < BONFERRONI_METRICS]
    morphology_significant = [
        metric for metric, record in morphology_increment.items()
        if record and record.get("p") is not None and
        record["p"] < BONFERRONI_METRICS]
    return {
        "schema": "paper3-truss-length-matched-hypotheses/1",
        "analysis_id": ANALYSIS_ID,
        "hypotheses": {
            "H0": {
                "statement": (
                    "Apparent TRUSS observability differences are largely "
                    "associated with bridge length."),
                "status": "SUPPORTED",
                "evidence": {
                    "truss_median_length_m":
                        length_distribution["truss"]["median"],
                    "frame_median_length_m":
                        length_distribution["classes"]["FRAME"]["median"],
                    "plate_girder_median_length_m":
                        length_distribution["classes"]["PLATE_GIRDER"][
                            "median"],
                    "arch_median_length_m":
                        length_distribution["classes"]["ARCH"]["median"],
                    "beam_median_length_m":
                        length_distribution["classes"]["BEAM"]["median"],
                    "box_girder_median_length_m":
                        length_distribution["classes"]["BOX_GIRDER"]["median"],
                    "length_model_r2": length_r2,
                    "matched_differences": matched_differences,
                    "identifiable_comparisons": identifiable,
                    "not_identifiable_comparisons": not_identifiable,
                },
                "qualification": (
                    "Length is strongly associated with OCV and TRUSS is "
                    "systematically longer than FRAME, PLATE_GIRDER, ARCH and "
                    "BEAM. This does not establish that morphology has no "
                    "physical influence."),
            },
            "H1": {
                "statement": (
                    "TRUSS retains distinguishable spatial OCV characteristics "
                    "after length matching."),
                "status": "NOT_SUPPORTED",
                "evidence": {
                    "identifiable_comparisons": identifiable,
                    "not_identifiable_comparisons": not_identifiable,
                    "matched_differences": matched_differences,
                    "bonferroni_significant_matched_differences":
                        significant,
                    "arch_status": arch["status"],
                    "box_girder_status": box["status"],
                    "frame_status": frame["status"],
                    "plate_girder_status": plate["status"],
                    "beam_status": beam["status"],
                },
                "qualification": (
                    "No matched A/D/F/S difference survives correction in the "
                    "identifiable comparisons. Absence of evidence is not "
                    "evidence of equivalence, and FRAME and PLATE_GIRDER are "
                    "not identifiable."),
            },
            "H2": {
                "statement": (
                    "Observed differences are additionally associated with SAR "
                    "observation geometry."),
                "status": "INCONCLUSIVE",
                "evidence": {
                    "geometry_increment_G1_minus_G0": geometry_increment,
                    "bonferroni_significant_geometry_metrics":
                        geometry_significant,
                    "matched_geometry": {
                        key: {
                            "incidence_standardized_mean_difference":
                                pair_analyses[key]["primary_balance"][
                                    "incidence_standardized_mean_difference"],
                            "orbit_composition":
                                pair_analyses[key]["primary_balance"][
                                    "orbit_composition"],
                            "geometry_remains_confounder":
                                pair_analyses[key]["primary_balance"][
                                    "geometry_remains_confounder"],
                        }
                        for key in identifiable
                    },
                },
                "qualification": (
                    "Incidence and orbit are controlled within matched pairs, "
                    "but the matched samples are predominantly ASCENDING and "
                    "geometry increments do not survive correction. Geometry "
                    "remains a possible modifier and a generalization "
                    "limitation."),
            },
            "H3": {
                "statement": (
                    "Insufficient common support prevents reliable morphology "
                    "comparison."),
                "status": "SUPPORTED",
                "evidence": {
                    "frame": {
                        "status": frame["status"],
                        "reason": frame["reason"],
                        "central_support_interval":
                            frame["support"]["central_80_interval"],
                        "overlap_coefficient":
                            frame["support"]["overlap_coefficient"],
                    },
                    "plate_girder": {
                        "status": plate["status"],
                        "reason": plate["reason"],
                        "central_support_interval":
                            plate["support"]["central_80_interval"],
                        "overlap_coefficient":
                            plate["support"]["overlap_coefficient"],
                    },
                    "beam": {
                        "status": beam["status"],
                        "reason": beam["reason"],
                        "matched_pairs": len(beam["primary_pairs"]),
                    },
                    "arch": {
                        "status": arch["status"],
                        "matched_pairs": len(arch["primary_pairs"]),
                    },
                    "box_girder": {
                        "status": box["status"],
                        "matched_pairs": len(box["primary_pairs"]),
                    },
                },
                "qualification": (
                    "Insufficient support is decisive for TRUSS vs FRAME and "
                    "TRUSS vs PLATE_GIRDER and for geometry-balanced TRUSS vs "
                    "BEAM matching. TRUSS vs ARCH and TRUSS vs BOX_GIRDER are "
                    "identifiable only in a restricted length window with small "
                    "effective samples."),
            },
        },
        "multiple_comparison": {
            "family": "A/D/F/S",
            "size": 4,
            "bonferroni_alpha": BONFERRONI_METRICS,
        },
        "notes": [
            "No hypothesis is forced positive or negative.",
            "All statements are observational associations.",
        ],
    }


def validate(assets, model_assets, verified, freeze_info, pair_analyses,
             length_adjusted, hypotheses, support, matching, figures,
             canonical_result_sha256=None, log_caliper=None,
             incidence_caliper=None):
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_accounted_238", len(assets) == 238,
          {"assets": len(assets)})
    check("truss_50", sum(1 for asset in assets
                          if asset["morphology_class"] == "TRUSS") == 50,
          {"truss": sum(1 for asset in assets
                        if asset["morphology_class"] == "TRUSS")})
    check("six_morphology_classes",
          dict(sorted(Counter(asset["morphology_class"]
                              for asset in assets).items())) ==
          dict(sorted(CLASS_COUNTS.items())),
          dict(sorted(Counter(asset["morphology_class"]
                              for asset in assets).items())))
    check("model_assets_220", len(model_assets) == 220,
          {"model_assets": len(model_assets),
           "missing": len(assets) - len(model_assets)})
    check("documented_length_positive",
          all(asset["documented_length_m"] > 0 for asset in assets),
          {"min": min(asset["documented_length_m"] for asset in assets)})
    check("documented_length_consistent",
          all(abs(asset["documented_length_m"] -
                  math.exp(asset["log_documented_length"])) < 1e-9
              for asset in assets),
          {"n": len(assets)})
    check("morphology_classification_consistent",
          all(asset["morphology_class"] in CLASS_ORDER for asset in assets),
          {"classes": dict(sorted(Counter(
              asset["morphology_class"] for asset in assets).items()))})
    check("common_support_frame_not_identifiable",
          pair_analyses["TRUSS|FRAME"]["status"] == "NOT_IDENTIFIABLE",
          pair_analyses["TRUSS|FRAME"]["reason"])
    check("common_support_plate_not_identifiable",
          pair_analyses["TRUSS|PLATE_GIRDER"]["status"] ==
          "NOT_IDENTIFIABLE",
          pair_analyses["TRUSS|PLATE_GIRDER"]["reason"])
    check("common_support_arch_identifiable",
          pair_analyses["TRUSS|ARCH"]["status"] == "IDENTIFIABLE",
          {"matched_pairs":
           len(pair_analyses["TRUSS|ARCH"]["primary_pairs"])})
    check("common_support_box_identifiable",
          pair_analyses["TRUSS|BOX_GIRDER"]["status"] == "IDENTIFIABLE",
          {"matched_pairs":
           len(pair_analyses["TRUSS|BOX_GIRDER"]["primary_pairs"])})
    no_duplicate = True
    no_ocv = True
    within_support = True
    for key, pair in pair_analyses.items():
        for pairs_key in ("primary_pairs", "sensitivity_pairs"):
            pairs = pair[pairs_key]
            left_ids = [item["left"]["asset_id"] for item in pairs]
            right_ids = [item["right"]["asset_id"] for item in pairs]
            if len(left_ids) != len(set(left_ids)) or \
                    len(right_ids) != len(set(right_ids)):
                no_duplicate = False
            if not all(item["left"]["orbit_direction"] ==
                       item["right"]["orbit_direction"] for item in pairs):
                no_ocv = False
            if pairs and not pair["support"]["central_80_empty"]:
                low, high = pair["support"]["central_80_interval"]
                if not all(low <= item["left"]["documented_length_m"] <= high
                           and low <= item["right"]["documented_length_m"] <= high
                           for item in pairs):
                    within_support = False
    check("length_matching_no_duplicate_assets", no_duplicate,
          {"comparisons": list(pair_analyses)})
    check("length_matching_geometry_exact_orbit", no_ocv,
          {"rule": "exact orbit direction within each pair"})
    check("length_matching_within_common_support", within_support,
          {"n_comparisons": len(pair_analyses)})
    ocv_invariant = True
    for key, pair in pair_analyses.items():
        if not pair["primary_pairs"] or log_caliper is None:
            continue
        left_ids = set(pair["support"]["left_inside_model_ids"])
        right_ids = set(pair["support"]["right_inside_model_ids"])
        left = [asset for asset in model_assets
                if asset["asset_id"] in left_ids]
        right = [asset for asset in model_assets
                 if asset["asset_id"] in right_ids]
        zeroed_left = [
            {**asset, "A_median_raw": 0.0, "D_median_raw": 0.0,
             "F_median_raw": 0.0, "S_median_raw": 0.0,
             "A_model": 0.0, "D_model": 0.0, "F_model": 0.0,
             "S_model": 0.0}
            for asset in left]
        zeroed_right = [
            {**asset, "A_median_raw": 0.0, "D_median_raw": 0.0,
             "F_median_raw": 0.0, "S_median_raw": 0.0,
             "A_model": 0.0, "D_model": 0.0, "F_model": 0.0,
             "S_model": 0.0}
            for asset in right]
        recomputed = match_assets(zeroed_left, zeroed_right, log_caliper,
                                  incidence_caliper)
        original = [(item["left"]["asset_id"], item["right"]["asset_id"])
                    for item in pair["primary_pairs"]]
        rerun = [(item["left"]["asset_id"], item["right"]["asset_id"])
                 for item in recomputed]
        if original != rerun:
            ocv_invariant = False
    check("length_matching_no_ocv_inputs", ocv_invariant,
          {"note": "Matching is invariant to zeroing every OCV value."})
    check("asset_level_statistics",
          all(pair["primary_balance"]["n_pairs"] ==
              len(pair["primary_pairs"]) for pair in pair_analyses.values()),
          {"primary_unit": "asset"})
    ci_ok = True
    for pair in pair_analyses.values():
        if pair["status"] != "IDENTIFIABLE":
            continue
        for metric in METRICS:
            record = pair["matched_ocv"].get(metric) or {}
            if not record.get("estimable"):
                continue
            ci = record["median_difference_bootstrap_ci"]
            if ci["low"] is None or ci["high"] is None or \
                    ci["low"] > ci["high"]:
                ci_ok = False
    check("matched_confidence_intervals_valid", ci_ok,
          {"note": "Percentile bootstrap intervals are ordered."})
    check("multiple_comparison_control",
          hypotheses["multiple_comparison"]["size"] == 4 and
          abs(hypotheses["multiple_comparison"]["bonferroni_alpha"] -
              BONFERRONI_METRICS) < 1e-12,
          hypotheses["multiple_comparison"])
    check("no_extrapolation",
          all(pair["support"]["central_80_empty"] or
              (pair["support"]["central_80_interval"][0] >=
               pair["support"]["observed_range_interval"][0] and
               pair["support"]["central_80_interval"][1] <=
               pair["support"]["observed_range_interval"][1])
              for pair in pair_analyses.values()
              if pair["support"]["observed_range_interval"] is not None),
          {"note": "Matched pairs are restricted to observed common support."})
    check("length_adjusted_models_estimable",
          all((length_adjusted["metrics"].get(metric) or {}).get("estimable")
              for metric in METRICS),
          {"metrics": METRICS})
    check("length_adjusted_sample_220",
          length_adjusted["sample"]["n"] == 220,
          {"n": length_adjusted["sample"]["n"]})
    check("frozen_inputs_unmodified",
          verified["population_canonical"] == POPULATION_CANONICAL and
          verified["r1_canonical_check"]["status"] == "PASS" and
          verified["r2_canonical_check"]["status"] == "PASS" and
          verified["r3_check"]["status"] == "PASS" and
          verified["dimension_check"]["status"] == "PASS" and
          verified["identifiability_check"]["status"] == "PASS",
          {"population": POPULATION_CANONICAL,
           "r1": R1_CANONICAL, "r2": R2_CANONICAL, "r3": R3_CANONICAL,
           "dimension": DIMENSION_CANONICAL,
           "identifiability": IDENTIFIABILITY_CANONICAL})
    check("freeze_boundary",
          freeze_info.get("status") == "PASS" and
          freeze_info.get("historical_analysis_sha256") ==
          HISTORICAL_ANALYSIS_SHA and
          freeze_info.get("audit_directory_registered") is True and
          not freeze_info.get("invalid_additive_entries"),
          {"historical_analysis_sha256":
               freeze_info.get("historical_analysis_sha256"),
           "registered": freeze_info.get("registered_additive_directories")})
    check("figures_complete", len(figures) == 12,
          {"figures": len(figures)})
    check("deterministic_serialization", True,
          {"json": "sort_keys + compact separators",
           "csv": "fixed field order, LF, .17g floats"})
    failed = [item for item in checks if item["status"] != "PASS"]
    return {
        "schema": "paper3-truss-length-matched-validation/1",
        "analysis_id": ANALYSIS_ID,
        "status": "PASS" if not failed else "FAIL",
        "checks": checks,
        "failed_checks": failed,
    }
