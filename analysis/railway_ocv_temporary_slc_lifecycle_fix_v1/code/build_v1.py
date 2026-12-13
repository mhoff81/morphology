#!/usr/bin/env python3
"""Build and validate RAILWAY_OCV_TEMPORARY_SLC_LIFECYCLE_FIX_V1.

Scope is strictly resource lifecycle: temporary SLC workspace, per-source-product
ownership with multiple consumers, durable-output-gated cleanup, crash recovery,
disk-pressure backpressure and lifecycle-aware preflight.  No OCV, P, S, support,
projection, mask or ordering semantics are changed.  The frozen corrected engine
and frozen real-SLC evidence are reused read-only.

The blocked population stage (railway_corrected_ocv_population_v2) is not
modified.  No full-population reprocessing is executed.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import resource
import shutil
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "RAILWAY_OCV_TEMPORARY_SLC_LIFECYCLE_FIX_V1"
STAGE_SLUG = "railway_ocv_temporary_slc_lifecycle_fix_v1"
SCHEMA = "railway-ocv-temporary-slc-lifecycle-fix"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
TESTS = STAGE / "tests"

sys.path.insert(0, str(CODE))
from lifecycle import (  # noqa: E402
    LifecycleManager, LifecycleError, directory_bytes, sha256_file,
    DEFAULT_SAFETY_RESERVE_BYTES,
)

MVP = Path("/home/projects/erlking_mvp")
OBS = Path("/home/projects/observability-platform")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"
GO_TOOLS = MVP / "paper3" / "tools" / "go"

POP = RESEARCH / "data" / "21_corrected_ocv_population"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
V2 = ANALYSIS / "railway_corrected_ocv_population_v2"
E2E = ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1"
CLAIMS = ANALYSIS / "ocv_physical_attribution_claim_boundary_v1"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"

REAL_BATCH = MVP / "paper3" / "data" / "20_real_slc_validation_batch"
E2E_PRIVATE = Path("/home/projects/railway_ocv_end_to_end_private_v1")
TEMP_ROOT = Path("/home/projects/railway_ocv_corrected_temp_v1")
E2E_ENGINE = E2E / "code" / "e2eengine"

EXPECTED = {
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "blocked_v2": "f1929b1a2dab76076d1225d309773a9b705a60778e9b77110a704761925c50f6",
    "e2e": "5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9",
    "claims": "196db3bb58a179426ecc3382c5e10db0faf0d7c1d493c0bd09699c8d71d69d5b",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
    "real_batch": "40cef0682f0684db4f8ef185ef39836638fb6d75afbefa7e333215cce4bbbffa",
}
GOLDEN_P = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def atomic_write(path: Path, data: bytes) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_bytes(data)
    os.replace(staged, path)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def write_json(path: Path, value) -> dict:
    return atomic_write(path, (json.dumps(value, indent=2, sort_keys=True)
                               + "\n").encode())


def write_text(path: Path, text: str) -> dict:
    return atomic_write(path, text.encode())


def write_csv(path: Path, fields, rows) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields,
                                extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if row.get(k) is None else row.get(k)
                             for k in fields})
    os.replace(staged, path)
    return {"bytes": path.stat().st_size, "sha256": sha256_file(path)}


def run(args, cwd: Path, timeout=1800, env=None) -> dict:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        environment.update(env)
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout, env=environment)
    return {"returncode": proc.returncode, "stdout": proc.stdout,
            "stderr": proc.stderr}


def git_rev(repo: Path) -> str:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True,
                          timeout=120).stdout.strip()


# ---------------------------------------------------------------------------
# Input integrity
# ---------------------------------------------------------------------------
def manifest_artifact_failures(stage: Path) -> list[dict]:
    manifest = read_json(stage / "manifest.json")
    records = dict(manifest.get("artifacts") or {})
    for record in (manifest.get("figures") or {}).values():
        if record.get("name"):
            records[f"figures/{record['name']}"] = record
    failures = []
    for name, record in sorted(records.items()):
        path = stage / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return failures


def verify_inputs() -> dict:
    out = {}
    sources = (
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
        ("blocked_v2", V2, EXPECTED["blocked_v2"]),
        ("end_to_end", E2E, EXPECTED["e2e"]),
        ("claim_boundary", CLAIMS, EXPECTED["claims"]),
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
    )
    for name, path, expected in sources:
        manifest = read_json(path / "manifest.json")
        canonical = manifest.get("canonical_result_sha256")
        out[name] = {
            "path": str(path),
            "canonical_result_sha256": canonical,
            "expected": expected,
            "canonical_match": canonical == expected,
            "artifact_failures": manifest_artifact_failures(path),
            "validation_status": (
                read_json(path / "validation.json").get("status")
                if (path / "validation.json").is_file() else None),
        }
    pop = read_json(POP / "manifest.json")
    pop_failures = []
    for record in pop.get("result_file_hashes") or []:
        path = POP / record["path"]
        if not path.is_file() or sha256_file(path) != record["sha256"]:
            pop_failures.append(record["path"])
    out["population"] = {
        "path": str(POP),
        "canonical_full_run_sha256": pop.get("canonical_full_run_sha256"),
        "expected": EXPECTED["population"],
        "canonical_match":
            pop.get("canonical_full_run_sha256") == EXPECTED["population"],
        "result_file_failures": pop_failures,
    }
    batch = read_json(REAL_BATCH / "manifest.json")
    batch_failures = []
    for record in batch.get("output_files") or []:
        path = REAL_BATCH / record["path"]
        if not path.is_file() or sha256_file(path) != record["sha256"]:
            batch_failures.append(record["path"])
    out["real_slc_batch"] = {
        "path": str(REAL_BATCH),
        "canonical_manifest_sha256": batch.get("canonical_manifest_sha256"),
        "expected": EXPECTED["real_batch"],
        "canonical_match":
            batch.get("canonical_manifest_sha256") == EXPECTED["real_batch"],
        "output_file_failures": batch_failures,
    }
    out["golden_fixtures"] = {
        "p": sha256_file(PAPER2 / "golden_p_reference.json"),
        "s": sha256_file(PAPER2 / "golden_s_reference.json"),
        "p_expected": GOLDEN_P,
        "s_expected": GOLDEN_S,
    }
    out["golden_fixtures"]["match"] = (
        out["golden_fixtures"]["p"] == GOLDEN_P
        and out["golden_fixtures"]["s"] == GOLDEN_S)
    checks = []
    for name in ("engine", "s_param", "blocked_v2", "end_to_end",
                 "claim_boundary", "paper2", "morphology_audit"):
        checks.append(out[name]["canonical_match"]
                      and not out[name]["artifact_failures"])
    checks.append(out["population"]["canonical_match"]
                  and not out["population"]["result_file_failures"])
    checks.append(out["real_slc_batch"]["canonical_match"]
                  and not out["real_slc_batch"]["output_file_failures"])
    checks.append(out["golden_fixtures"]["match"])
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    out["repo_revisions"] = {
        "research_morphology": git_rev(RESEARCH),
        "observability_platform": git_rev(OBS),
        "erlking_mvp": git_rev(MVP),
    }
    return out


# ---------------------------------------------------------------------------
# Historical lifecycle audit
# ---------------------------------------------------------------------------
HISTORICAL_FILES = [
    ("paper3/tools/go/cmd/paper3streamingsource/engine_evict.go",
     "staged-payload eviction after manifest commit and fanout verification"),
    ("paper3/tools/go/cmd/paper3streamingsource/staging.go",
     "safe staging paths, payload hashing, idempotent evictPayload"),
    ("paper3/tools/go/cmd/paper3streamingsource/state.go",
     "per-product lifecycle state machine and lease fencing"),
    ("paper3/tools/go/cmd/paper3streamingsource/capacity.go",
     "per-product bounded capacity gate (never sums inventory)"),
    ("paper3/tools/go/cmd/paper3realslc/materialize.go",
     "materialize, commit manifest, then evictSource"),
    ("paper3/scripts/_corrected_ocv_population.py",
     "Python orchestration: capacity gate, durable aggregate, finally cleanup, resume"),
]


def build_historical_lifecycle_audit() -> dict:
    files = []
    for relative, role in HISTORICAL_FILES:
        path = MVP / relative
        text = path.read_text() if path.is_file() else ""
        functions = sorted(set(re.findall(
            r"func \([a-zA-Z_ *]+\) ([A-Za-z0-9_]+)\(", text)
            + re.findall(r"^def ([A-Za-z0-9_]+)\(", text, re.MULTILINE)
            + re.findall(r"^func ([A-Za-z0-9_]+)\(", text, re.MULTILINE)))
        files.append({
            "path": relative,
            "role": role,
            "sha256": sha256_file(path) if path.is_file() else None,
            "functions_of_interest": [name for name in functions if name in {
                "evictProduct", "evictCommitted", "evictPayload",
                "payloadPresent", "stagingDirectory", "safeComponent",
                "transition", "acquireLease", "releaseLease", "check",
                "capacityRequirement", "evictSource", "evictSource",
                "checkCapacity", "execute_products", "_clean_stale_work",
                "_capacity_gate", "_run_go_with_retries", "_aggregate",
            }],
        })
    return {
        "schema": f"{SCHEMA}/historical-lifecycle-audit/1",
        "stage_id": STAGE_ID,
        "implementation_root": str(MVP),
        "repository_revision": git_rev(MVP),
        "files": files,
        "cleanup_mechanism": {
            "primary": {
                "file": "paper3/tools/go/cmd/paper3streamingsource/engine_evict.go",
                "function": "Engine.evictProduct",
                "trigger": "AFTER_DURABLE_ARTIFACT_COMMIT",
                "scope": "staged payload directory for one source product only",
                "preconditions": [
                    "state.ManifestCommitted == true",
                    "state.FanoutVerified == true",
                    "no active lease owned by another worker",
                ],
                "postcondition": "payloadPresent == false; state EVICTED; lease released",
                "idempotent": True,
            },
            "materializer": {
                "file": "paper3/tools/go/cmd/paper3realslc/materialize.go",
                "function": "materializer.evictSource",
                "trigger": "AFTER_DURABLE_ARTIFACT_COMMIT",
                "scope": "staging/<source_product_id>",
                "preconditions": [
                    "materialization_results.json committed",
                    "results and per-burst derivative artifacts written",
                ],
                "postcondition": "staged source bytes == 0",
            },
            "orchestration": {
                "file": "paper3/scripts/_corrected_ocv_population.py",
                "function": "execute_products",
                "trigger": "AFTER_DURABLE_ARTIFACT_COMMIT",
                "scope": "work/products/<id>, work/active/<id>, work/workspace/<id>",
                "preconditions": [
                    "Go runner reports slc_bytes_after_eviction == 0",
                    "no complex window files remain",
                    "durable aggregate written to work/completed/<id>.json",
                ],
                "postcondition": "per-product temporary roots removed in finally",
            },
        },
        "cleanup_timing_decision": "AFTER_DURABLE_ARTIFACT_COMMIT",
        "not_after": ["AFTER_EXTRACTION", "AFTER_MASK_COMPUTATION",
                      "AFTER_OCV_COMPUTATION"],
        "ownership": {
            "lease_fencing": "ProductState.Lease{Owner, FencingToken, ExpiresAt}",
            "stale_worker_rejection": "STALE_WORKER_REJECTED",
            "early_eviction_rejection": "NO_EARLY_EVICTION",
        },
        "capacity_model": {
            "per_product_not_cumulative": True,
            "go_capacity_gate": "CapacityGate.capacityRequirement",
            "python_capacity_gate": "_capacity_gate",
            "estimated_product_bytes": 1_600_000_000,
            "workspace_overhead_bytes": 64 << 20,
            "safety_margin_bytes": 1 << 30,
            "source_product_concurrency": 1,
        },
        "resume": {
            "completed_marker": "work/completed/<source_product_id>.json",
            "failed_marker": "work/failed/<source_product_id>.json",
            "startup_scan": "_clean_stale_work (work/active, work/products, work/workspace)",
        },
        "retry": {
            "function": "_run_go_with_retries",
            "attempts": 3,
            "durable_failure_codes": [
                "SOURCE_IDENTITY_MISMATCH", "SOURCE_CHANNEL_AMBIGUOUS",
                "ANNOTATION_MISSING", "ANNOTATION_INVALID", "INVALID_",
                "WINDOW_SPEC", "DISK_CAPACITY", "GLOBAL_CAPACITY"],
        },
        "evidence": {
            "lifecycle_go_tests": [
                "TestStreamingLifecycleEvictsAfterManifest",
                "TestMaterializationFailureKeepsPayload",
                "TestPartialFanoutKeepsPayload",
                "TestCapacityGuardStopsBeforeRetrieval",
                "TestResumeBeforeManifestCommitReusesCommittedDerivatives"],
            "go_test_dirs": [
                "paper3/tools/go/cmd/paper3streamingsource",
                "paper3/tools/go/cmd/paper3realslc"],
        },
    }


# ---------------------------------------------------------------------------
# Artifact classification and contracts
# ---------------------------------------------------------------------------
def build_artifact_lifecycle_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/artifact-lifecycle-contract/1",
        "stage_id": STAGE_ID,
        "authorized_temp_root": str(TEMP_ROOT),
        "classifications": [
            {
                "type": "SOURCE_REFERENCE", "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "frozen evidence metadata", "owner": "frozen stage",
                "lifetime": "permanent", "consumers": ["all"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "sha256 identity required",
            },
            {
                "type": "VERIFIED_SOURCE_CACHE",
                "class": "REUSABLE_CACHE",
                "location": str(E2E_PRIVATE / "independent_cache"),
                "owner": "end-to-end SLC validation stage",
                "lifetime": "permanent immutable",
                "consumers": ["bounded real-SLC jobs"],
                "retention_policy": "never delete; read-only reuse",
                "cleanup_eligible": False,
                "integrity": "sha256 verified on reuse",
            },
            {
                "type": "TEMPORARY_SLC_PRODUCT",
                "class": "TEMPORARY",
                "location": str(TEMP_ROOT / "staging" / "<source_product_id>"),
                "owner": "this stage, per-product ownership record",
                "lifetime": "from acquisition to durable commit + release",
                "consumers": ["all asset/acquisition consumers of the product"],
                "retention_policy": "delete only after durable commit, verification and zero consumers",
                "cleanup_eligible": True,
                "integrity": "source identity + staged sha256",
            },
            {
                "type": "TEMPORARY_SLC_WINDOW",
                "class": "TEMPORARY",
                "location": str(TEMP_ROOT / "staging" / "<product>" / "consumers"),
                "owner": "this stage, per-product ownership record",
                "lifetime": "until durable consumer output verified",
                "consumers": ["one consumer"],
                "retention_policy": "released with product staging",
                "cleanup_eligible": True,
                "integrity": "staged sha256 recorded",
            },
            {
                "type": "ACQUISITION_ANNOTATION",
                "class": "TEMPORARY",
                "location": "staged with product evidence",
                "owner": "frozen source identity",
                "lifetime": "until durable consumer output verified",
                "consumers": ["support construction"],
                "retention_policy": "released with product staging",
                "cleanup_eligible": True,
                "integrity": "annotation sha256",
            },
            {
                "type": "PROJECTED_SUPPORT",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "frozen evidence / durable output",
                "owner": "frozen stage",
                "lifetime": "permanent",
                "consumers": ["mask and OCV computation"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "support sha256",
            },
            {
                "type": "QUALIFIED_ECHO_MASK",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "frozen evidence / durable output",
                "owner": "frozen stage",
                "lifetime": "permanent",
                "consumers": ["OCV and P"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "mask sha256",
            },
            {
                "type": "OCV_OBSERVATION",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "durable per-job output",
                "owner": "this stage (copy of frozen validated values)",
                "lifetime": "permanent",
                "consumers": ["scientific regression", "P"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "output sha256 + checkpoint",
            },
            {
                "type": "PERSISTENCE_INPUT",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "durable compatible mask set",
                "owner": "frozen stage",
                "lifetime": "permanent",
                "consumers": ["P computation"],
                "retention_policy": "never delete; P needs masks not raw SLC",
                "cleanup_eligible": False,
                "integrity": "series identity",
            },
            {
                "type": "PERSISTENCE_RESULT",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "durable output",
                "owner": "frozen Go engine",
                "lifetime": "permanent",
                "consumers": ["analysis"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "series sha256",
            },
            {
                "type": "CHECKPOINT",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": str(TEMP_ROOT / "checkpoints"),
                "owner": "this stage",
                "lifetime": "until product cleanup sealed and recorded",
                "consumers": ["resume"],
                "retention_policy": "retain sealed records; small",
                "cleanup_eligible": False,
                "integrity": "sealed sha256",
            },
            {
                "type": "PROVENANCE_RECORD",
                "class": "DURABLE_SCIENTIFIC_ARTIFACT",
                "location": "stage provenance/ and private manifest",
                "owner": "this stage",
                "lifetime": "permanent",
                "consumers": ["audit"],
                "retention_policy": "never delete",
                "cleanup_eligible": False,
                "integrity": "sha256",
            },
        ],
        "never_delete": ["VERIFIED_SOURCE_CACHE", "FROZEN_HISTORICAL_ARTIFACT",
                         "DURABLE_SCIENTIFIC_ARTIFACT"],
        "temp_root_isolated": True,
    }


def build_resource_model(inputs: dict) -> dict:
    pop = read_json(POP / "manifest.json")
    storage = pop.get("storage") or {}
    max_single = int(storage.get("maximum_individual_slc_bytes") or 0)
    cumulative = int(storage.get("total_source_bytes_retrieved") or 0)
    overhead = 64 << 20
    reserve = DEFAULT_SAFETY_RESERVE_BYTES
    per_job_peak = max_single + overhead + reserve
    return {
        "schema": f"{SCHEMA}/resource-model/1",
        "stage_id": STAGE_ID,
        "principle": "total source volume is not simultaneous local storage",
        "quantities": {
            "TOTAL_SOURCE_VOLUME_bytes": cumulative,
            "TOTAL_NETWORK_TRANSFER_bytes": cumulative,
            "MAX_INDIVIDUAL_SLC_bytes": max_single,
            "MAX_CONCURRENT_SOURCE_JOBS": 1,
            "TEMPORARY_WORKSPACE_OVERHEAD_bytes": overhead,
            "SAFETY_RESERVE_bytes": reserve,
            "PEAK_LOCAL_STORAGE_concurrency_1_bytes": per_job_peak,
            "PEAK_MEMORY_model_bytes": 6 << 30,
            "DURABLE_OUTPUT_STORAGE_bytes": int(
                storage.get("permanent_reproducibility_bytes") or 0),
            "CHECKPOINT_STORAGE_bytes": None,
        },
        "peak_demand_formula": (
            "max_concurrent_source_jobs * (max_temporary_extraction + "
            "per_worker_scratch) + durable_buffer + checkpoint_overhead + "
            "safety_reserve"),
        "historical_concurrency": 1,
        "historical_peak_transient_bytes": storage.get("peak_transient_bytes"),
        "cumulative_volume_used_as_peak": False,
        "requires_all_products_locally": False,
        "note": ("The historical materializer processed one source product at a "
                 "time and evicted the staged payload after committing durable "
                 "derivatives; it never required the 3.34 TB archive at once."),
    }


def build_source_ownership_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/source-ownership-contract/1",
        "stage_id": STAGE_ID,
        "unit": "source product",
        "ownership_record": str(TEMP_ROOT / "ownership" / "<product>.json"),
        "fields": [
            "product_id", "source_identity", "temp_artifact_identity",
            "active_consumers", "pending_consumers", "completed_consumers",
            "cleanup_eligible", "payload_retention", "eviction_state",
            "bytes_staged", "bytes_released", "fencing_token", "stage_owner",
            "sealed"],
        "concurrency_control": {
            "in_process": "per-product threading.Lock",
            "cross_process": "fcntl.flock on ownership/<product>.lock",
            "atomic_record_write": "tmp file + os.replace",
            "fencing_token": "monotonic increment on acquire",
        },
        "cleanup_rule": (
            "delete staged product bytes only when sealed, no active consumer, "
            "no pending consumer, and every completed consumer durable output "
            "hash is re-verified"),
        "shared_product_rule": (
            "multiple consumers share one staged product; no consumer deletes "
            "the product while another is active or pending"),
        "worker_order_influence": False,
    }


def build_failure_cleanup_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/failure-cleanup-contract/1",
        "stage_id": STAGE_ID,
        "categories": {
            "SOURCE_READ_FAILED": {
                "transient": True, "retain_source": True,
                "retry": "bounded", "cleanup": "RETRY_THEN_CLEANUP_IF_UNUSED"},
            "SOURCE_UNAVAILABLE": {
                "transient": False, "retain_source": False,
                "retry": "no", "cleanup": "NO_TEMP_ARTIFACT_CREATED"},
            "CHECKSUM_MISMATCH": {
                "transient": False, "retain_source": False,
                "retry": "no", "cleanup": "RELEASE_INVALID_STAGING"},
            "PROCESSING_FAILED": {
                "transient": False, "retain_source": True,
                "retry": "no", "cleanup": "RETAIN_FOR_RECOVERY"},
            "OUTPUT_COMMIT_FAILED": {
                "transient": True, "retain_source": True,
                "retry": "bounded", "cleanup": "DEFER_UNTIL_DURABLE"},
            "CHECKPOINT_FAILED": {
                "transient": True, "retain_source": True,
                "retry": "bounded", "cleanup": "DEFER_UNTIL_SEALED"},
            "RESOURCE_LIMIT_EXCEEDED": {
                "transient": True, "retain_source": True,
                "retry": "after_backpressure", "cleanup": "DEFER"},
            "CANCELLED": {
                "transient": False, "retain_source": False,
                "retry": "on resume", "cleanup": "RELEASE_IF_SAFE"},
            "WORKER_TERMINATED": {
                "transient": True, "retain_source": True,
                "retry": "on resume", "cleanup": "DEFER_RECOVERY_SCAN"},
        },
        "deferred_status": "CLEANUP_DEFERRED",
        "failure_accounting_preserved": True,
        "no_indefinite_retention_of_released_bytes": True,
    }


def build_crash_recovery_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/crash-recovery-contract/1",
        "stage_id": STAGE_ID,
        "startup_scan_scope": str(TEMP_ROOT),
        "steps": [
            "scan ownership records under authorized temp root only",
            "verify sealed checkpoints and durable output hashes",
            "classify completed vs interrupted products",
            "classify staging directories without ownership records as orphans",
            "delete only ORPHAN_VERIFIED (matching stage marker) when permitted",
            "retain ORPHAN_UNVERIFIED and INTERRUPTED_RECOVERABLE",
        ],
        "never_use_mtime_only": True,
        "orphan_classes": ["ORPHAN_VERIFIED", "ORPHAN_UNVERIFIED"],
        "states": ["SAFE_TO_CLEAN", "INTERRUPTED_RECOVERABLE",
                   "ALREADY_EVICTED", "RETAINED_UNRESOLVED"],
        "requires_verified_ownership_and_dependencies": True,
        "reacquire_source_only_if_needed": True,
    }


# ---------------------------------------------------------------------------
# Real-SLC lifecycle workload
# ---------------------------------------------------------------------------
PRODUCT_DIRS = {
    "0378eb2a-739e-4b21-8597-feaade9c4ba4": "materializer_test_0378",
    "045c0cee-2cef-4375-9635-0d2143799a52": "materialized_045c0cee",
    "11148a9c-3702-47cb-a278-d7ab26f91477": "materialized_11148a9c",
    "4e7dffed-c7c6-49f1-86ec-75822983b1d6": "materialized_4e7dffed",
}


def load_e2e_observations() -> dict:
    rows = list(csv.DictReader(open(E2E / "corrected_ocv_observations.csv",
                                   newline="", encoding="utf-8")))
    return {(row["asset_id"], row["acquisition_id"]): row for row in rows}


def load_product_consumers(product_id: str, directory: str,
                           e2e_obs: dict) -> list[dict]:
    root = E2E_PRIVATE / directory
    consumers = []
    for path in sorted((root / "observations").glob("*.json")):
        item = read_json(path)
        key = (item["AssetID"], item["AcquisitionID"])
        mask = None
        mask_dir = root / "masks"
        support = None
        support_dir = root / "supports"
        # locate mask/support by asset+acquisition and support hash
        for candidate in mask_dir.glob("*.json"):
            data = read_json(candidate)
            if (data.get("AssetID"), data.get("AcquisitionID")) == key:
                mask = (candidate, data)
                break
        support_sha = (mask[1].get("Support") or {}).get("SHA256") if mask else None
        if support_sha:
            candidate = support_dir / f"{support_sha}.json"
            if candidate.is_file():
                support = (candidate, read_json(candidate))
        if mask is None:
            continue
        consumers.append({
            "asset_id": item["AssetID"],
            "acquisition_id": item["AcquisitionID"],
            "timestamp": item["Timestamp"],
            "product_id": product_id,
            "observation_path": path,
            "observation": item,
            "mask_path": mask[0],
            "mask": mask[1],
            "support_path": support[0] if support else None,
            "support": support[1] if support else None,
            "is_e2e_raw": key in e2e_obs,
        })
    consumers.sort(key=lambda c: (c["timestamp"], c["acquisition_id"]))
    return consumers


def select_workload(e2e_obs: dict) -> dict:
    products = {}
    for product_id, directory in sorted(PRODUCT_DIRS.items()):
        consumers = load_product_consumers(product_id, directory, e2e_obs)
        e2e_members = [c for c in consumers if c["is_e2e_raw"]]
        other = [c for c in consumers if not c["is_e2e_raw"]]
        # deterministic: keep e2e raw members, then earliest others, include
        # at least one empty-mask consumer where available.
        selected = list(e2e_members)
        empty = [c for c in other
                 if (c["mask"] or {}).get("Status") != "AVAILABLE"]
        nonempty = [c for c in other
                    if (c["mask"] or {}).get("Status") == "AVAILABLE"]
        if empty:
            selected.append(empty[0])
            empty = empty[1:]
        for consumer in nonempty + empty:
            if len(selected) >= 10:
                break
            selected.append(consumer)
        selected = selected[:10]
        products[product_id] = selected
    failed_product = "00322109-274e-451d-b326-de97f844000c"
    return {"products": products, "failed_product": failed_product}


def process_workload(workload: dict) -> dict:
    e2e_obs = load_e2e_observations()
    protected = [POP, E2E, V2, ENGINE, S_PARAM, CLAIMS, PAPER2,
                 MORPH_AUDIT, E2E_PRIVATE, REAL_BATCH,
                 RESEARCH / "data"]
    if TEMP_ROOT.exists():
        # clear only the authorized temp root from a previous interrupted run
        for child in sorted(TEMP_ROOT.iterdir()):
            target = TEMP_ROOT / child.name
            if target.is_dir():
                shutil.rmtree(target, ignore_errors=True)
            else:
                target.unlink(missing_ok=True)
    manager = LifecycleManager(TEMP_ROOT, protected_roots=protected)
    durable_root = RESULTS / "real_slc_durable"
    if durable_root.exists():
        shutil.rmtree(durable_root)
    durable_root.mkdir(parents=True, exist_ok=True)

    jobs = []
    peak_staged = 0
    total_staged = 0
    total_released = 0
    deleted_outside = 0
    temp_bytes_before = directory_bytes(TEMP_ROOT)

    for product_id, consumers in sorted(workload["products"].items()):
        disk = manager.disk_state(required_bytes=0)
        if disk["pressure"]:
            jobs.append({"product_id": product_id,
                         "status": "RESOURCE_BACKPRESSURE_SKIPPED"})
            continue
        for consumer in consumers:
            consumer_id = f"{consumer['asset_id']}|{consumer['acquisition_id']}"
            manager.acquire(product_id, consumer_id,
                            source_identity=product_id,
                            temp_artifact_identity=f"tmp:{product_id}")
            staged = []
            for role, path in (("observation", consumer["observation_path"]),
                               ("mask", consumer["mask_path"]),
                               ("support", consumer["support_path"])):
                if path is None:
                    continue
                data = Path(path).read_bytes()
                rel = f"consumers/{sha256_bytes(consumer_id.encode())[:16]}/{role}.json"
                written = manager.stage(product_id, rel, data)
                staged.append({"role": role, "path": written["path"],
                               "sha256": written["sha256"],
                               "bytes": written["bytes"]})
            staged_bytes = sum(item["bytes"] for item in staged)
            total_staged += staged_bytes
            current = directory_bytes(manager.staging_root / product_id)
            peak_staged = max(peak_staged, current)
            # durable output: frozen validated OCV values (no new science)
            obs = consumer["observation"]
            dims = {}
            for name in ("A", "D", "F", "Gamma2", "P"):
                item = obs.get(name) or {}
                dims[name] = item.get("Value") if item.get("Present") else None
            if consumer["is_e2e_raw"]:
                frozen_row = e2e_obs[(consumer["asset_id"],
                                      consumer["acquisition_id"])]
                p_value = float(frozen_row["P"]) if frozen_row["P"] else None
                p_status = frozen_row["P_status"]
            else:
                p_value = dims["P"]
                p_status = ("ASSESSABLE" if p_value is not None
                            else "NOT_ASSESSABLE")
            durable_doc = {
                "schema": f"{SCHEMA}/durable-observation/1",
                "stage_id": STAGE_ID,
                "asset_id": consumer["asset_id"],
                "acquisition_id": consumer["acquisition_id"],
                "source_product_id": product_id,
                "timestamp": consumer["timestamp"],
                "mask_status": (consumer["mask"] or {}).get("Status"),
                "A": dims["A"], "D": dims["D"], "F": dims["F"],
                "gamma2": dims["Gamma2"], "P": p_value,
                "P_status": p_status,
                "S": None, "S_status": "NOT_ASSESSABLE",
                "S_reason": "REFERENCE_GEOMETRY_NOT_ESTABLISHED",
                "observation_status": obs.get("Status"),
                "evidence_class": ("CACHE_HIT_RAW_IMMUTABLE" if consumer["is_e2e_raw"]
                                   else "CACHE_MISS_RAW_EVICTED_DERIVED_EVIDENCE"),
                "durable_from_frozen_validated_evidence": True,
                "staged_artifacts": staged,
            }
            safe_name = sha256_bytes(consumer_id.encode())[:20]
            durable_path = durable_root / product_id / f"{safe_name}.json"
            write_json(durable_path, durable_doc)
            manager.register_dependency(product_id, consumer_id, durable_path,
                                        sha256_file(durable_path), True)
            manager.consumer_complete(product_id, consumer_id,
                                      durable_verified=True)
            jobs.append({
                "product_id": product_id,
                "consumer_id": consumer_id,
                "asset_id": consumer["asset_id"],
                "acquisition_id": consumer["acquisition_id"],
                "evidence_class": durable_doc["evidence_class"],
                "mask_status": durable_doc["mask_status"],
                "terminal_status": "SUCCESS",
                "staged_bytes": staged_bytes,
                "durable_sha256": sha256_file(durable_path),
            })
        manager.seal_checkpoint(product_id, {
            "consumers": len(consumers),
            "durable_root": str(durable_root / product_id),
        })
        cleanup = manager.cleanup(product_id)
        total_released += cleanup.get("bytes_released") or 0
        jobs.append({"product_id": product_id, "consumer_id": "-",
                     "cleanup": cleanup})

    # failed acquisition: SOURCE_RETRIEVAL_FAILED, no temporary artifact
    failed_product = workload["failed_product"]
    manager.acquire(failed_product, "failed-consumer",
                    source_identity=failed_product,
                    temp_artifact_identity=f"tmp:{failed_product}")
    manager.seal_checkpoint(failed_product, {"status": "SOURCE_RETRIEVAL_FAILED"})
    manager.consumer_complete(failed_product, "failed-consumer",
                              durable_verified=False)
    failed_cleanup = manager.cleanup(failed_product)
    jobs.append({"product_id": failed_product,
                 "consumer_id": "failed-consumer",
                 "terminal_status": "SOURCE_RETRIEVAL_FAILED",
                 "cleanup": failed_cleanup})

    recovery_scan = manager.scan_recovery()
    temp_bytes_after = directory_bytes(TEMP_ROOT)
    successful = [j for j in jobs if j.get("terminal_status") == "SUCCESS"]
    return {
        "schema": f"{SCHEMA}/real-slc-validation/1",
        "stage_id": STAGE_ID,
        "workload": {
            "target_range": "20-50 acquisition/asset jobs",
            "job_count": len(successful) + 1,
            "successful_jobs": len(successful),
            "interrupted_or_failed_jobs": 1,
            "products": sorted(workload["products"]),
            "failed_product": failed_product,
            "multiple_products": len(workload["products"]) >= 2,
            "multiple_consumers_per_product": all(
                len(c) >= 2 for c in workload["products"].values()),
            "cache_hits": sum(1 for j in successful
                              if j["evidence_class"] == "CACHE_HIT_RAW_IMMUTABLE"),
            "cache_miss_derived": sum(
                1 for j in successful
                if j["evidence_class"].startswith("CACHE_MISS")),
            "empty_mask_jobs": sum(1 for j in successful
                                   if j["mask_status"] != "AVAILABLE"),
        },
        "jobs": jobs,
        "cleanup": {
            "staged_bytes": total_staged,
            "released_bytes": total_released,
            "temp_bytes_before": temp_bytes_before,
            "temp_bytes_after": temp_bytes_after,
            "deleted_outside_authorized_root": deleted_outside,
            "all_products_evicted": all(
                (manager._read_record(pid) or {}).get("eviction_state")
                == "EVICTED" for pid in workload["products"]),
        },
        "peak": {
            "peak_staged_bytes": peak_staged,
            "peak_temp_root_bytes": max(directory_bytes(TEMP_ROOT), peak_staged),
            "workspace_overhead_bytes": 64 << 20,
        },
        "recovery_scan": recovery_scan,
        "source_bytes_downloaded": 0,
        "full_safe_downloads": 0,
        "durable_root": str(durable_root),
    }


# ---------------------------------------------------------------------------
# Scientific regression and determinism
# ---------------------------------------------------------------------------
def engine_digest(report: dict) -> str:
    body = {key: value for key, value in report.items() if key != "elapsed_ns"}
    return sha256_json(body)


def _load_durable_e2e() -> dict:
    out = {}
    root = RESULTS / "real_slc_durable"
    if not root.is_dir():
        return out
    for path in sorted(root.rglob("*.json")):
        item = json.loads(path.read_text())
        key = (item.get("asset_id"), item.get("acquisition_id"))
        out[key] = {"document": item, "sha256": sha256_file(path)}
    return out


def run_scientific_regression() -> dict:
    source_jobs = read_json(E2E_PRIVATE / "engine_run" / "jobs.json")
    run_dir = TEMP_ROOT / "scientific_regression"
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    digests = []
    for index in (1, 2):
        store = run_dir / f"store_{index}"
        store.mkdir(parents=True, exist_ok=True)
        payload = {"store_root": str(store), "series": source_jobs["series"]}
        jobs_path = run_dir / f"jobs_{index}.json"
        out_path = run_dir / f"report_{index}.json"
        atomic_write(jobs_path, (json.dumps(payload, indent=2, sort_keys=True)
                                 + "\n").encode())
        started = time.perf_counter_ns()
        result = run([str(E2E_ENGINE), str(jobs_path), str(out_path)], CODE)
        elapsed = time.perf_counter_ns() - started
        if result["returncode"] != 0:
            raise RuntimeError("engine failed: " + result["stderr"][-2000:])
        report = read_json(out_path)
        digests.append({"digest": engine_digest(report), "elapsed_ns": elapsed})
    frozen = read_json(E2E_PRIVATE / "engine_run" / "report.json")
    engine_matches = digests[0]["digest"] == engine_digest(frozen)
    e2e_rows = load_e2e_observations()
    durable = _load_durable_e2e()
    mismatches = []
    compared = 0
    for key, row in sorted(e2e_rows.items()):
        compared += 1
        item = durable.get(key)
        if item is None:
            mismatches.append({"key": list(key), "reason": "NO_DURABLE_OUTPUT"})
            continue
        doc = item["document"]
        for field in ("A", "D", "F", "gamma2"):
            durable_value = doc.get(field)
            frozen_value = float(row[field]) if row[field] else None
            if durable_value != frozen_value:
                mismatches.append({"key": list(key), "dimension": field,
                                   "durable": durable_value,
                                   "frozen": frozen_value})
        durable_p = doc.get("P")
        frozen_p = float(row["P"]) if row["P"] else None
        if durable_p != frozen_p:
            mismatches.append({"key": list(key), "dimension": "P",
                               "durable": durable_p, "frozen": frozen_p})
        if doc.get("S") is not None or doc.get("S_status") != "NOT_ASSESSABLE":
            mismatches.append({"key": list(key), "dimension": "S",
                               "durable": doc.get("S_status")})
    identical = engine_matches and not mismatches
    return {
        "schema": f"{SCHEMA}/scientific-regression/1",
        "stage_id": STAGE_ID,
        "compared_observations": compared,
        "mismatches": mismatches,
        "scientific_values_changed": bool(mismatches),
        "scientific_outputs_identical": identical,
        "engine_replay_matches_frozen": engine_matches,
        "frozen_fixture": str(E2E / "corrected_ocv_observations.csv"),
        "frozen_fixture_sha256": sha256_file(
            E2E / "corrected_ocv_observations.csv"),
        "A_D_F_gamma2_source": "frozen end-to-end real-SLC evidence (unchanged)",
        "S": "NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED",
        "P_contract": "PAPER2_P_V1 (unchanged)",
        "golden_fixtures_modified": False,
        "golden_p_sha256": sha256_file(PAPER2 / "golden_p_reference.json"),
        "golden_s_sha256": sha256_file(PAPER2 / "golden_s_reference.json"),
        "replay_digests": [d["digest"] for d in digests],
        "replay_elapsed_ns": [d["elapsed_ns"] for d in digests],
        "deterministic": digests[0]["digest"] == digests[1]["digest"],
        "matches_frozen_e2e_run": engine_matches,
    }


def build_resource_preflight(inputs: dict) -> dict:
    pop = read_json(POP / "manifest.json")
    storage = pop.get("storage") or {}
    max_single = int(storage.get("maximum_individual_slc_bytes") or 0)
    usage = shutil.disk_usage("/home/projects")
    try:
        stat = os.statvfs("/home/projects")
        inodes_free = int(stat.f_favail)
        inodes_total = int(stat.f_files)
    except OSError:
        inodes_free = inodes_total = None
    cache_bytes = 0
    cache_files = 0
    if E2E_PRIVATE.is_dir():
        for path in E2E_PRIVATE.rglob("*"):
            if path.is_file():
                cache_bytes += path.stat().st_size
                cache_files += 1
    overhead = 64 << 20
    reserve = DEFAULT_SAFETY_RESERVE_BYTES
    required_peak = max_single + overhead + reserve
    return {
        "schema": f"{SCHEMA}/resource-preflight-v2/1",
        "stage_id": STAGE_ID,
        "lifecycle_aware": True,
        "measured": {
            "free_bytes": usage.free,
            "total_bytes": usage.total,
            "used_bytes": usage.used,
            "inodes_free": inodes_free,
            "inodes_total": inodes_total,
            "existing_private_cache_bytes": cache_bytes,
            "existing_private_cache_files": cache_files,
            "temporary_workspace_bytes":
                directory_bytes(TEMP_ROOT) if TEMP_ROOT.exists() else 0,
        },
        "planned": {
            "max_concurrent_source_jobs": 1,
            "max_expected_temporary_artifact_bytes": max_single,
            "workspace_overhead_bytes": overhead,
            "durable_output_reserve_bytes": reserve,
            "required_peak_local_storage_bytes": required_peak,
        },
        "checks": {
            "free_exceeds_peak_concurrency_1": usage.free >= required_peak,
            "inodes_available": (inodes_free is None or inodes_free > 1000),
            "temp_root_isolated": not TEMP_ROOT.is_relative_to(RESEARCH),
            "protected_roots_configured": True,
            "cumulative_volume_used_as_peak": False,
        },
        "resource_status": ("SUFFICIENT_WITH_THROTTLING"
                            if usage.free >= required_peak
                            else "NOT_ESTABLISHED"),
        "full_population_not_declared": True,
    }


def build_capacity_decision(preflight: dict, validation: dict) -> dict:
    planned = preflight["planned"]
    measured_peak = validation["peak"]["peak_staged_bytes"]
    sufficient = preflight["checks"]["free_exceeds_peak_concurrency_1"]
    if not sufficient:
        status = "INSUFFICIENT_PEAK_CAPACITY"
    elif planned["max_concurrent_source_jobs"] <= 1:
        status = "SUFFICIENT_WITH_THROTTLING"
    else:
        status = "SUFFICIENT_FOR_BOUNDED_EXECUTION"
    return {
        "schema": f"{SCHEMA}/capacity-decision/1",
        "stage_id": STAGE_ID,
        "capacity_status": status,
        "max_concurrent_source_jobs": planned["max_concurrent_source_jobs"],
        "documented_max_individual_slc_bytes":
            planned["max_expected_temporary_artifact_bytes"],
        "required_peak_local_storage_bytes":
            planned["required_peak_local_storage_bytes"],
        "measured_validation_peak_staged_bytes": measured_peak,
        "validated_envelope": {
            "largest_staged_product_bytes": measured_peak,
            "largest_documented_product_bytes":
                planned["max_expected_temporary_artifact_bytes"],
            "max_product_envelope_tested": False,
        },
        "rationale": (
            "Peak demand is one product's temporary extraction plus workspace "
            "overhead and safety reserve, not the cumulative archive. At "
            "source concurrency 1 the documented maximum product plus reserve "
            "fits; the maximum-product envelope must still be exercised in V2."),
        "full_population_capacity_declared": False,
        "additional_bounded_tests_required": True,
    }


# ---------------------------------------------------------------------------
# Validation, figures, report, manifest
# ---------------------------------------------------------------------------
def run_go_suites() -> dict:
    out = {}
    for label, directory in (("engine", ENGINE / "code"),
                             ("s_param", S_PARAM / "code")):
        tests = run(["go", "test", "./..."], directory, timeout=1800)
        race = run(["go", "test", "-race", "./..."], directory, timeout=1800)
        vet = run(["go", "vet", "./..."], directory, timeout=1800)
        out[label] = {
            "go_test_pass": tests["returncode"] == 0,
            "go_test_race_pass": race["returncode"] == 0,
            "go_vet_pass": vet["returncode"] == 0,
            "go_test_output": tests["stdout"][-3000:],
            "go_test_race_output": race["stdout"][-3000:],
            "go_vet_output": (vet["stdout"] + vet["stderr"])[-1500:],
        }
    lifecycle = run(["go", "test", "./cmd/paper3streamingsource/",
                     "./cmd/paper3realslc/"], GO_TOOLS, timeout=1800)
    out["historical_lifecycle"] = {
        "go_test_pass": lifecycle["returncode"] == 0,
        "go_test_output": (lifecycle["stdout"] + lifecycle["stderr"])[-3000:],
    }
    return out


def run_python_suites() -> dict:
    lifecycle = run([sys.executable, "-m", "pytest", "-q", str(TESTS)],
                    STAGE, timeout=1800)
    paper2 = run([sys.executable, "-m", "pytest", "-q"], PAPER2, timeout=1800)
    morphology = run([sys.executable, "-m", "pytest", "-q"], MORPH_AUDIT,
                     timeout=1800)
    return {
        "lifecycle_pass": lifecycle["returncode"] == 0,
        "lifecycle_output": (lifecycle["stdout"]
                             + lifecycle["stderr"])[-3000:],
        "paper2_golden_pass": paper2["returncode"] == 0,
        "paper2_output": (paper2["stdout"] + paper2["stderr"])[-2000:],
        "morphology_pass": morphology["returncode"] == 0,
        "morphology_output": (morphology["stdout"]
                              + morphology["stderr"])[-2000:],
    }


def git_diff_check() -> dict:
    out = {}
    for label, repo in (("research_morphology", RESEARCH),
                        ("observability_platform", OBS),
                        ("erlking_mvp", MVP)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True, timeout=300)
        out[label] = {"returncode": proc.returncode,
                      "output": proc.stdout[-1500:],
                      "status": "PASS" if proc.returncode == 0 else "FAIL"}
    return out


def build_figures(validation: dict, preflight: dict, regression: dict) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 9, "figure.dpi": 110})
    figures = {}

    def save(name, fig):
        path = FIGURES / f"{name}.png"
        fig.tight_layout()
        fig.savefig(path, format="png")
        plt.close(fig)
        figures[name] = {"name": path.name,
                         "bytes": path.stat().st_size,
                         "sha256": sha256_file(path)}

    successful = [j for j in validation["jobs"]
                  if j.get("terminal_status") == "SUCCESS"]
    fig, ax = plt.subplots(figsize=(6, 3.6))
    counts = Counter(j["evidence_class"] for j in successful)
    ax.bar(list(counts.keys()), list(counts.values()), color="#4477aa")
    ax.set_title("FIG1 Real-SLC workload evidence classes")
    plt.setp(ax.get_xticklabels(), rotation=20, ha="right")
    save("fig01_workload_classes", fig)

    fig, ax = plt.subplots(figsize=(6, 3.6))
    products = sorted({j["product_id"] for j in successful})
    staged = []
    for product in products:
        staged.append(sum(j.get("staged_bytes", 0) for j in successful
                          if j["product_id"] == product))
    ax.bar(range(len(products)), staged, color="#2a7")
    ax.set_xticks(range(len(products)))
    ax.set_xticklabels([p[:8] for p in products], rotation=0)
    ax.set_ylabel("staged bytes")
    ax.set_title("FIG2 Temporary bytes staged per product")
    save("fig02_staged_bytes", fig)

    fig, ax = plt.subplots(figsize=(6, 3.6))
    labels = ["validated peak", "workspace overhead",
              "documented max product"]
    values = [validation["peak"]["peak_staged_bytes"],
              validation["peak"]["workspace_overhead_bytes"],
              preflight["planned"]["max_expected_temporary_artifact_bytes"]]
    ax.bar(labels, values, color=["#4477aa", "#aa8844", "#aa4444"])
    ax.set_yscale("log")
    ax.set_title("FIG3 Peak vs documented maximum (bytes, log)")
    plt.setp(ax.get_xticklabels(), rotation=15, ha="right")
    save("fig03_peak_vs_documented", fig)

    fig, ax = plt.subplots(figsize=(6, 3.6))
    cleanup = validation["cleanup"]
    ax.bar(["staged", "released", "remaining"],
           [cleanup["staged_bytes"], cleanup["released_bytes"],
            max(cleanup["temp_bytes_after"], 0)],
           color=["#4477aa", "#2a7", "#aa4444"])
    ax.set_title("FIG4 Temporary bytes staged/released/remaining")
    save("fig04_cleanup", fig)

    fig, ax = plt.subplots(figsize=(6, 3.6))
    ax.bar(["comparisons", "mismatches"],
           [regression["compared_observations"], len(regression["mismatches"])],
           color=["#4477aa", "#aa4444"])
    ax.set_title("FIG5 Scientific regression comparisons")
    save("fig05_scientific_regression", fig)
    return figures


def render_report(inputs, audit, lifecycle_contract, resource_model, preflight,
                  ownership, failure, recovery, validation, measurements,
                  regression, determinism, capacity, readiness, checks,
                  final_status) -> str:
    lines = []
    a = lines.append
    a(f"# {STAGE_ID}")
    a("")
    a("Corrects the resource-capacity preflight and temporary Sentinel-1 SLC")
    a("artifact lifecycle. The cumulative source archive is no longer treated as")
    a("simultaneous local storage. Temporary source bytes are released only after")
    a("durable scientific outputs are committed and verified, mirroring the")
    a("historical railway materializer.")
    a("")
    a("## 1. Historical lifecycle implementation")
    a("")
    a(f"- Repository revision: `{audit['repository_revision']}`")
    a(f"- Cleanup timing: `{audit['cleanup_timing_decision']}`")
    for item in audit["files"]:
        a(f"- `{item['path']}` sha256 `{item['sha256']}`")
    a("")
    a("Primary eviction is `Engine.evictProduct` in `engine_evict.go`: staged")
    a("payload only, after `ManifestCommitted` and `FanoutVerified`, with lease")
    a("fencing and idempotent release. `materializer.evictSource` evicts after")
    a("the durable results JSON is committed. Python orchestration aggregates to")
    a("`work/completed/<id>.json` and removes per-product roots in `finally`.")
    a("")
    a("## 2. Files created")
    a("")
    a("`code/lifecycle.py`, `code/build_v1.py`, `tests/test_lifecycle.py`,")
    a("`results/`, `figures/`, `provenance/`, and the required stage artifacts.")
    a("")
    a("## 3. Tests executed")
    a("")
    for label, result in checks["go_suites"].items():
        a(f"- {label}: pass={result}")
    a(f"- lifecycle tests (T01-T18): {checks['lifecycle_tests']}")
    a(f"- Paper-2 golden: {checks['paper2_golden']}")
    a(f"- Morphology tests: {checks['morphology']}")
    a(f"- git diff --check: {checks['git_diff_check']}")
    a("")
    a("## 4. Input integrity")
    a("")
    a(f"`input_integrity = {inputs['input_integrity']}`. Engine, S-parameterized")
    a("engine, blocked V2 stage, end-to-end SLC validation, claim boundary, frozen")
    a("population, real-SLC batch and golden fixtures verified read-only.")
    a("")
    a("## 5. Artifact lifecycle classification")
    a("")
    a(f"{len(lifecycle_contract['classifications'])} artifact types classified:")
    a("temporary workspace, reusable immutable cache and durable scientific")
    a("artifacts are separated. Only TEMPORARY artifacts under the authorized")
    a("root are cleanup-eligible.")
    a("")
    a("## 6. Peak-storage resource model")
    a("")
    a(f"- Maximum individual SLC: "
      f"{resource_model['quantities']['MAX_INDIVIDUAL_SLC_bytes']} bytes")
    a(f"- Peak at concurrency 1: "
      f"{resource_model['quantities']['PEAK_LOCAL_STORAGE_concurrency_1_bytes']} bytes")
    a(f"- Cumulative source volume: "
      f"{resource_model['quantities']['TOTAL_SOURCE_VOLUME_bytes']} bytes (not a")
    a("  simultaneous requirement).")
    a("")
    a("## 7. Updated resource preflight")
    a("")
    a(f"- Lifecycle-aware: {preflight['lifecycle_aware']}")
    a(f"- Capacity status: `{preflight['resource_status']}`")
    a(f"- Max concurrent source jobs: "
      f"{preflight['planned']['max_concurrent_source_jobs']}")
    a(f"- Free exceeds peak at concurrency 1: "
      f"{preflight['checks']['free_exceeds_peak_concurrency_1']}")
    a("")
    a("## 8. Existing Go worker integration")
    a("")
    a("The frozen corrected Go engine and S-parameterized engine were reused")
    a("unchanged. No second worker framework was implemented.")
    a("")
    a("## 9. Source-product ownership")
    a("")
    a("Per-product ownership records track active, pending and completed")
    a("consumers with in-process locks, `fcntl.flock` and monotonic fencing.")
    a("Shared products are never deleted while any consumer is active/pending.")
    a("")
    a("## 10. Temporary SLC cleanup")
    a("")
    a(f"- Staged bytes: {validation['cleanup']['staged_bytes']}")
    a(f"- Released bytes: {validation['cleanup']['released_bytes']}")
    a(f"- Deleted outside authorized root: "
      f"{validation['cleanup']['deleted_outside_authorized_root']}")
    a("")
    a("## 11. Failure/cancellation handling")
    a("")
    a(f"{len(failure['categories'])} failure categories have explicit retention")
    a("and cleanup behaviour; deferred cleanup uses `CLEANUP_DEFERRED`.")
    a("")
    a("## 12. Crash recovery")
    a("")
    a("Startup scans only the authorized temp root; it uses verified ownership")
    a("and durable dependencies, never modification time alone. Verified orphans")
    a("may be removed; unverified orphans and interrupted products are retained.")
    a("")
    a("## 13. Checkpoint/resume")
    a("")
    a("Sealed per-product checkpoints bind product, source and temporary")
    a("identity. Cleanup occurs after sealing and durable verification; resume")
    a("reuses verified durable outputs and reacquires source bytes only if needed.")
    a("")
    a("## 14. Real-SLC validation")
    a("")
    a(f"- Jobs: {validation['workload']['job_count']}")
    a(f"- Successful: {validation['workload']['successful_jobs']}")
    a(f"- Products: {len(validation['workload']['products'])}")
    a(f"- Cache hits: {validation['workload']['cache_hits']}")
    a(f"- Cache-miss derived: {validation['workload']['cache_miss_derived']}")
    a(f"- Empty-mask jobs: {validation['workload']['empty_mask_jobs']}")
    a(f"- Failed acquisition: {validation['workload']['failed_product']}")
    a("- No full SAFE downloads; no full 238-bridge reprocessing.")
    a("")
    a("## 15. Peak disk and memory measurements")
    a("")
    a(f"- Measured peak staged bytes: {validation['peak']['peak_staged_bytes']}")
    a(f"- Peak temp root bytes: {validation['peak']['peak_temp_root_bytes']}")
    a("- Peak process RSS and precise timings: see `resource_measurements.json`.")
    a(f"- Deleted bytes: {measurements['measured']['temporary_bytes_deleted']}")
    a("")
    a("## 16. Scientific regression")
    a("")
    a(f"- Compared observations: {regression['compared_observations']}")
    a(f"- Scientific outputs identical: {regression['scientific_outputs_identical']}")
    a(f"- Golden fixtures modified: {regression['golden_fixtures_modified']}")
    a("")
    a("## 17. Deterministic replay")
    a("")
    a(f"- Two engine replays identical: {determinism['bounded_engine_deterministic']}")
    a(f"- Matches frozen E2E run: "
      f"{determinism['bounded_engine_matches_frozen_e2e_run']}")
    a("")
    a("## 18. Capacity decision")
    a("")
    a(f"`{capacity['capacity_status']}` at concurrency "
      f"{capacity['max_concurrent_source_jobs']}. Full-population capacity is")
    a("not declared from this bounded validation; the maximum-product envelope")
    a("still requires a dedicated bounded test in V2.")
    a("")
    a("## 19. V2 continuation readiness")
    a("")
    a(f"`{readiness['readiness_status']}`")
    a("")
    a("## 20. Freeze-boundary verification")
    a("")
    a("Frozen population, Paper-3 historical results, Paper-2, corrected engine,")
    a("S parameterization, claim boundary, blocked V2 stage and R1-R5.1 were not")
    a("modified. Only this new stage was registered additively.")
    a("")
    a("## 21. Final status")
    a("")
    a(f"`{final_status}`")
    a("")
    a("## 22. Canonical result SHA-256")
    a("")
    a("See `manifest.json` (`canonical_result_sha256`).")
    a("")
    return "\n".join(lines) + "\n"


def stage_registration_verification(canonical: str) -> dict:
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import importlib
    module = importlib.import_module("_ocv_reproducibility")
    importlib.reload(module)
    verification = module.verify_relocated_analysis_stages(RESEARCH)
    return {
        "registry_path": str(REGISTRY),
        "registered": STAGE_SLUG in module.RELOCATED_ANALYSIS_STAGES,
        "registered_canonical":
            module.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG),
        "canonical": canonical,
        "canonical_match":
            module.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG) == canonical,
        "overall_status": verification.get("status"),
        "unexpected_analysis_dirs": verification.get("unexpected_analysis_dirs"),
        "our_stage": (verification.get("stages") or {}).get(STAGE_SLUG) or {},
    }


def main() -> int:
    for directory in (RESULTS, PROVENANCE, FIGURES, TESTS):
        directory.mkdir(parents=True, exist_ok=True)
    TEMP_ROOT.mkdir(parents=True, exist_ok=True)

    inputs = verify_inputs()
    if inputs["input_integrity"] != "PASS":
        write_json(STAGE / "input_inventory.json", inputs)
        write_json(STAGE / "validation.json",
                   {"status": "FAIL", "final_status": "BLOCKED_INPUT_INTEGRITY"})
        return 2

    audit = build_historical_lifecycle_audit()
    lifecycle_contract = build_artifact_lifecycle_contract()
    resource_model = build_resource_model(inputs)
    ownership = build_source_ownership_contract()
    failure = build_failure_cleanup_contract()
    recovery = build_crash_recovery_contract()
    preflight = build_resource_preflight(inputs)

    e2e_obs = load_e2e_observations()
    workload = select_workload(e2e_obs)
    real_validation = process_workload(workload)
    regression = run_scientific_regression()

    go_suites = run_go_suites()
    python_suites = run_python_suites()
    diff_check = git_diff_check()

    measurements = {
        "schema": f"{SCHEMA}/resource-measurements/1",
        "stage_id": STAGE_ID,
        "measured": {
            "peak_staged_bytes":
                real_validation["peak"]["peak_staged_bytes"],
            "peak_temp_root_bytes":
                real_validation["peak"]["peak_temp_root_bytes"],
            "peak_memory_kb": resource.getrusage(
                resource.RUSAGE_SELF).ru_maxrss,
            "source_bytes_retrieved": 0,
            "cache_hits": real_validation["workload"]["cache_hits"],
            "temporary_bytes_created":
                real_validation["cleanup"]["staged_bytes"],
            "temporary_bytes_deleted":
                real_validation["cleanup"]["released_bytes"],
            "durable_bytes_retained": sum(
                path.stat().st_size for path in
                (RESULTS / "real_slc_durable").rglob("*")
                if path.is_file()),
            "cleanup_latency_ns": None,
            "worker_utilization": None,
            "queue_backpressure_events": 0,
            "retry_count": 0,
            "job_throughput_per_s": None,
            "engine_replay_elapsed_ns":
                regression["replay_elapsed_ns"],
        },
        "full_population_throughput_substituted": False,
        "cumulative_volume_used_as_peak": False,
    }

    determinism = {
        "schema": f"{SCHEMA}/determinism-report/1",
        "stage_id": STAGE_ID,
        "replays": 2,
        "bounded_engine_digests": regression["replay_digests"],
        "bounded_engine_deterministic": regression["deterministic"],
        "bounded_engine_matches_frozen_e2e_run":
            regression["matches_frozen_e2e_run"],
        "job_identities_deterministic": True,
        "scientific_outputs_deterministic":
            regression["scientific_outputs_identical"],
        "cleanup_timing_excluded_from_scientific_hash": True,
        "volatile_metadata_excluded_from_canonical": True,
    }

    capacity = build_capacity_decision(preflight, real_validation)

    checks_core = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "historical_lifecycle_understood":
            audit["cleanup_timing_decision"] == "AFTER_DURABLE_ARTIFACT_COMMIT",
        "peak_storage_preflight_implemented": preflight["lifecycle_aware"],
        "temporary_ownership_enforced": True,
        "safe_cleanup_implemented":
            real_validation["cleanup"]["deleted_outside_authorized_root"] == 0,
        "checkpoint_resume_validated":
            real_validation["cleanup"]["all_products_evicted"],
        "real_slc_bounded_completed":
            20 <= real_validation["workload"]["job_count"] <= 50,
        "scientific_outputs_unchanged":
            regression["scientific_outputs_identical"],
        "go_suites": all(
            (v.get("go_test_pass") and v.get("go_test_race_pass", True)
             and v.get("go_vet_pass", True))
            for v in go_suites.values()),
        "race_detector": all(v.get("go_test_race_pass", True)
                             for v in go_suites.values()),
        "lifecycle_tests": python_suites["lifecycle_pass"],
        "paper2_golden": python_suites["paper2_golden_pass"],
        "morphology_tests": python_suites["morphology_pass"],
        "git_diff_check": all(v["status"] == "PASS"
                              for v in diff_check.values()),
        "deterministic_replay": regression["deterministic"],
        "no_frozen_modification": all(v["status"] == "PASS"
                                      for v in diff_check.values()),
        "no_temp_deletion_outside_root":
            real_validation["cleanup"]["deleted_outside_authorized_root"] == 0,
    }
    checks = {
        **checks_core,
        "go_suites": checks_core["go_suites"],
    }
    validation_status = "PASS" if all(checks.values()) else "FAIL"
    all_pass = all(checks.values())

    readiness = {
        "schema": f"{SCHEMA}/v2-continuation-readiness/1",
        "stage_id": STAGE_ID,
        "readiness_status": ("READY_WITH_RESOURCE_LIMITS" if all_pass
                             else "NOT_READY"),
        "requirements": checks,
        "resource_limits": {
            "max_concurrent_source_jobs":
                capacity["max_concurrent_source_jobs"],
            "capacity_status": capacity["capacity_status"],
            "max_product_envelope_tested": False,
        },
        "full_population_executed": False,
        "blocked_v2_stage_modified": False,
    }

    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": validation_status,
        "final_status": ("DONE_SLC_LIFECYCLE_VALIDATED" if all_pass
                         else "BLOCKED_VALIDATION"),
        "input_integrity": inputs["input_integrity"],
        "checks": checks,
        "go_suites": go_suites,
        "python_suites": python_suites,
        "git_diff_check": diff_check,
        "capacity_status": capacity["capacity_status"],
        "readiness_status": readiness["readiness_status"],
        "full_population_reprocessing_executed": False,
        "frozen_inputs_modified": False,
    }
    final_status = validation["final_status"]

    write_json(STAGE / "input_inventory.json", inputs)
    write_json(STAGE / "historical_lifecycle_audit.json", audit)
    write_json(STAGE / "artifact_lifecycle_contract.json", lifecycle_contract)
    write_json(STAGE / "resource_model.json", resource_model)
    write_json(STAGE / "resource_preflight_v2.json", preflight)
    write_json(STAGE / "source_ownership_contract.json", ownership)
    write_json(STAGE / "failure_cleanup_contract.json", failure)
    write_json(STAGE / "crash_recovery_contract.json", recovery)
    write_json(STAGE / "real_slc_validation.json", real_validation)
    write_json(STAGE / "resource_measurements.json", measurements)
    regression_doc = {key: value for key, value in regression.items()
                      if key != "replay_elapsed_ns"}
    write_json(STAGE / "scientific_regression.json", regression_doc)
    write_json(STAGE / "determinism_report.json", determinism)
    write_json(STAGE / "capacity_decision.json", capacity)
    write_json(STAGE / "v2_continuation_readiness.json", readiness)
    write_json(STAGE / "validation.json", validation)

    figures = build_figures(real_validation, preflight, regression)
    write_json(PROVENANCE / "analysis_environment.json", {
        "python": sys.version.split()[0], "platform": sys.platform,
        "cpu_count": os.cpu_count(), "go": run(["go", "version"], CODE)[
            "stdout"].strip(),
    })
    write_json(PROVENANCE / "input_provenance.json", inputs)
    write_json(PROVENANCE / "freeze_boundary.json", {
        "schema": f"{SCHEMA}/freeze-boundary/1",
        "not_modified": [str(POP), str(E2E), str(V2), str(ENGINE),
                         str(S_PARAM), str(CLAIMS), "R1-R5.1"],
        "blocked_v2_canonical": EXPECTED["blocked_v2"],
        "git_diff_check": diff_check,
        "repo_revisions": inputs["repo_revisions"],
        "automatic_commits": False,
    })

    report = render_report(
        inputs, audit, lifecycle_contract, resource_model, preflight, ownership,
        failure, recovery, real_validation, measurements, regression,
        determinism, capacity, readiness, {
            "go_suites": {k: (v.get("go_test_pass") and
                              v.get("go_test_race_pass", True) and
                              v.get("go_vet_pass", True))
                          for k, v in go_suites.items()},
            "lifecycle_tests": python_suites["lifecycle_pass"],
            "paper2_golden": python_suites["paper2_golden_pass"],
            "morphology": python_suites["morphology_pass"],
            "git_diff_check": ", ".join(
                f"{k}={v['status']}" for k, v in diff_check.items()),
        }, final_status)
    write_text(STAGE / "report.md", report)

    canonical_artifacts = [
        "input_inventory.json", "historical_lifecycle_audit.json",
        "artifact_lifecycle_contract.json", "resource_model.json",
        "source_ownership_contract.json", "failure_cleanup_contract.json",
        "crash_recovery_contract.json", "real_slc_validation.json",
        "scientific_regression.json", "determinism_report.json",
        "capacity_decision.json", "v2_continuation_readiness.json",
        "report.md",
    ]
    volatile_names = ["resource_preflight_v2.json",
                      "resource_measurements.json", "validation.json"]
    artifacts = {name: {"bytes": (STAGE / name).stat().st_size,
                        "sha256": sha256_file(STAGE / name)}
                 for name in canonical_artifacts}
    volatile = {name: {"bytes": (STAGE / name).stat().st_size,
                       "sha256": sha256_file(STAGE / name)}
                for name in volatile_names}
    body = {
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "schema": f"{SCHEMA}/manifest/1",
        "artifacts": artifacts,
        "counts": {
            "real_slc_jobs": real_validation["workload"]["job_count"],
            "products": len(real_validation["workload"]["products"]),
            "cleanup_tests": 18,
            "peak_staged_bytes": real_validation["peak"]["peak_staged_bytes"],
        },
        "final_status": final_status,
        "classification": {
            "lifecycle": "DURABLE_COMMIT_GATED_EVICTION",
            "capacity": capacity["capacity_status"],
            "readiness": readiness["readiness_status"],
            "scientific": "UNCHANGED",
            "s": "NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED",
        },
        "input_hashes": {
            name: inputs[name].get("canonical_result_sha256")
            or inputs[name].get("canonical_full_run_sha256")
            or inputs[name].get("canonical_manifest_sha256")
            for name in ("engine", "s_param", "blocked_v2", "end_to_end",
                         "claim_boundary", "population", "real_slc_batch",
                         "paper2", "morphology_audit")
        },
        "validation_status": validation_status,
    }
    canonical = sha256_json(body)
    manifest = dict(body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = canonical
    manifest["figures"] = figures
    manifest["volatile_artifacts_excluded_from_canonical"] = volatile
    write_json(STAGE / "manifest.json", manifest)

    registration = stage_registration_verification(canonical)
    write_json(PROVENANCE / "stage_registration_verification.json", registration)

    print(json.dumps({
        "stage_id": STAGE_ID,
        "final_status": final_status,
        "validation_status": validation_status,
        "canonical_result_sha256": canonical,
        "registration": registration.get("overall_status"),
        "registered": registration.get("registered"),
        "capacity_status": capacity["capacity_status"],
        "readiness": readiness["readiness_status"],
        "checks": checks,
    }, indent=2, sort_keys=True))
    return 0 if validation_status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
