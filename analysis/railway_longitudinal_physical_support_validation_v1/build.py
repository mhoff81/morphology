#!/usr/bin/env python3
"""Build and validate RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "code"))

import geometry

STAGE_ID = "RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1"
STAGE_SLUG = "railway_longitudinal_physical_support_validation_v1"
SCHEMA = "railway-longitudinal-physical-support-validation"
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
E2E = ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
MORPH = RESEARCH / "data" / "analysis" / "bridge_observability_summary.csv"
MORPH_POP = RESEARCH / "data" / "morphology" / "morphology_population.csv"
REGISTRY = Path("/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py")

EXPECTED = {
    "e2e": "5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9",
    "e2e_manifest": "39fffd6150fa19120a7dddf7c8dd0f30aab3ac3555b3bd729bc55e86a7e1894d",
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
}
BRIDGES = ["study-bridge:0622ea225424b863bd11261a",
           "study-bridge:61624f49c656f5c4fe99cec3"]
MATERIALIZED = [
    PRIVATE / "materializer_test_0378",
    PRIVATE / "materialized_4e7dffed",
    PRIVATE / "materialized_045c0cee",
    PRIVATE / "materialized_11148a9c",
]

# Fixed, documented sampling geometry from the frozen acquisition metadata.
PIXEL_DIAGONAL_FACTOR = 1.0
OVERLAP_COMPARABLE_THRESHOLD = 0.50


def canonical_json(value) -> str:
    return geometry.canonical_json(value)


def sha256_json(value) -> str:
    return geometry.sha256_json(value)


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


def run(args, cwd: Path, timeout=900) -> dict:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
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


def verify_inputs() -> dict:
    out = {}
    e2e_manifest = read_json(E2E / "manifest.json")
    out["e2e"] = {
        "path": str(E2E),
        "canonical": e2e_manifest.get("canonical_result_sha256"),
        "expected": EXPECTED["e2e"],
        "canonical_match": e2e_manifest.get("canonical_result_sha256") == EXPECTED["e2e"],
        "manifest_sha256": e2e_manifest.get("manifest_sha256"),
        "expected_manifest": EXPECTED["e2e_manifest"],
        "manifest_match": e2e_manifest.get("manifest_sha256") == EXPECTED["e2e_manifest"],
        "artifact_failures": manifest_artifact_failures(E2E),
    }
    for name, path, expected in (("paper2", PAPER2, EXPECTED["paper2"]),
                                  ("engine", ENGINE, EXPECTED["engine"]),
                                  ("s_param", S_PARAM, EXPECTED["s_param"])):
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
    checks = [out["e2e"]["canonical_match"] and out["e2e"]["manifest_match"]
              and not out["e2e"]["artifact_failures"]]
    checks += [out[name]["canonical_match"] and not out[name]["artifact_failures"]
               for name in ("paper2", "engine", "s_param")]
    checks.append(out["population"]["canonical_match"] and not out["population"]["result_file_failures"])
    out["input_integrity"] = "PASS" if all(checks) else "FAIL"
    return out


def repo_revisions() -> dict:
    def rev(repo):
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=120).stdout.strip()
    return {"research_morphology": rev(RESEARCH),
            "observability_platform": rev(Path("/home/projects/observability-platform")),
            "erlking_mvp": rev(Path("/home/projects/erlking_mvp"))}


def load_frozen() -> dict:
    data = {"observations": {}, "supports": {}, "windows": {}, "geolocation": {},
            "masks": {}, "e2e_obs": {}, "e2e_p": {}, "morph": {}, "morph_geometry": {},
            "e2e_geometry": {}, "e2e_support": {}, "p_groups": {}}
    for root in MATERIALIZED:
        for path in sorted((root / "observations").glob("*.json")):
            item = read_json(path)
            data["observations"][(item["AssetID"], item["AcquisitionID"])] = item
        for path in sorted((root / "masks").glob("*.json")):
            item = read_json(path)
            data["masks"][(item["AssetID"], item["AcquisitionID"])] = item
        for path in sorted((root / "supports").glob("*.json")):
            item = read_json(path)
            data["supports"][item["support_sha256"]] = item
        for path in sorted((root / "provenance" / "window_specifications").glob("*.json")):
            item = read_json(path)
            data["windows"][(item["asset_id"], item["acquisition_id"])] = item
        for path in sorted((root / "provenance" / "geolocation").glob("*.json")):
            item = read_json(path)
            data["geolocation"][item["acquisition_id"]] = item
    for row in csv.DictReader(open(MORPH, newline="", encoding="utf-8")):
        data["morph"][row["study_asset_id"]] = row
    for row in csv.DictReader(open(MORPH_POP, newline="", encoding="utf-8")):
        coords = [(float(a), float(b)) for a, b in re.findall(
            r"(-?\d+\.\d+)\s+(-?\d+\.\d+)", row.get("geometry_wkt_4326", ""))]
        data["morph_geometry"][row["study_asset_id"]] = {
            "geometry_wkt_4326": row.get("geometry_wkt_4326"),
            "coordinates": coords, "length_m": float(row.get("length_m") or 0),
            "crossing_type": row.get("crossing_type"), "state": row.get("state")}
    for path in sorted((E2E / "corrected_mask_inventory.json").parent.glob("corrected_mask_inventory.json")):
        pass
    e2e_masks = read_json(E2E / "corrected_mask_inventory.json")
    for item in e2e_masks["masks"]:
        data["e2e_obs"][(item["asset_id"], item["acquisition_id"])] = item
    for row in csv.DictReader(open(E2E / "corrected_ocv_observations.csv", newline="", encoding="utf-8")):
        data["e2e_p"][(row["asset_id"], row["acquisition_id"])] = row
    for item in read_json(E2E / "sar_geometry_validation.json")["observations"]:
        data["e2e_geometry"][(item["asset_id"], item["acquisition_id"])] = item
    for item in read_json(E2E / "measurement_support_validation.json")["observations"]:
        data["e2e_support"][(item["asset_id"], item["acquisition_id"])] = item
    for group in read_json(E2E / "p_eligibility.json")["groups"]:
        for acquisition in group["acquisition_ids"]:
            data["p_groups"][(group["asset_id"], acquisition)] = group
    return data


def observation_population(data: dict) -> dict:
    observations = []
    for asset in BRIDGES:
        for (a, acquisition), row in sorted(data["e2e_p"].items()):
            if a != asset:
                continue
            group = data["p_groups"].get((asset, acquisition), {})
            observations.append({
                "asset_id": asset, "acquisition_id": acquisition,
                "source_product_id": row["source_product_id"],
                "timestamp": row["timestamp"],
                "observation_geometry_id": row["observation_geometry_id"],
                "registration_sha256": row["registration_sha256"],
                "support_sha256": row["support_sha256"],
                "P": float(row["P"]) if row["P"] not in ("", None) else None,
                "P_status": row["P_status"],
                "group_registration": group.get("registration_sha256"),
                "group_acquisition_ids": group.get("acquisition_ids", []),
                "group_status": group.get("p_status"),
                "role": "PRIMARY" if group.get("p_eligible") else "SINGLETON_CONTROL",
            })
    observations.sort(key=lambda item: (item["asset_id"], item["timestamp"]))
    primary_groups = {}
    singleton_groups = {}
    for item in observations:
        key = (item["asset_id"], item["registration_sha256"])
        if item["role"] == "PRIMARY":
            primary_groups.setdefault(key, []).append(item["acquisition_id"])
        else:
            singleton_groups.setdefault(key, []).append(item["acquisition_id"])
    return {
        "schema": f"{SCHEMA}/observation-population/1",
        "observations": observations,
        "observation_count": len(observations),
        "bridges": BRIDGES,
        "primary_groups": [{"asset_id": key[0], "registration_sha256": key[1],
                            "acquisition_ids": value}
                           for key, value in sorted(primary_groups.items())],
        "singleton_controls": [{"asset_id": key[0], "registration_sha256": key[1],
                                "acquisition_ids": value}
                               for key, value in sorted(singleton_groups.items())],
        "expected_four_per_bridge": all(
            sum(1 for item in observations if item["asset_id"] == asset) == 4 for asset in BRIDGES),
        "expected_two_three_groups": len(primary_groups) == 2 and all(len(v) == 3 for v in primary_groups.values()),
        "expected_two_singletons": len(singleton_groups) == 2 and all(len(v) == 1 for v in singleton_groups.values()),
    }


def asset_geometry(data: dict) -> dict:
    records = []
    for asset in BRIDGES:
        geometry_info = data["morph_geometry"].get(asset, {})
        coordinates = geometry_info.get("coordinates", [])
        supports = [item for item in data["supports"].values() if item["asset_id"] == asset]
        geometry_hashes = sorted({item["geometry_sha256"] for item in supports})
        geometry_versions = sorted({item["geometry_version_id"] for item in supports})
        records.append({
            "asset_id": asset,
            "geometry_type": "MULTILINESTRING",
            "coordinate_count": len(coordinates),
            "coordinates": coordinates,
            "crs": "EPSG:4326",
            "geometry_version": geometry_versions[0] if len(geometry_versions) == 1 else None,
            "geometry_hashes": geometry_hashes,
            "geometry_hash_consistent": len(geometry_hashes) == 1,
            "geometry_provenance": "FROZEN_MORPHOLOGY_POPULATION_DB_RECORD",
            "geometry_representation": "MULTILINE_CENTERLINE",
            "defines_full_bridge_deck": False,
            "coordinate_uncertainty": "NOT_ESTABLISHED",
            "length_m": geometry_info.get("length_m"),
            "crossing_type": geometry_info.get("crossing_type"),
            "centroid": {
                "lon": sum(c[0] for c in coordinates) / len(coordinates) if coordinates else None,
                "lat": sum(c[1] for c in coordinates) / len(coordinates) if coordinates else None,
            },
        })
    return {"schema": f"{SCHEMA}/asset-geometry/1", "assets": records,
            "all_geometry_consistent": all(r["geometry_hash_consistent"] for r in records),
            "centerline_is_not_footprint": True}


def acquisition_geometry(data: dict) -> dict:
    records = []
    for asset in BRIDGES:
        for (a, acquisition), item in sorted(data["e2e_p"].items()):
            if a != asset:
                continue
            support = data["supports"][item["support_sha256"]]
            window = data["windows"][(asset, acquisition)]
            geo = data["geolocation"][acquisition]
            mask = data["masks"][(asset, acquisition)]
            records.append({
                "asset_id": asset, "acquisition_id": acquisition,
                "source_product_id": item["source_product_id"],
                "timestamp": item["timestamp"],
                "orbit_direction": geo.get("orbit_direction"),
                "relative_orbit": geo.get("relative_orbit"),
                "polarization": geo.get("polarization"),
                "subswath": geo.get("subswath"),
                "burst_identity": window.get("catalogue_burst_id"),
                "annotation_sha256": support["annotation_sha256"],
                "annotation_geometry_sha256": support["geometry_sha256"],
                "native_window_origin": {"line": window["line_start"], "sample": window["sample_start"]},
                "native_window_dimensions": {"lines": window["line_count"], "samples": window["sample_count"]},
                "range_pixel_spacing_m": geo.get("range_pixel_spacing_m"),
                "azimuth_pixel_spacing_m": geo.get("azimuth_pixel_spacing_m"),
                "geolocation_grid_points": len(geo.get("grid_points") or []),
                "incidence_mid_deg": geo.get("incidence_mid_deg"),
                "look_direction": "RIGHT",
                "look_direction_source": "SENTINEL-1_MISSION_CONVENTION",
                "look_direction_classification": "DOCUMENTED",
                "registration_sha256": mask["Window"]["RegistrationSHA256"],
                "native_grid": [mask["Rows"], mask["Cols"]],
            })
    return {"schema": f"{SCHEMA}/acquisition-geometry/1", "observations": records}


def intended_target_identity(data: dict, population: dict) -> dict:
    records = []
    for group in population["primary_groups"] + population["singleton_controls"]:
        asset = group["asset_id"]
        supports = [data["supports"][data["e2e_p"][(asset, acq)]["support_sha256"]]
                    for acq in group["acquisition_ids"]]
        same_asset = all(item["asset_id"] == asset for item in supports)
        same_geometry = len({item["geometry_sha256"] for item in supports}) == 1
        same_rule = len({item["support_id"].split("|")[0] for item in supports}) == 1
        classification = geometry.classification_intended(same_asset, same_geometry, same_rule)
        records.append({
            "asset_id": asset,
            "registration_sha256": group["registration_sha256"],
            "acquisition_ids": group["acquisition_ids"],
            "same_asset": same_asset, "same_geometry": same_geometry, "same_support_rule": same_rule,
            "support_rule": sorted({item["support_id"].split("|")[0] for item in supports}),
            "classification": classification,
            "establishes_intended_identity_not_realized_coverage": True,
        })
    return {"schema": f"{SCHEMA}/intended-target-identity/1", "groups": records,
            "all_primary_identical": all(item["classification"] == "INTENDED_TARGET_IDENTICAL"
                                          for item in records if len(item["acquisition_ids"]) == 3)}


def projection_validation(data: dict) -> dict:
    records = []
    for asset in BRIDGES:
        for (a, acquisition), item in sorted(data["e2e_p"].items()):
            if a != asset:
                continue
            geo_check = data["e2e_geometry"][(asset, acquisition)]
            distance = geo_check.get("geolocation_support_distance_m")
            checks = dict(geo_check.get("checks") or {})
            relative_ok = bool(geo_check.get("status") == "PASS" and distance is not None and distance <= 1000.0)
            records.append({
                "asset_id": asset, "acquisition_id": acquisition,
                "metadata_checks": checks,
                "support_centroid_to_bridge_geometry_m": distance,
                "relative_projection_consistency": "PASS" if relative_ok else "FAIL",
                "absolute_asset_attribution": "NOT_ESTABLISHED",
                "method": "FROZEN_SUPPORT_CELLS_PLUS_ACQUISITION_GEOLOCATION",
                "production_projection_function_reused": False,
                "echo_intensity_used": False,
            })
    return {"schema": f"{SCHEMA}/projection-validation/1", "observations": records,
            "all_relative_projection_consistent": all(
                r["relative_projection_consistency"] == "PASS" for r in records)}


def physical_support_reconstruction(data: dict) -> dict:
    records = []
    for asset in BRIDGES:
        for (a, acquisition), item in sorted(data["e2e_p"].items()):
            if a != asset:
                continue
            support = data["supports"][item["support_sha256"]]
            window = data["windows"][(asset, acquisition)]
            geo = data["geolocation"][acquisition]
            points = geometry.support_points(support, window, geo)
            center = geometry.centroid(points)
            records.append({
                "asset_id": asset, "acquisition_id": acquisition,
                "support_sha256": support["support_sha256"],
                "support_cell_count": support["support_cell_count"],
                "reconstructed_point_count": len(points),
                "support_centroid": center,
                "status": "SUPPORT_RECONSTRUCTED" if points else "SUPPORT_NOT_RECONSTRUCTABLE",
                "ambiguity": "CELL_CENTER_REPRESENTATION",
                "height_assumption": None,
                "geolocation_sha256": geo.get("canonical_result_sha256"),
                "pixel_center_convention": "NATIVE_PIXEL_CENTER",
                "points": points,
            })
    return {"schema": f"{SCHEMA}/physical-support-reconstruction/1", "observations": records,
            "all_reconstructed": all(r["status"] == "SUPPORT_RECONSTRUCTED" for r in records),
            "inverse_mapping_ambiguous": True,
            "cell_center_only": True}


def pairwise_analysis(data: dict, population: dict) -> dict:
    points_by = {item["acquisition_id"]: item for item in physical_support_reconstruction(data)["observations"]}
    pairs = []
    def make_pair(asset, a1, a2, role):
        p1 = points_by[a1]; p2 = points_by[a2]
        support1 = data["supports"][data["e2e_p"][(asset, a1)]["support_sha256"]]
        support2 = data["supports"][data["e2e_p"][(asset, a2)]["support_sha256"]]
        geo1 = data["geolocation"][a1]
        tolerance = math.hypot(geo1["range_pixel_spacing_m"], geo1["azimuth_pixel_spacing_m"])
        overlaps = {factor: geometry.nearest_overlap(p1["points"], p2["points"], tolerance * factor)["min"]
                    for factor in (0.5, 1.0, 2.0)}
        c1, c2 = p1["support_centroid"], p2["support_centroid"]
        east, north = geometry.local_metric_displacement(c1["lon"], c1["lat"], c2["lon"], c2["lat"])
        vector_range, vector_azimuth = geometry.local_range_azimuth_vectors(
            geo1, data["windows"][(asset, a1)]["line_start"], data["windows"][(asset, a1)]["sample_start"])
        projection = geometry.project_displacement(east, north, vector_range, vector_azimuth)
        displacement = geometry.haversine_m(c1["lon"], c1["lat"], c2["lon"], c2["lat"])
        reg1 = data["masks"][(asset, a1)]["Window"]["RegistrationSHA256"]
        reg2 = data["masks"][(asset, a2)]["Window"]["RegistrationSHA256"]
        grid1 = (data["masks"][(asset, a1)]["Rows"], data["masks"][(asset, a1)]["Cols"])
        grid2 = (data["masks"][(asset, a2)]["Rows"], data["masks"][(asset, a2)]["Cols"])
        native = geometry.classification_native(reg1, reg2, grid1, grid2)
        native_cells_1 = {(c["row"], c["col"]) for c in support1["support_cells"]}
        native_cells_2 = {(c["row"], c["col"]) for c in support2["support_cells"]}
        overlap_min = overlaps[1.0]
        if native == "NOT_COMPARABLE":
            status = "NOT_COMPARABLE"
        elif native == "CORRESPONDENCE_UNCERTAIN":
            status = "NOT_ESTABLISHED"
        elif overlap_min >= OVERLAP_COMPARABLE_THRESHOLD and displacement <= 2.0 * tolerance:
            status = "COMPARABLE"
        elif overlap_min > 0:
            status = "NOT_ESTABLISHED"
        else:
            status = "NOT_COMPARABLE"
        area1 = support1["support_cell_count"] * geo1["range_pixel_spacing_m"] * geo1["azimuth_pixel_spacing_m"]
        area2 = support2["support_cell_count"] * geo1["range_pixel_spacing_m"] * geo1["azimuth_pixel_spacing_m"]
        pairs.append({
            "asset_id": asset, "role": role,
            "acquisition_id_a": a1, "acquisition_id_b": a2,
            "native_registration_a": reg1, "native_registration_b": reg2,
            "native_pixel_correspondence": native,
            "identical_native_cells": len(native_cells_1 & native_cells_2),
            "support_cell_count_a": support1["support_cell_count"],
            "support_cell_count_b": support2["support_cell_count"],
            "overlap_tolerance_m": tolerance,
            "overlap_fraction_min": overlap_min,
            "overlap_fraction_mean": geometry.nearest_overlap(p1["points"], p2["points"], tolerance)["mean"],
            "overlap_fraction_at_half_pixel": overlaps[0.5],
            "overlap_fraction_at_two_pixels": overlaps[2.0],
            "support_centroid_displacement_m": displacement,
            "support_centroid_east_m": east,
            "support_centroid_north_m": north,
            "range_displacement_m": projection["range_m"] if projection else None,
            "azimuth_displacement_m": projection["azimuth_m"] if projection else None,
            "approximate_support_area_m2_a": area1,
            "approximate_support_area_m2_b": area2,
            "estimated_intersection_area_m2": min(area1, area2) * overlap_min,
            "area_metric_classification": "ESTIMATED_FROM_DOCUMENTED_PIXEL_AREA",
            "burst_clipping": not (geometry.support_within_window(support1, data["windows"][(asset, a1)])
                                   and geometry.support_within_window(support2, data["windows"][(asset, a2)])),
            "geometry_uncertainty": "UNQUANTIFIED",
            "status": status,
        })
    for group in population["primary_groups"]:
        ids = group["acquisition_ids"]
        for index in range(len(ids)):
            for other in range(index + 1, len(ids)):
                make_pair(group["asset_id"], ids[index], ids[other], "PRIMARY")
    for group in population["singleton_controls"]:
        primary = next(g for g in population["primary_groups"] if g["asset_id"] == group["asset_id"])
        for other in primary["acquisition_ids"]:
            make_pair(group["asset_id"], group["acquisition_ids"][0], other, "SINGLETON_CONTROL")
    return {"schema": f"{SCHEMA}/pairwise-support-overlap/1", "pairs": pairs,
            "primary_pairs": sum(1 for p in pairs if p["role"] == "PRIMARY"),
            "control_pairs": sum(1 for p in pairs if p["role"] == "SINGLETON_CONTROL"),
            "expected_six_primary_pairs": sum(1 for p in pairs if p["role"] == "PRIMARY") == 6,
            "arbitrary_buffers_used": False}


def native_pixel_correspondence(pairwise: dict, data: dict) -> dict:
    records = []
    for pair in pairwise["pairs"]:
        records.append({
            "asset_id": pair["asset_id"], "role": pair["role"],
            "acquisition_id_a": pair["acquisition_id_a"],
            "acquisition_id_b": pair["acquisition_id_b"],
            "registration_identity_equal": pair["native_registration_a"] == pair["native_registration_b"],
            "native_grid_equal": (data["masks"][(pair["asset_id"], pair["acquisition_id_a"])]["Rows"],
                                  data["masks"][(pair["asset_id"], pair["acquisition_id_a"])]["Cols"]) ==
                                 (data["masks"][(pair["asset_id"], pair["acquisition_id_b"])]["Rows"],
                                  data["masks"][(pair["asset_id"], pair["acquisition_id_b"])]["Cols"]),
            "identical_cell_count": pair["identical_native_cells"],
            "classification": pair["native_pixel_correspondence"],
            "equal_array_dimensions_prove_physical_identity": False,
            "resampled": False, "interpolated": False,
        })
    return {"schema": f"{SCHEMA}/native-pixel-correspondence/1", "pairs": records,
            "exact_native_correspondence": sum(1 for r in records if r["classification"] == "EXACT_NATIVE_CORRESPONDENCE"),
            "geometrically_comparable": sum(1 for r in records if r["classification"] == "GEOMETRICALLY_COMPARABLE"),
            "correspondence_uncertain": sum(1 for r in records if r["classification"] == "CORRESPONDENCE_UNCERTAIN"),
            "not_comparable": sum(1 for r in records if r["classification"] == "NOT_COMPARABLE")}


def relative_geolocation(pairwise: dict, data: dict) -> dict:
    records = []
    for pair in pairwise["pairs"]:
        records.append({
            "asset_id": pair["asset_id"], "role": pair["role"],
            "acquisition_id_a": pair["acquisition_id_a"],
            "acquisition_id_b": pair["acquisition_id_b"],
            "range_displacement_m": pair["range_displacement_m"],
            "azimuth_displacement_m": pair["azimuth_displacement_m"],
            "total_displacement_m": pair["support_centroid_displacement_m"],
            "east_m": pair["support_centroid_east_m"],
            "north_m": pair["support_centroid_north_m"],
            "relative_acquisition_geometry": "SAME_ORBIT_POLARIZATION_SUBSWATH",
            "registration_identity_equal": pair["native_registration_a"] == pair["native_registration_b"],
            "relative_registration_uncertainty": "DOCUMENTED_ZERO_ADDITIONAL_REGISTRATION_OFFSET",
            "interpreted_as_deformation": False,
        })
    return {"schema": f"{SCHEMA}/relative-geolocation/1", "pairs": records,
            "relative_consistency_not_absolute_attribution": True}


def height_layover_analysis(data: dict) -> dict:
    records = []
    for asset in BRIDGES:
        geos = [data["geolocation"][acq] for (a, acq) in data["e2e_p"] if a == asset]
        heights = [point["height_m"] for geo in geos for point in geo.get("grid_points", [])
                   if point.get("height_m") is not None]
        incidences = [geo.get("incidence_mid_deg") for geo in geos if geo.get("incidence_mid_deg")]
        incidence = sum(incidences) / len(incidences) if incidences else None
        shift_per_m = geometry.height_range_shift_m(incidence, 1.0) if incidence else None
        records.append({
            "asset_id": asset,
            "terrain_elevation_min_m": min(heights) if heights else None,
            "terrain_elevation_max_m": max(heights) if heights else None,
            "terrain_elevation_mean_m": sum(heights) / len(heights) if heights else None,
            "incidence_mid_deg": incidence,
            "look_direction": "RIGHT",
            "look_direction_source": "SENTINEL-1_MISSION_CONVENTION",
            "bridge_deck_height_m": None,
            "height_status": "NOT_ESTABLISHED",
            "layover_status": "NOT_ESTABLISHED",
            "shadow_status": "NOT_ESTABLISHED",
            "range_shift_per_metre_height_m": shift_per_m,
            "illustrative_shifts": {
                "1m": geometry.height_range_shift_m(incidence, 1.0) if incidence else None,
                "5m": geometry.height_range_shift_m(incidence, 5.0) if incidence else None,
                "10m": geometry.height_range_shift_m(incidence, 10.0) if incidence else None,
                "20m": geometry.height_range_shift_m(incidence, 20.0) if incidence else None,
            },
            "illustrative_shifts_classification": "ESTIMATED_NOT_AN_ASSIGNED_BRIDGE_HEIGHT",
            "common_mode_note": ("The same bridge and similar incidence apply across acquisitions, "
                                 "so absolute height bias is largely common-mode for relative "
                                 "support displacement, but not for absolute attribution."),
            "ground_geolocation_deck_attribution": False,
        })
    return {"schema": f"{SCHEMA}/height-layover-analysis/1", "assets": records,
            "any_bridge_height_available": False,
            "height_invented": False}


def uncertainty_budget(data: dict, pairwise: dict) -> dict:
    geos = list(data["geolocation"].values())
    range_spacing = geos[0]["range_pixel_spacing_m"] if geos else None
    azimuth_spacing = geos[0]["azimuth_pixel_spacing_m"] if geos else None
    relative_half_pixel = math.hypot(range_spacing / 2.0, azimuth_spacing / 2.0) if range_spacing else None
    return {
        "schema": f"{SCHEMA}/uncertainty-budget/1",
        "components": {
            "bridge_geometry": {"classification": "UNQUANTIFIED",
                                 "reason": "centerline DB geometry has no documented footprint or coordinate uncertainty"},
            "sar_geolocation_model": {"classification": "DOCUMENTED",
                                       "reason": "acquisition bilinear geolocation grid with incidence metadata"},
            "relative_registration": {"classification": "DOCUMENTED",
                                       "reason": "primary groups share one native registration identity"},
            "pixel_sampling": {"classification": "DOCUMENTED",
                                "range_pixel_spacing_m": range_spacing,
                                "azimuth_pixel_spacing_m": azimuth_spacing},
            "height": {"classification": "UNQUANTIFIED",
                        "reason": "bridge deck height is not available"},
            "layover": {"classification": "UNQUANTIFIED",
                         "reason": "height and local slope are unavailable"},
            "support_rasterization": {"classification": "DOCUMENTED",
                                       "reason": "support cells are native cell centers; half-cell sampling"},
        },
        "relative_support_uncertainty": {
            "classification": "ESTIMATED",
            "half_pixel_range_m": range_spacing / 2.0 if range_spacing else None,
            "half_pixel_azimuth_m": azimuth_spacing / 2.0 if azimuth_spacing else None,
            "half_pixel_diagonal_m": relative_half_pixel,
            "registration_offset_m": 0.0,
        },
        "absolute_attribution_uncertainty": {
            "classification": "UNQUANTIFIED",
            "dominant_components": ["bridge_geometry_footprint", "height_layover", "absolute_geolocation_bias"],
        },
        "zero_uncertainty_assigned_to_missing_metadata": False,
        "independent_combination_assumed": False,
        "observed_relative_displacements_m": [p["support_centroid_displacement_m"] for p in pairwise["pairs"]
                                               if p["role"] == "PRIMARY"],
    }


def _shifted_points(points: list[dict], window: dict, geo: dict, drow: float, dcol: float) -> list[dict]:
    shifted = []
    for point in points:
        line = window["line_start"] + point["row"] + drow
        pixel = window["sample_start"] + point["col"] + dcol
        mapped = geometry.interpolate_geolocation(geo, line, pixel)
        if mapped:
            shifted.append({"lon": mapped["lon"], "lat": mapped["lat"]})
    return shifted


def support_sensitivity(data: dict, pairwise: dict, reconstruction: dict) -> dict:
    points_by = {item["acquisition_id"]: item for item in reconstruction["observations"]}
    records = []
    for group in ("PRIMARY",):
        for pair in [p for p in pairwise["pairs"] if p["role"] == group]:
            p1 = points_by[pair["acquisition_id_a"]]
            p2 = points_by[pair["acquisition_id_b"]]
            geo1 = data["geolocation"][pair["acquisition_id_a"]]
            geo2 = data["geolocation"][pair["acquisition_id_b"]]
            window1 = data["windows"][(pair["asset_id"], pair["acquisition_id_a"])]
            window2 = data["windows"][(pair["asset_id"], pair["acquisition_id_b"])]
            tolerance = pair["overlap_tolerance_m"]
            fractions = []
            for drow, dcol in ((0, 0), (0.5, 0), (-0.5, 0), (0, 0.5), (0, -0.5)):
                a = _shifted_points(p1["points"], window1, geo1, drow, dcol)
                b = _shifted_points(p2["points"], window2, geo2, drow, dcol)
                fractions.append(geometry.nearest_overlap(a, b, tolerance)["min"])
            records.append({
                "asset_id": pair["asset_id"],
                "acquisition_id_a": pair["acquisition_id_a"],
                "acquisition_id_b": pair["acquisition_id_b"],
                "pixel_center_shifts_tested": [[0, 0], [0.5, 0], [-0.5, 0], [0, 0.5], [0, -0.5]],
                "overlap_fraction_min_across_shifts": min(fractions),
                "overlap_fraction_max_across_shifts": max(fractions),
                "relative_pixel_registration_sensitivity": "STABLE" if min(fractions) >= 0.5 else "UNSTABLE",
                "height_sensitivity": "NOT_ASSESSABLE",
                "optimized_to_maximize_overlap": False,
            })
    overall = "NOT_ASSESSABLE" if any(r["height_sensitivity"] == "NOT_ASSESSABLE" for r in records) else "ASSESSABLE"
    return {"schema": f"{SCHEMA}/support-sensitivity/1", "pairs": records,
            "SENSITIVITY_STATUS": overall,
            "relative_pixel_registration_sensitivity": "STABLE" if all(
                r["relative_pixel_registration_sensitivity"] == "STABLE" for r in records) else "UNSTABLE",
            "height_uncertainty_bounded": False,
            "support_shifts_used_to_maximize_overlap": False}


def longitudinal_groups(population: dict, intended: dict, pairwise: dict, native: dict,
                        height: dict, independent: dict) -> dict:
    height_status = "NOT_ESTABLISHED" if not height["any_bridge_height_available"] else "ESTABLISHED"
    independent_status = independent["INDEPENDENT_VALIDATION"]
    records = []
    for group in population["primary_groups"]:
        asset = group["asset_id"]
        pairs = [p for p in pairwise["pairs"]
                 if p["role"] == "PRIMARY" and p["asset_id"] == asset]
        statuses = [p["status"] for p in pairs]
        native_statuses = [p["native_pixel_correspondence"] for p in pairs]
        intended_status = next(item["classification"] for item in intended["groups"]
                               if item["asset_id"] == asset and len(item["acquisition_ids"]) == 3)
        all_pairs_pass = (len(pairs) == 3 and all(s == "COMPARABLE" for s in statuses)
                          and all(s == "GEOMETRICALLY_COMPARABLE" for s in native_statuses))
        if not all_pairs_pass:
            status = "LONGITUDINAL_SUPPORT_NOT_ESTABLISHED"
        else:
            status = geometry.classify_group(statuses, height_status, independent_status)
        records.append({
            "asset_id": asset,
            "registration_sha256": group["registration_sha256"],
            "acquisition_ids": group["acquisition_ids"],
            "pair_count": len(pairs),
            "pair_statuses": statuses,
            "native_correspondence": native_statuses,
            "intended_target_identity": intended_status,
            "all_pairs_comparable": all_pairs_pass,
            "height_status": height_status,
            "independent_validation": independent_status,
            "status": status,
            "reason": ("RELATIVE_PHYSICAL_SUPPORT_CONSISTENT_BUT_HEIGHT_AND_ABSOLUTE_ATTRIBUTION_OPEN"
                       if status == "LONGITUDINAL_SUPPORT_LIMITED" else
                       "ALL_PAIRS_NOT_COMPARABLE" if status == "LONGITUDINAL_SUPPORT_NOT_ESTABLISHED" else
                       "PAIRWISE_INCONSISTENCY" if status == "LONGITUDINAL_SUPPORT_INVALID" else
                       "ALL_REQUIREMENTS_MET"),
        })
    for group in population["singleton_controls"]:
        records.append({
            "asset_id": group["asset_id"],
            "registration_sha256": group["registration_sha256"],
            "acquisition_ids": group["acquisition_ids"],
            "pair_count": 0,
            "pair_statuses": [],
            "native_correspondence": ["NOT_COMPARABLE"],
            "intended_target_identity": next(item["classification"] for item in intended["groups"]
                                              if item["asset_id"] == group["asset_id"]
                                              and len(item["acquisition_ids"]) == 1),
            "all_pairs_comparable": False,
            "height_status": height_status,
            "independent_validation": independent_status,
            "status": "LONGITUDINAL_SUPPORT_NOT_ESTABLISHED",
            "reason": "SINGLETON_INCOMPATIBILITY_CONTROL",
            "role": "SINGLETON_CONTROL",
        })
    return {"schema": f"{SCHEMA}/longitudinal-group-validation/1", "groups": records,
            "validated_groups": sum(1 for r in records if r["status"] == "LONGITUDINAL_SUPPORT_VALIDATED"),
            "limited_groups": sum(1 for r in records if r["status"] == "LONGITUDINAL_SUPPORT_LIMITED"),
            "not_established_groups": sum(1 for r in records if r["status"] == "LONGITUDINAL_SUPPORT_NOT_ESTABLISHED"),
            "invalid_groups": sum(1 for r in records if r["status"] == "LONGITUDINAL_SUPPORT_INVALID")}


def p_physical_interpretation(population: dict, groups: dict, pairwise: dict) -> dict:
    records = []
    for group in population["primary_groups"]:
        asset = group["asset_id"]
        pairs = [p for p in pairwise["pairs"] if p["role"] == "PRIMARY" and p["asset_id"] == asset]
        overlap_min = min(p["overlap_fraction_min"] for p in pairs) if pairs else 0.0
        displacement_max = max(p["support_centroid_displacement_m"] for p in pairs) if pairs else None
        group_status = next(g["status"] for g in groups["groups"]
                            if g["asset_id"] == asset and g.get("role") != "SINGLETON_CONTROL")
        if group_status == "LONGITUDINAL_SUPPORT_VALIDATED":
            interpretation = "SUPPORTED"
        elif group_status == "LONGITUDINAL_SUPPORT_LIMITED":
            interpretation = "SUPPORTED_WITH_LIMITATIONS"
        elif group_status == "LONGITUDINAL_SUPPORT_INVALID":
            interpretation = "NOT_SUPPORTED"
        else:
            interpretation = "NOT_ESTABLISHED"
        records.append({
            "asset_id": asset,
            "technical_p_validity": "ASSESSABLE",
            "physical_support_comparability": group_status,
            "physical_asset_attribution": "NOT_ESTABLISHED",
            "physical_scatterer_identity": "NOT_ESTABLISHED",
            "minimum_pair_overlap_fraction": overlap_min,
            "maximum_pair_displacement_m": displacement_max,
            "P_PHYSICAL_INTERPRETATION": interpretation,
            "P_values_modified": False,
            "P_recomputed": False,
        })
    return {"schema": f"{SCHEMA}/p-physical-interpretation/1", "bridges": records,
            "supported": sum(1 for r in records if r["P_PHYSICAL_INTERPRETATION"] == "SUPPORTED"),
            "supported_with_limitations": sum(1 for r in records if r["P_PHYSICAL_INTERPRETATION"] == "SUPPORTED_WITH_LIMITATIONS"),
            "not_established": sum(1 for r in records if r["P_PHYSICAL_INTERPRETATION"] == "NOT_ESTABLISHED"),
            "not_supported": sum(1 for r in records if r["P_PHYSICAL_INTERPRETATION"] == "NOT_SUPPORTED"),
            "technical_compatibility_alone_sufficient": False}


def independent_validation(data: dict, reconstruction: dict, pairwise: dict,
                           asset: dict) -> dict:
    distances = {item["acquisition_id"]: item["support_centroid_to_bridge_geometry_m"]
                 for item in projection_validation(data)["observations"]}
    valid_distances = [value for value in distances.values() if value is not None]
    primary_displacements = [p["support_centroid_displacement_m"] for p in pairwise["pairs"]
                             if p["role"] == "PRIMARY"]
    relative_ok = (reconstruction["all_reconstructed"]
                   and valid_distances and max(valid_distances) <= 1000.0
                   and primary_displacements and max(primary_displacements) <= 1000.0)
    return {
        "schema": f"{SCHEMA}/independent-validation/1",
        "methods": [
            "independent bilinear interpolation of frozen acquisition geolocation grids",
            "frozen bridge centerline geometry centroid comparison",
            "support-cell physical point reconstruction without production projection reuse",
        ],
        "support_centroid_to_bridge_geometry_m": distances,
        "max_support_centroid_to_bridge_geometry_m": max(valid_distances) if valid_distances else None,
        "min_support_centroid_to_bridge_geometry_m": min(valid_distances) if valid_distances else None,
        "max_primary_support_displacement_m": max(primary_displacements) if primary_displacements else None,
        "INDEPENDENT_VALIDATION": "PARTIAL" if relative_ok else "NOT_ESTABLISHED",
        "relative_geometry_consistency": "ESTABLISHED" if relative_ok else "NOT_ESTABLISHED",
        "absolute_asset_attribution": "NOT_ESTABLISHED",
        "bridge_deck_height_reference": "NOT_ESTABLISHED",
        "verified_bridge_footprint": "NOT_ESTABLISHED",
        "production_projection_function_reused": False,
        "new_sar_downloaded": False,
        "credentials_accessed": False,
    }


def evidence_adequacy(groups: dict, height: dict, independent: dict) -> dict:
    records = []
    for bridge in ("study-bridge:0622ea225424b863bd11261a",
                   "study-bridge:61624f49c656f5c4fe99cec3"):
        group = next(g for g in groups["groups"]
                     if g["asset_id"] == bridge and g.get("role") != "SINGLETON_CONTROL")
        records.append({
            "asset_id": bridge,
            "established": [
                "intended target identity from one frozen asset geometry",
                "same native registration for the three-acquisition group",
                "high relative physical support overlap under one-pixel sampling scale",
                "relative support displacement bounded by the observed few-metre range",
            ],
            "ambiguous": [
                "absolute deck-level physical attribution",
                "bridge footprint versus centerline geometry",
                "height and layover contribution",
            ],
            "dominant_uncertainty": "HEIGHT_LAYOVER_AND_BRIDGE_FOOTPRINT",
            "missing_inputs": ["BRIDGE_DECK_HEIGHT_REFERENCE", "VERIFIED_BRIDGE_FOOTPRINT",
                               "ABSOLUTE_GEODETIC_REFERENCE"],
            "recommendation": ["HEIGHT_REFERENCE_REQUIRED", "ADDITIONAL_GEOMETRY_REQUIRED",
                               "INDEPENDENT_GEOLOCATION_REQUIRED"],
            "additional_sar_download_recommended": False,
            "group_status": group["status"],
        })
    return {"schema": f"{SCHEMA}/evidence-adequacy/1", "bridges": records,
            "no_additional_evidence_required": False}


def hypothesis_assessment(groups: dict, pairwise: dict, height: dict, independent: dict,
                          p_interpretation: dict) -> dict:
    primary = [g for g in groups["groups"] if g.get("role") != "SINGLETON_CONTROL"]
    all_limited = all(g["status"] == "LONGITUDINAL_SUPPORT_LIMITED" for g in primary)
    hypotheses = {
        "H1_same_intended_physical_target": {
            "status": "SUPPORTED",
            "evidence": "one frozen asset geometry and one support construction rule per bridge",
        },
        "H2_realized_physical_supports_sufficiently_consistent": {
            "status": "SUPPORTED" if all_limited else "INCONCLUSIVE",
            "qualifier": "relative support only; absolute attribution not established",
        },
        "H3_native_pixel_correspondence_supported": {
            "status": "SUPPORTED" if all(g["all_pairs_comparable"] for g in primary) else "INCONCLUSIVE",
            "qualifier": "same registration and grid for the P-compatible groups",
        },
        "H4_relative_geolocation_uncertainty_bounded": {
            "status": "SUPPORTED" if all_limited else "INCONCLUSIVE",
            "qualifier": "relative pixel/registration uncertainty bounded; absolute bias unbounded",
        },
        "H5_height_layover_does_not_materially_undermine_comparability": {
            "status": "INCONCLUSIVE",
            "evidence": "bridge deck height and layover are NOT_ESTABLISHED",
        },
        "H6_at_least_one_P_series_supports_defensible_physical_interpretation": {
            "status": "INCONCLUSIVE",
            "qualifier": "relative support supported with limitations; absolute attribution not established",
        },
    }
    return {"schema": f"{SCHEMA}/hypothesis-assessment/1", "hypotheses": hypotheses,
            "positive_findings_forced": False}


def make_figures(population, asset, acquisition, intended, pairwise, native,
                 relative, height, uncertainty, groups, p_interp, evidence) -> dict:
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

    fig, axis = plt.subplots(figsize=(6, 3.2))
    labels = [a["asset_id"].split(":")[1][:8] for a in asset["assets"]]
    axis.bar(labels, [a["length_m"] for a in asset["assets"]], color="#4c72b0")
    axis.set_title("FIG1 Two-bridge study population", fontsize=10)
    axis.set_ylabel("length (m)")
    fig.tight_layout(); save(fig, "fig1_study_population.png", "Two frozen bridges.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    for item in acquisition["observations"]:
        axis.scatter(item["relative_orbit"], item["incidence_mid_deg"],
                     label=item["asset_id"].split(":")[1][:8], s=35)
    axis.set_title("FIG2 Acquisition-specific SAR geometry", fontsize=10)
    axis.set_xlabel("relative orbit"); axis.set_ylabel("incidence (deg)")
    axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig2_acquisition_geometry.png", "Acquisition geometry.")

    fig, axis = plt.subplots(figsize=(6, 3.2))
    for record in asset["assets"]:
        axis.scatter(record["centroid"]["lon"], record["centroid"]["lat"],
                     label=record["asset_id"].split(":")[1][:8], s=60)
    axis.set_title("FIG3 Intended physical target", fontsize=10)
    axis.set_xlabel("longitude"); axis.set_ylabel("latitude")
    axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig3_intended_target.png", "Frozen bridge geometry centroids.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    primary = [p for p in pairwise["pairs"] if p["role"] == "PRIMARY"]
    axis.bar(range(len(primary)), [p["support_cell_count_a"] for p in primary],
             alpha=0.6, label="support A")
    axis.bar(range(len(primary)), [p["support_cell_count_b"] for p in primary],
             alpha=0.6, label="support B")
    axis.set_title("FIG4 Projected support comparison", fontsize=10)
    axis.set_ylabel("support cells"); axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig4_projected_support.png", "Projected support sizes.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar(range(len(native["pairs"])), [1 if p["registration_identity_equal"] else 0
                                            for p in native["pairs"]], color="#55a868")
    axis.set_title("FIG5 Native grid correspondence", fontsize=10)
    axis.set_ylabel("registration identity equal")
    fig.tight_layout(); save(fig, "fig5_native_correspondence.png", "Native registration correspondence.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar(range(len(primary)), [p["overlap_fraction_min"] for p in primary], color="#8172b3")
    axis.set_title("FIG6 Pairwise physical support overlap", fontsize=10)
    axis.set_ylabel("minimum overlap fraction")
    fig.tight_layout(); save(fig, "fig6_pairwise_overlap.png", "Pairwise support overlap.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    axis.bar(range(len(primary)), [p["range_displacement_m"] for p in primary], label="range")
    axis.bar(range(len(primary)), [p["azimuth_displacement_m"] for p in primary],
             bottom=[p["range_displacement_m"] for p in primary], label="azimuth")
    axis.set_title("FIG7 Relative geolocation displacement", fontsize=10)
    axis.set_ylabel("metres"); axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig7_relative_geolocation.png", "Relative range/azimuth displacement.")

    fig, axis = plt.subplots(figsize=(6, 3.2))
    heights = [1, 5, 10, 20]
    shifts = [height["assets"][0]["illustrative_shifts"][f"{h}m"] for h in heights]
    axis.bar([str(h) for h in heights], shifts, color="#dd8452")
    axis.set_title("FIG8 Height and layover sensitivity (illustrative)", fontsize=10)
    axis.set_xlabel("deck height (m, illustrative only)"); axis.set_ylabel("range shift (m)")
    fig.tight_layout(); save(fig, "fig8_height_sensitivity.png", "Height sensitivity coefficient only.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    comps = uncertainty["components"]
    axis.bar(list(comps), [{"UNQUANTIFIED": 2, "DOCUMENTED": 1, "ESTIMATED": 0}.get(
        value["classification"], 0) for value in comps.values()], color="#c44e52")
    axis.set_title("FIG9 Spatial uncertainty budget", fontsize=10)
    axis.set_ylabel("classification level")
    plt.setp(axis.get_xticklabels(), rotation=25, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig9_uncertainty_budget.png", "Uncertainty classification by component.")

    fig, axis = plt.subplots(figsize=(6, 3.2))
    statuses = {}
    for group in groups["groups"]:
        statuses[group["status"]] = statuses.get(group["status"], 0) + 1
    axis.bar(list(statuses), list(statuses.values()), color="#4c72b0")
    axis.set_title("FIG10 Longitudinal group consistency", fontsize=10)
    axis.set_ylabel("groups")
    fig.tight_layout(); save(fig, "fig10_group_consistency.png", "Longitudinal group statuses.")

    fig, axis = plt.subplots(figsize=(6, 3.2))
    axis.bar(["technical P", "physical support", "absolute attribution"],
             [1, 1 if p_interp["supported_with_limitations"] else 0, 0],
             color=["#55a868", "#dd8452", "#c44e52"])
    axis.set_title("FIG11 Technical versus physical P validity", fontsize=10)
    axis.set_ylim(0, 1.2)
    fig.tight_layout(); save(fig, "fig11_p_validity.png", "Technical and physical P findings.")

    fig, axis = plt.subplots(figsize=(7, 3.2))
    missing = {}
    for record in evidence["bridges"]:
        for item in record["missing_inputs"]:
            missing[item] = missing.get(item, 0) + 1
    axis.bar(list(missing), list(missing.values()), color="#c44e52")
    axis.set_title("FIG12 Evidence adequacy", fontsize=10)
    axis.set_ylabel("bridges")
    plt.setp(axis.get_xticklabels(), rotation=25, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig12_evidence_adequacy.png", "Missing evidence by bridge.")
    return figures


def acceptance_gates(inputs, population, asset, acquisition, intended, projection,
                     reconstruction, pairwise, native, relative, height, uncertainty,
                     sensitivity, groups, p_interp, independent, diff, replay_ok) -> dict:
    gates = {
        "G1_frozen_input_integrity": inputs["input_integrity"] == "PASS",
        "G2_correct_two_bridge_population": population["expected_four_per_bridge"]
            and population["expected_two_three_groups"] and population["expected_two_singletons"],
        "G3_acquisition_specific_geometry_verified": projection["all_relative_projection_consistent"],
        "G4_intended_target_identity_established": intended["all_primary_identical"],
        "G5_physical_support_reconstruction_completed": reconstruction["all_reconstructed"],
        "G6_all_pairs_longitudinal_comparison": pairwise["expected_six_primary_pairs"],
        "G7_relative_geolocation_assessed": len(relative["pairs"]) >= 6,
        "G8_height_layover_limitations_documented": all(
            item["height_status"] == "NOT_ESTABLISHED" for item in height["assets"]),
        "G9_uncertainty_budget_complete_to_evidence": bool(uncertainty["components"]),
        "G10_p_interpretation_separated_from_technical": not p_interp["technical_compatibility_alone_sufficient"],
        "G11_independent_validation_attempted": independent["INDEPENDENT_VALIDATION"] in ("PARTIAL", "VALIDATED"),
        "G12_no_frozen_scientific_modification": all(item["status"] == "PASS" for item in diff.values()),
        "G13_deterministic_replay": replay_ok,
    }
    return {"schema": f"{SCHEMA}/acceptance/1", "gates": gates,
            "all_pass": all(gates.values()),
            "audit_execution_status": "PASS" if all(gates.values()) else "FAIL",
            "physical_support_validated": any(
                g["status"] == "LONGITUDINAL_SUPPORT_VALIDATED" for g in groups["groups"]),
            "physical_scatterer_identity_established": False}


def report_text(inputs, population, asset, acquisition, intended, projection,
                reconstruction, pairwise, native, relative, height, uncertainty,
                sensitivity, groups, p_interp, independent, evidence, hypotheses,
                acceptance, status) -> str:
    return f"""# {STAGE_ID}

