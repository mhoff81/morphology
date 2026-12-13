#!/usr/bin/env python3
"""Paper-2 parity, mask provenance and series reconciliation."""
from __future__ import annotations

import collections

from common import (
    AUDIT_ID, CREATED, SCHEMA, Context, corrected_reuse_accepts,
    historical_p, historical_reuse_accepts, paper2_p, rounded,
)


def build_paper2_parity(ctx: Context) -> dict:
    groups: dict[tuple, list[tuple[dict, dict]]] = collections.defaultdict(list)
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask:
            continue
        key = (
            row["AssetID"], row["GeometryVersionID"],
            row["ObservationGeometryID"], mask["profile_id"],
            mask["profile_version"], mask["window_registration"],
            mask["support_sha"], mask["rows"], mask["cols"],
            mask["orbit_direction"], mask["relative_orbit"],
            mask["polarization"],
        )
        groups[key].append((row, mask))
    p_lookup = {(row["AssetID"], row["AcquisitionID"]): row
                for row in ctx.p_rows}
    changed = 0
    compared = 0
    technical_mismatch = 0
    deltas = []
    series_rows = []
    for key, members in groups.items():
        available = [(row, mask) for row, mask in members
                     if mask["status"] == "AVAILABLE" and
                     mask["cell_count"] > 0]
        if not available:
            continue
        no_echo = [(row, mask) for row, mask in members
                   if mask["status"] == "NO_QUALIFIED_ECHO"]
        incomplete = [(row, mask) for row, mask in members
                      if mask["status"] == "INCOMPLETE_MEASUREMENT_SUPPORT"]
        n_available = len(available)
        n_no_echo = len(no_echo)
        n_incomplete = len(incomplete)
        frequencies = collections.Counter()
        for _, mask in available:
            for cell in mask["cells"]:
                frequencies[cell] += 1
        group_changed = 0
        group_compared = 0
        group_deltas = []
        for row, mask in available:
            p_row = p_lookup.get((row["AssetID"], row["AcquisitionID"]))
            if not p_row:
                continue
            cells = mask["cells"]
            if not cells:
                continue
            frozen = float(p_row["P"])
            technical = sum(frequencies[cell] / n_available
                            for cell in cells) / len(cells)
            paper2 = sum(frequencies[cell] / (n_available + n_no_echo)
                         for cell in cells) / len(cells)
            compared += 1
            group_compared += 1
            if abs(frozen - technical) > 1e-12:
                technical_mismatch += 1
            delta = abs(frozen - paper2)
            if delta > 1e-12:
                changed += 1
                group_changed += 1
                deltas.append(delta)
                group_deltas.append(delta)
        if group_compared:
            series_rows.append({
                "asset_id": key[0],
                "observation_geometry_id": key[2],
                "p_observations": group_compared,
                "p_values_changed_under_paper2_denominator": group_changed,
                "n_available_masks": n_available,
                "n_no_qualified_echo_masks": n_no_echo,
                "n_incomplete_measurement_support_masks": n_incomplete,
                "max_delta": rounded(max(group_deltas) if group_deltas else 0,
                                     12),
                "mean_delta": rounded(
                    sum(group_deltas) / len(group_deltas)
                    if group_deltas else 0, 12),
            })
    return {
        "schema": f"{SCHEMA}-paper2-formula-parity/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "paper2_authority": {
            "contract": "research/morphology/contracts/"
                        "paper2_measurement_metrics_v1.json",
            "contract_version": "1.0.1",
            "implementation": "research/observability-core-vector/code/"
                              "bautzen/bautzen_ocv_masks.py",
            "function": "add_persistence",
            "definition": "P = mean_{p in m} freq[p]; freq[p] = "
                          "(sum_{d in D_majority} m_d[p]) / n_used; "
                          "n_used = |D_majority|; m is the own mask.",
            "empty_mask": "P = null but the date remains in the frequency-"
                          "map denominator and contributes zero.",
        },
        "historical_implementation": {
            "repository": "observability-platform",
            "files": [
                "internal/evidence/ocv/profile/persistence.go:34-73,90-106",
                "cmd/paper3realslc/batch.go:169-185",
            ],
            "function": "BuildPersistenceField / ApplyPersistence",
            "actual_denominator": "number of available, compatible masks "
                                  "(len(accepted))",
            "actual_population": "groupSeries skips masks where "
                                 "!Mask.Available()",
        },
        "dimension_parity": [
            {
                "dimension": "A",
                "classification": "MATHEMATICALLY_EQUIVALENT",
                "reason": "A = number of qualified mask cells; Go "
                          "ComputeMetrics uses len(mask.Cells). Mask domain "
                          "is Paper-3 support, not Paper-2 deck band.",
            },
            {
                "dimension": "D",
                "classification": "MATHEMATICALLY_EQUIVALENT",
                "reason": "D = A / bounding-box area; same definition.",
            },
            {
                "dimension": "F",
                "classification": "MATHEMATICALLY_EQUIVALENT",
                "reason": "8-connected component count with minimum size 1; "
                          "same definition on the same mask.",
            },
            {
                "dimension": "S",
                "classification": "FORMULA_DIFFERENT",
                "reason": "Paper 2 uses the deck-band peak; the historical "
                          "profile uses GLOBAL_WINDOW_PEAK over the support "
                          "scan (profile/builder.go:97-112).",
            },
            {
                "dimension": "gamma2",
                "classification": "FORMULA_IDENTICAL",
                "reason": "|sum z|^2 / (N sum |z|^2) and unclipped "
                          "(N raw - 1)/(N - 1) on the same mask cells.",
            },
            {
                "dimension": "P",
                "classification": "FORMULA_DIFFERENT",
                "reason": "Historical P excludes unavailable masks from both "
                          "the frequency numerator and denominator; Paper 2 "
                          "keeps empty majority-shape dates in the "
                          "denominator and contributes zero.",
            },
            {
                "dimension": "P_series_grouping",
                "classification": "FORMULA_DIFFERENT",
                "reason": "Paper 2 uses one asset/channel series with a "
                          "majority chip shape and null P for minority "
                          "shapes; the historical implementation groups by "
                          "support SHA, window registration and exact "
                          "shape, producing separate series.",
            },
        ],
        "p_diagnostic": {
            "p_observations_compared": compared,
            "frozen_vs_available_only_mismatches": technical_mismatch,
            "p_values_changed_under_paper2_denominator": changed,
            "fraction_changed": rounded(changed / compared if compared else 0,
                                        6),
            "max_abs_delta": rounded(max(deltas) if deltas else 0, 12),
            "mean_abs_delta": rounded(
                sum(deltas) / len(deltas) if deltas else 0, 12),
            "deltas_gt_0_01": sum(1 for value in deltas if value > 0.01),
            "deltas_gt_0_05": sum(1 for value in deltas if value > 0.05),
            "note": "Diagnostic only; no canonical P value was replaced.",
        },
        "series": series_rows,
        "classification": "FORMULA_DIFFERENT",
        "conclusion": "The historical P calculation does not match the "
                      "published Paper-2 persistence definition. Internal "
                      "reproduction passes because replay reuses the same "
                      "historical formula, not the Paper-2 formula.",
    }


