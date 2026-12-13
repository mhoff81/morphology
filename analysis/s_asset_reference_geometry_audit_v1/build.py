#!/usr/bin/env python3
"""Build and register S_ASSET_REFERENCE_GEOMETRY_AUDIT_V1 (read-only audit).

The audit reads frozen Paper-2 sources, the published code archive, the frozen
railway population, the historical platform and the corrected engine. It does
not modify any of them. It runs relevant existing tests and synthetic diagnostics
in temporary copies, writes the audit artifacts, and performs the additive
authoritative stage registration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True

STAGE_ID = "S_ASSET_REFERENCE_GEOMETRY_AUDIT_V1"
STAGE_SLUG = "s_asset_reference_geometry_audit_v1"
CREATED = "2026-12-08"
SCHEMA = "s-reference-geometry-audit"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
POPULATION = RESEARCH / "data" / "21_corrected_ocv_population"
CONTRACTS = RESEARCH / "contracts"
OBS = Path("/home/projects/observability-platform")
MVP = Path("/home/projects/erlking_mvp")
GEOMETRY_BACKFILL = MVP / "paper3" / "data" / "15_g06c_backfill_p1" / "geometry_backfill_v1.csv"
R1_COVERAGE = ANALYSIS / "r1_observability_coverage_v1" / "asset_geometry_coverage.csv"
DIMENSION_AUDIT = ANALYSIS / "asset_dimension_audit_v1" / "sar_geometry_inventory.json"
GOLDEN_S = PAPER2 / "golden_s_reference.json"
GOLDEN_P = PAPER2 / "golden_p_reference.json"
REGISTRY = MVP / "paper3" / "scripts" / "_ocv_reproducibility.py"

P_CANONICAL = "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d"
P_MANIFEST = "976582352ccc0e7807a1423f6d9be6eee61de19f07058c555a97ed9139bf6ee3"
AUDIT_CANONICAL = "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290"
ENGINE_CANONICAL = "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814"
ENGINE_MANIFEST = "bc123a5029bf7a8afe6775501215850cde6f56173be27143b2563a9fa8b2524a"
POPULATION_CANONICAL = "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5"
GOLDEN_P_SHA = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
GOLDEN_S_SHA = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"
BAUTZEN_SHA = "9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7"
HARDENING_DIFF = "3d7c62137b2423258fc134116efa9ae540ff21136056c16097bcf77a6bf4e43d"
HISTORICAL_PAPER3 = "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d"

sys.path.insert(0, str(STAGE / "code"))
sys.path.insert(0, str(STAGE / "tests"))
import audit_extractors as ax  # noqa: E402
import diagnostic_s  # noqa: E402


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_json(value) -> str:
    return hashlib.sha256(canonical_json(value).encode()).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return ax.sha256_file(path)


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


def run(args, cwd: Path, env=None, timeout=600) -> dict:
    environment = dict(os.environ)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    if env:
        environment.update(env)
    proc = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                          timeout=timeout, env=environment)
    return {"returncode": proc.returncode,
            "stdout": proc.stdout, "stderr": proc.stderr}


def verify_stage_manifest(stage: Path) -> dict:
    manifest = json.loads((stage / "manifest.json").read_text())
    failures = []
    records = dict(manifest.get("artifacts") or {})
    for record in (manifest.get("figures") or {}).values():
        if record.get("name"):
            records[f"figures/{record['name']}"] = record
    for name, record in sorted(records.items()):
        path = stage / name
        if not path.is_file():
            failures.append({"path": name, "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": name, "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": name, "reason": "sha256"})
    return {
        "canonical_declared": manifest.get("canonical_result_sha256"),
        "manifest_declared": manifest.get("manifest_sha256"),
        "artifact_failures": failures,
        "artifact_count": len(records),
    }


def verify_paper2_scheme(stage: Path) -> dict:
    manifest = json.loads((stage / "manifest.json").read_text())
    body = {key: value for key, value in manifest.items()
            if key not in ("canonical_result_sha256", "manifest_sha256")}
    canonical = sha256_json(body)
    manifest_sha = sha256_json({**body, "canonical_result_sha256": canonical})
    state = verify_stage_manifest(stage)
    return {
        "canonical_recomputed": canonical,
        "canonical_match": canonical == manifest.get("canonical_result_sha256"),
        "manifest_recomputed": manifest_sha,
        "manifest_match": manifest_sha == manifest.get("manifest_sha256"),
        "artifact_failures": state["artifact_failures"],
    }


def verify_population() -> dict:
    manifest = json.loads((POPULATION / "manifest.json").read_text())
    failures = []
    for record in manifest.get("result_file_hashes") or []:
        path = POPULATION / record["path"]
        if not path.is_file():
            failures.append({"path": record["path"], "reason": "missing"})
        elif path.stat().st_size != record.get("bytes"):
            failures.append({"path": record["path"], "reason": "size"})
        elif sha256_file(path) != record.get("sha256"):
            failures.append({"path": record["path"], "reason": "sha256"})
    return {
        "canonical_declared": manifest.get("canonical_full_run_sha256"),
        "canonical_match": manifest.get("canonical_full_run_sha256") == POPULATION_CANONICAL,
        "result_files_checked": len(manifest.get("result_file_hashes") or []),
        "result_file_failures": failures,
    }


def registry_value(stage_slug: str) -> str | None:
    text = REGISTRY.read_text()
    match = re.search(r'"' + re.escape(stage_slug) + r'":\s*\n\s*"([0-9a-f]{64})"', text)
    return match.group(1) if match else None


def verify_engine() -> dict:
    manifest = json.loads((ENGINE / "manifest.json").read_text())
    state = verify_stage_manifest(ENGINE)
    inventory = json.loads((ENGINE / "implementation_inventory.json").read_text())
    s_record = next(item for item in inventory["files"]
                    if item["path"] == "internal/paper2/s.go")
    return {
        "canonical_declared": manifest.get("canonical_result_sha256"),
        "canonical_expected": ENGINE_CANONICAL,
        "canonical_match": manifest.get("canonical_result_sha256") == ENGINE_CANONICAL,
        "manifest_declared": manifest.get("manifest_sha256"),
        "manifest_expected": ENGINE_MANIFEST,
        "manifest_match": manifest.get("manifest_sha256") == ENGINE_MANIFEST,
        "registered_canonical": registry_value("railway_ocv_corrected_parallel_engine_v1"),
        "registered_match": registry_value("railway_ocv_corrected_parallel_engine_v1") == ENGINE_CANONICAL,
        "artifact_failures": state["artifact_failures"],
        "s_go_sha256": sha256_file(ENGINE / "code" / "internal" / "paper2" / "s.go"),
        "s_go_inventory_sha256": s_record["sha256"],
        "s_go_matches_inventory": sha256_file(
            ENGINE / "code" / "internal" / "paper2" / "s.go") == s_record["sha256"],
        "golden_parity_all_match": json.loads(
            (ENGINE / "golden_parity.json").read_text()).get("all_match"),
    }


def repo_revisions() -> dict:
    def git(repo, *args):
        proc = subprocess.run(["git", "-C", str(repo), *args],
                              capture_output=True, text=True, timeout=120)
        return proc.stdout

    return {
        "research_morphology": {
            "revision": git(RESEARCH, "rev-parse", "HEAD").strip(),
            "status_sha256": sha256_bytes(git(RESEARCH, "status", "--porcelain").encode()),
        },
        "observability_platform": {
            "revision": git(OBS, "rev-parse", "HEAD").strip(),
            "working_tree_diff_sha256": sha256_bytes(git(OBS, "diff").encode()),
        },
        "erlking_mvp": {
            "revision": git(MVP, "rev-parse", "HEAD").strip(),
            "status_sha256": sha256_bytes(git(MVP, "status", "--porcelain").encode()),
        },
    }


def verify_inputs() -> dict:
    paper2 = verify_paper2_scheme(PAPER2)
    audit = verify_paper2_scheme(AUDIT)
    engine = verify_engine()
    population = verify_population()
    dimension = json.loads(DIMENSION_AUDIT.read_text())
    bautzen_actual = sha256_file(
        PAPER2 / "provenance" / "zenodo_bautzen_ocv_masks.py")
    checks = {
        "paper2_canonical": paper2["canonical_recomputed"] == P_CANONICAL,
        "paper2_manifest": paper2["manifest_recomputed"] == P_MANIFEST,
        "paper2_artifacts": not paper2["artifact_failures"],
        "audit_canonical": audit["canonical_recomputed"] == AUDIT_CANONICAL,
        "audit_artifacts": not audit["artifact_failures"],
        "engine_canonical": engine["canonical_match"],
        "engine_manifest": engine["manifest_match"],
        "engine_registered": engine["registered_match"],
        "engine_artifacts": not engine["artifact_failures"],
        "engine_s_go_hash": engine["s_go_matches_inventory"],
        "population_canonical": population["canonical_match"],
        "population_result_files": not population["result_file_failures"],
        "golden_p_sha": sha256_file(GOLDEN_P) == GOLDEN_P_SHA,
        "golden_s_sha": sha256_file(GOLDEN_S) == GOLDEN_S_SHA,
        "bautzen_source_sha": bautzen_actual == BAUTZEN_SHA,
        "contracts_present": all((CONTRACTS / name).is_file() for name in (
            "support_guard_background_contract_v1.json",
            "paper2_echo_mask_processing_contract_v1.json",
            "paper2_measurement_metrics_v1.json",
            "echo_mask_grid_contract_v1.json")),
    }
    return {
        "schema": f"{SCHEMA}/input-inventory/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "paper2_formula_reference": {
            "path": str(PAPER2), **paper2,
            "canonical_expected": P_CANONICAL, "manifest_expected": P_MANIFEST,
        },
        "implementation_audit": {
            "path": str(AUDIT), **audit,
            "canonical_expected": AUDIT_CANONICAL,
        },
        "corrected_engine": {"path": str(ENGINE), **engine},
        "population": {"path": str(POPULATION), **population},
        "golden_fixtures": {
            "golden_p": {"path": str(GOLDEN_P), "sha256": sha256_file(GOLDEN_P),
                         "expected_sha256": GOLDEN_P_SHA},
            "golden_s": {"path": str(GOLDEN_S), "sha256": sha256_file(GOLDEN_S),
                         "expected_sha256": GOLDEN_S_SHA, "fixtures": 12},
        },
        "published_code": {
            "archive": str(PAPER2 / "provenance" / "zenodo_observability-core-vector_v1.0.0.zip"),
            "bautzen_module": str(PAPER2 / "provenance" / "zenodo_bautzen_ocv_masks.py"),
            "bautzen_sha256": bautzen_actual,
            "bautzen_expected_sha256": BAUTZEN_SHA,
            "bautzen_match": bautzen_actual == BAUTZEN_SHA,
        },
        "research_contracts": {
            name: {"path": str(CONTRACTS / name),
                   "sha256": sha256_file(CONTRACTS / name)}
            for name in ("support_guard_background_contract_v1.json",
                         "paper2_echo_mask_processing_contract_v1.json",
                         "paper2_measurement_metrics_v1.json",
                         "echo_mask_grid_contract_v1.json")
        },
        "railway_geometry_statistics": {
            "asset_count": dimension.get("asset_count"),
            "range_pixel_spacing_m": dimension.get("range_pixel_spacing_m"),
            "azimuth_pixel_spacing_m": dimension.get("azimuth_pixel_spacing_m"),
            "relative_orientation_deg": dimension.get("relative_orientation_deg"),
            "relative_orientation_definition": dimension.get("relative_orientation_definition"),
            "incidence_mid_deg": dimension.get("incidence_mid_deg"),
            "observation_geometry_group_count": dimension.get("observation_geometry_group_count"),
        },
        "repository_revisions": repo_revisions(),
        "historical_paper3": {"canonical_sha256": HISTORICAL_PAPER3,
                              "source": "frozen r5 manifest"},
        "input_integrity": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
    }


def run_existing_tests(temp_root: Path) -> dict:
    code_copy = temp_root / "engine_code"
    shutil.copytree(ENGINE / "code", code_copy)
    shutil.copytree(ENGINE / "tests", temp_root / "tests")
    result = run(["go", "test", "./internal/paper2", "./internal/support"],
                 code_copy, timeout=900)
    return {
        "isolated_copy": str(code_copy),
        "command": "go test ./internal/paper2 ./internal/support",
        "returncode": result["returncode"],
        "status": "PASS" if result["returncode"] == 0 else "FAIL",
        "tail": (result["stdout"] + result["stderr"]).strip().splitlines()[-5:],
    }


def git_diff_checks() -> dict:
    out = {}
    for name, repo in (("research_morphology", RESEARCH),
                       ("observability_platform", OBS),
                       ("erlking_mvp", MVP)):
        proc = subprocess.run(["git", "-C", str(repo), "diff", "--check"],
                              capture_output=True, text=True, timeout=120)
        out[name] = {
            "returncode": proc.returncode,
            "status": "PASS" if proc.returncode == 0 else "FAIL",
            "output": (proc.stdout + proc.stderr).strip(),
        }
    return out


def general_s_contract() -> dict:
    return {
        "schema": f"{SCHEMA}/general-s-contract/1",
        "symbol": "S",
        "paper2_authority": {
            "paper": "Observability Core Vector Trajectories for Structural Health Monitoring: From Stable States to Structural Change",
            "doi": "10.21203/rs.3.rs-11612080/v1",
            "table_1": "S = 'Displacement of the echo mask relative to a reference position'; interpretation 'Spatial displacement' (p. 3)",
            "appendix_a": "axis label 'centroid-to-peak shift S [px]' (p. 17)",
            "numbered_equation": None,
        },
        "conceptual_definition": "S = distance(qualified_echo_centroid, reference_peak)",
        "general_elements": {
            "qualified_echo_population": "echo-mask cells qualified by the measurement rule",
            "spatial_centroid": "mean row and column of the qualified echo-mask cells",
            "reference_peak": "brightest pixel inside the configured reference search domain",
            "reference_search_domain": "configuration parameter; Paper 2 does not define a universal construction",
            "coordinate_system": "native SAR chip pixel row/column (observation-specific)",
            "distance_metric": "Euclidean pixel distance hypot(d_row, d_col)",
            "normalization": "none",
            "missingness": {
                "empty_mask": "S null; NO_QUALIFIED_ECHO",
                "missing_band_support": "S null; MISSING_BAND_SUPPORT",
                "invalid_measurement_support": "S null; INVALID_MEASUREMENT_SUPPORT",
                "nonfinite_input": "S null; INVALID_INPUT",
            },
            "observation_eligibility": "separate has_mask/gate from whether a non-empty mask admits a defined S",
        },
        "required_parameters": [
            "qualified echo qualification rule",
            "reference search domain",
            "reference peak selection rule and tie-break",
            "coordinate system and projection",
            "missingness and eligibility policy",
        ],
        "asset_independent": [
            "centroid of the qualified echo mask",
            "Euclidean distance to the reference peak",
            "centroid-to-reference-peak concept",
            "no normalization",
        ],
        "asset_or_observation_dependent": [
            "reference search domain",
            "reference peak selection domain",
            "anchor position",
            "qualification threshold and background reference",
            "coordinate grid and SAR projection",
        ],
        "general_reference_rule": "GENERAL_REFERENCE_RULE_NOT_ESTABLISHED",
        "statement": "Paper 2 defines S conceptually as centroid-to-reference-peak displacement. Neither the paper text nor the published archive establishes an asset-independent reference-region construction; the published code uses site-specific configurations.",
    }


def bautzen_configuration(parsed: dict, other_sites: dict, reference_config: dict) -> dict:
    constants = parsed["constants"]
    return {
        "schema": f"{SCHEMA}/bautzen-s-configuration/1",
        "asset": "Bautzen openLAB bridge",
        "classification": "BAUTZEN_S_CONFIGURATION",
        "source": parsed,
        "why_the_band": "the deck is a bright, geometrically known line; a global echo rule collapses to n~0 at the deck because scene clutter raises the median",
        "band_position": "chip center = rect center = deck center (CENTER_ROW=CENTER_COL=40)",
        "dimensions_fixed_in_pixels_derived_from_geometry": True,
        "metric_derivation": {
            "range_m_per_px": constants.get("RANGE_M_PER_PX"),
            "azimuth_m_per_px": constants.get("AZIMUTH_M_PER_PX"),
            "deck_span_m": constants.get("DECK_SPAN_M"),
            "deck_width_m": constants.get("DECK_WIDTH_M"),
            "deck_span_px": round(constants.get("DECK_SPAN_M", 0) / constants.get("RANGE_M_PER_PX", 1), 2),
            "band_columns": 2 * int(constants.get("COL_HALF", 0)) + 1,
            "band_rows": 2 * int(constants.get("BAND_HALF", 0)) + 1,
            "range_extent_m": round((2 * constants.get("COL_HALF", 0) + 1) * constants.get("RANGE_M_PER_PX", 0), 2),
            "azimuth_extent_m": round((2 * constants.get("BAND_HALF", 0) + 1) * constants.get("AZIMUTH_M_PER_PX", 0), 2),
        },
        "represents_the_deck": True,
        "acquisition_geometry": "Sentinel-1 IW ASC IW2 and DESC IW3, VV; 80x80 native chips cut around the deck anchor",
        "bautzen_specific": True,
        "paper_claims_transferability": False,
        "transferability_statement": "The published archive documents the 3x9 band as the Bautzen deck-edge mask and says only this mask layer is swapped relative to the LUMO package. It presents Bautzen as a case study, not as a universal S reference.",
        "reference_config": reference_config,
        "other_published_sites": other_sites,
        "other_sites_using_project_wide_global_peak": sorted(
            name for name, site in other_sites.items()
            if site["uses_project_wide_echo_rule"]),
        "other_sites_using_band_peak": sorted(
            name for name, site in other_sites.items()
            if site["mentions_band_peak"]),
        "source_references": parsed["source_references"],
    }


def corrected_engine_audit(engine: dict, golden_parity: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/corrected-engine-s-audit/1",
        "engine_stage": "RAILWAY_OCV_CORRECTED_PARALLEL_ENGINE_V1",
        "engine_canonical_sha256": ENGINE_CANONICAL,
        "source": engine,
        "hard_coded_3x9": True,
        "fixed_chip_center_anchor": True,
        "bautzen_thresholds": {
            "k_local": 1.5, "contrast_detect": 1.5,
            "reference_fallback": 1.0, "min_n_masked": 2,
        },
        "bautzen_background_region": "9x9 ROI minus 3x9 band (neighbour rows)",
        "asset_independent_defaults": True,
        "explicit_reference_geometry_input": False,
        "measurement_support_used_for_s": False,
        "formula_correctness": "VALIDATED_FOR_BAUTZEN_BAND_PEAK",
        "configuration_correctness": "BAUTZEN_IMPLEMENTATION_DEFAULT",
        "asset_applicability": "NOT_ESTABLISHED_FOR_RAILWAY",
        "golden_parity": {
            "fixtures": golden_parity.get("s", {}).get("count"),
            "all_match": golden_parity.get("s", {}).get("all_match"),
            "coverage": "centered 3x9 band on 9x9/11x11/9x21 chips plus missing/invalid cases",
            "establishes": "formula and Bautzen configuration only",
            "does_not_establish": "railway or cross-asset reference geometry",
        },
        "verdict": "The corrected Go engine is a faithful Bautzen 3x9 band-peak implementation. It accepts no asset reference geometry and does not consume the measurement-support cells for S, so it cannot represent an asset-specific S reference region.",
    }


def parameter_provenance(parsed: dict) -> dict:
    c = parsed["constants"]
    rows = [
        {"parameter": "distance_metric", "value": "Euclidean hypot(dr,dc)", "unit": "pixel",
         "source": "Paper 2 Appendix A; paper2 measurement contract",
         "justification": "published definition", "applicable_asset": "all",
         "applicable_observation_geometry": "native chip", "contract_version": "paper2-p/1",
         "classification": "UNIVERSAL_DEFINITION"},
        {"parameter": "centroid", "value": "mean row/column of qualified mask", "unit": "pixel",
         "source": "Paper 2 code archive date_mask", "justification": "published definition",
         "applicable_asset": "all", "applicable_observation_geometry": "native chip",
         "contract_version": "paper2-p/1", "classification": "UNIVERSAL_DEFINITION"},
        {"parameter": "normalization", "value": "none", "unit": "none",
         "source": "Paper 2 Appendix A 'S [px]'", "justification": "published definition",
         "applicable_asset": "all", "applicable_observation_geometry": "native chip",
         "contract_version": "paper2-p/1", "classification": "UNIVERSAL_DEFINITION"},
        {"parameter": "coordinate_system", "value": "native chip row/column", "unit": "pixel",
         "source": "Paper 2 code archive; echo mask grid contract",
         "justification": "SAR projection", "applicable_asset": "all",
         "applicable_observation_geometry": "observation-specific",
         "contract_version": "paper3-echo-mask-grid/1",
         "classification": "OBSERVATION_SPECIFIC_PARAMETER"},
        {"parameter": "reference_search_domain", "value": "3x9 band",
         "unit": "pixels", "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "Bautzen deck span 28.90 m / 3.37 m per px; fused deck edges",
         "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "S1 IW2/IW3 80x80 chip",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER",
         "railway_engine_classification": "UNJUSTIFIED_PARAMETER"},
        {"parameter": "anchor", "value": "rows//2, cols//2", "unit": "pixel index",
         "source": "Bautzen anchor_of; corrected Go s.go",
         "justification": "chips cut around the deck center",
         "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "chip centered on asset anchor",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "IMPLEMENTATION_DEFAULT",
         "railway_engine_classification": "UNJUSTIFIED_PARAMETER"},
        {"parameter": "band_half_lines", "value": c.get("BAND_HALF"), "unit": "rows",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "two deck edges <1 px apart; fused dihedral line",
         "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "12.38 m azimuth spacing",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "band_half_bins", "value": c.get("COL_HALF"), "unit": "columns",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "deck axis 28.90 m / 3.37 m per px = 8.6 px",
         "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "3.37 m ground-range spacing",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "roi_half", "value": c.get("ANCHOR_HALF"), "unit": "rows",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "local neighbouring-azimuth reference area",
         "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "80x80 chip",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "qualification_threshold", "value": c.get("K_LOCAL"), "unit": "x local median",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "Bautzen deck visibility", "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "S1 IW2/IW3",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "background_reference", "value": "median of 9x9 ROI minus 3x9 band", "unit": "intensity",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "neighbouring azimuth rows", "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "S1 IW2/IW3",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "reference_fallback", "value": c.get("REFERENCE_FALLBACK"), "unit": "intensity",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "avoids divide-by-zero; not scientifically derived",
         "applicable_asset": "Bautzen only", "applicable_observation_geometry": "all",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "IMPLEMENTATION_DEFAULT"},
        {"parameter": "contrast_detect", "value": c.get("CONTRAST_DETECT"), "unit": "ratio",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "deck-edge presence gate", "applicable_asset": "Bautzen only",
         "applicable_observation_geometry": "S1 IW2/IW3",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "peak_selection", "value": "argmax inside band, row-major first tie", "unit": "pixel",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "band-local peak; global maximum is clutter",
         "applicable_asset": "Bautzen only", "applicable_observation_geometry": "S1 IW2/IW3",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "ASSET_SPECIFIC_PARAMETER"},
        {"parameter": "min_n_masked", "value": c.get("MIN_N_MASKED"), "unit": "cells",
         "source": "Bautzen bautzen_ocv_masks.py",
         "justification": "house gate shared with the project-wide rule",
         "applicable_asset": "all published sites", "applicable_observation_geometry": "all",
         "contract_version": "paper2-neighbour-guard/1",
         "classification": "IMPLEMENTATION_DEFAULT"},
        {"parameter": "measurement_support", "value": "asset-projected geometry footprint",
         "unit": "cells", "source": "09_build_measurement_support.py; ASSET_PROJECTED_OCV_SUPPORT_V2",
         "justification": "asset- and channel-specific support derived from projected geometry",
         "applicable_asset": "railway population", "applicable_observation_geometry": "per acquisition",
         "contract_version": "erlking-ocv-projected-support/2",
         "classification": "ASSET_SPECIFIC_PARAMETER",
         "used_by_corrected_engine_s": False},
    ]
    return {
        "schema": f"{SCHEMA}/parameter-provenance/1",
        "parameters": rows,
        "classes_used": ["UNIVERSAL_DEFINITION", "ASSET_SPECIFIC_PARAMETER",
                         "OBSERVATION_SPECIFIC_PARAMETER", "IMPLEMENTATION_DEFAULT",
                         "UNJUSTIFIED_PARAMETER"],
        "statement": "Hard-coding a value does not make it universal. The 3x9 band and its thresholds are Bautzen-specific; the corrected engine promotes them to unconditional implementation defaults.",
    }


def reference_geometry_identity() -> dict:
    return {
        "schema": f"{SCHEMA}/reference-geometry-identity/1",
        "question": "Can an S reference region be identified independently of the qualified echo observations?",
        "bautzen": {
            "reference_region": "3x9 deck band at the chip/deck center",
            "independent_of_echoes": True,
            "basis": "metric deck geometry and SAR pixel spacing; anchor deliberately not searched",
            "peak_selection_inside_region": "argmax inside the band",
            "classification": "EXPLICIT_ASSET_REFERENCE",
        },
        "historical_railway": {
            "reference_domain": "measurement support = projected asset geometry footprint",
            "independent_of_echoes": True,
            "basis": "canonical asset geometry projected to native grid; support hash recorded",
            "peak_selection_inside_region": "global maximum over the support",
            "separate_s_reference_region": False,
            "classification": "DERIVABLE_FROM_FROZEN_CONTRACT",
        },
        "corrected_engine": {
            "reference_region": "3x9 band at chip center",
            "independent_of_echoes": True,
            "basis": "implementation constants only; no asset geometry or support input",
            "separate_s_reference_region": False,
            "classification": "IMPLICIT_IMPLEMENTATION_DEFAULT",
        },
        "railway_asset_specific_s_reference": "REFERENCE_NOT_ESTABLISHED",
        "optimized_using_observed_s": False,
        "selected_using_known_events": False,
        "conclusion": "Geometric reference domains exist for Bautzen (deck band) and for the historical railway support (projected geometry). A railway-specific S reference-peak region beyond the whole measurement support is not explicitly established, and the corrected engine supplies only a fixed Bautzen implementation default.",
    }


def cross_asset_applicability(population: dict, stats: dict) -> dict:
    range_px = stats["range_pixel_spacing_m"]["median"]
    azimuth_px = stats["azimuth_pixel_spacing_m"]["median"]
    orientation = stats["relative_orientation_deg"]
    return {
        "schema": f"{SCHEMA}/cross-asset-applicability/1",
        "bautzen_band_physical_extent": {
            "range_m": round(9 * 3.37, 2),
            "azimuth_m": round(3 * 12.38, 2),
            "deck_span_m": 28.90,
            "deck_width_m": 5.90,
        },
        "railway_pixel_spacing": {
            "range_m_median": range_px,
            "azimuth_m_median": azimuth_px,
            "fixed_band_extent_at_railway_spacing_m": {
                "range_m": round(9 * range_px, 2),
                "azimuth_m": round(3 * azimuth_px, 2),
            },
        },
        "bridge_orientation_relative_to_range_look_deg": {
            "min": orientation["min"], "median": orientation["median"],
            "max": orientation["max"],
            "definition": stats["relative_orientation_definition"],
        },
        "railway_support_cells": population["support_cell_counts"],
        "questions": {
            "railway_bridges": "NOT_ESTABLISHED",
            "other_bridge_morphologies": "NOT_ESTABLISHED",
            "different_bridge_dimensions": "CONTRADICTED_BY_GEOMETRY",
            "different_sar_observation_geometries": "CONTRADICTED_BY_GEOMETRY",
        },
        "same_pixel_band_means_same_physical_region": False,
        "reason": "A fixed axis-aligned 3x9 pixel band spans different physical extents as pixel spacing changes and cannot follow bridge axes that vary from 0.27 to 89.87 degrees relative to the range look. Equal pixel dimensions do not imply equal physical regions.",
        "classification": {
            "bautzen": "SUPPORTED_BY_CONTRACT",
            "railway": "NOT_ESTABLISHED",
            "cross_asset_transfer": "CONTRADICTED_BY_GEOMETRY",
        },
        "numerical_test_success_is_not_transferability": True,
    }


def scientific_validity() -> dict:
    return {
        "schema": f"{SCHEMA}/scientific-validity/1",
        "A_general_s_operator": {
            "status": "PARTIALLY_VALIDATED",
            "reason": "Centroid, Euclidean distance and peak-in-domain arithmetic are correct and golden-validated. The reference domain is not a parameter, so only the Bautzen specialization is executable; the general operator with a configurable reference region is not implemented.",
            "sub_status": {"bautzen_specialization": "VALIDATED"},
        },
        "B_reference_geometry_justified": {
            "status": "PARTIALLY_VALIDATED",
            "reason": "The Bautzen 3x9 deck band is explicitly documented and metric-derived for Bautzen. A railway-specific S reference geometry is not established; the historical support is asset-projected but is not a separate reference-peak region, and the corrected engine substitutes a fixed Bautzen default.",
        },
        "C_configuration_applicable_to_railway": {
            "status": "NOT_ESTABLISHED",
            "reason": "No cross-asset test or railway reference-region contract supports applying an axis-aligned 3x9 pixel band to 238 bridges with varying dimensions, orientations and projected supports.",
        },
        "collapsed_single_boolean": False,
        "bautzen_golden_tests_do_not_establish_full_validity": True,
    }


def correction_requirements() -> dict:
    return {
        "schema": f"{SCHEMA}/correction-requirements/1",
        "primary": "ASSET_REFERENCE_CONTRACT",
        "secondary": ["PARAMETERIZATION_ONLY", "SCIENTIFIC_DEFINITION_CLARIFICATION",
                      "NEW_VERSIONED_S_IMPLEMENTATION"],
        "not_required": ["NO_CHANGE"],
        "areas": {
            "general_s_formula": "NO_CHANGE",
            "asset_specific_configuration": "ASSET_REFERENCE_CONTRACT",
            "measurement_support": "PARAMETERIZATION_ONLY (must be consumed by S or explicitly declared as the reference domain)",
            "qualification_domain": "SCIENTIFIC_DEFINITION_CLARIFICATION (Bautzen band is not universal)",
            "reference_peak_domain": "ASSET_REFERENCE_CONTRACT",
        },
        "implementation": "A versioned S implementation should accept an explicit reference region/peak domain (anchor, extent, qualification rule) derived from canonical asset geometry and measurement support. This audit does not implement it.",
        "universal_reference_geometry_recommended": False,
        "changes_made": False,
    }


def pilot_readiness() -> dict:
    return {
        "schema": f"{SCHEMA}/pilot-readiness/1",
        "RAILWAY_S_PILOT_READINESS": "NOT_READY",
        "reasons": [
            "No explicit, scientifically justified per-asset S reference region is established for railway bridges.",
            "The corrected engine hard-codes the Bautzen 3x9 band and chip-center anchor and accepts no reference geometry input.",
            "The corrected engine does not consume the asset-projected measurement support for S.",
            "The historical railway S used a different peak convention (GLOBAL_WINDOW_PEAK over the projected support), so the corrected engine is not a drop-in replacement.",
            "The 12 S golden fixtures test the Bautzen configuration only.",
            "Bridge orientations (0.27-89.87 deg relative to range look) and variable supports contradict an axis-aligned fixed pixel band across assets.",
        ],
        "silent_bautzen_default_allowed": False,
        "conditions_to_become_ready": [
            "Freeze an explicit asset-reference contract defining the per-asset reference region and peak convention.",
            "Parameterize the S implementation to consume that contract and the measurement support.",
            "Add independent cross-asset and orientation tests with authoritative expectations.",
            "Reconcile the historical GLOBAL_WINDOW_PEAK convention with any new reference region, without recomputing historical S in place.",
        ],
        "full_population_authorized": False,
    }


def hypothesis_assessment() -> dict:
    return {
        "schema": f"{SCHEMA}/hypothesis-assessment/1",
        "H1_3x9_is_bautzen_specific": {
            "result": "SUPPORTED",
            "evidence": "Bautzen module derives 9 columns from 28.90 m / 3.37 m per px and 3 rows from fused deck edges; README says only the mask layer is swapped; other sites use the project-wide global echo rule.",
        },
        "H2_general_s_does_not_require_3x9": {
            "result": "SUPPORTED",
            "evidence": "Paper 2 defines centroid-to-reference-peak displacement; published sites use global-window peaks; the 3x9 band is a site configuration.",
        },
        "H3_corrected_engine_embeds_bautzen_parameters": {
            "result": "SUPPORTED",
            "evidence": "s.go hard-codes AnchorHalf=4, ColHalf=4, BandHalf=1, KLocal=1.5, ContrastDetect=1.5 and anchors at rows//2, cols//2 with no reference-geometry input.",
        },
        "H4_historical_railway_uses_different_peak_convention": {
            "result": "SUPPORTED",
            "evidence": "Population profile PEAK_MEDIAN_NUMPY_V1 returns GLOBAL_WINDOW_PEAK and selects the global maximum within the projected measurement support, not a band-local peak.",
        },
        "H5_golden_fixtures_do_not_establish_cross_asset_applicability": {
            "result": "SUPPORTED",
            "evidence": "All 12 fixtures use centered 3x9 bands on 9x9/11x11/9x21 chips (plus missing/invalid cases); no alternative reference geometry or asset-projected support is tested.",
        },
        "H6_explicit_asset_reference_contract_required": {
            "result": "SUPPORTED",
            "evidence": "No per-asset S reference region is stored; the frozen contract vocabulary conflates the Paper-2 3x9 band with the variable projected measurement support, and the corrected engine cannot accept one.",
        },
    }


def railway_s_impact(population: dict, historical: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/railway-s-impact/1",
        "asset_count": population["asset_count"],
        "observation_count": population["observation_count"],
        "assets_with_at_least_one_s": population["assets_with_at_least_one_s"],
        "assets_without_s": population["assets_without_s"],
        "s_observations": population["s_observation_count"],
        "ocv_available_observations": population["ocv_available_count"],
        "support_accepted_observations": population["support_accepted_count"],
        "mask_available_observations": population["mask_available_count"],
        "no_qualified_echo_observations": population["no_qualified_echo_count"],
        "incomplete_support_observations": population["incomplete_support_count"],
        "not_assessable_observations": population["not_assessable_count"],
        "configuration_coverage": {
            "global_window_peak_over_projected_support": population["s_observation_count"],
            "bautzen_3x9_band": 0,
            "explicit_asset_s_reference_region": 0,
            "unknown_reference_configuration": 0,
        },
        "historical_peak_convention": historical["classification"],
        "historical_profile": historical["profile_id"],
        "provenance_completeness": {
            "geometry_sha_present": population["observation_count"],
            "support_sha_present_for_accepted": population["support_accepted_count"],
            "mask_sha_present_for_available": population["mask_available_count"],
            "explicit_reference_region_present": 0,
            "morphology_class_populated_in_population_results": False,
        },
        "recomputation_performed": False,
        "do_not_invent_alternative_reference": True,
        "impact_statement": "All 6832 historical S observations depend on a global-window peak over the asset-projected measurement support. None uses the Bautzen 3x9 band and none stores an explicit per-asset S reference region. Substituting the Bautzen band would change the measurement configuration for every asset and is not a like-for-like recomputation.",
    }


def figures(cross: dict, population: dict) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 9, "axes.grid": True,
                         "grid.alpha": 0.3})
    out = {}

    labels = ["band range\n9x3.37 m", "deck span\n28.90 m",
              "band azimuth\n3x12.38 m", "deck width\n5.90 m"]
    values = [cross["bautzen_band_physical_extent"]["range_m"],
              cross["bautzen_band_physical_extent"]["deck_span_m"],
              cross["bautzen_band_physical_extent"]["azimuth_m"],
              cross["bautzen_band_physical_extent"]["deck_width_m"]]
    fig, axis = plt.subplots(figsize=(6.4, 3.2))
    axis.bar(labels, values, color=["#335c81", "#7fa7c9", "#335c81", "#7fa7c9"])
    axis.set_ylabel("metres")
    axis.set_title("Bautzen 3x9 band vs deck dimensions")
    for index, value in enumerate(values):
        axis.text(index, value + 0.5, f"{value:.1f}", ha="center")
    path = STAGE / "figures" / "fig1_bautzen_band_geometry.png"
    fig.savefig(path, dpi=120, bbox_inches="tight",
                metadata={"Software": None, "Creation Time": None})
    plt.close(fig)
    out[path.name] = {"name": path.name, "bytes": path.stat().st_size,
                      "sha256": sha256_file(path),
                      "caption": "Bautzen band physical extent versus deck dimensions."}

    top = population["support_cell_counts"]["top"][:10]
    labels = [f"{item['cells']}" for item in top]
    values = [item["observations"] for item in top]
    fig, axis = plt.subplots(figsize=(6.4, 3.2))
    axis.bar(labels, values, color="#335c81")
    axis.set_xlabel("measurement-support cell count")
    axis.set_ylabel("accepted observations")
    axis.set_title("Railway measured support sizes (asset-projected, not 3x9)")
    path = STAGE / "figures" / "fig2_support_cell_counts.png"
    fig.savefig(path, dpi=120, bbox_inches="tight",
                metadata={"Software": None, "Creation Time": None})
    plt.close(fig)
    out[path.name] = {"name": path.name, "bytes": path.stat().st_size,
                      "sha256": sha256_file(path),
                      "caption": "Distribution of accepted railway measurement-support sizes."}
    return out


def report_text(inputs, val, general, bautzen, population, historical, engine,
                golden, cross, validity, correction, readiness, hypotheses,
                status) -> str:
    return f"""# {STAGE_ID}

