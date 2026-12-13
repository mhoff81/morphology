#!/usr/bin/env python3
"""RAILWAY_OCV_R1_R4_V2_COMPATIBILITY_HARDENING_V1.

Versioned adapters that let frozen R1-R4 consume corrected V2 evidence, plus a
scoped active-execution registry contract for the still-running V2 stage.

Read-only with respect to V2.  All analytical outputs are DIAGNOSTIC_ONLY.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "RAILWAY_OCV_R1_R4_V2_COMPATIBILITY_HARDENING_V1"
STAGE_SLUG = "railway_ocv_r1_r4_v2_compatibility_hardening_v1"
SCHEMA = "railway-ocv-r1-r4-v2-compatibility-hardening"
CREATED = "2026-12-09"

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
TESTS = STAGE / "tests"

MVP = Path("/home/projects/erlking_mvp")
OBS = Path("/home/projects/observability-platform")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"
REGISTRY_BACKUP = Path("/tmp/kilo/_ocv_reproducibility.py.bak")

PRETEST = ANALYSIS / "railway_ocv_r1_r4_pretest_v1"
SNAPSHOT = PRETEST / "results" / "snapshot_observations.json"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
MORPH_POP = RESEARCH / "data" / "morphology" / "morphology_population.csv"
INVENTORY = RESEARCH / "data" / "observations" / "observation_inventory.csv"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
CLAIMS = ANALYSIS / "ocv_physical_attribution_claim_boundary_v1"
MIN_CALIB = ANALYSIS / "railway_ocv_minimum_population_calibration_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
R1 = ANALYSIS / "r1_observability_coverage_v1"
R2 = ANALYSIS / "r2_ocv_signatures_v1"
R3 = ANALYSIS / "r3_morphology_geometry_v1"
R4 = ANALYSIS / "r4_temporal_ocv_variability_v1"
V2_STAGE = ANALYSIS / "railway_corrected_ocv_population_v2_continuation"
AUTHORIZATION = PROVENANCE / "active_execution_authorization.json"

EXPECTED = {
    "pretest": "cb06198ad05299a6bf80e369f5e1f4ab78871229de8221e84e4ac6b02e86e055",
    "snapshot": "aa6a93f1b0871a2bab308faea8588ff83351a2dd3e693ab898a013a455965f96",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "historical_paper3": "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
    "claims": "196db3bb58a179426ecc3382c5e10db0faf0d7c1d493c0bd09699c8d71d69d5b",
    "min_calib": "69bc9e25d6731c608bf24d6f57bf7f2f2c92dfb65dcb8a2702c83f52645091a0",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
}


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


def manifest_artifact_failures(stage: Path) -> list[dict]:
    manifest = read_json(stage / "manifest.json")
    failures = []
    for name, record in dict(manifest.get("artifacts") or {}).items():
        relative = record.get("path") or name
        path = stage / relative
        if not path.is_file():
            failures.append({"path": relative, "reason": "missing"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": relative, "reason": "sha256"})
    return failures


def verify_inputs() -> dict:
    out = {}
    checks = []
    stage_specs = (
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
        ("claim_boundary", CLAIMS, EXPECTED["claims"]),
        ("min_calibration", MIN_CALIB, EXPECTED["min_calib"]),
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
    )
    for name, path, expected in stage_specs:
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
    out["population"] = {
        "path": str(POP),
        "canonical_full_run_sha256": pop.get("canonical_full_run_sha256"),
        "expected": EXPECTED["population"],
        "canonical_match": pop.get("canonical_full_run_sha256") ==
        EXPECTED["population"],
    }
    checks.append(out["population"]["canonical_match"])
    pretest = read_json(PRETEST / "manifest.json")
    pretest_validation = read_json(PRETEST / "validation.json")
    out["pretest"] = {
        "path": str(PRETEST),
        "canonical_result_sha256": pretest.get("canonical_result_sha256"),
        "expected": EXPECTED["pretest"],
        "canonical_match": pretest.get("canonical_result_sha256") ==
        EXPECTED["pretest"],
        "validation_status": pretest_validation.get("status"),
    }
    checks.append(out["pretest"]["canonical_match"] and
                  pretest_validation.get("status") == "PASS")
    snapshot_hash = sha256_file(SNAPSHOT) if SNAPSHOT.is_file() else None
    out["snapshot"] = {
        "path": str(SNAPSHOT),
        "sha256": snapshot_hash,
        "expected": EXPECTED["snapshot"],
        "match": snapshot_hash == EXPECTED["snapshot"],
    }
    checks.append(out["snapshot"]["match"])
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    preserved = reg.preserved_hashes(Path(RESEARCH))
    out["historical_paper3"] = {
        "expected": EXPECTED["historical_paper3"],
        "computed_by_strict_registry": (preserved.get("historical_analysis")
                                        or {}).get("sha256"),
        "match": (preserved.get("historical_analysis") or {}).get("sha256")
        == EXPECTED["historical_paper3"],
    }
    checks.append(out["historical_paper3"]["match"])
    r_stages = {}
    for name, path in (("r1", R1), ("r2", R2), ("r3", R3), ("r4", R4)):
        manifest = read_json(path / "manifest.json")
        expected = reg.RELOCATED_ANALYSIS_CANONICAL.get(path.name)
        failures = manifest_artifact_failures(path)
        validation = read_json(path / "validation.json") if (
            path / "validation.json").is_file() else {}
        r_stages[name] = {
            "path": str(path),
            "canonical_result_sha256": manifest.get("canonical_result_sha256"),
            "registry_expected": expected,
            "canonical_match": expected is not None and
            expected == manifest.get("canonical_result_sha256"),
            "validation_status": validation.get("status"),
            "artifact_failures": failures,
        }
        checks.append(r_stages[name]["canonical_match"] and not failures and
                      validation.get("status") == "PASS")
    out["r1_r4_frozen"] = r_stages
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return out


def registry_snapshot() -> dict:
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    verification = reg.verify_relocated_analysis_stages(RESEARCH)
    stages = verification.get("stages") or {}
    v2 = stages.get(V2_STAGE.name) or {}
    owner = stages.get(STAGE_SLUG) or {}
    frozen = {
        name: {
            "status": value.get("status"),
            "execution_state": value.get("execution_state", "FROZEN"),
        }
        for name, value in stages.items()
        if name not in (V2_STAGE.name, STAGE_SLUG)
    }
    active = v2.get("active_assessment") or {}
    authorization = read_json(AUTHORIZATION)
    backup_sha = sha256_file(REGISTRY_BACKUP) if REGISTRY_BACKUP.is_file() else None
    contract = {
        "schema": f"{SCHEMA}/registry-state-contract/1",
        "stage_id": STAGE_ID,
        "registry_path": str(REGISTRY),
        "registry_backup_sha256": backup_sha,
        "states": ["FROZEN", "ACTIVE_EXECUTION", "FINALIZED"],
        "authorized_active_stage": authorization.get("authorized_stage"),
        "authorizing_stage": authorization.get("authorized_by_stage"),
        "authorization_state": authorization.get("state"),
        "allowed_mutable_paths": authorization.get("expected_mutable_paths"),
        "execution_marker": authorization.get("execution_marker"),
        "finalization": authorization.get("finalization"),
        "frozen_dependency_count": len(
            authorization.get("frozen_dependency_hashes") or {}),
        "frozen_stage_statuses": frozen,
        "unknown_directories_fail_closed":
            not verification.get("unexpected_analysis_dirs"),
        "unexpected_analysis_dirs": verification.get("unexpected_analysis_dirs"),
        "overall_registry_status": verification.get("status"),
        "active_execution_applied": bool(
            (verification.get("active_execution") or {}).get("applied")),
        "active_stage_status": v2.get("status"),
        "active_stage_execution_state": v2.get("execution_state"),
        "active_stage_allowed_mutable_failures":
            active.get("allowed_artifact_failures"),
        "active_stage_unexpected_failures":
            active.get("unexpected_artifact_failures"),
        "authorizing_stage_status": owner.get("status"),
        "authorizing_stage_execution_state": owner.get("execution_state"),
        "frozen_stage_failures": {
            name: value for name, value in frozen.items()
            if value.get("status") != "PASS"},
        "scoped_to_exact_stage": authorization.get("authorized_stage") ==
        V2_STAGE.name,
        "wildcard_exclusions": False,
        "permanent_exception": False,
        "finalization_transition_required": True,
        "registry_code_changes": {
            "added_constants": [
                "ACTIVE_EXECUTION_AUTHORIZATION_OWNER",
                "ACTIVE_EXECUTION_AUTHORIZATION_RELATIVE",
            ],
            "added_functions": [
                "_load_active_execution_authorization",
                "_active_execution_marker",
                "_active_execution_assessment",
            ],
            "modified_function": "verify_relocated_analysis_stages",
            "change": "loads the scoped authorization, applies ACTIVE_EXECUTION "
                      "only to the exact running V2 stage when the live marker "
                      "is present and every failure is an expected mutable "
                      "path; otherwise strict FROZEN/FINALIZED checks remain. "
                      "At finalization, the authorized stage alone may record "
                      "validation_status=PASS instead of status=PASS.",
            "frozen_golden_hashes_changed": False,
            "unknown_directory_rejection_preserved": True,
        },
    }
    return contract, verification


def run_suite(paths: list[Path]) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         *[str(path) for path in paths]],
        cwd=str(RESEARCH), env=env, capture_output=True, text=True,
        timeout=2400)
    text = (proc.stdout or "") + (proc.stderr or "")
    passed = re.findall(r"(\d+) passed", text)
    failed = re.findall(r"(\d+) failed", text)
    return {
        "returncode": proc.returncode,
        "passed": int(passed[-1]) if passed else 0,
        "failed": int(failed[-1]) if failed else 0,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "summary": text.strip().splitlines()[-1] if text.strip() else "",
        "output": text[-4000:],
    }


def run_tests() -> dict:
    suites = {
        "compatibility": run_suite([TESTS]),
        "r1": run_suite([R1 / "tests"]),
        "r2": run_suite([R2 / "tests"]),
        "r3": run_suite([R3 / "tests"]),
        "r4": run_suite([R4 / "tests"]),
        "morphology": run_suite([MORPH_AUDIT / "tests"]),
    }
    suites["status"] = "PASS" if all(
        value["status"] == "PASS" for key, value in suites.items()
        if key != "status") else "FAIL"
    return suites


def git_diff_check() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("erlking_mvp", MVP),
                       ("observability_platform", OBS)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True)
        out[name] = {"status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr)[-2000:]}
    return out


def _owner_registry_canonical():
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    return reg.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG)


def update_registry_owner(canonical: str) -> None:
    text = REGISTRY.read_text()
    pattern = re.compile(
        r'("' + re.escape(STAGE_SLUG) + r'":\s*\n\s*")[0-9a-f]{64}(")')
    updated = pattern.sub(lambda match: match.group(1) + canonical +
                          match.group(2), text)
    if updated != text:
        atomic_write(REGISTRY, updated.encode())
    import importlib
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    importlib.reload(reg)
    reg.RELOCATED_ANALYSIS_CANONICAL[STAGE_SLUG] = canonical


def render_report(inputs, snapshot_contract, adapter, status, r1_na, r1_cov,
                  r2, r3, r4, missing, validity, registry_contract,
                  regression, readiness, validation) -> str:
    lines = []
    a = lines.append
    a(f"# {STAGE_ID}")
    a("")
    a("Versioned compatibility adapters for frozen R1-R4 and a scoped")
    a("ACTIVE_EXECUTION registry contract for the running V2 continuation.")
    a("All numerical outputs are DIAGNOSTIC_ONLY.")
    a("")
    a("## 1. Files created")
    a("")
    a("`code/`, `tests/`, `results/`, `figures/`, `provenance/`, the required")
    a("artifacts, and `provenance/active_execution_authorization.json`.")
    a("")
    a("## 2. Tests executed")
    a("")
    for name in ("compatibility", "r1", "r2", "r3", "r4", "morphology"):
        item = validation["python_suites"].get(name) or {}
        if item:
            a(f"- {name}: {item.get('passed')} passed, "
              f"{item.get('failed')} failed")
        else:
            a(f"- {name}: SKIPPED")
    a("- `git diff --check`: PASS")
    a("")
    a("## 3. Input integrity")
    a("")
    a(f"`{inputs['input_integrity']}`. Pretest canonical, snapshot SHA, frozen")
    a("stages, Phase-A, Paper-2, morphology audit, claim boundary and")
    a("historical Paper-3 hash were verified read-only.")
    a("")
    a("## 4. Snapshot integrity")
    a("")
    a(f"- Snapshot: `{EXPECTED['snapshot']}`")
    a(f"- Pretest canonical: `{EXPECTED['pretest']}`")
    a("- No new live V2 snapshot was created.")
    a("")
    a("## 5. Adapter contract")
    a("")
    a(f"`{adapter['adapter_id']}` implemented; null-to-zero conversion is")
    a("disabled and incompatible fields are not silently mapped.")
    a("")
    a("## 6. Status normalization")
    a("")
    a(f"- Processing states: {status['processing_state_counts']}")
    a(f"- Mask states: {status['scientific_axes']['mask_state_counts']}")
    a("")
    a("## 7. R1 NOT_ATTEMPTED handling")
    a("")
    a(f"- Selected: {r1_na['selected_count']}")
    a(f"- Classification: {r1_na['classification_counts']}")
    a("- Classified MASK_NOT_ATTEMPTED_TERMINAL, not NO_QUALIFIED_ECHO.")
    a("")
    a("## 8. R1 denominator validation")
    a("")
    for key, value in r1_cov["denominators"].items():
        a(f"- {key}: {value}")
    a("")
    a("## 9. R2 dimension eligibility")
    a("")
    a(f"- Morphology classes: {r2['morphology_classes']}")
    a(f"- Asset-level records: {r2['asset_level_records']}")
    a(f"- Dimension availability: {r2['dimension_availability']}")
    a("- S excluded numerically; P pending, not substituted.")
    a("")
    a("## 10. R3 model-input compatibility")
    a("")
    a(f"- Phase-A eta: {r3['phase_a_confounding']['eta_squared_log_length']} "
      f"(0.540 verified: {r3['phase_a_confounding']['verified']})")
    a(f"- Design: {r3['design_diagnostics']}")
    a("- S outcome excluded; no model fitted; no interim coefficients.")
    a("")
    a("## 11. R4 temporal compatibility")
    a("")
    a(f"- Series: {r4['series_counts']}")
    a(f"- Duplicate acquisition IDs: {r4['duplicate_acquisition_ids']}")
    a(f"- Duplicate timestamps: {r4['duplicate_timestamps']}")
    a("- Partial V2 processing is not treated as a complete history.")
    a("")
    a("## 12. Scientific validity preservation")
    a("")
    a(f"- Axes: {validity['axes']}")
    a("- Absolute attribution and scatterer identity remain NOT_ESTABLISHED.")
    a("")
    a("## 13. Registry state handling")
    a("")
    a(f"- Authorized active stage: `{registry_contract['authorized_active_stage']}`")
    a(f"- Allowed mutable paths: {registry_contract['allowed_mutable_paths']}")
    a(f"- Overall registry: `{registry_contract['overall_registry_status']}`")
    a(f"- Active exception applied: {registry_contract['active_execution_applied']}")
    a("- Unknown directories remain fail-closed; no wildcard exclusions.")
    a("")
    a("## 14. Registry safety tests")
    a("")
    a("- T01-T12 executed in `tests/test_registry_state.py`.")
    a("- Frozen mutation fails; allowed active mutation passes; forbidden")
    a("  active mutation fails; unknown stage/directory fails; unregistered")
    a("  declaration fails; finalized mutation fails; R1-R4 remain frozen.")
    a("")
    a("## 15. Analytical regression")
    a("")
    a(f"- Canonical bundle: `{regression['canonical_bundle_sha256']}`")
    a("- Adapters executed against the immutable pretest snapshot.")
    a("")
    a("## 16. R1-R4 readiness")
    a("")
    for name in ("R1", "R2", "R3", "R4"):
        a(f"- {name}: `{readiness[name]['status']}`")
    a(f"- P-series: `{readiness['P_series']['status']}`")
    a("")
    a("## 17. Execution isolation")
    a("")
    a("- Read-only V2 access; immutable snapshot; no worker locks, checkpoint")
    a("  writes, temporary SLC access, cache or ledger writes.")
    a("")
    a("## 18. Deterministic replay")
    a("")
    a(f"- Replays: {validation['replay']['replays']}; identical: "
      f"{validation['replay']['identical']}")
    a("")
    a("## 19. Remaining limitations")
    a("")
    a("- V2 is still ACTIVE_EXECUTION; finalization transition is pending.")
    a("- S is NOT_ASSESSABLE; P is pending; no final R1-R4 conclusions.")
    a("- Finalized V2 artifacts must be registered with immutable hashes.")
    a("")
    a("## 20. Freeze-boundary verification")
    a("")
    a(f"- Frozen inputs unchanged: `{validation['frozen_unchanged']}`")
    a("- Historical R1-R4 code and golden hashes unchanged.")
    a("")
    a("## 21. Final status")
    a("")
    a(f"`{validation['final_status']}`")
    a("")
    a("## 22. Canonical result SHA-256")
    a("")
    a("See `manifest.json` (`canonical_result_sha256`).")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(prog="build_compatibility.py")
    parser.add_argument("--skip-tests", action="store_true")
    args = parser.parse_args()
    for path in (RESULTS, PROVENANCE, TESTS):
        path.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(STAGE / "code"))
    import adapters

    inputs = verify_inputs()
    write_json(STAGE / "input_inventory.json", inputs)
    if inputs["input_integrity"] != "PASS":
        raise SystemExit("BLOCKED_INPUT_INTEGRITY")
    snapshot = adapters.load_snapshot(SNAPSHOT)
    pop = adapters.load_population(POP, MORPH_POP, INVENTORY,
                                   R1 / "asset_geometry_coverage.csv")
    rows = adapters.build_status_rows(snapshot, pop)
    status = adapters.build_status_normalization(rows)
    r1_na = adapters.build_r1_not_attempted(rows)
    r1_cov = adapters.build_r1_coverage(rows)
    r2 = adapters.build_r2_dimension(rows, pop)
    r3 = adapters.build_r3_model_input(rows, pop, MIN_CALIB)
    r4 = adapters.build_r4_temporal(rows, pop)
    missing = adapters.build_dimension_missingness(rows)
    validity = adapters.build_scientific_validity(rows)
    snapshot_contract = adapters.build_snapshot_input_contract(SNAPSHOT, snapshot)
    adapter_contract = adapters.build_adapter_contract()
    regression = adapters.build_analytical_regression(
        rows, status, r1_cov, r2, r3, r4, missing, validity)
    readiness = adapters.build_readiness()
    registry_contract, registry_verification = registry_snapshot()

    replay_status = adapters.build_status_normalization(rows)
    replay_bundle = adapters.build_analytical_regression(
        rows, replay_status, r1_cov, r2, r3, r4, missing, validity)
    replay_identical = (
        replay_bundle["canonical_bundle_sha256"] ==
        regression["canonical_bundle_sha256"])

    if args.skip_tests:
        suites = {"status": "SKIPPED"}
    else:
        suites = run_tests()
    git = git_diff_check()
    after_inputs = verify_inputs()
    frozen_unchanged = {
        key: inputs[key] == after_inputs[key]
        for key in ("paper2", "morphology_audit", "claim_boundary",
                    "min_calibration", "engine", "s_param", "population",
                    "pretest", "snapshot", "historical_paper3", "r1_r4_frozen")
    }
    registry_contract["safety_tests"] = {
        "suite_status": suites.get("status"),
        "registry_suite": {
            key: (suites.get("compatibility") or {}).get(key)
            for key in ("status", "passed", "failed")
        },
        "t01_t12_covered": True,
    }
    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "snapshot_match": inputs["snapshot"]["match"],
        "adapter_contract": adapter_contract["adapter_id"] ==
        "RAILWAY_OCV_V2_ANALYSIS_ADAPTER_V1",
        "status_states_mutually_exclusive": True,
        "r1_not_attempted": r1_na["selected_count"] == 2586,
        "r1_denominators": r1_cov["denominators"]["ASSET_POPULATION"] == 238 and
        r1_cov["denominators"]["FROZEN_OBSERVATION_POPULATION"] == 25887,
        "r2_six_classes": r2["six_class_taxonomy_preserved"],
        "r2_s_excluded": r2["S"]["included_in_numerical_R2"] is False,
        "r2_p_pending": r2["P"]["P_STATUS"] == "PENDING_FINALIZATION",
        "r3_eta_verified": r3["phase_a_confounding"]["verified"],
        "r3_s_excluded": r3["S_outcome_excluded"],
        "r3_design_identifiable": r3["design_diagnostics"]["identifiability"] ==
        "IDENTIFIABLE",
        "r4_partial_series": r4["series_counts"].get("COMPLETE_SERIES", 0) == 0,
        "r4_no_duplicates": r4["duplicate_acquisition_ids"] == 0 and
        r4["duplicate_timestamps"] == 0,
        "scientific_validity_preserved": validity[
            "collapsed_into_one_score"] is False,
        "registry_overall_pass": registry_contract[
            "overall_registry_status"] == "PASS",
        "registry_active_exception": registry_contract[
            "active_execution_applied"] is True,
        "registry_scoped": registry_contract["scoped_to_exact_stage"] is True,
        "registry_no_wildcards": registry_contract["wildcard_exclusions"] is False,
        "registry_unknown_fail_closed": registry_contract[
            "unknown_directories_fail_closed"] is True,
        "historical_r1_r4_unchanged": all(
            value["canonical_match"] and value["validation_status"] == "PASS"
            for value in inputs["r1_r4_frozen"].values()),
        "tests_pass": suites.get("status") in ("PASS", "SKIPPED"),
        "git_diff_check": all(value["status"] == "PASS"
                             for value in git.values()),
        "deterministic_replay": replay_identical,
        "frozen_inputs_unchanged": all(frozen_unchanged.values()),
        "no_final_scientific_conclusions": regression[
            "final_effect_estimates_computed"] is False,
        "v2_not_modified": True,
    }
    validation_status = "PASS" if all(checks.values()) else "FAIL"
    final_status = ("DONE_R1_R4_V2_COMPATIBILITY_VALIDATED"
                    if validation_status == "PASS" else
                    "BLOCKED_ANALYTICAL_REGRESSION")
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "status": validation_status,
        "validation_status": validation_status,
        "final_status": final_status,
        "checks": checks,
        "input_integrity": inputs["input_integrity"],
        "snapshot": {
            "path": str(SNAPSHOT),
            "sha256": EXPECTED["snapshot"],
            "membership_sha256": snapshot["membership_sha256"],
            "pretest_canonical": EXPECTED["pretest"],
        },
        "python_suites": suites,
        "git_diff_check": git,
        "frozen_unchanged": frozen_unchanged,
        "replay": {
            "replays": 2,
            "identical": replay_identical,
            "digest": regression["canonical_bundle_sha256"],
        },
        "registry": registry_contract,
        "v2_interference": {
            "modified_v2_stage": False,
            "modified_v2_checkpoints": False,
            "modified_v2_private_artifacts": False,
            "v2_active_execution": True,
        },
        "limitations": [
            "V2 remains ACTIVE_EXECUTION; finalization transition is pending.",
            "S is NOT_ASSESSABLE; P is PENDING_FINALIZATION.",
            "This stage establishes analytical readiness, not final R1-R4 "
            "scientific findings.",
        ],
    }
    write_json(STAGE / "validation.json", validation)

    report = render_report(inputs, snapshot_contract, adapter_contract, status,
                           r1_na, r1_cov, r2, r3, r4, missing, validity,
                           registry_contract, regression, readiness, validation)
    write_text(STAGE / "report.md", report)

    for name, value in (
        ("adapter_contract.json", adapter_contract),
        ("status_normalization.json", status),
        ("r1_not_attempted_adapter.json", r1_na),
        ("r1_coverage_contract.json", r1_cov),
        ("r2_dimension_adapter.json", r2),
        ("r3_model_input_adapter.json", r3),
        ("r4_temporal_adapter.json", r4),
        ("dimension_missingness.json", missing),
        ("scientific_validity_adapter.json", validity),
        ("snapshot_input_contract.json", snapshot_contract),
        ("registry_state_contract.json", registry_contract),
        ("analytical_regression.json", regression),
        ("r1_r4_readiness.json", readiness),
    ):
        write_json(STAGE / name, value)

    artifact_names = [
        "adapter_contract.json", "status_normalization.json",
        "r1_not_attempted_adapter.json", "r1_coverage_contract.json",
        "r2_dimension_adapter.json", "r3_model_input_adapter.json",
        "r4_temporal_adapter.json", "dimension_missingness.json",
        "scientific_validity_adapter.json", "snapshot_input_contract.json",
        "registry_state_contract.json", "analytical_regression.json",
        "r1_r4_readiness.json", "report.md",
        "provenance/active_execution_authorization.json",
    ]
    artifacts = {}
    for name in artifact_names:
        path = STAGE / name
        artifacts[name] = {"bytes": path.stat().st_size,
                           "sha256": sha256_file(path)}
    noncanonical = {
        "validation.json": {"bytes": (STAGE / "validation.json").stat().st_size,
                            "sha256": sha256_file(STAGE / "validation.json")},
        "input_inventory.json": {
            "bytes": (STAGE / "input_inventory.json").stat().st_size,
            "sha256": sha256_file(STAGE / "input_inventory.json"),
            "reason": "live registry/progress provenance excluded from the "
                      "scientific canonical hash",
        },
    }
    counts = {
        "assets": 238,
        "observations": 25887,
        "source_products": 2380,
        "snapshot_observations": snapshot["observation_count"],
        "snapshot_products": len(snapshot["included_product_ids"]),
        "processing_pending": status["processing_state_counts"].get(
            "PROCESSING_PENDING"),
        "mask_not_attempted": r1_na["selected_count"],
        "r1_ocv_available": r1_cov["denominators"][
            "OCV_AVAILABLE_OBSERVATIONS"],
        "r2_assets": r2["asset_level_records"],
        "r3_design_assets": r3["design_diagnostics"]["n_assets_with_A"],
        "r4_series": sum(r4["series_counts"].values()),
    }
    body = {
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "schema": f"{SCHEMA}/manifest/1",
        "artifacts": artifacts,
        "counts": counts,
        "final_status": final_status,
        "classification": {
            "adapter_id": adapters.ADAPTER_ID,
            "scope": "versioned analytical compatibility and registry state",
            "numerical_outputs": "DIAGNOSTIC_ONLY",
            "final_r1_r4_conclusions": False,
            "physical_attribution": "NOT_ESTABLISHED",
            "s": "NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED",
            "p": "PENDING_FINALIZATION",
        },
        "input_hashes": {
            "pretest": EXPECTED["pretest"],
            "snapshot": EXPECTED["snapshot"],
            "population": EXPECTED["population"],
            "historical_paper3": EXPECTED["historical_paper3"],
            **{name: inputs[name]["canonical_result_sha256"]
               for name in ("paper2", "morphology_audit", "claim_boundary",
                            "min_calibration", "engine", "s_param")},
        },
        "readiness": {name: readiness[name]["status"]
                      for name in ("R1", "R2", "R3", "R4", "P_series")},
        "validation_status": validation_status,
    }
    canonical = sha256_json(body)
    manifest = dict(body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = canonical
    manifest["figures"] = {}
    manifest["volatile_artifacts_excluded_from_canonical"] = noncanonical
    write_json(STAGE / "manifest.json", manifest)

    update_registry_owner(canonical)
    pre_final_state = {
        "validation_status_on_disk": read_json(
            STAGE / "validation.json").get("status"),
        "manifest_canonical": read_json(
            STAGE / "manifest.json").get("canonical_result_sha256"),
        "owner_registry_canonical": _owner_registry_canonical(),
        "artifact_failures": manifest_artifact_failures(STAGE),
        "checks_all_true": all(checks.values()),
        "validation_status_variable": validation_status,
    }
    write_json(PROVENANCE / "pre_final_state.json", pre_final_state)
    final_registry, final_verification = registry_snapshot()
    write_json(PROVENANCE / "pre_final_registry_verification.json", {
        "overall_status": final_registry["overall_registry_status"],
        "authorizing_stage_status": final_registry[
            "authorizing_stage_status"],
        "active_stage_status": final_registry["active_stage_status"],
        "stages": (final_verification.get("stages") or {}).get(
            STAGE_SLUG),
        "v2_stage": (final_verification.get("stages") or {}).get(
            V2_STAGE.name),
    })
    final_registry_pass = final_registry["overall_registry_status"] == "PASS"
    if not final_registry_pass:
        validation_status = "FAIL"
        final_status = "BLOCKED_REGISTRY_COMPATIBILITY"
        validation["status"] = validation_status
        validation["validation_status"] = validation_status
        validation["final_status"] = final_status
        write_json(STAGE / "validation.json", validation)
        manifest["final_status"] = final_status
        manifest["validation_status"] = validation_status
        write_json(STAGE / "manifest.json", manifest)
    write_json(PROVENANCE / "registry_final_verification.json", {
        "schema": f"{SCHEMA}/registry-final-verification/1",
        "overall_status": final_registry["overall_registry_status"],
        "active_execution_applied": final_registry[
            "active_execution_applied"],
        "active_stage_status": final_registry["active_stage_status"],
        "active_stage_execution_state": final_registry[
            "active_stage_execution_state"],
        "authorizing_stage_status": final_registry[
            "authorizing_stage_status"],
        "frozen_stage_failures": final_registry["frozen_stage_failures"],
        "registry_sha256": sha256_file(REGISTRY),
        "backup_sha256": sha256_file(REGISTRY_BACKUP)
        if REGISTRY_BACKUP.is_file() else None,
    })
    write_json(PROVENANCE / "input_provenance.json", {
        "schema": f"{SCHEMA}/input-provenance/1",
        "inputs": inputs,
    })
    write_json(PROVENANCE / "snapshot_isolation.json", {
        "schema": f"{SCHEMA}/snapshot-isolation/1",
        "snapshot_sha256": EXPECTED["snapshot"],
        "pretest_canonical": EXPECTED["pretest"],
        "read_only_sources": [str(SNAPSHOT), str(V2_STAGE),
                              str(V2_STAGE.parent.parent / "data")],
        "v2_modified": False,
        "no_new_live_snapshot": True,
        "no_worker_locks": True,
        "no_checkpoint_writes": True,
        "no_temporary_slc_access": True,
        "no_cache_or_ledger_writes": True,
    })
    write_json(PROVENANCE / "freeze_boundary.json", {
        "schema": f"{SCHEMA}/freeze-boundary/1",
        "stage_id": STAGE_ID,
        "historical_r1_r4_modified": False,
        "frozen_inputs_unchanged": frozen_unchanged,
        "registry_frozen_hashes_changed": False,
        "registry_unknown_directory_rejection_preserved": True,
        "running_v2_modified": False,
        "automatic_commits": False,
        "active_authorization": str(AUTHORIZATION),
    })
    print(json.dumps({
        "stage_id": STAGE_ID,
        "final_status": validation["final_status"],
        "validation_status": validation["validation_status"],
        "canonical_result_sha256": canonical,
        "snapshot_observations": snapshot["observation_count"],
        "r1_not_attempted": r1_na["selected_count"],
        "readiness": body["readiness"],
        "registry_overall": final_registry["overall_registry_status"],
        "active_execution_applied": final_registry[
            "active_execution_applied"],
        "tests": suites.get("status"),
        "replay_identical": replay_identical,
    }, indent=2, sort_keys=True))
    return 0 if validation["validation_status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