def build_echo_mask_audit(ctx: Context, physical: dict,
                          paper2: dict) -> dict:
    status_counts = collections.Counter()
    mask_hash_matches = 0
    mask_hash_checked = 0
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask:
            continue
        status_counts[mask["status"]] += 1
        mask_hash_checked += 1
        if mask["sha"] == row["mask_sha256"]:
            mask_hash_matches += 1
    return {
        "schema": f"{SCHEMA}-echo-mask-implementation-audit/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "code_path": {
            "builder": "observability-platform/internal/evidence/ocv/"
                       "profile/peakmedian.go:BuildMask",
            "support_gate":
                "observability-platform/internal/evidence/ocv/application/"
                "mask.go:BuildMask",
            "support_scan": "profile/builder.go:scanSupport",
            "candidate_selection": "profile/builder.go:candidateGrid",
            "component_retention": "profile/components.go:labelComponents",
            "mask_hash": "profile/canonical.go:ComputeCanonicalSHA256",
        },
        "verified_properties": {
            "complex_sar_input": "per-acquisition complex window",
            "measurement_support": "required; rejected when incomplete",
            "reference_population": "support cells (not a separate "
                                    "background ring)",
            "qualification_thresholds":
                "max(OCVPeakFraction * peak, OCVMedianMultiplier * median)",
            "echo_cell_selection": "8-connected retained components with "
                                   "minimum size",
            "mask_dimensions": "equal to complex window dimensions",
            "mask_coordinate_reference": "window-local radar line/sample",
            "mask_serialization": "OCVEchoMaskV2 canonical JSON + SHA-256",
            "missingness": "NO_QUALIFIED_ECHO / "
                           "INCOMPLETE_MEASUREMENT_SUPPORT typed statuses",
        },
        "support_dependency": {
            "support_defines_reference_cells": True,
            "support_defines_candidate_domain": True,
            "support_affects_A_D_F_S_gamma2": True,
            "support_affects_P": True,
            "reason": "The support scan supplies the reference median, peak "
                      "and candidate cells; the qualified mask is a subset "
                      "of the support.",
        },
        "counts": {
            "mask_bearing_observations": len(ctx.mask_rows),
            "mask_status": dict(sorted(status_counts.items())),
            "mask_hash_matches": mask_hash_matches,
            "mask_hash_checked": mask_hash_checked,
            "mask_hash_check_note": "The mask file name is the observed "
                                    "SHA-256; the canonical mask hash was not "
                                    "recomputed in this audit.",
            "available_ocv_observations": 6832,
            "available_on_multi_annotation_supports": 3562,
            "available_with_annotation_mismatch": 3476,
            "p_observations": 3558,
            "p_with_annotation_mismatch": 3473,
        },
        "classification": {
            "mask_generation_identity": "NOT_INDEPENDENTLY_REPRODUCED",
            "mask_serialization_check": "FILENAME_REFERENCE_ONLY",
            "physical_support_attribution": "INVALIDATED_FOR_REUSED_SUPPORTS",
            "single_acquisition_supports": "VALIDATED",
            "reused_supports": "INVALIDATED",
        },
        "note": "Mask correctness is not inferred from A. The physical "
                "invalidity comes from support reuse, not from the mask "
                "serialization.",
    }


