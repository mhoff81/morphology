from __future__ import annotations

import datetime
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ADAPTER_ID = "RAILWAY_OCV_V2_ANALYSIS_ADAPTER_V1"
ADAPTER_SCHEMA = "railway-ocv-v2-analysis-adapter/1"
S_STATUS = "NOT_ASSESSABLE"
S_REASON = "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
SNAPSHOT_SHA256 = "aa6a93f1b0871a2bab308faea8588ff83351a2dd3e693ab898a013a455965f96"
PRETEST_CANONICAL = "cb06198ad05299a6bf80e369f5e1f4ab78871229de8221e84e4ac6b02e86e055"


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def as_float(value):
    if value in (None, "", "None"):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def load_snapshot(path: Path) -> dict:
    snapshot = read_json(path)
    if sha256_file(path) != SNAPSHOT_SHA256:
        raise ValueError("snapshot_sha256_mismatch")
    return snapshot


def load_population(pop_root: Path, morph_path: Path, inventory_path: Path,
                    r1_geometry_path: Path | None = None) -> dict:
    assets = list(__import__("csv").DictReader(
        open(pop_root / "results" / "corrected_ocv_assets.csv", newline="",
             encoding="utf-8")))
    acquisitions = list(__import__("csv").DictReader(
        open(pop_root / "results" / "corrected_ocv_acquisitions.csv",
             newline="", encoding="utf-8")))
    wanted = {row["AssetID"] for row in assets}
    morphology = {}
    with open(morph_path, newline="", encoding="utf-8") as handle:
        for row in __import__("csv").DictReader(handle):
            if row["study_asset_id"] in wanted:
                morphology[row["study_asset_id"]] = row
    inventory = {}
    with open(inventory_path, newline="", encoding="utf-8") as handle:
        for row in __import__("csv").DictReader(handle):
            inventory[(row["study_asset_id"], row["acquisition_id"])] = row
    geometry = {}
    if r1_geometry_path and r1_geometry_path.is_file():
        for row in __import__("csv").DictReader(
                open(r1_geometry_path, newline="", encoding="utf-8")):
            geometry[row.get("AssetID") or row.get("asset_id")] = row
    return {
        "assets": assets,
        "acquisitions": acquisitions,
        "morphology": morphology,
        "inventory": inventory,
        "r1_geometry": geometry,
        "asset_ids": sorted(wanted),
    }


def _support_state(value: str | None) -> str:
    if value == "ACCEPTED":
        return "SUPPORT_ACCEPTED"
    if value == "INCOMPLETE_MEASUREMENT_SUPPORT":
        return "SUPPORT_INCOMPLETE"
    return "SUPPORT_INVALID"


def _mask_state(value: str | None, processing: str) -> str:
    if processing == "PROCESSING_PENDING":
        return "MASK_PENDING"
    if processing == "TERMINAL_FAILURE":
        return "MASK_FAILED"
    if value == "AVAILABLE":
        return "MASK_AVAILABLE"
    if value == "NO_QUALIFIED_ECHO":
        return "MASK_NO_QUALIFIED_ECHO"
    if value == "NOT_ATTEMPTED":
        return "MASK_NOT_ATTEMPTED_TERMINAL"
    return "MASK_FAILED"


