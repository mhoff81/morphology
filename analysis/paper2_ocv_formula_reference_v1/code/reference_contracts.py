#!/usr/bin/env python3
"""Shared contracts and deterministic serialization helpers.

This module contains no formula implementation.  It records the Paper-2
authority chain, the fixed constants and the canonical serialization used by
every artifact in PAPER2_OCV_FORMULA_REFERENCE_V1.
"""
from __future__ import annotations

import hashlib
import json

STAGE_ID = "PAPER2_OCV_FORMULA_REFERENCE_V1"
SCHEMA = "paper2-ocv-formula-reference"
CREATED = "2026-12-08"

# Authority chain (see paper2_formula_extraction.json).
PAPER2_DOI = "10.21203/rs.3.rs-11612080/v1"
PAPER2_COMPANION_DOI = "10.2139/ssrn.7552882"
PAPER2_CODE_DOI = "10.5281/zenodo.23915367"

# Fixed Paper-2 band / echo constants.  These are contract constants, not
# tunable parameters, and must never be changed by the reference.
ANCHOR_HALF = 4
COL_HALF = 4
BAND_HALF = 1
K_LOCAL = 1.5
MIN_N_MASKED = 2
CONTRAST_DETECT = 1.5
REFERENCE_FALLBACK = 1.0

# Observation-eligibility vocabulary (P).
ELIGIBLE_NONEMPTY_MASK = "ELIGIBLE_NONEMPTY_MASK"
ELIGIBLE_EMPTY_MASK = "ELIGIBLE_EMPTY_MASK"
UNAVAILABLE_OBSERVATION = "UNAVAILABLE_OBSERVATION"
INELIGIBLE_OBSERVATION = "INELIGIBLE_OBSERVATION"

P_STATUSES = (
    ELIGIBLE_NONEMPTY_MASK,
    ELIGIBLE_EMPTY_MASK,
    UNAVAILABLE_OBSERVATION,
    INELIGIBLE_OBSERVATION,
)

# Numerical tolerance for golden fixtures.
P_TOLERANCE = 1e-12
S_TOLERANCE = 1e-12


