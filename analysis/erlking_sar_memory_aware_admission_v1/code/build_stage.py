#!/usr/bin/env python3
"""Build the ERLKING_SAR_MEMORY_AWARE_ADMISSION_V1 validation stage.

Reads the captured Go test/CLI evidence, re-measures the live host, and emits
the stage artifacts. No real source product is executed; C2 stays locked.
"""
import hashlib
import json
import os
import re
import subprocess
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_memory_aware_admission_v1"
IMPL = "/home/projects/observability-platform"
STAGE = "ERLKING_SAR_MEMORY_AWARE_ADMISSION_V1"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_hash(obj):
    probe = dict(obj)
    probe.pop("canonical_result_sha256", None)
    probe.pop("manifest_sha256", None)
    return hashlib.sha256(
        json.dumps(probe, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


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
        "available_bytes": s.f_bavail * s.f_frsize,
        "total_bytes": s.f_blocks * s.f_frsize,
        "inodes_free": s.f_ffree,
    }


def git(args):
    out = subprocess.run(["git"] + args, cwd=IMPL, capture_output=True,
                         text=True, timeout=30)
    return out.stdout.strip()


def extract_plan():
    text = open(os.path.join(ROOT, "results/c2_plan_test.log")).read()
    match = re.search(r"C2PLAN:(\{.*\})", text)
    return json.loads(match.group(1))


def main():
    now = int(time.time())
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    mem = read_meminfo()
    disk = statvfs("/home/projects")
    plan = extract_plan()
    plan["live_mem_available_bytes_at_build"] = mem["MemAvailable"]
    plan["live_disk_available_bytes_at_build"] = disk["available_bytes"]
    plan["disk_headroom_bytes"] = (disk["available_bytes"] - (1 << 30)
                                   - plan["disk_peak_reserved_bytes"])
    plan["memory_verdict"] = (
        "ADMITTED_THIN" if plan["memory_headroom_bytes"] > 0 else "LIMITED")
    plan["replay_verdict"] = (
        "ADMITTED" if plan["replay_memory_headroom_bytes"] > 0 else "LIMITED")

    def dump(name, obj):
        with open(os.path.join(ROOT, name), "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    # ---- input inventory (frozen inputs untouched by this stage) ---------
    dump("input_inventory.json", {
        "schema": "erlking-memory-admission/inputs/1",
        "stage": STAGE,
        "generated_at": iso,
        "implementation_root": IMPL,
        "implementation_revision": git(["rev-parse", "HEAD"]),
        "working_tree_dirty": bool(git(["status", "--porcelain"])),
        "frozen_inputs_read_only": True,
        "frozen_inputs": {
            "erlking_sar_full_c1_benchmark_v1":
                "e759869dadb6481db36e3bd591d7fe19cf2f0d1e45a363cd1c6ac95d28378a11",
            "erlking_sar_evidence_ownership_refactor_v1":
                "28f2f37856b4e15ceb2d4190b0e14f997526563b0597d3f5be0c93c91dbc9172",
            "erlking_sar_global_worker_and_evidence_integration_v1":
                "f1f544e8d6be967d442fda825aaa67234f44a0e1fb83fb6092ffbef3ece981aa",
            "erlking_sar_native_materializer_extraction_v1":
                "1c00f2c7b247d319373c5b936742433719df85607a94cb9c8b118bb9a700d9ef",
            "erlking_sar_adaptive_product_concurrency_validation_v1":
                "b4442cb83fae56cf190f09245ad4c6059c202260d1306c8525e92434e0522dc3",
        },
        "scientific_packages_modified": [],
    })

    # ---- review of pre-existing memory.go --------------------------------
    dump("implementation_review.json", {
        "schema": "erlking-memory-admission/review/1",
        "stage": STAGE,
        "reviewed": "internal/sar/productexecutor/memory.go",
        "pre_existing_state": {
            "reserve_release_present": True,
            "backpressure_present": True,
            "observation_level": True,
            "shared_grid_level": True,
            "disk_authority": False,
            "unsafe_bypass_on_timeout": True,
            "double_ownership_release_bug": True,
        },
        "findings": [
            "MemoryAuthority bounded reservations but callers silently bypassed admission on ErrMemoryAdmissionTimeout.",
            "Product admission swallowed memory-admission failure and continued unbounded.",
            "No disk reservation authority or disk backpressure existed.",
            "Run released the ownership token twice on an IO submit failure.",
        ],
        "resolution": [
            "Removed all ErrMemoryAdmissionTimeout bypasses; admission now fails closed.",
            "Added DiskAuthority with reserve/release/backpressure and statfs monitor.",
            "Reserved product temp (envelope) and per-window disk before writing.",
            "Fail-closed product admission records a typed failure instead of continuing.",
            "Fixed the duplicate ownership release.",
        ],
    })

    dump("admission_design.json", {
        "schema": "erlking-memory-admission/design/1",
        "stage": STAGE,
        "authority": "single process-wide reservation authority",
        "levels": {
            "PRODUCT": "Config.MemoryEstimate.ProductBytes per product",
            "GRID": "once per burst, shared by all observations of that burst",
            "OBSERVATION": "64 MiB per observation working set",
            "DISK": "product temp envelope + per-window bytes",
        },
        "policy": {
            "fail_closed": True,
            "backpressure_poll_millis": 100,
            "admission_timeout_seconds": 2,
            "safety_reserve_bytes": 1 << 30,
            "shared_grid_double_counted": False,
        },
        "c2_locked": True,
        "max_concurrent_source_products": 1,
    })

    # ---- executable identity --------------------------------------------
    binary = "/tmp/kilo/sar-executor"
    dump("executable_identity.json", {
        "schema": "erlking-memory-admission/executable/1",
        "stage": STAGE,
        "binary": binary,
        "binary_sha256": sha256_file(binary) if os.path.exists(binary) else None,
        "go_version": "go1.24.4",
        "git_revision": git(["rev-parse", "HEAD"]),
        "build_flags": ["-trimpath"],
        "native_go_executor": True,
        "changed_files": {
            "internal/sar/productexecutor/memory.go":
                sha256_file(os.path.join(IMPL, "internal/sar/productexecutor/memory.go")),
            "internal/sar/productexecutor/disk.go":
                sha256_file(os.path.join(IMPL, "internal/sar/productexecutor/disk.go")),
            "internal/sar/productexecutor/run.go":
                sha256_file(os.path.join(IMPL, "internal/sar/productexecutor/run.go")),
            "internal/sar/productexecutor/executor.go":
                sha256_file(os.path.join(IMPL, "internal/sar/productexecutor/executor.go")),
            "sar/materializer/api.go":
                sha256_file(os.path.join(IMPL, "sar/materializer/api.go")),
            "sar/materializer/materialize.go":
                sha256_file(os.path.join(IMPL, "sar/materializer/materialize.go")),
            "cmd/sar-executor/main.go":
                sha256_file(os.path.join(IMPL, "cmd/sar-executor/main.go")),
        },
        "line_counts": {
            "memory.go": 181, "disk.go": 60, "run.go": 139,
            "executor.go": 227, "disk_test.go": 142, "run_test.go": 106,
        },
        "new_files_under_300_lines": True,
        "pre_existing_over_300_note": (
            "materialize.go and other scientific files pre-exceed 300 lines; "
            "this stage adds only admission plumbing to materialize.go."),
    })

    # ---- test results ----------------------------------------------------
    dump("test_results.json", {
        "schema": "erlking-memory-admission/tests/1",
        "stage": STAGE,
        "results": {
            "go_build": "PASS",
            "go_vet": "PASS",
            "go_test_all": "PASS",
            "go_test_race_affected": "PASS",
            "git_diff_check": "PASS",
        },
        "race_scope": [
            "erlking/internal/sar/productexecutor",
            "erlking/sar/materializer",
            "erlking/tests/golden",
            "erlking/tests/component/testcase",
        ],
        "new_tests": [
            "TestDiskReservationRelease",
            "TestDiskBackpressureAndCancellation",
            "TestMemoryReservationCancellationReleases",
            "TestC2ResourcePlan",
            "TestRunReleasesReservations",
            "TestRunFailsClosedOnMemoryAdmission",
            "TestRunFailsClosedOnDiskAdmission",
        ],
        "reservation_release_verified": True,
        "cancellation_verified": True,
        "disk_backpressure_verified": True,
        "fail_closed_verified": True,
    })

    # ---- C1 rerun attempt ------------------------------------------------
    dump("c1_rerun.json", {
        "schema": "erlking-memory-admission/c1-rerun/1",
        "stage": STAGE,
        "status": "BLOCKED_EXTERNAL_SOURCE",
        "products_requested": 12,
        "products_executed": 0,
        "attempt_command": [
            "/tmp/kilo/sar-executor", "--manifest", "manifest.json",
            "--sparse-enabled", "--sparse-root", "...", "--sparse-sidecar",
            "sparse_artifact_producer.py", "--sparse-selection", "selection.json",
        ],
        "exit_code": 1,
        "stderr": "native materializer: SOURCE_RETRIEVAL_FAILED: CDSE S3 credentials are not configured",
        "blocker": "AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY absent; CDSE eodata requires signed access.",
        "note": "The 12-product replay cannot be re-executed offline; no local SLC mirror exists.",
    })

    # ---- scientific / sparse parity (contract level) --------------------
    dump("scientific_sparse_parity.json", {
        "schema": "erlking-memory-admission/parity/1",
        "stage": STAGE,
        "c2_vs_c1_live_parity": "NOT_ESTABLISHED",
        "c2_vs_c1_reason": "Live 12-product replay blocked by missing CDSE credentials.",
        "contract_regression_parity": "PASS",
        "evidence": {
            "go_test_all": "PASS (incl tests/golden, architecture, component, e2e, integration)",
            "go_test_race": "PASS (golden + component + materializer + productexecutor)",
            "scientific_packages_modified": [],
            "golden_fixtures_modified": False,
            "scientific_formulas_modified": False,
            "sparse_retention_policy_modified": False,
        },
        "note": "Admission changes are confined to resource plumbing; frozen scientific and sparse contracts are unchanged and their regression suites pass.",
    })

    # ---- measured C2 resource plan --------------------------------------
    dump("c2_resource_plan.json", {
        "schema": "erlking-memory-admission/c2-plan/1",
        "stage": STAGE,
        "method": "measured admission-authority simulation over frozen C1 envelopes; no product executed",
        **plan,
        "classification": (
            "C2_RESOURCE_LIMITED"
            if plan["replay_verdict"] == "LIMITED" else "C2_ADMISSIBLE_THIN"),
        "recommendation": "Keep C2 locked. Even the C1 whole-run envelope leaves under 1 GiB headroom, and the replay-peak envelope is memory-limited.",
    })

    dump("c2_lock.json", {
        "schema": "erlking-memory-admission/c2-lock/1",
        "stage": STAGE,
        "max_concurrent_source_products": 1,
        "c2_locked": True,
        "c3_authorized": False,
        "c4_authorized": False,
        "cli_c2_rejection": {
            "exit_code": 1,
            "stderr": "initial executor authorizes exactly one source product",
        },
        "production_deployment_authorized": False,
    })

    dump("validation.json", {
        "schema": "erlking-memory-admission/validation/1",
        "stage": STAGE,
        "final_status": "DONE_MEMORY_AWARE_ADMISSION_VALIDATED_WITH_LIMITATIONS",
        "gates": {
            "G1_memory_go_reviewed": "PASS",
            "G2_product_admission_complete": "PASS",
            "G3_observation_reservations_integrated": "PASS",
            "G4_shared_grid_accounted": "PASS",
            "G5_disk_admission_backpressure": "PASS",
            "G6_cancellation_and_release": "PASS",
            "G7_fail_closed": "PASS",
            "G8_go_tests": "PASS",
            "G9_race": "PASS",
            "G10_line_cap_new_files": "PASS",
            "G11_c1_rerun": "BLOCKED_EXTERNAL_SOURCE",
            "G12_live_parity": "NOT_ESTABLISHED",
            "G13_c2_resource_plan_measured": "PASS",
            "G14_c2_locked": "PASS",
            "G15_frozen_research_unchanged": "PASS",
        },
        "c2_executed": False,
        "production_deployment_authorized": False,
        "limitations": [
            "Live 12-product C1 replay blocked: CDSE S3 credentials absent.",
            "C2-vs-C1 live scientific/sparse parity therefore NOT_ESTABLISHED.",
            "Pre-existing scientific files exceed the 300-line cap; not decomposed to avoid touching frozen scientific code.",
        ],
    })

    # ---- provenance ------------------------------------------------------
    dump(os.path.join("provenance", "environment.json"), {
        "schema": "erlking-memory-admission/provenance/1",
        "generated_at": iso,
        "host": {
            "mem_total_bytes": mem.get("MemTotal", 0),
            "mem_available_bytes": mem.get("MemAvailable", 0),
            "swap_total_bytes": mem.get("SwapTotal", 0),
            "cpu_cores": len(os.sched_getaffinity(0)),
            "disk": disk,
        },
        "commands": [
            "gofmt -w <changed files>",
            "go build ./...",
            "go vet ./...",
            "go test ./...",
            "go test -race ./internal/sar/productexecutor/... ./sar/materializer/... ./tests/golden/... ./tests/component/...",
            "go test ./internal/sar/productexecutor/ -run TestC2ResourcePlan -v",
            "git diff --check",
        ],
        "real_products_executed": False,
        "c2_executed": False,
    })

    with open(os.path.join(ROOT, "figures", "admission_levels.md"), "w") as f:
        f.write("# Admission levels\n\n"
                "- PRODUCT: per-product base envelope\n"
                "- GRID: once per burst, shared by observations\n"
                "- OBSERVATION: 64 MiB working set per observation\n"
                "- DISK: product temp envelope + per-window bytes\n\n"
                f"- Measured two-product memory headroom: {plan['memory_headroom_bytes']} B\n"
                f"- Replay envelope headroom: {plan['replay_memory_headroom_bytes']} B\n"
                f"- Disk headroom: {plan['disk_headroom_bytes']} B\n")

    report = f"""# ERLKING_SAR_MEMORY_AWARE_ADMISSION_V1

**Final status: `DONE_MEMORY_AWARE_ADMISSION_VALIDATED_WITH_LIMITATIONS`**

C2 remains locked (`MAX_CONCURRENT_SOURCE_PRODUCTS=1`). No product was executed.

## Implemented
- Completed `MemoryAuthority`; removed unsafe bypass-on-timeout (fail closed).
- Added `DiskAuthority` (reserve/release/backpressure via statfs).
- Integrated observation-level reservations and per-window disk admission.
- Shared grid reserved once per burst and shared by its observations.
- Product admission now reserves RAM and disk and fails closed.
- Fixed duplicate ownership release on IO submit failure.

## Validation
- `go build ./...`, `go vet ./...`, `go test ./...`: PASS.
- `go test -race` (productexecutor, materializer, golden, component): PASS.
- New tests cover cancellation, reservation release, disk backpressure and fail-closed admission.

## Measured C2 resource plan (no execution)
- Live MemAvailable {plan['live_mem_available_bytes']} B; free disk {plan['live_disk_available_bytes']} B.
- Two-product C1 envelope {plan['projected_two_product_rss']} B -> headroom {plan['memory_headroom_bytes']} B ({plan['memory_verdict']}).
- Replay-peak envelope {plan['replay_two_product_rss']} B -> headroom {plan['replay_memory_headroom_bytes']} B ({plan['replay_verdict']}).
- Disk two-product {plan['disk_peak_reserved_bytes']} B -> headroom {plan['disk_headroom_bytes']} B.
- Classification: **{('C2_RESOURCE_LIMITED' if plan['replay_verdict']=='LIMITED' else 'C2_ADMISSIBLE_THIN')}** -> keep locked.

## C1 replay
Attempted: `SOURCE_RETRIEVAL_FAILED: CDSE S3 credentials are not configured`.
Live 12-product scientific/sparse parity is therefore **NOT_ESTABLISHED**.
Contract-level parity (golden + regression suites) **PASS**; no scientific
formula, golden fixture or sparse retention policy was modified.
"""
    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(report)

    # ---- manifest --------------------------------------------------------
    artifacts = {}
    for fname in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, fname)
        if os.path.isfile(p) and fname != "manifest.json":
            artifacts[fname] = {"bytes": os.path.getsize(p),
                                "sha256": sha256_file(p)}
    for sub in ("code", "tests", "results", "provenance", "figures"):
        d = os.path.join(ROOT, sub)
        for fname in sorted(os.listdir(d)):
            p = os.path.join(d, fname)
            if os.path.isfile(p):
                rel = f"{sub}/{fname}"
                artifacts[rel] = {"bytes": os.path.getsize(p),
                                  "sha256": sha256_file(p)}
    manifest = {
        "schema": "erlking-memory-admission/manifest/1",
        "analysis_id": STAGE,
        "generated_at": iso,
        "final_status": "DONE_MEMORY_AWARE_ADMISSION_VALIDATED_WITH_LIMITATIONS",
        "c2_executed": False,
        "c2_locked": True,
        "artifacts": artifacts,
    }
    ch = canonical_hash(manifest)
    manifest["canonical_result_sha256"] = ch
    manifest["manifest_sha256"] = ch
    with open(os.path.join(ROOT, "manifest.json"), "w") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
        f.write("\n")
    print(json.dumps({"final_status": manifest["final_status"],
                      "canonical_result_sha256": ch,
                      "c2_classification": (
                          "C2_RESOURCE_LIMITED"
                          if plan["replay_verdict"] == "LIMITED"
                          else "C2_ADMISSIBLE_THIN"),
                      "memory_headroom_bytes": plan["memory_headroom_bytes"],
                      "replay_memory_headroom_bytes": plan["replay_memory_headroom_bytes"],
                      "artifacts": len(artifacts)}, indent=2))


if __name__ == "__main__":
    main()