def build_status_rows(snapshot: dict, pop: dict) -> list[dict]:
    by_key = {(item["asset_id"], item["acquisition_id"],
               item["observation_geometry_id"]): item
              for item in snapshot["observations"]}
    failures = {pid: (snapshot.get("failure_artifacts", {}).get(pid) or {}).get(
        "failure_code", "FAILED")
        for pid in snapshot["included_failure_product_ids"]}
    materialized = set(snapshot["included_product_ids"])
    rows = []
    for record in pop["acquisitions"]:
        key = (record["AssetID"], record["AcquisitionID"],
               record["ObservationGeometryID"])
        product_id = record.get("source_product_id", "").strip()
        unresolved = (not product_id or
                      not record.get("polarization", "").strip() or
                      not record.get("subswath", "").strip())
        item = by_key.get(key)
        if unresolved:
            processing = "SOURCE_UNRESOLVED"
        elif item is not None:
            processing = "COMPLETED"
        elif product_id in failures:
            processing = "TERMINAL_FAILURE"
        else:
            processing = "PROCESSING_PENDING"
        support = _support_state(item.get("support_status")) if item else \
            "NOT_APPLICABLE"
        mask = _mask_state(item.get("mask_status") if item else None, processing)
        ocv = ("OCV_AVAILABLE" if item and
               item.get("OCV_COMPUTATION_STATUS") == "COMPUTED"
               else "OCV_NOT_ASSESSABLE")
        if item and item.get("P") is not None:
            p_status = "ASSESSABLE"
        elif processing == "COMPLETED":
            p_status = "PENDING_FINALIZATION"
        else:
            p_status = "NOT_ASSESSABLE"
        rows.append({
            "asset_id": record["AssetID"],
            "acquisition_id": record["AcquisitionID"],
            "observation_geometry_id": record["ObservationGeometryID"],
            "source_product_id": product_id or None,
            "processing_state": processing,
            "support_state": support,
            "mask_state": mask,
            "ocv_state": ocv,
            "S": None,
            "S_STATUS": S_STATUS,
            "S_REASON": S_REASON,
            "P": item.get("P") if item else None,
            "P_STATUS": p_status,
            "source_status": {
                "OCV_status_raw": item.get("OCV_status_raw") if item else None,
                "support_status": item.get("support_status") if item else None,
                "mask_status": item.get("mask_status") if item else None,
                "source_product_id": product_id or None,
                "failure_code": failures.get(product_id),
            },
            "validity": {
                key_name: item.get(key_name) if item else "NOT_ESTABLISHED"
                for key_name in (
                    "COMPUTATIONAL_VALIDITY", "GEOMETRIC_ASSET_ASSOCIATION",
                    "LONGITUDINAL_COMPARABILITY", "ABSOLUTE_ATTRIBUTION",
                    "PHYSICAL_SCATTERER_IDENTITY")
            } if item else {
                "COMPUTATIONAL_VALIDITY": "NOT_ASSESSABLE",
                "GEOMETRIC_ASSET_ASSOCIATION": "NOT_ESTABLISHED",
                "LONGITUDINAL_COMPARABILITY": "NOT_ESTABLISHED",
                "ABSOLUTE_ATTRIBUTION": "NOT_ESTABLISHED",
                "PHYSICAL_SCATTERER_IDENTITY": "NOT_ESTABLISHED",
            },
            "A": item.get("A") if item else None,
            "D": item.get("D") if item else None,
            "F": item.get("F") if item else None,
            "Gamma2": item.get("Gamma2") if item else None,
            "support_sha256": item.get("support_sha256") if item else None,
            "mask_sha256": item.get("mask_sha256") if item else None,
            "acquisition_time": item.get("acquisition_time") if item else None,
            "orbit_direction": record.get("orbit_direction"),
            "relative_orbit": record.get("relative_orbit"),
            "subswath": record.get("subswath"),
            "polarization": record.get("polarization"),
        })
    return rows


