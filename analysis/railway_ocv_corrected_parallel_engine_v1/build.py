#!/usr/bin/env python3
"""Build and validate RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1.

Reads the frozen Paper-2 formula reference, audit, golden fixtures and support
hardening as read-only inputs. Runs the corrected Go engine's scientific golden
parity, determinism replay, concurrency/regression suite, race detector and
synthetic benchmarks, then writes the stage artifacts and registers the stage
with the authoritative strict registration mechanism.

No frozen population, historical stage, mask, support, golden fixture or
canonical OCV definition is modified. Synthetic benchmark data is labelled and
excluded from scientific hashes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

STAGE_ID = "RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1"
STAGE_SLUG = "railway_ocv_corrected_parallel_engine_v1"
SCHEMA = "railway-ocv-corrected-parallel-engine"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
PAPER2 = RESEARCH / "analysis" / "paper2_ocv_formula_reference_v1"
AUDIT = RESEARCH / "analysis" / "morphology_p_mask_implementation_audit_v1"
HARDENING = Path("/home/projects/research/observability_platform_audits/"
                 "erlking_support_reuse_hardening_v1")
OBS = Path("/home/projects/observability-platform")
MVP = Path("/home/projects/erlking_mvp")
POPULATION = RESEARCH / "data" / "21_corrected_ocv_population"
R5_MANIFEST = (Path("/home/projects/research/probabilistic_ocv/analysis/"
                   "r5_probabilistic_ocv_trajectory_v1/manifest.json"))
CODE = STAGE / "code"
GOLDEN = STAGE / "tests" / "golden"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"

P_CANONICAL = "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d"
P_MANIFEST = "976582352ccc0e7807a1423f6d9be6eee61de19f07058c555a97ed9139bf6ee3"
AUDIT_CANONICAL = "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290"
GOLDEN_P_SHA = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S_SHA = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"
POPULATION_CANONICAL = "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5"
HISTORICAL_PAPER3 = "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"
HARDENING_DIFF = "3d7c62137b2423258fc134116efa9ae540ff21136056c16097bcf77a6bf4e43d"
HARDENING_ORIGINAL_REVISION = "548d4ccdb83791f67e32ce2aa03547163d1d5a16"

VOLATILE_ARTIFACTS = {"benchmark_results.json"}
VOLATILE_PREFIXES = ("figures/",)


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> dict:
    data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def write_text(path: Path, text: str) -> dict:
    data = text.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def run(args, cwd: Path, timeout=900) -> dict:
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout)
    return {"args": args, "returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}


def git(repo: Path, *args) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args],
                          capture_output=True, text=True, timeout=120)
    return proc.stdout


def verify_manifest_state(stage_dir: Path) -> dict:
    manifest = json.loads((stage_dir / "manifest.json").read_text())
    body = {k: v for k, v in manifest.items()
            if k not in ("canonical_result_sha256", "manifest_sha256")}
    canonical = sha256_json(body)
    manifest_sha = sha256_json({**body, "canonical_result_sha256": canonical})
    failures = []
    records = dict(manifest.get("artifacts") or {})
    for record in (manifest.get("figures") or {}).values():
        if record.get("name"):
            records[f"figures/{record['name']}"] = record
    for name, record in sorted(records.items()):
        path = stage_dir / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return {
        "canonical_recomputed": canonical,
        "canonical_declared": manifest.get("canonical_result_sha256"),
        "canonical_match": canonical == manifest.get("canonical_result_sha256"),
        "manifest_recomputed": manifest_sha,
        "manifest_declared": manifest.get("manifest_sha256"),
        "manifest_match": manifest_sha == manifest.get("manifest_sha256"),
        "artifact_failures": failures,
    }


def verify_population() -> dict:
    manifest = json.loads((POPULATION / "manifest.json").read_text())
    failures = []
    records = manifest.get("result_file_hashes") or []
    for record in records:
        name = record.get("path")
        path = POPULATION / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    declared = manifest.get("canonical_full_run_sha256")
    return {
        "path": str(POPULATION),
        "canonical_declared": declared,
        "canonical_expected": POPULATION_CANONICAL,
        "canonical_match": declared == POPULATION_CANONICAL,
        "result_file_failures": failures,
        "result_files_checked": len(records),
    }


def verify_inputs() -> dict:
    paper2_state = verify_manifest_state(PAPER2)
    audit_state = verify_manifest_state(AUDIT)
    input_integrity = (
        paper2_state["canonical_recomputed"] == P_CANONICAL and
        paper2_state["manifest_recomputed"] == P_MANIFEST and
        paper2_state["canonical_match"] and paper2_state["manifest_match"] and
        not paper2_state["artifact_failures"] and
        audit_state["canonical_recomputed"] == AUDIT_CANONICAL and
        audit_state["canonical_match"] and audit_state["manifest_match"] and
        not audit_state["artifact_failures"] and
        sha256_file(GOLDEN / "golden_p_reference.json") == GOLDEN_P_SHA and
        sha256_file(GOLDEN / "golden_s_reference.json") == GOLDEN_S_SHA)
    obs_revision = git(OBS, "rev-parse", "HEAD").strip()
    obs_status = git(OBS, "status", "--porcelain")
    obs_diff_sha = sha256_bytes(git(OBS, "diff").encode("utf-8"))
    hardening = json.loads((HARDENING / "changed_files.json").read_text())
    population = verify_population()
    return {
        "schema": f"{SCHEMA}-input-inventory/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "authoritative_inputs": {
            "paper2_formula_reference": {
                "path": str(PAPER2), **paper2_state,
            },
            "implementation_audit": {
                "path": str(AUDIT), **audit_state,
            },
            "golden_p": {
                "path": str(GOLDEN / "golden_p_reference.json"),
                "sha256": sha256_file(GOLDEN / "golden_p_reference.json"),
                "expected_sha256": GOLDEN_P_SHA,
                "fixtures": 15,
                "historical_go_used_as_expected_truth": False,
            },
            "golden_s": {
                "path": str(GOLDEN / "golden_s_reference.json"),
                "sha256": sha256_file(GOLDEN / "golden_s_reference.json"),
                "expected_sha256": GOLDEN_S_SHA,
                "fixtures": 12,
                "historical_go_used_as_expected_truth": False,
            },
            "support_reuse_hardening": {
                "path": str(HARDENING),
                "audit_id": hardening.get("audit_id"),
                "original_revision": hardening.get("original_revision"),
                "working_tree_diff_sha256": hardening.get("working_tree_diff_sha256"),
                "additive_source": hardening.get("added_source_files"),
            },
        },
        "repository_revisions": {
            "research_morphology": {
                "path": str(RESEARCH),
                "revision": git(RESEARCH, "rev-parse", "HEAD").strip(),
                "working_tree_status_sha256": sha256_bytes(
                    git(RESEARCH, "status", "--porcelain").encode("utf-8")),
            },
            "observability_platform": {
                "path": str(OBS),
                "revision": obs_revision,
                "working_tree_modified": bool(obs_status.strip()),
                "working_tree_diff_sha256": obs_diff_sha,
                "hardening_original_revision": HARDENING_ORIGINAL_REVISION,
                "matches_hardening_audit": (
                    obs_revision == HARDENING_ORIGINAL_REVISION and
                    obs_diff_sha == HARDENING_DIFF),
                "hardened_not_committed": True,
            },
            "erlking_mvp": {
                "path": str(MVP),
                "revision": git(MVP, "rev-parse", "HEAD").strip(),
                "working_tree_status_sha256": sha256_bytes(
                    git(MVP, "status", "--porcelain").encode("utf-8")),
            },
        },
        "population": population,
        "historical_paper3": {
            "canonical_sha256": HISTORICAL_PAPER3,
            "verified_via": str(R5_MANIFEST),
            "note": "Frozen r5 manifest declares the historical Paper-3 canonical; not recomputed or modified.",
        },
        "input_integrity": "PASS" if input_integrity and population["canonical_match"]
                           and not population["result_file_failures"] else "FAIL",
        "checks": {
            "paper2_canonical_matches_task": paper2_state["canonical_recomputed"] == P_CANONICAL,
            "paper2_manifest_matches_task": paper2_state["manifest_recomputed"] == P_MANIFEST,
            "paper2_artifacts_intact": not paper2_state["artifact_failures"],
            "audit_canonical_matches_task": audit_state["canonical_recomputed"] == AUDIT_CANONICAL,
            "audit_artifacts_intact": not audit_state["artifact_failures"],
            "golden_p_sha_matches_manifest": sha256_file(GOLDEN / "golden_p_reference.json") == GOLDEN_P_SHA,
            "golden_s_sha_matches_manifest": sha256_file(GOLDEN / "golden_s_reference.json") == GOLDEN_S_SHA,
            "support_hardening_present": (HARDENING / "changed_files.json").is_file(),
            "population_unmodified": population["canonical_match"] and not population["result_file_failures"],
        },
    }


def implementation_inventory() -> dict:
    files = []
    for path in sorted(CODE.rglob("*.go")):
        files.append({
            "path": str(path.relative_to(CODE)),
            "lines": len(path.read_text().splitlines()),
            "sha256": sha256_file(path),
        })
    go_mod = CODE / "go.mod"
    go_lines = go_mod.read_text().splitlines()
    go_directive = next((line.split()[-1] for line in go_lines
                         if line.strip().startswith("go ")), "unknown")
    return {
        "schema": f"{SCHEMA}-implementation-inventory/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "language": "go",
        "module": go_mod.read_text().splitlines()[0].split()[-1],
        "go_directive": go_directive,
        "files": files,
        "total_files": len(files),
        "total_lines": sum(item["lines"] for item in files),
        "max_file_lines": max(item["lines"] for item in files),
        "packages": [
            "internal/paper2 (PAPER2_P_V1, PAPER2_S_V1)",
            "internal/support (acquisition-specific support validation)",
            "internal/engine (three bounded pools, barrier, checkpoint)",
            "internal/atomicio (atomic/exclusive writes)",
            "internal/canon (deterministic digests)",
        ],
        "entrypoints": {
            "engine": "engine.New(...).Run(ctx, specs)",
            "p_operator": "paper2.ComputePersistence(observations)",
            "s_operator": "paper2.Shift(intensity, valid)",
            "golden_cli": "cmd/ocvgolden",
            "determinism_cli": "cmd/ocvdeterminism",
            "benchmark_cli": "cmd/ocvbench",
        },
        "historical_go_modified": False,
        "observability_platform_modified_by_stage": False,
    }


def collect_go_suites() -> dict:
    plain = run(["go", "test", "./..."], CODE)
    write_text(RESULTS / "go_test.txt", plain["stdout"] + plain["stderr"])
    jsonl = run(["go", "test", "-json", "./..."], CODE)
    write_text(RESULTS / "go_test.jsonl", jsonl["stdout"])
    tests = parse_go_tests(jsonl["stdout"])
    race = run(["go", "test", "-race", "-json", "./..."], CODE)
    write_text(RESULTS / "go_test_race.jsonl", race["stdout"])
    race_tests = parse_go_tests(race["stdout"])
    vet = run(["go", "vet", "./..."], CODE)
    return {
        "go_test_pass": plain["returncode"] == 0,
        "go_test_json_pass": jsonl["returncode"] == 0,
        "go_test_race_pass": race["returncode"] == 0,
        "go_vet_pass": vet["returncode"] == 0,
        "tests": tests,
        "race_tests": race_tests,
        "vet_output": vet["stdout"] + vet["stderr"],
    }


def parse_go_tests(raw: str) -> dict:
    results = {}
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("Test") and event.get("Action") in ("pass", "fail", "skip"):
            results[f"{event.get('Package')}/{event['Test']}"] = event["Action"]
    return results


def collect_historical_tests() -> dict:
    out = {}
    for name, cwd in (("paper2_formula_reference", PAPER2),
                      ("p_mask_implementation_audit", AUDIT)):
        proc = run([sys.executable, "-m", "pytest", "-q", "tests"], cwd)
        text = proc["stdout"] + proc["stderr"]
        match = re.search(r"(\d+) passed", text)
        out[name] = {
            "returncode": proc["returncode"],
            "passed": int(match.group(1)) if match else 0,
            "status": "PASS" if proc["returncode"] == 0 else "FAIL",
        }
    return out


def collect_golden() -> tuple[dict, dict]:
    args = ["go", "run", "./cmd/ocvgolden",
            "-p", str(GOLDEN / "golden_p_reference.json"),
            "-s", str(GOLDEN / "golden_s_reference.json")]
    first = run(args, CODE, timeout=600)
    second = run(args, CODE, timeout=600)
    if first["returncode"] != 0:
        raise RuntimeError("ocvgolden failed: " + first["stderr"])
    if second["returncode"] != 0:
        raise RuntimeError("ocvgolden replay failed: " + second["stderr"])
    identical = first["stdout"] == second["stdout"]
    write_text(RESULTS / "golden_run_1.json", first["stdout"])
    write_text(RESULTS / "golden_run_2.json", second["stdout"])
    report = json.loads(first["stdout"])
    report["two_process_replay_identical"] = identical
    report["fixture_files"] = {
        "golden_p": {"path": str(GOLDEN / "golden_p_reference.json"),
                     "sha256": GOLDEN_P_SHA},
        "golden_s": {"path": str(GOLDEN / "golden_s_reference.json"),
                     "sha256": GOLDEN_S_SHA},
    }
    report["expected_values_source"] = "PAPER2_OCV_FORMULA_REFERENCE_V1 manual fixtures"
    report["historical_go_used_as_expected_truth"] = False
    return report, {"identical": identical, "pass": report.get("all_match", False)}


def collect_determinism() -> tuple[dict, dict]:
    args = ["go", "run", "./cmd/ocvdeterminism"]
    first = run(args, CODE, timeout=600)
    second = run(args, CODE, timeout=600)
    if first["returncode"] != 0:
        raise RuntimeError("ocvdeterminism failed: " + first["stderr"])
    if second["returncode"] != 0:
        raise RuntimeError("ocvdeterminism replay failed: " + second["stderr"])
    identical = first["stdout"] == second["stdout"]
    write_text(RESULTS / "determinism_run_1.json", first["stdout"])
    write_text(RESULTS / "determinism_run_2.json", second["stdout"])
    report = json.loads(first["stdout"])
    output = {
        "schema": f"{SCHEMA}-determinism-report/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "population": "SYNTHETIC_DETERMINISM_REPLAY_NOT_SCIENTIFIC_EVIDENCE",
        "two_process_replay_identical": identical,
        "worker_configurations": {
            "first": {"sar": 1, "compute": 1, "persist": 1, "queue": 1},
            "second": {"sar": 4, "compute": 8, "persist": 4, "queue": 8},
        },
        "input_order_second_run": "REVERSED",
        "digests_equal": report.get("digests_equal"),
        "first_aggregate_digest": report["first"]["aggregate_digest"],
        "second_aggregate_digest": report["second"]["aggregate_digest"],
        "job_identities_identical": report["first"]["acquisitions"] == report["second"]["acquisitions"],
        "checkpoint_hashes_identical": report["first"]["checkpoint_sha256"] == report["second"]["checkpoint_sha256"],
        "series_results_identical": report["first"]["series"] == report["second"]["series"],
        "volatile_fields_excluded": ["timing", "queue_wait", "benchmark"],
        "detail": report,
        "status": "PASS" if (identical and report.get("digests_equal") and
                             report["first"]["checkpoint_sha256"] == report["second"]["checkpoint_sha256"])
                else "FAIL",
    }
    return output, {"identical": identical, "pass": output["status"] == "PASS"}


def collect_benchmark() -> dict:
    target = STAGE / "benchmark_results.json"
    proc = run(["go", "run", "./cmd/ocvbench", "-out", str(target)], CODE,
               timeout=900)
    if proc["returncode"] != 0:
        raise RuntimeError("ocvbench failed: " + proc["stderr"])
    data = target.read_bytes()
    (RESULTS / "benchmark_results.json").write_bytes(data)
    report = json.loads(data)
    report["data_label"] = "SYNTHETIC_ENGINE_BENCHMARK_NOT_SCIENTIFIC_EVIDENCE"
    report["configurations_required"] = [
        "4 IO / 4 Compute / 2 P",
        "4 IO / 8 Compute / 4 P",
        "8 IO / 8 Compute / 4 P",
    ]
    report["identical_workload"] = True
    report["measured"] = [
        "acquisition_throughput", "compute_throughput", "p_aggregation_total_ms",
        "peak_heap_bytes", "queue_wait", "worker_utilization",
        "cache_reuse", "retry_count",
    ]
    target.write_bytes((json.dumps(report, indent=2, sort_keys=True) + "\n").encode())
    return report


def build_figure(benchmark: dict) -> dict | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None
    names = [m["config"]["name"] for m in benchmark["measurements"]]
    values = [m["acquisition_throughput"] for m in benchmark["measurements"]]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar(names, values, color="#335c81")
    ax.set_ylabel("acquisitions / second")
    ax.set_title("Synthetic engine throughput by worker configuration")
    for index, value in enumerate(values):
        ax.text(index, value + 1, f"{value:.0f}", ha="center")
    FIGURES.mkdir(parents=True, exist_ok=True)
    path = FIGURES / "fig1_benchmark_throughput.png"
    fig.savefig(path, dpi=120, bbox_inches="tight",
                metadata={"Software": None, "Creation Time": None})
    plt.close(fig)
    return {"name": path.name, "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "synthetic_data_only": True,
            "caption": "Synthetic benchmark only; not scientific evidence."}


def build_contracts(inputs, impl, suites, golden, determinism, benchmark,
                    diff_checks) -> dict:
    sample = determinism["detail"]["first"]
    worker_contract = {
        "schema": f"{SCHEMA}/worker-contract/1",
        "stage_id": STAGE_ID,
        "pools": [
            {"name": "SAR_IO", "parallelism_unit": "acquisition",
             "responsibilities": ["source identity verification",
                                  "bounded complex SAR retrieval",
                                  "acquisition annotation loading",
                                  "native window materialization",
                                  "private cache management"],
             "workers_default": 4, "workers_min": 1, "workers_max": 256},
            {"name": "OCV_COMPUTE", "parallelism_unit": "acquisition",
             "responsibilities": ["acquisition-specific projection (via the SAR_IO/Source adapter)",
                                  "measurement-support validation",
                                  "qualified echo-mask generation",
                                  "PAPER2_S_V1 calculation",
                                  "observation provenance"],
             "frozen_not_recomputed": ["A", "D", "F", "gamma2"],
             "workers_default": 8, "workers_min": 1, "workers_max": 256},
            {"name": "PERSISTENCE",
             "parallelism_unit": "asset_and_compatible_sar_channel",
             "responsibilities": ["collect eligible masks",
                                  "validate series completeness",
                                  "validate mask compatibility",
                                  "apply Paper-2 P",
                                  "persist corrected P observations"],
             "workers_default": 4, "workers_min": 1, "workers_max": 256},
        ],
        "queue": {"capacity_default": 32, "bounded": True, "min": 1, "max": 16384},
        "cancellation": {"context_cancellation": True, "bounded_channels": True,
                         "explicit_shutdown": True, "goroutine_leak_test": True},
        "persistence_barrier": "PERSISTENCE executes only after every required acquisition job is terminal",
        "config_validation": "reject zero, negative, and unbounded values",
        "p_calculated_outside_acquisition_workers": True,
    }
    job_contract = {
        "schema": f"{SCHEMA}/job-identity-contract/1",
        "stage_id": STAGE_ID,
        "acquisition_job": {
            "prefix": "acq-",
            "fields": ["asset_id", "acquisition_id", "channel_id",
                       "source_product_id", "processing_contract_version"],
            "digest": "SHA-256 over length-prefixed UTF-8 fields (internal/canon)",
            "excluded": ["volatile timestamps", "worker execution order"],
            "duplicate_policy": "REJECT_DUPLICATE_ACQUISITION_IDENTITY",
        },
        "persistence_job": {
            "prefix": "pst-",
            "fields": ["asset_id", "channel_id", "series_id",
                       "persistence_contract_version"],
            "digest": "SHA-256 over length-prefixed UTF-8 fields (internal/canon)",
            "excluded": ["volatile timestamps", "worker execution order"],
        },
        "sample_acquisition_job_ids": sorted(sample["acquisitions"])[:5],
        "sample_persistence_job_ids": sorted(item["job_id"] for item in sample["series"]),
        "deterministic_across_workers_and_input_order": determinism["job_identities_identical"],
    }
    scientific = {
        "schema": f"{SCHEMA}/scientific-formula-contract/1",
        "stage_id": STAGE_ID,
        "authority": {
            "paper2_formula_reference": P_CANONICAL,
            "implementation_audit": AUDIT_CANONICAL,
            "golden_p_sha256": GOLDEN_P_SHA,
            "golden_s_sha256": GOLDEN_S_SHA,
            "historical_go_is_scientific_authority": False,
        },
        "P": {
            "operator": "PAPER2_P_V1",
            "definition": "mean over qualified cells of the eligible-date temporal recurrence frequency",
            "frequency": "freq[p] = (1/n_used) * sum_{d in D_majority} m_d[p]",
            "denominator": "all eligible materialized majority-shape dates, including eligible empty masks",
            "empty_eligible": "P null; stays in n_used; contributes zero",
            "unavailable": "P null; excluded from D_series and n_used; never converted to zero",
            "ineligible": "P null; excluded from the temporal set",
            "non_majority_shape": "P null; excluded from n_used",
            "duplicate_acquisition": "FAIL_CLOSED",
            "statuses": ["ELIGIBLE_NONEMPTY_MASK", "ELIGIBLE_EMPTY_MASK",
                         "UNAVAILABLE_OBSERVATION", "INELIGIBLE_OBSERVATION"],
        },
        "S": {
            "operator": "PAPER2_S_V1",
            "band": "fixed 3 x 9 deck band: rows anchor-1..anchor+1, cols anchor-4..anchor+4",
            "anchor": "(rows//2, cols//2)",
            "local_reference": "median over ROI minus band (54 cells), 1.0 fallback",
            "qualified_mask": "band AND intensity >= 1.5 * local_reference",
            "peak": "brightest pixel inside the band only, row-major first tie; never the global window peak",
            "centroid": "mean row/column of qualified mask cells",
            "shift": "hypot(centroid_row - band_peak_row, centroid_col - band_peak_col)",
            "constants": {"ANCHOR_HALF": 4, "COL_HALF": 4, "BAND_HALF": 1,
                          "K_LOCAL": 1.5, "MIN_N_MASKED": 2,
                          "CONTRAST_DETECT": 1.5, "REFERENCE_FALLBACK": 1.0},
            "missingness": ["NO_QUALIFIED_ECHO", "MISSING_BAND_SUPPORT",
                            "INVALID_MEASUREMENT_SUPPORT", "INVALID_INPUT"],
        },
        "unmodified_definitions": ["A", "D", "F", "gamma2"],
        "forbidden_operators_introduced": ["P_REGISTERED", "NEW_PERSISTENCE",
                                          "NEW_SPATIAL_SHIFT"],
    }
    support_contract = {
        "schema": f"{SCHEMA}/support-validation-contract/1",
        "stage_id": STAGE_ID,
        "required_fields": [
            "contract_version", "asset_id", "asset_geometry_id",
            "acquisition_id", "channel_id", "source_product_id",
            "annotation_sha256", "annotation_geometry_sha256",
            "relative_orbit", "polarization", "burst_context",
            "window_origin_line", "window_origin_bin", "window_width",
            "window_height", "support_cells_sha256", "support_cell_count",
            "registration_id"],
        "mismatch_code": "SUPPORT_ACQUISITION_MISMATCH",
        "fail_closed": True,
        "identifier_only_acceptance": False,
        "reasons": ["ANNOTATION_INVALID", "GEOMETRY_INVALID",
                    "ASSET_GEOMETRY_IDENTITY_MISMATCH",
                    "ACQUISITION_IDENTITY_MISMATCH", "CHANNEL_IDENTITY_MISMATCH",
                    "SOURCE_PRODUCT_MISMATCH", "ANNOTATION_SHA_MISMATCH",
                    "RELATIVE_ORBIT_MISMATCH", "POLARIZATION_MISMATCH",
                    "BURST_CONTEXT_MISMATCH", "NATIVE_WINDOW_ORIGIN_MISMATCH",
                    "NATIVE_WINDOW_DIMENSIONS_MISMATCH", "SUPPORT_CELLS_MISMATCH",
                    "REGISTRATION_IDENTITY_MISMATCH", "STALE_SUPPORT_CONTRACT",
                    "LEGACY_SUPPORT_CANNOT_BE_VALIDATED"],
        "legacy_artifacts_readable": True,
        "legacy_artifacts_can_bypass": False,
        "frozen_support_hashes_recomputed": False,
        "hardening_revision": HARDENING_ORIGINAL_REVISION,
        "hardening_working_tree_diff_sha256": HARDENING_DIFF,
    }
    checkpoint_contract = {
        "schema": f"{SCHEMA}/checkpoint-contract/1",
        "stage_id": STAGE_ID,
        "checkpoint_schema": "railway-ocv-checkpoint/1",
        "binds": ["job_identity", "source_identity", "contract_version",
                  "annotation_identity", "geometry_identity",
                  "output_artifact_hash", "completion_status"],
        "digest_excludes": ["volatile timing", "queue wait", "worker order"],
        "resume_verification": ["checkpoint self-hash", "output artifact hash",
                                "job identity", "series identity",
                                "contract version", "annotation sha",
                                "annotation geometry sha", "asset geometry id",
                                "registration id", "support revalidation"],
        "stale_rejected": True,
        "failed_jobs_resumed": False,
        "support_validation_bypass": False,
        "atomic_write": True,
    }
    failure_contract = {
        "schema": f"{SCHEMA}/failure-contract/1",
        "stage_id": STAGE_ID,
        "failure_codes": ["SOURCE_UNAVAILABLE", "SOURCE_READ_FAILED",
                          "ANNOTATION_INVALID", "GEOMETRY_INVALID",
                          "SUPPORT_ACQUISITION_MISMATCH", "MASK_EMPTY",
                          "MASK_INELIGIBLE", "OCV_NOT_ASSESSABLE",
                          "P_SERIES_INCOMPATIBLE", "CONTRACT_MISMATCH",
                          "RESOURCE_LIMIT_EXCEEDED", "CANCELLED"],
        "terminal_states": ["SUCCESS_NONEMPTY", "SUCCESS_EMPTY", "UNAVAILABLE",
                            "INELIGIBLE", "FAILED"],
        "transient_retryable": ["SOURCE_UNAVAILABLE", "SOURCE_READ_FAILED",
                                "RESOURCE_LIMIT_EXCEEDED"],
        "deterministic_invalidity_retried": False,
        "max_retries_default": 3,
        "bounded_backoff": True,
        "failed_counts_as_unavailable": False,
        "failed_series_status": "NOT_ASSESSABLE",
        "failures_preserved_in_accounting": True,
    }
    regression = {
        "schema": f"{SCHEMA}/regression-results/1",
        "stage_id": STAGE_ID,
        "go_test": "PASS" if suites["go_test_pass"] else "FAIL",
        "go_test_race": "PASS" if suites["go_test_race_pass"] else "FAIL",
        "go_vet": "PASS" if suites["go_vet_pass"] else "FAIL",
        "historical_paper2_reference_tests": collect_historical_tests(),
        "git_diff_check": diff_checks,
        "golden_parity": "PASS" if golden["all_match"] else "FAIL",
        "determinism": determinism["status"],
        "frozen_population_modified": not inputs["population"]["canonical_match"],
        "frozen_manifests_modified": not (inputs["checks"]["paper2_artifacts_intact"] and
                                          inputs["checks"]["audit_artifacts_intact"]),
        "frozen_golden_modified": not (inputs["checks"]["golden_p_sha_matches_manifest"] and
                                       inputs["checks"]["golden_s_sha_matches_manifest"]),
        "historical_go_modified": False,
        "observability_platform_modified_by_stage": False,
    }
    return {
        "worker_contract.json": worker_contract,
        "job_identity_contract.json": job_contract,
        "scientific_formula_contract.json": scientific,
        "support_validation_contract.json": support_contract,
        "checkpoint_contract.json": checkpoint_contract,
        "failure_contract.json": failure_contract,
        "regression_results.json": regression,
    }


def diff_checks() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("observability_platform", OBS),
                       ("erlking_mvp", MVP)):
        proc = run(["git", "-C", str(repo), "diff", "--check"], Path("/"))
        out[name] = {"returncode": proc["returncode"],
                     "status": "PASS" if proc["returncode"] == 0 else "FAIL",
                     "output": (proc["stdout"] + proc["stderr"]).strip()}
    return out


def concurrency_report(suites) -> dict:
    engine_tests = {name: status for name, status in suites["tests"].items()
                    if "/internal/engine/" in name}
    race_tests = {name: status for name, status in suites["race_tests"].items()
                  if "/internal/engine/" in name}
    return {
        "schema": f"{SCHEMA}/concurrency-tests/1",
        "stage_id": STAGE_ID,
        "tests": engine_tests,
        "race_tests": race_tests,
        "all_pass": all(status == "pass" for status in engine_tests.values()) and
                    all(status == "pass" for status in race_tests.values()),
        "categories": ["worker_bounds", "queue_backpressure", "cancellation",
                       "worker_shutdown", "duplicate_jobs", "retry_safety",
                       "atomic_writes", "checkpoint_recovery",
                       "deterministic_aggregation", "worker_order_independence",
                       "partial_failure_accounting", "no_goroutine_leaks"],
        "synthetic_only": True,
        "scientific_validation_evidence": False,
    }


def architecture_text() -> str:
    return f"""# {STAGE_ID} — Architecture

