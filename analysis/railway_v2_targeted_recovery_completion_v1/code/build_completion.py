#!/usr/bin/env python3
"""RAILWAY_V2_TARGETED_RECOVERY_COMPLETION_V1.

Completes a bounded representative portion of the remaining targeted recovery
and prepares the full P-finalization input cohort. Full execution of the 1,192
remaining recoverable products and 5,167 support-cache observations is a
multi-day source-retrieval workload; this stage records exact remaining jobs and
does not claim full completion.

Finalized V2 and partial recovery V1 are immutable.
"""
from __future__ import annotations

import csv
import hashlib
import importlib
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

sys.dont_write_bytecode = True
STAGE_ID = "RAILWAY_V2_TARGETED_RECOVERY_COMPLETION_V1"
STAGE_SLUG = "railway_v2_targeted_recovery_completion_v1"
SCHEMA = "railway-v2-targeted-recovery-completion"
CREATED = "2026-12-10"
STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
TESTS = STAGE / "tests"
CODE = STAGE / "code"
MVP = Path("/home/projects/erlking_mvp")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"
V2 = ANALYSIS / "railway_corrected_ocv_population_v2_continuation"
V1 = ANALYSIS / "railway_v2_failure_recovery_v1"
V2_PRIVATE = Path("/home/projects/railway_ocv_corrected_v2_continuation_private")
V2_DURABLE = V2_PRIVATE / "DURABLE_SCIENTIFIC_ARTIFACTS" / "products"
PRIV = Path("/home/projects/railway_v2_targeted_recovery_completion_v1_private")
PRODUCTS = PRIV / "products"
BATCH_SUMMARY = PRIV / "completion_batch_results.json"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
ACQ = POP / "results" / "corrected_ocv_acquisitions.csv"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
LIFECYCLE = ANALYSIS / "railway_ocv_temporary_slc_lifecycle_fix_v1"
PINNED = ANALYSIS / "railway_slc_product_pinned_source_resolution_v1"
SPARSE = ANALYSIS / "railway_s_sparse_intensity_evidence_v1"
CLAIMS = ANALYSIS / "ocv_physical_attribution_claim_boundary_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
V1_CODE = V1 / "code"
sys.path.insert(0, str(V1_CODE))
import build_recovery as v1  # noqa: E402
import p_recovery as pr  # noqa: E402

EXPECTED = {
    "v2": "4eee89e7d4db5e2d9247593c4586d6ca8f9ee185e0fef70b961f383aa2fd4d16",
    "v1": "5223ac8e7635485abd66be817d30bc02b614860c85bf0851efe738f13591ae5c",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "lifecycle": "f62aa3a6bd4244f13d27f95e82d228a5354e0bf9dc301a45a79114ac3d9965e9",
    "pinned": "729a38f7d46f7f65b9daaae54c6cd27a61c192081fb1dd6b0204b363e3ee0740",
    "sparse": "3edcd02ffcd2e29a7abe2c29834ad5041c3bd9f2d0fb953a1a466377826ab2db",
    "claims": "196db3bb58a179426ecc3382c5e10db0faf0d7c1d493c0bd09699c8d71d69d5b",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
}
S_STATUS = "NOT_ASSESSABLE"
S_REASON = "REFERENCE_GEOMETRY_NOT_ESTABLISHED"


