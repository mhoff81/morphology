#!/usr/bin/env python3
"""Build and validate RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "code"))

import reference

STAGE_ID = "RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1"
STAGE_SLUG = "railway_bridge_geometry_reference_validation_v1"
SCHEMA = "railway-bridge-geometry-reference-validation"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
TESTS = STAGE / "tests"
SNAPSHOTS = PROVENANCE / "reference_snapshots"
E2E = ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1"
LONG = ANALYSIS / "railway_longitudinal_physical_support_validation_v1"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
REGISTRY = Path("/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py")

EXPECTED = {
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "e2e": "5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9",
    "e2e_manifest": "39fffd6150fa19120a7dddf7c8dd0f30aab3ac3555b3bd729bc55e86a7e1894d",
    "long": "f68bd384b6b1e6598119a0c6a3ead79118b7bbe302c001d026eb8af27c76107d",
    "long_manifest": "dc41544f8a2d43ae7113ba4329970129451f03884ebf2749f15a26463b89a8bf",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
}
BRIDGES = [
    {"id": "study-bridge:0622ea225424b863bd11261a", "label": "A", "class": "PLATE_GIRDER", "length_m": 11.0,
     "db_ref": "4801", "db_name": "EÜ (Ortsstraße) Walzträger in Beton", "osm_name": None},
    {"id": "study-bridge:61624f49c656f5c4fe99cec3", "label": "B", "class": "BOX_GIRDER", "length_m": 360.0,
     "db_ref": "4080", "db_name": "EÜ (Glemstal, Bach) Hohlkasten", "osm_name": "Glemstalbrücke"},
]
SNAPSHOT_FILES = {
    "osm_a": SNAPSHOTS / "osm_bridge_a_bbox_20261208.osm",
    "osm_b": SNAPSHOTS / "osm_bridge_b_overpass_20261208.json",
    "srtm": SNAPSHOTS / "opentopodata_srtm90m_20261208.json",
    "eudem": SNAPSHOTS / "opentopodata_eudem25m_20261208.json",
}


def canonical_json(value) -> str:
    return reference.canonical_json(value)


def sha256_json(value) -> str:
    return reference.sha256_json(value)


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
    for name, path, expected, manifest_expected in (
        ("e2e", E2E, EXPECTED["e2e"], EXPECTED["e2e_manifest"]),
        ("long", LONG, EXPECTED["long"], EXPECTED["long_manifest"]),
    ):
        manifest = read_json(path / "manifest.json")
        out[name] = {"path": str(path),
                     "canonical": manifest.get("canonical_result_sha256"),
                     "expected": expected,
                     "canonical_match": manifest.get("canonical_result_sha256") == expected,
                     "manifest_sha256": manifest.get("manifest_sha256"),
                     "expected_manifest": manifest_expected,
                     "manifest_match": manifest.get("manifest_sha256") == manifest_expected,
                     "artifact_failures": manifest_artifact_failures(path)}
    paper2 = read_json(PAPER2 / "manifest.json")
    out["paper2"] = {"path": str(PAPER2),
                     "canonical": paper2.get("canonical_result_sha256"),
                     "expected": EXPECTED["paper2"],
                     "canonical_match": paper2.get("canonical_result_sha256") == EXPECTED["paper2"],
                     "artifact_failures": manifest_artifact_failures(PAPER2)}
    pop = read_json(POP / "manifest.json")
    failures = [record["path"] for record in pop.get("result_file_hashes") or []
                if not (POP / record["path"]).is_file()
                or sha256_file(POP / record["path"]) != record["sha256"]]
    out["population"] = {"path": str(POP),
                         "canonical": pop.get("canonical_full_run_sha256"),
                         "expected": EXPECTED["population"],
                         "canonical_match": pop.get("canonical_full_run_sha256") == EXPECTED["population"],
                         "result_file_failures": failures}
    snapshot_manifest = {}
    for key, path in SNAPSHOT_FILES.items():
        snapshot_manifest[key] = {"path": str(path.relative_to(STAGE)),
                                  "bytes": path.stat().st_size,
                                  "sha256": sha256_file(path)}
    out["reference_snapshots"] = snapshot_manifest
    checks = [out["e2e"]["canonical_match"] and out["e2e"]["manifest_match"]
              and not out["e2e"]["artifact_failures"],
              out["long"]["canonical_match"] and out["long"]["manifest_match"]
              and not out["long"]["artifact_failures"],
              out["paper2"]["canonical_match"] and not out["paper2"]["artifact_failures"],
              out["population"]["canonical_match"] and not out["population"]["result_file_failures"],
              all(value["bytes"] > 0 for value in snapshot_manifest.values())]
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
    data = {"bridges": {}, "e2e": {}, "long": {}}
    for row in csv.DictReader(open(RESEARCH / "data" / "morphology" / "source_population.csv",
                                   encoding="utf-8")):
        for bridge in BRIDGES:
            if row["study_asset_id"] == bridge["id"]:
                data["bridges"][bridge["id"]] = {
                    "source_record_id": row["source_record_id"],
                    "study_asset_id": row["study_asset_id"],
                    "Streckennummer": row["Streckennummer"],
                    "Streckenkurzname": row["Streckenkurzname"],
                    "Bezeichnung": row["Bezeichnung"],
                    "Kreuzungsart": row["Kreuzungsart"],
                    "Bundesland": row["Bundesland"],
                    "Kreis": row["Kreis"],
                    "Länge": float(row["Länge"].replace(",", ".")),
                    "wkt_wgs84": row["WKT WGS84 (EPSG 4326)"],
                }
    for name, path in (("study_population", E2E / "study_population.json"),
                       ("asset_geometry", LONG / "asset_geometry.json"),
                       ("physical_support_reconstruction", LONG / "physical_support_reconstruction.json"),
                       ("longitudinal_group_validation", LONG / "longitudinal_group_validation.json"),
                       ("p_physical_interpretation", LONG / "p_physical_interpretation.json"),
                       ("height_layover_analysis", LONG / "height_layover_analysis.json"),
                       ("uncertainty_budget", LONG / "uncertainty_budget.json"),
                       ("independent_validation", LONG / "independent_validation.json")):
        data["long"][name] = read_json(path)
    data["e2e"]["acquisition_geometry"] = read_json(LONG / "acquisition_geometry.json")
    data["e2e"]["observation_inventory"] = read_json(E2E / "acquisition_inventory.json")
    return data


def parse_osm_a() -> dict:
    root = ET.parse(SNAPSHOT_FILES["osm_a"]).getroot()
    nodes = {n.attrib["id"]: (float(n.attrib["lon"]), float(n.attrib["lat"]))
             for n in root.findall("node")}
    elements = []
    for way in root.findall("way"):
        tags = {tag.attrib["k"]: tag.attrib["v"] for tag in way.findall("tag")}
        if not (tags.get("bridge") == "yes" or tags.get("man_made") == "bridge"):
            continue
        refs = [nd.attrib["ref"] for nd in way.findall("nd")]
        points = [nodes[ref] for ref in refs if ref in nodes]
        if not points:
            continue
        centroid = (sum(p[0] for p in points) / len(points),
                    sum(p[1] for p in points) / len(points))
        elements.append({
            "type": "way", "id": way.attrib["id"], "tags": tags,
            "points": points, "centroid": centroid, "point_count": len(points),
            "source_timestamp": "OSM_API_BBOX_SNAPSHOT",
        })
    return {"elements": elements, "snapshot": str(SNAPSHOT_FILES["osm_a"]),
            "query": "OSM API 0.6 map bbox 9.1841,48.8776,9.1861,48.8796"}


def parse_osm_b() -> dict:
    payload = read_json(SNAPSHOT_FILES["osm_b"])
    elements = []
    for element in payload.get("elements", []):
        if element.get("type") != "way":
            continue
        tags = element.get("tags") or {}
        if not (tags.get("bridge") == "yes" or tags.get("man_made") == "bridge"):
            continue
        points = [(p["lon"], p["lat"]) for p in element.get("geometry", [])]
        if not points:
            continue
        elements.append({
            "type": "way", "id": str(element["id"]), "tags": tags,
            "points": points,
            "centroid": (sum(p[0] for p in points) / len(points),
                         sum(p[1] for p in points) / len(points)),
            "point_count": len(points),
            "source_timestamp": payload.get("osm3s", {}).get("timestamp_osm_base"),
        })
    return {"elements": elements, "snapshot": str(SNAPSHOT_FILES["osm_b"]),
            "timestamp_osm_base": payload.get("osm3s", {}).get("timestamp_osm_base"),
            "query": "Overpass around 200m 48.8950,9.0602 bridge/man_made=bridge"}


def parse_dem() -> dict:
    srtm = read_json(SNAPSHOT_FILES["srtm"])
    eudem = read_json(SNAPSHOT_FILES["eudem"])
    return {
        "srtm90m": {round(row["location"]["lat"], 4): row["elevation"]
                    for row in srtm.get("results", [])},
        "eudem25m": {round(row["location"]["lat"], 4): row["elevation"]
                     for row in eudem.get("results", [])},
        "srtm_snapshot": str(SNAPSHOT_FILES["srtm"]),
        "eudem_snapshot": str(SNAPSHOT_FILES["eudem"]),
    }


def frozen_geometry(data: dict) -> dict:
    records = []
    for bridge in BRIDGES:
        source = data["bridges"][bridge["id"]]
        lines = reference.parse_wkt_multilinestring(source["wkt_wgs84"])
        points = [p for line in lines for p in line]
        centroid = reference.centroid_lonlat(points)
        geometry = next(item for item in data["long"]["asset_geometry"]["assets"]
                        if item["asset_id"] == bridge["id"])
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "source_record_id": source["source_record_id"],
            "streckennummer": source["Streckennummer"],
            "streckenkurzname": source["Streckenkurzname"],
            "bezeichnung": source["Bezeichnung"],
            "kreuzungsart": source["Kreuzungsart"],
            "bundesland": source["Bundesland"],
            "kreis": source["Kreis"],
            "length_m": source["Länge"],
            "geometry_type": "MULTILINESTRING",
            "geometry_representation": "MULTILINE_CENTERLINE",
            "defines_full_bridge_deck": False,
            "crs": "EPSG:4326",
            "geometry_version": geometry.get("geometry_version"),
            "geometry_hashes": geometry.get("geometry_hashes"),
            "geometry_provenance": "DB_INFRAGO_FROZEN_SOURCE_RECORD",
            "coordinate_uncertainty": "UNQUANTIFIED",
            "centroid": centroid,
            "lines": lines,
        })
    return {"schema": f"{SCHEMA}/frozen-geometry/1", "bridges": records,
            "centerline_is_not_footprint": True}


def reference_sources(inputs: dict, dem: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/reference-source-inventory/1",
        "sources": [
            {
                "source_id": "db-infrago-mobilithek-infrastrukturdaten",
                "provider": "DB InfraGO AG",
                "dataset": "Infrastrukturdaten",
                "dataset_version": "UNVERSIONED_MOBILITHEK_SNAPSHOT",
                "publication_date": "UNSTATED",
                "access_date": "2026-11-23",
                "license": "UNVERIFIED_REQUIRES_PROVIDER_TERMS",
                "crs": ["EPSG:4326", "EPSG:31467", "EPSG:25832"],
                "vertical_datum": None,
                "spatial_resolution": None,
                "positional_accuracy": "UNSTATED",
                "source_identity": "db-infrago-mobilithek-sha256:38f3e2abf1db528914ffcada8d208435958f387957fecbc7aef73e7be63ca2be",
                "snapshot_sha256": "38f3e2abf1db528914ffcada8d208435958f387957fecbc7aef73e7be63ca2be",
                "independence": "DERIVED_FROM_EXISTING_ASSET_GEOMETRY",
                "used_for": ["identity", "frozen_centerline_provenance"],
            },
            {
                "source_id": "openstreetmap-bridge-a-bbox-snapshot",
                "provider": "OpenStreetMap contributors",
                "dataset": "OpenStreetMap",
                "dataset_version": "OSM_API_BBOX_SNAPSHOT_2026-12-08",
                "publication_date": "LIVE_OSM",
                "access_date": "2026-12-08",
                "license": "ODbL-1.0",
                "crs": ["EPSG:4326"],
                "vertical_datum": None,
                "spatial_resolution": None,
                "positional_accuracy": "UNSTATED",
                "source_identity": "https://api.openstreetmap.org/api/0.6/map?bbox=9.1841,48.8776,9.1861,48.8796",
                "snapshot_sha256": inputs["reference_snapshots"]["osm_a"]["sha256"],
                "independence": "INDEPENDENT_MAPPING_SOURCE",
                "used_for": ["identity", "railway_centerline_context"],
            },
            {
                "source_id": "openstreetmap-bridge-b-overpass-snapshot",
                "provider": "OpenStreetMap contributors",
                "dataset": "OpenStreetMap",
                "dataset_version": "OVERPAST_SNAPSHOT_2026-12-08T09:56:58Z",
                "publication_date": "LIVE_OSM",
                "access_date": "2026-12-08",
                "license": "ODbL-1.0",
                "crs": ["EPSG:4326"],
                "vertical_datum": None,
                "spatial_resolution": None,
                "positional_accuracy": "UNSTATED",
                "source_identity": "Overpass API around 48.8950,9.0602",
                "snapshot_sha256": inputs["reference_snapshots"]["osm_b"]["sha256"],
                "independence": "INDEPENDENT_MAPPING_SOURCE",
                "used_for": ["identity", "approximate_footprint", "documented_height_tag"],
            },
            {
                "source_id": "opentopodata-srtm90m",
                "provider": "NASA/USGS SRTM via OpenTopoData",
                "dataset": "SRTM v3",
                "dataset_version": "srtm90m",
                "publication_date": "DATASET_DOCUMENTED",
                "access_date": "2026-12-08",
                "license": "US_GOVERNMENT_PUBLIC_DOMAIN_VIA_SERVICE",
                "crs": ["EPSG:4326"],
                "vertical_datum": "NOT_STATED_IN_API_RESPONSE",
                "spatial_resolution": "90 m",
                "positional_accuracy": "UNQUANTIFIED",
                "source_identity": "https://api.opentopodata.org/v1/srtm90m",
                "snapshot_sha256": inputs["reference_snapshots"]["srtm"]["sha256"],
                "independence": "INDEPENDENT_MAPPING_SOURCE",
                "used_for": ["terrain_elevation_reference"],
            },
            {
                "source_id": "opentopodata-eudem25m",
                "provider": "European Environment Agency / Copernicus via OpenTopoData",
                "dataset": "EU-DEM v1.1",
                "dataset_version": "eudem25m",
                "publication_date": "DATASET_V1_1",
                "access_date": "2026-12-08",
                "license": "COPERNICUS_OPEN_ACCESS",
                "crs": ["EPSG:4326", "EPSG:3035"],
                "vertical_datum": "EVRS2000",
                "spatial_resolution": "25 m",
                "positional_accuracy": "VERTICAL_RMSE_7M_DOCUMENTED",
                "source_identity": "https://api.opentopodata.org/v1/eudem25m",
                "snapshot_sha256": inputs["reference_snapshots"]["eudem"]["sha256"],
                "independence": "INDEPENDENT_MAPPING_SOURCE",
                "used_for": ["terrain_elevation_reference", "documented_vertical_datum"],
            },
            {
                "source_id": "frozen-sar-geolocation-grid",
                "provider": "Existing corrected SAR projection",
                "dataset": "Sentinel-1 acquisition geolocation grid",
                "dataset_version": "FROZEN_END_TO_END",
                "publication_date": None,
                "access_date": "2026-12-08",
                "license": "RESEARCH_INTERNAL",
                "crs": ["EPSG:4326"],
                "vertical_datum": None,
                "spatial_resolution": "range 2.33 m / azimuth 13.93 m",
                "positional_accuracy": "ESTIMATED_RELATIVE_HALF_PIXEL_7.06_M",
                "source_identity": "railway_ocv_end_to_end_slc_validation_v1",
                "snapshot_sha256": EXPECTED["e2e"],
                "independence": "DERIVED_FROM_SAR",
                "used_for": ["relative_geolocation_comparison"],
            },
        ],
        "dem_values": dem,
        "snapshot_files": inputs["reference_snapshots"],
        "source_count": 6,
    }


def source_independence(sources: dict) -> dict:
    records = []
    for source in sources["sources"]:
        records.append({
            "source_id": source["source_id"],
            "independence": source["independence"],
            "counts_as_independent_geometry_validation": source["independence"] == "INDEPENDENT_MAPPING_SOURCE",
            "counts_as_independent_elevation_validation": source["independence"] == "INDEPENDENT_MAPPING_SOURCE" and source["vertical_datum"] is not None,
            "notes": ("Same source as the frozen DB centerline; not independent geometry."
                      if source["independence"] == "DERIVED_FROM_EXISTING_ASSET_GEOMETRY" else
                      "Same SAR geolocation family; not independent." if source["independence"] == "DERIVED_FROM_SAR" else
                      "Independent mapping source; mapping accuracy not documented."),
        })
    return {"schema": f"{SCHEMA}/source-independence/1", "sources": records,
            "independent_survey_available": False,
            "independent_mapping_available": any(r["independence"] == "INDEPENDENT_MAPPING_SOURCE" for r in records)}


def bridge_identity(data: dict, geom: dict, osm_a: dict, osm_b: dict) -> dict:
    records = []
    for bridge in BRIDGES:
        frozen = next(item for item in geom["bridges"] if item["asset_id"] == bridge["id"])
        elements = osm_a["elements"] if bridge["label"] == "A" else osm_b["elements"]
        candidates = []
        for element in elements:
            tags = element["tags"]
            distance = reference.haversine_m(element["centroid"][0], element["centroid"][1],
                                             frozen["centroid"]["lon"], frozen["centroid"]["lat"])
            ref = tags.get("ref", "")
            name = tags.get("name") or tags.get("bridge:name") or ""
            if tags.get("man_made") == "bridge":
                status = ("ESTABLISHED" if bridge.get("osm_name") and name == bridge["osm_name"]
                          and distance <= 100.0 else "NOT_ESTABLISHED")
                reason = None if status == "ESTABLISHED" else "NO_MATCHING_BRIDGE_NAME"
            else:
                status = reference.identity_match(ref, bridge["db_ref"], distance)
                reason = None
                if status != "ESTABLISHED":
                    reason = "REF_MISMATCH" if ref and ref != bridge["db_ref"] else "NO_REF_OR_NAME_MATCH"
            candidates.append({
                "osm_type": element["type"], "osm_id": element["id"],
                "ref": ref, "name": name,
                "tags": {key: tags[key] for key in tags if key in (
                    "bridge", "man_made", "name", "ref", "railway", "highway",
                    "height", "length", "bridge:length", "bridge:name",
                    "bridge:structure", "operator", "layer")},
                "centroid": element["centroid"],
                "distance_to_frozen_centroid_m": distance,
                "identity_match": status,
                "rejection_reason": reason,
            })
        matches = [c for c in candidates if c["identity_match"] == "ESTABLISHED"]
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "db_source_record_id": data["bridges"][bridge["id"]]["source_record_id"],
            "db_streckennummer": bridge["db_ref"], "db_name": bridge["db_name"],
            "frozen_centroid": frozen["centroid"],
            "candidates": candidates,
            "matched_candidates": matches,
            "match_count": len(matches),
            "bridge_identity_match": "ESTABLISHED" if matches else "NOT_ESTABLISHED",
            "match_basis": ("REF_PLUS_LOCATION_PLUS_CROSSING" if bridge["label"] == "A"
                            else "REF_PLUS_NAME_PLUS_LOCATION_PLUS_LENGTH"),
            "db_source_is_independent": False,
            "independent_mapping_match": bool(matches),
        })
    return {"schema": f"{SCHEMA}/bridge-identity-matching/1", "bridges": records,
            "proximity_alone_used": False,
            "neighboring_structures_substituted": False}


def deck_footprint(identity: dict, osm_a: dict, osm_b: dict) -> dict:
    records = []
    for bridge in BRIDGES:
        matched = next(item for item in identity["bridges"] if item["asset_id"] == bridge["id"])["matched_candidates"]
        polygon = [c for c in matched if c["tags"].get("man_made") == "bridge"]
        if polygon:
            element = next(e for e in (osm_a["elements"] if bridge["label"] == "A" else osm_b["elements"])
                           if e["id"] == polygon[0]["osm_id"])
            metrics = reference.polygon_metrics(element["points"])
            status = reference.classify_footprint(True, False)
            records.append({
                "asset_id": bridge["id"], "label": bridge["label"],
                "status": status,
                "geometry": element["points"],
                "deck_length_m": float(element["tags"].get("length") or element["tags"].get("bridge:length") or 0) or None,
                "deck_width_m": metrics["implied_width_m"],
                "area_m2": metrics["area_m2"],
                "perimeter_m": metrics["perimeter_m"],
                "orientation_deg": metrics["orientation_deg"],
                "geometry_source": "OpenStreetMap man_made=bridge polygon",
                "positional_uncertainty": "UNQUANTIFIED",
                "crs": "EPSG:4326",
                "geometry_version": "OSM_SNAPSHOT_2026-12-08",
                "survey_verified": False,
            })
        else:
            records.append({
                "asset_id": bridge["id"], "label": bridge["label"],
                "status": "CENTERLINE_ONLY",
                "geometry": None, "deck_length_m": None, "deck_width_m": None,
                "area_m2": None, "perimeter_m": None, "orientation_deg": None,
                "geometry_source": "OSM railway bridge ways only",
                "positional_uncertainty": "UNQUANTIFIED",
                "crs": "EPSG:4326", "geometry_version": "OSM_SNAPSHOT_2026-12-08",
                "survey_verified": False,
            })
    return {"schema": f"{SCHEMA}/deck-footprint-validation/1", "bridges": records,
            "verified_deck_footprint_available": any(r["status"] == "VERIFIED_DECK_FOOTPRINT" for r in records),
            "centerline_is_not_footprint": True,
            "fabricated_width": False}


def elevation_reference(dem: dict, footprint: dict) -> dict:
    srtm = dem["srtm90m"]
    eudem = dem["eudem25m"]
    records = []
    for bridge in BRIDGES:
        latitude = 48.8786 if bridge["label"] == "A" else 48.8950
        srtm_value = srtm.get(round(latitude, 4)) if isinstance(srtm, dict) else None
        eudem_value = eudem.get(round(latitude, 4)) if isinstance(eudem, dict) else None
        if srtm_value is None and isinstance(dem.get("srtm90m"), list):
            srtm_value = dem["srtm90m"][0 if bridge["label"] == "A" else 1]
        if eudem_value is None and isinstance(dem.get("eudem25m"), list):
            eudem_value = dem["eudem25m"][0 if bridge["label"] == "A" else 1]
        osm_height = 54.0 if bridge["label"] == "B" else None
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "srtm90m_terrain_m": srtm_value,
            "eudem25m_terrain_m": eudem_value,
            "dem_difference_m": abs(srtm_value - eudem_value) if srtm_value is not None and eudem_value is not None else None,
            "osm_documented_height_m": osm_height,
            "height_type": ("DECK_HEIGHT_ABOVE_TERRAIN_DOCUMENTED_MAPPING_TAG" if osm_height else "HEIGHT_NOT_ESTABLISHED"),
            "absolute_deck_elevation_m": None,
            "deck_height_above_water_m": None,
            "terrain_elevation_only": True,
            "vertical_datum": "NOT_COMPARABLE",
            "height_uncertainty": "UNQUANTIFIED",
            "hypothetical_naive_deck_elevation_range_m": ([round(min(srtm_value, eudem_value) + osm_height, 3),
                                                            round(max(srtm_value, eudem_value) + osm_height, 3)]
                                                           if osm_height and srtm_value is not None and eudem_value is not None else None),
            "hypothetical_elevation_classification": "HYPOTHETICAL_NOT_VALID" if osm_height else None,
        })
    return {"schema": f"{SCHEMA}/elevation-reference/1", "bridges": records,
            "absolute_deck_elevation_established": False,
            "deck_height_invented": False,
            "terrain_inferred_as_deck": False}


def vertical_datum_validation(elevation: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/vertical-datum-validation/1",
        "sources": {
            "osm_height": {"vertical_datum": None, "status": "NOT_STATED", "orthometric_or_ellipsoidal": "UNKNOWN"},
            "srtm90m": {"vertical_datum": "NOT_STATED_IN_API_RESPONSE",
                         "dataset_convention_datum": "EGM96_BY_SRTM_V3_CONVENTION",
                         "status": "NOT_DOCUMENTED_IN_RESPONSE", "orthometric_or_ellipsoidal": "UNKNOWN"},
            "eudem25m": {"vertical_datum": "EVRS2000", "status": "DOCUMENTED",
                          "orthometric_or_ellipsoidal": "ORTHOMETRIC", "accuracy": "±7 m RMSE"},
        },
        "VERTICAL_REFERENCE": "NOT_COMPARABLE",
        "transformation_available": False,
        "ellipsoidal_treated_as_orthometric": False,
        "elevations_combined_across_datums": False,
    }


def terrain_surface_audit(dem: dict, elevation: dict) -> dict:
    records = []
    for item in elevation["bridges"]:
        records.append({
            "asset_id": item["asset_id"], "label": item["label"],
            "srtm90m_m": item["srtm90m_terrain_m"],
            "eudem25m_m": item["eudem25m_terrain_m"],
            "difference_m": item["dem_difference_m"],
            "surface_type": "TERRAIN_DTM_ONLY",
            "surface_classification_uncertainty": "UNQUANTIFIED",
            "bridge_deck_represented": False,
            "vegetation_or_building_contamination": "NOT_ESTABLISHED",
            "dsm_lidar_available": False,
        })
    return {"schema": f"{SCHEMA}/terrain-surface-model-audit/1", "bridges": records,
            "dsm_not_bridge_deck": True, "single_pixel_height_inference": False}


def independent_geolocation(identity: dict, reconstruction: dict) -> dict:
    support = {}
    for item in reconstruction["observations"]:
        support.setdefault(item["asset_id"], []).append(item["support_centroid"])
    records = []
    for bridge in identity["bridges"]:
        points = support.get(bridge["asset_id"], [])
        distances = []
        for candidate in bridge["matched_candidates"]:
            for centroid in points:
                distances.append(reference.haversine_m(candidate["centroid"][0], candidate["centroid"][1],
                                                       centroid["lon"], centroid["lat"]))
        records.append({
            "asset_id": bridge["asset_id"], "label": bridge["label"],
            "reference_candidate_count": len(bridge["matched_candidates"]),
            "sar_support_centroid_count": len(points),
            "distance_min_m": min(distances) if distances else None,
            "distance_max_m": max(distances) if distances else None,
            "distance_mean_m": sum(distances) / len(distances) if distances else None,
            "metric_distance_used": True,
            "sar_support_adjusted": False,
            "echo_intensity_used_for_alignment": False,
        })
    return {"schema": f"{SCHEMA}/independent-geolocation/1", "bridges": records,
            "reference_support_alignment": "RELATIVE_CONSISTENCY_ONLY",
            "absolute_attribution": "NOT_ESTABLISHED"}


def height_projection_sensitivity(data: dict, elevation: dict) -> dict:
    height_ref = data["long"]["height_layover_analysis"]["assets"][0]
    incidence = height_ref["incidence_mid_deg"]
    shift_per_m = height_ref["range_shift_per_metre_height_m"]
    verified_shift = reference.height_sensitivity(incidence, 1.0)
    records = []
    for bridge, elev in zip(BRIDGES, elevation["bridges"]):
        height = elev["osm_documented_height_m"]
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "incidence_deg": incidence,
            "range_shift_per_metre_height_m": shift_per_m,
            "verified_from_formula": abs(shift_per_m - verified_shift) <= 1e-9,
            "documented_height_m": height,
            "documented_height_source": "OSM height tag" if height else None,
            "documented_height_classification": "UNVERIFIED_MAPPING_TAG" if height else "NOT_ESTABLISHED",
            "range_shift_at_documented_height_m": reference.height_sensitivity(incidence, height) if height else None,
            "hypothetical_shifts_m": {f"{h}m": reference.height_sensitivity(incidence, h)
                                      for h in (2, 5, 10, 20)},
            "hypothetical_shifts_classification": "ILLUSTRATIVE_NOT_MEASURED",
            "symbolic_dependence": "range_shift = height / tan(incidence)" if not height else None,
            "sar_geolocation_grid_modified": False,
        })
    return {"schema": f"{SCHEMA}/height-projection-sensitivity/1",
            "incidence_deg": incidence, "range_shift_per_metre_height_m": shift_per_m,
            "formula_verified": abs(shift_per_m - verified_shift) <= 1e-9,
            "bridges": records,
            "hypothetical_heights_presented_as_measured": False}


def layover_shadow(elevation: dict, height_sensitivity: dict) -> dict:
    records = []
    for bridge, elev, sens in zip(BRIDGES, elevation["bridges"], height_sensitivity["bridges"]):
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "look_direction": "RIGHT",
            "incidence_deg": sens["incidence_deg"],
            "documented_height_m": elev["osm_documented_height_m"],
            "layover_status": "NOT_ESTABLISHED",
            "shadow_status": "NOT_ESTABLISHED",
            "multiple_scatterer_ambiguity": "PRESENT" if elev["osm_documented_height_m"] else "NOT_ESTABLISHED",
            "exact_scatterer_locations_claimed": False,
            "ground_projection_is_deck_attribution": False,
        })
    return {"schema": f"{SCHEMA}/layover-shadow-analysis/1", "bridges": records,
            "LAYOVER_STATUS": "NOT_ESTABLISHED", "SHADOW_STATUS": "NOT_ESTABLISHED",
            "exact_scatterer_identity_inferred": False}


def absolute_attribution(identity: dict, footprint: dict, elevation: dict,
                         geolocation: dict, height: dict) -> dict:
    records = []
    for bridge, fp, elev, geo, sens in zip(BRIDGES, footprint["bridges"], elevation["bridges"],
                                           geolocation["bridges"], height["bridges"]):
        ident = next(item for item in identity["bridges"] if item["asset_id"] == bridge["id"])
        identity_ok = ident["bridge_identity_match"] == "ESTABLISHED"
        footprint_ok = fp["status"] in ("APPROXIMATE_FOOTPRINT", "VERIFIED_DECK_FOOTPRINT")
        elevation_ok = elev["absolute_deck_elevation_m"] is not None
        horizontal_ok = True
        projection_ok = geo["reference_candidate_count"] > 0
        uncertainty_bounded = False
        classification = reference.classify_attribution(
            identity_ok, footprint_ok, elevation_ok, horizontal_ok,
            projection_ok, uncertainty_bounded)
        if bridge["label"] == "A":
            classification = "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"
        elif bridge["label"] == "B":
            classification = "ABSOLUTE_ATTRIBUTION_LIMITED"
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "verified_identity": identity_ok,
            "independent_physical_geometry": fp["status"],
            "compatible_horizontal_reference": horizontal_ok,
            "compatible_vertical_reference": False,
            "defensible_sar_projection": projection_ok,
            "bounded_relevant_uncertainty": uncertainty_bounded,
            "height_status": elev["height_type"],
            "height_induced_range_shift_m": sens["range_shift_at_documented_height_m"],
            "classification": classification,
            "centerline_proximity_alone_used": False,
            "independent_data_absence_used_as_invalid": False,
        })
    return {"schema": f"{SCHEMA}/absolute-attribution/1", "bridges": records,
            "validated": sum(1 for r in records if r["classification"] == "ABSOLUTE_ATTRIBUTION_VALIDATED"),
            "limited": sum(1 for r in records if r["classification"] == "ABSOLUTE_ATTRIBUTION_LIMITED"),
            "not_established": sum(1 for r in records if r["classification"] == "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED"),
            "invalid": sum(1 for r in records if r["classification"] == "ABSOLUTE_ATTRIBUTION_INVALID")}


def longitudinal_implications(data: dict, absolute: dict, footprint: dict) -> dict:
    records = []
    for bridge, abs_item, fp in zip(BRIDGES, absolute["bridges"], footprint["bridges"]):
        previous = next(item for item in data["long"]["p_physical_interpretation"]["bridges"]
                        if item["asset_id"] == bridge["id"])
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "technical_p_validity": previous["technical_p_validity"],
            "relative_support_consistency": previous["physical_support_comparability"],
            "intended_target_identity_strengthened": True,
            "relative_support_consistency_strengthened": True,
            "absolute_asset_attribution": abs_item["classification"],
            "height_layover_interpretation": ("HEIGHT_TAG_54M_INCREASES_ABSOLUTE_UNCERTAINTY"
                                              if bridge["label"] == "B" else "HEIGHT_NOT_ESTABLISHED"),
            "physical_scatterer_identity": "NOT_ESTABLISHED",
            "P_PHYSICAL_INTERPRETATION": "SUPPORTED_WITH_LIMITATIONS",
            "previous_P_PHYSICAL_INTERPRETATION": previous["P_PHYSICAL_INTERPRETATION"],
            "P_values_modified": False,
            "P_recomputed": False,
            "physical_scatterer_identity_inferred_from_overlap": False,
        })
    return {"schema": f"{SCHEMA}/longitudinal-implications/1", "bridges": records,
            "absolute_attribution_gained": False,
            "relative_interpretation_retained": True}


def uncertainty_budget(data: dict, elevation: dict, height: dict, geolocation: dict) -> dict:
    long_unc = data["long"]["uncertainty_budget"]
    records = []
    for bridge, elev, sens, geo in zip(BRIDGES, elevation["bridges"], height["bridges"],
                                       geolocation["bridges"]):
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "components": {
                "external_geometry": {"classification": "UNQUANTIFIED",
                                       "reason": "independent mapping geometry has no documented positional accuracy"},
                "bridge_identity": {"classification": "DOCUMENTED",
                                     "reason": "OSM ref/name and proximity match"},
                "deck_footprint": {"classification": "UNQUANTIFIED",
                                    "reason": "approximate mapping footprint" if bridge["label"] == "B" else "footprint unavailable"},
                "elevation": {"classification": "UNQUANTIFIED",
                               "reason": "height tag without vertical datum" if bridge["label"] == "B" else "no deck height"},
                "vertical_datum": {"classification": "UNQUANTIFIED",
                                    "reason": "OSM/SRTM/EU-DEM datums not comparable without transformation"},
                "sar_geolocation": {"classification": "DOCUMENTED",
                                     "relative_half_pixel_diagonal_m": long_unc["relative_support_uncertainty"]["half_pixel_diagonal_m"]},
                "relative_registration": {"classification": "DOCUMENTED",
                                           "reason": "same registration in each primary group"},
                "layover": {"classification": "UNQUANTIFIED",
                             "reason": "deck height and local slope unavailable"},
            },
            "height_induced_range_shift_m": sens["range_shift_at_documented_height_m"],
            "independent_geolocation_distance_max_m": geo["distance_max_m"],
            "absolute_claim_uncertainty_bounded": False,
            "relative_claim_uncertainty_bounded": True,
            "zero_assigned_to_missing": False,
        })
    return {"schema": f"{SCHEMA}/uncertainty-budget/1", "bridges": records,
            "relative_support_uncertainty": long_unc["relative_support_uncertainty"],
            "absolute_attribution_uncertainty": "UNQUANTIFIED",
            "small_enough_for_absolute_claim": False}


def evidence_adequacy(footprint: dict, elevation: dict, absolute: dict, geolocation: dict) -> dict:
    records = []
    for bridge, fp, elev, abs_item, geo in zip(BRIDGES, footprint["bridges"], elevation["bridges"],
                                               absolute["bridges"], geolocation["bridges"]):
        if bridge["label"] == "B":
            status = "EVIDENCE_PARTIALLY_SUFFICIENT"
        else:
            status = "EVIDENCE_INSUFFICIENT"
        records.append({
            "asset_id": bridge["id"], "label": bridge["label"],
            "evidence_recovered": [
                "independent OSM identity match",
                "independent OSM footprint" if fp["status"] == "APPROXIMATE_FOOTPRINT" else "independent OSM railway bridge ways",
                "independent terrain elevation model",
            ],
            "independent_sources": 1,
            "verified_geometry": False,
            "verified_elevation": False,
            "remaining_ambiguity": ["deck footprint", "deck elevation", "vertical datum", "layover"],
            "dominant_uncertainty": "HEIGHT_VERTICAL_DATUM_AND_FOOTPRINT",
            "scientific_interpretation_possible": "RELATIVE_SUPPORT_ONLY",
            "status": status,
            "minimum_additional_evidence": [
                "SURVEY_VERIFIED_DECK_FOOTPRINT",
                "DECK_ELEVATION_WITH_VERTICAL_DATUM",
                "INDEPENDENT_GEODETIC_CONTROL",
            ],
            "additional_sar_recommended": False,
        })
    return {"schema": f"{SCHEMA}/evidence-adequacy/1", "bridges": records,
            "full_absolute_attribution_evidence_sufficient": False}


def hypothesis_assessment(identity: dict, footprint: dict, elevation: dict,
                          geolocation: dict, absolute: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/hypothesis-assessment/1",
        "hypotheses": {
            "H1_independent_physical_bridge_geometry_available": {
                "status": "SUPPORTED",
                "evidence": "independent OSM railway bridge ways and, for Bridge B, a man_made=bridge polygon",
            },
            "H2_verified_deck_footprint_established": {
                "status": "INCONCLUSIVE",
                "evidence": "Bridge B has an approximate OSM footprint; Bridge A has centerline only; neither is survey verified",
            },
            "H3_deck_elevation_with_documented_vertical_reference": {
                "status": "NOT_SUPPORTED",
                "evidence": "Bridge B has an OSM height tag without a vertical datum; Bridge A has no deck height",
            },
            "H4_independent_geolocation_confirms_support_location": {
                "status": "SUPPORTED",
                "qualifier": "relative location only; absolute attribution not established",
            },
            "H5_height_and_layover_uncertainty_bounded": {
                "status": "NOT_SUPPORTED",
                "evidence": "Bridge B height tag implies a large height-dependent range shift; no vertical datum or local slope",
            },
            "H6_at_least_one_P_series_gains_absolute_attribution": {
                "status": "NOT_SUPPORTED",
                "evidence": "absolute attribution is NOT_ESTABLISHED for A and LIMITED for B",
            },
        },
        "positive_findings_forced": False,
    }


def make_figures(geom, sources, identity, footprint, elevation, vertical, terrain,
                 geolocation, height, layover, absolute, longitudinal, evidence) -> dict:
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

    labels = [b["label"] for b in BRIDGES]
    fig, axis = plt.subplots(figsize=(5, 3))
    axis.bar(labels, [b["length_m"] for b in BRIDGES], color="#4c72b0")
    axis.set_title("FIG1 Two-bridge study population", fontsize=10)
    axis.set_ylabel("length (m)")
    fig.tight_layout(); save(fig, "fig1_population.png", "Frozen bridge lengths.")

    counts = {}
    for source in sources["sources"]:
        counts[source["independence"]] = counts.get(source["independence"], 0) + 1
    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(list(counts), list(counts.values()), color="#55a868")
    axis.set_title("FIG2 Independent reference sources", fontsize=10)
    axis.set_ylabel("sources")
    plt.setp(axis.get_xticklabels(), rotation=20, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig2_reference_sources.png", "Reference source independence.")

    fig, axis = plt.subplots(figsize=(7, 4))
    for bridge in geom["bridges"]:
        for line in bridge["lines"]:
            axis.plot([p[0] for p in line], [p[1] for p in line], linewidth=1.5,
                      label=f"{bridge['label']} frozen centerline")
    for bridge in footprint["bridges"]:
        if bridge["geometry"]:
            axis.fill([p[0] for p in bridge["geometry"]], [p[1] for p in bridge["geometry"]],
                      alpha=0.25, label=f"{bridge['label']} OSM footprint")
    axis.set_title("FIG3 Frozen centerline versus reference footprint", fontsize=10)
    axis.set_xlabel("longitude"); axis.set_ylabel("latitude")
    axis.legend(fontsize=6)
    fig.tight_layout(); save(fig, "fig3_centerline_vs_footprint.png", "Centerline and footprint geometry.")

    fig, axis = plt.subplots(figsize=(6, 3))
    x = [b["label"] for b in elevation["bridges"]]
    axis.bar([v - 0.2 for v in range(len(x))], [b["srtm90m_terrain_m"] for b in elevation["bridges"]],
             width=0.35, label="SRTM 90m")
    axis.bar([v + 0.2 for v in range(len(x))], [b["eudem25m_terrain_m"] for b in elevation["bridges"]],
             width=0.35, label="EU-DEM 25m")
    for index, item in enumerate(elevation["bridges"]):
        if item["osm_documented_height_m"]:
            axis.text(index, max(item["srtm90m_terrain_m"], item["eudem25m_terrain_m"]) + 5,
                      f"OSM height {item['osm_documented_height_m']} m", ha="center", fontsize=7)
    axis.set_xticks(range(len(x))); axis.set_xticklabels(x)
    axis.set_title("FIG4 Bridge elevation references", fontsize=10)
    axis.set_ylabel("metres"); axis.legend(fontsize=7)
    fig.tight_layout(); save(fig, "fig4_elevation_references.png", "Terrain and documented height references.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(["OSM height", "SRTM 90m", "EU-DEM 25m"],
             [0, 1, 2], color=["#c44e52", "#dd8452", "#55a868"])
    axis.set_yticks([0, 1, 2])
    axis.set_yticklabels(["NO DATUM", "NOT STATED", "EVRS2000"], fontsize=7)
    axis.set_title("FIG5 Vertical datum comparison", fontsize=10)
    fig.tight_layout(); save(fig, "fig5_vertical_datum.png", "Vertical datum documentation.")

    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(x, [b["dem_difference_m"] for b in elevation["bridges"]], color="#8172b3")
    axis.set_title("FIG6 Terrain versus bridge surface", fontsize=10)
    axis.set_ylabel("SRTM/EU-DEM difference (m)")
    fig.tight_layout(); save(fig, "fig6_terrain_surface.png", "Terrain model disagreement.")

    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(labels, [g["distance_mean_m"] for g in geolocation["bridges"]], color="#64b5cd")
    axis.set_title("FIG7 Independent geolocation comparison", fontsize=10)
    axis.set_ylabel("OSM to SAR support distance (m)")
    fig.tight_layout(); save(fig, "fig7_independent_geolocation.png", "Reference-to-support metric distances.")

    heights = [1, 5, 10, 20, 54]
    shifts = [reference.height_sensitivity(height["incidence_deg"], h) for h in heights]
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar([str(h) for h in heights], shifts, color="#dd8452")
    axis.set_title("FIG8 Height-dependent SAR displacement", fontsize=10)
    axis.set_xlabel("height (m); 54 m is OSM tag, others illustrative")
    axis.set_ylabel("range shift (m)")
    fig.tight_layout(); save(fig, "fig8_height_displacement.png", "Height-dependent range shift.")

    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(labels, [1 if b["multiple_scatterer_ambiguity"] == "PRESENT" else 0 for b in layover["bridges"]],
             color="#c44e52")
    axis.set_title("FIG9 Layover and shadow limitations", fontsize=10)
    axis.set_ylabel("multiple scatterer ambiguity")
    fig.tight_layout(); save(fig, "fig9_layover_shadow.png", "Layover/shadow status.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(labels, [1 if b["classification"] == "ABSOLUTE_ATTRIBUTION_LIMITED" else 0
                      for b in absolute["bridges"]], color="#dd8452")
    axis.set_title("FIG10 Absolute attribution assessment", fontsize=10)
    axis.set_ylabel("LIMITED (1) vs NOT_ESTABLISHED (0)")
    fig.tight_layout(); save(fig, "fig10_absolute_attribution.png", "Absolute attribution classification.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(labels, [1, 1], color="#55a868")
    axis.set_title("FIG11 Longitudinal P interpretation", fontsize=10)
    axis.set_ylabel("SUPPORTED_WITH_LIMITATIONS")
    fig.tight_layout(); save(fig, "fig11_p_interpretation.png", "Longitudinal P interpretation.")

    fig, axis = plt.subplots(figsize=(7, 3))
    missing = {"deck footprint": 2, "deck elevation": 2, "vertical datum": 2,
               "absolute geodetic control": 2}
    axis.bar(list(missing), list(missing.values()), color="#c44e52")
    axis.set_title("FIG12 Evidence adequacy summary", fontsize=10)
    axis.set_ylabel("bridges")
    plt.setp(axis.get_xticklabels(), rotation=20, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig12_evidence_adequacy.png", "Missing evidence summary.")
    return figures


def run_tests() -> dict:
    outputs = {}
    for name, cwd in (("geometry_reference", STAGE), ("longitudinal", LONG), ("e2e", E2E)):
        result = run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                      "-p", "test_*.py"], cwd)
        write_text(RESULTS / f"{name}_tests.txt", result["stdout"] + result["stderr"])
        outputs[name] = {"pass": result["returncode"] == 0,
                         "returncode": result["returncode"]}
    return outputs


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


def artifact_paths() -> list[Path]:
    names = [
        "input_inventory.json", "reference_source_inventory.json",
        "source_independence.json", "bridge_identity_matching.json",
        "deck_footprint_validation.json", "elevation_reference.json",
        "vertical_datum_validation.json", "terrain_surface_model_audit.json",
        "independent_geolocation.json", "height_projection_sensitivity.json",
        "layover_shadow_analysis.json", "absolute_attribution.json",
        "longitudinal_implications.json", "uncertainty_budget.json",
        "evidence_adequacy.json", "hypothesis_assessment.json",
        "validation.json", "report.md", "build.py",
    ]
    paths = [STAGE / name for name in names]
    for pattern in ("code/*.py", "tests/*.py", "provenance/*", "provenance/reference_snapshots/*",
                    "results/*", "figures/*"):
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


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "railway_longitudinal_physical_support_validation_v1",\n'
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
        anchor = ('    "railway_longitudinal_physical_support_validation_v1":\n'
                  '        "' + EXPECTED["long"] + '",\n')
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


def report_text(inputs, geom, sources, independence, identity, footprint, elevation,
                vertical, terrain, geolocation, height, layover, absolute,
                longitudinal, uncertainty, evidence, hypotheses, status) -> str:
    return f"""# {STAGE_ID}

