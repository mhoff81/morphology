#!/usr/bin/env python3
"""Findings, reprocessing impact, Paper-3 impact and hypotheses."""
from __future__ import annotations

import collections

from common import AUDIT_ID, CREATED, SCHEMA, Context


def build_findings(ctx: Context, physical: dict, paper2: dict,
                   reuse: dict) -> dict:
    findings = [
        {
            "id": "F1",
            "classification": "CONFIRMED_IMPLEMENTATION_DEFECT",
            "title": "Acquisition-agnostic support reuse",
            "source_file": "erlking_mvp/paper3/tools/go/cmd/paper3realslc/"
                           "materialize.go",
            "function": "supportKey / reuseSupport",
            "lines": "942-957, 1182-1225",
            "actual_behaviour":
                "The support key is AssetID + GeometryVersionID + "
                "ObservationGeometryID (track). Reuse validates only the "
                "native window origin and dimensions; it never compares the "
                "artifact annotation SHA-256 or rebuilds the support.",
            "expected_behaviour":
                "A support may be reused only if it was constructed from the "
                "current acquisition annotation and channel, or it must be "
                "rebuilt.",
            "violated_invariant":
                "Measurement support must be acquisition-specific and "
                "asset-attributed.",
            "scientific_consequence":
                "The same support cells are applied at different ground "
                "locations; masks, A/D/F/S/gamma2 and P are not physically "
                "attributed.",
            "evidence": {
                "supports_reused": reuse["multi_acquisition_supports"],
                "observations_on_reused_supports": reuse[
                    "multi_acquisition_observations"],
                "annotation_mismatch": physical[
                    "observation_annotation_mismatch"],
                "observations_gt_50m": physical[
                    "observations_with_gt_50m_displacement"],
                "p_series_violation": physical["summary"][
                    "p_series_violation"],
            },
            "supporting_test": "test_wrong_annotation_reuse_historical_accepts_corrected_rejects; "
                               "test_correct_annotation_reuse_accepted; "
                               "test_native_grid_mismatch_forces_rebuild; "
                               "test_missing_annotation_provenance_fails_closed; "
                               "test_same_sha_different_physical_support_frozen_evidence",
        },
        {
            "id": "F2",
            "classification": "CONFIRMED_IMPLEMENTATION_DEFECT",
            "title": "P denominator excludes unavailable masks",
            "source_file":
                "observability-platform/internal/evidence/ocv/profile/"
                "persistence.go",
            "function": "BuildPersistenceField",
            "lines": "34-73",
            "secondary_source":
                "paper3/tools/go/cmd/paper3realslc/batch.go:169-185 "
                "(groupSeries skips unavailable masks)",
            "actual_behaviour":
                "Frequencies are divided by len(accepted), where accepted "
                "contains only available, compatible masks.",
            "expected_behaviour":
                "Paper 2 keeps every majority-shape terminal mask in the "
                "denominator; an empty mask contributes zero and yields "
                "P = null for itself.",
            "violated_invariant":
                "P must match the published Paper-2 persistence definition "
                "(P definition unchanged in the frozen contract).",
            "scientific_consequence":
                "P is biased upward whenever a series contains dates with no "
                "qualified echo.",
            "evidence": paper2["p_diagnostic"],
            "supporting_test": "test_empty_mask_remains_in_paper2_denominator; "
                               "test_formula_parity_contract_fields",
        },
        {
            "id": "F3",
            "classification": "CONFIRMED_CONTRACT_GAP",
            "title": "Support identity is not annotation-bound",
            "source_file":
                "observability-platform/internal/evidence/ocv/projected/"
                "hash_linear.go",
            "function": "supportCanonicalSHA256V2",
            "lines": "22-111",
            "actual_behaviour":
                "SupportID and Support.SHA256 include geometry, channel, "
                "band, window, cells, height and uncertainty but exclude "
                "AcquisitionID and AnnotationSHA256.",
            "expected_behaviour":
                "A support identity used for acquisition-level reuse should "
                "bind the acquisition annotation identity, or reuse must "
                "validate a separately stored annotation SHA.",
            "violated_invariant":
                "Matching support hashes must not be treated as proof of "
                "physical support identity.",
            "scientific_consequence":
                "Two supports with identical cells but different physical "
                "acquisition geometry can share an identity.",
            "supporting_test": "test_same_support_identity_different_annotation_same_hash; "
                               "test_same_sha_different_physical_support_frozen_evidence",
        },
        {
            "id": "F4",
            "classification": "PROVENANCE_LIMITATION",
            "title": "Prior recovery physical counts used a proxy",
            "source_file":
                "probabilistic_ocv/analysis/"
                "railway_p_support_provenance_recovery_v1/code/"
                "build_recovery.py",
            "function": "build_series",
            "lines": "238, 269-270, 620-638",
            "actual_behaviour":
                "The recovery imported parity proxy pair counts for the "
                "physical class; the authoritative support was not "
                "resampled per acquisition.",
            "expected_behaviour":
                "Physical validity should be computed from the recovered "
                "projected support and each acquisition's geolocation.",
            "scientific_consequence":
                "The prior 183 violations / 3 unresolved understates the "
                "authoritative result of 186 violations / 0 unresolved.",
            "evidence": {
                "prior": physical["summary"]["prior_recovery_reported"],
                "authoritative": physical["classification_counts"],
            },
            "supporting_test": "test_same_sha_different_physical_support_frozen_evidence",
        },
        {
            "id": "F5",
            "classification": "PROVENANCE_LIMITATION",
            "title": "Historical Python revision not committed",
            "source_file": "erlking_mvp/paper3/scripts/",
            "function": "corrected OCV orchestrator",
            "lines": "n/a",
            "actual_behaviour":
                "The population was generated from an uncommitted Python "
                "working tree; several Go files were modified after the run.",
            "expected_behaviour":
                "The exact source revision used for a frozen scientific "
                "population should be committed and recorded.",
            "scientific_consequence":
                "The implementation is established by file hash and code "
                "path, not by an exact committed Python revision.",
            "supporting_test": "test_freeze_boundary_integrity",
        },
        {
            "id": "F6",
            "classification": "SCIENTIFIC_VALIDITY_RISK",
            "title": "P compatibility depends on support reuse",
            "source_file": "paper3/tools/go/cmd/paper3realslc/batch.go",
            "function": "keyOf / groupSeries",
            "lines": "123-185",
            "actual_behaviour":
                "A persistence series requires the same support reference "
                "and window registration across dates.",
            "expected_behaviour":
                "P should be defined over comparable acquisition-specific "
                "masks; if supports are corrected, incompatible series must "
                "yield null P rather than be forced compatible by reuse.",
            "scientific_consequence":
                "Correcting support attribution may reduce or eliminate the "
                "186 P series; R5 calibration cannot assume the same series "
                "count.",
            "supporting_test": "diagnostic case G",
        },
        {
            "id": "F7",
            "classification": "CONFIRMED_CONTRACT_GAP",
            "title": "S peak convention differs from Paper 2",
            "source_file":
                "observability-platform/internal/evidence/ocv/profile/"
                "builder.go",
            "function": "scanSupport",
            "lines": "97-112",
            "actual_behaviour":
                "S uses the global window peak inside the support.",
            "expected_behaviour":
                "Paper 2 defines S against the deck-band peak.",
            "scientific_consequence":
                "S is not numerically Paper-2-equivalent; the Paper-3 "
                "profile explicitly records GLOBAL_WINDOW_PEAK.",
            "supporting_test": "test_formula_parity_contract_fields",
        },
    ]
    return {
        "schema": f"{SCHEMA}-findings/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "classification_counts": dict(collections.Counter(
            finding["classification"] for finding in findings)),
        "findings": findings,
        "confirmed_defects": [
            finding["id"] for finding in findings
            if finding["classification"] ==
            "CONFIRMED_IMPLEMENTATION_DEFECT"],
        "contract_gaps": [
            finding["id"] for finding in findings
            if finding["classification"] == "CONFIRMED_CONTRACT_GAP"],
        "provenance_limitations": [
            finding["id"] for finding in findings
            if finding["classification"] == "PROVENANCE_LIMITATION"],
    }


