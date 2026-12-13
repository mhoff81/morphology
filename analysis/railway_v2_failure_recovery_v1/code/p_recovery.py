#!/usr/bin/env python3
"""Sparse Paper-2 P recovery for corrected V2 masks.

Uses the frozen Paper-2 P semantics (temporal denominator, eligible empty masks,
majority shape, recurrence, own-mask mean). The grouping key follows the frozen
pilot contract: asset + compatible channel/registration/native grid + support
rectangle. Support SHA equality alone is not used.

No V2 artifact is modified. Masks are read only.
"""
from __future__ import annotations

import json
import math
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

PAPER2_CODE = Path("/home/projects/research/morphology/analysis/"
                   "paper2_ocv_formula_reference_v1/code")
if str(PAPER2_CODE) not in sys.path:
    sys.path.insert(0, str(PAPER2_CODE))
import paper2_p_reference as reference  # noqa: E402

ELIGIBLE = ("AVAILABLE", "NO_QUALIFIED_ECHO")


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def observation_key(asset, acquisition, obsgeom) -> tuple:
    return (str(asset), str(acquisition), str(obsgeom))


def load_masks_from_results(roots: list[Path], source_tag: str) -> dict:
    observations = {}
    for root in roots:
        if not root.is_dir():
            continue
        for result_path in sorted(root.glob("*/results/materialization_results.json")):
            product_root = result_path.parent.parent
            try:
                result = read_json(result_path)
            except Exception:
                continue
            for item in result.get("observations") or []:
                status = item.get("mask_status")
                key = observation_key(item.get("asset_id"),
                                      item.get("acquisition_id"),
                                      item.get("observation_geometry_id"))
                record = observations.setdefault(key, {
                    "key": key,
                    "asset_id": key[0],
                    "acquisition_id": key[1],
                    "observation_geometry_id": key[2],
                    "observation_id": "obs:" + __import__("hashlib").sha256(
                        json.dumps(list(key), sort_keys=True,
                                   separators=(",", ":")).encode()).hexdigest()[:24],
                    "source_tag": source_tag,
                    "product_id": product_root.name,
                    "v2_mask_status": None,
                    "recovery_mask_status": None,
                    "mask": None,
                    "support": None,
                })
                record[f"{source_tag}_mask_status"] = status
                if status not in ELIGIBLE or not item.get("mask_path"):
                    continue
                mask_path = product_root / item["mask_path"]
                support_path = product_root / item["support_path"] if item.get(
                    "support_path") else None
                try:
                    mask = read_json(mask_path)
                    support = read_json(support_path) if support_path and \
                        support_path.is_file() else {}
                except Exception:
                    continue
                record["mask"] = mask
                record["support"] = support
                record["mask_status"] = status
                record["acquisition_time"] = item.get("acquisition_time")
                record["mask_sha256"] = mask.get("CanonicalSHA256")
                record["support_sha256"] = support.get("support_sha256")
                record["source_product_id"] = product_root.name
                record["source_tag"] = source_tag
    return observations


def group_key(mask: dict, support: dict) -> tuple:
    return (
        str(mask.get("AssetID")),
        str(mask.get("ObservationGeometryID")),
        str((mask.get("Window") or {}).get("RegistrationSHA256")),
        int(mask.get("Rows") or 0),
        int(mask.get("Cols") or 0),
        str((mask.get("Provenance") or {}).get("Polarization")),
        support.get("rect_line_start"),
        support.get("rect_line_end"),
        support.get("rect_bin_start"),
        support.get("rect_bin_end"),
    )


def sparse_cells(mask: dict) -> frozenset:
    return frozenset((int(cell["Row"]), int(cell["Col"]))
                     for cell in (mask.get("Cells") or []))