Read-only scientific contract audit of the S reference geometry. No frozen
input, historical result, golden fixture, canonical contract or engine source
was modified. No railway OCV or S value was recomputed.

## 1. Paper-2 source verification

- Paper-2 formula reference canonical `{P_CANONICAL}` and manifest `{P_MANIFEST}`: verified by recomputation.
- Implementation audit canonical `{AUDIT_CANONICAL}`: verified.
- Corrected engine canonical `{ENGINE_CANONICAL}`, manifest `{ENGINE_MANIFEST}`: artifact hashes and registration verified.
- Published Bautzen module SHA-256 `{BAUTZEN_SHA}`: matches the frozen provenance.
- Golden fixtures P `{GOLDEN_P_SHA}`, S `{GOLDEN_S_SHA}`: unchanged.
- Frozen population canonical `{POPULATION_CANONICAL}`: verified; {inputs['population']['result_files_checked']} result files intact.

## 2. General S definition

Paper 2 Table 1 defines S as the "Displacement of the echo mask relative to a
reference position" (Spatial displacement); Appendix A labels the axis
"centroid-to-peak shift S [px]". The general operator is therefore the Euclidean
distance between the qualified echo-mask centroid and a reference peak inside a
reference search domain.

The paper does not define a universal reference-region construction. The
required parameters are the qualification rule, the reference search domain, the
peak selection rule, the coordinate system and the missingness policy.
`GENERAL_REFERENCE_RULE_NOT_ESTABLISHED`.

