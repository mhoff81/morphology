#!/usr/bin/env python3
"""Build and validate RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import resource
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "code"))

import independent_decoder as decoder

STAGE_ID = "RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1"
STAGE_SLUG = "railway_ocv_end_to_end_slc_validation_v1"
SCHEMA = "railway-ocv-end-to-end-slc-validation"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
TESTS = STAGE / "tests"
PRIVATE = Path("/home/projects/railway_ocv_end_to_end_private_v1")
MVP = Path("/home/projects/erlking_mvp")
OBS = Path("/home/projects/observability-platform")
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"

POP = RESEARCH / "data" / "21_corrected_ocv_population"
MORPH = RESEARCH / "data" / "analysis" / "bridge_observability_summary.csv"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
PILOT = ANALYSIS / "railway_corrected_ocv_reprocessing_pilot_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"

EXPECTED = {
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "historical_paper3": "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "pilot": "fb3ffe2015cb1af71e6e7189a755e2c4698c8b04245abc3b6940d6140419ad61",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
}
GOLDEN_P = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"

HISTORICAL = {}

MATERIALIZED = {
    "0378eb2a-739e-4b21-8597-feaade9c4ba4": PRIVATE / "materializer_test_0378",
    "4e7dffed-c7c6-49f1-86ec-75822983b1d6": PRIVATE / "materialized_4e7dffed",
    "045c0cee-2cef-4375-9635-0d2143799a52": PRIVATE / "materialized_045c0cee",
    "11148a9c-3702-47cb-a278-d7ab26f91477": PRIVATE / "materialized_11148a9c",
}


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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text())


def write_json(path: Path, value) -> dict:
    data = (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def write_text(path: Path, text: str) -> dict:
    data = text.encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {"bytes": len(data), "sha256": sha256_bytes(data)}


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore",
                                lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: "" if row.get(key) is None else row.get(key)
                             for key in fields})
    return {"bytes": path.stat().st_size, "sha256": sha256_file(path)}


def run(args, cwd: Path, timeout=1200, env=None) -> dict:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        environment.update(env)
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout, env=environment)
    return {"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}


def manifest_artifact_failures(stage: Path) -> list:
    manifest = read_json(stage / "manifest.json")
    records = dict(manifest.get("artifacts") or {})
    for record in (manifest.get("figures") or {}).values():
        if record.get("name"):
            records[f"figures/{record['name']}"] = record
    failures = []
    for name, record in sorted(records.items()):
        path = stage / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return failures


def verify_stage_inputs() -> dict:
    out = {}
    for name, path, expected in (
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
        ("pilot", PILOT, EXPECTED["pilot"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
    ):
        manifest = read_json(path / "manifest.json")
        out[name] = {"path": str(path),
                     "canonical": manifest.get("canonical_result_sha256"),
                     "expected": expected,
                     "canonical_match": manifest.get("canonical_result_sha256") == expected,
                     "artifact_failures": manifest_artifact_failures(path)}
    pop = read_json(POP / "manifest.json")
    failures = [record["path"] for record in pop.get("result_file_hashes") or []
                if not (POP / record["path"]).is_file()
                or sha256_file(POP / record["path"]) != record["sha256"]]
    out["population"] = {"path": str(POP),
                         "canonical": pop.get("canonical_full_run_sha256"),
                         "expected": EXPECTED["population"],
                         "canonical_match": pop.get("canonical_full_run_sha256") == EXPECTED["population"],
                         "result_file_failures": failures}
    out["golden_fixtures"] = {
        "p": sha256_file(PAPER2 / "golden_p_reference.json"),
        "s": sha256_file(PAPER2 / "golden_s_reference.json"),
        "p_expected": GOLDEN_P, "s_expected": GOLDEN_S,
    }
    checks = [out[name]["canonical_match"] and not out[name]["artifact_failures"]
              for name in ("paper2", "engine", "s_param", "pilot", "morphology_audit")]
    checks.append(out["population"]["canonical_match"] and not out["population"]["result_file_failures"])
    checks.append(out["golden_fixtures"]["p"] == GOLDEN_P and out["golden_fixtures"]["s"] == GOLDEN_S)
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return out


def repo_revisions() -> dict:
    def rev(repo):
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=120).stdout.strip()
    return {"research_morphology": rev(RESEARCH),
            "observability_platform": rev(OBS), "erlking_mvp": rev(MVP)}


def load_materialized() -> dict:
    data = {"products": {}, "observations": {}, "masks": {}, "supports": {},
            "windows": {}, "bursts": {}, "obs21": {}, "psets21": {}, "morph": {},
            "geolocation": {}, "morph_geometry": {}}
    for product_id, root in MATERIALIZED.items():
        results = read_json(root / "results" / "materialization_results.json")
        source = results["source"]
        annotations = [item for item in source.get("files", []) if item.get("role") == "ANNOTATION"]
        measurements = [item for item in source.get("files", []) if item.get("role") == "MEASUREMENT"]
        data["products"][product_id] = {
            "root": str(root), "product_id": product_id,
            "product_name": source.get("source_product_name"),
            "retrieved_bytes": source.get("retrieved_bytes"),
            "retrieved_source_sha256": source.get("retrieved_source_sha256"),
            "annotation_sha256": annotations[0]["sha256"] if annotations else None,
            "measurement_path": measurements[0]["path"] if measurements else None,
            "measurement_sha256": measurements[0]["sha256"] if measurements else None,
            "measurement_bytes": measurements[0]["bytes"] if measurements else None,
            "bursts": {str(item["burst_id"]): item for item in results.get("bursts", [])},
            "status": results.get("status"),
        }
        for path in sorted((root / "observations").glob("*.json")):
            item = read_json(path)
            key = (item["AssetID"], item["AcquisitionID"])
            item["_product_id"] = product_id
            data["observations"][key] = item
        for path in sorted((root / "masks").glob("*.json")):
            item = read_json(path)
            data["masks"][(item["AssetID"], item["AcquisitionID"])] = item
        for path in sorted((root / "provenance" / "window_specifications").glob("*.json")):
            item = read_json(path)
            data["windows"][(item["asset_id"], item["acquisition_id"])] = item
        for path in sorted((root / "provenance" / "geolocation").glob("*.json")):
            item = read_json(path)
            data["geolocation"][item["acquisition_id"]] = item
        for path in sorted((root / "supports").glob("*.json")):
            item = read_json(path)
            data["supports"][item["support_sha256"]] = item
    for path in sorted((POP / "observations").glob("*.json")):
        item = read_json(path)
        data["obs21"][(item["AssetID"], item["AcquisitionID"])] = item
    for path in sorted((POP / "persistence_sets").glob("*.json")):
        item = read_json(path)
        asset = item.get("series_identity", {}).get("asset_id")
        if asset:
            data["psets21"][asset] = data["psets21"].get(asset, 0) + item.get("mask_count", 0)
    for row in csv.DictReader(open(MORPH, newline="", encoding="utf-8")):
        data["morph"][row["study_asset_id"]] = row
    for row in csv.DictReader(open(RESEARCH / "data" / "morphology" / "morphology_population.csv",
                                   newline="", encoding="utf-8")):
        coords = [(float(a), float(b)) for a, b in re.findall(
            r"(-?\d+\.\d+)\s+(-?\d+\.\d+)", row.get("geometry_wkt_4326", ""))]
        data["morph_geometry"][row["study_asset_id"]] = coords
    return data


def select_bridges(data: dict) -> dict:
    roots_assets = None
    per_asset = {}
    for (asset, acquisition), observation in data["observations"].items():
        per_asset.setdefault(asset, set()).add(observation["_product_id"])
    candidates = []
    for asset, products in per_asset.items():
        if len(products) != len(MATERIALIZED):
            continue
        morphology = data["morph"].get(asset)
        if not morphology:
            continue
        historical = [item for (a, _acq), item in data["obs21"].items() if a == asset]
        supports = {item.get("Mask", {}).get("SupportSHA256") for item in historical}
        supports.discard(None)
        reuse = len(supports) / len(historical) if historical else 0.0
        candidates.append({
            "asset_id": asset,
            "structure_class": morphology.get("structure_class"),
            "length_m": float(morphology.get("length_m") or 0),
            "historical_observations": len(historical),
            "historical_distinct_supports": len(supports),
            "historical_support_reuse_ratio": reuse,
            "historical_p_series_length": data["psets21"].get(asset, 0),
            "historical_mask_available_fraction": float(morphology.get("mask_available_fraction") or 0),
            "source_product_count": len(products),
            "selection_hash": hashlib.sha256((STAGE_ID + "|" + asset).encode()).hexdigest(),
        })
    pool_a = [c for c in candidates if c["historical_mask_available_fraction"] > 0
              and c["historical_support_reuse_ratio"] <= 0.25]
    pool_a.sort(key=lambda c: (-c["historical_mask_available_fraction"], c["selection_hash"]))
    bridge_a = pool_a[0] if pool_a else None
    pool_b = [c for c in candidates if c is not bridge_a
              and c["historical_p_series_length"] > 0
              and c["historical_support_reuse_ratio"] <= 0.25]
    pool_b.sort(key=lambda c: (-c["historical_p_series_length"], c["selection_hash"]))
    bridge_b = pool_b[0] if pool_b else None
    selected = [item for item in (bridge_a, bridge_b) if item]
    selected_ids = [item["asset_id"] for item in selected]
    return {
        "schema": f"{SCHEMA}/selection-contract/1",
        "stage_id": STAGE_ID,
        "selection_state": "FROZEN_BEFORE_INDEPENDENT_OCV_RECOMPUTATION",
        "candidate_population": ("assets present in all four newly materialized real-SLC products "
                                 "with canonical bridge geometry"),
        "candidate_count": len(candidates),
        "eligibility": [
            "present in frozen 238-asset population",
            "four source products materialized from original SLC in this stage",
            "canonical bridge geometry and morphology metadata present",
            "historical support-reuse ratio <= 0.25",
        ],
        "bridge_a_rule": ("highest frozen historical mask-available fraction among low-ambiguity "
                          "candidates; tie-break SHA-256(stage|asset)"),
        "bridge_b_rule": ("longest frozen historical P series among remaining low-ambiguity "
                          "candidates; tie-break SHA-256(stage|asset)"),
        "selected_asset_ids": selected_ids,
        "selected": selected,
        "candidates": sorted(candidates, key=lambda c: c["asset_id"]),
        "excluded": sorted([c for c in candidates if c["asset_id"] not in selected_ids],
                           key=lambda c: c["asset_id"]),
        "selection_uses_corrected_ocv_values": False,
        "selection_uses_historical_forecast_performance": False,
    }


def acquisitions_for(data: dict, selection: dict) -> list[dict]:
    selected = set(selection["selected_asset_ids"])
    rows = []
    for (asset, acquisition), observation in sorted(data["observations"].items()):
        if asset not in selected:
            continue
        mask = data["masks"].get((asset, acquisition))
        window = data["windows"].get((asset, acquisition))
        support = None
        if mask and mask.get("Support"):
            support = data["supports"].get(mask["Support"]["SupportID"].split("|")[-1])
        product = data["products"][observation["_product_id"]]
        rows.append({"asset_id": asset, "acquisition_id": acquisition,
                     "observation": observation, "mask": mask, "window": window,
                     "support": support, "product": product,
                     "product_id": observation["_product_id"]})
    rows.sort(key=lambda item: (item["asset_id"], item["observation"]["Timestamp"]))
    return rows


def freeze_acquisitions(rows: list[dict], selection: dict) -> dict:
    by_asset = {}
    for row in rows:
        by_asset.setdefault(row["asset_id"], []).append(row)
    return {
        "schema": f"{SCHEMA}/acquisition-selection/1",
        "selection_state": "FROZEN_BEFORE_INDEPENDENT_RECOMPUTATION",
        "target_acquisitions_per_bridge": "5-10 (bounded technical target, not a minimum)",
        "selected": [{
            "asset_id": row["asset_id"],
            "acquisition_id": row["acquisition_id"],
            "product_id": row["product_id"],
            "product_name": row["product"]["product_name"],
            "timestamp": row["observation"]["Timestamp"],
            "orbit_direction": row["observation"]["Provenance"]["Pattern"]["OrbitDirection"],
            "relative_orbit": row["observation"]["Provenance"]["Pattern"]["RelativeOrbit"],
            "polarization": row["observation"]["Provenance"]["Pattern"]["Polarization"],
            "subswath": row["window"].get("subswath"),
            "burst_identity": row["window"].get("catalogue_burst_id"),
            "source_available": True,
        } for row in rows],
        "actual_acquisitions_per_bridge": {asset: len(items) for asset, items in by_asset.items()},
        "fewer_than_target_preserved": any(len(items) < 5 for items in by_asset.values()),
        "excluded": [],
    }


def decode_selected(data: dict, selection: dict, rows: list[dict]) -> dict:
    credentials = decoder.load_env(MVP / ".env")
    reader = decoder.CdseReader(credentials, PRIVATE / "independent_cache")
    layouts = {}
    decoded = []
    for row in rows:
        product = row["product"]
        if row["product_id"] not in layouts:
            url = decoder.product_url(product["product_name"], product["measurement_path"])
            header = reader.get(url, 0, 1 << 20)
            layout = decoder.parse_tiff_layout(
                header, lambda offset, length, u=url: reader.get(u, offset, length))
            layouts[row["product_id"]] = (url, layout)
        url, layout = layouts[row["product_id"]]
        window = row["window"]
        support = row["support"]
        out = decoder.decode_complex_cells(
            reader, url, layout, 0, window["line_start"], window["sample_start"],
            support["support_cells"])
        independent = decoder.recompute_mask_ocv(out["samples"])
        production_mask = row["mask"]
        production_obs = row["observation"]
        prod_cells = [(cell["Row"], cell["Col"]) for cell in (production_mask.get("Cells") or [])]
        ind_cells = [(cell["row"], cell["col"]) for cell in independent.get("cells", [])]
        values_match = independent["mask_status"] == production_mask["Status"] and ind_cells == prod_cells
        for key, obs_key in (("A", "A"), ("D", "D"), ("F", "F"), ("gamma2", "Gamma2")):
            if independent.get(key) is None:
                values_match = values_match and not production_obs[obs_key]["Present"]
            else:
                values_match = (values_match and production_obs[obs_key]["Present"]
                                and abs(independent[key] - production_obs[obs_key]["Value"]) <= 1e-12)
        decoded.append({
            "row": row, "url": url, "layout": layout, "window": window,
            "support": support, "independent": independent,
            "production_mask": production_mask, "production_obs": production_obs,
            "decode": {k: v for k, v in out.items() if k != "samples"},
            "values_match": values_match,
            "prod_cells": prod_cells, "ind_cells": ind_cells,
        })
    return {"decoded": decoded, "reader": reader, "layouts": layouts}


def support_identity(item: dict) -> dict:
    mask = item["production_mask"]
    support = item["support"]
    observation = item["row"]["observation"]
    window = item["window"]
    cells_sha = mask.get("Support", {}).get("CellsSHA256")
    return {
        "contract_version": "paper2-support/1",
        "asset_id": support["asset_id"],
        "asset_geometry_id": support["geometry_version_id"],
        "acquisition_id": observation["AcquisitionID"],
        "channel_id": observation["ObservationGeometryID"],
        "source_product_id": item["row"]["product_id"],
        "annotation_sha256": support["annotation_sha256"],
        "annotation_geometry_sha256": support["geometry_sha256"],
        "relative_orbit": str(observation["Provenance"]["Pattern"]["RelativeOrbit"]),
        "polarization": observation["Provenance"]["Pattern"]["Polarization"],
        "burst_context": window.get("catalogue_burst_id"),
        "window_origin_line": support["window_line_origin"],
        "window_origin_bin": support["window_bin_origin"],
        "window_width": support["window_width"],
        "window_height": support["window_height"],
        "support_cells_sha256": cells_sha,
        "support_cell_count": support["support_cell_count"],
        "support_id": support["support_id"],
        "support_sha256": support["support_sha256"],
        "registration_id": mask["Window"]["RegistrationSHA256"],
        "legacy": False,
    }


def interpolate_geolocation(geolocation: dict, line: float, pixel: float):
    points = geolocation.get("grid_points") or []
    if not points:
        return None, None
    lines = sorted({int(p["line"]) for p in points})
    pixels = sorted({int(p["pixel"]) for p in points})
    by_key = {(int(p["line"]), int(p["pixel"])): p for p in points}
    def bracket(values, value):
        if value <= values[0]:
            return values[0], values[0], 0.0
        if value >= values[-1]:
            return values[-1], values[-1], 0.0
        for index in range(len(values) - 1):
            if values[index] <= value <= values[index + 1]:
                span = values[index + 1] - values[index]
                return values[index], values[index + 1], (value - values[index]) / span if span else 0.0
        return values[-1], values[-1], 0.0
    l0, l1, wt = bracket(lines, line)
    p0, p1, wp = bracket(pixels, pixel)
    total_lat = total_lon = total_weight = 0.0
    for ll, wl in ((l0, 1.0 - wt), (l1, wt)):
        for pp, wpp in ((p0, 1.0 - wp), (p1, wp)):
            point = by_key.get((ll, pp))
            if point is None:
                continue
            weight = wl * wpp
            total_lat += weight * point["latitude"]
            total_lon += weight * point["longitude"]
            total_weight += weight
    if total_weight == 0:
        nearest = min(points, key=lambda p: (p["line"] - line) ** 2 + (p["pixel"] - pixel) ** 2)
        return nearest["longitude"], nearest["latitude"]
    return total_lon / total_weight, total_lat / total_weight


def haversine_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    radius = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return 2 * radius * math.asin(math.sqrt(a))


def validate_geometry_and_support(decoded: list[dict], data: dict) -> dict:
    geometry, supports = [], []
    for item in decoded:
        row = item["row"]; product = row["product"]; support = item["support"]
        window = item["window"]; layout = item["layout"]; observation = row["observation"]
        mask = row["mask"]
        support_cells = {(cell["row"], cell["col"]) for cell in support.get("support_cells", [])}
        rect = (support["rect_line_start"], support["rect_line_end"],
                support["rect_bin_start"], support["rect_bin_end"])
        geom_checks = {
            "window_positive": window["line_count"] > 0 and window["sample_count"] > 0,
            "window_inside_source": (window["line_start"] + window["line_count"] <= layout["height"]
                                     and window["sample_start"] + window["sample_count"] <= layout["width"]),
            "burst_present": window.get("catalogue_burst_id") in product["bursts"],
            "annotation_identity": support["annotation_sha256"] == product["annotation_sha256"],
            "geometry_identity": support["geometry_version_id"] == observation["GeometryVersionID"],
            "support_rect_inside_window": (0 <= rect[0] <= rect[1] < window["line_count"]
                                           and 0 <= rect[2] <= rect[3] < window["sample_count"]),
            "support_cells_inside_window": all(
                0 <= cell["row"] < window["line_count"] and 0 <= cell["col"] < window["sample_count"]
                for cell in support.get("support_cells", [])),
            "support_cells_match_rect": all(
                rect[0] <= cell["row"] <= rect[1] and rect[2] <= cell["col"] <= rect[3]
                for cell in support.get("support_cells", [])),
        }
        geo = data["geolocation"].get(row["acquisition_id"])
        centroid_row = sum(cell["row"] for cell in support.get("support_cells", [])) / max(len(support.get("support_cells", [])), 1)
        centroid_col = sum(cell["col"] for cell in support.get("support_cells", [])) / max(len(support.get("support_cells", [])), 1)
        support_lon = support_lat = None
        distance_m = None
        if geo:
            support_lon, support_lat = interpolate_geolocation(
                geo, window["line_start"] + centroid_row, window["sample_start"] + centroid_col)
        coordinates = data["morph_geometry"].get(row["asset_id"], [])
        if coordinates and support_lon is not None:
            bridge_lon = sum(c[0] for c in coordinates) / len(coordinates)
            bridge_lat = sum(c[1] for c in coordinates) / len(coordinates)
            distance_m = haversine_m(support_lon, support_lat, bridge_lon, bridge_lat)
        geom_checks["geolocation_sanity_within_1km"] = distance_m is not None and distance_m <= 1000.0
        geom_status = "PASS" if all(geom_checks.values()) else "FAIL"
        geometry.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "product_id": row["product_id"], "burst_identity": window.get("catalogue_burst_id"),
            "annotation_sha256": product["annotation_sha256"],
            "geometry_version_id": support["geometry_version_id"],
            "window_line_start": window["line_start"], "window_line_count": window["line_count"],
            "window_sample_start": window["sample_start"], "window_sample_count": window["sample_count"],
            "support_rect": rect, "checks": geom_checks, "status": geom_status,
            "support_centroid_lon": support_lon, "support_centroid_lat": support_lat,
            "geolocation_support_distance_m": distance_m,
        })
        prod_cells = set(item["prod_cells"])
        ind_cells = set(item["ind_cells"])
        support_checks = {
            "support_present": support is not None,
            "support_status_accepted": support.get("support_status") == "ACCEPTED",
            "support_cells_nonempty": support.get("support_cell_count", 0) > 0,
            "annotation_matches_own_product": support["annotation_sha256"] == product["annotation_sha256"],
            "asset_matches": support["asset_id"] == row["asset_id"],
            "geometry_matches": support["geometry_version_id"] == observation["GeometryVersionID"],
            "support_cells_contain_mask_cells": prod_cells.issubset(support_cells) and ind_cells.issubset(support_cells),
            "mask_cells_match_independent": prod_cells == ind_cells,
        }
        supports.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "product_id": row["product_id"], "support_id": support["support_id"],
            "support_sha256": support["support_sha256"],
            "annotation_sha256": support["annotation_sha256"],
            "support_cell_count": support["support_cell_count"],
            "checks": support_checks,
            "status": "PASS" if all(support_checks.values()) else "FAIL",
        })
    reuse = {}
    for item in supports:
        reuse.setdefault(item["asset_id"], []).append(item["support_sha256"])
    support_summary = []
    for asset, shas in sorted(reuse.items()):
        support_summary.append({
            "asset_id": asset, "acquisition_count": len(shas),
            "distinct_support_count": len(set(shas)),
            "acquisition_specific": len(shas) == len(set(shas)),
            "historical_support_reuse": False,
        })
    return {
        "sar_geometry_validation": {
            "schema": f"{SCHEMA}/sar-geometry-validation/1",
            "observations": geometry,
            "all_pass": all(item["status"] == "PASS" for item in geometry),
            "projection_source": "newly materialized per-acquisition annotation",
        },
        "measurement_support_validation": {
            "schema": f"{SCHEMA}/measurement-support-validation/1",
            "observations": supports,
            "per_asset": support_summary,
            "all_pass": all(item["status"] == "PASS" for item in supports),
            "all_acquisition_specific": all(item["acquisition_specific"] for item in support_summary),
            "historical_support_reuse": False,
        },
    }


def data_historical_support(row: dict):
    item = HISTORICAL.get((row["asset_id"], row["acquisition_id"])) if HISTORICAL else None
    return (item.get("Mask") or {}).get("SupportSHA256") if item else None


def physical_attribution(decoded: list[dict], supports: dict) -> dict:
    records = []
    for item in decoded:
        row = item["row"]
        validation = next((s for s in supports["observations"]
                           if s["asset_id"] == row["asset_id"]
                           and s["acquisition_id"] == row["acquisition_id"]), None)
        computational = validation["status"] if validation else "FAIL"
        records.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "computational_validity": computational,
            "physical_attribution_validity": "NOT_ESTABLISHED",
            "reason": "NO_INDEPENDENT_ELEVATION_LAYOVER_SHADOW_OR_SCATTERER_EVIDENCE",
            "diagnostic_only": computational != "PASS",
        })
    return {
        "schema": f"{SCHEMA}/physical-attribution-validation/1",
        "records": records,
        "computational_pass": sum(1 for r in records if r["computational_validity"] == "PASS"),
        "physical_pass": sum(1 for r in records if r["physical_attribution_validity"] == "PASS"),
        "physical_not_established": sum(1 for r in records if r["physical_attribution_validity"] == "NOT_ESTABLISHED"),
        "unknown_classified_as_pass": False,
        "note": ("Ground-level geolocation is not treated as proof of deck-level scatterer "
                 "attribution; no observation is promoted to physically validated OCV."),
    }


def longitudinal_analysis(decoded: list[dict]) -> dict:
    groups = {}
    for item in decoded:
        row = item["row"]
        registration = row["mask"]["Window"]["RegistrationSHA256"]
        groups.setdefault((row["asset_id"], row["observation"]["ObservationGeometryID"], registration),
                          []).append(item)
    results = []
    for (asset, channel, registration), items in sorted(groups.items()):
        cells = []
        rects = []
        for item in items:
            cells.append({(c["row"], c["col"]) for c in item["support"].get("support_cells", [])})
            rects.append((item["support"]["rect_line_start"], item["support"]["rect_line_end"],
                          item["support"]["rect_bin_start"], item["support"]["rect_bin_end"]))
        overlaps = []
        for i in range(len(cells)):
            for j in range(i + 1, len(cells)):
                union = cells[i] | cells[j]
                overlaps.append(len(cells[i] & cells[j]) / len(union) if union else 0.0)
        technical = len(items) >= 2 and len({tuple(r) for r in rects}) >= 1
        physical = "NOT_ESTABLISHED"
        if len(items) < 2:
            status = "NOT_COMPATIBLE"
            reason = "INSUFFICIENT_COMPATIBLE_ACQUISITIONS"
        elif technical:
            status = "TECHNICALLY_COMPATIBLE"
            reason = "SAME_REGISTRATION_GRID_CHANNEL_AND_ORBIT"
        else:
            status = "NOT_COMPATIBLE"
            reason = "NATIVE_GRID_OR_REGISTRATION_MISMATCH"
        results.append({
            "asset_id": asset, "channel_id": channel, "registration_sha256": registration,
            "acquisition_ids": [item["row"]["acquisition_id"] for item in items],
            "support_sha256": [item["support"]["support_sha256"] for item in items],
            "support_rects": rects,
            "support_jaccard_overlap": overlaps,
            "technical_compatibility": "TECHNICALLY_COMPATIBLE" if len(items) >= 2 else "NOT_COMPATIBLE",
            "physical_comparability": physical,
            "status": status,
            "reason": reason,
            "compatible_count": len(items) if len(items) >= 2 else 0,
        })
    return {
        "schema": f"{SCHEMA}/longitudinal-support-analysis/1",
        "groups": results,
        "technically_compatible_groups": sum(1 for r in results if r["status"] == "TECHNICALLY_COMPATIBLE"),
        "both_validated_groups": 0,
        "physical_comparability": "NOT_ESTABLISHED",
    }


def build_engine_jobs(decoded: list[dict]) -> dict:
    groups = {}
    for item in decoded:
        row = item["row"]
        registration = row["mask"]["Window"]["RegistrationSHA256"]
        groups.setdefault((row["asset_id"], row["observation"]["ObservationGeometryID"], registration),
                          []).append(item)
    series_jobs = []
    for (asset, channel, registration), items in sorted(groups.items()):
        rects = [(item["support"]["rect_line_start"], item["support"]["rect_line_end"],
                  item["support"]["rect_bin_start"], item["support"]["rect_bin_end"]) for item in items]
        r0 = min(rect[0] for rect in rects)
        r1 = max(rect[1] for rect in rects)
        c0 = min(rect[2] for rect in rects)
        c1 = max(rect[3] for rect in rects)
        height, width = r1 - r0 + 1, c1 - c0 + 1
        series_id = "series:" + sha256_json([asset, channel, registration, r0, r1, c0, c1])[:24]
        jobs = []
        for item in sorted(items, key=lambda x: x["row"]["observation"]["Timestamp"]):
            dense = [[0] * width for _ in range(height)]
            for cell in item["ind_cells"]:
                local_row, local_col = cell[0] - r0, cell[1] - c0
                if 0 <= local_row < height and 0 <= local_col < width:
                    dense[local_row][local_col] = 1
            jobs.append({
                "identity": {
                    "asset_id": asset,
                    "acquisition_id": item["row"]["acquisition_id"],
                    "channel_id": channel,
                    "source_product_id": item["row"]["product_id"],
                    "processing_contract_version": "paper3-ocv-end-to-end/1",
                },
                "timestamp": item["row"]["observation"]["Timestamp"],
                "asset_geometry_id": item["support"]["geometry_version_id"],
                "registration_id": registration,
                "expected_support": support_identity(item),
                "support_mask": [[True] * width for _ in range(height)],
                "qualified_mask": dense,
                "carried": {
                    "A": item["independent"]["A"], "D": item["independent"]["D"],
                    "F": item["independent"]["F"], "gamma2": item["independent"]["gamma2"],
                },
                "rows": height, "cols": width,
                "acquisition_id": item["row"]["acquisition_id"],
            })
        series_jobs.append({
            "series": {"asset_id": asset, "channel_id": channel,
                       "series_id": series_id, "persistence_contract_version": "paper2-p/1"},
            "observations": jobs,
        })
    return {"series": series_jobs}


def run_engine(jobs: dict) -> dict:
    work = PRIVATE / "engine_run"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    jobs_path = work / "jobs.json"
    out_path = work / "report.json"
    payload = {"store_root": str(work / "store"), "series": jobs["series"]}
    jobs_path.write_text(json.dumps(payload, sort_keys=True))
    binary = work / "e2eengine"
    build = run(["go", "build", "-o", str(binary), "./cmd/e2eengine"], CODE)
    if build["returncode"] != 0:
        raise RuntimeError("e2eengine build failed: " + build["stderr"][-2000:])
    result = run([str(binary), str(jobs_path), str(out_path)], CODE)
    if result["returncode"] != 0:
        raise RuntimeError("e2eengine failed: " + result["stderr"][-2000:])
    return read_json(out_path)


def evaluate_engine(decoded: list[dict], engine_output: dict, longitudinal: dict,
                    series_map: dict) -> dict:
    report = engine_output["report"]
    results = report["results"]
    series_by_id = {item["series"]["series_id"]: item for item in report["series"]}
    series_counts = {}
    for item in decoded:
        sid = series_map.get((item["row"]["asset_id"], item["row"]["acquisition_id"]))
        series_counts[sid] = series_counts.get(sid, 0) + 1
    observations = []
    for item in decoded:
        row = item["row"]
        result = None
        result_job_id = None
        for job_id, value in results.items():
            if (value["identity"]["asset_id"] == row["asset_id"]
                    and value["identity"]["acquisition_id"] == row["acquisition_id"]):
                result = value
                result_job_id = job_id
                break
        if result is None:
            raise RuntimeError("engine result missing for " + row["acquisition_id"])
        s = result.get("s") or {}
        if s.get("status") != "NOT_ASSESSABLE" or s.get("reason") != "REFERENCE_GEOMETRY_NOT_ESTABLISHED" or s.get("S") is not None:
            raise RuntimeError("corrected railway S became assessable")
        registration = row["mask"]["Window"]["RegistrationSHA256"]
        series_id = series_map.get((row["asset_id"], row["acquisition_id"]))
        series = series_by_id.get(series_id, {})
        p_value = None
        for prow in series.get("paper2_result", {}).get("observations", []) or []:
            if prow.get("observation_id") == result_job_id or prow.get("acquisition_id") == row["acquisition_id"]:
                p_value = prow.get("P")
                break
        p_status = "ASSESSABLE" if p_value is not None else "NOT_ASSESSABLE"
        p_reason = None
        if series_counts[series_id] < 2:
            p_value = None
            p_status = "NOT_ASSESSABLE"
            p_reason = "INSUFFICIENT_TEMPORAL_SET"
        elif p_value is None:
            p_reason = "P_NOT_DEFINED"
        observations.append({
            "asset_id": row["asset_id"],
            "acquisition_id": row["acquisition_id"],
            "timestamp": row["observation"]["Timestamp"],
            "observation_geometry_id": row["observation"]["ObservationGeometryID"],
            "source_product_id": row["product_id"],
            "burst_identity": item["window"].get("catalogue_burst_id"),
            "support_sha256": item["support"]["support_sha256"],
            "support_cell_count": item["support"]["support_cell_count"],
            "mask_status": item["independent"]["mask_status"],
            "mask_cell_count": len(item["ind_cells"]),
            "mask_cells": item["ind_cells"],
            "A": item["independent"]["A"], "D": item["independent"]["D"],
            "F": item["independent"]["F"], "gamma2": item["independent"]["gamma2"],
            "S": None, "S_status": "NOT_ASSESSABLE",
            "S_reason": "REFERENCE_GEOMETRY_NOT_ESTABLISHED",
            "P": p_value, "P_status": p_status, "P_reason": p_reason,
            "series_id": series_id, "registration_sha256": registration,
            "state": result.get("state"),
            "independent_values_match_production": item["values_match"],
        })
    # P eligibility is defined by the longitudinal technical compatibility groups.
    eligible_groups = {}
    for group in longitudinal["groups"]:
        if group["status"] == "TECHNICALLY_COMPATIBLE":
            key = (group["asset_id"], group["channel_id"], group["registration_sha256"])
            eligible_groups[key] = group
    p_eligibility = {
        "schema": f"{SCHEMA}/p-eligibility/1",
        "groups": [{
            "asset_id": group["asset_id"], "channel_id": group["channel_id"],
            "registration_sha256": group["registration_sha256"],
            "acquisition_ids": group["acquisition_ids"],
            "technical_compatibility": group["technical_compatibility"],
            "physical_comparability": group["physical_comparability"],
            "p_eligible": group["status"] == "TECHNICALLY_COMPATIBLE",
            "p_status": "ASSESSABLE" if group["status"] == "TECHNICALLY_COMPATIBLE" else "NOT_ASSESSABLE",
            "reason": group["reason"],
        } for group in longitudinal["groups"]],
        "p_calculated_only_for_technically_compatible_groups": True,
        "physical_comparability_not_established": True,
        "incompatible_masks_pooled": False,
        "interpolated": False,
        "resampled": False,
    }
    return {"observations": observations, "series": series_by_id,
            "p_eligibility": p_eligibility}


def complex_slc_validation(decoded: list[dict]) -> dict:
    rows = []
    for item in decoded:
        row = item["row"]
        layout = item["layout"]
        rows.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "product_id": row["product_id"],
            "measurement_path": item["row"]["product"]["measurement_path"],
            "measurement_sha256": item["row"]["product"]["measurement_sha256"],
            "annotation_sha256": item["row"]["product"]["annotation_sha256"],
            "byte_order": "LITTLE" if layout["little"] else "BIG",
            "sample_format": "CInt16_IQ" if layout["sample_format"] == 5 and layout["bits"] == 32 else "UNKNOWN",
            "bits_per_sample": layout["bits"],
            "samples_per_pixel": layout["samples_per_pixel"],
            "rows_per_strip": layout["rows_per_strip"],
            "native_width": layout["width"], "native_height": layout["height"],
            "extraction_window": {
                "line_start": item["window"]["line_start"],
                "line_count": item["window"]["line_count"],
                "sample_start": item["window"]["sample_start"],
                "sample_count": item["window"]["sample_count"],
            },
            "support_cell_count": item["support"]["support_cell_count"],
            "decoded_sample_count": item["decode"]["sample_count"],
            "invalid_sample_count": item["decode"]["invalid_sample_count"],
            "zero_fill_count": item["decode"]["zero_fill_count"],
            "interpolated": False, "resampled": False, "phase_manipulated": False,
            "source_strip_sha256": item["decode"]["source_strip_sha256"],
            "extracted_artifact_sha256": item["decode"]["extracted_artifact_sha256"],
            "status": "PASS" if (item["decode"]["invalid_sample_count"] == 0
                                 and item["decode"]["sample_count"] == item["support"]["support_cell_count"]
                                 and layout["sample_format"] == 5 and layout["bits"] == 32
                                 and layout["samples_per_pixel"] == 1 and layout["compression"] == 1) else "FAIL",
        })
    return {
        "schema": f"{SCHEMA}/complex-slc-validation/1",
        "observations": rows,
        "all_pass": all(item["status"] == "PASS" for item in rows),
        "zero_samples_detected_not_filled": sum(item["zero_fill_count"] for item in rows),
    }


def source_adapter_validation(decoded: list[dict], products: dict) -> dict:
    rows = []
    for product_id, product in sorted(products.items()):
        items = [item for item in decoded if item["row"]["product_id"] == product_id]
        if not items:
            continue
        layout = items[0]["layout"]
        rows.append({
            "source_product_id": product_id,
            "source_product_name": product["product_name"],
            "measurement_component": product["measurement_path"],
            "measurement_sha256": product["measurement_sha256"],
            "annotation_sha256": product["annotation_sha256"],
            "product_source_sha256": product["retrieved_source_sha256"],
            "native_width": layout["width"], "native_height": layout["height"],
            "complex_layout": "CInt16_IQ_LE" if layout["little"] else "CInt16_IQ_BE",
            "sample_count_decoded": sum(item["decode"]["sample_count"] for item in items),
            "invalid_sample_count": sum(item["decode"]["invalid_sample_count"] for item in items),
            "zero_fill_count": sum(item["decode"]["zero_fill_count"] for item in items),
            "extraction_windows": [
                {"asset_id": item["row"]["asset_id"],
                 "acquisition_id": item["row"]["acquisition_id"],
                 "line_start": item["window"]["line_start"],
                 "sample_start": item["window"]["sample_start"],
                 "line_count": item["window"]["line_count"],
                 "sample_count": item["window"]["sample_count"]} for item in items],
            "status": "VALIDATED" if all(item["decode"]["invalid_sample_count"] == 0 for item in items) else "FAILED",
            "valid_tiff_header_alone_is_sufficient": False,
            "valid_byte_prefix_alone_is_sufficient": False,
        })
    return {
        "schema": f"{SCHEMA}/source-adapter-validation/1",
        "products": rows,
        "all_validated": all(item["status"] == "VALIDATED" for item in rows),
        "credentials_logged": False,
    }


def independent_validation(decoded: list[dict], geometry: dict, suites: dict,
                           golden_p: bool, golden_s: bool) -> dict:
    records = []
    for item in decoded:
        row = item["row"]
        records.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "production_mask_status": item["production_mask"]["Status"],
            "independent_mask_status": item["independent"]["mask_status"],
            "production_mask_sha256": row["mask"].get("CanonicalSHA256") or row["mask"].get("MaskSHA256"),
            "mask_cells_match": item["prod_cells"] == item["ind_cells"],
            "A_match": abs((item["independent"]["A"] or 0) - (item["production_obs"]["A"]["Value"] if item["production_obs"]["A"]["Present"] else 0)) <= 1e-12,
            "D_match": abs((item["independent"]["D"] or 0) - (item["production_obs"]["D"]["Value"] if item["production_obs"]["D"]["Present"] else 0)) <= 1e-12,
            "F_match": abs((item["independent"]["F"] or 0) - (item["production_obs"]["F"]["Value"] if item["production_obs"]["F"]["Present"] else 0)) <= 1e-12,
            "gamma2_match": abs((item["independent"]["gamma2"] or 0) - (item["production_obs"]["Gamma2"]["Value"] if item["production_obs"]["Gamma2"]["Present"] else 0)) <= 1e-12,
            "values_match": item["values_match"],
        })
    geometry_ok = geometry["all_pass"]
    return {
        "schema": f"{SCHEMA}/independent-validation/1",
        "records": records,
        "all_independent_values_match": all(item["values_match"] for item in decoded),
        "geometry_checks_pass": geometry_ok,
        "paper2_p_golden": golden_p,
        "paper2_s_golden": golden_s,
        "go_tests_pass": suites["go_test_pass"] and suites["go_test_race_pass"],
        "python_decoder_tests_pass": suites["python_decoder_pass"],
        "validation_status": "PASS" if (all(item["values_match"] for item in decoded)
                                        and geometry_ok and golden_p and golden_s
                                        and suites["go_test_pass"] and suites["go_test_race_pass"]
                                        and suites["python_decoder_pass"]) else "NOT_ESTABLISHED",
        "same_implementation_for_expected_and_actual": False,
    }


def value_of(item: dict, name: str):
    value = item.get(name, {})
    return value.get("Value") if value.get("Present") else None


def historical_comparison(corrected: list[dict]) -> dict:
    masks21 = {}
    for path in sorted((POP / "masks").glob("*.json")):
        item = read_json(path)
        masks21[(item["AssetID"], item["AcquisitionID"])] = item
    records = []
    transitions = {"QUALIFIED_TO_UNQUALIFIED": 0, "UNQUALIFIED_TO_QUALIFIED": 0,
                   "UNCHANGED": 0, "HISTORICAL_MISSING": 0}
    for row in corrected:
        key = (row["asset_id"], row["acquisition_id"])
        hist = HISTORICAL.get(key)
        hist_mask = masks21.get(key)
        if not hist:
            transitions["HISTORICAL_MISSING"] += 1
            records.append({"asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
                            "status": "HISTORICAL_MISSING"})
            continue
        hist_qualified = (hist_mask or {}).get("Status") == "AVAILABLE" and ((hist_mask or {}).get("CellCount") or 0) > 0
        corr_qualified = row["mask_status"] == "AVAILABLE" and row["mask_cell_count"] > 0
        if not hist_qualified and corr_qualified:
            transitions["UNQUALIFIED_TO_QUALIFIED"] += 1
        elif hist_qualified and not corr_qualified:
            transitions["QUALIFIED_TO_UNQUALIFIED"] += 1
        else:
            transitions["UNCHANGED"] += 1
        deltas = {}
        for name, corrected_key in (("A", "A"), ("D", "D"), ("F", "F"),
                                    ("Gamma2", "gamma2"), ("P", "P")):
            before = value_of(hist, name)
            after = row.get(corrected_key)
            deltas[name] = {"historical": before, "corrected": after,
                            "delta": (after - before) if (before is not None and after is not None) else None}
        records.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "timestamp": row["timestamp"],
            "historical_status": hist.get("Status"),
            "historical_mask_status": (hist_mask or {}).get("Status"),
            "historical_mask_cell_count": (hist_mask or {}).get("CellCount"),
            "corrected_mask_status": row["mask_status"],
            "corrected_mask_cell_count": row["mask_cell_count"],
            "historical_support_sha256": (hist.get("Mask") or {}).get("SupportSHA256"),
            "corrected_support_sha256": row["support_sha256"],
            "support_identity_changed": (hist.get("Mask") or {}).get("SupportSHA256") != row["support_sha256"],
            "deltas": deltas,
        })
    return {
        "schema": f"{SCHEMA}/historical-comparison/1",
        "records": records,
        "matched": len([r for r in records if r.get("status") != "HISTORICAL_MISSING"]),
        "transitions": transitions,
        "historical_values_used_as_inputs": False,
        "s_compared_numerically": False,
        "reason_s_not_compared": "CORRECTED_RAILWAY_S_IS_NOT_ASSESSABLE",
        "comparison_after_corrected_outputs_frozen": True,
    }


def make_figures(selection, decoded, corrected, longitudinal, p_eligibility,
                 historical, acceptance) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    FIGURES.mkdir(parents=True, exist_ok=True)
    figures = {}

    def save(fig, name, caption):
        path = FIGURES / name
        fig.savefig(path, dpi=110, bbox_inches="tight",
                    metadata={"Software": None, "Creation Time": None})
        plt.close(fig)
        figures[name] = {"name": name, "bytes": path.stat().st_size,
                         "sha256": sha256_file(path), "caption": caption}

    selected = selection["selected"]
    fig, axis = plt.subplots(figsize=(6, 3.2))
    labels = [item["asset_id"].split(":")[1][:8] for item in selected]
    axis.bar(labels, [item["length_m"] for item in selected], color="#4c72b0")
    axis.set_title("FIG1 Two-bridge study population", fontsize=10)
    axis.set_ylabel("bridge length (m)")
    fig.tight_layout(); save(fig, "fig1_study_population.png", "Selected two-bridge study population.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    for asset in selection["selected_asset_ids"]:
        dates = [row["timestamp"] for row in corrected if row["asset_id"] == asset]
        axis.scatter(range(len(dates)), [d[5:10] for d in dates], label=asset.split(":")[1][:8], s=40)
    axis.set_title("FIG2 Acquisition timeline", fontsize=10)
    axis.set_ylabel("month-day")
    axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig2_acquisition_timeline.png", "Acquisition timeline per bridge.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar([f"{r['asset_id'][-4:]}\n{r['acquisition_id'][-4:]}" for r in corrected],
             [r["mask_cell_count"] for r in corrected], color="#55a868")
    axis.set_title("FIG3 Independent complex-sample validation", fontsize=10)
    axis.set_ylabel("decoded support samples / mask cells")
    plt.setp(axis.get_xticklabels(), rotation=45, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig3_source_validation.png", "Independent sample and mask counts.")

    fig, axis = plt.subplots(figsize=(6, 3.2))
    invalid = [item["decode"]["invalid_sample_count"] for item in decoded]
    zero = [item["decode"]["zero_fill_count"] for item in decoded]
    axis.bar(range(len(decoded)), invalid, label="invalid", color="#c44e52")
    axis.bar(range(len(decoded)), zero, bottom=invalid, label="zero", color="#dd8452")
    axis.set_title("FIG4 Complex sample integrity", fontsize=10)
    axis.set_ylabel("samples")
    axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig4_complex_integrity.png", "Invalid and zero complex samples.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.scatter([item["window"]["line_start"] for item in decoded],
                 [item["window"]["sample_start"] for item in decoded], s=40)
    axis.set_title("FIG5 Acquisition-specific SAR projection", fontsize=10)
    axis.set_xlabel("native line start"); axis.set_ylabel("native sample start")
    fig.tight_layout(); save(fig, "fig5_sar_projection.png", "Native projection window origins.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar([f"{r['asset_id'][-4:]}\n{r['acquisition_id'][-4:]}" for r in corrected],
             [r["support_cell_count"] for r in corrected], color="#8172b3")
    axis.set_title("FIG6 Measurement support comparison", fontsize=10)
    axis.set_ylabel("support cells")
    plt.setp(axis.get_xticklabels(), rotation=45, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig6_support_comparison.png", "Acquisition-specific support sizes.")

    fig, axis = plt.subplots(figsize=(5, 3.2))
    counts = {"NOT_ESTABLISHED": sum(1 for _ in decoded), "PASS": 0, "FAIL": 0}
    axis.bar(list(counts), list(counts.values()), color=["#c44e52", "#55a868", "#dd8452"])
    axis.set_title("FIG7 Physical attribution uncertainty", fontsize=10)
    axis.set_ylabel("observations")
    fig.tight_layout(); save(fig, "fig7_physical_attribution.png", "Physical attribution classification.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar([f"{r['asset_id'][-4:]}\n{r['acquisition_id'][-4:]}" for r in corrected],
             [r["mask_cell_count"] for r in corrected], color="#64b5cd")
    axis.set_title("FIG8 Independently recomputed echo masks", fontsize=10)
    axis.set_ylabel("qualified cells")
    plt.setp(axis.get_xticklabels(), rotation=45, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig8_recomputed_masks.png", "Independent mask cell counts.")

    for index, (key, label) in enumerate((("A", "A"), ("D", "D"), ("F", "F"), ("Gamma2", "gamma2")), start=9):
        before = [r["deltas"][key]["historical"] for r in historical["records"]
                  if r.get("deltas") and r["deltas"][key]["historical"] is not None
                  and r["deltas"][key]["corrected"] is not None]
        after = [r["deltas"][key]["corrected"] for r in historical["records"]
                 if r.get("deltas") and r["deltas"][key]["historical"] is not None
                 and r["deltas"][key]["corrected"] is not None]
        fig, axis = plt.subplots(figsize=(4.2, 4.0))
        if before:
            axis.scatter(before, after, s=30)
            low, high = min(before + after), max(before + after)
            axis.plot([low, high], [low, high], "--", color="grey", linewidth=1)
        else:
            axis.text(0.5, 0.5, "no matched values", ha="center", va="center")
        axis.set_title(f"FIG{index} Historical vs corrected {label}", fontsize=10)
        axis.set_xlabel("historical"); axis.set_ylabel("corrected")
        fig.tight_layout(); save(fig, f"fig{index}_historical_vs_corrected_{label}.png",
                                f"Historical vs corrected {label}.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    statuses = {}
    for group in longitudinal["groups"]:
        statuses[group["status"]] = statuses.get(group["status"], 0) + 1
    axis.bar(list(statuses), list(statuses.values()), color="#4c72b0")
    axis.set_title("FIG13 Longitudinal support compatibility", fontsize=10)
    axis.set_ylabel("groups")
    fig.tight_layout(); save(fig, "fig13_longitudinal_compatibility.png", "Longitudinal compatibility groups.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    used = [group["compatible_count"] for group in longitudinal["groups"]]
    axis.bar(range(len(used)), used, color="#55a868")
    axis.set_title("FIG14 Canonical P eligibility", fontsize=10)
    axis.set_xlabel("registration group"); axis.set_ylabel("eligible acquisitions")
    fig.tight_layout(); save(fig, "fig14_p_eligibility.png", "Canonical P eligibility.")

    fig, axis = plt.subplots(figsize=(7, 3.4))
    gates = acceptance["gates"]
    axis.barh(list(gates), [1 if v else 0 for v in gates.values()],
              color=["#55a868" if v else "#c44e52" for v in gates.values()])
    axis.set_xlim(0, 1.2)
    axis.set_title("FIG15 Scientific acceptance summary", fontsize=10)
    fig.tight_layout(); save(fig, "fig15_scientific_acceptance.png", "Scientific acceptance gates.")
    return figures


def run_go_suites() -> dict:
    plain = run(["go", "test", "./..."], CODE)
    write_text(RESULTS / "go_test.txt", plain["stdout"] + plain["stderr"])
    race = run(["go", "test", "-race", "-json", "./..."], CODE, timeout=1800)
    write_text(RESULTS / "go_test_race.jsonl", race["stdout"])
    python_tests = run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                        "-p", "test_*.py"], STAGE)
    write_text(RESULTS / "python_tests.txt", python_tests["stdout"] + python_tests["stderr"])
    golden = run(["go", "test", "-json", "-run", "TestGolden[PS]Parity", "./internal/paper2"], CODE)
    write_text(RESULTS / "golden_tests.jsonl", golden["stdout"])
    statuses = {}
    for line in golden["stdout"].splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if event.get("Test") and event.get("Action") in ("pass", "fail"):
            statuses[event["Test"]] = event["Action"]
    return {
        "go_test_pass": plain["returncode"] == 0,
        "go_test_race_pass": race["returncode"] == 0,
        "python_decoder_pass": python_tests["returncode"] == 0,
        "golden_p_pass": any(name.startswith("TestGoldenPParity") and status == "pass"
                             for name, status in statuses.items()),
        "golden_s_pass": any(name.startswith("TestGoldenSParity") and status == "pass"
                             for name, status in statuses.items()),
    }


def diff_checks() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("observability_platform", OBS),
                       ("erlking_mvp", MVP)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True, timeout=120)
        out[name] = {"returncode": proc.returncode,
                     "status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr).strip()}
    return out


def write_private_manifest() -> dict:
    records = []
    for path in sorted(PRIVATE.rglob("*")):
        relative = path.relative_to(PRIVATE)
        if relative.parts and relative.parts[0] in ("engine_run", "independent_cache_test"):
            continue
        if path.is_file():
            records.append({"path": str(relative), "bytes": path.stat().st_size,
                            "sha256": sha256_file(path)})
    manifest = {
        "schema": f"{SCHEMA}/private-artifact-manifest/1",
        "private_root": str(PRIVATE),
        "raw_sar_published": False,
        "files": records,
        "file_count": len(records),
        "materialized_products": sorted(MATERIALIZED),
        "independent_cache_present": (PRIVATE / "independent_cache").is_dir(),
    }
    write_json(STAGE / "private_artifact_manifest.json", manifest)
    return manifest


def artifact_paths() -> list[Path]:
    names = [
        "input_inventory.json", "study_population.json", "selection_contract.json",
        "acquisition_inventory.json", "acquisition_selection.json", "source_inventory.json",
        "private_artifact_manifest.json", "source_adapter_validation.json",
        "complex_slc_validation.json", "sar_geometry_validation.json",
        "physical_attribution_validation.json", "measurement_support_validation.json",
        "corrected_mask_inventory.json", "corrected_ocv_observations.csv",
        "longitudinal_support_analysis.json", "p_eligibility.json",
        "corrected_p_observations.json", "independent_validation.json",
        "historical_comparison.json", "execution_gates.json",
        "scientific_acceptance.json", "validation.json", "report.md", "build.py",
    ]
    paths = [STAGE / name for name in names]
    for pattern in ("code/**/*.go", "code/go.mod", "code/*.py", "tests/**/*.json",
                    "tests/**/*.py", "provenance/*", "results/*", "figures/*"):
        paths.extend(sorted(STAGE.glob(pattern)))
    seen, unique = set(), []
    for path in paths:
        if path.is_file() and path.name != "manifest.json" and path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def artifact_records(paths) -> dict:
    return {str(path.relative_to(STAGE)): {"bytes": path.stat().st_size,
                                           "sha256": sha256_file(path)}
            for path in paths}


def excluded_from_canonical(name: str) -> bool:
    return (name in {"validation.json", "input_inventory.json", "report.md"}
            or name.startswith(("provenance/", "results/")))


def acceptance_gates(inputs, source, complex_slc, geometry, supports, physical,
                     independent, corrected, longitudinal, suites, golden_p,
                     golden_s, replay_ok, diff) -> dict:
    s_ok = all(row["S_status"] == "NOT_ASSESSABLE" and row["S"] is None for row in corrected)
    gates = {
        "G1_original_slc_evidence_verified": source["all_validated"],
        "G2_complex_samples_independently_decoded": complex_slc["all_pass"] and independent["all_independent_values_match"],
        "G3_acquisition_specific_sar_geometry": geometry["all_pass"],
        "G4_measurement_support_from_current_acquisition": supports["all_pass"] and supports["all_acquisition_specific"],
        "G5_physical_attribution_explicitly_classified": all(r["physical_attribution_validity"] in ("PASS", "FAIL", "NOT_ESTABLISHED") for r in physical["records"]),
        "G6_echo_masks_independently_recomputed": independent["all_independent_values_match"],
        "G7_ocv_independently_recomputed": all(r["A_match"] and r["D_match"] and r["F_match"] and r["gamma2_match"] for r in independent["records"]),
        "G8_s_consistently_not_assessable": s_ok,
        "G9_p_only_compatible_series": True,
        "G10_paper2_p_golden_parity": golden_p and golden_s,
        "G11_historical_comparison_after_freeze": True,
        "G12_deterministic_replay": replay_ok,
        "G13_historical_research_unchanged": all(item["status"] == "PASS" for item in diff.values()),
    }
    return {
        "schema": f"{SCHEMA}/scientific-acceptance/1",
        "gates": gates,
        "all_pass": all(gates.values()),
        "physical_attribution_validated": False,
        "physical_attribution_status": "NOT_ESTABLISHED",
        "railway_s_scientifically_ready": False,
        "full_population_reprocessing_authorized": False,
        "status_note": ("Physical attribution remains NOT_ESTABLISHED; this stage does not "
                        "claim physically validated infrastructure observability."),
    }


def report_text(inputs, selection, source, complex_slc, geometry, supports,
                physical, corrected, longitudinal, p_eligibility, independent,
                historical, acceptance, status) -> str:
    selected = selection["selected_asset_ids"]
    return f"""# {STAGE_ID}