def compute_sparse_series(records: list[dict]) -> dict:
    """Paper-2 P over one compatible series using sparse masks.

    Mirrors paper2_p_reference.compute_persistence:
      * eligible = nonempty + empty materialized masks;
      * majority shape;
      * empty eligible dates remain in the denominator;
      * P is the mean recurrence frequency over the observation's own cells.
    """
    eligible = [record for record in records
                if record["status"] in ("ELIGIBLE_NONEMPTY_MASK",
                                        "ELIGIBLE_EMPTY_MASK")]
    if not eligible:
        return {"status": "EMPTY_MAJORITY_SHAPE_POPULATION",
                "n_used": 0, "frequency": None, "observations": []}
    acquisitions = [record["acquisition_id"] for record in eligible]
    if len(acquisitions) != len(set(acquisitions)):
        return {"status": "RECONCILIATION_CONFLICT_DUPLICATE_ACQUISITION",
                "n_used": 0, "frequency": None, "observations": []}
    shapes = Counter(record["shape"] for record in eligible)
    first_index = {}
    for index, record in enumerate(eligible):
        first_index.setdefault(record["shape"], index)
    majority_shape = max(shapes, key=lambda shape: (shapes[shape],
                                                    -first_index[shape]))
    majority = [record for record in eligible
                if record["shape"] == majority_shape]
    n_used = len(majority)
    counts = Counter()
    for record in majority:
        for cell in record["cells"]:
            counts[cell] += 1
    frequency = {cell: counts[cell] / n_used for cell in counts}
    observations = []
    for record in sorted(eligible, key=lambda value: (
            value["timestamp"], value["acquisition_id"], value["observation_id"])):
        entry = {
            "observation_id": record["observation_id"],
            "acquisition_id": record["acquisition_id"],
            "status": record["status"],
            "in_denominator": record["shape"] == majority_shape,
        }
        if not entry["in_denominator"]:
            entry.update({"P": None, "P_frac_ge_50pct": None,
                          "P_frac_ge_30pct": None,
                          "reason": "NON_MAJORITY_SHAPE"})
        elif record["status"] == "ELIGIBLE_EMPTY_MASK":
            entry.update({"P": None, "P_frac_ge_50pct": None,
                          "P_frac_ge_30pct": None,
                          "reason": "EMPTY_OWN_MASK_CONTRIBUTES_ZERO"})
        else:
            values = [frequency.get(cell, 0.0) for cell in record["cells"]]
            if not values:
                entry.update({"P": None, "P_frac_ge_50pct": None,
                              "P_frac_ge_30pct": None,
                              "reason": "EMPTY_OWN_MASK_CONTRIBUTES_ZERO"})
            else:
                entry.update({
                    "P": math.fsum(values) / len(values),
                    "P_frac_ge_50pct": sum(1 for value in values
                                           if value >= 0.5) / len(values),
                    "P_frac_ge_30pct": sum(1 for value in values
                                           if value >= 0.3) / len(values),
                    "reason": "DEFINED",
                })
        observations.append(entry)
    return {
        "status": "DEFINED",
        "majority_shape": list(majority_shape),
        "n_used": n_used,
        "n_series_observations": len(eligible),
        "frequency_nonzero_cells": sum(1 for value in frequency.values()
                                       if value > 0),
        "observations": observations,
        "frequency": [[frequency.get((r, c), 0.0) for c in range(majority_shape[1])]
                      for r in range(majority_shape[0])]
        if majority_shape[0] * majority_shape[1] <= 1_000_000 else None,
    }


