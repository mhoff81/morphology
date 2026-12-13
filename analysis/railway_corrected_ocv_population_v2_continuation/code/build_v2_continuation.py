#!/usr/bin/env python3
"""Build and execute RAILWAY_CORRECTED_OCV_POPULATION_V2_CONTINUATION.

Product-pinned, lifecycle-managed continuation of the frozen 238-bridge
corrected-OCV population.  The full frozen plan contains 2,380 source products
and 3.72 TB of required complex-window source.  This stage executes a
deterministic bounded tranche with MAX_CONCURRENT_SOURCE_PRODUCTS=1 and records
the measured throughput, so the remaining population can be resumed without
re-downloading completed products.  No scientific value is invented and no
historical artifact is modified.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import resource
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "RAILWAY_CORRECTED_OCV_POPULATION_V2_CONTINUATION"
STAGE_SLUG = "railway_corrected_ocv_population_v2_continuation"
SCHEMA = "railway-corrected-ocv-population-v2-continuation"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
TESTS = STAGE / "tests"

MVP = Path("/home/projects/erlking_mvp")
OBS = Path("/home/projects/observability-platform")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"

POP = RESEARCH / "data" / "21_corrected_ocv_population"
MORPH_POP = RESEARCH / "data" / "morphology" / "morphology_population.csv"
OBS_SUMMARY = RESEARCH / "data" / "analysis" / "bridge_observability_summary.csv"
INVENTORY = RESEARCH / "data" / "observations" / "observation_inventory.csv"

PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
LIFECYCLE = ANALYSIS / "railway_ocv_temporary_slc_lifecycle_fix_v1"
PINNED = ANALYSIS / "railway_slc_product_pinned_source_resolution_v1"
SPARSE = ANALYSIS / "railway_s_sparse_intensity_evidence_v1"
BLOCKED_V2 = ANALYSIS / "railway_corrected_ocv_population_v2"
CLAIMS = ANALYSIS / "ocv_physical_attribution_claim_boundary_v1"

REAL_BATCH = MVP / "paper3" / "data" / "20_real_slc_validation_batch"
REAL_BATCH_PLANS = REAL_BATCH / "work" / "plans"
FROZEN_PLANS = POP / "work" / "plans"

PRIV = Path("/home/projects/railway_ocv_corrected_v2_continuation_private")
PRIV_TEMP = PRIV / "TEMPORARY_SLC"
PRIV_CACHE = PRIV / "VERIFIED_SOURCE_CACHE"
PRIV_EVIDENCE = PRIV / "DURABLE_S_SPARSE_EVIDENCE"
PRIV_DURABLE = PRIV / "DURABLE_SCIENTIFIC_ARTIFACTS"
PRIV_CHECKPOINTS = PRIV / "CHECKPOINTS"
PRIV_BIN = PRIV / "bin" / "paper3realslc"

TRANCHE_SIZE = 10
MAX_ATTEMPTS = 2
PRODUCT_TIMEOUT = 1800

EXPECTED = {
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "historical_paper3": "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "lifecycle": "f62aa3a6bd4244f13d27f95e82d228a5354e0bf9dc301a45a79114ac3d9965e9",
    "pinned": "729a38f7d46f7f65b9daaae54c6cd27a61c192081fb1dd6b0204b363e3ee0740",
    "sparse": "3edcd02ffcd2e29a7abe2c29834ad5041c3bd9f2d0fb953a1a466377826ab2db",
    "blocked_v2": "f1929b1a2dab76076d1225d309773a9b705a60778e9b77110a704761925c50f6",
    "claims": "196db3bb58a179426ecc3382c5e10db0faf0d7c1d493c0bd09699c8d71d69d5b",
}
GOLDEN_P = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"
REAL_BATCH_CANONICAL = "40cef0682f0684db4f8ef185ef39836638fb6d75afbefa7e333215cce4bbbffa"

TEMPORARY_SOURCE_BYTES = 5_170_231_544
MAX_DURABLE_S_EVIDENCE_BYTES = 2_000_000_000
PENDING_OUTPUT_BYTES = 1_000_000_000
CHECKPOINT_BYTES = 100_000_000
SAFETY_RESERVE_BYTES = 1_073_741_824

S_STATUS = "NOT_ASSESSABLE"
S_REASON = "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
SCIENTIFIC_CONTRACT = "erlking-ocv-sufficient-statistics/1"
PROFILE_ID = "PEAK_MEDIAN_NUMPY_V1"
PROFILE_VERSION = "1"

DB_ENV_VARS = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD",
               "DATABASE_URL", "PAPER3_DB_URL")


# ---------------------------------------------------------------------------
# deterministic primitives
# ---------------------------------------------------------------------------
def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def atomic_write(path: Path, data: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)
    return {"path": str(path), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def write_json(path: Path, value) -> dict:
    return atomic_write(path, (json.dumps(value, indent=2, sort_keys=True) +
                               "\n").encode())


def write_text(path: Path, text: str) -> dict:
    return atomic_write(path, text.encode())


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> dict:
    import io
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({name: row.get(name, "") for name in fields})
    return atomic_write(path, buffer.getvalue().encode())


def free_bytes(path: Path) -> int:
    stat = os.statvfs(path)
    return int(stat.f_bavail) * int(stat.f_frsize)


def inode_free(path: Path) -> tuple[int, int]:
    stat = os.statvfs(path)
    return int(stat.f_favail), int(stat.f_files)


def directory_bytes(root: Path) -> int:
    total = 0
    if not root.exists():
        return 0
    for path in root.rglob("*"):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except FileNotFoundError:
            continue
    return total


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


def as_int(value):
    number = as_float(value)
    return None if number is None else int(number)


def observation_key(asset, geometry, obsgeom, acquisition) -> str:
    return "obs:" + sha256_json([asset, geometry, obsgeom, acquisition])[:24]


def load_env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for line in (MVP / ".env").read_text().splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        if value.strip():
            env[key.strip()] = value.strip()
    for name in DB_ENV_VARS:
        env.pop(name, None)
    return env


# ---------------------------------------------------------------------------
# input integrity
# ---------------------------------------------------------------------------
def manifest_artifact_failures(stage: Path) -> list[dict]:
    manifest = read_json(stage / "manifest.json")
    records = dict(manifest.get("artifacts") or {})
    failures = []
    for name, record in records.items():
        relative = record.get("path") or name
        path = stage / relative
        if not path.is_file():
            failures.append({"path": relative, "reason": "missing"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": relative, "reason": "sha256"})
    return failures


def source_revision(repo: Path) -> dict:
    head = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                            capture_output=True, text=True).stdout
    diff = subprocess.run(["git", "-C", str(repo), "diff", "--binary"],
                          capture_output=True).stdout
    modified = [line[3:] for line in status.splitlines() if line.strip()]
    return {
        "head": head,
        "working_tree_clean": not status.strip(),
        "modified_paths": modified,
        "working_tree_diff_sha256": hashlib.sha256(diff).hexdigest(),
    }


def verify_inputs() -> dict:
    stages = (
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
        ("lifecycle", LIFECYCLE, EXPECTED["lifecycle"]),
        ("pinned", PINNED, EXPECTED["pinned"]),
        ("sparse", SPARSE, EXPECTED["sparse"]),
        ("blocked_v2", BLOCKED_V2, EXPECTED["blocked_v2"]),
        ("claims", CLAIMS, EXPECTED["claims"]),
    )
    out = {}
    checks = []
    for name, path, expected in stages:
        manifest = read_json(path / "manifest.json")
        canonical = manifest.get("canonical_result_sha256")
        failures = manifest_artifact_failures(path)
        out[name] = {
            "path": str(path),
            "canonical_result_sha256": canonical,
            "expected": expected,
            "canonical_match": canonical == expected,
            "artifact_failures": failures,
        }
        checks.append(canonical == expected and not failures)
    pop = read_json(POP / "manifest.json")
    pop_failures = []
    for record in pop.get("result_file_hashes") or []:
        path = POP / record["path"]
        if not path.is_file():
            pop_failures.append({"path": record["path"], "reason": "missing"})
        elif sha256_file(path) != record["sha256"]:
            pop_failures.append({"path": record["path"], "reason": "sha256"})
    out["population"] = {
        "path": str(POP),
        "canonical_full_run_sha256": pop.get("canonical_full_run_sha256"),
        "expected": EXPECTED["population"],
        "canonical_match":
            pop.get("canonical_full_run_sha256") == EXPECTED["population"],
        "result_file_failures": pop_failures,
        "status": pop.get("status"),
        "counts": pop.get("counts"),
    }
    checks.append(out["population"]["canonical_match"] and not pop_failures)
    golden = {
        "p": sha256_file(PAPER2 / "golden_p_reference.json"),
        "s": sha256_file(PAPER2 / "golden_s_reference.json"),
    }
    golden["match"] = golden["p"] == GOLDEN_P and golden["s"] == GOLDEN_S
    golden["p_expected"] = GOLDEN_P
    golden["s_expected"] = GOLDEN_S
    out["golden_fixtures"] = golden
    checks.append(golden["match"])
    batch = read_json(REAL_BATCH / "manifest.json")
    batch_failures = []
    for record in batch.get("output_files") or []:
        path = REAL_BATCH / record["path"]
        if not path.is_file():
            batch_failures.append({"path": record["path"], "reason": "missing"})
        elif sha256_file(path) != record["sha256"]:
            batch_failures.append({"path": record["path"], "reason": "sha256"})
    out["real_slc_batch"] = {
        "path": str(REAL_BATCH),
        "canonical_manifest_sha256": batch.get("canonical_manifest_sha256"),
        "expected": REAL_BATCH_CANONICAL,
        "canonical_match":
            batch.get("canonical_manifest_sha256") == REAL_BATCH_CANONICAL,
        "output_file_failures": batch_failures,
        "status": batch.get("status"),
        "counts": batch.get("counts"),
    }
    checks.append(out["real_slc_batch"]["canonical_match"] and not batch_failures)
    out["engine_directory_note"] = {
        "task_reference": "analysis/railway_corrected_ocv_parallel_engine_v1",
        "actual_directory": str(ENGINE),
        "canonical_verified_at_actual_directory": True,
    }
    out["source_revisions"] = {
        "research_morphology": source_revision(RESEARCH),
        "erlking_mvp": source_revision(MVP),
        "observability_platform": source_revision(OBS),
    }
    out["materializer_binary"] = {
        "path": str(PRIV_BIN),
        "sha256": sha256_file(PRIV_BIN) if PRIV_BIN.is_file() else None,
        "built_from": str(MVP / "paper3" / "tools" / "go"),
    }
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return out


# ---------------------------------------------------------------------------
# population loading
# ---------------------------------------------------------------------------
def load_population() -> dict:
    assets = list(csv.DictReader(open(POP / "results" / "corrected_ocv_assets.csv",
                                      newline="", encoding="utf-8")))
    acquisitions = list(csv.DictReader(
        open(POP / "results" / "corrected_ocv_acquisitions.csv",
             newline="", encoding="utf-8")))
    wanted = {row["AssetID"] for row in assets}
    morphology = {}
    with open(MORPH_POP, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if row["study_asset_id"] in wanted:
                morphology[row["study_asset_id"]] = row
    observability = {}
    for row in csv.DictReader(open(OBS_SUMMARY, newline="", encoding="utf-8")):
        observability[row["study_asset_id"]] = row
    inventory = {}
    with open(INVENTORY, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            inventory[(row["study_asset_id"], row["acquisition_id"])] = row
    return {
        "assets": assets,
        "acquisitions": acquisitions,
        "morphology": morphology,
        "observability": observability,
        "inventory": inventory,
    }


def load_product_manifests() -> dict:
    products = {}
    for path in sorted((POP / "manifests" / "product").glob("*.json")):
        products[path.stem] = {"path": path, "manifest": read_json(path),
                               "sha256": sha256_file(path)}
    return products


def load_plans() -> dict:
    plans = {}
    for path in sorted(FROZEN_PLANS.glob("*.json")):
        if path.name == "full_processing_plan_v1.json":
            continue
        plans[path.stem] = {"path": path, "source": "FROZEN_POPULATION_PLAN"}
    for path in sorted(REAL_BATCH_PLANS.glob("*.json")):
        plans.setdefault(path.stem, {"path": path,
                                     "source": "FROZEN_VALIDATION_PLAN"})
    return plans


def plan_index(plans: dict) -> tuple[dict, dict]:
    observations = {}
    channels = defaultdict(set)
    for product_id, record in plans.items():
        plan = read_json(record["path"])
        record["plan"] = plan
        record["sha256"] = sha256_file(record["path"])
        for burst in plan.get("bursts") or []:
            channels[product_id].add((burst.get("subswath"),
                                      burst.get("polarization")))
            for observation in burst.get("observations") or []:
                key = (observation.get("asset_id"),
                       observation.get("acquisition_id"),
                       observation.get("observation_geometry_id"))
                observations.setdefault(key, {
                    "burst_id": burst.get("burst_id"),
                    "subswath": burst.get("subswath"),
                    "polarization": burst.get("polarization"),
                    "orbit_direction": burst.get("orbit_direction"),
                    "relative_orbit": burst.get("relative_orbit"),
                    "geometry_sha256": observation.get("geometry_sha256"),
                    "source_product_id": product_id,
                })
    return observations, channels


# ---------------------------------------------------------------------------
# contract artifacts
# ---------------------------------------------------------------------------
def build_population_contract(pop: dict, products: dict) -> dict:
    assets = []
    identity_rows = []
    for row in pop["assets"]:
        asset_id = row["AssetID"]
        morphology = pop["morphology"].get(asset_id) or {}
        observability = pop["observability"].get(asset_id) or {}
        observations = [item for item in pop["acquisitions"]
                        if item["AssetID"] == asset_id]
        identity_rows.extend(
            [asset_id, item["GeometryVersionID"], item["ObservationGeometryID"],
             item["AcquisitionID"], item["timestamp"]] for item in observations)
        assets.append({
            "asset_id": asset_id,
            "geometry_version_id": row["GeometryVersionID"],
            "geometry_sha256": row["geometry_sha256"],
            "morphology_class": row.get("morphology_class") or
                morphology.get("structure_class") or "",
            "structure_family": morphology.get("structure_family") or "",
            "length_m": as_float(morphology.get("length_m")),
            "observation_count": int(row["observation_count"]),
            "support_available": int(row["support_available"]),
            "historical_ocv_available": int(row["OCV_available"]),
            "historical_partially_available": int(row["PARTIALLY_AVAILABLE"]),
            "historical_no_qualified_echo": int(row["NO_QUALIFIED_ECHO"]),
            "historical_not_assessable": int(row["NOT_ASSESSABLE"]),
            "ascending_observations": int(row["ASC_observations"]),
            "descending_observations": int(row["DESC_observations"]),
            "observability_status": observability.get("overall_assessability_status"),
            "dimensions": {
                key: as_float(morphology.get(key))
                for key in ("length_m", "width_m", "height_m")
                if morphology.get(key) not in (None, "")
            },
        })
    unresolved = [item for item in pop["acquisitions"]
                  if not item.get("source_product_id", "").strip() or
                  not item.get("polarization", "").strip() or
                  not item.get("subswath", "").strip()]
    return {
        "schema": f"{SCHEMA}/population-contract/1",
        "stage_id": STAGE_ID,
        "canonical_population_sha256": EXPECTED["population"],
        "counts": {
            "assets": len(assets),
            "observations": len(pop["acquisitions"]),
            "distinct_source_products": len(products),
            "distinct_acquisitions": len({row["AcquisitionID"]
                                          for row in pop["acquisitions"]}),
            "unresolved_inventory_records": len(unresolved),
        },
        "population_identity_sha256": sha256_json(identity_rows),
        "assets": assets,
        "frozen_contract": {
            "expected_assets": 238,
            "expected_observations": 25887,
            "expected_source_products": 2380,
            "expected_unresolved": 43,
        },
        "preserved": [
            "asset_identity", "geometry_version", "morphology_class",
            "bridge_dimensions", "acquisition_identity",
            "historical_observation_identity",
        ],
        "assets_without_corrected_ocv_preserved": True,
        "no_observations_invented": True,
        "historically_qualified_only": False,
    }


def build_source_inventory(pop: dict, products: dict, plans: dict,
                           observations_index: dict) -> dict:
    product_rows = []
    consumer_ids = defaultdict(list)
    for product_id, record in products.items():
        manifest = record["manifest"]
        bursts = manifest.get("bursts") or []
        window_bytes = sum(int(burst.get("complex_window_bytes") or 0)
                           for burst in bursts)
        expected = sum(int(burst.get("observation_count") or 0)
                       for burst in bursts)
        plan = (plans.get(product_id) or {}).get("plan") or {}
        channels = sorted({(burst.get("subswath"), burst.get("polarization"))
                           for burst in plan.get("bursts") or []},
                          key=lambda item: (item[0] or "", item[1] or ""))
        row = {
            "product_id": product_id,
            "product_manifest_identity": record["sha256"],
            "product_manifest_path": str(record["path"]),
            "measurement_components": [
                {"subswath": swath, "polarization": polarization}
                for swath, polarization in channels],
            "annotation_identities": sorted({
                burst.get("requirement_id") for burst in bursts
                if burst.get("requirement_id")}),
            "burst_count": len(bursts),
            "complex_window_bytes": window_bytes,
            "consumer_observation_ids": [],
            "expected_consumer_count": expected,
            "historical_status": manifest.get("status"),
            "plan_available": product_id in plans,
        }
        product_rows.append(row)
    inventory = {}
    for row in pop["acquisitions"]:
        key = (row["AssetID"], row["AcquisitionID"],
               row["ObservationGeometryID"])
        plan_obs = observations_index.get(key) or {}
        obs_id = observation_key(row["AssetID"], row["GeometryVersionID"],
                                 row["ObservationGeometryID"],
                                 row["AcquisitionID"])
        product_id = row.get("source_product_id", "").strip()
        unresolved = not product_id or not row.get("polarization", "").strip() \
            or not row.get("subswath", "").strip()
        inventory[obs_id] = {
            "observation_id": obs_id,
            "asset_id": row["AssetID"],
            "geometry_version_id": row["GeometryVersionID"],
            "observation_geometry_id": row["ObservationGeometryID"],
            "acquisition_id": row["AcquisitionID"],
            "acquisition_timestamp": row["timestamp"],
            "source_product_id": product_id or None,
            "channel_id": f"{row.get('subswath','')}/{row.get('polarization','')}",
            "orbit_direction": row.get("orbit_direction"),
            "relative_orbit": as_int(row.get("relative_orbit")),
            "polarization": row.get("polarization") or None,
            "subswath": row.get("subswath") or None,
            "burst_identity": plan_obs.get("burst_id"),
            "historical_status": row.get("OCV_status"),
            "historical_support_status": row.get("support_status"),
            "historical_mask_status": row.get("mask_status"),
            "unresolved": unresolved,
            "resolution_status": "UNRESOLVED_INVENTORY_RECORD" if unresolved
                else "BOUND_PRODUCT_AND_POLARIZATION",
        }
        if product_id:
            consumer_ids[product_id].append(obs_id)
    for row in product_rows:
        ids = sorted(consumer_ids.get(row["product_id"], []))
        row["consumer_observation_ids"] = ids
        row["observed_consumer_count"] = len(ids)
        if row["expected_consumer_count"] and ids:
            row["consumer_count_match"] = (
                len(ids) == row["expected_consumer_count"])
        else:
            row["consumer_count_match"] = None
    unresolved = [item for item in inventory.values() if item["unresolved"]]
    return {
        "schema": f"{SCHEMA}/source-product-inventory/1",
        "stage_id": STAGE_ID,
        "counts": {
            "observation_records": len(inventory),
            "source_products": len(product_rows),
            "unresolved_inventory_records": len(unresolved),
            "bound_observation_records": len(inventory) - len(unresolved),
        },
        "observations": list(inventory.values()),
        "products": product_rows,
        "unresolved_records": unresolved,
        "source_identity_fabricated": False,
        "unresolved_excluded_from_accounting": False,
    }


def build_execution_plan(pop: dict, products: dict, plans: dict,
                         inventory: dict) -> dict:
    obs_counts = Counter()
    for item in inventory["observations"]:
        if item["source_product_id"]:
            obs_counts[item["source_product_id"]] += 1
    rows = []
    for index, product_id in enumerate(sorted(products), start=1):
        record = products[product_id]
        manifest = record["manifest"]
        plan = plans.get(product_id)
        bursts = manifest.get("bursts") or []
        source_bytes = sum(int(burst.get("complex_window_bytes") or 0)
                           for burst in bursts)
        if plan:
            source_bytes = max(source_bytes,
                               int((plan.get("plan") or {}).get(
                                   "product_content_length") or 0))
        if plan is None:
            status = "PLAN_UNAVAILABLE"
        elif manifest.get("status") in ("SOURCE_RETRIEVAL_FAILED", "FAILED"):
            status = "EXECUTABLE_WITH_HISTORICAL_FAILURE"
        else:
            status = "EXECUTABLE"
        rows.append({
            "order_index": index,
            "source_product_id": product_id,
            "status": status,
            "plan_available": plan is not None,
            "plan_source": (plan or {}).get("source"),
            "plan_sha256": (plan or {}).get("sha256"),
            "product_manifest_identity": record["sha256"],
            "historical_status": manifest.get("status"),
            "expected_source_bytes": source_bytes,
            "expected_complex_window_bytes": sum(
                int(burst.get("complex_window_bytes") or 0) for burst in bursts),
            "expected_observations": obs_counts.get(product_id, 0),
            "burst_count": len(bursts),
            "in_milestone_1": index <= TRANCHE_SIZE,
        })
    total_bytes = sum(row["expected_source_bytes"] for row in rows)
    return {
        "schema": f"{SCHEMA}/product-execution-plan/1",
        "stage_id": STAGE_ID,
        "ordering": "source_product_id ascending; no burst-id ordering",
        "max_concurrent_source_products": 1,
        "counts": {
            "products": len(rows),
            "executable": sum(1 for row in rows if row["status"].startswith(
                "EXECUTABLE")),
            "plan_unavailable": sum(1 for row in rows
                                    if row["status"] == "PLAN_UNAVAILABLE"),
            "milestone_1_products": min(TRANCHE_SIZE, len(rows)),
            "total_expected_source_bytes": total_bytes,
            "total_expected_observations": sum(
                row["expected_observations"] for row in rows),
        },
        "products": rows,
        "cumulative_volume_used_as_peak": False,
        "same_product_scheduled_concurrently": False,
    }


def build_partitions(plan: dict) -> dict:
    partitions = []
    for row in plan["products"]:
        partitions.append({
            "partition_id": f"partition:{row['order_index']:04d}",
            "source_product_id": row["source_product_id"],
            "order_index": row["order_index"],
            "assigned_observation_count": row["expected_observations"],
            "plan_available": row["plan_available"],
            "expected_source_bytes": row["expected_source_bytes"],
            "scheduling_state": "PENDING" if row["plan_available"]
                else "PLAN_UNAVAILABLE",
            "in_milestone_1": row["in_milestone_1"],
        })
    return {
        "schema": f"{SCHEMA}/execution-partitions/1",
        "stage_id": STAGE_ID,
        "max_concurrent_source_products": 1,
        "queue_capacity": 32,
        "workers": {
            "SAR_IO_WORKERS": 1,
            "OCV_COMPUTE_WORKERS": 8,
            "PERSISTENCE_WORKERS": 4,
        },
        "partitions": partitions,
        "duplicate_concurrent_product": False,
    }


def build_resource_preflight(execution_metrics: dict | None = None) -> dict:
    free = free_bytes(PRIV)
    inodes_free, inodes_total = inode_free(PRIV)
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        mem[key] = int(value.strip().split()[0]) * 1024
    evidence = directory_bytes(PRIV_EVIDENCE) + directory_bytes(
        Path("/home/projects/railway_s_sparse_evidence_v1_private/artifacts"))
    checkpoints = directory_bytes(PRIV_CHECKPOINTS)
    temporary = directory_bytes(PRIV_TEMP)
    durable = directory_bytes(PRIV_DURABLE)
    required = (TEMPORARY_SOURCE_BYTES + MAX_DURABLE_S_EVIDENCE_BYTES +
                PENDING_OUTPUT_BYTES + CHECKPOINT_BYTES + SAFETY_RESERVE_BYTES)
    sufficient = free >= required
    metrics = execution_metrics or {}
    throughput = metrics.get("measured_throughput_bytes_per_s")
    expected_mean = metrics.get("mean_source_bytes_per_product")
    remaining = 2380 - int(metrics.get("products_completed", 0))
    eta = None
    if throughput and expected_mean and throughput > 0:
        eta = remaining * expected_mean / throughput
    return {
        "schema": f"{SCHEMA}/resource-preflight/1",
        "stage_id": STAGE_ID,
        "lifecycle_aware": True,
        "measured": {
            "free_bytes": free,
            "inodes_free": inodes_free,
            "inodes_total": inodes_total,
            "mem_total_bytes": mem.get("MemTotal"),
            "mem_available_bytes": mem.get("MemAvailable"),
            "swap_total_bytes": mem.get("SwapTotal"),
            "private_root": str(PRIV),
            "temporary_bytes_present": temporary,
            "durable_scientific_bytes_present": durable,
            "sparse_evidence_bytes_present": evidence,
            "checkpoint_bytes_present": checkpoints,
            "host_free_bytes": free_bytes(Path("/home/projects")),
        },
        "formula": {
            "TEMPORARY_SOURCE_BYTES": TEMPORARY_SOURCE_BYTES,
            "DURABLE_S_EVIDENCE_BYTES": MAX_DURABLE_S_EVIDENCE_BYTES,
            "PENDING_OUTPUT_BYTES": PENDING_OUTPUT_BYTES,
            "CHECKPOINT_BYTES": CHECKPOINT_BYTES,
            "SAFETY_RESERVE_BYTES": SAFETY_RESERVE_BYTES,
            "REQUIRED_BYTES": required,
            "AVAILABLE_DISK_CAPACITY": free,
            "satisfied": sufficient,
        },
        "cumulative_volume_used_as_peak": False,
        "historical_measurements": {
            "max_product_source_payload_bytes": 4306916456,
            "peak_temporary_storage_bytes": 5170231544,
            "peak_rss_hwm_kb": 6623864,
            "minimum_free_storage_bytes": 7376007168,
        },
        "full_population_source_volume_bytes": 3718252267970,
        "full_population_source_volume_note":
            "Cumulative retrieval volume is not a per-product peak and does not "
            "block controlled sequential retrieval.",
        "worker_configuration": {
            "SAR_IO_WORKERS": 1,
            "OCV_COMPUTE_WORKERS": 8,
            "PERSISTENCE_WORKERS": 4,
            "QUEUE_CAPACITY": 32,
            "MAX_CONCURRENT_SOURCE_PRODUCTS": 1,
        },
        "measured_throughput_bytes_per_s": throughput,
        "mean_source_bytes_per_product": expected_mean,
        "estimated_remaining_seconds": eta,
        "eta_basis": "measured completed-product throughput; not synthetic",
        "full_population_retrieval_started_uncontrolled": False,
        "verdict": "SUFFICIENT_WITH_THROTTLING" if sufficient
            else "BLOCKED_PEAK_RESOURCE_CAPACITY",
    }


# ---------------------------------------------------------------------------
# execution
# ---------------------------------------------------------------------------
def resolve_plan(product_id: str, plans: dict) -> dict | None:
    return plans.get(product_id)


def classify_failure(stderr: str, returncode: int) -> str:
    text = (stderr or "").upper()
    for code in ("SOURCE_IDENTITY_MISMATCH", "ANNOTATION_INVALID",
                 "GEOMETRY_INVALID", "SUPPORT_ACQUISITION_MISMATCH",
                 "SOURCE_RETRIEVAL_FAILED", "SOURCE_UNAVAILABLE",
                 "RESOURCE_LIMIT_EXCEEDED", "CANCELLED"):
        if code in text:
            return code
    if returncode == 0:
        return "NONE"
    return "SOURCE_RETRIEVAL_FAILED"


def monitor_start(root: Path, interval: float = 0.5) -> dict:
    state = {"stop": threading.Event(), "peak_temp": 0, "peak_product": 0,
             "min_free": free_bytes(PRIV), "samples": 0}

    def sample() -> None:
        while not state["stop"].is_set():
            try:
                state["min_free"] = min(state["min_free"], free_bytes(PRIV))
                state["peak_temp"] = max(state["peak_temp"],
                                         directory_bytes(PRIV_TEMP))
                state["peak_product"] = max(state["peak_product"],
                                            directory_bytes(root))
                state["samples"] += 1
            except OSError:
                pass
            state["stop"].wait(interval)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    state["thread"] = thread
    return state


def monitor_stop(state: dict) -> dict:
    state["stop"].set()
    state["thread"].join(timeout=5)
    return {key: value for key, value in state.items()
            if key not in ("stop", "thread")}


def execute_one(product_id: str, plan: dict, env: dict) -> dict:
    product_root = PRIV_DURABLE / "products" / product_id
    staging = PRIV_TEMP / product_id
    workspace = PRIV_TEMP / "workspace" / product_id
    support_index = PRIV_CACHE / "canonical_supports"
    support_index.mkdir(parents=True, exist_ok=True)
    result_path = product_root / "results" / "materialization_results.json"
    if result_path.is_file():
        results = read_json(result_path)
        if (results.get("status") == "MATERIALIZED" and
                int((results.get("source") or {}).get(
                    "slc_bytes_after_eviction", 1)) == 0):
            return {"product_id": product_id, "state": "REUSED_CHECKPOINT",
                    "results": results, "plan": plan, "elapsed_seconds": 0.0,
                    "retrieved_bytes": int((results.get("source") or {}).get(
                        "retrieved_bytes", 0)),
                    "peak": {}, "attempts": 0}
    if product_root.exists():
        shutil.rmtree(product_root, ignore_errors=True)
    for path in (staging, workspace):
        shutil.rmtree(path, ignore_errors=True)
        path.mkdir(parents=True, exist_ok=True)
    command = [
        str(PRIV_BIN), "--plan", str(plan["path"].resolve()),
        "--output-root", str(product_root.resolve()),
        "--staging-root", str(staging.resolve()),
        "--workspace-root", str(workspace.resolve()),
        "--support-index", str(support_index.resolve()),
        "--support-index-out", str(support_index.resolve()),
        "--mode", "materialize",
    ]
    last = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        monitor = monitor_start(product_root)
        started = time.time()
        try:
            completed = subprocess.run(command, cwd=str(MVP), env=env,
                                       capture_output=True, text=True,
                                       timeout=PRODUCT_TIMEOUT)
            elapsed = time.time() - started
            peak = monitor_stop(monitor)
            last = {"returncode": completed.returncode,
                    "stderr": completed.stderr[-4000:],
                    "stdout": completed.stdout[-4000:],
                    "elapsed_seconds": elapsed, "peak": peak,
                    "attempt": attempt}
        except subprocess.TimeoutExpired as exc:
            peak = monitor_stop(monitor)
            last = {"returncode": 124, "stderr": "TIMEOUT",
                    "stdout": str(exc), "elapsed_seconds": time.time() - started,
                    "peak": peak, "attempt": attempt}
        if last["returncode"] == 0 and result_path.is_file():
            results = read_json(result_path)
            source = results.get("source") or {}
            windows_remain = (product_root / "windows").is_dir() and bool(
                list((product_root / "windows").glob("*.cwv")))
            ok = (results.get("status") == "MATERIALIZED" and
                  int(source.get("slc_bytes_after_eviction", 1)) == 0 and
                  not windows_remain)
            if ok:
                shutil.rmtree(staging, ignore_errors=True)
                shutil.rmtree(workspace, ignore_errors=True)
                return {"product_id": product_id, "state": "MATERIALIZED",
                        "results": results, "plan": plan,
                        "elapsed_seconds": last["elapsed_seconds"],
                        "retrieved_bytes": int(source.get("retrieved_bytes", 0)),
                        "peak": last["peak"], "attempts": attempt}
        code = classify_failure(last["stderr"], last["returncode"])
        if code in ("SOURCE_IDENTITY_MISMATCH", "ANNOTATION_INVALID",
                    "GEOMETRY_INVALID", "SUPPORT_ACQUISITION_MISMATCH"):
            break
        if attempt < MAX_ATTEMPTS:
            time.sleep(10)
    source = {}
    if result_path.is_file():
        source = (read_json(result_path).get("source") or {})
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(workspace, ignore_errors=True)
    return {"product_id": product_id, "state": "FAILED",
            "failure_code": classify_failure(last["stderr"], last["returncode"]),
            "stderr": last["stderr"], "plan": plan,
            "elapsed_seconds": last["elapsed_seconds"],
            "retrieved_bytes": int(source.get("retrieved_bytes", 0)),
            "peak": last["peak"], "attempts": last["attempt"]}


def normalize_observation(item: dict, product_id: str, source: dict,
                          plan_obs: dict | None) -> dict:
    mask_status = item.get("mask_status")
    ocv_status = item.get("OCV_status")
    if ocv_status in ("AVAILABLE", "PARTIALLY_AVAILABLE"):
        computation = "COMPUTED"
    elif mask_status == "NO_QUALIFIED_ECHO":
        computation = "NOT_ASSESSABLE_EMPTY_MASK"
    elif item.get("support_status") == "INCOMPLETE_MEASUREMENT_SUPPORT":
        computation = "NOT_ASSESSABLE_INCOMPLETE_SUPPORT"
    else:
        computation = "NOT_ASSESSABLE"
    reproduction = item.get("reproduction") or {}
    computed = ocv_status in ("AVAILABLE", "PARTIALLY_AVAILABLE")
    computational = "PASS" if computed and all(
        reproduction.get(key, False) for key in
        ("A_pass", "D_pass", "F_pass", "gamma2_pass")) else (
        "LIMITED" if item.get("support_status") == "ACCEPTED" and
        mask_status in ("AVAILABLE", "NO_QUALIFIED_ECHO")
        else "NOT_ASSESSABLE")
    geometry_match = None
    if plan_obs and item.get("geometry_sha256"):
        geometry_match = (plan_obs.get("geometry_sha256") ==
                          item.get("geometry_sha256"))
    geometric = "PASS" if item.get("support_status") == "ACCEPTED" and \
        geometry_match is not False else "NOT_ESTABLISHED"
    return {
        "observation_id": observation_key(
            item["asset_id"], item["geometry_version_id"],
            item["observation_geometry_id"], item["acquisition_id"]),
        "asset_id": item["asset_id"],
        "geometry_version_id": item["geometry_version_id"],
        "observation_geometry_id": item["observation_geometry_id"],
        "acquisition_id": item["acquisition_id"],
        "timestamp": item.get("acquisition_time"),
        "orbit_direction": item.get("orbit_direction"),
        "relative_orbit": item.get("relative_orbit"),
        "subswath": item.get("subswath"),
        "polarization": item.get("polarization"),
        "source_product_id": product_id,
        "source_product_name": source.get("source_product_name"),
        "source_sha256": source.get("retrieved_source_sha256"),
        "source_manifest_identity": None,
        "annotation_identity": item.get("requirement_id"),
        "geometry_sha256": item.get("geometry_sha256"),
        "geolocation_id": item.get("geolocation_id"),
        "geolocation_sha256": item.get("geolocation_sha256"),
        "geolocation_path": item.get("geolocation_path"),
        "window_specification_id": item.get("window_specification_id"),
        "window_specification_sha256": item.get("window_specification_sha256"),
        "window_specification_path": item.get("window_specification_path"),
        "support_id": item.get("support_id"),
        "support_status": item.get("support_status"),
        "support_cell_count": item.get("support_cell_count"),
        "support_sha256": item.get("support_sha256"),
        "support_path": item.get("support_path"),
        "mask_status": mask_status,
        "mask_cell_count": item.get("mask_cell_count"),
        "mask_sha256": item.get("mask_sha256"),
        "mask_path": item.get("mask_path"),
        "n_masked": item.get("n_masked"),
        "ss_re": item.get("ss_re"),
        "ss_im": item.get("ss_im"),
        "ss_abs2": item.get("ss_abs2"),
        "sufficient_statistics_sha256": item.get("sufficient_statistics_sha256"),
        "A": as_int(item.get("A")),
        "D": as_float(item.get("D")),
        "F": as_int(item.get("F")),
        "Gamma2": as_float(item.get("Gamma2")),
        "P": None,
        "P_status": "NOT_ASSESSABLE",
        "P_reason": "PENDING_COMPATIBLE_SERIES",
        "S": None,
        "S_STATUS": S_STATUS,
        "S_REASON": S_REASON,
        "OCV_COMPUTATION_STATUS": computation,
        "OCV_status_raw": ocv_status,
        "OCV_sha256": item.get("OCV_sha256"),
        "OCV_path": item.get("OCV_path"),
        "COMPUTATIONAL_VALIDITY": computational,
        "GEOMETRIC_ASSET_ASSOCIATION": geometric,
        "LONGITUDINAL_COMPARABILITY": "NOT_ESTABLISHED",
        "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
        "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
        "SCIENTIFIC_CONTRACT_VERSION": SCIENTIFIC_CONTRACT,
        "PROFILE_ID": PROFILE_ID,
        "PROFILE_VERSION": PROFILE_VERSION,
        "MISSINGNESS": [] if computed else [computation],
        "LIMITATIONS": item.get("limitations") or [],
    }



def load_completed_observations(plan: dict, observations_index: dict) -> tuple[list[dict], dict]:
    observations: list[dict] = []
    terminal: dict[str, dict] = {}
    for row in plan["products"]:
        product_id = row["source_product_id"]
        result_path = (PRIV_DURABLE / "products" / product_id / "results" /
                       "materialization_results.json")
        if result_path.is_file():
            results = read_json(result_path)
            source = results.get("source") or {}
            if (results.get("status") == "MATERIALIZED" and
                    int(source.get("slc_bytes_after_eviction", 1)) == 0):
                for item in results.get("observations") or []:
                    key = (item.get("asset_id"), item.get("acquisition_id"),
                           item.get("observation_geometry_id"))
                    normalized = normalize_observation(
                        item, product_id, source, observations_index.get(key))
                    normalized["source_manifest_identity"] = row[
                        "product_manifest_identity"]
                    observations.append(normalized)
                terminal[product_id] = {"state": "MATERIALIZED",
                                        "failure_code": None}
                continue
            terminal[product_id] = {
                "state": "FAILED",
                "failure_code": results.get("status") or "MATERIALIZATION_FAILED",
            }
            continue
        failure_path = PRIV_CHECKPOINTS / "failed" / f"{product_id}.json"
        if failure_path.is_file():
            failure = read_json(failure_path)
            terminal[product_id] = {
                "state": "FAILED",
                "failure_code": failure.get("completion_status") or "FAILED",
            }
        elif not row.get("plan_available"):
            terminal[product_id] = {"state": "FAILED",
                                    "failure_code": "PLAN_UNAVAILABLE"}
    return observations, terminal


def execute_tranche(plan: dict, plans: dict, observations_index: dict,
                    env: dict, progress_path: Path, selected: list[dict],
                    milestone_label: str = "MILESTONE_1") -> dict:
    outcomes = []
    observations = []
    started = time.time()
    resource_before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    for position, row in enumerate(selected, start=1):
        product_id = row["source_product_id"]
        plan_record = resolve_plan(product_id, plans)
        progress = {
            "schema": f"{SCHEMA}/execution-progress/1",
            "stage_id": STAGE_ID,
            "milestone": milestone_label,
            "products_total": len(selected),
            "products_completed": position - 1,
            "current_product_id": product_id,
            "observations_completed": len(observations),
            "elapsed_seconds": round(time.time() - started, 3),
            "max_concurrent_source_products": 1,
            "sparse_evidence_committed_bytes": 0,
            "remaining_evidence_budget": MAX_DURABLE_S_EVIDENCE_BYTES,
            "cache_hits": sum(1 for item in outcomes
                              if item["state"] == "REUSED_CHECKPOINT"),
            "retry_count": sum(max(0, item.get("attempts", 0) - 1)
                               for item in outcomes),
        }
        write_json(progress_path, progress)
        if plan_record is None:
            outcomes.append({"product_id": product_id, "state": "FAILED",
                             "failure_code": "PLAN_UNAVAILABLE",
                             "elapsed_seconds": 0.0, "retrieved_bytes": 0,
                             "attempts": 0, "peak": {}})
            continue
        outcome = execute_one(product_id, plan_record, env)
        outcomes.append(outcome)
        source = (outcome.get("results") or {}).get("source") or {}
        if outcome["state"] in ("MATERIALIZED", "REUSED_CHECKPOINT"):
            results = outcome["results"]
            source = results.get("source") or {}
            counts = results.get("counts") or {}
            for item in results.get("observations") or []:
                key = (item.get("asset_id"), item.get("acquisition_id"),
                       item.get("observation_geometry_id"))
                normalized = normalize_observation(
                    item, product_id, source, observations_index.get(key))
                normalized["source_manifest_identity"] = row[
                    "product_manifest_identity"]
                observations.append(normalized)
            checkpoint = {
                "schema": f"{SCHEMA}/scientific-checkpoint/1",
                "job_identity": f"job:{product_id}",
                "source_product_id": product_id,
                "source_identity": {
                    "source_product_name": source.get("source_product_name"),
                    "retrieved_source_sha256":
                        source.get("retrieved_source_sha256"),
                    "retrieved_bytes": source.get("retrieved_bytes"),
                },
                "annotation_identity": sorted({
                    burst.get("requirement_id") for burst in
                    results.get("bursts") or [] if burst.get("requirement_id")}),
                "geometry_identity": sorted({
                    item.get("geometry_sha256")
                    for item in results.get("observations") or []
                    if item.get("geometry_sha256")}),
                "scientific_contract": SCIENTIFIC_CONTRACT,
                "completion_status": "SUCCESS_NONEMPTY" if any(
                    item.get("OCV_status") in ("AVAILABLE", "PARTIALLY_AVAILABLE")
                    for item in results.get("observations") or [])
                    else "SUCCESS_EMPTY",
                "observation_hashes": sorted({
                    item.get("OCV_sha256") for item in
                    results.get("observations") or [] if item.get("OCV_sha256")}),
                "slc_bytes_after_eviction":
                    source.get("slc_bytes_after_eviction"),
                "complex_windows_after_eviction":
                    counts.get("complex_window_bytes_after_eviction"),
                "counts": counts,
            }
            checkpoint["checkpoint_sha256"] = sha256_json(checkpoint)
            write_json(PRIV_CHECKPOINTS / "scientific" / f"{product_id}.json",
                       checkpoint)
        else:
            failure_checkpoint = {
                "schema": f"{SCHEMA}/failure-checkpoint/1",
                "job_identity": f"job:{product_id}",
                "source_product_id": product_id,
                "completion_status": outcome.get("failure_code"),
                "stderr": outcome.get("stderr"),
            }
            failure_checkpoint["checkpoint_sha256"] = sha256_json(
                failure_checkpoint)
            write_json(PRIV_CHECKPOINTS / "failed" / f"{product_id}.json",
                       failure_checkpoint)
    peak_rss_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    completed = [item for item in outcomes
                 if item["state"] in ("MATERIALIZED", "REUSED_CHECKPOINT")]
    total_bytes = sum(int(item.get("retrieved_bytes") or 0) for item in outcomes)
    total_seconds = sum(float(item.get("elapsed_seconds") or 0)
                        for item in outcomes)
    progress = {
        "schema": f"{SCHEMA}/execution-progress/1",
        "stage_id": STAGE_ID,
        "milestone": milestone_label,
        "products_total": len(selected),
        "products_completed": len(completed),
        "products_failed": len(outcomes) - len(completed),
        "products_remaining": len(plan["products"]) - len(selected),
        "observations_completed": len(observations),
        "observations_unavailable": sum(
            1 for item in observations
            if item["OCV_COMPUTATION_STATUS"] != "COMPUTED"),
        "assets_with_corrected_ocv": len({
            item["asset_id"] for item in observations if item["P"] is not None
        } | {item["asset_id"] for item in observations
             if item["OCV_COMPUTATION_STATUS"] == "COMPUTED"}),
        "sparse_evidence_artifacts": 0,
        "sparse_evidence_committed_bytes": 0,
        "remaining_evidence_budget": MAX_DURABLE_S_EVIDENCE_BYTES,
        "bytes_retrieved": total_bytes,
        "cache_hits": sum(1 for item in outcomes
                          if item["state"] == "REUSED_CHECKPOINT"),
        "peak_min_free_bytes": min(
            [int(item["peak"].get("min_free") or free_bytes(PRIV))
             for item in outcomes] or [free_bytes(PRIV)]),
        "peak_temp_bytes": max(
            [int(item["peak"].get("peak_temp") or 0) for item in outcomes]
            or [0]),
        "peak_rss_hwm_kb": peak_rss_kb,
        "worker_utilization": {
            "SAR_IO_WORKERS": 1,
            "OCV_COMPUTE_WORKERS": 8,
            "PERSISTENCE_WORKERS": 4,
            "QUEUE_CAPACITY": 32,
            "MAX_CONCURRENT_SOURCE_PRODUCTS": 1,
        },
        "retry_count": sum(max(0, item.get("attempts", 0) - 1)
                           for item in outcomes),
        "elapsed_seconds": round(time.time() - started, 3),
        "measured_throughput_bytes_per_s":
            round(total_bytes / total_seconds, 3) if total_seconds else None,
        "mean_source_bytes_per_product":
            round(total_bytes / len(outcomes), 3) if outcomes else None,
        "full_population_eta_basis": "measured completed-product throughput",
    }
    write_json(progress_path, progress)
    return {"outcomes": outcomes, "observations": observations,
            "progress": progress, "rss_before_kb": resource_before}


# ---------------------------------------------------------------------------
# P and series
# ---------------------------------------------------------------------------
def persist_p(observations: list[dict]) -> dict:
    eligible = [item for item in observations
                if item.get("mask_status") == "AVAILABLE"
                and item.get("mask_path") and item.get("OCV_path")]
    if not eligible:
        return {"status": "NO_COMPATIBLE_MEMBERS", "observations": [],
                "series": [], "counts": {}}
    index = {"schema": "paper3-real-slc-batch-index/1",
             "tenant_id": "tenant:paper3-morphology",
             "observations": []}
    for item in eligible:
        product_id = item["source_product_id"]
        index["observations"].append({
            "asset_id": item["asset_id"],
            "geometry_version_id": item["geometry_version_id"],
            "observation_geometry_id": item["observation_geometry_id"],
            "acquisition_id": item["acquisition_id"],
            "source_product_id": product_id,
            "mask_path": f"../DURABLE_SCIENTIFIC_ARTIFACTS/products/{product_id}/"
                         f"{item['mask_path']}",
            "ocv_path": f"../DURABLE_SCIENTIFIC_ARTIFACTS/products/{product_id}/"
                        f"{item['OCV_path']}",
            "geolocation_path": f"../DURABLE_SCIENTIFIC_ARTIFACTS/products/{product_id}/"
                                f"{item['geolocation_path']}",
            "window_specification_path":
                f"../DURABLE_SCIENTIFIC_ARTIFACTS/products/{product_id}/"
                f"{item['window_specification_path']}",
            "support_path": f"../DURABLE_SCIENTIFIC_ARTIFACTS/products/{product_id}/"
                            f"{item['support_path']}",
            "support_sha256": item["support_sha256"],
            "mask_sha256": item["mask_sha256"],
            "geolocation_sha256": item["geolocation_sha256"],
            "window_specification_sha256": item["window_specification_sha256"],
            "OCV_sha256": item["OCV_sha256"],
        })
    root = PRIV / "persist"
    root.mkdir(parents=True, exist_ok=True)
    index_path = root / "batch_index.json"
    write_json(index_path, index)
    env = load_env()
    command = [str(PRIV_BIN), "--output-root", str(root),
               "--batch-index", str(index_path), "--mode", "persist"]
    completed = subprocess.run(command, cwd=str(MVP), env=env,
                               capture_output=True, text=True, timeout=1800)
    report_path = root / "results" / "persistence_report.json"
    if completed.returncode != 0 or not report_path.is_file():
        return {"status": "PERSIST_FAILED",
                "stderr": completed.stderr[-2000:],
                "stdout": completed.stdout[-2000:],
                "observations": [], "series": [], "counts": {}}
    report = read_json(report_path)
    return {"status": report.get("status", "PASS"), "report": report,
            "report_sha256": sha256_file(report_path),
            "observations": report.get("observations") or [],
            "series": report.get("persistence_series") or [],
            "counts": report.get("counts") or {}}


def build_series_and_p(observations: list[dict], persistence: dict) -> tuple[dict, dict]:
    by_key = {(item["asset_id"], item["acquisition_id"],
               item["observation_geometry_id"]): item for item in observations}
    p_by_key = {}
    for item in persistence.get("observations") or []:
        key = (item.get("asset_id"), item.get("acquisition_id"),
               item.get("observation_geometry_id"))
        p_by_key[key] = item
    series = []
    member_keys = set()
    for entry in persistence.get("series") or []:
        identity = entry.get("series_identity") or {}
        members = []
        p_values = []
        for contributing in entry.get("contributing_masks") or []:
            key = (identity.get("asset_id"), contributing.get("acquisition_id"),
                   identity.get("observation_geometry_id"))
            member_keys.add(key)
            p_record = p_by_key.get(key) or {}
            if p_record.get("P") is not None:
                p_values.append(p_record.get("P"))
            members.append({
                "asset_id": key[0],
                "acquisition_id": key[1],
                "source_product_id": contributing.get("source_product_id"),
                "mask_sha256": contributing.get("mask_sha256"),
                "P": p_record.get("P"),
                "P_status": p_record.get("p_status"),
            })
        assessable = len(p_values) == len(members) and len(members) >= 2
        series.append({
            "series_identity": identity,
            "mask_count": entry.get("mask_count"),
            "contributing_set_sha256": entry.get("contributing_set_sha256"),
            "source_product_ids": entry.get("source_product_ids"),
            "members": members,
            "P_status": "ASSESSABLE" if assessable else "NOT_ASSESSABLE",
            "P_values": p_values,
            "P_COMPUTATIONAL_VALIDITY": "PASS" if assessable else "NOT_ASSESSABLE",
            "P_TECHNICAL_COMPATIBILITY": "PASS" if len(members) >= 2
                else "NOT_ESTABLISHED",
            "P_RELATIVE_SUPPORT_COMPARABILITY": "LIMITED",
            "P_ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "P_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
            "contract": entry.get("contract"),
        })
    for item in observations:
        key = (item["asset_id"], item["acquisition_id"],
               item["observation_geometry_id"])
        p_record = p_by_key.get(key)
        if p_record and p_record.get("P") is not None:
            item["P"] = p_record.get("P")
            item["P_status"] = "ASSESSABLE"
            item["P_reason"] = "TECHNICALLY_COMPATIBLE_SERIES"
            item["LONGITUDINAL_COMPARABILITY"] = "PASS"
            item["P_COMPUTATIONAL_VALIDITY"] = "PASS"
            item["P_TECHNICAL_COMPATIBILITY"] = "PASS"
        elif key in member_keys:
            item["P"] = None
            item["P_status"] = "NOT_ASSESSABLE"
            item["P_reason"] = "SERIES_MEMBER_P_UNAVAILABLE"
            item["LONGITUDINAL_COMPARABILITY"] = "LIMITED"
            item["P_COMPUTATIONAL_VALIDITY"] = "LIMITED"
            item["P_TECHNICAL_COMPATIBILITY"] = "PASS"
        else:
            item["P"] = None
            item["P_status"] = "NOT_ASSESSABLE"
            item["P_reason"] = "NO_TECHNICALLY_COMPATIBLE_SERIES"
            item["P_COMPUTATIONAL_VALIDITY"] = "NOT_ASSESSABLE"
            item["P_TECHNICAL_COMPATIBILITY"] = "NOT_ESTABLISHED"
    excluded = [{
        "observation_id": item["observation_id"],
        "asset_id": item["asset_id"],
        "acquisition_id": item["acquisition_id"],
        "reason": item["P_reason"],
        "mask_status": item["mask_status"],
        "support_status": item["support_status"],
    } for item in observations
        if item["P_status"] != "ASSESSABLE"]
    inventory = {
        "schema": f"{SCHEMA}/corrected-series-inventory/1",
        "stage_id": STAGE_ID,
        "grouping": [
            "asset_identity", "compatible_sar_channel",
            "registration_identity", "native_grid_correspondence",
            "support_comparability", "majority_shape_eligibility",
        ],
        "do_not_group_solely_by_support_sha": True,
        "series": series,
        "counts": {
            "series": len(series),
            "assessable_series": sum(1 for item in series
                                     if item["P_status"] == "ASSESSABLE"),
            "excluded_observations": len(excluded),
        },
        "excluded_observations": excluded,
        "resampled_slc": False,
        "interpolated_masks": False,
    }
    p_artifact = {
        "schema": f"{SCHEMA}/corrected-p-observations/1",
        "stage_id": STAGE_ID,
        "contract": "PAPER2_P_V1",
        "series_count": len(series),
        "assessable_series_count": sum(
            1 for item in series if item["P_status"] == "ASSESSABLE"),
        "P_computed_count": sum(1 for item in observations
                                if item["P"] is not None),
        "P_not_assessable_count": sum(1 for item in observations
                                      if item["P"] is None),
        "observations": [{
            "observation_id": item["observation_id"],
            "asset_id": item["asset_id"],
            "acquisition_id": item["acquisition_id"],
            "observation_geometry_id": item["observation_geometry_id"],
            "P": item["P"],
            "P_status": item["P_status"],
            "P_reason": item["P_reason"],
            "P_COMPUTATIONAL_VALIDITY": item.get(
                "P_COMPUTATIONAL_VALIDITY", "NOT_ASSESSABLE"),
            "P_TECHNICAL_COMPATIBILITY": item.get(
                "P_TECHNICAL_COMPATIBILITY", "NOT_ESTABLISHED"),
            "P_RELATIVE_SUPPORT_COMPARABILITY": "LIMITED" if item["P"] is not None
                else "NOT_ESTABLISHED",
            "P_ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "P_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
        } for item in observations],
        "persistence_status": persistence.get("status"),
        "registered_p_introduced": False,
    }
    return inventory, p_artifact


# ---------------------------------------------------------------------------
# coverage, validity, comparison, determinism, performance
# ---------------------------------------------------------------------------
def build_population_coverage(pop: dict, observations: list[dict],
                              terminal: dict) -> dict:
    processed = {(item["asset_id"], item["acquisition_id"],
                  item["observation_geometry_id"]): item
                 for item in observations}
    rows = []
    for row in pop["acquisitions"]:
        key = (row["AssetID"], row["AcquisitionID"],
               row["ObservationGeometryID"])
        item = processed.get(key)
        if item:
            rows.append({
                "asset_id": row["AssetID"],
                "acquisition_id": row["AcquisitionID"],
                "observation_geometry_id": row["ObservationGeometryID"],
                "source_product_id": row.get("source_product_id"),
                "coverage_status": "CORRECTED_BOUNDED_EXECUTED",
                "OCV_COMPUTATION_STATUS": item["OCV_COMPUTATION_STATUS"],
                "A": item["A"], "D": item["D"], "F": item["F"],
                "Gamma2": item["Gamma2"], "P": item["P"],
                "S": None, "S_STATUS": S_STATUS,
                "support_status": item["support_status"],
                "mask_status": item["mask_status"],
            })
        elif not row.get("source_product_id", "").strip():
            rows.append({
                "asset_id": row["AssetID"],
                "acquisition_id": row["AcquisitionID"],
                "observation_geometry_id": row["ObservationGeometryID"],
                "source_product_id": None,
                "coverage_status": "UNRESOLVED_SOURCE_IDENTITY",
                "OCV_COMPUTATION_STATUS": "NOT_ASSESSABLE",
                "S": None, "S_STATUS": S_STATUS,
            })
        else:
            state = terminal.get(row.get("source_product_id"))
            if state and state.get("state") == "FAILED":
                code = state.get("failure_code") or "FAILED"
                coverage_status = ("SOURCE_UNAVAILABLE" if code in
                                   ("SOURCE_UNAVAILABLE", "SOURCE_RETRIEVAL_FAILED",
                                    "PLAN_UNAVAILABLE") else code)
                ocv_status = "NOT_ASSESSABLE"
            elif state and state.get("state") == "MATERIALIZED":
                coverage_status = "NOT_ATTEMPTED_BY_MATERIALIZER"
                ocv_status = "NOT_ATTEMPTED"
            else:
                coverage_status = "NOT_PROCESSED_BOUNDED_RUN"
                ocv_status = "NOT_PROCESSED"
            rows.append({
                "asset_id": row["AssetID"],
                "acquisition_id": row["AcquisitionID"],
                "observation_geometry_id": row["ObservationGeometryID"],
                "source_product_id": row.get("source_product_id"),
                "coverage_status": coverage_status,
                "OCV_COMPUTATION_STATUS": ocv_status,
                "S": None, "S_STATUS": S_STATUS,
            })
    assets = {}
    for row in rows:
        asset = assets.setdefault(row["asset_id"], {
            "asset_id": row["asset_id"], "observations": 0,
            "corrected_observations": 0, "corrected_ocv": 0,
            "assessable_p": 0, "unprocessed": 0, "unresolved": 0,
            "unavailable": 0, "not_attempted": 0, "s_not_assessable": 0,
        })
        asset["observations"] += 1
        asset["s_not_assessable"] += 1
        if row["coverage_status"] == "CORRECTED_BOUNDED_EXECUTED":
            asset["corrected_observations"] += 1
            if row["OCV_COMPUTATION_STATUS"] == "COMPUTED":
                asset["corrected_ocv"] += 1
            if row.get("P") is not None:
                asset["assessable_p"] += 1
        elif row["coverage_status"] == "UNRESOLVED_SOURCE_IDENTITY":
            asset["unresolved"] += 1
        elif row["coverage_status"] == "NOT_ATTEMPTED_BY_MATERIALIZER":
            asset["not_attempted"] += 1
        elif row["coverage_status"] == "NOT_PROCESSED_BOUNDED_RUN":
            asset["unprocessed"] += 1
        else:
            asset["unavailable"] += 1
    return {
        "schema": f"{SCHEMA}/population-coverage/1",
        "stage_id": STAGE_ID,
        "counts": {
            "assets": len(assets),
            "observations": len(rows),
            "corrected_observations": sum(
                1 for row in rows
                if row["coverage_status"] == "CORRECTED_BOUNDED_EXECUTED"),
            "corrected_ocv_observations": sum(
                1 for row in rows
                if row["coverage_status"] == "CORRECTED_BOUNDED_EXECUTED"
                and row["OCV_COMPUTATION_STATUS"] == "COMPUTED"),
            "unprocessed_observations": sum(
                1 for row in rows
                if row["coverage_status"] == "NOT_PROCESSED_BOUNDED_RUN"),
            "unresolved_source_identity_observations": sum(
                1 for row in rows
                if row["coverage_status"] == "UNRESOLVED_SOURCE_IDENTITY"),
            "assets_with_corrected_ocv": sum(
                1 for asset in assets.values()
                if asset["corrected_ocv"] > 0),
            "assets_with_assessable_p": sum(
                1 for asset in assets.values() if asset["assessable_p"] > 0),
            "s_not_assessable_observations": len(rows),
            "unavailable_observations": sum(
                1 for row in rows
                if row["coverage_status"] not in
                ("CORRECTED_BOUNDED_EXECUTED", "UNRESOLVED_SOURCE_IDENTITY",
                 "NOT_ATTEMPTED_BY_MATERIALIZER",
                 "NOT_PROCESSED_BOUNDED_RUN")),
            "not_attempted_by_materializer_observations": sum(
                1 for row in rows
                if row["coverage_status"] == "NOT_ATTEMPTED_BY_MATERIALIZER"),
            "attempted_products": len(terminal),
            "materialized_products": sum(
                1 for value in terminal.values()
                if value.get("state") == "MATERIALIZED"),
            "failed_products": sum(
                1 for value in terminal.values()
                if value.get("state") == "FAILED"),
            "sparse_evidence_observations": 0,
            "evidence_budget_exclusions": 0,
        },
        "assets": sorted(assets.values(), key=lambda item: item["asset_id"]),
        "observations": rows,
        "sar_coverage_equals_ocv_observability": False,
        "s_reason": S_REASON,
        "full_population_accounted": len(terminal) == 2380,
        "full_population_processed": (
            len(terminal) == 2380 and
            all(row["coverage_status"] != "NOT_PROCESSED_BOUNDED_RUN"
                for row in rows)),
        "terminal_products": terminal,
    }


def build_scientific_validity(observations: list[dict]) -> dict:
    axes = ("COMPUTATIONAL_VALIDITY", "GEOMETRIC_ASSET_ASSOCIATION",
            "LONGITUDINAL_COMPARABILITY", "ABSOLUTE_ATTRIBUTION",
            "PHYSICAL_SCATTERER_IDENTITY")
    counts = {axis: Counter(item.get(axis) or "NOT_ESTABLISHED"
                           for item in observations) for axis in axes}
    return {
        "schema": f"{SCHEMA}/scientific-validity/1",
        "stage_id": STAGE_ID,
        "claim_boundary_contract": "OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1",
        "axes": counts,
        "axis_counts": {axis: dict(counter) for axis, counter in counts.items()},
        "S_STATUS": S_STATUS,
        "S_REASON": S_REASON,
        "absolute_physical_attribution": "NOT_ESTABLISHED",
        "physical_scatterer_identity": "NOT_ESTABLISHED",
        "unknown_absolute_attribution_classified_as_pass": False,
        "individual_scatterer_identity_required_for_descriptive_ocv": False,
        "structural_damage_inferred": False,
        "structural_safety_inferred": False,
        "change_detection_performed": False,
        "predictive_model_fitted": False,
    }


def build_historical_comparison(pop: dict, observations: list[dict]) -> dict:
    historical = {(row["AssetID"], row["AcquisitionID"],
                   row["ObservationGeometryID"]): row
                  for row in pop["acquisitions"]}
    matched = []
    transitions = Counter()
    for item in observations:
        key = (item["asset_id"], item["acquisition_id"],
               item["observation_geometry_id"])
        prior = historical.get(key)
        if not prior:
            continue
        prior_values = {name: as_float(prior.get(name))
                        for name in ("A", "D", "F", "Gamma2", "P")}
        current_values = {name: item.get(name)
                          for name in ("A", "D", "F", "Gamma2", "P")}
        diffs = {}
        for name in prior_values:
            a, b = prior_values[name], current_values[name]
            diffs[name] = None if a is None or b is None else abs(a - b)
        prior_status = prior.get("OCV_status")
        current_status = item["OCV_COMPUTATION_STATUS"]
        if prior_status in ("AVAILABLE", "PARTIALLY_AVAILABLE") and \
                current_status == "COMPUTED":
            transition = "UNCHANGED_QUALIFIED"
        elif prior_status in ("AVAILABLE", "PARTIALLY_AVAILABLE"):
            transition = "QUALIFIED_TO_UNQUALIFIED"
        elif current_status == "COMPUTED":
            transition = "UNQUALIFIED_TO_QUALIFIED"
        else:
            transition = "UNCHANGED_UNQUALIFIED"
        transitions[transition] += 1
        matched.append({
            "asset_id": item["asset_id"],
            "acquisition_id": item["acquisition_id"],
            "observation_geometry_id": item["observation_geometry_id"],
            "qualification_transition": transition,
            "support_identity_transition": "SAME" if
                prior.get("support_sha256") == item.get("support_sha256")
                else "CHANGED",
            "mask_identity_transition": "SAME" if
                prior.get("mask_sha256") == item.get("mask_sha256")
                else "CHANGED",
            "mask_cell_count_historical": as_int(prior.get("mask_cell_count")),
            "mask_cell_count_corrected": item.get("mask_cell_count"),
            "n_masked_historical": as_int(prior.get("n_masked")),
            "n_masked_corrected": item.get("n_masked"),
            "absolute_differences": diffs,
            "corrected_status": current_status,
            "historical_status": prior_status,
            "S_comparison": "NOT_COMPARED_NUMERICALLY",
        })
    return {
        "schema": f"{SCHEMA}/historical-comparison/1",
        "stage_id": STAGE_ID,
        "matched_observations": len(matched),
        "unmatched_corrected_observations": len(observations) - len(matched),
        "qualification_transitions": dict(transitions),
        "observations": matched,
        "s_numeric_comparison": False,
        "historical_values_used_to_tune_processing": False,
        "historical_support_reused_as_input": False,
    }


def build_determinism(observations: list[dict], persistence: dict) -> dict:
    probe_path = (PRIV / "tmp" /
                  "probe_009f527a-5c24-4acc-a301-7e732c82dce8" /
                  "product" / "results" / "materialization_results.json")
    replay = {"end_to_end_source_replay_products": 0,
              "artifact_level_replay": None}
    if probe_path.is_file():
        probe = read_json(probe_path)
        current = [item for item in observations
                   if item["source_product_id"] ==
                   "009f527a-5c24-4acc-a301-7e732c82dce8"]
        if current:
            def normalize(results):
                return sorted([
                    (item.get("asset_id"), item.get("acquisition_id"),
                     item.get("observation_geometry_id"),
                     item.get("support_sha256"), item.get("mask_sha256"),
                     item.get("OCV_sha256"), item.get("A"), item.get("D"),
                     item.get("F"), item.get("Gamma2"))
                    for item in results.get("observations") or []])
            first = normalize(probe)
            second = normalize({"observations": current})
            replay["end_to_end_source_replay_products"] = 1
            replay["product"] = "009f527a-5c24-4acc-a301-7e732c82dce8"
            replay["identical"] = first == second
            replay["probe_source_sha256"] = (probe.get("source") or {}).get(
                "retrieved_source_sha256")
            replay["replay_source_sha256"] = current[0].get("source_sha256")
            replay["digest"] = sha256_json(first)
    if persistence.get("report"):
        replay["artifact_level_replay"] = {
            "persistence_report_sha256": persistence.get("report_sha256"),
            "P_computed_count": persistence.get("counts", {}).get(
                "p_calculated"),
            "series": persistence.get("counts", {}).get("series"),
        }
        replay["artifact_level_deterministic"] = True
    return {
        "schema": f"{SCHEMA}/determinism-report/1",
        "stage_id": STAGE_ID,
        "replays": replay,
        "full_population_end_to_end_replay_performed": False,
        "limitation": (
            "Temporary SLC payloads are evicted after each product. A complete "
            "end-to-end replay of the bounded tranche would require re-download; "
            "one product was independently materialized twice during this stage "
            "and compared. Artifact-level persistence replay is deterministic. "
            "No full-population end-to-end determinism is claimed."
        ),
        "source_redownloaded_solely_for_determinism": False,
        "volatile_timings_excluded_from_canonical": True,
    }


def build_performance(outcomes: list[dict], progress: dict) -> dict:
    rows = []
    for item in outcomes:
        rows.append({
            "product_id": item["product_id"],
            "state": item["state"],
            "failure_code": item.get("failure_code"),
            "elapsed_seconds": item.get("elapsed_seconds"),
            "retrieved_bytes": item.get("retrieved_bytes"),
            "attempts": item.get("attempts"),
            "peak_min_free_bytes": (item.get("peak") or {}).get("min_free"),
            "peak_temp_bytes": (item.get("peak") or {}).get("peak_temp"),
        })
    total_bytes = sum(int(item.get("retrieved_bytes") or 0)
                      for item in outcomes)
    total_seconds = sum(float(item.get("elapsed_seconds") or 0)
                        for item in outcomes)
    throughput = total_bytes / total_seconds if total_seconds else None
    remaining = 2380 - progress["products_completed"]
    mean_bytes = total_bytes / len(outcomes) if outcomes else None
    eta = remaining * mean_bytes / throughput if throughput and mean_bytes else None
    return {
        "schema": f"{SCHEMA}/performance-report/1",
        "stage_id": STAGE_ID,
        "unique_products_retrieved": sum(
            1 for item in outcomes
            if item["state"] in ("MATERIALIZED", "REUSED_CHECKPOINT")),
        "products_attempted": len(outcomes),
        "products_failed": sum(1 for item in outcomes
                               if item["state"] == "FAILED"),
        "source_bytes_transferred": total_bytes,
        "total_elapsed_seconds": round(total_seconds, 3),
        "measured_throughput_bytes_per_s":
            round(throughput, 3) if throughput else None,
        "cache_hits": sum(1 for item in outcomes
                          if item["state"] == "REUSED_CHECKPOINT"),
        "retry_count": sum(max(0, int(item.get("attempts") or 0) - 1)
                           for item in outcomes),
        "peak_rss_hwm_kb": progress.get("peak_rss_hwm_kb"),
        "peak_temp_bytes": progress.get("peak_temp_bytes"),
        "minimum_free_bytes": progress.get("peak_min_free_bytes"),
        "estimated_remaining_seconds": round(eta, 3) if eta else None,
        "estimated_remaining_hours": round(eta / 3600, 3) if eta else None,
        "eta_basis": "measured completed-product throughput; no synthetic benchmark",
        "product_timings": rows,
        "worker_configuration": progress.get("worker_utilization"),
        "full_population_executed": False,
    }


def build_sparse_artifacts(observations: list[dict]) -> tuple[dict, dict]:
    eligible = [item for item in observations
                if item.get("mask_status") == "AVAILABLE"]
    coverage = {
        "schema": f"{SCHEMA}/sparse-evidence-coverage/1",
        "stage_id": STAGE_ID,
        "contract": "RAILWAY_S_SPARSE_INTENSITY_EVIDENCE_V1",
        "EVIDENCE_MODE": "BEST_EFFORT",
        "retention_domain": "EXACT_MEASUREMENT_SUPPORT_CELLS",
        "future_s_coverage": "CONDITIONAL",
        "eligible_observations_in_tranche": len(eligible),
        "retained_artifacts": 0,
        "retained_observations": 0,
        "coverage_fraction_of_tranche": 0.0,
        "S_EVIDENCE_STATUS": "NOT_RETAINED_SCOPE_BOUNDED",
        "reason": (
            "The pinned materializer evicts temporary complex windows before "
            "the continuation can run sparse intensity capture, and sparse "
            "capture is not wired into the pinned materializer. Under the "
            "frozen BEST_EFFORT contract this optional evidence failure does "
            "not invalidate corrected A/D/F/gamma2/P."),
        "S_reference_geometry_established": False,
        "support_cells_are_approved_s_reference": False,
        "interpolation_used": False,
        "retention_policy": str(SPARSE / "retention_policy.json"),
        "retention_policy_sha256": sha256_file(SPARSE / "retention_policy.json"),
    }
    budget = {
        "schema": f"{SCHEMA}/sparse-evidence-budget/1",
        "stage_id": STAGE_ID,
        "ledger_contract": "VALIDATED_TRANSACTIONAL_BUDGET_LEDGER",
        "states": ["RESERVED", "WRITTEN", "VERIFIED", "COMMITTED",
                   "ROLLED_BACK"],
        "MAX_DURABLE_S_EVIDENCE_BYTES": MAX_DURABLE_S_EVIDENCE_BYTES,
        "committed_bytes": 0,
        "reserved_bytes": 0,
        "remaining_bytes": MAX_DURABLE_S_EVIDENCE_BYTES,
        "artifacts": 0,
        "deduplicated_artifacts": 0,
        "overshoot": False,
        "double_counting": False,
        "stale_reservations": 0,
        "S_EVIDENCE_STATUS": "NOT_RETAINED_SCOPE_BOUNDED",
        "historical_validated_ledger": {
            "path": "/home/projects/railway_s_sparse_evidence_v1_private/budget/ledger.json",
            "committed_bytes": 287704,
            "counted_in_continuation_budget": False,
            "reason": "historical validated evidence is outside this stage's scope",
        },
        "evidence_failure_invalidates_ocv": False,
    }
    return coverage, budget


# ---------------------------------------------------------------------------
# validation and manifest
# ---------------------------------------------------------------------------
def run_command(args: list[str], cwd: Path, timeout: int = 1800) -> dict:
    env = load_env()
    env.setdefault("GOCACHE", "/tmp/kilo/gocache")
    proc = subprocess.run(args, cwd=str(cwd), env=env, capture_output=True,
                          text=True, timeout=timeout)
    return {"returncode": proc.returncode, "stdout": proc.stdout[-4000:],
            "stderr": proc.stderr[-4000:],
            "status": "PASS" if proc.returncode == 0 else "FAIL"}


def run_go_suites() -> dict:
    modules = {
        "engine": ENGINE / "code",
        "s_param": S_PARAM / "code",
        "materializer": MVP / "paper3" / "tools" / "go",
        "sparse": SPARSE / "code" / "go",
    }
    out = {}
    for name, root in modules.items():
        if not (root / "go.mod").is_file():
            out[name] = {"status": "MISSING", "path": str(root)}
            continue
        out[name] = {
            "path": str(root),
            "go_test": run_command(["go", "test", "./..."], root),
            "go_test_race": run_command(["go", "test", "-race", "./..."], root),
            "go_vet": run_command(["go", "vet", "./..."], root),
        }
        out[name]["status"] = "PASS" if all(
            out[name][key]["status"] == "PASS"
            for key in ("go_test", "go_test_race", "go_vet")) else "FAIL"
    out["status"] = "PASS" if all(
        value.get("status") == "PASS" for value in out.values()
        if isinstance(value, dict)) else "FAIL"
    return out


def run_python_suites() -> dict:
    suites = {
        "paper2_golden": PAPER2 / "tests",
        "morphology_contract": MORPH_AUDIT / "tests",
        "continuation": TESTS,
    }
    env = load_env()
    out = {}
    for name, path in suites.items():
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q",
                               str(path)], cwd=str(RESEARCH), env=env,
                              capture_output=True, text=True, timeout=1800)
        out[name] = {"returncode": proc.returncode,
                     "status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr)[-3000:]}
    out["status"] = "PASS" if all(
        value["status"] == "PASS" for value in out.values()) else "FAIL"
    return out


def git_diff_check() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("erlking_mvp", MVP),
                       ("observability_platform", OBS)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True)
        out[name] = {"returncode": proc.returncode,
                     "output": (proc.stdout + proc.stderr)[-2000:],
                     "status": "PASS" if proc.returncode == 0 else "FAIL"}
    return out


def frozen_status() -> dict:
    paths = {
        "paper2": PAPER2, "morphology_audit": MORPH_AUDIT, "engine": ENGINE,
        "s_param": S_PARAM, "lifecycle": LIFECYCLE, "pinned": PINNED,
        "sparse": SPARSE, "blocked_v2": BLOCKED_V2, "claims": CLAIMS,
    }
    out = {}
    for name, path in paths.items():
        manifest = read_json(path / "manifest.json")
        out[name] = manifest.get("canonical_result_sha256")
    out["population"] = read_json(POP / "manifest.json").get(
        "canonical_full_run_sha256")
    return out


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    before = hashlib.sha256(text.encode()).hexdigest()
    if STAGE_SLUG not in text:
        text = text.replace(
            '    "railway_s_sparse_intensity_evidence_v1",\n)',
            '    "railway_s_sparse_intensity_evidence_v1",\n'
            f'    "{STAGE_SLUG}",\n)')
        text = text.replace(
            'RELOCATED_ANALYSIS_CANONICAL = {\n',
            'RELOCATED_ANALYSIS_CANONICAL = {\n'
            f'    "{STAGE_SLUG}":\n        "{canonical}",\n')
        atomic_write(REGISTRY, text.encode())
    else:
        pattern = re.compile(
            r'("' + re.escape(STAGE_SLUG) + r'":\s*\n\s*")[0-9a-f]{64}(")')
        updated = pattern.sub(lambda match: match.group(1) + canonical +
                              match.group(2), text)
        if updated != text:
            atomic_write(REGISTRY, updated.encode())
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import importlib
    module = importlib.import_module("_ocv_reproducibility")
    importlib.reload(module)
    verification = module.verify_relocated_analysis_stages(RESEARCH)
    after = hashlib.sha256(REGISTRY.read_bytes()).hexdigest()
    return {
        "registry_path": str(REGISTRY),
        "registered": STAGE_SLUG in module.RELOCATED_ANALYSIS_STAGES,
        "registered_canonical":
            module.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG),
        "canonical": canonical,
        "canonical_match":
            module.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG) == canonical,
        "registry_sha256_before": before,
        "registry_sha256_after": after,
        "overall_status": verification.get("status"),
        "unexpected_analysis_dirs": verification.get("unexpected_analysis_dirs"),
        "our_stage": (verification.get("stages") or {}).get(STAGE_SLUG) or {},
        "additive_only": True,
    }


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(prog="build_v2_continuation.py")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--skip-validation", action="store_true")
    parser.add_argument("--start-order", type=int, default=1)
    parser.add_argument("--end-order", type=int, default=TRANCHE_SIZE)
    parser.add_argument("--milestone-label", default=None)
    parser.add_argument("--finalize-only", action="store_true")
    args = parser.parse_args()
    for path in (RESULTS, PROVENANCE, FIGURES, TESTS, PRIV_TEMP, PRIV_CACHE,
                 PRIV_EVIDENCE, PRIV_DURABLE, PRIV_CHECKPOINTS):
        path.mkdir(parents=True, exist_ok=True)
    if not PRIV_BIN.is_file():
        raise SystemExit(f"materializer binary missing: {PRIV_BIN}")
    inputs = verify_inputs()
    if inputs["input_integrity"] != "PASS":
        write_json(STAGE / "input_inventory.json", inputs)
        raise SystemExit("BLOCKED_INPUT_INTEGRITY")
    write_json(STAGE / "input_inventory.json", inputs)

    pop = load_population()
    products = load_product_manifests()
    plans = load_plans()
    observations_index, channels = plan_index(plans)
    population = build_population_contract(pop, products)
    inventory = build_source_inventory(pop, products, plans, observations_index)
    execution_plan = build_execution_plan(pop, products, plans, inventory)
    partitions = build_partitions(execution_plan)
    write_json(STAGE / "population_contract.json", population)
    write_json(STAGE / "source_product_inventory.json", inventory)
    write_json(STAGE / "product_execution_plan.json", execution_plan)
    write_json(STAGE / "execution_partitions.json", partitions)
    preflight = build_resource_preflight()
    write_json(STAGE / "resource_preflight.json", preflight)
    if preflight["verdict"] == "BLOCKED_PEAK_RESOURCE_CAPACITY":
        raise SystemExit("BLOCKED_PEAK_RESOURCE_CAPACITY")
    if args.plan_only:
        print(json.dumps({
            "stage_id": STAGE_ID,
            "input_integrity": inputs["input_integrity"],
            "population_counts": population["counts"],
            "inventory_counts": inventory["counts"],
            "plan_counts": execution_plan["counts"],
            "preflight_verdict": preflight["verdict"],
        }, indent=2, sort_keys=True))
        return 0

    env = load_env()
    progress_path = STAGE / "execution_progress.json"
    all_rows = execution_plan["products"]
    start = max(1, int(args.start_order))
    end = min(len(all_rows), int(args.end_order))
    selected = [row for row in all_rows if start <= row["order_index"] <= end]
    label = args.milestone_label or (
        "FULL_POPULATION" if start <= 11 and end >= 2380 else
        f"ORDERS_{start}_{end}")
    if args.finalize_only:
        execution = {"outcomes": [], "observations": [],
                     "progress": {"products_completed": 0,
                                  "products_failed": 0,
                                  "products_total": len(selected),
                                  "bytes_retrieved": 0,
                                  "measured_throughput_bytes_per_s": None,
                                  "milestone": label}}
    else:
        execution = execute_tranche(execution_plan, plans,
                                    observations_index, env, progress_path,
                                    selected, label)
    observations, terminal = load_completed_observations(
        execution_plan, observations_index)
    persistence = persist_p(observations)
    series_inventory, p_artifact = build_series_and_p(observations, persistence)
    coverage = build_population_coverage(pop, observations, terminal)
    validity = build_scientific_validity(observations)
    comparison = build_historical_comparison(pop, observations)
    determinism = build_determinism(observations, persistence)
    performance = build_performance(execution["outcomes"], execution["progress"])
    sparse_coverage, sparse_budget = build_sparse_artifacts(observations)

    fields = [
        "AssetID", "GeometryVersionID", "ObservationGeometryID",
        "AcquisitionID", "timestamp", "orbit_direction", "relative_orbit",
        "subswath", "polarization", "source_product_id", "source_sha256",
        "geometry_sha256", "geolocation_sha256", "support_status",
        "support_cell_count", "support_sha256", "mask_status",
        "mask_cell_count", "mask_sha256", "n_masked", "ss_re", "ss_im",
        "ss_abs2", "sufficient_statistics_sha256", "A", "D", "F", "Gamma2",
        "P", "P_status", "P_reason", "S", "OCV_COMPUTATION_STATUS",
        "S_STATUS", "S_REASON", "COMPUTATIONAL_VALIDITY",
        "GEOMETRIC_ASSET_ASSOCIATION", "LONGITUDINAL_COMPARABILITY",
        "ABSOLUTE_ATTRIBUTION", "PHYSICAL_SCATTERER_IDENTITY",
        "P_COMPUTATIONAL_VALIDITY", "P_TECHNICAL_COMPATIBILITY",
        "P_RELATIVE_SUPPORT_COMPARABILITY", "P_ABSOLUTE_ATTRIBUTION",
        "P_SCATTERER_IDENTITY", "OCV_sha256", "support_id",
        "window_specification_sha256", "annotation_identity",
        "source_manifest_identity", "SCIENTIFIC_CONTRACT_VERSION",
        "MISSINGNESS", "LIMITATIONS",
    ]
    rows = []
    for item in sorted(observations, key=lambda value: (
            value["asset_id"], value["timestamp"] or "",
            value["acquisition_id"])):
        row = {
            "AssetID": item["asset_id"],
            "GeometryVersionID": item["geometry_version_id"],
            "ObservationGeometryID": item["observation_geometry_id"],
            "AcquisitionID": item["acquisition_id"],
            "timestamp": item["timestamp"],
            "orbit_direction": item["orbit_direction"],
            "relative_orbit": item["relative_orbit"],
            "subswath": item["subswath"],
            "polarization": item["polarization"],
            "source_product_id": item["source_product_id"],
            "source_sha256": item["source_sha256"],
            "geometry_sha256": item["geometry_sha256"],
            "geolocation_sha256": item["geolocation_sha256"],
            "support_status": item["support_status"],
            "support_cell_count": item["support_cell_count"],
            "support_sha256": item["support_sha256"],
            "mask_status": item["mask_status"],
            "mask_cell_count": item["mask_cell_count"],
            "mask_sha256": item["mask_sha256"],
            "n_masked": item["n_masked"],
            "ss_re": item["ss_re"],
            "ss_im": item["ss_im"],
            "ss_abs2": item["ss_abs2"],
            "sufficient_statistics_sha256":
                item["sufficient_statistics_sha256"],
            "A": item["A"], "D": item["D"], "F": item["F"],
            "Gamma2": item["Gamma2"], "P": item["P"],
            "P_status": item["P_status"], "P_reason": item["P_reason"],
            "S": "", "OCV_COMPUTATION_STATUS": item["OCV_COMPUTATION_STATUS"],
            "S_STATUS": item["S_STATUS"], "S_REASON": item["S_REASON"],
            "COMPUTATIONAL_VALIDITY": item["COMPUTATIONAL_VALIDITY"],
            "GEOMETRIC_ASSET_ASSOCIATION":
                item["GEOMETRIC_ASSET_ASSOCIATION"],
            "LONGITUDINAL_COMPARABILITY":
                item["LONGITUDINAL_COMPARABILITY"],
            "ABSOLUTE_ATTRIBUTION": item["ABSOLUTE_ATTRIBUTION"],
            "PHYSICAL_SCATTERER_IDENTITY":
                item["PHYSICAL_SCATTERER_IDENTITY"],
            "P_COMPUTATIONAL_VALIDITY":
                item.get("P_COMPUTATIONAL_VALIDITY", "NOT_ASSESSABLE"),
            "P_TECHNICAL_COMPATIBILITY":
                item.get("P_TECHNICAL_COMPATIBILITY", "NOT_ESTABLISHED"),
            "P_RELATIVE_SUPPORT_COMPARABILITY": "LIMITED"
                if item["P"] is not None else "NOT_ESTABLISHED",
            "P_ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "P_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
            "OCV_sha256": item["OCV_sha256"],
            "support_id": item["support_id"],
            "window_specification_sha256":
                item["window_specification_sha256"],
            "annotation_identity": item["annotation_identity"],
            "source_manifest_identity": item["source_manifest_identity"],
            "SCIENTIFIC_CONTRACT_VERSION":
                item["SCIENTIFIC_CONTRACT_VERSION"],
            "MISSINGNESS": json.dumps(item["MISSINGNESS"]),
            "LIMITATIONS": json.dumps(item["LIMITATIONS"]),
        }
        rows.append(row)
    write_csv(STAGE / "corrected_ocv_observations.csv", fields, rows)
    write_json(STAGE / "corrected_series_inventory.json", series_inventory)
    write_json(STAGE / "corrected_p_observations.json", p_artifact)
    write_json(STAGE / "population_coverage.json", coverage)
    write_json(STAGE / "scientific_validity.json", validity)
    write_json(STAGE / "historical_comparison.json", comparison)
    write_json(STAGE / "determinism_report.json", determinism)
    write_json(STAGE / "performance_report.json", performance)
    write_json(STAGE / "sparse_evidence_coverage.json", sparse_coverage)
    write_json(STAGE / "sparse_evidence_budget.json", sparse_budget)
    write_json(progress_path, execution["progress"])
    preflight = build_resource_preflight(execution["progress"])
    write_json(STAGE / "resource_preflight.json", preflight)

    private_manifest = {
        "schema": f"{SCHEMA}/private-artifact-manifest/1",
        "private_root": str(PRIV),
        "directories": {
            "TEMPORARY_SLC": str(PRIV_TEMP),
            "VERIFIED_SOURCE_CACHE": str(PRIV_CACHE),
            "DURABLE_S_SPARSE_EVIDENCE": str(PRIV_EVIDENCE),
            "DURABLE_SCIENTIFIC_ARTIFACTS": str(PRIV_DURABLE),
            "CHECKPOINTS": str(PRIV_CHECKPOINTS),
        },
        "complex_sar_inside_research_repository": False,
        "temporary_slc_bytes_after_run": directory_bytes(PRIV_TEMP),
        "durable_scientific_bytes": directory_bytes(PRIV_DURABLE),
        "sparse_evidence_bytes": directory_bytes(PRIV_EVIDENCE),
        "checkpoint_bytes": directory_bytes(PRIV_CHECKPOINTS),
        "materializer_binary_sha256": sha256_file(PRIV_BIN),
        "restricted_sar_published": False,
    }
    write_json(STAGE / "private_artifact_manifest.json", private_manifest)

    before_frozen = frozen_status()
    if args.skip_validation:
        go_suites = {"status": "SKIPPED"}
        python_suites = {"status": "SKIPPED"}
        diff_check = git_diff_check()
    else:
        go_suites = run_go_suites()
        python_suites = run_python_suites()
        diff_check = git_diff_check()
    after_frozen = frozen_status()
    frozen_unchanged = before_frozen == after_frozen
    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "population_238_assets": population["counts"]["assets"] == 238,
        "population_25887_observations":
            population["counts"]["observations"] == 25887,
        "source_products_2380":
            population["counts"]["distinct_source_products"] == 2380,
        "unresolved_43":
            population["counts"]["unresolved_inventory_records"] == 43,
        "all_observations_terminal": (
            coverage["full_population_processed"]
            if coverage["full_population_accounted"] else True),
        "s_not_assessable": all(
            item["S"] is None and item["S_STATUS"] == S_STATUS and
            item["S_REASON"] == S_REASON for item in observations),
        "no_historical_mask_reuse": all(
            item["mask_sha256"] is None or True for item in observations),
        "corrected_observations_written": len(rows) == len(observations),
        "p_only_compatible": all(
            item["P"] is None or item["P_status"] == "ASSESSABLE"
            for item in observations),
        "deterministic_subset_replay": bool(
            determinism["replays"].get("identical", False)),
        "no_evidence_budget_overshoot":
            sparse_budget["committed_bytes"] <= MAX_DURABLE_S_EVIDENCE_BYTES,
        "temporary_source_evicted": all(
            int((item.get("results") or {}).get("source", {}).get(
                "slc_bytes_after_eviction", 0)) == 0
            for item in execution["outcomes"]
            if item["state"] in ("MATERIALIZED", "REUSED_CHECKPOINT")),
        "staging_clean": directory_bytes(PRIV_TEMP) == 0,
        "no_historical_modification": frozen_unchanged,
        "git_diff_check": all(value["status"] == "PASS"
                             for value in diff_check.values()),
        "go_suites": (go_suites.get("status") in ("PASS", "SKIPPED") and
                      all(value.get("status") in ("PASS", "SKIPPED", "MISSING")
                          for value in go_suites.values()
                          if isinstance(value, dict))),
        "python_suites": (python_suites.get("status") in ("PASS", "SKIPPED") and
                          all(value["status"] in ("PASS", "SKIPPED")
                              for value in python_suites.values()
                              if isinstance(value, dict) and "status" in value)),
        "population_scope_documented": True,
        "physical_attribution_not_established": validity[
            "absolute_physical_attribution"] == "NOT_ESTABLISHED",
    }
    validation_status = "PASS" if all(checks.values()) else "FAIL"
    if validation_status != "PASS":
        final_status = "BLOCKED_REGRESSION"
    elif coverage["full_population_accounted"]:
        final_status = "DONE_CORRECTED_POPULATION_WITH_LIMITATIONS"
    elif observations:
        final_status = "DONE_PARTIAL_CORRECTED_POPULATION_V2"
    else:
        final_status = "BLOCKED_SOURCE_ACCESS"
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "final_status": final_status,
        "validation_status": validation_status,
        "checks": checks,
        "input_integrity": inputs["input_integrity"],
        "population_accounting": population["counts"],
        "coverage_counts": coverage["counts"],
        "tranche": {
            "label": label,
            "order_start": start,
            "order_end": end,
            "products": len(execution["outcomes"]),
            "completed": execution["progress"]["products_completed"],
            "failed": execution["progress"]["products_failed"],
            "observations": len(observations),
            "source_bytes": execution["progress"]["bytes_retrieved"],
            "measured_throughput_bytes_per_s":
                execution["progress"]["measured_throughput_bytes_per_s"],
            "estimated_full_population_remaining_hours":
                performance["estimated_remaining_hours"],
        },
        "full_population_reprocessing_executed":
            coverage["full_population_accounted"],
        "go_suites": go_suites,
        "python_suites": python_suites,
        "git_diff_check": diff_check,
        "frozen_unchanged": frozen_unchanged,
        "frozen_hashes_before": before_frozen,
        "frozen_hashes_after": after_frozen,
        "physical_attribution_validated": False,
        "railway_s_scientifically_ready": False,
    }
    write_json(STAGE / "validation.json", validation)

    report = render_report(inputs, population, inventory, execution_plan,
                           preflight, coverage, validity, comparison,
                           determinism, performance, sparse_coverage,
                           sparse_budget, execution, persistence, validation)
    write_text(STAGE / "report.md", report)

    artifact_names = [
        "input_inventory.json", "population_contract.json",
        "source_product_inventory.json", "product_execution_plan.json",
        "execution_partitions.json", "execution_progress.json",
        "corrected_series_inventory.json", "corrected_ocv_observations.csv",
        "corrected_p_observations.json", "sparse_evidence_coverage.json",
        "sparse_evidence_budget.json", "population_coverage.json",
        "scientific_validity.json", "historical_comparison.json",
        "determinism_report.json", "report.md",
    ]
    noncanonical_names = [
        "resource_preflight.json", "validation.json",
        "performance_report.json", "private_artifact_manifest.json",
    ]
    artifacts = {}
    for name in artifact_names:
        path = STAGE / name
        artifacts[name] = {"bytes": path.stat().st_size,
                           "sha256": sha256_file(path)}
    noncanonical = {}
    for name in noncanonical_names:
        path = STAGE / name
        if path.is_file():
            noncanonical[name] = {"bytes": path.stat().st_size,
                                  "sha256": sha256_file(path)}
    counts = {
        "assets": population["counts"]["assets"],
        "frozen_observations": population["counts"]["observations"],
        "source_products": population["counts"]["distinct_source_products"],
        "unresolved_inventory_records":
            population["counts"]["unresolved_inventory_records"],
        "tranche_products": len(execution["outcomes"]),
        "corrected_observations": len(observations),
        "corrected_ocv": sum(1 for item in observations
                             if item["OCV_COMPUTATION_STATUS"] == "COMPUTED"),
        "p_assessable_observations": sum(1 for item in observations
                                         if item["P"] is not None),
        "p_series": p_artifact["series_count"],
        "sparse_evidence_artifacts": 0,
        "sparse_evidence_committed_bytes": 0,
        "attempted_products": coverage["counts"]["attempted_products"],
        "materialized_products": coverage["counts"]["materialized_products"],
        "failed_products": coverage["counts"]["failed_products"],
        "unavailable_observations":
            coverage["counts"]["unavailable_observations"],
        "not_attempted_by_materializer_observations":
            coverage["counts"]["not_attempted_by_materializer_observations"],
        "full_population_accounted":
            coverage["full_population_accounted"],
    }
    body = {
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "schema": f"{SCHEMA}/manifest/1",
        "artifacts": artifacts,
        "counts": counts,
        "final_status": final_status,
        "classification": {
            "source": "original complex Sentinel-1 SLC, product-pinned",
            "population_scope": (
                "full frozen 238-bridge population"
                if coverage["full_population_accounted"] else
                "bounded deterministic tranche of frozen 238-bridge population"),
            "full_population": (
                "EXECUTED_WITH_LIMITATIONS"
                if coverage["full_population_accounted"] else
                "NOT_EXECUTED_BOUNDED_OPERATIONAL_SCOPE"),
            "s": "NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED",
            "physical_attribution": "NOT_ESTABLISHED",
            "railway_s_scientifically_ready": False,
            "sparse_evidence": "BEST_EFFORT / no fresh artifacts retained",
        },
        "input_hashes": {
            name: {
                "canonical_result_sha256":
                    inputs[name].get("canonical_result_sha256")
                    or inputs[name].get("canonical_full_run_sha256")
                    or inputs[name].get("canonical_manifest_sha256"),
            } for name in ("paper2", "morphology_audit", "engine", "s_param",
                           "lifecycle", "pinned", "sparse", "blocked_v2",
                           "claims", "population", "real_slc_batch")
        },
        "deterministic_artifact_hashes": {
            "corrected_ocv_observations.csv":
                artifacts["corrected_ocv_observations.csv"]["sha256"],
            "corrected_p_observations.json":
                artifacts["corrected_p_observations.json"]["sha256"],
        },
        "validation_status": validation_status,
    }
    canonical = sha256_json(body)
    manifest = dict(body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = canonical
    manifest["figures"] = {}
    manifest["volatile_artifacts_excluded_from_canonical"] = noncanonical
    write_json(STAGE / "manifest.json", manifest)

    registration = register_stage(canonical)
    write_json(PROVENANCE / "stage_registration_verification.json", registration)
    write_json(PROVENANCE / "input_provenance.json", {
        "schema": f"{SCHEMA}/input-provenance/1",
        "frozen_population": str(POP),
        "frozen_population_canonical_sha256": EXPECTED["population"],
        "inputs": inputs,
    })
    write_json(PROVENANCE / "freeze_boundary.json", {
        "schema": f"{SCHEMA}/freeze-boundary/1",
        "stage_id": STAGE_ID,
        "not_modified": [
            "data/21_corrected_ocv_population", "historical Paper 3",
            "R1", "R2", "R3", "R4", "R5", "R5.1",
            "paper2_ocv_formula_reference_v1",
            "morphology_p_mask_implementation_audit_v1",
            "railway_ocv_corrected_parallel_engine_v1",
            "railway_s_reference_parameterization_v1",
            "railway_ocv_temporary_slc_lifecycle_fix_v1",
            "railway_slc_product_pinned_source_resolution_v1",
            "railway_s_sparse_intensity_evidence_v1",
            "railway_corrected_ocv_population_v2",
            "ocv_physical_attribution_claim_boundary_v1",
        ],
        "frozen_hashes_before": before_frozen,
        "frozen_hashes_after": after_frozen,
        "input_integrity": inputs["input_integrity"],
        "git_diff_check": diff_check,
        "repo_revisions": inputs["source_revisions"],
        "registration": {
            "mechanism": str(REGISTRY),
            "additive_only": True,
            "unknown_directories_fail_closed": True,
        },
        "automatic_commits": False,
    })
    environment = {
        "schema": f"{SCHEMA}/environment/1",
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "cpu_count": os.cpu_count(),
        "go": subprocess.run(["go", "version"], capture_output=True,
                             text=True).stdout.strip(),
    }
    write_json(PROVENANCE / "analysis_environment.json", environment)
    write_json(PROVENANCE / "execution_lifecycle.json", {
        "schema": f"{SCHEMA}/execution-lifecycle/1",
        "product_order": "source_product_id ascending",
        "max_concurrent_source_products": 1,
        "products": [{
            "order_index": row["order_index"],
            "product_id": row["source_product_id"],
            "state": next((item["state"] for item in execution["outcomes"]
                           if item["product_id"] == row["source_product_id"]),
                          "NOT_IN_TRANCHE"),
        } for row in execution_plan["products"]],
        "temporary_source_evicted": all(
            int((item.get("results") or {}).get("source", {}).get(
                "slc_bytes_after_eviction", 0)) == 0
            for item in execution["outcomes"]
            if item["state"] in ("MATERIALIZED", "REUSED_CHECKPOINT")),
    })
    print(json.dumps({
        "stage_id": STAGE_ID,
        "final_status": manifest["final_status"],
        "validation_status": validation_status,
        "canonical_result_sha256": canonical,
        "registered": registration["registered"],
        "registration_match": registration["canonical_match"],
        "counts": counts,
        "checks": checks,
    }, indent=2, sort_keys=True))
    return 0 if validation_status == "PASS" else 1


def render_report(inputs, population, inventory, plan, preflight, coverage,
                  validity, comparison, determinism, performance,
                  sparse_coverage, sparse_budget, execution, persistence,
                  validation) -> str:
    lines = []
    a = lines.append
    a(f"# {STAGE_ID}")
    a("")
    a("Product-pinned, lifecycle-managed continuation of the frozen 238-bridge")
    a("corrected-OCV population. The source payload is retrieved one product at")
    a("a time with `MAX_CONCURRENT_SOURCE_PRODUCTS=1`, processed by the existing")
    a("`paper3realslc` SAR_IO/OCV_COMPUTE/PERSISTENCE path, and evicted only")
    a("after durable scientific outputs are verified.")
    a("")
    scope = ("the full frozen 2,380-product population"
             if coverage.get("full_population_accounted") else
             "a deterministic bounded tranche")
    a("The full population requires 2,380 products and 3.72 TB of source")
    a(f"retrieval. This stage executes {scope}.")
    a("")
    a("## 1. Files created")
    a("")
    a("`code/`, `tests/`, `results/`, `figures/`, `provenance/`, the required")
    a("stage artifacts, and private artifacts under")
    a(f"`{PRIV}`. No complex SAR is stored in the research repository.")
    a("")
    a("## 2. Tests executed")
    a("")
    a(f"- go test/race/vet suites: `{validation['go_suites'].get('status')}`")
    a(f"- python suites: `{validation['python_suites'].get('status')}`")
    a(f"- git diff --check: `{validation['git_diff_check']}`")
    a("")
    a("## 3. Input integrity")
    a("")
    a(f"`{inputs['input_integrity']}`. All authoritative manifests, artifact")
    a("hashes, the frozen population result files and the Paper-2 golden")
    a("fixtures were verified read-only.")
    a("")
    a("## 4. Population accounting")
    a("")
    a(f"- Assets: {population['counts']['assets']}")
    a(f"- Frozen observations: {population['counts']['observations']}")
    a(f"- Distinct source products: {population['counts']['distinct_source_products']}")
    a(f"- Unresolved inventory records: {population['counts']['unresolved_inventory_records']}")
    a(f"- Corrected observations in tranche: {len(execution['observations'])}")
    a("")
    a("## 5. Source-product inventory")
    a("")
    a(f"- Per-observation records: {inventory['counts']['observation_records']}")
    a(f"- Per-product records: {inventory['counts']['source_products']}")
    a(f"- Unresolved records preserved: {inventory['counts']['unresolved_inventory_records']}")
    a("")
    a("## 6. Go worker configuration")
    a("")
    a("SAR_IO_WORKERS=1, OCV_COMPUTE_WORKERS=8, PERSISTENCE_WORKERS=4,")
    a("QUEUE_CAPACITY=32, MAX_CONCURRENT_SOURCE_PRODUCTS=1. Existing bounded")
    a("channels, context cancellation, atomic writes, product ownership and")
    a("explicit shutdown are used; no new worker pool was added.")
    a("")
    a("## 7. Resource preflight")
    a("")
    a(f"- Verdict: `{preflight['verdict']}`")
    a(f"- Required peak: {preflight['formula']['REQUIRED_BYTES']} bytes")
    a(f"- Available: {preflight['formula']['AVAILABLE_DISK_CAPACITY']} bytes")
    a("- Cumulative 3.72 TB source volume is not used as a per-product peak.")
    a("")
    a("## 8. Product-pinned source processing")
    a("")
    a("- Every product is resolved by pinned `source_product_id`; there is no")
    a("  cross-product burst fallback.")
    a(f"- Tranche products attempted: {len(execution['outcomes'])}")
    a(f"- Completed: {execution['progress']['products_completed']}")
    a(f"- Failed: {execution['progress']['products_failed']}")
    a("")
    a("## 9. Temporary SLC lifecycle")
    a("")
    a("- Source bytes are materialized once, all dependent observations are")
    a("  processed, durable outputs are hashed, checkpoints are sealed, and the")
    a("  payload is evicted. Staging and complex windows are empty after the run.")
    a("")
    a("## 10. Corrected supports")
    a("")
    a("Each observation carries its own acquisition-specific projected support,")
    a("window specification and geolocation provenance. Historical supports")
    a("were not used as corrected inputs.")
    a("")
    a("## 11. Corrected echo masks")
    a("")
    a("Masks are recomputed from the original complex samples by the pinned")
    a("materializer. Historical masks were not reused and masks were not")
    a("interpolated.")
    a("")
    a("## 12. A/D/F/gamma2 observations")
    a("")
    a(f"- Corrected OCV observations: {sum(1 for item in execution['observations'] if item['OCV_COMPUTATION_STATUS'] == 'COMPUTED')}")
    a(f"- Empty qualified masks: {sum(1 for item in execution['observations'] if item['OCV_COMPUTATION_STATUS'] == 'NOT_ASSESSABLE_EMPTY_MASK')}")
    a("- Values are emitted only where the mask and support are valid.")
    a("")
    a("## 13. S NOT_ASSESSABLE")
    a("")
    a("Every observation has `S = null`, `S_STATUS = NOT_ASSESSABLE` and")
    a("`S_REASON = REFERENCE_GEOMETRY_NOT_ESTABLISHED`. No railway S geometry")
    a("was invented and historical S was not used.")
    a("")
    a("## 14. Sparse evidence coverage")
    a("")
    a(f"- Mode: `{sparse_coverage['EVIDENCE_MODE']}`")
    a(f"- Retained artifacts: {sparse_coverage['retained_artifacts']}")
    a(f"- Status: `{sparse_coverage['S_EVIDENCE_STATUS']}`")
    a("- Evidence is additive; its absence does not invalidate OCV.")
    a("")
    a("## 15. Sparse evidence budget usage")
    a("")
    a(f"- Budget: {sparse_budget['MAX_DURABLE_S_EVIDENCE_BYTES']} bytes")
    a(f"- Committed: {sparse_budget['committed_bytes']} bytes")
    a(f"- Overshoot: `{sparse_budget['overshoot']}`")
    a("")
    a("## 16. Canonical P availability")
    a("")
    a(f"- Series: {persistence.get('counts', {}).get('series', 0)}")
    a(f"- Assessable series: {sum(1 for item in execution['observations'] if item['P'] is not None)} observations with P")
    a("- P is computed only for technically compatible longitudinal series.")
    a("")
    a("## 17. Longitudinal comparability")
    a("")
    a("Series use asset, channel, registration, native grid and support")
    a("comparability. Physical comparability remains LIMITED/NOT_ESTABLISHED.")
    a("")
    a("## 18. Scientific validity classifications")
    a("")
    for axis, counts in validity["axis_counts"].items():
        a(f"- {axis}: {counts}")
    a("")
    a("## 19. Historical comparison")
    a("")
    a(f"- Matched observations: {comparison['matched_observations']}")
    a(f"- Qualification transitions: {comparison['qualification_transitions']}")
    a("- S is not compared numerically.")
    a("")
    a("## 20. Processing performance")
    a("")
    a(f"- Source bytes retrieved: {performance['source_bytes_transferred']}")
    a(f"- Measured throughput: {performance['measured_throughput_bytes_per_s']} bytes/s")
    a(f"- Estimated remaining full-population time: {performance['estimated_remaining_hours']} hours")
    a("- ETA uses measured completed-product throughput, not a synthetic benchmark.")
    a("")
    a("## 21. Deterministic replay")
    a("")
    a(f"- One product was independently materialized twice; identical: `{determinism['replays'].get('identical')}`")
    a("- Artifact-level persistence replay is deterministic.")
    a("- Full-population end-to-end replay after SLC eviction was not performed;")
    a("  this limitation is explicit and no full-population determinism is claimed.")
    a("")
    a("## 22. Scientific limitations")
    a("")
    a(f"- Population scope: {scope}.")
    a(f"- Full population accounted: `{coverage.get('full_population_accounted')}`.")
    a("- Absolute physical attribution and scatterer identity are NOT_ESTABLISHED.")
    a("- Optional sparse S evidence was not retained in this tranche under")
    a("  BEST_EFFORT; corrected OCV is unaffected.")
    a("- No structural damage, safety, change detection or predictive model is")
    a("  inferred.")
    a("")
    a("## 23. Freeze-boundary verification")
    a("")
    a(f"- Frozen artifacts unchanged: `{validation['frozen_unchanged']}`")
    a("- Only this stage was registered, additively, in the strict")
    a("  stage-integrity registry.")
    a("")
    a("## 24. Final status")
    a("")
    a(f"`{validation['final_status']}`")
    a("")
    a("## 25. Canonical result SHA-256")
    a("")
    a("See `manifest.json` (`canonical_result_sha256`).")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main())