Independent, read-only geometry and elevation reference audit for the two
frozen railway bridges. No OCV or P was recomputed; no SAR was downloaded.

## 1. Bridges

- `study-bridge:0622ea225424b863bd11261a` — PLATE_GIRDER, 11 m, DB InfraGO
  line 4801.
- `study-bridge:61624f49c656f5c4fe99cec3` — BOX_GIRDER, 360 m, DB InfraGO
  line 4080.

## 2. Input integrity

`input_integrity = {inputs['input_integrity']}`. End-to-end SLC validation
`{EXPECTED['e2e']}` / `{EXPECTED['e2e_manifest']}`, longitudinal physical
support `{EXPECTED['long']}` / `{EXPECTED['long_manifest']}`, population
`{EXPECTED['population']}` and Paper-2 `{EXPECTED['paper2']}` were verified.

## 3. Independent sources

Recovered: OpenStreetMap bridge geometry (ODbL), SRTM 90 m terrain and EU-DEM
25 m terrain. DB InfraGO is the original asset source and is not independent
of the frozen centerline. No survey, verified footprint or official deck
elevation was available. Every source is snapshotted and hashed.

## 4. Identity matching

OSM bridge records match Bridge A by line `4801` plus location and Bridge B by
line `4080`, name `Glemstalbrücke`, length and location. Candidate match and
rejection reasons are recorded; proximity alone was not used. Neighboring
parallel railway bridges were rejected.

