"""Claim-boundary classification helpers.

Read-only policy logic. No OCV/P computation, no SAR access, no frozen writes.
"""
from __future__ import annotations

import hashlib
import json


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def physical_attribution_claim(computational_valid: bool,
                               geometrically_associated: bool,
                               absolute_attribution: str) -> str:
    if not computational_valid or not geometrically_associated:
        return "NOT_ESTABLISHED"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_VALIDATED":
        return "SUPPORTED"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_LIMITED":
        return "SUPPORTED_WITH_LIMITATIONS"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_INVALID":
        return "NOT_SUPPORTED"
    return "NOT_ESTABLISHED"


def scatterer_identity_claim(echo_persistence: bool,
                             independent_scatterer_evidence: bool) -> str:
    if independent_scatterer_evidence:
        return "SUPPORTED"
    if echo_persistence:
        return "NOT_ESTABLISHED"
    return "NOT_SUPPORTED"


def longitudinal_claim(technical_compatibility: bool,
                       relative_spatial_comparability: bool,
                       absolute_attribution: str) -> str:
    if not technical_compatibility:
        return "NOT_ESTABLISHED"
    if not relative_spatial_comparability:
        return "SUPPORTED_WITH_LIMITATIONS"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_VALIDATED":
        return "SUPPORTED"
    return "SUPPORTED_WITH_LIMITATIONS"


def p_interpretation_claim(technical_p_valid: bool,
                           relative_support_consistent: bool,
                           absolute_attribution: str) -> str:
    if not technical_p_valid:
        return "NOT_ESTABLISHED"
    if not relative_support_consistent:
        return "NOT_ESTABLISHED"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_VALIDATED":
        return "SUPPORTED"
    if absolute_attribution == "ABSOLUTE_ATTRIBUTION_LIMITED":
        return "SUPPORTED_WITH_LIMITATIONS"
    return "SUPPORTED_WITH_LIMITATIONS"


def s_claim(reference_geometry_approved: bool) -> str:
    return "ASSESSABLE" if reference_geometry_approved else "NOT_ASSESSABLE"


def structural_inference_claim(ocv_change: bool,
                               independent_shm_or_inspection: bool) -> str:
    if not ocv_change:
        return "NOT_ESTABLISHED"
    if independent_shm_or_inspection:
        return "SUPPORTED_WITH_LIMITATIONS"
    return "NOT_SUPPORTED"


def historical_claim_requires_correction(
        support_reuse: bool, annotation_mismatch: bool,
        denominator_defect: bool, s_reference_defect: bool) -> str:
    if any((support_reuse, annotation_mismatch, denominator_defect, s_reference_defect)):
        return "REQUIRES_CORRECTED_POPULATION"
    return "READY_WITH_QUALIFICATION"


def wording_permitted(category: str, evidence_level: str) -> str:
    permitted = {
        "RADAR_OBSERVABLE_REPRESENTATION": "RADAR_MEASUREMENT",
        "TEMPORAL_RADAR_EVIDENCE": "LONGITUDINAL_SUPPORT_COMPARABILITY",
        "RELATIVE_LONGITUDINAL_CONSISTENCY": "LONGITUDINAL_SUPPORT_COMPARABILITY",
        "PHYSICAL_ASSET_ATTRIBUTION": "ABSOLUTE_PHYSICAL_ATTRIBUTION",
        "STRUCTURAL_STATE_DISCRIMINATION": "STRUCTURAL_STATE_INFERENCE",
    }
    return "PERMITTED" if evidence_level == permitted.get(category) else "NOT_PERMITTED"


def policy_requirement(analysis_kind: str) -> str:
    return {
        "descriptive_radar_measurement": "COMPUTATION_VALID",
        "geometric_asset_claim": "GEOMETRICALLY_ASSOCIATED",
        "relative_longitudinal_claim": "LONGITUDINALLY_COMPARABLE",
        "absolute_physical_attribution": "ABSOLUTELY_ATTRIBUTED",
        "structural_state_claim": "ABSOLUTELY_ATTRIBUTED_PLUS_INDEPENDENT_EVIDENCE",
        "railway_s_claim": "REFERENCE_GEOMETRY_APPROVED",
    }.get(analysis_kind, "NOT_ASSESSABLE")