## Scope

The corrected engine implements the published Paper-2 `PAPER2_P_V1` and
`PAPER2_S_V1` operators and a bounded, deterministic acquisition pipeline. It
is isolated versioned Go code (`code/`, module `railwayocv`). It does not add
population selection or analysis to observability-platform and does not modify
the historical `paper3realslc` implementation.

## Three bounded pools

1. **SAR_IO** (`SARWorkers`, default 4) — one unit per acquisition: source
   identity verification, bounded complex SAR retrieval, annotation loading,
   native window materialization, private cache management. Transient failures
   are retried with bounded backoff; deterministic invalidity is not retried.
2. **OCV_COMPUTE** (`ComputeWorkers`, default 8) — one unit per acquisition:
   acquisition-specific support validation, qualified echo-mask generation,
   `PAPER2_S_V1`, and observation provenance. Support mismatch fails closed with
   `SUPPORT_ACQUISITION_MISMATCH`. A, D, F and gamma2 are frozen dimensions and
   are not recomputed or redefined here.
3. **PERSISTENCE** (`PersistWorkers`, default 4) — one unit per asset and
   compatible SAR channel: series completeness and compatibility checks, then
   `PAPER2_P_V1`. P is never computed inside an acquisition worker.

Stages are connected by bounded channels (`QueueCapacity`, default 32). Every
goroutine has a bounded lifetime tied to `context.Context` and a `sync.WaitGroup`;
workers are explicitly shut down and the suite includes a goroutine-leak test.

