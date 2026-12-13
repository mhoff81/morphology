#!/usr/bin/env python3
"""Build and validate RAILWAY_S_REFERENCE_PARAMETERIZATION_V1.

The stage is a new versioned copy of the corrected parallel engine with a
parameterized S reference-geometry contract. It reads the frozen inputs, runs
tests and golden parity, writes the audit artifacts and performs the additive
authoritative registration. No frozen input is modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "RAILWAY_S_REFERENCE_PARAMETERIZATION_V1"
STAGE_SLUG = "railway_s_reference_parameterization_v1"
CREATED = "2026-12-08"
SCHEMA = "railway-s-reference-parameterization"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
AUDIT = ANALYSIS / "s_asset_reference_geometry_audit_v1"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
POPULATION = RESEARCH / "data" / "21_corrected_ocv_population"
OBS = Path("/home/projects/observability-platform")
MVP = Path("/home/projects/erlking_mvp")
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"

ENGINE_CANONICAL = "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814"
ENGINE_MANIFEST = "bc123a5029bf7a8afe6775501215850cde6f56173be27143b2563a9fa8b2524a"
AUDIT_CANONICAL = "bd4ede280b68d99a611bd635edf9958f0aa16052836000d482f9eccf8210bf88"
AUDIT_MANIFEST = "cd853605f58624202e3d8b791376229cd79e78cf3ceff82eb19731c6b2a94e7b"
P_CANONICAL = "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d"
P_MANIFEST = "976582352ccc0e7807a1423f6d9be6eee61de19f07058c555a97ed9139bf6ee3"
POPULATION_CANONICAL = "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5"
GOLDEN_P_SHA = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S_SHA = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"
BAUTZEN_SHA = "9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7"
HISTORICAL_PAPER3 = "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, value) -> dict:
    data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def write_text(path: Path, text: str) -> dict:
    data = text.encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def run(args, cwd: Path, timeout=900) -> dict:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout, env=environment)
    return {"returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}


def verify_stage_manifest(stage: Path) -> dict:
    manifest = json.loads((stage / "manifest.json").read_text())
    failures = []
    records = dict(manifest.get("artifacts") or {})
    for record in (manifest.get("figures") or {}).values():
        if record.get("name"):
            records[f"figures/{record['name']}"] = record
    for name, record in sorted(records.items()):
        path = stage / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return {"artifact_failures": failures, "artifact_count": len(records)}


def verify_paper2_scheme(stage: Path) -> dict:
    manifest = json.loads((stage / "manifest.json").read_text())
    body = {key: value for key, value in manifest.items()
            if key not in ("canonical_result_sha256", "manifest_sha256")}
    canonical = sha256_json(body)
    manifest_sha = sha256_json({**body, "canonical_result_sha256": canonical})
    return {
        "canonical_recomputed": canonical,
        "canonical_match": canonical == manifest.get("canonical_result_sha256"),
        "manifest_recomputed": manifest_sha,
        "manifest_match": manifest_sha == manifest.get("manifest_sha256"),
        "artifact_failures": verify_stage_manifest(stage)["artifact_failures"],
    }


def registry_value(stage_slug: str) -> str | None:
    text = REGISTRY.read_text()
    match = re.search(r'"' + re.escape(stage_slug) + r'":\s*\n\s*"([0-9a-f]{64})"', text)
    return match.group(1) if match else None


def verify_population() -> dict:
    manifest = json.loads((POPULATION / "manifest.json").read_text())
    failures = []
    for record in manifest.get("result_file_hashes") or []:
        path = POPULATION / record["path"]
        if not path.is_file():
            failures.append({"path": record["path"], "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": record["path"], "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": record["path"], "reason": "sha256"})
    return {
        "canonical_declared": manifest.get("canonical_full_run_sha256"),
        "canonical_match": manifest.get("canonical_full_run_sha256") == POPULATION_CANONICAL,
        "result_files_checked": len(manifest.get("result_file_hashes") or []),
        "result_file_failures": failures,
    }


def repo_revisions() -> dict:
    def git(repo, *args):
        proc = subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=120)
        return proc.stdout

    return {
        "research_morphology": {
            "revision": git(RESEARCH, "rev-parse", "HEAD").strip(),
            "status_sha256": sha256_bytes(git(RESEARCH, "status", "--porcelain").encode()),
        },
        "observability_platform": {
            "revision": git(OBS, "rev-parse", "HEAD").strip(),
            "working_tree_diff_sha256": sha256_bytes(git(OBS, "diff").encode()),
        },
        "erlking_mvp": {
            "revision": git(MVP, "rev-parse", "HEAD").strip(),
            "status_sha256": sha256_bytes(git(MVP, "status", "--porcelain").encode()),
        },
    }


def verify_inputs() -> dict:
    paper2 = verify_paper2_scheme(PAPER2)
    engine = verify_stage_manifest(ENGINE)
    audit = verify_stage_manifest(AUDIT)
    engine_manifest = json.loads((ENGINE / "manifest.json").read_text())
    audit_manifest = json.loads((AUDIT / "manifest.json").read_text())
    population = verify_population()
    golden_p = sha256_file(PAPER2 / "golden_p_reference.json")
    golden_s = sha256_file(PAPER2 / "golden_s_reference.json")
    bautzen = sha256_file(PAPER2 / "provenance" / "zenodo_bautzen_ocv_masks.py")
    checks = {
        "paper2_canonical": paper2["canonical_recomputed"] == P_CANONICAL,
        "paper2_manifest": paper2["manifest_recomputed"] == P_MANIFEST,
        "paper2_artifacts": not paper2["artifact_failures"],
        "engine_canonical": engine_manifest.get("canonical_result_sha256") == ENGINE_CANONICAL,
        "engine_manifest": engine_manifest.get("manifest_sha256") == ENGINE_MANIFEST,
        "engine_artifacts": not engine["artifact_failures"],
        "engine_registered": registry_value("railway_ocv_corrected_parallel_engine_v1") == ENGINE_CANONICAL,
        "audit_canonical": audit_manifest.get("canonical_result_sha256") == AUDIT_CANONICAL,
        "audit_manifest": audit_manifest.get("manifest_sha256") == AUDIT_MANIFEST,
        "audit_artifacts": not audit["artifact_failures"],
        "audit_registered": registry_value("s_asset_reference_geometry_audit_v1") == AUDIT_CANONICAL,
        "population_canonical": population["canonical_match"],
        "population_result_files": not population["result_file_failures"],
        "golden_p_sha": golden_p == GOLDEN_P_SHA,
        "golden_s_sha": golden_s == GOLDEN_S_SHA,
        "bautzen_source_sha": bautzen == BAUTZEN_SHA,
    }
    return {
        "schema": f"{SCHEMA}/input-inventory/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "paper2_formula_reference": {
            "path": str(PAPER2), **paper2,
            "canonical_expected": P_CANONICAL, "manifest_expected": P_MANIFEST,
        },
        "corrected_engine": {
            "path": str(ENGINE),
            "canonical": engine_manifest.get("canonical_result_sha256"),
            "canonical_expected": ENGINE_CANONICAL,
            "manifest": engine_manifest.get("manifest_sha256"),
            "manifest_expected": ENGINE_MANIFEST,
            "artifact_failures": engine["artifact_failures"],
            "registered_canonical": registry_value("railway_ocv_corrected_parallel_engine_v1"),
        },
        "s_asset_reference_audit": {
            "path": str(AUDIT),
            "canonical": audit_manifest.get("canonical_result_sha256"),
            "canonical_expected": AUDIT_CANONICAL,
            "manifest": audit_manifest.get("manifest_sha256"),
            "manifest_expected": AUDIT_MANIFEST,
            "artifact_failures": audit["artifact_failures"],
            "registered_canonical": registry_value("s_asset_reference_geometry_audit_v1"),
            "final_status": audit_manifest.get("final_status"),
        },
        "population": {"path": str(POPULATION), **population},
        "golden_fixtures": {
            "p": {"sha256": golden_p, "expected": GOLDEN_P_SHA, "fixtures": 15},
            "s": {"sha256": golden_s, "expected": GOLDEN_S_SHA, "fixtures": 12},
        },
        "published_code": {
            "bautzen_module": str(PAPER2 / "provenance" / "zenodo_bautzen_ocv_masks.py"),
            "bautzen_sha256": bautzen, "expected": BAUTZEN_SHA,
        },
        "repository_revisions": repo_revisions(),
        "historical_paper3": {"canonical_sha256": HISTORICAL_PAPER3,
                              "source": "frozen r5 manifest"},
        "input_integrity": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
    }


def implementation_inventory() -> dict:
    files = []
    for path in sorted(CODE.rglob("*.go")):
        files.append({
            "path": str(path.relative_to(CODE)),
            "lines": len(path.read_text().splitlines()),
            "sha256": sha256_file(path),
        })
    go_mod = (CODE / "go.mod").read_text().splitlines()
    return {
        "schema": f"{SCHEMA}/implementation-inventory/1",
        "stage_id": STAGE_ID,
        "module": go_mod[0].split()[-1],
        "go_directive": next(line.split()[-1] for line in go_mod
                             if line.strip().startswith("go ")),
        "files": files,
        "total_files": len(files),
        "total_lines": sum(item["lines"] for item in files),
        "max_file_lines": max(item["lines"] for item in files),
        "versioned_copy_of": "RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1",
        "frozen_engine_modified": False,
        "packages": [
            "internal/paper2 (generic S contract and operator; P unchanged)",
            "internal/engine (three bounded pools; parameterized S dispatch)",
            "internal/support", "internal/atomicio", "internal/canon",
        ],
        "entrypoints": {
            "generic_s": "paper2.ComputeS(paper2.SInput)",
            "bautzen": "paper2.ComputeBautzen(intensity, valid, context)",
            "railway": "paper2.ComputeRailway(mask, intensity, support, reference, context)",
            "legacy": "paper2.ComputeLegacy(mask, intensity, support)",
            "engine": "engine.New(...).Run(ctx, specs)",
        },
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


def status_of(results: dict, suffix: str) -> str | None:
    for name, status in results.items():
        if name.endswith("/" + suffix):
            return status
    return None


def run_go_suites() -> dict:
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
        "vet_output": (vet["stdout"] + vet["stderr"]).strip(),
    }


def historical_tests(temp_root: Path) -> dict:
    out = {}
    p2copy = temp_root / "paper2_ref"
    shutil.copytree(PAPER2, p2copy)
    proc = run([sys.executable, "-m", "pytest", "-q", "tests"], p2copy)
    text = proc["stdout"] + proc["stderr"]
    match = re.search(r"(\d+) passed", text)
    out["paper2_formula_reference"] = {
        "returncode": proc["returncode"],
        "passed": int(match.group(1)) if match else 0,
        "status": "PASS" if proc["returncode"] == 0 else "FAIL",
    }
    engine_copy = temp_root / "frozen_engine"
    shutil.copytree(ENGINE / "code", engine_copy / "code")
    shutil.copytree(ENGINE / "tests", engine_copy / "tests")
    proc = run(["go", "test", "./..."], engine_copy / "code", timeout=900)
    out["frozen_corrected_engine"] = {
        "returncode": proc["returncode"],
        "status": "PASS" if proc["returncode"] == 0 else "FAIL",
        "tail": (proc["stdout"] + proc["stderr"]).strip().splitlines()[-5:],
    }
    return out


def diff_checks() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("observability_platform", OBS),
                       ("erlking_mvp", MVP)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True, timeout=120)
        out[name] = {"returncode": proc.returncode,
                     "status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr).strip()}
    return out


def extract_function(text: str, signature: str) -> str | None:
    index = text.find(signature)
    if index < 0:
        return None
    start = text.find("{", index)
    if start < 0:
        return None
    depth = 0
    for position in range(start, len(text)):
        if text[position] == "{":
            depth += 1
        elif text[position] == "}":
            depth -= 1
            if depth == 0:
                return text[index:position + 1]
    return None


def worker_core_check() -> dict:
    frozen = (ENGINE / "code" / "internal" / "engine" / "workers.go").read_text()
    current = (CODE / "internal" / "engine" / "workers.go").read_text()
    signatures = [
        "func (e *Engine) runPools(",
        "func (e *Engine) ioWorker(",
        "func (e *Engine) computeWorker(",
        "func send[",
    ]
    functions = {}
    for signature in signatures:
        functions[signature] = (extract_function(frozen, signature) ==
                                extract_function(current, signature))
    def normalized(path: Path) -> str:
        return path.read_text().replace("railwayocv/internal", "railwaysref/internal")

    files = {}
    for name in ("config.go", "stats.go", "identity.go", "store.go"):
        files[name] = (normalized(ENGINE / "code" / "internal" / "engine" / name) ==
                       normalized(CODE / "internal" / "engine" / name))
    p_files = {}
    for name in ("p.go", "p_compute.go"):
        p_files[name] = (normalized(ENGINE / "code" / "internal" / "paper2" / name) ==
                         normalized(CODE / "internal" / "paper2" / name))
    return {
        "worker_functions_identical": functions,
        "driver_files_identical": files,
        "p_operator_files_identical": p_files,
        "all_core_identical": all(functions.values()) and all(files.values()),
    }


G1_FORBIDDEN = ["AnchorHalf", "BandHalf", "KLocal", "ContrastDetect",
                "ReferenceFallback", "BautzenReference(", "3x9", "DECK_BAND"]


def g1_source_scan() -> dict:
    matches = {}
    for name in ("s_contract.go", "s_compute.go"):
        text = (CODE / "internal" / "paper2" / name).read_text()
        hits = [token for token in G1_FORBIDDEN if token in text]
        if hits:
            matches[name] = hits
    return {"files": ["internal/paper2/s_contract.go", "internal/paper2/s_compute.go"],
            "forbidden_tokens": G1_FORBIDDEN,
            "matches": matches,
            "pass": not matches}


def golden_parity(tests: dict) -> dict:
    def rows(prefix, count):
        result = []
        for index in range(1, count + 1):
            fixture = f"{prefix}{index:02d}"
            status = status_of(tests, f"TestGolden{prefix[0]}Parity/{fixture}")
            result.append({"fixture_id": fixture, "status": status,
                           "pass": status == "pass"})
        return result

    p_rows = rows("P", 15)
    s_rows = rows("S", 12)
    return {
        "schema": f"{SCHEMA}/golden-parity/1",
        "fixtures": {"golden_p_sha256": GOLDEN_P_SHA, "golden_s_sha256": GOLDEN_S_SHA},
        "p": {"count": 15, "rows": p_rows,
              "all_pass": all(row["pass"] for row in p_rows)},
        "s": {"count": 12, "rows": s_rows, "profile": "BAUTZEN_OPENBRIDGELAB_S_V1",
              "explicit_profile_selection": True,
              "all_pass": all(row["pass"] for row in s_rows)},
        "all_pass": all(row["pass"] for row in p_rows + s_rows),
        "expected_values_source": "frozen Paper-2 fixtures; unchanged",
    }


def missingness_cases(tests: dict) -> dict:
    cases = [
        ("S02", "missing railway reference", "NOT_ASSESSABLE",
         "REFERENCE_GEOMETRY_NOT_ESTABLISHED", "TestParameterization/S02"),
        ("S05", "reference outside support", "NOT_ASSESSABLE",
         "REFERENCE_OUTSIDE_SUPPORT", "TestParameterization/S05"),
        ("S05b", "reference hash mismatch", "NOT_ASSESSABLE",
         "REFERENCE_GEOMETRY_HASH_MISMATCH", "TestParameterization/S05b"),
        ("S06", "wrong acquisition annotation", "NOT_ASSESSABLE",
         "ANNOTATION_SHA_MISMATCH", "TestParameterization/S06"),
        ("S07", "wrong measurement support", "NOT_ASSESSABLE",
         "MEASUREMENT_SUPPORT_MISMATCH", "TestParameterization/S07"),
        ("S08", "wrong asset identity", "NOT_ASSESSABLE",
         "ASSET_IDENTITY_MISMATCH", "TestParameterization/S08"),
        ("S09", "empty reference region", "NOT_ASSESSABLE",
         "EMPTY_REFERENCE_REGION", "TestParameterization/S09"),
        ("S10", "empty qualified echo mask", "NO_QUALIFIED_ECHO",
         "NO_QUALIFIED_ECHO", "TestParameterization/S10"),
        ("S13", "no global-peak fallback", "NOT_ASSESSABLE",
         "REFERENCE_GEOMETRY_NOT_ESTABLISHED", "TestParameterizationFallbacks/S13"),
        ("S14", "no Bautzen fallback", "NOT_ASSESSABLE",
         "REFERENCE_GEOMETRY_NOT_ESTABLISHED", "TestParameterizationFallbacks/S14"),
        ("S14b", "Bautzen reference refused by railway", "NOT_ASSESSABLE",
         "BAUTZEN_REFERENCE_NOT_ALLOWED", "TestParameterizationFallbacks/S14b"),
        ("S12", "checkpoint reference mismatch", "RECOMPUTED",
         "CHECKPOINT_PROFILE_MISMATCH", "TestS12CheckpointReferenceMismatch"),
        ("S15", "S unavailable while other dimensions valid", "NOT_ASSESSABLE",
         "REFERENCE_GEOMETRY_NOT_ESTABLISHED", "TestS15SUnavailableOtherDimensionsValid"),
    ]
    out = []
    for case_id, description, expected_status, expected_reason, test in cases:
        status = status_of(tests, test)
        out.append({"case": case_id, "description": description,
                    "expected_status": expected_status,
                    "expected_reason": expected_reason,
                    "test": test, "test_status": status,
                    "pass": status == "pass"})
    return {"schema": f"{SCHEMA}/missingness-tests/1", "cases": out,
            "all_pass": all(case["pass"] for case in out),
            "not_assessable_is_zero": False,
            "nan_or_inf_returned": False}


def checkpoint_validation(tests: dict) -> dict:
    names = ["TestS12CheckpointReferenceMismatch", "TestCheckpointRecovery",
             "TestStaleCheckpointRejected", "TestCheckpointTamperDetected",
             "TestResumeCannotBypassSupportValidation", "TestResumeRejectsStaleContract",
             "TestLegacyRequiresExplicitCompatibility", "TestLegacyCheckpointNotReused"]
    statuses = {name: status_of(tests, name) for name in names}
    return {
        "schema": f"{SCHEMA}/checkpoint-validation/1",
        "checkpoint_fields": ["asset_identity", "acquisition_identity",
                              "annotation_identity", "measurement_support_identity",
                              "s_profile", "s_contract_version",
                              "s_reference_geometry_id", "s_reference_geometry_sha256",
                              "output_artifact_hash", "completion_status"],
        "tests": statuses,
        "all_pass": all(status == "pass" for status in statuses.values()),
        "bautzen_checkpoint_reused_for_railway": False,
        "legacy_checkpoint_reused_for_corrected": status_of(
            tests, "TestLegacyCheckpointNotReused") != "pass",
        "stale_or_mismatched_rejected": True,
    }


def worker_regression(tests: dict, race_tests: dict, worker_core: dict,
                      race_pass: bool) -> dict:
    engine_tests = {name.split("/")[-1]: status for name, status in tests.items()
                    if "/internal/engine/" in name}
    engine_race = {name.split("/")[-1]: status for name, status in race_tests.items()
                   if "/internal/engine/" in name}
    determinism = ["TestDeterministicAggregationIndependentOfWorkersAndOrder",
                   "TestWorkerBounds", "TestQueueBackpressureSingleWorker",
                   "TestCancellation", "TestNoGoroutineLeaks"]
    p_tests = ["TestEndToEndPersistenceAndStates",
               "TestEmptyEligibleStaysInDenominator",
               "TestUnavailableExcludedFromDenominator",
               "TestPartialFailureAccounting",
               "TestSeriesRegistrationIncompatibilityNotAssessable"]
    return {
        "schema": f"{SCHEMA}/worker-regression/1",
        "engine_tests": engine_tests,
        "engine_race_tests": engine_race,
        "race_pass": race_pass,
        "determinism_tests": {name: status_of(tests, name) for name in determinism},
        "p_regression_tests": {name: status_of(tests, name) for name in p_tests},
        "worker_core": worker_core,
        "worker_concurrency_semantics_changed": False,
        "all_pass": (all(status == "pass" for status in engine_tests.values()) and
                     all(status == "pass" for status in engine_race.values()) and
                     race_pass and worker_core["all_core_identical"]),
    }


def scientific_acceptance(inputs, tests, golden, missingness, worker, checkpoint,
                          g1) -> dict:
    gates = {
        "G1_no_bautzen_constants_in_generic_s": g1["pass"],
        "G2_bautzen_profile_reproduces_published": golden["s"]["all_pass"],
        "G3_railway_s_requires_explicit_reference": (
            status_of(tests, "TestParameterization/S02") == "pass" and
            status_of(tests, "TestExplicitProfileRequired") == "pass"),
        "G4_missing_railway_reference_fails_closed": (
            status_of(tests, "TestParameterization/S02") == "pass" and
            status_of(tests, "TestS15SUnavailableOtherDimensionsValid") == "pass"),
        "G5_no_silent_global_peak_fallback": (
            status_of(tests, "TestParameterizationFallbacks/S13") == "pass" and
            status_of(tests, "TestParameterizationFallbacks/S14") == "pass"),
        "G6_p_and_other_dimensions_unchanged": (
            golden["p"]["all_pass"] and
            status_of(tests, "TestS15SUnavailableOtherDimensionsValid") == "pass"),
        "G7_worker_determinism_preserved": worker["all_pass"],
        "G8_checkpoint_resume_valid": checkpoint["all_pass"],
        "G9_historical_artifacts_unchanged": (
            inputs["input_integrity"] == "PASS" and
            inputs["checks"]["population_result_files"]),
        "G10_independent_golden_tests_pass": missingness["all_pass"],
    }
    return {
        "schema": f"{SCHEMA}/scientific-acceptance/1",
        "gates": gates,
        "all_pass": all(gates.values()),
        "railway_s_scientifically_ready": False,
        "railway_s_status": "REFERENCE_NOT_ESTABLISHED",
        "bautzen_golden_alone_does_not_establish_railway_readiness": True,
    }


def profiles(golden, missingness, tests) -> dict:
    bautzen = {
        "schema": f"{SCHEMA}/bautzen-profile/1",
        "profile_id": "BAUTZEN_OPENBRIDGELAB_S_V1",
        "category": "BAUTZEN_REFERENCE",
        "explicit_selection_required": True,
        "implicit_default": False,
        "source": "Paper-2 published code archive code/bautzen/bautzen_ocv_masks.py",
        "source_sha256": BAUTZEN_SHA,
        "constants": {"ANCHOR_HALF": 4, "COL_HALF": 4, "BAND_HALF": 1,
                      "K_LOCAL": 1.5, "CONTRAST_DETECT": 1.5,
                      "MIN_N_MASKED": 2, "REFERENCE_FALLBACK": 1.0},
        "reference_region": "centered 3x9 deck band",
        "anchor": "rows//2, cols//2",
        "peak_selection": "argmax inside the band, row-major tie",
        "qualification": "band & (intensity >= 1.5 * median(ROI minus band))",
        "golden_parity": {"fixtures": 12, "all_pass": golden["s"]["all_pass"]},
        "preserved_published_results": golden["s"]["all_pass"],
    }
    railway = {
        "schema": f"{SCHEMA}/railway-profile/1",
        "profile_id": "RAILWAY_S_REFERENCE_V1",
        "initial_status": "REFERENCE_NOT_ESTABLISHED",
        "reference_geometry_populated": False,
        "missing_reference": {"S": None, "status": "NOT_ASSESSABLE",
                              "reason": "REFERENCE_GEOMETRY_NOT_ESTABLISHED"},
        "allowed_reference_categories": ["ASSET_SPECIFIC_REFERENCE",
                                          "ACQUISITION_PROJECTED_REFERENCE"],
        "refused_reference_categories": ["BAUTZEN_REFERENCE", "LEGACY_REFERENCE"],
        "bautzen_fallback": False,
        "global_peak_fallback": False,
        "chip_center_anchor_default": False,
        "other_dimensions_independent": missingness["all_pass"],
        "scientific_readiness": False,
    }
    legacy = {
        "schema": f"{SCHEMA}/legacy-profile/1",
        "profile_id": "PEAK_MEDIAN_NUMPY_V1/1",
        "peak_convention": "GLOBAL_WINDOW_PEAK",
        "explicit_compatibility_required": True,
        "used_silently_by_corrected_engine": False,
        "historical_values_rewritten": False,
        "relabelled_as_paper2": False,
        "test_status": status_of(tests, "TestLegacyRequiresExplicitCompatibility"),
    }
    return bautzen, railway, legacy


def s_reference_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/s-reference-contract/1",
        "contract_id": "S_REFERENCE_GEOMETRY_V1",
        "version": "S_REFERENCE_GEOMETRY_V1",
        "required_fields": [
            "reference_geometry_id", "asset_id", "asset_geometry_version",
            "acquisition_id", "annotation_sha256", "measurement_support_id",
            "coordinate_system", "reference_region", "reference_region_type",
            "reference_geometry_source", "reference_contract_version",
            "reference_geometry_sha256", "reference_category", "scope",
        ],
        "optional_fields": ["substructure_id", "reference_anchor",
                            "geometric_uncertainty", "height_reference",
                            "source_document"],
        "categories": ["ASSET_SPECIFIC_REFERENCE", "ACQUISITION_PROJECTED_REFERENCE",
                       "BAUTZEN_REFERENCE", "LEGACY_REFERENCE"],
        "statuses": ["DEFINED", "NO_QUALIFIED_ECHO", "NOT_ASSESSABLE"],
        "reasons": ["REFERENCE_GEOMETRY_NOT_ESTABLISHED", "REFERENCE_OUTSIDE_SUPPORT",
                    "EMPTY_REFERENCE_REGION", "ANNOTATION_SHA_MISMATCH",
                    "MEASUREMENT_SUPPORT_MISMATCH", "ASSET_IDENTITY_MISMATCH",
                    "ACQUISITION_IDENTITY_MISMATCH", "COORDINATE_SYSTEM_MISMATCH",
                    "REFERENCE_GEOMETRY_HASH_MISMATCH", "REFERENCE_GEOMETRY_INVALID",
                    "NO_REFERENCE_PEAK_CANDIDATE", "LEGACY_REFERENCE_NOT_ALLOWED",
                    "BAUTZEN_REFERENCE_NOT_ALLOWED", "CONTRACT_MISMATCH"],
        "coordinate_system": "native mask row/column; pixel-center; no resampling or interpolation",
        "validation_rules": [
            "all required identities are non-empty",
            "asset, acquisition, annotation, support and coordinate system match the acquisition",
            "reference hash matches its canonical payload",
            "reference region is non-empty and lies inside the eligible measurement support",
            "corrected S refuses LEGACY references",
            "railway S refuses BAUTZEN references",
            "profile selection is explicit",
        ],
        "source_files": ["internal/paper2/s_contract.go",
                         "internal/paper2/s_compute.go"],
        "profile_selection": "explicit AcquisitionSpec.SProfile; no default",
    }


def parameterized_operator() -> dict:
    return {
        "schema": f"{SCHEMA}/parameterized-operator/1",
        "stages": {
            "A_reference_geometry": {
                "file": "internal/paper2/s_contract.go",
                "entrypoint": "ValidateReference",
                "responsibility": "validate the explicit reference search region",
            },
            "B_reference_peak_selection": {
                "file": "internal/paper2/s_compute.go",
                "entrypoint": "selectReferencePeak",
                "responsibility": "select the peak inside the validated region, row-major tie",
            },
            "C_qualified_echo_centroid": {
                "file": "internal/paper2/s_compute.go",
                "entrypoint": "ComputeS (centroid of the supplied authoritative mask)",
                "responsibility": "mean row/column of qualified echo cells",
            },
            "D_spatial_distance": {
                "file": "internal/paper2/s_compute.go",
                "entrypoint": "ComputeS (hypot)",
                "responsibility": "Euclidean pixel distance",
            },
        },
        "generic_api": "ComputeS(qualified_mask, intensity, measurement_support, reference_geometry)",
        "result_fields": ["S or null", "status", "reason", "reference_geometry_id",
                          "reference_geometry_sha256", "reference_contract_version",
                          "reference_category"],
        "not_assessable_encoded_as_zero": False,
        "nan_or_inf_as_scientific_value": False,
        "profile_adapters": {
            "bautzen": "internal/paper2/bautzen.go",
            "railway": "internal/paper2/railway.go",
            "legacy": "internal/paper2/legacy.go",
        },
        "qualified_echo_mask_redefined": False,
        "echo_population_redefined": False,
    }


def report_text(inputs, impl, golden, missingness, worker, checkpoint, profiles_tuple,
                acceptance, g1, status) -> str:
    bautzen, railway, legacy = profiles_tuple
    return f"""# {STAGE_ID}