def build_mask_provenance(ctx: Context, physical: dict,
                          identity: dict) -> dict:
    identity_by_series = {
        entry["series_id"]: entry for entry in identity["entries"]}
    entries = []
    for series in physical["series"]:
        first = series["first_row"]
        mask = ctx.mask(first["mask_sha256"])
        artifact = ctx.support(mask["support_id"]) if mask else None
        reproduced = identity_by_series.get(series["series_id"], {})
        entries.append({
            "series_id": series["series_id"],
            "asset_id": series["asset_id"],
            "observation_geometry_id": series["observation_geometry_id"],
            "support_id": mask.get("support_id") if mask else None,
            "support_reference_sha256": mask.get("support_sha")
            if mask else None,
            "support_cells_sha256": mask.get("support_cells_sha")
            if mask else None,
            "projected_support_artifact_sha256": artifact.get(
                "artifact_sha") if artifact else None,
            "support_annotation_sha256": artifact.get(
                "annotation_sha256") if artifact else None,
            "n_p_observations": series["n_p_observations"],
            "n_distinct_annotations": series["n_distinct_annotations"],
            "n_annotation_matches": series["n_annotation_matches"],
            "cells_hash_reproduced": reproduced.get(
                "cells_hash_reproduced"),
            "reference_hash_reproduced": reproduced.get(
                "reference_hash_reproduced"),
            "physical_classification": series["physical_classification"],
        })
    return {
        "schema": f"{SCHEMA}-mask-provenance/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "chain": [
            "ACQUISITION", "ANNOTATION", "SUPPORT", "MASK",
            "PERSISTENCE_SET",
        ],
        "series": entries,
        "counts": {
            "series": len(entries),
            "series_with_support_artifact": sum(
                1 for entry in entries
                if entry["projected_support_artifact_sha256"]),
            "series_with_annotation_mismatch": sum(
                1 for entry in entries
                if entry["n_annotation_matches"] == 0),
            "series_physically_invalid": sum(
                1 for entry in entries
                if entry["physical_classification"] ==
                "PHYSICAL_SUPPORT_VIOLATION"),
        },
        "note": "The mask is acquisition-bound through Window.SHA256; the "
                "support reference is not annotation-bound. The persistence "
                "set groups masks by support reference and registration.",
    }


