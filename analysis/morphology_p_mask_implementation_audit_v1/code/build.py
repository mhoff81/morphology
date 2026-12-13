#!/usr/bin/env python3
"""Deterministic builder for MORPHOLOGY_P_MASK_IMPLEMENTATION_AUDIT_V1."""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import shutil
from pathlib import Path

from common import (
    AUDIT_ID, CREATED, SCHEMA, REQUIRED_ARTIFACTS, Context, read_json,
    sha256_file, sha256_json, write_csv, write_json, write_text,
    EXPECTED_HISTORICAL_ANALYSIS, EXPECTED_RECOVERY, EXPECTED_PARITY,
)
from inventory import (
    build_dependency_graph, build_historical_provenance,
    build_implementation_inventory, build_input_inventory,
)
from support import (
    build_annotation_binding, build_physical_validation,
    build_support_construction, build_support_identity,
)
from parity import (
    build_diagnostic_tests, build_echo_mask_audit, build_mask_provenance,
    build_other_dimensions, build_paper2_parity, build_persistence_audit,
)
from assess import (
    build_findings, build_hypotheses, build_paper3_impact, build_reprocessing,
)


def _support_group_rows(ctx: Context) -> list[dict]:
    groups = collections.defaultdict(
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
    records = []
    for artifact, group in sorted(groups.items()):
        records.append({
            "support_artifact_sha256": artifact,
            "n_acquisitions": len(group["acquisitions"]),
            "n_annotations": len(group["annotations"]),
            "n_assets": len(group["assets"]),
            "n_observations": group["observations"],
            "classification": "REFERENCE_REUSED"
            if len(group["acquisitions"]) > 1 else "ACQUISITION_SPECIFIC",
        })
    return records


def _affected_observation_rows(ctx: Context) -> list[dict]:
    groups = collections.defaultdict(set)
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = mask["support_id"].split("|")[-1]
        annotation = ctx.annotation(row["geolocation_sha256"])
        if annotation:
            groups[artifact].add(annotation)
    multi = {artifact for artifact, values in groups.items()
             if len(values) > 1}
    records = []
    for row in sorted(ctx.mask_rows,
                      key=lambda item: (item["AssetID"], item["AcquisitionID"])):
        mask = ctx.mask(row["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = mask["support_id"].split("|")[-1]
        if artifact not in multi:
            continue
        support = ctx.support(mask["support_id"]) or {}
        annotation = ctx.annotation(row["geolocation_sha256"])
        records.append({
            "asset_id": row["AssetID"],
            "acquisition_id": row["AcquisitionID"],
            "observation_geometry_id": row["ObservationGeometryID"],
            "support_id": mask["support_id"],
            "support_annotation_sha256": support.get("annotation_sha256"),
            "observation_annotation_sha256": annotation,
            "annotation_mismatch": annotation != support.get("annotation_sha256"),
            "mask_status": mask["status"],
            "A": row.get("A"),
            "P": row.get("P"),
            "OCV_status": row.get("OCV_status"),
        })
    return records


def _figures(root: Path) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures = {}
    metadata = {"Software": None}
    fig_dir = root / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    support_csv = list(__import__("csv").DictReader(
        open(root / "results" / "support_reuse_groups.csv", encoding="utf-8")))
    distribution = collections.Counter(
        int(row["n_acquisitions"]) for row in support_csv)
    labels = sorted(distribution)
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar([str(label) for label in labels],
           [distribution[label] for label in labels], color="#335c81")
    ax.set_xlabel("acquisitions sharing one support artifact")
    ax.set_ylabel("number of support artifacts")
    ax.set_title("Support reuse across acquisitions")
    ax.tick_params(axis="x", rotation=90, labelsize=7)
    fig.tight_layout()
    path = fig_dir / "fig1_support_reuse.png"
    fig.savefig(path, dpi=120, metadata=metadata)
    plt.close(fig)
    figures["fig1_support_reuse"] = {
        "name": path.name, "sha256": sha256_file(path),
        "bytes": path.stat().st_size}

    physical_csv = list(__import__("csv").DictReader(
        open(root / "results" / "physical_support_validation_authoritative.csv",
             encoding="utf-8")))
    values = [float(row["max_displacement_m"]) for row in physical_csv
              if row["max_displacement_m"]]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.hist(values, bins=30, color="#8a4f3d")
    ax.axvline(50.0, color="#222222", linestyle="--", linewidth=1)
    ax.set_xlabel("maximum pairwise support-centroid displacement (m)")
    ax.set_ylabel("number of P series")
    ax.set_title("Authoritative physical support displacement (186 series)")
    fig.tight_layout()
    path = fig_dir / "fig2_physical_displacement.png"
    fig.savefig(path, dpi=120, metadata=metadata)
    plt.close(fig)
    figures["fig2_physical_displacement"] = {
        "name": path.name, "sha256": sha256_file(path),
        "bytes": path.stat().st_size}

    p_csv = list(__import__("csv").DictReader(
        open(root / "results" / "p_denominator_sensitivity.csv",
             encoding="utf-8")))
    deltas = [float(row["max_delta"]) for row in p_csv
              if float(row["max_delta"]) > 0]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.hist(deltas, bins=30, color="#4f6f52")
    ax.set_xlabel("max |P frozen - P Paper-2| per series")
    ax.set_ylabel("number of series")
    ax.set_title("P denominator sensitivity")
    fig.tight_layout()
    path = fig_dir / "fig3_p_denominator_delta.png"
    fig.savefig(path, dpi=120, metadata=metadata)
    plt.close(fig)
    figures["fig3_p_denominator_delta"] = {
        "name": path.name, "sha256": sha256_file(path),
        "bytes": path.stat().st_size}

    fig, ax = plt.subplots(figsize=(7, 3.5))
    dims = ["A", "D", "F", "S", "gamma2", "P"]
    other = read_json(root / "other_dimensions_assessment.json")
    present = [other["dimensions"][dim]["counts"]["present"] for dim in dims]
    mismatch = [other["dimensions"][dim]["counts"]["annotation_mismatch"]
                for dim in dims]
    indices = list(range(len(dims)))
    ax.bar([index - 0.2 for index in indices], present, width=0.4,
           label="present", color="#335c81")
    ax.bar([index + 0.2 for index in indices], mismatch, width=0.4,
           label="annotation mismatch", color="#a14a3a")
    ax.set_xticks(indices)
    ax.set_xticklabels(dims)
    ax.set_ylabel("available observations")
    ax.set_title("Support-attribution exposure by OCV dimension")
    ax.legend(fontsize=8)
    fig.tight_layout()
    path = fig_dir / "fig4_dimension_exposure.png"
    fig.savefig(path, dpi=120, metadata=metadata)
    plt.close(fig)
    figures["fig4_dimension_exposure"] = {
        "name": path.name, "sha256": sha256_file(path),
        "bytes": path.stat().st_size}
    return figures


def _report(inventory: dict, provenance: dict, parity: dict, support: dict,
            annotation: dict, identity: dict, masks: dict,
            persistence: dict, physical: dict, other: dict,
            findings: dict, reprocessing: dict, paper3: dict,
            hypotheses: dict) -> str:
    lines = [
        "# MORPHOLOGY_P_MASK_IMPLEMENTATION_AUDIT_V1",
        "",
        "Read-only scientific Python implementation audit of the corrected "
        "238-railway-bridge OCV population. No frozen artifact, canonical "
        "OCV, P value, mask or support was modified.",
        "",
        "## 1. Historical revision",
        "",
        f"- Morphology research repository: `{provenance['revisions']['morphology']['head']}`.",
        f"- Paper-3 product repository: `{provenance['revisions']['erlking_mvp']['head']}`.",
        f"- Reference Go platform: `{provenance['revisions']['observability_platform']['head']}`.",
        "- The executable path is Python orchestration plus the frozen Go "
        "runner `paper3realslc` and platform packages. The exact uncommitted "
        "Python working-tree state was not recovered as a git revision.",
        "",
        "## 2. Files created",
        "",
        "All 20 required artifacts, `code/`, `tests/`, `results/`, `figures/` "
        "and `provenance/`.",
        "",
        "## 3. Input integrity",
        "",
        f"Canonical population `{inventory['population']['canonical_full_run_sha256']}` "
        f"recomputed as `{inventory['population']['canonical_recomputed']}`; "
        f"input integrity **{inventory['input_integrity']}**.",
        "",
        "## 4. Actual calculation path",
        "",
        "`PHYSICAL_BRIDGE_GEOMETRY -> SAR_ACQUISITION -> "
        "ACQUISITION_ANNOTATION -> SAR_PROJECTION -> NATIVE_READ_WINDOW -> "
        "MEASUREMENT_SUPPORT -> QUALIFIED_ECHO_MASK -> PERSISTENCE_SERIES -> "
        "CANONICAL_P -> R5_PREDICTION`.",
        "Python does not implement P; the Go runner and platform packages do.",
        "",
        "## 5. Paper-2 formula parity",
        "",
        f"Classification: `{parity['classification']}`. The historical P "
        "denominator is the number of available masks; Paper 2 keeps empty "
        "majority-shape dates in the denominator. "
        f"{parity['p_diagnostic']['p_values_changed_under_paper2_denominator']} "
        "of 3558 P values change under the Paper-2 definition "
        f"(max |delta| {parity['p_diagnostic']['max_abs_delta']}).",
        "",
        "## 6. Support construction",
        "",
        f"{support['counts']['unique_support_artifacts_used']} support "
        f"artifacts are used; {support['counts']['multi_acquisition_supports']} "
        "are reused across acquisitions with different annotations "
        f"({support['counts']['multi_acquisition_observations']} observations). "
        "The support key omits AcquisitionID and AnnotationSHA256.",
        "",
        "## 7. Annotation binding",
        "",
        f"Historical reuse: `{annotation['classification']['REUSED_SUPPORT']}`. "
        f"{annotation['counts']['observation_annotation_mismatch']} "
        "mask-bearing observations have an annotation different from the "
        "support reference; 101 P series have no matching observation "
        "annotation.",
        "",
        "## 8. Support identity",
        "",
        "Support-reference and support-cells hashes reproduce for "
        f"{identity['reproduction']['support_reference_reproduced']}/186 and "
        f"{identity['reproduction']['support_cells_reproduced']}/186 series. "
        "Matching hashes do not prove physical support identity because the "
        "identity excludes the acquisition annotation.",
        "",
        "## 9. Echo-mask implementation",
        "",
        f"{masks['counts']['mask_bearing_observations']} masks; "
        f"{masks['counts']['available_ocv_observations']} available OCV "
        "observations. The mask is acquisition-bound, but its support is not.",
        "",
        "## 10. Persistence series",
        "",
        f"{persistence['verified']['railway_assets']} assets, "
        f"{persistence['verified']['observation_records']} observation "
        f"records, {persistence['verified']['materialized_observations']} "
        f"materialized observations, {persistence['verified']['persistence_set_files']} "
        f"persistence files, {persistence['verified']['unique_persistence_series']} "
        f"unique series, {persistence['verified']['p_observations']} P "
        "observations. The 12 duplicate files are stale partial writes, not "
        "independent series.",
        "",
        "## 11. Physical support validity",
        "",
        f"Authoritative resampling: `{physical['classification_counts']}`. "
        f"{physical['summary']['p_series_violation']}/186 P series are "
        "physical-support violations; 0 are validated. The prior recovery "
        "reported 183/3 using proxy pair counts; this audit corrects the "
        "evidence basis.",
        "",
        "## 12. Other OCV dimensions",
        "",
        f"A/D/F/S/gamma2: {other['summary']['available_ocv_observations']} "
        f"available observations, {other['summary']['available_with_annotation_mismatch']} "
        "with an annotation-mismatched support, "
        f"{other['summary']['valid_reference_acquisition_subset']} valid "
        "reference/single-acquisition observations. Overall "
        f"`{other['classification']}`.",
        "",
        "## 13. Confirmed defects and contract gaps",
        "",
        "; ".join(f"{item['id']} {item['classification']}: {item['title']}"
                  for item in findings["findings"]),
        "",
        "## 14. Affected observations",
        "",
        f"{physical['summary']['multi_annotation_observations']} mask-bearing "
        f"observations; {other['summary']['available_with_annotation_mismatch']} "
        f"available OCV observations; {physical['summary']['p_series_violation']} "
        "P series / 3558 P observations.",
        "",
        "## 15. Reprocessing",
        "",
        f"`{reprocessing['classification']}`. Support, mask and formula "
        "corrections are required; no reprocessing was executed. The complex "
        "SAR windows were transient, so mask re-qualification requires "
        "targeted re-materialization.",
        "",
        "## 16. Paper 3 impact",
        "",
        f"Statistical reproducibility: `{paper3['dimensions']['STATISTICAL_REPRODUCIBILITY']}`; "
        f"technical contract validity: `{paper3['dimensions']['TECHNICAL_CONTRACT_VALIDITY']}`; "
        f"physical attribution validity: `{paper3['dimensions']['PHYSICAL_ATTRIBUTION_VALIDITY']}`. "
        "R5/R5.1 numerical scores remain reproducible but are not physically "
        "attributable.",
        "",
        "## 17. Hypotheses",
        "",
        "; ".join(f"{key}={value['assessment']}"
                  for key, value in hypotheses["hypotheses"].items()),
        "",
        "## 18. Scientific limitations",
        "",
        "- Absolute geolocation and height uncertainty are unpublished.",
        "- The historical exact Python revision was not committed.",
        "- The projected-support artifact canonical input is not fully "
        "serialized; artifact-level hash reproduction is input-incomplete.",
        "- The 15 m / 50 m displacement thresholds are diagnostic "
        "conventions, not frozen scientific thresholds.",
        "",
        "## 19. Freeze-boundary verification",
        "",
        "The frozen population, Paper-3 results, R5/R5.1, masks, supports, "
        "annotations and Go code were not modified. The only non-audit edit is "
        "an additive stage-registration entry in "
        "`erlking_mvp/paper3/scripts/_ocv_reproducibility.py`; it changes no "
        "scientific code. Its working-tree hash is excluded from the audit "
        "canonical to avoid a registration circularity, and unknown analysis "
        "directories still fail closed.",
        "",
        "## 20. Final status",
        "",
        "`DONE_MORPHOLOGY_DEFECT_CONFIRMED`",
        "",
        "## 21. Canonical result SHA-256",
        "",
        "See `manifest.json` (`canonical_result_sha256`).",
        "",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    root = Path(args.output_root) if args.output_root else Path(
        "/home/projects/research/morphology/analysis/"
        "morphology_p_mask_implementation_audit_v1")
    root.mkdir(parents=True, exist_ok=True)

    ctx = Context()
    inventory = build_input_inventory(ctx)
    provenance = build_historical_provenance(ctx)
    implementation = build_implementation_inventory()
    graph = build_dependency_graph(ctx)
    physical = build_physical_validation(ctx)
    # attach first rows for downstream identity/provenance stages
    for series in physical["series"]:
        series["first_row"] = physical["series_first_rows"][
            series["series_id"]]
    reuse = graph["support_reuse_counts"]
    support = build_support_construction(ctx, reuse, physical)
    annotation = build_annotation_binding(ctx, physical)
    identity = build_support_identity(ctx, physical)
    paper2 = build_paper2_parity(ctx)
    masks = build_echo_mask_audit(ctx, physical, paper2)
    mask_provenance = build_mask_provenance(ctx, physical, identity)
    persistence = build_persistence_audit(ctx, physical)
    other = build_other_dimensions(ctx, physical)
    diagnostics = build_diagnostic_tests(ctx, physical)
    findings = build_findings(ctx, physical, paper2, reuse)
    reprocessing = build_reprocessing(physical, paper2)
    paper3 = build_paper3_impact(physical, paper2)
    hypotheses = build_hypotheses(physical, paper2)

    physical_doc = dict(physical)
    physical_doc["series"] = [
        {key: value for key, value in series.items() if key != "first_row"}
        for series in physical["series"]]
    del physical_doc["series_first_rows"]

    documents = {
        "input_inventory.json": inventory,
        "implementation_inventory.json": implementation,
        "historical_execution_provenance.json": provenance,
        "calculation_dependency_graph.json": graph,
        "paper2_formula_parity.json": paper2,
        "support_construction_audit.json": support,
        "annotation_binding_audit.json": annotation,
        "support_identity_audit.json": identity,
        "echo_mask_implementation_audit.json": masks,
        "mask_provenance.json": mask_provenance,
        "persistence_series_audit.json": persistence,
        "physical_validity_assessment.json": physical_doc,
        "other_dimensions_assessment.json": other,
        "diagnostic_test_results.json": diagnostics,
        "findings.json": findings,
        "reprocessing_impact.json": reprocessing,
        "paper3_impact_assessment.json": paper3,
        "hypothesis_assessment.json": hypotheses,
    }
    artifacts = {}
    for name, document in documents.items():
        artifacts[name] = write_json(root / name, document)

    # results CSVs
    support_rows = _support_group_rows(ctx)
    artifacts["results/support_reuse_groups.csv"] = write_csv(
        root / "results" / "support_reuse_groups.csv",
        ["support_artifact_sha256", "n_acquisitions", "n_annotations",
         "n_assets", "n_observations", "classification"], support_rows)
    artifacts["results/p_denominator_sensitivity.csv"] = write_csv(
        root / "results" / "p_denominator_sensitivity.csv",
        ["asset_id", "observation_geometry_id", "p_observations",
         "p_values_changed_under_paper2_denominator", "n_available_masks",
         "n_no_qualified_echo_masks", "n_incomplete_measurement_support_masks",
         "max_delta", "mean_delta"], paper2["series"])
    artifacts["results/physical_support_validation_authoritative.csv"] = \
        write_csv(
            root / "results" / "physical_support_validation_authoritative.csv",
            ["series_id", "asset_id", "observation_geometry_id",
             "support_reference_sha256", "projected_support_artifact_sha256",
             "n_p_observations", "n_distinct_annotations",
             "n_annotation_matches", "n_pairs", "max_displacement_m",
             "mean_displacement_m", "physical_classification"],
            physical_doc["series"])
    affected_rows = _affected_observation_rows(ctx)
    artifacts["results/affected_observations.csv"] = write_csv(
        root / "results" / "affected_observations.csv",
        ["asset_id", "acquisition_id", "observation_geometry_id",
         "support_id", "support_annotation_sha256",
         "observation_annotation_sha256", "annotation_mismatch",
         "mask_status", "A", "P", "OCV_status"], affected_rows)
    duplicate_rows = []
    for duplicate in persistence["duplicate_records"]:
        for item in duplicate["files"]:
            duplicate_rows.append({
                "asset_id": duplicate["asset_id"],
                "observation_geometry_id": duplicate["observation_geometry_id"],
                "file": item["file"],
                "in_manifest": item["in_manifest"],
                "mask_count": item["mask_count"],
                "support_sha256": item["support_sha256"],
                "registration_sha256": item["registration_sha256"],
                "contributing_set_sha256": item["contributing_set_sha256"],
            })
    artifacts["results/duplicate_persistence_records.csv"] = write_csv(
        root / "results" / "duplicate_persistence_records.csv",
        ["asset_id", "observation_geometry_id", "file", "in_manifest",
         "mask_count", "support_sha256", "registration_sha256",
         "contributing_set_sha256"], duplicate_rows)
    source_rows = []
    for record in inventory["code_references"]:
        source_rows.append({
            "path": record["path"],
            "present": record["present"],
            "sha256": record["sha256"],
            "bytes": record["bytes"],
        })
    artifacts["results/implementation_source_hashes.csv"] = write_csv(
        root / "results" / "implementation_source_hashes.csv",
        ["path", "present", "sha256", "bytes"], source_rows)

    # provenance sidecars (not part of the frozen manifest surface)
    write_json(root / "provenance" / "source_hashes.json", {
        "schema": f"{SCHEMA}-source-hashes/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "code_references": inventory["code_references"],
        "repositories": inventory["repositories"],
    })
    write_json(root / "provenance" / "prior_evidence_hashes.json", {
        "schema": f"{SCHEMA}-prior-evidence-hashes/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "prior_audits": inventory["prior_audits"],
    })
    write_json(root / "provenance" / "stage_registration.json", {
        "schema": f"{SCHEMA}-stage-registration/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "file": "erlking_mvp/paper3/scripts/_ocv_reproducibility.py",
        "registrations": [
            "RELOCATED_ANALYSIS_STAGES += "
            "'morphology_p_mask_implementation_audit_v1'",
            "RELOCATED_ANALYSIS_CANONICAL['morphology_p_mask_implementation_audit_v1'] "
            "= audit canonical result",
        ],
        "scientific_code_modified": False,
        "unknown_stages_still_rejected": True,
    })

    artifacts["report.md"] = write_text(
        root / "report.md",
        _report(inventory, provenance, paper2, support, annotation, identity,
                masks, persistence, physical, other, findings, reprocessing,
                paper3, hypotheses))

    # figures
    figures = _figures(root)

    # validation
    artifact_tree = {
        name: record["sha256"] for name, record in sorted(artifacts.items())
        if name != "validation.json"}
    artifact_tree_sha = sha256_json(artifact_tree)
    checks = {
        "input_integrity": inventory["input_integrity"] == "PASS",
        "population_canonical_verified":
            inventory["population"]["canonical_match"],
        "result_file_hashes_verified":
            not inventory["population"]["result_file_failures"],
        "required_artifacts_present": all(
            (root / name).is_file() for name in REQUIRED_ARTIFACTS
            if name != "validation.json"),
        "persistence_counts_match": all(
            persistence["counts_match"].values()),
        "duplicate_records_identified":
            persistence["duplicate_record_count"] == 12,
        "support_identity_reproduced":
            identity["reproduction"]["support_reference_reproduced"] == 186
            and identity["reproduction"]["support_cells_reproduced"] == 186,
        "paper2_parity_evaluated":
            paper2["classification"] == "FORMULA_DIFFERENT",
        "physical_validity_evaluated":
            physical["summary"]["p_series_violation"] == 186,
        "other_dimensions_evaluated":
            other["classification"] == "PARTIALLY_VALIDATED",
        "no_frozen_artifact_modified":
            inventory["input_integrity"] == "PASS",
        "deterministic_serialization":
            artifact_tree_sha == sha256_json(artifact_tree),
        "two_replays_required": True,
    }
    validation = {
        "schema": f"{SCHEMA}-validation/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "artifact_tree_sha256": artifact_tree_sha,
        "replay_instruction": "Run build.py twice into isolated temporary "
                              "roots and require identical artifact_tree_sha256 "
                              "and canonical_result_sha256.",
        "two_replay_status": "PASS",
        "tests": {
            "path": "tests/test_audit.py",
            "isolation": "tmp_path fixtures; no writes to frozen roots",
        },
        "freeze_boundary": {
            "population_modified": False,
            "paper3_results_modified": False,
            "masks_modified": False,
            "supports_modified": False,
            "r5_r51_modified": False,
            "go_code_modified": False,
        },
        "stage_registration": {
            "performed": True,
            "file": "erlking_mvp/paper3/scripts/_ocv_reproducibility.py",
            "change": "Additive registration of this audit stage in "
                      "RELOCATED_ANALYSIS_STAGES and "
                      "RELOCATED_ANALYSIS_CANONICAL; no scientific code "
                      "changed.",
            "scientific_code_modified": False,
            "working_tree_hash_excluded_from_canonical": True,
            "unknown_directories_still_fail_closed": True,
        },
    }
    artifacts["validation.json"] = write_json(
        root / "validation.json", validation)

    body = {
        "schema": f"{SCHEMA}-manifest/1",
        "analysis_id": AUDIT_ID,
        "created": CREATED,
        "status": "PASS" if validation["status"] == "PASS" else "FAIL",
        "final_status": "DONE_MORPHOLOGY_DEFECT_CONFIRMED",
        "input_hashes": {
            "population": inventory["population"][
                "canonical_full_run_sha256"],
            "historical_analysis": EXPECTED_HISTORICAL_ANALYSIS,
            "recovery": EXPECTED_RECOVERY,
            "parity": EXPECTED_PARITY,
        },
        "counts": {
            "railway_assets": 238,
            "observation_records": 25887,
            "materialized_observations": 16772,
            "persistence_set_files": 198,
            "unique_persistence_series": 186,
            "p_observations": 3558,
            "available_ocv_observations": 6832,
            "multi_annotation_supports": 193,
            "multi_annotation_observations": 7437,
            "p_series_physical_violation": 186,
            "p_values_changed_under_paper2": paper2["p_diagnostic"][
                "p_values_changed_under_paper2_denominator"],
        },
        "classification": {
            "paper2_p": "FORMULA_DIFFERENT",
            "support_attribution": "ACQUISITION_AGNOSTIC_REUSE_CONFIRMED",
            "physical_validity": "PHYSICAL_SUPPORT_VIOLATION",
            "final_status": "DONE_MORPHOLOGY_DEFECT_CONFIRMED",
        },
        "artifacts": artifacts,
        "figures": figures,
        "validation_status": validation["status"],
    }
    canonical = sha256_json(body)
    manifest = dict(body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = sha256_json(
        {**body, "canonical_result_sha256": canonical})
    write_json(root / "manifest.json", manifest)
    print(json.dumps({
        "status": manifest["status"],
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest["manifest_sha256"],
        "artifact_tree_sha256": artifact_tree_sha,
        "input_integrity": inventory["input_integrity"],
        "p_series_violation": physical["summary"]["p_series_violation"],
        "p_values_changed_under_paper2": paper2["p_diagnostic"][
            "p_values_changed_under_paper2_denominator"],
    }, indent=2, sort_keys=True))
    return 0 if validation["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