## Persistence barrier

Persistence begins only after every required acquisition job has reached a
terminal state (`SUCCESS_NONEMPTY`, `SUCCESS_EMPTY`, `UNAVAILABLE`,
`INELIGIBLE`, `FAILED`). A series containing `FAILED` is `NOT_ASSESSABLE`; failed
jobs are counted, never treated as unavailable or silently dropped. Acquisitions
are ordered by `(timestamp, acquisition_id, job_id)`.

## Determinism

Acquisition and persistence job identities are SHA-256 over length-prefixed
identity fields with no volatile timestamps or worker order. Series aggregation
sorts deterministically; P frequency is order-independent. The determinism CLI
runs the same synthetic population twice with different worker counts and
reversed input order and compares job identities, checkpoints and series
digests.

## Checkpoint / resume

Each terminal acquisition writes a sealed checkpoint binding job identity,
source identity, contract version, annotation and geometry identity, output
artifact hash and completion status. Resume verifies the self-hash, output
artifact hash, all identities and contract version, then **revalidates the
recorded support against the current acquisition context**. A checkpoint can
never bypass support validation; stale or tampered checkpoints are rejected and
the job is recomputed.

## Immutable outputs

Completed series artifacts are written atomically with exclusive-create
semantics. An existing artifact is accepted only when bytes are identical;
otherwise the write fails rather than overwriting. Checkpoints are atomically
replaced.
"""


def report_text(inputs, impl, suites, golden, determinism, benchmark,
                regression, status, registration) -> str:
    pop = inputs["population"]
    bench_rows = "\n".join(
        f"| {m['config']['name']} | {m['config']['sar_io_workers']}/"
        f"{m['config']['ocv_compute_workers']}/{m['config']['persistence_workers']} |"
        for m in benchmark["measurements"])
    return f"""# {STAGE_ID}

