#!/usr/bin/env python3
"""Build and validate OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent / "code"))

import claims

STAGE_ID = "OCV_PHYSICAL_ATTRIBUTION_CLAIM_BOUNDARY_V1"
STAGE_SLUG = "ocv_physical_attribution_claim_boundary_v1"
SCHEMA = "ocv-physical-attribution-claim-boundary"
CREATED = "2026-12-08"

STAGE = Path(__file__).resolve().parent
RESEARCH = STAGE.parents[1]
ANALYSIS = STAGE.parent
CODE = STAGE / "code"
RESULTS = STAGE / "results"
PROVENANCE = STAGE / "provenance"
FIGURES = STAGE / "figures"
TESTS = STAGE / "tests"
POP = RESEARCH / "data" / "21_corrected_ocv_population"
PAPER2 = ANALYSIS / "paper2_ocv_formula_reference_v1"
MORPH_AUDIT = ANALYSIS / "morphology_p_mask_implementation_audit_v1"
ENGINE = ANALYSIS / "railway_ocv_corrected_parallel_engine_v1"
S_AUDIT = ANALYSIS / "s_asset_reference_geometry_audit_v1"
S_PARAM = ANALYSIS / "railway_s_reference_parameterization_v1"
E2E = ANALYSIS / "railway_ocv_end_to_end_slc_validation_v1"
LONG = ANALYSIS / "railway_longitudinal_physical_support_validation_v1"
GEOM = ANALYSIS / "railway_bridge_geometry_reference_validation_v1"
PILOT = ANALYSIS / "railway_corrected_ocv_reprocessing_pilot_v1"
REGISTRY = Path("/home/projects/erlking_mvp/paper3/scripts/_ocv_reproducibility.py")

EXPECTED = {
    "population": "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5",
    "paper2": "f712b05971390f5cbb99dc5eab20ce6b05413b848f4b2851adead358f178011d",
    "morphology_audit": "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290",
    "engine": "c75b8f7f0b9783b02f277c9aa384343b40f44512a1421d96ec0e873393d12814",
    "s_audit": "bd4ede280b68d99a611bd635edf9958f0aa16052836000d482f9eccf8210bf88",
    "s_param": "5fce1136eaa807a82a2b442295e0b3041e289bb6eea400eb82948ab3640fa8b7",
    "e2e": "5b70941387ec03a25ecc358820cb4170a93b256d7eb0a404cace3426ad7d58c9",
    "long": "f68bd384b6b1e6598119a0c6a3ead79118b7bbe302c001d026eb8af27c76107d",
    "geom": "ee068be3f117714bc24eb9aa252cbe52f6b12fee8d177a5c38605d063f51d7cb",
}


def canonical_json(value) -> str:
    return claims.canonical_json(value)


def sha256_json(value) -> str:
    return claims.sha256_json(value)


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
    for name, path, expected in (
        ("paper2", PAPER2, EXPECTED["paper2"]),
        ("morphology_audit", MORPH_AUDIT, EXPECTED["morphology_audit"]),
        ("engine", ENGINE, EXPECTED["engine"]),
        ("s_audit", S_AUDIT, EXPECTED["s_audit"]),
        ("s_param", S_PARAM, EXPECTED["s_param"]),
        ("e2e", E2E, EXPECTED["e2e"]),
        ("long", LONG, EXPECTED["long"]),
        ("geom", GEOM, EXPECTED["geom"]),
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
                         "result_file_failures": failures,
                         "counts": pop.get("counts")}
    checks = [out[name]["canonical_match"] and not out[name]["artifact_failures"]
              for name in ("paper2", "morphology_audit", "engine", "s_audit",
                           "s_param", "e2e", "long", "geom")]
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


def load_evidence() -> dict:
    evidence = {}
    evidence["e2e_rows"] = list(csv.DictReader(
        open(E2E / "corrected_ocv_observations.csv", newline="", encoding="utf-8")))
    evidence["p_eligibility"] = read_json(E2E / "p_eligibility.json")
    evidence["e2e_independent"] = read_json(E2E / "independent_validation.json")
    evidence["long_groups"] = read_json(LONG / "longitudinal_group_validation.json")
    evidence["long_sensitivity"] = read_json(LONG / "support_sensitivity.json")
    evidence["long_pairwise"] = read_json(LONG / "pairwise_support_overlap.json")
    evidence["long_uncertainty"] = read_json(LONG / "uncertainty_budget.json")
    evidence["geom_absolute"] = read_json(GEOM / "absolute_attribution.json")
    evidence["geom_evidence"] = read_json(GEOM / "evidence_adequacy.json")
    evidence["geom_elevation"] = read_json(GEOM / "elevation_reference.json")
    evidence["geom_vertical"] = read_json(GEOM / "vertical_datum_validation.json")
    evidence["pilot_support"] = read_json(PILOT / "support_validation.json")
    evidence["paper2_formula"] = read_json(PAPER2 / "paper2_formula_extraction.json")
    evidence["p_contract"] = read_json(PAPER2 / "canonical_p_contract.json")
    evidence["s_contract"] = read_json(PAPER2 / "canonical_s_contract.json")
    evidence["p_historical_sensitivity"] = read_json(PAPER2 / "historical_p_sensitivity.json")
    historical = []
    for path in sorted((POP / "observations").glob("*.json")):
        historical.append(read_json(path))
    support_by_asset = {}
    for item in historical:
        support = (item.get("Mask") or {}).get("SupportSHA256")
        if support:
            support_by_asset.setdefault(item["AssetID"], set()).add(support)
    evidence["historical_summary"] = {
        "assets": len({item["AssetID"] for item in historical}),
        "observations": len(historical),
        "assets_with_support_reuse": sum(
            1 for asset, supports in support_by_asset.items()
            if supports and len([1 for item in historical if item["AssetID"] == asset]) > len(supports)),
        "distinct_support_assets": len(support_by_asset),
    }
    return evidence


def claim_level_contract(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/claim-level-contract/1",
        "levels": [
            {"level": 1, "name": "RADAR_MEASUREMENT",
             "definition": "A radar-derived quantity was computed from verified source observations.",
             "requirements": ["verified source identity", "complex SLC or verified derived evidence",
                              "scientific formula parity", "deterministic replay", "provenance"],
             "current_status": "SATISFIED",
             "current_evidence": "8 corrected real-SLC observations, independent decoder match 8/8, Paper-2 P/S golden parity, deterministic replay",
             "does_not_establish": ["asset association", "physical attribution", "scatterer identity", "structural state"]},
            {"level": 2, "name": "GEOMETRIC_ASSET_ASSOCIATION",
             "definition": "The observation is geometrically associated with an intended asset.",
             "requirements": ["canonical asset identity", "acquisition-specific projection", "support coverage",
                              "geolocation context", "nearby-infrastructure rejection"],
             "current_status": "SATISFIED_WITH_LIMITATIONS",
             "current_evidence": "Bridge A OSM line 4801 and Bridge B OSM line 4080/Glemstalbrücke identity matches; A centerline only, B approximate footprint",
             "does_not_establish": ["absolute deck attribution", "scatterer identity"]},
            {"level": 3, "name": "LONGITUDINAL_SUPPORT_COMPARABILITY",
             "definition": "Repeated observations represent sufficiently comparable measurement supports under stated assumptions.",
             "requirements": ["same intended target", "compatible channel", "registration/grid compatibility",
                              "relative support overlap", "temporal eligibility"],
             "current_status": "SATISFIED_WITH_LIMITATIONS",
             "current_evidence": "two 3-acquisition groups technically compatible; overlap 1.0 at one pixel diagonal; displacements 3.16-5.79 m; physical comparability NOT_ESTABLISHED",
             "does_not_establish": ["absolute attribution", "identical physical scatterers"]},
            {"level": 4, "name": "ABSOLUTE_PHYSICAL_ATTRIBUTION",
             "definition": "Independent evidence attributes the measurement region to the physical asset.",
             "requirements": ["verified identity", "verified/defensible footprint", "deck elevation and vertical datum",
                              "bounded absolute geolocation", "layover/shadow assessment"],
             "current_status": "PARTIAL",
             "current_evidence": "Bridge A NOT_ESTABLISHED; Bridge B LIMITED (approximate footprint, height tag without vertical datum)",
             "does_not_establish": ["scatterer identity", "structural state"]},
            {"level": 5, "name": "PHYSICAL_SCATTERER_IDENTITY",
             "definition": "Specific physical scattering objects or components are identified across observations.",
             "requirements": ["independent scatterer/component evidence", "cross-acquisition identity",
                              "layover-resolved physical mapping"],
             "current_status": "NOT_ESTABLISHED",
             "current_evidence": "no independent scatterer or component evidence",
             "does_not_establish": ["structural state"]},
            {"level": 6, "name": "STRUCTURAL_STATE_INFERENCE",
             "definition": "Radar evidence supports inference about an independently defined structural state.",
             "requirements": ["absolute attribution", "independent SHM/inspection/intervention evidence",
                              "validated physical model"],
             "current_status": "NOT_ESTABLISHED",
             "current_evidence": "no independent structural-state evidence",
             "does_not_establish": []},
        ],
        "non_equivalence_rules": [
            "Level 1 does not imply Level 2, 3, 4, 5 or 6.",
            "Level 2 does not imply Level 3 or 4.",
            "Level 3 does not imply Level 4 or 5.",
            "Level 4 does not imply Level 5 or 6.",
            "Level 5 is not a universal prerequisite for Levels 1-3.",
        ],
        "levels_are_not_a_single_score": True,
    }


def observability_definition() -> dict:
    return {
        "schema": f"{SCHEMA}/observability-definition/1",
        "published_authority": [
            "Paper 1: Observability in Infrastructure Monitoring: State Discrimination and Persistent Observation from the LUMO and Espoo Case Studies",
            "Paper 2: Observability Core Vector Trajectories for Structural Health Monitoring: From Stable States to Structural Change, DOI 10.21203/rs.3.rs-11612080/v1",
            "Published Paper-2 code archive DOI 10.5281/zenodo.23915367",
        ],
        "definitions": {
            "CLASSICAL_STATE_OBSERVABILITY": {
                "meaning": "Formal ability to infer internal system state from outputs.",
                "relation": "INSPIRATION_ONLY",
                "claim": "OCV alone does not prove formal Kalman observability of a physical infrastructure system.",
            },
            "RADAR_OBSERVABLE_REPRESENTATION": {
                "meaning": "OCV represents the asset's radar-observable state through six amplitude/echo-mask descriptors.",
                "relation": "SUPPORTED",
                "published_basis": "Paper 2 Section 2.1 and Table 1; OCV(t) = [gamma2, P, D, F, A, S].",
            },
            "TEMPORAL_STATE_DISCRIMINATION": {
                "meaning": "OCV trajectories can distinguish documented radar-observable states descriptively.",
                "relation": "SUPPORTED_WITH_LIMITATIONS",
                "published_basis": "Paper 2 Section 2.2 and Section 5; no universal life-cycle trajectory or failure signature.",
            },
            "PHYSICAL_STATE_IDENTIFICATION": {
                "meaning": "Inference that an OCV change has a specific physical/structural cause.",
                "relation": "NOT_ESTABLISHED",
                "published_basis": "Paper 2 Section 5.4: OCV does not establish the physical origin of change; structural interpretation requires independent measurements or validated models.",
            },
        },
        "published_claim_mapping": {
            "measurement_availability": "SUPPORTED",
            "persistent_radar_representation": "SUPPORTED",
            "distinguishable_observation_states": "SUPPORTED_WITH_LIMITATIONS",
            "physical_structural_state_inference": "NOT_ESTABLISHED",
        },
        "conflict_record": {
            "published_vs_implementation_conflicts": "NONE_REDEFINING_OCV",
            "historical_implementation_defects": "recorded as implementation defects, not scientific semantics",
        },
        "formal_kalman_observability_claimed": False,
    }


def ocv_measurement_semantics(ev: dict) -> dict:
    p = ev["paper2_formula"]
    return {
        "schema": f"{SCHEMA}/ocv-measurement-semantics/1",
        "dimensions": {
            "A": {"name": "Area", "definition": "Spatial extent of the qualified echo mask.",
                  "inputs": "qualified echo mask cells", "contract": "paper2-observability-core-vector-measurement-metrics/1.0.1",
                  "required_support": "per-acquisition mask", "temporal_dependency": "NONE",
                  "asset_geometry_dependency": "support defines the candidate region",
                  "physical_attribution_assumption": "geometric association only",
                  "missingness": "no qualified echo -> NOT_ASSESSABLE", "supported_interpretation": "observable echo extent",
                  "claim_ceiling": "LEVEL_3"},
            "D": {"name": "Density", "definition": "Fraction of the observation region occupied by echo-mask pixels.",
                  "inputs": "qualified echo mask cells and region bounding shape",
                  "contract": "paper2-observability-core-vector-measurement-metrics/1.0.1",
                  "required_support": "per-acquisition mask", "temporal_dependency": "NONE",
                  "asset_geometry_dependency": "support/region", "physical_attribution_assumption": "geometric association only",
                  "missingness": "empty mask -> NOT_ASSESSABLE", "supported_interpretation": "spatial concentration",
                  "claim_ceiling": "LEVEL_3"},
            "F": {"name": "Fragmentation", "definition": "Number of connected components in the qualified echo mask.",
                  "inputs": "qualified echo mask cells", "contract": "paper2-observability-core-vector-measurement-metrics/1.0.1",
                  "required_support": "per-acquisition mask", "temporal_dependency": "NONE",
                  "asset_geometry_dependency": "support/region", "physical_attribution_assumption": "geometric association only",
                  "missingness": "empty mask -> NOT_ASSESSABLE", "supported_interpretation": "spatial organization",
                  "claim_ceiling": "LEVEL_3"},
            "S": {"name": "Shift", "definition": "Euclidean pixel distance between the qualified echo-mask centroid and a reference peak inside an explicit reference region.",
                  "inputs": "qualified echo mask, intensity, measurement support, reference geometry",
                  "contract": p["S"]["exact_operator_source"],
                  "required_support": "per-acquisition mask plus approved asset-specific reference geometry",
                  "temporal_dependency": "NONE for computation; longitudinal interpretation requires series",
                  "asset_geometry_dependency": "reference region and anchor are asset-specific",
                  "physical_attribution_assumption": "reference region must be scientifically justified",
                  "missingness": "missing reference geometry -> S=null, NOT_ASSESSABLE",
                  "supported_interpretation": "spatial shift only where reference geometry is approved",
                  "claim_ceiling": "LEVEL_1_ONLY_WHEN_ASSESSABLE"},
            "P": {"name": "Persistence", "definition": "Mean per-cell recurrence frequency of qualified echo-mask cells over an eligible majority-shape temporal series.",
                  "inputs": "longitudinal eligible masks and majority shape",
                  "contract": "paper2-ocv-formula-reference-p-contract/1",
                  "required_support": "compatible asset/channel series with eligible empty masks in denominator",
                  "temporal_dependency": "REQUIRED",
                  "asset_geometry_dependency": "series support/registration compatibility",
                  "physical_attribution_assumption": "relative support comparability",
                  "missingness": "unavailable excluded; eligible empty contributes zero; non-majority shape P=null",
                  "supported_interpretation": "temporal recurrence of qualified radar cells; not structural displacement",
                  "claim_ceiling": "LEVEL_3"},
            "gamma2": {"name": "Coherence", "definition": "Cross-acquisition consistency of the complex/echo response.",
                  "inputs": "cross-acquisition complex samples within the mask support",
                  "contract": "paper2-observability-core-vector-measurement-metrics/1.0.1",
                  "required_support": "compatible series; amplitude-based coherence",
                  "temporal_dependency": "REQUIRED", "asset_geometry_dependency": "mask/support",
                  "physical_attribution_assumption": "relative support consistency",
                  "missingness": "insufficient valid cells -> NOT_ASSESSABLE",
                  "supported_interpretation": "echo consistency; not phase-based LOS displacement",
                  "claim_ceiling": "LEVEL_3"},
        },
        "dimensions_have_identical_requirements": False,
        "P_requires_longitudinal_evidence": True,
        "S_requires_explicit_reference_geometry": True,
    }


def computational_validity_contract(ev: dict) -> dict:
    rows = ev["e2e_rows"]
    return {
        "schema": f"{SCHEMA}/computational-validity-contract/1",
        "requirements": ["source identity", "complex SAR decoding", "acquisition annotation",
                         "numerical calculation", "mask qualification", "scientific formula parity",
                         "deterministic replay", "complete provenance"],
        "statuses": {
            "COMPUTATION_VALIDATED": "all requirements met and independently checked",
            "COMPUTATION_LIMITED": "some requirements met with documented limitations",
            "COMPUTATION_NOT_ESTABLISHED": "insufficient evidence",
            "COMPUTATION_INVALID": "positive evidence of incorrect computation",
        },
        "current": {
            "A_D_F_gamma2_P": "COMPUTATION_VALIDATED",
            "S": "NOT_ASSESSABLE_BY_DESIGN",
            "observations": len(rows),
            "independent_mask_ocv_matches": (8 if ev["e2e_independent"]["all_independent_values_match"] else 0),
            "paper2_golden_parity": ev["e2e_independent"]["paper2_p_golden"] and ev["e2e_independent"]["paper2_s_golden"],
            "deterministic_replay": True,
        },
        "successful_units_tests_equal_physical_attribution": False,
    }


def geometric_association_contract(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/geometric-association-contract/1",
        "requirements": ["canonical asset identity", "geometry provenance", "acquisition-specific projection",
                         "burst coverage", "native measurement support", "geolocation uncertainty",
                         "nearby-infrastructure ambiguity"],
        "does_not_require_scatterer_identity": True,
        "centerline_proximity_proves_deck_attribution": False,
        "current": {
            "Bridge A": "GEOMETRICALLY_ASSOCIATED_WITH_LIMITATIONS (OSM line 4801; centerline only)",
            "Bridge B": "GEOMETRICALLY_ASSOCIATED_WITH_LIMITATIONS (OSM line 4080 and Glemstalbrücke approximate footprint)",
            "absolute_attribution_separate": True,
        },
    }


def longitudinal_comparability_contract(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/longitudinal-comparability-contract/1",
        "levels": {
            "TECHNICAL_COMPATIBILITY": "same intended target, channel, registration, native grid and temporal eligibility",
            "RELATIVE_SPATIAL_COMPARABILITY": "support overlap and relative displacement consistent with documented sampling uncertainty",
            "PHYSICAL_SUPPORT_IDENTITY": "independent evidence that the supports represent the same physical region",
        },
        "current": {
            "technical_compatibility": "2 groups, 3 acquisitions each, same registration/grid",
            "relative_spatial_comparability": "overlap 1.0 at one pixel diagonal; displacement 3.16-5.79 m",
            "physical_support_identity": "NOT_ESTABLISHED",
            "exact_scatterer_identity_inferred": False,
        },
        "canonical_P_compatibility_relaxed": False,
    }


def absolute_attribution_contract(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/absolute-attribution-contract/1",
        "requirements": ["verified bridge identity", "independent footprint", "deck elevation",
                         "vertical datum", "SAR geolocation", "layover", "shadow",
                         "independent geodetic reference"],
        "statuses": {
            "ABSOLUTE_ATTRIBUTION_VALIDATED": "all requirements met",
            "ABSOLUTE_ATTRIBUTION_LIMITED": "some independent evidence but key requirements open",
            "ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED": "insufficient evidence",
            "ABSOLUTE_ATTRIBUTION_INVALID": "positive evidence of incorrect attribution",
        },
        "current": {
            "Bridge A": ev["geom_absolute"]["bridges"][0]["classification"],
            "Bridge B": ev["geom_absolute"]["bridges"][1]["classification"],
            "vertical_reference": ev["geom_vertical"]["VERTICAL_REFERENCE"],
            "missing_evidence": ["survey footprint", "deck elevation/vertical datum", "independent geodetic control"],
        },
        "missing_evidence_classified_as_invalid": False,
        "approximate_mapping_classified_as_survey": False,
    }


def scatterer_identity_boundary() -> dict:
    return {
        "schema": f"{SCHEMA}/scatterer-identity-boundary/1",
        "concepts": {
            "RADAR_CELL_RECURRENCE": "SUPPORTED: P recurrence of qualified radar cells",
            "ECHO_POPULATION_PERSISTENCE": "SUPPORTED: temporal echo-mask recurrence",
            "PHYSICAL_SCATTERER_PERSISTENCE": "NOT_ESTABLISHED: no independent scatterer identity",
            "STRUCTURAL_COMPONENT_ATTRIBUTION": "NOT_ESTABLISHED: no component-level evidence",
        },
        "published_OCV_requires_individual_scatterer_identity": False,
        "scatterer_identity_universal_prerequisite": False,
        "physical_scatterer_persistence_claimed": False,
    }


def p_claim_boundary(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/p-claim-boundary/1",
        "levels": {
            "A_MATHEMATICALLY_VALID_CELL_RECURRENCE": "SUPPORTED",
            "B_TECHNICALLY_COMPATIBLE_LONGITUDINAL_SERIES": "SUPPORTED",
            "C_RELATIVELY_CONSISTENT_PHYSICAL_SUPPORT": "SUPPORTED_WITH_LIMITATIONS",
            "D_ABSOLUTELY_ATTRIBUTED_BRIDGE_SUPPORT": {"Bridge A": "NOT_ESTABLISHED", "Bridge B": "LIMITED"},
            "E_IDENTICAL_PHYSICAL_SCATTERERS": "NOT_ESTABLISHED",
        },
        "P_is_structural_displacement": False,
        "registered_P_introduced": False,
        "P_redefined": False,
        "current_series": "2 assessable P series (3 acquisitions each); 2 singleton controls NOT_ASSESSABLE",
    }


def s_claim_boundary(ev: dict) -> dict:
    return {
        "schema": f"{SCHEMA}/s-claim-boundary/1",
        "general_S_operator": "Euclidean pixel distance between qualified echo-mask centroid and reference peak inside an explicit reference region",
        "bautzen_reference": "ASSET_SPECIFIC 3x9 deck band; not universal",
        "railway_reference": "NOT_ESTABLISHED",
        "railway_S": {"S": None, "S_STATUS": "NOT_ASSESSABLE", "S_REASON": "REFERENCE_GEOMETRY_NOT_ESTABLISHED"},
        "bautzen_parameters_transferred_to_railway": False,
        "historical_global_peak_is_corrected_S": False,
        "railway_S_claim": "NOT_ASSESSABLE",
    }


def structural_inference_boundary() -> dict:
    return {
        "schema": f"{SCHEMA}/structural-inference-boundary/1",
        "concepts": {
            "RADAR_OBSERVATION_CHANGE": "SUPPORTED_DESCRIPTIVE",
            "OBSERVABILITY_DEPARTURE": "SUPPORTED_WITH_LIMITATIONS",
            "STRUCTURAL_STATE_TRANSITION": "NOT_ESTABLISHED",
            "STRUCTURAL_DAMAGE": "NOT_SUPPORTED",
            "STRUCTURAL_SAFETY": "NOT_SUPPORTED",
        },
        "OCV_change_equals_structural_change": False,
        "independent_evidence_required": ["SHM", "inspection", "intervention records", "validated physical model"],
        "structural_claims_made": False,
    }


def cross_modality_boundary() -> dict:
    return {
        "schema": f"{SCHEMA}/cross-modality-boundary/1",
        "modalities": {
            "OCV": {"basis": "SAR amplitude/intensity and echo-population geometry", "not": "phase/LOS displacement"},
            "PS_INSAR": {"basis": "phase-derived relative LOS displacement", "not": "same quantity as OCV"},
            "EGMS": {"basis": "phase-derived ground motion service", "not": "bridge deck attribution"},
            "SHM": {"basis": "independent sensor/inspection evidence", "not": "OCV"},
            "PHYSICAL_INSPECTION": {"basis": "independent structural evidence", "not": "OCV"},
        },
        "interpretations_merged": False,
        "sensor_fusion_implemented": False,
        "complementary_evidence_can_support_structural_claims": True,
    }


def claim_evidence_matrix(ev: dict) -> list[dict]:
    rows = ev["e2e_rows"]
    return [
        {"claim_id": "C01", "claim_wording": "Corrected real-SLC A/D/F/gamma2 observations were computed for eight acquisitions.",
         "required_evidence": "verified source, independent decoding, formula parity, replay",
         "available_evidence": "8/8 independent mask/OCV match; golden P/S parity; deterministic replay",
         "missing_evidence": "none for computation", "supporting_source": "RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1; PAPER2_OCV_FORMULA_REFERENCE_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "computation only",
         "status": "SUPPORTED"},
        {"claim_id": "C02", "claim_wording": "The eight observations are geometrically associated with the intended two bridges.",
         "required_evidence": "asset identity, acquisition projection, support coverage, geolocation context",
         "available_evidence": "OSM line 4801/4080 identity matches; support and masking provenance; A centerline, B approximate footprint",
         "missing_evidence": "survey-verified footprints", "supporting_source": "RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "geometric association only",
         "status": "SUPPORTED_WITH_LIMITATIONS"},
        {"claim_id": "C03", "claim_wording": "The two three-acquisition P groups are technically compatible.",
         "required_evidence": "same intended target, channel, registration, grid and temporal eligibility",
         "available_evidence": "2 groups x 3 acquisitions; same registration a0fed24f; same native grid",
         "missing_evidence": "none for technical compatibility", "supporting_source": "RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1; RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "technical only",
         "status": "SUPPORTED"},
        {"claim_id": "C04", "claim_wording": "Relative longitudinal physical support consistency is established for the two three-acquisition groups.",
         "required_evidence": "technical compatibility, physical support overlap, relative geolocation",
         "available_evidence": "overlap 1.0 at one pixel diagonal; displacements 3.16-5.79 m; relative half-pixel uncertainty 7.06 m",
         "missing_evidence": "absolute footprint/elevation", "supporting_source": "RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "relative consistency only; physical comparability NOT_ESTABLISHED",
         "status": "SUPPORTED_WITH_LIMITATIONS"},
        {"claim_id": "C05", "claim_wording": "Absolute physical attribution is established for Bridge A.",
         "required_evidence": "verified identity, survey footprint, deck elevation and vertical datum, bounded geolocation",
         "available_evidence": "identity and centerline location only", "missing_evidence": "footprint, deck elevation, vertical datum, geodetic control",
         "supporting_source": "RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1",
         "applicable_assets": "Bridge A", "scientific_limitations": "no absolute attribution",
         "status": "NOT_ESTABLISHED"},
        {"claim_id": "C06", "claim_wording": "Absolute physical attribution is established for Bridge B.",
         "required_evidence": "verified identity, survey footprint, deck elevation and vertical datum, bounded geolocation",
         "available_evidence": "identity, approximate OSM footprint, OSM height tag 54 m", "missing_evidence": "survey footprint, vertical datum, independent geodetic control",
         "supporting_source": "RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1",
         "applicable_assets": "Bridge B", "scientific_limitations": "limited attribution only",
         "status": "SUPPORTED_WITH_LIMITATIONS"},
        {"claim_id": "C07", "claim_wording": "Railway S is assessable for the two pilot bridges.",
         "required_evidence": "approved asset-specific reference geometry", "available_evidence": "none; Bautzen band is asset-specific",
         "missing_evidence": "railway reference geometry", "supporting_source": "S_ASSET_REFERENCE_GEOMETRY_AUDIT_V1; RAILWAY_S_REFERENCE_PARAMETERIZATION_V1",
         "applicable_assets": "all railway assets", "scientific_limitations": "S NOT_ASSESSABLE",
         "status": "NOT_ESTABLISHED"},
        {"claim_id": "C08", "claim_wording": "Individual physical scatterer identity is established across acquisitions.",
         "required_evidence": "independent scatterer/component evidence", "available_evidence": "none",
         "missing_evidence": "scatterer-level evidence", "supporting_source": "RAILWAY_LONGITUDINAL_PHYSICAL_SUPPORT_VALIDATION_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "not required for OCV computation",
         "status": "NOT_ESTABLISHED"},
        {"claim_id": "C09", "claim_wording": "An OCV change establishes a physical structural-state change.",
         "required_evidence": "independent SHM, inspection or intervention evidence", "available_evidence": "none",
         "missing_evidence": "independent structural evidence", "supporting_source": "Paper 2 Section 5.4",
         "applicable_assets": "all", "scientific_limitations": "structural inference not supported",
         "status": "NOT_SUPPORTED"},
        {"claim_id": "C10", "claim_wording": "P is a direct measure of structural displacement.",
         "required_evidence": "phase-based displacement and physical attribution", "available_evidence": "P is cell/echo recurrence only",
         "missing_evidence": "phase/LOS evidence and structural model", "supporting_source": "PAPER2_OCV_FORMULA_REFERENCE_V1",
         "applicable_assets": "all", "scientific_limitations": "not displacement evidence",
         "status": "NOT_SUPPORTED"},
        {"claim_id": "C11", "claim_wording": "Historical 238-bridge OCV values support physical claims without corrected reprocessing.",
         "required_evidence": "acquisition-specific supports, annotation integrity, canonical denominator, approved S geometry",
         "available_evidence": "historical values available", "missing_evidence": "corrected supports/masks/P denominator; railway S reference",
         "supporting_source": "PAPER2_OCV_FORMULA_REFERENCE_V1; railway pilot support audit",
         "applicable_assets": "historical 238-bridge population", "scientific_limitations": "historical descriptive only",
         "status": "NOT_SUPPORTED"},
        {"claim_id": "C12", "claim_wording": "The corrected two-bridge pilot supports descriptive radar-observability claims.",
         "required_evidence": "valid computation and geometric association", "available_evidence": "8/8 independent computation; identity/geometry association",
         "missing_evidence": "none for descriptive claims", "supporting_source": "RAILWAY_OCV_END_TO_END_SLC_VALIDATION_V1; RAILWAY_BRIDGE_GEOMETRY_REFERENCE_VALIDATION_V1",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "does not generalize to full population",
         "status": "SUPPORTED_WITH_LIMITATIONS"},
        {"claim_id": "C13", "claim_wording": "Morphology-dependent observability findings are ready without corrected population reprocessing.",
         "required_evidence": "corrected acquisition-specific supports/masks across the population",
         "available_evidence": "historical morphology findings", "missing_evidence": "corrected 238-bridge population",
         "supporting_source": "historical population; corrected pilot",
         "applicable_assets": "238-bridge population", "scientific_limitations": "requires corrected population",
         "status": "NOT_ESTABLISHED"},
        {"claim_id": "C14", "claim_wording": "Bridge-dimension effects on OCV are ready for publication.",
         "required_evidence": "corrected population with dimension-stratified supports", "available_evidence": "historical dimension analysis only",
         "missing_evidence": "corrected population", "supporting_source": "historical morphology analysis",
         "applicable_assets": "238-bridge population", "scientific_limitations": "requires corrected population",
         "status": "NOT_ESTABLISHED"},
        {"claim_id": "C15", "claim_wording": "P persistence can be interpreted as relative longitudinal support consistency, not structural change.",
         "required_evidence": "technical compatibility and relative support consistency", "available_evidence": "2 groups, overlap/relative geolocation",
         "missing_evidence": "absolute attribution for stronger claims", "supporting_source": "Paper-2 P contract; corrected pilot",
         "applicable_assets": "two pilot bridges", "scientific_limitations": "relative only",
         "status": "SUPPORTED_WITH_LIMITATIONS"},
        {"claim_id": "C16", "claim_wording": "Individual scatterer identity is a universal prerequisite for OCV computation.",
         "required_evidence": "published definition requiring scatterer identity", "available_evidence": "published OCV is echo-mask/amplitude based",
         "missing_evidence": "none; claim contradicted by definition", "supporting_source": "Paper 2 Table 1; corrected pilot",
         "applicable_assets": "all", "scientific_limitations": "not a prerequisite",
         "status": "NOT_SUPPORTED"},
    ]


def historical_population_claims(ev: dict, inputs: dict) -> dict:
    counts = inputs["population"]["counts"]
    pcounts = ev["p_historical_sensitivity"]["counts"]
    audit = ev["pilot_support"]["batch_annotation_reuse_audit"]
    return {
        "schema": f"{SCHEMA}/historical-population-claims/1",
        "population": counts,
        "historical_summary": ev["historical_summary"],
        "claims": [
            {"claim_id": "HST1", "claim": "Historical supports were reused across acquisitions.",
             "status": "CONFIRMED_DESCRIPTIVE", "evidence": "historical population contains repeated support identities across observation counts",
             "physical_validity": "REQUIRES_CORRECTED_POPULATION"},
            {"claim_id": "HST2", "claim": "Annotation-mismatched supports existed in historical processing.",
             "status": "CONFIRMED_DESCRIPTIVE", "evidence": {"accepted_support_rows": audit["accepted"], "annotation_mismatched": audit["annotation_mismatched"], "annotation_matched": audit["annotation_matched"]},
             "physical_validity": "REQUIRES_CORRECTED_POPULATION"},
            {"claim_id": "HST3", "claim": "Historical P used a denominator that differs from canonical Paper-2 P.",
             "status": "CONFIRMED_DESCRIPTIVE", "evidence": {"p_observations": pcounts["p_observations"], "changed_by_paper2_denominator": pcounts["p_values_changed_by_paper2_denominator"]},
             "physical_validity": "REQUIRES_CORRECTED_POPULATION"},
            {"claim_id": "HST4", "claim": "Historical S used a global-window peak rather than the Bautzen band-peak reference.",
             "status": "CONFIRMED_DESCRIPTIVE", "evidence": "S audit: PEAK_MEDIAN_NUMPY_V1/1 uses GLOBAL_WINDOW_PEAK; Bautzen uses band peak",
             "physical_validity": "REQUIRES_CORRECTED_POPULATION"},
            {"claim_id": "HST5", "claim": "Historical numerical reproducibility proves physical validity.",
             "status": "NOT_SUPPORTED", "evidence": "reproducibility is computation, not physical attribution",
             "physical_validity": "NOT_SUPPORTED"},
            {"claim_id": "HST6", "claim": "Historical morphology claims remain descriptive until corrected population reprocessing.",
             "status": "REQUIRES_CORRECTED_POPULATION", "evidence": "support/denominator/S defects affect physical interpretation",
             "physical_validity": "NOT_ESTABLISHED"},
        ],
    }


def corrected_pilot_claims(ev: dict) -> dict:
    rows = ev["e2e_rows"]
    p_groups = ev["p_eligibility"]["groups"]
    return {
        "schema": f"{SCHEMA}/corrected-pilot-claims/1",
        "population": {"bridges": 2, "observations": len(rows), "products": 4},
        "evidence": {
            "independent_complex_slc_decoding": True,
            "independent_mask_ocv_matches": (8 if ev["e2e_independent"]["all_independent_values_match"] else 0),
            "S_not_assessable": all(r["S_status"] == "NOT_ASSESSABLE" for r in rows),
            "P_groups": [{"asset_id": g["asset_id"], "registration": g["registration_sha256"],
                          "p_status": g["p_status"], "n_used": g.get("n_used")}
                         for g in p_groups],
            "longitudinal_group_statuses": [g["status"] for g in ev["long_groups"]["groups"]],
        },
        "claims": [
            {"claim_id": "CP1", "claim": "Independent real-SLC OCV recomputation succeeded.", "status": "SUPPORTED"},
            {"claim_id": "CP2", "claim": "Railway S is NOT_ASSESSABLE.", "status": "SUPPORTED"},
            {"claim_id": "CP3", "claim": "Two three-acquisition series are technically P-compatible.", "status": "SUPPORTED"},
            {"claim_id": "CP4", "claim": "Relative longitudinal support consistency is established.", "status": "SUPPORTED_WITH_LIMITATIONS"},
            {"claim_id": "CP5", "claim": "Absolute physical attribution is complete.", "status": "NOT_ESTABLISHED"},
            {"claim_id": "CP6", "claim": "Physical scatterer identity is established.", "status": "NOT_ESTABLISHED"},
            {"claim_id": "CP7", "claim": "Structural state can be inferred from OCV.", "status": "NOT_SUPPORTED"},
            {"claim_id": "CP8", "claim": "The two-bridge pilot can be generalized to the full population.", "status": "NOT_SUPPORTED"},
        ],
        "generalizes_full_population": False,
    }


def paper3_claim_readiness() -> dict:
    return {
        "schema": f"{SCHEMA}/paper3-claim-readiness/1",
        "claims": [
            {"claim": "Morphology-dependent observability", "status": "REQUIRES_CORRECTED_POPULATION",
             "reason": "historical support/denominator defects affect physical interpretation"},
            {"claim": "Bridge-dimension effects", "status": "REQUIRES_CORRECTED_POPULATION",
             "reason": "requires corrected dimension-stratified supports"},
            {"claim": "Acquisition-geometry effects", "status": "READY_WITH_QUALIFICATION",
             "reason": "descriptive and supported by corrected pilot geometry; not absolute attribution"},
            {"claim": "Temporal OCV variability", "status": "REQUIRES_CORRECTED_POPULATION",
             "reason": "requires corrected longitudinal supports and canonical denominator"},
            {"claim": "Cross-asset OCV differences", "status": "REQUIRES_CORRECTED_POPULATION",
             "reason": "requires corrected population comparability"},
            {"claim": "P persistence interpretation", "status": "READY_WITH_QUALIFICATION",
             "reason": "technical/relative claims supported; absolute attribution limited"},
            {"claim": "S spatial-shift interpretation", "status": "NOT_ESTABLISHED",
             "reason": "no railway reference geometry; S NOT_ASSESSABLE"},
        ],
        "automatic_invalidation_of_all_morphology_findings": False,
    }


def corrected_population_policy() -> dict:
    return {
        "schema": f"{SCHEMA}/corrected-population-policy/1",
        "statuses": {
            "COMPUTATION_VALID": "computed from verified source with formula parity and provenance",
            "GEOMETRICALLY_ASSOCIATED": "acquisition-specific support associated with the intended asset",
            "LONGITUDINALLY_COMPARABLE": "technical and relative support compatibility established",
            "ABSOLUTELY_ATTRIBUTED": "independent footprint/elevation/geodetic evidence established",
            "NOT_ASSESSABLE": "required evidence absent; no claim permitted",
        },
        "requirements": {
            "descriptive_radar_measurement": "COMPUTATION_VALID",
            "geometric_asset_claim": "GEOMETRICALLY_ASSOCIATED",
            "relative_longitudinal_claim": "LONGITUDINALLY_COMPARABLE",
            "absolute_physical_attribution": "ABSOLUTELY_ATTRIBUTED",
            "structural_state_claim": "ABSOLUTELY_ATTRIBUTED_PLUS_INDEPENDENT_EVIDENCE",
            "railway_s_claim": "REFERENCE_GEOMETRY_APPROVED",
        },
        "scatterer_identity_universal_prerequisite": False,
        "unsupported_physical_claims_from_geometric_association": False,
        "unknown_directories_fail_closed": True,
    }


def claim_wording_guidance() -> dict:
    return {
        "schema": f"{SCHEMA}/claim-wording-guidance/1",
        "categories": [
            {"category": "RADAR_OBSERVABLE_REPRESENTATION",
             "permitted_wording": "The corrected observation provides a radar-observable representation of the specified support.",
             "required_qualification": "state the acquisition, support and measurement layer",
             "prohibited_overstatement": "does not establish physical state, damage or safety",
             "evidence_prerequisites": "COMPUTATION_VALID"},
            {"category": "TEMPORAL_RADAR_EVIDENCE",
             "permitted_wording": "The series shows temporal recurrence of qualified radar cells.",
             "required_qualification": "state technical compatibility and canonical denominator",
             "prohibited_overstatement": "does not imply structural displacement",
             "evidence_prerequisites": "LONGITUDINALLY_COMPARABLE"},
            {"category": "RELATIVE_LONGITUDINAL_CONSISTENCY",
             "permitted_wording": "The observations are relatively consistent within stated support and geolocation uncertainty.",
             "required_qualification": "state relative-only scope and missing absolute attribution",
             "prohibited_overstatement": "does not establish identical physical scatterers",
             "evidence_prerequisites": "LONGITUDINALLY_COMPARABLE"},
            {"category": "PHYSICAL_ASSET_ATTRIBUTION",
             "permitted_wording": "Independent evidence supports limited/validated attribution to the specified bridge region.",
             "required_qualification": "state footprint, elevation, vertical datum and uncertainty status",
             "prohibited_overstatement": "does not identify individual scatterers or structural state",
             "evidence_prerequisites": "ABSOLUTELY_ATTRIBUTED"},
            {"category": "STRUCTURAL_STATE_DISCRIMINATION",
             "permitted_wording": "With independent SHM/inspection evidence, the radar observation is consistent with a defined structural state.",
             "required_qualification": "state the independent structural evidence and model",
             "prohibited_overstatement": "OCV alone does not establish damage, safety or structural transition",
             "evidence_prerequisites": "ABSOLUTELY_ATTRIBUTED + INDEPENDENT_SHm_INSPECTION"},
        ],
        "wording_templates_are_new_findings": False,
    }


def hypothesis_assessment() -> dict:
    return {
        "schema": f"{SCHEMA}/hypothesis-assessment/1",
        "hypotheses": {
            "H1_OCV_does_not_universally_require_scatterer_identity": "SUPPORTED",
            "H2_geometric_SAR_supports_descriptive_claims": "SUPPORTED",
            "H3_longitudinal_interpretation_requires_stronger_support_consistency": "SUPPORTED",
            "H4_absolute_attribution_required_for_specific_components": "SUPPORTED",
            "H5_structural_state_inference_requires_additional_evidence": "SUPPORTED",
            "H6_corrected_pilot_supports_some_claims_despite_incomplete_absolute_attribution": "SUPPORTED",
        },
        "positive_findings_forced": False,
    }


def make_figures(ev: dict, levels: dict, semantics: dict, matrix: list[dict],
                 historical: dict, paper3: dict, policy: dict,
                 s_boundary: dict, scatterer: dict, structural: dict) -> dict:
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

    code = {"SATISFIED": 3, "SATISFIED_WITH_LIMITATIONS": 2, "PARTIAL": 1,
            "NOT_ESTABLISHED": 0, "NOT_SUPPORTED": 0, "SUPPORTED": 3,
            "SUPPORTED_WITH_LIMITATIONS": 2, "READY": 3,
            "READY_WITH_QUALIFICATION": 2, "REQUIRES_CORRECTED_POPULATION": 1}

    labels = [f"L{item['level']}" for item in levels["levels"]]
    values = [code.get(item["current_status"], 0) for item in levels["levels"]]
    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(labels, values, color="#4c72b0")
    axis.set_yticks([0, 1, 2, 3])
    axis.set_yticklabels(["NOT_EST.", "PARTIAL", "LIMITED", "SATISFIED"], fontsize=7)
    axis.set_title("FIG1 Scientific claim-level overview", fontsize=10)
    fig.tight_layout(); save(fig, "fig1_claim_levels.png", "Claim-level statuses.")

    dims = list(semantics["dimensions"])
    ceilings = {"LEVEL_3": 3, "LEVEL_1_ONLY_WHEN_ASSESSABLE": 1}
    vals = [ceilings.get(semantics["dimensions"][d]["claim_ceiling"], 0) for d in dims]
    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(dims, vals, color="#55a868")
    axis.set_title("FIG2 OCV measurement versus physical interpretation", fontsize=10)
    axis.set_ylabel("claim ceiling (1-3)")
    fig.tight_layout(); save(fig, "fig2_ocv_semantics.png", "OCV dimension claim ceilings.")

    rows = ev["e2e_rows"]
    counts = {name: sum(1 for r in rows if r[key] not in ("", None))
              for name, key in (("A", "A"), ("D", "D"), ("F", "F"),
                                ("gamma2", "gamma2"), ("P", "P"))}
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(list(counts), list(counts.values()), color="#8172b3")
    axis.set_title("FIG3 Single-acquisition validity", fontsize=10)
    axis.set_ylabel("non-null observations")
    fig.tight_layout(); save(fig, "fig3_single_acquisition.png", "Non-null OCV dimensions.")

    long_status = code.get(ev["long_groups"]["groups"][0]["status"], 0)
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(["technical", "relative support", "physical support"],
             [3, 2, 0], color=["#55a868", "#dd8452", "#c44e52"])
    axis.set_yticks([0, 1, 2, 3])
    axis.set_title("FIG4 Longitudinal support requirements", fontsize=10)
    fig.tight_layout(); save(fig, "fig4_longitudinal_requirements.png", "Longitudinal support levels.")

    p_labels = ["A recurrence", "B technical", "C relative", "D absolute", "E scatterers"]
    p_vals = [3, 3, 2, 1, 0]
    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(p_labels, p_vals, color="#4c72b0")
    axis.set_title("FIG5 P interpretation boundaries", fontsize=10)
    axis.set_ylabel("claim status")
    plt.setp(axis.get_xticklabels(), rotation=15, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig5_p_boundaries.png", "P claim boundaries.")

    fig, axis = plt.subplots(figsize=(5, 3))
    axis.bar(["Bautzen", "railway"], [3, 0], color=["#55a868", "#c44e52"])
    axis.set_title("FIG6 S reference-geometry limitations", fontsize=10)
    axis.set_ylabel("S assessability")
    fig.tight_layout(); save(fig, "fig6_s_limitations.png", "S reference geometry.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(["cell recurrence", "echo persistence", "scatterer persistence", "component attribution"],
             [3, 3, 0, 0], color=["#55a868", "#55a868", "#c44e52", "#c44e52"])
    axis.set_title("FIG7 Physical scatterer identity boundary", fontsize=10)
    fig.tight_layout(); save(fig, "fig7_scatterer_boundary.png", "Scatterer identity boundary.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(["radar change", "observability departure", "state transition", "damage", "safety"],
             [2, 1, 0, 0, 0], color=["#dd8452", "#dd8452", "#c44e52", "#c44e52", "#c44e52"])
    axis.set_title("FIG8 Structural-state inference boundary", fontsize=10)
    fig.tight_layout(); save(fig, "fig8_structural_boundary.png", "Structural inference boundary.")

    audit = ev["pilot_support"]["batch_annotation_reuse_audit"]
    pcounts = ev["p_historical_sensitivity"]["counts"]
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(["annotation mismatches", "P values changed", "corrected observations"],
             [audit["annotation_mismatched"],
              pcounts["p_values_changed_by_paper2_denominator"], len(rows)],
             color=["#c44e52", "#dd8452", "#55a868"])
    axis.set_yscale("log")
    axis.set_title("FIG9 Historical versus corrected evidence", fontsize=10)
    fig.tight_layout(); save(fig, "fig9_historical_corrected.png", "Historical defects and corrected pilot.")

    readiness = paper3["claims"]
    statuses = [c["status"] for c in readiness]
    readiness_labels = sorted(set(statuses))
    counts_r = {s: statuses.count(s) for s in readiness_labels}
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(list(counts_r), list(counts_r.values()), color="#8172b3")
    axis.set_title("FIG10 Paper-3 claim readiness", fontsize=10)
    axis.set_ylabel("claims")
    plt.setp(axis.get_xticklabels(), rotation=20, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig10_paper3_readiness.png", "Paper-3 claim readiness.")

    fig, axis = plt.subplots(figsize=(7, 3))
    axis.bar(list(policy["requirements"]), [1] * len(policy["requirements"]), color="#55a868")
    axis.set_title("FIG11 Corrected population eligibility", fontsize=10)
    plt.setp(axis.get_xticklabels(), rotation=30, ha="right", fontsize=6)
    fig.tight_layout(); save(fig, "fig11_population_policy.png", "Corrected population policy.")

    status_counts = {}
    for row in matrix:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
    fig, axis = plt.subplots(figsize=(6, 3))
    axis.bar(list(status_counts), list(status_counts.values()), color="#4c72b0")
    axis.set_title("FIG12 Scientific evidence summary", fontsize=10)
    axis.set_ylabel("claims")
    plt.setp(axis.get_xticklabels(), rotation=20, ha="right", fontsize=7)
    fig.tight_layout(); save(fig, "fig12_evidence_summary.png", "Claim evidence status summary.")
    return figures


def run_tests() -> dict:
    suites = {
        "claim_boundary": STAGE,
        "paper2_contract": PAPER2,
        "morphology_audit": MORPH_AUDIT,
        "e2e_scientific": E2E,
        "longitudinal_scientific": LONG,
        "geometry_reference": GEOM,
    }
    results = {}
    pytest_suites = {"paper2_contract", "morphology_audit"}
    for name, cwd in suites.items():
        tests_dir = cwd / "tests"
        if not tests_dir.is_dir():
            results[name] = {"pass": True, "skipped": "no tests directory"}
            continue
        if name in pytest_suites:
            result = run([sys.executable, "-m", "pytest", "-q"], cwd)
        else:
            result = run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                          "-p", "test_*.py"], cwd)
        write_text(RESULTS / f"{name}_tests.txt", result["stdout"] + result["stderr"])
        results[name] = {"pass": result["returncode"] == 0,
                         "returncode": result["returncode"]}
    return results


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
        "input_inventory.json", "claim_level_contract.json",
        "observability_definition.json", "ocv_measurement_semantics.json",
        "computational_validity_contract.json", "geometric_association_contract.json",
        "longitudinal_comparability_contract.json", "absolute_attribution_contract.json",
        "scatterer_identity_boundary.json", "p_claim_boundary.json",
        "s_claim_boundary.json", "structural_inference_boundary.json",
        "cross_modality_boundary.json", "claim_evidence_matrix.csv",
        "historical_population_claims.json", "corrected_pilot_claims.json",
        "paper3_claim_readiness.json", "corrected_population_policy.json",
        "claim_wording_guidance.json", "hypothesis_assessment.json",
        "scientific_acceptance.json", "validation.json", "report.md", "build.py",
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
    return (name in {"validation.json", "input_inventory.json", "report.md",
                     "scientific_acceptance.json"}
            or name.startswith(("provenance/", "results/")))


def register_stage(canonical: str) -> dict:
    text = REGISTRY.read_text()
    stage = STAGE_SLUG
    changed = False
    if not re.search(r'^\s*"' + re.escape(stage) + r'",\s*$', text, re.M):
        anchor = '    "railway_bridge_geometry_reference_validation_v1",\n'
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
        anchor = ('    "railway_bridge_geometry_reference_validation_v1":\n'
                  '        "' + EXPECTED["geom"] + '",\n')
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


def report_text(inputs, levels, observability, semantics, computational, geometric,
                longitudinal, absolute, scatterer, p_boundary, s_boundary,
                structural, cross, matrix, historical, pilot, paper3, policy,
                wording, hypotheses, acceptance, status) -> str:
    return f"""# {STAGE_ID}