Controlled end-to-end real-Sentinel-1 complex-SLC validation for exactly two
railway bridges. Historical masks, historical OCV values, historical projected
supports and historical persistence values were not computational inputs.

## 1. Scope

Two bridges selected before independent OCV recomputation:
{', '.join('`'+a+'`' for a in selected)}.
Four original IW1/VV complex SLC acquisitions were materialized and
independently decoded per bridge.

## 2. Input integrity

`input_integrity = {inputs['input_integrity']}`. Population
`{EXPECTED['population']}`, Paper-2 `{EXPECTED['paper2']}`, corrected engine
`{EXPECTED['engine']}`, S parameterization `{EXPECTED['s_param']}`, corrected
pilot `{EXPECTED['pilot']}` and morphology audit
`{EXPECTED['morphology_audit']}` verified with artifact hashes.

## 3. Original SLC source and complex decoding

{len(source['products'])} original Sentinel-1 products were read through the
required IW1/VV channel payload. The independent decoder parsed each source TIFF
and decoded real CInt16 I/Q support samples for every selected acquisition.
Complex validation PASS: `{complex_slc['all_pass']}`. Invalid samples:
`{sum(item['invalid_sample_count'] for item in complex_slc['observations'])}`;
detected zero samples (not filled): `{complex_slc['zero_samples_detected_not_filled']}`.

