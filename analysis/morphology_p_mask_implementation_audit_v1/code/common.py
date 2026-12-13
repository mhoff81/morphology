#!/usr/bin/env python3
"""Shared read-only utilities for the morphology P/mask implementation audit."""
from __future__ import annotations

import bisect
import collections
import csv
import hashlib
import json
import math
import struct
import subprocess
from pathlib import Path
from typing import Any, Optional

AUDIT_ID = "MORPHOLOGY_P_MASK_IMPLEMENTATION_AUDIT_V1"
SCHEMA = "morphology-p-mask-implementation-audit"
CREATED = "2026-12-07"

PROJECTS = Path("/home/projects")
MORPH = PROJECTS / "research" / "morphology"
POP = MORPH / "data" / "21_corrected_ocv_population"
ERLK = PROJECTS / "erlking_mvp"
PAPER3 = ERLK / "paper3"
SCRIPTS = PAPER3 / "scripts"
TOOLS = PAPER3 / "tools" / "go"
PLATFORM = PROJECTS / "observability-platform"
PAPER2 = PROJECTS / "research" / "observability-core-vector"
POCV = PROJECTS / "research" / "probabilistic_ocv"
RECOVERY = POCV / "analysis" / "railway_p_support_provenance_recovery_v1"
PARITY = POCV / "analysis" / "railway_vs_autobahn_support_contract_parity_v1"
R5 = POCV / "analysis" / "r5_probabilistic_ocv_trajectory_v1"
R51 = POCV / "analysis" / "r5_1_predictive_calibration_v1"
ROLLBACK = PAPER3 / "data" / "_rollback_pre_relocation_v1" / \
    "21_corrected_ocv_population"