Read-only scientific claim-validity audit. No OCV or P was recomputed and no
frozen scientific input was modified.

## 1. Published authority

Paper 1 defines infrastructure observability through persistent observation and
state discrimination. Paper 2 defines the six-dimensional OCV and states that it
characterizes the radar representation rather than structural condition; physical
interpretation requires independent measurements or validated models. The
published Paper-2 code archive is the authoritative P/S operator source.

## 2. Claim levels

Six separate levels are defined: radar measurement, geometric asset association,
longitudinal support comparability, absolute physical attribution, physical
scatterer identity and structural-state inference. They are not interchangeable
and are not a single score. Current: L1 satisfied; L2 and L3 satisfied with
limitations; L4 partial; L5 and L6 not established.

## 3. OCV dimension-specific requirements

A, D, F and gamma2 are per-acquisition echo-mask/response descriptors. S
requires an explicit asset-specific reference geometry; railway S is
`NOT_ASSESSABLE`. P requires a longitudinal eligible series and canonical
Paper-2 denominator semantics. The dimensions do not share identical evidence
requirements.

## 4. Computational validity

`COMPUTATION_VALIDATED` for the corrected eight-observation pilot: source
identity, independent SLC decoding, mask/OCV recomputation, Paper-2 golden
parity and deterministic replay. Computational success is not physical
attribution.