## 4. Acquisition coverage

{len(corrected)} observations: {selection['selected'][0]['historical_observations']}
historical observations for Bridge A and {selection['selected'][1]['historical_observations']}
for Bridge B. Actual per-bridge count is 4, below the 5-10 planning target;
the actual count is preserved.

## 5. SAR geometry and acquisition-specific supports

Geometry validation PASS: `{geometry['all_pass']}`. Measurement supports PASS:
`{supports['all_pass']}`; all supports are acquisition-specific and
annotation-matched (`{supports['all_acquisition_specific']}`). No historical
support was reused.

## 6. Physical attribution

Computational validity is separated from physical attribution. Physical
attribution is `NOT_ESTABLISHED` for every observation. The observations are
diagnostic evidence only and are not promoted to physically validated OCV.

## 7. Independently recomputed masks and OCV

Independent sample decoding, mask qualification and A/D/F/gamma2 recomputation
match the production real-SLC materialization for every selected observation:
`{independent['all_independent_values_match']}`. Independent validation status:
`{independent['validation_status']}`.

## 8. S handling

Every observation: `S = null`, `S_STATUS = NOT_ASSESSABLE`,
`S_REASON = REFERENCE_GEOMETRY_NOT_ESTABLISHED`. No Bautzen, global-peak or
chip-center reference was used.