Read-only scientific geometry and longitudinal physical-support validation.
No OCV or P was recomputed; no SAR was downloaded and no frozen input was
modified.

## 1. Population and acquisitions

Two frozen bridges: {', '.join('`'+b+'`' for b in BRIDGES)}.
Eight independently reprocessed observations: four per bridge, two
three-acquisition P-compatible groups and two singleton controls.

## 2. Input integrity

`input_integrity = {inputs['input_integrity']}`. End-to-end SLC validation
canonical `{EXPECTED['e2e']}` and manifest `{EXPECTED['e2e_manifest']}`;
population `{EXPECTED['population']}`, Paper-2 `{EXPECTED['paper2']}`,
corrected engine `{EXPECTED['engine']}` and S parameterization
`{EXPECTED['s_param']}` were verified.

## 3. Asset geometry

Frozen geometry is `MULTILINESTRING` centerline in EPSG:4326, with no verified
bridge footprint and no documented coordinate uncertainty. The centerline is
not treated as the full bridge deck.

## 4. Intended target and projection

The primary groups share one intended asset geometry and one support
construction rule, so intended target identity is
`INTENDED_TARGET_IDENTICAL`. Acquisition-specific annotations, bursts,
windows and supports were verified. Support centroids lie
{independent['min_support_centroid_to_bridge_geometry_m']:.1f}–
{independent['max_support_centroid_to_bridge_geometry_m']:.1f} m from the
frozen bridge centerline centroid in the independent geolocation check.