def build_reprocessing(physical: dict, paper2: dict) -> dict:
    return {
        "schema": f"{SCHEMA}-reprocessing-impact/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "classification": "TARGETED_ACQUISITION_REPROCESSING",
        "no_reprocessing": False,
        "targeted_p_reprocessing": True,
        "targeted_acquisition_reprocessing": True,
        "full_population_reprocessing": False,
        "scope": {
            "assets": physical["summary"]["multi_annotation_assets"],
            "supports": physical["summary"]["multi_annotation_supports"],
            "mask_bearing_observations":
                physical["summary"]["multi_annotation_observations"],
            "available_ocv_observations": 3476,
            "p_observations": 3558,
            "p_series": physical["summary"]["p_series_violation"],
        },
        "required_corrections": {
            "SUPPORT_CORRECTION": {
                "required": True,
                "reason": "Build one support per acquisition annotation (or "
                          "reject reuse) and bind the annotation identity.",
                "affected_observations":
                    physical["summary"]["multi_annotation_observations"],
            },
            "MASK_CORRECTION": {
                "required": True,
                "reason": "Masks are a subset of the support; a corrected "
                          "support requires re-qualification of the complex "
                          "window.",
                "affected_observations": 3476,
            },
            "FORMULA_CORRECTION": {
                "required": True,
                "reason": "Align the P denominator and series population with "
                          "Paper 2.",
                "affected_p_observations": paper2["p_diagnostic"][
                    "p_values_changed_under_paper2_denominator"],
            },
            "PROVENANCE_CORRECTION": {
                "required": True,
                "reason": "Bind AnnotationSHA256 in support identity or store "
                          "and validate it on reuse; remove stale duplicate "
                          "persistence files from the active surface.",
            },
        },
        "materialization_requirement": {
            "sar_redownload_required_for_correction": True,
            "reason": "The complex windows and source payloads were "
                      "transient and were evicted; A/D/F/S/gamma2 and mask "
                      "re-qualification need the complex SAR evidence.",
            "note": "No download or reprocessing was performed by this "
                    "audit.",
        },
        "unaffected_scope": {
            "single_acquisition_supports": 6433,
            "available_ocv_on_single_acquisition_supports": 3270,
            "assets_unaffected":
                238 - physical["summary"]["multi_annotation_assets"],
        },
        "do_not_assume": [
            "P cannot be fixed by rerunning the same formula on the same "
            "masks, because the masks are physically misattributed.",
            "The corrected population must not be declared physically "
            "validated without acquisition-specific support evidence.",
        ],
        "execution": "NOT_EXECUTED",
    }


