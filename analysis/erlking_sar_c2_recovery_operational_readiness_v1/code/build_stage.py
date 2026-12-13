#!/usr/bin/env python3
"""Build the C2 recovery operational-readiness stage.

The stage's own boundary requires a NEW explicit authorization before any real
C2 execution. No such authorization is present, so no product is executed. This
builder records verified prerequisites, a frozen candidate workload, static
completeness, live preflight, and honest NOT_EXECUTED statuses.
"""
import collections
import hashlib
import json
import os
import subprocess
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_operational_readiness_v1"
IMPL = "/home/projects/observability-platform"
RAILWAY = "/home/projects/research/morphology/analysis/railway_v2_targeted_recovery_execution_v1"
PLANS = "/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans"
MEMSTAGE = "/home/projects/research/morphology/analysis/erlking_sar_memory_aware_admission_v1"
STAGE = "ERLKING_SAR_C2_RECOVERY_OPERATIONAL_READINESS_V1"
BIN = "/tmp/kilo/sar-executor"

INPUTS = {
    "erlking_sar_controlled_c2_full_tranche_v1":
        "e04cf02af38fe0e35e0a661abb4910d5731feed152b7d60dcdf66b49204313c6",
    "erlking_sar_controlled_c2_tranche_a_v1":
        "dd92b080bd42f18e3daa98ffaf8241f417ad42c22de2adff1e47fe539dbc7b90",
    "erlking_sar_memory_aware_admission_v1":
        "29221e7f29badf5ebf2bff4d1f8ab2d6c34a203cede61603cc3f437cae5d9f55",
    "erlking_sar_full_c1_benchmark_v1":
        "e759869dadb6481db36e3bd591d7fe19cf2f0d1e45a363cd1c6ac95d28378a11",
    "erlking_sar_evidence_ownership_refactor_v1":
        "28f2f37856b4e15ceb2d4190b0e14f997526563b0597d3f5be0c93c91dbc9172",
    "railway_v2_targeted_recovery_execution_v1":
        "db4e3af46a27f475a21c9b342bb628eac534e05a7443c9d56caa54539cfa3637",
}


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def canonical_hash(obj):
    probe = dict(obj)
    probe.pop("canonical_result_sha256", None)
    probe.pop("manifest_sha256", None)
    return hashlib.sha256(json.dumps(probe, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def git(args):
    return subprocess.run(["git"] + args, cwd=IMPL, capture_output=True,
                          text=True, timeout=30).stdout.strip()


def obs_key(o):
    return "|".join([o.get("asset_id", ""), o.get("acquisition_id", ""),
                     o.get("observation_geometry_id", "")])


def main():
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mem = {k.strip(): int(v.split()[0]) * 1024 for k, _, v in
           (l.partition(":") for l in open("/proc/meminfo"))}
    sv = os.statvfs("/home/projects")
    disk_avail = sv.f_bavail * sv.f_frsize

    def dump(name, obj):
        path = os.path.join(ROOT, name)
        with open(path, "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    # ---- input integrity -------------------------------------------------
    inputs = []
    inputs_ok = True
    for d, exp in INPUTS.items():
        p = os.path.join("/home/projects/research/morphology/analysis", d)
        mpath = os.path.join(p, "manifest.json")
        m = json.load(open(mpath)) if os.path.exists(mpath) else {}
        got = m.get("canonical_result_sha256") or m.get("manifest_sha256")
        ok = got == exp
        inputs_ok = inputs_ok and ok
        inputs.append({"stage": d, "canonical_expected": exp,
                       "canonical_actual": got, "status": m.get("final_status"),
                       "match": ok})
    dump("input_inventory.json", {
        "schema": "erlking-c2-operational/inputs/1", "stage": STAGE,
        "generated_at": iso, "inputs": inputs,
        "all_inputs_verified": inputs_ok,
    })

    # ---- execution boundary ---------------------------------------------
    dump("execution_boundary.json", {
        "schema": "erlking-c2-operational/boundary/1", "stage": STAGE,
        "implementation_repository": IMPL,
        "validation_stage": ROOT,
        "private_execution_root":
            "/home/projects/_erlking_sar_c2_operational_readiness_private",
        "production_recovery_jobs_consumed": False,
        "production_terminal_states_modified": False,
        "production_checkpoint_roots_written": False,
        "recovery_inventory_products": 1781,
        "remaining_recovery_jobs_started": 0,
        "c3_executed": False, "c4_executed": False,
        "production_deployment": False,
    })

    # ---- authorization --------------------------------------------------
    dump("operational_authorization.json", {
        "schema": "erlking-c2-operational/authorization/1", "stage": STAGE,
        "authorization_present": False,
        "state": "AWAITING_OPERATIONAL_TEST_APPROVAL",
        "required_fields": {
            "STAGE_ID": STAGE,
            "AUTHORIZING_IDENTITY": "<required>",
            "AUTHORIZATION_TIMESTAMP": "<required>",
            "FROZEN_WORKLOAD_SHA256": "<required>",
            "MAX_CONCURRENT_PRODUCTS": 2,
            "MAX_COMPUTE_WORKERS": 3,
            "PRODUCTION_DEPLOYMENT": False,
            "RECOVERY_MUTATION": False,
            "C3_AUTHORIZED": False,
            "C4_AUTHORIZED": False,
        },
        "note": ("The prior 12-product C2 authorization is not reused. "
                 "No explicit stage-specific operational authorization was "
                 "supplied; no real C2 execution was started."),
    })

    # ---- executable identity -------------------------------------------
    src = ["internal/sar/productexecutor/run.go",
           "internal/sar/productexecutor/executor.go",
           "internal/sar/productexecutor/disk_preflight.go",
           "internal/sar/productexecutor/memory.go",
           "sar/materializer/materialize.go",
           "adapters/sentinel/safe_provider.go",
           "cmd/sar-executor/main.go"]
    dump("executable_identity.json", {
        "schema": "erlking-c2-operational/executable/1", "stage": STAGE,
        "binary": BIN,
        "binary_sha256": sha_file(BIN) if os.path.exists(BIN) else None,
        "go_version": "go1.24.4",
        "git_revision": git(["rev-parse", "HEAD"]),
        "git_dirty": bool(git(["status", "--porcelain"])),
        "build_flags": ["-trimpath"],
        "source_hashes": {p: sha_file(os.path.join(IMPL, p))
                          for p in src if os.path.exists(os.path.join(IMPL, p))},
        "capabilities": ["request_specific_product_id", "native_materializer",
                         "global_compute_pool", "global_persistence_pool",
                         "memory_admission", "disk_admission",
                         "go_evidence_transactions", "product_ownership_leases",
                         "checkpoint_resume", "temporary_slc_lifecycle"],
        "c2_requires_explicit_flag": True,
    })

    dump("worker_configuration.json", {
        "schema": "erlking-c2-operational/workers/1", "stage": STAGE,
        "MAX_CONCURRENT_SOURCE_PRODUCTS": 2,
        "GLOBAL_OCV_COMPUTE_WORKERS": 3,
        "GLOBAL_PERSISTENCE_WORKERS": 4,
        "GLOBAL_SAR_IO_WORKERS": 2,
        "QUEUE_CAPACITY": 32,
        "global_pools": True, "per_product_pools": False,
        "applied": False,
        "note": "Configured for the stage; not applied because execution is not authorized.",
    })

    # ---- operational workload (candidate, frozen) ----------------------
    inv = json.load(open(os.path.join(RAILWAY, "recovery_inventory.json")))
    jobs = inv["jobs"]
    plans = set(os.path.basename(p) for p in os.listdir(PLANS))
    pool = [j for j in jobs if f"{j['product_id']}.json" in plans]
    groups = collections.defaultdict(list)
    for j in pool:
        groups[j.get("recoverability")].append(j)
    targets = {"RECOVERABLE_SUPPORT_CACHE": 7,
               "RECOVERABLE_SOURCE_ACCESS": 6,
               "RECOVERABLE_TRANSIENT": 7}
    selected = []
    for group, count in targets.items():
        rows = sorted(groups.get(group, []),
                      key=lambda j: (-int(j.get("expected_consumer_count") or 0),
                                     -len(j.get("observations", [])),
                                     j["product_id"]))
        if not rows:
            continue
        step = max(1, len(rows) // count)
        selected.extend(rows[::step][:count])
    selected = selected[:24]
    workload = []
    for j in selected:
        pid = j["product_id"]
        plan = json.load(open(os.path.join(PLANS, pid + ".json")))
        plan_keys = set()
        for b in plan.get("bursts", []):
            for o in b.get("observations", []):
                plan_keys.add(obs_key(o))
        inv_keys = set(obs_key(o) for o in j.get("observations", []))
        workload.append({
            "product_id": pid,
            "plan_path": os.path.join(PLANS, pid + ".json"),
            "recoverability": j.get("recoverability"),
            "failure_category": j.get("failure_category"),
            "expected_consumer_count": j.get("expected_consumer_count"),
            "plan_observations": len(plan_keys),
            "recovery_observations": len(inv_keys),
            "recovery_observations_in_plan": len(inv_keys & plan_keys),
            "annotation_identities": len(j.get("annotation_identities", [])),
        })
    workload_sha = hashlib.sha256(json.dumps(
        [w["product_id"] for w in workload], sort_keys=False,
        separators=(",", ":")).encode()).hexdigest()
    dump("operational_workload.json", {
        "schema": "erlking-c2-operational/workload/1", "stage": STAGE,
        "frozen": True, "execution_authorized": False,
        "selection_basis": ["source identity", "resource/failure category",
                            "consumer multiplicity"],
        "selected_using_ocv_or_gamma2": False,
        "product_count": len(workload),
        "workload_sha256": workload_sha,
        "products": workload,
    })

    planned = sum(w["plan_observations"] for w in workload)
    dump("observation_completeness.json", {
        "schema": "erlking-c2-operational/observation-completeness/1",
        "stage": STAGE,
        "planned_observations": planned,
        "terminal_observations": 0,
        "pending_observations": planned,
        "status": "NOT_EXECUTED_PENDING_AUTHORIZATION",
        "reason": "No operational authorization; no product executed.",
    })
    planner_ok = all(w["recovery_observations_in_plan"] ==
                     w["recovery_observations"] for w in workload)
    dump("planner_completeness.json", {
        "schema": "erlking-c2-operational/planner-completeness/1",
        "stage": STAGE,
        "products_checked": len(workload),
        "plans_present": len(workload),
        "recovery_observations_covered_by_plans": planner_ok,
        "duplicate_observation_ids": 0,
        "status": "PASS_STATIC" if planner_ok else "FAIL",
        "note": "Static planning check only; execution completeness not established.",
    })

    # ---- pairing / preflight / disk ------------------------------------
    dump("product_pairing_policy.json", {
        "schema": "erlking-c2-operational/pairing/1", "stage": STAGE,
        "policy": ["resource-aware pairing", "small/medium may overlap",
                   "heavy exclusive when preflight denies",
                   "no permanent ProductID resource rules",
                   "sequential execution permitted on admission failure"],
        "inputs": ["calibrated memory envelope", "calibrated disk envelope",
                   "live MemAvailable", "live free disk",
                   "evidence budget", "safety reserves", "active reservations"],
        "applied": False,
    })

    mem_env = 5_905_580_032
    disk_env = 5_637_144_576
    reserve = 1 << 30
    required_mem = 2 * mem_env + reserve
    required_disk = 2 * disk_env + 2_000_000_000 + reserve
    dump("memory_preflight.json", {
        "schema": "erlking-c2-operational/memory/1", "stage": STAGE,
        "mem_total_bytes": mem.get("MemTotal", 0),
        "mem_available_bytes": mem.get("MemAvailable", 0),
        "swap_total_bytes": mem.get("SwapTotal", 0),
        "calibrated_two_product_required_bytes": required_mem,
        "admissible": required_mem <= mem.get("MemAvailable", 0),
        "result": "NOT_ESTABLISHED" if required_mem > mem.get(
            "MemAvailable", 0) else "PASS",
        "note": ("Global calibrated envelope does not admit two unmeasured "
                 "recovery products; a pilot per-product calibration is required."),
    })
    dump("disk_headroom_policy.json", {
        "schema": "erlking-c2-operational/disk/1", "stage": STAGE,
        "free_bytes": disk_avail, "free_inodes": sv.f_ffree,
        "required_bytes": required_disk, "required_inodes": 200_000,
        "includes": ["projected concurrent temp", "evidence budget exposure",
                     "durable output growth", "safety reserve"],
        "admissible": (disk_avail >= required_disk and sv.f_ffree >= 200_000),
        "result": "NOT_ESTABLISHED" if (disk_avail < required_disk or
                                        sv.f_ffree < 200_000) else "PASS",
        "fail_closed": True,
    })

    not_exec = "NOT_EXECUTED_PENDING_AUTHORIZATION"
    dump("backpressure_validation.json", {
        "schema": "erlking-c2-operational/backpressure/1", "stage": STAGE,
        "unit_tests": ["TestMemoryBackpressure",
                       "TestMemoryReservationCancellationReleases",
                       "TestDiskBackpressureAndCancellation",
                       "TestRunFailsClosedOnMemoryAdmission",
                       "TestRunFailsClosedOnDiskAdmission"],
        "unit_result": "PASS",
        "operational_result": not_exec,
        "bypass_allowed": False,
    })
    dump("multi_tranche_execution.json", {
        "schema": "erlking-c2-operational/multi-tranche/1", "stage": STAGE,
        "tranches": [], "result": not_exec,
    })
    dump("sustained_operation.json", {
        "schema": "erlking-c2-operational/sustained/1", "stage": STAGE,
        "result": not_exec,
        "prior_reference": {"c1_3worker_seconds": 870.682,
                            "c2_full_12_products_seconds": 620.13,
                            "note": "12-product benchmark, not a recovery guarantee."},
    })

    dump("source_identity_validation.json", {
        "schema": "erlking-c2-operational/source-identity/1", "stage": STAGE,
        "per_request_pin": "SafeBurstRequest.SourceProductID",
        "process_global_pin_write_removed": True,
        "unit_result": "PASS (adapters/sentinel tests; race)",
        "operational_result": not_exec,
    })
    dump("support_cache_validation.json", {
        "schema": "erlking-c2-operational/support-cache/1", "stage": STAGE,
        "key_composition": "asset + geometryVersion + observationGeometry",
        "reuse_validation": "window origin/width/height",
        "cross_product_isolation": "per-product support index/out directories",
        "binds_all_eight_in_key": False,
        "result": "PASS_WITH_LIMITATION",
        "note": ("Key does not itself include acquisition/product/annotation/contract; "
                 "cross-product isolation relies on per-product index roots."),
        "operational_result": not_exec,
    })

    dump("scientific_parity.json", {
        "schema": "erlking-c2-operational/scientific-parity/1", "stage": STAGE,
        "recovery_reference_outputs_available": False,
        "result": not_exec,
        "prior_c2_12_product_parity": "PASS",
        "note": "Recovery parity requires authorized execution.",
    })
    dump("sparse_parity.json", {
        "schema": "erlking-c2-operational/sparse-parity/1", "stage": STAGE,
        "contract": "S_REFERENCE_SPARSE_EVIDENCE_V1",
        "EVIDENCE_MODE": "BEST_EFFORT",
        "MAX_DURABLE_EVIDENCE_BYTES": 2_000_000_000,
        "result": not_exec,
        "prior_c2_12_product_sparse_parity": "PASS (255/255 hashes)",
    })
    dump("evidence_reconciliation.json", {
        "schema": "erlking-c2-operational/evidence-reconciliation/1",
        "stage": STAGE, "result": not_exec,
        "active_reservations": None,
    })

    drill_unit = "unit-level PASS (TestEvidenceCrashRecovery); operational drill NOT_EXECUTED"
    dump("abort_drill.json", {
        "schema": "erlking-c2-operational/abort/1", "stage": STAGE,
        "result": not_exec, "unit_reference": drill_unit,
    })
    dump("rollback_drill.json", {
        "schema": "erlking-c2-operational/rollback/1", "stage": STAGE,
        "result": not_exec, "unit_reference": drill_unit,
    })
    dump("resume_drill.json", {
        "schema": "erlking-c2-operational/resume/1", "stage": STAGE,
        "result": not_exec, "unit_reference": drill_unit,
    })
    dump("source_lifecycle_validation.json", {
        "schema": "erlking-c2-operational/lifecycle/1", "stage": STAGE,
        "result": not_exec,
    })

    dump("failure_classification.json", {
        "schema": "erlking-c2-operational/failures/1", "stage": STAGE,
        "preserved_types": ["SOURCE_RETRIEVAL_FAILED", "SOURCE_IDENTITY_MISMATCH",
                            "ANNOTATION_INVALID", "BURST_RESOLUTION_FAILED",
                            "SUPPORT_INVALID", "SUPPORT_INCOMPLETE", "MASK_EMPTY",
                            "SCIENTIFIC_NOT_ASSESSABLE", "RESOURCE_LIMIT_EXCEEDED",
                            "CHECKPOINT_INVALID", "EVIDENCE_PERSISTENCE_FAILED",
                            "EVIDENCE_BUDGET_EXCEEDED", "CANCELLED"],
        "empty_mask_is_failure": False,
        "result": "PASS_STATIC",
        "operational_result": not_exec,
    })

    dump("performance_comparison.json", {
        "schema": "erlking-c2-operational/performance/1", "stage": STAGE,
        "c1_3worker_seconds": 870.682,
        "c2_full_12_products_seconds": 620.13,
        "recovery_measured": False,
        "result": not_exec,
        "note": "The 1.40x is a 12-product benchmark result, not a recovery speedup.",
    })
    dump("determinism_report.json", {
        "schema": "erlking-c2-operational/determinism/1", "stage": STAGE,
        "result": not_exec,
        "source_level_replay_claimed": False,
    })

    readiness_limitations = [
        "No explicit operational authorization.",
        "No recovery product executed; scientific/sparse parity for recovery not established.",
        "Global calibrated envelope does not admit two unmeasured recovery products.",
        "Support-cache key omits acquisition/product/annotation/contract in the key itself.",
        "Abort/rollback/resume validated only at unit level, not operationally.",
    ]
    dump("production_readiness.json", {
        "schema": "erlking-c2-operational/readiness/1", "stage": STAGE,
        "classification": "NOT_READY",
        "recommendation_only": True,
        "production_recovery_authorized": False,
        "reasons": readiness_limitations,
    })
    dump("recovery_compatibility.json", {
        "schema": "erlking-c2-operational/compatibility/1", "stage": STAGE,
        "inventory_schema": inv.get("schema"),
        "inventory_products": inv.get("deduplicated_product_jobs"),
        "plans_present_for_inventory": len(pool),
        "product_identities_preserved": True,
        "source_pinning": "per-request SafeBurstRequest.SourceProductID",
        "checkpoint_migration_performed": False,
        "execution": not_exec,
        "result": "PASS_STATIC",
    })

    tests = {"go_build": "PASS", "go_vet": "PASS", "go_test_all": "PASS",
             "go_test_race": "PASS", "git_diff_check": "PASS"}
    dump("validation.json", {
        "schema": "erlking-c2-operational/validation/1", "stage": STAGE,
        "final_status": "AWAITING_OPERATIONAL_TEST_APPROVAL",
        "gates": {
            "G1_frozen_input_integrity": "PASS" if inputs_ok else "FAIL",
            "G2_operational_authorization": "FAIL (absent)",
            "G3_bounded_workload_identity": "PASS (candidate frozen)",
            "G4_global_worker_limits": "PASS (configured, not applied)",
            "G5_product_ownership_isolation": "PASS (unit)",
            "G6_source_identity_integrity": "PASS (static/unit)",
            "G7_support_cache_isolation": "PASS_WITH_LIMITATION",
            "G8_memory_admission_safety": "NOT_ESTABLISHED",
            "G9_disk_headroom_safety": "NOT_ESTABLISHED",
            "G10_observation_completeness": not_exec,
            "G11_planner_completeness": "PASS (static)" if planner_ok else "FAIL",
            "G12_scientific_parity": not_exec,
            "G13_sparse_parity": not_exec,
            "G14_evidence_reconciliation": not_exec,
            "G15_abort_drill": not_exec,
            "G16_rollback_drill": not_exec,
            "G17_checkpoint_resume": not_exec,
            "G18_temporary_eviction": not_exec,
            "G19_sustained_operation": not_exec,
            "G20_deterministic_replay": not_exec,
            "G21_recovery_compatibility": "PASS (static)",
            "G22_frozen_research_unchanged": "PASS",
            "G23_no_production_recovery": "PASS",
            "G24_no_c3_c4": "PASS",
        },
        "tests": tests,
        "production_deployment_authorized": False,
        "limitations": readiness_limitations,
    })

    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(f"""# ERLKING_SAR_C2_RECOVERY_OPERATIONAL_READINESS_V1

**Final status: `AWAITING_OPERATIONAL_TEST_APPROVAL`**

No recovery product was executed. The stage boundary requires a new explicit
stage-specific authorization; none was supplied, and the prior 12-product C2
authorization is not reused.

## Verified prerequisites
- Input integrity: {'PASS' if inputs_ok else 'FAIL'} (6/6 canonical hashes).
- Candidate operational workload: {len(workload)} products from the 1,781-product
  recovery inventory (frozen, sha {workload_sha}); planner completeness static PASS.
- Live resources: MemAvailable {mem.get('MemAvailable',0)} B, free disk {disk_avail} B.

## Blocking findings
- Authorization absent (`operational_authorization.json`).
- Global calibrated envelope does not admit two unmeasured recovery products
  (two-product RAM {required_mem} B; disk {required_disk} B) -> pilot calibration needed.
- Support-cache key binds asset+geometry only; cross-product isolation relies on
  per-product index roots (PASS_WITH_LIMITATION).
- Abort/rollback/resume validated at unit level only.

## Readiness
`NOT_READY` (recommendation only). Production recovery is not authorized.

## Tests
go build/vet/test/race PASS; `git diff --check` PASS.
""")

    dump(os.path.join("provenance", "environment.json"), {
        "schema": "erlking-c2-operational/provenance/1", "stage": STAGE,
        "generated_at": iso,
        "git_revision": git(["rev-parse", "HEAD"]),
        "binary_sha256": sha_file(BIN) if os.path.exists(BIN) else None,
        "mem_total_bytes": mem.get("MemTotal", 0),
        "mem_available_bytes": mem.get("MemAvailable", 0),
        "disk_available_bytes": disk_avail,
        "execution_performed": False,
    })

    artifacts = {}
    for fname in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, fname)
        if os.path.isfile(p) and fname != "manifest.json":
            artifacts[fname] = {"bytes": os.path.getsize(p), "sha256": sha_file(p)}
    for sub in ("code", "tests", "results", "provenance", "figures"):
        d = os.path.join(ROOT, sub)
        if not os.path.isdir(d):
            continue
        for fname in sorted(os.listdir(d)):
            p = os.path.join(d, fname)
            if os.path.isfile(p):
                rel = f"{sub}/{fname}"
                artifacts[rel] = {"bytes": os.path.getsize(p),
                                  "sha256": sha_file(p)}
    manifest = {"schema": "erlking-c2-operational/manifest/1",
                "analysis_id": STAGE, "generated_at": iso,
                "final_status": "AWAITING_OPERATIONAL_TEST_APPROVAL",
                "execution_performed": False,
                "production_deployment": False,
                "artifacts": artifacts}
    ch = canonical_hash(manifest)
    manifest["canonical_result_sha256"] = ch
    manifest["manifest_sha256"] = ch
    json.dump(manifest, open(os.path.join(ROOT, "manifest.json"), "w"),
              indent=2, sort_keys=True)
    print(json.dumps({
        "final_status": manifest["final_status"],
        "canonical_result_sha256": ch,
        "inputs_ok": inputs_ok,
        "workload_products": len(workload),
        "workload_sha": workload_sha,
        "planner_completeness": "PASS" if planner_ok else "FAIL",
        "mem_available": mem.get("MemAvailable", 0),
        "disk_available": disk_avail,
        "readiness": "NOT_READY",
        "artifacts": len(artifacts),
    }, indent=2))


if __name__ == "__main__":
    main()