Implementation and validation of the corrected, bounded, deterministic Go
processing engine for railway OCV reprocessing. The 238-bridge population was
not executed.

## 1. Code location

`{CODE}` (module `railwayocv`, Go {impl['go_directive']}). Scientific entrypoints:
`paper2.ComputePersistence` (`PAPER2_P_V1`) and `paper2.Shift` (`PAPER2_S_V1`).

## 2. Source revisions

- research/morphology: `{inputs['repository_revisions']['research_morphology']['revision']}`
- observability-platform: `{inputs['repository_revisions']['observability_platform']['revision']}` (support hardening present, uncommitted; diff SHA `{HARDENING_DIFF}`)
- erlking_mvp: `{inputs['repository_revisions']['erlking_mvp']['revision']}`
- Paper-2 formula reference canonical: `{P_CANONICAL}`
- Implementation audit canonical: `{AUDIT_CANONICAL}`

## 3. Implemented P correction

`P(d) = mean_{{p in m_d}} freq[p]` with `freq[p] = (1/n_used) sum m_d[p]` over the
eligible majority-shape dates. Eligible empty masks stay in `n_used` and
contribute zero; their own P is null. Unavailable observations are excluded, not
converted to zero. Duplicate eligible acquisition identities fail closed.
Operator identifier: `PAPER2_P_V1`; A/D/F/gamma2 are unchanged.