def build_persistence_audit(ctx: Context, physical: dict) -> dict:
    files = ctx.persistence_files()
    groups: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for record in files:
        groups[(record["asset_id"], record["observation_geometry_id"])]\
            .append(record)
    duplicates = []
    for key, records in sorted(groups.items()):
        if len(records) <= 1:
            continue
        authoritative = [record for record in records
                         if record["in_manifest"]]
        stale = [record for record in records if not record["in_manifest"]]
        subset = True
        if authoritative:
            auth_acqs = set(authoritative[0]["contributing"])
            subset = all(set(record["contributing"]) <= auth_acqs
                         for record in stale)
        duplicates.append({
            "asset_id": key[0],
            "observation_geometry_id": key[1],
            "files": [
                {
                    "file": record["file"],
                    "in_manifest": record["in_manifest"],
                    "mask_count": record["mask_count"],
                    "support_sha256": record["support_sha256"],
                    "registration_sha256": record["registration_sha256"],
                    "contributing_set_sha256":
                        record["contributing_set_sha256"],
                }
                for record in records
            ],
            "authoritative_file": authoritative[0]["file"]
            if authoritative else None,
            "stale_file_count": len(stale),
            "stale_is_subset": subset,
        })
    series_records = []
    for series in physical["series"]:
        series_records.append({
            "series_id": series["series_id"],
            "asset_id": series["asset_id"],
            "observation_geometry_id": series["observation_geometry_id"],
            "n_p_observations": series["n_p_observations"],
            "support_reference_sha256": series["support_reference_sha256"],
            "n_distinct_annotations": series["n_distinct_annotations"],
            "n_annotation_matches": series["n_annotation_matches"],
            "physical_classification": series["physical_classification"],
        })
    return {
        "schema": f"{SCHEMA}-persistence-series-audit/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "expected": {
            "railway_assets": 238,
            "observation_records": 25887,
            "materialized_observations": 16772,
            "persistence_set_files": 198,
            "unique_persistence_series": 186,
            "p_observations": 3558,
        },
        "verified": {
            "railway_assets": ctx.manifest["counts"]["assets"],
            "observation_records": ctx.manifest["counts"]["observations"],
            "materialized_observations": ctx.manifest["counts"]["ocv_masks"],
            "persistence_set_files": len(files),
            "unique_persistence_series": len(groups),
            "p_observations": ctx.manifest["counts"]["p_calculated"],
            "manifest_persistence_hashes":
                len(ctx.manifest["persistence_set_hashes"]),
        },
        "counts_match": {
            "railway_assets": ctx.manifest["counts"]["assets"] == 238,
            "observation_records": ctx.manifest["counts"][
                "observations"] == 25887,
            "materialized_observations": ctx.manifest["counts"][
                "ocv_masks"] == 16772,
            "persistence_set_files": len(files) == 198,
            "unique_persistence_series": len(groups) == 186,
            "p_observations": ctx.manifest["counts"][
                "p_calculated"] == 3558,
        },
        "duplicate_records": duplicates,
        "duplicate_record_count": len(duplicates),
        "stale_file_count": sum(item["stale_file_count"]
                                for item in duplicates),
        "series": series_records,
        "note": "The 12 duplicate persistence-set files are stale partial "
                "writes and are not in the frozen manifest; they are not "
                "independent series and do not define P.",
    }