def build_series(unified: list[dict]) -> dict:
    groups = defaultdict(list)
    for record in unified:
        groups[group_key(record["mask"], record["support"])].append(record)
    series = []
    conflicts = []
    p_observations = []
    counts = Counter()
    for key, records in sorted(groups.items()):
        prepared = []
        for record in records:
            cells = sparse_cells(record["mask"])
            status = ("ELIGIBLE_NONEMPTY_MASK" if record["mask_status"] == "AVAILABLE"
                      else "ELIGIBLE_EMPTY_MASK")
            prepared.append({
                "observation_id": record["observation_id"],
                "acquisition_id": record["acquisition_id"],
                "timestamp": record.get("acquisition_time") or "",
                "status": status,
                "shape": (int(record["mask"].get("Rows") or 0),
                          int(record["mask"].get("Cols") or 0)),
                "cells": cells,
                "record": record,
            })
        computed = compute_sparse_series(prepared)
        n_used = computed.get("n_used") or 0
        nonempty = any(item["status"] == "ELIGIBLE_NONEMPTY_MASK"
                       for item in prepared)
        duplicate = computed["status"] == "RECONCILIATION_CONFLICT_DUPLICATE_ACQUISITION"
        if duplicate:
            p_status = "RECONCILIATION_CONFLICT"
            reason = "DUPLICATE_ACQUISITION_IDENTITY"
        elif n_used < 2:
            p_status = "NOT_ASSESSABLE"
            reason = "INSUFFICIENT_TEMPORAL_SET"
        elif not nonempty:
            p_status = "NOT_ASSESSABLE"
            reason = "NO_NONEMPTY_ELIGIBLE_MASK"
        else:
            p_status = "ASSESSABLE"
            reason = "TECHNICALLY_COMPATIBLE_SERIES"
        if duplicate:
            conflicts.append({"group": list(key), "reason": reason})
        series_id = "pseries:" + _sha_json([list(key), p_status])
        series.append({
            "series_id": series_id,
            "group_key": list(key),
            "n_used": n_used,
            "n_series_observations": computed.get("n_series_observations", 0),
            "status": p_status,
            "reason": reason,
            "empty_in_denominator": sum(
                1 for item in prepared
                if item["status"] == "ELIGIBLE_EMPTY_MASK" and
                item["shape"] == tuple(computed.get("majority_shape") or ())),
            "formula_status": computed.get("status"),
            "observations": computed.get("observations", []),
            "P_COMPUTATIONAL_VALIDITY": "PASS" if p_status == "ASSESSABLE"
            else "NOT_ASSESSABLE",
            "P_TECHNICAL_COMPATIBILITY": "PASS" if p_status == "ASSESSABLE"
            else "NOT_ESTABLISHED",
            "P_RELATIVE_SUPPORT_COMPARABILITY": "PASS"
            if p_status == "ASSESSABLE" else "NOT_ESTABLISHED",
            "P_ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
            "P_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
        })
        counts[p_status] += 1
        record_by_id = {item["observation_id"]: item["record"]
                        for item in prepared}
        for observation in computed.get("observations", []):
            source_record = record_by_id.get(observation["observation_id"]) or {}
            p_observations.append({
                "observation_id": observation["observation_id"],
                "asset_id": source_record.get("asset_id"),
                "observation_geometry_id": source_record.get(
                    "observation_geometry_id"),
                "acquisition_id": observation["acquisition_id"],
                "series_id": series_id,
                "P": observation.get("P") if p_status == "ASSESSABLE" else None,
                "P_status": p_status,
                "P_reason": observation.get("reason"),
                "in_denominator": observation.get("in_denominator"),
                "P_frac_ge_50pct": observation.get("P_frac_ge_50pct"),
                "P_frac_ge_30pct": observation.get("P_frac_ge_30pct"),
            })
    return {
        "series": series,
        "p_observations": p_observations,
        "counts": {
            "series": len(series),
            "assessable_series": counts["ASSESSABLE"],
            "not_assessable_series": counts["NOT_ASSESSABLE"],
            "conflict_series": counts["RECONCILIATION_CONFLICT"],
            "P_observations_defined": sum(1 for item in p_observations
                                          if item["P"] is not None),
            "empty_observations_in_denominator": sum(
                1 for item in p_observations
                if item["in_denominator"] and item["P"] is None),
        },
        "conflicts": conflicts,
    }


def _sha_json(value) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()[:24]


def load_v2_and_recovery_masks(v2_roots: list[Path], recovery_roots: list[Path]):
    v2 = load_masks_from_results(v2_roots, "v2")
    recovered = load_masks_from_results(recovery_roots, "recovery")
    unified = []
    conflicts = []
    for key, record in v2.items():
        if record.get("mask_status") in ELIGIBLE and record.get("mask"):
            unified.append(record)
    for key, record in recovered.items():
        if record.get("mask_status") not in ELIGIBLE or not record.get("mask"):
            continue
        original = v2.get(key)
        if original and original.get("mask_status") in ELIGIBLE and \
                original.get("mask"):
            if original.get("mask_sha256") != record.get("mask_sha256"):
                conflicts.append({
                    "observation": list(key),
                    "reason": "RECONCILIATION_CONFLICT_MASK_CHANGED",
                    "v2_mask_sha256": original.get("mask_sha256"),
                    "recovery_mask_sha256": record.get("mask_sha256"),
                })
            continue
        recovered_record = dict(record)
        recovered_record["observation_id"] = "obs:" + _sha_json(list(key))
        unified.append(recovered_record)
    return unified, conflicts