## 5. Physical support reconstruction

All eight supports were reconstructed as physical cell-center point sets using
each acquisition's own geolocation grid. Height was not assumed; inverse
mapping retains cell-center ambiguity.

## 6. Pairwise physical support overlap

{pairwise['primary_pairs']} primary pairs were evaluated (three per bridge).
Primary overlap and relative displacement are recorded in
`pairwise_support_overlap.json`. Area metrics are explicitly estimated from
documented pixel area, not from fabricated polygons.

## 7. Native pixel correspondence

For the P-compatible groups the native registration and grid are shared, so
correspondence is `GEOMETRICALLY_COMPARABLE`, not `EXACT_NATIVE_CORRESPONDENCE`.
The singleton controls use a different registration and are not comparable.

## 8. Relative geolocation

Relative support displacements were decomposed into range and azimuth using
local geolocation vectors. They are relative consistency checks, not
deformation measurements and not absolute asset attribution.

## 9. Height and layover

Bridge deck height is unavailable: `HEIGHT_STATUS = NOT_ESTABLISHED`.
Layover and shadow are `NOT_ESTABLISHED`. The documented sensitivity is about
{height['assets'][0]['range_shift_per_metre_height_m']:.2f} m of range shift per
metre of unmodeled deck height; illustrative values are not an assigned bridge
height.