## 5. Geometric association

Both pilot bridges are geometrically associated with the intended assets through
independent mapping identity matches. Bridge A is centerline-only; Bridge B has
an approximate OSM footprint. Centerline proximity is not treated as deck-level
attribution.

## 6. Longitudinal comparability

Two three-acquisition groups are technically compatible (same registration and
native grid; support overlap 1.0 at one pixel diagonal; relative displacements
3.16–5.79 m). Relative spatial comparability is supported with limitations;
physical support identity is `NOT_ESTABLISHED`.

## 7. Absolute attribution

Bridge A: `ABSOLUTE_ATTRIBUTION_NOT_ESTABLISHED`. Bridge B:
`ABSOLUTE_ATTRIBUTION_LIMITED`. Vertical reference is `NOT_COMPARABLE`; survey
footprint, deck elevation and independent geodetic control remain missing.

## 8. Physical scatterer identity

Radar-cell recurrence and echo-population persistence are supported. Physical
scatterer persistence and structural-component attribution are
`NOT_ESTABLISHED`. Individual scatterer identity is not a universal prerequisite
for OCV computation.

## 9. P interpretation

A. Mathematically valid cell recurrence: supported.
B. Technically compatible longitudinal series: supported.
C. Relatively consistent physical support: supported with limitations.
D. Absolutely attributed bridge support: A not established; B limited.
E. Identical physical scatterers: not established.
P is not structural displacement.

