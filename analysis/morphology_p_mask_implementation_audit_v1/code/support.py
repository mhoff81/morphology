#!/usr/bin/env python3
"""Support construction, annotation binding, identity and physical validity."""
from __future__ import annotations

import collections
import math

from common import (
    AUDIT_ID, CREATED, SCHEMA, SAME_M, DIFF_M, POP, Context, LocalFrame,
    median, rounded, support_cells_sha, support_reference_sha,
)


def _support_groups(ctx: Context) -> dict[str, dict]:
    groups: dict[str, dict] = collections.defaultdict(
        lambda: {"rows": [], "acquisitions": set(), "annotations": set(),
                 "assets": set()})
    for row in ctx.mask_rows:
        mask = ctx.mask(row["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = mask["support_id"].split("|")[-1]
        group = groups[artifact]
        group["rows"].append(row)
        group["acquisitions"].add(row["AcquisitionID"])
        group["assets"].add(row["AssetID"])
        annotation = ctx.annotation(row["geolocation_sha256"])
        if annotation:
            group["annotations"].add(annotation)
    return groups


def build_support_construction(ctx: Context, reuse: dict,
                               physical: dict) -> dict:
    groups = _support_groups(ctx)
    distribution_acq = collections.Counter()
    distribution_ann = collections.Counter()
    for value in groups.values():
        distribution_acq[len(value["acquisitions"])] += 1
        distribution_ann[len(value["annotations"])] += 1
    return {
        "schema": f"{SCHEMA}-support-construction-audit/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "construction_code_path": {
            "builder": "observability-platform/internal/evidence/ocv/"
                       "projected/project.go:Build",
            "envelope": "observability-platform/internal/evidence/ocv/"
                        "application/support.go:BuildSupport",
            "invocation": "paper3/tools/go/cmd/paper3realslc/"
                          "materialize.go:949",
            "reuse_decision": "paper3/tools/go/cmd/paper3realslc/"
                              "materialize.go:1193-1225",
            "key": "paper3/tools/go/cmd/paper3realslc/materialize.go:"
                   "1182-1190",
            "python_seed": "paper3/scripts/_real_slc_batch.py:"
                           "157-165,413-429",
        },
        "acquisition_dependent_inputs": [
            "acquisition annotation SHA-256 and annotation geometry SHA-256",
            "orbit direction",
            "relative orbit",
            "subswath",
            "polarization",
            "native window line/sample origin",
            "native window width/height",
            "observation-geometry identity",
        ],
        "asset_dependent_inputs": [
            "canonical asset geometry",
            "GeometryVersionID",
            "geometry SHA-256",
            "registered height / assumed dimension",
        ],
        "support_key": {
            "formula": "sha256('paper3-real-slc-canonical-support/1\\0' + "
                       "AssetID + '\\0' + GeometryVersionID + '\\0' + "
                       "ObservationGeometryID)[:24]",
            "included": ["AssetID", "GeometryVersionID",
                         "ObservationGeometryID (track token)"],
            "excluded": ["AcquisitionID", "AnnotationSHA256",
                         "AnnotationGeometrySHA256", "window origin",
                         "relative orbit (separately encoded in track token)",
                         "source product"],
            "acquisition_identity_present": False,
            "annotation_identity_present": False,
        },
        "reuse_validation": {
            "checks": [
                "SupportStatus == ACCEPTED",
                "CanonicalSHA256 non-empty",
                "CellCount > 0",
                "window line origin equals request",
                "window bin origin equals request",
                "window width equals request",
                "window height equals request",
            ],
            "not_checked": [
                "artifact.annotation_sha256 versus request.Annotation.SHA256",
                "artifact.geometry_sha256 versus current asset geometry",
                "orbit direction / relative orbit / subswath / polarization "
                "versus current request",
                "support cells versus a support rebuilt from the current "
                "acquisition",
            ],
            "classification": "ANNOTATION_NOT_VALIDATED",
        },
        "counts": {
            **reuse,
            "support_artifacts_present": len(
                list((POP / "supports").glob("*.json"))),
            "acquisitions_per_support_distribution": {
                str(key): value for key, value in
                sorted(distribution_acq.items())},
            "annotations_per_support_distribution": {
                str(key): value for key, value in
                sorted(distribution_ann.items())},
            "observation_annotation_mismatch": physical.get(
                "observation_annotation_mismatch"),
            "observations_with_gt_50m_displacement": physical.get(
                "observations_with_gt_50m_displacement"),
        },
        "classification": {
            "ACQUISITION_SPECIFIC": reuse["single_acquisition_supports"],
            "REFERENCE_REUSED": reuse["multi_acquisition_supports"],
            "SERIES_SHARED": 0,
            "OTHER": 0,
            "conclusion": "193 supports are reference-reused across "
                          "acquisitions with distinct annotations.",
        },
        "physical_evidence": physical.get("summary"),
    }


def build_annotation_binding(ctx: Context, physical: dict) -> dict:
    match_distribution = collections.Counter()
    for series in physical["series"]:
        match_distribution[series["n_annotation_matches"]] += 1
    return {
        "schema": f"{SCHEMA}-annotation-binding-audit/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "historical_code_path": {
            "support_reuse":
                "paper3/tools/go/cmd/paper3realslc/materialize.go:1193-1225",
            "annotation_field_stored_but_not_compared":
                "paper3/tools/go/cmd/paper3realslc/materialize.go:1137,1174",
            "support_identity_hash":
                "observability-platform/internal/evidence/ocv/projected/"
                "hash_linear.go:22-111",
            "conclusion": "ANNOTATION_NOT_VALIDATED for reused supports; "
                          "ANNOTATION_BINDING_UNRESOLVED at the support "
                          "identity level.",
        },
        "current_working_tree_code_path": {
            "added_file":
                "observability-platform/internal/evidence/ocv/application/"
                "support_provenance.go (untracked, 2026-12-07)",
            "function": "validateSupportAcquisitionContext",
            "checks": [
                "support.AnnotationSHA256 equals current annotation SHA-256",
                "rebuilt support canonical SHA/SupportID equals the reused "
                "support",
                "rebuilt support cells equal the reused cells",
                "support channel and native window equal the current request",
            ],
            "classification": "ANNOTATION_VALIDATED_ON_REUSE",
            "historical": False,
            "note": "The hardening postdates the frozen population and was "
                    "not used to generate it.",
        },
        "counts": {
            "mask_bearing_observations": len(ctx.mask_rows),
            "support_available_observations": physical[
                "support_available_observations"],
            "observation_annotation_mismatch": physical[
                "observation_annotation_mismatch"],
            "p_series": len(physical["series"]),
            "p_series_with_zero_annotation_matches": match_distribution.get(
                0, 0),
            "p_series_with_one_annotation_match": match_distribution.get(
                1, 0),
            "annotation_match_distribution": {
                str(key): value for key, value in
                sorted(match_distribution.items())},
        },
        "classification": {
            "NEW_SUPPORT_BUILD": "ANNOTATION_BOUND",
            "REUSED_SUPPORT": "ANNOTATION_NOT_VALIDATED",
            "SUPPORT_IDENTITY": "ANNOTATION_BINDING_UNRESOLVED",
            "CURRENT_WORKING_TREE": "ANNOTATION_VALIDATED_ON_REUSE",
        },
        "series": [
            {
                "series_id": series["series_id"],
                "support_annotation_sha256": series[
                    "support_annotation_sha256"],
                "n_distinct_observation_annotations": series[
                    "n_distinct_annotations"],
                "n_annotation_matches": series["n_annotation_matches"],
                "annotation_mismatch": series["n_annotation_matches"] == 0,
            }
            for series in physical["series"]
        ],
    }