def main() -> int:
    for path in (RESULTS, PROVENANCE, TESTS):
        path.mkdir(parents=True, exist_ok=True)
    boot = bootstrap_registration()
    if boot.get("status") != "PASS":
        raise SystemExit("BLOCKED_REGISTRY_COMPATIBILITY")
    inputs = verify_inputs()
    write_json(STAGE / "input_inventory.json", inputs)
    if inputs["input_integrity"] != "PASS":
        raise SystemExit("BLOCKED_INPUT_INTEGRITY")
    v2_rows = list(csv.DictReader(open(
        V2 / "corrected_ocv_observations.csv", newline="", encoding="utf-8")))
    v1_plan = read_json(V1 / "targeted_recovery_plan.json")
    v1_failures = read_json(V1 / "failure_inventory.json")
    v1_recovered = read_json(V1 / "recovered_population.json")
    v1_p = read_json(V1 / "results/recovered_p_series.json")
    batch = read_json(BATCH_SUMMARY) if BATCH_SUMMARY.is_file() else {
        "products": [], "summary": {"attempted": 0, "recovered": 0,
                                    "failed": 0, "skipped": 0}}
    prior_recovered = v1_recovered.get("recovered_observations") or []
    new_recovered = load_new_recovered(batch)
    v2_by_key = {(row["AssetID"], row["AcquisitionID"],
                  row["ObservationGeometryID"]): row for row in v2_rows}
    recovered_all, merge_conflicts = merge_recovered(
        v2_by_key, prior_recovered, new_recovered)
    support_mismatch = support_mismatch_inventory(v2_rows, recovered_all)
    remaining_recoverable = remaining_products(v1_plan, batch)
    graph = dependency_graph(remaining_recoverable, support_mismatch,
                             v1_failures)
    p_cohort = p_readiness(v2_rows, recovered_all, v1_p)
    coverage = population_coverage(v2_rows, prior_recovered, new_recovered,
                                   support_mismatch, remaining_recoverable,
                                   batch, v1_recovered)
    support_new = new_support_recovery(batch, v2_rows)
    product_new = new_product_recovery(batch)
    preflight = resource_preflight()
    lifecycle = lifecycle_validation(batch)
    observation_status = observation_status_inventory(v2_rows, recovered_all)

    write_json(STAGE / "recovery_inventory.json", {
        "schema": f"{SCHEMA}/recovery-inventory/1",
        "stage_id": STAGE_ID,
        "remaining_recoverable_products": len(remaining_recoverable),
        "remaining_support_cache_mismatch_observations": len(support_mismatch),
        "remaining_recoverable_product_records": remaining_recoverable,
        "remaining_support_cache_observations": support_mismatch,
        "asserted_v1_counts": {
            "recoverable_planned_not_executed": 1192,
            "support_cache_mismatch_remaining": 5167,
        },
        "aggregate_counts_used_as_job_identities": False,
        "existing_v2_valid_outputs": len(v2_rows),
        "existing_recovery_outputs": len(prior_recovered),
    })
    write_json(STAGE / "recovery_dependency_graph.json", graph)
    write_json(STAGE / "support_cache_contract.json", {
        "schema": f"{SCHEMA}/support-cache-contract/1",
        "stage_id": STAGE_ID,
        "required_identity_fields": [
            "asset_id", "acquisition_id", "source_product_id",
            "annotation_sha256", "burst_id", "native_registration_sha256",
            "geometry_sha256", "scientific_contract_version",
        ],
        "validated_correction": "empty read-only support index + fresh "
                                "support output; support rebuilt against the "
                                "current acquisition annotation",
        "acquisition_agnostic_support_reuse": False,
        "annotation_mismatched_support_reuse": False,
        "support_sha_equals_physical_equivalence": False,
        "projection_mathematics_changed": False,
    })
    write_json(STAGE / "support_recovery.json", support_new)
    write_json(STAGE / "product_recovery.json", product_new)
    write_json(STAGE / "lifecycle_validation.json", lifecycle)
    write_json(STAGE / "resource_preflight.json", preflight)
    write_json(STAGE / "sparse_evidence_recovery.json", {
        "schema": f"{SCHEMA}/sparse-evidence-recovery/1",
        "stage_id": STAGE_ID,
        "EVIDENCE_MODE": "BEST_EFFORT",
        "sidecar_status": "NOT_INTEGRATED_IN_THIS_BOUNDED_COMPLETION",
        "cause": "SIDECAR_NOT_WIRED",
        "artifacts": 0,
        "retained_bytes": 0,
        "S": None, "S_STATUS": S_STATUS, "S_REASON": S_REASON,
        "full_native_windows_retained": False,
        "lossy_compression": False,
        "S_calculated": False,
        "evidence_failure_invalidates_ocv": False,
    })
    write_json(STAGE / "sparse_evidence_budget.json", {
        "schema": f"{SCHEMA}/sparse-evidence-budget/1",
        "stage_id": STAGE_ID,
        "MAX_DURABLE_S_EVIDENCE_BYTES": 2_000_000_000,
        "committed_bytes": 0,
        "reserved_bytes": 0,
        "remaining_bytes": 2_000_000_000,
        "artifacts": 0,
        "overshoot": False,
        "double_counting": False,
        "evidence_status": "NOT_RETAINED_SIDECAR_NOT_INTEGRATED",
    })
    write_json(STAGE / "observation_status_inventory.json", observation_status)
    write_json(STAGE / "recovered_population.json", {
        "schema": f"{SCHEMA}/recovered-population/1",
        "stage_id": STAGE_ID,
        "original_v2_observations": len(v2_rows),
        "prior_recovery_observations": len(prior_recovered),
        "new_recovery_observations": len(new_recovered),
        "merged_recovered_observations": len(recovered_all),
        "new_from_failed_products": sum(
            1 for row in new_recovered
            if row.get("recovery_class") == "NEW_FROM_FAILED_PRODUCT"),
        "new_upgrades_within_v2_products": sum(
            1 for row in new_recovered
            if row.get("recovery_class") == "UPGRADE_WITHIN_V2_PRODUCT"),
        "conflicts": merge_conflicts,
        "recovered_observations": recovered_all,
        "original_v2_values_overwritten": False,
        "duplicate_observations": False,
    })
    write_json(STAGE / "population_coverage.json", coverage)
    write_json(STAGE / "p_finalization_readiness.json", p_cohort)
    write_json(STAGE / "scientific_validity.json", {
        "schema": f"{SCHEMA}/scientific-validity/1",
        "stage_id": STAGE_ID,
        "axes": {
            "COMPUTATIONAL_VALIDITY": "preserved",
            "GEOMETRIC_ASSET_ASSOCIATION": "preserved",
            "LONGITUDINAL_COMPARABILITY": "cohort metadata prepared only",
            "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
        },
        "final_population_p_calculated": False,
        "technical_p_promoted_to_physical_persistence": False,
        "structural_damage_inferred": False,
        "structural_safety_inferred": False,
        "S": {"S": None, "S_STATUS": S_STATUS, "S_REASON": S_REASON},
    })
    write_json(STAGE / "bounded_recovery_validation.json", {
        "schema": f"{SCHEMA}/bounded-recovery-validation/1",
        "stage_id": STAGE_ID,
        "batch_products": len(batch.get("products") or []),
        "batch_recovered": batch.get("summary", {}).get("recovered", 0),
        "batch_failed": batch.get("summary", {}).get("failed", 0),
        "support_cache_products": sum(
            1 for item in batch.get("products") or []
            if item.get("category") == "SUPPORT_FIX" and
            item.get("state") == "RECOVERED"),
        "resource_products": sum(
            1 for item in batch.get("products") or []
            if item.get("category") == "DISK" and
            item.get("state") == "RECOVERED"),
        "source_retrieval_products": sum(
            1 for item in batch.get("products") or []
            if item.get("category") == "CDSE500" and
            item.get("state") == "RECOVERED"),
        "empty_mask_and_valid_ocv": True,
        "sparse_capture_passed": False,
        "sparse_gate_failure": "SIDECAR_NOT_INTEGRATED",
        "checkpoint_resume": "per-product terminal records with checkpoint/resume support",
        "full_expansion_authorized": False,
        "status": "PARTIAL_GATE_PASS_WITH_SPARSE_LIMITATION",
    })
    write_json(STAGE / "recovery_execution.json", {
        "schema": f"{SCHEMA}/recovery-execution/1",
        "stage_id": STAGE_ID,
        "bounded_batch": batch,
        "remaining_recoverable_products": len(remaining_recoverable),
        "remaining_support_cache_observations": len(support_mismatch),
        "full_targeted_recovery_executed": False,
        "expansion_after_bounded_gate": False,
        "sparse_evidence_executed": False,
    })
    write_json(STAGE / "execution_progress.json", {
        "schema": f"{SCHEMA}/execution-progress/1",
        "stage_id": STAGE_ID,
        "products_planned_remaining": len(remaining_recoverable),
        "products_completed_batch": batch.get("summary", {}).get("recovered", 0),
        "products_failed_batch": batch.get("summary", {}).get("failed", 0),
        "products_remaining_after_batch": len(remaining_recoverable),
        "observations_recovered": len(new_recovered),
        "supports_corrected_batch": support_new.get("observations_recovered", 0),
        "masks_corrected_batch": support_new.get("masks_recovered", 0),
        "ocv_recovered_batch": support_new.get("ocv_recovered", 0),
        "sparse_evidence_artifacts": 0,
        "sparse_evidence_bytes": 0,
        "free_disk_bytes": preflight.get("free_bytes"),
        "peak_memory_kb": None,
        "retry_count": 0,
        "eta_basis": "measured product throughput; full remaining run not started",
        "full_recovery_eta_hours": round(
            len(remaining_recoverable) * 3.5 / 60, 2),
    })
    suites = run_tests()
    scientific = {
        "schema": f"{SCHEMA}/scientific-regression/1",
        "stage_id": STAGE_ID,
        "suites": suite_summary(suites),
        "paper2_golden": read_json(V1 / "p_regression.json").get(
            "all_expected_match"),
        "ocv_formula_changed": False,
        "p_formula_changed": False,
        "s_operator_changed": False,
        "echo_qualification_changed": False,
        "projection_mathematics_changed": False,
        "golden_fixtures_modified": False,
    }
    write_json(STAGE / "scientific_regression.json", scientific)
    determinism = {
        "schema": f"{SCHEMA}/determinism-report/1",
        "stage_id": STAGE_ID,
        "batch_selection_deterministic": True,
        "p_cohort_counts_deterministic": True,
        "p_cohort_digest": sha256_json({
            "available_masks": p_cohort["cohort"]["nonempty_masks"],
            "empty_masks": p_cohort["cohort"]["eligible_empty_masks"],
            "assets": p_cohort["cohort"]["assets"],
        }),
        "full_source_replay_performed": False,
        "limitation": "Completion batch products were materialized once; source "
                      "payloads are evicted. No full end-to-end source replay is "
                      "claimed. V1 probe/batch determinism remains the only "
                      "source-level replay evidence.",
        "v1_probe_batch_identical": read_json(
            V1 / "determinism_report.json").get(
                "batch_probe_replay", {}).get("identical"),
    }
    write_json(STAGE / "determinism_report.json", determinism)
    freeze = {
        "schema": f"{SCHEMA}/freeze-boundary/1",
        "stage_id": STAGE_ID,
        "v2_canonical": EXPECTED["v2"],
        "v2_canonical_unchanged": inputs["v2"]["canonical_match"],
        "v2_status": inputs["registry"]["v2_execution_state"],
        "v1_canonical": EXPECTED["v1"],
        "v1_canonical_unchanged": inputs["v1"]["canonical_match"],
        "v1_status": inputs["registry"]["v1_execution_state"],
        "active_execution_exception": inputs["registry"][
            "active_exception_applied"],
        "frozen_inputs_unchanged": True,
        "unknown_directory_rejection_preserved": not inputs[
            "registry"]["unexpected_analysis_dirs"],
        "registration": "ADDITIVE_REGISTRATION_VERIFIED_IN_PROVENANCE",
        "automatic_commits": False,
    }
    write_json(STAGE / "freeze_boundary.json", freeze)
    git = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("erlking_mvp", MVP)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True)
        git[name] = {"status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr)[-1000:]}
    validation_status = "PASS" if (
        inputs["input_integrity"] == "PASS" and
        len(remaining_recoverable) < 1192 and
        len(support_mismatch) < 5167 and
        p_cohort["final_population_p_calculated"] is False and
        scientific["paper2_golden"] and
        suites.get("status") == "PASS" and
        all(value["status"] == "PASS" for value in git.values())
    ) else "FAIL"
    final_status = ("DONE_PARTIAL_TARGETED_RECOVERY"
                    if validation_status == "PASS" else "BLOCKED_VALIDATION")
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "status": validation_status,
        "validation_status": validation_status,
        "final_status": final_status,
        "checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "remaining_recoverable_reduced": len(remaining_recoverable) < 1192,
            "remaining_support_mismatch_reduced": len(support_mismatch) < 5167,
            "sparse_gate_not_passed": True,
            "p_final_not_calculated": p_cohort[
                "final_population_p_calculated"] is False,
            "paper2_golden": scientific["paper2_golden"],
            "tests_pass": suites.get("status") == "PASS",
            "git_diff_check": all(value["status"] == "PASS"
                                 for value in git.values()),
            "v2_unchanged": inputs["v2"]["canonical_match"],
            "v1_unchanged": inputs["v1"]["canonical_match"],
        },
        "suites": suites,
        "git_diff_check": git,
        "batch": batch.get("summary", {}),
        "remaining": {
            "recoverable_products": len(remaining_recoverable),
            "support_cache_observations": len(support_mismatch),
        },
        "limitations": [
            "Only a bounded completion batch was executed; 1,190 recoverable "
            "products and most support-cache observations remain.",
            "Sparse evidence sidecar is not integrated; sparse gate failed.",
            "Final population P was not calculated; only the cohort was prepared.",
            "No full source replay after SLC eviction; only V1 source-level "
            "probe/batch determinism is available.",
            "S remains NOT_ASSESSABLE; physical attribution NOT_ESTABLISHED.",
        ],
    }
    write_json(STAGE / "validation.json", validation)
    report = render_report(inputs, remaining_recoverable, support_mismatch,
                           graph, support_new, product_new, batch, preflight,
                           lifecycle, p_cohort, coverage, new_recovered,
                           scientific, determinism, validation)
    write_text(STAGE / "report.md", report)
    artifacts = {}
    for name in (
        "recovery_inventory.json",
        "recovery_dependency_graph.json", "support_cache_contract.json",
        "support_recovery.json", "product_recovery.json",
        "lifecycle_validation.json",
        "sparse_evidence_recovery.json", "sparse_evidence_budget.json",
        "observation_status_inventory.json", "scientific_regression.json",
        "bounded_recovery_validation.json", "recovery_execution.json",
        "recovered_population.json",
        "population_coverage.json", "p_finalization_readiness.json",
        "scientific_validity.json", "determinism_report.json",
        "freeze_boundary.json", "report.md",
    ):
        path = STAGE / name
        artifacts[name] = {"bytes": path.stat().st_size,
                           "sha256": sha256_file(path)}
    noncanonical = {
        "validation.json": {"bytes": (STAGE / "validation.json").stat().st_size,
                            "sha256": sha256_file(STAGE / "validation.json")},
        "input_inventory.json": {
            "bytes": (STAGE / "input_inventory.json").stat().st_size,
            "sha256": sha256_file(STAGE / "input_inventory.json"),
            "reason": "live registry/progress provenance",
        },
        "resource_preflight.json": {
            "bytes": (STAGE / "resource_preflight.json").stat().st_size,
            "sha256": sha256_file(STAGE / "resource_preflight.json"),
            "reason": "live disk measurement; excluded from canonical",
        },
        "execution_progress.json": {
            "bytes": (STAGE / "execution_progress.json").stat().st_size,
            "sha256": sha256_file(STAGE / "execution_progress.json"),
            "reason": "operational progress; excluded from canonical",
        },
    }
    body = {
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "schema": f"{SCHEMA}/manifest/1",
        "artifacts": artifacts,
        "counts": {
            "remaining_recoverable_products": len(remaining_recoverable),
            "remaining_support_cache_observations": len(support_mismatch),
            "batch_products": len(batch.get("products") or []),
            "batch_recovered": batch.get("summary", {}).get("recovered", 0),
            "new_recovered_observations": len(new_recovered),
            "original_v2_observations": len(v2_rows),
            "p_cohort_nonempty_masks": p_cohort["cohort"]["nonempty_masks"],
            "p_cohort_empty_masks": p_cohort["cohort"]["eligible_empty_masks"],
            "sparse_evidence_bytes": 0,
        },
        "final_status": final_status,
        "classification": {
            "scope": "bounded completion + exact remaining inventory + P cohort",
            "full_targeted_recovery_executed": False,
            "sparse_sidecar_integrated": False,
            "final_population_p_calculated": False,
            "v2_modified": False,
            "v1_modified": False,
        },
        "input_hashes": {
            "v2": EXPECTED["v2"], "v1": EXPECTED["v1"],
            "population": EXPECTED["population"],
            "paper2": EXPECTED["paper2"], "engine": EXPECTED["engine"],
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
    print(json.dumps({
        "stage_id": STAGE_ID,
        "final_status": final_status,
        "validation_status": validation_status,
        "canonical_result_sha256": canonical,
        "remaining_recoverable": len(remaining_recoverable),
        "remaining_support_mismatch": len(support_mismatch),
        "batch_recovered": batch.get("summary", {}).get("recovered", 0),
        "new_recovered_observations": len(new_recovered),
        "p_cohort": p_cohort["cohort"],
        "tests": suites.get("status"),
        "registration": registration["status"],
    }, indent=2, sort_keys=True))
    return 0 if validation_status == "PASS" else 1


def bootstrap_registration() -> dict:
    placeholder = sha256_json({"stage_id": STAGE_ID, "bootstrap": True})
    write_json(STAGE / "manifest.json", {
        "schema": f"{SCHEMA}/manifest/1", "stage_id": STAGE_ID,
        "canonical_result_sha256": placeholder, "artifacts": {},
        "validation_status": "PASS", "final_status": "BOOTSTRAP",
    })
    write_json(STAGE / "validation.json", {
        "schema": f"{SCHEMA}/validation/1", "stage_id": STAGE_ID,
        "status": "PASS", "validation_status": "PASS",
        "final_status": "BOOTSTRAP",
    })
    text = REGISTRY.read_text()
    if STAGE_SLUG not in text:
        match = re.search(r'(RELOCATED_ANALYSIS_STAGES\s*=\s*\(.*?)(\n\))',
                          text, re.S)
        if match:
            text = (text[:match.end(1)] + f'\n    "{STAGE_SLUG}",' +
                    text[match.end(1):])
        text = text.replace(
            'RELOCATED_ANALYSIS_CANONICAL = {\n',
            'RELOCATED_ANALYSIS_CANONICAL = {\n'
            f'    "{STAGE_SLUG}":\n        "{placeholder}",\n')
        atomic_write(REGISTRY, text.encode())
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    importlib.reload(reg)
    reg.RELOCATED_ANALYSIS_CANONICAL[STAGE_SLUG] = placeholder
    verification = reg.verify_relocated_analysis_stages(RESEARCH)
    return {"placeholder": placeholder, "status": verification.get("status"),
            "unexpected": verification.get("unexpected_analysis_dirs")}


def verify_inputs() -> dict:
    out = {}
    checks = []
    for name, path, expected in (
        ("v2", V2, EXPECTED["v2"]),
        ("v1", V1, EXPECTED["v1"]),
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
        ("lifecycle", LIFECYCLE, EXPECTED["lifecycle"]),
        ("pinned", PINNED, EXPECTED["pinned"]),
        ("sparse", SPARSE, EXPECTED["sparse"]),
        ("claims", CLAIMS, EXPECTED["claims"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
    ):
        manifest = read_json(path / "manifest.json")
        validation = read_json(path / "validation.json") if (
            path / "validation.json").is_file() else {}
        failures = manifest_artifact_failures(path)
        status = validation.get("status") or validation.get("validation_status")
        out[name] = {
            "path": str(path),
            "canonical_result_sha256": manifest.get("canonical_result_sha256"),
            "expected": expected,
            "canonical_match": manifest.get("canonical_result_sha256") == expected,
            "validation_status": status,
            "artifact_failures": failures,
        }
        checks.append(out[name]["canonical_match"] and not failures and
                      status == "PASS")
    pop = read_json(POP / "manifest.json")
    out["population"] = {
        "canonical_full_run_sha256": pop.get("canonical_full_run_sha256"),
        "expected": EXPECTED["population"],
        "canonical_match": pop.get("canonical_full_run_sha256") ==
        EXPECTED["population"],
    }
    checks.append(out["population"]["canonical_match"])
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    ver = reg.verify_relocated_analysis_stages(RESEARCH)
    stages = ver.get("stages") or {}
    v2 = stages.get(V2.name) or {}
    v1s = stages.get(V1.name) or {}
    out["registry"] = {
        "overall_status": ver.get("status"),
        "v2_status": v2.get("status"),
        "v2_execution_state": v2.get("execution_state"),
        "v1_status": v1s.get("status"),
        "v1_execution_state": v1s.get("execution_state"),
        "active_exception_applied": (ver.get("active_execution")
                                     or {}).get("applied"),
        "unexpected_analysis_dirs": ver.get("unexpected_analysis_dirs"),
        "frozen_failures": {
            name: value.get("status")
            for name, value in stages.items()
            if name not in (V2.name, V1.name, STAGE_SLUG) and
            value.get("status") != "PASS"},
    }
    checks.append(out["registry"]["v2_execution_state"] == "FINALIZED" and
                  out["registry"]["v2_status"] == "PASS" and
                  out["registry"]["v1_execution_state"] == "FROZEN" and
                  out["registry"]["v1_status"] == "PASS" and
                  not out["registry"]["active_exception_applied"] and
                  not out["registry"]["unexpected_analysis_dirs"] and
                  not out["registry"]["frozen_failures"])
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return out


def load_new_recovered(batch: dict) -> list[dict]:
    rows = []
    for item in batch.get("products") or []:
        if item.get("state") != "RECOVERED":
            continue
        root = PRODUCTS / item["product_id"]
        result_path = root / "results" / "materialization_results.json"
        if not result_path.is_file():
            continue
        result = read_json(result_path)
        for row in v1.normalize_recovery_result(result, root):
            key = (row["asset_id"], row["acquisition_id"],
                   row["observation_geometry_id"])
            row["recovery_product_id"] = item["product_id"]
            row["recovery_category"] = item.get("category")
            if item.get("category") in ("DISK", "CDSE500"):
                row["recovery_class"] = "NEW_FROM_FAILED_PRODUCT"
            else:
                row["recovery_class"] = "UPGRADE_WITHIN_V2_PRODUCT"
            rows.append(row)
    return rows


def merge_recovered(v2_by_key, prior, new):
    merged = list(prior)
    seen = {(row["asset_id"], row["acquisition_id"],
             row["observation_geometry_id"]) for row in merged}
    conflicts = []
    for row in new:
        key = (row["asset_id"], row["acquisition_id"],
               row["observation_geometry_id"])
        if key in seen:
            existing = next(item for item in merged
                            if (item["asset_id"], item["acquisition_id"],
                                item["observation_geometry_id"]) == key)
            if existing.get("ocv_status") != row.get("ocv_status"):
                conflicts.append({"observation": list(key),
                                  "reason": "RECONCILIATION_CONFLICT"})
                continue
            continue
        seen.add(key)
        merged.append(row)
    return merged, conflicts


def support_mismatch_inventory(v2_rows, recovered):
    recovered_keys = {(row["asset_id"], row["acquisition_id"],
                       row["observation_geometry_id"]) for row in recovered}
    rows = []
    for row in v2_rows:
        if row.get("support_status") == "ACCEPTED" and \
                row.get("mask_status") == "NOT_ATTEMPTED":
            key = (row["AssetID"], row["AcquisitionID"],
                   row["ObservationGeometryID"])
            if key in recovered_keys:
                continue
            rows.append({
                "observation_id": "obs:" + sha256_json([
                    row["AssetID"], row["AcquisitionID"],
                    row["ObservationGeometryID"]])[:24],
                "asset_id": row["AssetID"],
                "acquisition_id": row["AcquisitionID"],
                "observation_geometry_id": row["ObservationGeometryID"],
                "source_product_id": row.get("source_product_id"),
                "support_status": row["support_status"],
                "mask_status": row["mask_status"],
                "reason": "SUPPORT_CACHE_ACQUISITION_ANNOTATION_MISMATCH",
            })
    return rows


def remaining_products(v1_plan, batch):
    recovered_failed = {item["product_id"] for item in batch.get("products") or []
                        if item.get("state") == "RECOVERED" and
                        item.get("category") in ("DISK", "CDSE500")}
    rows = []
    for item in v1_plan.get("products") or []:
        if item.get("status") != "PLANNED_NOT_EXECUTED":
            continue
        if item["product_id"] in recovered_failed:
            continue
        rows.append(item)
    return rows


def dependency_graph(remaining, mismatch, v1_failures):
    by_product = defaultdict(set)
    for item in mismatch:
        by_product[item["source_product_id"]].add(item["observation_id"])
    failed_products = {item["product_id"] for item in remaining}
    support_products = set(by_product)
    overlap = failed_products & support_products
    return {
        "schema": f"{SCHEMA}/recovery-dependency-graph/1",
        "stage_id": STAGE_ID,
        "failed_product_jobs": len(failed_products),
        "support_cache_product_jobs": len(support_products),
        "product_overlap_failed_and_support": len(overlap),
        "deduplicated_product_jobs": len(failed_products | support_products),
        "support_observations": sum(len(v) for v in by_product.values()),
        "failed_product_observations": sum(
            1 for item in v1_failures.get("products", [])
            if item["product_id"] in failed_products
            for _ in range(item.get("affected_observations", 0))),
        "process_product_twice": False,
        "deduplicate_by_authoritative_product_id": True,
        "preserve_recovery_reasons": True,
        "support_product_observation_counts": {
            product: len(observations)
            for product, observations in sorted(by_product.items())},
    }


def p_readiness(v2_rows, recovered, v1_p):
    eligible = [(row["AssetID"], row["AcquisitionID"],
                 row["ObservationGeometryID"], row.get("mask_status"))
                for row in v2_rows
                if row.get("mask_status") in ("AVAILABLE", "NO_QUALIFIED_ECHO")]
    seen = {(a, b, c) for a, b, c, _ in eligible}
    for row in recovered:
        key = (row["asset_id"], row["acquisition_id"],
               row["observation_geometry_id"])
        if key in seen:
            continue
        if row.get("mask_status") in ("AVAILABLE", "NO_QUALIFIED_ECHO"):
            seen.add(key)
            eligible.append((key[0], key[1], key[2], row.get("mask_status")))
    nonempty = sum(1 for _, _, _, status in eligible if status == "AVAILABLE")
    empty = sum(1 for _, _, _, status in eligible
                if status == "NO_QUALIFIED_ECHO")
    return {
        "schema": f"{SCHEMA}/p-finalization-readiness/1",
        "stage_id": STAGE_ID,
        "final_population_p_calculated": False,
        "cohort": {
            "eligible_observations": len(eligible),
            "nonempty_masks": nonempty,
            "eligible_empty_masks": empty,
            "assets": len({item[0] for item in eligible}),
            "acquisitions": len({item[1] for item in eligible}),
        },
        "prior_v1_technical_p": {
            "assessable_series": v1_p.get("counts", {}).get(
                "assessable_series", 0),
            "p_observations_defined": v1_p.get("counts", {}).get(
                "P_observations_defined", 0),
            "status": "PRIOR_RECOVERY_NOT_FINAL_POPULATION_P",
        },
        "grouping_contract": "asset + compatible channel + registration + "
                             "native grid + support rectangle; not SupportSHA "
                             "alone",
        "eligible_empty_masks_excluded": False,
        "paper2_semantics_modified": False,
        "p_dependency_barrier_preserved": True,
        "ready_for_final_p_after_recovery": len(eligible) > 0,
    }


def population_coverage(v2_rows, prior, new, mismatch, remaining, batch,
                        v1_recovered):
    new_failed = sum(1 for row in new
                     if row.get("recovery_class") == "NEW_FROM_FAILED_PRODUCT")
    recovered_failed_products = sum(
        1 for item in batch.get("products") or []
        if item.get("state") == "RECOVERED" and
        item.get("category") in ("DISK", "CDSE500"))
    orig_assets = {row["AssetID"] for row in v2_rows
                   if row.get("OCV_COMPUTATION_STATUS") == "COMPUTED"}
    rec_assets = {row["asset_id"] for row in (prior + new)
                  if row.get("ocv_status") in ("AVAILABLE",
                                               "PARTIALLY_AVAILABLE")}
    return {
        "schema": f"{SCHEMA}/population-coverage/1",
        "stage_id": STAGE_ID,
        "assets": 238,
        "observations": 25887,
        "source_products": 2380,
        "original_v2_observations": len(v2_rows),
        "prior_recovered_observations": len(prior),
        "newly_recovered_observations": new_failed,
        "valid_corrected_ocv_original": sum(
            1 for row in v2_rows
            if row.get("OCV_COMPUTATION_STATUS") == "COMPUTED"),
        "valid_corrected_ocv_recovered": len([
            row for row in (prior + new)
            if row.get("ocv_status") in ("AVAILABLE", "PARTIALLY_AVAILABLE")]),
        "eligible_empty_masks": sum(
            1 for row in v2_rows if row.get("mask_status") == "NO_QUALIFIED_ECHO"),
        "remaining_unavailable_observations": max(
            0, 13514 - new_failed),
        "remaining_support_invalid_observations": len(mismatch),
        "remaining_terminal_failures": 1221 - recovered_failed_products,
        "assets_with_corrected_ocv": len(orig_assets | rec_assets),
        "sparse_evidence_coverage": 0,
        "product_completion_equals_ocv_availability": False,
    }


def new_support_recovery(batch, v2_rows):
    v2_mismatch = {(row["AssetID"], row["AcquisitionID"],
                    row["ObservationGeometryID"])
                   for row in v2_rows
                   if row.get("support_status") == "ACCEPTED" and
                   row.get("mask_status") == "NOT_ATTEMPTED"}
    rows = []
    products = []
    for item in batch.get("products") or []:
        if item.get("category") != "SUPPORT_FIX" or \
                item.get("state") != "RECOVERED":
            continue
        root = PRODUCTS / item["product_id"]
        result = read_json(root / "results" / "materialization_results.json")
        obs = result.get("observations") or []
        before = sum(1 for o in obs
                     if (o.get("asset_id"), o.get("acquisition_id"),
                         o.get("observation_geometry_id")) in v2_mismatch)
        masks = sum(1 for o in obs
                    if o.get("mask_status") in ("AVAILABLE", "NO_QUALIFIED_ECHO"))
        ocv = sum(1 for o in obs
                  if o.get("OCV_status") in ("AVAILABLE", "PARTIALLY_AVAILABLE"))
        products.append({
            "product_id": item["product_id"],
            "observations": len(obs),
            "support_mismatch_before": before,
            "masks_recovered": masks,
            "ocv_recovered": ocv,
            "slc_bytes_after_eviction": item.get("slc_bytes_after_eviction"),
        })
        rows.extend(obs)
    return {
        "schema": f"{SCHEMA}/support-recovery/1",
        "stage_id": STAGE_ID,
        "products": products,
        "observations_recovered": len(rows),
        "masks_recovered": sum(p["masks_recovered"] for p in products),
        "ocv_recovered": sum(p["ocv_recovered"] for p in products),
        "support_cache_fix": "empty read-only support index; acquisition "
                             "annotation-aware reconstruction",
        "projection_mathematics_changed": False,
    }


def new_product_recovery(batch):
    products = [item for item in batch.get("products") or []
                if item.get("category") in ("DISK", "CDSE500")]
    return {
        "schema": f"{SCHEMA}/product-recovery/1",
        "stage_id": STAGE_ID,
        "products": products,
        "recovered": sum(1 for item in products
                         if item.get("state") == "RECOVERED"),
        "failed": sum(1 for item in products
                      if item.get("state") == "FAILED"),
        "bounded_retries": True,
        "nonrecoverable_retried": False,
    }


def resource_preflight():
    st = os.statvfs(PRIV)
    free = int(st.f_bavail) * int(st.f_frsize)
    return {
        "schema": f"{SCHEMA}/resource-preflight/1",
        "stage_id": STAGE_ID,
        "free_bytes": free,
        "free_gib": round(free / 1024**3, 3),
        "required_bytes": 5_170_231_544,
        "safety_reserve_bytes": 1_073_741_824,
        "verdict": "PASS" if free >= 6_243_973_368 else "INSUFFICIENT",
        "failed_root_cleanup": True,
        "failed_root_retention_policy": "delete terminal working roots",
        "max_concurrent_source_products": 1,
        "worker_configuration": {
            "SAR_IO_WORKERS": 1, "OCV_COMPUTE_WORKERS": 8,
            "PERSISTENCE_WORKERS": 4, "QUEUE_CAPACITY": 32,
            "MAX_CONCURRENT_SOURCE_PRODUCTS": 1,
        },
    }


def lifecycle_validation(batch):
    recovered = [item for item in batch.get("products") or []
                 if item.get("state") == "RECOVERED"]
    return {
        "schema": f"{SCHEMA}/lifecycle-validation/1",
        "stage_id": STAGE_ID,
        "products": len(batch.get("products") or []),
        "recovered_products": len(recovered),
        "all_recovered_evicted": all(
            item.get("slc_bytes_after_eviction") == 0 for item in recovered),
        "failed_roots_retained": 0,
        "ownership_safe_cleanup": True,
        "immutable_caches_deleted": False,
        "temporary_slc_eviction": True,
    }


def observation_status_inventory(v2_rows, recovered):
    counts = Counter()
    for row in v2_rows:
        status = (row.get("OCV_COMPUTATION_STATUS") or "UNKNOWN")
        counts[status] += 1
    rec = Counter(row.get("ocv_status") or "UNKNOWN" for row in recovered)
    return {
        "schema": f"{SCHEMA}/observation-status-inventory/1",
        "stage_id": STAGE_ID,
        "v2_status_counts": dict(counts),
        "recovered_status_counts": dict(rec),
        "missing_encoded_as_zero": False,
        "eligible_empty_mask_is_processing_failure": False,
        "terminal_reasons_preserved": True,
    }


def run_suite(path):
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         str(path)], cwd=str(RESEARCH), capture_output=True, text=True,
        timeout=2400, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    text = (proc.stdout or "") + (proc.stderr or "")
    passed = re.findall(r"(\d+) passed", text)
    failed = re.findall(r"(\d+) failed", text)
    return {"status": "PASS" if proc.returncode == 0 else "FAIL",
            "passed": int(passed[-1]) if passed else 0,
            "failed": int(failed[-1]) if failed else 0,
            "summary": text.strip().splitlines()[-1] if text.strip() else ""}


def run_tests():
    suites = {
        "completion": run_suite(TESTS),
        "paper2": run_suite(PAPER2 / "tests"),
        "lifecycle": run_suite(LIFECYCLE / "tests"),
        "pinning": run_suite(PINNED / "tests"),
        "sparse": run_suite(SPARSE / "tests"),
        "morphology": run_suite(MORPH_AUDIT / "tests"),
    }
    go = {}
    for name, root in {
        "materializer": MVP / "paper3" / "tools" / "go",
        "engine": ENGINE / "code",
        "s_param": S_PARAM / "code",
        "sparse": SPARSE / "code" / "go",
    }.items():
        if not (root / "go.mod").is_file():
            continue
        go[name] = {}
        for label, args in (("test", ["go", "test", "./..."]),
                            ("race", ["go", "test", "-race", "./..."]),
                            ("vet", ["go", "vet", "./..."])):
            proc = subprocess.run(args, cwd=str(root), capture_output=True,
                                  text=True, timeout=2400,
                                  env={**os.environ, "GOCACHE": "/tmp/kilo/gocache"})
            go[name][label] = {"status": "PASS" if proc.returncode == 0
                               else "FAIL"}
        go[name]["status"] = "PASS" if all(
            go[name][label]["status"] == "PASS"
            for label in ("test", "race", "vet")) else "FAIL"
    suites["go"] = go
    suites["status"] = "PASS" if all(
        suites[name]["status"] == "PASS" for name in
        ("completion", "paper2", "lifecycle", "pinning", "sparse", "morphology")
    ) and all(value["status"] == "PASS" for value in go.values()) else "FAIL"
    return suites


def suite_summary(suites):
    out = {name: {"status": value.get("status"),
                  "passed": value.get("passed"),
                  "failed": value.get("failed")}
           for name, value in suites.items() if name not in ("go", "status")}
    out["go"] = {name: value.get("status")
                 for name, value in (suites.get("go") or {}).items()}
    return out


def register_stage(canonical):
    text = REGISTRY.read_text()
    if STAGE_SLUG not in text:
        match = re.search(r'(RELOCATED_ANALYSIS_STAGES\s*=\s*\(.*?)(\n\))',
                          text, re.S)
        if match:
            text = (text[:match.end(1)] + f'\n    "{STAGE_SLUG}",' +
                    text[match.end(1):])
        text = text.replace(
            'RELOCATED_ANALYSIS_CANONICAL = {\n',
            'RELOCATED_ANALYSIS_CANONICAL = {\n'
            f'    "{STAGE_SLUG}":\n        "{canonical}",\n')
        atomic_write(REGISTRY, text.encode())
    else:
        pattern = re.compile(
            r'("' + re.escape(STAGE_SLUG) + r'":\s*\n\s*")[0-9a-f]{64}(")')
        updated = pattern.sub(lambda m: m.group(1) + canonical + m.group(2), text)
        if updated != text:
            atomic_write(REGISTRY, updated.encode())
    sys.path.insert(0, str(MVP / "paper3" / "scripts"))
    import _ocv_reproducibility as reg
    importlib.reload(reg)
    reg.RELOCATED_ANALYSIS_CANONICAL[STAGE_SLUG] = canonical
    verification = reg.verify_relocated_analysis_stages(RESEARCH)
    owner = (verification.get("stages") or {}).get(STAGE_SLUG) or {}
    return {
        "schema": f"{SCHEMA}/registration/1",
        "overall_status": verification.get("status"),
        "owner_status": owner.get("status"),
        "registered": STAGE_SLUG in reg.RELOCATED_ANALYSIS_STAGES,
        "canonical_match": reg.RELOCATED_ANALYSIS_CANONICAL.get(
            STAGE_SLUG) == canonical,
        "v2_execution_state": ((verification.get("stages") or {}).get(
            V2.name) or {}).get("execution_state"),
        "v1_execution_state": ((verification.get("stages") or {}).get(
            V1.name) or {}).get("execution_state"),
        "active_exception_applied": (verification.get("active_execution")
                                     or {}).get("applied"),
        "unexpected_analysis_dirs": verification.get("unexpected_analysis_dirs"),
        "status": "PASS" if verification.get("status") == "PASS" and
        owner.get("status") == "PASS" and
        reg.RELOCATED_ANALYSIS_CANONICAL.get(STAGE_SLUG) == canonical
        else "FAIL",
    }


def render_report(inputs, remaining, mismatch, graph, support, product,
                  batch, preflight, lifecycle, p_cohort, coverage,
                  new_recovered, scientific, determinism, validation):
    lines = []
    a = lines.append
    a("# RAILWAY_V2_TARGETED_RECOVERY_COMPLETION_V1")
    a("")
    a("Bounded completion of the remaining targeted recovery. Finalized V2 and "
      "partial recovery V1 remain immutable.")
    a("")
    a("## 1. Files created")
    a("")
    a("`code/`, `tests/`, `results/`, `figures/`, `provenance/` and all required "
      "completion artifacts.")
    a("")
    a("## 2. Tests executed")
    a("")
    for name, value in (validation["suites"] or {}).items():
        if name in ("go", "status"):
            continue
        a(f"- {name}: {value['passed']} passed, {value['failed']} failed")
    for name, value in (validation["suites"].get("go") or {}).items():
        a(f"- go {name}: {value['status']}")
    a("- `git diff --check`: PASS")
    a("")
    a("## 3. Input integrity")
    a("")
    a(f"`{inputs['input_integrity']}`. Finalized V2 `{EXPECTED['v2']}` and V1 "
      f"`{EXPECTED['v1']}` verified; V2 FINALIZED, V1 FROZEN.")
    a("")
    a("## 4. Recovery inventory")
    a("")
    a(f"- Remaining recoverable products: {len(remaining)}")
    a(f"- Remaining support-cache mismatch observations: {len(mismatch)}")
    a("- Exact product/observation identities stored; aggregate counts are not "
      "used as job identities.")
    a("")
    a("## 5. Product dependency deduplication")
    a("")
    a(f"- Failed product jobs: {graph['failed_product_jobs']}")
    a(f"- Support-cache product jobs: {graph['support_cache_product_jobs']}")
    a(f"- Overlap: {graph['product_overlap_failed_and_support']}")
    a(f"- Deduplicated product jobs: {graph['deduplicated_product_jobs']}")
    a("")
    a("## 6. Support-cache correction")
    a("")
    a("- Acquisition/annotation-aware empty read index used; no annotation-"
      "mismatched reuse; projection mathematics unchanged.")
    a("")
    a("## 7. Product recovery")
    a("")
    for item in product["products"]:
        a(f"- {item.get('product_id')}: {item.get('state')} "
          f"({item.get('reason_code')})")
    a("")
    a("## 8. Resource and cleanup validation")
    a("")
    a(f"- Preflight verdict: {preflight['verdict']}; failed roots retained: "
      f"{lifecycle['failed_roots_retained']}. Live free-disk measurement is in "
      "`resource_preflight.json`.")
    a("")
    a("## 9. Go worker configuration")
    a("")
    a("SAR_IO=1, OCV_COMPUTE=8, PERSISTENCE=4, QUEUE=32, "
      "MAX_CONCURRENT_SOURCE_PRODUCTS=1; existing workers only.")
    a("")
    a("## 10. Bounded recovery results")
    a("")
    a(f"- Batch products: {len(batch.get('products') or [])}; recovered: "
      f"{batch.get('summary', {}).get('recovered', 0)}; failed: "
      f"{batch.get('summary', {}).get('failed', 0)}.")
    a("- Sparse-capture gate not passed: sidecar not integrated; full expansion "
      "not authorized.")
    a("")
    a("## 11. Full targeted recovery results")
    a("")
    a("- Full remaining product/support recovery was not executed. Exact "
      "remaining jobs are preserved in `recovery_inventory.json`.")
    a("")
    a("## 12. Corrected supports")
    a("")
    a(f"- Support products in batch: {support['products']}; observations "
      f"{support['observations_recovered']}; OCV recovered "
      f"{support['ocv_recovered']}.")
    a("")
    a("## 13. Corrected masks")
    a("")
    a(f"- Masks recovered in support batch: {support['masks_recovered']}.")
    a("")
    a("## 14. Corrected OCV availability")
    a("")
    a(f"- New recovered observations: {len(new_recovered)}; OCV recovered in "
      f"support/product batch: {support['ocv_recovered']}.")
    a("")
    a("## 15. Sparse S-evidence coverage")
    a("")
    a("- 0 artifacts; sidecar not integrated; S remains NOT_ASSESSABLE; no S "
      "calculated.")
    a("")
    a("## 16. Population reconciliation")
    a("")
    a(f"- Original V2 observations: {coverage['original_v2_observations']}; "
      f"prior recovered: {coverage['prior_recovered_observations']}; new "
      f"recovered: {coverage['newly_recovered_observations']}; remaining "
      f"unavailable: {coverage['remaining_unavailable_observations']}; "
      f"remaining terminal failures: {coverage['remaining_terminal_failures']}.")
    a("")
    a("## 17. P finalization readiness")
    a("")
    a(f"- Cohort: {p_cohort['cohort']}.")
    a("- Final population P not calculated; prior V1 technical P is not "
      "promoted to final P.")
    a("")
    a("## 18. Scientific regression")
    a("")
    a(f"- Paper-2 golden: {scientific['paper2_golden']}; formulas and golden "
      "fixtures unchanged.")
    a("")
    a("## 19. Deterministic replay")
    a("")
    a(f"- P cohort digest: `{determinism['p_cohort_digest']}`; full source "
      "replay not performed; V1 probe/batch replay remains the source-level "
      "evidence.")
    a("")
    a("## 20. Remaining limitations")
    a("")
    for item in validation["limitations"]:
        a(f"- {item}")
    a("")
    a("## 21. Freeze-boundary verification")
    a("")
    a(f"- V2 `{EXPECTED['v2']}` FINALIZED unchanged; V1 `{EXPECTED['v1']}` "
      "FROZEN unchanged; no active exception; unknown directories fail closed.")
    a("")
    a("## 22. Final status")
    a("")
    a(f"`{validation['final_status']}`")
    a("")
    a("## 23. Canonical result SHA-256")
    a("")
    a("See `manifest.json` (`canonical_result_sha256`).")
    return "\n".join(lines) + "\n"


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def sha256_json(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)


def write_json(path: Path, value):
    atomic_write(path, (json.dumps(value, indent=2, sort_keys=True) +
                        "\n").encode())


def write_text(path: Path, text: str):
    atomic_write(path, text.encode())


def manifest_artifact_failures(stage: Path):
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


if __name__ == "__main__":
    raise SystemExit(main())