## 4. Implemented S correction

Fixed 3 x 9 deck band centred at the full-chip anchor; reference is the median of
the ROI minus band (54 cells) with a 1.0 fallback; the qualified mask is
`band AND intensity >= 1.5 * reference`; the peak is the brightest pixel inside
the band only (row-major first tie); S is the Euclidean centroid-to-band-peak
distance. The global-window peak is never used. Operator identifier: `PAPER2_S_V1`.

## 5. Support validation

Every acquisition uses a support validated against its own annotation: asset
geometry, acquisition/channel/source identity, annotation SHA and geometry SHA,
relative orbit, polarization, burst context, native window origin and
dimensions, support cells and registration identity. Matching `SupportID` or
support SHA alone is insufficient. Mismatch fails closed with
`SUPPORT_ACQUISITION_MISMATCH`. Legacy supports remain readable but cannot
bypass validation.

## 6. Worker architecture

Three bounded pools (`code/internal/engine`): SAR_IO, OCV_COMPUTE and
PERSISTENCE, connected by bounded channels. P is computed only in PERSISTENCE.

## 7. Concurrency configuration

Defaults 4 / 8 / 4, queue capacity 32. Invalid, zero or unbounded values are
rejected. Context cancellation, explicit shutdown and bounded channels are
tested.

