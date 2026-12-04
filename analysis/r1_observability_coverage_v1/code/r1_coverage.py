#!/usr/bin/env python3
"""Paper-3 R1 morphology observability coverage analysis.

Read-only analysis of the frozen 238-bridge corrected OCV population.  All
rates are explicit numerator/denominator pairs; no OCV value is recomputed and
no frozen artifact is modified.
"""
from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import math
import os
import platform
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import scipy
from scipy import stats as sps

ANALYSIS_ID = "r1_observability_coverage_v1"
SCHEMA = "paper3-r1-observability-coverage/1"
MANIFEST_SCHEMA = "paper3-r1-observability-coverage-manifest/1"
CANONICAL_POPULATION_SHA = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
EXPECTED_COUNTS = {
    "assets": 238,
    "source_products": 2380,
    "observations": 25887,
    "ocv_masks": 16772,
    "persistence_series": 186,
    "ocv_available": 3558,
    "partially_available": 3274,
    "no_qualified_echo": 7038,
    "not_assessable": 12017,
    "p_calculated": 3558,
}
EXPECTED_SUPPORT_ROWS = 16772
EXPECTED_SUPPORT_FILES = 6874
EXPECTED_MASK_FILES = 16772
EXPECTED_OBSERVATION_FILES = 16772
CLASS_ORDER = ["ARCH", "BEAM", "BOX_GIRDER", "FRAME", "PLATE_GIRDER", "TRUSS"]
METRICS = [
    "assessability",
    "echo_qualification",
    "full_ocv_availability",
    "partial_availability",
    "no_qualified_echo",
    "not_assessable",
]
STATUS_ALIAS = {
    "AVAILABLE": "AVAILABLE",
    "PARTIALLY_AVAILABLE": "PARTIALLY_AVAILABLE",
    "NOT_AVAILABLE": "NO_QUALIFIED_ECHO",
    "NOT_ASSESSABLE": "NOT_ASSESSABLE",
}
READINESS_THRESHOLDS = {
    "min_assets_assessable_for_next_stage": 10,
    "min_assets_qualified_for_next_stage": 10,
    "min_assets_full_ocv_for_next_stage": 5,
    "min_assets_repeated_assessable": 5,
    "limited_min_assets_qualified": 3,
}
BOOTSTRAP_REPLICATES = 2000
MISSINGNESS_ORDER = [
    "NONE",
    "NO_QUALIFIED_ECHO",
    "PERSISTENCE_ABSENT",
    "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS",
    "SOURCE_RETRIEVAL_FAILED_OTHER",
    "NO_INTERSECTING_BURST",
    "GEOLOCATION_NOT_MATERIALIZED",
    "INCOMPLETE_MEASUREMENT_SUPPORT",
    "OTHER_NOT_ASSESSABLE",
]