def validate_golden() -> dict:
    golden_path = PAPER2_CODE.parent / "golden_p_reference.json"
    golden = read_json(golden_path)
    results = []
    for fixture in golden.get("fixtures") or []:
        observations = fixture["input"]["observations"]
        prepared = []
        for item in observations:
            mask = item.get("mask")
            cells = frozenset()
            if mask is not None:
                cells = frozenset((r, c) for r, row in enumerate(mask)
                                  for c, value in enumerate(row) if value)
            prepared.append({
                "observation_id": item["observation_id"],
                "acquisition_id": item["acquisition_id"],
                "timestamp": item.get("timestamp", ""),
                "status": item["status"],
                "shape": tuple(item["shape"]),
                "cells": cells,
            })
        sparse = compute_sparse_series(prepared)
        try:
            reference_result = reference.compute_persistence(observations)
        except reference.DuplicateAcquisitionError:
            reference_result = {"status": "REJECTED", "observations": [],
                                "n_used": 0, "frequency": None}
        expected = fixture["expected_result"]
        expected_status = expected.get("status")
        sparse_status = sparse.get("status")
        if expected_status == "REJECTED":
            status_ok = sparse_status == "RECONCILIATION_CONFLICT_DUPLICATE_ACQUISITION"
        elif expected_status == "EMPTY_MAJORITY_SHAPE_POPULATION":
            status_ok = sparse_status == "EMPTY_MAJORITY_SHAPE_POPULATION"
        else:
            status_ok = sparse_status == "DEFINED"
        expected_p = expected.get("P", {})
        sparse_p = {item["observation_id"]: item.get("P")
                    for item in sparse.get("observations", [])}
        ref_p = {item["observation_id"]: item.get("P")
                 for item in reference_result.get("observations", [])}
        expected_p_ok = all(
            (value is None and sparse_p.get(key) is None) or
            (value is not None and sparse_p.get(key) is not None and
             abs(float(value) - float(sparse_p[key])) <= 1e-12)
            for key, value in expected_p.items())
        reference_ok = all(
            (sparse_p.get(key) is None and ref_p.get(key) is None) or
            (sparse_p.get(key) is not None and ref_p.get(key) is not None and
             abs(float(sparse_p[key]) - float(ref_p[key])) <= 1e-12)
            for key in set(sparse_p) | set(ref_p))
        n_ok = expected.get("n_used") is None or             sparse.get("n_used") == expected.get("n_used")
        freq_ok = True
        if expected.get("frequency") is not None and sparse.get("frequency") is not None:
            freq_ok = all(
                abs(float(a) - float(b)) <= 1e-12
                for row_a, row_b in zip(expected["frequency"],
                                        sparse["frequency"])
                for a, b in zip(row_a, row_b))
        results.append({
            "fixture_id": fixture["fixture_id"],
            "expected_match": status_ok and expected_p_ok and n_ok and freq_ok,
            "reference_match": reference_ok,
            "sparse_status": sparse_status,
            "reference_status": reference_result.get("status"),
            "n_used_sparse": sparse.get("n_used"),
            "n_used_reference": reference_result.get("n_used"),
            "expected_n_used": expected.get("n_used"),
        })
    return {
        "schema": "railway-v2-failure-recovery/p-regression/1",
        "golden_fixture_count": len(results),
        "fixtures": results,
        "all_expected_match": all(item["expected_match"] for item in results),
        "all_reference_match": all(item["reference_match"] for item in results),
        "formula_changed": False,
        "paper2_reference_code": str(PAPER2_CODE / "paper2_p_reference.py"),
    }