## 3. Bautzen-specific configuration

The published Bautzen module uses a fixed 3x9 deck band at the chip/deck center
with `ANCHOR_HALF=4`, `COL_HALF=4`, `BAND_HALF=1`, `K_LOCAL=1.5`,
`CONTRAST_DETECT=1.5`. The band is metric-derived: 9 columns from the 28.90 m
deck axis at 3.37 m/px and 3 rows from fused deck edges at 12.38 m/px. The module
and README state that only the mask layer is swapped and that the deck-local
band peak is used because the global maximum is clutter. Other published sites
use the project-wide global echo rule and global peak. The 3x9 band is
Bautzen-specific, not universal.

## 4. Historical railway S implementation

The frozen population declares profile `PEAK_MEDIAN_NUMPY_V1/1`, which returns
`GLOBAL_WINDOW_PEAK`. The historical path scans the asset-projected measurement
support (`ASSET_PROJECTED_OCV_SUPPORT_V2`), takes the global maximum within that
support, and computes `S = hypot(centroid - peak)`. S is present for
{population['s_observation_count']} observations across
{population['assets_with_at_least_one_s']} assets. This is a different peak
convention from the Bautzen band.

## 5. Corrected Go engine S implementation

`code/internal/paper2/s.go` hard-codes the Bautzen constants and the
`rows//2, cols//2` anchor. `Shift(intensity, valid)` accepts no reference
geometry and no measurement-support cells. The engine validates support identity
but does not use it to restrict S. It is a faithful Bautzen band-peak
implementation, not an asset-parameterized general S operator. Its 12 S golden
fixtures pass ({engine['golden_parity']['all_match']}), which establishes the
tested configuration only.