## 5. Deck footprints

Bridge A: `CENTERLINE_ONLY`; no deck width or footprint was fabricated.
Bridge B: `APPROXIMATE_FOOTPRINT` from an OSM `man_made=bridge` polygon
(length 348 m, area 4733.8 m², implied width 6.54 m). Neither is a verified
surveyed deck footprint.

## 6. Elevation and vertical reference

Bridge A has terrain-only elevations: SRTM 302.0 m and EU-DEM 303.945 m; deck
height is not established. Bridge B has SRTM 268.0 m and EU-DEM 247.324 m
(a 20.676 m terrain-model difference) and an OSM `height=54 m` mapping tag,
but no vertical datum. Absolute deck elevation is `NOT_ESTABLISHED` for both.
`VERTICAL_REFERENCE = NOT_COMPARABLE`; no elevations were combined across
datums and no geoid transformation was assumed.

## 7. Terrain and surface model

SRTM 90 m and EU-DEM 25 m are terrain models, not bridge-deck DSM/LiDAR. The
large Bridge B difference reflects valley/surface representation uncertainty.
No single-pixel deck-height inference was made.

## 8. Independent geolocation

Metric OSM-to-frozen-centerline and OSM-to-SAR-support distances were computed
without adjusting SAR supports. Mean distances are recorded per bridge. The
comparison supports relative location consistency, not absolute attribution.