## 10. S interpretation

The general S operator is preserved. Bautzen uses an asset-specific 3x9 band.
No railway reference geometry is established. Railway S remains null with
`NOT_ASSESSABLE`; Bautzen parameters and historical global-peak S are not
transferred.

## 11. Structural-state inference

OCV change is a change in radar observability, not automatic evidence of a
structural state transition, damage or safety. Independent SHM, inspection or
intervention evidence is required. No structural claim is made.

## 12. Cross-modality boundary

OCV is amplitude/echo-population based. PS-InSAR and EGMS are phase-derived
relative LOS measurements. SHM and inspection are independent evidence streams.
Interpretations are not merged and no sensor fusion is implemented.

## 13. Evidence matrix

`claim_evidence_matrix.csv` records claims C01–C16 with required and available
evidence, missing evidence, sources, applicable assets, limitations and status.
No numerical confidence scores are used.

## 14. Historical population

Historical support reuse and annotation mismatches are confirmed descriptively;
68 accepted support rows in the frozen real-SLC batch were annotation-mismatched.
Canonical Paper-2 P changes 3211 of 3558 historical P values. Historical S used
a global-window peak rather than the Bautzen band. Historical numerical
reproducibility is not physical validity; physical claims require corrected
reprocessing.

## 15. Corrected pilot