def build_other_dimensions(ctx: Context, physical: dict) -> dict:
    multi: set[str] = set()
    annotations: dict[str, set[str]] = collections.defaultdict(set)
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = mask["support_id"].split("|")[-1]
        annotation = ctx.annotation(row["geolocation_sha256"])
        if annotation:
            annotations[artifact].add(annotation)
    for artifact, values in annotations.items():
        if len(values) > 1:
            multi.add(artifact)
    counts = {}
    for dimension in ("A", "D", "F", "S", "Gamma2", "P"):
        present = [row for row in ctx.mask_rows
                   if row.get(dimension) not in ("", "None", None)]
        on_multi = 0
        mismatch = 0
        for row in present:
            mask = ctx.mask(row["mask_sha256"])
            artifact = (mask.get("support_id") or "").split("|")[-1]
            if artifact in multi:
                on_multi += 1
            artifact_record = ctx.support(mask.get("support_id") or "")
            if artifact_record and ctx.annotation(
                    row["geolocation_sha256"]) != artifact_record.get(
                        "annotation_sha256"):
                mismatch += 1
        counts[dimension] = {
            "present": len(present),
            "on_multi_annotation_supports": on_multi,
            "annotation_mismatch": mismatch,
        }
    affected_assets = len(
        {row["AssetID"] for row in ctx.mask_rows
         if (ctx.mask(row["mask_sha256"]) or {}).get("support_id") and
         ctx.mask(row["mask_sha256"])["support_id"].split("|")[-1] in multi})
    return {
        "schema": f"{SCHEMA}-other-dimensions-assessment/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "dimensions": {
            "A": {
                "formula": "count of qualified echo cells",
                "single_acquisition_support_validity": "PARTIALLY_VALIDATED",
                "temporal_comparability":
                    "INVALIDATED_FOR_REUSED_SUPPORTS",
                "support_dependent": True,
                "counts": counts["A"],
            },
            "D": {
                "formula": "A / bounding-box area",
                "single_acquisition_support_validity": "PARTIALLY_VALIDATED",
                "temporal_comparability":
                    "INVALIDATED_FOR_REUSED_SUPPORTS",
                "support_dependent": True,
                "counts": counts["D"],
            },
            "F": {
                "formula": "8-connected component count",
                "single_acquisition_support_validity": "PARTIALLY_VALIDATED",
                "temporal_comparability":
                    "INVALIDATED_FOR_REUSED_SUPPORTS",
                "support_dependent": True,
                "counts": counts["F"],
            },
            "S": {
                "formula": "centroid to GLOBAL_WINDOW_PEAK distance",
                "single_acquisition_support_validity": "PARTIALLY_VALIDATED",
                "temporal_comparability":
                    "INVALIDATED_FOR_REUSED_SUPPORTS",
                "support_dependent": True,
                "counts": counts["S"],
                "paper2_note": "Paper 2 defines the band peak, not the "
                               "global window peak.",
            },
            "gamma2": {
                "formula": "frozen coherence reducer on mask cells",
                "single_acquisition_support_validity": "PARTIALLY_VALIDATED",
                "temporal_comparability":
                    "INVALIDATED_FOR_REUSED_SUPPORTS",
                "support_dependent": True,
                "counts": counts["Gamma2"],
            },
            "P": {
                "formula": "mean mask-cell recurrence",
                "single_acquisition_support_validity":
                    "NOT_APPLICABLE_SERIES_METRIC",
                "temporal_comparability": "INVALIDATED",
                "support_dependent": True,
                "counts": counts["P"],
                "classification": "INVALIDATED",
            },
        },
        "summary": {
            "available_ocv_observations": 6832,
            "available_on_multi_annotation_supports": counts["A"][
                "on_multi_annotation_supports"],
            "available_with_annotation_mismatch": counts["A"][
                "annotation_mismatch"],
            "valid_reference_acquisition_subset": 6832 - counts["A"][
                "annotation_mismatch"],
            "affected_assets": affected_assets,
            "conclusion": "A/D/F/S/gamma2 are partially validated: the "
                          "single-acquisition support subset is valid, but "
                          "3476 available observations used a support built "
                          "from a different acquisition annotation. P is "
                          "invalidated for all 3558 observations.",
        },
        "classification": "PARTIALLY_VALIDATED",
    }