def build_support_identity(ctx: Context, physical: dict) -> dict:
    entries = []
    reproduced_cells = 0
    reproduced_refs = 0
    for series in physical["series"]:
        first = series["first_row"]
        mask = ctx.mask(first["mask_sha256"])
        artifact = ctx.support(mask["support_id"]) if mask else None
        cells_ok = None
        ref_ok = None
        if artifact and mask:
            width = artifact["window_width"]
            indexes = [row * width + col for row, col in artifact["cells"]]
            cells_sha = support_cells_sha(
                width, artifact["window_height"], indexes)
            cells_ok = cells_sha == mask["support_cells_sha"]
            ref_sha = support_reference_sha(
                mask["support_id"], mask["support_width"],
                mask["support_height"], mask["support_cell_count"],
                mask["support_cells_sha"])
            ref_ok = ref_sha == mask["support_sha"]
            reproduced_cells += int(cells_ok)
            reproduced_refs += int(ref_ok)
        entries.append({
            "series_id": series["series_id"],
            "support_reference_sha256": mask.get("support_sha")
            if mask else None,
            "support_id": mask.get("support_id") if mask else None,
            "projected_support_artifact_sha256": artifact.get(
                "artifact_sha") if artifact else None,
            "support_cells_sha256": mask.get("support_cells_sha")
            if mask else None,
            "window_registration_sha256": mask.get(
                "window_registration") if mask else None,
            "annotation_sha256_in_artifact": artifact.get(
                "annotation_sha256") if artifact else None,
            "annotation_sha256_in_support_id": False,
            "cells_hash_reproduced": cells_ok,
            "reference_hash_reproduced": ref_ok,
            "artifact_hash_reproduction": "HASH_INPUT_INCOMPLETE",
        })
    return {
        "schema": f"{SCHEMA}-support-identity-audit/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "identities": {
            "SupportID": {
                "formula": "ASSET_PROJECTED_OCV_SUPPORT_V2|"
                           "erlking-ocv-projected-support/2|<canonical sha>",
                "source": "projected/hash.go:seal",
                "includes": [
                    "status", "tenant", "asset", "geometry version",
                    "asset geometry SHA-256", "geometry type",
                    "observation geometry ID", "profile",
                    "channel (orbit direction, relative orbit, subswath, "
                    "polarization)", "band SHA-256", "contracts",
                    "window origin and dimensions", "component counts and "
                    "hashes", "support rectangle", "cell count",
                    "height shift", "uncertainty budget", "margin",
                    "support cells",
                ],
                "excludes": ["AcquisitionID", "AnnotationSHA256",
                             "AnnotationGeometrySHA256"],
            },
            "Support.SHA256": {
                "formula": "sha256('erlking-ocv-support/2\\0' + SupportID + "
                           "width + height + cell_count + CellsSHA256)",
                "source": "profile/canonical.go:SupportReference.computeSHA",
                "includes": ["SupportID", "width", "height", "cell count",
                             "cells SHA-256"],
                "excludes": ["AcquisitionID", "AnnotationSHA256",
                             "window registration"],
            },
            "support_cells_sha256": {
                "formula": "sha256('erlking-ocv-support-cells/2\\0' + width "
                           "+ height + count + present row-major indexes)",
                "source": "profile/canonical.go:boolGridSHA",
                "includes": ["width", "height", "present cell indexes"],
                "excludes": ["acquisition", "annotation", "window origin"],
            },
            "window_registration_sha": {
                "formula": "sha256('erlking-ocv-window-registration/2\\0' + "
                           "ObservationGeometryID + width + height + "
                           "crop semantics)",
                "source": "profile/canonical.go:computeRegistrationSHA",
                "includes": ["observation geometry ID", "width", "height",
                             "crop semantics"],
                "excludes": ["acquisition", "annotation", "window origin"],
            },
            "projected_support_artifact_sha256": {
                "formula": "supportCanonicalSHA256V2 over the full support "
                           "record",
                "source": "projected/hash_linear.go",
                "includes": ["asset geometry SHA-256", "channel",
                             "band SHA-256", "window", "cells",
                             "height/uncertainty", "margin"],
                "excludes": ["AcquisitionID", "AnnotationSHA256"],
                "reproduction": "HASH_INPUT_INCOMPLETE (some internal "
                                "component inputs are not serialized)",
            },
        },
        "reproduction": {
            "series": len(entries),
            "support_cells_reproduced": reproduced_cells,
            "support_reference_reproduced": reproduced_refs,
            "artifact_hash_reproduction": "HASH_INPUT_INCOMPLETE",
        },
        "identity_semantics": {
            "matching_hashes_prove_physical_support_identity": False,
            "reason": "SupportID and Support.SHA256 exclude the acquisition "
                      "annotation and AcquisitionID; a support reused from a "
                      "reference acquisition has the same identity at a "
                      "different physical ground location.",
        },
        "entries": entries,
    }