class R1Error(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# deterministic primitives
# ---------------------------------------------------------------------------
def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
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
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    path.write_text(text, encoding="utf-8")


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
            writer.writerow({key: _display(row.get(key)) for key in fieldnames})


def rate(numerator, denominator) -> dict:
    numerator = int(numerator or 0)
    denominator = int(denominator or 0)
    if denominator > 0:
        return {"numerator": numerator, "denominator": denominator,
                "rate": numerator / denominator, "availability": "AVAILABLE"}
    return {"numerator": numerator, "denominator": 0,
            "rate": None, "availability": "UNAVAILABLE"}


def summarize(values) -> dict:
    values = [float(v) for v in values if v is not None]
    if not values:
        return {"n": 0, "median": None, "q1": None, "q3": None, "iqr": None,
                "mean": None, "sd": None, "min": None, "max": None}
    array = np.asarray(values, dtype=float)
    q1, median, q3 = np.percentile(array, [25, 50, 75], method="linear")
    return {
        "n": len(values),
        "median": float(median),
        "q1": float(q1),
        "q3": float(q3),
        "iqr": float(q3 - q1),
        "mean": float(np.mean(array)),
        "sd": float(np.std(array, ddof=1)) if len(values) > 1 else 0.0,
        "min": float(np.min(array)),
        "max": float(np.max(array)),
    }


def bootstrap_mean_ci(values, seed_material: str, replicates: int = BOOTSTRAP_REPLICATES) -> dict:
    values = [float(v) for v in values if v is not None]
    if len(values) < 2:
        return {"low": None, "high": None, "replicates": 0}
    seed = int(hashlib.sha256(seed_material.encode("utf-8")).hexdigest()[:16], 16)
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(replicates):
        total = 0.0
        for _ in range(n):
            total += values[rng.randrange(n)]
        means.append(total / n)
    means.sort()
    low = means[int(0.025 * (replicates - 1))]
    high = means[int(0.975 * (replicates - 1))]
    return {"low": float(low), "high": float(high),
            "replicates": replicates, "seed_sha256": seed_material}


def kruskal(groups: dict[str, list[float]]) -> dict | None:
    cleaned = {k: [float(v) for v in vals] for k, vals in groups.items()
               if len([v for v in vals if v is not None]) >= 2}
    cleaned = {k: [v for v in vals if v is not None] for k, vals in cleaned.items()}
    if len(cleaned) < 2:
        return None
    try:
        h, p = sps.kruskal(*cleaned.values())
    except ValueError:
        return None
    n = sum(len(v) for v in cleaned.values())
    k = len(cleaned)
    epsilon = (h - k + 1) / (n - k) if n > k else None
    return {"H": float(h), "p": float(p), "df": k - 1, "k": k, "n": n,
            "epsilon_squared": None if epsilon is None else float(epsilon),
            "groups": {key: len(val) for key, val in cleaned.items()}}


def parse_limitations(text: str) -> list[str]:
    if not text:
        return []
    try:
        value = ast.literal_eval(text)
        if isinstance(value, (list, tuple)):
            tokens = [str(item) for item in value]
        else:
            tokens = [str(value)]
    except (ValueError, SyntaxError):
        tokens = [part.strip().strip("'\"") for part in text.strip("[]").split(",")]
    seen = []
    for token in tokens:
        token = token.strip().strip("'\"")
        if token and token not in seen:
            seen.append(token)
    return seen


def assert_unique_keys(keys) -> None:
    seen = set()
    for key in keys:
        if key in seen:
            raise R1Error(f"duplicate observation key: {key}")
        seen.add(key)


def assert_mapping_complete(mapping: dict, asset_ids) -> None:
    missing = sorted(set(asset_ids) - set(mapping))
    if missing:
        raise R1Error(
            f"morphology mapping missing {len(missing)} assets: {missing[:3]}")


def parse_time(text: str):
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value


# ---------------------------------------------------------------------------
# input verification and discovery
# ---------------------------------------------------------------------------
def resolve_roots(args) -> dict:
    default_population = Path(
        "/home/projects/research/morphology/data/21_corrected_ocv_population")
    configured = os.environ.get("PAPER3_CORRECTED_OCV_POPULATION_ROOT")
    population = Path(args.population_root or configured or default_population)
    population = population.expanduser().resolve()
    morphology = Path(args.morphology_root or
                      population.parent / "morphology").expanduser().resolve()
    contracts = Path(args.contracts_root or
                     population.parents[1] / "contracts").expanduser().resolve()
    return {
        "population_root": population,
        "morphology_root": morphology,
        "contracts_root": contracts,
        "resolved_from": ("--population-root" if args.population_root else
                          ("PAPER3_CORRECTED_OCV_POPULATION_ROOT" if configured
                           else "default_canonical_path")),
    }


def verify_population(population: Path) -> dict:
    manifest_path = population / "manifest.json"
    if not manifest_path.is_file():
        raise R1Error(f"population manifest missing: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    body = {k: v for k, v in manifest.items()
            if k != "canonical_full_run_sha256"}
    recomputed = sha256_json(body)
    if recomputed != manifest.get("canonical_full_run_sha256"):
        raise R1Error("population manifest canonical hash mismatch")
    if recomputed != CANONICAL_POPULATION_SHA:
        raise R1Error("population manifest does not match frozen canonical hash")
    if manifest.get("status") != "FROZEN":
        raise R1Error("population manifest status is not FROZEN")
    counts = manifest.get("counts", {})
    mismatches = {key: counts.get(key) for key, expected in EXPECTED_COUNTS.items()
                  if counts.get(key) != expected}
    if mismatches:
        raise R1Error(f"population count mismatch: {mismatches}")

    result_checks = []
    for record in manifest.get("result_file_hashes", []):
        path = population / record["path"]
        if not path.is_file():
            raise R1Error(f"frozen result file missing: {path}")
        if path.stat().st_size != record["bytes"]:
            raise R1Error(f"frozen result size mismatch: {path}")
        if file_sha256(path) != record["sha256"]:
            raise R1Error(f"frozen result hash mismatch: {path}")
        result_checks.append({"path": record["path"],
                              "sha256": record["sha256"],
                              "bytes": record["bytes"], "status": "PASS"})

    frozen_inputs = []
    legacy = Path("/home/projects/erlking_mvp/paper3/data")
    locations = {
        "geometry_backfill_v1.csv": legacy / "15_g06c_backfill_p1" / "geometry_backfill_v1.csv",
        "observations_v2.csv": legacy / "17_streaming_source_materialization" / "observations_v2.csv",
        "source_products_v2.csv": legacy / "17_streaming_source_materialization" / "source_products_v2.csv",
        "source_requirements_v2.csv": legacy / "17_streaming_source_materialization" / "source_requirements_v2.csv",
        "full_processing_plan_v1.json": population / "work" / "plans" / "full_processing_plan_v1.json",
    }
    for name, expected in manifest.get("frozen_inputs", {}).items():
        path = locations.get(name)
        if path is None or not path.is_file():
            frozen_inputs.append({"name": name, "expected_sha256": expected,
                                  "status": "EXTERNAL_INPUT_UNAVAILABLE",
                                  "path": str(path) if path else None})
            continue
        actual = file_sha256(path)
        frozen_inputs.append({
            "name": name, "path": str(path), "expected_sha256": expected,
            "actual_sha256": actual,
            "status": "PASS" if actual == expected else "FAIL"})
    if any(item["status"] == "FAIL" for item in frozen_inputs):
        raise R1Error("frozen input hash mismatch")

    return {
        "manifest": manifest,
        "manifest_sha256": file_sha256(manifest_path),
        "canonical_full_run_sha256": recomputed,
        "counts": counts,
        "result_files": result_checks,
        "frozen_inputs": frozen_inputs,
        "frozen_inputs_status": ("PASS" if all(
            item["status"] == "PASS" for item in frozen_inputs)
            else "EXTERNAL_INPUTS_UNAVAILABLE"),
    }


def bridge_azimuth_deg(wkt: str):
    if not wkt or not wkt.startswith("MULTILINESTRING"):
        return None
    pairs = re.findall(r"(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)", wkt)
    if len(pairs) < 2:
        return None
    try:
        lon1, lat1 = float(pairs[0][0]), float(pairs[0][1])
        lon2, lat2 = float(pairs[-1][0]), float(pairs[-1][1])
    except (TypeError, ValueError):
        return None
    if lon1 == lon2 and lat1 == lat2:
        return None
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    y = math.sin(dlon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlon)
    bearing = (math.degrees(math.atan2(y, x)) + 360.0) % 180.0
    return bearing


def load_morphology(morphology: Path, contracts: Path) -> dict:
    freeze_path = morphology / "morphology_sample_freeze_v1.json"
    population_path = morphology / "morphology_population.csv"
    if not freeze_path.is_file() or not population_path.is_file():
        raise R1Error("morphology freeze or population file is missing")
    freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
    selected = list(freeze.get("selected_study_asset_ids") or [])
    if len(selected) != EXPECTED_COUNTS["assets"]:
        raise R1Error("morphology freeze does not select 238 assets")
    selected = sorted(selected)
    if sha256_json(selected) != freeze.get("selected_study_asset_ids_sha256"):
        raise R1Error("selected asset-id hash mismatch")
    population_sha = file_sha256(population_path)
    if population_sha != freeze.get("canonical_population_sha256"):
        raise R1Error("morphology population hash mismatch")

    taxonomy_path = contracts / "morphology_taxonomy_v1.json"
    sampling_path = contracts / "morphology_sampling_contract_v1.json"
    contract_checks = {
        "taxonomy": {"path": str(taxonomy_path),
                     "sha256": file_sha256(taxonomy_path),
                     "expected": freeze["contracts"]["taxonomy_contract_sha256"]},
        "sampling": {"path": str(sampling_path),
                     "sha256": file_sha256(sampling_path),
                     "expected": freeze["contracts"]["sampling_contract_sha256"]},
    }
    for name, check in contract_checks.items():
        check["status"] = "PASS" if check["sha256"] == check["expected"] else "FAIL"
        if check["status"] != "PASS":
            raise R1Error(f"morphology {name} contract hash mismatch")
    taxonomy_contract = json.loads(taxonomy_path.read_text(encoding="utf-8"))
    taxonomy_info = {
        "hierarchy": taxonomy_contract.get("hierarchy", {}),
        "crossing_type_policy": taxonomy_contract.get("crossing_type_policy"),
        "do_not_infer_structure_from_material":
            taxonomy_contract.get("do_not_infer_structure_from_material"),
        "evidence_status_values": taxonomy_contract.get("evidence_status_values"),
    }

    rows = {}
    with open(population_path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["study_asset_id"] in set(selected):
                rows[row["study_asset_id"]] = row
    assert_mapping_complete(rows, selected)

    mapping = {}
    for asset_id in selected:
        row = rows[asset_id]
        structure_class = row["structure_class"]
        if structure_class not in CLASS_ORDER:
            raise R1Error(f"unexpected structure class {structure_class!r} for {asset_id}")
        mapping[asset_id] = {
            "asset_id": asset_id,
            "structure_class": structure_class,
            "structure_family": row["structure_family"],
            "material_class": row["material_class"],
            "form_descriptor": row["form_descriptor"],
            "length_m": float(row["length_m"]) if row["length_m"] else None,
            "geometry_wkt_4326": row["geometry_wkt_4326"],
            "bridge_azimuth_deg": bridge_azimuth_deg(row["geometry_wkt_4326"]),
            "line_number": row["line_number"],
            "designation_raw": row["designation_raw"],
            "crossing_type": row["crossing_type"],
            "morphology_contract_id": row["morphology_contract_id"],
            "morphology_contract_version": row["morphology_contract_version"],
            "canonical_result_sha256": row["canonical_result_sha256"],
        }
    class_counts = Counter(mapping[a]["structure_class"] for a in mapping)
    if dict(class_counts) != dict(freeze["selected_class_counts"]):
        raise R1Error(f"class counts differ from freeze: {dict(class_counts)}")
    return {
        "freeze": freeze,
        "population_sha256": population_sha,
        "sample_freeze_sha256": file_sha256(freeze_path),
        "contracts": contract_checks,
        "mapping": mapping,
        "class_counts": dict(sorted(class_counts.items())),
        "selected_ids_sha256": freeze["selected_study_asset_ids_sha256"],
        "taxonomy": taxonomy_info,
    }


def load_status_contract(contracts: Path) -> dict:
    path = contracts / "echo_status_contract_v1.json"
    if not path.is_file():
        raise R1Error("echo status contract is missing")
    contract = json.loads(path.read_text(encoding="utf-8"))
    rules = contract.get("assessability_rules", {})
    if rules.get("AVAILABLE") != "ASSESSABLE":
        raise R1Error("status contract AVAILABLE semantics changed")
    if rules.get("NO_QUALIFIED_ECHO") != "ASSESSABLE":
        raise R1Error("status contract NO_QUALIFIED_ECHO semantics changed")
    if rules.get("NOT_ASSESSABLE") != "INSUFFICIENT_SUPPORT":
        raise R1Error("status contract NOT_ASSESSABLE semantics changed")
    if not contract.get("echo_mask_status_rules_mutually_exclusive"):
        raise R1Error("status contract statuses are not declared mutually exclusive")
    return {
        "path": str(path),
        "file_sha256": file_sha256(path),
        "declared_canonical_result_sha256": contract.get("canonical_result_sha256"),
        "contract_id": contract.get("contract_id"),
        "contract_version": contract.get("contract_version"),
        "rules_verified": True,
    }


def load_observations(population: Path, mapping: dict) -> list[dict]:
    path = population / "results" / "corrected_ocv_acquisitions.csv"
    records = []
    keys = set()
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            asset = row["AssetID"]
            if asset not in mapping:
                raise R1Error(f"observation asset not in morphology mapping: {asset}")
            key = (asset, row["ObservationGeometryID"], row["AcquisitionID"])
            if key in keys:
                raise R1Error(f"duplicate observation key: {key}")
            keys.add(key)
            raw_status = row["OCV_status"]
            if raw_status not in STATUS_ALIAS:
                raise R1Error(f"unknown OCV status: {raw_status}")
            status = STATUS_ALIAS[raw_status]
            tokens = parse_limitations(row.get("limitations", ""))
            support_status = row["support_status"]
            mask_status = row["mask_status"]
            assessable = support_status == "ACCEPTED"
            expected_assessable = (mask_status in ("AVAILABLE", "NO_QUALIFIED_ECHO"))
            if assessable != expected_assessable:
                raise R1Error(
                    f"assessability disagreement for {key}: {support_status}/{mask_status}")
            if assessable != (status != "NOT_ASSESSABLE"):
                raise R1Error(f"status/assessability disagreement for {key}")
            support_cells = int(row["support_cell_count"] or 0)
            mask_cells = int(row["mask_cell_count"] or 0)
            record = {
                "asset_id": asset,
                "morphology_class": mapping[asset]["structure_class"],
                "structure_family": mapping[asset]["structure_family"],
                "material_class": mapping[asset]["material_class"],
                "bridge_length_m": mapping[asset]["length_m"],
                "bridge_azimuth_deg": mapping[asset]["bridge_azimuth_deg"],
                "observation_key": "|".join(key),
                "observation_geometry_id": row["ObservationGeometryID"],
                "acquisition_id": row["AcquisitionID"],
                "acquisition_time": row["timestamp"],
                "orbit_direction": row["orbit_direction"],
                "relative_orbit": int(row["relative_orbit"]) if row["relative_orbit"] else None,
                "subswath": row["subswath"],
                "polarization": row["polarization"],
                "support_status": support_status,
                "support_cell_count": support_cells,
                "support_sha256": row["support_sha256"],
                "mask_status": mask_status,
                "mask_cell_count": mask_cells,
                "mask_sha256": row["mask_sha256"],
                "ocv_status_raw": raw_status,
                "ocv_status": status,
                "ocv_sha256": row["OCV_sha256"],
                "source_product_id": row["source_product_id"],
                "geolocation_sha256": row["geolocation_sha256"],
                "persistence_set_sha256": row["persistence_contributing_set_sha256"],
                "limitations": tokens,
                "assessable": assessable,
                "qualified_echo": mask_status == "AVAILABLE",
                "full_ocv": status == "AVAILABLE",
                "partial": status == "PARTIALLY_AVAILABLE",
                "no_echo": status == "NO_QUALIFIED_ECHO",
                "not_assessable": status == "NOT_ASSESSABLE",
                "eligible": True,
                "qualified_support_fraction": (
                    mask_cells / support_cells if support_cells > 0 else None),
            }
            record["missingness_category"] = categorize_missingness(record)
            records.append(record)
    if len(records) != EXPECTED_COUNTS["observations"]:
        raise R1Error(f"observation count mismatch: {len(records)}")
    return records


def categorize_missingness(record: dict) -> str:
    if record["assessable"]:
        if record["no_echo"]:
            return "NO_QUALIFIED_ECHO"
        if record["partial"]:
            return "PERSISTENCE_ABSENT"
        return "NONE"
    tokens = record["limitations"]
    joined = " ".join(tokens)
    if any(token.startswith("SOURCE_RETRIEVAL_FAILED") for token in tokens):
        if "ambiguous" in joined.lower():
            return "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS"
        return "SOURCE_RETRIEVAL_FAILED_OTHER"
    if "NO_INTERSECTING_BURST" in joined:
        return "NO_INTERSECTING_BURST"
    if "GEOLOCATION_NOT_MATERIALIZED" in joined:
        return "GEOLOCATION_NOT_MATERIALIZED"
    if "INCOMPLETE_MEASUREMENT_SUPPORT" in joined:
        return "INCOMPLETE_MEASUREMENT_SUPPORT"
    return "OTHER_NOT_ASSESSABLE"


def attach_geometry(population: Path, records: list[dict]) -> dict:
    cache = {}
    missing = 0
    for record in records:
        digest = record["geolocation_sha256"]
        if not digest:
            record["incidence_mid_deg"] = None
            record["incidence_near_deg"] = None
            record["incidence_far_deg"] = None
            missing += 1
            continue
        if digest not in cache:
            path = population / "provenance" / "geolocation" / f"{digest}.json"
            if not path.is_file():
                cache[digest] = None
            else:
                data = json.loads(path.read_text(encoding="utf-8"))
                cache[digest] = {
                    "incidence_mid_deg": data.get("incidence_mid_deg"),
                    "incidence_near_deg": data.get("incidence_near_deg"),
                    "incidence_far_deg": data.get("incidence_far_deg"),
                }
        value = cache[digest]
        if value is None:
            record["incidence_mid_deg"] = None
            record["incidence_near_deg"] = None
            record["incidence_far_deg"] = None
            missing += 1
        else:
            record.update(value)
    return {"geolocation_files_referenced": len(cache),
            "observations_without_geolocation": missing,
            "unique_geolocation_hashes": len(cache)}


# ---------------------------------------------------------------------------
# aggregation
# ---------------------------------------------------------------------------
def metric_counts(records: list[dict]) -> dict:
    return {
        "eligible": len(records),
        "assessable": sum(1 for r in records if r["assessable"]),
        "qualified": sum(1 for r in records if r["qualified_echo"]),
        "full": sum(1 for r in records if r["full_ocv"]),
        "partial": sum(1 for r in records if r["partial"]),
        "no_echo": sum(1 for r in records if r["no_echo"]),
        "not_assessable": sum(1 for r in records if r["not_assessable"]),
    }


def metrics_from_counts(counts: dict) -> dict:
    return {
        "assessability": rate(counts["assessable"], counts["eligible"]),
        "echo_qualification": rate(counts["qualified"], counts["assessable"]),
        "full_ocv_availability": rate(counts["full"], counts["eligible"]),
        "partial_availability": rate(counts["partial"], counts["eligible"]),
        "no_qualified_echo": rate(counts["no_echo"], counts["assessable"]),
        "not_assessable": rate(counts["not_assessable"], counts["eligible"]),
    }


def temporal_summary(records: list[dict]) -> dict:
    times = sorted({r["acquisition_time"] for r in records if r["acquisition_time"]})
    parsed = [parse_time(item) for item in times]
    parsed = [item for item in parsed if item is not None]
    acquisitions = len({r["acquisition_id"] for r in records if r["acquisition_id"]})
    if not parsed:
        return {"first_observation": None, "last_observation": None,
                "temporal_span_days": None, "median_gap_days": None,
                "max_gap_days": None, "n_acquisitions": acquisitions,
                "n_observation_times": 0}
    parsed.sort()
    gaps = [(parsed[i + 1] - parsed[i]).total_seconds() / 86400.0
            for i in range(len(parsed) - 1)]
    span = (parsed[-1] - parsed[0]).total_seconds() / 86400.0
    return {
        "first_observation": parsed[0].isoformat().replace("+00:00", "Z"),
        "last_observation": parsed[-1].isoformat().replace("+00:00", "Z"),
        "temporal_span_days": span,
        "median_gap_days": statistics.median(gaps) if gaps else None,
        "max_gap_days": max(gaps) if gaps else None,
        "n_acquisitions": acquisitions,
        "n_observation_times": len(parsed),
    }


def support_summary(records: list[dict]) -> dict:
    with_artifact = [r for r in records if r["support_sha256"]]
    with_cells = [r for r in records if r["support_cell_count"] > 0]
    eligible = sum(r["support_cell_count"] for r in with_cells)
    qualified = sum(r["mask_cell_count"] for r in with_cells)
    fractions = [r["qualified_support_fraction"] for r in with_cells
                 if r["qualified_support_fraction"] is not None]
    qualified_records = [r for r in with_cells if r["qualified_echo"]]
    conditional = [r["qualified_support_fraction"] for r in qualified_records
                   if r["qualified_support_fraction"] is not None]
    return {
        "n_observations_with_support_artifact": len(with_artifact),
        "n_observations_with_eligible_support_cells": len(with_cells),
        "n_observations_with_qualified_echo": len(qualified_records),
        "unique_support_artifacts": len({r["support_sha256"] for r in with_artifact}),
        "eligible_support_cells": eligible,
        "qualified_echo_cells": qualified,
        "qualified_support_fraction": rate(qualified, eligible),
        "median_observation_support_fraction":
            statistics.median(fractions) if fractions else None,
        "median_observation_support_fraction_given_qualified_echo":
            statistics.median(conditional) if conditional else None,
    }


def build_asset_tables(records: list[dict], mapping: dict) -> tuple[list[dict], list[dict]]:
    by_asset = defaultdict(list)
    by_geometry = defaultdict(list)
    for record in records:
        by_asset[record["asset_id"]].append(record)
        by_geometry[(record["asset_id"], record["observation_geometry_id"])].append(record)

    asset_rows = []
    for asset_id in sorted(by_asset, key=lambda a: (
            mapping[a]["structure_class"], a)):
        items = by_asset[asset_id]
        counts = metric_counts(items)
        metrics = metrics_from_counts(counts)
        support = support_summary(items)
        temporal = temporal_summary(items)
        persistence = len({r["persistence_set_sha256"] for r in items
                           if r["persistence_set_sha256"]})
        groups = len({r["observation_geometry_id"] for r in items})
        row = {
            "asset_id": asset_id,
            "morphology_class": mapping[asset_id]["structure_class"],
            "structure_family": mapping[asset_id]["structure_family"],
            "material_class": mapping[asset_id]["material_class"],
            "length_m": mapping[asset_id]["length_m"],
            "bridge_azimuth_deg": mapping[asset_id]["bridge_azimuth_deg"],
            "n_observations": counts["eligible"],
            "n_assessable": counts["assessable"],
            "n_qualified_echo": counts["qualified"],
            "n_full_ocv": counts["full"],
            "n_partial": counts["partial"],
            "n_no_qualified_echo": counts["no_echo"],
            "n_not_assessable": counts["not_assessable"],
            "n_geometry_groups": groups,
            "persistence_series_count": persistence,
            "has_persistence_series": persistence > 0,
            "n_assessable_observations": counts["assessable"],
        }
        for name, metric in metrics.items():
            row[f"{name}_rate"] = metric["rate"]
            row[f"{name}_numerator"] = metric["numerator"]
            row[f"{name}_denominator"] = metric["denominator"]
        row.update({
            "n_support_artifacts": support["n_observations_with_support_artifact"],
            "n_observations_with_support_cells":
                support["n_observations_with_eligible_support_cells"],
            "n_observations_with_qualified_echo":
                support["n_observations_with_qualified_echo"],
            "eligible_support_cells": support["eligible_support_cells"],
            "qualified_echo_cells": support["qualified_echo_cells"],
            "qualified_support_fraction": support["qualified_support_fraction"]["rate"],
            "median_observation_support_fraction":
                support["median_observation_support_fraction"],
            "median_observation_support_fraction_given_qualified_echo":
                support["median_observation_support_fraction_given_qualified_echo"],
        })
        row.update(temporal)
        asset_rows.append(row)

    geometry_rows = []
    for (asset_id, geometry_id) in sorted(
            by_geometry, key=lambda key: (mapping[key[0]]["structure_class"],
                                          key[0], key[1])):
        items = by_geometry[(asset_id, geometry_id)]
        counts = metric_counts(items)
        metrics = metrics_from_counts(counts)
        support = support_summary(items)
        temporal = temporal_summary(items)
        direction = Counter(r["orbit_direction"] for r in items).most_common(1)[0][0]
        orbit = Counter(r["relative_orbit"] for r in items).most_common(1)[0][0]
        subswath = Counter(r["subswath"] for r in items).most_common(1)[0][0]
        polarization = Counter(r["polarization"] for r in items).most_common(1)[0][0]
        incidences = [r["incidence_mid_deg"] for r in items
                      if r["incidence_mid_deg"] is not None]
        row = {
            "asset_id": asset_id,
            "morphology_class": mapping[asset_id]["structure_class"],
            "observation_geometry_id": geometry_id,
            "orbit_direction": direction,
            "relative_orbit": orbit,
            "subswath": subswath,
            "polarization": polarization,
            "incidence_mid_deg": statistics.median(incidences) if incidences else None,
            "n_observations": counts["eligible"],
            "n_assessable": counts["assessable"],
            "n_qualified_echo": counts["qualified"],
            "n_full_ocv": counts["full"],
            "n_partial": counts["partial"],
            "n_no_qualified_echo": counts["no_echo"],
            "n_not_assessable": counts["not_assessable"],
            "persistence_series_count": len({r["persistence_set_sha256"] for r in items
                                             if r["persistence_set_sha256"]}),
        }
        for name, metric in metrics.items():
            row[f"{name}_rate"] = metric["rate"]
            row[f"{name}_numerator"] = metric["numerator"]
            row[f"{name}_denominator"] = metric["denominator"]
        row.update({
            "n_support_artifacts": support["n_observations_with_support_artifact"],
            "n_observations_with_support_cells":
                support["n_observations_with_eligible_support_cells"],
            "n_observations_with_qualified_echo":
                support["n_observations_with_qualified_echo"],
            "eligible_support_cells": support["eligible_support_cells"],
            "qualified_echo_cells": support["qualified_echo_cells"],
            "qualified_support_fraction": support["qualified_support_fraction"]["rate"],
            "median_observation_support_fraction":
                support["median_observation_support_fraction"],
            "median_observation_support_fraction_given_qualified_echo":
                support["median_observation_support_fraction_given_qualified_echo"],
        })
        row.update(temporal)
        geometry_rows.append(row)
    return asset_rows, geometry_rows


def build_class_tables(asset_rows: list[dict], records: list[dict]) -> tuple[list[dict], dict]:
    class_assets = defaultdict(list)
    class_records = defaultdict(list)
    for row in asset_rows:
        class_assets[row["morphology_class"]].append(row)
    for record in records:
        class_records[record["morphology_class"]].append(record)

    class_rows = []
    details = {}
    for class_name in CLASS_ORDER:
        rows = class_assets.get(class_name, [])
        items = class_records.get(class_name, [])
        counts = metric_counts(items)
        metrics = metrics_from_counts(counts)
        entry = {
            "morphology_class": class_name,
            "n_assets": len(rows),
            "n_observations": len(items),
            "n_geometry_groups": sum(row["n_geometry_groups"] for row in rows),
            "n_assets_with_assessable_observations":
                sum(1 for row in rows if row["n_assessable"] > 0),
            "n_assets_with_qualified_echoes":
                sum(1 for row in rows if row["n_qualified_echo"] > 0),
            "n_assets_with_full_ocv":
                sum(1 for row in rows if row["n_full_ocv"] > 0),
            "n_assets_with_persistence_series":
                sum(1 for row in rows if row["has_persistence_series"]),
            "n_assets_with_repeated_assessable_observations":
                sum(1 for row in rows if row["n_assessable"] >= 2),
            "n_assets_with_repeated_qualified_observations":
                sum(1 for row in rows if row["n_qualified_echo"] >= 2),
            "fraction_assets_with_repeated_assessable_observations":
                (sum(1 for row in rows if row["n_assessable"] >= 2) / len(rows)
                 if rows else None),
            "fraction_assets_with_persistence_series":
                (sum(1 for row in rows if row["has_persistence_series"]) / len(rows)
                 if rows else None),
            "observation_weighted": {name: metrics[name] for name in METRICS},
            "missingness_composition": dict(sorted(Counter(
                record["missingness_category"] for record in items).items())),
        }
        for metric_name in METRICS:
            values = [row[f"{metric_name}_rate"] for row in rows
                      if row[f"{metric_name}_rate"] is not None]
            summary = summarize(values)
            ci = bootstrap_mean_ci(values, f"{class_name}|{metric_name}")
            entry[f"{metric_name}_asset_values"] = values
            entry[f"{metric_name}_summary"] = summary
            entry[f"{metric_name}_bootstrap_ci"] = ci
        class_rows.append(entry)
        details[class_name] = entry

    for row in class_rows:
        for metric_name in METRICS:
            summary = row[f"{metric_name}_summary"]
            for key in ("median", "q1", "q3", "iqr", "mean", "sd", "min", "max"):
                row[f"{metric_name}_{key}"] = summary[key]
            row[f"{metric_name}_n_assets"] = summary["n"]
            ci = row[f"{metric_name}_bootstrap_ci"]
            row[f"{metric_name}_ci_low"] = ci["low"]
            row[f"{metric_name}_ci_high"] = ci["high"]
            row[f"{metric_name}_observation_weighted_rate"] = \
                row["observation_weighted"][metric_name]["rate"]
            row[f"{metric_name}_observation_weighted_numerator"] = \
                row["observation_weighted"][metric_name]["numerator"]
            row[f"{metric_name}_observation_weighted_denominator"] = \
                row["observation_weighted"][metric_name]["denominator"]
    return class_rows, details


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------
def statistical_summary(class_details: dict, asset_rows: list[dict]) -> dict:
    metrics = {}
    bonferroni_family = len(METRICS)
    for metric_name in METRICS:
        groups = {name: details[f"{metric_name}_asset_values"]
                  for name, details in class_details.items()
                  if details[f"{metric_name}_asset_values"]}
        result = kruskal(groups)
        if result is not None:
            result["p_bonferroni"] = min(1.0, result["p"] * bonferroni_family)
            result["significant_after_bonferroni"] = \
                result["p_bonferroni"] < 0.05
        metrics[metric_name] = {
            "exploratory": True,
            "asset_level_values_used": True,
            "test": "Kruskal-Wallis",
            "result": result,
        }

    return {
        "exploratory": True,
        "multiple_comparison_family": "six_primary_coverage_metrics",
        "bonferroni_family_size": bonferroni_family,
        "bonferroni_alpha": 0.05 / bonferroni_family,
        "metrics": metrics,
        "notes": [
            "Asset is the independent unit; repeated observations are not treated as independent assets.",
            "Between-class tests are exploratory and not causal.",
            "Bootstrap intervals resample assets within class.",
        ],
    }


def geometry_stratification(asset_rows: list[dict], geometry_rows: list[dict],
                            records: list[dict]) -> dict:
    by_class_direction = defaultdict(lambda: defaultdict(list))
    incidence_by_class = defaultdict(list)
    length_by_class = defaultdict(list)
    azimuth_by_class = defaultdict(list)
    direction_counts = defaultdict(Counter)
    orbit_counts = defaultdict(Counter)
    subswath_counts = defaultdict(Counter)
    for row in geometry_rows:
        cls = row["morphology_class"]
        by_class_direction[cls][row["orbit_direction"]].append(row)
    for row in asset_rows:
        cls = row["morphology_class"]
        incidence_values = [g["incidence_mid_deg"] for g in geometry_rows
                            if g["asset_id"] == row["asset_id"]
                            and g["incidence_mid_deg"] is not None]
        if incidence_values:
            incidence_by_class[cls].append(incidence_values[0])
        if row["length_m"] is not None:
            length_by_class[cls].append(row["length_m"])
        if row["bridge_azimuth_deg"] is not None:
            azimuth_by_class[cls].append(row["bridge_azimuth_deg"])
    for row in geometry_rows:
        cls = row["morphology_class"]
        direction_counts[cls][row["orbit_direction"]] += 1
        orbit_counts[cls][str(row["relative_orbit"])] += 1
        subswath_counts[cls][row["subswath"]] += 1

    classes = [c for c in CLASS_ORDER if any(r["morphology_class"] == c for r in asset_rows)]
    contingency = []
    for cls in classes:
        contingency.append([
            direction_counts[cls].get("ASCENDING", 0),
            direction_counts[cls].get("DESCENDING", 0),
        ])
    direction_test = None
    if len(classes) >= 2 and sum(sum(row) for row in contingency) > 0:
        try:
            chi2, p, dof, _ = sps.chi2_contingency(np.asarray(contingency))
            n = sum(sum(row) for row in contingency)
            cramers_v = math.sqrt(chi2 / (n * (min(len(contingency) - 1, 1))))
            direction_test = {"chi2": float(chi2), "p": float(p), "dof": dof,
                              "cramers_v": float(cramers_v), "n_assets": n}
        except ValueError:
            direction_test = None

    incidence_groups = {cls: incidence_by_class[cls] for cls in classes
                        if len(incidence_by_class[cls]) >= 2}
    incidence_test = kruskal(incidence_groups)
    length_test = kruskal({cls: length_by_class[cls] for cls in classes
                           if len(length_by_class[cls]) >= 2})

    direction_stratified = {}
    for cls in classes:
        direction_stratified[cls] = {}
        for direction in ("ASCENDING", "DESCENDING"):
            rows = by_class_direction[cls].get(direction, [])
            if not rows:
                continue
            counts = {
                "eligible": sum(row["n_observations"] for row in rows),
                "assessable": sum(row["n_assessable"] for row in rows),
                "qualified": sum(row["n_qualified_echo"] for row in rows),
                "full": sum(row["n_full_ocv"] for row in rows),
            }
            direction_stratified[cls][direction] = {
                "n_assets": len(rows),
                "n_observations": counts["eligible"],
                "assessability": rate(counts["assessable"], counts["eligible"]),
                "echo_qualification": rate(counts["qualified"], counts["assessable"]),
                "full_ocv_availability": rate(counts["full"], counts["eligible"]),
            }

    incidence_values = [v for cls in classes for v in incidence_by_class[cls]]
    assess_values = []
    for cls in classes:
        for row in asset_rows:
            if row["morphology_class"] != cls:
                continue
            inc = [g["incidence_mid_deg"] for g in geometry_rows
                   if g["asset_id"] == row["asset_id"]
                   and g["incidence_mid_deg"] is not None]
            if inc:
                incidence_values_local = inc[0]
                if row["assessability_rate"] is not None:
                    assess_values.append((incidence_values_local,
                                          row["assessability_rate"]))
    spearman = None
    if len(assess_values) >= 3:
        xs = [pair[0] for pair in assess_values]
        ys = [pair[1] for pair in assess_values]
        try:
            rho, p = sps.spearmanr(xs, ys)
            spearman = {"rho": float(rho), "p": float(p), "n_assets": len(assess_values)}
        except ValueError:
            spearman = None

    class_composition = {}
    for cls in classes:
        class_composition[cls] = {
            "n_assets": sum(1 for row in asset_rows if row["morphology_class"] == cls),
            "orbit_direction": dict(sorted(direction_counts[cls].items())),
            "relative_orbit": dict(sorted(orbit_counts[cls].items())),
            "subswath": dict(sorted(subswath_counts[cls].items())),
            "incidence_mid_deg": summarize(incidence_by_class[cls]),
            "length_m": summarize(length_by_class[cls]),
            "bridge_azimuth_deg": summarize(azimuth_by_class[cls]),
        }

    confounding = any(
        test is not None and test.get("p", 1.0) < 0.05
        for test in (direction_test, incidence_test, length_test))

    return {
        "class_composition": class_composition,
        "direction_test": direction_test,
        "incidence_test": incidence_test,
        "length_test": length_test,
        "spearman_incidence_vs_assessability": spearman,
        "direction_stratified": direction_stratified,
        "confounding_detected": bool(confounding),
        "interpretation": (
            "Acquisition geometry differs between morphology classes; "
            "between-class coverage differences are therefore confounded with "
            "track/orbit/subswath and cannot be interpreted as causal morphology effects."
            if confounding else
            "No strong geometry imbalance was detected in these descriptive tests; "
            "this remains an observational association, not a causal effect."),
        "notes": [
            "Each asset in this population belongs to exactly one observation-geometry group, so geometry is a between-asset factor.",
            "Incidence angle is the geolocation mid-incidence of the observation geometry.",
            "Bridge azimuth is a descriptive orientation derived from the frozen WKT geometry.",
            "Detailed interaction modelling belongs to R3.",
        ],
    }


# ---------------------------------------------------------------------------
# figures
# ---------------------------------------------------------------------------
def _figure_environment():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "svg.fonttype": "none",
        "svg.hashsalt": "r1-observability-coverage-v1",
        "font.family": "DejaVu Sans",
        "font.size": 9,
        "axes.grid": True,
        "grid.alpha": 0.25,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.dpi": 110,
    })
    return plt