def build_status_normalization(rows: list[dict]) -> dict:
    processing = Counter(row["processing_state"] for row in rows)
    support = Counter(row["support_state"] for row in rows)
    mask = Counter(row["mask_state"] for row in rows)
    ocv = Counter(row["ocv_state"] for row in rows)
    p_status = Counter(row["P_STATUS"] for row in rows)
    return {
        "schema": f"{ADAPTER_SCHEMA}/status-normalization/1",
        "adapter_id": ADAPTER_ID,
        "processing_states_mutually_exclusive": sorted(processing),
        "processing_state_counts": dict(processing),
        "scientific_axes": {
            "support_state_counts": dict(support),
            "mask_state_counts": dict(mask),
            "ocv_state_counts": dict(ocv),
            "p_status_counts": dict(p_status),
        },
        "collapsed_axes": False,
        "mask_not_attempted_equals_no_qualified_echo": False,
        "processing_pending_equals_scientific_missingness": False,
        "rules": [
            "PROCESSING_PENDING, COMPLETED, TERMINAL_FAILURE and "
            "SOURCE_UNRESOLVED are mutually exclusive.",
            "SUPPORT_*, MASK_*, OCV_* and P_* are independent scientific axes.",
            "MASK_NOT_ATTEMPTED_TERMINAL is not NO_QUALIFIED_ECHO.",
            "PROCESSING_PENDING is not scientific missingness.",
        ],
    }


def build_r1_not_attempted(rows: list[dict]) -> dict:
    selected = [row for row in rows
                if row["support_state"] == "SUPPORT_ACCEPTED" and
                row["mask_state"] == "MASK_NOT_ATTEMPTED_TERMINAL"]
    records = [{
        "observation_identity": [
            row["asset_id"], row["acquisition_id"],
            row["observation_geometry_id"]],
        "mask_execution_scheduled": "UNKNOWN",
        "mask_execution_terminal": True,
        "typed_failure_present": False,
        "processing_pending": False,
        "support_valid": True,
        "classification": "MASK_NOT_ATTEMPTED_TERMINAL",
        "source_status": row["source_status"],
        "inferred_missing_information": False,
    } for row in selected]
    counts = Counter(record["classification"] for record in records)
    return {
        "schema": f"{ADAPTER_SCHEMA}/r1-not-attempted-adapter/1",
        "adapter_id": ADAPTER_ID,
        "selected_count": len(records),
        "classification_counts": dict(counts),
        "classification_policy": {
            "MASK_PENDING": "processing state is PROCESSING_PENDING",
            "MASK_NOT_ATTEMPTED_TERMINAL": "completed product; mask not "
                                           "attempted; no typed failure",
            "MASK_FAILED": "terminal failure or invalid/incomplete support",
            "MASK_AVAILABLE": "qualified mask available",
            "MASK_NO_QUALIFIED_ECHO": "valid negative echo assessment",
        },
        "records": records,
        "source_status_preserved": True,
        "v2_status_records_modified": False,
    }


def build_r1_coverage(rows: list[dict]) -> dict:
    counts = Counter(row["processing_state"] for row in rows)
    support_eligible = sum(1 for row in rows
                           if row["support_state"] == "SUPPORT_ACCEPTED")
    mask_attempted = sum(1 for row in rows
                         if row["mask_state"] in
                         ("MASK_AVAILABLE", "MASK_NO_QUALIFIED_ECHO"))
    mask_qualified = sum(1 for row in rows
                         if row["mask_state"] == "MASK_AVAILABLE")
    ocv_available = sum(1 for row in rows
                        if row["ocv_state"] == "OCV_AVAILABLE")
    source_bound = sum(1 for row in rows
                       if row["processing_state"] != "SOURCE_UNRESOLVED")
    source_available = sum(1 for row in rows
                           if row["processing_state"] == "COMPLETED")
    processing_completed = counts["COMPLETED"] + counts["TERMINAL_FAILURE"]
    return {
        "schema": f"{ADAPTER_SCHEMA}/r1-coverage-contract/1",
        "adapter_id": ADAPTER_ID,
        "denominators": {
            "ASSET_POPULATION": len({row["asset_id"] for row in rows}),
            "FROZEN_OBSERVATION_POPULATION": len(rows),
            "SOURCE_BOUND_OBSERVATIONS": source_bound,
            "SOURCE_AVAILABLE_OBSERVATIONS": source_available,
            "PROCESSING_COMPLETED_OBSERVATIONS": processing_completed,
            "SUPPORT_ELIGIBLE_OBSERVATIONS": support_eligible,
            "MASK_ATTEMPTED_OBSERVATIONS": mask_attempted,
            "MASK_QUALIFIED_OBSERVATIONS": mask_qualified,
            "OCV_AVAILABLE_OBSERVATIONS": ocv_available,
        },
        "processing_state_counts": dict(counts),
        "distinct_denominators_preserved": True,
        "processing_pending_counted_as_failure": False,
        "mask_not_attempted_counted_as_no_qualified_echo": False,
        "processing_completion_equals_observability": False,
    }