def canonical_json(value) -> str:
    """Canonical JSON: sorted keys, no whitespace, no NaN/Infinity."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def sha256_file(path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Canonical scientific contracts.  The exact operator is the published
# Paper-2 code archive (Zenodo DOI above), byte-identical to the frozen
# Paper-2 measurement contract.  The Paper-2 article text is descriptive and
# contains no numbered P or S equation; that provenance fact is recorded in
# paper2_formula_extraction.json and canonical_*_contract.json.
# ---------------------------------------------------------------------------

def p_contract() -> dict:
    return {
        "schema": f"{SCHEMA}-p-contract/1",
        "stage_id": STAGE_ID,
        "symbol": "P",
        "name": "Persistence",
        "paper2_text_definition": (
            "Table 1: 'Fraction of observations with a valid echo'; "
            "interpretation 'Observation continuity' (page 4). "
            "Section 3.4: 'P observation persistence' (page 6)."
        ),
        "paper2_equation_number": None,
        "paper2_equation_note": (
            "The published Paper-2 PDF contains no numbered equation for P. "
            "The exact operator is fixed by the published Paper-2 code archive "
            "(Zenodo 10.5281/zenodo.23915367), function add_persistence, which "
            "is byte-identical (SHA-256 9c63b5e8...) to the frozen Paper-2 "
            "measurement contract and to research/observability-core-vector."
        ),
        "operator": {
            "series": (
                "one asset x one acquisition channel (Paper-2 keeps ASC and "
                "DESC separate)"
            ),
            "temporal_set": (
                "D_series = observations that are ELIGIBLE and carry a "
                "materialized mask; UNAVAILABLE and INELIGIBLE observations are "
                "not part of the temporal set"
            ),
            "majority_shape": (
                "s* = most frequent full-chip shape among D_series; ties are "
                "resolved by the first observation in deterministic "
                "(timestamp, acquisition_id, observation_id) order"
            ),
            "denominator": (
                "D_majority = {d in D_series : shape(d) = s*}; n_used = "
                "|D_majority|.  D_majority includes ELIGIBLE_EMPTY_MASK "
                "observations: they contribute zero counts but remain in n_used."
            ),
            "frequency": (
                "freq[p] = (1/n_used) * sum_{d in D_majority} m_d[p] for every "
                "pixel p of the majority shape"
            ),
            "aggregation": (
                "P(d) = mean_{p in m_d} freq[p] for an ELIGIBLE_NONEMPTY_MASK "
                "date d of the majority shape"
            ),
            "empty_own_mask": (
                "P = null; the date is still in n_used and contributes zero "
                "to every frequency"
            ),
            "non_majority_shape": (
                "P = null; the date is excluded from D_majority and therefore "
                "from n_used"
            ),
            "unavailable": (
                "P = null; excluded from D_series and from n_used.  Paper 2 "
                "does not define an unavailable acquisition as a zero "
                "observation."
            ),
            "valid_range": "[0, 1] when defined",
            "companion_fractions": {
                "P_frac_ge_50pct": "mean(freq[m_d] >= 0.5)",
                "P_frac_ge_30pct": "mean(freq[m_d] >= 0.3)",
            },
        },
        "constants": {},
        "eligibility": list(P_STATUSES),
        "missingness": {
            ELIGIBLE_EMPTY_MASK: "P null; zero contribution to frequency map",
            UNAVAILABLE_OBSERVATION: "P null; excluded from denominator",
            INELIGIBLE_OBSERVATION: "P null; excluded from denominator",
        },
        "duplicate_acquisition_identity": (
            "FAIL_CLOSED: two eligible observations with the same "
            "acquisition_id are rejected; one acquisition contributes at most "
            "once.  Paper 2 is silent on duplicates, so this is recorded as "
            "FORMULA_AMBIGUITY:DUPLICATE_ACQUISITION_IDENTITY rather than "
            "silently double-counted."
        ),
    }


def s_contract() -> dict:
    return {
        "schema": f"{SCHEMA}-s-contract/1",
        "stage_id": STAGE_ID,
        "symbol": "S",
        "name": "Shift",
        "paper2_text_definition": (
            "Table 1: 'Displacement of the echo mask relative to a reference "
            "position'; interpretation 'Spatial displacement' (page 4). "
            "Appendix A axis label: 'centroid-to-peak shift S [px]' (page 17)."
        ),
        "paper2_equation_number": None,
        "paper2_equation_note": (
            "The published Paper-2 PDF contains no numbered equation for S. "
            "The exact operator is fixed by the published Paper-2 code archive "
            "(Zenodo 10.5281/zenodo.23915367), function date_mask, which "
            "computes the band peak and centroid-to-peak distance and is "
            "byte-identical to the frozen Paper-2 measurement contract."
        ),
        "operator": {
            "measurement_domain": (
                "one SLC chip; the echo mask is the qualified deck-edge mask "
                "inside the fixed 3 x 9 deck band"
            ),
            "band": (
                "anchor_row = rows//2, anchor_col = cols//2; 9 x 9 ROI rows "
                "anchor-4..anchor+4 and cols anchor-4..anchor+4; band rows "
                "anchor-1..anchor+1 (3 rows) x all 9 ROI columns"
            ),
            "local_reference": (
                "median intensity over ROI minus band (54 cells); fallback "
                "1.0 when the median is zero"
            ),
            "qualified_mask": "m = band AND (intensity >= 1.5 * local_reference)",
            "peak": (
                "band peak = argmax intensity over the band only (all 27 band "
                "cells, not only mask cells); ties resolved row-major first"
            ),
            "centroid": "mean row/column of the qualified mask cells",
            "shift": (
                "S = hypot(centroid_row - band_peak_row, "
                "centroid_col - band_peak_col)"
            ),
            "normalization": "Euclidean pixel distance; no division",
            "valid_range": "S >= 0 pixels",
            "empty_mask": "S = null",
            "has_mask": (
                "n_masked >= 2 and band_contrast = median(band)/reference >= "
                "1.5; has_mask is the OCV observation-eligibility flag and is "
                "separate from whether a non-zero mask admits a defined S"
            ),
        },
        "constants": {
            "ANCHOR_HALF": ANCHOR_HALF,
            "COL_HALF": COL_HALF,
            "BAND_HALF": BAND_HALF,
            "K_LOCAL": K_LOCAL,
            "MIN_N_MASKED": MIN_N_MASKED,
            "CONTRAST_DETECT": CONTRAST_DETECT,
            "REFERENCE_FALLBACK": REFERENCE_FALLBACK,
        },
        "peak_convention": "BAND_PEAK",
        "historical_peak_convention": "GLOBAL_WINDOW_PEAK",
        "missingness": {
            "missing_band_support": "S null; MISSING_BAND_SUPPORT",
            "invalid_measurement_support": "S null; INVALID_MEASUREMENT_SUPPORT",
            "nonfinite_input": "S null; INVALID_INPUT",
            "empty_mask": "S null; NO_QUALIFIED_ECHO",
        },
    }