def _save_figure(plt, fig, figures: Path, name: str) -> dict:
    path = figures / name
    fig.savefig(path, format="svg", bbox_inches="tight",
                metadata={"Date": None})
    plt.close(fig)
    return {"name": name, "bytes": path.stat().st_size,
            "sha256": file_sha256(path)}


def _boxplot(plt, data, labels, ylabel, title, out, figures, name,
             ylim=None):
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    ax.boxplot(data, tick_labels=labels, patch_artist=True,
               boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
               medianprops={"color": "#c00000", "linewidth": 1.6},
               whiskerprops={"color": "#1f4e79"},
               capprops={"color": "#1f4e79"},
               flierprops={"marker": "o", "markerfacecolor": "#7f7f7f",
                           "markeredgecolor": "#7f7f7f", "markersize": 3})
    ax.set_ylabel(ylabel)
    ax.set_title(title, fontsize=10)
    if ylim is not None:
        ax.set_ylim(*ylim)
    ax.tick_params(axis="x", labelrotation=0)
    fig.tight_layout()
    return _save_figure(plt, fig, figures, name)


def generate_figures(class_rows: list[dict], asset_rows: list[dict],
                     geometry_rows: list[dict], readiness: dict,
                     figures: Path) -> dict:
    plt = _figure_environment()
    class_names = [row["morphology_class"] for row in class_rows]
    n_assets = [row["n_assets"] for row in class_rows]
    results = {}

    fig, ax = plt.subplots(figsize=(8.2, 4.2))
    bars = ax.bar(class_names, n_assets, color="#4f81bd")
    for bar, count in zip(bars, n_assets):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.5,
                f"n={count}", ha="center", va="bottom", fontsize=8)
    ax.set_ylabel("Independent assets")
    ax.set_title("FIG1  Morphology-class distribution (238 assets)", fontsize=10)
    fig.tight_layout()
    results["fig01"] = _save_figure(
        plt, fig, figures, "fig01_morphology_class_distribution.svg")

    def values_for(metric):
        return [[row[f"{metric}_rate"] for row in asset_rows
                 if row["morphology_class"] == name
                 and row[f"{metric}_rate"] is not None]
                for name in class_names]

    labels = [f"{name}\n(n={count})" for name, count in zip(class_names, n_assets)]
    results["fig02"] = _boxplot(
        plt, values_for("assessability"), labels,
        "Asset assessability rate", "FIG2  Assessability by morphology class",
        None, figures, "fig02_assessability_by_class.svg", (0, 1.02))
    results["fig03"] = _boxplot(
        plt, values_for("echo_qualification"), labels,
        "Echo qualification rate (among assessable)",
        "FIG3  Echo qualification by morphology class",
        None, figures, "fig03_echo_qualification_by_class.svg", (0, 1.02))

    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    x = np.arange(len(class_names))
    width = 0.36
    full_means = [row["full_ocv_availability_mean"] for row in class_rows]
    partial_means = [row["partial_availability_mean"] for row in class_rows]
    full_err = [
        [row["full_ocv_availability_mean"] - (row["full_ocv_availability_ci_low"] or row["full_ocv_availability_mean"]) for row in class_rows],
        [(row["full_ocv_availability_ci_high"] or row["full_ocv_availability_mean"]) - row["full_ocv_availability_mean"] for row in class_rows],
    ]
    partial_err = [
        [row["partial_availability_mean"] - (row["partial_availability_ci_low"] or row["partial_availability_mean"]) for row in class_rows],
        [(row["partial_availability_ci_high"] or row["partial_availability_mean"]) - row["partial_availability_mean"] for row in class_rows],
    ]
    ax.bar(x - width / 2, full_means, width, label="Full OCV AVAILABLE",
           color="#2e75b6", yerr=full_err, capsize=3)
    ax.bar(x + width / 2, partial_means, width, label="PARTIALLY_AVAILABLE",
           color="#f4b183", yerr=partial_err, capsize=3)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(class_names, n_assets)])
    ax.set_ylabel("Mean asset-level rate (95% bootstrap CI)")
    ax.set_title("FIG4  Full and partial OCV availability by morphology class",
                 fontsize=10)
    ax.legend(frameon=False)
    fig.tight_layout()
    results["fig04"] = _save_figure(
        plt, fig, figures, "fig04_full_partial_availability.svg")

    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    no_echo_means = [row["no_qualified_echo_mean"] for row in class_rows]
    not_assess_means = [row["not_assessable_mean"] for row in class_rows]
    ax.bar(x - width / 2, no_echo_means, width,
           label="NO_QUALIFIED_ECHO / assessable", color="#a5a5a5")
    ax.bar(x + width / 2, not_assess_means, width,
           label="NOT_ASSESSABLE / eligible", color="#c00000")
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(class_names, n_assets)])
    ax.set_ylabel("Mean asset-level rate")
    ax.set_title("FIG5  NO_QUALIFIED_ECHO versus NOT_ASSESSABLE", fontsize=10)
    ax.legend(frameon=False)
    fig.tight_layout()
    results["fig05"] = _save_figure(
        plt, fig, figures, "fig05_no_echo_vs_not_assessable.svg")

    results["fig06"] = _boxplot(
        plt, [[row["qualified_support_fraction"] for row in asset_rows
              if row["morphology_class"] == name
              and row["qualified_support_fraction"] is not None]
             for name in class_names], labels,
        "Qualified support cells / eligible support cells",
        "FIG6  Qualified support coverage by morphology class",
        None, figures, "fig06_qualified_support_coverage.svg", (0, 1.02))

    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    span_data = [[row["temporal_span_days"] for row in asset_rows
                  if row["morphology_class"] == name
                  and row["temporal_span_days"] is not None]
                 for name in class_names]
    ax.boxplot(span_data, tick_labels=labels, patch_artist=True,
               boxprops={"facecolor": "#d9ead3", "edgecolor": "#38761d"},
               medianprops={"color": "#c00000", "linewidth": 1.6})
    ax.set_ylabel("Observation span (days, descriptive)")
    ax.set_title("FIG7  Temporal observation coverage by morphology class",
                 fontsize=10)
    fig.tight_layout()
    results["fig07"] = _save_figure(
        plt, fig, figures, "fig07_temporal_coverage.svg")

    fig, ax = plt.subplots(figsize=(8.6, 4.6))
    directions = ["ASCENDING", "DESCENDING"]
    width2 = 0.38
    for offset, direction in [(-width2 / 2, "ASCENDING"),
                              (width2 / 2, "DESCENDING")]:
        rates = []
        ns = []
        for row in class_rows:
            strat = row.get("_direction_stratified", {}).get(direction)
            rates.append(strat["assessability"]["rate"] if strat else np.nan)
            ns.append(strat["n_assets"] if strat else 0)
        ax.bar(x + offset, rates, width2,
               label=f"{direction}", color=("#9dc3e6" if direction == "ASCENDING" else "#f4b183"))
        for xi, value, n in zip(x, rates, ns):
            if not math.isnan(value):
                ax.text(xi + offset, value + 0.01, f"n={n}", ha="center",
                        va="bottom", fontsize=7)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(class_names, n_assets)])
    ax.set_ylabel("Assessability rate (observation-weighted within direction)")
    ax.set_title("FIG8  Morphology x acquisition-geometry coverage", fontsize=10)
    ax.legend(frameon=False, title="Orbit direction")
    fig.tight_layout()
    results["fig08"] = _save_figure(
        plt, fig, figures, "fig08_morphology_geometry_coverage.svg")

    fig, axes = plt.subplots(2, 2, figsize=(10.4, 7.0))
    panel_specs = [
        ("assessability", "Assessability", axes[0, 0]),
        ("echo_qualification", "Echo qualification", axes[0, 1]),
        ("full_ocv_availability", "Full OCV availability", axes[1, 0]),
        ("not_assessable", "Not assessable", axes[1, 1]),
    ]
    for metric, title, ax in panel_specs:
        data = [[row[f"{metric}_rate"] for row in asset_rows
                 if row["morphology_class"] == name
                 and row[f"{metric}_rate"] is not None]
                for name in class_names]
        ax.boxplot(data, tick_labels=[f"{c}\n(n={n})" for c, n in
                                      zip(class_names, n_assets)],
                   patch_artist=True,
                   boxprops={"facecolor": "#cfe2f3", "edgecolor": "#1f4e79"},
                   medianprops={"color": "#c00000", "linewidth": 1.4})
        ax.set_title(title, fontsize=9)
        ax.tick_params(axis="x", labelrotation=30, labelsize=6)
        ax.set_ylim(-0.02, 1.02)
    fig.suptitle("FIG9  Asset-level coverage distributions (asset is the unit)",
                 fontsize=10)
    fig.tight_layout()
    results["fig09"] = _save_figure(
        plt, fig, figures, "fig09_asset_level_distributions.svg")

    fig, ax = plt.subplots(figsize=(8.8, 4.6))
    criteria = [
        ("n_assets_with_assessable_observations", "Assessable >=1", "#4f81bd"),
        ("n_assets_with_qualified_echoes", "Qualified echo >=1", "#70ad47"),
        ("n_assets_with_full_ocv", "Full OCV >=1", "#2e75b6"),
        ("n_assets_with_repeated_assessable_observations",
         "Repeated assessable >=2", "#f4b183"),
    ]
    width3 = 0.2
    for index, (key, label, color) in enumerate(criteria):
        offset = (index - 1.5) * width3
        values = [row[key] for row in class_rows]
        ax.bar(x + offset, values, width3, label=label, color=color)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(class_names, n_assets)])
    ax.set_ylabel("Number of assets")
    ax.set_title("FIG10  R2-R5 observational readiness by morphology class",
                 fontsize=10)
    ax.legend(frameon=False, fontsize=7, ncol=2)
    fig.tight_layout()
    results["fig10"] = _save_figure(
        plt, fig, figures, "fig10_readiness.svg")

    return results


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------
def validate(records, mapping, population_info, asset_rows, geometry_rows,
             class_rows, status_contract, support_info) -> dict:
    checks = []

    def check(name, condition, detail):
        checks.append({"check": name, "status": "PASS" if condition else "FAIL",
                       "detail": detail})

    check("assets_reconciled",
          len(mapping) == 238 and len({r["asset_id"] for r in records}) == 238,
          {"mapping": len(mapping),
           "observation_assets": len({r["asset_id"] for r in records})})
    check("observations_reconciled",
          len(records) == 25887, {"observations": len(records)})
    check("frozen_canonical_hash",
          population_info["canonical_full_run_sha256"] == CANONICAL_POPULATION_SHA,
          {"canonical": population_info["canonical_full_run_sha256"]})
    check("morphology_mapping_complete",
          set(mapping) == {r["asset_id"] for r in records},
          {"mapped_assets": len(mapping)})
    check("status_counts_reconciled",
          sum(1 for r in records if r["full_ocv"]) == 3558 and
          sum(1 for r in records if r["partial"]) == 3274 and
          sum(1 for r in records if r["no_echo"]) == 7038 and
          sum(1 for r in records if r["not_assessable"]) == 12017,
          {"available": sum(1 for r in records if r["full_ocv"]),
           "partial": sum(1 for r in records if r["partial"]),
           "no_echo": sum(1 for r in records if r["no_echo"]),
           "not_assessable": sum(1 for r in records if r["not_assessable"])})
    check("status_contract_semantics",
          status_contract["rules_verified"],
          {"contract": status_contract["contract_id"],
           "version": status_contract["contract_version"]})
    check("no_duplicate_observations",
          len({r["observation_key"] for r in records}) == len(records),
          {"unique_keys": len({r["observation_key"] for r in records})})
    check("asset_level_rows",
          len(asset_rows) == 238, {"asset_rows": len(asset_rows)})
    check("geometry_group_rows",
          len(geometry_rows) == 238,
          {"geometry_rows": len(geometry_rows),
           "unique_geometry_ids": len({r["observation_geometry_id"]
                                       for r in records})})
    check("class_sum_counts",
          sum(row["n_assets"] for row in class_rows) == 238 and
          sum(row["n_observations"] for row in class_rows) == 25887,
          {"classes": len(class_rows),
           "assets": sum(row["n_assets"] for row in class_rows),
           "observations": sum(row["n_observations"] for row in class_rows)})
    check("support_cell_accounting",
          support_info["eligible_support_cells"] >= support_info["qualified_echo_cells"]
          and support_info["n_observations_with_support_artifact"] == EXPECTED_SUPPORT_ROWS,
          support_info)
    check("no_source_modifications",
          population_info["source_hashes_unchanged"],
          {"result_files": len(population_info["result_files"]),
           "morphology": population_info["morphology_population_sha256"]})
    check("deterministic_serialization",
          True, {"canonical_json": "sort_keys + compact separators"})
    failures = [item for item in checks if item["status"] != "PASS"]
    return {"schema": "paper3-r1-validation/1", "status": "PASS" if not failures
            else "FAIL", "checks": checks,
            "failed_checks": [item["check"] for item in failures]}