def build_paper3_impact(physical: dict, paper2: dict) -> dict:
    return {
        "schema": f"{SCHEMA}-paper3-impact-assessment/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "headline": "Statistical reproduction remains intact; technical "
                    "contract validity and physical attribution fail for the "
                    "reused-support subset.",
        "claims": {
            "R1_observability_coverage": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_SUPPORT_BINDING",
                "physical_attribution_validity": "PARTIALLY_INVALID",
                "assessment": "Coverage counts are reproducible, but 7437 "
                              "mask-bearing observations and 3476 available "
                              "OCV values are not acquisition-specific "
                              "physical measurements.",
            },
            "R2_morphology_ocv_signatures": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_SUPPORT_BINDING",
                "physical_attribution_validity":
                    "INVALID_FOR_AFFECTED_SUBSET",
                "assessment": "Signature estimates that use A/D/F/S/gamma2 "
                              "or P inherit the affected subset.",
            },
            "R3_morphology_geometry_interaction": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_SUPPORT_BINDING",
                "physical_attribution_validity": "QUALIFICATION_REQUIRED",
                "assessment": "Geometry terms are unchanged; OCV inputs for "
                              "193 assets carry the support-attribution "
                              "defect.",
            },
            "R4_temporal_ocv_variability": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_P_FORMULA_AND_SUPPORT",
                "physical_attribution_validity": "INVALIDATED",
                "assessment": "Temporal comparability fails because the "
                              "physical footprint shifts between acquisitions "
                              "while the support is held fixed; P also has a "
                              "denominator divergence.",
            },
            "R5_probabilistic_ocv_trajectories": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_P_FORMULA_AND_SUPPORT",
                "physical_attribution_validity": "INVALIDATED",
                "assessment": "All 1124 unique P predictions map to the 186 "
                              "invalidated P series; the numerical scores are "
                              "reproducible but not physically attributable.",
            },
            "R5_1_predictive_calibration": {
                "statistical_reproducibility": "INTACT",
                "technical_contract_validity": "FAIL_P_FORMULA_AND_SUPPORT",
                "physical_attribution_validity": "NOT_ESTABLISHED",
                "assessment": "Calibration scores are reproducible; physical "
                              "calibration readiness is NOT_READY.",
            },
        },
        "dimensions": {
            "STATISTICAL_REPRODUCIBILITY": "INTACT",
            "TECHNICAL_CONTRACT_VALIDITY": "FAIL",
            "PHYSICAL_ATTRIBUTION_VALIDITY": "FAIL",
        },
        "recommended_qualification": [
            "Do not describe the 186 P series as physically validated.",
            "Report P and OCV results as statistically reproduced but "
            "physically invalidated for the reused-support subset.",
            "Require acquisition-specific support reconstruction and mask "
            "re-materialization before any physical calibration claim.",
        ],
        "scientific_results_recomputed": False,
        "observations_silently_removed": False,
    }