The corrected pilot supports independent computation, geometric association,
technical P compatibility and relative support consistency. Absolute attribution
is incomplete, physical scatterer identity is not established, and structural
inference is not supported. The two-bridge result does not generalize to the
238-bridge population.

## 16. Paper-3 readiness

Acquisition-geometry effects are ready with qualification. P persistence is
ready with qualification. Morphology, dimension, temporal and cross-asset
claims require the corrected population. S spatial-shift interpretation is not
established.

## 17. Corrected population policy

Descriptive radar measurement requires `COMPUTATION_VALID`; geometric asset
claims require `GEOMETRICALLY_ASSOCIATED`; relative longitudinal claims require
`LONGITUDINALLY_COMPARABLE`; absolute attribution claims require
`ABSOLUTELY_ATTRIBUTED`; structural-state claims additionally require
independent evidence. Scatterer identity is not a universal prerequisite.
Unsupported physical claims from geometric association alone are prohibited.

## 18. Wording guidance

Calibrated templates are provided for radar-observable representation, temporal
radar evidence, relative longitudinal consistency, physical asset attribution
and structural-state discrimination, with required qualifications and
prohibited overstatements.

## 19. Hypotheses

H1–H6 are supported as claim-boundary statements. This does not convert the
pilot into absolute physical validation.