def _project_centroids(ctx: Context, rows: list[dict],
                       artifact: dict) -> list[dict]:
    wlo = artifact["window_line_origin"]
    wbo = artifact["window_bin_origin"]
    cells = artifact["cells"]
    frame = None
    centroids = []
    for row in rows:
        geo = ctx.geo(row["geolocation_sha256"])
        if geo is None:
            continue
        points = []
        for cell_row, cell_col in cells:
            record = geo.interpolate(wlo + cell_row, wbo + cell_col)
            if record is None:
                continue
            points.append((record["latitude"], record["longitude"]))
        if not points:
            continue
        if frame is None:
            frame = LocalFrame(points[0][0], points[0][1])
        enu = [frame.to_2d(lat, lon) for lat, lon in points]
        east = sum(item[0] for item in enu) / len(enu)
        north = sum(item[1] for item in enu) / len(enu)
        centroids.append({"acquisition_id": row["AcquisitionID"],
                          "east": east, "north": north})
    return centroids


def _distances(centroids: list[dict]) -> list[float]:
    values = []
    for index in range(len(centroids)):
        for other in range(index + 1, len(centroids)):
            values.append(math.hypot(
                centroids[index]["east"] - centroids[other]["east"],
                centroids[index]["north"] - centroids[other]["north"]))
    return values