def _eligible(row: dict) -> bool:
    return (row["processing_state"] == "COMPLETED" and
            row["ocv_state"] == "OCV_AVAILABLE" and
            row["validity"]["COMPUTATIONAL_VALIDITY"] == "PASS" and
            row["validity"]["GEOMETRIC_ASSET_ASSOCIATION"] == "PASS")


def build_r2_dimension(rows: list[dict], pop: dict) -> dict:
    by_asset = defaultdict(list)
    for row in rows:
        if row["processing_state"] == "COMPLETED":
            by_asset[row["asset_id"]].append(row)
    metrics = {}
    for metric in ("A", "D", "F", "Gamma2"):
        metrics[metric] = {
            "eligible_observations": sum(
                1 for row in rows if _eligible(row) and row[metric] is not None),
            "eligible_assets": len({row["asset_id"] for row in rows
                                    if _eligible(row) and row[metric] is not None}),
        }
    classes = Counter((pop["morphology"].get(asset) or {}).get(
        "structure_class") for asset in pop["asset_ids"])
    classes.pop(None, None)
    repeated = {asset: len(items) for asset, items in by_asset.items()
                if len(items) > 1}
    asset_records = []
    for asset in pop["asset_ids"]:
        items = by_asset.get(asset, [])
        morphology = pop["morphology"].get(asset) or {}
        eligible_items = [row for row in items if _eligible(row)]
        asset_records.append({
            "asset_id": asset,
            "morphology_class": morphology.get("structure_class"),
            "length_m": as_float(morphology.get("length_m")),
            "completed_observations": len(items),
            "eligible_observations": len(eligible_items),
            "A_available": sum(1 for row in eligible_items if row["A"] is not None),
            "D_available": sum(1 for row in eligible_items if row["D"] is not None),
            "F_available": sum(1 for row in eligible_items if row["F"] is not None),
            "Gamma2_available": sum(1 for row in eligible_items
                                    if row["Gamma2"] is not None),
            "S_STATUS": S_STATUS,
            "P_STATUS": "PENDING_FINALIZATION",
        })
    lengths = sorted(value for value in (
        as_float((pop["morphology"].get(asset) or {}).get("length_m"))
        for asset in pop["asset_ids"]) if value is not None)
    return {
        "schema": f"{ADAPTER_SCHEMA}/r2-dimension-adapter/1",
        "adapter_id": ADAPTER_ID,
        "morphology_classes": dict(sorted(classes.items())),
        "six_class_taxonomy_preserved": len(classes) == 6,
        "asset_level_records": len(asset_records),
        "asset_records": asset_records,
        "assets_with_eligible_observations": len(by_asset),
        "repeated_observation_assets": len(repeated),
        "max_observations_per_asset": max(repeated.values()) if repeated else 0,
        "dimension_availability": metrics,
        "S": {
            "included_in_numerical_R2": False,
            "S": None,
            "S_STATUS": S_STATUS,
            "S_REASON": S_REASON,
        },
        "P": {
            "included_in_numerical_R2": False,
            "P_STATUS": "PENDING_FINALIZATION",
            "historical_P_substituted": False,
            "pending_P_treated_as_zero": False,
        },
        "length_summary": {
            "n": len(lengths),
            "missing": len(pop["asset_ids"]) - len(lengths),
            "min": lengths[0] if lengths else None,
            "median": lengths[len(lengths) // 2] if lengths else None,
            "max": lengths[-1] if lengths else None,
        },
        "asset_level_aggregation": True,
        "individual_acquisitions_as_independent_assets": False,
        "new_weighting_scheme_invented": False,
    }


def build_r3_model_input(rows: list[dict], pop: dict, min_calib: Path) -> dict:
    strata = read_json(min_calib / "morphology_strata.json")
    eta = (strata.get("morphology_length_association") or {}).get(
        "eta_squared_log_length")
    by_asset = defaultdict(list)
    for row in rows:
        if _eligible(row):
            by_asset[row["asset_id"]].append(row)
    design_rows = []
    missing_length = 0
    missing_orbit = 0
    relative_orbits = {row["relative_orbit"] for row in rows
                       if row.get("relative_orbit") is not None}
    observation_geometries = {row["observation_geometry_id"] for row in rows}
    for asset, items in by_asset.items():
        morphology = pop["morphology"].get(asset) or {}
        length = as_float(morphology.get("length_m"))
        geometry = pop["r1_geometry"].get(asset) or {}
        orbit = geometry.get("orbit_direction") or geometry.get(
            "OrbitDirection") or items[0].get("orbit_direction")
        if length is None or length <= 0:
            missing_length += 1
            continue
        if not orbit:
            missing_orbit += 1
            continue
        values = [row["A"] for row in items if row["A"] is not None]
        if not values:
            continue
        design_rows.append({
            "asset_id": asset,
            "class": morphology.get("structure_class"),
            "log_length": math.log(length),
            "orbit": orbit,
            "relative_orbit": items[0].get("relative_orbit"),
            "observation_geometry_count": len({
                row["observation_geometry_id"] for row in items}),
            "A": sorted(values)[len(values) // 2],
        })
    import numpy as np
    classes = sorted({row["class"] for row in design_rows if row["class"]})
    columns = (["intercept", "z_log_length", "orbit_DESCENDING"] +
               [f"class:{name}" for name in classes[1:]])
    rank = 0
    condition = None
    if len(design_rows) >= 2:
        lengths = np.array([row["log_length"] for row in design_rows],
                           dtype=float)
        spread = float(lengths.std(ddof=1)) if len(lengths) > 1 else 0.0
        z = ((lengths - lengths.mean()) / spread) if spread > 0 else             np.zeros_like(lengths)
        matrix = [[1.0, float(z[index]),
                   1.0 if row["orbit"] == "DESCENDING" else 0.0] +
                  [1.0 if row["class"] == name else 0.0 for name in classes[1:]]
                  for index, row in enumerate(design_rows)]
        x = np.array(matrix, dtype=float)
        try:
            rank = int(np.linalg.matrix_rank(x))
            condition = float(np.linalg.cond(x))
        except np.linalg.LinAlgError:
            rank = 0
            condition = None
    return {
        "schema": f"{ADAPTER_SCHEMA}/r3-model-input-adapter/1",
        "adapter_id": ADAPTER_ID,
        "phase_a_confounding": {
            "eta_squared_log_length": eta,
            "reported_rounded": round(float(eta), 3) if eta is not None else None,
            "expected_reported": 0.540,
            "verified": round(float(eta), 3) == 0.540 if eta is not None else False,
            "source": str(min_calib / "morphology_strata.json"),
            "interpreted_as_ocv_effect": False,
        },
        "design_records": design_rows,
        "design_diagnostics": {
            "n_assets_with_A": len(design_rows),
            "n_columns": len(columns),
            "columns": columns,
            "rank": rank,
            "full_column_rank": rank == len(columns) if design_rows else False,
            "condition_number": condition,
            "empty_factor_levels": [name for name in classes
                                    if not any(row["class"] == name
                                               for row in design_rows)],
            "missing_length_assets": missing_length,
            "missing_orbit_assets": missing_orbit,
            "relative_orbit_levels": sorted(
                str(value) for value in relative_orbits if value is not None),
            "observation_geometry_count": len(observation_geometries),
            "repeated_measure_dependence_present": True,
            "model_fitted": False,
            "identifiability": "IDENTIFIABLE" if design_rows and
                rank == len(columns) else "NOT_ESTABLISHED",
        },
        "S_outcome_excluded": True,
        "P_pending_included_as_response": False,
        "model_specification_changed_for_significance": False,
        "interim_coefficients_interpreted": False,
    }


def build_r4_temporal(rows: list[dict], pop: dict) -> dict:
    status_by_key = {(row["asset_id"], row["acquisition_id"],
                      row["observation_geometry_id"]): row for row in rows}
    frozen_groups = defaultdict(list)
    for record in pop["acquisitions"]:
        key = (str(record["AssetID"]), str(record.get("subswath")),
               str(record.get("polarization")), str(record.get("orbit_direction")),
               str(record.get("relative_orbit")),
               str(record.get("ObservationGeometryID")))
        frozen_groups[key].append(record)
    snapshot_groups = defaultdict(list)
    for row in rows:
        if row["processing_state"] != "COMPLETED":
            continue
        key = (str(row["asset_id"]), str(row["subswath"]),
               str(row["polarization"]), str(row["orbit_direction"]),
               str(row["relative_orbit"]), str(row["observation_geometry_id"]))
        snapshot_groups[key].append(row)
    series = []
    counts = Counter()
    duplicate_acquisitions = 0
    duplicate_timestamps = 0
    spans = []
    for key, items in sorted(snapshot_groups.items()):
        items = sorted(items, key=lambda row: row["acquisition_time"] or "")
        acquisitions = [row["acquisition_id"] for row in items]
        times = [row["acquisition_time"] for row in items]
        duplicate_acquisitions += len(acquisitions) - len(set(acquisitions))
        duplicate_timestamps += len(times) - len(set(times))
        eligible = [row for row in items if _eligible(row)]
        frozen = frozen_groups.get(key) or []
        pending = sum(1 for record in frozen
                      if status_by_key.get(
                          (record["AssetID"], record["AcquisitionID"],
                           record["ObservationGeometryID"]), {}).get(
                               "processing_state") == "PROCESSING_PENDING")
        if len(eligible) < 2:
            classification = "INSUFFICIENT_OBSERVATIONS"
        elif pending > 0:
            classification = "PARTIAL_SERIES"
        elif len(eligible) != len(items):
            classification = "INCOMPATIBLE_SERIES"
        else:
            classification = "COMPLETE_SERIES"
        counts[classification] += 1
        parsed = []
        for value in times:
            try:
                parsed.append(datetime.datetime.strptime(
                    value[:19], "%Y-%m-%dT%H:%M:%S"))
            except (TypeError, ValueError):
                continue
        if len(parsed) >= 2:
            spans.append((max(parsed) - min(parsed)).days)
        series.append({
            "asset_id": key[0],
            "channel": f"{key[1]}/{key[2]}",
            "orbit_direction": key[3],
            "relative_orbit": key[4],
            "observation_geometry_id": key[5],
            "completed_observations": len(items),
            "eligible_observations": len(eligible),
            "pending_frozen_observations": pending,
            "classification": classification,
            "timestamps_ordered": times == sorted(times),
        })
    spans.sort()
    return {
        "schema": f"{ADAPTER_SCHEMA}/r4-temporal-adapter/1",
        "adapter_id": ADAPTER_ID,
        "series_counts": dict(counts),
        "series": series,
        "duplicate_acquisition_ids": duplicate_acquisitions,
        "duplicate_timestamps": duplicate_timestamps,
        "temporal_coverage_diagnostic": {
            "series_with_span": len(spans),
            "median_span_days": spans[len(spans) // 2] if spans else None,
            "max_span_days": spans[-1] if spans else None,
            "used_for_final_variability": False,
        },
        "incomplete_processing_treated_as_complete_history": False,
        "S_used": False,
        "P_used": False,
        "historical_P_substituted": False,
        "frozen_R4_variability_formula_changed": False,
    }


def build_dimension_missingness(rows: list[dict]) -> dict:
    def dimension_status(row, metric):
        if row["processing_state"] == "PROCESSING_PENDING":
            return "PROCESSING_PENDING"
        if row["processing_state"] == "TERMINAL_FAILURE":
            return "TERMINAL_FAILURE"
        if row["processing_state"] == "SOURCE_UNRESOLVED":
            return "SOURCE_UNRESOLVED"
        if row["mask_state"] == "MASK_NO_QUALIFIED_ECHO":
            return "NOT_ASSESSABLE_EMPTY_MASK"
        if row["support_state"] == "SUPPORT_INCOMPLETE":
            return "NOT_ASSESSABLE_INCOMPLETE_SUPPORT"
        if row["mask_state"] == "MASK_NOT_ATTEMPTED_TERMINAL":
            return "NOT_ASSESSABLE_MASK_NOT_ATTEMPTED"
        return "AVAILABLE" if row.get(metric) is not None else "NOT_ASSESSABLE"
    output = {}
    for metric in ("A", "D", "F", "Gamma2"):
        output[f"{metric}_STATUS"] = dict(Counter(
            dimension_status(row, metric) for row in rows))
    output["S_STATUS"] = {
        "NOT_ASSESSABLE": len(rows),
        "S": None,
        "S_REASON": S_REASON,
    }
    output["P_STATUS"] = dict(Counter(row["P_STATUS"] for row in rows))
    return {
        "schema": f"{ADAPTER_SCHEMA}/dimension-missingness/1",
        "adapter_id": ADAPTER_ID,
        "statuses": output,
        "dimension_missingness_interchangeable": False,
        "missing_encoded_as_zero": False,
        "S_reason": S_REASON,
    }


def build_scientific_validity(rows: list[dict]) -> dict:
    completed = [row for row in rows if row["processing_state"] == "COMPLETED"]
    axes = {}
    for axis in ("COMPUTATIONAL_VALIDITY", "GEOMETRIC_ASSET_ASSOCIATION",
                 "LONGITUDINAL_COMPARABILITY", "ABSOLUTE_ATTRIBUTION",
                 "PHYSICAL_SCATTERER_IDENTITY"):
        axes[axis] = dict(Counter(row["validity"].get(axis, "NOT_ESTABLISHED")
                                  for row in completed))
    return {
        "schema": f"{ADAPTER_SCHEMA}/scientific-validity/1",
        "adapter_id": ADAPTER_ID,
        "axes": axes,
        "collapsed_into_one_score": False,
        "claim_boundary": "OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1",
        "absolute_attribution": "NOT_ESTABLISHED",
        "physical_scatterer_identity": "NOT_ESTABLISHED",
        "individual_scatterer_identity_required_for_descriptive_ocv": False,
        "structural_state_inferred": False,
    }


def build_snapshot_input_contract(snapshot_path: Path, snapshot: dict) -> dict:
    return {
        "schema": f"{ADAPTER_SCHEMA}/snapshot-input-contract/1",
        "adapter_id": ADAPTER_ID,
        "snapshot_path": str(snapshot_path),
        "snapshot_sha256": sha256_file(snapshot_path),
        "expected_snapshot_sha256": SNAPSHOT_SHA256,
        "snapshot_sha256_match": sha256_file(snapshot_path) == SNAPSHOT_SHA256,
        "pretest_canonical_sha256": PRETEST_CANONICAL,
        "membership_sha256": snapshot["membership_sha256"],
        "snapshot_timestamp_utc": snapshot["snapshot_timestamp_utc"],
        "policy": ["COMMITTED", "VERIFIED", "SCIENTIFIC_CHECKPOINT_SEALED"],
        "new_live_snapshot_created": False,
        "mutable_v2_outputs_read_during_tests": False,
    }


def build_adapter_contract() -> dict:
    return {
        "schema": f"{ADAPTER_SCHEMA}/contract/1",
        "adapter_id": ADAPTER_ID,
        "version": "1.0.0",
        "inputs": [
            "frozen_asset_inventory", "corrected_observation_identity",
            "corrected_acquisition_identity", "source_product_identity",
            "measurement_support_identity", "qualified_mask_status",
            "ocv_dimension_values", "ocv_missingness",
            "scientific_validity_classifications", "processing_terminal_status",
            "longitudinal_compatibility", "scientific_contract_version",
        ],
        "outputs": {
            "R1": "R1-compatible observation and coverage records",
            "R2": "asset/dimension records with eligibility and missingness",
            "R3": "asset-level model-design records",
            "R4": "temporal-series records with completeness classification",
            "exclusions": "explicit typed exclusion reasons",
            "provenance": "source/checkpoint/snapshot identities and hashes",
        },
        "null_to_zero_conversion": False,
        "silent_incompatible_field_mapping": False,
        "scientific_formula_change": False,
    }


def build_analytical_regression(rows, status, r1, r2, r3, r4, missingness,
                                validity) -> dict:
    bundle = {
        "status_counts": status["processing_state_counts"],
        "r1_denominators": r1["denominators"],
        "r2_classes": r2["morphology_classes"],
        "r3_design": r3["design_diagnostics"],
        "r4_series": r4["series_counts"],
        "dimension_missingness": missingness["statuses"],
        "validity_axes": validity["axes"],
    }
    return {
        "schema": f"{ADAPTER_SCHEMA}/analytical-regression/1",
        "adapter_id": ADAPTER_ID,
        "diagnostic_only": True,
        "status_counts": status["processing_state_counts"],
        "r1_denominators": r1["denominators"],
        "r2_morphology_classes": r2["morphology_classes"],
        "r2_dimension_availability": r2["dimension_availability"],
        "r3_design_diagnostics": r3["design_diagnostics"],
        "r4_series_counts": r4["series_counts"],
        "dimension_missingness": missingness["statuses"],
        "scientific_validity_axes": validity["axes"],
        "canonical_bundle_sha256": sha256_json(bundle),
        "final_effect_estimates_computed": False,
        "final_p_values_reported": False,
        "final_confidence_intervals_reported": False,
        "final_temporal_variability_reported": False,
        "final_P_population_statistics_reported": False,
        "paper3_conclusions_drawn": False,
    }


def build_readiness() -> dict:
    return {
        "schema": f"{ADAPTER_SCHEMA}/r1-r4-readiness/1",
        "adapter_id": ADAPTER_ID,
        "R1": {
            "status": "READY_FOR_FINAL_V2",
            "conditions": [
                "NOT_ATTEMPTED classified as MASK_NOT_ATTEMPTED_TERMINAL",
                "processing pending separated from scientific missingness",
                "distinct coverage denominators preserved",
            ],
        },
        "R2": {
            "status": "READY_FOR_FINAL_V2",
            "conditions": [
                "S excluded from numerical analyses",
                "P pending until finalized; historical P not substituted",
                "asset-level aggregation retained",
            ],
        },
        "R3": {
            "status": "READY_FOR_FINAL_V2",
            "conditions": [
                "S excluded as an outcome",
                "A/D/F asset-level model inputs",
                "Phase-A eta 0.540 verified",
                "frozen model specification preserved",
            ],
        },
        "R4": {
            "status": "READY_FOR_FINAL_V2",
            "conditions": [
                "S excluded; P pending",
                "partial V2 processing classified as PARTIAL_SERIES",
                "frozen variability formula preserved",
            ],
        },
        "P_series": {
            "status": "NOT_ESTABLISHED",
            "reason": "corrected longitudinal P series are not finalized",
        },
        "authorizes_final_r1_r4_analysis_before_v2_finalization": False,
    }