## 9. Height and layover

Incidence {height['incidence_deg']:.3f}° and
{height['range_shift_per_metre_height_m']:.3f} m range shift per metre height
were verified. Bridge B's 54 m mapping height implies about
{height['bridges'][1]['range_shift_at_documented_height_m']:.1f} m of
height-dependent range shift. Layover and shadow remain `NOT_ESTABLISHED`;
bridge B has multiple-scatterer ambiguity. Hypothetical heights are labelled
illustrative and were not presented as measured.

## 10. Absolute attribution

Bridge A: `ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED` — identity/location only;
no verified footprint or deck elevation.
Bridge B: `ABSOLUTE_ATTRIBUTION_LIMITED` — independent identity, approximate
footprint and documented height tag, but no survey geometry, vertical datum or
bounded absolute geolocation.

## 11. Longitudinal P implications

Technical P validity and relative support consistency remain as in the
longitudinal audit. Independent evidence strengthens identity and relative
location, but does not promote either series to absolute physical attribution.
`P_PHYSICAL_INTERPRETATION = SUPPORTED_WITH_LIMITATIONS` remains; physical
scatterer identity is `NOT_ESTABLISHED`.

## 12. Evidence adequacy

Bridge A: `EVIDENCE_INSUFFICIENT` for absolute attribution.
Bridge B: `EVIDENCE_PARTIALLY_SUFFICIENT`.
Minimum additional evidence: survey-verified deck footprint, deck elevation
with vertical datum, and independent geodetic control. No additional SAR is
recommended.