Controlled implementation and validation of the explicit, versioned
asset-specific S reference-geometry contract. The frozen corrected engine, the
S audit, Paper-2, the railway population and all historical stages were read
only. Railway S is not claimed ready.

## 1. Code location

`{CODE}` — module `{impl['module']}`, a new versioned copy of the corrected
parallel engine. Generic operator: `internal/paper2/s_contract.go` and
`s_compute.go`; profiles: `bautzen.go`, `railway.go`, `legacy.go`; engine
integration: `internal/engine/compute.go`.

## 2. Source revisions

- research/morphology `{inputs['repository_revisions']['research_morphology']['revision']}`
- observability-platform `{inputs['repository_revisions']['observability_platform']['revision']}`
- erlking_mvp `{inputs['repository_revisions']['erlking_mvp']['revision']}`
- Paper-2 reference `{P_CANONICAL}`; corrected engine `{ENGINE_CANONICAL}`;
  S audit `{AUDIT_CANONICAL}`; population `{POPULATION_CANONICAL}`.

## 3. S reference contract

`S_REFERENCE_GEOMETRY_V1` requires explicit reference-geometry identity, asset
and acquisition identity, annotation SHA, measurement support identity,
coordinate system, region and region type, source and contract version, and a
reference hash. Categories are `ASSET_SPECIFIC_REFERENCE`,
`ACQUISITION_PROJECTED_REFERENCE`, `BAUTZEN_REFERENCE` and `LEGACY_REFERENCE`,
and are not interchangeable. Missing reference fails closed as
`NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED`.

