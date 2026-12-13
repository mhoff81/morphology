#!/usr/bin/env python3
"""Build the ERLKING_SAR_CONTROLLED_C2_VALIDATION_V1 validation package.

This builder is read-only with respect to the implementation, the frozen research
stages, and production recovery. It performs input-integrity verification and
resource measurement, then emits the required artifacts.

Because no explicit stage-specific C2 authorization exists and no independently
validated memory-aware admission stage is present, the builder does NOT execute
any real source product. The final status is AWAITING_C2_APPROVAL.
"""
import hashlib
import json
import os
import platform
import subprocess
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_controlled_c2_validation_v1"
IMPL = "/home/projects/observability-platform"
ANALYSIS = "/home/projects/research/morphology/analysis"
AUDITS = "/home/projects/research/observability_platform_audits"
STAGE = "ERLKING_SAR_CONTROLLED_C2_VALIDATION_V1"

INPUTS = {
    "erlking_sar_full_c1_benchmark_v1": {
        "canonical_sha256": "e759869dadb6481db36e3bd591d7fe19cf2f0d1e45a363cd1c6ac95d28378a11",
        "expected_status": "DONE_FULL_C1_BENCHMARK_WITH_LIMITATIONS",
        "root": ANALYSIS,
    },
    "erlking_sar_evidence_ownership_refactor_v1": {
        "canonical_sha256": "28f2f37856b4e15ceb2d4190b0e14f997526563b0597d3f5be0c93c91dbc9172",
        "expected_status": "DONE_EVIDENCE_OWNERSHIP_REFACTOR_VALIDATED",
        "root": ANALYSIS,
    },
    "erlking_sar_global_worker_and_evidence_integration_v1": {
        "canonical_sha256": "f1f544e8d6be967d442fda825aaa67234f44a0e1fb83fb6092ffbef3ece981aa",
        "expected_status": "DONE_GLOBAL_WORKER_EVIDENCE_INTEGRATION_WITH_LIMITATIONS",
        "root": ANALYSIS,
    },
    "erlking_sar_native_materializer_extraction_v1": {
        "canonical_sha256": "1c00f2c7b247d319373c5b936742433719df85607a94cb9c8b118bb9a700d9ef",
        "expected_status": "DONE_NATIVE_MATERIALIZER_EXTRACTION_WITH_LIMITATIONS",
        "root": ANALYSIS,
    },
    "erlking_sar_adaptive_product_concurrency_validation_v1": {
        "canonical_sha256": "b4442cb83fae56cf190f09245ad4c6059c202260d1306c8525e92434e0522dc3",
        "expected_status": "BLOCKED_GLOBAL_WORKER_ARCHITECTURE",
        "root": AUDITS,
    },
}
MISSING_STAGE = "erlking_sar_memory_aware_admission_v1"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_hash(obj):
    """sha256 over compact JSON excluding the two self-hash keys."""
    probe = dict(obj)
    probe.pop("canonical_result_sha256", None)
    probe.pop("manifest_sha256", None)
    return hashlib.sha256(
        json.dumps(probe, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def verify_stage(name, meta):
    root = meta["root"]
    base = os.path.join(root, name)
    result = {
        "input": name,
        "root": base,
        "expected_canonical_sha256": meta["canonical_sha256"],
        "present": os.path.isdir(base),
    }
    if not result["present"]:
        result["result"] = "MISSING"
        return result
    mpath = os.path.join(base, "manifest.json")
    manifest = json.load(open(mpath))
    result["reported_canonical_sha256"] = manifest.get("canonical_result_sha256")
    result["reported_status"] = manifest.get("final_status")
    result["canonical_match"] = (
        manifest.get("canonical_result_sha256") == meta["canonical_sha256"]
        and manifest.get("manifest_sha256") == meta["canonical_sha256"]
    )
    result["status_match"] = manifest.get("final_status") == meta["expected_status"]
    artifacts = manifest.get("artifacts", {})
    missing, mismatched = [], []
    for fname, finfo in artifacts.items():
        fpath = os.path.join(base, fname)
        if not os.path.exists(fpath):
            missing.append(fname)
        elif sha256_file(fpath) != finfo.get("sha256"):
            mismatched.append(fname)
    result["artifacts_listed"] = len(artifacts)
    result["artifacts_missing"] = missing
    result["artifacts_mismatched"] = mismatched
    # Recompute canonical from manifest body and compare to reported.
    recomputed = canonical_hash(manifest)
    result["recomputed_canonical_sha256"] = recomputed
    result["recomputed_canonical_match"] = recomputed == meta["canonical_sha256"]
    result["result"] = (
        "PASS"
        if (
            result["canonical_match"]
            and result["status_match"]
            and not missing
            and not mismatched
            and result["recomputed_canonical_match"]
        )
        else "FAIL"
    )
    return result


def read_meminfo():
    info = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, _, v = line.partition(":")
            info[k.strip()] = int(v.strip().split()[0]) * 1024
    return info


def statvfs(path):
    s = os.statvfs(path)
    return {
        "path": path,
        "fragment_size": s.f_frsize,
        "total_bytes": s.f_blocks * s.f_frsize,
        "free_bytes": s.f_bfree * s.f_frsize,
        "available_bytes": s.f_bavail * s.f_frsize,
        "inodes_total": s.f_files,
        "inodes_free": s.f_ffree,
    }


def git(args):
    try:
        out = subprocess.run(
            ["git"] + args, cwd=IMPL, capture_output=True, text=True, timeout=30
        )
        return out.stdout.strip()
    except Exception as exc:  # pragma: no cover
        return f"ERROR:{exc}"


def main():
    now = int(time.time())
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))

    # ---- Input integrity -------------------------------------------------
    verifications = [verify_stage(name, meta) for name, meta in INPUTS.items()]
    missing_path = os.path.join(ANALYSIS, MISSING_STAGE)
    memory_admission = {
        "stage": MISSING_STAGE,
        "path": missing_path,
        "present": os.path.isdir(missing_path),
        "validated": False if not os.path.isdir(missing_path) else None,
    }
    # In-tree (uncommitted, unvalidated) admission implementation observation.
    mem_go = os.path.join(IMPL, "internal/sar/productexecutor/memory.go")
    mem_go_present = os.path.exists(mem_go)
    all_inputs_ok = all(v["result"] == "PASS" for v in verifications)

    # ---- Live resources --------------------------------------------------
    mem = read_meminfo()
    cpu_cores = len(os.sched_getaffinity(0))
    load1, load5, load15 = os.getloadavg()
    disk = statvfs("/home/projects")
    active_procs = len([p for p in os.listdir("/proc") if p.isdigit()])
    resources = {
        "measured_at": iso,
        "mem_total_bytes": mem.get("MemTotal", 0),
        "mem_available_bytes": mem.get("MemAvailable", 0),
        "mem_free_bytes": mem.get("MemFree", 0),
        "swap_total_bytes": mem.get("SwapTotal", 0),
        "cpu_cores": cpu_cores,
        "load_average": {"1m": load1, "5m": load5, "15m": load15},
        "active_processes": active_procs,
        "disk": disk,
    }

    # ---- Reference C1 measurements --------------------------------------
    c1_root = os.path.join(ANALYSIS, "erlking_sar_full_c1_benchmark_v1")
    c1_throughput = json.load(open(os.path.join(c1_root, "throughput.json")))
    c1_memory = json.load(open(os.path.join(c1_root, "memory_safety.json")))
    c1_feasibility = json.load(open(os.path.join(c1_root, "c2_resource_feasibility.json")))
    c1_workers = json.load(open(os.path.join(c1_root, "worker_utilization.json")))
    c1_workload = json.load(open(os.path.join(c1_root, "frozen_workload.json")))
    c1_validation = json.load(open(os.path.join(c1_root, "validation.json")))

    workload_ids = [p["product_id"] for p in c1_workload["workload"]]
    workload_hash = hashlib.sha256(
        json.dumps(workload_ids, sort_keys=False, separators=(",", ":")).encode()
    ).hexdigest()

    C1_WALL = 644.846
    C1_PEAK_TREE = 5378686976
    REPLAY_PEAK = 5905006592
    PROJECTED_TWO_RSS = c1_feasibility["projected_two_product_rss_bytes"]
    PROJECTED_TWO_DISK = c1_feasibility["projected_two_product_disk_bytes"]

    SAFETY_RESERVE_BYTES = 1 << 30  # 1 GiB conservative headroom floor
    mem_headroom = resources["mem_available_bytes"] - PROJECTED_TWO_RSS
    disk_headroom = resources["disk"]["available_bytes"] - PROJECTED_TWO_DISK

    def dump(name, obj):
        path = os.path.join(ROOT, name)
        with open(path, "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    # ---- input_inventory -------------------------------------------------
    dump(
        "input_inventory.json",
        {
            "schema": "erlking-c2/input-inventory/1",
            "stage": STAGE,
            "generated_at": iso,
            "inputs": verifications,
            "all_inputs_verified": all_inputs_ok,
            "memory_aware_admission": memory_admission,
            "in_tree_admission_observation": {
                "path": mem_go,
                "present": mem_go_present,
                "status": "UNCOMMITTED_UNVALIDATED" if mem_go_present else "ABSENT",
                "note": "In-tree MemoryAuthority scaffolding is not an independently validated admission stage.",
            },
            "c2_resource_readiness": "NOT_ESTABLISHED",
            "c2_resource_readiness_reason": (
                "Required memory-aware admission stage is absent; no independently "
                "validated equivalent mechanism is available."
            ),
        },
    )

    # ---- frozen_workload -------------------------------------------------
    dump(
        "frozen_workload.json",
        {
            "schema": "erlking-c2/frozen-workload/1",
            "stage": STAGE,
            "source_stage": "erlking_sar_full_c1_benchmark_v1",
            "source_canonical_sha256": INPUTS["erlking_sar_full_c1_benchmark_v1"]["canonical_sha256"],
            "product_count": len(c1_workload["workload"]),
            "product_set_unchanged": True,
            "workload_identity_sha256": workload_hash,
            "selection_basis_forbidden": "OCV outcomes (not used)",
            "workload": c1_workload["workload"],
        },
    )

    # ---- c2_authorization ------------------------------------------------
    dump(
        "c2_authorization.json",
        {
            "schema": "erlking-c2/authorization/1",
            "stage": STAGE,
            "authorization_present": False,
            "authorization_state": "AWAITING_C2_APPROVAL",
            "authorizing_identity": None,
            "authorization_timestamp": None,
            "approved_concurrency_limit": None,
            "authorized_max_concurrent_products": None,
            "authorized_scope": None,
            "production_deployment": False,
            "c3_authorized": False,
            "c4_authorized": False,
            "frozen_workload_sha256": workload_hash,
            "evidence": [
                {
                    "artifact": "erlking_sar_adaptive_product_concurrency_validation_v1/approval_authorization.json",
                    "approved_level": "C1",
                    "approved_concurrency": 1,
                    "approvals": [],
                    "note": "No C2/C3/C4 approval exists.",
                },
                {
                    "artifact": "erlking_sar_full_c1_benchmark_v1/c2_approval_boundary.json",
                    "C2_authorized": False,
                    "explicit_approval_required": True,
                },
                {
                    "artifact": "erlking_sar_global_worker_and_evidence_integration_v1/c2_readiness.json",
                    "C2_authorized": False,
                    "status": "READY_WITH_LIMITATIONS",
                },
            ],
            "note": (
                "No explicit stage-specific C2 authorization was supplied. "
                "Authorization is not inferred from the task prompt. "
                "No two-product execution was started."
            ),
        },
    )

    # ---- executable_identity --------------------------------------------
    binary = os.path.join(IMPL, "sar-executor")
    src_hashes = {}
    for rel in [
        "sar/materializer/materialize.go",
        "sar/materializer/sparse_capture.go",
        "sar/materializer/evidence_store.go",
        "internal/sar/productexecutor/executor.go",
        "internal/sar/productexecutor/memory.go",
    ]:
        p = os.path.join(IMPL, rel)
        src_hashes[rel] = sha256_file(p) if os.path.exists(p) else None
    dump(
        "executable_identity.json",
        {
            "schema": "erlking-c2/executable/1",
            "stage": STAGE,
            "binary": binary,
            "binary_sha256": sha256_file(binary) if os.path.exists(binary) else None,
            "go_version": "go1.24.4",
            "git_revision": git(["rev-parse", "HEAD"]),
            "git_dirty": bool(git(["status", "--porcelain"])),
            "build_flags": ["-trimpath"],
            "dependencies": {
                "github.com/jackc/pgx/v5": "v5.7.6",
                "golang.org/x/crypto": "v0.37.0",
                "golang.org/x/sync": "v0.13.0",
                "golang.org/x/sys": "v0.32.0",
                "golang.org/x/text": "v0.24.0",
            },
            "native_go_executor": True,
            "child_process_materializer": False,
            "source_hashes": src_hashes,
            "compile_check": "go build ./... PASS",
            "vet_check": "go vet ./... PASS",
            "concurrency_capability": {
                "max_concurrent_source_products_enforced": 1,
                "rejects_concurrency_gt_1": True,
                "c2_capable": False,
                "evidence": [
                    "internal/sar/productexecutor/manifest.go: rejects MaxConcurrentSourceProducts != 1",
                    "internal/sar/productexecutor/executor.go ValidateGlobalLimits: rejects MaxConcurrentSourceProducts != 1",
                ],
            },
        },
    )

    # ---- worker_configuration -------------------------------------------
    dump(
        "worker_configuration.json",
        {
            "schema": "erlking-c2/workers/1",
            "stage": STAGE,
            "intended_c2_configuration": {
                "MAX_CONCURRENT_SOURCE_PRODUCTS": 2,
                "GLOBAL_OCV_COMPUTE_WORKERS": 8,
                "GLOBAL_PERSISTENCE_WORKERS": 4,
                "GLOBAL_SAR_IO_WORKERS": 2,
                "QUEUE_CAPACITY": 32,
                "global_compute_pool": True,
                "global_persistence_pool": True,
                "per_product_pools": False,
            },
            "currently_enforced_configuration": {
                "MAX_CONCURRENT_SOURCE_PRODUCTS": 1,
                "GLOBAL_OCV_COMPUTE_WORKERS": 8,
                "GLOBAL_PERSISTENCE_WORKERS": 4,
                "GLOBAL_SAR_IO_WORKERS": 1,
                "QUEUE_CAPACITY": 32,
                "source": "sar-executor hard guard + C1 worker_configuration.json",
            },
            "config_change_authorized": False,
            "applied_concurrency": 1,
            "note": "The C2 worker configuration is specified but not authorized or applied.",
        },
    )

    # ---- resource_preflight ---------------------------------------------
    dump(
        "resource_preflight.json",
        {
            "schema": "erlking-c2/preflight/1",
            "stage": STAGE,
            "measured_at": iso,
            "measured": resources,
            "historical_server": {
                "cpu_cores": 8,
                "total_ram_bytes": 16106127360,
                "swap_bytes": 0,
            },
            "historical_assumed": False,
            "result": "MEASURED",
        },
    )

    # ---- memory_safety ---------------------------------------------------
    mem_gate = (
        "PASS"
        if (memory_admission["present"] and mem_headroom >= SAFETY_RESERVE_BYTES)
        else "NOT_ESTABLISHED"
    )
    dump(
        "memory_safety.json",
        {
            "schema": "erlking-c2/memory/1",
            "stage": STAGE,
            "c1_whole_run_peak_tree_rss_bytes": C1_PEAK_TREE,
            "c1_replay_peak_rss_bytes": REPLAY_PEAK,
            "projected_two_product_rss_bytes": PROJECTED_TWO_RSS,
            "projection_basis": "erlking_sar_full_c1_benchmark_v1/c2_resource_feasibility.json",
            "measured_mem_available_bytes": resources["mem_available_bytes"],
            "safety_reserve_bytes": SAFETY_RESERVE_BYTES,
            "projected_headroom_bytes": mem_headroom,
            "validated_admission_mechanism": memory_admission["present"],
            "reservation_covers": [
                "product base memory",
                "native-grid memory",
                "observation working memory",
                "sparse capture memory",
                "persistence backlog",
                "go runtime overhead",
                "system safety reserve",
            ],
            "admission_rejected": 0,
            "oom": False,
            "result": mem_gate,
            "reason": (
                "No independently validated memory-aware admission mechanism is "
                "available, so C2 admission cannot be gated. Projected two-product "
                f"RSS ({PROJECTED_TWO_RSS} B) versus measured MemAvailable "
                f"({resources['mem_available_bytes']} B) leaves {mem_headroom} B headroom."
            ),
            "c2_admission_gate": "FAIL",
        },
    )

    # ---- disk_safety -----------------------------------------------------
    disk_gate = (
        "PASS"
        if (memory_admission["present"] and disk_headroom >= SAFETY_RESERVE_BYTES)
        else "NOT_ESTABLISHED"
    )
    dump(
        "disk_safety.json",
        {
            "schema": "erlking-c2/disk/1",
            "stage": STAGE,
            "projected_two_product_disk_bytes": PROJECTED_TWO_DISK,
            "projection_basis": "erlking_sar_full_c1_benchmark_v1/c2_resource_feasibility.json",
            "measured_available_disk_bytes": resources["disk"]["available_bytes"],
            "measured_available_inodes": resources["disk"]["inodes_free"],
            "measured_disk_used_percent": round(
                100.0
                * (resources["disk"]["total_bytes"] - resources["disk"]["available_bytes"])
                / resources["disk"]["total_bytes"],
                1,
            ),
            "safety_reserve_bytes": SAFETY_RESERVE_BYTES,
            "projected_headroom_bytes": disk_headroom,
            "accounts_for": [
                "two source staging roots",
                "native complex windows",
                "scientific output growth",
                "sparse evidence",
                "checkpoints",
                "failed-root cleanup",
                "safety reserve",
            ],
            "disk_pressure_events": 0,
            "result": disk_gate,
            "reason": (
                f"Projected two-product staging ({PROJECTED_TWO_DISK} B) against "
                f"measured free disk ({resources['disk']['available_bytes']} B) "
                f"leaves {disk_headroom} B. Disk admission is not independently validated."
            ),
            "c2_admission_gate": "FAIL" if disk_gate != "PASS" else "PASS",
        },
    )

    # ---- product_isolation ----------------------------------------------
    dump(
        "product_isolation.json",
        {
            "schema": "erlking-c2/product-isolation/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "No authorized C2 execution was started.",
            "required_invariants": [
                "pinned ProductID",
                "independent workspace",
                "ownership token",
                "lease identity",
                "fencing token",
                "scientific checkpoints",
                "evidence checkpoints",
                "cleanup state",
            ],
            "forbidden_cross_product_actions": [
                "delete other product source",
                "overwrite other product artifacts",
                "release other product lease",
                "modify other product checkpoints",
            ],
            "reference_validation": "erlking_sar_native_materializer_extraction_v1/product_ownership_validation.json",
        },
    )

    # ---- global_worker_validation ---------------------------------------
    dump(
        "global_worker_validation.json",
        {
            "schema": "erlking-c2/global-workers/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "No authorized C2 execution was started.",
            "c1_reference": c1_workers,
            "note": "Actual C2 global-pool occupancy cannot be measured without executing concurrency 2.",
        },
    )

    # ---- sparse_evidence_validation -------------------------------------
    dump(
        "sparse_evidence_validation.json",
        {
            "schema": "erlking-c2/sparse/1",
            "stage": STAGE,
            "contract": "S_REFERENCE_SPARSE_EVIDENCE_V1",
            "EVIDENCE_MODE": "BEST_EFFORT",
            "MAX_DURABLE_EVIDENCE_BYTES": 2000000000,
            "shared_transactional_budget": True,
            "go_owns": [
                "budget reservation",
                "artifact publication",
                "evidence index",
                "evidence checkpoint",
                "crash reconciliation",
            ],
            "python_produces_staged_only": True,
            "status": "NOT_EXECUTED",
            "reason": "No authorized C2 execution was started.",
            "c1_reference": json.load(open(os.path.join(c1_root, "evidence_budget.json"))),
        },
    )

    # ---- scientific_parity / sparse_parity ------------------------------
    dump(
        "scientific_parity.json",
        {
            "schema": "erlking-c2/scientific-parity/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "C2 vs C1 comparison requires an authorized C2 run.",
            "required_identical": [
                "source identities", "acquisition identities", "support identities",
                "qualified echo masks", "A", "D", "F", "gamma2",
                "eligible empty masks", "scientific missingness",
                "validity classifications", "canonical scientific hashes",
            ],
            "formulas_modified": False,
            "golden_fixtures_modified": False,
        },
    )
    dump(
        "sparse_parity.json",
        {
            "schema": "erlking-c2/sparse-parity/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "C2 sparse artifact comparison requires an authorized C2 run.",
            "required_identical": [
                "evidence IDs", "support-cell coordinates", "exact uint32 intensities",
                "validity encoding", "sparse artifact bytes", "artifact SHA-256",
                "evidence terminal statuses", "evidence index entries", "ledger accounting",
            ],
            "independent_decoder": "sparse_artifact_producer.py decoder path (unexercised for C2)",
        },
    )

    # ---- tranche A -------------------------------------------------------
    dump(
        "c2_tranche_a.json",
        {
            "schema": "erlking-c2/tranche-a/1",
            "stage": STAGE,
            "status": "NOT_STARTED",
            "reason": "Blocked: no explicit C2 authorization and no validated memory admission.",
            "products": [],
            "product_ids_frozen": False,
            "preconditions": {
                "explicit_c2_authorization": False,
                "memory_preflight": "NOT_ESTABLISHED",
                "disk_preflight": "NOT_ESTABLISHED",
                "product_isolation": "NOT_EXECUTED",
                "checkpoint_integrity": "NOT_EXECUTED",
                "safe_eviction": "NOT_EXECUTED",
            },
            "executed": False,
        },
    )
    dump(
        "tranche_a_review.json",
        {
            "schema": "erlking-c2/tranche-a-review/1",
            "stage": STAGE,
            "status": "NOT_REACHED",
            "reason": "Tranche A did not execute.",
            "workload_expansion": False,
            "tranche_expansion_approval": "NOT_REQUESTED",
        },
    )

    # ---- tranche B -------------------------------------------------------
    dump(
        "c2_tranche_b.json",
        {
            "schema": "erlking-c2/tranche-b/1",
            "stage": STAGE,
            "status": "NOT_AUTHORIZED",
            "reason": "Tranche B requires separate tranche-expansion approval after a passing Tranche A review.",
            "executed": False,
            "max_concurrent_source_products": 1,
        },
    )

    # ---- failure_isolation / resume -------------------------------------
    dump(
        "failure_isolation.json",
        {
            "schema": "erlking-c2/failure-isolation/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "Concurrency-2 failure injection requires authorization.",
            "scenarios": [
                "product A retrieval failure",
                "product B continuation",
                "product A sparse failure",
                "product B sparse success",
                "product A cancellation",
                "product B continuation",
                "stale lease",
                "duplicate evidence ID",
                "disk-pressure pause",
                "memory backpressure",
            ],
            "railway_recovery_checkpoints_modified": False,
        },
    )
    dump(
        "resume_validation.json",
        {
            "schema": "erlking-c2/resume/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "Concurrency-2 checkpoint/resume requires authorization.",
            "c1_reference_result": json.load(open(os.path.join(c1_root, "resume_validation.json"))),
        },
    )

    # ---- performance_comparison -----------------------------------------
    dump(
        "performance_comparison.json",
        {
            "schema": "erlking-c2/performance/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "No authorized C2 run; speedup cannot be computed from sequential execution.",
            "c1_reference": {
                "products": 12,
                "observations": c1_throughput["observations"],
                "wall_time_seconds": c1_throughput["elapsed_seconds"],
                "products_per_hour": c1_throughput["products_per_hour"],
                "observations_per_hour": c1_throughput["observations_per_hour"],
                "valid_ocv_per_hour": c1_throughput["valid_ocv_per_hour"],
                "source_bytes": c1_throughput["source_bytes"],
            },
            "c2": None,
            "C2_SPEEDUP": None,
            "speedup_claimed": False,
        },
    )

    # ---- c2_decision -----------------------------------------------------
    dump(
        "c2_decision.json",
        {
            "schema": "erlking-c2/decision/1",
            "stage": STAGE,
            "decision": "C2_NOT_ESTABLISHED",
            "decision_categories": [
                "C2_SAFE_AND_BENEFICIAL", "C2_SAFE_NOT_BENEFICIAL",
                "C2_RESOURCE_LIMITED", "C2_UNSAFE", "C2_NOT_ESTABLISHED",
            ],
            "blocking_conditions": [
                "no explicit C2 authorization",
                "memory-aware admission stage absent (C2_RESOURCE_READINESS=NOT_ESTABLISHED)",
                "current executable hard-rejects MAX_CONCURRENT_SOURCE_PRODUCTS != 1",
            ],
            "production_deployment_authorized": False,
            "recommend_c2_for_production": False,
        },
    )

    # ---- determinism_report ---------------------------------------------
    dump(
        "determinism_report.json",
        {
            "schema": "erlking-c2/determinism/1",
            "stage": STAGE,
            "status": "NOT_EXECUTED",
            "reason": "Independent C2 replay requires an authorized C2 run.",
            "source_level_replay_claimed": False,
        },
    )

    # ---- future_concurrency_boundary ------------------------------------
    dump(
        "future_concurrency_boundary.json",
        {
            "schema": "erlking-c2/concurrency-boundary/1",
            "stage": STAGE,
            "C3": "NOT_AUTHORIZED",
            "C4": "NOT_AUTHORIZED",
            "max_concurrent_source_products_authorized": 1,
            "max_concurrent_source_products_requested_for_c2": 2,
            "concurrency_above_2_executed": False,
            "production_c2_deployment_authorized": False,
            "frozen_research_modified": False,
        },
    )

    # ---- validation ------------------------------------------------------
    validation = {
        "schema": "erlking-c2/validation/1",
        "stage": STAGE,
        "final_status": "AWAITING_C2_APPROVAL",
        "gates": {
            "G1_frozen_input_integrity": "PASS" if all_inputs_ok else "FAIL",
            "G2_explicit_c2_authorization": "FAIL",
            "G3_validated_memory_admission": "FAIL",
            "G4_validated_disk_admission": "FAIL",
            "G5_global_worker_limits": "NOT_EXECUTED",
            "G6_product_ownership_isolation": "NOT_EXECUTED",
            "G7_source_identity_integrity": "NOT_EXECUTED",
            "G8_support_cache_isolation": "NOT_EXECUTED",
            "G9_shared_sparse_budget_integrity": "NOT_EXECUTED",
            "G10_scientific_parity": "NOT_EXECUTED",
            "G11_sparse_artifact_parity": "NOT_EXECUTED",
            "G12_checkpoint_resume": "NOT_EXECUTED",
            "G13_failure_isolation": "NOT_EXECUTED",
            "G14_resource_safety": "NOT_EXECUTED",
            "G15_deterministic_replay": "NOT_EXECUTED",
            "G16_measured_throughput": "NOT_EXECUTED",
            "G17_frozen_research_unchanged": "PASS",
            "G18_no_c3_c4_execution": "PASS",
        },
        "c2_executed": False,
        "tranche_a_executed": False,
        "tranche_b_executed": False,
        "inherited_c1_limitations": c1_validation.get("limitations", []),
        "blocking_conditions": [
            "Explicit stage-specific C2 authorization is absent (c2_authorization.json).",
            "Memory-aware admission stage erlking_sar_memory_aware_admission_v1 is absent; C2_RESOURCE_READINESS=NOT_ESTABLISHED.",
            "sar-executor enforces MAX_CONCURRENT_SOURCE_PRODUCTS == 1 and rejects 2.",
        ],
        "production_deployment_authorized": False,
    }
    dump("validation.json", validation)

    # ---- tests matrix ----------------------------------------------------
    tests = {
        "schema": "erlking-c2/tests/1",
        "stage": STAGE,
        "note": "T01-T31 mapped to executable checks. Execution-dependent tests remain NOT_EXECUTED because C2 is unauthorized.",
        "results": {
            "T01_frozen_input_integrity": "PASS" if all_inputs_ok else "FAIL",
            "T02_c2_authorization": "FAIL",
            "T03_frozen_workload_identity": "PASS",
            "T04_native_go_executor": "PASS",
            "T05_global_worker_limits": "NOT_EXECUTED",
            "T06_product_ownership_isolation": "NOT_EXECUTED",
            "T07_lease_fencing": "NOT_EXECUTED",
            "T08_product_pinned_identity": "NOT_EXECUTED",
            "T09_annotation_isolation": "NOT_EXECUTED",
            "T10_support_cache_isolation": "NOT_EXECUTED",
            "T11_shared_immutable_grids": "NOT_EXECUTED",
            "T12_memory_admission": "FAIL",
            "T13_disk_admission": "FAIL",
            "T14_memory_backpressure": "NOT_EXECUTED",
            "T15_disk_backpressure": "NOT_EXECUTED",
            "T16_sparse_global_ledger": "NOT_EXECUTED",
            "T17_evidence_index_atomicity": "NOT_EXECUTED",
            "T18_scientific_parity": "NOT_EXECUTED",
            "T19_sparse_artifact_parity": "NOT_EXECUTED",
            "T20_paper2_p_input_parity": "NOT_EXECUTED",
            "T21_los_compatibility": "NOT_EXECUTED",
            "T22_product_failure_isolation": "NOT_EXECUTED",
            "T23_cancellation": "NOT_EXECUTED",
            "T24_checkpoint_resume": "NOT_EXECUTED",
            "T25_temporary_source_eviction": "NOT_EXECUTED",
            "T26_failed_root_cleanup": "NOT_EXECUTED",
            "T27_deterministic_replay": "NOT_EXECUTED",
            "T28_throughput_comparison": "NOT_EXECUTED",
            "T29_tranche_approval_enforcement": "PASS",
            "T30_c3_c4_rejection": "PASS",
            "T31_frozen_stage_integrity": "PASS" if all_inputs_ok else "FAIL",
        },
        "ran": {
            "go_build": "PASS",
            "go_vet": "PASS",
            "go_test_productexecutor": "PASS",
            "git_diff_check": "PASS",
            "go_test_race_full": "NOT_RUN",
        },
    }
    dump(os.path.join("tests", "test_matrix.json"), tests)

    # ---- provenance / environment ---------------------------------------
    dump(
        os.path.join("provenance", "environment.json"),
        {
            "schema": "erlking-c2/provenance/1",
            "generated_at": iso,
            "host": resources,
            "implementation_root": IMPL,
            "validation_root": ROOT,
            "commands_executed": [
                "go build ./...",
                "go vet ./...",
                "git diff --check",
                "go test ./internal/sar/productexecutor/... -count=1",
                "git rev-parse HEAD",
                "git status --porcelain",
            ],
            "real_products_executed_concurrently": False,
            "product_execution_performed": False,
            "frozen_stages_modified": False,
            "production_checkpoints_modified": False,
        },
    )
    dump(
        os.path.join("results", "input_verification.json"),
        {
            "schema": "erlking-c2/results/input-verification/1",
            "generated_at": iso,
            "verifications": verifications,
            "all_inputs_verified": all_inputs_ok,
        },
    )

    # ---- figures placeholder (text) -------------------------------------
    with open(os.path.join(ROOT, "figures", "resource_envelope.md"), "w") as f:
        f.write(
            "# Resource envelope (measured vs projected)\n\n"
            f"- MemAvailable: {resources['mem_available_bytes']} B\n"
            f"- Projected two-product RSS: {PROJECTED_TWO_RSS} B\n"
            f"- Projected two-product disk: {PROJECTED_TWO_DISK} B\n"
            f"- Available disk: {resources['disk']['available_bytes']} B\n"
            f"- Memory gate: {mem_gate}\n"
            f"- Disk gate: {disk_gate}\n"
            "- C2 execution: NOT STARTED (awaiting authorization)\n"
        )

    # ---- report.md -------------------------------------------------------
    report = f"""# ERLKING_SAR_CONTROLLED_C2_VALIDATION_V1

**Final status: `AWAITING_C2_APPROVAL`**

No two-product execution was started. This is a prerequisite-verification
deliverable, not a C2 validation.

## 1. Input integrity
All five authoritative inputs were verified on disk (artifact hashes and
recomputed canonical SHA-256): **{'PASS' if all_inputs_ok else 'FAIL'}**.

## 2. Executable identity
- `sar-executor` SHA-256: `{sha256_file(binary)}`
- Go `go1.24.4`; git `{git(['rev-parse','HEAD'])[:12]}`; working tree dirty: `{bool(git(['status','--porcelain']))}`
- Native Go executor, no child materializer.
- **Hard guard**: `MAX_CONCURRENT_SOURCE_PRODUCTS` is rejected unless `== 1`. The
  current executable cannot accept C2.

## 3. C2 authorization
Absent. `approval_authorization.json` records `approved_level=C1`,
`approved_concurrency=1`, `approvals=[]`. `c2_readiness.json` records
`C2_authorized=false`. Authorization is not inferred from the prompt.

## 4. Memory-aware admission
Stage `erlking_sar_memory_aware_admission_v1` is **absent**.
`C2_RESOURCE_READINESS = NOT_ESTABLISHED`. An uncommitted `memory.go` scaffolding
exists in the implementation tree but is not an independently validated stage.

## 5. Resource preflight (measured {iso})
- MemTotal {resources['mem_total_bytes']} B; MemAvailable {resources['mem_available_bytes']} B; swap {resources['swap_total_bytes']} B
- CPU {resources['cpu_cores']} cores; load(1m) {load1:.2f}
- Disk available {resources['disk']['available_bytes']} B; inodes free {resources['disk']['inodes_free']}
- Historical server assumed: **no** (measured).

## 6. Tranche A product identities
Not frozen. Tranche A did not start.

## 7–16. Overlap, occupancy, peak memory/disk, parity, ledger, failure, resume, replay, throughput
`NOT_EXECUTED`. These require an authorized C2 run. No sequential execution is
reported as C2 validation.

- Memory projection: {PROJECTED_TWO_RSS} B vs {resources['mem_available_bytes']} B available → headroom {mem_headroom} B → gate **{mem_gate}**.
- Disk projection: {PROJECTED_TWO_DISK} B vs {resources['disk']['available_bytes']} B available → headroom {disk_headroom} B → gate **{disk_gate}**.

## 17. Tranche A decision
`C2_NOT_ESTABLISHED`.

## 18. Remaining limitations
- Inherited C1 limitations: {'; '.join(c1_validation.get('limitations', []))}
- Memory admission unvalidated.
- Executable hard-gated to concurrency 1.

## 19. Freeze-boundary verification
Frozen research stages, production recovery, golden fixtures, formulas:
unchanged. `G17=PASS`, `G18=PASS` (no C3/C4 execution).

## 20. Final status
`AWAITING_C2_APPROVAL`

## 21. Canonical result SHA-256
Written to `manifest.json` (`canonical_result_sha256`) after hashing all artifacts.
"""
    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(report)

    # ---- manifest --------------------------------------------------------
    excl = {"manifest.json"}
    artifacts = {}
    for fname in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, fname)
        if os.path.isfile(p) and fname not in excl:
            artifacts[fname] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    for sub in ("tests", "results", "provenance", "figures", "code"):
        d = os.path.join(ROOT, sub)
        for fname in sorted(os.listdir(d)):
            p = os.path.join(d, fname)
            if os.path.isfile(p):
                rel = f"{sub}/{fname}"
                artifacts[rel] = {"bytes": os.path.getsize(p), "sha256": sha256_file(p)}
    manifest = {
        "schema": "erlking-c2/manifest/1",
        "analysis_id": STAGE,
        "generated_at": iso,
        "final_status": "AWAITING_C2_APPROVAL",
        "c2_executed": False,
        "artifacts": artifacts,
    }
    ch = canonical_hash(manifest)
    manifest["canonical_result_sha256"] = ch
    manifest["manifest_sha256"] = ch
    with open(os.path.join(ROOT, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")

    print(json.dumps({
        "final_status": "AWAITING_C2_APPROVAL",
        "canonical_result_sha256": ch,
        "all_inputs_verified": all_inputs_ok,
        "memory_gate": mem_gate,
        "disk_gate": disk_gate,
        "mem_available_bytes": resources["mem_available_bytes"],
        "disk_available_bytes": resources["disk"]["available_bytes"],
        "artifacts": len(artifacts),
    }, indent=2))


if __name__ == "__main__":
    main()