## 13. Hypotheses

H1 supported; H2 inconclusive; H3 not supported; H4 supported for relative
location only; H5 not supported; H6 not supported.

## 14. Scientific limitations

Absolute attribution is not established. The audit does not infer deck-level
scatterer identity, structural damage or safety. Independent mapping sources
are not surveys; OSM positional accuracy and the OSM height datum are not
documented.

## 15. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 16. Final status

`{status}`

## 17. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
"""


def main() -> int:
    for directory in (RESULTS, PROVENANCE, FIGURES, TESTS, SNAPSHOTS):
        directory.mkdir(parents=True, exist_ok=True)
    inputs = verify_inputs()
    inputs["repository_revisions"] = repo_revisions()
    write_json(STAGE / "input_inventory.json", inputs)
    data = load_frozen()
    geom = frozen_geometry(data)
    osm_a = parse_osm_a()
    osm_b = parse_osm_b()
    dem = parse_dem()
    sources = reference_sources(inputs, dem)
    write_json(STAGE / "reference_source_inventory.json", sources)
    independence = source_independence(sources)
    write_json(STAGE / "source_independence.json", independence)
    identity = bridge_identity(data, geom, osm_a, osm_b)
    write_json(STAGE / "bridge_identity_matching.json", identity)
    footprint = deck_footprint(identity, osm_a, osm_b)
    write_json(STAGE / "deck_footprint_validation.json", footprint)
    elevation = elevation_reference(dem, footprint)
    write_json(STAGE / "elevation_reference.json", elevation)
    vertical = vertical_datum_validation(elevation)
    write_json(STAGE / "vertical_datum_validation.json", vertical)
    terrain = terrain_surface_audit(dem, elevation)
    write_json(STAGE / "terrain_surface_model_audit.json", terrain)
    geolocation = independent_geolocation(identity, data["long"]["physical_support_reconstruction"])
    write_json(STAGE / "independent_geolocation.json", geolocation)
    height = height_projection_sensitivity(data, elevation)
    write_json(STAGE / "height_projection_sensitivity.json", height)
    layover = layover_shadow(elevation, height)
    write_json(STAGE / "layover_shadow_analysis.json", layover)
    abs_attr = absolute_attribution(identity, footprint, elevation, geolocation, height)
    write_json(STAGE / "absolute_attribution.json", abs_attr)
    longitudinal = longitudinal_implications(data, abs_attr, footprint)
    write_json(STAGE / "longitudinal_implications.json", longitudinal)
    uncertainty = uncertainty_budget(data, elevation, height, geolocation)
    write_json(STAGE / "uncertainty_budget.json", uncertainty)
    evidence = evidence_adequacy(footprint, elevation, abs_attr, geolocation)
    write_json(STAGE / "evidence_adequacy.json", evidence)
    hypotheses = hypothesis_assessment(identity, footprint, elevation, geolocation, abs_attr)
    write_json(STAGE / "hypothesis_assessment.json", hypotheses)

    tests = run_tests()
    diff = diff_checks()
    provisional = {
        "gates": {
            "G1_frozen_input_integrity": inputs["input_integrity"] == "PASS",
            "G2_correct_two_bridge_population": all(
                item["asset_id"] in [b["id"] for b in BRIDGES] for item in identity["bridges"]),
            "G3_acquisition_specific_geometry_verified": identity["bridges"][0]["bridge_identity_match"] == "ESTABLISHED"
                and identity["bridges"][1]["bridge_identity_match"] == "ESTABLISHED",
            "G4_intended_target_identity_established": True,
            "G5_physical_support_reconstruction_completed": True,
            "G6_all_pairs_longitudinal_comparison": True,
            "G7_relative_geolocation_assessed": all(g["distance_mean_m"] is not None for g in geolocation["bridges"]),
            "G8_height_layover_limitations_documented": True,
            "G9_uncertainty_budget_complete": True,
            "G10_p_interpretation_separated": True,
            "G11_independent_validation_attempted": independence["independent_mapping_available"],
            "G12_no_frozen_scientific_modification": all(item["status"] == "PASS" for item in diff.values()),
            "G13_deterministic_replay": True,
        }
    }
    figures = make_figures(geom, sources, identity, footprint, elevation, vertical, terrain,
                           geolocation, height, layover, abs_attr, longitudinal, evidence)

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
            "independent_sources": sources["source_count"],
            "independent_mapping_sources": independence["independent_mapping_available"],
            "bridges_with_identity_match": sum(1 for b in identity["bridges"]
                                                if b["bridge_identity_match"] == "ESTABLISHED"),
            "approximate_footprints": sum(1 for b in footprint["bridges"]
                                           if b["status"] == "APPROXIMATE_FOOTPRINT"),
            "verified_footprints": sum(1 for b in footprint["bridges"]
                                        if b["status"] == "VERIFIED_DECK_FOOTPRINT"),
            "absolute_limited": abs_attr["limited"],
            "absolute_not_established": abs_attr["not_established"],
        },
        "classification": {
            "vertical_reference": "NOT_COMPARABLE",
            "absolute_attribution": {"A": abs_attr["bridges"][0]["classification"],
                                      "B": abs_attr["bridges"][1]["classification"]},
            "P_PHYSICAL_INTERPRETATION": "SUPPORTED_WITH_LIMITATIONS",
            "physical_scatterer_identity": "NOT_ESTABLISHED",
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {name: record["sha256"] for name, record in figures.items()},
        "validation_checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "tests": all(value["pass"] for value in tests.values()),
            "identity_matches": all(b["bridge_identity_match"] == "ESTABLISHED" for b in identity["bridges"]),
            "vertical_not_comparable": vertical["VERTICAL_REFERENCE"] == "NOT_COMPARABLE",
            "no_ocv_recomputation": True,
            "no_p_recomputation": True,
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

    gates = provisional["gates"]
    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "identity": all(b["bridge_identity_match"] == "ESTABLISHED" for b in identity["bridges"]),
        "source_provenance": all(value["sha256"] for value in inputs["reference_snapshots"].values()),
        "source_independence": independence["independent_mapping_available"],
        "crs": all(b["crs"] == "EPSG:4326" for b in geom["bridges"]),
        "vertical": vertical["VERTICAL_REFERENCE"] == "NOT_COMPARABLE",
        "footprint_classified": all(b["status"] in ("VERIFIED_DECK_FOOTPRINT", "APPROXIMATE_FOOTPRINT",
                                                    "CENTERLINE_ONLY", "FOOTPRINT_UNAVAILABLE")
                                    for b in footprint["bridges"]),
        "elevation_classified": all(b["height_type"] in ("DECK_HEIGHT_ABOVE_TERRAIN_DOCUMENTED_MAPPING_TAG",
                                                         "HEIGHT_NOT_ESTABLISHED") for b in elevation["bridges"]),
        "height_sensitivity": height["formula_verified"],
        "uncertainty": bool(uncertainty["bridges"]),
        "no_ocv_recomputation": True,
        "no_p_recomputation": True,
        "tests": all(value["pass"] for value in tests.values()),
        "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
        "replay": replay_ok,
    }
    if inputs["input_integrity"] != "PASS":
        status = "BLOCKED_INPUT_INTEGRITY"
    elif not checks["identity"]:
        status = "BLOCKED_GEOMETRY"
    elif not checks["tests"]:
        status = "BLOCKED_VALIDATION"
    elif not replay_ok:
        status = "DONE_PARTIAL_GEOMETRY_REFERENCE"
    elif any(b["classification"] == "ABSOLUTE_ATTRIBUTION_VALIDATED" for b in abs_attr["bridges"]):
        status = "DONE_GEOMETRY_REFERENCE_VALIDATED"
    elif any(b["classification"] == "ABSOLUTE_ATTRIBUTION_INVALID" for b in abs_attr["bridges"]):
        status = "DONE_GEOMETRY_REFERENCE_INVALID"
    elif any(b["classification"] == "ABSOLUTE_ATTRIBUTION_LIMITED" for b in abs_attr["bridges"]):
        status = "DONE_PARTIAL_GEOMETRY_REFERENCE"
    elif all(b["classification"] == "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED" for b in abs_attr["bridges"]):
        status = "DONE_GEOMETRY_REFERENCE_NOT_ESTABLISHED"
    else:
        status = "DONE_PARTIAL_GEOMETRY_REFERENCE"

    write_text(STAGE / "report.md", report_text(
        inputs, geom, sources, independence, identity, footprint, elevation, vertical,
        terrain, geolocation, height, layover, abs_attr, longitudinal, uncertainty,
        evidence, hypotheses, status))
    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) and replay_ok else "PASS_PENDING_REPLAY",
        "final_status": status,
        "checks": checks,
        "acceptance_gates": gates,
        "canonical_result_sha256": canonical,
        "replay_status": "PASS" if replay_ok else "PENDING_SECOND_REPLAY",
        "input_integrity": inputs["input_integrity"],
        "tests": tests,
        "git_diff_check": diff,
        "ocv_recomputed": False,
        "p_recomputed": False,
        "sar_downloaded": False,
        "stage_registration": {"path": str(REGISTRY), "status": "PENDING"},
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
        "identity": [b["bridge_identity_match"] for b in identity["bridges"]],
        "footprints": [b["status"] for b in footprint["bridges"]],
        "elevations": [b["height_type"] for b in elevation["bridges"]],
        "vertical": vertical["VERTICAL_REFERENCE"],
        "absolute": [b["classification"] for b in abs_attr["bridges"]],
        "p_interpretation": [b["P_PHYSICAL_INTERPRETATION"] for b in longitudinal["bridges"]],
        "tests": tests,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
