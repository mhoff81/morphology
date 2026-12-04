#!/usr/bin/env python3
"""Paper-3 R2 morphology OCV signature analysis.

Read-only analysis of the frozen 238-bridge corrected OCV population.  All
metric semantics are taken from the frozen ERLKING OCV V2 contracts; no OCV
value is recomputed and no frozen artifact is modified.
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

_ANALYSIS_DIR = Path(__file__).resolve().parents[2]
if str(_ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(_ANALYSIS_DIR))
from analysis_paths import analysis_root  # noqa: E402

import numpy as np
from scipy import stats as sps
from scipy.spatial.distance import cdist

ANALYSIS_ID = "r2_ocv_signatures_v1"
SCHEMA = "paper3-r2-ocv-signatures/1"
MANIFEST_SCHEMA = "paper3-r2-ocv-signatures-manifest/1"
POPULATION_CANONICAL = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
R1_CANONICAL = (
    "90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2")
CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
METRICS = ["A", "D", "F", "S", "P", "gamma2"]
SPATIAL_METRICS = ["A", "D", "F", "S", "gamma2"]
COMPLETE_METRICS = ["A", "D", "F", "S", "P", "gamma2"]
EXPECTED_COUNTS = {
    "assets": 238,
    "observations": 25887,
    "ocv_masks": 16772,
    "persistence_series": 186,
    "population_b_observations": 6832,
    "population_c_observations": 3558,
    "complete_case_assets": 186,
}
CLASS_COUNTS = {"ARCH": 50, "BEAM": 16, "BOX_GIRDER": 22,
                "FRAME": 50, "PLATE_GIRDER": 50, "TRUSS": 50}
R1_REFERENCE = {
    "cramers_v_direction": 0.325,
    "length_epsilon_squared": 0.502,
    "incidence_assessability_spearman": -0.306,
}
BOOTSTRAP_REPLICATES = 2000
PERMUTATION_REPLICATES = 2000


class R2Error(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# deterministic primitives
# ---------------------------------------------------------------------------
def jsonable(value):
    if isinstance(value, dict):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if isinstance(value, np.generic):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def canonical_json(value) -> str:
    return json.dumps(jsonable(value), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(jsonable(value), indent=2, sort_keys=True,
                               ensure_ascii=True) + "\n", encoding="utf-8")


def _display(value) -> str:
    if value is None:
        return "UNAVAILABLE"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return "UNAVAILABLE"
        return format(value, ".6f")
    return str(value)


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames,
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _display(row.get(key))
                             for key in fieldnames})


def finite(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return math.isfinite(number)


def summarize(values) -> dict:
    values = [float(v) for v in values if v is not None and finite(v)]
    if not values:
        return {"n": 0, "median": None, "mean": None, "sd": None,
                "q1": None, "q3": None, "iqr": None, "mad": None,
                "min": None, "max": None}
    array = np.asarray(values, dtype=float)
    q1, median, q3 = np.percentile(array, [25, 50, 75], method="linear")
    mad = float(np.median(np.abs(array - median)))
    return {
        "n": len(values),
        "median": float(median),
        "mean": float(np.mean(array)),
        "sd": float(np.std(array, ddof=1)) if len(values) > 1 else 0.0,
        "q1": float(q1), "q3": float(q3), "iqr": float(q3 - q1),
        "mad": mad, "min": float(np.min(array)), "max": float(np.max(array)),
    }


def bootstrap_median_diff(left, right, seed_material: str,
                          replicates: int = BOOTSTRAP_REPLICATES) -> dict:
    left = [float(v) for v in left if v is not None and finite(v)]
    right = [float(v) for v in right if v is not None and finite(v)]
    if len(left) < 2 or len(right) < 2:
        return {"difference": None, "low": None, "high": None}
    seed = int(hashlib.sha256(seed_material.encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    values = []
    for _ in range(replicates):
        la = [left[rng.randrange(len(left))] for _ in range(len(left))]
        rb = [right[rng.randrange(len(right))] for _ in range(len(right))]
        values.append(statistics.median(la) - statistics.median(rb))
    values.sort()
    return {
        "difference": statistics.median(left) - statistics.median(right),
        "low": values[int(0.025 * (replicates - 1))],
        "high": values[int(0.975 * (replicates - 1))],
        "replicates": replicates,
    }


def cliffs_delta(left, right) -> float | None:
    left = [float(v) for v in left if v is not None and finite(v)]
    right = [float(v) for v in right if v is not None and finite(v)]
    if not left or not right:
        return None
    greater = sum(1 for a in left for b in right if a > b)
    less = sum(1 for a in left for b in right if a < b)
    return (greater - less) / (len(left) * len(right))


def kruskal(groups: dict[str, list[float]]) -> dict | None:
    cleaned = {key: [float(v) for v in values
                     if v is not None and finite(v)]
               for key, values in groups.items()}
    cleaned = {key: values for key, values in cleaned.items()
               if len(values) >= 1}
    if len(cleaned) < 2:
        return None
    try:
        h, p = sps.kruskal(*cleaned.values())
    except ValueError:
        return None
    n = sum(len(values) for values in cleaned.values())
    k = len(cleaned)
    epsilon = (h - k + 1) / (n - k) if n > k else None
    return {"H": float(h), "p": float(p), "df": k - 1, "k": k, "n": n,
            "epsilon_squared": None if epsilon is None else float(epsilon),
            "groups": {key: len(values) for key, values in cleaned.items()}}


# ---------------------------------------------------------------------------
# input verification
# ---------------------------------------------------------------------------
def resolve_roots(args) -> dict:
    research = Path(args.research_root).expanduser().resolve()
    return {
        "research_root": research,
        "population_root": research / "data" / "21_corrected_ocv_population",
        "morphology_root": research / "data" / "morphology",
        "r1_root": analysis_root(research) /
                  "r1_observability_coverage_v1",
        "platform_root": Path(args.platform_root).expanduser().resolve(),
        "output_root": Path(args.output_dir).expanduser().resolve(),
    }


def verify_population(population: Path) -> dict:
    manifest_path = population / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    body = {key: value for key, value in manifest.items()
            if key != "canonical_full_run_sha256"}
    recomputed = sha256_json(body)
    if recomputed != manifest.get("canonical_full_run_sha256"):
        raise R2Error("population manifest canonical hash mismatch")
    if recomputed != POPULATION_CANONICAL:
        raise R2Error("population canonical hash differs from expected")
    if manifest.get("status") != "FROZEN":
        raise R2Error("population status is not FROZEN")
    counts = manifest.get("counts", {})
    for key in ("assets", "observations", "ocv_masks", "persistence_series"):
        expected = EXPECTED_COUNTS[key]
        if counts.get(key) != expected:
            raise R2Error(f"population count {key} mismatch")
    result_checks = []
    for record in manifest.get("result_file_hashes", []):
        path = population / record["path"]
        if not path.is_file() or file_sha256(path) != record["sha256"]:
            raise R2Error(f"frozen result hash mismatch: {record['path']}")
        result_checks.append({"path": record["path"],
                              "sha256": record["sha256"],
                              "bytes": record["bytes"], "status": "PASS"})
    return {"manifest": manifest, "manifest_sha256": file_sha256(manifest_path),
            "canonical_full_run_sha256": recomputed, "counts": counts,
            "result_files": result_checks}


def verify_r1(r1_root: Path) -> dict:
    manifest_path = r1_root / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    body = {key: value for key, value in manifest.items()
            if key not in ("canonical_result_sha256", "manifest_sha256",
                           "paths")}
    recomputed = sha256_json(body)
    if recomputed != manifest.get("canonical_result_sha256"):
        raise R2Error("R1 canonical hash mismatch")
    if recomputed != R1_CANONICAL:
        raise R2Error("R1 canonical hash differs from expected")
    manifest_body = {key: value for key, value in manifest.items()
                     if key not in ("manifest_sha256", "paths")}
    if sha256_json(manifest_body) != manifest.get("manifest_sha256"):
        raise R2Error("R1 manifest hash mismatch")
    mismatches = []
    for name, record in (manifest.get("artifacts") or {}).items():
        path = r1_root / name
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            mismatches.append(name)
    for _key, record in (manifest.get("figures") or {}).items():
        path = r1_root / "figures" / record.get("name", "")
        if not path.is_file() or path.stat().st_size != record.get("bytes") \
                or file_sha256(path) != record.get("sha256"):
            mismatches.append("figures/" + record.get("name", ""))
    validation = json.loads((r1_root / "validation.json").read_text())
    if mismatches or validation.get("status") != "PASS":
        raise R2Error(f"R1 integrity failure: {mismatches[:3]}")
    return {"manifest": manifest, "manifest_sha256": file_sha256(manifest_path),
            "canonical_result_sha256": recomputed,
            "artifacts_checked": len(manifest.get("artifacts") or {}),
            "figures_checked": len(manifest.get("figures") or {}),
            "validation_status": validation.get("status"),
            "status": "PASS"}


def verify_r1_reference(r1_root: Path) -> dict:
    geometry = json.loads(
        (r1_root / "geometry_stratification.json").read_text(encoding="utf-8"))
    actual = {
        "cramers_v_direction": geometry["direction_test"]["cramers_v"],
        "length_epsilon_squared": geometry["length_test"]["epsilon_squared"],
        "incidence_assessability_spearman":
            geometry["spearman_incidence_vs_assessability"]["rho"],
    }
    differences = {key: abs(actual[key] - R1_REFERENCE[key])
                   for key in R1_REFERENCE}
    status = "PASS" if all(value <= 0.01 for value in differences.values()) \
        else "FAIL"
    if status != "PASS":
        raise R2Error(f"R1 reference findings differ: {differences}")
    return {"expected": R1_REFERENCE, "actual": actual,
            "absolute_differences": differences, "status": status}


def contract_sources(platform: Path) -> dict:
    files = {
        "ocv_v2_contracts": platform / "contracts" / "evidence" / "ocv_v2.go",
        "ocv_v1_contracts": platform / "contracts" / "evidence" / "ocv.go",
        "metric_computation":
            platform / "internal" / "evidence" / "ocv" / "profile" /
            "metrics.go",
        "persistence_computation":
            platform / "internal" / "evidence" / "ocv" / "profile" /
            "persistence.go",
        "gamma2_computation":
            platform / "internal" / "evidence" / "ocv" / "coherence.go",
        "mask_profile":
            platform / "internal" / "evidence" / "ocv" / "profile" /
            "peakmedian.go",
        "ocv_v2_freeze": platform / "contracts" / "evidence" /
                         "OCV_V2_FREEZE.md",
        "ocv_v2_semantic_migration": platform / "contracts" / "evidence" /
                                     "OCV_V2_SEMANTIC_MIGRATION.md",
        "ocv_v2_product_freeze": platform / "contracts" / "evidence" /
                                 "OCV_V2_PRODUCT_FREEZE.md",
    }
    result = {}
    for name, path in files.items():
        if not path.is_file():
            raise R2Error(f"authoritative contract source missing: {path}")
        result[name] = {"path": str(path), "sha256": file_sha256(path)}
    return result


# ---------------------------------------------------------------------------
# load analysis data
# ---------------------------------------------------------------------------
def load_morphology(r1_root: Path, morphology_root: Path) -> dict:
    mapping_data = json.loads(
        (r1_root / "morphology_mapping.json").read_text(encoding="utf-8"))
    freeze = json.loads(
        (morphology_root / "morphology_sample_freeze_v1.json").read_text(
            encoding="utf-8"))
    mapping = {asset["asset_id"]: asset
               for asset in mapping_data["assets"]}
    if len(mapping) != 238:
        raise R2Error("morphology mapping does not contain 238 assets")
    counts = Counter(asset["structure_class"] for asset in mapping.values())
    if dict(counts) != CLASS_COUNTS:
        raise R2Error(f"morphology class counts differ: {dict(counts)}")
    if mapping_data.get("class_counts") != CLASS_COUNTS:
        raise R2Error("R1 morphology class counts differ from expected")
    return {
        "mapping": mapping,
        "class_counts": dict(counts),
        "taxonomy_definitions": mapping_data.get("taxonomy_definitions"),
        "taxonomy_contract": mapping_data.get("taxonomy_contract"),
        "sampling_contract": mapping_data.get("sampling_contract"),
        "selected_ids_sha256": mapping_data.get("selected_ids_sha256"),
        "sample_freeze_sha256": file_sha256(
            morphology_root / "morphology_sample_freeze_v1.json"),
        "population_sha256": file_sha256(
            morphology_root / "morphology_population.csv"),
        "freeze": freeze,
    }


def load_r1_tables(r1_root: Path) -> dict:
    def read(name):
        with open(r1_root / name, newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))
    observations = read("observation_coverage.csv")
    by_key = {row["observation_key"]: row for row in observations}
    geometry = {row["asset_id"]: row
                for row in read("asset_geometry_coverage.csv")}
    assets = {row["asset_id"]: row for row in read("asset_coverage.csv")}
    if len(observations) != 25887 or len(by_key) != 25887:
        raise R2Error("R1 observation table does not reconcile to 25887")
    return {"observations": observations, "by_key": by_key,
            "geometry": geometry, "assets": assets}


def load_metric_presence(population: Path) -> dict:
    presence = {}
    for path in (population / "observations").glob("*.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        presence[data["CanonicalSHA256"]] = {
            "status": data.get("Status"),
            "present": {metric.lower() if metric == "Gamma2" else metric:
                        bool(data.get(metric, {}).get("Present"))
                        for metric in ("A", "D", "F", "S", "P", "Gamma2")},
        }
    if len(presence) != 16772:
        raise R2Error("observation presence table does not contain 16772")
    return presence


def load_records(population: Path, r1: dict, mapping: dict,
                 presence: dict) -> tuple[list[dict], list[dict], dict]:
    rows = []
    with open(population / "results" / "corrected_ocv_acquisitions.csv",
              newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) != 25887:
        raise R2Error("population acquisitions do not reconcile to 25887")
    records_b = []
    records_c = []
    metric_presence_counts = Counter()
    for row in rows:
        status = row["OCV_status"]
        if status not in ("AVAILABLE", "PARTIALLY_AVAILABLE"):
            continue
        key = (row["AssetID"], row["ObservationGeometryID"],
               row["AcquisitionID"])
        observation_key = "|".join(key)
        r1_row = r1["by_key"].get(observation_key)
        if r1_row is None:
            raise R2Error(f"R1 observation missing: {observation_key}")
        expected_status = ("AVAILABLE" if status == "AVAILABLE"
                           else "PARTIALLY_AVAILABLE")
        if r1_row["ocv_status"] != expected_status:
            raise R2Error(f"R1/OCV status mismatch: {observation_key}")
        flags = presence.get(row["OCV_sha256"])
        if flags is None:
            raise R2Error(f"observation presence missing: {observation_key}")
        metrics = {
            "A": int(float(row["A"])),
            "D": float(row["D"]),
            "F": int(float(row["F"])),
            "S": float(row["S"]),
            "gamma2": float(row["Gamma2"]),
        }
        if flags["present"]["P"]:
            metrics["P"] = float(row["P"])
        else:
            metrics["P"] = None
        for metric, value in metrics.items():
            if flags["present"][metric] and value is None:
                raise R2Error(f"{metric} flagged present but missing: {key}")
            if not flags["present"][metric] and value is not None:
                raise R2Error(f"{metric} flagged absent but present: {key}")
        asset = mapping[row["AssetID"]]
        geometry = r1["geometry"][row["AssetID"]]
        record = {
            "asset_id": row["AssetID"],
            "morphology_class": asset["structure_class"],
            "observation_key": observation_key,
            "observation_geometry_id": row["ObservationGeometryID"],
            "acquisition_id": row["AcquisitionID"],
            "orbit_direction": geometry["orbit_direction"],
            "relative_orbit": int(geometry["relative_orbit"]),
            "subswath": geometry["subswath"],
            "incidence_mid_deg": float(geometry["incidence_mid_deg"]),
            "support_cells": float(r1_row["support_cell_count"]),
            "bridge_length_m": float(asset["length_m"]),
            "bridge_azimuth_deg": float(asset["bridge_azimuth_deg"]),
            "full_ocv": status == "AVAILABLE",
            "metrics": metrics,
            "persistence_set": row["persistence_contributing_set_sha256"],
        }
        for metric in METRICS:
            metric_presence_counts[(metric, status,
                                    bool(flags["present"][metric]))] += 1
        if not all(finite(metrics[m]) for m in SPATIAL_METRICS):
            raise R2Error(f"non-finite spatial metric: {observation_key}")
        if not (2 <= metrics["A"] <= 10**6):
            raise R2Error(f"A out of range: {observation_key}")
        if not (1 <= metrics["F"] <= 10**6):
            raise R2Error(f"F out of range: {observation_key}")
        if not (-1e-9 <= metrics["D"] <= 1 + 1e-9):
            raise R2Error(f"D out of range: {observation_key}")
        if metrics["S"] < -1e-9:
            raise R2Error(f"S out of range: {observation_key}")
        if metrics["gamma2"] > 1 + 1e-9:
            raise R2Error(f"gamma2 out of range: {observation_key}")
        if metrics["P"] is not None and not (-1e-9 <= metrics["P"] <= 1 + 1e-9):
            raise R2Error(f"P out of range: {observation_key}")
        records_b.append(record)
        if status == "AVAILABLE":
            records_c.append(record)
    if len(records_b) != EXPECTED_COUNTS["population_b_observations"]:
        raise R2Error(f"Population B count mismatch: {len(records_b)}")
    if len(records_c) != EXPECTED_COUNTS["population_c_observations"]:
        raise R2Error(f"Population C count mismatch: {len(records_c)}")
    return records_b, records_c, {"presence_counts": {
        "|".join(map(str, key)): value
        for key, value in sorted(metric_presence_counts.items())}}


# ---------------------------------------------------------------------------
# asset-level aggregation
# ---------------------------------------------------------------------------
def mad(values) -> float | None:
    values = [float(v) for v in values if v is not None and finite(v)]
    if not values:
        return None
    median = statistics.median(values)
    return statistics.median([abs(v - median) for v in values])


def build_asset_rows(records_b, records_c, mapping, r1_assets=None) -> list[dict]:
    by_b = defaultdict(list)
    by_c = defaultdict(list)
    for record in records_b:
        by_b[record["asset_id"]].append(record)
    for record in records_c:
        by_c[record["asset_id"]].append(record)
    rows = []
    for asset_id in sorted(mapping):
        asset = mapping[asset_id]
        b_records = by_b.get(asset_id, [])
        c_records = by_c.get(asset_id, [])
        support = [r["support_cells"] for r in b_records if r["support_cells"] > 0]
        row = {
            "asset_id": asset_id,
            "morphology_class": asset["structure_class"],
            "structure_family": asset.get("structure_family"),
            "material_class": asset.get("material_class"),
            "length_m": float(asset["length_m"]),
            "bridge_azimuth_deg": float(asset["bridge_azimuth_deg"]),
            "n_total_observations": (
                int(r1_assets[asset_id]["n_observations"])
                if r1_assets and asset_id in r1_assets else None),
            "n_qualified_obs": len(b_records),
            "n_full_obs": len(c_records),
            "complete_case": len(c_records) > 0,
            "support_cells_median": statistics.median(support) if support else None,
        }
        geometry = (c_records or b_records)
        if geometry:
            first = geometry[0]
            row.update({
                "orbit_direction": first["orbit_direction"],
                "relative_orbit": first["relative_orbit"],
                "subswath": first["subswath"],
                "incidence_mid_deg": first["incidence_mid_deg"],
            })
        else:
            row.update({"orbit_direction": None, "relative_orbit": None,
                        "subswath": None, "incidence_mid_deg": None})
        for metric in METRICS:
            if metric == "P":
                values = [r["metrics"]["P"] for r in c_records
                          if r["metrics"]["P"] is not None]
                source = "C"
            else:
                values = [r["metrics"][metric] for r in b_records]
                source = "B"
            summary = summarize(values)
            row[f"{metric}_n"] = summary["n"]
            row[f"{metric}_median"] = summary["median"]
            row[f"{metric}_mean"] = summary["mean"]
            row[f"{metric}_sd"] = summary["sd"]
            row[f"{metric}_iqr"] = summary["iqr"]
            row[f"{metric}_mad"] = summary["mad"]
            row[f"{metric}_min"] = summary["min"]
            row[f"{metric}_max"] = summary["max"]
            row[f"{metric}_source_population"] = source
        # Complete-case multivariate vector uses Population C for all six.
        full_complete = len(c_records) > 0
        for metric in COMPLETE_METRICS:
            values = [r["metrics"][metric] for r in c_records
                      if r["metrics"][metric] is not None]
            row[f"mv_{metric}_median"] = statistics.median(values) if values else None
        row["mv_complete"] = bool(full_complete) and all(
            row[f"mv_{metric}_median"] is not None for metric in COMPLETE_METRICS)
        rows.append(row)
    return rows


def class_asset_rows(asset_rows, class_name, metric) -> list[dict]:
    return [row for row in asset_rows
            if row["morphology_class"] == class_name
            and row[f"{metric}_median"] is not None]


# ---------------------------------------------------------------------------
# univariate signatures and variance decomposition
# ---------------------------------------------------------------------------
def univariate_signatures(asset_rows, records_b, records_c) -> tuple[list[dict], dict]:
    rows = []
    tests = {}
    for metric in METRICS:
        groups = {}
        for class_name in CLASS_ORDER:
            values = [row[f"{metric}_median"]
                      for row in class_asset_rows(asset_rows, class_name, metric)]
            groups[class_name] = values
        tests[metric] = kruskal(groups)
    for class_name in CLASS_ORDER:
        class_rows = [row for row in asset_rows
                      if row["morphology_class"] == class_name]
        class_assets = len(class_rows)
        for metric in METRICS:
            values = [row[f"{metric}_median"] for row in class_rows
                      if row[f"{metric}_median"] is not None]
            summary = summarize(values)
            observation_values = [
                record["metrics"][metric] for record in
                (records_c if metric == "P" else records_b)
                if record["morphology_class"] == class_name
                and record["metrics"][metric] is not None]
            obs_summary = summarize(observation_values)
            contributing_rows = [row for row in class_rows
                                 if row[f"{metric}_median"] is not None]
            context_lengths = [row["length_m"] for row in contributing_rows
                               if row["length_m"] is not None]
            context_support = [row["support_cells_median"]
                               for row in contributing_rows
                               if row["support_cells_median"] is not None]
            outliers = 0
            if summary["n"] >= 4 and summary["iqr"] is not None:
                low = summary["q1"] - 1.5 * summary["iqr"]
                high = summary["q3"] + 1.5 * summary["iqr"]
                outliers = sum(1 for value in values if value < low or value > high)
            rows.append({
                "morphology_class": class_name,
                "metric": metric,
                "metric_source_population": "C" if metric == "P" else "B",
                "class_assets": class_assets,
                "n_assets_contributing": summary["n"],
                "n_observations_eligible": obs_summary["n"],
                "missingness_fraction": (class_assets - summary["n"]) / class_assets,
                "median_of_asset_medians": summary["median"],
                "mean_of_asset_medians": summary["mean"],
                "sd_of_asset_medians": summary["sd"],
                "q1": summary["q1"], "q3": summary["q3"],
                "iqr": summary["iqr"], "mad": summary["mad"],
                "min": summary["min"], "max": summary["max"],
                "robust_dispersion": summary["mad"],
                "observation_weighted_median": obs_summary["median"],
                "observation_weighted_mean": obs_summary["mean"],
                "median_bridge_length_m":
                    statistics.median(context_lengths) if context_lengths else None,
                "median_support_cells":
                    statistics.median(context_support) if context_support else None,
                "asset_outliers_1_5_iqr": outliers,
                "between_class_kruskal_H":
                    (tests[metric] or {}).get("H"),
                "between_class_kruskal_p":
                    (tests[metric] or {}).get("p"),
                "between_class_epsilon_squared":
                    (tests[metric] or {}).get("epsilon_squared"),
            })
    return rows, tests


def variance_components(values_by_asset: dict[str, list[float]]) -> dict:
    cleaned = {key: [float(v) for v in values
                     if v is not None and finite(v)]
               for key, values in values_by_asset.items()}
    cleaned = {key: values for key, values in cleaned.items() if values}
    k = len(cleaned)
    n = sum(len(values) for values in cleaned.values())
    if k < 2 or n <= k:
        return {"estimable": False, "n_assets": k, "n_observations": n,
                "between_asset_variance": None, "within_asset_variance": None,
                "total_variance": None, "icc": None}
    grand = np.mean([v for values in cleaned.values() for v in values])
    ssb = 0.0
    ssw = 0.0
    for values in cleaned.values():
        mean = float(np.mean(values))
        ssb += len(values) * (mean - grand) ** 2
        ssw += float(sum((v - mean) ** 2 for v in values))
    df_b = k - 1
    df_w = n - k
    msb = ssb / df_b if df_b > 0 else None
    msw = ssw / df_w if df_w > 0 else None
    n0 = (n - sum(len(values) ** 2 for values in cleaned.values()) / n) / df_b
    between = max(0.0, (msb - msw) / n0) if n0 > 0 else 0.0
    within = msw
    total = between + within
    return {
        "estimable": True, "n_assets": k, "n_observations": n,
        "between_asset_variance": float(between),
        "within_asset_variance": float(within),
        "total_variance": float(total),
        "icc": float(between / total) if total > 0 else None,
        "df_between": df_b, "df_within": df_w,
        "ms_between": float(msb), "ms_within": float(msw),
        "n0": float(n0),
    }


def variance_decomposition(asset_rows, records_b, records_c) -> dict:
    output = {"schema": "paper3-r2-variance-decomposition/1",
              "method": "one_way_random_effects_asset_intercept",
              "notes": [
                  "Asset is the independent unit; observations are nested within assets.",
                  "Each asset has one observation-geometry group, so geometry is a between-asset factor and cannot be separated from the asset component.",
                  "Geometry variance fraction is reported descriptively from asset-level medians grouped by orbit direction.",
              ],
              "classes": {}}
    for class_name in CLASS_ORDER:
        class_out = {}
        for metric in METRICS:
            source = records_c if metric == "P" else records_b
            by_asset = defaultdict(list)
            for record in source:
                if record["morphology_class"] != class_name:
                    continue
                value = record["metrics"][metric]
                if value is not None:
                    by_asset[record["asset_id"]].append(value)
            components = variance_components(by_asset)
            rows = class_asset_rows(asset_rows, class_name, metric)
            values = [row[f"{metric}_median"] for row in rows]
            within_mads = []
            for asset_values in by_asset.values():
                if len(asset_values) >= 2:
                    within_mads.append(mad(asset_values))
            direction_groups = defaultdict(list)
            for row in rows:
                direction = row.get("orbit_direction")
                if direction:
                    direction_groups[direction].append(row[f"{metric}_median"])
            geometry_fraction = None
            if len(direction_groups) >= 2:
                all_values = [value for values in direction_groups.values()
                              for value in values]
                grand = np.mean(all_values)
                ss_total = float(sum((value - grand) ** 2
                                     for value in all_values))
                ss_between = float(sum(
                    len(values) * (np.mean(values) - grand) ** 2
                    for values in direction_groups.values()))
                geometry_fraction = ss_between / ss_total if ss_total > 0 else None
            class_out[metric] = {
                **components,
                "between_asset_mad": mad(values),
                "median_within_asset_mad":
                    statistics.median(within_mads) if within_mads else None,
                "n_assets_with_repeated_observations":
                    sum(1 for values in by_asset.values() if len(values) >= 2),
                "geometry_direction_variance_fraction": geometry_fraction,
                "geometry_direction_groups":
                    {key: len(value) for key, value in direction_groups.items()},
            }
        output["classes"][class_name] = class_out
    return output


# ---------------------------------------------------------------------------
# multivariate machinery
# ---------------------------------------------------------------------------
def robust_standardization(matrix: np.ndarray) -> tuple[np.ndarray, dict]:
    n, d = matrix.shape
    center = np.median(matrix, axis=0)
    q1 = np.percentile(matrix, 25, axis=0)
    q3 = np.percentile(matrix, 75, axis=0)
    scale = (q3 - q1) / 1.349
    zero_variance = []
    for index in range(d):
        if not math.isfinite(scale[index]) or scale[index] <= 0:
            sd = float(np.std(matrix[:, index], ddof=1))
            scale[index] = sd if sd > 0 else 1.0
        if float(np.std(matrix[:, index], ddof=1)) == 0.0:
            zero_variance.append(COMPLETE_METRICS[index])
    standardized = (matrix - center) / scale
    params = {
        "method": "ROBUST_MEDIAN_IQR_1.349",
        "center": {COMPLETE_METRICS[i]: float(center[i]) for i in range(d)},
        "scale": {COMPLETE_METRICS[i]: float(scale[i]) for i in range(d)},
        "zero_variance_dimensions": zero_variance,
    }
    return standardized, params


def shrink_covariance(matrix: np.ndarray) -> tuple[np.ndarray, dict]:
    n, d = matrix.shape
    if n < 2:
        return np.eye(d), {"estimator": "identity", "lambda": None,
                           "condition_number": 1.0, "rank": d}
    sample = np.cov(matrix, rowvar=False, ddof=1)
    sample = np.atleast_2d(sample)
    target = np.diag(np.diag(sample))
    best = None
    for lam in (0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0):
        candidate = (1 - lam) * sample + lam * target
        rank = int(np.linalg.matrix_rank(candidate))
        condition = float(np.linalg.cond(candidate)) if rank == d else float("inf")
        best = (candidate, {"estimator": "diagonal_shrinkage",
                            "lambda": lam, "condition_number": condition,
                            "rank": rank})
        if rank == d and condition < 1e10:
            break
    if best[1]["rank"] < d:
        candidate = np.diag(np.maximum(np.diag(sample), 1e-9))
        best = (candidate, {"estimator": "diagonal_fallback",
                            "lambda": 1.0,
                            "condition_number": float(np.linalg.cond(candidate)),
                            "rank": int(np.linalg.matrix_rank(candidate))})
    return best[0], best[1]


def shrink_covariance_matrix(covariance: np.ndarray) -> tuple[np.ndarray, dict]:
    d = covariance.shape[0]
    target = np.diag(np.diag(covariance))
    for lam in (0.05, 0.1, 0.2, 0.35, 0.5, 0.75, 1.0):
        candidate = (1 - lam) * covariance + lam * target
        rank = int(np.linalg.matrix_rank(candidate))
        condition = (float(np.linalg.cond(candidate))
                     if rank == d else float("inf"))
        if rank == d and condition < 1e10:
            return candidate, {"estimator": "diagonal_shrinkage",
                               "lambda": lam,
                               "condition_number": condition, "rank": rank}
    candidate = np.diag(np.maximum(np.diag(covariance), 1e-9))
    return candidate, {"estimator": "diagonal_fallback", "lambda": 1.0,
                       "condition_number": float(np.linalg.cond(candidate)),
                       "rank": int(np.linalg.matrix_rank(candidate))}


def mahalanobis_distance(mu1, mu2, covariance) -> float:
    delta = np.asarray(mu1) - np.asarray(mu2)
    return float(math.sqrt(max(0.0, delta @ np.linalg.pinv(covariance) @ delta)))


def bhattacharyya_distance(mu1, mu2, cov1, cov2) -> float:
    cov = (cov1 + cov2) / 2.0
    delta = np.asarray(mu1) - np.asarray(mu2)
    sign1, logdet1 = np.linalg.slogdet(cov1)
    sign2, logdet2 = np.linalg.slogdet(cov2)
    sign, logdet = np.linalg.slogdet(cov)
    if sign <= 0 or sign1 <= 0 or sign2 <= 0:
        return float("nan")
    term = 0.125 * delta @ np.linalg.pinv(cov) @ delta
    term += 0.5 * (logdet - 0.5 * (logdet1 + logdet2))
    return float(max(0.0, term))


def energy_distance(left: np.ndarray, right: np.ndarray) -> float:
    if len(left) == 0 or len(right) == 0:
        return float("nan")
    xy = cdist(left, right, metric="euclidean").mean()
    xx = cdist(left, left, metric="euclidean").mean()
    yy = cdist(right, right, metric="euclidean").mean()
    return float(math.sqrt(max(0.0, 2 * xy - xx - yy)))


def permanova(matrix: np.ndarray, labels: list[str], seed_material: str,
              permutations: int = PERMUTATION_REPLICATES) -> dict:
    labels = list(labels)
    n, d = matrix.shape
    classes = sorted(set(labels))
    k = len(classes)
    if k < 2 or n <= k:
        return {"estimable": False, "n": n, "k": k}

    def statistics(current_labels):
        grand = matrix.mean(axis=0)
        sst = float(((matrix - grand) ** 2).sum())
        ssb = 0.0
        for class_name in classes:
            subset = matrix[np.asarray(current_labels) == class_name]
            if len(subset) == 0:
                continue
            ssb += len(subset) * float(((subset.mean(axis=0) - grand) ** 2).sum())
        ssw = max(0.0, sst - ssb)
        f_value = ((ssb / (k - 1)) / (ssw / (n - k))
                   if ssw > 0 and n > k else None)
        return {"ssb": ssb, "ssw": ssw, "sst": sst,
                "F": f_value, "R2": ssb / sst if sst > 0 else None}

    observed = statistics(labels)
    if observed["F"] is None:
        return {"estimable": False, "n": n, "k": k}
    seed = int(hashlib.sha256(seed_material.encode()).hexdigest()[:16], 16)
    rng = random.Random(seed)
    exceed = 0
    for _ in range(permutations):
        permuted = labels[:]
        rng.shuffle(permuted)
        value = statistics(permuted)
        if value["F"] is not None and value["F"] >= observed["F"]:
            exceed += 1
    return {
        "estimable": True, "n": n, "k": k,
        "pseudo_F": float(observed["F"]),
        "R2": float(observed["R2"]),
        "p": (exceed + 1) / (permutations + 1),
        "permutations": permutations,
        "seed_material": seed_material,
    }


def silhouette(matrix: np.ndarray, labels: list[str]) -> dict:
    labels = list(labels)
    classes = sorted(set(labels))
    distances = cdist(matrix, matrix, metric="euclidean")
    per_class = defaultdict(list)
    for index, label in enumerate(labels):
        own = [j for j, other in enumerate(labels)
               if other == label and j != index]
        if not own:
            continue
        a = float(np.mean(distances[index, own]))
        b = None
        for other_class in classes:
            if other_class == label:
                continue
            other = [j for j, value in enumerate(labels)
                     if value == other_class]
            if other:
                value = float(np.mean(distances[index, other]))
                b = value if b is None else min(b, value)
        if b is None:
            continue
        denominator = max(a, b)
        per_class[label].append((b - a) / denominator if denominator > 0 else 0.0)
    all_scores = [score for values in per_class.values() for score in values]
    by_class = {key: {"n": len(value),
                      "mean": float(np.mean(value)) if value else None}
                for key, value in sorted(per_class.items())}
    return {"mean": float(np.mean(all_scores)) if all_scores else None,
            "by_class": by_class}


def multivariate_analysis(asset_rows, records_b, records_c) -> tuple[dict, dict, np.ndarray, list[str]]:
    complete = [row for row in asset_rows if row["mv_complete"]]
    matrix = np.asarray([[row[f"mv_{metric}_median"]
                          for metric in COMPLETE_METRICS]
                         for row in complete], dtype=float)
    labels = [row["morphology_class"] for row in complete]
    standardized, scaling = robust_standardization(matrix)
    class_stats = {}
    covariance = {}
    for class_name in CLASS_ORDER:
        subset = standardized[np.asarray(labels) == class_name]
        if len(subset) == 0:
            continue
        cov, info = shrink_covariance(subset)
        covariance[class_name] = cov
        class_stats[class_name] = {
            "n_assets": len(subset),
            "centroid_standardized": {
                metric: float(subset[:, i].mean())
                for i, metric in enumerate(COMPLETE_METRICS)},
            "centroid_raw": {
                metric: float(matrix[np.asarray(labels) == class_name, i].mean())
                for i, metric in enumerate(COMPLETE_METRICS)},
            "within_class_dispersion": float(np.mean(
                cdist(subset, subset.mean(axis=0)[None, :]).mean(axis=0))),
            "covariance": info,
        }
    pooled = np.zeros((len(COMPLETE_METRICS), len(COMPLETE_METRICS)))
    total = 0
    for class_name, cov in covariance.items():
        count = class_stats[class_name]["n_assets"]
        pooled += cov * (count - 1)
        total += count - 1
    pooled = pooled / total if total > 0 else np.eye(len(COMPLETE_METRICS))
    pooled, pooled_info = shrink_covariance_matrix(pooled)
    pairwise = {}
    for i, left in enumerate(CLASS_ORDER):
        for right in CLASS_ORDER[i + 1:]:
            if left not in class_stats or right not in class_stats:
                continue
            left_mu = np.asarray([class_stats[left]["centroid_standardized"][m]
                                  for m in COMPLETE_METRICS])
            right_mu = np.asarray([class_stats[right]["centroid_standardized"][m]
                                   for m in COMPLETE_METRICS])
            left_raw = matrix[np.asarray(labels) == left]
            right_raw = matrix[np.asarray(labels) == right]
            db = bhattacharyya_distance(
                left_mu, right_mu, covariance[left], covariance[right])
            pairwise[f"{left}|{right}"] = {
                "mahalanobis": mahalanobis_distance(left_mu, right_mu, pooled),
                "bhattacharyya_distance": db,
                "bhattacharyya_overlap_coefficient":
                    float(math.exp(-db)) if math.isfinite(db) else None,
                "energy_distance_standardized": energy_distance(
                    standardized[np.asarray(labels) == left],
                    standardized[np.asarray(labels) == right]),
                "centroid_distance_raw": float(np.linalg.norm(
                    left_raw.mean(axis=0) - right_raw.mean(axis=0))),
            }
    permanova_result = permanova(standardized, labels, "r2|multivariate|raw")
    silhouette_result = silhouette(standardized, labels)
    multivariate = {
        "schema": "paper3-r2-multivariate-signatures/1",
        "n_assets": len(complete),
        "n_observations": len(records_c),
        "metrics": COMPLETE_METRICS,
        "scaling": scaling,
        "class_signatures": class_stats,
        "pooled_within_covariance": pooled_info,
        "pairwise": pairwise,
        "permanova": permanova_result,
        "silhouette": silhouette_result,
        "notes": [
            "Complete six-dimensional signatures use Population C observations only.",
            "Standardization is a documented diagnostic transform; raw canonical values are preserved in asset_signatures.csv.",
            "Covariance uses diagonal shrinkage when the sample covariance is singular or ill-conditioned.",
            "Asset-level vectors are the independent samples.",
        ],
    }
    separation = {
        "schema": "paper3-r2-morphology-separation/1",
        "n_assets": len(complete),
        "classes": {key: value["n_assets"] for key, value in class_stats.items()},
        "permanova": permanova_result,
        "silhouette": silhouette_result,
        "pairwise_distances": pairwise,
        "class_centroid_separation": {
            key: value["centroid_standardized"]
            for key, value in class_stats.items()},
        "within_class_dispersion": {
            key: value["within_class_dispersion"]
            for key, value in class_stats.items()},
        "separation_strength": separation_strength(permanova_result),
        "individual_level_overlap": {
            "mean_silhouette": silhouette_result.get("mean"),
            "interpretation":
                "A negative mean silhouette indicates substantial individual-level "
                "overlap even when class centroids differ; this is not a classifier.",
        },
    }
    return multivariate, separation, standardized, labels


def separation_strength(permanova_result: dict) -> dict:
    r2 = permanova_result.get("R2")
    p = permanova_result.get("p")
    if r2 is None or p is None:
        label = "INCONCLUSIVE"
    elif r2 >= 0.14 and p < 0.05:
        label = "STRONG_DESCRIPTIVE_SEPARATION"
    elif r2 >= 0.06 and p < 0.05:
        label = "MODERATE_DESCRIPTIVE_SEPARATION"
    elif r2 >= 0.02 and p < 0.05:
        label = "WEAK_DESCRIPTIVE_SEPARATION"
    else:
        label = "NO_CLEAR_SEPARATION"
    return {"label": label, "R2": r2, "p": p,
            "scale": "proportion_of_multivariate_variance",
            "note": "Descriptive only; not a classifier and not causal."}


# ---------------------------------------------------------------------------
# geometry adjustment
# ---------------------------------------------------------------------------
def covariate_matrix(asset_rows, reduced: bool) -> tuple[np.ndarray, list[str], dict]:
    names = []
    columns = []
    numeric = {}
    for row in asset_rows:
        length = max(float(row["length_m"] or 0.0), 1e-6)
        support = float(row["support_cells_median"] or 0.0)
        numeric.setdefault("log_length", []).append(math.log(length))
        numeric.setdefault("direction_desc", []).append(
            1.0 if row.get("orbit_direction") == "DESCENDING" else 0.0)
        numeric.setdefault("incidence", []).append(
            float(row.get("incidence_mid_deg") or 0.0))
        azimuth = float(row.get("bridge_azimuth_deg") or 0.0)
        numeric.setdefault("azimuth_sin2", []).append(
            math.sin(math.radians(2 * azimuth)))
        numeric.setdefault("azimuth_cos2", []).append(
            math.cos(math.radians(2 * azimuth)))
        numeric.setdefault("subswath_IW2", []).append(
            1.0 if row.get("subswath") == "IW2" else 0.0)
        numeric.setdefault("subswath_IW3", []).append(
            1.0 if row.get("subswath") == "IW3" else 0.0)
        numeric.setdefault("log_support", []).append(
            math.log(max(support, 1.0)))
    centers = {}
    order = ["log_length", "direction_desc", "incidence",
             "azimuth_sin2", "azimuth_cos2", "subswath_IW2",
             "subswath_IW3", "log_support"]
    if reduced:
        order = ["log_length", "direction_desc", "incidence"]
    for name in order:
        values = np.asarray(numeric[name], dtype=float)
        if name in ("direction_desc", "subswath_IW2", "subswath_IW3"):
            center = 0.0
        else:
            center = float(values.mean())
        centers[name] = center
        names.append(name)
        columns.append(values - center)
    matrix = np.column_stack(columns) if columns else np.empty((len(asset_rows), 0))
    return matrix, names, centers


def design_matrix(asset_rows, reduced=False) -> tuple[np.ndarray, list[str], dict]:
    covariates, names, centers = covariate_matrix(asset_rows, reduced)
    class_dummies = []
    class_names = []
    for class_name in CLASS_ORDER[1:]:
        class_names.append(f"class:{class_name}")
        class_dummies.append(np.asarray(
            [1.0 if row["morphology_class"] == class_name else 0.0
             for row in asset_rows]))
    columns = [np.ones(len(asset_rows))] + class_dummies + [
        covariates[:, i] for i in range(covariates.shape[1])]
    labels = ["intercept"] + class_names + names
    return np.column_stack(columns), labels, centers


def ols_fit(X: np.ndarray, y: np.ndarray) -> dict:
    n, p = X.shape
    if n <= p:
        return {"estimable": False, "n": n, "n_parameters": p}
    beta, _, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    fitted = X @ beta
    residual = y - fitted
    sse = float(residual @ residual)
    sst = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - sse / sst if sst > 0 else None
    adjusted = (1 - (1 - r2) * (n - 1) / (n - p)
                if r2 is not None and n > p else None)
    xtx_inv = np.linalg.pinv(X.T @ X)
    leverage = np.einsum("ij,jk,ik->i", X, xtx_inv, X)
    omega = residual ** 2 / np.maximum(1 - leverage, 1e-9) ** 2
    covariance = xtx_inv @ (X.T @ (omega[:, None] * X)) @ xtx_inv
    se = np.sqrt(np.maximum(np.diag(covariance), 0))
    df = n - p
    t_values = beta / np.where(se > 0, se, np.nan)
    p_values = 2 * sps.t.sf(np.abs(t_values), df)
    return {
        "estimable": True, "n": n, "n_parameters": p, "rank": int(rank),
        "beta": beta, "covariance": covariance, "se": se,
        "t": t_values, "p_values": p_values, "sse": sse, "sst": sst,
        "r2": r2, "adjusted_r2": adjusted, "df": df,
        "fitted": fitted, "residual": residual,
    }


def nested_f_test(reduced: dict, full: dict) -> dict | None:
    if not reduced.get("estimable") or not full.get("estimable"):
        return None
    df1 = full["n_parameters"] - reduced["n_parameters"]
    df2 = full["df"]
    if df1 <= 0 or df2 <= 0:
        return None
    sse_r = reduced["sse"]
    sse_f = full["sse"]
    if sse_f <= 0:
        return None
    f_value = ((sse_r - sse_f) / df1) / (sse_f / df2)
    return {
        "F": float(f_value), "df1": df1, "df2": df2,
        "p": float(sps.f.sf(f_value, df1, df2)),
        "partial_r2": float((sse_r - sse_f) / sse_r) if sse_r > 0 else None,
    }


def geometry_adjustment(asset_rows, records_b, records_c,
                        standardized, labels) -> dict:
    output = {"schema": "paper3-r2-geometry-adjustment/1",
              "covariates_full": [
                  "log_bridge_length", "orbit_direction_DESC",
                  "incidence_mid_deg_centered", "azimuth_sin2",
                  "azimuth_cos2", "subswath_IW2", "subswath_IW3",
                  "log_support_cells_centered"],
              "notes": [
                  "Asset-level medians are the outcome; assets are independent.",
                  "HC3 heteroskedasticity-robust standard errors are reported.",
                  "Reduced adjustment is used for the P metric because the BOX_GIRDER full-OCV subset is small.",
                  "Adjusted associations are not causal morphology effects.",
              ],
              "metrics": {}}
    for metric in METRICS:
        rows = [row for row in asset_rows
                if row[f"{metric}_median"] is not None]
        class_sizes = Counter(row["morphology_class"] for row in rows)
        reduced = min(class_sizes.values()) < 12 if class_sizes else True
        X, names, centers = design_matrix(rows, reduced=reduced)
        y = np.asarray([row[f"{metric}_median"] for row in rows], dtype=float)
        unadjusted_rows = [row for row in rows]
        Xu, unames, _ = design_matrix(unadjusted_rows, reduced=True)
        # Unadjusted model keeps only intercept and class dummies.
        class_count = len(CLASS_ORDER) - 1
        Xu = Xu[:, :class_count + 1]
        unames = unames[:class_count + 1]
        unadjusted = ols_fit(Xu, y)
        geometry_only = ols_fit(
            np.column_stack([np.ones(len(rows)), X[:, class_count + 1:]]), y)
        full = ols_fit(X, y)
        partial = nested_f_test(geometry_only, full)
        length_X = np.column_stack([
            np.ones(len(rows)),
            np.asarray([math.log(max(float(row["length_m"]), 1e-6))
                        for row in rows])])
        length_model = ols_fit(length_X, y)
        class_indices = list(range(1, class_count + 1))
        coefficients = []
        for index in class_indices:
            coefficients.append({
                "term": names[index],
                "estimate": float(full["beta"][index]) if full.get("estimable") else None,
                "se_hc3": float(full["se"][index]) if full.get("estimable") else None,
                "ci_low": (float(full["beta"][index] - 1.96 * full["se"][index])
                           if full.get("estimable") else None),
                "ci_high": (float(full["beta"][index] + 1.96 * full["se"][index])
                            if full.get("estimable") else None),
                "p": float(full["p_values"][index]) if full.get("estimable") else None,
            })
        covariate_coefficients = []
        if full.get("estimable"):
            for index in range(class_count + 1, len(names)):
                covariate_coefficients.append({
                    "term": names[index],
                    "estimate": float(full["beta"][index]),
                    "se_hc3": float(full["se"][index]),
                    "p": float(full["p_values"][index]),
                })
        adjusted_means = {}
        if full.get("estimable"):
            for class_index, class_name in enumerate(CLASS_ORDER):
                vector = np.zeros(len(names))
                vector[0] = 1.0
                if class_index > 0:
                    vector[class_index] = 1.0
                estimate = float(vector @ full["beta"])
                se = float(math.sqrt(max(0.0, vector @ full["covariance"] @ vector)))
                adjusted_means[class_name] = {
                    "estimate": estimate, "se_hc3": se,
                    "ci_low": estimate - 1.96 * se,
                    "ci_high": estimate + 1.96 * se}
        unadjusted_means = {}
        if unadjusted.get("estimable"):
            for class_index, class_name in enumerate(CLASS_ORDER):
                vector = np.zeros(class_count + 1)
                vector[0] = 1.0
                if class_index > 0:
                    vector[class_index] = 1.0
                unadjusted_means[class_name] = float(vector @ unadjusted["beta"])
        spearman = None
        if len(rows) >= 3:
            length_values = [math.log(max(float(row["length_m"]), 1e-6))
                             for row in rows]
            rho, p = sps.spearmanr(length_values, y)
            spearman = {"rho": float(rho), "p": float(p), "n": len(rows)}
        output["metrics"][metric] = {
            "source_population": "C" if metric == "P" else "B",
            "n_assets": len(rows),
            "class_sizes": dict(sorted(class_sizes.items())),
            "reduced_adjustment": reduced,
            "unadjusted_model": {
                "r2": unadjusted.get("r2"),
                "beta": {names[i]: float(unadjusted["beta"][i])
                         for i in range(min(len(names), class_count + 1))}
                if unadjusted.get("estimable") else None,
                "class_means": unadjusted_means,
                "f_test": (kruskal({
                    class_name: [row[f"{metric}_median"] for row in rows
                                 if row["morphology_class"] == class_name]
                    for class_name in CLASS_ORDER})),
            },
            "geometry_only_model": {"r2": geometry_only.get("r2"),
                                    "n": geometry_only.get("n")},
            "full_adjusted_model": {
                "r2": full.get("r2"),
                "adjusted_r2": full.get("adjusted_r2"),
                "n": full.get("n"), "n_parameters": full.get("n_parameters"),
                "rank": full.get("rank"),
                "morphology_partial_r2": (partial or {}).get("partial_r2"),
                "morphology_f": (partial or {}).get("F"),
                "morphology_p": (partial or {}).get("p"),
                "class_coefficients": coefficients,
                "covariate_coefficients": covariate_coefficients,
                "adjusted_class_means": adjusted_means,
            },
            "length_only_model": {"r2": length_model.get("r2"),
                                  "n": length_model.get("n")},
            "length_spearman": spearman,
            "adjusted_truss_minus_box": adjusted_pair_difference(
                full, names),
            "association_status": association_status(
                (kruskal({
                    class_name: [row[f"{metric}_median"] for row in rows
                                 if row["morphology_class"] == class_name]
                    for class_name in CLASS_ORDER}) or {}),
                partial),
        }
    # Multivariate incremental separation after geometry.
    complete_rows = [row for row in asset_rows if row["mv_complete"]]
    cov, cov_names, _ = covariate_matrix(complete_rows, reduced=False)
    geometry_design = np.column_stack([np.ones(len(complete_rows)), cov])
    residuals = []
    for index, metric in enumerate(COMPLETE_METRICS):
        y = np.asarray([row[f"mv_{metric}_median"] for row in complete_rows],
                       dtype=float)
        fit = ols_fit(geometry_design, y)
        residuals.append(fit["residual"] if fit.get("estimable") else y)
    residual_matrix = np.column_stack(residuals)
    residual_standardized, residual_scaling = robust_standardization(residual_matrix)
    adjusted_permanova = permanova(residual_standardized, labels,
                                   "r2|multivariate|geometry_adjusted")
    raw_permanova = permanova(standardized, labels, "r2|multivariate|raw")
    output["multivariate_adjustment"] = {
        "n_assets": len(complete_rows),
        "geometry_covariates": cov_names,
        "raw_permanova": raw_permanova,
        "geometry_adjusted_permanova": adjusted_permanova,
        "residual_scaling": residual_scaling,
        "interpretation": "Incremental morphology separation after linear geometry adjustment; descriptive, not causal.",
    }
    return output


def adjusted_pair_difference(full: dict, names: list[str]) -> dict | None:
    if not full.get("estimable"):
        return None
    if "class:TRUSS" not in names or "class:BOX_GIRDER" not in names:
        return None
    truss = names.index("class:TRUSS")
    box = names.index("class:BOX_GIRDER")
    beta = full["beta"]
    covariance = full["covariance"]
    difference = float(beta[truss] - beta[box])
    variance = float(covariance[truss, truss] + covariance[box, box] -
                     2 * covariance[truss, box])
    se = math.sqrt(max(variance, 0.0))
    return {
        "estimate": difference, "se_hc3": se,
        "ci_low": difference - 1.96 * se,
        "ci_high": difference + 1.96 * se,
        "p": float(2 * sps.t.sf(abs(difference / se), full["df"]))
        if se > 0 else None,
    }


def association_status(unadjusted_test: dict, partial: dict | None) -> dict:
    unadjusted_p = unadjusted_test.get("p")
    epsilon = unadjusted_test.get("epsilon_squared")
    partial_r2 = (partial or {}).get("partial_r2")
    partial_p = (partial or {}).get("p")
    unadjusted_associated = bool(
        unadjusted_p is not None and unadjusted_p < 0.05 / len(METRICS)
        and epsilon is not None and epsilon >= 0.01)
    adjusted_associated = bool(
        partial_r2 is not None and partial_p is not None
        and partial_p < 0.05 / len(METRICS) and partial_r2 >= 0.01)
    if adjusted_associated:
        label = "GEOMETRY_ADJUSTED_ASSOCIATION"
    elif unadjusted_associated:
        label = "UNADJUSTED_ASSOCIATION"
    else:
        label = "INCONCLUSIVE"
    return {
        "label": label,
        "unadjusted_p": unadjusted_p,
        "unadjusted_epsilon_squared": epsilon,
        "adjusted_partial_r2": partial_r2,
        "adjusted_p": partial_p,
        "bonferroni_alpha": 0.05 / len(METRICS),
    }


# ---------------------------------------------------------------------------
# selection bias and TRUSS vs BOX_GIRDER
# ---------------------------------------------------------------------------
def selection_bias(asset_rows, records_b, records_c) -> dict:
    representation = {}
    for class_name in CLASS_ORDER:
        all_assets = [row for row in asset_rows
                      if row["morphology_class"] == class_name]
        qualified_assets = [row for row in all_assets
                            if row["n_qualified_obs"] > 0]
        full_assets = [row for row in all_assets
                       if row["n_full_obs"] > 0]
        representation[class_name] = {
            "all_assets": len(all_assets),
            "qualified_assets": len(qualified_assets),
            "full_ocv_assets": len(full_assets),
            "qualified_retention": len(qualified_assets) / len(all_assets),
            "full_ocv_retention": len(full_assets) / len(all_assets),
        }
    complete_case_comparison = {}
    availability_subset_comparison = {}
    for class_name in CLASS_ORDER:
        class_rows = [row for row in asset_rows
                      if row["morphology_class"] == class_name]
        full_rows = [row for row in class_rows if row["n_full_obs"] > 0]
        qualified_only = [row for row in class_rows
                          if row["n_qualified_obs"] > 0 and row["n_full_obs"] == 0]
        for metric in METRICS:
            if metric == "P":
                continue
            full_values = [row[f"{metric}_median"] for row in full_rows
                           if row[f"{metric}_median"] is not None]
            qualified_values = [row[f"{metric}_median"] for row in qualified_only
                                if row[f"{metric}_median"] is not None]
            if len(full_values) >= 2 and len(qualified_values) >= 2:
                diff = bootstrap_median_diff(
                    full_values, qualified_values,
                    f"selection|{class_name}|{metric}")
                try:
                    _, p = sps.mannwhitneyu(full_values, qualified_values,
                                            alternative="two-sided")
                except ValueError:
                    p = None
                complete_case_comparison[f"{class_name}|{metric}"] = {
                    "n_full_subset": len(full_values),
                    "n_qualified_only": len(qualified_values),
                    "median_full": statistics.median(full_values),
                    "median_qualified_only": statistics.median(qualified_values),
                    "median_difference": diff["difference"],
                    "bootstrap_ci": [diff["low"], diff["high"]],
                    "mann_whitney_p": p,
                }
        # High vs low full-OCV observation count within complete-case assets.
        if len(full_rows) >= 6:
            counts = [row["n_full_obs"] for row in full_rows]
            cutoff = statistics.median(counts)
            high = [row for row in full_rows if row["n_full_obs"] > cutoff]
            low = [row for row in full_rows if row["n_full_obs"] <= cutoff]
            for metric in COMPLETE_METRICS:
                high_values = [row[f"mv_{metric}_median"] for row in high
                               if row[f"mv_{metric}_median"] is not None]
                low_values = [row[f"mv_{metric}_median"] for row in low
                              if row[f"mv_{metric}_median"] is not None]
                if len(high_values) >= 2 and len(low_values) >= 2:
                    diff = bootstrap_median_diff(
                        high_values, low_values,
                        f"availability|{class_name}|{metric}")
                    try:
                        _, p = sps.mannwhitneyu(high_values, low_values,
                                                alternative="two-sided")
                    except ValueError:
                        p = None
                    availability_subset_comparison[
                        f"{class_name}|{metric}"] = {
                        "cutoff_full_observations": cutoff,
                        "n_high": len(high_values), "n_low": len(low_values),
                        "median_high": statistics.median(high_values),
                        "median_low": statistics.median(low_values),
                        "median_difference": diff["difference"],
                        "bootstrap_ci": [diff["low"], diff["high"]],
                        "mann_whitney_p": p,
                    }
    weighting = {}
    for class_name in CLASS_ORDER:
        for metric in METRICS:
            source = records_c if metric == "P" else records_b
            values = [record["metrics"][metric] for record in source
                      if record["morphology_class"] == class_name
                      and record["metrics"][metric] is not None]
            asset_values = [row[f"{metric}_median"] for row in asset_rows
                            if row["morphology_class"] == class_name
                            and row[f"{metric}_median"] is not None]
            if values and asset_values:
                weighting[f"{class_name}|{metric}"] = {
                    "equal_asset_median": statistics.median(asset_values),
                    "observation_weighted_median": statistics.median(values),
                    "difference": (statistics.median(values) -
                                   statistics.median(asset_values)),
                }
    complete_sig = sum(
        1 for value in complete_case_comparison.values()
        if value.get("mann_whitney_p") is not None
        and value["mann_whitney_p"] < 0.05)
    availability_sig = sum(
        1 for value in availability_subset_comparison.values()
        if value.get("mann_whitney_p") is not None
        and value["mann_whitney_p"] < 0.05)
    return {
        "schema": "paper3-r2-selection-bias-analysis/1",
        "representation": representation,
        "complete_case_vs_qualified_only": complete_case_comparison,
        "complete_case_selection_significant_count": {
            "p_lt_0_05": complete_sig,
            "comparisons": len(complete_case_comparison),
        },
        "availability_subset_significant_count": {
            "p_lt_0_05": availability_sig,
            "comparisons": len(availability_subset_comparison),
        },
        "high_vs_low_availability_within_class": availability_subset_comparison,
        "equal_asset_vs_observation_weighted": weighting,
        "notes": [
            "Missingness is not assumed random; no inverse-probability weighting is applied.",
            "Complete-case selection compares full-OCV assets with qualified-only assets within each class.",
            "High/low availability splits use the within-class median full-observation count.",
            "Equal-asset weighting is primary; observation-weighted values are secondary.",
        ],
    }


def truss_box_comparison(asset_rows, records_b, records_c,
                         standardized, labels, geometry=None) -> dict:
    truss = [row for row in asset_rows if row["morphology_class"] == "TRUSS"]
    box = [row for row in asset_rows if row["morphology_class"] == "BOX_GIRDER"]
    per_metric = {}
    for metric in METRICS:
        left = [row[f"{metric}_median"] for row in truss
                if row[f"{metric}_median"] is not None]
        right = [row[f"{metric}_median"] for row in box
                 if row[f"{metric}_median"] is not None]
        if len(left) < 2 or len(right) < 2:
            per_metric[metric] = {"estimable": False,
                                  "n_truss": len(left), "n_box": len(right)}
            continue
        diff = bootstrap_median_diff(left, right, f"truss_box|{metric}")
        try:
            _, p = sps.mannwhitneyu(left, right, alternative="two-sided")
        except ValueError:
            p = None
        per_metric[metric] = {
            "n_truss": len(left), "n_box": len(right),
            "median_truss": statistics.median(left),
            "median_box": statistics.median(right),
            "iqr_truss": summarize(left)["iqr"],
            "iqr_box": summarize(right)["iqr"],
            "median_difference_truss_minus_box": diff["difference"],
            "bootstrap_ci": [diff["low"], diff["high"]],
            "mann_whitney_p": p,
            "cliffs_delta": cliffs_delta(left, right),
            "bonferroni_significant": (p is not None and
                                       p < 0.05 / len(METRICS)),
        }
    subset_indices = [i for i, label in enumerate(labels)
                      if label in ("TRUSS", "BOX_GIRDER")]
    subset_matrix = standardized[subset_indices]
    subset_labels = [labels[i] for i in subset_indices]
    subset_permanova = permanova(subset_matrix, subset_labels,
                                 "truss_box|multivariate")
    truss_vectors = standardized[np.asarray(labels) == "TRUSS"]
    box_vectors = standardized[np.asarray(labels) == "BOX_GIRDER"]
    multiv = {
        "n_truss_assets": len(truss_vectors),
        "n_box_assets": len(box_vectors),
        "energy_distance_standardized": energy_distance(truss_vectors, box_vectors),
        "permanova": subset_permanova,
        "complete_case_representation": {
            "truss_full_assets": sum(1 for row in truss if row["n_full_obs"] > 0),
            "truss_assets": len(truss),
            "box_full_assets": sum(1 for row in box if row["n_full_obs"] > 0),
            "box_assets": len(box),
        },
    }
    geometry_adjusted = {}
    if geometry is not None:
        for metric in METRICS:
            value = geometry["metrics"].get(metric, {}).get(
                "adjusted_truss_minus_box")
            if value is not None:
                geometry_adjusted[metric] = {
                    **value,
                    "bonferroni_significant": (
                        value.get("p") is not None and
                        value["p"] < 0.05 / len(METRICS)),
                }
    return {
        "schema": "paper3-r2-truss-box-girder-comparison/1",
        "qualification_reference": {"truss": 0.661, "box_girder": 0.669},
        "full_ocv_reference": {"truss": 0.191, "box_girder": 0.119},
        "per_metric": per_metric,
        "geometry_adjusted_differences": geometry_adjusted,
        "multivariate": multiv,
        "notes": [
            "Focused predefined comparison; exploratory and not superiority/inferiority.",
            "BOX_GIRDER full-OCV complete-case representation is much smaller than TRUSS.",
            "Geometry-adjusted differences are reported in geometry_adjustment.json.",
        ],
    }


# ---------------------------------------------------------------------------
# statistical summary
# ---------------------------------------------------------------------------
def statistical_summary(univariate_tests, geometry, multivariate, truss_box,
                        variance) -> dict:
    metrics = {}
    for metric in METRICS:
        test = univariate_tests.get(metric)
        geom = geometry["metrics"].get(metric, {})
        metrics[metric] = {
            "unadjusted": test,
            "geometry_adjusted": {
                "partial_r2": geom.get("full_adjusted_model", {}).get(
                    "morphology_partial_r2"),
                "F": geom.get("full_adjusted_model", {}).get("morphology_f"),
                "p": geom.get("full_adjusted_model", {}).get("morphology_p"),
                "length_only_r2": geom.get("length_only_model", {}).get("r2"),
                "geometry_only_r2": geom.get("geometry_only_model", {}).get("r2"),
                "association_status": geom.get("association_status"),
                "reduced_adjustment": geom.get("reduced_adjustment"),
            },
            "n_assets": geom.get("n_assets"),
            "class_sizes": geom.get("class_sizes"),
            "bonferroni_alpha": 0.05 / len(METRICS),
        }
    return {
        "schema": "paper3-r2-statistical-summary/1",
        "primary_unit": "asset",
        "comparison_families": {
            "univariate_six_metrics": {"size": 6, "alpha": 0.05 / 6},
            "geometry_adjusted_six_metrics": {"size": 6, "alpha": 0.05 / 6},
            "truss_box_six_metrics": {"size": 6, "alpha": 0.05 / 6},
        },
        "metrics": metrics,
        "multivariate": {
            "raw_permanova": multivariate.get("permanova"),
            "geometry_adjusted_permanova":
                geometry.get("multivariate_adjustment", {}).get(
                    "geometry_adjusted_permanova"),
            "separation_strength": separation_strength(
                multivariate.get("permanova") or {}),
        },
        "truss_box": truss_box.get("per_metric"),
        "notes": [
            "Asset-level resampling and permutation preserve clustering.",
            "Repeated observations are never treated as independent assets.",
            "Statistical significance alone is not used to establish a useful signature; effect sizes are reported.",
            "Exploratory associations are labelled; no causal claim is made.",
        ],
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
        "svg.hashsalt": "r2-ocv-signatures-v1",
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


def generate_figures(asset_rows, univariate_rows, variance, multivariate,
                     geometry, truss_box, selection, figures: Path) -> dict:
    plt = figure_environment()
    classes = CLASS_ORDER
    x = np.arange(len(classes))
    results = {}

    # FIG1 representation
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    all_counts = [CLASS_COUNTS[c] for c in classes]
    qual_counts = [selection["representation"][c]["qualified_assets"] for c in classes]
    full_counts = [selection["representation"][c]["full_ocv_assets"] for c in classes]
    width = 0.26
    ax.bar(x - width, all_counts, width, label="All assets", color="#9dc3e6")
    ax.bar(x, qual_counts, width, label="Qualified OCV assets", color="#4f81bd")
    ax.bar(x + width, full_counts, width, label="Full OCV assets", color="#2e75b6")
    for xi, values in zip(x, zip(all_counts, qual_counts, full_counts)):
        ax.text(xi - width, values[0] + 0.4, str(values[0]), ha="center", fontsize=7)
        ax.text(xi, values[1] + 0.4, str(values[1]), ha="center", fontsize=7)
        ax.text(xi + width, values[2] + 0.4, str(values[2]), ha="center", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels(classes)
    ax.set_ylabel("Number of assets")
    ax.set_title("FIG1  Asset counts and complete-case representation", fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig01"] = save_figure(plt, fig, figures,
                                   "fig01_class_asset_and_complete_case_counts.svg")

    # FIG2-7 univariate distributions
    figure_specs = [
        ("A", "A (selected OCV echo cell count)", "fig02_A_distributions.svg"),
        ("D", "D (A / selected mask bounding-box area)", "fig03_D_distributions.svg"),
        ("F", "F (8-connected selected components)", "fig04_F_distributions.svg"),
        ("S", "S (centroid-to-peak cell distance)", "fig05_S_distributions.svg"),
        ("P", "P (mean mask-cell recurrence frequency)", "fig06_P_distributions.svg"),
        ("gamma2", "gamma2 (floor-corrected, unclamped)", "fig07_gamma2_distributions.svg"),
    ]
    for index, (metric, label, filename) in enumerate(figure_specs, start=2):
        data = []
        labels = []
        for class_name in classes:
            values = [row[f"{metric}_median"] for row in asset_rows
                      if row["morphology_class"] == class_name
                      and row[f"{metric}_median"] is not None]
            data.append(values)
            labels.append(f"{class_name}\n(n={len(values)})")
        fig, ax = plt.subplots(figsize=(8.6, 4.4))
        ax.boxplot(data, tick_labels=labels, patch_artist=True,
                   boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
                   medianprops={"color": "#c00000", "linewidth": 1.5},
                   flierprops={"marker": "o", "markersize": 3,
                               "markerfacecolor": "#7f7f7f",
                               "markeredgecolor": "#7f7f7f"})
        ax.set_ylabel(label + " (asset-level median)")
        source = "Population C" if metric == "P" else "Population B"
        ax.set_title(f"FIG{index}  {metric} distributions by morphology ({source})",
                     fontsize=10)
        fig.tight_layout()
        results[f"fig{index:02d}"] = save_figure(plt, fig, figures, filename)

    # FIG8 variance components heatmap (ICC)
    fig, ax = plt.subplots(figsize=(7.8, 4.6))
    matrix = np.full((len(classes), len(METRICS)), np.nan)
    for i, class_name in enumerate(classes):
        for j, metric in enumerate(METRICS):
            value = variance["classes"].get(class_name, {}).get(metric, {})
            icc = value.get("icc")
            matrix[i, j] = icc if icc is not None else np.nan
    image = ax.imshow(matrix, cmap="YlGnBu", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(METRICS)))
    ax.set_xticklabels(METRICS)
    ax.set_yticks(range(len(classes)))
    ax.set_yticklabels([f"{c} (n={CLASS_COUNTS[c]})" for c in classes])
    for i in range(len(classes)):
        for j in range(len(METRICS)):
            if not math.isnan(matrix[i, j]):
                ax.text(j, i, f"{matrix[i, j]:.2f}", ha="center", va="center",
                        fontsize=7)
    ax.set_title("FIG8  Within-class variance decomposition (ICC = between-asset / total)",
                 fontsize=10)
    fig.colorbar(image, ax=ax, label="ICC")
    fig.tight_layout()
    results["fig08"] = save_figure(plt, fig, figures,
                                   "fig08_variance_decomposition.svg")

    # FIG9 multivariate class centroid heatmap
    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    centroid_matrix = np.asarray([
        [multivariate["class_signatures"].get(c, {}).get(
            "centroid_standardized", {}).get(m, np.nan) for m in COMPLETE_METRICS]
        for c in classes])
    image = ax.imshow(centroid_matrix, cmap="RdBu_r", aspect="auto",
                      vmin=-2, vmax=2)
    ax.set_xticks(range(len(COMPLETE_METRICS)))
    ax.set_xticklabels(COMPLETE_METRICS)
    ax.set_yticks(range(len(classes)))
    ax.set_yticklabels([f"{c} (n={multivariate['class_signatures'].get(c, {}).get('n_assets', 0)})"
                        for c in classes])
    for i in range(len(classes)):
        for j in range(len(COMPLETE_METRICS)):
            if not math.isnan(centroid_matrix[i, j]):
                ax.text(j, i, f"{centroid_matrix[i, j]:.2f}", ha="center",
                        va="center", fontsize=7)
    ax.set_title("FIG9  Multivariate morphology signatures (standardized class centroids)",
                 fontsize=10)
    fig.colorbar(image, ax=ax, label="Standardized centroid")
    fig.tight_layout()
    results["fig09"] = save_figure(plt, fig, figures,
                                   "fig09_multivariate_signatures.svg")

    # FIG10 pairwise overlap matrix
    fig, ax = plt.subplots(figsize=(7.4, 5.8))
    overlap = np.ones((len(classes), len(classes)))
    for i, left in enumerate(classes):
        for j, right in enumerate(classes):
            if i == j:
                overlap[i, j] = 1.0
            else:
                key = (f"{left}|{right}" if f"{left}|{right}" in
                       multivariate["pairwise"]
                       else f"{right}|{left}")
                value = multivariate["pairwise"].get(key, {}).get(
                    "bhattacharyya_overlap_coefficient")
                overlap[i, j] = value if value is not None else np.nan
    image = ax.imshow(overlap, cmap="YlOrRd", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(classes)))
    ax.set_xticklabels(classes, rotation=30, ha="right")
    ax.set_yticks(range(len(classes)))
    ax.set_yticklabels(classes)
    for i in range(len(classes)):
        for j in range(len(classes)):
            if not math.isnan(overlap[i, j]):
                ax.text(j, i, f"{overlap[i, j]:.2f}", ha="center", va="center",
                        fontsize=7)
    ax.set_title("FIG10  Morphology distribution overlap (Bhattacharyya coefficient)",
                 fontsize=10)
    fig.colorbar(image, ax=ax, label="Overlap proxy")
    fig.tight_layout()
    results["fig10"] = save_figure(plt, fig, figures,
                                   "fig10_distribution_overlap.svg")

    # FIG11 unadjusted vs adjusted morphology effects
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    eps = [next((row["between_class_epsilon_squared"]
                 for row in univariate_rows if row["metric"] == metric), None)
           for metric in METRICS]
    partial = [geometry["metrics"].get(metric, {}).get(
        "full_adjusted_model", {}).get("morphology_partial_r2") for metric in METRICS]
    width = 0.36
    ax.bar(x - width / 2, [v or 0 for v in eps], width,
           label="Unadjusted epsilon squared", color="#9dc3e6")
    ax.bar(x + width / 2, [v or 0 for v in partial], width,
           label="Geometry-adjusted partial R2", color="#f4b183")
    ax.set_xticks(x)
    ax.set_xticklabels(METRICS)
    ax.set_ylabel("Effect size")
    ax.set_title("FIG11  Unadjusted versus geometry-adjusted morphology effects",
                 fontsize=10)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    results["fig11"] = save_figure(plt, fig, figures,
                                   "fig11_unadjusted_vs_adjusted.svg")

    # FIG12 TRUSS vs BOX_GIRDER
    fig, axes = plt.subplots(2, 3, figsize=(10.8, 6.4))
    for ax, metric in zip(axes.ravel(), METRICS):
        left = [row[f"{metric}_median"] for row in asset_rows
                if row["morphology_class"] == "TRUSS"
                and row[f"{metric}_median"] is not None]
        right = [row[f"{metric}_median"] for row in asset_rows
                 if row["morphology_class"] == "BOX_GIRDER"
                 and row[f"{metric}_median"] is not None]
        ax.boxplot([left, right], tick_labels=[
            f"TRUSS\n(n={len(left)})", f"BOX_GIRDER\n(n={len(right)})"],
            patch_artist=True,
            boxprops={"facecolor": "#d9ead3", "edgecolor": "#38761d"},
            medianprops={"color": "#c00000", "linewidth": 1.4})
        ax.set_title(metric, fontsize=9)
        ax.tick_params(labelsize=7)
    fig.suptitle("FIG12  TRUSS versus BOX_GIRDER asset-level distributions",
                 fontsize=10)
    fig.tight_layout()
    results["fig12"] = save_figure(plt, fig, figures,
                                   "fig12_truss_vs_box_girder.svg")
    return results


# ---------------------------------------------------------------------------
# validation and report
# ---------------------------------------------------------------------------
def validate(population_info, r1_info, records_b, records_c, asset_rows,
             complete_case, multivariate, variance, freeze_hash) -> dict:
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name, "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_reconciled", len(asset_rows) == 238,
          {"assets": len(asset_rows)})
    check("class_counts_reconciled",
          Counter(row["morphology_class"] for row in asset_rows) == CLASS_COUNTS,
          dict(Counter(row["morphology_class"] for row in asset_rows)))
    check("population_a_observations", population_info["counts"]["observations"] == 25887,
          {"observations": population_info["counts"]["observations"]})
    check("population_b_count", len(records_b) == 6832,
          {"population_b": len(records_b)})
    check("population_c_count", len(records_c) == 3558,
          {"population_c": len(records_c)})
    check("metric_presence_b",
          all(record["metrics"][m] is not None for record in records_b
              for m in SPATIAL_METRICS),
          {"spatial_metrics": SPATIAL_METRICS})
    check("metric_presence_c",
          all(record["metrics"][m] is not None for record in records_c
              for m in COMPLETE_METRICS),
          {"complete_metrics": COMPLETE_METRICS})
    check("no_duplicate_observations",
          len({record["observation_key"] for record in records_b}) == len(records_b),
          {"unique": len({record["observation_key"] for record in records_b})})
    check("complete_case_assets", complete_case == 186,
          {"complete_case_assets": complete_case})
    check("multivariate_sample_membership",
          multivariate["n_assets"] == complete_case,
          {"multivariate_assets": multivariate["n_assets"]})
    check("variance_decomposition_present",
          all(metric in variance["classes"].get(class_name, {})
              for class_name in CLASS_ORDER for metric in METRICS),
          {"classes": len(variance["classes"])})
    check("covariance_estimable",
          multivariate["pooled_within_covariance"]["rank"] ==
          len(COMPLETE_METRICS),
          multivariate["pooled_within_covariance"])
    check("population_integrity",
          population_info["canonical_full_run_sha256"] == POPULATION_CANONICAL,
          {"canonical": population_info["canonical_full_run_sha256"]})
    check("r1_integrity",
          r1_info["canonical_result_sha256"] == R1_CANONICAL and
          r1_info["status"] == "PASS",
          {"canonical": r1_info["canonical_result_sha256"],
           "status": r1_info["status"]})
    check("historical_freeze_unchanged",
          freeze_hash ==
          "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d",
          {"historical_analysis_sha256": freeze_hash})
    check("no_source_modifications",
          population_info["source_hashes_unchanged"],
          {"result_files": len(population_info["result_files"])})
    failures = [item for item in checks if item["status"] != "PASS"]
    return {"schema": "paper3-r2-validation/1",
            "status": "PASS" if not failures else "FAIL",
            "checks": checks,
            "failed_checks": [item["check"] for item in failures]}


def build_report(population_info, eligibility, univariate_rows, geometry,
                 multivariate, separation, selection, truss_box, stats,
                 variance) -> str:
    def pct(value):
        return "UNAVAILABLE" if value is None else f"{100.0 * value:.1f}%"

    def fmt(value, digits=3):
        return "UNAVAILABLE" if value is None else f"{value:.{digits}f}"

    metric_rows = {metric: [row for row in univariate_rows
                            if row["metric"] == metric]
                   for metric in METRICS}
    lines = ["# PAPER3 R2 Morphology OCV Signatures V1", ""]
    lines.append("Read-only analysis of the frozen 238-bridge corrected OCV population.")
    lines.append("")
    lines.append("## Integrity and populations")
    lines.append("")
    lines.append(f"- Population canonical SHA-256: `{population_info['canonical_full_run_sha256']}`")
    lines.append(f"- R1 canonical SHA-256: `{R1_CANONICAL}`")
    lines.append(f"- Population A (all observations): {eligibility['population_a']}")
    lines.append(f"- Population B (qualified OCV): {eligibility['population_b']} "
                 f"({eligibility['population_b_available']} AVAILABLE + "
                 f"{eligibility['population_b_partial']} PARTIALLY_AVAILABLE)")
    lines.append(f"- Population C (full OCV): {eligibility['population_c']}")
    lines.append(f"- Complete-case six-dimensional assets: {eligibility['complete_case_assets']}")
    lines.append("")
    lines.append("Metric eligibility: A, D, F, S and gamma2 are present in Population B; "
                 "P is present only in Population C (exact compatible persistence series). "
                 "Missing values are never imputed as zero.")
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    lines.append("1. **Do OCV dimensions differ across morphology classes?** " +
                 ("Yes, descriptively; see the univariate and permutation results below. "
                  "Differences are associations, not causal effects."
                  if any((stats['metrics'][m]['unadjusted'] or {}).get('p', 1) < 0.05
                         for m in METRICS) else
                  "No clear class differences were detected."))
    strongest = sorted(
        METRICS,
        key=lambda m: (stats['metrics'][m]['unadjusted'] or {}).get(
            'epsilon_squared') or 0, reverse=True)[:3]
    lines.append("2. **Which dimensions show the strongest differences?** " +
                 ", ".join(
                     f"{m} (epsilon2="
                     f"{fmt((stats['metrics'][m]['unadjusted'] or {}).get('epsilon_squared'))})"
                     for m in strongest) + ".")
    lines.append("3. **How large is within-class variability?** See "
                 "`variance_decomposition.json`; ICC is the between-asset share of total "
                 "variance. Within-asset variation is reported separately and is not "
                 "interpreted as structural change.")
    lines.append("4. **How large is between-class variability?** " +
                 f"Multivariate PERMANOVA R2 = {fmt((multivariate.get('permanova') or {}).get('R2'))}, "
                 f"p = {fmt((multivariate.get('permanova') or {}).get('p'))}. "
                 f"Separation label: {separation['separation_strength']['label']}.")
    lines.append("5. **Are multivariate signatures distinguishable?** " +
                 separation["separation_strength"]["label"] +
                 f"; mean silhouette = {fmt((multivariate.get('silhouette') or {}).get('mean'))}. "
                 "The negative silhouette indicates substantial individual-level "
                 "overlap, so this is centroid-level descriptive separation, not a "
                 "classifier.")
    adjusted_status = {m: geometry['metrics'][m]['association_status']['label']
                       for m in METRICS}
    lines.append("6. **Are differences robust after accounting for observation geometry?** " +
                 ", ".join(f"{m}={adjusted_status[m]}" for m in METRICS) + ".")
    lines.append("7. **Does bridge length explain substantial OCV variation?** " +
                 ", ".join(
                     f"{m}: length-only R2="
                     f"{fmt(geometry['metrics'][m]['length_only_model']['r2'])}"
                     for m in METRICS) + ".")
    lines.append("8. **Does unequal availability affect the results?** " +
                 f"Complete-case retention varies by class; "
                 f"{selection['complete_case_selection_significant_count']['p_lt_0_05']}"
                 f"/{selection['complete_case_selection_significant_count']['comparisons']} "
                 f"complete-case-vs-qualified-only comparisons and "
                 f"{selection['availability_subset_significant_count']['p_lt_0_05']}"
                 f"/{selection['availability_subset_significant_count']['comparisons']} "
                 f"high-vs-low availability comparisons have p<0.05 (exploratory). "
                 "BOX_GIRDER full-OCV retention is 9/22 versus TRUSS 48/50, so "
                 "complete six-dimensional comparisons are selection-limited.")
    lines.append("9. **Are TRUSS and BOX_GIRDER distinguishable despite similar "
                 "qualification rates?** " +
                 f"Full-OCV representation: TRUSS "
                 f"{truss_box['multivariate']['complete_case_representation']['truss_full_assets']}"
                 f"/{truss_box['multivariate']['complete_case_representation']['truss_assets']}, "
                 f"BOX_GIRDER "
                 f"{truss_box['multivariate']['complete_case_representation']['box_full_assets']}"
                 f"/{truss_box['multivariate']['complete_case_representation']['box_assets']}. "
                 f"Multivariate energy distance = "
                 f"{fmt(truss_box['multivariate']['energy_distance_standardized'])}; "
                 f"two-class PERMANOVA R2 = "
                 f"{fmt((truss_box['multivariate']['permanova'] or {}).get('R2'))}, "
                 f"p = {fmt((truss_box['multivariate']['permanova'] or {}).get('p'))}. "
                 "No per-metric comparison survives Bonferroni correction; the "
                 "small BOX_GIRDER complete-case subset limits inference.")
    lines.append("10. **Which findings are robust?** The clearest associations are "
                 "A, F and S, which remain associated after geometry adjustment; "
                 "D and gamma2 are unadjusted associations that attenuate after "
                 "adjustment. All are observational.")
    lines.append("11. **Which findings remain exploratory?** Everything here is "
                 "exploratory: geometry adjustment is descriptive, small classes are "
                 "underpowered, and availability selection is present.")
    lines.append("12. **What does R2 imply for R3?** R3 should model morphology x "
                 "geometry interactions explicitly, include bridge length and support "
                 "geometry, preserve asset clustering, and treat availability as a "
                 "selection factor rather than a random missingness process.")
    traj_classes = [
        class_name for class_name in CLASS_ORDER
        if selection["representation"][class_name]["full_ocv_assets"] >= 5]
    lines.append("13. **What does R2 imply for trajectory modelling?** " +
                 ", ".join(traj_classes) +
                 " have at least five complete-case assets; trajectory modelling "
                 "must condition on geometry and availability, and BOX_GIRDER "
                 "trajectory inference is especially limited.")
    lines.append("")
    lines.append("## Class signatures (equal-asset-weighted medians)")
    lines.append("")
    lines.append("| Metric | Class | n assets | n obs | Median | IQR | Missingness |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for metric in METRICS:
        for row in metric_rows[metric]:
            lines.append(f"| {metric} | {row['morphology_class']} | "
                         f"{row['n_assets_contributing']} | "
                         f"{row['n_observations_eligible']} | "
                         f"{fmt(row['median_of_asset_medians'])} | "
                         f"{fmt(row['iqr'])} | {pct(row['missingness_fraction'])} |")
    lines.append("")
    lines.append("### Size and support context for A and F")
    lines.append("")
    lines.append("A and F are raw cell counts and are sensitive to bridge size and "
                 "support area. They are reported with median bridge length and median "
                 "eligible support cells; the geometry-adjusted models include log "
                 "length and log support cells as covariates.")
    lines.append("")
    lines.append("| Class | Median length (m) | Median support cells | Median A | Median F |")
    lines.append("|---|---:|---:|---:|---:|")
    for class_name in CLASS_ORDER:
        a_row = next(row for row in metric_rows["A"]
                     if row["morphology_class"] == class_name)
        f_row = next(row for row in metric_rows["F"]
                     if row["morphology_class"] == class_name)
        lines.append(f"| {class_name} | {fmt(a_row['median_bridge_length_m'], 1)} | "
                     f"{fmt(a_row['median_support_cells'], 1)} | "
                     f"{fmt(a_row['median_of_asset_medians'])} | "
                     f"{fmt(f_row['median_of_asset_medians'])} |")
    lines.append("")
    lines.append("## Multivariate separation")
    lines.append("")
    lines.append(f"- Raw PERMANOVA: R2={fmt((multivariate.get('permanova') or {}).get('R2'))}, "
                 f"p={fmt((multivariate.get('permanova') or {}).get('p'))}, "
                 f"pseudo-F={fmt((multivariate.get('permanova') or {}).get('pseudo_F'))}")
    adj = geometry.get("multivariate_adjustment", {}).get(
        "geometry_adjusted_permanova") or {}
    lines.append(f"- Geometry-adjusted PERMANOVA: R2={fmt(adj.get('R2'))}, "
                 f"p={fmt(adj.get('p'))}, pseudo-F={fmt(adj.get('pseudo_F'))}")
    lines.append(f"- Silhouette (descriptive): {fmt((multivariate.get('silhouette') or {}).get('mean'))}")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Observational design; morphology is confounded with acquisition "
                 "geometry and bridge length.")
    lines.append("- One observation-geometry group per asset; geometry cannot be "
                 "separated from the asset variance component.")
    lines.append("- Small classes (BEAM 16, BOX_GIRDER 22) limit adjusted inference.")
    lines.append("- P is available only with exact compatible persistence; partial "
                 "availability is not imputed.")
    lines.append("- No structural condition, damage, or causal physical mechanism is "
                 "inferred.")
    lines.append("")
    lines.append("## Outputs")
    lines.append("")
    lines.append("All artifacts are in `analysis/r2_ocv_signatures_v1/`; "
                 "see `manifest.json` for hashes and `validation.json` for checks.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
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


def run(args) -> dict:
    roots = resolve_roots(args)
    population = roots["population_root"]
    r1_root = roots["r1_root"]
    out = roots["output_root"]
    figures_dir = out / "figures"
    provenance_dir = out / "provenance"
    figures_dir.mkdir(parents=True, exist_ok=True)
    provenance_dir.mkdir(parents=True, exist_ok=True)

    population_info = verify_population(population)
    r1_info = verify_r1(r1_root)
    morphology_info = load_morphology(r1_root, roots["morphology_root"])
    contracts = contract_sources(roots["platform_root"])
    r1_reference = verify_r1_reference(r1_root)
    r1_tables = load_r1_tables(r1_root)
    presence = load_metric_presence(population)
    records_b, records_c, presence_counts = load_records(
        population, r1_tables, morphology_info["mapping"], presence)
    asset_rows = build_asset_rows(records_b, records_c,
                                  morphology_info["mapping"],
                                  r1_tables["assets"])
    complete_case = sum(1 for row in asset_rows if row["mv_complete"])

    source_paths = [
        population / "manifest.json",
        population / "results" / "corrected_ocv_acquisitions.csv",
        population / "results" / "corrected_ocv_assets.csv",
        r1_root / "manifest.json",
        r1_root / "morphology_mapping.json",
        r1_root / "observation_coverage.csv",
        roots["morphology_root"] / "morphology_population.csv",
        roots["morphology_root"] / "morphology_sample_freeze_v1.json",
    ]
    before_hashes = {str(path): file_sha256(path) for path in source_paths
                     if path.is_file()}

    univariate_rows, univariate_tests = univariate_signatures(
        asset_rows, records_b, records_c)
    variance = variance_decomposition(asset_rows, records_b, records_c)
    multivariate, separation, standardized, labels = multivariate_analysis(
        asset_rows, records_b, records_c)
    geometry = geometry_adjustment(asset_rows, records_b, records_c,
                                   standardized, labels)
    selection = selection_bias(asset_rows, records_b, records_c)
    truss_box = truss_box_comparison(asset_rows, records_b, records_c,
                                     standardized, labels, geometry)
    stats = statistical_summary(univariate_tests, geometry, multivariate,
                                truss_box, variance)

    after_hashes = {str(path): file_sha256(path) for path in source_paths
                    if path.is_file()}
    population_info["source_hashes_before"] = before_hashes
    population_info["source_hashes_after"] = after_hashes
    population_info["source_hashes_unchanged"] = before_hashes == after_hashes
    freeze_info = historical_freeze_info()
    freeze_hash = freeze_info["sha256"]

    eligibility = {
        "schema": "paper3-r2-population-eligibility/1",
        "population_a": 25887,
        "population_b": len(records_b),
        "population_b_available": sum(1 for record in records_b
                                      if record["full_ocv"]),
        "population_b_partial": sum(1 for record in records_b
                                    if not record["full_ocv"]),
        "population_c": len(records_c),
        "complete_case_assets": complete_case,
        "metric_presence": presence_counts,
        "class_representation": {
            class_name: {
                "all_assets": CLASS_COUNTS[class_name],
                "qualified_assets": sum(
                    1 for row in asset_rows
                    if row["morphology_class"] == class_name
                    and row["n_qualified_obs"] > 0),
                "full_ocv_assets": sum(
                    1 for row in asset_rows
                    if row["morphology_class"] == class_name
                    and row["n_full_obs"] > 0),
            } for class_name in CLASS_ORDER},
        "notes": [
            "Population B = AVAILABLE + PARTIALLY_AVAILABLE qualified masks.",
            "Population C = AVAILABLE with all six dimensions.",
            "P is not imputed for PARTIALLY_AVAILABLE observations.",
        ],
    }

    input_inventory = {
        "schema": "paper3-r2-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "roots": {key: str(value) for key, value in roots.items()
                  if key != "output_root"},
        "population": {
            "canonical_full_run_sha256": population_info[
                "canonical_full_run_sha256"],
            "manifest_sha256": population_info["manifest_sha256"],
            "counts": population_info["counts"],
            "result_files": population_info["result_files"],
        },
        "r1": {
            "canonical_result_sha256": r1_info["canonical_result_sha256"],
            "manifest_sha256": r1_info["manifest_sha256"],
            "artifacts_checked": r1_info["artifacts_checked"],
            "figures_checked": r1_info["figures_checked"],
            "validation_status": r1_info["validation_status"],
            "status": r1_info["status"],
        },
        "morphology": {
            "population_sha256": morphology_info["population_sha256"],
            "sample_freeze_sha256": morphology_info["sample_freeze_sha256"],
            "selected_ids_sha256": morphology_info["selected_ids_sha256"],
            "class_counts": morphology_info["class_counts"],
            "taxonomy_contract": morphology_info["taxonomy_contract"],
            "sampling_contract": morphology_info["sampling_contract"],
        },
        "contract_sources": contracts,
        "r1_reference_findings": r1_reference,
        "source_hashes_before": before_hashes,
        "source_hashes_after": after_hashes,
        "source_hashes_unchanged": population_info["source_hashes_unchanged"],
    }

    morphology_mapping = {
        "schema": "paper3-r2-morphology-mapping/1",
        "analysis_id": ANALYSIS_ID,
        "classification": "structure_class",
        "single_label": True,
        "class_order": CLASS_ORDER,
        "class_counts": morphology_info["class_counts"],
        "taxonomy_definitions": morphology_info["taxonomy_definitions"],
        "selected_ids_sha256": morphology_info["selected_ids_sha256"],
        "assets": [morphology_info["mapping"][asset]
                   for asset in sorted(morphology_info["mapping"],
                                       key=lambda a: (
                                           morphology_info["mapping"][a][
                                               "structure_class"], a))],
    }

    metric_contract = {
        "schema": "paper3-r2-metric-contract/1",
        "analysis_id": ANALYSIS_ID,
        "contract_id": "erlking-ocv-observation/2",
        "contract_version": "2",
        "implementation": "erlking-ocv-v2/1",
        "profile": "PEAK_MEDIAN_NUMPY_V1/1",
        "gamma2_convention": "GAMMA2_RAW_AND_FLOOR_CORRECTED_UNCLAMPED",
        "persistence_convention": "MASK_CELL_FREQUENCY",
        "persistence_domain": "EXACT_COMPATIBLE_SERIES_ONLY",
        "definitions": {
            "A": {"definition": "COUNT_OF_SELECTED_OCV_ECHO_CELLS",
                  "units": "cells", "range": "integer >= 2",
                  "source": "contracts/evidence/ocv_v2.go OCVADefinitionV2"},
            "D": {"definition":
                  "A_DIVIDED_BY_SELECTED_MASK_BOUNDING_BOX_AREA",
                  "units": "dimensionless ratio", "range": "[0,1]",
                  "source": "contracts/evidence/ocv_v2.go OCVDDefinitionV2"},
            "F": {"definition":
                  "COUNT_OF_8_CONNECTED_SELECTED_MASK_COMPONENTS",
                  "units": "components", "range": "integer >= 1",
                  "source": "contracts/evidence/ocv_v2.go OCVFDefinitionV2"},
            "S": {"definition":
                  "EUCLIDEAN_CELL_DISTANCE_MASK_CENTROID_TO_REGISTERED_PEAK",
                  "units": "common-grid cells", "range": ">= 0",
                  "source": "contracts/evidence/ocv_v2.go OCVSDefinitionV2"},
            "P": {"definition":
                  "MEAN_CELL_RECURRENCE_FREQUENCY_OVER_SELECTED_MASK_CELLS",
                  "units": "dimensionless fraction", "range": "[0,1]",
                  "eligibility": "exact compatible persistence series only",
                  "source": "contracts/evidence/ocv_v2.go OCVPDefinitionV2; persistence.go"},
            "gamma2": {
                "definition": "FLOOR_CORRECTED_GAMMA2",
                "formula": "(N*raw_gamma2 - 1)/(N - 1), raw_gamma2 = |sum(z)|^2/(N*sum(|z|^2))",
                "units": "dimensionless", "range": "<= 1, unclamped lower",
                "note": "NOT interferometric coherence; do not relabel.",
                "source": "contracts/evidence/ocv.go OCVGamma2FloorCorrectionDefinition; coherence.go"},
        },
        "eligibility": {
            "population_b": "qualified OCV mask; A,D,F,S,gamma2 present; P absent unless full",
            "population_c": "OCV AVAILABLE; all six dimensions present",
            "missing_policy": "no imputation; missing values remain UNAVAILABLE",
        },
        "diagnostic_transformations": {
            "multivariate_standardization":
                "robust median/IQR (1.349) scaling; raw values preserved",
            "covariates": "log(length), log(support cells), centered incidence, "
                          "orbit direction, subswath dummies, sin/cos(2*azimuth)",
        },
        "comparison_families": {
            "univariate_six_metrics": 6,
            "geometry_adjusted_six_metrics": 6,
            "truss_box_six_metrics": 6,
        },
        "source_files": contracts,
    }

    # Write artifacts.
    write_json(out / "input_inventory.json", input_inventory)
    write_json(out / "morphology_mapping.json", morphology_mapping)
    write_json(out / "metric_contract.json", metric_contract)
    write_json(out / "population_eligibility.json", eligibility)
    write_json(out / "variance_decomposition.json", variance)
    write_json(out / "multivariate_signatures.json", multivariate)
    write_json(out / "morphology_separation.json", separation)
    write_json(out / "geometry_adjustment.json", geometry)
    write_json(out / "selection_bias_analysis.json", selection)
    write_json(out / "truss_box_girder_comparison.json", truss_box)
    write_json(out / "statistical_summary.json", stats)

    asset_fields = [
        "asset_id", "morphology_class", "structure_family", "material_class",
        "length_m", "bridge_azimuth_deg", "orbit_direction", "relative_orbit",
        "subswath", "incidence_mid_deg", "support_cells_median",
        "n_total_observations", "n_qualified_obs", "n_full_obs",
        "complete_case",
    ]
    for metric in METRICS:
        asset_fields += [f"{metric}_n", f"{metric}_median", f"{metric}_mean",
                         f"{metric}_sd", f"{metric}_iqr", f"{metric}_mad",
                         f"{metric}_min", f"{metric}_max",
                         f"{metric}_source_population"]
    for metric in COMPLETE_METRICS:
        asset_fields.append(f"mv_{metric}_median")
    asset_fields.append("mv_complete")
    write_csv(out / "asset_signatures.csv", asset_fields, asset_rows)

    univariate_fields = [
        "morphology_class", "metric", "metric_source_population",
        "class_assets", "n_assets_contributing", "n_observations_eligible",
        "missingness_fraction", "median_of_asset_medians",
        "mean_of_asset_medians", "sd_of_asset_medians", "q1", "q3", "iqr",
        "mad", "min", "max", "robust_dispersion",
        "median_bridge_length_m", "median_support_cells",
        "observation_weighted_median", "observation_weighted_mean",
        "asset_outliers_1_5_iqr", "between_class_kruskal_H",
        "between_class_kruskal_p", "between_class_epsilon_squared",
    ]
    write_csv(out / "univariate_signatures.csv", univariate_fields,
              univariate_rows)

    figures = generate_figures(asset_rows, univariate_rows, variance,
                               multivariate, geometry, truss_box, selection,
                               figures_dir)

    validation = validate(population_info, r1_info, records_b, records_c,
                          asset_rows, complete_case, multivariate, variance,
                          freeze_hash)
    write_json(out / "validation.json", validation)
    with open(out / "report.md", "w", encoding="utf-8") as handle:
        handle.write(build_report(population_info, eligibility,
                                  univariate_rows, geometry, multivariate,
                                  separation, selection, truss_box, stats,
                                  variance))

    artifact_names = [
        "input_inventory.json", "morphology_mapping.json",
        "metric_contract.json", "population_eligibility.json",
        "asset_signatures.csv", "univariate_signatures.csv",
        "variance_decomposition.json", "multivariate_signatures.json",
        "morphology_separation.json", "geometry_adjustment.json",
        "selection_bias_analysis.json", "truss_box_girder_comparison.json",
        "statistical_summary.json", "validation.json", "report.md",
    ]
    artifact_hashes = {
        name: {"bytes": (out / name).stat().st_size,
               "sha256": file_sha256(out / name)}
        for name in artifact_names
    }
    canonical_body = {
        "schema": MANIFEST_SCHEMA,
        "analysis_id": ANALYSIS_ID,
        "input": {
            "population_canonical_full_run_sha256": POPULATION_CANONICAL,
            "r1_canonical_result_sha256": R1_CANONICAL,
            "morphology_population_sha256":
                morphology_info["population_sha256"],
            "morphology_sample_freeze_sha256":
                morphology_info["sample_freeze_sha256"],
            "metric_contract_sha256":
                artifact_hashes["metric_contract.json"]["sha256"],
        },
        "counts": {
            "assets": 238,
            "population_a": 25887,
            "population_b": len(records_b),
            "population_c": len(records_c),
            "complete_case_assets": complete_case,
            "classes": len(CLASS_ORDER),
        },
        "artifacts": artifact_hashes,
        "figures": figures,
        "status": validation["status"],
    }
    canonical_result_sha256 = sha256_json(canonical_body)
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical_result_sha256
    manifest["manifest_sha256"] = sha256_json(manifest)
    manifest["paths"] = {
        "population_root": str(population),
        "r1_root": str(r1_root),
        "platform_root": str(roots["platform_root"]),
    }
    write_json(out / "manifest.json", manifest)

    write_json(provenance_dir / "input_provenance.json", input_inventory)
    write_json(provenance_dir / "analysis_environment.json", {
        "schema": "paper3-r2-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "scipy": __import__("scipy").__version__,
        "matplotlib": __import__("matplotlib").__version__,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "permutation_replicates": PERMUTATION_REPLICATES,
        "deterministic": True,
        "timestamps_in_canonical_outputs": False,
    })
    write_json(provenance_dir / "freeze_boundary.json", {
        "schema": "paper3-r2-freeze-boundary/1",
        "historical_analysis_sha256": freeze_hash,
        "r1_canonical_result_sha256": R1_CANONICAL,
        "registered_additive_directories":
            freeze_info["allowed_additive_dirs"],
        "status": "PASS" if freeze_hash ==
        "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"
        else "FAIL",
    })

    return {
        "status": "DONE" if validation["status"] == "PASS" else "BLOCKED_REGRESSION",
        "output_dir": str(out),
        "canonical_result_sha256": canonical_result_sha256,
        "manifest_sha256": manifest["manifest_sha256"],
        "validation_status": validation["status"],
        "counts": canonical_body["counts"],
        "figures": len(figures),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="r2_ocv_signatures.py")
    parser.add_argument("--research-root", default="/home/projects/research/morphology")
    parser.add_argument("--platform-root", default="/home/projects/observability-platform")
    parser.add_argument("--output-dir", default=".")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except R2Error as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "DONE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