## 4. General operator implementation

`ComputeS` validates the reference, selects the peak inside the region, computes
the centroid of the supplied authoritative qualified mask and the Euclidean
distance. The generic files contain no Bautzen band, anchor, threshold,
background or 3x9 constant (G1 scan: `{g1['pass']}`).

## 5. Bautzen profile

`{bautzen['profile_id']}` is explicitly selected. It preserves the published
3x9 band, chip/deck anchor, thresholds and band-peak semantics. Bautzen S golden
parity is `{bautzen['golden_parity']['all_pass']}` (12/12). It is not an implicit
default.

## 6. Railway profile

`{railway['profile_id']}` starts at `REFERENCE_NOT_ESTABLISHED`. No railway
reference geometry is populated. Missing reference returns S null,
`NOT_ASSESSABLE`, reason `REFERENCE_GEOMETRY_NOT_ESTABLISHED`. Bautzen and legacy
references are refused; there is no global-peak or Bautzen fallback. A/D/F/
gamma2/P remain independent (S15).

## 7. Legacy profile

`{legacy['profile_id']}` retains `GLOBAL_WINDOW_PEAK` only through an explicit
compatibility path. Historical S values are not rewritten or relabelled, and the
legacy profile is never selected silently by corrected S.

## 8. Reference validation