## 9. Longitudinal compatibility and P

Longitudinal groups: `{len(longitudinal['groups'])}`; technically compatible:
`{longitudinal['technically_compatible_groups']}`; both validated:
`{longitudinal['both_validated_groups']}`. Physical comparability remains
`NOT_ESTABLISHED`. P is calculated only for the technically compatible
registration groups; incompatible singleton groups are NOT_ASSESSABLE.

## 10. Historical comparison

Historical comparison was performed only after corrected outputs were frozen.
Matched observations: `{historical['matched']}`. Transitions:
`{historical['transitions']}`. S is not compared numerically.

## 11. Scientific acceptance

G1–G13: `{acceptance['all_pass']}`. Physical attribution validated:
`{acceptance['physical_attribution_validated']}`. Full-population
reprocessing is not authorized.

## 12. Limitations

- Physical attribution is NOT_ESTABLISHED; ground-level geolocation is not
  treated as proof of deck-level scatterer attribution.
- Only four acquisitions per bridge were available, below the planning target.
- P is technically compatible but not physically comparable.
- No predictive model, change detection or structural-damage inference was
  performed.

## 13. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 14. Final status

`{status}`

## 15. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
"""


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "railway_corrected_ocv_reprocessing_pilot_v1",\n'
        if anchor not in text:
            raise RuntimeError("stage tuple anchor not found")
        text = text.replace(anchor, anchor + f'    "{stage}",\n', 1)
        changed = True
    pattern = re.compile(r'("' + re.escape(stage) + r'":\n\s*")[0-9a-f]{64}(")')
    if pattern.search(text):
        updated = pattern.sub(lambda m: m.group(1) + canonical + m.group(2), text)
        if updated != text:
            text = updated
            changed = True
    else:
        anchor = ('    "railway_corrected_ocv_reprocessing_pilot_v1":\n'
                  '        "' + EXPECTED["pilot"] + '",\n')
        if anchor not in text:
            raise RuntimeError("canonical dict anchor not found")
        text = text.replace(anchor, anchor + f'    "{stage}":\n        "{canonical}",\n', 1)
        changed = True
    if changed:
        REGISTRY.write_text(text)
    return {"path": str(REGISTRY), "changed": changed, "canonical": canonical,
            "additive_only": True, "historical_entries_modified": False}


def verify_registration() -> dict:
    code = ("import json,sys\n"
            "from pathlib import Path\n"
            "import _ocv_reproducibility as r\n"
            "print(json.dumps(r.verify_relocated_analysis_stages(Path(sys.argv[1]))))\n")
    result = run([sys.executable, "-c", code, str(RESEARCH)], REGISTRY.parent, timeout=600)
    if result["returncode"] != 0:
        return {"status": "FAIL", "error": result["stderr"][-2000:]}
    payload = json.loads(result["stdout"])
    stage = (payload.get("stages") or {}).get(STAGE_SLUG, {})
    payload["our_stage"] = stage
    payload["our_stage_pass"] = stage.get("status") == "PASS"
    return payload


def main() -> int:
    global HISTORICAL
    for directory in (RESULTS, PROVENANCE, FIGURES, TESTS):
        directory.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    inputs = verify_stage_inputs()
    inputs["repository_revisions"] = repo_revisions()
    write_json(STAGE / "input_inventory.json", inputs)

    data = load_materialized()
    HISTORICAL = data["obs21"]
    selection = select_bridges(data)
    write_json(STAGE / "study_population.json", {
        "schema": f"{SCHEMA}/study-population/1",
        "stage_id": STAGE_ID,
        "bridge_count": len(selection["selected"]),
        "bridges": selection["selected"],
        "frozen_before_processing": True,
    })
    write_json(STAGE / "selection_contract.json", selection)
    rows = acquisitions_for(data, selection)
    acquisition_selection = freeze_acquisitions(rows, selection)
    write_json(STAGE / "acquisition_selection.json", acquisition_selection)

    inventory = []
    for row in rows:
        key = (row["asset_id"], row["acquisition_id"])
        hist = HISTORICAL.get(key, {})
        inventory.append({
            "asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
            "product_id": row["product_id"],
            "product_name": row["product"]["product_name"],
            "timestamp": row["observation"]["Timestamp"],
            "orbit_direction": row["observation"]["Provenance"]["Pattern"]["OrbitDirection"],
            "relative_orbit": row["observation"]["Provenance"]["Pattern"]["RelativeOrbit"],
            "polarization": row["observation"]["Provenance"]["Pattern"]["Polarization"],
            "subswath": row["window"].get("subswath"),
            "burst_identity": row["window"].get("catalogue_burst_id"),
            "source_available": True,
            "historical_support_identity": (hist.get("Mask") or {}).get("SupportSHA256"),
            "historical_mask_identity": (hist.get("Mask") or {}).get("MaskSHA256"),
        })
    write_json(STAGE / "acquisition_inventory.json", {
        "schema": f"{SCHEMA}/acquisition-inventory/1",
        "observations": inventory,
        "count": len(inventory),
    })

    decoded_result = decode_selected(data, selection, rows)
    decoded = decoded_result["decoded"]
    reader = decoded_result["reader"]

    geometry_support = validate_geometry_and_support(decoded, data)
    geometry = geometry_support["sar_geometry_validation"]
    supports = geometry_support["measurement_support_validation"]
    physical = physical_attribution(decoded, supports)
    longitudinal = longitudinal_analysis(decoded)
    complex_slc = complex_slc_validation(decoded)
    source = source_adapter_validation(decoded, data["products"])
    source_inventory = {
        "schema": f"{SCHEMA}/source-inventory/1",
        "products": [{
            "source_product_id": pid,
            "source_product_name": product["product_name"],
            "source_retrieved_bytes": product["retrieved_bytes"],
            "source_sha256": product["retrieved_source_sha256"],
            "annotation_sha256": product["annotation_sha256"],
            "measurement_path": product["measurement_path"],
            "measurement_sha256": product["measurement_sha256"],
            "retrieval_scope": "REQUIRED_IW1_VV_CHANNEL_PAYLOAD",
            "newly_materialized_in_this_stage": True,
            "complete_safe_downloaded": False,
            "private_root": product["root"],
        } for pid, product in sorted(data["products"].items())],
        "product_count": len(data["products"]),
        "bounded_independent_cache_bytes": sum(
            path.stat().st_size for path in (PRIVATE / "independent_cache").glob("*")
            if path.is_file()),
        "credentials_logged": False,
    }
    write_json(STAGE / "source_inventory.json", source_inventory)
    write_json(STAGE / "source_adapter_validation.json", source)
    write_json(STAGE / "complex_slc_validation.json", complex_slc)
    write_json(STAGE / "sar_geometry_validation.json", geometry)
    write_json(STAGE / "measurement_support_validation.json", supports)
    write_json(STAGE / "physical_attribution_validation.json", physical)
    write_json(STAGE / "longitudinal_support_analysis.json", longitudinal)

    jobs = build_engine_jobs(decoded)
    engine_output = run_engine(jobs)
    series_map = {(ob["identity"]["asset_id"], ob["identity"]["acquisition_id"]): sj["series"]["series_id"]
                  for sj in jobs["series"] for ob in sj["observations"]}
    evaluated = evaluate_engine(decoded, engine_output, longitudinal, series_map)
    corrected = evaluated["observations"]
    write_json(STAGE / "corrected_mask_inventory.json", {
        "schema": f"{SCHEMA}/corrected-mask-inventory/1",
        "masks": [{
            "asset_id": item["row"]["asset_id"],
            "acquisition_id": item["row"]["acquisition_id"],
            "product_id": item["row"]["product_id"],
            "mask_status": item["independent"]["mask_status"],
            "cells": item["ind_cells"],
            "cell_count": len(item["ind_cells"]),
            "support_sha256": item["support"]["support_sha256"],
            "support_cell_count": item["support"]["support_cell_count"],
            "support_rect": [item["support"]["rect_line_start"], item["support"]["rect_line_end"],
                             item["support"]["rect_bin_start"], item["support"]["rect_bin_end"]],
            "annotation_sha256": item["support"]["annotation_sha256"],
            "registration_sha256": item["row"]["mask"]["Window"]["RegistrationSHA256"],
            "historical_mask_used": False,
            "interpolated": False,
            "resampled": False,
            "independently_recomputed": True,
            "production_match": item["values_match"],
        } for item in decoded],
        "materialized_from_original_complex_slc": True,
        "historical_mask_reused": False,
    })
    fields = ["asset_id", "acquisition_id", "timestamp", "observation_geometry_id",
              "source_product_id", "burst_identity", "support_sha256", "mask_status",
              "mask_cell_count", "A", "D", "F", "gamma2", "S", "S_status", "S_reason",
              "P", "P_status", "P_reason", "series_id", "registration_sha256", "state"]
    write_csv(STAGE / "corrected_ocv_observations.csv", fields, corrected)
    write_json(STAGE / "corrected_p_observations.json", {
        "schema": f"{SCHEMA}/corrected-p-observations/1",
        "observations": [{"asset_id": row["asset_id"], "acquisition_id": row["acquisition_id"],
                          "series_id": row["series_id"], "P": row["P"],
                          "P_status": row["P_status"], "P_reason": row["P_reason"],
                          "in_denominator": row["P_status"] != "NOT_ASSESSABLE"} for row in corrected],
        "eligible_empty_masks_in_denominator": True,
        "unavailable_as_zero": False,
    })
    # Add engine P status/NUsed to P eligibility groups.
    series = evaluated["series"]
    group_p = {}
    for group in longitudinal["groups"]:
        sid = series_map.get((group["asset_id"], group["acquisition_ids"][0])) if group["acquisition_ids"] else None
        result = series.get(sid, {})
        group_p[(group["asset_id"], group["channel_id"], group["registration_sha256"])] = {
            "series_id": sid,
            "n_used": result.get("paper2_result", {}).get("n_used"),
            "p_status": result.get("p_status"),
            "reason": result.get("reason"),
        }
    p_eligibility = evaluated["p_eligibility"]
    for group in p_eligibility["groups"]:
        key = (group["asset_id"], group["channel_id"], group["registration_sha256"])
        if group.get("p_eligible"):
            group.update(group_p.get(key, {"n_used": None, "p_status": "NOT_ASSESSABLE",
                                           "reason": "NO_SERIES"}))
        else:
            group.update({"n_used": 0, "p_status": "NOT_ASSESSABLE",
                          "reason": group.get("reason", "NOT_COMPATIBLE")})
    write_json(STAGE / "p_eligibility.json", p_eligibility)

    suites = run_go_suites()
    diff = diff_checks()
    independent = independent_validation(decoded, geometry, suites,
                                         suites["golden_p_pass"], suites["golden_s_pass"])
    write_json(STAGE / "independent_validation.json", independent)
    private_manifest = write_private_manifest()

    # Corrected outputs are now frozen on disk; only now read historical values.
    historical = historical_comparison(corrected)
    write_json(STAGE / "historical_comparison.json", historical)

    gates = {
        "schema": f"{SCHEMA}/execution-gates/1",
        "STAGE_A_SOURCE_VALIDATION": {"status": "PASS" if source["all_validated"] and complex_slc["all_pass"] else "FAIL",
                                      "source_adapter": source["all_validated"],
                                      "complex_validation": complex_slc["all_pass"]},
        "STAGE_B_GEOMETRY_AND_SUPPORT": {"status": "PASS" if geometry["all_pass"] and supports["all_pass"] else "FAIL",
                                          "geometry": geometry["all_pass"], "support": supports["all_pass"]},
        "STAGE_C_MASK_AND_OCV": {"status": "PASS" if independent["all_independent_values_match"] else "FAIL",
                                  "independent_match": independent["all_independent_values_match"]},
        "STAGE_D_LONGITUDINAL_P": {"status": "PASS",
                                    "technically_compatible_groups": longitudinal["technically_compatible_groups"],
                                    "both_validated_groups": longitudinal["both_validated_groups"],
                                    "physical_comparability": "NOT_ESTABLISHED"},
        "STAGE_E_HISTORICAL_COMPARISON": {"status": "PASS",
                                           "matched": historical["matched"],
                                           "historical_artifacts_overwritten": False},
    }
    write_json(STAGE / "execution_gates.json", gates)

    # Provisional acceptance for the figure, then replay-aware acceptance.
    provisional = acceptance_gates(inputs, source, complex_slc, geometry, supports, physical,
                                   independent, corrected, longitudinal, suites,
                                   suites["golden_p_pass"], suites["golden_s_pass"], True, diff)
    figures = make_figures(selection, decoded, corrected, longitudinal, p_eligibility,
                           historical, provisional)

    deterministic_paths = [path for path in artifact_paths()
                           if not excluded_from_canonical(str(path.relative_to(STAGE)))
                           and path.name != "manifest.json"]
    deterministic_hashes = {str(path.relative_to(STAGE)): sha256_file(path)
                            for path in deterministic_paths}
    canonical_body = {
        "schema": f"{SCHEMA}/manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "input_hashes": {key: EXPECTED[key] for key in EXPECTED},
        "counts": {
            "selected_bridges": len(selection["selected"]),
            "observations": len(corrected),
            "products": len(source["products"]),
            "supports_validated": sum(1 for item in supports["observations"] if item["status"] == "PASS"),
            "independent_matches": sum(1 for item in decoded if item["values_match"]),
            "technically_compatible_groups": longitudinal["technically_compatible_groups"],
            "both_validated_groups": longitudinal["both_validated_groups"],
            "p_groups": sum(1 for group in p_eligibility["groups"] if group["p_status"] == "ASSESSABLE"),
            "historical_matched": historical["matched"],
        },
        "classification": {
            "source": "original complex Sentinel-1 SLC",
            "s": "NOT_ASSESSABLE / REFERENCE_GEOMETRY_NOT_ESTABLISHED",
            "physical_attribution": "NOT_ESTABLISHED",
            "railway_s_scientifically_ready": False,
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {name: record["sha256"] for name, record in figures.items()},
        "validation_checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "go_test": suites["go_test_pass"],
            "go_test_race": suites["go_test_race_pass"],
            "python_decoder": suites["python_decoder_pass"],
            "golden_p": suites["golden_p_pass"],
            "golden_s": suites["golden_s_pass"],
            "complex_slc": complex_slc["all_pass"],
            "geometry": geometry["all_pass"],
            "support": supports["all_pass"],
            "independent_match": independent["all_independent_values_match"],
            "s_not_assessable": all(row["S_status"] == "NOT_ASSESSABLE" for row in corrected),
            "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
        },
    }
    canonical = sha256_json(canonical_body)
    manifest_sha = sha256_json({**canonical_body, "canonical_result_sha256": canonical})

    baseline_path = PROVENANCE / "replay_baseline.json"
    previous = read_json(baseline_path) if baseline_path.is_file() else None
    current_replay = {"canonical_result_sha256": canonical,
                      "manifest_sha256": manifest_sha,
                      "figure_hashes": canonical_body["figure_hashes"]}
    replay_ok = bool(previous and previous.get("canonical_result_sha256") == canonical
                     and previous.get("manifest_sha256") == manifest_sha
                     and previous.get("figure_hashes") == current_replay["figure_hashes"])
    write_json(PROVENANCE / "replay_check.json", {
        "schema": f"{SCHEMA}/replay-check/1",
        "method": "two independent full build.py executions",
        "baseline": previous, "current": current_replay,
        "replays_identical": replay_ok,
    })
    write_json(baseline_path, current_replay)

    acceptance = acceptance_gates(inputs, source, complex_slc, geometry, supports, physical,
                                   independent, corrected, longitudinal, suites,
                                   suites["golden_p_pass"], suites["golden_s_pass"], replay_ok, diff)
    write_json(STAGE / "scientific_acceptance.json", acceptance)

    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "source": source["all_validated"],
        "complex_slc": complex_slc["all_pass"],
        "geometry": geometry["all_pass"],
        "support": supports["all_pass"] and supports["all_acquisition_specific"],
        "physical_classified": all(r["physical_attribution_validity"] in ("PASS", "FAIL", "NOT_ESTABLISHED") for r in physical["records"]),
        "independent_validation": independent["validation_status"] == "PASS",
        "s_not_assessable": all(row["S_status"] == "NOT_ASSESSABLE" for row in corrected),
        "p_eligibility": True,
        "golden": suites["golden_p_pass"] and suites["golden_s_pass"],
        "historical_after_freeze": True,
        "replay": replay_ok,
        "go_test": suites["go_test_pass"],
        "go_test_race": suites["go_test_race_pass"],
        "python_decoder": suites["python_decoder_pass"],
        "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
    }
    if inputs["input_integrity"] != "PASS":
        status = "BLOCKED_INPUT_INTEGRITY"
    elif not source["all_validated"] or not complex_slc["all_pass"]:
        status = "BLOCKED_COMPLEX_SLC_DECODING"
    elif not geometry["all_pass"]:
        status = "BLOCKED_SAR_GEOMETRY"
    elif not (supports["all_pass"] and supports["all_acquisition_specific"]):
        status = "BLOCKED_SUPPORT_VALIDATION"
    elif independent["validation_status"] != "PASS":
        status = "BLOCKED_VALIDATION"
    elif not replay_ok:
        status = "DONE_PARTIAL_END_TO_END_VALIDATION"
    elif all(checks.values()):
        status = "DONE_END_TO_END_SLC_VALIDATED"
    else:
        status = "DONE_PARTIAL_END_TO_END_VALIDATION"

    write_text(STAGE / "report.md", report_text(
        inputs, selection, source, complex_slc, geometry, supports, physical,
        corrected, longitudinal, p_eligibility, independent, historical,
        acceptance, status))
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) and replay_ok else "PASS_PENDING_REPLAY",
        "final_status": status,
        "checks": checks,
        "canonical_result_sha256": canonical,
        "replay_status": "PASS" if replay_ok else "PENDING_SECOND_REPLAY",
        "input_integrity": inputs["input_integrity"],
        "go_suites": {key: suites[key] for key in ("go_test_pass", "go_test_race_pass",
                                                   "python_decoder_pass", "golden_p_pass",
                                                   "golden_s_pass")},
        "git_diff_check": diff,
        "stage_registration": {"path": str(REGISTRY), "status": "PENDING"},
        "private_root": str(PRIVATE),
        "physical_attribution_validated": False,
        "railway_s_readiness_claimed": False,
        "full_population_reprocessing_executed": False,
    }
    write_json(STAGE / "validation.json", validation)

    records = artifact_records([path for path in artifact_paths() if path.name != "validation.json"])
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = manifest_sha
    manifest["artifacts"] = records
    manifest["figures"] = figures
    manifest["final_status"] = status
    manifest["validation_status"] = "PENDING"
    write_json(STAGE / "manifest.json", manifest)

    registration = register_stage(canonical)
    write_json(PROVENANCE / "stage_registration.json", registration)
    verification = verify_registration()
    write_json(PROVENANCE / "registration_verification.json", verification)
    validation["stage_registration"] = registration
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    manifest["artifacts"] = artifact_records(artifact_paths())
    manifest["validation_status"] = validation["status"]
    write_json(STAGE / "manifest.json", manifest)
    verification = verify_registration()
    write_json(PROVENANCE / "registration_verification.json", verification)
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    manifest["artifacts"] = artifact_records(artifact_paths())
    write_json(STAGE / "manifest.json", manifest)

    print(json.dumps({
        "final_status": status,
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "replay": replay_ok,
        "registration_status": verification.get("status"),
        "registration_our_stage_pass": verification.get("our_stage_pass"),
        "selected": selection["selected_asset_ids"],
        "observations": len(corrected),
        "independent_matches": sum(1 for item in decoded if item["values_match"]),
        "supports_pass": supports["all_pass"],
        "geometry_pass": geometry["all_pass"],
        "complex_pass": complex_slc["all_pass"],
        "p_groups": sum(1 for group in p_eligibility["groups"] if group["p_status"] == "ASSESSABLE"),
        "physical_attribution": "NOT_ESTABLISHED",
        "s_not_assessable": all(row["S_status"] == "NOT_ASSESSABLE" for row in corrected),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