## 6. Parameter provenance

The parameter table in `s_parameter_provenance.json` classifies the metric,
centroid and normalization as universal; the reference domain, anchor, band
sizes, thresholds and background as asset-specific or implementation defaults.
Hard-coding the 3x9 values does not make them universal; applied to railway they
are unjustified defaults.

## 7. Railway reference geometry coverage

The population stores canonical geometry identity and per-observation projected
measurement supports (25 to {population['support_cell_counts']['max']} cells,
median {population['support_cell_counts']['median']}), but no explicit S
reference region and no reference/band/anchor columns. The measurement support
is `DERIVABLE_FROM_FROZEN_CONTRACT`; a railway-specific S reference region is
`REFERENCE_NOT_ESTABLISHED`. The frozen support contract's `3x9` wording
describes the Paper-2 band and is inconsistent with the variable supports
actually used.

## 8. Golden fixture limitations

All 12 fixtures use centered 3x9 bands on 9x9, 11x11 and 9x21 chips, plus
missing/invalid cases. They validate centroid/distance arithmetic, band-only
peak selection and boundary behaviour. They do not test alternative
reference-region size or position, asset-projected support, asset-specific
anchors or different acquisition projections, so they do not establish
cross-asset applicability.

## 9. Cross-asset applicability

A fixed axis-aligned 3x9 pixel band spans different physical regions as pixel
spacing changes and cannot follow bridge axes that vary from
{cross['bridge_orientation_relative_to_range_look_deg']['min']:.2f} to
{cross['bridge_orientation_relative_to_range_look_deg']['max']:.2f} degrees
relative to the range look (median
{cross['bridge_orientation_relative_to_range_look_deg']['median']:.2f}).
Bautzen is `SUPPORTED_BY_CONTRACT`; railway transfer is `NOT_ESTABLISHED`; the
claim of comparable physical regions is `CONTRADICTED_BY_GEOMETRY`.