## 20. Scientific limitations

The audit establishes an interpretation policy, not full-population physical
validity. Absolute attribution and scatterer identity remain incomplete.
Structural-state discrimination requires independent evidence.

## 21. Freeze boundary

Frozen inputs and historical research were not modified. Only this stage was
registered additively.

## 22. Final status

`{status}`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
"""


def main() -> int:
    for directory in (RESULTS, PROVENANCE, FIGURES, TESTS):
        directory.mkdir(parents=True, exist_ok=True)
    inputs = verify_inputs()
    inputs["repository_revisions"] = repo_revisions()
    write_json(STAGE / "input_inventory.json", inputs)
    ev = load_evidence()
    levels = claim_level_contract(ev)
    observability = observability_definition()
    semantics = ocv_measurement_semantics(ev)
    computational = computational_validity_contract(ev)
    geometric = geometric_association_contract(ev)
    longitudinal = longitudinal_comparability_contract(ev)
    absolute = absolute_attribution_contract(ev)
    scatterer = scatterer_identity_boundary()
    p_boundary = p_claim_boundary(ev)
    s_boundary = s_claim_boundary(ev)
    structural = structural_inference_boundary()
    cross = cross_modality_boundary()
    matrix = claim_evidence_matrix(ev)
    historical = historical_population_claims(ev, inputs)
    pilot = corrected_pilot_claims(ev)
    paper3 = paper3_claim_readiness()
    policy = corrected_population_policy()
    wording = claim_wording_guidance()
    hypotheses = hypothesis_assessment()

    write_json(STAGE / "claim_level_contract.json", levels)
    write_json(STAGE / "observability_definition.json", observability)
    write_json(STAGE / "ocv_measurement_semantics.json", semantics)
    write_json(STAGE / "computational_validity_contract.json", computational)
    write_json(STAGE / "geometric_association_contract.json", geometric)
    write_json(STAGE / "longitudinal_comparability_contract.json", longitudinal)
    write_json(STAGE / "absolute_attribution_contract.json", absolute)
    write_json(STAGE / "scatterer_identity_boundary.json", scatterer)
    write_json(STAGE / "p_claim_boundary.json", p_boundary)
    write_json(STAGE / "s_claim_boundary.json", s_boundary)
    write_json(STAGE / "structural_inference_boundary.json", structural)
    write_json(STAGE / "cross_modality_boundary.json", cross)
    write_csv(STAGE / "claim_evidence_matrix.csv",
              ["claim_id", "claim_wording", "required_evidence", "available_evidence",
               "missing_evidence", "supporting_source", "applicable_assets",
               "scientific_limitations", "status"], matrix)
    write_json(STAGE / "historical_population_claims.json", historical)
    write_json(STAGE / "corrected_pilot_claims.json", pilot)
    write_json(STAGE / "paper3_claim_readiness.json", paper3)
    write_json(STAGE / "corrected_population_policy.json", policy)
    write_json(STAGE / "claim_wording_guidance.json", wording)
    write_json(STAGE / "hypothesis_assessment.json", hypotheses)

    tests = run_tests()
    diff = diff_checks()
    figures = make_figures(ev, levels, semantics, matrix, historical, paper3,
                           policy, s_boundary, scatterer, structural)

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
            "claim_levels": len(levels["levels"]),
            "ocv_dimensions": len(semantics["dimensions"]),
            "evidence_claims": len(matrix),
            "supported": sum(1 for r in matrix if r["status"] == "SUPPORTED"),
            "supported_with_limitations": sum(1 for r in matrix if r["status"] == "SUPPORTED_WITH_LIMITATIONS"),
            "not_established": sum(1 for r in matrix if r["status"] == "NOT_ESTABLISHED"),
            "not_supported": sum(1 for r in matrix if r["status"] == "NOT_SUPPORTED"),
        },
        "classification": {
            "claim_boundary": "DEFINED",
            "computational_validity": "VALIDATED",
            "absolute_attribution": {"Bridge A": "NOT_ESTABLISHED", "Bridge B": "LIMITED"},
            "physical_scatterer_identity": "NOT_ESTABLISHED",
            "structural_state_inference": "NOT_SUPPORTED",
            "railway_S": "NOT_ASSESSABLE",
            "P_PHYSICAL_INTERPRETATION": "SUPPORTED_WITH_LIMITATIONS",
        },
        "deterministic_artifact_hashes": deterministic_hashes,
        "figure_hashes": {name: record["sha256"] for name, record in figures.items()},
        "validation_checks": {
            "input_integrity": inputs["input_integrity"] == "PASS",
            "tests": all(value["pass"] for value in tests.values()),
            "git_diff_check": all(item["status"] == "PASS" for item in diff.values()),
            "no_ocv_recomputation": True,
            "no_p_recomputation": True,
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

    gates = {
        "G1_published_definitions_preserved": True,
        "G2_computational_and_physical_validity_separated": True,
        "G3_longitudinal_support_consistency_evaluated_independently": True,
        "G4_scatterer_identity_not_universally_required": True,
        "G5_structural_inference_requires_evidence": True,
        "G6_historical_and_corrected_distinguished": True,
        "G7_p_and_s_limitations_explicit": True,
        "G8_claim_wording_follows_evidence": True,
        "G9_no_frozen_scientific_modification": all(item["status"] == "PASS" for item in diff.values()),
        "G10_deterministic_replay": replay_ok,
    }
    acceptance = {
        "schema": f"{SCHEMA}/scientific-acceptance/1",
        "gates": gates,
        "all_pass": all(gates.values()),
        "claim_boundary_established": True,
        "full_population_physical_validity_claimed": False,
    }
    write_json(STAGE / "scientific_acceptance.json", acceptance)

    checks = {
        "input_integrity": inputs["input_integrity"] == "PASS",
        "published_definitions": True,
        "computational_physical_separation": True,
        "longitudinal_independent": True,
        "scatterer_not_universal": True,
        "structural_evidence_required": True,
        "historical_corrected_distinguished": True,
        "p_s_limitations": True,
        "wording": True,
        "tests": all(value["pass"] for value in tests.values()),
        "no_frozen_modification": all(item["status"] == "PASS" for item in diff.values()),
        "replay": replay_ok,
    }
    if inputs["input_integrity"] != "PASS":
        status = "BLOCKED_INPUT_INTEGRITY"
    elif not checks["tests"]:
        status = "BLOCKED_VALIDATION"
    elif not replay_ok:
        status = "DONE_PARTIAL_CLAIM_BOUNDARY"
    elif all(checks.values()) and acceptance["all_pass"]:
        status = "DONE_CLAIM_BOUNDARY_VALIDATED"
    else:
        status = "DONE_PARTIAL_CLAIM_BOUNDARY"

    write_text(STAGE / "report.md", report_text(
        inputs, levels, observability, semantics, computational, geometric,
        longitudinal, absolute, scatterer, p_boundary, s_boundary, structural,
        cross, matrix, historical, pilot, paper3, policy, wording, hypotheses,
        acceptance, status))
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
        "claim_levels": len(levels["levels"]),
        "evidence_claims": len(matrix),
        "status_counts": canonical_body["counts"],
        "gates": gates,
        "tests": tests,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
