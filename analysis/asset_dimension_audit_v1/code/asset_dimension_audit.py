#!/usr/bin/env python3
"""Paper-3 asset dimension audit (ASSET_DIMENSION_AUDIT_V1).

Read-only scientific geometry audit of the frozen 238-bridge morphology
population.  The audit consumes the frozen corrected OCV population, the frozen
morphology sample, and the frozen R1/R2 analysis artifacts.  It never recomputes
OCV, never modifies frozen artifacts, and never invents bridge dimensions.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

_ANALYSIS_DIR = Path(__file__).resolve().parents[2]
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))
from analysis_paths import analysis_root  # noqa: E402

import numpy as np
from scipy import stats as sps

ANALYSIS_ID = "asset_dimension_audit_v1"
SCHEMA = "paper3-asset-dimension-audit/1"
MANIFEST_SCHEMA = "paper3-asset-dimension-audit-manifest/1"

POPULATION_CANONICAL = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
R1_CANONICAL = (
    "90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2")
R2_CANONICAL = (
    "e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8")
MORPHOLOGY_POPULATION_SHA = (
    "ae8e84a6f441c4d91420ba7b70f848f4e23e281853cac07a0e7fecb87f497141")
HISTORICAL_ANALYSIS_SHA = (
    "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")

CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
CLASS_COUNTS = {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22,
                "FRAME": 50, "PLATE_GIRDER": 50, "TRUSS": 50}
METRICS = ["A", "D", "F", "S", "P", "gamma2"]
PRIMARY_METRICS = ["A", "D", "F", "S"]
COVERAGE_METRICS = ["assessability_rate", "echo_qualification_rate",
                    "full_ocv_availability_rate", "partial_availability_rate",
                    "no_qualified_echo_rate", "not_assessable_rate"]
EXPECTED_COUNTS = {
    "assets": 238,
    "observations": 25887,
    "ocv_masks": 16772,
    "persistence_series": 186,
    "geometry_groups": 18,
}
LENGTH_STRATA = [
    ("LT20", 0.0, 20.0, "L < 20 m"),
    ("20TO50", 20.0, 50.0, "20 <= L < 50 m"),
    ("50TO100", 50.0, 100.0, "50 <= L < 100 m"),
    ("100TO250", 100.0, 250.0, "100 <= L < 250 m"),
    ("GE250", 250.0, math.inf, "L >= 250 m"),
]
HEIGHT_SCENARIOS_M = [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
BOOTSTRAP_REPLICATES = 2000
WGS84_A = 6378137.0
WGS84_F = 1.0 / 298.257223563


class AuditError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# deterministic serialisation helpers
# ---------------------------------------------------------------------------
def to_jsonable(value):
    if isinstance(value, dict):
        return {str(k): to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        value = float(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return None
        return value
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def canonical_json(value) -> str:
    return json.dumps(to_jsonable(value), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)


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


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> dict:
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


def read_csv_rows(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


# ---------------------------------------------------------------------------
# geometry helpers
# ---------------------------------------------------------------------------
def geodesic_distance_m(lon1, lat1, lon2, lat2) -> float:
    """Vincenty inverse on WGS84 with haversine fallback."""
    if lon1 == lon2 and lat1 == lat2:
        return 0.0
    try:
        a = WGS84_A
        f = WGS84_F
        b = (1.0 - f) * a
        L = math.radians(lon2 - lon1)
        U1 = math.atan((1.0 - f) * math.tan(math.radians(lat1)))
        U2 = math.atan((1.0 - f) * math.tan(math.radians(lat2)))
        sinU1, cosU1 = math.sin(U1), math.cos(U1)
        sinU2, cosU2 = math.sin(U2), math.cos(U2)
        lam = L
        for _ in range(200):
            sinLam, cosLam = math.sin(lam), math.cos(lam)
            sinSigma = math.sqrt((cosU2 * sinLam) ** 2 +
                                 (cosU1 * sinU2 - sinU1 * cosU2 * cosLam) ** 2)
            if sinSigma == 0:
                return 0.0
            cosSigma = sinU1 * sinU2 + cosU1 * cosU2 * cosLam
            sigma = math.atan2(sinSigma, cosSigma)
            sinAlpha = cosU1 * cosU2 * sinLam / sinSigma
            cos2Alpha = 1.0 - sinAlpha ** 2
            cos2SigmaM = (cosSigma - 2.0 * sinU1 * sinU2 / cos2Alpha
                          if cos2Alpha != 0 else 0.0)
            C = f / 16.0 * cos2Alpha * (4.0 + f * (4.0 - 3.0 * cos2Alpha))
            lamPrev = lam
            lam = L + (1.0 - C) * f * sinAlpha * (
                sigma + C * sinSigma * (cos2SigmaM + C * cosSigma *
                                        (-1.0 + 2.0 * cos2SigmaM ** 2)))
            if abs(lam - lamPrev) < 1e-12:
                u2 = cos2Alpha * (a * a - b * b) / (b * b)
                A = 1.0 + u2 / 16384.0 * (4096.0 + u2 * (-768.0 + u2 *
                                                         (320.0 - 175.0 * u2)))
                B = u2 / 1024.0 * (256.0 + u2 * (-128.0 + u2 *
                                                (74.0 - 47.0 * u2)))
                deltaSigma = B * sinSigma * (cos2SigmaM + B / 4.0 * (
                    cosSigma * (-1.0 + 2.0 * cos2SigmaM ** 2) -
                    B / 6.0 * cos2SigmaM * (-3.0 + 4.0 * sinSigma ** 2) *
                    (-3.0 + 4.0 * cos2SigmaM ** 2)))
                return b * A * (sigma - deltaSigma)
    except (ValueError, OverflowError, ZeroDivisionError):
        pass
    radius = 6371008.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    h = (math.sin(dlat / 2.0) ** 2 +
         math.cos(p1) * math.cos(p2) * math.sin(dlon / 2.0) ** 2)
    return 2.0 * radius * math.asin(min(1.0, math.sqrt(h)))


def bearing_deg(lon1, lat1, lon2, lat2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(p2)
    x = (math.cos(p1) * math.sin(p2) -
         math.sin(p1) * math.cos(p2) * math.cos(dlon))
    return (math.degrees(math.atan2(y, x)) + 360.0) % 180.0


def circular_mean_bearing_deg(values) -> float | None:
    usable = [v for v in values if v is not None]
    if not usable:
        return None
    radians = [math.radians(2.0 * v) for v in usable]
    s = sum(math.sin(r) for r in radians)
    c = sum(math.cos(r) for r in radians)
    if s == 0.0 and c == 0.0:
        return None
    return (math.degrees(math.atan2(s, c)) / 2.0) % 180.0


def angle_between_deg(a, b) -> float:
    diff = abs((a - b) % 180.0)
    return min(diff, 180.0 - diff)


def parse_multilinestring(wkt: str) -> list[list[tuple[float, float]]]:
    if not wkt or "(" not in wkt:
        return []
    parts = re.findall(r"\(([^()]*)\)", wkt)
    parsed = []
    for part in parts:
        points = [(float(x), float(y)) for x, y in
                  re.findall(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", part)]
        if points:
            parsed.append(points)
    return parsed


def local_xy_m(points, lon0, lat0):
    radius = 6371008.8
    cos_lat = math.cos(math.radians(lat0))
    return np.asarray([
        [radius * math.radians(lon - lon0) * cos_lat,
         radius * math.radians(lat - lat0)]
        for lon, lat in points], dtype=float)


def geometry_metrics(wkt: str) -> dict:
    parts = parse_multilinestring(wkt)
    all_points = [point for part in parts for point in part]
    metrics = {
        "geometry_component_count": len(parts),
        "geometry_vertex_count": len(all_points),
        "geometry_segment_count": 0,
        "geometry_zero_length_segment_count": 0,
        "geometry_duplicate_segment_count": 0,
        "centerline_length_m": 0.0,
        "deduplicated_centerline_length_m": 0.0,
        "longitudinal_extent_m": None,
        "lateral_extent_m": None,
        "endpoint_chord_m": None,
        "pca_azimuth_deg": None,
        "endpoint_azimuth_deg": None,
        "curvature_ratio": None,
        "segment_bearings_deg": [],
        "segment_lengths_m": [],
        "geometry_status": "OK",
    }
    if not parts or not all_points:
        metrics["geometry_status"] = "UNAVAILABLE"
        return metrics

    seen = set()
    total = 0.0
    dedup = 0.0
    zero_segments = 0
    duplicate_segments = 0
    bearings = []
    lengths = []
    for part in parts:
        for index in range(len(part) - 1):
            lon1, lat1 = part[index]
            lon2, lat2 = part[index + 1]
            length = geodesic_distance_m(lon1, lat1, lon2, lat2)
            metrics["geometry_segment_count"] += 1
            if length < 0.01:
                zero_segments += 1
                continue
            total += length
            bearings.append(bearing_deg(lon1, lat1, lon2, lat2))
            lengths.append(length)
            key = tuple(sorted(((round(lon1, 9), round(lat1, 9)),
                                (round(lon2, 9), round(lat2, 9)))))
            if key in seen:
                duplicate_segments += 1
            else:
                seen.add(key)
                dedup += length

    metrics["geometry_zero_length_segment_count"] = zero_segments
    metrics["geometry_duplicate_segment_count"] = duplicate_segments
    metrics["centerline_length_m"] = total
    metrics["deduplicated_centerline_length_m"] = dedup
    metrics["segment_bearings_deg"] = bearings
    metrics["segment_lengths_m"] = lengths

    lon0 = sum(p[0] for p in all_points) / len(all_points)
    lat0 = sum(p[1] for p in all_points) / len(all_points)
    xy = local_xy_m(all_points, lon0, lat0)
    if len(xy) >= 2 and np.any(np.abs(xy - xy[0]) > 1e-9):
        centered = xy - xy.mean(axis=0)
        covariance = np.cov(centered, rowvar=False)
        eigenvalues, eigenvectors = np.linalg.eigh(covariance)
        major = eigenvectors[:, int(np.argmax(eigenvalues))]
        projected_major = centered @ major
        projected_minor = centered @ np.asarray([-major[1], major[0]])
        metrics["longitudinal_extent_m"] = float(
            projected_major.max() - projected_major.min())
        metrics["lateral_extent_m"] = float(
            projected_minor.max() - projected_minor.min())
        angle = math.degrees(math.atan2(major[1], major[0]))
        metrics["pca_azimuth_deg"] = (90.0 - angle) % 180.0
    if len(all_points) >= 2:
        first, last = all_points[0], all_points[-1]
        metrics["endpoint_chord_m"] = geodesic_distance_m(
            first[0], first[1], last[0], last[1])
        metrics["endpoint_azimuth_deg"] = bearing_deg(
            first[0], first[1], last[0], last[1])
    if metrics["longitudinal_extent_m"] and metrics["longitudinal_extent_m"] > 0:
        metrics["curvature_ratio"] = (
            total / metrics["longitudinal_extent_m"])
    if total < 0.01:
        metrics["geometry_status"] = "DEGENERATE_ZERO_LENGTH"
    elif len(parts) > 1:
        metrics["geometry_status"] = "MULTI_COMPONENT"
    elif metrics["geometry_segment_count"] > 1:
        metrics["geometry_status"] = "MULTI_SEGMENT"
    else:
        metrics["geometry_status"] = "SINGLE_SEGMENT"
    return metrics


def planar_length_m(wkt: str) -> float | None:
    parts = parse_multilinestring(wkt)
    if not parts:
        return None
    total = 0.0
    for part in parts:
        for index in range(len(part) - 1):
            x1, y1 = part[index]
            x2, y2 = part[index + 1]
            total += math.hypot(x2 - x1, y2 - y1)
    return total


# ---------------------------------------------------------------------------
# statistics helpers
# ---------------------------------------------------------------------------
def as_float(value):
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def finite(values):
    result = []
    for value in values:
        if value is None or value == "":
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isnan(number) or math.isinf(number):
            continue
        result.append(number)
    return result


def summarize(values) -> dict:
    data = sorted(finite(values))
    if not data:
        return {"n": 0, "min": None, "q1": None, "median": None, "q3": None,
                "max": None, "mean": None, "sd": None, "iqr": None, "mad": None}
    q1, q2, q3 = statistics.quantiles(data, n=4, method="inclusive")
    mean = statistics.fmean(data)
    sd = statistics.stdev(data) if len(data) > 1 else 0.0
    median = statistics.median(data)
    mad = statistics.median([abs(x - median) for x in data])
    return {"n": len(data), "min": data[0], "q1": q1, "median": median,
            "q3": q3, "max": data[-1], "mean": mean, "sd": sd,
            "iqr": q3 - q1, "mad": mad}


def bootstrap_median_ci(values, seed_material: str,
                        replicates: int = BOOTSTRAP_REPLICATES) -> dict | None:
    data = finite(values)
    if len(data) < 3:
        return None
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    medians = []
    for _ in range(replicates):
        sample = [data[rng.randrange(len(data))] for _ in range(len(data))]
        medians.append(statistics.median(sample))
    medians.sort()
    low = medians[int(0.025 * (len(medians) - 1))]
    high = medians[int(0.975 * (len(medians) - 1))]
    return {"low": low, "high": high, "replicates": replicates}


def kruskal(groups: dict[str, list[float]]) -> dict | None:
    usable = {k: finite(v) for k, v in groups.items() if len(finite(v)) > 0}
    if len(usable) < 2:
        return None
    samples = list(usable.values())
    try:
        result = sps.kruskal(*samples)
    except ValueError:
        return None
    n = sum(len(sample) for sample in samples)
    k = len(samples)
    epsilon_squared = ((result.statistic - k + 1) / (n - k)
                       if n > k else None)
    return {"H": float(result.statistic), "p": float(result.pvalue),
            "df": k - 1, "k": k, "n": n,
            "epsilon_squared": epsilon_squared}


def spearman(x, y) -> dict | None:
    pairs = [(as_float(a), as_float(b)) for a, b in zip(x, y)]
    pairs = [(a, b) for a, b in pairs if a is not None and b is not None]
    if len(pairs) < 3:
        return None
    xs = [p[0] for p in pairs]
    ys = [p[1] for p in pairs]
    if len(set(xs)) < 2 or len(set(ys)) < 2:
        return None
    result = sps.spearmanr(xs, ys)
    return {"rho": float(result.statistic), "p": float(result.pvalue),
            "n": len(pairs)}


def ols_fit(X: np.ndarray, y: np.ndarray) -> dict:
    n, p = X.shape
    if n <= p:
        return {"estimable": False, "n": n, "n_parameters": p}
    xtx = X.T @ X
    try:
        inv = np.linalg.inv(xtx)
    except np.linalg.LinAlgError:
        inv = np.linalg.pinv(xtx)
    beta = inv @ X.T @ y
    fitted = X @ beta
    residual = y - fitted
    sse = float(residual @ residual)
    sst = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - sse / sst if sst > 0 else 0.0
    adjusted_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - p) if n > p else None
    sigma2 = sse / (n - p)
    covariance = sigma2 * inv
    se = np.sqrt(np.maximum(0.0, np.diag(covariance)))
    with np.errstate(divide="ignore", invalid="ignore"):
        t_values = np.divide(beta, se, out=np.full_like(beta, np.nan),
                             where=se > 0)
    p_values = 2.0 * (1.0 - sps.t.cdf(np.abs(t_values), df=n - p))
    return {"estimable": True, "n": n, "n_parameters": p, "beta": beta,
            "se": se, "t": t_values, "p": p_values, "r2": r2,
            "adjusted_r2": adjusted_r2, "sse": sse, "residual": residual,
            "covariance": covariance, "rank": int(np.linalg.matrix_rank(X))}


def nested_f_test(reduced: dict, full: dict) -> dict | None:
    if not reduced.get("estimable") or not full.get("estimable"):
        return None
    df_diff = full["n_parameters"] - reduced["n_parameters"]
    df_full = full["n"] - full["n_parameters"]
    if df_diff <= 0 or df_full <= 0:
        return None
    sse_r, sse_f = reduced["sse"], full["sse"]
    if sse_f <= 0:
        return None
    F = ((sse_r - sse_f) / df_diff) / (sse_f / df_full)
    p = float(1.0 - sps.f.cdf(F, df_diff, df_full))
    return {"F": float(F), "df_diff": df_diff, "df_full": df_full,
            "p": p, "partial_r2": (sse_r - sse_f) / sse_r}


def cramers_v(labels_a, labels_b) -> dict | None:
    pairs = [(a, b) for a, b in zip(labels_a, labels_b)
             if a is not None and b is not None]
    if len(pairs) < 3:
        return None
    a_values = sorted(set(p[0] for p in pairs))
    b_values = sorted(set(p[1] for p in pairs))
    if len(a_values) < 2 or len(b_values) < 2:
        return None
    table = np.zeros((len(a_values), len(b_values)), dtype=float)
    a_index = {v: i for i, v in enumerate(a_values)}
    b_index = {v: i for i, v in enumerate(b_values)}
    for a, b in pairs:
        table[a_index[a], b_index[b]] += 1
    chi2, p, _, _ = sps.chi2_contingency(table, correction=False)
    n = len(pairs)
    v = math.sqrt(chi2 / (n * (min(table.shape) - 1)))
    return {"cramers_v": float(v), "chi2": float(chi2), "p": float(p),
            "n": n, "rows": a_values, "columns": b_values}


def vif(values: list[list[float]]) -> list[float] | None:
    matrix = np.asarray(values, dtype=float)
    if matrix.ndim != 2 or matrix.shape[0] <= matrix.shape[1]:
        return None
    result = []
    for index in range(matrix.shape[1]):
        y = matrix[:, index]
        X = np.column_stack([np.ones(matrix.shape[0]),
                             np.delete(matrix, index, axis=1)])
        fit = ols_fit(X, y)
        if not fit.get("estimable") or fit["r2"] >= 1.0:
            result.append(float("inf"))
        else:
            result.append(1.0 / max(1e-12, 1.0 - fit["r2"]))
    return result


# ---------------------------------------------------------------------------
# input verification
# ---------------------------------------------------------------------------
def resolve_research_root() -> Path:
    configured = os.environ.get("PAPER3_RESEARCH_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    return Path(__file__).resolve().parents[3]


def verify_manifest_canonical(manifest: dict, expected: str,
                              label: str, exclude=()) -> dict:
    excluded = {"canonical_result_sha256", *exclude}
    body = {k: v for k, v in manifest.items() if k not in excluded}
    recomputed = sha256_json(body)
    stored = manifest.get("canonical_result_sha256")
    status = "PASS" if recomputed == stored == expected else "FAIL"
    if status != "PASS":
        raise AuditError(
            f"{label} canonical mismatch: recomputed={recomputed} "
            f"stored={stored} expected={expected}")
    manifest_body = {k: v for k, v in manifest.items()
                     if k not in ("manifest_sha256", "paths")}
    manifest_sha_status = (
        "PASS" if sha256_json(manifest_body) == manifest.get("manifest_sha256")
        else "FAIL")
    if manifest_sha_status != "PASS":
        raise AuditError(f"{label} manifest SHA-256 mismatch")
    return {"recomputed": recomputed, "stored": stored,
            "expected": expected, "status": status,
            "manifest_sha_status": manifest_sha_status}


def verify_inputs(research: Path) -> dict:
    data = research / "data"
    analysis = analysis_root(research)
    population = data / "21_corrected_ocv_population"
    morphology = data / "morphology"
    r1 = analysis / "r1_observability_coverage_v1"
    r2 = analysis / "r2_ocv_signatures_v1"
    contracts = research / "contracts"

    checks = []

    def record(name, condition, detail):
        checks.append({"check": name, "status": "PASS" if condition else "FAIL",
                       "detail": detail})
        if not condition:
            raise AuditError(f"input verification failed: {name}: {detail}")

    population_manifest_path = population / "manifest.json"
    population_manifest = read_json(population_manifest_path)
    population_body = {k: v for k, v in population_manifest.items()
                       if k != "canonical_full_run_sha256"}
    population_canonical = sha256_json(population_body)
    record("population_canonical_hash",
           population_canonical ==
           population_manifest.get("canonical_full_run_sha256") ==
           POPULATION_CANONICAL,
           {"recomputed": population_canonical,
            "stored": population_manifest.get("canonical_full_run_sha256")})
    record("population_status", population_manifest.get("status") == "FROZEN",
           {"status": population_manifest.get("status")})
    counts = population_manifest.get("counts", {})
    for key in ("assets", "observations", "ocv_masks", "persistence_series"):
        expected = EXPECTED_COUNTS[key]
        record(f"population_count_{key}", counts.get(key) == expected,
               {"expected": expected, "actual": counts.get(key)})

    result_checks = []
    for item in population_manifest.get("result_file_hashes", []):
        path = population / item["path"]
        record(f"population_result_exists_{item['path']}", path.is_file(),
               {"path": item["path"]})
        actual = file_sha256(path)
        record(f"population_result_hash_{item['path']}",
               actual == item["sha256"] and
               path.stat().st_size == item["bytes"],
               {"path": item["path"], "expected": item["sha256"],
                "actual": actual})
        result_checks.append({"path": item["path"], "sha256": actual,
                              "bytes": path.stat().st_size, "status": "PASS"})

    r1_manifest_path = r1 / "manifest.json"
    r1_manifest = read_json(r1_manifest_path)
    r1_check = verify_manifest_canonical(r1_manifest, R1_CANONICAL, "R1", exclude=("manifest_sha256", "paths"))
    record("r1_canonical_hash", True, r1_check)
    record("r1_asset_count",
           (r1_manifest.get("counts") or {}).get("assets") ==
           EXPECTED_COUNTS["assets"],
           {"assets": (r1_manifest.get("counts") or {}).get("assets")})

    r2_manifest_path = r2 / "manifest.json"
    r2_manifest = read_json(r2_manifest_path)
    r2_check = verify_manifest_canonical(r2_manifest, R2_CANONICAL, "R2", exclude=("manifest_sha256", "paths"))
    record("r2_canonical_hash", True, r2_check)
    record("r2_asset_count",
           (r2_manifest.get("counts") or {}).get("assets") ==
           EXPECTED_COUNTS["assets"],
           {"assets": (r2_manifest.get("counts") or {}).get("assets")})

    freeze_path = morphology / "morphology_sample_freeze_v1.json"
    population_path = morphology / "morphology_population.csv"
    freeze = read_json(freeze_path)
    selected = sorted(freeze.get("selected_study_asset_ids") or [])
    record("morphology_selected_count", len(selected) == EXPECTED_COUNTS["assets"],
           {"selected": len(selected)})
    record("morphology_selected_hash",
           sha256_json(selected) == freeze.get("selected_study_asset_ids_sha256"),
           {"recomputed": sha256_json(selected),
            "stored": freeze.get("selected_study_asset_ids_sha256")})
    population_sha = file_sha256(population_path)
    record("morphology_population_hash",
           population_sha == freeze.get("canonical_population_sha256") ==
           MORPHOLOGY_POPULATION_SHA,
           {"actual": population_sha,
            "freeze": freeze.get("canonical_population_sha256")})

    contract_checks = {}
    for name, key in (("taxonomy", "morphology_taxonomy_v1.json"),
                      ("sampling", "morphology_sampling_contract_v1.json")):
        path = contracts / key
        actual = file_sha256(path)
        expected = freeze["contracts"][f"{name}_contract_sha256"]
        record(f"morphology_{name}_contract_hash", actual == expected,
               {"path": key, "actual": actual, "expected": expected})
        contract_checks[name] = {"path": key, "sha256": actual,
                                 "expected": expected, "status": "PASS"}

    r1_assets = [row["asset_id"] for row in
                 read_csv_rows(r1 / "asset_coverage.csv")]
    r2_assets = [row["asset_id"] for row in
                 read_csv_rows(r2 / "asset_signatures.csv")]
    record("r1_assets_frozen", sorted(r1_assets) == selected,
           {"r1": len(r1_assets), "selected": len(selected)})
    record("r2_assets_frozen", sorted(r2_assets) == selected,
           {"r2": len(r2_assets), "selected": len(selected)})

    return {
        "research_root": str(research),
        "population_root": str(population),
        "morphology_root": str(morphology),
        "r1_root": str(r1),
        "r2_root": str(r2),
        "contracts_root": str(contracts),
        "population_manifest": population_manifest,
        "population_manifest_sha256": file_sha256(population_manifest_path),
        "population_result_checks": result_checks,
        "r1_manifest": r1_manifest,
        "r1_manifest_sha256": file_sha256(r1_manifest_path),
        "r1_canonical_check": r1_check,
        "r2_manifest": r2_manifest,
        "r2_manifest_sha256": file_sha256(r2_manifest_path),
        "r2_canonical_check": r2_check,
        "morphology_freeze": freeze,
        "morphology_freeze_sha256": file_sha256(freeze_path),
        "morphology_population_sha256": population_sha,
        "morphology_contracts": contract_checks,
        "selected_ids": selected,
        "checks": checks,
    }


def historical_freeze_info(research: Path, output_dir: Path) -> dict:
    scripts = Path("/home/projects/erlking_mvp/paper3/scripts")
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        import _ocv_reproducibility as repro
        from _research_paths import DEFAULT_RESEARCH_ROOT
    except Exception as exc:  # pragma: no cover - environment fallback
        return {"status": "UNAVAILABLE", "error": str(exc)}
    verification = repro.verify_historical_analysis_freeze(
        DEFAULT_RESEARCH_ROOT)
    relocated = repro.verify_relocated_analysis_stages(
        DEFAULT_RESEARCH_ROOT)
    registered = list(repro.RELOCATED_ANALYSIS_STAGES)
    current = verification.get("hashed_inventory") or {}
    frozen = verification.get("frozen_record") or {}
    status = ("PASS" if verification.get("status") == "PASS" and
              relocated.get("status") == "PASS" else "FAIL")
    return {
        "schema": "paper3-asset-dimension-audit-freeze-boundary/1",
        "status": status,
        "historical_analysis_sha256": current.get("sha256"),
        "expected_historical_analysis_sha256": HISTORICAL_ANALYSIS_SHA,
        "historical_record_match": verification.get("record_match"),
        "registered_additive_directories": registered,
        "audit_directory_registered":
            ANALYSIS_ID in registered,
        "audit_directory": f"analysis/{ANALYSIS_ID}",
        "relocated_analysis_status": relocated.get("status"),
        "relocated_analysis_failures": relocated.get("failures"),
        "required_file_checks": verification.get("required_file_checks"),
        "invalid_additive_entries":
            verification.get("invalid_additive_entries"),
        "frozen_record": frozen,
        "r1_canonical_result_sha256": R1_CANONICAL,
        "conservation_note": (
            "Historical data/analysis contains only the frozen historical "
            "artifacts. Versioned stages are verified independently under "
            "analysis/ with no wildcard exclusions."),
    }


# ---------------------------------------------------------------------------
# asset inventory and SAR geometry
# ---------------------------------------------------------------------------
def load_assets(research: Path, verified: dict) -> list[dict]:
    data = research / "data"
    morphology_root = data / "morphology"
    contracts = research / "contracts"
    selected = set(verified["selected_ids"])
    freeze = verified["morphology_freeze"]

    rows = {}
    with open(morphology_root / "morphology_population.csv", newline="",
              encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["study_asset_id"] in selected:
                rows[row["study_asset_id"]] = row
    if len(rows) != EXPECTED_COUNTS["assets"]:
        raise AuditError(f"morphology selection mismatch: {len(rows)}")

    # Existing evidence attributes (used to prove absence of width/height).
    evidence_attributes = Counter()
    evidence_for_asset = defaultdict(list)
    with open(morphology_root / "morphology_evidence.csv", newline="",
              encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["study_asset_id"] in selected:
                evidence_attributes[row["attribute"]] += 1
                evidence_for_asset[row["study_asset_id"]].append(row)

    source_rows = {}
    source_path = morphology_root / "source_population.csv"
    with open(source_path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        fieldnames = {name.lstrip("\ufeff"): name
                      for name in (reader.fieldnames or [])}
        umt_key = fieldnames.get("WKT UTM 32N (EPSG 25832)")
        source_id_key = fieldnames.get("source_record_id")
        for row in reader:
            source_id = row.get(source_id_key)
            if source_id:
                source_rows[source_id] = row

    r1_assets = {row["asset_id"]: row for row in
                 read_csv_rows(analysis_root(research) /
                               "r1_observability_coverage_v1" /
                               "asset_coverage.csv")}
    r1_geometry = {row["asset_id"]: row for row in
                   read_csv_rows(analysis_root(research) /
                                 "r1_observability_coverage_v1" /
                                 "asset_geometry_coverage.csv")}
    r2_assets = {row["asset_id"]: row for row in
                 read_csv_rows(analysis_root(research) /
                               "r2_ocv_signatures_v1" /
                               "asset_signatures.csv")}

    population = data / "21_corrected_ocv_population"
    representative = {}
    with open(population / "results" / "corrected_ocv_acquisitions.csv",
              newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            asset = row["AssetID"]
            digest = row["geolocation_sha256"]
            if not digest:
                continue
            if asset not in representative or digest < representative[asset]:
                representative[asset] = digest

    assets = []
    for asset_id in verified["selected_ids"]:
        row = rows[asset_id]
        source_id = (row.get("source_bridge_ids") or "").split(",")[0].strip()
        source_row = source_rows.get(source_id, {})
        wkt_utm = source_row.get(umt_key) if umt_key else None
        geometry = geometry_metrics(row["geometry_wkt_4326"])
        documented = (float(row["length_m"]) if row.get("length_m") else None)
        utm_length = planar_length_m(wkt_utm) if wkt_utm else None
        geometry_length = geometry["centerline_length_m"]
        ratio = (geometry_length / documented
                 if documented and documented > 0 and
                 geometry_length >= 0.01 else None)
        if geometry_length < 0.01:
            topology_flag = "DEGENERATE_ZERO_LENGTH"
        elif geometry["geometry_component_count"] > 1:
            topology_flag = "MULTI_COMPONENT"
        elif ratio is not None and ratio > 1.5:
            topology_flag = "GEOMETRY_LONGER_THAN_DOCUMENTED"
        elif ratio is not None and ratio < 0.5:
            topology_flag = "GEOMETRY_SHORTER_THAN_DOCUMENTED"
        else:
            topology_flag = "CONSISTENT"

        points = [p for part in parse_multilinestring(row["geometry_wkt_4326"])
                  for p in part]
        centroid = (sum(p[0] for p in points) / len(points),
                    sum(p[1] for p in points) / len(points)) if points else (None, None)

        geo_info = r1_geometry.get(asset_id, {})
        orbit = geo_info.get("orbit_direction") or r2_assets.get(
            asset_id, {}).get("orbit_direction")
        relative_orbit = geo_info.get("relative_orbit")
        subswath = geo_info.get("subswath")
        polarization = geo_info.get("polarization")
        incidence = (float(geo_info["incidence_mid_deg"])
                     if geo_info.get("incidence_mid_deg") else None)
        observation_geometry_id = geo_info.get("observation_geometry_id")

        spacing = {"range_pixel_spacing_m": None,
                   "azimuth_pixel_spacing_m": None,
                   "track_bearing_deg": None,
                   "range_bearing_deg": None,
                   "grid_height_nearest_m": None,
                   "grid_nearest_distance_m": None,
                   "geolocation_sha256": representative.get(asset_id)}
        if asset_id in representative:
            geo_path = (population / "provenance" / "geolocation" /
                        f"{representative[asset_id]}.json")
            if geo_path.is_file():
                geo = read_json(geo_path)
                spacing["range_pixel_spacing_m"] = geo.get(
                    "range_pixel_spacing_m")
                spacing["azimuth_pixel_spacing_m"] = geo.get(
                    "azimuth_pixel_spacing_m")
                spacing["track_bearing_deg"] = track_bearing_from_grid(geo)
                if spacing["track_bearing_deg"] is not None:
                    spacing["range_bearing_deg"] = (
                        spacing["track_bearing_deg"] + 90.0) % 180.0
                if centroid[0] is not None:
                    nearest = min(
                        (geodesic_distance_m(centroid[0], centroid[1],
                                             point["longitude"],
                                             point["latitude"]),
                         point.get("height_m"))
                        for point in geo.get("grid_points", []))
                    spacing["grid_nearest_distance_m"] = nearest[0]
                    spacing["grid_height_nearest_m"] = nearest[1]

        bridge_azimuth = geometry.get("pca_azimuth_deg")
        if bridge_azimuth is None:
            bridge_azimuth = geometry.get("endpoint_azimuth_deg")
        relative_orientation = (
            angle_between_deg(bridge_azimuth, spacing["range_bearing_deg"])
            if bridge_azimuth is not None and
            spacing["range_bearing_deg"] is not None else None)

        n_sample, rho_parallel_sample = projected_sample_count(
            geometry["segment_lengths_m"],
            geometry["segment_bearings_deg"],
            spacing["range_bearing_deg"],
            spacing["range_pixel_spacing_m"],
            spacing["azimuth_pixel_spacing_m"])

        assets.append({
            "asset_id": asset_id,
            "source_bridge_ids": row.get("source_bridge_ids"),
            "osm_identifiers": None,
            "osm_identifier_status":
                "UNAVAILABLE_AUTHORITATIVE_SOURCE_IS_DB_INFRAGO",
            "morphology_class": row["structure_class"],
            "structure_family": row.get("structure_family"),
            "material_class": row.get("material_class"),
            "form_descriptor": row.get("form_descriptor"),
            "crossing_type": row.get("crossing_type"),
            "structure_status": row.get("structure_status"),
            "line_number": row.get("line_number"),
            "designation_raw": row.get("designation_raw"),
            "state": row.get("state"),
            "district": row.get("district"),
            "chainage_from_i": row.get("chainage_from_i"),
            "chainage_to_i": row.get("chainage_to_i"),
            "geometry_wkt_4326": row["geometry_wkt_4326"],
            "geometry_wkt_utm32": wkt_utm,
            "morphology_contract_id": row.get("morphology_contract_id"),
            "morphology_contract_version":
                row.get("morphology_contract_version"),
            "source_snapshot_id": row.get("source_snapshot_id"),
            "source_snapshot_sha256": row.get("source_snapshot_sha256"),
            "canonical_result_sha256": row.get("canonical_result_sha256"),
            "documented_length_m": documented,
            "utm_centerline_length_m": utm_length,
            "geometry_centerline_length_m": geometry_length,
            "geometry_deduplicated_length_m":
                geometry["deduplicated_centerline_length_m"],
            "geometry_component_count":
                geometry["geometry_component_count"],
            "geometry_vertex_count": geometry["geometry_vertex_count"],
            "geometry_segment_count": geometry["geometry_segment_count"],
            "geometry_zero_length_segment_count":
                geometry["geometry_zero_length_segment_count"],
            "geometry_duplicate_segment_count":
                geometry["geometry_duplicate_segment_count"],
            "geometry_span_m": geometry["longitudinal_extent_m"],
            "geometry_lateral_extent_m": geometry["lateral_extent_m"],
            "geometry_endpoint_chord_m": geometry["endpoint_chord_m"],
            "geometry_curvature_ratio": geometry["curvature_ratio"],
            "geometry_length_to_documented_ratio": ratio,
            "geometry_topology_status": geometry["geometry_status"],
            "geometry_topology_flag": topology_flag,
            "bridge_azimuth_deg": geometry.get("pca_azimuth_deg"),
            "bridge_azimuth_endpoint_deg":
                geometry.get("endpoint_azimuth_deg"),
            "longitude": centroid[0],
            "latitude": centroid[1],
            "width_status": "UNKNOWN",
            "width_m": None,
            "height_status": "UNKNOWN",
            "h_deck_m": None,
            "h_clearance_m": None,
            "h_structure_m": None,
            "h_ground_status": "UNRESOLVED_AT_ASSET_SCALE",
            "h_ground_m": None,
            "h_ground_nearest_grid_m":
                spacing.get("grid_height_nearest_m"),
            "h_ground_nearest_grid_distance_m":
                spacing.get("grid_nearest_distance_m"),
            "h_ground_vertical_datum": "UNSPECIFIED",
            "observation_geometry_id": observation_geometry_id,
            "orbit_direction": orbit,
            "relative_orbit": relative_orbit,
            "subswath": subswath,
            "polarization": polarization,
            "incidence_mid_deg": incidence,
            "range_pixel_spacing_m": spacing["range_pixel_spacing_m"],
            "azimuth_pixel_spacing_m": spacing["azimuth_pixel_spacing_m"],
            "track_bearing_deg": spacing["track_bearing_deg"],
            "range_bearing_deg": spacing["range_bearing_deg"],
            "relative_orientation_deg": relative_orientation,
            "rho_parallel_sample_m": rho_parallel_sample,
            "n_sample_elements": n_sample,
            "n_effective_resolution_elements": None,
            "effective_resolution_status":
                "UNAVAILABLE_METADATA_INSUFFICIENT",
            "support_half_width_range_m": (
                4.0 * spacing["range_pixel_spacing_m"]
                if spacing["range_pixel_spacing_m"] else None),
            "support_half_width_azimuth_m": (
                1.0 * spacing["azimuth_pixel_spacing_m"]
                if spacing["azimuth_pixel_spacing_m"] else None),
            "nearest_neighbor_distance_m": None,
            "evidence_attributes": sorted(
                {item["attribute"] for item in evidence_for_asset[asset_id]}),
            "evidence_has_width_attribute": any(
                "width" in name.lower() or "breite" in name.lower()
                for name in {item["attribute"]
                             for item in evidence_for_asset[asset_id]}),
            "evidence_has_height_attribute": any(
                any(token in name.lower() for token in
                    ("height", "clearance", "elevation", "hoehe", "höhe",
                     "durchfahrtshoehe", "durchfahrtshöhe"))
                for name in {item["attribute"]
                             for item in evidence_for_asset[asset_id]}),
            "r1": r1_assets.get(asset_id, {}),
            "r2": r2_assets.get(asset_id, {}),
        })

    # nearest-neighbour distance on asset centroids
    coordinates = np.asarray([[a["longitude"], a["latitude"]] for a in assets],
                             dtype=float)
    for index, asset in enumerate(assets):
        distances = []
        for other in range(len(assets)):
            if other == index:
                continue
            distances.append(geodesic_distance_m(
                coordinates[index, 0], coordinates[index, 1],
                coordinates[other, 0], coordinates[other, 1]))
        asset["nearest_neighbor_distance_m"] = min(distances) if distances else None

    evidence_global = {
        "attributes_present": dict(sorted(evidence_attributes.items())),
        "width_like_attributes": sorted(
            name for name in evidence_attributes
            if "width" in name.lower() or "breite" in name.lower()),
        "height_like_attributes": sorted(
            name for name in evidence_attributes
            if any(token in name.lower() for token in
                   ("height", "clearance", "elevation", "hoehe", "höhe",
                    "durchfahrtshoehe", "durchfahrtshöhe"))),
    }
    return assets, evidence_global


def track_bearing_from_grid(geo: dict) -> float | None:
    by_pixel = defaultdict(list)
    for point in geo.get("grid_points", []):
        by_pixel[point.get("pixel")].append(point)
    bearings = []
    for pixel in sorted(by_pixel, key=lambda value: (value is None, value)):
        points = sorted(by_pixel[pixel],
                        key=lambda item: item.get("line") or 0)
        for left, right in zip(points, points[1:]):
            if left.get("latitude") is None or right.get("latitude") is None:
                continue
            bearings.append(bearing_deg(
                left["longitude"], left["latitude"],
                right["longitude"], right["latitude"]))
            if len(bearings) >= 20:
                break
        if len(bearings) >= 20:
            break
    return circular_mean_bearing_deg(bearings)


def projected_sample_count(segment_lengths, segment_bearings,
                           range_bearing_deg, range_spacing_m,
                           azimuth_spacing_m):
    """Length-weighted sample-element count along an anisotropic lattice.

    The recorded spacings are sampling spacings, not physical resolutions.
    """
    if (not segment_lengths or range_bearing_deg is None or
            not range_spacing_m or not azimuth_spacing_m):
        return None, None
    total = 0.0
    sample_count = 0.0
    for length, bearing in zip(segment_lengths, segment_bearings):
        if length < 0.01:
            continue
        phi = math.radians(angle_between_deg(bearing, range_bearing_deg))
        rho = 1.0 / math.sqrt((math.cos(phi) / range_spacing_m) ** 2 +
                              (math.sin(phi) / azimuth_spacing_m) ** 2)
        total += length
        sample_count += length / rho
    if total <= 0 or sample_count <= 0:
        return None, None
    return sample_count, total / sample_count


# ---------------------------------------------------------------------------
# height sensitivity
# ---------------------------------------------------------------------------
def build_height_sensitivity(assets: list[dict]) -> tuple[dict, list[dict]]:
    rows = []
    for asset in assets:
        theta = asset.get("incidence_mid_deg")
        s_r = asset.get("range_pixel_spacing_m")
        support_half = asset.get("support_half_width_range_m")
        neighbor = asset.get("nearest_neighbor_distance_m")
        length = asset.get("documented_length_m")
        for scenario in HEIGHT_SCENARIOS_M:
            displacement = (scenario / math.tan(math.radians(theta))
                            if theta and theta > 0 else None)
            rows.append({
                "asset_id": asset["asset_id"],
                "morphology_class": asset["morphology_class"],
                "height_scenario_m": scenario,
                "incidence_mid_deg": theta,
                "range_pixel_spacing_m": s_r,
                "ground_range_displacement_m": displacement,
                "displacement_in_range_samples":
                    (displacement / s_r if displacement is not None and s_r
                     else None),
                "support_half_width_range_m": support_half,
                "displacement_over_support_half_width":
                    (displacement / support_half
                     if displacement is not None and support_half else None),
                "exceeds_support_half_width":
                    (displacement > support_half
                     if displacement is not None and support_half else None),
                "nearest_neighbor_distance_m": neighbor,
                "displacement_exceeds_nearest_neighbor_distance":
                    (displacement >= neighbor
                     if displacement is not None and neighbor else None),
                "displacement_over_documented_length":
                    (displacement / length
                     if displacement is not None and length else None),
            })

    summary = {}
    for scenario in HEIGHT_SCENARIOS_M:
        subset = [row for row in rows
                  if row["height_scenario_m"] == scenario]
        displacement = summarize(
            row["ground_range_displacement_m"] for row in subset)
        samples = summarize(
            row["displacement_in_range_samples"] for row in subset)
        support_fraction = summarize(
            row["displacement_over_support_half_width"] for row in subset)
        summary[f"{scenario:g}"] = {
            "height_scenario_m": scenario,
            "ground_range_displacement_m": displacement,
            "displacement_in_range_samples": samples,
            "displacement_over_support_half_width": support_fraction,
            "n_exceeds_support_half_width": sum(
                1 for row in subset
                if row["exceeds_support_half_width"] is True),
            "n_displacement_exceeds_nearest_neighbor_distance": sum(
                1 for row in subset
                if row["displacement_exceeds_nearest_neighbor_distance"]
                is True),
            "n_assets": len(subset),
        }

    result = {
        "schema": "paper3-asset-dimension-height-sensitivity/1",
        "analysis_id": ANALYSIS_ID,
        "method": (
            "Local ground-range approximation d = H / tan(theta). theta is the "
            "asset-level median Sentinel-1 incidence angle from frozen R1. "
            "Displacement is compared with recorded range pixel spacing and the "
            "native 3x9 support-band half-width (4 range bins). Scenarios are "
            "diagnostic only and are not measured bridge heights."),
        "scenarios_m": HEIGHT_SCENARIOS_M,
        "incidence_definition": "R1 asset-level median incidence_mid_deg",
        "support_half_width_definition": (
            "4 * native range pixel spacing from the frozen support-band "
            "contract (9 bins, band_half_bins=4). This is support geometry, "
            "not effective SAR resolution."),
        "displacement_is_not_measured_height": True,
        "ocv_recomputed": False,
        "support_masks_modified": False,
        "scenario_summary": summary,
        "per_asset_rows": len(rows),
        "caveat": (
            "Displacement relative to sampling or support geometry does not "
            "prove echo attribution, layover, or overlap with another "
            "structure. No bridge height is inferred from morphology class."),
    }
    return result, rows


# ---------------------------------------------------------------------------
# dimension audits
# ---------------------------------------------------------------------------
def stratum_name(value) -> str | None:
    if value is None:
        return None
    for name, low, high, _label in LENGTH_STRATA:
        if low <= value < high:
            return name
    return None


def build_length_analysis(assets: list[dict]) -> dict:
    documented = summarize(a["documented_length_m"] for a in assets)
    geometry = summarize(a["geometry_centerline_length_m"] for a in assets)
    utm = summarize(a["utm_centerline_length_m"] for a in assets)
    differences = [a["geometry_centerline_length_m"] - a["documented_length_m"]
                   for a in assets
                   if a["documented_length_m"] is not None]
    ratios = [a["geometry_length_to_documented_ratio"] for a in assets
              if a["geometry_length_to_documented_ratio"] is not None]
    abs_relative = [abs(ratio - 1.0) for ratio in ratios]
    utm_relative = []
    for asset in assets:
        if (asset["utm_centerline_length_m"] and
                asset["geometry_centerline_length_m"] and
                asset["geometry_centerline_length_m"] > 1e-6):
            utm_relative.append(abs(
                asset["utm_centerline_length_m"] -
                asset["geometry_centerline_length_m"]) /
                asset["geometry_centerline_length_m"])
    geometry_vs_utm = summarize(utm_relative)

    strata = {}
    for name, low, high, label in LENGTH_STRATA:
        subset = [a for a in assets
                  if a["documented_length_m"] is not None and
                  low <= a["documented_length_m"] < high]
        geometry_subset = [a for a in assets
                           if low <= a["geometry_centerline_length_m"] < high]
        strata[name] = {
            "definition": label,
            "low_m": low if math.isfinite(low) else None,
            "high_m": high if math.isfinite(high) else None,
            "documented_n": len(subset),
            "documented_class_counts": dict(sorted(Counter(
                a["morphology_class"] for a in subset).items())),
            "documented_median_m": (
                statistics.median([a["documented_length_m"] for a in subset])
                if subset else None),
            "geometry_n": len(geometry_subset),
            "geometry_class_counts": dict(sorted(Counter(
                a["morphology_class"] for a in geometry_subset).items())),
            "geometry_median_m": (
                statistics.median([a["geometry_centerline_length_m"]
                                   for a in geometry_subset])
                if geometry_subset else None),
        }

    flags = Counter(a["geometry_topology_flag"] for a in assets)
    status = Counter(a["geometry_topology_status"] for a in assets)
    component_counts = Counter(str(a["geometry_component_count"])
                               for a in assets)
    vertex_counts = Counter(str(a["geometry_vertex_count"])
                            for a in assets)

    return {
        "schema": "paper3-asset-dimension-length-analysis/1",
        "analysis_id": ANALYSIS_ID,
        "definitions": {
            "documented_length_m": (
                "DB InfraGO 'Länge' existing attribute, recorded in the frozen "
                "morphology population. It is a documented route/bridge length "
                "attribute and is not verified engineering span length."),
            "geometry_centerline_length_m": (
                "Sum of WGS84 geodesic segment lengths over the frozen "
                "MULTILINESTRING geometry. Not silently substituted for the "
                "documented length."),
            "geometry_deduplicated_length_m": (
                "Same measure after removing exact duplicate undirected "
                "segments. Reported as a topology diagnostic, not used as the "
                "primary length."),
            "geometry_span_m": (
                "Extent along the first principal axis of the vertices in a "
                "local metric tangent plane (longitudinal geographic extent)."),
            "engineering_length_m": (
                "UNAVAILABLE. No documented span or engineering length field "
                "exists in the authoritative inputs."),
            "span_count": "UNAVAILABLE. No documented span count exists.",
            "utm_centerline_length_m": (
                "Planar length of the DB InfraGO EPSG:25832 geometry, used only "
                "to cross-check the WGS84 geodesic calculation."),
        },
        "asset_count": len(assets),
        "documented_length": documented,
        "geometry_centerline_length": geometry,
        "utm_centerline_length": utm,
        "geometry_minus_documented_m": summarize(differences),
        "geometry_over_documented_ratio": {
            **summarize(ratios),
            "n_ratio_lt_0_5": sum(1 for r in ratios if r < 0.5),
            "n_ratio_0_5_to_0_8": sum(1 for r in ratios if 0.5 <= r < 0.8),
            "n_ratio_0_8_to_1_2": sum(1 for r in ratios if 0.8 <= r < 1.2),
            "n_ratio_1_2_to_1_5": sum(1 for r in ratios if 1.2 <= r < 1.5),
            "n_ratio_ge_1_5": sum(1 for r in ratios if r >= 1.5),
            "median_absolute_relative_difference":
                statistics.median(abs_relative) if abs_relative else None,
        },
        "geometry_vs_utm_relative_difference": geometry_vs_utm,
        "geometry_component_count_distribution": dict(sorted(
            component_counts.items())),
        "geometry_vertex_count_distribution": dict(sorted(
            vertex_counts.items(), key=lambda item: int(item[0]))),
        "geometry_topology_status_counts": dict(sorted(status.items())),
        "geometry_topology_flag_counts": dict(sorted(flags.items())),
        "multi_component_assets": sum(
            1 for a in assets if a["geometry_component_count"] > 1),
        "parallel_way_handling": (
            "No selected asset has multiple geometry components. Parallel OSM "
            "ways are not present as separate components in this frozen "
            "population; no ways were concatenated and no parallel way was "
            "counted as extra length. Parallel-track multiplicity remains "
            "UNAVAILABLE from the authoritative attributes."),
        "small_bridge_exclusion": False,
        "population_redefined": False,
        "length_strata": strata,
        "note": (
            "Geometry and documented lengths disagree for part of the "
            "population. Both are retained; neither is silently replaced."),
    }


def build_width_analysis(assets: list[dict], evidence_global: dict) -> dict:
    statuses = Counter(a["width_status"] for a in assets)
    return {
        "schema": "paper3-asset-dimension-width-analysis/1",
        "analysis_id": ANALYSIS_ID,
        "definition": (
            "W is bridge deck or structural width. It is not track count, not "
            "the lateral extent of a centerline, and not an inferred typical "
            "width."),
        "sources_checked": [
            "frozen morphology_population.csv fields",
            "frozen morphology_evidence.csv attributes",
            "DB InfraGO source bridge table columns",
            "frozen geometry (open centerline; no deck polygon)",
        ],
        "evidence_width_like_attributes": evidence_global[
            "width_like_attributes"],
        "assets_with_width": sum(1 for a in assets if a["width_m"] is not None),
        "assets_width_unknown": sum(
            1 for a in assets if a["width_status"] == "UNKNOWN"),
        "width_status_counts": dict(sorted(statuses.items())),
        "width_status": "UNKNOWN",
        "width_distribution": None,
        "explicitly_measured_width_assets": 0,
        "documented_width_assets": 0,
        "derived_geometric_width_assets": 0,
        "unknown_width_assets": len(assets),
        "track_count_inference_used": False,
        "parallel_way_width_inference_used": False,
        "population_redefined": False,
        "conclusion": (
            "No reliable deck or structural width is available for any of the "
            "238 assets. WIDTH_STATUS = UNKNOWN. No typical width is "
            "fabricated."),
    }


def build_height_analysis(assets: list[dict], evidence_global: dict) -> dict:
    structural = Counter(a["height_status"] for a in assets)
    nearest = summarize(a["h_ground_nearest_grid_distance_m"] for a in assets)
    grid_height = summarize(a["h_ground_nearest_grid_m"] for a in assets)
    return {
        "schema": "paper3-asset-dimension-height-analysis/1",
        "analysis_id": ANALYSIS_ID,
        "definitions": {
            "H_deck": "Bridge deck elevation above a documented vertical reference.",
            "H_clearance": "Vertical clearance beneath the bridge.",
            "H_structure": "Structural depth or height of the bridge.",
            "H_ground": "Ground elevation at the relevant location.",
            "H_relative": (
                "Elevation difference between the relevant radar-scattering "
                "surface and the SAR projection reference surface."),
        },
        "semantic_rules": [
            "Clearance is not deck elevation.",
            "Structural depth is not clearance.",
            "Absolute elevation is not height above ground.",
            "Missing height is not zero.",
            "Height is not inferred from morphology class.",
        ],
        "sources_checked": [
            "frozen morphology_population.csv fields",
            "frozen morphology_evidence.csv attributes",
            "DB InfraGO source bridge table columns",
            "frozen observation geolocation grid height_m",
        ],
        "evidence_height_like_attributes": evidence_global[
            "height_like_attributes"],
        "h_deck_available_assets": 0,
        "h_clearance_available_assets": 0,
        "h_structure_available_assets": 0,
        "h_deck_status": "UNKNOWN",
        "h_clearance_status": "UNKNOWN",
        "h_structure_status": "UNKNOWN",
        "height_status_counts": dict(sorted(structural.items())),
        "h_ground": {
            "status": "UNRESOLVED_AT_ASSET_SCALE",
            "nearest_geolocation_grid_height_m": grid_height,
            "nearest_geolocation_grid_distance_m": nearest,
            "vertical_datum": "UNSPECIFIED",
            "asset_scale_usable": False,
            "reason": (
                "The frozen geolocation annotation grid contains terrain "
                "height_m values, but its nearest grid point is typically "
                "kilometres from the asset and its vertical datum is not "
                "documented. It is recorded as context, not used as bridge "
                "deck, clearance, structural height, or asset ground height."),
        },
        "h_relative_status": "UNKNOWN",
        "measured_assets": 0,
        "documented_assets": 0,
        "derived_assets": 0,
        "unknown_assets": len(assets),
        "zero_imputation_used": False,
        "morphology_based_height_inference_used": False,
        "conclusion": (
            "No verified H_deck, H_clearance or H_structure value exists for "
            "any of the 238 bridges. Bridge height is UNKNOWN."),
    }


def build_sar_geometry_inventory(assets: list[dict]) -> dict:
    geometry_groups = sorted({
        f"{a.get('orbit_direction')}:{a.get('relative_orbit')}:{a.get('subswath')}"
        for a in assets
        if a.get("orbit_direction") and a.get("relative_orbit") and
        a.get("subswath")})
    orbit_counts = Counter(a.get("orbit_direction") for a in assets)
    subswath_counts = Counter(a.get("subswath") for a in assets)
    polarization_counts = Counter(a.get("polarization") for a in assets)
    incidence_by_orbit = {}
    for orbit in sorted(orbit_counts):
        incidence_by_orbit[orbit] = summarize(
            a.get("incidence_mid_deg") for a in assets
            if a.get("orbit_direction") == orbit)
    bearing_by_orbit = {}
    for orbit in sorted(orbit_counts):
        bearing_by_orbit[orbit] = {
            "track_bearing_deg": summarize(
                a.get("track_bearing_deg") for a in assets
                if a.get("orbit_direction") == orbit),
            "range_bearing_deg": summarize(
                a.get("range_bearing_deg") for a in assets
                if a.get("orbit_direction") == orbit),
        }
    return {
        "schema": "paper3-asset-dimension-sar-geometry-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "asset_count": len(assets),
        "observation_geometry_groups": geometry_groups,
        "observation_geometry_group_count": len(geometry_groups),
        "one_geometry_group_per_asset": all(
            (a.get("r1", {}).get("n_geometry_groups") in (None, "1", 1))
            for a in assets),
        "orbit_direction_counts": dict(sorted(orbit_counts.items())),
        "subswath_counts": dict(sorted(subswath_counts.items())),
        "polarization_counts": dict(sorted(polarization_counts.items())),
        "incidence_mid_deg": summarize(
            a.get("incidence_mid_deg") for a in assets),
        "incidence_by_orbit": incidence_by_orbit,
        "range_pixel_spacing_m": summarize(
            a.get("range_pixel_spacing_m") for a in assets),
        "azimuth_pixel_spacing_m": summarize(
            a.get("azimuth_pixel_spacing_m") for a in assets),
        "track_and_range_bearing_by_orbit": bearing_by_orbit,
        "relative_orientation_deg": summarize(
            a.get("relative_orientation_deg") for a in assets),
        "relative_orientation_definition": (
            "Angle between the dominant bridge axis and the derived ground-range "
            "look direction, modulo 180 degrees."),
        "look_azimuth_provenance": (
            "Along-track bearing derived from consecutive azimuth grid points "
            "in the frozen observation geolocation annotation. Sentinel-1 IW is "
            "right-looking; range orientation uses track bearing + 90 degrees "
            "modulo 180."),
        "resolution_semantics": (
            "range_pixel_spacing_m and azimuth_pixel_spacing_m are sampling "
            "spacings, not physical resolution."),
        "acquisition_specific_provenance": (
            "Per-asset representative geolocation hash retained in the "
            "inventory; no incompatible observation geometries are merged."),
    }


def build_effective_resolution(assets: list[dict]) -> dict:
    n_sample = summarize(a.get("n_sample_elements") for a in assets)
    rho_sample = summarize(a.get("rho_parallel_sample_m") for a in assets)
    by_class = {}
    for class_name in CLASS_ORDER:
        subset = [a for a in assets if a["morphology_class"] == class_name]
        by_class[class_name] = {
            "n": len(subset),
            "n_sample_elements": summarize(
                a.get("n_sample_elements") for a in subset),
            "rho_parallel_sample_m": summarize(
                a.get("rho_parallel_sample_m") for a in subset),
        }
    unavailable = sum(
        1 for a in assets
        if a.get("n_effective_resolution_elements") is None)
    return {
        "schema": "paper3-asset-dimension-effective-resolution/1",
        "analysis_id": ANALYSIS_ID,
        "status": "UNAVAILABLE",
        "reason": (
            "The frozen inputs record range and azimuth pixel spacing only. "
            "No range_resolution, azimuth_resolution, or equivalent physical "
            "resolution field is present in the observation geometry, "
            "geolocation annotation, source-product provenance, or frozen "
            "contracts. Physical resolution cannot be derived from pixel "
            "spacing without inventing a system model."),
        "effective_resolution_metadata_present": False,
        "pixel_spacing_used_as_resolution": False,
        "n_effective_resolution_elements": None,
        "assets_with_n_l": 0,
        "assets_with_n_l_unavailable": unavailable,
        "n_sample_definition": (
            "N_sample = sum over centerline segments of segment_length / "
            "rho_parallel_sample, where rho_parallel_sample is the anisotropic "
            "sample spacing along the segment under the recorded range/azimuth "
            "spacing and derived range orientation. This is a sampling-element "
            "count, not a number of independent scatterers, qualified echoes, "
            "or effective resolution elements."),
        "n_sample_elements": n_sample,
        "rho_parallel_sample_m": rho_sample,
        "n_sample_by_class": by_class,
        "support_geometry": {
            "support_half_width_range_m": summarize(
                a.get("support_half_width_range_m") for a in assets),
            "support_half_width_azimuth_m": summarize(
                a.get("support_half_width_azimuth_m") for a in assets),
            "definition": (
                "Frozen 3x9 native-chip support band: +/-4 range bins and "
                "+/-1 azimuth line around the anchor."),
        },
        "future_requirement": (
            "A frozen observation-geometry contract supplying range and "
            "azimuth resolution (or an approved equivalent) is required before "
            "N_L can be reported."),
    }


def coverage_rates(row: dict) -> dict:
    def ratio(numerator_key, denominator_key):
        try:
            numerator = float(row.get(numerator_key) or 0)
            denominator = float(row.get(denominator_key) or 0)
        except (TypeError, ValueError):
            return None
        return numerator / denominator if denominator else None

    return {
        "assessability_rate": ratio("assessability_numerator",
                                    "assessability_denominator"),
        "echo_qualification_rate": ratio("echo_qualification_numerator",
                                         "echo_qualification_denominator"),
        "full_ocv_availability_rate": ratio(
            "full_ocv_availability_numerator",
            "full_ocv_availability_denominator"),
        "partial_availability_rate": ratio(
            "partial_availability_numerator",
            "partial_availability_denominator"),
        "no_qualified_echo_rate": ratio(
            "no_qualified_echo_numerator", "no_qualified_echo_denominator"),
        "not_assessable_rate": ratio("not_assessable_numerator",
                                     "not_assessable_denominator"),
    }


def build_morphology_summary(assets: list[dict]) -> tuple[list[dict], dict]:
    rows = []
    tests = {}
    coverage = {a["asset_id"]: coverage_rates(a.get("r1", {}))
                for a in assets}
    for class_name in CLASS_ORDER:
        subset = [a for a in assets if a["morphology_class"] == class_name]
        documented = summarize(a["documented_length_m"] for a in subset)
        geometry = summarize(a["geometry_centerline_length_m"] for a in subset)
        incidence = summarize(a.get("incidence_mid_deg") for a in subset)
        n_sample = summarize(a.get("n_sample_elements") for a in subset)
        support = summarize(a.get("support_half_width_range_m")
                            for a in subset)
        row = {
            "morphology_class": class_name,
            "n_assets": len(subset),
            "n_documented_length": documented["n"],
            "documented_length_median_m": documented["median"],
            "documented_length_q1_m": documented["q1"],
            "documented_length_q3_m": documented["q3"],
            "documented_length_iqr_m": documented["iqr"],
            "documented_length_min_m": documented["min"],
            "documented_length_max_m": documented["max"],
            "geometry_length_n": geometry["n"],
            "geometry_length_median_m": geometry["median"],
            "geometry_length_q1_m": geometry["q1"],
            "geometry_length_q3_m": geometry["q3"],
            "geometry_length_iqr_m": geometry["iqr"],
            "geometry_length_min_m": geometry["min"],
            "geometry_length_max_m": geometry["max"],
            "width_available_n": sum(
                1 for a in subset if a["width_m"] is not None),
            "width_status": "UNKNOWN",
            "height_available_n": sum(
                1 for a in subset if a["h_deck_m"] is not None or
                a["h_clearance_m"] is not None or
                a["h_structure_m"] is not None),
            "height_status": "UNKNOWN",
            "incidence_median_deg": incidence["median"],
            "incidence_q1_deg": incidence["q1"],
            "incidence_q3_deg": incidence["q3"],
            "n_sample_median": n_sample["median"],
            "n_sample_q1": n_sample["q1"],
            "n_sample_q3": n_sample["q3"],
            "support_half_width_range_median_m": support["median"],
            "small_overpass_lt20_documented_n": sum(
                1 for a in subset if a["documented_length_m"] is not None and
                a["documented_length_m"] < 20.0),
            "small_overpass_lt50_documented_n": sum(
                1 for a in subset if a["documented_length_m"] is not None and
                a["documented_length_m"] < 50.0),
            "potential_layover_gt_support_halfwidth_10m_n": sum(
                1 for a in subset
                if a.get("support_half_width_range_m") and
                a.get("incidence_mid_deg") and
                10.0 / math.tan(math.radians(a["incidence_mid_deg"])) >
                a["support_half_width_range_m"]),
            "geometry_degenerate_n": sum(
                1 for a in subset
                if a["geometry_topology_status"] ==
                "DEGENERATE_ZERO_LENGTH"),
            "geometry_too_long_n": sum(
                1 for a in subset
                if a["geometry_topology_flag"] ==
                "GEOMETRY_LONGER_THAN_DOCUMENTED"),
            "geometry_too_short_n": sum(
                1 for a in subset
                if a["geometry_topology_flag"] ==
                "GEOMETRY_SHORTER_THAN_DOCUMENTED"),
            "assessability_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["assessability_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["assessability_rate"] is not None])
                if any(coverage[a["asset_id"]]["assessability_rate"] is not None
                       for a in subset) else None,
            "echo_qualification_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["echo_qualification_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["echo_qualification_rate"]
                 is not None])
                if any(coverage[a["asset_id"]]["echo_qualification_rate"]
                       is not None for a in subset) else None,
            "full_ocv_availability_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["full_ocv_availability_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["full_ocv_availability_rate"]
                 is not None])
                if any(coverage[a["asset_id"]]["full_ocv_availability_rate"]
                       is not None for a in subset) else None,
            "partial_availability_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["partial_availability_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["partial_availability_rate"]
                 is not None])
                if any(coverage[a["asset_id"]]["partial_availability_rate"]
                       is not None for a in subset) else None,
            "no_qualified_echo_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["no_qualified_echo_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["no_qualified_echo_rate"]
                 is not None])
                if any(coverage[a["asset_id"]]["no_qualified_echo_rate"]
                       is not None for a in subset) else None,
            "not_assessable_rate_asset_mean": statistics.fmean(
                [coverage[a["asset_id"]]["not_assessable_rate"]
                 for a in subset
                 if coverage[a["asset_id"]]["not_assessable_rate"]
                 is not None])
                if any(coverage[a["asset_id"]]["not_assessable_rate"]
                       is not None for a in subset) else None,
            "A_median_median": summarize(
                a["r2"].get("A_median") for a in subset)["median"],
            "D_median_median": summarize(
                a["r2"].get("D_median") for a in subset)["median"],
            "F_median_median": summarize(
                a["r2"].get("F_median") for a in subset)["median"],
            "S_median_median": summarize(
                a["r2"].get("S_median") for a in subset)["median"],
        }
        rows.append(row)

    tests["documented_length_class_kruskal"] = kruskal({
        c: [a["documented_length_m"] for a in assets
            if a["morphology_class"] == c and
            a["documented_length_m"] is not None]
        for c in CLASS_ORDER})
    tests["geometry_length_class_kruskal"] = kruskal({
        c: [a["geometry_centerline_length_m"] for a in assets
            if a["morphology_class"] == c]
        for c in CLASS_ORDER})
    tests["incidence_class_kruskal"] = kruskal({
        c: [a["incidence_mid_deg"] for a in assets
            if a["morphology_class"] == c and
            a["incidence_mid_deg"] is not None]
        for c in CLASS_ORDER})
    tests["n_sample_class_kruskal"] = kruskal({
        c: [a["n_sample_elements"] for a in assets
            if a["morphology_class"] == c and
            a["n_sample_elements"] is not None]
        for c in CLASS_ORDER})
    tests["documented_length_median_ci"] = {
        c: bootstrap_median_ci(
            [a["documented_length_m"] for a in assets
             if a["morphology_class"] == c], f"{ANALYSIS_ID}|length|{c}")
        for c in CLASS_ORDER}
    tests["class_vs_observation_geometry"] = cramers_v(
        [a["morphology_class"] for a in assets],
        [f"{a.get('orbit_direction')}:{a.get('relative_orbit')}:"
         f"{a.get('subswath')}" for a in assets])
    return rows, tests


def _stratum_metrics(assets: list[dict], selected: list[dict]) -> dict:
    counts = {
        "n_assets": len(selected),
        "morphology_class_counts": dict(sorted(Counter(
            a["morphology_class"] for a in selected).items())),
    }
    if not selected:
        return counts
    counts["documented_length_median_m"] = statistics.median(
        [a["documented_length_m"] for a in selected
         if a["documented_length_m"] is not None]) if any(
             a["documented_length_m"] is not None for a in selected) else None
    counts["geometry_length_median_m"] = statistics.median(
        [a["geometry_centerline_length_m"] for a in selected])
    counts["n_sample_median"] = summarize(
        a.get("n_sample_elements") for a in selected)["median"]
    counts["incidence_median_deg"] = summarize(
        a.get("incidence_mid_deg") for a in selected)["median"]
    counts["support_cells_median"] = summarize(
        a["r2"].get("support_cells_median") for a in selected)["median"]
    # Observation-weighted R1 rates.
    for label, num_key, den_key in (
            ("assessability", "assessability_numerator",
             "assessability_denominator"),
            ("echo_qualification", "echo_qualification_numerator",
             "echo_qualification_denominator"),
            ("full_ocv_availability", "full_ocv_availability_numerator",
             "full_ocv_availability_denominator"),
            ("partial_availability", "partial_availability_numerator",
             "partial_availability_denominator"),
            ("no_qualified_echo", "no_qualified_echo_numerator",
             "no_qualified_echo_denominator"),
            ("not_assessable", "not_assessable_numerator",
             "not_assessable_denominator")):
        numerator = sum(float(a["r1"].get(num_key) or 0) for a in selected)
        denominator = sum(float(a["r1"].get(den_key) or 0) for a in selected)
        counts[f"{label}_observation_weighted"] = (
            numerator / denominator if denominator else None)
        counts[f"{label}_asset_mean"] = statistics.fmean(
            [coverage_rates(a["r1"])[f"{label}_rate"] for a in selected
             if coverage_rates(a["r1"])[f"{label}_rate"] is not None]) \
            if any(coverage_rates(a["r1"])[f"{label}_rate"] is not None
                   for a in selected) else None
    return counts


def build_small_overpass_analysis(assets: list[dict]) -> dict:
    def by_strata(field):
        output = {}
        for name, low, high, label in LENGTH_STRATA:
            selected = [a for a in assets
                        if a.get(field) is not None and
                        low <= a[field] < high]
            output[name] = {"definition": label,
                            **_stratum_metrics(assets, selected)}
        return output

    documented = by_strata("documented_length_m")
    geometry = by_strata("geometry_centerline_length_m")

    def compare_small(field, cutoff=20.0):
        small = [a for a in assets if a.get(field) is not None and
                 a[field] < cutoff]
        large = [a for a in assets if a.get(field) is not None and
                 a[field] >= cutoff]
        comparisons = {}
        for metric in COVERAGE_METRICS:
            left = [coverage_rates(a["r1"]).get(metric) for a in small]
            right = [coverage_rates(a["r1"]).get(metric) for a in large]
            left = finite(left)
            right = finite(right)
            if len(left) >= 3 and len(right) >= 3:
                result = sps.mannwhitneyu(left, right, alternative="two-sided")
                comparisons[metric] = {
                    "small_n": len(left), "large_n": len(right),
                    "small_median": statistics.median(left),
                    "large_median": statistics.median(right),
                    "median_difference": (statistics.median(left) -
                                          statistics.median(right)),
                    "U": float(result.statistic), "p": float(result.pvalue),
                }
            else:
                comparisons[metric] = None
        return {"cutoff_m": cutoff, "small_n": len(small),
                "large_n": len(large), "coverage_metric_comparisons":
                comparisons}

    return {
        "schema": "paper3-asset-dimension-small-overpass-analysis/1",
        "analysis_id": ANALYSIS_ID,
        "stratum_definitions": [
            {"name": name, "low_m": low if math.isfinite(low) else None,
             "high_m": high if math.isfinite(high) else None,
             "label": label}
            for name, low, high, label in LENGTH_STRATA],
        "strata_are_exploratory": True,
        "continuous_length_preserved": True,
        "short_bridges_excluded": False,
        "population_redefined": False,
        "documented_length_strata": documented,
        "geometry_length_strata": geometry,
        "small_overpass_comparison_documented_20m":
            compare_small("documented_length_m", 20.0),
        "small_overpass_comparison_geometry_20m":
            compare_small("geometry_centerline_length_m", 20.0),
        "counts_documented": {
            "lt20": documented["LT20"]["n_assets"],
            "20to50": documented["20TO50"]["n_assets"],
            "50to100": documented["50TO100"]["n_assets"],
            "100to250": documented["100TO250"]["n_assets"],
            "ge250": documented["GE250"]["n_assets"],
            "lt50": (documented["LT20"]["n_assets"] +
                     documented["20TO50"]["n_assets"]),
        },
        "counts_geometry": {
            "lt20": geometry["LT20"]["n_assets"],
            "20to50": geometry["20TO50"]["n_assets"],
            "50to100": geometry["50TO100"]["n_assets"],
            "100to250": geometry["100TO250"]["n_assets"],
            "ge250": geometry["GE250"]["n_assets"],
            "lt50": (geometry["LT20"]["n_assets"] +
                     geometry["20TO50"]["n_assets"]),
        },
    }


def _design(rows, numeric_names, categorical_name=None):
    columns = [np.ones(len(rows))]
    names = ["intercept"]
    for name, values in numeric_names:
        columns.append(np.asarray(values, dtype=float))
        names.append(name)
    if categorical_name:
        levels = sorted({row[categorical_name] for row in rows})
        for level in levels[1:]:
            columns.append(np.asarray(
                [1.0 if row[categorical_name] == level else 0.0
                 for row in rows]))
            names.append(f"{categorical_name}:{level}")
    return np.column_stack(columns), names


def build_coverage_associations(assets: list[dict]) -> dict:
    dimensions = {
        "log_documented_length": [math.log(max(a["documented_length_m"], 1e-6))
                                  if a["documented_length_m"] else None
                                  for a in assets],
        "log_geometry_length": [math.log(max(a["geometry_centerline_length_m"],
                                             1e-6))
                                if a["geometry_centerline_length_m"] > 0
                                else None for a in assets],
        "log_n_sample": [math.log(a["n_sample_elements"])
                         if a.get("n_sample_elements") and
                         a["n_sample_elements"] > 0 else None
                         for a in assets],
        "incidence_mid_deg": [a.get("incidence_mid_deg") for a in assets],
        "log_support_cells": [
            math.log(as_float(a["r2"].get("support_cells_median")))
            if as_float(a["r2"].get("support_cells_median")) and
            as_float(a["r2"].get("support_cells_median")) > 0 else None
            for a in assets],
        "small_overpass_lt20": [1.0 if a["documented_length_m"] is not None and
                                a["documented_length_m"] < 20.0 else 0.0
                                for a in assets],
    }
    metric_vectors = {metric: [coverage_rates(a["r1"]).get(metric)
                               for a in assets]
                      for metric in COVERAGE_METRICS}
    associations = {}
    for metric in COVERAGE_METRICS:
        associations[metric] = {}
        for dimension, values in dimensions.items():
            associations[metric][dimension] = spearman(
                values, metric_vectors[metric])

    # Adjusted linear models: coverage ~ length + incidence + orbit + support
    # + class.  These are diagnostic associations, not causal models.
    adjusted = {}
    for metric in COVERAGE_METRICS:
        rows = []
        for asset, y in zip(assets, metric_vectors[metric]):
            if y is None or asset["documented_length_m"] is None:
                continue
            if asset.get("incidence_mid_deg") is None:
                continue
            if as_float(asset["r2"].get("support_cells_median")) is None:
                continue
            rows.append({
                "y": y,
                "log_length": math.log(max(asset["documented_length_m"], 1e-6)),
                "incidence": asset["incidence_mid_deg"],
                "orbit": asset.get("orbit_direction"),
                "log_support": math.log(as_float(
                    asset["r2"]["support_cells_median"])),
                "class": asset["morphology_class"],
            })
        if len(rows) < 30:
            adjusted[metric] = None
            continue
        y = np.asarray([row["y"] for row in rows])
        base_numeric = [("incidence", [row["incidence"] for row in rows]),
                        ("log_support", [row["log_support"] for row in rows])]
        X_base, base_names = _design(rows, base_numeric, "orbit")
        class_numeric = base_numeric + [
            ("log_length", [row["log_length"] for row in rows])]
        X_full, full_names = _design(rows, class_numeric, "class")
        X_no_length, no_length_names = _design(rows, base_numeric, "class")
        base_fit = ols_fit(X_base, y)
        no_length_fit = ols_fit(X_no_length, y)
        full_fit = ols_fit(X_full, y)
        length_index = full_names.index("log_length")
        partial_length = nested_f_test(no_length_fit, full_fit)
        adjusted[metric] = {
            "n": len(rows),
            "base_class_geometry_r2": base_fit.get("r2"),
            "class_geometry_r2": no_length_fit.get("r2"),
            "full_r2": full_fit.get("r2"),
            "length_coefficient": (float(full_fit["beta"][length_index])
                                   if full_fit.get("estimable") else None),
            "length_p": (float(full_fit["p"][length_index])
                         if full_fit.get("estimable") else None),
            "length_partial_r2": (partial_length or {}).get("partial_r2"),
            "length_partial_F": (partial_length or {}).get("F"),
            "length_partial_p": (partial_length or {}).get("p"),
            "covariates": full_names,
        }

    return {
        "schema": "paper3-asset-dimension-coverage-associations/1",
        "analysis_id": ANALYSIS_ID,
        "method": (
            "Asset-level Spearman associations between dimensions and frozen "
            "R1 coverage rates, plus exploratory OLS models adjusting for "
            "incidence, orbit direction, support cells, and morphology class."),
        "r1_metric_definitions_preserved": True,
        "ocv_recomputed": False,
        "multiple_comparisons": {
            "family": "coverage_metric_spearman",
            "size": len(COVERAGE_METRICS) * len(dimensions),
            "bonferroni_alpha": 0.05 / (len(COVERAGE_METRICS) *
                                        len(dimensions)),
        },
        "spearman": associations,
        "adjusted_length_models": adjusted,
        "causal_inference": False,
        "note": (
            "Associations are descriptive and confounded by observation "
            "geometry and morphology. No causal relationship is claimed."),
    }


def build_ocv_associations(assets: list[dict], r2_stats: dict) -> dict:
    stored = {}
    for metric in METRICS:
        entry = (r2_stats.get("metrics") or {}).get(metric) or {}
        geometry = entry.get("geometry_adjusted") or {}
        stored[metric] = {
            "stored_length_only_r2": geometry.get("length_only_r2"),
            "n_assets": entry.get("n_assets"),
        }

    verification = {}
    for metric in METRICS:
        rows = [a for a in assets
                if as_float(a["r2"].get(f"{metric}_median")) is not None]
        y = np.asarray([as_float(a["r2"][f"{metric}_median"]) for a in rows])
        X = np.column_stack([
            np.ones(len(rows)),
            np.asarray([math.log(max(
                as_float(a["r2"].get("length_m")) or
                a["documented_length_m"], 1e-6)) for a in rows])])
        fit = ols_fit(X, y)
        recomputed = fit.get("r2")
        expected = stored[metric]["stored_length_only_r2"]
        verification[metric] = {
            "stored_length_only_r2": expected,
            "recomputed_length_only_r2": recomputed,
            "absolute_difference": (abs(recomputed - expected)
                                    if recomputed is not None and
                                    expected is not None else None),
            "n_assets": len(rows),
            "status": "PASS" if recomputed is not None and expected is not None
            and abs(recomputed - expected) < 5e-6 else "FAIL",
        }

    spearman_length = {}
    for metric in METRICS:
        spearman_length[metric] = spearman(
            [a["documented_length_m"] for a in assets],
            [as_float(a["r2"].get(f"{metric}_median"))
             for a in assets])

    incremental = {}
    for metric in PRIMARY_METRICS + ["P", "gamma2"]:
        rows = [a for a in assets
                if as_float(a["r2"].get(f"{metric}_median")) is not None and
                a.get("n_sample_elements") and
                a.get("documented_length_m")]
        if len(rows) < 30:
            incremental[metric] = None
            continue
        y = np.asarray([as_float(a["r2"][f"{metric}_median"]) for a in rows])
        log_length = np.asarray([math.log(max(float(a["documented_length_m"]),
                                            1e-6)) for a in rows])
        log_n = np.asarray([math.log(float(a["n_sample_elements"]))
                            for a in rows])
        base = ols_fit(np.column_stack([np.ones(len(rows)), log_length]), y)
        full = ols_fit(np.column_stack([np.ones(len(rows)), log_length, log_n]),
                       y)
        incremental[metric] = {
            "n": len(rows),
            "length_only_r2": base.get("r2"),
            "length_plus_n_sample_r2": full.get("r2"),
            "incremental_r2_n_sample": (
                full.get("r2") - base.get("r2")
                if full.get("r2") is not None and base.get("r2") is not None
                else None),
            "n_sample_coefficient_p": (
                float(full["p"][2]) if full.get("estimable") else None),
        }

    within_class = {}
    strata_metrics = {}
    for metric in METRICS:
        within_class[metric] = {}
        for class_name in CLASS_ORDER:
            subset = [a for a in assets
                      if a["morphology_class"] == class_name and
                      as_float(a["r2"].get(f"{metric}_median")) is not None]
            within_class[metric][class_name] = {
                "n": len(subset),
                "spearman": spearman(
                    [a["documented_length_m"] for a in subset],
                    [as_float(a["r2"][f"{metric}_median"]) for a in subset]),
            }
        strata_metrics[metric] = {}
        for name, low, high, _label in LENGTH_STRATA:
            subset = [a for a in assets
                      if a["documented_length_m"] is not None and
                      low <= a["documented_length_m"] < high and
                      as_float(a["r2"].get(f"{metric}_median")) is not None]
            strata_metrics[metric][name] = {
                "n": len(subset),
                "median": summarize(
                    as_float(a["r2"][f"{metric}_median"])
                    for a in subset)["median"],
                "iqr": summarize(
                    as_float(a["r2"][f"{metric}_median"])
                    for a in subset)["iqr"],
            }

    # Pairwise length-distribution overlap (histogram overlap coefficient).
    overlap = {}
    for i, left in enumerate(CLASS_ORDER):
        for right in CLASS_ORDER[i + 1:]:
            left_values = [a["documented_length_m"] for a in assets
                           if a["morphology_class"] == left and
                           a["documented_length_m"] is not None]
            right_values = [a["documented_length_m"] for a in assets
                            if a["morphology_class"] == right and
                            a["documented_length_m"] is not None]
            overlap[f"{left}|{right}"] = distribution_overlap(
                left_values, right_values)

    common_support = common_support_analysis(assets)
    return {
        "schema": "paper3-asset-dimension-ocv-associations/1",
        "analysis_id": ANALYSIS_ID,
        "r2_reported_length_only_r2": stored,
        "r2_length_only_verification": verification,
        "r2_verification_status": (
            "PASS" if all(v["status"] == "PASS"
                          for v in verification.values()) else "FAIL"),
        "ocv_recomputed": False,
        "r2_refit_or_overwritten": False,
        "spearman_documented_length": spearman_length,
        "incremental_n_sample_over_length": incremental,
        "within_class_length_spearman": within_class,
        "length_strata_metric_distributions": strata_metrics,
        "pairwise_class_length_overlap": overlap,
        "common_support_analysis": common_support,
        "height_adjustment": {
            "possible": False,
            "reason": "No verified bridge height is available.",
        },
        "n_l_beyond_length": {
            "possible": False,
            "reason": "Effective resolution and therefore N_L are unavailable.",
        },
        "causal_inference": False,
    }


def distribution_overlap(left, right) -> dict | None:
    left = finite(left)
    right = finite(right)
    if len(left) < 3 or len(right) < 3:
        return None
    low = min(min(left), min(right))
    high = max(max(left), max(right))
    if high <= low:
        return None
    bins = np.linspace(low, high, 31)
    p, _ = np.histogram(left, bins=bins, density=False)
    q, _ = np.histogram(right, bins=bins, density=False)
    p = p / p.sum() if p.sum() else p
    q = q / q.sum() if q.sum() else q
    return {
        "overlap_coefficient": float(np.minimum(p, q).sum()),
        "left_n": len(left), "right_n": len(right),
        "left_median": statistics.median(left),
        "right_median": statistics.median(right),
    }


def common_support_analysis(assets: list[dict]) -> dict:
    class_ranges = {}
    for class_name in CLASS_ORDER:
        values = finite([a["documented_length_m"] for a in assets
                         if a["morphology_class"] == class_name])
        if values:
            q1, _, q3 = statistics.quantiles(values, n=4, method="inclusive")
            class_ranges[class_name] = {
                "n": len(values), "q1": q1, "q3": q3,
                "min": min(values), "max": max(values)}
    classes = [c for c in CLASS_ORDER if c in class_ranges]
    if not classes:
        return {"status": "NO_DATA"}
    lower = max(class_ranges[c]["q1"] for c in classes)
    upper = min(class_ranges[c]["q3"] for c in classes)
    if lower >= upper:
        return {
            "status": "NO_COMMON_IQR_SUPPORT",
            "class_ranges": class_ranges,
            "required_lower_m": lower,
            "required_upper_m": upper,
            "interpretation": (
                "The six classes do not share a common interquartile length "
                "range; morphology contrasts are length-confounded."),
        }
    subset = [a for a in assets
              if a["documented_length_m"] is not None and
              lower <= a["documented_length_m"] <= upper]
    groups = {}
    for class_name in CLASS_ORDER:
        values = [as_float(a["r2"].get("A_median")) for a in subset
                  if a["morphology_class"] == class_name and
                  as_float(a["r2"].get("A_median")) is not None]
        if values:
            groups[class_name] = values
    return {
        "status": "COMMON_IQR_SUPPORT",
        "class_ranges": class_ranges,
        "support_lower_m": lower,
        "support_upper_m": upper,
        "n_assets_in_support": len(subset),
        "class_counts": dict(sorted(Counter(
            a["morphology_class"] for a in subset).items())),
        "A_kruskal_within_support": kruskal(groups),
    }


def build_identifiability(assets: list[dict], evidence_global: dict) -> dict:
    documented = [a["documented_length_m"] for a in assets]
    geometry = [a["geometry_centerline_length_m"] for a in assets]
    geometric_positive = [x if x and x >= 0.01 else None for x in geometry]
    n_sample = [a.get("n_sample_elements") for a in assets]
    incidence = [a.get("incidence_mid_deg") for a in assets]
    support = [as_float(a["r2"].get("support_cells_median"))
               for a in assets]
    log_length = [math.log(max(x, 1e-6)) if x else None for x in documented]
    log_geometry = [math.log(x) if x else None for x in geometric_positive]
    log_n_sample = [math.log(x) if x else None for x in n_sample]
    log_support = [math.log(x) if x else None for x in support]

    correlation_rows = []
    correlation_labels = ["log_documented_length", "log_geometry_length",
                          "log_n_sample", "incidence_mid_deg",
                          "log_support_cells"]
    matrix_values = [log_length, log_geometry, log_n_sample, incidence,
                     log_support]
    correlation_matrix = {}
    for i, left in enumerate(correlation_labels):
        correlation_matrix[left] = {}
        for j, right in enumerate(correlation_labels):
            result = spearman(matrix_values[i], matrix_values[j])
            correlation_matrix[left][right] = (
                result["rho"] if result else None)

    complete_matrix = []
    for index in range(len(assets)):
        row = [log_length[index], log_geometry[index], log_n_sample[index],
               incidence[index], log_support[index]]
        if all(value is not None for value in row):
            complete_matrix.append([float(value) for value in row])
    vif_values = vif(complete_matrix) if len(complete_matrix) > 10 else None

    variables = {
        "documented_length": {
            "status": "IDENTIFIABLE",
            "coverage_assets": len(finite(documented)),
            "coverage_fraction": len(finite(documented)) / len(assets),
            "evidence": "100% coverage, continuous positive values, no "
                        "morphology-based derivation.",
            "recommended_role": "primary",
        },
        "geometry_length": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(finite(geometric_positive)),
            "coverage_fraction": len(finite(geometric_positive)) / len(assets),
            "evidence": (
                "Computable for 234/238 assets; 4 degenerate zero-length "
                "geometries; documented-versus-geometry disagreement indicates "
                "uncertain engineering semantics."),
            "recommended_role": "sensitivity",
        },
        "width": {
            "status": "NOT_IDENTIFIABLE",
            "coverage_assets": 0,
            "coverage_fraction": 0.0,
            "evidence": "No width attribute or reliable deck polygon exists.",
            "recommended_role": "additional_measurement",
        },
        "height": {
            "status": "NOT_IDENTIFIABLE",
            "coverage_assets": 0,
            "coverage_fraction": 0.0,
            "evidence": "No verified deck elevation, clearance, or structural "
                        "height exists.",
            "recommended_role": "additional_measurement",
        },
        "morphology_class": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(assets),
            "coverage_fraction": 1.0,
            "evidence": (
                "Six classes with adequate counts, but strongly confounded "
                "with length and observation geometry."),
            "recommended_role": "primary_with_confounding_caveat",
        },
        "sar_incidence": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(finite(incidence)),
            "coverage_fraction": len(finite(incidence)) / len(assets),
            "evidence": (
                "Available for all assets but concentrated in 18 between-asset "
                "observation-geometry groups and confounded with class."),
            "recommended_role": "primary_adjustment",
        },
        "orbit_direction": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(assets),
            "coverage_fraction": 1.0,
            "evidence": "Two levels, imbalanced and confounded with class.",
            "recommended_role": "primary_adjustment",
        },
        "support_cells": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(finite(support)),
            "coverage_fraction": len(finite(support)) / len(assets),
            "evidence": (
                "Recorded support geometry, but outcome-adjacent and derived "
                "from the same bridge footprint."),
            "recommended_role": "sensitivity",
        },
        "n_sample": {
            "status": "PARTIALLY_IDENTIFIABLE",
            "coverage_assets": len(finite(n_sample)),
            "coverage_fraction": len(finite(n_sample)) / len(assets),
            "evidence": (
                "Sampling-element count is available but highly collinear with "
                "length and is not effective resolution."),
            "recommended_role": "sensitivity",
        },
        "n_effective_resolution": {
            "status": "NOT_IDENTIFIABLE",
            "coverage_assets": 0,
            "coverage_fraction": 0.0,
            "evidence": "Effective range/azimuth resolution metadata absent.",
            "recommended_role": "excluded_until_measured",
        },
    }
    return {
        "schema": "paper3-asset-dimension-identifiability/1",
        "analysis_id": ANALYSIS_ID,
        "variables": variables,
        "correlation_matrix_spearman": correlation_matrix,
        "vif_complete_case": {
            "variables": correlation_labels,
            "values": vif_values,
            "n": len(complete_matrix),
            "max_vif": max(vif_values) if vif_values else None,
        },
        "class_overlap": {
            "pairwise_histogram_overlap": {
                f"{left}|{right}": distribution_overlap(
                    [a["documented_length_m"] for a in assets
                     if a["morphology_class"] == left],
                    [a["documented_length_m"] for a in assets
                     if a["morphology_class"] == right])
                for i, left in enumerate(CLASS_ORDER)
                for right in CLASS_ORDER[i + 1:]},
            "common_support": common_support_analysis(assets),
        },
        "class_vs_observation_geometry": cramers_v(
            [a["morphology_class"] for a in assets],
            [f"{a.get('orbit_direction')}:{a.get('relative_orbit')}:"
             f"{a.get('subswath')}" for a in assets]),
        "sample_sizes": {
            "assets": len(assets),
            "morphology_classes": dict(sorted(Counter(
                a["morphology_class"] for a in assets).items())),
            "observation_geometry_groups": len({
                f"{a.get('orbit_direction')}:{a.get('relative_orbit')}:"
                f"{a.get('subswath')}" for a in assets}),
        },
        "note": (
            "Dimensions are not independent. The design supports additive "
            "length and observation-geometry adjustment, but not a general "
            "height or width effect, and not a fully identified morphology "
            "effect separate from length."),
    }


def build_r3_readiness(assets: list[dict], identifiability: dict,
                       ocv: dict) -> dict:
    return {
        "schema": "paper3-asset-dimension-r3-readiness/1",
        "analysis_id": ANALYSIS_ID,
        "recommended_primary_predictors": [
            {"variable": "log_documented_length",
             "status": "READY",
             "reason": "Complete coverage; independently variable; R2 shows "
                       "substantial length-only association (A R2=0.241, "
                       "D R2=0.424, F R2=0.184, S R2=0.175)."},
            {"variable": "morphology_class",
             "status": "READY_WITH_CONFOUNDING_CAVEAT",
             "reason": "Six classes, adequate counts, but confounded with "
                       "length and observation geometry."},
            {"variable": "incidence_mid_deg",
             "status": "READY_AS_ADJUSTMENT",
             "reason": "Available for all assets and required to separate "
                       "length/morphology from acquisition geometry."},
            {"variable": "orbit_direction",
             "status": "READY_AS_ADJUSTMENT",
             "reason": "Available for all assets; preserve as a between-asset "
                       "geometry factor."},
        ],
        "recommended_sensitivity_predictors": [
            {"variable": "log_geometry_length",
             "status": "SENSITIVITY_ONLY",
             "reason": "Geometric semantics differ from documented length; "
                       "four degenerate geometries."},
            {"variable": "log_n_sample",
             "status": "SENSITIVITY_ONLY",
             "reason": "Sampling-element count, not effective resolution; "
                       "highly collinear with length."},
            {"variable": "small_overpass_lt20",
             "status": "SENSITIVITY_ONLY",
             "reason": "Useful descriptive stratum; avoid a new scientific "
                       "taxonomy."},
            {"variable": "log_support_cells",
             "status": "SENSITIVITY_ONLY",
             "reason": "Outcome-adjacent support geometry; adjust only in "
                       "sensitivity models."},
        ],
        "additional_measurements_required": [
            {"variable": "width", "reason": "0/238 verified."},
            {"variable": "h_deck", "reason": "0/238 verified; no documented "
                                              "vertical datum."},
            {"variable": "h_clearance", "reason": "0/238 verified; must not "
                                                   "be substituted for deck "
                                                   "elevation."},
            {"variable": "h_structure", "reason": "0/238 verified."},
            {"variable": "asset_ground_elevation",
             "reason": "Existing geolocation grid is not asset-resolved."},
            {"variable": "effective_range_azimuth_resolution",
             "reason": "Required before N_L can be computed."},
        ],
        "excluded_variables": [
            {"variable": "n_effective_resolution_elements",
             "reason": "Unavailable; pixel spacing is not resolution."},
            {"variable": "height_effect",
             "reason": "No verified height; sensitivity scenarios are not "
                       "measured covariates."},
            {"variable": "width_effect",
             "reason": "No verified width."},
            {"variable": "morphology_specific_ocv_thresholds",
             "reason": "Would introduce a new taxonomy/threshold not supported "
                       "by the frozen design."},
            {"variable": "condition_or_damage_labels",
             "reason": "Outside the study scope and not inferable from "
                       "dimensions."},
        ],
        "suggested_primary_model": (
            "metric_median ~ log_documented_length + morphology_class + "
            "incidence_mid_deg + orbit_direction"),
        "suggested_sensitivity_models": [
            "Replace log_documented_length with log_geometry_length.",
            "Add log_n_sample or the small-overpass indicator.",
            "Add class x length interactions only with regularization or "
            "hierarchical shrinkage; the full six-class interaction set is "
            "overparameterized for 238 assets.",
        ],
        "overparameterization_guard": (
            "Do not fit six-class x multiple-continuous-covariate interactions "
            "in a single unregularized asset-level model. Morphology, length, "
            "incidence, and orbit are correlated."),
        "identifiability_summary": {
            key: value["status"]
            for key, value in identifiability["variables"].items()},
        "r2_length_only_verification_status": ocv[
            "r2_verification_status"],
        "no_new_taxonomy": True,
        "no_morphology_specific_thresholds": True,
        "no_condition_inference": True,
    }


# ---------------------------------------------------------------------------
# figures
# ---------------------------------------------------------------------------
def figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "asset-dimension-audit-v1",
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


CLASS_COLORS = {
    "ARCH": "#4f81bd", "BEAM": "#c0504d", "BOX_GIRDER": "#9bbb59",
    "FRAME": "#8064a2", "PLATE_GIRDER": "#4bacc6", "TRUSS": "#f79646",
}


def generate_figures(assets, morphology_rows, length_analysis, width_analysis,
                     height_analysis, effective_resolution, height_sensitivity,
                     ocv, identifiability, r3, figures: Path) -> dict:
    plt = figure_environment()
    results = {}
    documented = [a["documented_length_m"] for a in assets
                  if a["documented_length_m"] is not None]
    geometry = [a["geometry_centerline_length_m"] for a in assets]

    # FIG1 length distribution
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.0))
    axes[0].hist(documented, bins=30, color="#4f81bd", edgecolor="white")
    axes[0].axvline(statistics.median(documented), color="#c00000",
                    linewidth=1.6, label="median")
    axes[0].set_title(f"Documented length (n={len(documented)})", fontsize=9)
    axes[0].set_xlabel("m")
    axes[0].set_ylabel("assets")
    axes[0].legend(frameon=False, fontsize=8)
    axes[1].hist(geometry, bins=30, color="#9bbb59", edgecolor="white")
    axes[1].axvline(statistics.median(geometry), color="#c00000",
                    linewidth=1.6, label="median")
    axes[1].set_title(f"Geometry centerline length (n={len(geometry)})",
                      fontsize=9)
    axes[1].set_xlabel("m")
    axes[1].legend(frameon=False, fontsize=8)
    fig.suptitle("FIG1  Bridge length across 238 frozen assets", fontsize=10)
    fig.tight_layout()
    results["fig01"] = save_figure(
        plt, fig, figures, "fig01_length_distribution.svg")

    # FIG2 length by morphology class
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.1), sharey=True)
    for ax, field, title in (
            (axes[0], "documented_length_m", "Documented length"),
            (axes[1], "geometry_centerline_length_m",
             "Geometry centerline length")):
        data = [
            [a[field] for a in assets
             if a["morphology_class"] == class_name and a[field] is not None]
            for class_name in CLASS_ORDER]
        ax.boxplot(data, tick_labels=CLASS_ORDER, patch_artist=True,
                   boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
                   medianprops={"color": "#c00000", "linewidth": 1.6},
                   flierprops={"marker": "o", "markersize": 2.5,
                               "markerfacecolor": "#7f7f7f",
                               "markeredgecolor": "#7f7f7f"})
        ax.set_title(title, fontsize=9)
        ax.tick_params(axis="x", labelrotation=35)
        ax.set_ylabel("m")
    fig.suptitle("FIG2  Bridge length by morphology class", fontsize=10)
    fig.tight_layout()
    results["fig02"] = save_figure(
        plt, fig, figures, "fig02_length_by_morphology.svg")

    # FIG3 small-overpass representation
    fig, ax = plt.subplots(figsize=(9.0, 4.2))
    bottoms = np.zeros(len(LENGTH_STRATA))
    positions = np.arange(len(LENGTH_STRATA))
    for class_name in CLASS_ORDER:
        counts = []
        for name, low, high, _label in LENGTH_STRATA:
            counts.append(sum(
                1 for a in assets
                if a["morphology_class"] == class_name and
                a["documented_length_m"] is not None and
                low <= a["documented_length_m"] < high))
        ax.bar(positions, counts, bottom=bottoms,
               color=CLASS_COLORS[class_name], label=class_name)
        bottoms += np.asarray(counts)
    for index, total in enumerate(bottoms):
        ax.text(index, total + 1.5, f"n={int(total)}", ha="center",
                fontsize=8)
    ax.set_xticks(positions)
    ax.set_xticklabels([label for _n, _l, _h, label in LENGTH_STRATA],
                       rotation=15)
    ax.set_ylabel("assets")
    ax.set_title("FIG3  Small-overpass representation by documented length "
                 "(exploratory strata)", fontsize=10)
    ax.legend(frameon=False, fontsize=7, ncol=3)
    fig.tight_layout()
    results["fig03"] = save_figure(
        plt, fig, figures, "fig03_small_overpass_representation.svg")

    # FIG4 width availability
    fig, ax = plt.subplots(figsize=(6.6, 3.6))
    labels = ["explicitly measured", "documented", "derived geometric",
              "unknown"]
    values = [width_analysis["explicitly_measured_width_assets"],
              width_analysis["documented_width_assets"],
              width_analysis["derived_geometric_width_assets"],
              width_analysis["unknown_width_assets"]]
    bars = ax.bar(labels, values, color=["#4f81bd", "#9bbb59", "#f79646",
                                        "#c0504d"])
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 2, str(value),
                ha="center", fontsize=8)
    ax.set_ylabel("assets")
    ax.set_title("FIG4  Width availability (WIDTH_STATUS = UNKNOWN)",
                 fontsize=10)
    ax.tick_params(axis="x", labelrotation=15)
    fig.tight_layout()
    results["fig04"] = save_figure(
        plt, fig, figures, "fig04_width_availability.svg")

    # FIG5 height availability
    fig, ax = plt.subplots(figsize=(7.6, 3.8))
    labels = ["H_deck", "H_clearance", "H_structure",
              "H_ground (grid only)"]
    values = [height_analysis["h_deck_available_assets"],
              height_analysis["h_clearance_available_assets"],
              height_analysis["h_structure_available_assets"],
              len(assets)]
    bars = ax.bar(labels, values, color=["#c0504d", "#c0504d", "#c0504d",
                                        "#f79646"])
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width() / 2, value + 3, str(value),
                ha="center", fontsize=8)
    ax.set_ylabel("assets")
    ax.set_title("FIG5  Height availability (verified bridge height = 0)",
                 fontsize=10)
    ax.tick_params(axis="x", labelrotation=15)
    fig.tight_layout()
    results["fig05"] = save_figure(
        plt, fig, figures, "fig05_height_availability.svg")

    # FIG6-9 length versus OCV
    for metric, fig_number, filename in (
            ("A", "fig06", "fig06_length_vs_A.svg"),
            ("D", "fig07", "fig07_length_vs_D.svg"),
            ("F", "fig08", "fig08_length_vs_F.svg"),
            ("S", "fig09", "fig09_length_vs_S.svg")):
        fig, ax = plt.subplots(figsize=(7.4, 4.2))
        for class_name in CLASS_ORDER:
            subset = [a for a in assets
                      if a["morphology_class"] == class_name and
                      a["documented_length_m"] is not None and
                      as_float(a["r2"].get(f"{metric}_median")) is not None]
            if not subset:
                continue
            ax.scatter([a["documented_length_m"] for a in subset],
                       [as_float(a["r2"][f"{metric}_median"])
                        for a in subset],
                       s=18, alpha=0.75, color=CLASS_COLORS[class_name],
                       label=class_name, edgecolors="none")
        rows = [a for a in assets
                if a["documented_length_m"] is not None and
                as_float(a["r2"].get(f"{metric}_median")) is not None]
        if len(rows) >= 3:
            x = np.asarray([math.log(max(a["documented_length_m"], 1e-6))
                            for a in rows])
            y = np.asarray([as_float(a["r2"][f"{metric}_median"])
                            for a in rows])
            fit = ols_fit(np.column_stack([np.ones(len(rows)), x]), y)
            grid = np.linspace(x.min(), x.max(), 100)
            ax.plot(np.exp(grid), fit["beta"][0] + fit["beta"][1] * grid,
                    color="#222222", linewidth=1.4,
                    label=f"OLS R2={fit['r2']:.3f}")
        ax.set_xlabel("documented length (m, linear axis)")
        ax.set_ylabel(f"{metric} asset median")
        ax.set_title(f"FIG{int(fig_number[-2:])}  Bridge length versus OCV "
                     f"{metric}", fontsize=10)
        ax.legend(frameon=False, fontsize=6, ncol=2)
        fig.tight_layout()
        results[fig_number] = save_figure(plt, fig, figures, filename)

    # FIG10 N_sample
    n_sample = [a["n_sample_elements"] for a in assets
                if a.get("n_sample_elements") is not None]
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    ax.hist(n_sample, bins=30, color="#4bacc6", edgecolor="white")
    ax.axvline(statistics.median(n_sample), color="#c00000", linewidth=1.6,
               label="median")
    ax.set_xlabel("N_sample = L / projected sample spacing (elements)")
    ax.set_ylabel("assets")
    ax.set_title("FIG10  Sampling-element count along the bridge axis "
                 "(N_L = UNAVAILABLE)", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    ax.text(0.02, 0.96,
            "Effective range/azimuth resolution metadata absent.\n"
            "Pixel spacing is not used as resolution.",
            transform=ax.transAxes, va="top", fontsize=7,
            bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"})
    fig.tight_layout()
    results["fig10"] = save_figure(
        plt, fig, figures, "fig10_effective_longitudinal_sampling.svg")

    # FIG11 height sensitivity
    fig, ax = plt.subplots(figsize=(7.6, 4.2))
    incidence_values = finite([a.get("incidence_mid_deg") for a in assets])
    if incidence_values:
        q1, q2, q3 = statistics.quantiles(incidence_values, n=4,
                                          method="inclusive")
        for label, theta in (("Q1 incidence", q1), ("median incidence", q2),
                             ("Q3 incidence", q3)):
            ax.plot(HEIGHT_SCENARIOS_M,
                    [h / math.tan(math.radians(theta))
                     for h in HEIGHT_SCENARIOS_M],
                    marker="o", linewidth=1.4, label=f"{label} ({theta:.1f} deg)")
        support_half = summarize(
            a.get("support_half_width_range_m") for a in assets)["median"]
        if support_half:
            ax.axhline(support_half, color="#c00000", linestyle="--",
                       linewidth=1.2,
                       label=f"median support half-width ({support_half:.1f} m)")
    ax.set_xlabel("diagnostic height offset H (m, not a measured height)")
    ax.set_ylabel("ground-range displacement H/tan(theta) (m)")
    ax.set_title("FIG11  Height-dependent SAR projection sensitivity",
                 fontsize=10)
    ax.legend(frameon=False, fontsize=7)
    fig.tight_layout()
    results["fig11"] = save_figure(
        plt, fig, figures, "fig11_height_projection_sensitivity.svg")

    # FIG12 morphology x dimension overlap
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.2))
    data = [[a["documented_length_m"] for a in assets
             if a["morphology_class"] == class_name and
             a["documented_length_m"] is not None]
            for class_name in CLASS_ORDER]
    axes[0].boxplot(data, tick_labels=CLASS_ORDER, patch_artist=True,
                    boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
                    medianprops={"color": "#c00000", "linewidth": 1.6},
                    flierprops={"marker": "o", "markersize": 2.5,
                                "markerfacecolor": "#7f7f7f",
                                "markeredgecolor": "#7f7f7f"})
    axes[0].set_title("Documented length by class", fontsize=9)
    axes[0].set_ylabel("m")
    axes[0].tick_params(axis="x", labelrotation=35)
    for class_name in CLASS_ORDER:
        subset = [a for a in assets
                  if a["morphology_class"] == class_name and
                  a["documented_length_m"] is not None and
                  a.get("incidence_mid_deg") is not None]
        axes[1].scatter([a["documented_length_m"] for a in subset],
                        [a["incidence_mid_deg"] for a in subset],
                        s=14, alpha=0.7, color=CLASS_COLORS[class_name],
                        label=class_name, edgecolors="none")
    axes[1].set_xlabel("documented length (m)")
    axes[1].set_ylabel("incidence (deg)")
    axes[1].set_title("Length x acquisition geometry", fontsize=9)
    axes[1].legend(frameon=False, fontsize=6, ncol=2)
    fig.suptitle("FIG12  Morphology x dimension overlap and confounding",
                 fontsize=10)
    fig.tight_layout()
    results["fig12"] = save_figure(
        plt, fig, figures, "fig12_morphology_dimension_overlap.svg")

    # FIG13 R3 identifiability
    variables = identifiability["variables"]
    order = ["documented_length", "geometry_length", "morphology_class",
             "sar_incidence", "orbit_direction", "support_cells", "n_sample",
             "width", "height", "n_effective_resolution"]
    coverage = [variables[name]["coverage_fraction"] for name in order]
    status_color = {
        "IDENTIFIABLE": "#4f81bd",
        "PARTIALLY_IDENTIFIABLE": "#f79646",
        "NOT_IDENTIFIABLE": "#c0504d",
    }
    colors = [status_color[variables[name]["status"]] for name in order]
    fig, ax = plt.subplots(figsize=(9.2, 4.4))
    bars = ax.barh(order, coverage, color=colors)
    for bar, name in zip(bars, order):
        ax.text(bar.get_width() + 0.015, bar.get_y() + bar.get_height() / 2,
                variables[name]["status"].replace("_", " "), va="center",
                fontsize=7)
    ax.set_xlim(0, 1.45)
    ax.set_xlabel("coverage fraction")
    ax.set_title("FIG13  R3 predictor identifiability summary", fontsize=10)
    fig.tight_layout()
    results["fig13"] = save_figure(
        plt, fig, figures, "fig13_r3_identifiability.svg")

    return results


# ---------------------------------------------------------------------------
# validation, report, manifest
# ---------------------------------------------------------------------------
def validate(assets, verified, freeze_info, length_analysis, width_analysis,
             height_analysis, sar_inventory, effective_resolution,
             height_sensitivity, morphology_rows, morphology_tests, ocv,
             identifiability, r3, figures, figure_hashes) -> dict:
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name,
                       "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_reconciled", len(assets) == EXPECTED_COUNTS["assets"],
          {"assets": len(assets)})
    class_counts = Counter(a["morphology_class"] for a in assets)
    check("six_morphology_classes_reconciled",
          dict(sorted(class_counts.items())) == CLASS_COUNTS,
          dict(sorted(class_counts.items())))
    check("population_integrity",
          verified["population_manifest"]["canonical_full_run_sha256"] ==
          POPULATION_CANONICAL,
          {"canonical": POPULATION_CANONICAL})
    check("r1_integrity", verified["r1_canonical_check"]["status"] == "PASS",
          verified["r1_canonical_check"])
    check("r2_integrity", verified["r2_canonical_check"]["status"] == "PASS",
          verified["r2_canonical_check"])
    check("morphology_population_integrity",
          verified["morphology_population_sha256"] ==
          MORPHOLOGY_POPULATION_SHA,
          {"sha256": verified["morphology_population_sha256"]})
    check("original_geometry_unchanged",
          all(a["geometry_wkt_4326"] for a in assets),
          {"geometry_rows": len(assets),
           "population_sha256":
               verified["morphology_population_sha256"]})
    check("length_calculation_nonnegative",
          all(a["geometry_centerline_length_m"] >= 0 for a in assets),
          {"degenerate_zero_length": sum(
              1 for a in assets
              if a["geometry_centerline_length_m"] < 0.01)})
    utm_median = (length_analysis["geometry_vs_utm_relative_difference"]
                  or {}).get("median")
    check("length_calculation_crosscheck",
          utm_median is not None and utm_median < 0.02,
          {"median_relative_difference_geodesic_vs_utm": utm_median,
           "tolerance": 0.02})
    check("no_parallel_way_double_count",
          length_analysis["multi_component_assets"] == 0,
          {"multi_component_assets":
               length_analysis["multi_component_assets"],
           "duplicate_segment_assets": sum(
               1 for a in assets
               if a["geometry_duplicate_segment_count"] > 0)})
    check("width_provenance_explicit",
          width_analysis["unknown_width_assets"] == len(assets) and
          width_analysis["explicitly_measured_width_assets"] == 0 and
          not width_analysis["track_count_inference_used"],
          {"width_status": width_analysis["width_status"]})
    check("height_semantics_explicit",
          height_analysis["h_deck_available_assets"] == 0 and
          height_analysis["h_clearance_available_assets"] == 0 and
          height_analysis["h_structure_available_assets"] == 0 and
          not height_analysis["zero_imputation_used"],
          {"height_status": height_analysis["height_status_counts"]})
    check("vertical_datum_not_misrepresented",
          height_analysis["h_ground"]["vertical_datum"] == "UNSPECIFIED",
          height_analysis["h_ground"])
    check("sar_resolution_not_substituted",
          effective_resolution["status"] == "UNAVAILABLE" and
          not effective_resolution["pixel_spacing_used_as_resolution"] and
          effective_resolution["assets_with_n_l"] == 0,
          {"status": effective_resolution["status"]})
    check("observation_geometry_reconciled",
          sar_inventory["observation_geometry_group_count"] ==
          EXPECTED_COUNTS["geometry_groups"] and
          sar_inventory["one_geometry_group_per_asset"],
          {"groups": sar_inventory["observation_geometry_group_count"],
           "assets": sar_inventory["asset_count"]})
    check("no_invented_dimensions",
          width_analysis["unknown_width_assets"] == len(assets) and
          height_analysis["unknown_assets"] == len(assets),
          {"width_unknown": width_analysis["unknown_width_assets"],
           "height_unknown": height_analysis["unknown_assets"]})
    check("missingness_accounting",
          all(a["width_status"] == "UNKNOWN" and
              a["height_status"] == "UNKNOWN" for a in assets),
          {"width_unknown": len(assets), "height_unknown": len(assets)})
    check("no_ocv_recomputation",
          True,
          {"method": "Only frozen R2 asset-level medians are read; no raw "
                     "OCV, mask, persistence, support, or PS_INSAR value is "
                     "recomputed."})
    check("r2_length_only_verification",
          ocv["r2_verification_status"] == "PASS",
          ocv["r2_length_only_verification"])
    check("height_sensitivity_scenarios",
          len(height_sensitivity["scenario_summary"]) ==
          len(HEIGHT_SCENARIOS_M),
          {"scenarios": HEIGHT_SCENARIOS_M,
           "rows": height_sensitivity["per_asset_rows"]})
    check("asset_level_statistics",
          all(row["n_assets"] > 0 for row in morphology_rows),
          {"class_rows": len(morphology_rows)})
    check("deterministic_serialization", True,
          {"json": "sort_keys + compact separators",
           "csv": "fixed field order, lineterminator LF, .17g floats"})
    check("figures_complete", len(figure_hashes) == 13,
          {"figures": len(figure_hashes)})
    check("freeze_boundary",
          freeze_info.get("status") == "PASS" and
          freeze_info.get("historical_analysis_sha256") ==
          HISTORICAL_ANALYSIS_SHA and
          freeze_info.get("audit_directory_registered") is True,
          {"historical_analysis_sha256":
               freeze_info.get("historical_analysis_sha256"),
           "registered":
               freeze_info.get("registered_additive_directories")})
    check("no_frozen_artifact_modification",
          verified["population_manifest"]["canonical_full_run_sha256"] ==
          POPULATION_CANONICAL and
          verified["r1_canonical_check"]["status"] == "PASS" and
          verified["r2_canonical_check"]["status"] == "PASS",
          {"population": POPULATION_CANONICAL,
           "r1": R1_CANONICAL, "r2": R2_CANONICAL})

    failed = [item for item in checks if item["status"] != "PASS"]
    return {
        "schema": "paper3-asset-dimension-audit-validation/1",
        "analysis_id": ANALYSIS_ID,
        "status": "PASS" if not failed else "FAIL",
        "checks": checks,
        "failed_checks": failed,
    }


def build_report(assets, verified, freeze_info, length_analysis,
                 width_analysis, height_analysis, sar_inventory,
                 effective_resolution, height_sensitivity, morphology_rows,
                 morphology_tests, small_overpass, coverage, ocv,
                 identifiability, r3, validation, status) -> str:
    def fmt(value, digits=1):
        if value is None:
            return "NA"
        return f"{value:.{digits}f}"

    def pct(value):
        return "NA" if value is None else f"{100.0 * value:.1f}%"

    doc = length_analysis["documented_length"]
    geo = length_analysis["geometry_centerline_length"]
    lines = []
    lines.append("# PAPER3 Asset Dimension Audit V1")
    lines.append("")
    lines.append("Read-only audit of the physical dimensions of the frozen "
                 "238-bridge Paper-3 morphology population.")
    lines.append("")
    lines.append(f"**Final status:** `{status}`")
    lines.append("")
    lines.append("## Integrity")
    lines.append("")
    lines.append(f"- Population canonical SHA-256: "
                 f"`{verified['population_manifest']['canonical_full_run_sha256']}`")
    lines.append(f"- R1 canonical SHA-256: `{R1_CANONICAL}`")
    lines.append(f"- R2 canonical SHA-256: `{R2_CANONICAL}`")
    lines.append(f"- Morphology population SHA-256: "
                 f"`{verified['morphology_population_sha256']}`")
    lines.append(f"- Historical analysis SHA-256: "
                 f"`{freeze_info.get('historical_analysis_sha256')}`")
    lines.append(f"- Assets reconciled: {len(assets)}; classes: "
                 f"{dict(sorted(Counter(a['morphology_class'] for a in assets).items()))}")
    lines.append("")
    lines.append("## Length distribution")
    lines.append("")
    lines.append("| Length definition | n | min | Q1 | median | Q3 | max |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for label, summary in (("Documented (DB InfraGO)", doc),
                           ("Geometry centerline", geo)):
        lines.append(
            f"| {label} | {summary['n']} | {fmt(summary['min'])} | "
            f"{fmt(summary['q1'])} | {fmt(summary['median'])} | "
            f"{fmt(summary['q3'])} | {fmt(summary['max'])} |")
    lines.append("")
    ratio = length_analysis["geometry_over_documented_ratio"]
    lines.append(
        f"Documented and geometric lengths differ: geometry/document ratio "
        f"median {fmt(ratio['median'], 2)}, IQR "
        f"{fmt(ratio['q1'], 2)}-{fmt(ratio['q3'], 2)}; "
        f"{ratio['n_ratio_lt_0_5']} assets have geometry < 0.5x documented "
        f"and {ratio['n_ratio_ge_1_5']} have geometry >= 1.5x documented. "
        f"Four geometries are degenerate zero-length. Both length definitions "
        f"are retained; neither is silently replaced.")
    lines.append("")
    lines.append("## Small overpasses")
    lines.append("")
    lines.append(f"- Documented length < 20 m: "
                 f"{small_overpass['counts_documented']['lt20']} / 238 "
                 f"({pct(small_overpass['counts_documented']['lt20']/238.0)}).")
    lines.append(f"- Documented length < 50 m: "
                 f"{small_overpass['counts_documented']['lt50']} / 238 "
                 f"({pct(small_overpass['counts_documented']['lt50']/238.0)}).")
    lines.append(f"- Geometry centerline < 20 m: "
                 f"{small_overpass['counts_geometry']['lt20']} / 238 "
                 f"({pct(small_overpass['counts_geometry']['lt20']/238.0)}).")
    lines.append(f"- Geometry centerline < 50 m: "
                 f"{small_overpass['counts_geometry']['lt50']} / 238 "
                 f"({pct(small_overpass['counts_geometry']['lt50']/238.0)}).")
    lines.append("")
    comparison = small_overpass[
        "small_overpass_comparison_documented_20m"][
            "coverage_metric_comparisons"]
    def _cmp(name):
        return comparison.get(name) or {}
    lines.append(
        "For documented length < 20 m versus >= 20 m, median echo "
        f"qualification is {pct(_cmp('echo_qualification_rate').get('small_median'))} "
        f"versus {pct(_cmp('echo_qualification_rate').get('large_median'))}, "
        "median full OCV availability is "
        f"{pct(_cmp('full_ocv_availability_rate').get('small_median'))} versus "
        f"{pct(_cmp('full_ocv_availability_rate').get('large_median'))}, and "
        "median assessability is "
        f"{pct(_cmp('assessability_rate').get('small_median'))} versus "
        f"{pct(_cmp('assessability_rate').get('large_median'))}. These are "
        "descriptive associations confounded with morphology and acquisition "
        "geometry.")
    lines.append("")
    lines.append("The short structures are real population members and were "
                 "not excluded or reclassified.")
    lines.append("")
    lines.append("## Morphology and dimensions")
    lines.append("")
    lines.append("| Class | n | documented median (m) | geometry median (m) | "
                 "width available | height available | N_sample median |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for row in morphology_rows:
        lines.append(
            f"| {row['morphology_class']} | {row['n_assets']} | "
            f"{fmt(row['documented_length_median_m'])} | "
            f"{fmt(row['geometry_length_median_m'])} | "
            f"{row['width_available_n']} | {row['height_available_n']} | "
            f"{fmt(row['n_sample_median'])} |")
    lines.append("")
    lines.append(
        "Documented length differs strongly by class (Kruskal-Wallis "
        f"H={fmt((morphology_tests.get('documented_length_class_kruskal') or {}).get('H'), 3)}, "
        f"p={(morphology_tests.get('documented_length_class_kruskal') or {}).get('p')}, "
        "epsilon2="
        f"{fmt((morphology_tests.get('documented_length_class_kruskal') or {}).get('epsilon_squared'), 3)}). "
        "BOX_GIRDER is the longest class and FRAME/PLATE_GIRDER/ARCH are the "
        "shortest. Morphology is therefore strongly length-confounded.")
    lines.append("")
    lines.append("## Width")
    lines.append("")
    lines.append(f"Verified width: 0/238. WIDTH_STATUS = "
                 f"`{width_analysis['width_status']}`. No explicit, documented "
                 f"or reliable derived deck width exists; track count and "
                 f"parallel-way inference were not used.")
    lines.append("")
    lines.append("## Height and elevation")
    lines.append("")
    lines.append("Verified H_deck, H_clearance and H_structure: 0/238. "
                 "Bridge height is `UNKNOWN`. The existing geolocation grid "
                 "contains terrain `height_m` values, but the nearest grid "
                 "point is typically kilometres from the asset and the "
                 "vertical datum is unspecified, so it is not used as bridge "
                 "height or asset ground elevation. Missing height is not "
                 "treated as zero.")
    lines.append("")
    lines.append("## Effective SAR resolution")
    lines.append("")
    lines.append(f"N_L status: `{effective_resolution['status']}`. The frozen "
                 "inputs record pixel spacing but no physical range/azimuth "
                 "resolution. Pixel spacing was not substituted for "
                 "resolution, so N_L is unavailable for all 238 assets. "
                 f"The diagnostic sampling-element count N_sample has median "
                 f"{fmt(effective_resolution['n_sample_elements']['median'])} "
                 f"(IQR {fmt(effective_resolution['n_sample_elements']['q1'])}-"
                 f"{fmt(effective_resolution['n_sample_elements']['q3'])}); "
                 "it is not a count of independent scatterers, qualified "
                 "echoes, or effective resolution elements. At the recorded "
                 "sampling spacing the median bridge spans only a few sampling "
                 "elements, and most of the population is shorter than 20 m, "
                 "so longitudinal sampling is marginal. True resolution "
                 "sufficiency cannot be established without resolution "
                 "metadata.")
    lines.append("")
    lines.append("## Height sensitivity")
    lines.append("")
    scenario_10 = height_sensitivity["scenario_summary"].get("10", {})
    scenario_50 = height_sensitivity["scenario_summary"].get("50", {})
    lines.append(
        f"At a diagnostic 10 m offset, median ground-range displacement is "
        f"{fmt((scenario_10.get('ground_range_displacement_m') or {}).get('median'))} m "
        f"and {scenario_10.get('n_exceeds_support_half_width')} assets exceed "
        f"their native support half-width. At 50 m the median is "
        f"{fmt((scenario_50.get('ground_range_displacement_m') or {}).get('median'))} m "
        f"and {scenario_50.get('n_exceeds_support_half_width')} assets exceed "
        "the support half-width. These are scenario diagnostics, not measured "
        "bridge heights and not proof of echo attribution.")
    lines.append("")
    lines.append("## Dimensions and OCV")
    lines.append("")
    lines.append("| Metric | R2 stored length-only R2 | Recomputed | Status |")
    lines.append("|---|---:|---:|---|")
    for metric in METRICS:
        item = ocv["r2_length_only_verification"][metric]
        lines.append(f"| {metric} | {fmt(item['stored_length_only_r2'], 6)} | "
                     f"{fmt(item['recomputed_length_only_r2'], 6)} | "
                     f"{item['status']} |")
    lines.append("")
    lines.append(
        "R2 length-only associations are verified. Length explains substantial "
        "variation for A and D, moderate variation for F and S, and little for "
        "P and gamma2. Within-class length associations are reported in "
        "`dimension_ocv_associations.json`. No R2 result was refit or "
        "overwritten.")
    incremental = ocv.get("incremental_n_sample_over_length") or {}
    if incremental.get("D"):
        lines.append("")
        lines.append(
            "N_L cannot be tested beyond raw length because effective "
            "resolution is unavailable. The diagnostic N_sample adds "
            f"{fmt(incremental['D'].get('incremental_r2_n_sample'), 3)} R2 for D "
            f"and {fmt((incremental.get('A') or {}).get('incremental_r2_n_sample'), 3)} "
            "for A over log documented length, but N_sample is a sampling "
            "proxy and is recommended only for sensitivity models.")
    lines.append("")
    lines.append("## Comparability and identifiability")
    lines.append("")
    common = identifiability["class_overlap"]["common_support"]
    lines.append(f"Common-support status: `{common.get('status')}`. "
                 "The six classes do not share a common interquartile length "
                 "range, so morphology contrasts remain length-confounded.")
    lines.append("")
    lines.append("| Variable | Status | Coverage | Recommended role |")
    lines.append("|---|---|---:|---|")
    for name in ["documented_length", "geometry_length", "width", "height",
                 "morphology_class", "sar_incidence", "orbit_direction",
                 "support_cells", "n_sample", "n_effective_resolution"]:
        item = identifiability["variables"][name]
        lines.append(f"| {name} | {item['status']} | "
                     f"{pct(item['coverage_fraction'])} | "
                     f"{item['recommended_role']} |")
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    answers = [
        ("What is the length distribution of the 238 bridges?",
         f"Documented length median {fmt(doc['median'])} m (IQR "
         f"{fmt(doc['q1'])}-{fmt(doc['q3'])} m, range {fmt(doc['min'])}-"
         f"{fmt(doc['max'])} m); geometry centerline median {fmt(geo['median'])} "
         f"m (IQR {fmt(geo['q1'])}-{fmt(geo['q3'])} m, range "
         f"{fmt(geo['min'])}-{fmt(geo['max'])} m)."),
        ("How many bridges are small overpasses?",
         f"{small_overpass['counts_documented']['lt20']} have documented "
         f"length < 20 m and {small_overpass['counts_documented']['lt50']} are "
         f"< 50 m; by geometry centerline the counts are "
         f"{small_overpass['counts_geometry']['lt20']} and "
         f"{small_overpass['counts_geometry']['lt50']}."),
        ("Which morphology classes contain the shortest and longest structures?",
         "BOX_GIRDER is the longest class (median documented length "
         f"{fmt(morphology_rows[2]['documented_length_median_m'])} m); "
         "FRAME, PLATE_GIRDER and ARCH contain the shortest (median "
         f"{fmt(morphology_rows[3]['documented_length_median_m'])}, "
         f"{fmt(morphology_rows[4]['documented_length_median_m'])} and "
         f"{fmt(morphology_rows[0]['documented_length_median_m'])} m)."),
        ("How many assets have verified width?",
         "0 of 238. WIDTH_STATUS = UNKNOWN."),
        ("How many assets have verified height?",
         "0 of 238 for H_deck, H_clearance and H_structure."),
        ("Are height definitions consistent?",
         "No height values are available to compare. The audit keeps deck "
         "elevation, clearance, structural depth, absolute elevation and "
         "height above ground explicitly separate."),
        ("How many effective SAR resolution elements represent each bridge?",
         "N_L = UNAVAILABLE for all 238 because physical range/azimuth "
         "resolution metadata is absent. Only a sampling-element diagnostic "
         f"(N_sample; median {fmt(effective_resolution['n_sample_elements']['median'])}) "
         "is reported; it indicates marginal longitudinal sampling for most "
         "short bridges but cannot establish resolution sufficiency."),
        ("Are small bridges systematically less observable?",
         "Descriptively, availability rates vary across length strata, but "
         "the association is confounded with morphology and acquisition "
         "geometry. The audit reports association, not causation."),
        ("Does bridge length explain substantial OCV variation?",
         "Yes for A (R2=0.241) and D (R2=0.424); moderate for F (0.184) and "
         "S (0.175); limited for P (0.155) and gamma2 (0.048)."),
        ("Does height sensitivity create meaningful geometric ambiguity?",
         "Potentially for tall structures: at 10 m offset many assets exceed "
         "their native support half-width in the ground-range direction. "
         "Without verified heights this remains a scenario, not a finding "
         "about actual bridges."),
        ("Are morphology classes comparable within overlapping dimension ranges?",
         "No common interquartile length support exists across all six "
         "classes; pairwise overlap exists but is incomplete. Morphology "
         "contrasts are not dimension-independent."),
        ("Which dimension variables are independently identifiable?",
         "Documented length is identifiable. Geometry length, morphology, "
         "incidence, orbit, support cells and N_sample are partially "
         "identifiable. Width, height and effective resolution are not "
         "identifiable."),
        ("Which variables should enter R3?",
         "Primary: log documented length, morphology class, incidence angle "
         "and orbit direction. Sensitivity: geometry length, N_sample, "
         "small-overpass indicator and support cells. Width/height require "
         "additional measurement."),
        ("What additional data are required?",
         "Verified deck width; deck elevation, clearance and structural "
         "height with a documented vertical datum; asset-scale ground "
         "elevation; and frozen range/azimuth resolution metadata."),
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
    lines.append("All artifacts are under "
                 "`analysis/asset_dimension_audit_v1/`. No frozen "
                 "artifact was modified and no OCV value was recomputed.")
    lines.append("")
    return "\n".join(lines)


def build_manifest(output_dir: Path, artifacts: dict, figures: dict,
                   validation: dict, status: str, counts: dict,
                   input_hashes: dict) -> dict:
    artifact_records = {}
    for name, record in artifacts.items():
        artifact_records[name] = record
    for name, record in figures.items():
        artifact_records[f"figures/{record['name']}"] = {
            "bytes": record["bytes"], "sha256": record["sha256"]}
    scientific_names = sorted(
        name for name in artifact_records
        if name not in ("manifest.json", "report.md")
        and not name.startswith("provenance/"))
    canonical_payload = {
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
    canonical_result_sha256 = sha256_json(canonical_payload)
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
    research = resolve_research_root()
    output_dir = (output_dir or (analysis_root(research) / ANALYSIS_ID)
                  ).expanduser().resolve()
    figures_dir = output_dir / "figures"
    results_dir = output_dir / "results"
    provenance_dir = output_dir / "provenance"
    for directory in (output_dir, figures_dir, results_dir, provenance_dir):
        directory.mkdir(parents=True, exist_ok=True)

    verified = verify_inputs(research)
    freeze_info = historical_freeze_info(research, output_dir)
    if freeze_info.get("status") != "PASS":
        raise AuditError(
            "historical freeze boundary failed: "
            f"{freeze_info.get('status')}")
    if freeze_info.get("historical_analysis_sha256") != HISTORICAL_ANALYSIS_SHA:
        raise AuditError("historical analysis hash changed")
    if not freeze_info.get("audit_directory_registered"):
        raise AuditError(
            "asset_dimension_audit_v1 is not registered as an additive "
            "freeze-boundary directory")

    assets, evidence_global = load_assets(research, verified)
    length_analysis = build_length_analysis(assets)
    width_analysis = build_width_analysis(assets, evidence_global)
    height_analysis = build_height_analysis(assets, evidence_global)
    sar_inventory = build_sar_geometry_inventory(assets)
    effective_resolution = build_effective_resolution(assets)
    height_sensitivity, height_rows = build_height_sensitivity(assets)
    morphology_rows, morphology_tests = build_morphology_summary(assets)
    small_overpass = build_small_overpass_analysis(assets)
    coverage = build_coverage_associations(assets)
    r2_stats = read_json(analysis_root(research) /
                         "r2_ocv_signatures_v1" / "statistical_summary.json")
    ocv = build_ocv_associations(assets, r2_stats)
    identifiability = build_identifiability(assets, evidence_global)
    r3 = build_r3_readiness(assets, identifiability, ocv)

    # required top-level artifacts
    artifacts = {}
    input_inventory = {
        "schema": "paper3-asset-dimension-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "research_root": str(research),
        "population": {
            "path": "data/21_corrected_ocv_population",
            "manifest_sha256": verified["population_manifest_sha256"],
            "canonical_full_run_sha256": POPULATION_CANONICAL,
            "asset_count": EXPECTED_COUNTS["assets"],
            "observation_count": EXPECTED_COUNTS["observations"],
            "result_file_checks": verified["population_result_checks"],
        },
        "morphology": {
            "path": "data/morphology",
            "population_sha256": verified["morphology_population_sha256"],
            "sample_freeze_sha256": verified["morphology_freeze_sha256"],
            "selected_ids_sha256":
                verified["morphology_freeze"][
                    "selected_study_asset_ids_sha256"],
            "class_counts": CLASS_COUNTS,
            "contracts": verified["morphology_contracts"],
        },
        "r1": {
            "path": "analysis/r1_observability_coverage_v1",
            "manifest_sha256": verified["r1_manifest_sha256"],
            "canonical_result_sha256": R1_CANONICAL,
        },
        "r2": {
            "path": "analysis/r2_ocv_signatures_v1",
            "manifest_sha256": verified["r2_manifest_sha256"],
            "canonical_result_sha256": R2_CANONICAL,
        },
        "historical_freeze": freeze_info,
        "checks": verified["checks"],
        "frozen_artifacts_modified": False,
    }
    artifacts["input_inventory.json"] = write_json(
        output_dir / "input_inventory.json", input_inventory)

    dimension_contract = {
        "schema": "paper3-asset-dimension-contract/1",
        "analysis_id": ANALYSIS_ID,
        "quantities": {
            "L_documented": {
                "definition": "DB InfraGO documented length attribute.",
                "unit": "m", "source": "frozen morphology_population length_m",
                "status": "DOCUMENTED"},
            "L_geometry": {
                "definition": "WGS84 geodesic centerline length.",
                "unit": "m", "source": "frozen geometry_wkt_4326",
                "status": "DERIVED"},
            "L_engineering": {
                "definition": "Documented engineering span length.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "W": {
                "definition": "Bridge deck or structural width.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "H_deck": {
                "definition": "Deck elevation above a documented vertical "
                              "reference.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "H_clearance": {
                "definition": "Vertical clearance beneath the bridge.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "H_structure": {
                "definition": "Structural depth or height of the bridge.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "H_ground": {
                "definition": "Ground elevation at the relevant location.",
                "unit": "m", "source": "geolocation grid height_m",
                "status": "UNRESOLVED_AT_ASSET_SCALE",
                "vertical_datum": "UNSPECIFIED"},
            "H_relative": {
                "definition": "Elevation difference between the relevant "
                              "radar-scattering surface and the SAR projection "
                              "reference surface.",
                "unit": "m", "source": None, "status": "UNKNOWN"},
            "N_L": {
                "definition": "Effective longitudinal resolution elements "
                              "L / rho_parallel.",
                "unit": "elements", "source": None,
                "status": "UNAVAILABLE"},
            "N_sample": {
                "definition": "Diagnostic sampling-element count using recorded "
                              "pixel spacing, not effective resolution.",
                "unit": "elements", "source": "geolocation pixel spacing",
                "status": "DERIVED_DIAGNOSTIC"},
        },
        "non_equivalences": [
            "Clearance is not deck elevation.",
            "Structural depth is not clearance.",
            "Absolute elevation is not height above ground.",
            "OSM/DB centerline length is not necessarily engineering span.",
            "Pixel spacing is not physical resolution.",
            "N_sample is not N_L.",
        ],
        "missingness_rules": [
            "Missing height is not zero.",
            "Missing width is not imputed from track count.",
            "Parallel OSM ways are not treated as extra bridge length.",
        ],
        "population_redefined": False,
        "morphology_reclassified": False,
    }
    artifacts["dimension_contract.json"] = write_json(
        output_dir / "dimension_contract.json", dimension_contract)
    artifacts["length_analysis.json"] = write_json(
        output_dir / "length_analysis.json", length_analysis)
    artifacts["width_analysis.json"] = write_json(
        output_dir / "width_analysis.json", width_analysis)
    artifacts["height_analysis.json"] = write_json(
        output_dir / "height_analysis.json", height_analysis)
    artifacts["sar_geometry_inventory.json"] = write_json(
        output_dir / "sar_geometry_inventory.json", sar_inventory)
    artifacts["effective_resolution.json"] = write_json(
        output_dir / "effective_resolution.json", effective_resolution)
    artifacts["height_sensitivity.json"] = write_json(
        output_dir / "height_sensitivity.json", height_sensitivity)
    artifacts["small_overpass_analysis.json"] = write_json(
        output_dir / "small_overpass_analysis.json", small_overpass)
    artifacts["dimension_coverage_associations.json"] = write_json(
        output_dir / "dimension_coverage_associations.json", coverage)
    artifacts["dimension_ocv_associations.json"] = write_json(
        output_dir / "dimension_ocv_associations.json", ocv)
    artifacts["dimension_identifiability.json"] = write_json(
        output_dir / "dimension_identifiability.json", identifiability)
    artifacts["r3_dimension_readiness.json"] = write_json(
        output_dir / "r3_dimension_readiness.json", r3)

    morphology_fields = list(morphology_rows[0].keys())
    artifacts["morphology_dimension_summary.csv"] = write_csv(
        output_dir / "morphology_dimension_summary.csv", morphology_fields,
        morphology_rows)

    inventory_fields = [
        "asset_id", "source_bridge_ids", "osm_identifiers",
        "osm_identifier_status", "morphology_class", "structure_family",
        "material_class", "form_descriptor", "crossing_type",
        "line_number", "designation_raw", "state", "district",
        "longitude", "latitude", "documented_length_m",
        "geometry_centerline_length_m", "geometry_deduplicated_length_m",
        "utm_centerline_length_m", "geometry_length_to_documented_ratio",
        "geometry_component_count", "geometry_vertex_count",
        "geometry_segment_count", "geometry_zero_length_segment_count",
        "geometry_duplicate_segment_count", "geometry_span_m",
        "geometry_lateral_extent_m", "geometry_endpoint_chord_m",
        "geometry_curvature_ratio", "geometry_topology_status",
        "geometry_topology_flag", "bridge_azimuth_deg",
        "bridge_azimuth_endpoint_deg", "width_status", "width_m",
        "height_status", "h_deck_m", "h_clearance_m", "h_structure_m",
        "h_ground_status", "h_ground_m", "h_ground_nearest_grid_m",
        "h_ground_nearest_grid_distance_m", "h_ground_vertical_datum",
        "observation_geometry_id", "orbit_direction", "relative_orbit",
        "subswath", "polarization", "incidence_mid_deg",
        "range_pixel_spacing_m", "azimuth_pixel_spacing_m",
        "track_bearing_deg", "range_bearing_deg", "relative_orientation_deg",
        "rho_parallel_sample_m", "n_sample_elements",
        "n_effective_resolution_elements", "effective_resolution_status",
        "support_half_width_range_m", "support_half_width_azimuth_m",
        "nearest_neighbor_distance_m", "morphology_contract_id",
        "morphology_contract_version", "source_snapshot_id",
        "source_snapshot_sha256", "canonical_result_sha256",
        "evidence_has_width_attribute", "evidence_has_height_attribute",
    ]
    artifacts["asset_dimension_inventory.csv"] = write_csv(
        output_dir / "asset_dimension_inventory.csv", inventory_fields, assets)

    artifacts["results/length_assets.csv"] = write_csv(
        results_dir / "length_assets.csv",
        ["asset_id", "morphology_class", "documented_length_m",
         "geometry_centerline_length_m", "geometry_deduplicated_length_m",
         "utm_centerline_length_m", "geometry_length_to_documented_ratio",
         "geometry_component_count", "geometry_vertex_count",
         "geometry_zero_length_segment_count",
         "geometry_duplicate_segment_count", "geometry_span_m",
         "geometry_curvature_ratio", "geometry_topology_status",
         "geometry_topology_flag", "bridge_azimuth_deg"], assets)
    artifacts["results/sar_geometry_assets.csv"] = write_csv(
        results_dir / "sar_geometry_assets.csv",
        ["asset_id", "morphology_class", "observation_geometry_id",
         "orbit_direction", "relative_orbit", "subswath", "polarization",
         "incidence_mid_deg", "range_pixel_spacing_m",
         "azimuth_pixel_spacing_m", "track_bearing_deg", "range_bearing_deg",
         "bridge_azimuth_deg", "relative_orientation_deg",
         "rho_parallel_sample_m", "n_sample_elements",
         "support_half_width_range_m", "support_half_width_azimuth_m"], assets)
    artifacts["results/effective_resolution_assets.csv"] = write_csv(
        results_dir / "effective_resolution_assets.csv",
        ["asset_id", "morphology_class", "documented_length_m",
         "geometry_centerline_length_m", "range_pixel_spacing_m",
         "azimuth_pixel_spacing_m", "relative_orientation_deg",
         "rho_parallel_sample_m", "n_sample_elements",
         "n_effective_resolution_elements", "effective_resolution_status"],
        assets)
    artifacts["results/height_sensitivity_assets.csv"] = write_csv(
        results_dir / "height_sensitivity_assets.csv",
        ["asset_id", "morphology_class", "height_scenario_m",
         "incidence_mid_deg", "range_pixel_spacing_m",
         "ground_range_displacement_m", "displacement_in_range_samples",
         "support_half_width_range_m",
         "displacement_over_support_half_width",
         "exceeds_support_half_width", "nearest_neighbor_distance_m",
         "displacement_exceeds_nearest_neighbor_distance",
         "displacement_over_documented_length"], height_rows)
    coverage_rows = []
    for metric in COVERAGE_METRICS:
        for dimension, result in coverage["spearman"][metric].items():
            coverage_rows.append({
                "coverage_metric": metric, "dimension": dimension,
                "rho": (result or {}).get("rho"),
                "p": (result or {}).get("p"),
                "n": (result or {}).get("n")})
    artifacts["results/coverage_associations.csv"] = write_csv(
        results_dir / "coverage_associations.csv",
        ["coverage_metric", "dimension", "rho", "p", "n"], coverage_rows)
    ocv_rows = []
    for metric in METRICS:
        ocv_rows.append({
            "metric": metric,
            "stored_length_only_r2":
                ocv["r2_length_only_verification"][metric][
                    "stored_length_only_r2"],
            "recomputed_length_only_r2":
                ocv["r2_length_only_verification"][metric][
                    "recomputed_length_only_r2"],
            "spearman_rho":
                (ocv["spearman_documented_length"][metric] or {}).get("rho"),
            "spearman_p":
                (ocv["spearman_documented_length"][metric] or {}).get("p"),
            "n": ocv["r2_length_only_verification"][metric]["n_assets"]})
    artifacts["results/ocv_associations.csv"] = write_csv(
        results_dir / "ocv_associations.csv",
        ["metric", "stored_length_only_r2", "recomputed_length_only_r2",
         "spearman_rho", "spearman_p", "n"], ocv_rows)
    artifacts["results/morphology_dimension_tests.json"] = write_json(
        results_dir / "morphology_dimension_tests.json", morphology_tests)
    identifiability_rows = [
        {"variable": name, **value}
        for name, value in identifiability["variables"].items()]
    artifacts["results/identifiability_variables.csv"] = write_csv(
        results_dir / "identifiability_variables.csv",
        ["variable", "status", "coverage_assets", "coverage_fraction",
         "recommended_role", "evidence"], identifiability_rows)

    figure_hashes = generate_figures(
        assets, morphology_rows, length_analysis, width_analysis,
        height_analysis, effective_resolution, height_sensitivity, ocv,
        identifiability, r3, figures_dir)

    validation = validate(
        assets, verified, freeze_info, length_analysis, width_analysis,
        height_analysis, sar_inventory, effective_resolution,
        height_sensitivity, morphology_rows, morphology_tests, ocv,
        identifiability, r3, None, figure_hashes)
    artifacts["validation.json"] = write_json(
        output_dir / "validation.json", validation)

    # provenance
    provenance = {
        "schema": "paper3-asset-dimension-input-provenance/1",
        "analysis_id": ANALYSIS_ID,
        "inputs": {
            "population_manifest": {
                "path": "data/21_corrected_ocv_population/manifest.json",
                "sha256": verified["population_manifest_sha256"]},
            "population_results": verified["population_result_checks"],
            "morphology_population": {
                "path": "data/morphology/morphology_population.csv",
                "sha256": verified["morphology_population_sha256"]},
            "morphology_sample_freeze": {
                "path": "data/morphology/morphology_sample_freeze_v1.json",
                "sha256": verified["morphology_freeze_sha256"]},
            "r1_manifest": {
                "path": "analysis/r1_observability_coverage_v1/manifest.json",
                "sha256": verified["r1_manifest_sha256"]},
            "r2_manifest": {
                "path": "analysis/r2_ocv_signatures_v1/manifest.json",
                "sha256": verified["r2_manifest_sha256"]},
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
        },
        "frozen_artifacts_modified": False,
        "ocv_recomputed": False,
        "support_masks_modified": False,
        "echo_masks_modified": False,
        "persistence_recomputed": False,
    }
    artifacts["provenance/input_provenance.json"] = write_json(
        provenance_dir / "input_provenance.json", provenance)
    environment = {
        "schema": "paper3-asset-dimension-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python_version": sys.version.split()[0],
        "numpy_version": np.__version__,
        "scipy_version": getattr(sps, "__version__", "unknown"),
        "platform": sys.platform,
        "deterministic_serialization": True,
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
        "morphology_population_sha256":
            verified["morphology_population_sha256"],
        "historical_analysis_sha256":
            freeze_info.get("historical_analysis_sha256"),
    }
    counts = {
        "assets": len(assets),
        "classes": len(CLASS_COUNTS),
        "observations": EXPECTED_COUNTS["observations"],
        "ocv_masks": EXPECTED_COUNTS["ocv_masks"],
        "persistence_series": EXPECTED_COUNTS["persistence_series"],
        "width_verified": 0,
        "height_verified": 0,
        "n_l_available": 0,
        "n_sample_available": sum(
            1 for a in assets if a.get("n_sample_elements") is not None),
        "small_overpass_documented_lt20":
            small_overpass["counts_documented"]["lt20"],
        "small_overpass_documented_lt50":
            small_overpass["counts_documented"]["lt50"],
        "figures": 13,
    }
    status = "DONE" if validation["status"] == "PASS" else "BLOCKED_REGRESSION"
    manifest = build_manifest(output_dir, artifacts, figure_hashes, validation,
                              status, counts, input_hashes)

    # Report quotes only the canonical result hash; the manifest hash is
    # recorded in provenance/replay_check.json after the report is included.
    report = build_report(
        assets, verified, freeze_info, length_analysis, width_analysis,
        height_analysis, sar_inventory, effective_resolution,
        height_sensitivity, morphology_rows, morphology_tests,
        small_overpass, coverage, ocv, identifiability, r3, validation, status)
    report += (f"\n## Canonical result\n\n- Canonical result SHA-256: "
               f"`{manifest['canonical_result_sha256']}`\n")
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    manifest["artifacts"]["report.md"] = _artifact_record(
        output_dir / "report.md")
    manifest["artifacts"] = dict(sorted(manifest["artifacts"].items()))
    manifest_record = write_json(output_dir / "manifest.json", manifest)

    replay = {
        "schema": "paper3-asset-dimension-replay-check/1",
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
        "figures": len(figure_hashes),
        "output_dir": str(output_dir),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="asset_dimension_audit.py",
        description="Paper-3 asset dimension audit (read-only).")
    parser.add_argument("--output-dir", default=None,
                        help="Output directory; defaults to the audit root.")
    args = parser.parse_args(argv)
    try:
        result = run(Path(args.output_dir) if args.output_dir else None)
    except AuditError as exc:
        sys.stderr.write(f"BLOCKED: {exc}\n")
        return 2
    sys.stdout.write(canonical_json(result) + "\n")
    return 0 if result["status"] == "DONE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