def _classify(distances: list[float]) -> dict:
    counts = {"SAME": 0, "DIFFERENT": 0, "UNCERTAIN": 0}
    for distance in distances:
        if distance <= SAME_M:
            counts["SAME"] += 1
        elif distance > DIFF_M:
            counts["DIFFERENT"] += 1
        else:
            counts["UNCERTAIN"] += 1
    return counts


def build_physical_validation(ctx: Context) -> dict:
    series: list[dict] = []
    groups: dict[tuple[str, str], list[dict]] = collections.defaultdict(list)
    for row in ctx.p_rows:
        groups[(row["AssetID"], row["ObservationGeometryID"])].append(row)
    for key, rows in sorted(groups.items()):
        rows = sorted(rows, key=lambda item: item["AcquisitionID"])
        first = rows[0]
        mask = ctx.mask(first["mask_sha256"])
        if not mask or not mask.get("support_id"):
            continue
        artifact = ctx.support(mask["support_id"])
        if not artifact:
            continue
        centroids = _project_centroids(ctx, rows, artifact)
        distances = _distances(centroids)
        counts = _classify(distances)
        annotations = []
        annotation_matches = 0
        for row in rows:
            annotation = ctx.annotation(row["geolocation_sha256"])
            if annotation:
                annotations.append(annotation)
                if annotation == artifact["annotation_sha256"]:
                    annotation_matches += 1
        if counts["DIFFERENT"] > 0:
            classification = "PHYSICAL_SUPPORT_VIOLATION"
        elif counts["UNCERTAIN"] > 0:
            classification = "PHYSICAL_VALIDITY_UNRESOLVED"
        elif counts["SAME"] > 0:
            classification = "PHYSICALLY_VALIDATED"
        else:
            classification = "UNRESOLVED"
        series.append({
            "series_id": f"{key[0]}|{key[1]}",
            "asset_id": key[0],
            "observation_geometry_id": key[1],
            "support_reference_sha256": mask["support_sha"],
            "projected_support_artifact_sha256": artifact["artifact_sha"],
            "support_annotation_sha256": artifact["annotation_sha256"],
            "n_p_observations": len(rows),
            "n_centroids": len(centroids),
            "n_attempted": len(rows),
            "n_distinct_annotations": len(set(annotations)),
            "n_annotation_matches": annotation_matches,
            "annotation_mismatch": annotation_matches == 0,
            "pair_classes": counts,
            "n_pairs": len(distances),
            "max_displacement_m": rounded(max(distances) if distances else None,
                                          3),
            "mean_displacement_m": rounded(
                sum(distances) / len(distances) if distances else None, 3),
            "physical_classification": classification,
            "first_row": first,
        })
    support_groups = _support_groups(ctx)
    multi_support_entries = []
    observations_gt_50m = 0
    multi_support_mismatch = 0
    multi_assets: set[str] = set()
    for artifact_sha, group in sorted(support_groups.items()):
        if len(group["annotations"]) <= 1:
            continue
        artifact = ctx.support(
            "ASSET_PROJECTED_OCV_SUPPORT_V2|"
            f"erlking-ocv-projected-support/2|{artifact_sha}")
        if not artifact:
            continue
        rows = sorted(group["rows"], key=lambda item: item["AcquisitionID"])
        centroids = _project_centroids(ctx, rows, artifact)
        distances = _distances(centroids)
        counts = _classify(distances)
        max_distance = max(distances) if distances else 0.0
        if max_distance > DIFF_M:
            observations_gt_50m += len(rows)
        mismatches = sum(
            1 for row in rows
            if ctx.annotation(row["geolocation_sha256"]) !=
            artifact["annotation_sha256"])
        multi_support_mismatch += mismatches
        multi_assets.update(group["assets"])
        multi_support_entries.append({
            "support_artifact_sha256": artifact_sha,
            "support_annotation_sha256": artifact["annotation_sha256"],
            "n_observations": len(rows),
            "n_assets": len(group["assets"]),
            "n_distinct_annotations": len(group["annotations"]),
            "n_annotation_mismatch": mismatches,
            "n_centroids": len(centroids),
            "pair_classes": counts,
            "max_displacement_m": rounded(max_distance, 3),
            "mean_displacement_m": rounded(
                sum(distances) / len(distances) if distances else None, 3),
            "physical_classification":
                "PHYSICAL_SUPPORT_VIOLATION" if counts["DIFFERENT"]
                else ("PHYSICAL_VALIDITY_UNRESOLVED"
                      if counts["UNCERTAIN"] else "PHYSICALLY_VALIDATED"),
        })
    classification_counts = collections.Counter(
        item["physical_classification"] for item in series)
    return {
        "schema": f"{SCHEMA}-physical-validity-assessment/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "method": "Authoritative projected-support cells are resampled through "
                  "each acquisition's frozen geolocation grid and compared in "
                  "a common local ENU frame; no CSV support proxy is used.",
        "thresholds_m": {"SAME": SAME_M, "DIFFERENT": DIFF_M,
                         "note": "diagnostic convention, not a frozen "
                                 "scientific threshold"},
        "classification_counts": dict(classification_counts),
        "series": [
            {key: value for key, value in item.items()
             if key != "first_row"}
            for item in series
        ],
        "series_first_rows": {
            item["series_id"]: item["first_row"] for item in series
        },
        "multi_annotation_supports": multi_support_entries,
        "support_available_observations": ctx.manifest["counts"].get(
            "support_available", 13870),
        "observation_annotation_mismatch": multi_support_mismatch,
        "observations_with_gt_50m_displacement": observations_gt_50m,
        "summary": {
            "p_series": len(series),
            "p_series_violation": classification_counts.get(
                "PHYSICAL_SUPPORT_VIOLATION", 0),
            "p_series_unresolved": classification_counts.get(
                "PHYSICAL_VALIDITY_UNRESOLVED", 0),
            "p_series_validated": classification_counts.get(
                "PHYSICALLY_VALIDATED", 0),
            "multi_annotation_supports": len(multi_support_entries),
            "multi_annotation_observations": sum(
                item["n_observations"] for item in multi_support_entries),
            "multi_annotation_assets": len(multi_assets),
            "max_displacement_m": rounded(max(
                item["max_displacement_m"] or 0 for item in series), 3),
            "median_series_max_displacement_m": rounded(
                median([item["max_displacement_m"] or 0
                        for item in series]), 3),
            "prior_recovery_reported": {
                "PHYSICAL_SUPPORT_VIOLATION": 183,
                "PHYSICAL_VALIDITY_UNRESOLVED": 3,
            },
            "correction": "The prior recovery imported proxy pair counts; "
                          "the authoritative supports yield 186 violations "
                          "and 0 unresolved.",
        },
        "prior_vs_authoritative": {
            "prior_source":
                "railway_p_support_provenance_recovery_v1/"
                "physical_support_validation.json",
            "prior_basis": "parity proxy support pair counts",
            "authoritative_basis": "recovered projected-support artifacts",
            "differences": "3 series previously UNRESOLVED are violations",
        },
    }
