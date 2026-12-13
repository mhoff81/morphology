"""Deterministic, outcome-independent sparse-evidence retention policy.

Selection may consider asset identity, morphology class, frozen bridge length,
SAR geometry, source-product availability, temporal coverage and estimated
evidence size.  It never reads corrected OCV values, P values, S values or any
intensity content.  The priority is a seeded SHA-256 hash of the observation
identity, so selection is reproducible and worker-order independent.
"""
from __future__ import annotations

import hashlib
import math
from collections import OrderedDict

RETENTION_POLICY_VERSION = "S_EVIDENCE_RETENTION_POLICY_V1"
DEFAULT_SEED = 20261208


def priority(seed: int, observation_id: str) -> str:
    return hashlib.sha256(f"{seed}|{observation_id}".encode()).hexdigest()


def length_bucket(length_m: float) -> str:
    if length_m <= 7:
        return "L1"
    if length_m <= 15.5:
        return "L2"
    if length_m <= 42:
        return "L3"
    if length_m <= 114.3:
        return "L4"
    return "L5"


def stratum_key(record: dict) -> tuple:
    return (
        record.get("acquired_orbit_direction") or record.get("orbit_direction") or "NA",
        record.get("morphology_class") or "NA",
        length_bucket(float(record.get("bridge_length_m") or 0.0)),
        record.get("source_availability_bucket") or "NA",
        str(record.get("temporal_year") or "NA"),
    )


def freeze_selection(records: list[dict], per_observation_bytes,
                     budget_bytes: int, seed: int = DEFAULT_SEED) -> dict:
    """Freeze a deterministic stratified selection.

    records: one per eligible observation with keys
      observation_id, asset_id, morphology_class, bridge_length_m,
      acquired_orbit_direction, source_availability_bucket, temporal_year.
    per_observation_bytes: callable(record) -> conservative bytes.
    """
    groups: "OrderedDict[tuple, list]" = OrderedDict()
    for record in records:
        key = stratum_key(record)
        groups.setdefault(key, []).append(record)
    for key in groups:
        groups[key].sort(key=lambda r: (priority(seed, r["observation_id"]),
                                        r["observation_id"]))
    selected = []
    excluded = []
    used = 0
    cursors = {key: 0 for key in groups}
    order = sorted(groups)
    progressed = True
    while progressed:
        progressed = False
        for key in order:
            cursor = cursors[key]
            members = groups[key]
            if cursor >= len(members):
                continue
            record = members[cursor]
            cost = max(0, int(per_observation_bytes(record)))
            if used + cost <= budget_bytes:
                selected.append({"observation_id": record["observation_id"],
                                 "asset_id": record.get("asset_id"),
                                 "stratum": list(key),
                                 "estimated_bytes": cost,
                                 "priority": priority(seed, record["observation_id"])})
                used += cost
                cursors[key] = cursor + 1
                progressed = True
            else:
                excluded.append({"observation_id": record["observation_id"],
                                 "reason": "NOT_RETAINED_BUDGET"})
                cursors[key] = cursor + 1
    for key in order:
        for record in groups[key][cursors[key]:]:
            excluded.append({"observation_id": record["observation_id"],
                             "asset_id": record.get("asset_id"),
                             "reason": "NOT_SELECTED_BY_RETENTION_POLICY"})
    selected_ids = {item["observation_id"] for item in selected}
    excluded = [item for item in excluded
                if item["observation_id"] not in selected_ids]
    return {
        "retention_policy_version": RETENTION_POLICY_VERSION,
        "selection_version": "FROZEN_SELECTION_V1",
        "seed": seed,
        "eligible_count": len(records),
        "selected_count": len(selected),
        "excluded_count": len(excluded),
        "budget_bytes": budget_bytes,
        "expected_selected_bytes": used,
        "selection_method": "deterministic stratified round-robin by seeded "
                            "SHA-256 priority; no OCV/intensity input",
        "strata_count": len(groups),
        "selected": selected,
        "excluded": excluded,
        "outcome_independence": {
            "uses_ocv_values": False,
            "uses_p_values": False,
            "uses_intensity_values": False,
            "uses_worker_order": False,
        },
    }


def select_all_records(records: list[dict]) -> dict:
    return {
        "retention_policy_version": RETENTION_POLICY_VERSION,
        "selection_version": "FROZEN_SELECTION_V1",
        "seed": DEFAULT_SEED,
        "eligible_count": len(records),
        "selected_count": len(records),
        "excluded_count": 0,
        "selection_method": "all eligible real-SLC validation targets selected",
        "selected": [{"observation_id": r["observation_id"],
                      "asset_id": r.get("asset_id")} for r in records],
        "excluded": [],
        "outcome_independence": {
            "uses_ocv_values": False, "uses_p_values": False,
            "uses_intensity_values": False, "uses_worker_order": False,
        },
    }