EXPECTED_POPULATION = (
    "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
EXPECTED_HISTORICAL_ANALYSIS = (
    "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")
EXPECTED_RECOVERY = (
    "728d5f604e3079d8e57b6e43fc8ae950d9d60ac047d0fe8f58a572cb921d6556")
EXPECTED_PARITY = (
    "32f13057263477504b8060703e5ffaf80e8bc270fc01f8e0163f48bac4bccccf")
EXPECTED_R5 = (
    "edacbbd5948f2488df5a16977c1b8bbe2d8e8ac41ec73aa8c8a52115133a5ce0")
EXPECTED_R51 = (
    "ac0efaeb79fdc1493858288edc1d8260417a0156221737a4bbff411a95d88b67")

SAME_M = 15.0
DIFF_M = 50.0

SUPPORT_KEY_MAGIC = b"paper3-real-slc-canonical-support/1\x00"
SUPPORT_CELLS_MAGIC = "erlking-ocv-support-cells/2\x00"
SUPPORT_REF_MAGIC = "erlking-ocv-support/2\x00"

REQUIRED_ARTIFACTS = (
    "input_inventory.json",
    "implementation_inventory.json",
    "historical_execution_provenance.json",
    "calculation_dependency_graph.json",
    "paper2_formula_parity.json",
    "support_construction_audit.json",
    "annotation_binding_audit.json",
    "support_identity_audit.json",
    "echo_mask_implementation_audit.json",
    "mask_provenance.json",
    "persistence_series_audit.json",
    "physical_validity_assessment.json",
    "other_dimensions_assessment.json",
    "diagnostic_test_results.json",
    "findings.json",
    "reprocessing_impact.json",
    "paper3_impact_assessment.json",
    "hypothesis_assessment.json",
    "validation.json",
    "report.md",
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> dict:
    text = json.dumps(value, indent=2, sort_keys=True,
                      ensure_ascii=True) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {"sha256": sha256_text(text), "bytes": len(text.encode("utf-8"))}


def write_text(path: Path, text: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return {"sha256": sha256_text(text), "bytes": len(text.encode("utf-8"))}


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields,
                                extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def rounded(value: Optional[float], digits: int = 6) -> Optional[float]:
    if value is None:
        return None
    if not math.isfinite(value):
        return None
    return round(float(value), digits)


def median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def git_revision(repo: Path) -> dict:
    def run(arguments: list[str]) -> Optional[str]:
        try:
            completed = subprocess.run(
                ["git", "-C", str(repo), *arguments],
                capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0:
            return None
        return completed.stdout.strip()

    return {
        "repository": str(repo.relative_to(PROJECTS)),
        "head": run(["rev-parse", "HEAD"]),
        "head_date": run(["show", "-s", "--format=%cI", "HEAD"]),
        "head_subject": run(["show", "-s", "--format=%s", "HEAD"]),
        "working_tree_status": run(["status", "--short"]),
    }


def git_blob_sha(repo: Path, relative: str) -> Optional[str]:
    try:
        completed = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", f"HEAD:{relative}"],
            capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def git_hash_object(path: Path) -> str:
    try:
        completed = subprocess.run(
            ["git", "hash-object", str(path)], capture_output=True, text=True,
            timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    if completed.returncode != 0:
        return ""
    return completed.stdout.strip()


# ---------------------------------------------------------------------------
# support identity hashes (independent reimplementation)
# ---------------------------------------------------------------------------
def _text(buffer: bytes, value: str) -> bytes:
    encoded = value.encode("utf-8")
    return buffer + struct.pack("<I", len(encoded)) + encoded


def _integer(buffer: bytes, value: int) -> bytes:
    return buffer + struct.pack("<Q", int(value) & 0xFFFFFFFFFFFFFFFF)


def support_cells_sha(width: int, height: int,
                      indexes: list[int]) -> str:
    payload = _text(b"", SUPPORT_CELLS_MAGIC)
    payload = _integer(payload, width)
    payload = _integer(payload, height)
    payload = _integer(payload, len(indexes))
    for index in sorted(indexes):
        payload = _integer(payload, index)
    return sha256_bytes(payload)


def support_reference_sha(support_id: str, width: int, height: int,
                          count: int, cells_sha: str) -> str:
    payload = _text(b"", SUPPORT_REF_MAGIC)
    payload = _text(payload, support_id)
    payload = _integer(payload, width)
    payload = _integer(payload, height)
    payload = _integer(payload, count)
    payload = _text(payload, cells_sha)
    return sha256_bytes(payload)


def support_key(asset_id: str, geometry_version_id: str,
                observation_geometry_id: str) -> str:
    hasher = hashlib.sha256()
    hasher.update(SUPPORT_KEY_MAGIC)
    hasher.update(asset_id.encode())
    hasher.update(b"\x00")
    hasher.update(geometry_version_id.encode())
    hasher.update(b"\x00")
    hasher.update(observation_geometry_id.encode())
    return hasher.hexdigest()[:24]


# ---------------------------------------------------------------------------
# geolocation interpolation (WGS84 local ENU)
# ---------------------------------------------------------------------------
_WGS84_A = 6378137.0
_WGS84_F = 1.0 / 298.257223563
_WGS84_E2 = _WGS84_F * (2.0 - _WGS84_F)


def _wgs84_to_ecef(lat_deg: float, lon_deg: float,
                   height_m: float = 0.0) -> tuple[float, float, float]:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    n = _WGS84_A / math.sqrt(1.0 - _WGS84_E2 * sin_lat * sin_lat)
    x = (n + height_m) * cos_lat * math.cos(lon)
    y = (n + height_m) * cos_lat * math.sin(lon)
    z = (n * (1.0 - _WGS84_E2) + height_m) * sin_lat
    return x, y, z


class LocalFrame:
    def __init__(self, origin_lat: float, origin_lon: float,
                 origin_h: float = 0.0):
        x0, y0, z0 = _wgs84_to_ecef(origin_lat, origin_lon, origin_h)
        self._x0, self._y0, self._z0 = x0, y0, z0
        lat, lon = math.radians(origin_lat), math.radians(origin_lon)
        self._sl, self._cl = math.sin(lat), math.cos(lat)
        self._so, self._co = math.sin(lon), math.cos(lon)

    def to_2d(self, lat_deg: float, lon_deg: float) -> tuple[float, float]:
        x, y, z = _wgs84_to_ecef(lat_deg, lon_deg, 0.0)
        dx, dy, dz = x - self._x0, y - self._y0, z - self._z0
        east = -self._so * dx + self._co * dy
        north = (-self._sl * self._co * dx - self._sl * self._so * dy +
                 self._cl * dz)
        return float(east), float(north)


class GeoGrid:
    def __init__(self, payload: dict):
        self.payload = payload
        self.points = payload["grid_points"]
        self._index = {(p["line"], p["pixel"]): p for p in self.points}
        self.lines = sorted({p["line"] for p in self.points})
        self.pixels = sorted({p["pixel"] for p in self.points})
        self.raster_lines = int(payload["raster_lines"])
        self.raster_bins = int(payload["raster_bins"])

    def covers(self, line: float, pixel: float) -> bool:
        return (self.lines[0] <= line <= self.lines[-1] and
                self.pixels[0] <= pixel <= self.pixels[-1])

    def interpolate(self, line: float, pixel: float) -> Optional[dict]:
        if not self.covers(line, pixel):
            return None
        lines, pixels = self.lines, self.pixels
        li = max(0, min(bisect.bisect_right(lines, line) - 1,
                        len(lines) - 2))
        pi = max(0, min(bisect.bisect_right(pixels, pixel) - 1,
                        len(pixels) - 2))
        l0, l1 = lines[li], lines[li + 1]
        p0, p1 = pixels[pi], pixels[pi + 1]
        a = self._index[(l0, p0)]
        b = self._index[(l0, p1)]
        c = self._index[(l1, p0)]
        d = self._index[(l1, p1)]
        tl = (line - l0) / (l1 - l0)
        tp = (pixel - p0) / (p1 - p0)
        out = {}
        for key in ("latitude", "longitude", "height_m", "incidence_deg"):
            out[key] = float(
                (a[key] * (1 - tp) + b[key] * tp) * (1 - tl)
                + (c[key] * (1 - tp) + d[key] * tp) * tl)
        out["line"], out["pixel"] = float(line), float(pixel)
        return out


class Context:
    def __init__(self):
        self.manifest = read_json(POP / "manifest.json")
        with open(POP / "results" / "corrected_ocv_acquisitions.csv",
                  newline="", encoding="utf-8") as handle:
            self.rows = list(csv.DictReader(handle))
        self.mask_rows = [row for row in self.rows if row.get("mask_sha256")]
        self.p_rows = [row for row in self.rows
                       if row.get("P") not in ("", "0", "0.0", None)]
        self._mask_cache: dict[str, dict] = {}
        self._support_cache: dict[str, dict] = {}
        self._annotation_cache: dict[str, Optional[str]] = {}
        self._geo_cache: collections.OrderedDict[str, GeoGrid] = \
            collections.OrderedDict()
        self._persistence_files: Optional[list[dict]] = None

    def mask(self, sha: str) -> Optional[dict]:
        if not sha:
            return None
        if sha not in self._mask_cache:
            path = POP / "masks" / f"{sha}.json"
            if not path.is_file():
                self._mask_cache[sha] = {}
            else:
                raw = read_json(path)
                support = raw.get("Support") or {}
                window = raw.get("Window") or {}
                provenance = raw.get("Provenance") or {}
                self._mask_cache[sha] = {
                    "sha": sha,
                    "status": raw.get("Status"),
                    "support_id": support.get("SupportID"),
                    "support_sha": support.get("SHA256"),
                    "support_cells_sha": support.get("CellsSHA256"),
                    "support_width": int(support.get("Width") or 0),
                    "support_height": int(support.get("Height") or 0),
                    "support_cell_count": int(support.get("CellCount") or 0),
                    "cells": [(int(cell["Row"]), int(cell["Col"]))
                              for cell in raw.get("Cells") or []],
                    "rows": int(raw.get("Rows") or 0),
                    "cols": int(raw.get("Cols") or 0),
                    "cell_count": int(raw.get("CellCount") or 0),
                    "profile_id": raw.get("ProfileID"),
                    "profile_version": raw.get("ProfileVersion"),
                    "window_registration": window.get("RegistrationSHA256"),
                    "window_sha": window.get("SHA256"),
                    "orbit_direction": provenance.get("OrbitDirection"),
                    "relative_orbit": provenance.get("RelativeOrbit"),
                    "polarization": provenance.get("Polarization"),
                }
        return self._mask_cache.get(sha)

    def support(self, support_id: str) -> Optional[dict]:
        if not support_id:
            return None
        artifact_sha = support_id.split("|")[-1]
        if artifact_sha not in self._support_cache:
            path = POP / "supports" / f"{artifact_sha}.json"
            if not path.is_file():
                self._support_cache[artifact_sha] = {}
            else:
                raw = read_json(path)
                self._support_cache[artifact_sha] = {
                    "artifact_sha": artifact_sha,
                    "support_id": raw.get("support_id"),
                    "status": raw.get("support_status"),
                    "support_sha256": raw.get("support_sha256"),
                    "cell_count": int(raw.get("support_cell_count") or 0),
                    "cells": [(int(cell["row"]), int(cell["col"]))
                              for cell in raw.get("support_cells") or []],
                    "window_line_origin": int(
                        raw.get("window_line_origin") or 0),
                    "window_bin_origin": int(
                        raw.get("window_bin_origin") or 0),
                    "window_width": int(raw.get("window_width") or 0),
                    "window_height": int(raw.get("window_height") or 0),
                    "annotation_sha256": raw.get("annotation_sha256"),
                    "geometry_sha256": raw.get("geometry_sha256"),
                    "asset_id": raw.get("asset_id"),
                    "geometry_version_id": raw.get("geometry_version_id"),
                    "observation_geometry_id": raw.get(
                        "observation_geometry_id"),
                    "contract_id": raw.get("contract_id"),
                    "contract_version": raw.get("contract_version"),
                }
        return self._support_cache.get(artifact_sha)

    def annotation(self, geolocation_sha: str) -> Optional[str]:
        if not geolocation_sha:
            return None
        if geolocation_sha not in self._annotation_cache:
            path = POP / "provenance" / "geolocation" / \
                f"{geolocation_sha}.json"
            if not path.is_file():
                self._annotation_cache[geolocation_sha] = None
            else:
                self._annotation_cache[geolocation_sha] = read_json(
                    path).get("source_annotation_sha256")
        return self._annotation_cache[geolocation_sha]

    def geo(self, geolocation_sha: str) -> Optional[GeoGrid]:
        if not geolocation_sha:
            return None
        if geolocation_sha in self._geo_cache:
            self._geo_cache.move_to_end(geolocation_sha)
            return self._geo_cache[geolocation_sha]
        path = POP / "provenance" / "geolocation" / \
            f"{geolocation_sha}.json"
        grid = GeoGrid(read_json(path)) if path.is_file() else None
        self._geo_cache[geolocation_sha] = grid
        if len(self._geo_cache) > 96:
            self._geo_cache.popitem(last=False)
        return grid

    def persistence_files(self) -> list[dict]:
        if self._persistence_files is None:
            records = []
            manifest_hashes = {
                item["sha256"]
                for item in self.manifest.get("persistence_set_hashes") or []}
            for path in sorted((POP / "persistence_sets").glob("*.json")):
                raw = read_json(path)
                identity = raw.get("series_identity") or {}
                file_sha = sha256_file(path)
                records.append({
                    "file": path.name,
                    "file_sha256": file_sha,
                    "in_manifest": file_sha in manifest_hashes,
                    "asset_id": identity.get("asset_id"),
                    "observation_geometry_id": identity.get(
                        "observation_geometry_id"),
                    "support_sha256": identity.get("support_sha256"),
                    "registration_sha256": identity.get(
                        "window_registration_sha256"),
                    "rows": identity.get("rows"),
                    "cols": identity.get("cols"),
                    "mask_count": raw.get("mask_count"),
                    "contributing": [
                        item.get("acquisition_id")
                        for item in raw.get("contributing_masks") or []],
                    "contributing_set_sha256": raw.get(
                        "contributing_set_sha256"),
                })
            self._persistence_files = records
        return self._persistence_files


# ---------------------------------------------------------------------------
# pure diagnostic helpers
# ---------------------------------------------------------------------------
def historical_reuse_accepts(artifact: dict, request: dict) -> bool:
    if artifact.get("support_status") != "ACCEPTED":
        return False
    if not artifact.get("support_sha256") or not artifact.get(
            "support_cell_count"):
        return False
    return (
        artifact.get("window_line_origin") == request.get("window_line_origin")
        and artifact.get("window_bin_origin") ==
        request.get("window_bin_origin")
        and artifact.get("window_width") == request.get("window_width")
        and artifact.get("window_height") == request.get("window_height")
    )


def corrected_reuse_accepts(artifact: dict, request: dict) -> bool:
    if not historical_reuse_accepts(artifact, request):
        return False
    return (artifact.get("annotation_sha256") is not None and
            artifact.get("annotation_sha256") ==
            request.get("annotation_sha256"))


def mask_shape(mask: list[tuple[int, int]]) -> tuple[int, int]:
    if not mask:
        return (0, 0)
    return (max(row for row, _ in mask) + 1,
            max(col for _, col in mask) + 1)


def paper2_p(masks: list[list[tuple[int, int]]]) -> Optional[float]:
    if not masks:
        return None
    shape_counts = collections.Counter(mask_shape(mask) for mask in masks)
    majority = shape_counts.most_common(1)[0][0]
    frequencies = collections.Counter()
    n_used = 0
    for mask in masks:
        if mask_shape(mask) != majority:
            continue
        n_used += 1
        for cell in mask:
            frequencies[cell] += 1
    own = next((mask for mask in masks
                if mask_shape(mask) == majority and mask), None)
    if own is None or n_used == 0:
        return None
    return sum(frequencies[cell] / n_used for cell in own) / len(own)


def historical_p(masks: list[list[tuple[int, int]]]) -> Optional[float]:
    available = [mask for mask in masks if mask]
    if not available:
        return None
    frequencies = collections.Counter()
    for mask in available:
        for cell in mask:
            frequencies[cell] += 1
    own = available[0]
    return sum(frequencies[cell] / len(available)
               for cell in own) / len(own)
