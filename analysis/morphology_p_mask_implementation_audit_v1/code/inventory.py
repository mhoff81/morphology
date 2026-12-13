#!/usr/bin/env python3
"""Input, implementation, provenance and dependency inventories."""
from __future__ import annotations

import collections

from common import (
    AUDIT_ID, CREATED, SCHEMA, POP, ROLLBACK, RECOVERY, PARITY, R5, R51,
    MORPH, ERLK, SCRIPTS, TOOLS, PLATFORM, PAPER2, PROJECTS,
    EXPECTED_POPULATION, EXPECTED_HISTORICAL_ANALYSIS, EXPECTED_RECOVERY,
    EXPECTED_PARITY, EXPECTED_R5, EXPECTED_R51, Context,
    git_blob_sha, git_hash_object, git_revision, read_json, sha256_file,
    sha256_json,
)


def build_input_inventory(ctx: Context) -> dict:
    manifest = ctx.manifest
    body = {key: value for key, value in manifest.items()
            if key != "canonical_full_run_sha256"}
    recomputed = sha256_json(body)
    result_hashes_ok = True
    result_failures = []
    for record in manifest.get("result_file_hashes") or []:
        path = POP / record["path"]
        if not path.is_file():
            result_hashes_ok = False
            result_failures.append({"path": record["path"],
                                    "reason": "missing"})
            continue
        actual = sha256_file(path)
        if actual != record["sha256"]:
            result_hashes_ok = False
            result_failures.append({"path": record["path"],
                                    "reason": "sha256",
                                    "stored": record["sha256"],
                                    "actual": actual})
    rollback = read_json(ROLLBACK / "manifest.json")
    rollback_body = {key: value for key, value in rollback.items()
                     if key != "canonical_full_run_sha256"}
    rollback_hash = sha256_json(rollback_body)
    recovery_manifest = read_json(RECOVERY / "manifest.json")
    parity_manifest = read_json(PARITY / "manifest.json")
    r5_manifest = read_json(R5 / "manifest.json")
    r51_manifest = read_json(R51 / "manifest.json")

    code_files = [
        SCRIPTS / "24_corrected_ocv_population.py",
        SCRIPTS / "26_full_population_driver.py",
        SCRIPTS / "_corrected_ocv_population.py",
        SCRIPTS / "_real_slc_batch.py",
        SCRIPTS / "_real_slc_smoke.py",
        SCRIPTS / "_research_paths.py",
        SCRIPTS / "_g06c_p1.py",
        TOOLS / "cmd" / "paper3realslc" / "materialize.go",
        TOOLS / "cmd" / "paper3realslc" / "batch.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "profile" /
        "persistence.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "profile" /
        "peakmedian.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "projected" /
        "hash_linear.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "application" /
        "support.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "application" /
        "mask.go",
        PAPER2 / "code" / "bautzen" / "bautzen_ocv_masks.py",
        MORPH / "contracts" / "paper2_measurement_metrics_v1.json",
    ]
    code_records = []
    for path in code_files:
        code_records.append({
            "path": str(path.relative_to(PROJECTS)),
            "present": path.is_file(),
            "sha256": sha256_file(path) if path.is_file() else None,
            "bytes": path.stat().st_size if path.is_file() else None,
        })

    checks = {
        "population_canonical_matches_declared":
            recomputed == EXPECTED_POPULATION,
        "population_manifest_declares_expected":
            manifest.get("canonical_full_run_sha256") ==
            EXPECTED_POPULATION,
        "result_file_hashes_match": result_hashes_ok,
        "rollback_population_hash_matches":
            rollback_hash == EXPECTED_POPULATION,
        "historical_analysis_hash_matches":
            r5_manifest.get("input_hashes", {}).get(
                "historical_analysis_sha256") ==
            EXPECTED_HISTORICAL_ANALYSIS,
        "recovery_canonical_matches_declared":
            recovery_manifest.get("canonical_result_sha256") ==
            EXPECTED_RECOVERY,
        "parity_canonical_matches_declared":
            parity_manifest.get("canonical_result_sha256") ==
            EXPECTED_PARITY,
        "r5_canonical_matches_declared":
            r5_manifest.get("canonical_result_sha256") == EXPECTED_R5,
        "r51_canonical_matches_declared":
            r51_manifest.get("canonical_result_sha256") == EXPECTED_R51,
    }
    return {
        "schema": f"{SCHEMA}-input-inventory/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "population": {
            "path": str(POP.relative_to(PROJECTS)),
            "schema": manifest.get("schema"),
            "status": manifest.get("status"),
            "contract_id": manifest.get("contract_id"),
            "contract_version": manifest.get("contract_version"),
            "canonical_full_run_sha256": manifest.get(
                "canonical_full_run_sha256"),
            "canonical_recomputed": recomputed,
            "canonical_match": recomputed == EXPECTED_POPULATION,
            "manifest_file_sha256": sha256_file(POP / "manifest.json"),
            "counts": manifest.get("counts"),
            "scientific_contracts": manifest.get("scientific_contracts"),
            "result_file_failures": result_failures,
        },
        "rollback_snapshot": {
            "path": str(ROLLBACK.relative_to(PROJECTS)),
            "canonical_recomputed": rollback_hash,
            "canonical_match": rollback_hash == EXPECTED_POPULATION,
        },
        "prior_audits": {
            "recovery": {
                "path": str(RECOVERY.relative_to(PROJECTS)),
                "canonical_result_sha256": recovery_manifest.get(
                    "canonical_result_sha256"),
                "final_status": recovery_manifest.get("final_status"),
            },
            "parity": {
                "path": str(PARITY.relative_to(PROJECTS)),
                "canonical_result_sha256": parity_manifest.get(
                    "canonical_result_sha256"),
                "final_status": parity_manifest.get("final_status"),
            },
            "r5": {
                "path": str(R5.relative_to(PROJECTS)),
                "canonical_result_sha256": r5_manifest.get(
                    "canonical_result_sha256"),
            },
            "r51": {
                "path": str(R51.relative_to(PROJECTS)),
                "canonical_result_sha256": r51_manifest.get(
                    "canonical_result_sha256"),
            },
        },
        "repositories": [
            git_revision(MORPH),
            git_revision(ERLK),
            git_revision(PLATFORM),
            git_revision(PAPER2),
        ],
        "code_references": code_records,
        "checks": checks,
        "input_integrity": "PASS" if all(checks.values()) else "FAIL",
        "note": "The frozen population manifest was rewritten by the prior "
                "provenance-recovery run with byte-identical canonical "
                "content; the canonical hash and all listed result-file "
                "hashes verify.",
    }