def build_hypotheses(physical: dict, paper2: dict) -> dict:
    return {
        "schema": f"{SCHEMA}-hypothesis-assessment/1",
        "audit_id": AUDIT_ID,
        "created": CREATED,
        "hypotheses": {
            "H1": {
                "statement": "The historical Python pipeline implements the "
                             "Paper-2 P formula correctly.",
                "assessment": "NOT_SUPPORTED",
                "evidence": "The historical path does not implement P in "
                            "Python; the Go implementation excludes empty "
                            "masks from the Paper-2 denominator, changing "
                            f"{paper2['p_diagnostic']['p_values_changed_under_paper2_denominator']} "
                            "of 3558 P values.",
            },
            "H2": {
                "statement": "The historical pipeline reuses reference "
                             "supports across acquisition-specific SAR "
                             "annotations.",
                "assessment": "SUPPORTED",
                "evidence": f"{physical['summary']['multi_annotation_supports']} "
                            "supports are used by more than one acquisition; "
                            f"{physical['summary']['multi_annotation_observations']} "
                            "mask-bearing observations depend on them.",
            },
            "H3": {
                "statement": "The pipeline lacks sufficient physical support "
                             "validation before mask consumption.",
                "assessment": "SUPPORTED",
                "evidence": "reuseSupport checks only the native window; "
                            "support identity excludes AnnotationSHA256 and "
                            "AcquisitionID.",
            },
            "H4": {
                "statement": "The identified mechanism explains the recovered "
                             "railway P-support violations.",
                "assessment": "SUPPORTED",
                "evidence": f"{physical['summary']['p_series_violation']}/186 "
                            "P series violate physical support coverage when "
                            "the recovered authoritative support is resampled "
                            "through each acquisition geolocation.",
            },
            "H5": {
                "statement": "The other five OCV dimensions remain "
                             "physically valid.",
                "assessment": "NOT_SUPPORTED",
                "evidence": "A/D/F/S/gamma2 are support-dependent; 3476 of "
                            "6832 available observations used a support built "
                            "from a different annotation. 3270 single-"
                            "acquisition observations remain valid.",
            },
            "H6": {
                "statement": "The required correction can be implemented "
                             "without changing canonical OCV mathematical "
                             "semantics.",
                "assessment": "SUPPORTED",
                "evidence": "The corrections enforce the existing Paper-2 P "
                            "definition and the existing acquisition-specific "
                            "support contract; binding annotation identity "
                            "requires an additive support-contract version, "
                            "not a change to the mathematical definitions.",
            },
        },
    }
