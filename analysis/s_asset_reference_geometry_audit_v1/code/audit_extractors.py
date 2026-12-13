"""Read-only extractors for the S reference-geometry audit.

These functions only read frozen inputs and return plain dictionaries. They do
not write to, recompute, or modify any historical artifact.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import statistics
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _load_json(path: Path):
    with open(path) as handle:
        return json.load(handle)


CONST_RE = re.compile(r"^([A-Z][A-Z0-9_]+)\s*=\s*([0-9]+(?:\.[0-9]+)?)\b")


def parse_bautzen(path: Path) -> dict:
    lines = path.read_text().splitlines()
    constants = {}
    constant_lines = {}
    for number, line in enumerate(lines, 1):
        match = CONST_RE.match(line)
        if match:
            constants[match.group(1)] = float(match.group(2))
            constant_lines[match.group(1)] = number

    def line_of(needle: str) -> int | None:
        for number, line in enumerate(lines, 1):
            if needle in line:
                return number
        return None

    docstring = "\n".join(lines[1:36])
    return {
        "source_file": "code/bautzen/bautzen_ocv_masks.py",
        "sha256": sha256_file(path),
        "line_count": len(lines),
        "constants": constants,
        "constant_lines": constant_lines,
        "documented_purpose": "deck-edge mask of the openBridgeLAB bridge at Bautzen",
        "docstring_excerpt": docstring,
        "source_references": {
            "module_docstring": [1, 37],
            "geometry_constants": [constant_lines.get("RANGE_M_PER_PX"),
                                   constant_lines.get("BAND_HALF")],
            "anchor_of": line_of("def anchor_of"),
            "reference_mask": line_of("def reference_mask"),
            "date_mask": line_of("def date_mask"),
            "band_construction": line_of("band = np.zeros_like"),
            "local_reference": line_of("ref = float(np.median"),
            "qualified_mask": line_of("mask_roi = band &"),
            "band_peak": line_of("np.unravel_index(np.argmax"),
            "shift": line_of('info["S"] = float(np.hypot'),
        },
        "geometry_statement": (
            "anchor row 40 = deck centre = rect centre; length columns 36..44 "
            "(deck axis 28.90 m / 3.37 m per px -> 8.6 px); band anchor row "
            "+/-1 because the deck edges are <1 px apart at S1-SLC resolution"),
        "peak_statement": (
            "deck-local peak inside the band, not the global chip maximum; "
            "the global maximum is clutter"),
        "site_swap_statement": (
            "the LUMO echo mask is replaced by the deck-edge mask of the "
            "openBridgeLAB bridge at Bautzen"),
    }


def parse_other_sites(code_root: Path) -> dict:
    sites = {}
    for path in sorted((code_root).glob("*/[a-z]*_ocv_masks.py")):
        if path.parent.name == "bautzen":
            continue
        text = path.read_text()
        sites[path.parent.name] = {
            "source_file": f"code/{path.parent.name}/{path.name}",
            "sha256": sha256_file(path),
            "uses_project_wide_echo_rule": (
                "0.30 * peak" in text or "0.30*peak" in text or
                ("PEAK_FRAC = 0.30" in text and "MEDIAN_MULT = 5.0" in text)),
            "uses_global_peak_for_s": "S = ||centroid - peak||" in text,
            "mentions_band_peak": "band_peak" in text,
            "peak_frac": 0.30 if "PEAK_FRAC = 0.30" in text else None,
            "median_mult": 5.0 if "MEDIAN_MULT = 5.0" in text else None,
        }
    return sites


GOLDEN_PROPERTIES = {
    "S01": "centroid and distance with a single band echo",
    "S02": "global maximum outside the band is ignored; band-only peak",
    "S03": "column offset of the band centroid",
    "S04": "empty qualified mask -> S null",
    "S05": "single-cell mask admits a defined S while has_mask is false",
    "S06": "peak at the band edge; centroid-to-edge distance",
    "S07": "non-square 11x11 chip; anchored band and ROI",
    "S08": "wide 9x21 chip; anchored band and ROI",
    "S09": "chip too small for the 9x9 ROI -> MISSING_BAND_SUPPORT",
    "S10": "invalid measurement support inside the ROI",
    "S11": "nonfinite intensity -> INVALID_INPUT",
    "S12": "zero local reference fallback to 1.0",
}


def golden_coverage(path: Path) -> dict:
    data = _load_json(path)
    fixtures = []
    chip_shapes = set()
    for fixture in data["fixtures"]:
        grid = fixture["input"]["intensity"]
        rows, cols = len(grid), len(grid[0])
        chip_shapes.add((rows, cols))
        expected = fixture["expected_result"]
        band = expected.get("band")
        fixtures.append({
            "fixture_id": fixture["fixture_id"],
            "tested_property": GOLDEN_PROPERTIES.get(fixture["fixture_id"]),
            "chip_shape": [rows, cols],
            "reference_geometry": "centered 3x9 band" if band else "none (chip too small)",
            "band": band,
            "expected_status": expected["status"],
            "expected_S": expected.get("S"),
            "expected_band_peak": expected.get("band_peak"),
            "expected_provenance": "AUTHORITATIVE_MANUAL_BAUTZEN_FIXTURE",
        })
    coverage = {
        "general_centroid_calculation": True,
        "general_euclidean_distance": True,
        "peak_selection_inside_fixed_band": True,
        "bautzen_3x9_geometry": True,
        "alternative_reference_region_size": False,
        "alternative_reference_region_position": False,
        "asset_projected_measurement_support": False,
        "asset_specific_anchor": False,
        "different_acquisition_projection": False,
        "missing_reference_geometry_as_configuration_input": False,
        "ambiguous_reference_geometry": False,
    }
    return {
        "fixture_count": len(fixtures),
        "chip_shapes": sorted([list(shape) for shape in chip_shapes]),
        "fixtures": fixtures,
        "coverage": coverage,
        "conclusion": (
            "The 12 fixtures validate the Bautzen fixed-band operator, its "
            "centroid/distance arithmetic and boundary/missingness behaviour. "
            "They do not test alternative reference-region size or position, "
            "asset-projected support, asset-specific anchors, or different "
            "acquisition projections, and therefore do not establish "
            "cross-asset applicability."),
    }


def population_inventory(population: Path, geometry_backfill: Path,
                         r1_coverage: Path, bautzen_path: Path) -> dict:
    assets_rows = list(csv.DictReader(open(
        population / "results" / "corrected_ocv_assets.csv")))
    acquisitions = list(csv.DictReader(open(
        population / "results" / "corrected_ocv_acquisitions.csv")))
    geometry = {row["study_asset_id"]: row for row in csv.DictReader(
        open(geometry_backfill))}
    morphology = {}
    if r1_coverage.is_file():
        for row in csv.DictReader(open(r1_coverage)):
            if row.get("morphology_class"):
                morphology.setdefault(row["asset_id"], row["morphology_class"])

    per_asset = {}
    for row in acquisitions:
        asset = per_asset.setdefault(row["AssetID"], {
            "observation_count": 0, "support_available": 0, "s_observations": 0,
            "ocv_available": 0, "orbits": set(), "relative_orbits": set(),
            "subswaths": set(), "polarizations": set(), "support_cells": set(),
        })
        asset["observation_count"] += 1
        if row["support_status"] == "ACCEPTED":
            asset["support_available"] += 1
            asset["support_cells"].add(int(row["support_cell_count"]))
        if row["S"] not in ("", "None", "nan"):
            asset["s_observations"] += 1
        if row["OCV_status"] == "AVAILABLE":
            asset["ocv_available"] += 1
        asset["orbits"].add(row["orbit_direction"])
        asset["relative_orbits"].add(row["relative_orbit"])
        asset["subswaths"].add(row["subswath"])
        asset["polarizations"].add(row["polarization"])

    records = []
    for row in sorted(assets_rows, key=lambda item: item["AssetID"]):
        asset_id = row["AssetID"]
        data = per_asset.get(asset_id, {})
        geo = geometry.get(asset_id, {})
        cells = sorted(data.get("support_cells", []))
        records.append({
            "asset_id": asset_id,
            "geometry_version_id": row["GeometryVersionID"],
            "geometry_sha256": row["geometry_sha256"],
            "source_geometry_type": geo.get("source_geometry_type"),
            "canonical_geometry_status": geo.get("canonical_geometry_status"),
            "morphology_class": morphology.get(asset_id, ""),
            "length_m": None,
            "width_m": None,
            "orientation": None,
            "dimension_note": "not stored in the population results; canonical geometry is a frozen MultiLineString; no new derivation performed",
            "sar_channels": sorted(data.get("orbits", [])),
            "relative_orbits": sorted(data.get("relative_orbits", [])),
            "subswaths": sorted(data.get("subswaths", [])),
            "polarizations": sorted(data.get("polarizations", [])),
            "observation_count": int(row["observation_count"]),
            "support_available": int(row["support_available"]),
            "s_observations": int(data.get("s_observations", 0)),
            "ocv_available": int(row["OCV_available"]),
            "native_measurement_support": "ASSET_PROJECTED_OCV_SUPPORT_V2",
            "support_cell_min": cells[0] if cells else None,
            "support_cell_max": cells[-1] if cells else None,
            "explicit_s_reference_region": None,
            "s_reference_region_classification": "REFERENCE_NOT_ESTABLISHED",
            "measurement_support_classification": "DERIVABLE_FROM_FROZEN_CONTRACT",
        })

    accepted_cells = [int(row["support_cell_count"]) for row in acquisitions
                      if row["support_status"] == "ACCEPTED"]
    distribution = {}
    for value in accepted_cells:
        distribution[value] = distribution.get(value, 0) + 1
    top = sorted(distribution.items(), key=lambda item: (-item[1], item[0]))[:10]
    return {
        "asset_count": len(records),
        "observation_count": len(acquisitions),
        "assets_with_at_least_one_s": sum(1 for r in records if r["s_observations"] > 0),
        "assets_without_s": sum(1 for r in records if r["s_observations"] == 0),
        "s_observation_count": sum(1 for r in acquisitions
                                   if r["S"] not in ("", "None", "nan")),
        "ocv_available_count": sum(1 for r in acquisitions
                                   if r["OCV_status"] == "AVAILABLE"),
        "support_accepted_count": sum(1 for r in acquisitions
                                      if r["support_status"] == "ACCEPTED"),
        "mask_available_count": sum(1 for r in acquisitions
                                    if r["mask_status"] == "AVAILABLE"),
        "no_qualified_echo_count": sum(1 for r in acquisitions
                                       if r["mask_status"] == "NO_QUALIFIED_ECHO"),
        "incomplete_support_count": sum(1 for r in acquisitions
                                        if r["support_status"] ==
                                        "INCOMPLETE_MEASUREMENT_SUPPORT"),
        "not_assessable_count": sum(1 for r in acquisitions
                                    if r["OCV_status"] == "NOT_ASSESSABLE"),
        "support_cell_counts": {
            "min": min(accepted_cells) if accepted_cells else None,
            "median": statistics.median(accepted_cells) if accepted_cells else None,
            "mean": round(statistics.mean(accepted_cells), 3) if accepted_cells else None,
            "max": max(accepted_cells) if accepted_cells else None,
            "distinct": len(distribution),
            "top": [{"cells": cells, "observations": count} for cells, count in top],
        },
        "reference_region_columns_present": [
            column for column in (acquisitions[0].keys())
            if any(key in column.lower() for key in ("ref", "band", "anchor", "peak"))
        ],
        "explicit_s_reference_region_stored": False,
        "measurement_support_stored": True,
        "classification": {
            "geometry_identity": "EXPLICIT_ASSET_REFERENCE_IDENTITY",
            "measurement_support": "DERIVABLE_FROM_FROZEN_CONTRACT",
            "s_reference_region": "REFERENCE_NOT_ESTABLISHED",
            "historical_peak_domain": "GLOBAL_WINDOW_PEAK_OVER_MEASUREMENT_SUPPORT",
            "corrected_engine_reference": "IMPLICIT_IMPLEMENTATION_DEFAULT_BAUTZEN_BAND",
        },
        "assets": records,
    }


def contracts_summary(contracts: Path) -> dict:
    names = ["support_guard_background_contract_v1.json",
             "paper2_echo_mask_processing_contract_v1.json",
             "paper2_measurement_metrics_v1.json",
             "echo_mask_grid_contract_v1.json"]
    out = {}
    for name in names:
        path = contracts / name
        data = _load_json(path)
        out[name] = {
            "sha256": sha256_file(path),
            "contract_id": data.get("contract_id"),
            "contract_version": data.get("contract_version"),
            "status": data.get("status"),
            "canonical_result_sha256": data.get("canonical_result_sha256"),
            "measurement_support": data.get("measurement_support"),
            "paper2_local_reference": data.get("paper2_local_reference"),
            "paper2_metric_S": data.get("paper2_metric_S"),
            "reference_population_for_paper3": data.get(
                "reference_population_for_paper3"),
            "constants": data.get("constants"),
            "formulas": data.get("formulas"),
            "notes": data.get("notes"),
        }
    return out


def engine_s_audit(engine_dir: Path) -> dict:
    source = engine_dir / "code" / "internal" / "paper2" / "s.go"
    text = source.read_text()
    lines = text.splitlines()
    constants = {}
    for number, line in enumerate(lines, 1):
        match = re.match(r"^\t([A-Z][A-Za-z0-9]*)\s*=\s*([0-9]+(?:\.[0-9]+)?)", line)
        if match:
            constants[match.group(1)] = {
                "value": float(match.group(2)), "line": number}
    anchor_line = next((n for n, line in enumerate(lines, 1)
                        if "anchorRow, anchorCol := rows/2, cols/2" in line), None)
    reference_line = next((n for n, line in enumerate(lines, 1)
                           if "reference = ReferenceFallback" in line), None)
    support_lines = [n for n, line in enumerate(lines, 1)
                     if "support" in line.lower()]
    manifest = _load_json(engine_dir / "manifest.json")
    inventory = _load_json(engine_dir / "implementation_inventory.json")
    s_record = next(item for item in inventory["files"]
                    if item["path"] == "internal/paper2/s.go")
    return {
        "source_file": "code/internal/paper2/s.go",
        "source_sha256": sha256_file(source),
        "implementation_inventory_sha256": s_record["sha256"],
        "constants": constants,
        "anchor_expression": "anchorRow, anchorCol := rows/2, cols/2",
        "anchor_line": anchor_line,
        "reference_fallback_line": reference_line,
        "reference_region_parameters": [],
        "signature": "func Shift(intensity [][]float64, valid [][]bool) (ShiftResult, error)",
        "support_identity_used_in_s": bool(
            [n for n in support_lines if "support" in lines[n - 1].lower()
             and "supportValid" not in lines[n - 1]]),
        "hard_coded_bautzen": True,
        "asset_geometry_input": False,
        "reference_geometry_input": False,
        "engine_manifest_canonical": manifest.get("canonical_result_sha256"),
        "engine_manifest_manifest_sha256": manifest.get("manifest_sha256"),
        "formula_correctness": "VALIDATED_FOR_BAUTZEN_BAND_PEAK",
        "configuration_correctness": "BAUTZEN_IMPLEMENTATION_DEFAULT",
        "asset_applicability": "NOT_ESTABLISHED_FOR_RAILWAY",
    }


def historical_s_audit(population: Path, obs: Path, mvp: Path) -> dict:
    profile = obs / "internal" / "evidence" / "ocv" / "profile"
    ids = (profile / "ids.go").read_text() if (profile / "ids.go").is_file() else ""
    peakmedian = (profile / "peakmedian.go").read_text()
    metrics = (profile / "metrics.go").read_text()
    builder = (profile / "builder.go").read_text()
    manifest = _load_json(population / "manifest.json")

    def line_of(text, needle):
        for number, line in enumerate(text.splitlines(), 1):
            if needle in line:
                return number
        return None

    return {
        "profile_id": manifest.get("scientific_contracts", {}).get("ocv_profile"),
        "peak_convention_constant": "GLOBAL_WINDOW_PEAK",
        "peak_convention_source": {
            "file": "internal/evidence/ocv/profile/ids.go",
            "line": line_of(ids, "PeakGlobalWindow"),
        },
        "profile_peak_return": {
            "file": "internal/evidence/ocv/profile/peakmedian.go",
            "line": line_of(peakmedian, "return PeakGlobalWindow"),
        },
        "peak_scan": {
            "file": "internal/evidence/ocv/profile/builder.go",
            "line": line_of(builder, "func scanSupport"),
            "domain": "measurement support only",
        },
        "shift_formula": {
            "file": "internal/evidence/ocv/profile/metrics.go",
            "line": line_of(metrics, "metrics.S = Known(math.Hypot"),
            "formula": "Hypot(centroid.Row - mask.PeakCell.Row, centroid.Col - mask.PeakCell.Col)",
        },
        "support_source": "ASSET_PROJECTED_OCV_SUPPORT_V2",
        "mask_reference": "global 0.30 * peak and 5.0 * median within the measurement support",
        "historical_revision": obs.name,
        "population_profile": manifest.get("scientific_contracts", {}).get("ocv_profile"),
        "population_scientific_contracts": manifest.get("scientific_contracts"),
        "population_s_observations": manifest.get("counts", {}).get("s_reproductions_pass"),
        "classification": "GLOBAL_WINDOW_PEAK",
        "explicit_railway_reference_contract": False,
        "railway_s_present": True,
        "runner": str(mvp / "paper3" / "tools" / "go" / "cmd" / "paper3realslc"),
    }


def repo_revisions(research: Path, obs: Path, mvp: Path) -> dict:
    import subprocess

    def git(repo, *args):
        proc = subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=120)
        return proc.stdout

    return {
        "research_morphology": {
            "revision": git(research, "rev-parse", "HEAD").strip(),
            "status_sha256": hashlib.sha256(
                git(research, "status", "--porcelain").encode()).hexdigest(),
        },
        "observability_platform": {
            "revision": git(obs, "rev-parse", "HEAD").strip(),
            "working_tree_diff_sha256": hashlib.sha256(
                git(obs, "diff").encode()).hexdigest(),
        },
        "erlking_mvp": {
            "revision": git(mvp, "rev-parse", "HEAD").strip(),
            "status_sha256": hashlib.sha256(
                git(mvp, "status", "--porcelain").encode()).hexdigest(),
        },
    }