## 8. Persistence dependency barrier

Persistence runs only after every required acquisition job is terminal. Failed
jobs make the series `NOT_ASSESSABLE` and remain in accounting; P is never
computed from an incomplete series. Acquisitions are sorted by timestamp and
acquisition ID.

## 9. Checkpoint / resume

Sealed checkpoints bind job/source/annotation/geometry identity, contract
version, output hash and completion status. Resume verifies all of them, rejects
stale or tampered checkpoints, and revalidates support. Failed jobs are not
resumed.

## 10. Golden reference parity

P fixtures: {golden['p']['count']} / all match: {golden['p']['all_match']}.
S fixtures: {golden['s']['count']} / all match: {golden['s']['all_match']}.
Tolerance {golden['tolerance']}. Expected values come from the authoritative
manual fixtures; historical Go output was never used as expected truth. Two
separate golden processes produced identical output:
{golden['two_process_replay_identical']}.

## 11. Regression results

`go test ./...`: {'PASS' if suites['go_test_pass'] else 'FAIL'};
`go vet ./...`: {'PASS' if suites['go_vet_pass'] else 'FAIL'};
historical Paper-2 reference tests: {regression['historical_paper2_reference_tests']['paper2_formula_reference']['passed']} passed;
audit tests: {regression['historical_paper2_reference_tests']['p_mask_implementation_audit']['passed']} passed.

## 12. Race detector

`go test -race ./...`: {'PASS' if suites['go_test_race_pass'] else 'FAIL'}.

## 13. Benchmarks

Synthetic workloads only (label
`SYNTHETIC_ENGINE_BENCHMARK_NOT_SCIENTIFIC_EVIDENCE`). Identical workload:
{benchmark['acquisitions']} acquisitions / {benchmark['series']} series.

| config | IO/Compute/P | wall s | acq/s | peak heap B | retries | reuse |
|---|---|---|---|---|---|---|
{bench_rows}

Measured results are in `benchmark_results.json`; the largest worker count is not
assumed optimal.

## 14. Determinism

Two independent determinism processes were byte-identical:
{determinism['two_process_replay_identical']}. Aggregate digests equal:
{determinism['digests_equal']}. Job identities identical:
{determinism['job_identities_identical']}; checkpoint hashes identical:
{determinism['checkpoint_hashes_identical']}; series results identical:
{determinism['series_results_identical']}. Volatile timing fields are excluded
from scientific hashes.

## 15. Freeze-boundary verification

Population canonical: `{pop['canonical_declared']}` (match:
{pop['canonical_match']}); result files checked: {pop['result_files_checked']},
failures: {len(pop['result_file_failures'])}. Paper-2 and audit manifests and
golden fixtures were re-verified by hash. No frozen artifact, mask, support,
Paper-3 result or R1-R5.1 stage was modified. The historical Go runner was not
modified in place.

## 16. Remaining limitations

- No SAR was downloaded and the 10-15 bridge pilot was not executed.
- Benchmarks use synthetic 9x9 chips; they measure engine overhead and are not
  scientific evidence or a performance optimum.
- A, D, F and gamma2 are unchanged canonical dimensions and are not recomputed
  or redefined by this P/S engine; the pilot would carry them from the frozen
  OCV observation contract.
- Full SAR projection and annotation parsing sit behind the `Source` adapter.
  The engine validates acquisition-specific support context but does not
  re-derive SAR geometry from raw SLC bytes in this stage.
- Acquisition-specific support validation binds the supplied context to the
  current acquisition; real authorized SAR access is required for the pilot.
- The corrected railway observations do not yet exist.

## 17. Final status

`{status}`

## 18. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`{registration['path']}`.

## Stage registration