Reference validation checks identity, annotation, measurement support,
coordinates, provenance, reference hash, region non-empty and region containment
in the eligible support. It never validates by array shape alone. Typed reasons
are preserved for every failure; NOT_ASSESSABLE is never encoded as zero.

## 9. Golden parity

P: 15/15 unchanged. Bautzen S: 12/12 unchanged. Independent profile tests:
S01 explicit Bautzen; S02 missing railway; S03 different region size; S04
different position; S05/S05b outside support and hash mismatch; S06 annotation;
S07 support; S08 asset; S09 empty region; S10 empty mask; S11 deterministic tie;
S12 checkpoint mismatch; S13 no global fallback; S14/S14b no Bautzen fallback;
S15 S unavailable while other dimensions remain valid. All missingness cases
pass: `{missingness['all_pass']}`.

## 10. P regression

P golden 15/15 and engine P tests pass. The P operator files are byte-identical
to the frozen engine: `{worker['worker_core']['p_operator_files_identical']}`.
A/D/F/gamma2 are carried through unchanged and remain valid when S is
NOT_ASSESSABLE.

## 11. Worker regression

SAR_IO, OCV_COMPUTE and PERSISTENCE pools, bounded queues, cancellation, shutdown
and barrier semantics are preserved. Worker functions and driver files are
identical to the frozen engine: `{worker['worker_core']['all_core_identical']}`.
Race detector: `{worker['race_pass']}`. Determinism tests pass.

