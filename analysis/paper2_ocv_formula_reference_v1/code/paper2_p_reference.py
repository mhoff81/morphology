#!/usr/bin/env python3
"""Independent Paper-2 persistence P reference.

Implements the operator recorded in reference_contracts.p_contract() from the
published Paper-2 code archive (add_persistence).  This module does not import,
call or wrap the historical Go implementation; it is a transparent, readable
re-implementation of the published mathematical construction.

Observation record (plain dict):
    observation_id : str
    acquisition_id : str        unique acquisition identity
    timestamp      : str        ISO-8601 (sortable); may be "" if unknown
    status         : one of the four P_STATUSES
    shape          : [rows, cols]
    mask           : 2-D list of 0/1 (required for ELIGIBLE_* statuses)
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from reference_contracts import (
    ELIGIBLE_EMPTY_MASK,
    ELIGIBLE_NONEMPTY_MASK,
    INELIGIBLE_OBSERVATION,
    P_STATUSES,
    P_TOLERANCE,
    UNAVAILABLE_OBSERVATION,
    canonical_json,
    sha256_json,
)


class DuplicateAcquisitionError(ValueError):
    """Two eligible observations share one acquisition identity."""


class PInputError(ValueError):
    """Malformed observation input."""


@dataclass(frozen=True)
class Observation:
    observation_id: str
    acquisition_id: str
    timestamp: str
    status: str
    shape: tuple[int, int]
    mask: tuple[tuple[int, ...], ...] | None

    @property
    def eligible(self) -> bool:
        return self.status in (ELIGIBLE_NONEMPTY_MASK, ELIGIBLE_EMPTY_MASK)


def _validate_mask(mask, shape) -> tuple[tuple[int, ...], ...]:
    rows, cols = shape
    if len(mask) != rows or any(len(row) != cols for row in mask):
        raise PInputError(f"mask {len(mask)}x? does not match shape {shape}")
    out = []
    for row in mask:
        clean = []
        for value in row:
            if value in (0, 1, False, True):
                clean.append(1 if value else 0)
            else:
                raise PInputError(f"mask cell {value!r} is not binary")
        out.append(tuple(clean))
    return tuple(out)


def parse_observation(record: dict[str, Any]) -> Observation:
    status = record.get("status")
    if status not in P_STATUSES:
        raise PInputError(f"unknown observation status {status!r}")
    shape = tuple(record.get("shape") or ())
    if len(shape) != 2 or min(shape) <= 0:
        raise PInputError(f"invalid shape {record.get('shape')!r}")
    shape = (int(shape[0]), int(shape[1]))
    raw_mask = record.get("mask")
    if status in (ELIGIBLE_NONEMPTY_MASK, ELIGIBLE_EMPTY_MASK):
        if raw_mask is None:
            raise PInputError("eligible observation has no materialized mask")
        mask = _validate_mask(raw_mask, shape)
        nonempty = any(any(row) for row in mask)
        if status == ELIGIBLE_NONEMPTY_MASK and not nonempty:
            raise PInputError("ELIGIBLE_NONEMPTY_MASK carries an empty mask")
        if status == ELIGIBLE_EMPTY_MASK and nonempty:
            raise PInputError("ELIGIBLE_EMPTY_MASK carries a non-empty mask")
    else:
        # UNAVAILABLE / INELIGIBLE: a diagnostic mask may be supplied but is
        # never used in the recurrence map.
        mask = _validate_mask(raw_mask, shape) if raw_mask is not None else None
    return Observation(
        observation_id=str(record.get("observation_id", "")),
        acquisition_id=str(record.get("acquisition_id", "")),
        timestamp=str(record.get("timestamp", "")),
        status=status,
        shape=shape,
        mask=mask,
    )


def _sort_key(observation: Observation):
    return (observation.timestamp, observation.acquisition_id,
            observation.observation_id)


def _check_duplicates(observations: list[Observation]) -> None:
    seen: dict[str, str] = {}
    for observation in observations:
        if not observation.eligible:
            continue
        if observation.acquisition_id in seen:
            raise DuplicateAcquisitionError(
                "duplicate eligible acquisition identity "
                f"{observation.acquisition_id!r}")
        seen[observation.acquisition_id] = observation.observation_id


def _majority_shape(observations: list[Observation]):
    counts: dict[tuple[int, int], int] = {}
    first: dict[tuple[int, int], int] = {}
    for index, observation in enumerate(observations):
        first.setdefault(observation.shape, index)
        counts[observation.shape] = counts.get(observation.shape, 0) + 1
    if not counts:
        return None
    best = max(counts, key=lambda shape: (counts[shape], -first[shape]))
    return best, counts[best]


def compute_persistence(observations: list[dict[str, Any]]) -> dict:
    """Compute the Paper-2 P operator for one series.

    Returns a JSON-ready result.  No value is derived from the historical Go
    implementation.
    """
    parsed = [parse_observation(record) for record in observations]
    _check_duplicates(parsed)
    ordered = sorted(parsed, key=_sort_key)

    series = [o for o in ordered if o.eligible]
    majority = _majority_shape(series)
    if majority is None:
        return {
            "status": "EMPTY_MAJORITY_SHAPE_POPULATION",
            "majority_shape": None,
            "n_series_observations": 0,
            "n_used": 0,
            "frequency": None,
            "observations": [
                {
                    "observation_id": o.observation_id,
                    "acquisition_id": o.acquisition_id,
                    "status": o.status,
                    "P": None,
                    "reason": "NO_ELIGIBLE_MATERIALIZED_OBSERVATION",
                }
                for o in ordered
            ],
        }

    majority_shape, n_majority = majority
    rows, cols = majority_shape
    counts = [[0.0] * cols for _ in range(rows)]
    n_used = 0
    for observation in series:
        if observation.shape != majority_shape:
            continue
        n_used += 1
        for r in range(rows):
            for c in range(cols):
                counts[r][c] += observation.mask[r][c]
    if n_used == 0:
        raise PInputError("majority shape has zero members")
    frequency = [[counts[r][c] / n_used for c in range(cols)]
                 for r in range(rows)]

    results = []
    for observation in ordered:
        record = {
            "observation_id": observation.observation_id,
            "acquisition_id": observation.acquisition_id,
            "status": observation.status,
        }
        if not observation.eligible:
            record.update({
                "P": None,
                "P_frac_ge_50pct": None,
                "P_frac_ge_30pct": None,
                "reason": "NOT_IN_TEMPORAL_SET",
                "in_denominator": False,
            })
        elif observation.shape != majority_shape:
            record.update({
                "P": None,
                "P_frac_ge_50pct": None,
                "P_frac_ge_30pct": None,
                "reason": "NON_MAJORITY_SHAPE",
                "in_denominator": False,
            })
        elif observation.status == ELIGIBLE_EMPTY_MASK:
            record.update({
                "P": None,
                "P_frac_ge_50pct": None,
                "P_frac_ge_30pct": None,
                "reason": "EMPTY_OWN_MASK_CONTRIBUTES_ZERO",
                "in_denominator": True,
            })
        else:
            values = [frequency[r][c]
                      for r in range(rows) for c in range(cols)
                      if observation.mask[r][c]]
            record.update({
                "P": math.fsum(values) / len(values),
                "P_frac_ge_50pct": sum(1 for v in values if v >= 0.5) / len(values),
                "P_frac_ge_30pct": sum(1 for v in values if v >= 0.3) / len(values),
                "reason": "DEFINED",
                "in_denominator": True,
            })
        results.append(record)

    numerator = [[0] * cols for _ in range(rows)]
    for observation in series:
        if observation.shape != majority_shape:
            continue
        for r in range(rows):
            for c in range(cols):
                numerator[r][c] += observation.mask[r][c]

    return {
        "status": "DEFINED",
        "majority_shape": list(majority_shape),
        "n_majority_observations": n_majority,
        "n_series_observations": len(series),
        "n_used": n_used,
        "n_denominator_empty": sum(
            1 for o in series
            if o.shape == majority_shape and o.status == ELIGIBLE_EMPTY_MASK),
        "n_excluded_non_majority_shape": sum(
            1 for o in series if o.shape != majority_shape),
        "n_excluded_unavailable": sum(
            1 for o in ordered if o.status == UNAVAILABLE_OBSERVATION),
        "n_excluded_ineligible": sum(
            1 for o in ordered if o.status == INELIGIBLE_OBSERVATION),
        "numerator": numerator,
        "frequency": frequency,
        "frequency_sha256": sha256_json(frequency),
        "observations": results,
    }


def result_digest(result: dict) -> str:
    """Stable digest of the mathematical result (not the observation labels)."""
    body = {
        "status": result["status"],
        "majority_shape": result["majority_shape"],
        "n_used": result["n_used"],
        "frequency": result["frequency"],
        "P": [o["P"] for o in result["observations"]],
    }
    return sha256_json(body)


def close_enough(a, b, tolerance=P_TOLERANCE) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tolerance