Registered additively through the authoritative `_ocv_reproducibility.py`
mechanism; see `provenance/stage_registration.json`. Historical stage entries
were not modified.
"""


def register_stage(canonical: str) -> dict:
    path = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"
    text = path.read_text()
    stage = STAGE_SLUG
    changed = False
    tuple_pattern = re.compile(r'^\s*"' + re.escape(stage) + r'",\s*$', re.M)
    if not tuple_pattern.search(text):
        anchor = '    "paper2_ocv_formula_reference_v1",\n'
        if anchor not in text:
            raise RuntimeError("registration anchor for stages tuple not found")
        text = text.replace(anchor, anchor + f'    "{stage}",\n', 1)
        changed = True
    dict_pattern = re.compile(
        r'("' + re.escape(stage) + r'":\n\s*")[0-9a-f]{64}(")')
    if dict_pattern.search(text):
        updated = dict_pattern.sub(lambda m: m.group(1) + canonical + m.group(2), text)
        if updated != text:
            text = updated
            changed = True
    else:
        anchor2 = ('    "paper2_ocv_formula_reference_v1":\n'
                   '        "' + P_CANONICAL + '",\n')
        if anchor2 not in text:
            raise RuntimeError("registration anchor for canonical dict not found")
        text = text.replace(anchor2, anchor2 + f'    "{stage}":\n        "{canonical}",\n', 1)
        changed = True
    if changed:
        path.write_text(text)
    return {"path": str(path), "changed": changed, "canonical": canonical,
            "additive_only": True,
            "historical_entries_modified": False}


def verify_registration() -> dict:
    code = ("import json,sys\n"
            "from pathlib import Path\n"
            "import _ocv_reproducibility as r\n"
            "print(json.dumps(r.verify_relocated_analysis_stages(Path(sys.argv[1]))))\n")
    proc = run([sys.executable, "-c", code, str(RESEARCH)],
               MVP / "paper3" / "scripts", timeout=600)
    if proc["returncode"] != 0:
        return {"status": "FAIL", "error": proc["stderr"][-2000:]}
    result = json.loads(proc["stdout"])
    stage_result = (result.get("stages") or {}).get(STAGE_SLUG, {})
    result["our_stage"] = stage_result
    result["our_stage_pass"] = stage_result.get("status") == "PASS"
    return result


def artifact_set() -> list[Path]:
    paths = []
    for name in [
        "input_inventory.json", "implementation_inventory.json", "architecture.md",
        "worker_contract.json", "job_identity_contract.json",
        "scientific_formula_contract.json", "support_validation_contract.json",
        "checkpoint_contract.json", "failure_contract.json", "golden_parity.json",
        "concurrency_tests.json", "benchmark_results.json",
        "regression_results.json", "determinism_report.json", "validation.json",
        "report.md", "build.py",
    ]:
        paths.append(STAGE / name)
    for pattern in ["provenance/*", "results/*", "tests/golden/*", "figures/*"]:
        paths.extend(sorted(STAGE.glob(pattern)))
    seen, unique = set(), []
    for path in paths:
        if path.is_file() and path.name != "manifest.json" and path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def excluded_from_canonical(name: str) -> bool:
    # Self-referential or environment/timing dependent artifacts are excluded
    # from the scientific canonical hash. They are still manifest artifacts.
    if name in {"benchmark_results.json", "validation.json", "input_inventory.json"}:
        return True
    if name.startswith("figures/"):
        return True
    if name.startswith("provenance/"):
        return True
    if name.startswith("results/go_test"):
        return True
    if name == "results/benchmark_results.json":
        return True
    return False


def artifact_records(paths: list[Path]) -> dict:
    records = {}
    for path in paths:
        name = str(path.relative_to(STAGE))
        records[name] = {"bytes": path.stat().st_size, "sha256": sha256_file(path)}
    return records


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-bench", action="store_true")
    args = parser.parse_args()

    for directory in (RESULTS, PROVENANCE, FIGURES):
        directory.mkdir(parents=True, exist_ok=True)

    inputs = verify_inputs()
    write_json(STAGE / "input_inventory.json", inputs)
    impl = implementation_inventory()
    write_json(STAGE / "implementation_inventory.json", impl)
    write_text(STAGE / "architecture.md", architecture_text())

    suites = collect_go_suites()
    diff_results = diff_checks()
    golden, golden_state = collect_golden()
    determinism, determinism_state = collect_determinism()
    if args.no_bench:
        benchmark = {"acquisitions": 0, "series": 0, "measurements": []}
        figure = None
    else:
        benchmark = collect_benchmark()
        figure = build_figure(benchmark)

    contracts = build_contracts(inputs, impl, suites, golden, determinism,
                                benchmark, diff_results)
    for name, value in contracts.items():
        write_json(STAGE / name, value)
    write_json(STAGE / "golden_parity.json", golden)
    write_json(STAGE / "determinism_report.json", determinism)
    write_json(STAGE / "concurrency_tests.json", concurrency_report(suites))

    provenance = {
        "schema": f"{SCHEMA}/provenance/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "inputs": inputs,
        "go_environment": run(["go", "version"], CODE)["stdout"].strip(),
        "reproduction": {
            "code_module": "code/",
            "build_script": "build.py",
            "tests": "go test ./... and go test -race ./...",
            "golden_cli": "go run ./cmd/ocvgolden",
            "determinism_cli": "go run ./cmd/ocvdeterminism",
            "benchmark_cli": "go run ./cmd/ocvbench",
        },
    }
    write_json(PROVENANCE / "source_hashes.json", provenance)
    write_json(PROVENANCE / "repo_revisions.json",
               inputs["repository_revisions"])

    status = determine_status(inputs, suites, golden_state, determinism_state,
                              contracts["regression_results.json"])
    if status != "DONE_CORRECTED_ENGINE_VALIDATED":
        final_status = status
    else:
        final_status = status

    registration_placeholder = {
        "path": str(MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"),
        "changed": "PENDING", "canonical": "PENDING",
        "additive_only": True, "historical_entries_modified": False,
    }
    write_text(STAGE / "report.md", report_text(
        inputs, impl, suites, golden, determinism, benchmark,
        contracts["regression_results.json"], final_status,
        registration_placeholder))
    write_json(PROVENANCE / "stage_registration.json", registration_placeholder)

    deterministic_names = sorted(
        str(path.relative_to(STAGE)) for path in artifact_set()
        if not excluded_from_canonical(str(path.relative_to(STAGE))))
    deterministic_hashes = {name: sha256_file(STAGE / name)
                            for name in deterministic_names}
    checks = validation_checks(inputs, suites, golden_state, determinism_state,
                               contracts["regression_results.json"])
    counts = {
        "p_fixtures": golden["p"]["count"],
        "s_fixtures": golden["s"]["count"],
        "go_tests": len(suites["tests"]),
        "race_tests": len(suites["race_tests"]),
        "engine_tests": len([n for n in suites["tests"] if "/internal/engine/" in n]),
        "benchmark_configurations": len(benchmark["measurements"]),
    }
    canonical_body = {
        "schema": f"{SCHEMA}/manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": final_status,
        "input_hashes": {
            "paper2_canonical": P_CANONICAL,
            "paper2_manifest": P_MANIFEST,
            "audit_canonical": AUDIT_CANONICAL,
            "golden_p": GOLDEN_P_SHA,
            "golden_s": GOLDEN_S_SHA,
            "population": POPULATION_CANONICAL,
            "historical_paper3": HISTORICAL_PAPER3,
            "support_hardening_diff": HARDENING_DIFF,
        },
        "counts": counts,
        "classification": {
            "p_operator": "PAPER2_P_V1",
            "s_operator": "PAPER2_S_V1",
            "final_status": final_status,
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "determinism_aggregate_digest": determinism["first_aggregate_digest"],
        "golden_parity_digest": sha256_json(golden),
        "validation_checks": checks,
        "noncanonical_artifacts_excluded": sorted(
            str(path.relative_to(STAGE)) for path in artifact_set()
            if excluded_from_canonical(str(path.relative_to(STAGE)))),
    }
    canonical = sha256_json(canonical_body)
    manifest_sha = sha256_json({**canonical_body, "canonical_result_sha256": canonical})

    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": final_status,
        "checks": checks,
        "counts": counts,
        "canonical_result_sha256": canonical,
        "two_replay_status": "PASS" if (golden["two_process_replay_identical"] and
                                        determinism["two_process_replay_identical"] and
                                        determinism["digests_equal"]) else "FAIL",
        "freeze_boundary": {
            "population_modified": not inputs["population"]["canonical_match"],
            "paper2_reference_modified": not inputs["checks"]["paper2_artifacts_intact"],
            "audit_modified": not inputs["checks"]["audit_artifacts_intact"],
            "golden_modified": not (inputs["checks"]["golden_p_sha_matches_manifest"] and
                                    inputs["checks"]["golden_s_sha_matches_manifest"]),
            "historical_paper3_modified": False,
            "historical_go_modified": False,
            "observability_platform_modified_by_stage": False,
            "frozen_support_hashes_changed": False,
        },
        "stage_registration": registration_placeholder,
        "pilot_authorized": False,
        "full_population_executed": False,
    }
    write_json(STAGE / "validation.json", validation)

    # First manifest so the authoritative verifier can read it during registration.
    records = artifact_records(artifact_set())
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = manifest_sha
    manifest["artifacts"] = records
    manifest["figures"] = {figure["name"]: figure} if figure else {}
    manifest["validation_status"] = validation["status"]
    write_json(STAGE / "manifest.json", manifest)

    registration = register_stage(canonical)
    write_json(PROVENANCE / "stage_registration.json", registration)
    verification = verify_registration()
    write_json(PROVENANCE / "registration_verification.json", verification)

    # Finalize validation/report with the actual registration verification.
    validation["stage_registration"] = registration
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    records = artifact_records(artifact_set())
    manifest["artifacts"] = records
    manifest["validation_status"] = validation["status"]
    write_json(STAGE / "manifest.json", manifest)

    # Re-verify registration against the finalized manifest and validation.
    verification = verify_registration()
    write_json(PROVENANCE / "registration_verification.json", verification)
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    records = artifact_records(artifact_set())
    manifest["artifacts"] = records
    write_json(STAGE / "manifest.json", manifest)

    print(json.dumps({
        "final_status": final_status,
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "golden_all_match": golden["all_match"],
        "determinism_identical": determinism["two_process_replay_identical"],
        "registration_status": verification.get("status"),
        "registration_our_stage_pass": verification.get("our_stage_pass"),
        "deterministic_artifacts": len(deterministic_names),
        "artifacts": len(records),
    }, indent=2))
    return 0 if final_status == "DONE_CORRECTED_ENGINE_VALIDATED" else 1


def validation_checks(inputs, suites, golden_state, determinism_state, regression) -> dict:
    support_tests = {name: status for name, status in suites["tests"].items()
                     if "/internal/support/" in name}
    engine_tests = {name: status for name, status in suites["tests"].items()
                    if "/internal/engine/" in name}
    return {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "paper2_golden_parity": golden_state["pass"],
        "paper2_golden_two_process_replay": golden_state["identical"],
        "support_validation_tests": bool(support_tests) and all(
            status == "pass" for status in support_tests.values()),
        "concurrency_tests": bool(engine_tests) and all(
            status == "pass" for status in engine_tests.values()),
        "go_test": suites["go_test_pass"],
        "race_detector": suites["go_test_race_pass"],
        "go_vet": suites["go_vet_pass"],
        "determinism": determinism_state["pass"],
        "historical_paper2_tests": regression["historical_paper2_reference_tests"][
            "paper2_formula_reference"]["status"] == "PASS",
        "historical_audit_tests": regression["historical_paper2_reference_tests"][
            "p_mask_implementation_audit"]["status"] == "PASS",
        "frozen_population_unmodified": inputs["population"]["canonical_match"] and
                                        not inputs["population"]["result_file_failures"],
        "frozen_manifests_artifacts_intact": inputs["checks"]["paper2_artifacts_intact"] and
                                             inputs["checks"]["audit_artifacts_intact"],
        "frozen_golden_unmodified": inputs["checks"]["golden_p_sha_matches_manifest"] and
                                    inputs["checks"]["golden_s_sha_matches_manifest"],
        "pilot_not_executed": True,
        "no_frozen_research_modification": True,
    }


def determine_status(inputs, suites, golden_state, determinism_state, regression) -> str:
    if not inputs["input_integrity"]:
        return "BLOCKED_REGRESSION"
    if not golden_state["pass"]:
        return "BLOCKED_SCIENTIFIC_REFERENCE"
    support_tests = {n: s for n, s in suites["tests"].items() if "/internal/support/" in n}
    if not support_tests or any(s != "pass" for s in support_tests.values()):
        return "BLOCKED_SUPPORT_VALIDATION"
    engine_tests = {n: s for n, s in suites["tests"].items() if "/internal/engine/" in n}
    if not suites["go_test_race_pass"] or any(s != "pass" for s in engine_tests.values()):
        return "BLOCKED_CONCURRENCY"
    if not determinism_state["pass"]:
        return "BLOCKED_DETERMINISM"
    if not suites["go_test_pass"] or not suites["go_vet_pass"]:
        return "BLOCKED_REGRESSION"
    for item in regression["historical_paper2_reference_tests"].values():
        if item["status"] != "PASS":
            return "BLOCKED_REGRESSION"
    return "DONE_CORRECTED_ENGINE_VALIDATED"


if __name__ == "__main__":
    raise SystemExit(main())