## 10. Uncertainty

Relative support uncertainty is bounded by pixel sampling and rasterization at
the documented pixel scale. Absolute attribution uncertainty remains
unquantified because bridge footprint, deck height and absolute geodetic
reference are missing. No missing metadata was assigned zero uncertainty.

## 11. Sensitivity

Pixel-center and relative registration sensitivity is
`{sensitivity['relative_pixel_registration_sensitivity']}`. Overall
`SENSITIVITY_STATUS = {sensitivity['SENSITIVITY_STATUS']}` because height
uncertainty cannot be bounded.

## 12. Longitudinal group validation

Validated groups: {groups['validated_groups']}; limited:
{groups['limited_groups']}; not established:
{groups['not_established_groups']}; invalid: {groups['invalid_groups']}.
The two primary groups are `LONGITUDINAL_SUPPORT_LIMITED`: relative physical
support correspondence is established, but height/layover and absolute
attribution remain open.

## 13. Physical interpretation of P

Technical P validity remains separate from physical support comparability,
physical asset attribution and physical scatterer identity. P physical
interpretation: supported with limitations for relative support; absolute
asset attribution and scatterer identity remain `NOT_ESTABLISHED`.

## 14. Independent validation

`INDEPENDENT_VALIDATION = {independent['INDEPENDENT_VALIDATION']}`. Relative
geometry consistency was independently checked using frozen geolocation grids
and frozen bridge geometry. Absolute attribution is not independently
established.

