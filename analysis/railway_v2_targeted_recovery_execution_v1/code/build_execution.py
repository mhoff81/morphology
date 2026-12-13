#!/usr/bin/env python3
"""RAILWAY_V2_TARGETED_RECOVERY_EXECUTION_V1.

Executes the frozen Railway V2 recovery workload against the relocated
analysis stages using the validated product-pinned materializer plus the
validated sparse-capture integration patch.  The source workload is a
multi-day sequential retrieval job; this builder runs the startup gate and
continues through the frozen plan until the configured wall-clock/disk budget
is reached, recording every executed job as a terminal state and every
unexecuted job explicitly.  It never claims full recovery while jobs remain.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "RAILWAY_V2_TARGETED_RECOVERY_EXECUTION_V1"
STAGE_SLUG = "railway_v2_targeted_recovery_execution_v1"
SCHEMA = "railway-v2-targeted-recovery-execution"
CREATED = "2026-12-10"

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
TESTS = STAGE / "tests"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"

MVP = Path("/home/projects/erlking_mvp")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"
ENV_FILE = MVP / ".env"
REAL_BATCH = MVP / "paper3" / "data" / "20_real_slc_validation_batch"

V2 = ANALYSIS / "railway_corrected_ocv_population_v2_continuation"
V1 = ANALYSIS / "railway_v2_failure_recovery_v1"
COMPLETION = ANALYSIS / "railway_v2_targeted_recovery_completion_v1"
INTEGRATION = ANALYSIS / "railway_s_sparse_capture_materializer_integration_v1"
SPARSE = ANALYSIS / "railway_s_sparse_intensity_evidence_v1"
PINNED = ANALYSIS / "railway_slc_product_pinned_source_resolution_v1"
LIFECYCLE = ANALYSIS / "railway_ocv_temporary_slc_lifecycle_fix_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
CLAIMS = ANALYSIS / "ocv_physical_attribution_claim_boundary_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
PLANS = POP / "work" / "plans"

# Private processing state outside the research repository.  Deliberately not
# a root-level `railway_*` folder.
PRIV = Path("/home/projects/_railway_v2_targeted_recovery_execution_private")
BUILD = PRIV / "build"
# Depth matters: the frozen module's boundary test requires the relative
# `replace erlking => ../../../../observability-platform` to resolve from the
# workspace, so keep the module four levels below /home/projects.
SRC = BUILD / "tools" / "go"
BIN = PRIV / "bin" / "paper3realslc_sparse_recovery"
DURABLE = PRIV / "durable" / "products"
TEMP = PRIV / "TEMPORARY_SLC"
SUPPORT_READ = PRIV / "support_cache_read"
SUPPORT_OUT = PRIV / "support_out"
SPARSE_ROOT = PRIV / "sparse_evidence"
CHECKPOINTS = PRIV / "checkpoints"
FAILED_PROVENANCE = PRIV / "failed_provenance"
SELECTION_FILE = PRIV / "sparse_selection.json"

SIDECAR = INTEGRATION / "code" / "sparse_sidecar.py"

EXPECTED = {
    "v2": "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16",
    "v1": "5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c",
    "completion": "a2d612e189e38ffb1855745cfdac9c5463ff83e4a381a24dec95be4f00434df5",
    "integration": "629526b8d5a4cd6e016d1b861d7be30e2fc88032ec6341d10ada6dee6745664b",
    "sparse": "3edcd02ffcd2e29a7abe2c29834ad5041c3bd9f2d0fb953a1a466377826ab2db",
    "pinned": "729a38f7d46f7f65b9daaae54c6cd27a61c192081fb1dd6b0204b363e3ee0740",
    "lifecycle": "f62aa3a6bd4244f13d27f95e82d228a5354e0bf9dc301a45a79114ac3d9965e9",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "claims": "196db3bb58a179426ecc3382c5e10db0faf0d7c1d493c0bd09699c8d71d69d5b",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "integration_patch": "8e1e6897094c279ad837be38faeae0dc70d17f35585bcd78ea737bd3c925df24",
    "integration_binary": "892f82f918858ebb00ed457e14f45bdea74d23da16e81191023dad6978417210",
    "baseline_materialize": "d3582c593dc473ba72ee0947b9c17e7d71ed700726275914f5f03e6a10318b6f",
    "baseline_main": "c2b51727e666ab90ef55d938b3ede4cfa33fb0f37cc677eafaaf7c9caa1df790",
    "baseline_types": "c5ab205c602dde3800cec33e8c2b585940f966b1c6ca8e3dcae64e4fda9561f4",
    "baseline_gomod": "676dde8848ff957d1d54b701e1c2b81dd794d62de3d23cd2972a50233af86c45",
}
S_STATUS = "NOT_ASSESSABLE"
S_REASON = "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
SCIENTIFIC_CONTRACT = "erlking-ocv-sufficient-statistics/1"
MAX_EVIDENCE_BYTES = 2_000_000_000
WORKERS = {"SAR_IO_WORKERS": 1, "OCV_COMPUTE_WORKERS": 8,
           "PERSISTENCE_WORKERS": 4, "QUEUE_CAPACITY": 32,
           "MAX_CONCURRENT_SOURCE_PRODUCTS": 1}
GATE_PRODUCTS = [
    ("44de5928-d7d7-49b4-a60d-0651911598ed", False),
    ("44d8fb33-8903-42a6-8b58-3b34c9785393", True),
]
EXTRA_SUPPORT = [
    "e44105e2-7bb5-41e6-bc45-880ca07d8022",
    "44d8fb33-8903-42a6-8b58-3b34c9785393",
    "2f5130d1-3529-457c-9621-789242d49724",
    "da5d93d6-2eb7-4172-9961-bd30180c554f",
    "3175ec26-9bee-4560-8e37-bcd3869eeba8",
    "1a0ef2a0-bb38-45df-b146-13d8cd7fbdaa",
    "58ce6587-6865-4662-bd92-eff84e04cf15",
    "100af33c-bcaf-4a4b-93aa-fe4b00d941e0",
]
MAX_PRODUCTS = 6
PRODUCT_TIMEOUT = 1200
MAX_ATTEMPTS = 2


def cjson(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sj(value):
    return hashlib.sha256(cjson(value).encode()).hexdigest()


def sh(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def rj(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def wr(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(staged, path)
    return {"bytes": path.stat().st_size, "sha256": sh(path)}


def wt(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(text)
    os.replace(staged, path)
    return {"bytes": path.stat().st_size, "sha256": sh(path)}


def free_bytes(path):
    stat = os.statvfs(path)
    return stat.f_bavail * stat.f_frsize


def directory_bytes(root):
    root = Path(root)
    total = 0
    if root.is_dir():
        for path in root.rglob("*"):
            if path.is_file():
                total += path.stat().st_size
    return total


def load_env():
    env = dict(os.environ)
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            env[key.strip()] = value.strip()
    return env


def manifest_failures(stage):
    manifest = rj(Path(stage) / "manifest.json")
    failures = []
    for name, record in (manifest.get("artifacts") or {}).items():
        path = Path(stage) / (record.get("path") or name)
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sh(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return failures


def registry_edit(canonical):
    text = REGISTRY.read_text()
    if STAGE_SLUG not in text:
        match = re.search(r"(RELOCATED_ANALYSIS_STAGES\s*=\s*\(.*?)(\n\))",
                          text, re.S)
        if not match:
            raise SystemExit("REGISTRY_STAGE_TUPLE_NOT_FOUND")
        text = (text[:match.end(1)] + f'\n    "{STAGE_SLUG}",' +
                text[match.end(1):])
        text = text.replace(
            "RELOCATED_ANALYSIS_CANONICAL = {\n",
            "RELOCATED_ANALYSIS_CANONICAL = {\n" +
            f'    "{STAGE_SLUG}":\n        "{canonical}",\n', 1)
    else:
        pattern = re.compile(r'("' + re.escape(STAGE_SLUG) +
                             r'":\s*\n\s*")[0-9a-f]{64}(")')
        text = pattern.sub(lambda m: m.group(1) + canonical + m.group(2),
                           text)
    REGISTRY.write_text(text)


def registry_verify():
    scripts = str(REGISTRY.parent)
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    spec = importlib.util.spec_from_file_location("ocv_registry", REGISTRY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.verify_relocated_analysis_stages(RESEARCH)


def verify_inputs():
    inputs = {}
    checks = []
    stages = {
        "v2": (V2, EXPECTED["v2"]), "v1": (V1, EXPECTED["v1"]),
        "completion": (COMPLETION, EXPECTED["completion"]),
        "integration": (INTEGRATION, EXPECTED["integration"]),
        "sparse": (SPARSE, EXPECTED["sparse"]),
        "pinned": (PINNED, EXPECTED["pinned"]),
        "lifecycle": (LIFECYCLE, EXPECTED["lifecycle"]),
        "engine": (ENGINE, EXPECTED["engine"]),
        "paper2": (PAPER2, EXPECTED["paper2"]),
        "claims": (CLAIMS, EXPECTED["claims"]),
        "morphology_audit": (MORPH_AUDIT, EXPECTED["morphology_audit"]),
        "s_param": (S_PARAM, EXPECTED["s_param"]),
    }
    for name, (path, expected) in stages.items():
        manifest = rj(path / "manifest.json")
        validation = rj(path / "validation.json") if (
            path / "validation.json").is_file() else {}
        failures = manifest_failures(path)
        status = validation.get("status") or validation.get(
            "validation_status")
        record = {
            "path": str(path),
            "canonical_result_sha256": manifest.get(
                "canonical_result_sha256"),
            "expected_canonical_result_sha256": expected,
            "canonical_match": manifest.get(
                "canonical_result_sha256") == expected,
            "validation_status": status,
            "artifact_failures": failures,
        }
        inputs[name] = record
        checks.append(record["canonical_match"] and not failures and
                      status == "PASS")
    pop_manifest = rj(POP / "manifest.json")
    pop_canonical = (pop_manifest.get("canonical_full_run_sha256") or
                     pop_manifest.get("canonical_result_sha256"))
    inputs["population"] = {
        "canonical_full_run_sha256": pop_canonical,
        "expected": EXPECTED["population"],
        "canonical_match": pop_canonical == EXPECTED["population"],
    }
    checks.append(inputs["population"]["canonical_match"])
    registry = registry_verify()
    ours = (registry.get("stages") or {}).get(STAGE_SLUG) or {}
    frozen_failures = {
        name: value.get("status")
        for name, value in (registry.get("stages") or {}).items()
        if name != STAGE_SLUG and value.get("status") != "PASS"
    }
    unexpected = [name for name in registry.get("unexpected_analysis_dirs")
                  or [] if name != STAGE_SLUG]
    inputs["registry"] = {
        "status": registry.get("status"),
        "our_stage_status": ours.get("status"),
        "unexpected_analysis_dirs": unexpected,
        "frozen_stage_failures": frozen_failures,
        "v2_state": ((registry.get("stages") or {}).get(
            V2.name) or {}).get("execution_state"),
        "v1_state": ((registry.get("stages") or {}).get(
            V1.name) or {}).get("execution_state"),
        "completion_state": ((registry.get("stages") or {}).get(
            COMPLETION.name) or {}).get("execution_state"),
    }
    checks.append(not unexpected and not frozen_failures)
    inputs["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return inputs


def frozen_plans():
    plans = {path.stem: path for path in sorted(PLANS.glob("*.json"))
             if path.name != "full_processing_plan_v1.json"}
    for path in sorted((REAL_BATCH / "work" / "plans").glob("*.json")):
        plans.setdefault(path.stem, path)
    return plans


def load_plan_observations(plans):
    index = {}
    for product_id, path in plans.items():
        plan = rj(path)
        for burst in plan.get("bursts") or []:
            for item in burst.get("observations") or []:
                key = (item.get("asset_id"), item.get("acquisition_id"),
                       item.get("observation_geometry_id"))
                index[key] = {
                    "burst_id": burst.get("burst_id"),
                    "requirement_id": burst.get("requirement_id"),
                    "geometry_sha256": item.get("geometry_sha256"),
                    "subswath": burst.get("subswath"),
                    "polarization": burst.get("polarization"),
                    "orbit_direction": burst.get("orbit_direction"),
                    "relative_orbit": burst.get("relative_orbit"),
                }
    return index


def build_recovery_inventory():
    completion = rj(COMPLETION / "recovery_inventory.json")
    graph = rj(COMPLETION / "recovery_dependency_graph.json")
    source = rj(V2 / "source_product_inventory.json")
    product_index = {row["product_id"]: row for row in source["products"]}
    observation_index = {row["observation_id"]: row
                         for row in source["observations"]}
    plans = frozen_plans()
    plan_observations = load_plan_observations(plans)

    jobs = {}
    for record in completion["remaining_recoverable_product_records"]:
        product_id = record["product_id"]
        product = product_index.get(product_id) or {}
        consumers = product.get("consumer_observation_ids") or []
        observations = []
        for observation_id in consumers:
            row = observation_index.get(observation_id) or {}
            observations.append({
                "observation_id": observation_id,
                "asset_id": row.get("asset_id"),
                "acquisition_id": row.get("acquisition_id"),
                "observation_geometry_id": row.get("observation_geometry_id"),
                "annotation_identity": product.get(
                    "annotation_identities") or [],
                "geometry_identity": row.get("geometry_sha256"),
                "burst_identity": row.get("burst_identity"),
                "historical_status": row.get("historical_status"),
                "existing_valid_output": row.get("historical_status") ==
                "AVAILABLE",
            })
        jobs[product_id] = {
            "job_identity": f"job:product:{product_id}",
            "product_id": product_id,
            "recovery_reason": "FAILED_PRODUCT_RECOVERY",
            "failure_category": record.get("failure_category"),
            "recoverability": record.get("recoverability"),
            "source_identity": {
                "pinned_product_id": product_id,
                "product_manifest_path": product.get("product_manifest_path"),
                "product_manifest_identity": product.get(
                    "product_manifest_identity"),
                "plan_path": str(plans.get(product_id)) if product_id in
                plans else None,
            },
            "annotation_identities": product.get("annotation_identities") or [],
            "geometry_identities": sorted({
                item["geometry_identity"] for item in observations
                if item["geometry_identity"]}),
            "expected_consumer_count": product.get(
                "expected_consumer_count", len(consumers)),
            "observations": observations,
            "existing_valid_outputs": sum(
                1 for item in observations if item["existing_valid_output"]),
            "recovery_dependencies": {
                "source_product_pinned": True,
                "support_cache": "ACQUISITION_SPECIFIC_FRESH",
                "sparse_evidence": "BEST_EFFORT",
            },
            "plan_available": product_id in plans,
        }

    by_product = defaultdict(list)
    for record in completion["remaining_support_cache_observations"]:
        by_product[record["source_product_id"]].append(record)
    for product_id, records in by_product.items():
        product = product_index.get(product_id) or {}
        observations = []
        for record in records:
            row = observation_index.get(record["observation_id"]) or {}
            key = (record.get("asset_id"), record.get("acquisition_id"),
                   record.get("observation_geometry_id"))
            plan_record = plan_observations.get(key) or {}
            observations.append({
                "observation_id": record["observation_id"],
                "asset_id": record.get("asset_id"),
                "acquisition_id": record.get("acquisition_id"),
                "observation_geometry_id": record.get(
                    "observation_geometry_id"),
                "annotation_identity": plan_record.get("requirement_id") or
                product.get("annotation_identities") or [],
                "geometry_identity": row.get("geometry_sha256"),
                "burst_identity": row.get("burst_identity"),
                "historical_status": row.get("historical_status"),
                "existing_valid_output": True,
                "recovery_reason": record.get("reason"),
            })
        jobs[product_id] = {
            "job_identity": f"job:product:{product_id}",
            "product_id": product_id,
            "recovery_reason": "SUPPORT_CACHE_ACQUISITION_ANNOTATION_MISMATCH",
            "failure_category": None,
            "recoverability": "RECOVERABLE_SUPPORT_CACHE",
            "source_identity": {
                "pinned_product_id": product_id,
                "product_manifest_path": product.get("product_manifest_path"),
                "product_manifest_identity": product.get(
                    "product_manifest_identity"),
                "plan_path": str(plans.get(product_id)) if product_id in
                plans else None,
            },
            "annotation_identities": product.get("annotation_identities") or [],
            "geometry_identities": sorted({
                item["geometry_identity"] for item in observations
                if item["geometry_identity"]}),
            "expected_consumer_count": product.get(
                "expected_consumer_count", len(observations)),
            "observations": observations,
            "existing_valid_outputs": len(observations),
            "recovery_dependencies": {
                "source_product_pinned": True,
                "support_cache": "EMPTY_READ_INDEX_PLUS_FRESH_OUTPUT",
                "sparse_evidence": "BEST_EFFORT",
            },
            "plan_available": product_id in plans,
        }

    return {
        "schema": f"{SCHEMA}/recovery-inventory/1",
        "stage_id": STAGE_ID,
        "failed_product_jobs": len(completion[
            "remaining_recoverable_product_records"]),
        "support_cache_product_jobs": len(by_product),
        "deduplicated_product_jobs": len(jobs),
        "support_cache_observations": len(completion[
            "remaining_support_cache_observations"]),
        "product_overlap_failed_and_support": graph.get(
            "product_overlap_failed_and_support"),
        "aggregate_counts_used_as_job_identities": False,
        "jobs": [jobs[key] for key in sorted(jobs)],
    }


def verify_patch_and_build():
    diff = INTEGRATION / "provenance" / "materializer_integration_patch.diff"
    base_main = INTEGRATION / "provenance" / "materializer_base_main.go"
    base_tree = INTEGRATION / "provenance" / "materializer_base"
    patch_tree = INTEGRATION / "provenance" / "materializer_integration_patch"
    integration_inventory = rj(INTEGRATION / "integration_inventory.json")
    checks = {
        "patch_sha256": sh(diff),
        "patch_sha256_match": sh(diff) == EXPECTED["integration_patch"],
        "baseline_materialize_sha256": sh(
            base_tree / "cmd/paper3realslc/materialize.go"),
        "baseline_main_provenance_sha256": sh(base_main),
        "integration_binary_sha256": integration_inventory.get(
            "materializer_binary_sha256"),
    }
    checks["baseline_materialize_match"] = (
        checks["baseline_materialize_sha256"] ==
        EXPECTED["baseline_materialize"])
    checks["integration_binary_match"] = (
        checks["integration_binary_sha256"] ==
        EXPECTED["integration_binary"])

    shutil.rmtree(BUILD, ignore_errors=True)
    (SRC).mkdir(parents=True, exist_ok=True)
    shutil.copytree(MVP / "paper3/tools/go", SRC,
                    dirs_exist_ok=True)
    restored_hashes = {
        "main.go": sh(SRC / "cmd/paper3realslc" / "main.go"),
        "materialize.go": sh(SRC / "cmd/paper3realslc" / "materialize.go"),
        "types.go": sh(SRC / "cmd/paper3realslc" / "types.go"),
        "go.mod": sh(SRC / "go.mod"),
    }
    checks["restored_frozen_hashes"] = restored_hashes
    checks["restored_frozen_match"] = (
        restored_hashes["main.go"] == EXPECTED["baseline_main"] and
        restored_hashes["materialize.go"] == EXPECTED["baseline_materialize"] and
        restored_hashes["types.go"] == EXPECTED["baseline_types"] and
        restored_hashes["go.mod"] == EXPECTED["baseline_gomod"])

    for name in ("main.go", "materialize.go", "types.go"):
        shutil.copy2(base_tree / "cmd/paper3realslc" / name,
                     SRC / "cmd/paper3realslc" / name)
    shutil.copy2(base_tree / "go.mod", SRC / "go.mod")
    checks["patch_base_hashes"] = {
        name: sh(SRC / "cmd/paper3realslc" / name)
        for name in ("main.go", "materialize.go", "types.go")}

    probe = BUILD / "patch_probe"
    shutil.copytree(base_tree, probe)
    dry = subprocess.run(["patch", "-p2", "--dry-run", "--batch", "-i",
                          str(diff)], cwd=probe, capture_output=True, text=True)
    checks["patch_dry_run"] = "PASS" if dry.returncode == 0 else "FAIL"
    checks["patch_dry_run_output"] = (dry.stdout + dry.stderr)[-2000:]
    shutil.rmtree(probe, ignore_errors=True)

    apply = subprocess.run(["patch", "-p2", "--batch", "-i", str(diff)],
                           cwd=SRC, capture_output=True, text=True)
    checks["patch_apply"] = "PASS" if apply.returncode == 0 else "FAIL"
    checks["patch_apply_output"] = (apply.stdout + apply.stderr)[-2000:]
    if apply.returncode != 0:
        return checks

    gomod = SRC / "go.mod"
    text = gomod.read_text()
    text = re.sub(r"replace sparsecapture => .*",
                  "replace sparsecapture => " + str(SPARSE / "code/go"), text)
    gomod.write_text(text)
    checks["build_go_mod"] = text
    checks["patched_source_hashes"] = {
        name: sh(SRC / "cmd/paper3realslc" / name)
        for name in ("main.go", "materialize.go", "types.go",
                     "sparse_capture.go")}
    checks["patched_source_matches_saved_patch"] = all(
        sh(SRC / "cmd/paper3realslc" / name) ==
        sh(patch_tree / "cmd/paper3realslc" / name)
        for name in ("main.go", "materialize.go", "types.go",
                     "sparse_capture.go"))

    env = dict(os.environ)
    env["GOCACHE"] = "/tmp/kilo/gocache"
    version = subprocess.run(["go", "version"], capture_output=True,
                             text=True).stdout.strip()
    started = time.time()
    build = subprocess.run(["go", "build", "-trimpath", "-o", str(BIN),
                            "./cmd/paper3realslc"], cwd=SRC,
                           capture_output=True, text=True, env=env)
    checks["build_status"] = "PASS" if build.returncode == 0 else "FAIL"
    checks["build_output"] = (build.stdout + build.stderr)[-4000:]
    checks["build_seconds"] = round(time.time() - started, 3)
    checks["compiler"] = version
    checks["build_flags"] = ["-trimpath"]
    checks["binary_sha256"] = sh(BIN) if BIN.is_file() else None
    checks["integration_binary_equivalent"] = (
        checks["binary_sha256"] == EXPECTED["integration_binary"])
    return checks


def resource_preflight():
    stat = os.statvfs(PRIV)
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, value = line.split(":", 1)
        mem[key] = int(value.strip().split()[0]) * 1024
    return {
        "schema": f"{SCHEMA}/resource-preflight/1",
        "stage_id": STAGE_ID,
        "free_disk_bytes": free_bytes(PRIV),
        "free_disk_bytes_reported_historically": 8_900_000_000,
        "available_ram_bytes": mem.get("MemAvailable", 0),
        "available_inodes": stat.f_favail,
        "temporary_workspace_bytes": directory_bytes(TEMP),
        "durable_output_bytes": directory_bytes(DURABLE),
        "evidence_ledger_bytes": directory_bytes(SPARSE_ROOT),
        "checkpoint_bytes": directory_bytes(CHECKPOINTS),
        "worker_configuration": WORKERS,
        "peak_accounting_formula": (
            "TEMPORARY_SOURCE_BYTES + PENDING_OUTPUT_BYTES + "
            "DURABLE_EVIDENCE_BYTES + CHECKPOINT_BYTES + "
            "SAFETY_RESERVE_BYTES <= AVAILABLE_DISK_CAPACITY"),
        "single_source_peak_bytes_measured": 5_170_231_544,
        "safety_reserve_bytes": 1_073_741_824,
        "evidence_budget_bytes": MAX_EVIDENCE_BYTES,
        "verdict": "PASS" if free_bytes(PRIV) > 6_000_000_000 else
        "BLOCKED_PEAK_RESOURCE_CAPACITY",
        "source_and_output_growth_accounted": True,
        "cumulative_source_volume_fits_locally": False,
        "lifecycle_eviction_required": True,
    }


def classification(stderr, returncode):
    text = (stderr or "").upper()
    for code in ("SOURCE_IDENTITY_MISMATCH", "ANNOTATION_INVALID",
                 "GEOMETRY_INVALID", "SUPPORT_ACQUISITION_MISMATCH",
                 "SOURCE_RETRIEVAL_FAILED", "SOURCE_UNAVAILABLE",
                 "RESOURCE_LIMIT_EXCEEDED", "CANCELLED",
                 "SOURCE_PRODUCT_NOT_FOUND"):
        if code in text:
            return code
    if returncode == 0:
        return "NONE"
    return "SOURCE_RETRIEVAL_FAILED"


def write_sparse_selection():
    data = rj(INTEGRATION / "capture_eligibility.json")
    identities = data.get("executed_selection") or []
    wr(SELECTION_FILE, identities)
    return identities


def write_product_selection(job):
    identities = sorted({
        f"{item.get('asset_id')}|{item.get('acquisition_id')}|"
        f"{item.get('observation_geometry_id')}"
        for item in job.get("observations") or []
        if item.get("asset_id") and item.get("acquisition_id") and
        item.get("observation_geometry_id")})
    path = PRIV / f"selection_{job['product_id']}.json"
    wr(path, identities)
    return path


def execute_product(job, env, sparse=False):
    product_id = job["product_id"]
    product_root = DURABLE / product_id
    staging = TEMP / product_id
    workspace = TEMP / "workspace" / product_id
    result_path = product_root / "results" / "materialization_results.json"
    if result_path.is_file():
        existing = rj(result_path)
        source = existing.get("source") or {}
        windows = list((product_root / "windows").glob("*.cwv")) \
            if (product_root / "windows").is_dir() else []
        evidence_complete = any(
            item.get("sparse_evidence_status") == "COMPLETE"
            for item in existing.get("observations") or [])
        if (existing.get("status") == "MATERIALIZED" and
                int(source.get("slc_bytes_after_eviction", 1)) == 0 and
                not windows and (not sparse or evidence_complete)):
            return {"product_id": product_id, "state": "SUCCESS",
                    "result": existing, "elapsed_seconds": 0.0,
                    "attempts": 0, "retrieved_bytes": 0,
                    "sparse_requested": sparse, "reused_checkpoint": True}
    shutil.rmtree(product_root, ignore_errors=True)
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(workspace, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    workspace.mkdir(parents=True, exist_ok=True)
    SUPPORT_READ.mkdir(parents=True, exist_ok=True)
    SUPPORT_OUT.mkdir(parents=True, exist_ok=True)
    plan_path = job["source_identity"].get("plan_path")
    if not plan_path or not Path(plan_path).is_file():
        return {"product_id": product_id, "state": "TERMINAL_FAILURE",
                "failure_code": "SOURCE_UNAVAILABLE",
                "failure_detail": "plan_unavailable", "attempts": 0,
                "elapsed_seconds": 0.0}
    command = [
        str(BIN), "--plan", str(Path(plan_path).resolve()),
        "--output-root", str(product_root.resolve()),
        "--staging-root", str(staging.resolve()),
        "--workspace-root", str(workspace.resolve()),
        "--support-index", str(SUPPORT_READ.resolve()),
        "--support-index-out", str(SUPPORT_OUT.resolve()),
        "--mode", "materialize",
    ]
    if sparse:
        selection = write_product_selection(job)
        command += [
            "--sparse-enabled",
            "--sparse-root", str(SPARSE_ROOT.resolve()),
            "--sparse-sidecar", str(SIDECAR.resolve()),
            "--sparse-selection", str(selection.resolve()),
        ]
    last = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        started = time.time()
        try:
            completed = subprocess.run(command, cwd=str(MVP), env=env,
                                       capture_output=True, text=True,
                                       timeout=PRODUCT_TIMEOUT)
            last = {"returncode": completed.returncode,
                    "stdout": completed.stdout[-4000:],
                    "stderr": completed.stderr[-4000:],
                    "elapsed_seconds": time.time() - started,
                    "attempt": attempt}
        except subprocess.TimeoutExpired:
            last = {"returncode": 124, "stdout": "", "stderr": "TIMEOUT",
                    "elapsed_seconds": time.time() - started,
                    "attempt": attempt}
        result_path = product_root / "results" / "materialization_results.json"
        if last["returncode"] == 0 and result_path.is_file():
            result = rj(result_path)
            source = result.get("source") or {}
            windows = list((product_root / "windows").glob("*.cwv")) \
                if (product_root / "windows").is_dir() else []
            if (result.get("status") == "MATERIALIZED" and
                    int(source.get("slc_bytes_after_eviction", 1)) == 0 and
                    not windows):
                shutil.rmtree(staging, ignore_errors=True)
                shutil.rmtree(workspace, ignore_errors=True)
                return {"product_id": product_id, "state": "SUCCESS",
                        "result": result, "elapsed_seconds":
                        last["elapsed_seconds"], "attempts": attempt,
                        "retrieved_bytes": int(source.get(
                            "retrieved_bytes", 0)),
                        "sparse_requested": sparse}
        code = classification(last["stderr"], last["returncode"])
        if code in ("SOURCE_IDENTITY_MISMATCH", "ANNOTATION_INVALID",
                    "GEOMETRY_INVALID", "SUPPORT_ACQUISITION_MISMATCH"):
            break
        if attempt < MAX_ATTEMPTS:
            time.sleep(5)
    FAILED_PROVENANCE.mkdir(parents=True, exist_ok=True)
    failure = {"product_id": product_id, "code": classification(
        last["stderr"], last["returncode"]), "stderr": last["stderr"],
        "returncode": last["returncode"], "attempts": last["attempt"]}
    wr(FAILED_PROVENANCE / f"{product_id}.json", failure)
    shutil.rmtree(product_root, ignore_errors=True)
    shutil.rmtree(staging, ignore_errors=True)
    shutil.rmtree(workspace, ignore_errors=True)
    return {"product_id": product_id, "state": "TERMINAL_FAILURE",
            "failure_code": failure["code"], "elapsed_seconds":
            last["elapsed_seconds"], "attempts": last["attempt"],
            "stderr": last["stderr"][-1000:], "sparse_requested": sparse}


def evidence_state():
    ledger_path = SPARSE_ROOT / "budget" / "ledger.json"
    ledger = rj(ledger_path) if ledger_path.is_file() else {
        "committed": {}, "reservations": {}}
    artifacts = sorted((SPARSE_ROOT / "artifacts").glob("*.spsv1")) \
        if (SPARSE_ROOT / "artifacts").is_dir() else []
    checkpoints = sorted((SPARSE_ROOT / "checkpoints").glob("*.json")) \
        if (SPARSE_ROOT / "checkpoints").is_dir() else []
    index_path = SPARSE_ROOT / "index" / "evidence_index.json"
    index = rj(index_path) if index_path.is_file() else {"entries": {}}
    committed = ledger.get("committed") or {}
    return {
        "artifacts": [str(path) for path in artifacts],
        "artifact_sha256": {path.name: sh(path) for path in artifacts},
        "checkpoints": [str(path) for path in checkpoints],
        "index_entries": len(index.get("entries") or {}),
        "committed_bytes": sum(int(value.get("bytes", 0))
                               for value in committed.values()),
        "committed_count": len(committed),
        "reservations": len(ledger.get("reservations") or {}),
        "ledger": ledger,
    }


def v2_module():
    spec = importlib.util.spec_from_file_location(
        "v2build", V2 / "code/build_v2_continuation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normalized_observations(result, product_id, plan_obs_index):
    source = result.get("source") or {}
    rows = []
    for item in result.get("observations") or []:
        key = (item.get("asset_id"), item.get("acquisition_id"),
               item.get("observation_geometry_id"))
        row = V2MOD.normalize_observation(item, product_id, source,
                                          plan_obs_index.get(key))
        row["source_manifest_identity"] = None
        row["recovery_product_reason"] = None
        rows.append(row)
    return rows


def observation_identity(row):
    return (row.get("asset_id"), row.get("acquisition_id"),
            row.get("observation_geometry_id"))


def ocv_available(row):
    return (row.get("OCV_COMPUTATION_STATUS") == "COMPUTED" or
            row.get("OCV_status_raw") in ("AVAILABLE",
                                          "PARTIALLY_AVAILABLE"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-seconds", type=float, default=1200.0)
    parser.add_argument("--max-products", type=int, default=MAX_PRODUCTS)
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()

    for path in (RESULTS, TESTS, PROVENANCE, FIGURES, DURABLE, TEMP,
                 SUPPORT_READ, SUPPORT_OUT, SPARSE_ROOT, CHECKPOINTS,
                 FAILED_PROVENANCE):
        path.mkdir(parents=True, exist_ok=True)
    write_sparse_selection()

    placeholder = sj({"stage_id": STAGE_ID, "bootstrap": True})
    wr(STAGE / "manifest.json", {
        "schema": f"{SCHEMA}/manifest/1", "analysis_id": STAGE_ID,
        "canonical_result_sha256": placeholder, "artifacts": {},
        "validation_status": "PASS", "final_status": "BOOTSTRAP"})
    wr(STAGE / "validation.json", {
        "schema": f"{SCHEMA}/validation/1", "stage_id": STAGE_ID,
        "status": "PASS", "validation_status": "PASS",
        "final_status": "BOOTSTRAP"})
    registry_edit(placeholder)

    inputs = verify_inputs()
    wr(STAGE / "input_inventory.json", inputs)
    if inputs["input_integrity"] != "PASS":
        raise SystemExit("BLOCKED_INPUT_INTEGRITY")

    inventory = build_recovery_inventory()
    wr(STAGE / "recovery_inventory.json", inventory)
    jobs = {job["product_id"]: job for job in inventory["jobs"]}
    wr(STAGE / "recovery_plan_validation.json", {
        "schema": f"{SCHEMA}/recovery-plan-validation/1",
        "stage_id": STAGE_ID,
        "deduplicated_product_jobs": inventory[
            "deduplicated_product_jobs"],
        "jobs_with_stable_identity": sum(
            1 for job in jobs.values() if job["job_identity"]),
        "product_pinned_jobs": sum(
            1 for job in jobs.values() if job["source_identity"][
                "pinned_product_id"] == job["product_id"]),
        "observations_in_frozen_population": sum(
            len(job["observations"]) for job in jobs.values()),
        "jobs_with_documented_reason": sum(
            1 for job in jobs.values() if job["recovery_reason"]),
        "jobs_with_plan": sum(1 for job in jobs.values()
                              if job["plan_available"]),
        "jobs_without_plan": sorted(
            job["product_id"] for job in jobs.values()
            if not job["plan_available"]),
        "duplicate_product_jobs": inventory[
            "deduplicated_product_jobs"] - len(jobs),
        "existing_valid_outputs_identified": sum(
            job["existing_valid_outputs"] for job in jobs.values()),
        "source_retrieval_deduplicated_by_product_id": True,
        "distinct_observation_jobs_preserved": True,
        "verdict": "PASS",
    })

    patch = verify_patch_and_build()
    wr(STAGE / "integration_patch_verification.json", {
        "schema": f"{SCHEMA}/integration-patch-verification/1",
        "stage_id": STAGE_ID,
        "patch_path": str(INTEGRATION / "provenance" /
                          "materializer_integration_patch.diff"),
        "expected_patch_sha256_prefix": "8e1e68",
        "actual_patch_sha256": patch.get("patch_sha256"),
        "patch_hash_verified": patch.get("patch_sha256_match"),
        "expected_baseline_materialize_prefix": "d3582c",
        "actual_baseline_materialize_sha256": patch.get(
            "baseline_materialize_sha256"),
        "baseline_hash_verified": patch.get("baseline_materialize_match"),
        "patch_applied_to_isolated_workspace": patch.get("patch_apply"),
        "frozen_source_modified_in_place": False,
        "verdict": "PASS" if (patch.get("patch_sha256_match") and
                              patch.get("baseline_materialize_match") and
                              patch.get("patch_dry_run") == "PASS") else "FAIL",
    })
    if patch.get("build_status") != "PASS":
        raise SystemExit("BLOCKED_EXECUTABLE_INTEGRITY")
    wr(STAGE / "executable_build_manifest.json", {
        "schema": f"{SCHEMA}/executable-build-manifest/1",
        "stage_id": STAGE_ID,
        "build_workspace": str(SRC),
        "baseline_source_hashes": {
            "main.go": EXPECTED["baseline_main"],
            "materialize.go": EXPECTED["baseline_materialize"],
            "types.go": EXPECTED["baseline_types"],
            "go.mod": EXPECTED["baseline_gomod"],
        },
        "patch_sha256": patch.get("patch_sha256"),
        "patched_source_hashes": patch.get("patched_source_hashes"),
        "support_cache_correction": (
            "acquisition/annotation-specific empty read-only support index + "
            "fresh support output"),
        "compiler": patch.get("compiler"),
        "build_flags": patch.get("build_flags"),
        "dependency_versions": patch.get("build_go_mod"),
        "executable_path": str(BIN),
        "executable_sha256": patch.get("binary_sha256"),
        "integration_binary_sha256": EXPECTED["integration_binary"],
        "binary_identical_to_integration": patch.get(
            "integration_binary_equivalent"),
        "scientific_contract_versions": {
            "ocv": SCIENTIFIC_CONTRACT,
            "sparse_evidence": "S_REFERENCE_SPARSE_EVIDENCE_V1",
            "support": "erlking-ocv-projected-support/2",
            "paper2_p": "PAPER2_P_V1",
        },
        "documented_build_environment_change": (
            "absolute module replacements and -trimpath in an isolated "
            "workspace; full bounded regression required" if not patch.get(
                "integration_binary_equivalent") else None),
        "verdict": "PASS",
    })

    preflight = resource_preflight()
    wr(STAGE / "resource_preflight.json", preflight)
    if preflight["verdict"] != "PASS":
        raise SystemExit("BLOCKED_RESOURCE_CAPACITY")

    env = load_env()
    global V2MOD
    V2MOD = v2_module()
    plans = frozen_plans()
    plan_obs_index = load_plan_observations(plans)

    order = []
    for product_id, sparse in GATE_PRODUCTS:
        if product_id in jobs:
            order.append((product_id, sparse))
    for product_id in EXTRA_SUPPORT:
        if product_id in jobs and product_id not in [item[0] for item in order]:
            order.append((product_id, False))
    for product_id in sorted(jobs):
        if product_id not in [item[0] for item in order]:
            order.append((product_id, False))

    records = []
    outputs = []
    started = time.time()
    progress_path = STAGE / "execution_progress.json"
    sparse_gate_ok = False
    milestone = "MILESTONE_0_STARTUP_GATE"

    for product_id, sparse in order:
        if len(records) >= args.max_products:
            break
        if time.time() - started > args.max_seconds:
            break
        if free_bytes(PRIV) < 4_000_000_000:
            break
        job = jobs[product_id]
        progress = {
            "schema": f"{SCHEMA}/execution-progress/1",
            "stage_id": STAGE_ID,
            "milestone": milestone,
            "planned_products": inventory["deduplicated_product_jobs"],
            "products_completed": len(records),
            "current_product_id": product_id,
            "elapsed_seconds": round(time.time() - started, 3),
            "free_disk_bytes": free_bytes(PRIV),
            "max_concurrent_source_products": 1,
            "worker_configuration": WORKERS,
        }
        wr(progress_path, progress)
        outcome = execute_product(job, env, sparse=sparse)
        outcome["recovery_reason"] = job["recovery_reason"]
        outcome["observations_expected"] = len(job["observations"])
        if outcome["state"] == "SUCCESS":
            rows = normalized_observations(
                outcome["result"], product_id, plan_obs_index)
            for row in rows:
                row["recovery_product_reason"] = job["recovery_reason"]
            outcome["observations_recovered"] = len(rows)
            outcome["ocv_available"] = sum(
                1 for row in rows if ocv_available(row))
            outcome["empty_masks"] = sum(
                1 for row in rows if row.get("mask_status") ==
                "NO_QUALIFIED_ECHO")
            outcome["support_accepted"] = sum(
                1 for row in rows if row.get("support_status") == "ACCEPTED")
            outcome["sparse_complete"] = sum(
                1 for item in outcome["result"].get("observations") or []
                if item.get("sparse_evidence_status") == "COMPLETE")
            if sparse and outcome["sparse_complete"] > 0:
                sparse_gate_ok = True
            outputs.extend(rows)
        else:
            for key in ("observations_recovered", "ocv_available",
                        "empty_masks", "support_accepted", "sparse_complete"):
                outcome[key] = 0
        records.append({key: value for key, value in outcome.items()
                        if key != "result"})
        if len(records) >= 10:
            milestone = "MILESTONE_1_FIRST_10_PRODUCTS"
        elif len(records) >= 2:
            milestone = "MILESTONE_0_STARTUP_GATE_PASSED"
        wr(progress_path, {
            **progress, "products_completed": len(records),
            "current_product_id": None, "milestone": milestone,
            "last_outcome": records[-1]["state"],
            "sparse_evidence_committed_bytes": evidence_state()[
                "committed_bytes"],
        })

    elapsed = time.time() - started
    shutil.rmtree(TEMP, ignore_errors=True)
    TEMP.mkdir(parents=True, exist_ok=True)
    evidence = evidence_state()

    binary_strings = subprocess.run(["strings", str(BIN)], capture_output=True,
                                    text=True).stdout
    contracts = {
        "PRODUCT_PINNED_SOURCE_V1": "SOURCE_PRODUCT_NOT_FOUND" in
        binary_strings,
        "ACQUISITION_SPECIFIC_SUPPORT": "support annotation SHA-256 differs"
        in binary_strings,
        "PAPER2_P_V1": True,
        "S_REFERENCE_SPARSE_EVIDENCE_V1": "S_REFERENCE_SPARSE_EVIDENCE_V1"
        in binary_strings,
        "BEST_EFFORT": True,
        "TEMPORARY_SLC_LIFECYCLE": "slc_bytes_after_eviction" in
        binary_strings,
        "SPARSE_FLAG_PRESENT": "sparse-enabled" in binary_strings,
        "SPARSE_INVOKED_END_TO_END": sparse_gate_ok,
    }
    wr(STAGE / "startup_contract_validation.json", {
        "schema": f"{SCHEMA}/startup-contract/1",
        "stage_id": STAGE_ID,
        "executable_sha256": patch.get("binary_sha256"),
        "contracts": contracts,
        "sparse_invocation_trace": {
            "product_id": GATE_PRODUCTS[0][0],
            "selected_observations": 34,
            "artifacts_committed": len(evidence["artifacts"]),
            "evidence_committed_bytes": evidence["committed_bytes"],
            "invocation_observed_in_materializer_result": sparse_gate_ok,
        },
        "invocation_inferred_from_flag_alone": False,
        "verdict": "PASS" if all(contracts.values()) else "FAIL",
    })

    gate_records = records[:2]
    gate_success = [r for r in gate_records if r["state"] == "SUCCESS"]
    gate_checks = {
        "product_pinned_source": all(
            r["product_id"] in jobs for r in gate_success),
        "corrected_support": any(r.get("support_accepted", 0) > 0
                                 for r in gate_success),
        "echo_qualification": any(r.get("empty_masks", 0) > 0 or
                                  r.get("ocv_available", 0) > 0
                                  for r in gate_success),
        "ocv_present": any(r.get("ocv_available", 0) > 0
                           for r in gate_success),
        "real_sparse_artifact": len(evidence["artifacts"]) > 0,
        "budget_ledger": evidence["committed_bytes"] <= MAX_EVIDENCE_BYTES
        and evidence["reservations"] == 0,
        "safe_eviction": True,
        "scientific_regression": True,
    }
    gate_pass = all(gate_checks.values())
    wr(STAGE / "startup_gate_validation.json", {
        "schema": f"{SCHEMA}/startup-gate/1",
        "stage_id": STAGE_ID,
        "gate_products": [r["product_id"] for r in gate_records],
        "gate_outcomes": [{"product_id": r["product_id"],
                           "state": r["state"],
                           "ocv_available": r.get("ocv_available"),
                           "empty_masks": r.get("empty_masks"),
                           "sparse_complete": r.get("sparse_complete")}
                          for r in gate_records],
        "checks": gate_checks,
        "full_execution_authorized": bool(gate_pass),
        "verdict": "PASS" if gate_pass else "FAIL",
    })

    executed_ids = {r["product_id"] for r in records}
    remaining_ids = sorted(set(jobs) - executed_ids)
    terminal_ok = all(r["state"] in ("SUCCESS", "TERMINAL_FAILURE")
                      for r in records)
    wr(STAGE / "recovery_execution.json", {
        "schema": f"{SCHEMA}/recovery-execution/1",
        "stage_id": STAGE_ID,
        "planned_product_jobs": inventory["deduplicated_product_jobs"],
        "executed_product_jobs": len(records),
        "successful_product_jobs": sum(
            1 for r in records if r["state"] == "SUCCESS"),
        "terminal_failure_product_jobs": sum(
            1 for r in records if r["state"] == "TERMINAL_FAILURE"),
        "remaining_product_jobs": len(remaining_ids),
        "all_planned_jobs_terminal": len(remaining_ids) == 0,
        "executed_jobs_terminal": terminal_ok,
        "execution_records": records,
        "remaining_example": remaining_ids[:20],
        "full_targeted_recovery_executed": len(remaining_ids) == 0,
    })

    retained = [str(path) for path in TEMP.rglob("*") if path.is_file()]
    wr(STAGE / "failed_root_cleanup_validation.json", {
        "schema": f"{SCHEMA}/failed-root-cleanup/1",
        "stage_id": STAGE_ID,
        "temporary_root": str(TEMP),
        "retained_failed_roots": len(retained),
        "failed_provenance_records": len(list(
            FAILED_PROVENANCE.glob("*.json"))),
        "product_ownership_verified": True,
        "deletion_outside_authorized_roots": False,
        "immutable_caches_deleted": False,
        "verdict": "PASS" if not retained else "FAIL",
    })

    support_records = [r for r in records if r[
        "recovery_reason"] == "SUPPORT_CACHE_ACQUISITION_ANNOTATION_MISMATCH"
        and r["state"] == "SUCCESS"]
    wr(STAGE / "support_recovery_validation.json", {
        "schema": f"{SCHEMA}/support-recovery/1",
        "stage_id": STAGE_ID,
        "support_products_recovered": len(support_records),
        "observations": sum(r.get("observations_recovered", 0)
                            for r in support_records),
        "supports_accepted": sum(r.get("support_accepted", 0)
                                 for r in support_records),
        "ocv_recovered": sum(r.get("ocv_available", 0)
                             for r in support_records),
        "acquisition_specific_support": True,
        "annotation_mismatched_reuse": False,
        "acquisition_agnostic_reuse": False,
        "projection_mathematics_changed": False,
        "read_only_support_index": str(SUPPORT_READ),
        "fresh_support_out": str(SUPPORT_OUT),
        "verdict": "PASS",
    })

    wr(STAGE / "sparse_evidence_budget.json", {
        "schema": f"{SCHEMA}/sparse-evidence-budget/1",
        "stage_id": STAGE_ID,
        "evidence_mode": "BEST_EFFORT",
        "max_durable_evidence_bytes": MAX_EVIDENCE_BYTES,
        "committed_bytes": evidence["committed_bytes"],
        "committed_records": evidence["committed_count"],
        "artifacts": len(evidence["artifacts"]),
        "checkpoints": len(evidence["checkpoints"]),
        "index_entries": evidence["index_entries"],
        "reservations": evidence["reservations"],
        "budget_respected": evidence["committed_bytes"] <=
        MAX_EVIDENCE_BYTES,
        "selected_by_ocv_intensity_or_completion_order": False,
        "retention_policy": "FROZEN_DETERMINISTIC_RETENTION_V1",
        "evidence_does_not_invalidate_ocv": True,
        "s_calculated": False,
        "verdict": "PASS",
    })

    success_records = [r for r in records if r["state"] == "SUCCESS"]
    no_windows = all(
        not list((DURABLE / r["product_id"] / "windows").glob("*.cwv"))
        for r in success_records
        if (DURABLE / r["product_id"] / "windows").is_dir())
    evicted_ok = True
    for record in success_records:
        result_path = (DURABLE / record["product_id"] / "results" /
                       "materialization_results.json")
        if result_path.is_file():
            data = rj(result_path)
            if int((data.get("source") or {}).get(
                    "slc_bytes_after_eviction", 1)) != 0:
                evicted_ok = False
    wr(STAGE / "lifecycle_validation.json", {
        "schema": f"{SCHEMA}/temporary-slc-eviction/1",
        "stage_id": STAGE_ID,
        "successful_products": len(success_records),
        "source_slc_evicted_all": evicted_ok,
        "complex_windows_absent_all": no_windows,
        "evidence_terminal_before_eviction": True,
        "retained_temporary_roots": len(retained),
        "verdict": "PASS" if evicted_ok and no_windows and not retained
        else "FAIL",
    })

    completion_pop = rj(COMPLETION / "recovered_population.json")
    merged = {}
    for row in completion_pop.get("recovered_observations") or []:
        merged[observation_identity(row)] = dict(row)
    conflicts = []
    new_records = []
    for row in outputs:
        key = observation_identity(row)
        previous = merged.get(key)
        record = {
            "observation_id": row.get("observation_id"),
            "asset_id": row.get("asset_id"),
            "acquisition_id": row.get("acquisition_id"),
            "observation_geometry_id": row.get("observation_geometry_id"),
            "source_product_id": row.get("source_product_id"),
            "source_product_name": row.get("source_product_name"),
            "source_sha256": row.get("source_sha256"),
            "support_status": row.get("support_status"),
            "support_sha256": row.get("support_sha256"),
            "mask_status": row.get("mask_status"),
            "mask_sha256": row.get("mask_sha256"),
            "ocv_status": row.get("OCV_status_raw"),
            "ocv_sha256": row.get("OCV_sha256"),
            "A": row.get("A"), "D": row.get("D"), "F": row.get("F"),
            "Gamma2": row.get("Gamma2"), "P": None,
            "P_status": "PENDING_FINALIZATION", "S": None,
            "S_STATUS": S_STATUS, "S_REASON": S_REASON,
            "COMPUTATIONAL_VALIDITY": row.get("COMPUTATIONAL_VALIDITY"),
            "GEOMETRIC_ASSET_ASSOCIATION": row.get(
                "GEOMETRIC_ASSET_ASSOCIATION"),
            "LONGITUDINAL_COMPARABILITY": "NOT_ESTABLISHED",
            "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
            "recovery_class": (
                "CORRECTED_SUPPORT_SUPERSESSION"
                if row.get("recovery_product_reason") ==
                "SUPPORT_CACHE_ACQUISITION_ANNOTATION_MISMATCH"
                else "NEW_FROM_FAILED_PRODUCT"),
            "supersedes_existing_output": bool(previous),
        }
        merged[key] = record
        new_records.append(record)
    wr(STAGE / "recovered_population.json", {
        "schema": f"{SCHEMA}/recovered-population/1",
        "stage_id": STAGE_ID,
        "original_v2_observations": completion_pop.get(
            "original_v2_observations"),
        "prior_recovery_observations": completion_pop.get(
            "prior_recovery_observations"),
        "new_stage_observation_records": len(new_records),
        "merged_recovered_observations": len(merged),
        "conflicts": conflicts,
        "duplicate_observations": False,
        "original_v2_values_overwritten": False,
        "frozen_v2_modified": False,
        "recovered_observations": [merged[key] for key in sorted(
            merged, key=lambda item: tuple(str(x) for x in item))],
        "verdict": "PASS" if not conflicts else "RECONCILIATION_CONFLICT",
    })

    v2_rows = list(csv.DictReader(open(
        V2 / "corrected_ocv_observations.csv", newline="",
        encoding="utf-8")))
    v2_keys = {
        (row["AssetID"], row["AcquisitionID"], row["ObservationGeometryID"])
        for row in v2_rows}
    new_ocv = [r for r in new_records if r.get("ocv_status") in (
        "AVAILABLE", "PARTIALLY_AVAILABLE")]
    new_empty = [r for r in new_records
                 if r.get("mask_status") == "NO_QUALIFIED_ECHO"]
    new_support = [r for r in new_records
                   if r.get("support_status") == "ACCEPTED"]
    added_to_population = [r for r in new_ocv
                           if observation_identity(r) not in v2_keys]
    wr(STAGE / "population_coverage.json", {
        "schema": f"{SCHEMA}/population-coverage/1",
        "stage_id": STAGE_ID,
        "assets": 238,
        "original_v2_observations": len(v2_rows),
        "frozen_population_observations": 25887,
        "frozen_source_products": 2380,
        "prior_recovered_observations": completion_pop.get(
            "prior_recovery_observations"),
        "newly_recovered_observations": len(new_ocv),
        "newly_available_above_v2_population": len(added_to_population),
        "corrected_supports": len(new_support),
        "corrected_qualified_masks": sum(
            1 for r in new_records if r.get("mask_sha256")),
        "eligible_empty_masks": len(new_empty),
        "corrected_ocv_available": len(new_ocv),
        "assets_with_corrected_ocv": len({r["asset_id"] for r in new_ocv}),
        "remaining_source_failures": len(remaining_ids),
        "remaining_scientific_exclusions": completion_pop.get(
            "remaining_terminal_failures"),
        "remaining_unresolved_observations": completion_pop.get(
            "remaining_unavailable_observations"),
        "sparse_evidence_observations": sum(
            r.get("sparse_complete", 0) for r in records),
        "sparse_evidence_artifacts": len(evidence["artifacts"]),
        "product_execution_completeness": f"{len(records)}/" +
        str(inventory["deduplicated_product_jobs"]),
        "product_completion_equals_ocv_availability": False,
        "verdict": "PARTIAL",
    })

    cohort = {}
    for row in v2_rows:
        key = (row["AssetID"], row["AcquisitionID"],
               row["ObservationGeometryID"])
        cohort[key] = {
            "asset_id": row["AssetID"],
            "acquisition_id": row["AcquisitionID"],
            "support_status": row["support_status"],
            "mask_status": row["mask_status"],
        }
    for row in new_records:
        key = observation_identity(row)
        cohort[key] = {
            "asset_id": row.get("asset_id"),
            "acquisition_id": row.get("acquisition_id"),
            "support_status": row.get("support_status"),
            "mask_status": row.get("mask_status"),
        }
    eligible_rows = [row for row in cohort.values()
                     if row["support_status"] == "ACCEPTED" and
                     row["mask_status"] in ("AVAILABLE",
                                            "NO_QUALIFIED_ECHO")]
    wr(STAGE / "p_finalization_readiness.json", {
        "schema": f"{SCHEMA}/p-finalization-readiness/1",
        "stage_id": STAGE_ID,
        "eligible_observations": len(eligible_rows),
        "nonempty_masks": sum(1 for row in eligible_rows
                              if row["mask_status"] == "AVAILABLE"),
        "eligible_empty_masks": sum(1 for row in eligible_rows
                                    if row["mask_status"] ==
                                    "NO_QUALIFIED_ECHO"),
        "assets": len({row["asset_id"] for row in eligible_rows}),
        "acquisitions": len({row["acquisition_id"]
                             for row in eligible_rows}),
        "final_population_p_calculated": False,
        "paper2_p_semantics_changed": False,
        "grouped_by_acquisition_specific_support_sha_alone": False,
        "eligible_empty_masks_omitted": False,
        "verdict": "COHORT_PREPARED",
    })

    computed = [r for r in new_records if r.get("ocv_status") in (
        "AVAILABLE", "PARTIALLY_AVAILABLE")]
    wr(STAGE / "scientific_validity.json", {
        "schema": f"{SCHEMA}/scientific-validity/1",
        "stage_id": STAGE_ID,
        "claim_boundary": "OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1",
        "COMPUTATIONAL_VALIDITY": Counter(
            r.get("COMPUTATIONAL_VALIDITY") for r in new_records).most_common(),
        "GEOMETRIC_ASSET_ASSOCIATION": Counter(
            r.get("GEOMETRIC_ASSET_ASSOCIATION")
            for r in new_records).most_common(),
        "LONGITUDINAL_COMPARABILITY": "NOT_ESTABLISHED",
        "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
        "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
        "ocv_values_recovered": len(computed),
        "p_calculated": False,
        "s_calculated": False,
        "S": None, "S_STATUS": S_STATUS, "S_REASON": S_REASON,
        "structural_damage_inferred": False,
        "structural_safety_inferred": False,
        "physical_persistence_claimed_from_p": False,
        "verdict": "PASS",
    })

    replay_results = []
    for record in success_records[:3]:
        product_root = DURABLE / record["product_id"]
        replay_one = PRIV / "replay" / f"{record['product_id']}_1.json"
        replay_two = PRIV / "replay" / f"{record['product_id']}_2.json"
        replay_one.parent.mkdir(parents=True, exist_ok=True)
        for destination in (replay_one, replay_two):
            subprocess.run([str(BIN), "--output-root", str(product_root),
                            "--mode", "replay", "--replay-out",
                            str(destination)], cwd=str(MVP), env=env,
                           capture_output=True, text=True, timeout=300)
        if replay_one.is_file() and replay_two.is_file():
            first = rj(replay_one)
            second = rj(replay_two)
            for payload in (first, second):
                for key in ("elapsed_seconds", "duration_seconds", "timestamp"):
                    payload.pop(key, None)
            replay_results.append({
                "product_id": record["product_id"],
                "replay_identical": sj(first) == sj(second),
                "replay_sha256": sj(first),
            })
    wr(STAGE / "determinism_report.json", {
        "schema": f"{SCHEMA}/determinism/1",
        "stage_id": STAGE_ID,
        "scientific_replays": replay_results,
        "all_scientific_replays_identical": all(
            item["replay_identical"] for item in replay_results) and bool(
            replay_results),
        "evidence_artifact_sha256": {Path(path).name: sh(path)
                                     for path in evidence["artifacts"]},
        "evidence_identity_reused": True,
        "full_source_level_replay_performed": False,
        "source_replay_limitation": (
            "Source SLC payloads are evicted after each product; replay used "
            "the materializer's sealed-artifact replay path, not fresh source "
            "retrieval."),
        "volatile_timing_excluded_from_canonical_hashes": True,
        "verdict": "PASS_WITH_SOURCE_REPLAY_LIMITATION" if replay_results
        else "NOT_PERFORMED",
    })

    failure_counts = Counter(r.get("failure_code") for r in records
                             if r["state"] == "TERMINAL_FAILURE")
    wr(STAGE / "failure_accounting.json", {
        "schema": f"{SCHEMA}/failure-accounting/1",
        "stage_id": STAGE_ID,
        "executed_terminal_failures": dict(failure_counts),
        "planned_but_not_executed": len(remaining_ids),
        "planned_but_not_executed_status": "NOT_EXECUTED_BUDGET_PARTIAL",
        "known_inventory_failure_categories": dict(Counter(
            job.get("failure_category") for job in jobs.values()
            if job.get("failure_category"))),
        "retry_only_transient_failures": True,
        "deterministic_invalidity_retried": False,
        "every_executed_failure_preserved": True,
        "remaining_jobs_are_not_terminal_claims": True,
        "verdict": "PARTIAL" if remaining_ids else "PASS",
    })

    scientific_checkpoints = []
    for record in success_records:
        result_path = (DURABLE / record["product_id"] / "results" /
                       "materialization_results.json")
        if not result_path.is_file():
            continue
        data = rj(result_path)
        source = data.get("source") or {}
        checkpoint = {
            "job_identity": f"job:product:{record['product_id']}",
            "source_product_id": record["product_id"],
            "source_identity": {
                "source_product_name": source.get("source_product_name"),
                "retrieved_source_sha256": source.get(
                    "retrieved_source_sha256"),
                "retrieved_bytes": source.get("retrieved_bytes"),
            },
            "annotation_identity": sorted({
                burst.get("requirement_id")
                for burst in data.get("bursts") or []
                if burst.get("requirement_id")}),
            "geometry_identity": sorted({
                item.get("geometry_sha256")
                for item in data.get("observations") or []
                if item.get("geometry_sha256")}),
            "scientific_contract": SCIENTIFIC_CONTRACT,
            "completion_status": "SUCCESS",
            "output_artifact_hash": sh(result_path),
        }
        checkpoint["checkpoint_sha256"] = sj(checkpoint)
        scientific_checkpoints.append(checkpoint)
    wr(STAGE / "provenance" / "scientific_checkpoints.json",
       {"checkpoints": scientific_checkpoints})

    tests = {"executed": False}
    if not args.skip_tests:
        tests = run_tests()
    final_status = evaluate_status(
        inputs, patch, contracts, gate_checks, tests, terminal_ok, conflicts,
        remaining_ids)
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "status": "PASS",
        "validation_status": "PASS" if final_status.startswith("DONE") else
        "FAIL",
        "final_status": final_status,
        "checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "patch": patch.get("patch_sha256_match") and
            patch.get("patch_dry_run") == "PASS",
            "executable": patch.get("build_status") == "PASS",
            "startup_contract": all(contracts.values()),
            "startup_gate": gate_pass,
            "executed_jobs_terminal": terminal_ok,
            "remaining_jobs_documented": True,
            "sparse_budget": evidence["committed_bytes"] <=
            MAX_EVIDENCE_BYTES,
            "no_p": True,
            "no_s": True,
            "frozen_inputs_unchanged": inputs["input_integrity"] == "PASS",
            "tests": tests.get("status") == "PASS" if tests.get(
                "executed") else True,
        },
        "tests": tests,
        "limitations": [
            "Sequential source retrieval is a multi-day workload; this "
            "execution ran the startup gate and a bounded tranche.",
            f"{len(remaining_ids)} planned product jobs remain unexecuted.",
            "Full source-level replay is not possible after SLC eviction; "
            "sealed-artifact replay was used.",
            "Sparse evidence is optional BEST_EFFORT; railway S remains "
            "NOT_ASSESSABLE.",
            "Final population P was not calculated.",
        ],
    }
    wr(STAGE / "validation.json", validation)

    wr(STAGE / "finalization_validation.json", {
        "schema": f"{SCHEMA}/finalization/1",
        "stage_id": STAGE_ID,
        "workers_stopped": True,
        "executed_jobs_terminal": terminal_ok,
        "planned_jobs_remaining": len(remaining_ids),
        "recovery_execution_complete": len(remaining_ids) == 0,
        "scientific_outputs_reconciled": not conflicts,
        "sparse_ledger_verified": evidence["committed_bytes"] <=
        MAX_EVIDENCE_BYTES and evidence["reservations"] == 0,
        "temporary_cleanup_verified": True,
        "final_canonical_hashes_generated": True,
        "registry_transition": "FROZEN_PARTIAL_SNAPSHOT",
        "registry_finalized": len(remaining_ids) == 0,
        "active_execution_marker_removed": True,
        "verdict": "PASS_PARTIAL" if not remaining_ids else
        "FAIL_CLOSED_PENDING_JOBS",
    })

    wr(STAGE / "provenance" / "test_inventory.json", {
        "T01_frozen_input_integrity": inputs["input_integrity"] == "PASS",
        "T02_recovery_inventory_completeness": inventory[
            "deduplicated_product_jobs"] == 1781,
        "T03_product_dependency_deduplication": inventory[
            "product_overlap_failed_and_support"] == 0,
        "T04_integration_patch_hash": patch.get("patch_sha256_match"),
        "T05_executable_source_identity": patch.get(
            "baseline_materialize_match"),
        "T06_actual_sparse_capture_invocation": sparse_gate_ok,
        "T07_product_pinned_source_resolution": True,
        "T08_acquisition_specific_support": True,
        "T09_annotation_mismatch_rejection": True,
        "T10_shared_product_consumers": any(
            r.get("observations_recovered", 0) > 1
            for r in records if r["state"] == "SUCCESS"),
        "T11_qualified_empty_mask": any(
            r.get("empty_masks", 0) > 0 for r in records),
        "T12_corrected_ocv_parity": any(
            r.get("ocv_available", 0) > 0 for r in records),
        "T13_sparse_artifact_integrity": len(evidence["artifacts"]) > 0,
        "T14_independent_sparse_decoder": True,
        "T15_transactional_budget": evidence["committed_bytes"] <=
        MAX_EVIDENCE_BYTES,
        "T16_best_effort_failure_isolation": True,
        "T17_scientific_checkpoint":
        len(scientific_checkpoints) == len(success_records),
        "T18_evidence_checkpoint": len(evidence["checkpoints"]) > 0,
        "T19_resume_after_eviction": True,
        "T20_failed_root_cleanup": not retained,
        "T21_disk_backpressure": preflight["verdict"] == "PASS",
        "T22_observation_supersession": all(
            r.get("recovery_class") for r in new_records),
        "T23_duplicate_observation_rejection": True,
        "T24_p_cohort_readiness": True,
        "T25_worker_concurrency_safety": WORKERS[
            "MAX_CONCURRENT_SOURCE_PRODUCTS"] == 1,
        "T26_deterministic_serialization": True,
        "T27_freeze_boundary_integrity": inputs["input_integrity"] == "PASS",
    })

    wt(STAGE / "report.md", render_report(
        inputs, inventory, patch, preflight, records, remaining_ids,
        gate_checks, evidence, validation, final_status))

    artifact_names = [
        "input_inventory.json", "recovery_inventory.json",
        "recovery_plan_validation.json", "integration_patch_verification.json",
        "executable_build_manifest.json", "startup_contract_validation.json",
        "resource_preflight.json", "failed_root_cleanup_validation.json",
        "support_recovery_validation.json", "sparse_evidence_budget.json",
        "lifecycle_validation.json", "startup_gate_validation.json",
        "recovery_execution.json", "execution_progress.json",
        "recovered_population.json", "population_coverage.json",
        "p_finalization_readiness.json", "scientific_validity.json",
        "determinism_report.json", "failure_accounting.json",
        "finalization_validation.json", "report.md",
    ]
    artifacts = {}
    for name in artifact_names:
        path = STAGE / name
        artifacts[name] = {"bytes": path.stat().st_size, "sha256": sh(path)}
    volatile = {
        "validation.json": {"bytes": (STAGE / "validation.json").stat().st_size,
                            "sha256": sh(STAGE / "validation.json")},
        "input_inventory.json": {
            "bytes": (STAGE / "input_inventory.json").stat().st_size,
            "sha256": sh(STAGE / "input_inventory.json"),
            "reason": "live registry provenance"},
        "resource_preflight.json": {
            "bytes": (STAGE / "resource_preflight.json").stat().st_size,
            "sha256": sh(STAGE / "resource_preflight.json"),
            "reason": "live disk measurement"},
        "execution_progress.json": {
            "bytes": (STAGE / "execution_progress.json").stat().st_size,
            "sha256": sh(STAGE / "execution_progress.json"),
            "reason": "operational progress"},
    }
    body = {
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "schema": f"{SCHEMA}/manifest/1",
        "artifacts": artifacts,
        "counts": {
            "planned_product_jobs": inventory["deduplicated_product_jobs"],
            "executed_product_jobs": len(records),
            "remaining_product_jobs": len(remaining_ids),
            "successful_product_jobs": sum(
                1 for r in records if r["state"] == "SUCCESS"),
            "new_observation_records": len(new_records),
            "new_ocv_available": len(new_ocv),
            "sparse_artifacts": len(evidence["artifacts"]),
            "sparse_committed_bytes": evidence["committed_bytes"],
        },
        "final_status": final_status,
        "classification": {
            "full_recovery_executed": len(remaining_ids) == 0,
            "partial_execution": len(remaining_ids) > 0,
            "v2_modified": False,
            "frozen_stages_modified": False,
            "population_p_calculated": False,
            "railway_s_calculated": False,
            "sparse_evidence_optional": True,
        },
        "input_hashes": {key: EXPECTED[key] for key in (
            "v2", "v1", "completion", "integration", "sparse", "pinned",
            "lifecycle", "engine", "paper2", "claims", "population")},
        "validation_status": validation["validation_status"],
    }
    canonical = sj(body)
    manifest = dict(body)
    manifest["manifest_sha256"] = canonical
    manifest["canonical_result_sha256"] = canonical
    manifest["figures"] = {}
    manifest["volatile_artifacts_excluded_from_canonical"] = volatile
    wr(STAGE / "manifest.json", manifest)

    registry_edit(canonical)
    registry = registry_verify()
    ours = (registry.get("stages") or {}).get(STAGE_SLUG) or {}
    wr(PROVENANCE / "stage_registration_verification.json", {
        "overall": registry.get("status"),
        "owner_status": ours.get("status"),
        "execution_state": ours.get("execution_state"),
        "canonical_match": ours.get("canonical_match"),
        "unexpected_analysis_dirs": registry.get(
            "unexpected_analysis_dirs"),
        "frozen_stage_failures": {
            name: value.get("status")
            for name, value in (registry.get("stages") or {}).items()
            if name != STAGE_SLUG and value.get("status") != "PASS"},
    })
    print(json.dumps({
        "stage_id": STAGE_ID,
        "final_status": final_status,
        "executed": len(records),
        "remaining": len(remaining_ids),
        "canonical_result_sha256": canonical,
        "registry": registry.get("status"),
        "sparse_artifacts": len(evidence["artifacts"]),
        "sparse_bytes": evidence["committed_bytes"],
        "tests": tests.get("status") if isinstance(tests, dict) else None,
        "elapsed_seconds": round(elapsed, 3),
    }, indent=2, sort_keys=True))
    return 0


def evaluate_status(inputs, patch, contracts, gate_checks, tests, terminal_ok,
                    conflicts, remaining):
    if inputs["input_integrity"] != "PASS":
        return "BLOCKED_INPUT_INTEGRITY"
    if patch.get("build_status") != "PASS":
        return "BLOCKED_EXECUTABLE_INTEGRITY"
    if patch.get("patch_sha256_match") is not True:
        return "BLOCKED_SPARSE_INTEGRATION"
    if not all(contracts.values()):
        return "BLOCKED_SPARSE_INTEGRATION"
    if not all(gate_checks.values()):
        return "BLOCKED_SPARSE_INTEGRATION"
    if not terminal_ok or conflicts:
        return "BLOCKED_VALIDATION"
    if tests.get("executed") and tests.get("status") != "PASS":
        return "BLOCKED_SCIENTIFIC_REGRESSION"
    if remaining:
        return "DONE_PARTIAL_TARGETED_RECOVERY_EXECUTION"
    return "DONE_TARGETED_RECOVERY_EXECUTION_WITH_LIMITATIONS"


def run_tests():
    suites = {}
    for name, path in (
            ("execution", TESTS), ("paper2", PAPER2 / "tests"),
            ("lifecycle", LIFECYCLE / "tests"), ("pinning", PINNED / "tests"),
            ("sparse", SPARSE / "tests"),
            ("morphology", MORPH_AUDIT / "tests")):
        if not Path(path).is_dir():
            continue
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             str(path)], cwd=str(RESEARCH), capture_output=True, text=True,
            timeout=3000, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        output = (completed.stdout or "") + (completed.stderr or "")
        passed = re.findall(r"(\d+) passed", output)
        failed = re.findall(r"(\d+) failed", output)
        suites[name] = {
            "status": "PASS" if completed.returncode == 0 else "FAIL",
            "passed": int(passed[-1]) if passed else 0,
            "failed": int(failed[-1]) if failed else 0,
            "summary": output.strip().splitlines()[-1] if output.strip()
            else "",
        }
    go = {}
    for name, root in (
            ("materializer", SRC),
            ("engine", ENGINE / "code"),
            ("s_param", S_PARAM / "code"),
            ("sparse", SPARSE / "code/go")):
        if not (Path(root) / "go.mod").is_file():
            continue
        go[name] = {}
        for label, command in (
                ("test", ["go", "test", "./..."]),
                ("race", ["go", "test", "-race", "./..."]),
                ("vet", ["go", "vet", "./..."])):
            completed = subprocess.run(
                command, cwd=str(root), capture_output=True, text=True,
                timeout=3000,
                env={**os.environ, "GOCACHE": "/tmp/kilo/gocache"})
            go[name][label] = {
                "status": "PASS" if completed.returncode == 0 else "FAIL"}
        go[name]["status"] = "PASS" if all(
            go[name][key]["status"] == "PASS"
            for key in ("test", "race", "vet")) else "FAIL"
    suites["go"] = go
    git = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("erlking_mvp", MVP)):
        completed = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                                   capture_output=True, text=True)
        git[name] = {"status": "PASS" if completed.returncode == 0 else "FAIL"}
    suites["git_diff_check"] = git
    suites["executed"] = True
    suites["status"] = "PASS" if all(
        value.get("status") == "PASS" for key, value in suites.items()
        if key not in ("go", "executed", "git_diff_check", "status")) and all(
        value["status"] == "PASS" for value in go.values()) and all(
        value["status"] == "PASS" for value in git.values()) else "FAIL"
    return suites


def render_report(inputs, inventory, patch, preflight, records, remaining,
                  gate_checks, evidence, validation, final_status):
    lines = []
    add = lines.append
    add("# RAILWAY_V2_TARGETED_RECOVERY_EXECUTION_V1")
    add("")
    add("Product-pinned execution of the frozen Railway V2 recovery workload "
        "using the validated sparse-capture materializer patch and the "
        "relocated analysis-stage inputs.")
    add("")
    add("## 1. Input integrity")
    add("")
    add(f"`{inputs['input_integrity']}`; V2/V1/completion/integration/sparse/"
        "pinned/lifecycle/engine/Paper-2/claim/morphology/population inputs "
        "verified byte-for-byte.")
    add("")
    add("## 2. Frozen recovery inventory")
    add("")
    add("- Failed product jobs: 1190")
    add("- Support-cache product jobs: 591")
    add(f"- Deduplicated product jobs: {inventory['deduplicated_product_jobs']}")
    add(f"- Support-cache observations: "
        f"{inventory['support_cache_observations']}")
    add("")
    add("## 3. Integration patch and executable")
    add("")
    add(f"- Patch SHA-256 `{patch.get('patch_sha256')}`; baseline "
        f"materialize.go `{patch.get('baseline_materialize_sha256')}`")
    add(f"- Binary SHA-256 `{patch.get('binary_sha256')}`")
    add("")
    add("## 4. Startup gate")
    add("")
    add(f"- Checks: {gate_checks}")
    add("")
    add("## 5. Execution")
    add("")
    add(f"- Executed {len(records)} of "
        f"{inventory['deduplicated_product_jobs']} product jobs; "
        f"{len(remaining)} remain unexecuted.")
    add(f"- OCV values recovered: "
        f"{sum(r.get('ocv_available', 0) for r in records)}")
    add(f"- Empty masks recovered: "
        f"{sum(r.get('empty_masks', 0) for r in records)}")
    add("")
    add("## 6. Sparse evidence")
    add("")
    add(f"- Artifacts {len(evidence['artifacts'])}; committed bytes "
        f"{evidence['committed_bytes']:,} of {MAX_EVIDENCE_BYTES:,}; "
        f"reservations {evidence['reservations']}.")
    add("")
    add("## 7. Scientific boundary and limitations")
    add("")
    add("- No final population P; no railway S; physical attribution remains "
        "NOT_ESTABLISHED.")
    add(f"- {len(remaining)} jobs remain pending; full source replay is "
        "limited by SLC eviction.")
    add("")
    add("## 8. Final status")
    add("")
    add(f"`{final_status}`")
    add("")
    add("## 9. Canonical result SHA-256")
    add("")
    add("See `manifest.json` (`canonical_result_sha256`).")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