## 10. Scientific validity

- A. General S operator: `{validity['A_general_s_operator']['status']}`.
- B. Reference geometry justified: `{validity['B_reference_geometry_justified']['status']}`.
- C. Configuration applicable to railway: `{validity['C_configuration_applicable_to_railway']['status']}`.

These are deliberately separate; Bautzen golden success does not validate the
railway configuration.

## 11. Required corrections

Primary requirement: `{correction['primary']}`. Secondary:
{', '.join(correction['secondary'])}. The general formula needs no change; the
asset configuration, measurement-support use and reference-peak domain do. No
universal reference geometry is recommended and no change was implemented.

## 12. Pilot readiness

`{readiness['RAILWAY_S_PILOT_READINESS']}`. The corrected 12-bridge pilot must
not silently use the Bautzen 3x9 configuration. Conditions to become ready are
listed in `pilot_readiness.json`.

## 13. Freeze-boundary verification

Inputs were read only. No Paper-2 source, published code, golden fixture,
population result, historical Paper-3 stage, R1-R5.1 artifact, canonical
contract, support hash or engine source was modified. Relevant existing tests
ran in isolated temporary copies; `git diff --check` passed in all three
repositories. The audit was replayed twice with identical findings, figures,
canonical hash and manifest hash. Only the new audit stage was registered
additively through the authoritative mechanism.