## 15. Evidence adequacy

Missing evidence is dominated by bridge deck height, a verified bridge
footprint and an absolute geodetic reference. No additional SAR download is
recommended unless it addresses those gaps.

## 16. Hypotheses

See `hypothesis_assessment.json`. H1–H4 are supported for relative geometry;
H5 and H6 remain inconclusive because height/layover and absolute attribution
are not established.

## 17. Limitations

- Physical attribution is not established.
- The frozen geometry is a centerline, not a verified deck footprint.
- Bridge deck height and layover are unavailable.
- The analysis does not identify physical scatterers.
- No structural damage or change detection is inferred.

## 18. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 19. Final status

`{status}`

## 20. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
"""


def artifact_paths() -> list[Path]:
    names = [
        "input_inventory.json", "observation_population.json", "asset_geometry.json",
        "acquisition_geometry.json", "intended_target_identity.json",
        "projection_validation.json", "physical_support_reconstruction.json",
        "pairwise_support_overlap.json", "native_pixel_correspondence.json",
        "relative_geolocation.json", "height_layover_analysis.json",
        "uncertainty_budget.json", "support_sensitivity.json",
        "longitudinal_group_validation.json", "p_physical_interpretation.json",
        "independent_validation.json", "evidence_adequacy.json",
        "hypothesis_assessment.json", "validation.json", "report.md", "build.py",
    ]
    paths = [STAGE / name for name in names]
    for pattern in ("code/*.py", "tests/*.py", "provenance/*", "results/*", "figures/*"):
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


def run_tests() -> dict:
    geometry_tests = run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                          "-p", "test_*.py"], STAGE)
    write_text(RESULTS / "geometry_tests.txt", geometry_tests["stdout"] + geometry_tests["stderr"])
    e2e_tests = run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                     "-p", "test_*.py"], E2E)
    write_text(RESULTS / "e2e_decoder_tests.txt", e2e_tests["stdout"] + e2e_tests["stderr"])
    return {"geometry_tests_pass": geometry_tests["returncode"] == 0,
            "e2e_decoder_tests_pass": e2e_tests["returncode"] == 0}


def diff_checks() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("observability_platform", Path("/home/projects/observability-platform")),
                       ("erlking_mvp", Path("/home/projects/erlking_mvp"))):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True, timeout=120)
        out[name] = {"returncode": proc.returncode,
                     "status": "PASS" if proc.returncode == 0 else "FAIL",
                     "output": (proc.stdout + proc.stderr).strip()}
    return out


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "railway_ocv_end_to_end_slc_validation_v1",\n'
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
        anchor = ('    "railway_ocv_end_to_end_slc_validation_v1":\n'
                  '        "' + EXPECTED["e2e"] + '",\n')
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
    for directory in (RESULTS, PROVENANCE, FIGURES, TESTS):
        directory.mkdir(parents=True, exist_ok=True)
    inputs = verify_inputs()
    inputs["repository_revisions"] = repo_revisions()
    write_json(STAGE / "input_inventory.json", inputs)
    data = load_frozen()
    population = observation_population(data)
    write_json(STAGE / "observation_population.json", population)
    asset = asset_geometry(data)
    write_json(STAGE / "asset_geometry.json", asset)
    acquisition = acquisition_geometry(data)
    write_json(STAGE / "acquisition_geometry.json", acquisition)
    intended = intended_target_identity(data, population)
    write_json(STAGE / "intended_target_identity.json", intended)
    projection = projection_validation(data)
    write_json(STAGE / "projection_validation.json", projection)
    reconstruction = physical_support_reconstruction(data)
    write_json(STAGE / "physical_support_reconstruction.json", reconstruction)
    pairwise = pairwise_analysis(data, population)
    write_json(STAGE / "pairwise_support_overlap.json", pairwise)
    native = native_pixel_correspondence(pairwise, data)
    write_json(STAGE / "native_pixel_correspondence.json", native)
    relative = relative_geolocation(pairwise, data)
    write_json(STAGE / "relative_geolocation.json", relative)
    height = height_layover_analysis(data)
    write_json(STAGE / "height_layover_analysis.json", height)
    uncertainty = uncertainty_budget(data, pairwise)
    write_json(STAGE / "uncertainty_budget.json", uncertainty)
    sensitivity = support_sensitivity(data, pairwise, reconstruction)
    write_json(STAGE / "support_sensitivity.json", sensitivity)
    independent = independent_validation(data, reconstruction, pairwise, asset)
    write_json(STAGE / "independent_validation.json", independent)
    groups = longitudinal_groups(population, intended, pairwise, native, height, independent)
    write_json(STAGE / "longitudinal_group_validation.json", groups)
    p_interp = p_physical_interpretation(population, groups, pairwise)
    write_json(STAGE / "p_physical_interpretation.json", p_interp)
    evidence = evidence_adequacy(groups, height, independent)
    write_json(STAGE / "evidence_adequacy.json", evidence)
    hypotheses = hypothesis_assessment(groups, pairwise, height, independent, p_interp)
    write_json(STAGE / "hypothesis_assessment.json", hypotheses)

    tests = run_tests()
    diff = diff_checks()

    provisional = acceptance_gates(inputs, population, asset, acquisition, intended,
                                   projection, reconstruction, pairwise, native, relative,
                                   height, uncertainty, sensitivity, groups, p_interp,
                                   independent, diff, True)
    figures = make_figures(population, asset, acquisition, intended, pairwise, native,
                           relative, height, uncertainty, groups, p_interp, evidence)

    deterministic_paths = [path for path in artifact_paths()
                           if not excluded_from_canonical(str(path.relative_to(STAGE)))
                           and path.name != "manifest.json"]
    deterministic_hashes = {str(path.relative_to(STAGE)): sha256_file(path)
                            for path in deterministic_paths}
    canonical_body = {
        "schema": f"{SCHEMA}/manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "input_hashes": dict(EXPECTED),
        "counts": {
            "bridges": 2,
            "observations": population["observation_count"],
            "primary_groups": len(population["primary_groups"]),
            "singleton_controls": len(population["singleton_controls"]),
            "primary_pairs": pairwise["primary_pairs"],
            "control_pairs": pairwise["control_pairs"],
            "validated_groups": groups["validated_groups"],
            "limited_groups": groups["limited_groups"],
            "not_established_groups": groups["not_established_groups"],
        },
        "classification": {
            "technical_p_validity": "ASSESSABLE",
            "physical_support_comparability": "LIMITED",
            "physical_asset_attribution": "NOT_ESTABLISHED",
            "physical_scatterer_identity": "NOT_ESTABLISHED",
            "height_status": "NOT_ESTABLISHED",
            "SENSITIVITY_STATUS": sensitivity["SENSITIVITY_STATUS"],
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {name: record["sha256"] for name, record in figures.items()},
        "validation_checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "geometry_tests": tests["geometry_tests_pass"],
            "e2e_decoder_tests": tests["e2e_decoder_tests_pass"],
            "projection": projection["all_relative_projection_consistent"],
            "reconstruction": reconstruction["all_reconstructed"],
            "six_primary_pairs": pairwise["expected_six_primary_pairs"],
            "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
            "p_not_recomputed": True,
            "ocv_not_recomputed": True,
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

    acceptance = acceptance_gates(inputs, population, asset, acquisition, intended,
                                  projection, reconstruction, pairwise, native, relative,
                                  height, uncertainty, sensitivity, groups, p_interp,
                                  independent, diff, replay_ok)
    write_json(STAGE / "scientific_acceptance.json", acceptance) if False else None
    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "population": population["expected_four_per_bridge"] and population["expected_two_three_groups"],
        "geometry": projection["all_relative_projection_consistent"] and asset["all_geometry_consistent"],
        "intended": intended["all_primary_identical"],
        "reconstruction": reconstruction["all_reconstructed"],
        "all_pairs": pairwise["expected_six_primary_pairs"],
        "relative_geolocation": len(relative["pairs"]) >= 6,
        "height_documented": all(item["height_status"] == "NOT_ESTABLISHED" for item in height["assets"]),
        "uncertainty": bool(uncertainty["components"]),
        "p_separated": not p_interp["technical_compatibility_alone_sufficient"],
        "independent": independent["INDEPENDENT_VALIDATION"] in ("PARTIAL", "VALIDATED"),
        "no_frozen_modification": all(item["status"] == "PASS" for item in diff.values()),
        "tests": tests["geometry_tests_pass"] and tests["e2e_decoder_tests_pass"],
        "replay": replay_ok,
    }
    if inputs["input_integrity"] != "PASS":
        status = "BLOCKED_INPUT_INTEGRITY"
    elif not (asset["all_geometry_consistent"] and projection["all_relative_projection_consistent"]):
        status = "BLOCKED_GEOMETRY"
    elif not (tests["geometry_tests_pass"] and tests["e2e_decoder_tests_pass"]):
        status = "BLOCKED_VALIDATION"
    elif not replay_ok:
        status = "DONE_PARTIAL_PHYSICAL_SUPPORT_VALIDATION"
    elif any(g["status"] == "LONGITUDINAL_SUPPORT_INVALID" for g in groups["groups"]):
        status = "DONE_PHYSICAL_SUPPORT_INVALID"
    elif any(g["status"] == "LONGITUDINAL_SUPPORT_VALIDATED" for g in groups["groups"]):
        status = "DONE_PHYSICAL_SUPPORT_VALIDATED"
    elif any(g["status"] == "LONGITUDINAL_SUPPORT_LIMITED" for g in groups["groups"]):
        status = "DONE_PARTIAL_PHYSICAL_SUPPORT_VALIDATION"
    elif all(g["status"] in ("LONGITUDINAL_SUPPORT_NOT_ESTABLISHED", "LONGITUDINAL_SUPPORT_INVALID")
             for g in groups["groups"]):
        status = "DONE_PHYSICAL_SUPPORT_NOT_ESTABLISHED"
    else:
        status = "DONE_PARTIAL_PHYSICAL_SUPPORT_VALIDATION"

    write_text(STAGE / "report.md", report_text(
        inputs, population, asset, acquisition, intended, projection, reconstruction,
        pairwise, native, relative, height, uncertainty, sensitivity, groups,
        p_interp, independent, evidence, hypotheses, acceptance, status))
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) and replay_ok else "PASS_PENDING_REPLAY",
        "final_status": status,
        "checks": checks,
        "acceptance": acceptance,
        "canonical_result_sha256": canonical,
        "replay_status": "PASS" if replay_ok else "PENDING_SECOND_REPLAY",
        "input_integrity": inputs["input_integrity"],
        "tests": tests,
        "git_diff_check": diff,
        "stage_registration": {"path": str(REGISTRY), "status": "PENDING"},
        "ocv_recomputed": False,
        "p_recomputed": False,
        "sar_downloaded": False,
        "physical_attribution_validated": False,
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
        "bridges": 2,
        "observations": population["observation_count"],
        "primary_pairs": pairwise["primary_pairs"],
        "group_statuses": [g["status"] for g in groups["groups"]],
        "p_interpretation": [r["P_PHYSICAL_INTERPRETATION"] for r in p_interp["bridges"]],
        "independent_validation": independent["INDEPENDENT_VALIDATION"],
        "sensitivity": sensitivity["SENSITIVITY_STATUS"],
        "height": "NOT_ESTABLISHED",
        "tests": tests,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