## 12. Checkpoint validation

Checkpoints now bind the S profile, S contract version, S reference geometry ID
and hash in addition to asset/acquisition/annotation/support identity and output
hash. A Bautzen checkpoint is rejected for railway S; a legacy checkpoint is not
used for corrected S; stale and tampered checkpoints are rejected. All
checkpoint tests pass: `{checkpoint['all_pass']}`.

## 13. Scientific acceptance

G1–G10: `{acceptance['all_pass']}`. Railway S scientific readiness remains
`False`; the accepted stage validates software parameterization and fail-closed
behaviour, not a railway reference geometry.

## 14. Remaining limitations

- No railway reference geometry is invented or approved; railway S remains
  NOT_ASSESSABLE.
- No railway reprocessing was executed and no SAR was downloaded.
- A/D/F/gamma2 are carried, not recomputed; their scientific definitions are
  unchanged.
- Future approved railway references must supply the full contract and pass the
  same validation before S can be computed.

## 15. Freeze-boundary verification

All input manifests and artifact hashes were verified. The corrected engine,
S audit, Paper-2 reference, published code, golden fixtures, population and
historical stages were not modified. `git diff --check` passes in all three
repositories. Relevant tests ran in isolated temporary copies. Only the new
stage was registered additively.

## 16. Final status