def build_implementation_inventory() -> dict:
    entries = [
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/24_corrected_ocv_population.py",
            "role": "corrected population CLI",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["main", "load_execution_state"],
            "scientific_semantics": False,
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/26_full_population_driver.py",
            "role": "resumable full-population driver",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["main"],
            "scientific_semantics": False,
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/_corrected_ocv_population.py",
            "role": "plan, retrieval loop, aggregation, freeze, replay",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["verify_gates", "build_full_plan",
                          "execute_products", "finalize",
                          "_build_acquisition_rows", "_counts"],
            "scientific_semantics": False,
            "note": "Invokes the frozen Go runner for support, mask, OCV and P.",
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/_real_slc_batch.py",
            "role": "Go binary build/exec and support-index seeding",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["_go_binary", "_run_go", "_go_product_key",
                          "_seed_support_index", "_aggregate"],
            "scientific_semantics": False,
            "note": "Python reproduces the acquisition-agnostic Go support "
                    "key when seeding the support index.",
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/_real_slc_smoke.py",
            "role": "materialization plan construction and Go environment",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["_build_go", "materialization_plan"],
            "scientific_semantics": False,
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/_ocv_reproducibility.py",
            "role": "artifact-only replay, stage registry, manifest helpers",
            "kind": "PYTHON_VERIFICATION",
            "functions": ["verify_relocated_analysis_stages",
                          "canonical_json", "sha256_json"],
            "scientific_semantics": False,
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/scripts/_g06c_p1.py",
            "role": "frozen observation/plan inventory construction",
            "kind": "PYTHON_ORCHESTRATION",
            "functions": ["load_plan", "build_observations"],
            "scientific_semantics": False,
            "note": "ObservationGeometryID is the canonical track token, not "
                    "an acquisition identity.",
        },
        {
            "repository": "erlking_mvp",
            "path": "paper3/tools/go/cmd/paper3realslc/materialize.go",
            "role": "real-SLC materializer; support reuse and mask/OCV calls",
            "kind": "GO_SCIENTIFIC_RUNNER",
            "functions": ["measureObservation", "supportKey", "reuseSupport",
                          "rememberSupport", "envelopeFromSupportArtifact"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/projected/project.go",
            "role": "asset-projected support construction",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["Build"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/projected/hash_linear.go",
            "role": "V2 projected-support canonical identity",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["supportCanonicalSHA256V2"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/profile/peakmedian.go",
            "role": "echo qualification and support-based mask selection",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["BuildMask", "median"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/profile/metrics.go",
            "role": "A/D/F/S and gamma2 computation",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["ComputeMetrics", "gamma2"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/profile/persistence.go",
            "role": "P frequency field and P application",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["BuildPersistenceField", "ApplyPersistence",
                          "compatible", "compatibleField"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/application/support.go",
            "role": "support envelope construction from acquisition annotation",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["BuildSupport"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/application/mask.go",
            "role": "mask application and support identity gate",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["BuildMask"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-platform",
            "path": "internal/evidence/ocv/profile/canonical.go",
            "role": "support-reference, cells and mask canonical hashes",
            "kind": "GO_SCIENTIFIC_LIBRARY",
            "functions": ["SupportReference.computeSHA", "boolGridSHA",
                          "ComputeCanonicalSHA256"],
            "scientific_semantics": True,
        },
        {
            "repository": "observability-core-vector",
            "path": "code/bautzen/bautzen_ocv_masks.py",
            "role": "authoritative Paper-2 formula source",
            "kind": "PYTHON_SCIENTIFIC_REFERENCE",
            "functions": ["date_mask", "gamma2", "add_persistence"],
            "scientific_semantics": True,
            "note": "Not imported by the corrected-population path.",
        },
    ]
    for entry in entries:
        path = PROJECTS / entry["repository"] / entry["path"]
        entry["present"] = path.is_file()
        if entry["path"].endswith("_ocv_reproducibility.py"):
            entry["sha256"] = None
            entry["hash_excluded_reason"] = (
                "Non-scientific stage registry, registered additively after "
                "the population run; excluded from the audit canonical hash "
                "to keep stage registration out of the scientific evidence.")
        else:
            entry["sha256"] = sha256_file(path) if path.is_file() else None
    return {
        "schema": f"{SCHEMA}-implementation-inventory/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "actual_executable_path": {
            "python": [
                "24_corrected_ocv_population.py",
                "26_full_population_driver.py",
                "_corrected_ocv_population.py",
                "_real_slc_batch.py",
                "_real_slc_smoke.py",
                "_g06c_p1.py",
            ],
            "go": [
                "paper3/tools/go/cmd/paper3realslc",
                "internal/evidence/ocv/projected",
                "internal/evidence/ocv/profile",
                "internal/evidence/ocv/application",
            ],
            "imported_reference": [
                "observability-core-vector/code/bautzen/"
                "bautzen_ocv_masks.py (Paper 2 authority; not executed)",
            ],
            "conclusion": "Python orchestrates; the frozen Go runner and "
                          "platform packages compute support, masks, OCV and P.",
        },
        "implementations": entries,
        "not_used_by_corrected_population": [
            "12_collect_echo_observations.py",
            "13_supportring_echo_mask.py",
            "_echo_pipeline.py",
            "_echo_paper2.py",
            "bautzen_ocv_masks.add_persistence",
            "QualifiedEchoMask",
            "R_E",
            "EAS",
        ],
    }


def build_historical_provenance(ctx: Context) -> dict:
    manifest = ctx.manifest
    script_stats = []
    for relative in (
            "24_corrected_ocv_population.py",
            "26_full_population_driver.py",
            "_corrected_ocv_population.py",
            "_real_slc_batch.py",
            "_real_slc_smoke.py",
            "_research_paths.py",
            "_g06c_p1.py"):
        path = SCRIPTS / relative
        stat = path.stat()
        script_stats.append({
            "path": str(path.relative_to(PROJECTS)),
            "sha256": sha256_file(path),
            "bytes": stat.st_size,
            "mtime_utc": stat.st_mtime,
            "git_head_blob": git_blob_sha(
                ERLK, f"paper3/scripts/{relative}"),
            "git_worktree_clean_for_file": (
                git_blob_sha(ERLK, f"paper3/scripts/{relative}") ==
                git_hash_object(path)),
        })
    go_files = [
        TOOLS / "cmd" / "paper3realslc" / "materialize.go",
        TOOLS / "cmd" / "paper3realslc" / "batch.go",
        TOOLS / "cmd" / "paper3realslc" / "types.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "profile" /
        "persistence.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "profile" /
        "peakmedian.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "profile" /
        "metrics.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "projected" /
        "hash_linear.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "application" /
        "support.go",
        PLATFORM / "internal" / "evidence" / "ocv" / "application" /
        "mask.go",
    ]
    go_records = []
    for path in go_files:
        repo = PLATFORM if PLATFORM in path.parents else ERLK
        rel = str(path.relative_to(repo))
        go_records.append({
            "path": str(path.relative_to(PROJECTS)),
            "sha256": sha256_file(path),
            "git_head_blob": git_blob_sha(repo, rel),
            "git_worktree_clean_for_file": (
                git_blob_sha(repo, rel) == git_hash_object(path)),
        })
    return {
        "schema": f"{SCHEMA}-historical-execution-provenance/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "population_generation": {
            "status": manifest.get("status"),
            "canonical_full_run_sha256": manifest.get(
                "canonical_full_run_sha256"),
            "contract_id": manifest.get("contract_id"),
            "contract_version": manifest.get("contract_version"),
            "scientific_contracts": manifest.get("scientific_contracts"),
            "plan_sha256": manifest.get("plan_sha256"),
            "validation_manifest_sha256": manifest.get(
                "validation_manifest_sha256"),
            "multichannel_validation_manifest_sha256": manifest.get(
                "multichannel_validation_manifest_sha256"),
            "frozen_inputs": manifest.get("frozen_inputs"),
            "database": manifest.get("database"),
            "replay": manifest.get("replay"),
            "counts": manifest.get("counts"),
        },
        "source_records": {
            "python_orchestration": script_stats,
            "go_scientific": go_records,
            "stage_registry": {
                "path": "paper3/scripts/_ocv_reproducibility.py",
                "role": "non-scientific analysis stage registry",
                "git_head_blob": git_blob_sha(
                    ERLK, "paper3/scripts/_ocv_reproducibility.py"),
                "working_tree_modified": True,
                "hash_excluded_from_canonical": True,
                "note": "The audit stage is registered additively here after "
                        "the audit outputs are finalized.",
            },
        },
        "revisions": {
            "morphology": git_revision(MORPH),
            "erlking_mvp": git_revision(ERLK),
            "observability_platform": git_revision(PLATFORM),
            "observability_core_vector": git_revision(PAPER2),
        },
        "classification": {
            "CURRENT_IMPLEMENTATION": "working-tree files recorded above",
            "HISTORICAL_IMPLEMENTATION":
                "Go runner HEAD 548d4cc (2026-12-02) plus the Python "
                "orchestration files present on 2026-12-03; exact Python "
                "working-tree commit was never made",
            "EXTERNAL_DEPENDENCY":
                "observability-platform packages imported by "
                "paper3/tools/go via a local replace directive",
            "IMPLEMENTATION_NOT_RECOVERED": [
                "the exact uncommitted Python working-tree state at the "
                "2026-12-03 finalization",
                "the exact Go working-tree state on 2026-12-03 (current "
                "Go files were modified on 2026-12-07 after the population "
                "run)",
            ],
        },
        "evidence": {
            "population_artifacts_mtime":
                "2026-12-03 (data directories); manifest content rewritten "
                "byte-identically on 2026-12-07 by the recovery audit",
            "go_head_date": git_revision(PLATFORM).get("head_date"),
            "go_worktree_modified_after_run": [
                "internal/evidence/ocv/application/support.go",
                "internal/evidence/ocv/application/identity.go",
                "internal/evidence/ocv/application/mask.go",
                "internal/evidence/ocv/application/support_provenance.go",
            ],
            "python_modified_after_run": [
                "_ocv_reproducibility.py (2026-12-04)",
            ],
            "limitation": "The historical implementation is established at "
                          "file-hash and code-path level, not at an exact "
                          "committed revision for the Python orchestration.",
        },
    }


def support_reuse_counts(ctx: Context) -> dict:
    groups: dict[str, dict] = collections.defaultdict(
        lambda: {"acquisitions": set(), "annotations": set(),
                 "assets": set(), "observations": 0})
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = mask["support_id"].split("|")[-1]
        group = groups[artifact]
        group["acquisitions"].add(row["AcquisitionID"])
        group["assets"].add(row["AssetID"])
        group["observations"] += 1
        annotation = ctx.annotation(row["geolocation_sha256"])
        if annotation:
            group["annotations"].add(annotation)
    multi = {key: value for key, value in groups.items()
             if len(value["acquisitions"]) > 1}
    return {
        "mask_bearing_observations": len(ctx.mask_rows),
        "unique_support_artifacts_used": len(groups),
        "multi_acquisition_supports": len(multi),
        "multi_acquisition_observations": sum(
            value["observations"] for value in multi.values()),
        "multi_acquisition_assets": len(
            {asset for value in multi.values() for asset in value["assets"]}),
        "single_acquisition_supports": len(groups) - len(multi),
        "max_acquisitions_per_support": max(
            (len(value["acquisitions"]) for value in groups.values()),
            default=0),
    }


def build_dependency_graph(ctx: Context) -> dict:
    nodes = [
        ("PHYSICAL_BRIDGE_GEOMETRY", "canonical asset geometry + version"),
        ("SAR_ACQUISITION", "frozen source product / acquisition"),
        ("ACQUISITION_ANNOTATION", "source annotation geolocation"),
        ("SAR_PROJECTION", "asset-projected support projection"),
        ("NATIVE_READ_WINDOW", "window origin/dimensions + registration"),
        ("MEASUREMENT_SUPPORT", "ASSET_PROJECTED_OCV_SUPPORT_V2"),
        ("QUALIFIED_ECHO_MASK", "OCVEchoMaskV2 inside support"),
        ("PERSISTENCE_SERIES", "exact channel-compatible mask series"),
        ("CANONICAL_P", "cell-frequency mean over own mask"),
        ("R5_PREDICTION", "probabilistic OCV trajectory"),
    ]
    edges = [
        {
            "from": "PHYSICAL_BRIDGE_GEOMETRY",
            "to": "SAR_ACQUISITION",
            "executor": "Python _g06c_p1.py / plan",
            "contract": "paper3-real-slc-materialization-plan/1",
            "provenance": ["AssetID", "GeometryVersionID",
                           "canonical_geometry_sha256"],
            "status": "VERIFIED",
        },
        {
            "from": "SAR_ACQUISITION",
            "to": "ACQUISITION_ANNOTATION",
            "executor": "Go materializer channelPathsFromManifest / "
                        "support.ParseAnnotation",
            "contract": "erlking-sentinel-geolocation-annotation/1",
            "provenance": ["AcquisitionID", "annotation_sha256",
                           "annotation_geometry_sha256"],
            "status": "VERIFIED",
        },
        {
            "from": "ACQUISITION_ANNOTATION",
            "to": "SAR_PROJECTION",
            "executor": "Go application.BuildSupport / projected.Build",
            "contract": "erlking-ocv-projected-support/2",
            "provenance": ["AnnotationSHA256", "GeometrySHA256",
                           "channel", "height", "uncertainty"],
            "status": "VERIFIED_FOR_NEW_SUPPORT",
        },
        {
            "from": "SAR_PROJECTION",
            "to": "NATIVE_READ_WINDOW",
            "executor": "Go materializer window specification",
            "contract": "erlking-observation-window-specification/1",
            "provenance": ["LineStart", "LineCount", "SampleStart",
                           "SampleCount", "registration_sha256"],
            "status": "VERIFIED",
        },
        {
            "from": "NATIVE_READ_WINDOW",
            "to": "MEASUREMENT_SUPPORT",
            "executor": "Go supportKey / reuseSupport / rememberSupport",
            "contract": "paper3-real-slc-canonical-support/1",
            "provenance": ["SupportID", "support_sha256", "cells_sha256"],
            "status": "UNVERIFIED_ON_REUSE",
            "missing": [
                "acquisition annotation identity is not compared",
                "support key omits AcquisitionID and AnnotationSHA256",
            ],
        },
        {
            "from": "MEASUREMENT_SUPPORT",
            "to": "QUALIFIED_ECHO_MASK",
            "executor": "Go profile.BuildMask",
            "contract": "OCVEchoMaskV2 / PEAK_MEDIAN_NUMPY_V1",
            "provenance": ["SupportID", "Support.SHA256", "Window.SHA256",
                           "mask_sha256"],
            "status": "VERIFIED_IDENTITY_ONLY",
            "missing": ["physical acquisition-specific support validity"],
        },
        {
            "from": "QUALIFIED_ECHO_MASK",
            "to": "PERSISTENCE_SERIES",
            "executor": "Go batch.groupSeries / BuildPersistenceField",
            "contract": "EXACT_CHANNEL_COMPATIBLE_MASK_SERIES",
            "provenance": ["support_sha256", "registration_sha256",
                           "mask_sha256", "contributing_set_sha256"],
            "status": "VERIFIED_IDENTITY_ONLY",
        },
        {
            "from": "PERSISTENCE_SERIES",
            "to": "CANONICAL_P",
            "executor": "Go profile.ApplyPersistence",
            "contract": "Paper-2 add_persistence (P definition unchanged)",
            "provenance": ["P", "persistence_contributing_set_sha256"],
            "status": "FORMULA_DIVERGENT",
            "missing": ["unavailable masks are excluded from the Paper-2 "
                        "denominator"],
        },
        {
            "from": "CANONICAL_P",
            "to": "R5_PREDICTION",
            "executor": "probabilistic_ocv R5 / R5.1",
            "contract": "R5 frozen analysis",
            "provenance": ["asset", "target_acquisition", "P"],
            "status": "VERIFIED_IDENTITY_ONLY",
        },
    ]
    return {
        "schema": f"{SCHEMA}-calculation-dependency-graph/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "nodes": [{"id": node, "description": description}
                  for node, description in nodes],
        "edges": edges,
        "missing_or_unverifiable_links": [
            "support reuse does not bind the current acquisition annotation",
            "support identity excludes AnnotationSHA256 and AcquisitionID",
            "P denominator differs from the frozen Paper-2 definition",
            "historical exact Python revision is not committed",
        ],
        "support_reuse_counts": support_reuse_counts(ctx),
    }