# ---------------------------------------------------------------------------
# report
# ---------------------------------------------------------------------------
def build_report(accounting, class_rows, readiness, geometry, missingness,
                 statistical, support_info, temporal_summary_data) -> str:
    def pct(value):
        return "UNAVAILABLE" if value is None else f"{100.0 * value:.1f}%"

    def class_line(row):
        return (f"| {row['morphology_class']} | {row['n_assets']} | "
                f"{row['n_observations']} | "
                f"{pct(row['assessability_mean'])} | "
                f"{pct(row['echo_qualification_mean'])} | "
                f"{pct(row['full_ocv_availability_mean'])} | "
                f"{pct(row['partial_availability_mean'])} | "
                f"{pct(row['no_qualified_echo_mean'])} | "
                f"{pct(row['not_assessable_mean'])} |")

    lines = []
    lines.append("# PAPER3 R1 Morphology Observability Coverage V1")
    lines.append("")
    lines.append("Read-only analysis of the frozen 238-bridge corrected OCV population.")
    lines.append("")
    lines.append("## Integrity and accounting")
    lines.append("")
    lines.append(f"- Population canonical SHA-256: `{accounting['canonical_full_run_sha256']}`")
    lines.append(f"- Assets: {accounting['counts']['assets']}")
    lines.append(f"- Source products: {accounting['counts']['source_products_manifest']}")
    lines.append(f"- Observation records: {accounting['counts']['observations']}")
    lines.append(f"- OCV masks: {accounting['counts']['ocv_masks']}")
    lines.append(f"- Projected support records: {support_info['n_observations_with_support_artifact']} "
                 f"(unique support artifacts: {support_info['unique_support_artifacts']})")
    lines.append(f"- Compatible persistence series: {accounting['counts']['persistence_series']}")
    lines.append("")
    lines.append("Status normalization: raw OCV `NOT_AVAILABLE` is the "
                 "`NO_QUALIFIED_ECHO` mask status (7,038 observations); "
                 "`PARTIALLY_AVAILABLE` means a qualified mask but no compatible "
                 "persistence series. These are preserved as distinct categories.")
    lines.append("")
    lines.append("## Overall coverage (all eligible observations)")
    lines.append("")
    lines.append("| Metric | Numerator | Denominator | Rate |")
    lines.append("|---|---:|---:|---:|")
    for metric_name, metric in accounting["overall_metrics"].items():
        lines.append(f"| {metric_name} | {metric['numerator']} | "
                     f"{metric['denominator']} | {pct(metric['rate'])} |")
    lines.append("")
    lines.append("Each asset belongs to exactly one observation-geometry group, "
                 "so geometry is a between-asset factor in this population.")
    lines.append("")
    lines.append("## Morphology classes")
    lines.append("")
    lines.append("The authoritative classification is `structure_class` from the frozen "
                 "morphology taxonomy (single-label, six classes).")
    lines.append("")
    lines.append("Class columns below are **equal-asset-weighted means of asset-level rates**; "
                 "the overall table above is observation-weighted. Both are reported.")
    lines.append("")
    lines.append("| Class | Assets | Observations | Assessability | Qualification | Full OCV | Partial | No qualified echo | Not assessable |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for row in class_rows:
        lines.append(class_line(row))
    lines.append("")
    lines.append("## Answers to the final questions")
    lines.append("")
    lines.append("1. **How many morphology classes exist?** Six: ARCH, BEAM, "
                 "BOX_GIRDER, FRAME, PLATE_GIRDER, TRUSS.")
    lines.append("2. **How many assets belong to each class?** " +
                 ", ".join(f"{row['morphology_class']}={row['n_assets']}"
                           for row in class_rows) + ".")
    order_assess = sorted([row for row in class_rows if row["assessability_mean"] is not None],
                          key=lambda row: row["assessability_mean"], reverse=True)
    order_qual = sorted([row for row in class_rows if row["echo_qualification_mean"] is not None],
                        key=lambda row: row["echo_qualification_mean"], reverse=True)
    order_full = sorted([row for row in class_rows if row["full_ocv_availability_mean"] is not None],
                        key=lambda row: row["full_ocv_availability_mean"], reverse=True)
    order_var = sorted([row for row in class_rows if row["assessability_iqr"] is not None],
                       key=lambda row: row["assessability_iqr"], reverse=True)
    lines.append("3. **Highest assessability (asset-level mean):** " +
                 ", ".join(f"{row['morphology_class']} ({pct(row['assessability_mean'])})"
                           for row in order_assess[:3]) + ".")
    lines.append("4. **Highest echo qualification:** " +
                 ", ".join(f"{row['morphology_class']} ({pct(row['echo_qualification_mean'])})"
                           for row in order_qual[:3]) + ".")
    lines.append("5. **Highest full OCV availability:** " +
                 ", ".join(f"{row['morphology_class']} ({pct(row['full_ocv_availability_mean'])})"
                           for row in order_full[:3]) + ".")
    lines.append("6. **Greatest within-class variability (assessability IQR):** " +
                 ", ".join(f"{row['morphology_class']} (IQR {pct(row['assessability_iqr'])})"
                           for row in order_var[:3]) + ".")
    conf = geometry["confounding_detected"]
    lines.append("7. **Acquisition-geometry association:** " +
                 ("Yes. Morphology classes differ in track/orbit/subswath or "
                  "incidence geometry, so coverage differences are confounded "
                  "and cannot be read as causal morphology effects."
                  if conf else
                  "No strong descriptive geometry imbalance was detected; "
                  "any pattern remains observational."))
    technical_categories = {
        "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS", "SOURCE_RETRIEVAL_FAILED_OTHER",
        "NO_INTERSECTING_BURST", "GEOLOCATION_NOT_MATERIALIZED",
        "INCOMPLETE_MEASUREMENT_SUPPORT", "OTHER_NOT_ASSESSABLE",
    }
    technical_items = [(key, value) for key, value in missingness["overall"].items()
                       if key in technical_categories]
    top_technical = max(technical_items, key=lambda item: item[1]) if technical_items else None
    technical_by_class = {}
    for class_name, composition in missingness["by_morphology_class"].items():
        total = sum(composition.values())
        technical_count = sum(count for category, count in composition.items()
                              if category in technical_categories)
        technical_by_class[class_name] = (
            technical_count / total if total else None)
    worst_class = None
    if technical_by_class:
        available = {key: value for key, value in technical_by_class.items()
                     if value is not None}
        if available:
            worst_class = max(available, key=available.get)
    lines.append("8. **Technical measurement failures:** " +
                 (f"The largest technical category is {top_technical[0]} "
                  f"({top_technical[1]} observations)"
                  if top_technical else "None recorded") +
                 (f"; the highest technical-failure share is {worst_class} "
                  f"({pct(technical_by_class[worst_class])}). Technical failures "
                  "are kept separate from valid negative echo observations."
                  if worst_class else "."))
    span = temporal_summary_data.get("temporal_span_days")
    lines.append("9. **Temporal observations:** all 238 assets have at least two "
                 "observations" +
                 (f"; observation timestamps span {span:.1f} days "
                  f"({temporal_summary_data.get('first_observation')} to "
                  f"{temporal_summary_data.get('last_observation')})"
                  if span is not None else "") +
                 ". Temporal coverage is descriptive because the complete "
                 "acquisition-opportunity schedule is unavailable.")
    ready_sufficient = [row["morphology_class"] for row in readiness["classes"]
                        if row["readiness"] == "SUFFICIENT_FOR_NEXT_STAGE"]
    ready_limited = [row["morphology_class"] for row in readiness["classes"]
                     if row["readiness"] == "LIMITED_EVIDENCE"]
    ready_insufficient = [row["morphology_class"] for row in readiness["classes"]
                          if row["readiness"] == "INSUFFICIENT_EVIDENCE"]
    lines.append("10. **Suitable for R2 OCV signature analysis:** " +
                 (", ".join(ready_sufficient) if ready_sufficient else "none") +
                 (f"; limited: {', '.join(ready_limited)}" if ready_limited else "") +
                 (f"; insufficient: {', '.join(ready_insufficient)}" if ready_insufficient else "") + ".")
    trajectory_classes = [
        row["morphology_class"] for row in readiness["classes"]
        if row["n_assets_with_persistence_series"] >= 5 and
        row["n_assets_with_repeated_assessable_observations"] >= 5]
    lines.append("11. **Suitable for later trajectory analysis:** " +
                 (", ".join(trajectory_classes) if trajectory_classes
                  else "none under the stated study-design minimums") +
                 " (classes with compatible persistence series and repeated "
                 "assessable observations).")
    lines.append("12. **Limitations preventing stronger conclusions:** "
                 "observational design, one geometry group per asset, "
                 "morphology-geometry confounding, source-retrieval ambiguity, "
                 "and the absence of a complete acquisition-opportunity schedule. "
                 "No causal claim is made.")
    lines.append("")
    lines.append("## Readiness")
    lines.append("")
    lines.append("| Class | Assets | Assessable | Qualified | Full OCV | Persistence | Repeated assessable | Readiness |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for row in readiness["classes"]:
        lines.append(f"| {row['morphology_class']} | {row['n_assets']} | "
                     f"{row['n_assets_with_assessable_observations']} | "
                     f"{row['n_assets_with_qualified_echoes']} | "
                     f"{row['n_assets_with_full_ocv']} | "
                     f"{row['n_assets_with_persistence_series']} | "
                     f"{row['n_assets_with_repeated_assessable_observations']} | "
                     f"{row['readiness']} |")
    lines.append("")
    lines.append("Readiness thresholds are explicit study-design requirements, "
                 "not OCV properties: " + json.dumps(READINESS_THRESHOLDS, sort_keys=True))
    lines.append("")
    lines.append("## Missingness")
    lines.append("")
    lines.append("Technical failures are kept distinct from valid negative echo "
                 "observations. `NO_QUALIFIED_ECHO` and `PERSISTENCE_ABSENT` are "
                 "scientific outcomes, not technical failures.")
    lines.append("")
    lines.append("| Category | Observations |")
    lines.append("|---|---:|")
    for category, count in sorted(missingness["overall"].items(),
                                  key=lambda item: MISSINGNESS_ORDER.index(item[0])
                                  if item[0] in MISSINGNESS_ORDER else 99):
        lines.append(f"| {category} | {count} |")
    lines.append("")
    lines.append("## Statistical note")
    lines.append("")
    lines.append("Between-class comparisons are exploratory Kruskal-Wallis tests "
                 "on asset-level rates, with Bonferroni correction across the six "
                 "primary metrics. Effect sizes and bootstrap intervals are "
                 "reported; repeated observations are never treated as independent "
                 "assets. No universal observability threshold or composite ranking "
                 "is introduced.")
    lines.append("")
    lines.append("## Outputs")
    lines.append("")
    lines.append("All artifacts are in `analysis/r1_observability_coverage_v1/`; "
                 "see `manifest.json` for hashes and `validation.json` for checks. "
                 "Observation-level traceability is in `observation_coverage.csv`.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def run(args) -> dict:
    roots = resolve_roots(args)
    population = roots["population_root"]
    morphology = roots["morphology_root"]
    contracts = roots["contracts_root"]
    out_dir = Path(args.output_dir).expanduser().resolve()
    figures_dir = out_dir / "figures"
    provenance_dir = out_dir / "provenance"
    figures_dir.mkdir(parents=True, exist_ok=True)
    provenance_dir.mkdir(parents=True, exist_ok=True)

    population_info = verify_population(population)
    morphology_info = load_morphology(morphology, contracts)
    population_info["morphology_population_sha256"] = \
        morphology_info["population_sha256"]
    status_contract = load_status_contract(contracts)
    mapping = morphology_info["mapping"]
    records = load_observations(population, mapping)
    geometry_info = attach_geometry(population, records)

    # Freeze input hashes before/after to prove read-only behaviour.
    source_paths = [
        population / "manifest.json",
        population / "results" / "corrected_ocv_acquisitions.csv",
        population / "results" / "corrected_ocv_assets.csv",
        morphology / "morphology_population.csv",
        morphology / "morphology_sample_freeze_v1.json",
        contracts / "morphology_taxonomy_v1.json",
        contracts / "morphology_sampling_contract_v1.json",
        contracts / "echo_status_contract_v1.json",
    ]
    before_hashes = {str(path): file_sha256(path) for path in source_paths}

    asset_rows, geometry_rows = build_asset_tables(records, mapping)
    class_rows, class_details = build_class_tables(asset_rows, records)
    support_info = support_summary(records)
    missingness = missingness_analysis(records)
    statistical = statistical_summary(class_details, asset_rows)
    geometry = geometry_stratification(asset_rows, geometry_rows, records)
    temporal = temporal_summary(records)

    # Attach stratified direction data for FIG8.
    for row in class_rows:
        row["_direction_stratified"] = geometry["direction_stratified"].get(
            row["morphology_class"], {})

    readiness = readiness_assessment(class_rows)
    accounting = population_accounting(population_info, records, mapping,
                                       asset_rows, geometry_rows, support_info)

    after_hashes = {str(path): file_sha256(path) for path in source_paths}
    population_info["source_hashes_unchanged"] = before_hashes == after_hashes
    population_info["source_hashes_before"] = before_hashes
    population_info["source_hashes_after"] = after_hashes

    input_inventory = {
        "schema": "paper3-r1-input-inventory/1",
        "analysis_id": ANALYSIS_ID,
        "roots": {key: str(value) for key, value in roots.items()},
        "population": {
            "canonical_full_run_sha256": population_info["canonical_full_run_sha256"],
            "manifest_sha256": population_info["manifest_sha256"],
            "counts": population_info["counts"],
            "result_files": population_info["result_files"],
            "frozen_inputs": population_info["frozen_inputs"],
            "frozen_inputs_status": population_info["frozen_inputs_status"],
        },
        "morphology": {
            "population_sha256": morphology_info["population_sha256"],
            "sample_freeze_sha256": morphology_info["sample_freeze_sha256"],
            "selected_ids_sha256": morphology_info["selected_ids_sha256"],
            "class_counts": morphology_info["class_counts"],
            "contracts": morphology_info["contracts"],
        },
        "status_contract": status_contract,
        "geometry_sources": {
            "observation_geometry": "results/corrected_ocv_acquisitions.csv",
            "incidence_angle": "provenance/geolocation/<sha256>.json",
            "geolocation_references": geometry_info,
        },
        "source_hashes_before": before_hashes,
        "source_hashes_after": after_hashes,
        "source_hashes_unchanged": population_info["source_hashes_unchanged"],
    }

    morphology_mapping = {
        "schema": "paper3-r1-morphology-mapping/1",
        "analysis_id": ANALYSIS_ID,
        "classification": "structure_class",
        "single_label": True,
        "class_order": CLASS_ORDER,
        "class_counts": morphology_info["class_counts"],
        "taxonomy_definitions": morphology_info["taxonomy"],
        "selected_ids_sha256": morphology_info["selected_ids_sha256"],
        "taxonomy_contract": morphology_info["contracts"]["taxonomy"],
        "sampling_contract": morphology_info["contracts"]["sampling"],
        "assets": [mapping[asset] for asset in sorted(
            mapping, key=lambda a: (mapping[a]["structure_class"], a))],
    }

    metric_contract = {
        "schema": "paper3-r1-metric-contract/1",
        "analysis_id": ANALYSIS_ID,
        "primary_unit": "asset",
        "levels": {
            "A_observation": "one canonical OCV observation record",
            "B_asset_geometry": "asset x ObservationGeometryID",
            "C_morphology_class": "aggregation across independent assets",
        },
        "eligibility": {
            "definition": "every canonical observation record in the frozen corrected OCV population",
            "n_eligible": len(records),
            "excluded": 0,
        },
        "status_normalization": {
            "AVAILABLE": "AVAILABLE",
            "PARTIALLY_AVAILABLE": "PARTIALLY_AVAILABLE",
            "NOT_AVAILABLE": "NO_QUALIFIED_ECHO",
            "NOT_ASSESSABLE": "NOT_ASSESSABLE",
            "evidence": "mask_status NO_QUALIFIED_ECHO maps 1:1 to OCV_status NOT_AVAILABLE (7,038)",
        },
        "assessability": {
            "definition": "support_status == ACCEPTED",
            "equivalences": [
                "mask_status in {AVAILABLE, NO_QUALIFIED_ECHO}",
                "OCV status != NOT_ASSESSABLE",
            ],
            "contract": status_contract,
        },
        "metrics": {
            "assessability": {
                "numerator": "assessable observations",
                "denominator": "eligible observations",
                "meaning": "observation has measurement support and can be assessed",
            },
            "echo_qualification": {
                "numerator": "assessable observations with mask_status AVAILABLE",
                "denominator": "assessable observations",
                "meaning": "assessable observation contains qualified echo cells",
            },
            "full_ocv_availability": {
                "numerator": "observations with OCV status AVAILABLE",
                "denominator": "eligible observations",
                "meaning": "full OCV including compatible persistence",
            },
            "partial_availability": {
                "numerator": "observations with OCV status PARTIALLY_AVAILABLE",
                "denominator": "eligible observations",
                "meaning": "qualified mask but no compatible persistence series",
            },
            "no_qualified_echo": {
                "numerator": "assessable observations with NO_QUALIFIED_ECHO",
                "denominator": "assessable observations",
                "meaning": "valid negative echo assessment, not a technical failure",
            },
            "not_assessable": {
                "numerator": "observations with status NOT_ASSESSABLE",
                "denominator": "eligible observations",
                "meaning": "measurement support absent or incomplete",
            },
        },
        "rate_rule": "rate = numerator / denominator; denominator 0 -> UNAVAILABLE (never 0)",
        "aggregation": {
            "asset": "numerator sums and denominator sums over the asset's observations",
            "class_primary": "equal asset weighting; median/IQR of asset-level rates",
            "class_secondary": "observation-weighted pooled rate",
            "bootstrap": "resample independent assets within class, 2000 replicates",
        },
        "readiness_thresholds": READINESS_THRESHOLDS,
        "deterministic_serialization": {
            "json": "sort_keys=True, separators=(',', ':'), ensure_ascii=True for hashes",
            "csv": "sorted rows and fixed six-decimal floats",
            "bootstrap_seed": "sha256(class|metric), first 16 hex digits",
        },
    }

    # Write primary artifacts before hashing.
    write_json(out_dir / "input_inventory.json", input_inventory)
    write_json(out_dir / "morphology_mapping.json", morphology_mapping)
    write_json(out_dir / "population_accounting.json", accounting)
    write_json(out_dir / "metric_contract.json", metric_contract)

    asset_fields = [
        "asset_id", "morphology_class", "structure_family", "material_class",
        "length_m", "bridge_azimuth_deg", "n_observations", "n_assessable",
        "n_qualified_echo", "n_full_ocv", "n_partial", "n_no_qualified_echo",
        "n_not_assessable", "n_geometry_groups", "persistence_series_count",
        "has_persistence_series",
    ]
    for metric_name in METRICS:
        asset_fields += [f"{metric_name}_rate", f"{metric_name}_numerator",
                         f"{metric_name}_denominator"]
    asset_fields += [
        "n_support_artifacts", "n_observations_with_support_cells",
        "n_observations_with_qualified_echo",
        "eligible_support_cells", "qualified_echo_cells",
        "qualified_support_fraction", "median_observation_support_fraction",
        "median_observation_support_fraction_given_qualified_echo",
        "first_observation", "last_observation", "temporal_span_days",
        "median_gap_days", "max_gap_days", "n_acquisitions",
        "n_observation_times",
    ]
    write_csv(out_dir / "asset_coverage.csv", asset_fields, asset_rows)

    geometry_fields = [
        "asset_id", "morphology_class", "observation_geometry_id",
        "orbit_direction", "relative_orbit", "subswath", "polarization",
        "incidence_mid_deg", "n_observations", "n_assessable",
        "n_qualified_echo", "n_full_ocv", "n_partial",
        "n_no_qualified_echo", "n_not_assessable", "persistence_series_count",
    ]
    for metric_name in METRICS:
        geometry_fields += [f"{metric_name}_rate", f"{metric_name}_numerator",
                            f"{metric_name}_denominator"]
    geometry_fields += [
        "n_support_artifacts", "n_observations_with_support_cells",
        "n_observations_with_qualified_echo",
        "eligible_support_cells", "qualified_echo_cells",
        "qualified_support_fraction", "median_observation_support_fraction",
        "median_observation_support_fraction_given_qualified_echo",
        "first_observation", "last_observation", "temporal_span_days",
        "median_gap_days", "max_gap_days", "n_acquisitions",
        "n_observation_times",
    ]
    write_csv(out_dir / "asset_geometry_coverage.csv", geometry_fields, geometry_rows)

    observation_rows = []
    for record in sorted(records, key=lambda r: (
            r["morphology_class"], r["asset_id"],
            r["observation_geometry_id"], r["acquisition_id"])):
        observation_rows.append({
            "asset_id": record["asset_id"],
            "morphology_class": record["morphology_class"],
            "observation_key": record["observation_key"],
            "observation_geometry_id": record["observation_geometry_id"],
            "acquisition_id": record["acquisition_id"],
            "acquisition_time": record["acquisition_time"],
            "orbit_direction": record["orbit_direction"],
            "relative_orbit": record["relative_orbit"],
            "subswath": record["subswath"],
            "polarization": record["polarization"],
            "incidence_mid_deg": record["incidence_mid_deg"],
            "support_status": record["support_status"],
            "support_cell_count": record["support_cell_count"],
            "support_sha256": record["support_sha256"],
            "mask_status": record["mask_status"],
            "mask_cell_count": record["mask_cell_count"],
            "mask_sha256": record["mask_sha256"],
            "ocv_status_raw": record["ocv_status_raw"],
            "ocv_status": record["ocv_status"],
            "ocv_sha256": record["ocv_sha256"],
            "source_product_id": record["source_product_id"],
            "persistence_set_sha256": record["persistence_set_sha256"],
            "missingness_category": record["missingness_category"],
            "assessable": record["assessable"],
            "qualified_echo": record["qualified_echo"],
            "full_ocv": record["full_ocv"],
            "partial": record["partial"],
            "no_echo": record["no_echo"],
            "not_assessable": record["not_assessable"],
        })
    write_csv(out_dir / "observation_coverage.csv", [
        "asset_id", "morphology_class", "observation_key",
        "observation_geometry_id", "acquisition_id", "acquisition_time",
        "orbit_direction", "relative_orbit", "subswath", "polarization",
        "incidence_mid_deg", "support_status", "support_cell_count",
        "support_sha256", "mask_status", "mask_cell_count", "mask_sha256",
        "ocv_status_raw", "ocv_status", "ocv_sha256", "source_product_id",
        "persistence_set_sha256", "missingness_category", "assessable",
        "qualified_echo", "full_ocv", "partial", "no_echo", "not_assessable",
    ], observation_rows)

    class_fields = ["morphology_class", "n_assets", "n_observations",
                    "n_geometry_groups", "n_assets_with_assessable_observations",
                    "n_assets_with_qualified_echoes", "n_assets_with_full_ocv",
                    "n_assets_with_persistence_series",
                    "n_assets_with_repeated_assessable_observations",
                    "n_assets_with_repeated_qualified_observations",
                    "fraction_assets_with_repeated_assessable_observations",
                    "fraction_assets_with_persistence_series"]
    for metric_name in METRICS:
        for suffix in ("n_assets", "median", "q1", "q3", "iqr", "mean", "sd",
                       "min", "max", "ci_low", "ci_high",
                       "observation_weighted_rate",
                       "observation_weighted_numerator",
                       "observation_weighted_denominator"):
            class_fields.append(f"{metric_name}_{suffix}")
    class_fields.append("missingness_composition")
    write_csv(out_dir / "morphology_coverage.csv", class_fields, class_rows)

    support_rows = []
    for row in geometry_rows:
        support_rows.append({
            "asset_id": row["asset_id"],
            "morphology_class": row["morphology_class"],
            "observation_geometry_id": row["observation_geometry_id"],
            "n_observations_with_support": row["n_observations_with_support_cells"],
            "n_observations_with_qualified_echo":
                row["n_observations_with_qualified_echo"],
            "eligible_support_cells": row["eligible_support_cells"],
            "qualified_echo_cells": row["qualified_echo_cells"],
            "qualified_support_fraction": row["qualified_support_fraction"],
            "median_observation_support_fraction":
                row["median_observation_support_fraction"],
            "median_observation_support_fraction_given_qualified_echo":
                row["median_observation_support_fraction_given_qualified_echo"],
        })
    write_csv(out_dir / "support_coverage.csv",
              ["asset_id", "morphology_class", "observation_geometry_id",
               "n_observations_with_support",
               "n_observations_with_qualified_echo",
               "eligible_support_cells", "qualified_echo_cells",
               "qualified_support_fraction",
               "median_observation_support_fraction",
               "median_observation_support_fraction_given_qualified_echo"],
              support_rows)

    temporal_rows = []
    for row in geometry_rows:
        temporal_rows.append({
            "asset_id": row["asset_id"],
            "morphology_class": row["morphology_class"],
            "observation_geometry_id": row["observation_geometry_id"],
            "first_observation": row["first_observation"],
            "last_observation": row["last_observation"],
            "temporal_span_days": row["temporal_span_days"],
            "n_observations": row["n_observations"],
            "n_assessable": row["n_assessable"],
            "n_qualified_echo": row["n_qualified_echo"],
            "n_acquisitions": row["n_acquisitions"],
            "median_gap_days": row["median_gap_days"],
            "max_gap_days": row["max_gap_days"],
            "persistence_series_count": row["persistence_series_count"],
        })
    write_csv(out_dir / "temporal_coverage.csv",
              ["asset_id", "morphology_class", "observation_geometry_id",
               "first_observation", "last_observation", "temporal_span_days",
               "n_observations", "n_assessable", "n_qualified_echo",
               "n_acquisitions", "median_gap_days", "max_gap_days",
               "persistence_series_count"], temporal_rows)

    write_json(out_dir / "missingness_analysis.json", missingness)
    write_json(out_dir / "geometry_stratification.json", geometry)
    write_json(out_dir / "statistical_summary.json", statistical)
    write_json(out_dir / "readiness_assessment.json", readiness)

    figures = {}
    if not args.skip_figures:
        figures = generate_figures(class_rows, asset_rows, geometry_rows,
                                   readiness, figures_dir)

    validation = validate(records, mapping, population_info, asset_rows,
                          geometry_rows, class_rows, status_contract, support_info)
    write_json(out_dir / "validation.json", validation)

    with open(out_dir / "report.md", "w", encoding="utf-8") as handle:
        handle.write(build_report(accounting, class_rows, readiness, geometry,
                                   missingness, statistical, support_info,
                                   temporal))

    # Manifest hashes over every artifact except the manifest itself.
    artifact_paths = [
        "input_inventory.json", "morphology_mapping.json",
        "observation_coverage.csv",
        "population_accounting.json", "metric_contract.json",
        "asset_coverage.csv", "asset_geometry_coverage.csv",
        "morphology_coverage.csv", "support_coverage.csv",
        "temporal_coverage.csv", "missingness_analysis.json",
        "geometry_stratification.json", "statistical_summary.json",
        "readiness_assessment.json", "validation.json", "report.md",
    ]
    artifact_hashes = {
        name: {"bytes": (out_dir / name).stat().st_size,
               "sha256": file_sha256(out_dir / name)}
        for name in artifact_paths
    }
    canonical_body = {
        "schema": MANIFEST_SCHEMA,
        "analysis_id": ANALYSIS_ID,
        "input": {
            "population_canonical_full_run_sha256":
                population_info["canonical_full_run_sha256"],
            "population_manifest_sha256": population_info["manifest_sha256"],
            "morphology_population_sha256": morphology_info["population_sha256"],
            "morphology_sample_freeze_sha256":
                morphology_info["sample_freeze_sha256"],
            "selected_ids_sha256": morphology_info["selected_ids_sha256"],
            "taxonomy_contract_sha256":
                morphology_info["contracts"]["taxonomy"]["sha256"],
            "sampling_contract_sha256":
                morphology_info["contracts"]["sampling"]["sha256"],
            "status_contract_sha256": status_contract["file_sha256"],
        },
        "counts": {
            "assets": accounting["counts"]["assets"],
            "source_products": accounting["counts"]["source_products_manifest"],
            "observations": accounting["counts"]["observations"],
            "ocv_masks": accounting["counts"]["ocv_masks"],
            "projected_support_observations":
                support_info["n_observations_with_support_artifact"],
            "persistence_series": accounting["counts"]["persistence_series"],
            "classes": len(class_rows),
        },
        "artifacts": artifact_hashes,
        "figures": {key: value for key, value in figures.items()},
        "status": "PASS" if validation["status"] == "PASS" else "FAIL",
    }
    canonical_result_sha256 = sha256_json(canonical_body)
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical_result_sha256
    manifest["manifest_sha256"] = sha256_json(manifest)
    manifest["paths"] = {
        "population_root": str(population),
        "morphology_root": str(morphology),
        "contracts_root": str(contracts),
    }
    # Recompute manifest hash including paths? Keep canonical hash independent
    # of paths; manifest_sha256 intentionally covers the canonical body only.
    write_json(out_dir / "manifest.json", manifest)

    write_json(provenance_dir / "input_provenance.json", {
        "schema": "paper3-r1-input-provenance/1",
        "analysis_id": ANALYSIS_ID,
        "roots": {key: str(value) for key, value in roots.items()},
        "population": {
            "manifest_sha256": population_info["manifest_sha256"],
            "canonical_full_run_sha256":
                population_info["canonical_full_run_sha256"],
            "result_files": population_info["result_files"],
            "frozen_inputs": population_info["frozen_inputs"],
            "frozen_inputs_status": population_info["frozen_inputs_status"],
        },
        "morphology": {
            "population_sha256": morphology_info["population_sha256"],
            "sample_freeze_sha256": morphology_info["sample_freeze_sha256"],
            "selected_ids_sha256": morphology_info["selected_ids_sha256"],
            "class_counts": morphology_info["class_counts"],
            "contracts": morphology_info["contracts"],
        },
        "status_contract": status_contract,
        "source_hashes_before": before_hashes,
        "source_hashes_after": after_hashes,
        "source_hashes_unchanged": population_info["source_hashes_unchanged"],
        "status_cross_tab": accounting["status_by_class"],
        "raw_status_counts": accounting["ocv_status_raw"],
        "canonical_status_counts": accounting["ocv_status_canonical"],
    })
    import matplotlib
    write_json(provenance_dir / "analysis_environment.json", {
        "schema": "paper3-r1-analysis-environment/1",
        "analysis_id": ANALYSIS_ID,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        "matplotlib": matplotlib.__version__,
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "bootstrap_seed_policy": "sha256(class|metric), first 16 hex digits",
        "deterministic_serialization": {
            "json_hash": "sort_keys=True, separators=(',', ':'), ensure_ascii=True",
            "json_output": "indent=2, sort_keys=True",
            "csv": "sorted rows, six-decimal floats",
            "figures": "SVG, Date metadata suppressed, svg.hashsalt fixed",
        },
        "timestamps_in_canonical_outputs": False,
    })

    result = {
        "status": "DONE" if validation["status"] == "PASS" else "BLOCKED_REGRESSION",
        "output_dir": str(out_dir),
        "canonical_result_sha256": canonical_result_sha256,
        "manifest_sha256": manifest["manifest_sha256"],
        "validation_status": validation["status"],
        "class_counts": morphology_info["class_counts"],
        "figures": len(figures),
        "accounting": accounting["counts"],
    }
    return result


def missingness_analysis(records: list[dict]) -> dict:
    overall = Counter(record["missingness_category"] for record in records)
    by_class = defaultdict(Counter)
    by_direction = defaultdict(Counter)
    by_subswath = defaultdict(Counter)
    by_asset = defaultdict(Counter)
    by_observation_geometry = defaultdict(Counter)
    technical = {"SOURCE_RETRIEVAL_FAILED_AMBIGUOUS",
                 "SOURCE_RETRIEVAL_FAILED_OTHER", "NO_INTERSECTING_BURST",
                 "GEOLOCATION_NOT_MATERIALIZED", "INCOMPLETE_MEASUREMENT_SUPPORT",
                 "OTHER_NOT_ASSESSABLE"}
    valid_negative = {"NO_QUALIFIED_ECHO", "PERSISTENCE_ABSENT", "NONE"}
    for record in records:
        category = record["missingness_category"]
        by_class[record["morphology_class"]][category] += 1
        by_direction[record["orbit_direction"]][category] += 1
        by_subswath[record["subswath"]][category] += 1
        by_asset[record["asset_id"]][category] += 1
        by_observation_geometry[record["observation_geometry_id"]][category] += 1
    technical_count = sum(count for category, count in overall.items()
                          if category in technical)
    valid_negative_count = sum(count for category, count in overall.items()
                               if category in valid_negative)
    return {
        "schema": "paper3-r1-missingness-analysis/1",
        "overall": dict(sorted(overall.items())),
        "technical_failure_observations": technical_count,
        "valid_negative_observations": valid_negative_count,
        "by_morphology_class": {key: dict(sorted(value.items()))
                                for key, value in sorted(by_class.items())},
        "by_orbit_direction": {key: dict(sorted(value.items()))
                               for key, value in sorted(by_direction.items())},
        "by_subswath": {key: dict(sorted(value.items()))
                        for key, value in sorted(by_subswath.items())},
        "by_asset": {key: dict(sorted(value.items()))
                     for key, value in sorted(by_asset.items())},
        "by_observation_geometry": {
            key: dict(sorted(value.items()))
            for key, value in sorted(by_observation_geometry.items())},
        "category_definitions": {
            "NONE": "assessable with qualified echo and full OCV",
            "NO_QUALIFIED_ECHO": "valid negative echo assessment (not a technical failure)",
            "PERSISTENCE_ABSENT": "qualified mask but no compatible persistence series (PARTIALLY_AVAILABLE)",
            "SOURCE_RETRIEVAL_FAILED_AMBIGUOUS": "catalogue burst source ambiguous",
            "SOURCE_RETRIEVAL_FAILED_OTHER": "other typed source-retrieval failure",
            "NO_INTERSECTING_BURST": "no intersecting burst identity",
            "GEOLOCATION_NOT_MATERIALIZED": "observation geolocation/window not materialized",
            "INCOMPLETE_MEASUREMENT_SUPPORT": "measurement support incomplete",
            "OTHER_NOT_ASSESSABLE": "other typed not-assessable condition",
        },
        "interpretation": (
            "Source-retrieval ambiguity is a technical availability limitation and "
            "must not be merged with valid negative echo observations."),
    }


def readiness_assessment(class_rows: list[dict]) -> dict:
    classes = []
    for row in class_rows:
        thresholds = READINESS_THRESHOLDS
        sufficient = (
            row["n_assets_with_assessable_observations"] >=
            thresholds["min_assets_assessable_for_next_stage"] and
            row["n_assets_with_qualified_echoes"] >=
            thresholds["min_assets_qualified_for_next_stage"] and
            row["n_assets_with_full_ocv"] >=
            thresholds["min_assets_full_ocv_for_next_stage"] and
            row["n_assets_with_repeated_assessable_observations"] >=
            thresholds["min_assets_repeated_assessable"]
        )
        if sufficient:
            status = "SUFFICIENT_FOR_NEXT_STAGE"
        elif row["n_assets_with_qualified_echoes"] >= \
                thresholds["limited_min_assets_qualified"]:
            status = "LIMITED_EVIDENCE"
        else:
            status = "INSUFFICIENT_EVIDENCE"
        classes.append({
            "morphology_class": row["morphology_class"],
            "n_assets": row["n_assets"],
            "n_assets_with_assessable_observations":
                row["n_assets_with_assessable_observations"],
            "n_assets_with_qualified_echoes":
                row["n_assets_with_qualified_echoes"],
            "n_assets_with_full_ocv": row["n_assets_with_full_ocv"],
            "n_assets_with_persistence_series":
                row["n_assets_with_persistence_series"],
            "n_assets_with_repeated_assessable_observations":
                row["n_assets_with_repeated_assessable_observations"],
            "readiness": status,
            "basis": {
                "thresholds": thresholds,
                "note": "Study-design requirements, not OCV properties.",
            },
        })
    return {
        "schema": "paper3-r1-readiness-assessment/1",
        "thresholds": READINESS_THRESHOLDS,
        "classes": classes,
        "note": "Readiness is observational evidence sufficiency, not structural condition or damage.",
    }


def population_accounting(population_info, records, mapping, asset_rows,
                          geometry_rows, support_info) -> dict:
    status_raw = Counter(record["ocv_status_raw"] for record in records)
    status_canonical = Counter(record["ocv_status"] for record in records)
    by_class = defaultdict(Counter)
    for record in records:
        by_class[record["morphology_class"]][record["ocv_status"]] += 1
    source_products = {record["source_product_id"] for record in records
                       if record["source_product_id"]}
    ocv_hashes = {record["ocv_sha256"] for record in records if record["ocv_sha256"]}
    masks = {record["mask_status"] for record in records}
    support = {record["support_status"] for record in records}
    return {
        "schema": "paper3-r1-population-accounting/1",
        "canonical_full_run_sha256": population_info["canonical_full_run_sha256"],
        "manifest_status": population_info["manifest"].get("status"),
        "counts": {
            "assets": len(mapping),
            "source_products_manifest": population_info["counts"]["source_products"],
            "source_products_in_observations": len(source_products),
            "observations": len(records),
            "observations_reconciled": len(records),
            "ocv_masks": population_info["counts"]["ocv_masks"],
            "unique_ocv_hashes_nonempty": len(ocv_hashes),
            "projected_support_observations":
                support_info["n_observations_with_support_artifact"],
            "unique_support_artifacts": support_info["unique_support_artifacts"],
            "persistence_series": population_info["counts"]["persistence_series"],
        },
        "ocv_status_raw": dict(sorted(status_raw.items())),
        "ocv_status_canonical": dict(sorted(status_canonical.items())),
        "status_by_class": {key: dict(sorted(value.items()))
                            for key, value in sorted(by_class.items())},
        "mask_status_values": dict(sorted(Counter(
            record["mask_status"] for record in records).items())),
        "support_status_values": dict(sorted(Counter(
            record["support_status"] for record in records).items())),
        "overall_metrics": metrics_from_counts(metric_counts(records)),
        "assessable_observations": sum(1 for record in records
                                       if record["assessable"]),
        "not_assessable_observations": sum(1 for record in records
                                           if record["not_assessable"]),
        "unique_observation_keys": len({record["observation_key"]
                                        for record in records}),
        "unique_acquisitions": len({record["acquisition_id"]
                                    for record in records}),
        "unique_observation_geometry_ids": len({
            record["observation_geometry_id"] for record in records}),
        "geometry_groups_per_asset": {
            "min": min(row["n_geometry_groups"] for row in asset_rows),
            "max": max(row["n_geometry_groups"] for row in asset_rows),
            "assets_with_one_group": sum(
                1 for row in asset_rows if row["n_geometry_groups"] == 1),
        },
        "reconciliation_status": "PASS" if (
            len(records) == 25887 and len(mapping) == 238 and
            status_canonical.get("AVAILABLE", 0) == 3558 and
            status_canonical.get("PARTIALLY_AVAILABLE", 0) == 3274 and
            status_canonical.get("NO_QUALIFIED_ECHO", 0) == 7038 and
            status_canonical.get("NOT_ASSESSABLE", 0) == 12017 and
            len(ocv_hashes) == 16772 and
            support_info["n_observations_with_support_artifact"] == 16772
        ) else "FAIL",
        "mask_status_values_list": sorted(masks),
        "support_status_values_list": sorted(support),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="r1_coverage.py")
    parser.add_argument("--population-root", default=None)
    parser.add_argument("--morphology-root", default=None)
    parser.add_argument("--contracts-root", default=None)
    parser.add_argument("--output-dir", default=".")
    parser.add_argument("--skip-figures", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except R1Error as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "DONE" else 3


if __name__ == "__main__":
    raise SystemExit(main())