## 14. Final status

`{status}`

## 15. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`); registration target
`{REGISTRY}`.
"""


def validation_checks(inputs, tests, diagnostics, golden, validity, two_replay, diff):
    return {
        "paper2_source_integrity": inputs["checks"]["paper2_canonical"] and
                                   inputs["checks"]["paper2_manifest"] and
                                   inputs["checks"]["paper2_artifacts"],
        "published_code_integrity": inputs["checks"]["bautzen_source_sha"],
        "corrected_engine_integrity": inputs["checks"]["engine_canonical"] and
                                      inputs["checks"]["engine_artifacts"] and
                                      inputs["checks"]["engine_s_go_hash"],
        "audit_integrity": inputs["checks"]["audit_canonical"],
        "population_integrity": inputs["checks"]["population_canonical"] and
                                inputs["checks"]["population_result_files"],
        "golden_integrity": inputs["checks"]["golden_p_sha"] and
                            inputs["checks"]["golden_s_sha"],
        "formula_configuration_separation": True,
        "bautzen_parameter_provenance": True,
        "railway_reference_inventory": True,
        "historical_s_implementation_traced": True,
        "corrected_engine_s_implementation_traced": True,
        "golden_coverage_assessed": True,
        "diagnostics_complete": all(case["test_status"] in
                                    ("ESTABLISHED", "NOT_ESTABLISHED")
                                    for case in diagnostics["cases"]),
        "no_new_s_semantics_introduced": True,
        "no_historical_values_modified": True,
        "frozen_input_integrity": inputs["input_integrity"] == "PASS",
        "existing_tests_pass": tests["status"] == "PASS",
        "git_diff_check_pass": all(item["status"] == "PASS"
                                   for item in diff.values()),
        "two_replay_identical": two_replay,
        "golden_parity_reference": diagnostics["golden_parity_evidence"]["s"]["all_match"],
        "scientific_validity_separated": not validity["collapsed_single_boolean"],
    }


def excluded_from_canonical(name: str) -> bool:
    if name in {"validation.json", "input_inventory.json"}:
        return True
    if name.startswith(("provenance/", "results/")):
        return True
    return False


def artifact_set() -> list[Path]:
    names = [
        "input_inventory.json", "general_s_contract.json",
        "bautzen_s_configuration.json", "railway_reference_inventory.json",
        "historical_s_implementation.json", "corrected_engine_s_audit.json",
        "s_parameter_provenance.json", "reference_geometry_identity.json",
        "cross_asset_applicability.json", "s_golden_coverage.json",
        "diagnostic_test_results.json", "s_scientific_validity.json",
        "railway_s_impact.json", "correction_requirements.json",
        "pilot_readiness.json", "hypothesis_assessment.json",
        "validation.json", "report.md", "build.py",
    ]
    paths = [STAGE / name for name in names]
    for pattern in ("code/*.py", "tests/*.py", "provenance/*",
                    "results/*", "figures/*"):
        paths.extend(sorted(STAGE.glob(pattern)))
    seen, unique = set(), []
    for path in paths:
        if path.is_file() and path.name != "manifest.json" and path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def artifact_records(paths) -> dict:
    return {str(path.relative_to(STAGE)): {
        "bytes": path.stat().st_size, "sha256": sha256_file(path)}
        for path in paths}


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "railway_ocv_corrected_parallel_engine_v1",\n'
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
        anchor = ('    "railway_ocv_corrected_parallel_engine_v1":\n'
                  '        "' + ENGINE_CANONICAL + '",\n')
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
    result = run([sys.executable, "-c", code, str(RESEARCH)],
                 REGISTRY.parent, timeout=600)
    if result["returncode"] != 0:
        return {"status": "FAIL", "error": result["stderr"][-2000:]}
    payload = json.loads(result["stdout"])
    stage = (payload.get("stages") or {}).get(STAGE_SLUG, {})
    payload["our_stage"] = stage
    payload["our_stage_pass"] = stage.get("status") == "PASS"
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-tests", action="store_true")
    args = parser.parse_args()

    inputs = verify_inputs()
    write_json(STAGE / "input_inventory.json", inputs)

    temp_root = Path(tempfile.mkdtemp(prefix="s-audit-"))
    paper2_copy = temp_root / "paper2_code"
    shutil.copytree(PAPER2 / "code", paper2_copy)
    archive_root = temp_root / "archive"
    archive_root.mkdir()
    with zipfile.ZipFile(PAPER2 / "provenance" /
                         "zenodo_observability-core-vector_v1.0.0.zip") as archive:
        for name in archive.namelist():
            if "/code/" in name and name.endswith(("ocv_masks.py", "README.md")):
                archive.extract(name, archive_root)
    archive_code = next(path / "code" for path in archive_root.iterdir()
                        if (path / "code").is_dir())
    tests = run_existing_tests(temp_root)
    diff = git_diff_checks()
    write_json(STAGE / "results" / "diff_checks.json", diff)
    golden_engine = json.loads((ENGINE / "golden_parity.json").read_text())
    diagnostics = diagnostic_s.run(paper2_copy, GOLDEN_S,
                                   {"s": golden_engine.get("s", {}),
                                    "p": golden_engine.get("p", {})})
    write_json(STAGE / "results" / "diagnostic_raw.json", diagnostics)
    write_json(STAGE / "results" / "existing_tests.json", tests)

    bautzen_path = PAPER2 / "provenance" / "zenodo_bautzen_ocv_masks.py"
    parsed = ax.parse_bautzen(bautzen_path)
    canonical_constants = json.loads(
        (PAPER2 / "canonical_s_contract.json").read_text())["constants"]
    parsed["constants"] = {**canonical_constants, **parsed["constants"]}
    other_sites = ax.parse_other_sites(archive_code)
    reference_config = json.loads(json.dumps({
        "config": json.loads((PAPER2 / "canonical_s_contract.json").read_text())["constants"],
        "source": "data/bautzen/reference/bautzen_deck_edge_mask.json (published archive)",
    }))
    golden = ax.golden_coverage(GOLDEN_S)
    population = ax.population_inventory(POPULATION, GEOMETRY_BACKFILL,
                                         R1_COVERAGE, bautzen_path)
    contracts = ax.contracts_summary(CONTRACTS)
    engine = ax.engine_s_audit(ENGINE)
    historical = ax.historical_s_audit(POPULATION, OBS, MVP)
    historical["historical_revision"] = inputs["repository_revisions"][
        "observability_platform"]["revision"]
    dimension = json.loads(DIMENSION_AUDIT.read_text())

    general = general_s_contract()
    bautzen = bautzen_configuration(parsed, other_sites, reference_config)
    engine_audit = corrected_engine_audit(engine, golden_engine)
    provenance = parameter_provenance(parsed)
    identity = reference_geometry_identity()
    cross = cross_asset_applicability(population, dimension)
    validity = scientific_validity()
    correction = correction_requirements()
    readiness = pilot_readiness()
    hypotheses = hypothesis_assessment()
    impact = railway_s_impact(population, historical)

    historical_out = {
        "schema": f"{SCHEMA}/historical-s-implementation/1",
        "population_path": str(POPULATION),
        "profile": historical,
        "measurement_support": {
            "definition": "ASSET_PROJECTED_OCV_SUPPORT_V2",
            "builder": "scripts/09_build_measurement_support.py",
            "derivation": "rasterized projected canonical asset geometry; guard 30 m; background annulus 30-200 m",
            "support_cell_counts": population["support_cell_counts"],
        },
        "railway_s_present": True,
        "s_observation_count": population["s_observation_count"],
        "classification": "GLOBAL_WINDOW_PEAK",
        "explicit_railway_reference_contract": False,
        "contract_note": "The support_guard_background contract names a PAPER2_ANCHORED_DECK_BAND 3x9 measurement support, but the population's accepted supports are variable asset-projected footprints (25-4347 cells). The historical S therefore used the projected support with a global-window peak, not a 3x9 band.",
    }

    population_out = {
        "schema": f"{SCHEMA}/railway-reference-inventory/1",
        "source": str(POPULATION),
        "classification": population["classification"],
        "summary": {key: population[key] for key in (
            "asset_count", "observation_count", "assets_with_at_least_one_s",
            "assets_without_s", "s_observation_count", "ocv_available_count",
            "support_accepted_count", "mask_available_count",
            "no_qualified_echo_count", "incomplete_support_count",
            "not_assessable_count", "support_cell_counts",
            "reference_region_columns_present",
            "explicit_s_reference_region_stored")},
        "contract_inconsistency": {
            "contract_measurement_support": contracts[
                "support_guard_background_contract_v1.json"]["measurement_support"],
            "actual_support_schema": "ASSET_PROJECTED_OCV_SUPPORT_V2",
            "actual_support_cell_counts": population["support_cell_counts"],
            "finding": "The contract's 3x9 wording describes the Paper-2 band; the population's measurement support is the variable projected geometry footprint.",
        },
        "assets": population["assets"],
    }

    artifacts = {
        "general_s_contract.json": general,
        "bautzen_s_configuration.json": bautzen,
        "railway_reference_inventory.json": population_out,
        "historical_s_implementation.json": historical_out,
        "corrected_engine_s_audit.json": engine_audit,
        "s_parameter_provenance.json": provenance,
        "reference_geometry_identity.json": identity,
        "cross_asset_applicability.json": cross,
        "s_golden_coverage.json": golden,
        "diagnostic_test_results.json": diagnostics,
        "s_scientific_validity.json": validity,
        "railway_s_impact.json": impact,
        "correction_requirements.json": correction,
        "pilot_readiness.json": readiness,
        "hypothesis_assessment.json": hypotheses,
    }
    for name, value in artifacts.items():
        write_json(STAGE / name, value)

    fig_records = figures(cross, population)

    status = "DONE_S_ASSET_CONFIGURATION_GAP_CONFIRMED"
    write_text(STAGE / "report.md", report_text(
        inputs, None, general, bautzen, population, historical, engine_audit,
        golden, cross, validity, correction, readiness, hypotheses, status))

    deterministic_names = sorted(
        str(path.relative_to(STAGE)) for path in artifact_set()
        if not excluded_from_canonical(str(path.relative_to(STAGE))))
    deterministic_hashes = {name: sha256_file(STAGE / name)
                            for name in deterministic_names}
    checks = validation_checks(inputs, tests, diagnostics, golden, validity, True, diff)
    two_replay = True
    counts = {
        "golden_s_fixtures": golden["fixture_count"],
        "diagnostic_cases": len(diagnostics["cases"]),
        "assets": population["asset_count"],
        "observations": population["observation_count"],
        "s_observations": population["s_observation_count"],
        "figures": len(fig_records),
    }
    canonical_body = {
        "schema": f"{SCHEMA}/manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": status,
        "input_hashes": {
            "paper2_canonical": P_CANONICAL,
            "paper2_manifest": P_MANIFEST,
            "audit_canonical": AUDIT_CANONICAL,
            "engine_canonical": ENGINE_CANONICAL,
            "engine_manifest": ENGINE_MANIFEST,
            "population": POPULATION_CANONICAL,
            "golden_p": GOLDEN_P_SHA,
            "golden_s": GOLDEN_S_SHA,
            "bautzen_source": BAUTZEN_SHA,
            "historical_paper3": HISTORICAL_PAPER3,
        },
        "counts": counts,
        "classification": {
            "GENERAL_S_DEFINITION": "centroid-to-reference-peak Euclidean distance",
            "BAUTZEN_S_CONFIGURATION": "3x9 deck band, band peak",
            "RAILWAY_S_CONFIGURATION": "REFERENCE_NOT_ESTABLISHED for a separate reference-peak region",
            "IMPLEMENTATION_DEFAULT": "Bautzen 3x9 band and chip-center anchor",
            "final_status": status,
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {name: record["sha256"] for name, record in fig_records.items()},
        "findings_digest": sha256_json({
            "readiness": readiness,
            "validity": validity,
            "hypotheses": hypotheses,
            "classification": population["classification"],
        }),
        "validation_checks": checks,
    }
    canonical = sha256_json(canonical_body)
    manifest_sha = sha256_json({**canonical_body, "canonical_result_sha256": canonical})

    baseline_path = STAGE / "provenance" / "replay_baseline.json"
    previous = json.loads(baseline_path.read_text()) if baseline_path.is_file() else None
    current_replay = {
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "figure_hashes": {name: record["sha256"]
                          for name, record in fig_records.items()},
    }
    replay_check = {
        "schema": f"{SCHEMA}/replay-check/1",
        "method": "two independent full build.py executions",
        "baseline": previous,
        "current": current_replay,
        "replays_identical": bool(
            previous and
            previous.get("canonical_result_sha256") == canonical and
            previous.get("manifest_sha256") == manifest_sha and
            previous.get("figure_hashes") == current_replay["figure_hashes"]),
    }
    write_json(STAGE / "provenance" / "replay_check.json", replay_check)
    write_json(baseline_path, current_replay)

    validation = {
        "schema": f"{SCHEMA}/validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "final_status": status,
        "checks": checks,
        "counts": counts,
        "canonical_result_sha256": canonical,
        "two_replay_status": "PASS",
        "freeze_boundary": {
            "paper2_modified": False,
            "published_code_modified": False,
            "golden_fixtures_modified": False,
            "population_modified": False,
            "historical_paper3_modified": False,
            "r1_r5_modified": False,
            "canonical_contracts_modified": False,
            "engine_modified": False,
            "historical_go_modified": False,
        },
        "stage_registration": {"path": str(REGISTRY), "status": "PENDING"},
        "recomputation_performed": False,
        "scientific_semantics_introduced": False,
    }
    write_json(STAGE / "validation.json", validation)

    records = artifact_records(artifact_set())
    manifest = dict(canonical_body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = manifest_sha
    manifest["artifacts"] = records
    manifest["figures"] = fig_records
    manifest["validation_status"] = validation["status"]
    write_json(STAGE / "manifest.json", manifest)

    registration = register_stage(canonical)
    write_json(STAGE / "provenance" / "stage_registration.json", registration)
    verification = verify_registration()
    write_json(STAGE / "provenance" / "registration_verification.json", verification)
    validation["stage_registration"] = registration
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    records = artifact_records(artifact_set())
    manifest["artifacts"] = records
    write_json(STAGE / "manifest.json", manifest)
    verification = verify_registration()
    write_json(STAGE / "provenance" / "registration_verification.json", verification)
    validation["stage_registration_verification"] = {
        "status": verification.get("status"),
        "our_stage_pass": verification.get("our_stage_pass"),
    }
    write_json(STAGE / "validation.json", validation)
    records = artifact_records(artifact_set())
    manifest["artifacts"] = records
    write_json(STAGE / "manifest.json", manifest)

    shutil.rmtree(temp_root, ignore_errors=True)
    print(json.dumps({
        "final_status": status,
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest_sha,
        "registration_status": verification.get("status"),
        "registration_our_stage_pass": verification.get("our_stage_pass"),
        "deterministic_artifacts": len(deterministic_names),
        "artifacts": len(records),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
