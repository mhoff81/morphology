#!/usr/bin/env python3
"""Manually derived Paper-2 P and S fixtures.

Every expected value below is an analytical derivation recorded by hand from
the Paper-2 contract.  Expected values are never produced by the reference
functions under test.  All fixtures are synthetic mathematical inputs and are
labelled as such; they are not SAR observations.
"""
from __future__ import annotations

import math

SQRT10 = math.sqrt(10.0)
SQRT17 = math.sqrt(17.0)
SQRT32 = math.sqrt(32.0)


def _obs(obs_id, acq, ts, status, shape, mask=None):
    record = {
        "observation_id": obs_id,
        "acquisition_id": acq,
        "timestamp": ts,
        "status": status,
        "shape": list(shape),
    }
    if mask is not None:
        record["mask"] = mask
    return record


# ---------------------------------------------------------------------------
# P fixtures P01..P15
# ---------------------------------------------------------------------------
P_FIXTURES = [
    {
        "id": "P01",
        "title": "All eligible masks identical",
        "equation_ref": "P.operator.frequency + P.operator.aggregation",
        "missingness_status": "ALL_ELIGIBLE_NONEMPTY",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p01-a", "acq-p01-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 1]]),
            _obs("p01-b", "acq-p01-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 1]]),
            _obs("p01-c", "acq-p01-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 1]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p01-a": 1.0, "p01-b": 1.0, "p01-c": 1.0},
        "expected_n_used": 3,
        "expected_frequency": [[1.0, 0.0, 1.0]],
        "derivation": (
            "n_used=3. counts=(3,0,3); freq=(1,0,1). Each own mask has cells "
            "0 and 2, so P=mean(1,1)=1.0."
        ),
    },
    {
        "id": "P02",
        "title": "No qualified recurrence (pairwise disjoint masks)",
        "equation_ref": "P.operator.frequency",
        "missingness_status": "NONE",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p02-a", "acq-p02-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 0]]),
            _obs("p02-b", "acq-p02-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[0, 1, 0]]),
            _obs("p02-c", "acq-p02-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[0, 0, 1]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p02-a": 1.0 / 3.0, "p02-b": 1.0 / 3.0, "p02-c": 1.0 / 3.0},
        "expected_n_used": 3,
        "expected_frequency": [[1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0]],
        "derivation": (
            "No cell recurs: counts=(1,1,1); n_used=3 -> freq=(1/3,1/3,1/3). "
            "Each single-cell own mask has P=1/3."
        ),
    },
    {
        "id": "P03",
        "title": "Partial cell recurrence",
        "equation_ref": "P.operator.frequency",
        "missingness_status": "NONE",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p03-a", "acq-p03-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 1, 0]]),
            _obs("p03-b", "acq-p03-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 0]]),
            _obs("p03-c", "acq-p03-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[0, 1, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p03-a": 2.0 / 3.0, "p03-b": 2.0 / 3.0, "p03-c": 2.0 / 3.0},
        "expected_n_used": 3,
        "expected_frequency": [[2.0 / 3.0, 2.0 / 3.0, 0.0]],
        "derivation": (
            "counts=(2,2,0); n_used=3 -> freq=(2/3,2/3,0). Every own mask has "
            "only cells with freq 2/3, so P=2/3 for all three dates."
        ),
    },
    {
        "id": "P04",
        "title": "Eligible empty mask",
        "equation_ref": "P.operator.denominator + P.operator.empty_own_mask",
        "missingness_status": "ELIGIBLE_EMPTY_MASK_PRESENT",
        "eligibility_status": "ELIGIBLE_EMPTY_MASK",
        "observations": [
            _obs("p04-a", "acq-p04-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p04-b", "acq-p04-b", "2020-01-02", "ELIGIBLE_EMPTY_MASK", (1, 2), [[0, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p04-a": 0.5, "p04-b": None},
        "expected_n_used": 2,
        "expected_frequency": [[0.5, 0.0]],
        "derivation": (
            "The empty date stays in n_used=2 and adds zero. counts=(1,0); "
            "freq=(1/2,0). The own mask of p04-a is [1,0], so P=freq[0]=0.5. "
            "Removing the empty date (n=1) would give P=1.0."
        ),
    },
    {
        "id": "P05",
        "title": "Multiple eligible empty masks",
        "equation_ref": "P.operator.denominator",
        "missingness_status": "MULTIPLE_ELIGIBLE_EMPTY_MASKS",
        "eligibility_status": "ELIGIBLE_EMPTY_MASK",
        "observations": [
            _obs("p05-a", "acq-p05-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 1]]),
            _obs("p05-b", "acq-p05-b", "2020-01-02", "ELIGIBLE_EMPTY_MASK", (1, 2), [[0, 0]]),
            _obs("p05-c", "acq-p05-c", "2020-01-03", "ELIGIBLE_EMPTY_MASK", (1, 2), [[0, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p05-a": 1.0 / 3.0, "p05-b": None, "p05-c": None},
        "expected_n_used": 3,
        "expected_frequency": [[1.0 / 3.0, 1.0 / 3.0]],
        "derivation": (
            "n_used=3; only p05-a has ones, so counts=(1,1) and "
            "freq=(1/3,1/3). P(p05-a)=1/3; empty own masks are null."
        ),
    },
    {
        "id": "P06",
        "title": "Unavailable observation is not a zero",
        "equation_ref": "P.operator.unavailable",
        "missingness_status": "UNAVAILABLE_OBSERVATION_PRESENT",
        "eligibility_status": "UNAVAILABLE_OBSERVATION",
        "observations": [
            _obs("p06-a", "acq-p06-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p06-b", "acq-p06-b", "2020-01-02", "UNAVAILABLE_OBSERVATION", (1, 2)),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p06-a": 1.0, "p06-b": None},
        "expected_n_used": 1,
        "expected_frequency": [[1.0, 0.0]],
        "derivation": (
            "Unavailable is excluded from D_series, so n_used=1 and freq=(1,0). "
            "P(p06-a)=1.0. Counting the unavailable date as zero would give "
            "0.5, which Paper 2 does not permit."
        ),
    },
    {
        "id": "P07",
        "title": "Ineligible observation is excluded",
        "equation_ref": "P.operator.temporal_set",
        "missingness_status": "INELIGIBLE_OBSERVATION_PRESENT",
        "eligibility_status": "INELIGIBLE_OBSERVATION",
        "observations": [
            _obs("p07-a", "acq-p07-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p07-b", "acq-p07-b", "2020-01-02", "INELIGIBLE_OBSERVATION", (1, 2), [[1, 1]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p07-a": 1.0, "p07-b": None},
        "expected_n_used": 1,
        "expected_frequency": [[1.0, 0.0]],
        "derivation": (
            "Ineligible is excluded from D_series, so n_used=1 and freq=(1,0). "
            "P(p07-a)=1.0; including the ineligible mask would give 0.5."
        ),
    },
    {
        "id": "P08",
        "title": "Single eligible observation",
        "equation_ref": "P.operator.aggregation",
        "missingness_status": "NONE",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p08-a", "acq-p08-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 1]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p08-a": 1.0},
        "expected_n_used": 1,
        "expected_frequency": [[1.0, 0.0, 1.0]],
        "derivation": (
            "n_used=1; freq equals the own mask (1,0,1); P=mean(1,1)=1.0."
        ),
    },
    {
        "id": "P09",
        "title": "Different temporal observation counts",
        "equation_ref": "P.operator.denominator",
        "missingness_status": "ELIGIBLE_EMPTY_MASK_PRESENT",
        "eligibility_status": "ELIGIBLE_EMPTY_MASK",
        "observations": [
            _obs("p09-a", "acq-p09-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p09-b", "acq-p09-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p09-c", "acq-p09-c", "2020-01-03", "ELIGIBLE_EMPTY_MASK", (1, 2), [[0, 0]]),
            _obs("p09-d", "acq-p09-d", "2020-01-04", "ELIGIBLE_EMPTY_MASK", (1, 2), [[0, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p09-a": 0.5, "p09-b": 0.5, "p09-c": None, "p09-d": None},
        "expected_n_used": 4,
        "expected_frequency": [[0.5, 0.0]],
        "derivation": (
            "n_used=4; two nonempty dates contribute cell 0, so freq=(2/4,0)="
            "(0.5,0). P=0.5. Dropping the two empty dates (n=2) would give "
            "freq=(1,0) and P=1.0, which is the historical behaviour."
        ),
    },
    {
        "id": "P10",
        "title": "Different majority-shape dimensions",
        "equation_ref": "P.operator.majority_shape",
        "missingness_status": "NON_MAJORITY_SHAPE_PRESENT",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p10-a", "acq-p10-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (2, 2), [[1, 0], [0, 0]]),
            _obs("p10-b", "acq-p10-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (2, 2), [[1, 0], [0, 1]]),
            _obs("p10-c", "acq-p10-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 4), [[1, 1, 1, 1]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p10-a": 1.0, "p10-b": 0.75, "p10-c": None},
        "expected_n_used": 2,
        "expected_frequency": [[1.0, 0.0], [0.0, 0.5]],
        "derivation": (
            "Majority shape 2x2 (2 of 3). n_used=2. counts=[[2,0],[0,1]] -> "
            "freq=[[1,0],[0,1/2]]. P(p10-a)=1; P(p10-b)=(1+0.5)/2=0.75; the "
            "1x4 date is non-majority -> null."
        ),
    },
    {
        "id": "P11",
        "title": "Empty majority-shape population",
        "equation_ref": "P.operator.temporal_set",
        "missingness_status": "NO_MATERIALIZED_OBSERVATION",
        "eligibility_status": "UNAVAILABLE_OBSERVATION",
        "observations": [
            _obs("p11-a", "acq-p11-a", "2020-01-01", "UNAVAILABLE_OBSERVATION", (1, 2)),
            _obs("p11-b", "acq-p11-b", "2020-01-02", "INELIGIBLE_OBSERVATION", (1, 2), [[1, 0]]),
        ],
        "expected_status": "EMPTY_MAJORITY_SHAPE_POPULATION",
        "expected_P": {"p11-a": None, "p11-b": None},
        "expected_n_used": 0,
        "expected_frequency": None,
        "derivation": (
            "No eligible materialized observation exists, so no majority shape "
            "and no frequency map. P is undefined for every date."
        ),
    },
    {
        "id": "P12",
        "title": "Duplicate acquisition identity",
        "equation_ref": "P.duplicate_acquisition_identity",
        "missingness_status": "DUPLICATE_ACQUISITION",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p12-a", "acq-dup", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 0]]),
            _obs("p12-b", "acq-dup", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 2), [[1, 1]]),
        ],
        "expected_status": "REJECTED",
        "expected_error": "DuplicateAcquisitionError",
        "expected_P": {"p12-a": None, "p12-b": None},
        "expected_n_used": None,
        "expected_frequency": None,
        "derivation": (
            "Two eligible observations share one acquisition identity. One "
            "acquisition may contribute at most once; the reference fails "
            "closed instead of double-counting. Paper 2 is silent, so this is "
            "recorded as a duplicate-identity ambiguity."
        ),
    },
    {
        "id": "P13",
        "title": "Nonchronological input ordering",
        "equation_ref": "P.operator.frequency (order-invariant)",
        "missingness_status": "NONE",
        "eligibility_status": "ELIGIBLE_NONEMPTY_MASK",
        "observations": [
            _obs("p13-c", "acq-p13-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[0, 1, 0]]),
            _obs("p13-a", "acq-p13-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 1, 0]]),
            _obs("p13-b", "acq-p13-b", "2020-01-02", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 0, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p13-a": 2.0 / 3.0, "p13-b": 2.0 / 3.0, "p13-c": 2.0 / 3.0},
        "expected_n_used": 3,
        "expected_frequency": [[2.0 / 3.0, 2.0 / 3.0, 0.0]],
        "derivation": (
            "Same multiset as P03, supplied out of order. The reference sorts "
            "on (timestamp, acquisition_id, observation_id); P is 2/3 for all."
        ),
    },
    {
        "id": "P14",
        "title": "All observations unavailable",
        "equation_ref": "P.operator.unavailable",
        "missingness_status": "ALL_UNAVAILABLE",
        "eligibility_status": "UNAVAILABLE_OBSERVATION",
        "observations": [
            _obs("p14-a", "acq-p14-a", "2020-01-01", "UNAVAILABLE_OBSERVATION", (1, 2)),
            _obs("p14-b", "acq-p14-b", "2020-01-02", "UNAVAILABLE_OBSERVATION", (1, 2)),
            _obs("p14-c", "acq-p14-c", "2020-01-03", "UNAVAILABLE_OBSERVATION", (1, 2)),
        ],
        "expected_status": "EMPTY_MAJORITY_SHAPE_POPULATION",
        "expected_P": {"p14-a": None, "p14-b": None, "p14-c": None},
        "expected_n_used": 0,
        "expected_frequency": None,
        "derivation": (
            "D_series is empty; no shape and no frequency. No unavailable date "
            "is converted to a valid zero observation."
        ),
    },
    {
        "id": "P15",
        "title": "Mixed empty and nonempty masks",
        "equation_ref": "P.operator.denominator + P.operator.aggregation",
        "missingness_status": "ELIGIBLE_EMPTY_MASK_PRESENT",
        "eligibility_status": "ELIGIBLE_EMPTY_MASK",
        "observations": [
            _obs("p15-a", "acq-p15-a", "2020-01-01", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[1, 1, 0]]),
            _obs("p15-b", "acq-p15-b", "2020-01-02", "ELIGIBLE_EMPTY_MASK", (1, 3), [[0, 0, 0]]),
            _obs("p15-c", "acq-p15-c", "2020-01-03", "ELIGIBLE_NONEMPTY_MASK", (1, 3), [[0, 1, 0]]),
            _obs("p15-d", "acq-p15-d", "2020-01-04", "ELIGIBLE_EMPTY_MASK", (1, 3), [[0, 0, 0]]),
        ],
        "expected_status": "DEFINED",
        "expected_P": {"p15-a": 0.375, "p15-b": None, "p15-c": 0.5, "p15-d": None},
        "expected_n_used": 4,
        "expected_frequency": [[0.25, 0.5, 0.0]],
        "derivation": (
            "n_used=4. Cell 0 appears once (p15-a), cell 1 twice (p15-a,p15-c): "
            "freq=(1/4,2/4,0)=(0.25,0.5,0). P(p15-a)=mean(0.25,0.5)=0.375; "
            "P(p15-c)=0.5; empty dates are null."
        ),
    },
]


# ---------------------------------------------------------------------------
# S fixtures S01..S12.  Base intensity 1.0 unless stated.
# ---------------------------------------------------------------------------
def _base(rows, cols, fill=1.0):
    return [[fill for _ in range(cols)] for _ in range(rows)]


def _fill(grid, window, value):
    r0, r1, c0, c1 = window
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            grid[r][c] = value


def _band_window(rows, cols):
    ar, ac = rows // 2, cols // 2
    return (ar - 1, ar + 1, ac - 4, ac + 4)


S_FIXTURES = []


def _add_s(fixture_id, title, intensity, expected_s, expected_has_mask,
           expected_peak, expected_centroid, expected_reference,
           expected_contrast, expected_status, derivation, valid=None,
           expected_band=None):
    S_FIXTURES.append({
        "id": fixture_id,
        "title": title,
        "equation_ref": "S.operator.shift",
        "intensity": intensity,
        "valid": valid,
        "expected_status": expected_status,
        "expected_S": expected_s,
        "expected_has_mask": expected_has_mask,
        "expected_band_peak": expected_peak,
        "expected_centroid": expected_centroid,
        "expected_reference": expected_reference,
        "expected_band_contrast": expected_contrast,
        "expected_band": expected_band,
        "derivation": derivation,
    })


# S01
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
g[3][1] = 10.0
_add_s("S01", "Peak inside the Paper-2 band", g, SQRT10, True, [3, 1],
       [4.0, 4.0], 1.0, 2.0, "DEFINED",
       "Band cells all 2.0 and (3,1)=10. Reference median=1, threshold=1.5; "
       "mask=all 27 band cells; centroid=(4,4); band peak=(3,1); "
       "S=hypot(1,3)=sqrt(10).", expected_band=[3, 5, 0, 8])

# S02 critical: larger peak outside band
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
g[4][4] = 5.0
g[0][0] = 100.0
g[0][1] = 60.0
g[0][2] = 60.0
_add_s("S02", "Larger global peak outside the Paper-2 band", g, 0.0, True,
       [4, 4], [4.0, 4.0], 1.0, 2.0, "DEFINED",
       "Band cells all 2.0 with band peak 5 at (4,4); the global maximum 100 "
       "is outside the band at (0,0) with neighbours 60 at (0,1),(0,2). "
       "Paper 2 uses the band peak, so S=hypot(0,0)=0. The global-window "
       "convention on the same Paper-2 mask gives sqrt(32); the historical "
       "threshold pipeline builds a 3-cell outside-band mask and gives S=1.",
       expected_band=[3, 5, 0, 8])

# S03
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
g[3][1] = 10.0
g[5][7] = 10.0
_add_s("S03", "Multiple equal band peaks", g, SQRT10, True, [3, 1],
       [4.0, 4.0], 1.0, 2.0, "DEFINED",
       "Two equal band maxima at (3,1) and (5,7). Row-major first picks "
       "(3,1); centroid=(4,4); S=sqrt(10).", expected_band=[3, 5, 0, 8])

# S04
g = _base(9, 9)
_add_s("S04", "No qualified echo cells", g, None, False, [3, 0], None,
       1.0, 1.0, "NO_QUALIFIED_ECHO",
       "All intensity 1.0, reference=1, threshold=1.5; every band cell fails; "
       "mask empty, S undefined.", expected_band=[3, 5, 0, 8])

# S05
g = _base(9, 9)
g[4][2] = 2.0
_add_s("S05", "Single qualified echo cell", g, 0.0, False, [4, 2],
       [4.0, 2.0], 1.0, 1.0, "DEFINED",
       "One band cell (4,2)=2 passes; n_masked=1<2 so has_mask=false, but the "
       "own mask is non-empty: centroid=(4,2), band peak=(4,2), S=0.",
       expected_band=[3, 5, 0, 8])

# S06
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
g[3][0] = 10.0
_add_s("S06", "Band boundary", g, SQRT17, True, [3, 0],
       [4.0, 4.0], 1.0, 2.0, "DEFINED",
       "Peak on the inclusive band boundary at (3,0); centroid=(4,4); "
       "S=hypot(1,4)=sqrt(17).", expected_band=[3, 5, 0, 8])

# S07 11x11
g = _base(11, 11)
_fill(g, _band_window(11, 11), 2.0)
g[4][1] = 10.0
_add_s("S07", "Different window dimensions (11x11)", g, SQRT17, True,
       [4, 1], [5.0, 5.0], 1.0, 2.0, "DEFINED",
       "Anchor=(5,5); ROI rows 1..9, cols 1..9; band rows 4..6, cols 1..9. "
       "Peak (4,1), centroid (5,5), S=sqrt(17).", expected_band=[4, 6, 1, 9])

# S08 9x21
g = _base(9, 21)
_fill(g, _band_window(9, 21), 2.0)
g[3][6] = 10.0
_add_s("S08", "Different window dimensions (9x21, fixed 3x9 band)", g,
       SQRT17, True, [3, 6], [4.0, 10.0], 1.0, 2.0, "DEFINED",
       "Anchor=(4,10); ROI rows 0..8, cols 6..14; band rows 3..5, cols 6..14 "
       "remains 3x9. Peak (3,6), centroid (4,10), S=sqrt(17).",
       expected_band=[3, 5, 6, 14])

# S09 8x8
g = _base(8, 8)
_add_s("S09", "Missing band support (8x8)", g, None, False, None, None,
       None, None, "MISSING_BAND_SUPPORT",
       "An 8x8 chip cannot contain the anchored 9x9 ROI; S is undefined.",
       expected_band=None)

# S10 invalid support
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
v = [[True] * 9 for _ in range(9)]
v[4][4] = False
_add_s("S10", "Invalid measurement support", g, None, False, None, None,
       None, None, "INVALID_MEASUREMENT_SUPPORT",
       "One band cell is outside the measurement support; the reference "
       "returns typed missingness instead of a value.", valid=v,
       expected_band=[3, 5, 0, 8])

# S11 nonfinite
g = _base(9, 9)
_fill(g, _band_window(9, 9), 2.0)
_add_s("S11", "Nonfinite input", g, None, False, None, None, None, None,
       "INVALID_INPUT",
       "A NaN band intensity is nonfinite; the reference returns typed "
       "missingness. The JSON input records the nonfinite cell separately.",
       expected_band=[3, 5, 0, 8])
S_FIXTURES[-1]["nonfinite"] = [[4, 4, "NaN"]]

# S12 reference median zero fallback
g = _base(9, 9, fill=0.0)
_fill(g, _band_window(9, 9), 2.0)
_add_s("S12", "Normalization edge case (reference median zero)", g,
       SQRT17, True, [3, 0], [4.0, 4.0], 1.0, 2.0, "DEFINED",
       "Reference median is 0, so the contract fallback is 1.0; threshold "
       "1.5; mask=all band cells; all band values tie at 2, so the band peak "
       "is row-major first (3,0); centroid=(4,4); S=sqrt(17).",
       expected_band=[3, 5, 0, 8])


def materialize_intensity(fixture):
    grid = [row[:] for row in fixture["intensity"]]
    for r, c, token in fixture.get("nonfinite", []):
        grid[r][c] = float(token)
    return grid


def p_fixture(fixture_id):
    for fixture in P_FIXTURES:
        if fixture["id"] == fixture_id:
            return fixture
    raise KeyError(fixture_id)


def s_fixture(fixture_id):
    for fixture in S_FIXTURES:
        if fixture["id"] == fixture_id:
            return fixture
    raise KeyError(fixture_id)