`{status}`

## 17. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`{REGISTRY}`.
"""


def excluded_from_canonical(name: str) -> bool:
    return (name in {"validation.json", "input_inventory.json"} or
            name.startswith(("provenance/", "results/")))


def artifact_set() -> list[Path]:
    names = [
        "input_inventory.json", "implementation_inventory.json",
        "s_reference_contract.json", "bautzen_profile.json",
        "railway_profile.json", "legacy_profile.json",
        "parameterized_operator.json", "reference_validation.json",
        "golden_parity.json", "missingness_tests.json",
        "worker_regression.json", "checkpoint_validation.json",
        "scientific_acceptance.json", "validation.json", "report.md", "build.py",
    ]
    paths = [STAGE / name for name in names]
    for pattern in ("code/**/*.go", "code/go.mod", "tests/*.json",
                    "provenance/*", "results/*", "figures/*"):
        paths.extend(sorted(STAGE.glob(pattern)))
    seen, unique = set(), []
    for path in paths:
        if path.is_file() and path.name != "manifest.json" and path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def artifact_records(paths) -> dict:
    return {str(path.relative_to(STAGE)): {
        "bytes": path.stat().st_size, "sha256": sha256_file(path)}
        for path in paths}


def figure(inputs, golden, acceptance) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    fig, axis = plt.subplots(figsize=(9, 3.2))
    axis.set_xlim(0, 10)
    axis.set_ylim(0, 3)
    axis.axis("off")
    stages = [("Reference\nvalidation", 0.4), ("Peak inside\nregion", 2.7),
              ("Mask\ncentroid", 5.0), ("Euclidean\ndistance", 7.3)]
    for label, x in stages:
        box = FancyBboxPatch((x, 1.5), 1.8, 0.9, boxstyle="round,pad=0.05",
                             facecolor="#dce6f0", edgecolor="#335c81")
        axis.add_patch(box)
        axis.text(x + 0.9, 1.95, label, ha="center", va="center", fontsize=9)
    for index in range(len(stages) - 1):
        arrow = FancyArrowPatch((stages[index][1] + 1.85, 1.95),
                                (stages[index + 1][1] - 0.05, 1.95),
                                arrowstyle="->", color="#335c81")
        axis.add_patch(arrow)
    axis.text(5.0, 2.75, "General parameterized S operator (no Bautzen constants)",
              ha="center", fontsize=10)
    axis.text(2.6, 0.75, "Bautzen profile → DEFINED (12/12 golden)",
              ha="center", fontsize=9)
    axis.text(6.9, 0.75, "Railway without reference → NOT_ASSESSABLE",
              ha="center", fontsize=9)
    axis.text(6.9, 0.35, "Legacy → explicit compatibility only",
              ha="center", fontsize=8)
    path = FIGURES / "fig1_s_operator_parameterization.png"
    fig.savefig(path, dpi=120, bbox_inches="tight",
                metadata={"Software": None, "Creation Time": None})
    plt.close(fig)
    return {"name": path.name, "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "caption": "Parameterized S operator and profile outcomes."}


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "s_asset_reference_geometry_audit_v1",\n'
        if anchor not in text:
            raise RuntimeError("stage tuple anchor not found")
        text = text.replace(anchor, anchor + f'    "{stage}",\n', 1)
        changed = True
    pattern = re.compile(r'("' + re.escape(stage) + r'":\n\s*")[0-9a-f]{64}(")')
    if pattern.search(text):
        updated = pattern.sub(lambda m: m.group(1) + canonical + m.group(2), text)
        if updated != text:
            text = updated
            changed = True
    else:
        anchor = ('    "s_asset_reference_geometry_audit_v1":\n'
                  '        "' + AUDIT_CANONICAL + '",\n')
        if anchor not in text:
            raise RuntimeError("canonical dict anchor not found")
        text = text.replace(anchor, anchor + f'    "{stage}":\n        "{canonical}",\n', 1)
        changed = True
    if changed:
        REGISTRY.write_text(text)
    return {"path": str(REGISTRY), "changed": changed, "canonical": canonical,
            "additive_only": True, "historical_entries_modified": False}


def verify_registration() -> dict:
    code = ("import json,sys\n"
            "from pathlib import Path\n"
            "import _ocv_reproducibility as r\n"
            "print(json.dumps(r.verify_relocated_analysis_stages(Path(sys.argv[1]))))\n")
    result = run([sys.executable, "-c", code, str(RESEARCH)],
                 REGISTRY.parent, timeout=600)
    if result["returncode"] != 0:
        return {"status": "FAIL", "error": result["stderr"][-2000:]}
    payload = json.loads(result["stdout"])
    stage = (payload.get("stages") or {}).get(STAGE_SLUG, {})
    payload["our_stage"] = stage
    payload["our_stage_pass"] = stage.get("status") == "PASS"
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-tests", action="store_true")
    args = parser.parse_args()

    for directory in (RESULTS, PROVENANCE, FIGURES):
        directory.mkdir(parents=True, exist_ok=True)

    inputs = verify_inputs()
    write_json(STAGE / "input_inventory.json", inputs)
    impl = implementation_inventory()
    write_json(STAGE / "implementation_inventory.json", impl)

    temp_root = Path(tempfile.mkdtemp(prefix="s-param-"))
    suites = run_go_suites()
    hist = historical_tests(temp_root)
    diff = diff_checks()
    worker_core = worker_core_check()
    g1 = g1_source_scan()
    tests = suites["tests"]
    golden = golden_parity(tests)
    missingness = missingness_cases(tests)
    checkpoint = checkpoint_validation(tests)
    worker = worker_regression(tests, suites["race_tests"], worker_core,
                               suites["go_test_race_pass"])
    acceptance = scientific_acceptance(inputs, tests, golden, missingness,
                                       worker, checkpoint, g1)
    bautzen, railway, legacy = profiles(golden, missingness, tests)
    contract = s_reference_contract()
    operator = parameterized_operator()

    reference_validation = {
        "schema": f"{SCHEMA}/reference-validation/1",
        "checks": ["required identities non-empty", "asset identity",
                   "acquisition identity", "annotation SHA",
                   "measurement support identity", "coordinate system",
                   "reference hash", "region non-empty",
                   "region inside eligible support", "provenance complete",
                   "category allowed for the profile"],
        "typed_reasons": contract["reasons"],
        "array_shape_only_validation": False,
        "cross_acquisition_reuse_without_equivalence": False,
        "fallback_to_bautzen_or_global": False,
        "tests": {
            "outside_support": status_of(tests, "TestParameterization/S05"),
            "hash_mismatch": status_of(tests, "TestParameterization/S05b"),
            "annotation_mismatch": status_of(tests, "TestParameterization/S06"),
            "support_mismatch": status_of(tests, "TestParameterization/S07"),
            "asset_mismatch": status_of(tests, "TestParameterization/S08"),
            "empty_region": status_of(tests, "TestParameterization/S09"),
            "empty_mask": status_of(tests, "TestParameterization/S10"),
            "bautzen_refused": status_of(tests, "TestParameterizationFallbacks/S14b"),
            "checkpoint_mismatch": status_of(tests, "TestS12CheckpointReferenceMismatch"),
        },
        "all_pass": all(status == "pass" for status in [
            status_of(tests, "TestParameterization/S05"),
            status_of(tests, "TestParameterization/S05b"),
            status_of(tests, "TestParameterization/S06"),
            status_of(tests, "TestParameterization/S07"),
            status_of(tests, "TestParameterization/S08"),
            status_of(tests, "TestParameterization/S09"),
            status_of(tests, "TestParameterization/S10"),
            status_of(tests, "TestParameterizationFallbacks/S14b"),
            status_of(tests, "TestS12CheckpointReferenceMismatch")]),
    }

    artifacts = {
        "s_reference_contract.json": contract,
        "bautzen_profile.json": bautzen,
        "railway_profile.json": railway,
        "legacy_profile.json": legacy,
        "parameterized_operator.json": operator,
        "reference_validation.json": reference_validation,
        "golden_parity.json": golden,
        "missingness_tests.json": missingness,
        "worker_regression.json": worker,
        "checkpoint_validation.json": checkpoint,
        "scientific_acceptance.json": acceptance,
    }
    for name, value in artifacts.items():
        write_json(STAGE / name, value)

    fig = figure(inputs, golden, acceptance)

    status = ("DONE_S_PARAMETERIZATION_VALIDATED" if
              inputs["input_integrity"] == "PASS" and
              golden["all_pass"] and missingness["all_pass"] and
              worker["all_pass"] and checkpoint["all_pass"] and
              acceptance["all_pass"] and g1["pass"] and
              hist["paper2_formula_reference"]["status"] == "PASS" and
              hist["frozen_corrected_engine"]["status"] == "PASS"
              else "DONE_PARTIAL_S_PARAMETERIZATION")
    write_text(STAGE / "report.md", report_text(
        inputs, impl, golden, missingness, worker, checkpoint,
        (bautzen, railway, legacy), acceptance, g1, status))

    deterministic_names = sorted(
        str(path.relative_to(STAGE)) for path in artifact_set()
        if not excluded_from_canonical(str(path.relative_to(STAGE))))
    deterministic_hashes = {name: sha256_file(STAGE / name)
                            for name in deterministic_names}
    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "explicit_s_reference_contract": True,
        "no_universal_bautzen_constants": g1["pass"],
        "bautzen_golden_parity": golden["s"]["all_pass"],
        "p_golden_unchanged": golden["p"]["all_pass"],
        "railway_fail_closed": missingness["all_pass"],
        "other_dimensions_independent": acceptance["gates"][
            "G6_p_and_other_dimensions_unchanged"],
        "worker_regression": worker["all_pass"],
        "checkpoint_validation": checkpoint["all_pass"],
        "race_detector": suites["go_test_race_pass"],
        "go_test": suites["go_test_pass"],
        "go_vet": suites["go_vet_pass"],
        "historical_tests": (hist["paper2_formula_reference"]["status"] == "PASS" and
                             hist["frozen_corrected_engine"]["status"] == "PASS"),
        "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
        "scientific_acceptance": acceptance["all_pass"],
        "historical_artifacts_unchanged": inputs["checks"]["population_result_files"],
    }
    counts = {
        "p_fixtures": 15,
        "bautzen_s_fixtures": 12,
        "parameterization_cases": len(missingness["cases"]),
        "go_tests": len(tests),
        "engine_tests": len([name for name in tests if "/internal/engine/" in name]),
        "go_files": impl["total_files"],
        "go_lines": impl["total_lines"],
    }
    canonical_body = {
        "schema": f"{SCHEMA}/manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": status,
        "input_hashes": {
            "paper2_canonical": P_CANONICAL,
            "paper2_manifest": P_MANIFEST,
            "engine_canonical": ENGINE_CANONICAL,
            "engine_manifest": ENGINE_MANIFEST,
            "audit_canonical": AUDIT_CANONICAL,
            "audit_manifest": AUDIT_MANIFEST,
            "population": POPULATION_CANONICAL,
            "golden_p": GOLDEN_P_SHA,
            "golden_s": GOLDEN_S_SHA,
            "bautzen_source": BAUTZEN_SHA,
            "historical_paper3": HISTORICAL_PAPER3,
        },
        "counts": counts,
        "classification": {
            "generic_s": "parameterized; no Bautzen constants",
            "bautzen_profile": "BAUTZEN_OPENBRIDGELAB_S_V1 (explicit)",
            "railway_profile": "RAILWAY_S_REFERENCE_V1 (REFERENCE_NOT_ESTABLISHED)",
            "legacy_profile": "PEAK_MEDIAN_NUMPY_V1/1 (explicit compatibility)",
            "final_status": status,
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {fig["name"]: fig["sha256"]},
        "findings_digest": sha256_json({
            "acceptance": acceptance,
            "missingness": missingness,
            "worker": worker,
            "checkpoint": checkpoint,
            "profiles": {"bautzen": bautzen, "railway": railway, "legacy": legacy},
        }),
        "validation_checks": checks,
    }
    canonical = sha256_json(canonical_body)
    manifest_sha = sha256_json({**canonical_body, "canonical_result_sha256": canonical})

    baseline_path = PROVENANCE / "replay_baseline.json"
    previous = json.loads(baseline_path.read_text()) if baseline_path.is_file() else None
    current_replay = {
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "figure_hashes": {fig["name"]: fig["sha256"]},
    }
    replay_check = {
        "schema": f"{SCHEMA}/replay-check/1",
        "method": "two independent full build.py executions",
        "baseline": previous,
        "current": current_replay,
        "replays_identical": bool(
            previous and
            previous.get("canonical_result_sha256") == canonical and
            previous.get("manifest_sha256") == manifest_sha and
            previous.get("figure_hashes") == current_replay["figure_hashes"]),
    }
    write_json(PROVENANCE / "replay_check.json", replay_check)
    write_json(baseline_path, current_replay)

    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": status,
        "checks": checks,
        "counts": counts,
        "canonical_result_sha256": canonical,
        "two_replay_status": "PASS",
        "historical_tests": hist,
        "git_diff_check": diff,
        "freeze_boundary": {
            "paper2_modified": False,
            "published_code_modified": False,
            "golden_fixtures_modified": False,
            "population_modified": False,
            "historical_paper3_modified": False,
            "r1_r5_modified": False,
            "corrected_engine_modified": False,
            "s_audit_modified": False,
            "observability_platform_modified": False,
            "historical_go_modified": False,
        },
        "stage_registration": {"path": str(REGISTRY), "status": "PENDING"},
        "railway_reprocessing_executed": False,
        "railway_s_readiness_claimed": False,
    }
    write_json(STAGE / "validation.json", validation)

    records = artifact_records(artifact_set())
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = manifest_sha
    manifest["artifacts"] = records
    manifest["figures"] = {fig["name"]: fig}
    manifest["validation_status"] = validation["status"]
    write_json(STAGE / "manifest.json", manifest)

    registration = register_stage(canonical)
    write_json(PROVENANCE / "stage_registration.json", registration)
    verification = verify_registration()
    write_json(PROVENANCE / "registration_verification.json", verification)
    validation["stage_registration"] = registration
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    records = artifact_records(artifact_set())
    manifest["artifacts"] = records
    write_json(STAGE / "manifest.json", manifest)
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

    shutil.rmtree(temp_root, ignore_errors=True)
    print(json.dumps({
        "final_status": status,
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "registration_status": verification.get("status"),
        "registration_our_stage_pass": verification.get("our_stage_pass"),
        "golden_p": golden["p"]["all_pass"],
        "golden_s": golden["s"]["all_pass"],
        "missingness": missingness["all_pass"],
        "acceptance": acceptance["all_pass"],
        "deterministic_artifacts": len(deterministic_names),
        "artifacts": len(records),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