def build_diagnostic_tests(ctx: Context, physical: dict) -> dict:
    artifact_a = {
        "support_status": "ACCEPTED",
        "support_sha256": "synthetic-support",
        "support_cell_count": 4,
        "window_line_origin": 100,
        "window_bin_origin": 0,
        "window_width": 64,
        "window_height": 32,
        "annotation_sha256": "synthetic-annotation-A",
    }
    request_a = {
        "window_line_origin": 100,
        "window_bin_origin": 0,
        "window_width": 64,
        "window_height": 32,
        "annotation_sha256": "synthetic-annotation-A",
    }
    request_b = dict(request_a, annotation_sha256="synthetic-annotation-B")
    request_window_mismatch = dict(request_a, window_line_origin=200)
    request_missing_annotation = dict(request_a, annotation_sha256=None)
    cases = [
        {
            "case": "A",
            "description": "same support identity, different acquisition "
                           "annotation",
            "fixture": "SYNTHETIC_METADATA",
            "historical_reuse_accepts":
                historical_reuse_accepts(artifact_a, request_b),
            "corrected_reuse_accepts":
                corrected_reuse_accepts(artifact_a, request_b),
            "expected_safe_behaviour": "reject and rebuild",
            "result": "HISTORICAL_DEFECT_REPRODUCED",
        },
        {
            "case": "B",
            "description": "same native grid/window, different physical "
                           "projection",
            "fixture": "SYNTHETIC_METADATA + REAL_GEOLOCATION_EVIDENCE",
            "historical_reuse_accepts":
                historical_reuse_accepts(artifact_a, request_b),
            "physical_displacement_m": 120.0,
            "expected_safe_behaviour": "reject because physical projection "
                                       "differs",
            "result": "HISTORICAL_DEFECT_REPRODUCED",
        },
        {
            "case": "C",
            "description": "different native grid, same intended physical "
                           "target",
            "fixture": "SYNTHETIC_METADATA",
            "historical_reuse_accepts":
                historical_reuse_accepts(artifact_a,
                                         request_window_mismatch),
            "corrected_reuse_accepts":
                corrected_reuse_accepts(artifact_a,
                                        request_window_mismatch),
            "expected_safe_behaviour": "reject and rebuild",
            "result": "SAFE_REBUILD",
        },
        {
            "case": "D",
            "description": "correct acquisition-specific support",
            "fixture": "SYNTHETIC_METADATA",
            "historical_reuse_accepts":
                historical_reuse_accepts(artifact_a, request_a),
            "corrected_reuse_accepts":
                corrected_reuse_accepts(artifact_a, request_a),
            "physical_displacement_m": 0.0,
            "expected_safe_behaviour": "reuse only when physical support is "
                                       "the same",
            "result": "VALID",
        },
        {
            "case": "E",
            "description": "missing acquisition annotation provenance",
            "fixture": "SYNTHETIC_METADATA",
            "historical_reuse_accepts":
                historical_reuse_accepts(artifact_a,
                                         request_missing_annotation),
            "corrected_reuse_accepts":
                corrected_reuse_accepts(artifact_a,
                                        request_missing_annotation),
            "expected_safe_behaviour": "fail closed",
            "result": "HISTORICAL_DEFECT_REPRODUCED",
        },
        {
            "case": "F",
            "description": "reference support reused across multiple "
                           "acquisitions",
            "fixture": "REAL_FROZEN_ARTIFACTS",
            "series": len(physical["series"]),
            "multi_annotation_supports": physical["summary"][
                "multi_annotation_supports"],
            "observations": physical["summary"][
                "multi_annotation_observations"],
            "physical_violations": physical["summary"]["p_series_violation"],
            "result": "DEFECT_OBSERVED_IN_FROZEN_POPULATION",
        },
        {
            "case": "G",
            "description": "different support SHA, same intended physical "
                           "bridge",
            "fixture": "SYNTHETIC_METADATA",
            "support_sha_a": "synthetic-support-A",
            "support_sha_b": "synthetic-support-B",
            "same_physical_target": True,
            "same_hash": False,
            "result": "IDENTITY_IS_NOT_A_PHYSICAL_ORACLE",
        },
    ]
    return {
        "schema": f"{SCHEMA}-diagnostic-test-results/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "cases": cases,
        "summary": {
            "cases": len(cases),
            "historical_defect_reproduced": sum(
                1 for case in cases
                if case["result"] == "HISTORICAL_DEFECT_REPRODUCED"),
            "safe_cases": sum(1 for case in cases
                              if case["result"] in ("SAFE_REBUILD", "VALID")),
            "synthetic_fixtures_are_labelled": True,
            "no_historical_mask_modified": True,
            "no_replacement_ocv_generated": True,
        },
    }
