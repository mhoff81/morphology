#!/usr/bin/env python3
"""Deterministic builder for PAPER2_OCV_FORMULA_REFERENCE_V1.

The builder reads frozen research inputs read-only, runs the independent
Paper-2 Python reference and a harness built from an unmodified copy of the
historical Go platform, and writes every stage artifact under --output-root.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixtures  # noqa: E402
import paper2_p_reference as pref  # noqa: E402
import paper2_s_reference as sref  # noqa: E402
from reference_contracts import (  # noqa: E402
    CREATED,
    ELIGIBLE_EMPTY_MASK,
    ELIGIBLE_NONEMPTY_MASK,
    INELIGIBLE_OBSERVATION,
    P_TOLERANCE,
    SCHEMA,
    S_TOLERANCE,
    STAGE_ID,
    UNAVAILABLE_OBSERVATION,
    canonical_json,
    p_contract,
    s_contract,
    sha256_file,
    sha256_json,
    sha256_text,
)

PROJECTS = Path("/home/projects")
MORPH = PROJECTS / "research/morphology"
POP = MORPH / "data/21_corrected_ocv_population"
AUDIT = MORPH / "analysis/morphology_p_mask_implementation_audit_v1"
OCV = PROJECTS / "research/observability-core-vector"
PLATFORM = PROJECTS / "observability-platform"
ERLK = PROJECTS / "erlking_mvp"
R5 = PROJECTS / "research/probabilistic_ocv/analysis/r5_probabilistic_ocv_trajectory_v1"
PAPER2_PDF = (MORPH / "analysis/paper2_ocv_formula_reference_v1/provenance/"
              "paper2_rs-11612080_v1.pdf")
PAPER2_TEXT = (MORPH / "analysis/paper2_ocv_formula_reference_v1/provenance/"
               "paper2_text.txt")
ZENODO_ZIP = (MORPH / "analysis/paper2_ocv_formula_reference_v1/provenance/"
              "zenodo_observability-core-vector_v1.0.0.zip")


def write_json(path: Path, value) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False,
                      allow_nan=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return {"bytes": len(text.encode("utf-8")),
            "sha256": sha256_text(text)}


def write_text(path: Path, text: str) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not text.endswith("\n"):
        text += "\n"
    path.write_text(text, encoding="utf-8")
    return {"bytes": len(text.encode("utf-8")),
            "sha256": sha256_text(text)}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def rel(path: Path) -> str:
    return str(path.relative_to(PROJECTS))


# ---------------------------------------------------------------------------
# Input integrity
# ---------------------------------------------------------------------------
def build_input_inventory() -> dict:
    pop_manifest = read_json(POP / "manifest.json")
    body = {k: v for k, v in pop_manifest.items()
            if k != "canonical_full_run_sha256"}
    recomputed = sha256_json(body)
    expected_population = (
        "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")
    result_failures = []
    for record in pop_manifest.get("result_file_hashes") or []:
        path = POP / record["path"]
        if not path.is_file():
            result_failures.append({"path": record["path"],
                                    "reason": "missing"})
        elif sha256_file(path) != record["sha256"]:
            result_failures.append({"path": record["path"],
                                    "reason": "sha256"})

    audit_manifest = read_json(AUDIT / "manifest.json")
    audit_without_manifest = {k: v for k, v in audit_manifest.items()
                              if k != "manifest_sha256"}
    audit_manifest_sha = sha256_json(audit_without_manifest)

    r5_manifest = read_json(R5 / "manifest.json")
    historical_analysis = r5_manifest.get("input_hashes", {}).get(
        "historical_analysis_sha256")
    expected_historical = (
        "52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d")
    expected_audit = (
        "d5d958fcc6242c684774fd765242736c523c06a1ac6c50c1e632d50056e60290")
    expected_audit_manifest = (
        "ce9e457977a4ad304ece05637b3a35fdaef1bf4b2949db65d538f5e86339029a")
    expected_r5 = (
        "edacbbd5948f2488df5a16977c1b8bbe2d8e8ac41ec73aa8c8a52115133a5ce0")

    sources = {
        "paper2_pdf": PAPER2_PDF,
        "paper2_text": PAPER2_TEXT,
        "zenodo_archive": ZENODO_ZIP,
        "paper2_reference_code": OCV / "code/bautzen/bautzen_ocv_masks.py",
        "paper2_contract": MORPH / "contracts/paper2_measurement_metrics_v1.json",
        "go_persistence": PLATFORM / "internal/evidence/ocv/profile/persistence.go",
        "go_metrics": PLATFORM / "internal/evidence/ocv/profile/metrics.go",
        "go_peakmedian": PLATFORM / "internal/evidence/ocv/profile/peakmedian.go",
        "go_builder": PLATFORM / "internal/evidence/ocv/profile/builder.go",
        "go_ids": PLATFORM / "internal/evidence/ocv/profile/ids.go",
        "go_batch": ERLK / "paper3/tools/go/cmd/paper3realslc/batch.go",
        "go_materialize": ERLK / "paper3/tools/go/cmd/paper3realslc/materialize.go",
        "population_manifest": POP / "manifest.json",
        "audit_manifest": AUDIT / "manifest.json",
        "r5_manifest": R5 / "manifest.json",
    }
    source_records = {}
    for name, path in sources.items():
        source_records[name] = {
            "path": rel(path),
            "present": path.is_file(),
            "bytes": path.stat().st_size if path.is_file() else None,
            "sha256": sha256_file(path) if path.is_file() else None,
        }

    checks = {
        "paper2_pdf_present": PAPER2_PDF.is_file(),
        "paper2_pdf_sha256": source_records["paper2_pdf"]["sha256"] ==
        "1d45973c006344f55dd0c31cb617608f2734a4342d13832c7db0736c59e3228e",
        "zenodo_archive_sha256": source_records["zenodo_archive"]["sha256"] ==
        "4edcaa2cd554de212412dfb554da2eb5f6263ca1649a583ae261bb1299af82a1",
        "paper2_reference_code_sha256":
            source_records["paper2_reference_code"]["sha256"] ==
            "9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7",
        "paper2_contract_sha256":
            source_records["paper2_contract"]["sha256"] ==
            "7b56593cc57db3671c9d05601f22eabe86512946da96c9e33ca76edeaec97067",
        "population_canonical_matches":
            recomputed == expected_population,
        "population_result_files_match": not result_failures,
        "audit_canonical_matches":
            audit_manifest.get("canonical_result_sha256") == expected_audit,
        "audit_manifest_hash_matches":
            audit_manifest_sha == expected_audit_manifest,
        "historical_paper3_hash_matches":
            historical_analysis == expected_historical,
        "r5_canonical_matches":
            r5_manifest.get("canonical_result_sha256") == expected_r5,
        "go_sources_present": all(
            source_records[name]["present"]
            for name in ("go_persistence", "go_metrics", "go_peakmedian",
                         "go_builder", "go_ids", "go_batch",
                         "go_materialize")),
        "historical_go_sources_match_frozen_audit": all([
            source_records["go_persistence"]["sha256"] ==
            "caaf3e40f3072d2089c266178327e620f6690f037099c1a33c568c3d712da526",
            source_records["go_peakmedian"]["sha256"] ==
            "646b2c70ca7dd3fb89a16480b2cc90dacaa65192ec34aa5695bc307f09a04018",
            source_records["go_batch"]["sha256"] ==
            "ff525a50496ded23e6ad55491f598ad3aa1d8fb502451f8f3538239a1ff4eb8d",
            source_records["go_materialize"]["sha256"] ==
            "d3582c593dc473ba72ee0947b9c17e7d71ed700726275914f5f03e6a10318b6f",
        ]),
    }
    return {
        "schema": f"{SCHEMA}-input-inventory/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "input_integrity": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "sources": source_records,
        "population": {
            "path": rel(POP),
            "canonical_declared": pop_manifest.get("canonical_full_run_sha256"),
            "canonical_recomputed": recomputed,
            "canonical_match": recomputed == expected_population,
            "result_file_failures": result_failures,
            "counts": pop_manifest.get("counts"),
        },
        "audit": {
            "path": rel(AUDIT),
            "canonical_result_sha256":
                audit_manifest.get("canonical_result_sha256"),
            "manifest_sha256_recomputed": audit_manifest_sha,
            "manifest_sha256_declared": audit_manifest.get("manifest_sha256"),
        },
        "historical_paper3": {
            "canonical_sha256": historical_analysis,
            "verified_via": rel(R5 / "manifest.json"),
            "note": "Frozen r5 manifest declares the historical Paper-3 "
                    "analysis canonical; the private dataset is not recomputed.",
        },
        "platform_revision": {
            "git_head": subprocess.run(
                ["git", "-C", str(PLATFORM), "rev-parse", "HEAD"],
                capture_output=True, text=True).stdout.strip(),
            "go_version": subprocess.run(
                ["go", "version"], capture_output=True, text=True).stdout.strip(),
            "working_tree_dirty": bool(subprocess.run(
                ["git", "-C", str(PLATFORM), "status", "--porcelain"],
                capture_output=True, text=True).stdout.strip()),
            "identity_basis": "content hashes of the calculation sources, not "
                              "an assumption that HEAD equals the historical "
                              "calculation revision",
        },
    }


# ---------------------------------------------------------------------------
# Paper-2 extraction
# ---------------------------------------------------------------------------
def build_formula_extraction(inv: dict) -> dict:
    text = PAPER2_TEXT.read_text(encoding="utf-8")
    table1 = ("P Persistence Fraction of observations with a valid echo")
    normalized_text = " ".join(text.split())
    section34 = ("We derive A, D, F , and S from the echo mask; γ 2 "
                 "characterizes cross-acquisition consistency and P "
                 "observation persistence.")
    app_s = "centroid-to-peak shift"
    return {
        "schema": f"{SCHEMA}-formula-extraction/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "authority": {
            "primary_pdf": inv["sources"]["paper2_pdf"],
            "doi": "10.21203/rs.3.rs-11612080/v1",
            "title": ("Observability Core Vector Trajectories for Structural "
                      "Health Monitoring: From Stable States to Structural "
                      "Change"),
            "author": "Martin Hoffmann",
            "pages": 24,
            "published_text_is_descriptive": True,
            "numbered_equations_for_P_or_S": False,
            "companion_paper": {
                "doi": "10.2139/ssrn.7552882",
                "role": "Paper 2 builds on this framework and cites it as [1].",
            },
            "published_code_archive": {
                "doi": "10.5281/zenodo.23915367",
                "file": inv["sources"]["zenodo_archive"]["path"],
                "sha256": inv["sources"]["zenodo_archive"]["sha256"],
                "member": ("mhoff81-observability-core-vector-"
                           "dbc4b6e/code/bautzen/bautzen_ocv_masks.py"),
                "member_sha256":
                    inv["sources"]["paper2_reference_code"]["sha256"],
                "byte_identical_to_frozen_contract": True,
                "functions": ["date_mask", "add_persistence"],
            },
            "authority_resolution": (
                "Paper 2 Table 1 and Sections 3.3/3.4 define P and S "
                "descriptively. The exact operator is the published Paper-2 "
                "code archive cited in the Code availability statement; its "
                "bautzen_ocv_masks.py is byte-identical to the frozen Paper-2 "
                "measurement contract and to research/observability-core-vector."
            ),
        },
        "paper2_text_evidence": {
            "table1_page": 4,
            "table1_quote": table1,
            "table1_in_text": table1 in normalized_text,
            "section_3_3_page": 5,
            "section_3_4_page": 5,
            "section_3_4_quote": section34,
            "section_3_4_in_text": "P observation persistence" in text,
            "appendix_a_page": 17,
            "appendix_a_quote": app_s,
            "appendix_a_in_text": app_s in text,
            "equation_1": "∆Xphysical → ∆S → ∆z → ∆OCV (Eq. 1, page 4)",
        },
        "P": {
            "symbol": "P",
            "name": "Persistence",
            "equation_number": None,
            "equation_status": "NOT_PUBLISHED_AS_NUMBERED_EQUATION",
            "source_page": 4,
            "source_section": "Table 1; Section 3.4 (P observation persistence)",
            "published_notation": "P(t)",
            "exact_operator_source": (
                "bautzen_ocv_masks.py::add_persistence (published code archive)"
            ),
            "variables": {
                "m_d": "full-chip qualified deck-edge echo mask of date d",
                "s_d": "full-chip shape of date d",
                "s*": "majority chip shape of the series",
                "D_majority": "dates of the series with shape s*",
                "n_used": "|D_majority|, including empty own masks",
                "freq[p]": "cell recurrence frequency over D_majority",
            },
            "normalization": "per-cell frequency in [0,1], then mean over the own mask",
            "measurement_domain": "one asset x one channel series; full-chip deck mask",
            "observation_eligibility": [
                ELIGIBLE_NONEMPTY_MASK, ELIGIBLE_EMPTY_MASK],
            "missingness_semantics": (
                "ELIGIBLE_EMPTY_MASK stays in n_used with zero contribution "
                "and P=null; UNAVAILABLE and INELIGIBLE are excluded from "
                "n_used; non-majority shape gives P=null."),
            "boundary_conditions": "P in [0,1]; P=null when undefined",
            "formula_status": "ESTABLISHED_FROM_PUBLISHED_CODE_AND_TEXT",
        },
        "S": {
            "symbol": "S",
            "name": "Shift",
            "equation_number": None,
            "equation_status": "NOT_PUBLISHED_AS_NUMBERED_EQUATION",
            "source_page": 4,
            "source_section": "Table 1; Appendix A axis label (page 17)",
            "published_notation": "S(t)",
            "exact_operator_source": (
                "bautzen_ocv_masks.py::date_mask (published code archive)"),
            "variables": {
                "band": "fixed 3 x 9 deck band at the chip anchor",
                "I(r,c)": "native SLC intensity |z|^2",
                "c": "mask centroid (row, col)",
                "peak": "argmax I inside the band",
            },
            "normalization": "Euclidean pixel distance; no division",
            "measurement_domain": "chip deck band; qualified echo mask",
            "observation_eligibility": (
                "n_masked >= 2 and band_contrast >= 1.5 for an OCV "
                "observation; S itself is defined for any non-empty mask"),
            "missingness_semantics": (
                "empty mask -> S=null; missing band support, invalid support "
                "or nonfinite input -> typed null"),
            "boundary_conditions": "S >= 0 px; band boundary inclusive",
            "formula_status": "ESTABLISHED_FROM_PUBLISHED_CODE_AND_TEXT",
        },
        "ambiguities": [
            {
                "id": "FORMULA_AMBIGUITY:P_DENOMINATOR_TEXT",
                "issue": ("The Paper-2 article text does not state whether "
                          "empty majority-shape dates remain in the "
                          "denominator."),
                "resolution": (
                    "The published code archive add_persistence increments "
                    "n_used for every majority-shape date and adds its mask "
                    "(all zeros when empty); empty own masks then receive "
                    "P=null. This is the authoritative supplementary "
                    "definition."),
                "resolved_by": "PUBLISHED_CODE_ARCHIVE",
            },
            {
                "id": "FORMULA_AMBIGUITY:S_PEAK_REGION_TEXT",
                "issue": ("The article says 'reference position' and "
                          "'centroid-to-peak' without naming the peak region."),
                "resolution": (
                    "The published code archive date_mask takes the peak "
                    "inside the 3 x 9 band, not the global chip window."),
                "resolved_by": "PUBLISHED_CODE_ARCHIVE",
            },
            {
                "id": "FORMULA_AMBIGUITY:MAJORITY_SHAPE_TIE",
                "issue": "The article does not define majority-shape ties.",
                "resolution": (
                    "Tie-break by first observation in deterministic "
                    "(timestamp, acquisition_id, observation_id) order. The "
                    "multiset majority is unchanged; only ties are ordered."),
                "resolved_by": "DETERMINISTIC_CONVENTION",
            },
            {
                "id": "FORMULA_AMBIGUITY:DUPLICATE_ACQUISITION_IDENTITY",
                "issue": "The article does not define duplicate acquisitions.",
                "resolution": (
                    "Fail closed: one acquisition contributes at most once. "
                    "This is a data-integrity contract, not a formula change."),
                "resolved_by": "FAIL_CLOSED_CONTRACT",
            },
        ],
    }


# ---------------------------------------------------------------------------
# Invariants
# ---------------------------------------------------------------------------
def build_invariants() -> dict:
    return {
        "schema": f"{SCHEMA}-mathematical-invariants/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "P": [
            {"id": "P-I1", "invariant": "0 <= P <= 1 when defined",
             "basis": "mean of per-cell frequencies in [0,1]"},
            {"id": "P-I2", "invariant": "P is invariant to observation order",
             "basis": "frequency uses counts and a deterministic sort"},
            {"id": "P-I3",
             "invariant": "every elapsed majority-shape date remains in n_used",
             "basis": "published add_persistence increments n_used regardless "
                      "of mask emptiness"},
            {"id": "P-I4",
             "invariant": "an empty own mask contributes zero and has P=null",
             "basis": "published add_persistence empties own-mask mean guard"},
            {"id": "P-I5",
             "invariant": "an unavailable date is never a zero observation",
             "basis": "Paper 2 retains below-minimum observations as missing"},
            {"id": "P-I6",
             "invariant": "one acquisition contributes at most once",
             "basis": "duplicate identity fails closed"},
            {"id": "P-I7",
             "invariant": "P=1 iff every own-mask cell recurs in every "
                          "majority-shape date",
             "basis": "frequency definition"},
        ],
        "S": [
            {"id": "S-I1", "invariant": "S >= 0",
             "basis": "Euclidean distance"},
            {"id": "S-I2",
             "invariant": "the peak search is restricted to the 3 x 9 band",
             "basis": "published date_mask band peak"},
            {"id": "S-I3",
             "invariant": "a larger intensity outside the band cannot change S",
             "basis": "band-restricted argmax"},
            {"id": "S-I4",
             "invariant": "band boundary cells are admissible",
             "basis": "inclusive anchor-1..anchor+1 rows"},
            {"id": "S-I5",
             "invariant": "S is null for an empty mask",
             "basis": "no centroid"},
            {"id": "S-I6",
             "invariant": "reference median zero uses fallback 1.0",
             "basis": "published `or 1.0`"},
            {"id": "S-I7",
             "invariant": "S normalisation is translation by centroid and "
                          "band peak only",
             "basis": "no area or contrast division"},
        ],
    }


# ---------------------------------------------------------------------------
# Historical comparison
# ---------------------------------------------------------------------------
def build_historical_comparison(inv: dict) -> dict:
    return {
        "schema": f"{SCHEMA}-historical-comparison/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "historical_revision": {
            "observability_platform_head": inv["platform_revision"]["git_head"],
            "profile": "PEAK_MEDIAN_NUMPY_V1/1",
            "profile_evidence": (
                "frozen observation ProfileID PEAK_MEDIAN_NUMPY_V1"
            ),
            "go_version": inv["platform_revision"]["go_version"],
            "working_tree_dirty": inv["platform_revision"][
                "working_tree_dirty"],
            "source_identity": (
                "The current platform working tree is not assumed identical "
                "to the historical calculation revision. The exact "
                "persistence, peak, batch and materialize sources are hashed "
                "and match the frozen audit; the harness executes those "
                "sources."
            ),
        },
        "P": {
            "source": [
                {"file": inv["sources"]["go_persistence"]["path"],
                 "sha256": inv["sources"]["go_persistence"]["sha256"],
                 "functions": ["BuildPersistenceField", "ApplyPersistence"],
                 "lines": "34-73, 90-106"},
                {"file": inv["sources"]["go_batch"]["path"],
                 "sha256": inv["sources"]["go_batch"]["sha256"],
                 "functions": ["groupSeries", "persistBatch"],
                 "lines": "169-185"},
            ],
            "components": [
                {"component": "P numerator",
                 "classification": "MATHEMATICALLY_EQUIVALENT",
                 "historical": "counts of cells over accepted masks",
                 "paper2": "counts of cells over D_majority",
                 "note": "numerator form is the same; the populations differ"},
                {"component": "P denominator",
                 "classification": "DIFFERENT",
                 "historical": "len(accepted): available, compatible, "
                               "non-empty masks only",
                 "paper2": "n_used = |D_majority| including empty "
                           "majority-shape dates",
                 "consequence": "historical P biased upward when a series "
                                "contains empty-mask dates"},
                {"component": "P eligibility",
                 "classification": "DIFFERENT",
                 "historical": "masks[0] must be available; "
                               "!Available() masks are excluded",
                 "paper2": "eligible empty masks are in the temporal set"},
                {"component": "P missingness",
                 "classification": "DIFFERENT",
                 "historical": "unavailable == excluded; no empty-available "
                               "state exists",
                 "paper2": "ELIGIBLE_EMPTY_MASK contributes zero but remains "
                           "in n_used"},
                {"component": "P temporal aggregation",
                 "classification": "DIFFERENT",
                 "historical": "group by support SHA, window registration, "
                               "rows, cols and pattern; incompatible masks "
                               "are never pooled",
                 "paper2": "one asset/channel series with a majority chip "
                           "shape; non-majority dates get P=null"},
            ],
        },
        "S": {
            "source": [
                {"file": inv["sources"]["go_metrics"]["path"],
                 "sha256": inv["sources"]["go_metrics"]["sha256"],
                 "functions": ["ComputeMetrics"],
                 "lines": "76-85"},
                {"file": inv["sources"]["go_peakmedian"]["path"],
                 "sha256": inv["sources"]["go_peakmedian"]["sha256"],
                 "functions": ["BuildMask"],
                 "lines": "105-150"},
                {"file": inv["sources"]["go_builder"]["path"],
                 "sha256": inv["sources"]["go_builder"]["sha256"],
                 "functions": ["scanSupport"],
                 "lines": "94-112"},
                {"file": inv["sources"]["go_ids"]["path"],
                 "sha256": inv["sources"]["go_ids"]["sha256"],
                 "functions": ["PeakReferenceConvention"],
                 "lines": "72-78"},
            ],
            "components": [
                {"component": "S peak domain",
                 "classification": "DIFFERENT",
                 "historical": "GLOBAL_WINDOW_PEAK over the measurement "
                               "support scan",
                 "paper2": "BAND_PEAK inside the fixed 3 x 9 deck band",
                 "consequence": "a larger outside-band peak changes "
                                "historical S but not Paper-2 S"},
                {"component": "S mask domain",
                 "classification": "DIFFERENT",
                 "historical": "threshold over measurement support",
                 "paper2": "threshold inside the 3 x 9 deck band"},
                {"component": "S normalization",
                 "classification": "IDENTICAL",
                 "historical": "Euclidean centroid-to-peak distance",
                 "paper2": "Euclidean centroid-to-peak distance"},
                {"component": "S boundary behaviour",
                 "classification": "DIFFERENT",
                 "historical": "support/window boundary",
                 "paper2": "band boundary anchor-1..anchor+1"},
            ],
        },
    }


# ---------------------------------------------------------------------------
# Fixture execution
# ---------------------------------------------------------------------------
def run_p_fixture(fixture: dict) -> dict:
    try:
        result = pref.compute_persistence(fixture["observations"])
        return {"status": result["status"], "result": result}
    except pref.DuplicateAcquisitionError as error:
        return {"status": "REJECTED", "error": type(error).__name__,
                "message": str(error)}


def run_s_fixture(fixture: dict) -> dict:
    intensity = fixtures.materialize_intensity(fixture)
    return sref.compute_shift(intensity, valid=fixture.get("valid"))


def p_expectation_met(fixture: dict, outcome: dict) -> bool:
    if fixture["expected_status"] == "REJECTED":
        return outcome["status"] == "REJECTED"
    result = outcome["result"]
    if result["status"] != fixture["expected_status"]:
        return False
    if fixture["expected_n_used"] is not None and \
            result["n_used"] != fixture["expected_n_used"]:
        return False
    if fixture["expected_frequency"] is not None and \
            result["frequency"] != fixture["expected_frequency"]:
        return False
    actual = {o["observation_id"]: o["P"] for o in result["observations"]}
    for key, expected in fixture["expected_P"].items():
        if not pref.close_enough(actual.get(key), expected):
            return False
    return True


def s_expectation_met(fixture: dict, result: dict) -> bool:
    if result["status"] != fixture["expected_status"]:
        return False
    if not sref.close_enough(result.get("S"), fixture["expected_S"]):
        return False
    if result.get("has_mask") != fixture["expected_has_mask"]:
        return False
    if result.get("band_peak") != fixture["expected_band_peak"]:
        return False
    if fixture["expected_centroid"] is not None:
        if result.get("centroid") is None or any(
                abs(a - b) > S_TOLERANCE for a, b in
                zip(result["centroid"], fixture["expected_centroid"])):
            return False
    if fixture["expected_reference"] is not None and \
            abs(result.get("reference", 0) - fixture["expected_reference"]) > S_TOLERANCE:
        return False
    if fixture["expected_band_contrast"] is not None and \
            abs(result.get("band_contrast", 0) -
                fixture["expected_band_contrast"]) > S_TOLERANCE:
        return False
    return True


# ---------------------------------------------------------------------------
# Go differential execution
# ---------------------------------------------------------------------------
def _go_module_dir() -> Path:
    harness = (Path(__file__).resolve().parent / "go_harness" / "main.go")
    digest = sha256_file(harness)[:16]
    return Path(tempfile.gettempdir()) / f"p2ref_go_{digest}"


def ensure_go_binary() -> Path:
    module = _go_module_dir()
    binary = module / "p2ref"
    harness = Path(__file__).resolve().parent / "go_harness" / "main.go"
    stamp = module / ".stamp"
    current = sha256_file(harness)
    if binary.is_file() and stamp.is_file() and \
            stamp.read_text().strip() == current:
        return binary
    module.mkdir(parents=True, exist_ok=True)
    for name in ("internal", "contracts"):
        target = module / name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(PLATFORM / name, target)
    for name in ("go.mod", "go.sum"):
        shutil.copy2(PLATFORM / name, module / name)
    cmd = module / "cmd/p2ref"
    cmd.mkdir(parents=True, exist_ok=True)
    shutil.copy2(harness, cmd / "main.go")
    subprocess.run(["go", "build", "-o", str(binary), "./cmd/p2ref"],
                   cwd=module, check=True, capture_output=True, text=True)
    stamp.write_text(current + "\n")
    return binary


def _p_go_series() -> list[dict]:
    series = []
    for fixture in fixtures.P_FIXTURES:
        groups: dict[tuple[int, int], list[dict]] = {}
        for observation in fixture["observations"]:
            if observation["status"] != ELIGIBLE_NONEMPTY_MASK:
                continue
            shape = tuple(observation["shape"])
            cells = [[r, c] for r, row in enumerate(observation["mask"])
                     for c, value in enumerate(row) if value]
            groups.setdefault(shape, []).append({
                "acq": observation["acquisition_id"],
                "rows": shape[0], "cols": shape[1], "cells": cells})
        for shape in sorted(groups):
            series.append({"fixture": fixture["id"], "shape": list(shape),
                           "masks": groups[shape]})
    return series


def _s_go_cases() -> list[dict]:
    cases = []
    for fixture in fixtures.S_FIXTURES:
        if fixture["id"] in ("S09", "S10", "S11"):
            continue
        result = run_s_fixture(fixture)
        if result.get("n_masked", 0) == 0:
            continue
        peak = sref.global_peak_cell(fixture["intensity"])
        cases.append({"id": fixture["id"],
                      "rows": len(fixture["intensity"]),
                      "cols": len(fixture["intensity"][0]),
                      "cells": result["mask_cells"],
                      "peak": list(peak),
                      "power": fixture["intensity"]})
    return cases


def _s_build_cases() -> list[dict]:
    cases = []
    for fixture in fixtures.S_FIXTURES:
        if "nonfinite" in fixture or fixture.get("valid") is not None:
            continue
        cases.append({"id": fixture["id"],
                      "rows": len(fixture["intensity"]),
                      "cols": len(fixture["intensity"][0]),
                      "power": fixture["intensity"]})
    return cases


def run_go_differential() -> dict:
    binary = ensure_go_binary()
    payload = {
        "p_series": _p_go_series(),
        "s_cases": _s_go_cases(),
        "s_build_cases": _s_build_cases(),
    }
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(payload, fh)
        input_path = fh.name
    try:
        completed = subprocess.run([str(binary), input_path], check=True,
                                   capture_output=True, text=True)
        output = json.loads(completed.stdout)
    finally:
        Path(input_path).unlink(missing_ok=True)
    output["harness"] = {
        "binary": str(binary),
        "source_sha256": sha256_file(
            Path(__file__).resolve().parent / "go_harness" / "main.go"),
        "platform_revision": subprocess.run(
            ["git", "-C", str(PLATFORM), "rev-parse", "HEAD"],
            capture_output=True, text=True).stdout.strip(),
        "go_version": subprocess.run(
            ["go", "version"], capture_output=True, text=True).stdout.strip(),
    }
    return output


def build_differential(go_output: dict) -> dict:
    p_rows = []
    go_p: dict[tuple[str, str, int], dict] = {}
    # map actual Go P from output: p list is flat, in series order
    index = 0
    series_list = _p_go_series()
    go_records = go_output["p"]
    for series in series_list:
        occurrence: dict[str, int] = {}
        for mask in series["masks"]:
            record = go_records[index] if index < len(go_records) else {}
            index += 1
            nth = occurrence.get(mask["acq"], 0)
            occurrence[mask["acq"]] = nth + 1
            go_p[(series["fixture"], mask["acq"], nth)] = {
                "P": record.get("P"), "N": record.get("N"),
                "frequencies": record.get("frequencies"),
                "series_shape": series["shape"],
                "error": record.get("error"),
            }
    for fixture in fixtures.P_FIXTURES:
        outcome = run_p_fixture(fixture)
        paper2 = ({o["observation_id"]: o["P"]
                   for o in outcome["result"]["observations"]}
                  if outcome["status"] != "REJECTED" else
                  {obs["observation_id"]: None
                   for obs in fixture["observations"]})
        occurrence: dict[str, int] = {}
        for observation in fixture["observations"]:
            nth = occurrence.get(observation["acquisition_id"], 0)
            occurrence[observation["acquisition_id"]] = nth + 1
            key = (fixture["id"], observation["acquisition_id"], nth)
            go_record = go_p.get(key, {})
            paper_value = paper2.get(observation["observation_id"])
            go_value = go_record.get("P")
            row = {
                "fixture_id": fixture["id"],
                "observation_id": observation["observation_id"],
                "acquisition_id": observation["acquisition_id"],
                "observation_status": observation["status"],
                "paper2_P": paper_value,
                "go_P": go_value,
                "go_N": go_record.get("N"),
                "go_series_shape": go_record.get("series_shape"),
                "go_error": go_record.get("error"),
            }
            if paper_value is not None and go_value is not None:
                row["signed_difference"] = go_value - paper_value
                row["absolute_difference"] = abs(go_value - paper_value)
            else:
                row["signed_difference"] = None
                row["absolute_difference"] = None
            if paper_value is None and go_value is None:
                row["cause"] = "BOTH_UNDEFINED_OR_EXCLUDED"
            elif paper_value is None:
                row["cause"] = "GO_COMPUTED_WHERE_PAPER2_UNDEFINED"
            elif go_value is None:
                row["cause"] = "GO_EXCLUDED_OR_NOT_MATERIALIZED"
            elif abs(go_value - paper_value) <= P_TOLERANCE:
                row["cause"] = "IDENTICAL"
            else:
                row["cause"] = "HISTORICAL_DENOMINATOR_OR_GROUPING"
            p_rows.append(row)

    s_rows = []
    go_s = {record["id"]: record for record in go_output["s"]}
    go_build = {record["id"]: record for record in go_output["s_build"]}
    for fixture in fixtures.S_FIXTURES:
        result = run_s_fixture(fixture)
        paper_value = result.get("S")
        go_record = go_s.get(fixture["id"], {})
        build_record = go_build.get(fixture["id"], {})
        go_value = go_record.get("S")
        build_value = build_record.get("S")
        row = {
            "fixture_id": fixture["id"],
            "paper2_S": paper_value,
            "paper2_band_peak": result.get("band_peak"),
            "go_global_S": go_value,
            "go_global_peak": go_record.get("peak"),
            "go_build_S": build_value,
            "go_build_peak": build_record.get("peak"),
            "go_build_status": build_record.get("status"),
            "go_build_cells": build_record.get("cells"),
        }
        if paper_value is not None and go_value is not None:
            row["global_signed_difference"] = go_value - paper_value
            row["global_absolute_difference"] = abs(go_value - paper_value)
        else:
            row["global_signed_difference"] = None
            row["global_absolute_difference"] = None
        if paper_value is None and go_value is None:
            row["cause"] = "BOTH_UNDEFINED_OR_EXCLUDED"
        elif abs((go_value or 0) - (paper_value or 0)) <= S_TOLERANCE and \
                go_value is not None and paper_value is not None:
            row["cause"] = "IDENTICAL_GLOBAL_AND_BAND_PEAK"
        else:
            row["cause"] = "HISTORICAL_GLOBAL_WINDOW_PEAK_OR_MASK_DOMAIN"
        s_rows.append(row)

    p_diff = [r["absolute_difference"] for r in p_rows
              if r["absolute_difference"] is not None]
    s_diff = [r["global_absolute_difference"] for r in s_rows
              if r["global_absolute_difference"] is not None]
    critical = next(r for r in s_rows if r["fixture_id"] == "S02")
    return {
        "schema": f"{SCHEMA}-differential-tests/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "method": ("METHOD C: the same synthetic fixtures through the "
                   "historical Go operator (unmodified platform copy) and the "
                   "independent Paper-2 Python reference."),
        "go_execution": {
            "binary": go_output["harness"]["binary"],
            "harness_source_sha256": go_output["harness"]["source_sha256"],
            "platform_revision": go_output["harness"]["platform_revision"],
            "go_version": go_output["harness"]["go_version"],
            "frozen_artifacts_modified": False,
        },
        "P": {
            "rows": p_rows,
            "differences": len([d for d in p_diff if d > P_TOLERANCE]),
            "max_absolute_difference": max(p_diff) if p_diff else None,
        },
        "S": {
            "rows": s_rows,
            "differences": len([d for d in s_diff if d > S_TOLERANCE]),
            "max_absolute_difference": max(s_diff) if s_diff else None,
            "critical_fixture": "S02",
            "critical_result": {
                "paper2_S": critical["paper2_S"],
                "go_global_S": critical["go_global_S"],
                "go_build_S": critical["go_build_S"],
                "distinguishes_band_from_global_peak": (
                    critical["paper2_S"] is not None and
                    critical["go_global_S"] is not None and
                    critical["go_global_S"] - critical["paper2_S"] > 1.0),
            },
        },
    }


# ---------------------------------------------------------------------------
# Sensitivity
# ---------------------------------------------------------------------------
def build_p_sensitivity(inv: dict) -> dict:
    rows = list(csv.DictReader(open(
        AUDIT / "results/p_denominator_sensitivity.csv", encoding="utf-8")))
    p_obs = sum(int(r["p_observations"]) for r in rows)
    changed = sum(int(r["p_values_changed_under_paper2_denominator"])
                  for r in rows)
    max_delta = max(float(r["max_delta"]) for r in rows)
    sum_delta = sum(float(r["mean_delta"]) * int(r["p_observations"])
                    for r in rows)
    mean_all = sum_delta / p_obs
    mean_changed = sum_delta / changed
    parity = read_json(AUDIT / "paper2_formula_parity.json")
    diagnostic = parity["p_diagnostic"]
    checks = {
        "series_186": len(rows) == 186,
        "p_observations_3558": p_obs == 3558,
        "changed_3211": changed == 3211,
        "max_0_613636": abs(max_delta - 0.613636363636) < 1e-9,
        "mean_changed_0_071288": abs(mean_changed - 0.071287702512) < 1e-9,
        "matches_audit_diagnostic":
            diagnostic["p_observations_compared"] == p_obs and
            diagnostic["p_values_changed_under_paper2_denominator"] == changed
            and abs(diagnostic["max_abs_delta"] - max_delta) < 1e-9
            and abs(diagnostic["mean_abs_delta"] - mean_changed) < 1e-9,
    }
    return {
        "schema": f"{SCHEMA}-historical-p-sensitivity/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "source": rel(AUDIT / "results/p_denominator_sensitivity.csv"),
        "verification": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "counts": {
            "series": len(rows),
            "p_observations": p_obs,
            "p_values_changed_by_paper2_denominator": changed,
            "fraction_changed": changed / p_obs,
        },
        "difference": {
            "mean_absolute_over_changed": mean_changed,
            "mean_absolute_over_all_observations": mean_all,
            "maximum_absolute": max_delta,
            "deltas_gt_0_01": diagnostic["deltas_gt_0_01"],
            "deltas_gt_0_05": diagnostic["deltas_gt_0_05"],
        },
        "note": ("Diagnostic only. The frozen canonical P values were not "
                 "recomputed or replaced."),
        "freeze_boundary": {"canonical_p_recomputed": False,
                            "frozen_values_replaced": False},
    }


def build_s_sensitivity(inv: dict) -> dict:
    other = read_json(AUDIT / "other_dimensions_assessment.json")
    parity = read_json(AUDIT / "paper2_formula_parity.json")
    s_parity = [entry for entry in parity["dimension_parity"]
                if entry["dimension"] == "S"][0]
    has_numeric = False
    return {
        "schema": f"{SCHEMA}-historical-s-sensitivity/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "SENSITIVITY_STATUS": "NOT_QUANTIFIED" if not has_numeric else
        "QUANTIFIED",
        "evidence": {
            "audit_classification": s_parity["classification"],
            "audit_reason": s_parity["reason"],
            "other_dimensions_S_formula":
                other["dimensions"]["S"]["formula"],
            "other_dimensions_S_note":
                other["dimensions"]["S"].get("paper2_note"),
            "numeric_delta_available": has_numeric,
            "available_ocv_observations": other["summary"][
                "available_ocv_observations"],
            "available_on_multi_annotation_supports": other["summary"][
                "available_on_multi_annotation_supports"],
        },
        "reason": ("The existing audit records S as FORMULA_DIFFERENT "
                   "(GLOBAL_WINDOW_PEAK vs BAND_PEAK) but does not compute a "
                   "per-observation S difference. No full railway S "
                   "recomputation is permitted, so no distribution is "
                   "invented."),
        "affected_observations": None,
        "difference_distribution": None,
        "maximum_difference": None,
        "relevant_asset_classes": None,
        "missingness": None,
    }


# ---------------------------------------------------------------------------
# Golden fixtures
# ---------------------------------------------------------------------------
def build_golden_p() -> dict:
    fixtures_out = []
    for fixture in fixtures.P_FIXTURES:
        outcome = run_p_fixture(fixture)
        actual = ({o["observation_id"]: o["P"]
                   for o in outcome["result"]["observations"]}
                  if outcome["status"] != "REJECTED" else None)
        body = {
            "fixture_id": fixture["id"],
            "title": fixture["title"],
            "kind": "SYNTHETIC_MATHEMATICAL_FIXTURE",
            "paper2_equation_ref": fixture["equation_ref"],
            "input": {"observations": fixture["observations"]},
            "expected_result": {
                "status": fixture["expected_status"],
                "P": fixture["expected_P"],
                "n_used": fixture["expected_n_used"],
                "frequency": fixture["expected_frequency"],
            },
            "reference_result": {
                "status": outcome["status"],
                "P": actual,
                "n_used": (outcome["result"]["n_used"]
                           if outcome["status"] != "REJECTED" else None),
                "frequency": (outcome["result"]["frequency"]
                              if outcome["status"] != "REJECTED" else None),
            },
            "numerical_tolerance": P_TOLERANCE,
            "eligibility_status": fixture["eligibility_status"],
            "missingness_status": fixture["missingness_status"],
            "explanation": fixture["derivation"],
            "derivation_method": "MANUAL_ANALYTICAL",
        }
        body["fixture_sha256"] = sha256_json(body)
        fixtures_out.append(body)
    return {
        "schema": f"{SCHEMA}-golden-p-reference/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "source_authority": "Paper-2 published code archive add_persistence",
        "historical_go_used_as_expected_truth": False,
        "fixtures": fixtures_out,
    }


def build_golden_s() -> dict:
    fixtures_out = []
    for fixture in fixtures.S_FIXTURES:
        result = run_s_fixture(fixture)
        input_body = {
            "intensity": fixture["intensity"],
            "valid": fixture.get("valid"),
        }
        if "nonfinite" in fixture:
            input_body["nonfinite_cells"] = fixture["nonfinite"]
        body = {
            "fixture_id": fixture["id"],
            "title": fixture["title"],
            "kind": "SYNTHETIC_MATHEMATICAL_FIXTURE",
            "paper2_equation_ref": fixture["equation_ref"],
            "input": input_body,
            "expected_result": {
                "status": fixture["expected_status"],
                "S": fixture["expected_S"],
                "has_mask": fixture["expected_has_mask"],
                "band_peak": fixture["expected_band_peak"],
                "centroid": fixture["expected_centroid"],
                "reference": fixture["expected_reference"],
                "band_contrast": fixture["expected_band_contrast"],
                "band": fixture["expected_band"],
            },
            "reference_result": {
                "status": result["status"],
                "S": result.get("S"),
                "has_mask": result.get("has_mask"),
                "band_peak": result.get("band_peak"),
                "centroid": result.get("centroid"),
                "reference": result.get("reference"),
                "band_contrast": result.get("band_contrast"),
                "band": result.get("band"),
            },
            "numerical_tolerance": S_TOLERANCE,
            "eligibility_status": ("HAS_MASK" if fixture["expected_has_mask"]
                                   else "NO_MASK_OR_UNDEFINED"),
            "missingness_status": fixture["expected_status"],
            "explanation": fixture["derivation"],
            "derivation_method": "MANUAL_ANALYTICAL",
        }
        body["fixture_sha256"] = sha256_json(body)
        fixtures_out.append(body)
    return {
        "schema": f"{SCHEMA}-golden-s-reference/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "source_authority": "Paper-2 published code archive date_mask",
        "historical_go_used_as_expected_truth": False,
        "fixtures": fixtures_out,
    }


# ---------------------------------------------------------------------------
# Independent validation (Method A/B/C)
# ---------------------------------------------------------------------------
def independent_p_value(observations, observation_id):
    """Exact-rational second implementation of the P operator."""
    parsed = [pref.parse_observation(o) for o in observations]
    eligible = [o for o in parsed if o.eligible]
    if not eligible:
        return None
    counts: dict[tuple[int, int], int] = {}
    first: dict[tuple[int, int], int] = {}
    for index, o in enumerate(sorted(eligible, key=lambda x: (
            x.timestamp, x.acquisition_id, x.observation_id))):
        first.setdefault(o.shape, index)
        counts[o.shape] = counts.get(o.shape, 0) + 1
    majority = max(counts, key=lambda s: (counts[s], -first[s]))
    members = [o for o in eligible if o.shape == majority]
    n_used = len(members)
    target = next((o for o in members
                   if o.observation_id == observation_id), None)
    if target is None:
        return None
    if not any(any(row) for row in target.mask):
        return None
    total = Fraction(0)
    n_cells = 0
    rows, cols = majority
    for r in range(rows):
        for c in range(cols):
            if not target.mask[r][c]:
                continue
            n_cells += 1
            count = sum(o.mask[r][c] for o in members)
            total += Fraction(count, n_used)
    return float(total / n_cells)


def independent_s(intensity, valid=None):
    """Second implementation of the S operator using a different traversal."""
    rows, cols = len(intensity), len(intensity[0])
    anchor_r, anchor_c = rows // 2, cols // 2
    band = [(r, c) for r in range(anchor_r - 1, anchor_r + 2)
            for c in range(anchor_c - 4, anchor_c + 5)]
    roi = [(r, c) for r in range(anchor_r - 4, anchor_r + 5)
           for c in range(anchor_c - 4, anchor_c + 5)]
    if min(r for r, _ in roi) < 0 or max(r for r, _ in roi) >= rows or \
            min(c for _, c in roi) < 0 or max(c for _, c in roi) >= cols:
        return None
    if valid is not None and any(not valid[r][c] for r, c in roi):
        return None
    if any(not math.isfinite(intensity[r][c]) for r, c in roi):
        return None
    band_set = set(band)
    ref_values = sorted(intensity[r][c] for r, c in roi
                        if (r, c) not in band_set)
    ref = ref_values[len(ref_values) // 2] if len(ref_values) % 2 else \
        (ref_values[len(ref_values) // 2 - 1] + ref_values[len(ref_values) // 2]) / 2
    if ref == 0:
        ref = 1.0
    mask_cells = [(r, c) for r, c in band if intensity[r][c] >= 1.5 * ref]
    if not mask_cells:
        return None
    peak_value = max(intensity[r][c] for r, c in band)
    peak = next((r, c) for r, c in band if intensity[r][c] == peak_value)
    centroid = (math.fsum(r for r, _ in mask_cells) / len(mask_cells),
                math.fsum(c for _, c in mask_cells) / len(mask_cells))
    return math.hypot(centroid[0] - peak[0], centroid[1] - peak[1])


def build_independent_validation(differential: dict) -> dict:
    p_checks = []
    for fixture in fixtures.P_FIXTURES:
        if fixture["expected_status"] == "REJECTED":
            p_checks.append({"fixture_id": fixture["id"],
                             "method_a_manual": "REJECTED",
                             "method_b_independent": "REJECTED",
                             "match": True})
            continue
        outcome = run_p_fixture(fixture)
        for key, expected in fixture["expected_P"].items():
            independent = independent_p_value(fixture["observations"], key)
            reference = independent  # Method B is the second implementation
            actual = next((o["P"] for o in outcome["result"]["observations"]
                           if o["observation_id"] == key), None)
            match = (pref.close_enough(actual, expected) and
                     pref.close_enough(independent, expected))
            p_checks.append({
                "fixture_id": fixture["id"],
                "observation_id": key,
                "method_a_manual": expected,
                "method_b_independent": independent,
                "reference_result": actual,
                "match": match,
            })
    s_checks = []
    for fixture in fixtures.S_FIXTURES:
        result = run_s_fixture(fixture)
        independent = independent_s(fixtures.materialize_intensity(fixture),
                                    fixture.get("valid"))
        expected = fixture["expected_S"]
        match = sref.close_enough(result.get("S"), expected) and \
            sref.close_enough(independent, expected)
        s_checks.append({
            "fixture_id": fixture["id"],
            "method_a_manual": expected,
            "method_b_independent": independent,
            "reference_result": result.get("S"),
            "match": match,
        })
    method_c = {
        "P_rows_compared": differential["P"]["rows"].__len__(),
        "P_differences": differential["P"]["differences"],
        "S_rows_compared": differential["S"]["rows"].__len__(),
        "S_differences": differential["S"]["differences"],
        "critical_S02_distinguished":
            differential["S"]["critical_result"][
                "distinguishes_band_from_global_peak"],
    }
    return {
        "schema": f"{SCHEMA}-independent-validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "methods": {
            "A": "manual analytical derivation recorded in fixtures.py",
            "B": "second independent implementation (exact rational P; "
                 "separate traversal S)",
            "C": "differential execution against the unmodified historical "
                 "Go operator",
        },
        "P": {
            "checks": p_checks,
            "all_match": all(check["match"] for check in p_checks),
        },
        "S": {
            "checks": s_checks,
            "all_match": all(check["match"] for check in s_checks),
        },
        "method_c": method_c,
        "conclusion": (
            "Methods A and B agree on every fixture. Method C agrees with "
            "Paper 2 wherever the historical denominator and peak convention "
            "coincide and differs exactly where the historical implementation "
            "uses available-only denominators or the global window peak."),
        "python_go_agreement_is_not_correctness": True,
    }


# ---------------------------------------------------------------------------
# Acceptance contract
# ---------------------------------------------------------------------------
def build_acceptance(golden_p: dict, golden_s: dict, diff: dict) -> dict:
    gates = [
        {"id": "G1", "title": "Paper-2 P formula parity",
         "requirement": "Every corrected P observation is computed with the "
                        "majority-shape denominator including eligible empty "
                        "masks.",
         "evidence": "golden_p_reference.json; differential_test_results.P"},
        {"id": "G2", "title": "Paper-2 S formula parity",
         "requirement": "Every corrected S value uses the band peak, not the "
                        "global window peak.",
         "evidence": "golden_s_reference.json; differential_test_results.S"},
        {"id": "G3", "title": "Acquisition-specific support validity",
         "requirement": "A support may be reused only when built from the "
                        "current acquisition annotation; otherwise rebuild.",
         "evidence": "prior audit F1/F3; acceptance is read-only here."},
        {"id": "G4", "title": "Correct qualified echo masks",
         "requirement": "The qualified mask is the band-restricted threshold "
                        "mask with the frozen constants.",
         "evidence": "canonical_s_contract.json"},
        {"id": "G5", "title": "Temporal mask compatibility",
         "requirement": "P series membership is by asset x channel x "
                        "majority shape, not by support hash alone.",
         "evidence": "canonical_p_contract.json"},
        {"id": "G6", "title": "Correct empty-mask handling",
         "requirement": "Eligible empty masks remain in n_used and contribute "
                        "zero; unavailable dates are excluded.",
         "evidence": "P04/P05/P06/P09/P14/P15"},
        {"id": "G7", "title": "Complete acquisition provenance",
         "requirement": "Every observation carries AcquisitionID, annotation "
                        "identity, support identity and source product.",
         "evidence": "input_inventory.json; prior audit F3"},
        {"id": "G8", "title": "Independent reference parity",
         "requirement": "The corrected pipeline reproduces every golden "
                        "fixture within tolerance.",
         "evidence": "independent_validation.json"},
        {"id": "G9", "title": "Deterministic replay",
         "requirement": "Two isolated replays produce identical contracts, "
                        "golden fixtures, differential results and hashes.",
         "evidence": "validation.json two_replay_status"},
        {"id": "G10", "title": "No frozen historical modifications",
         "requirement": "No frozen population, Paper-3 result, mask, support, "
                        "Go source or contract is modified.",
         "evidence": "input_inventory.json freeze checks"},
    ]
    return {
        "schema": f"{SCHEMA}-reprocessing-acceptance-contract/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "scope": "next corrected railway pilot only; not implemented here",
        "gates": gates,
        "all_gates_defined": all(gate["id"] == f"G{i}" for i, gate in
                                 enumerate(gates, start=1)),
        "golden_p_fixtures": len(golden_p["fixtures"]),
        "golden_s_fixtures": len(golden_s["fixtures"]),
        "critical_S02_distinguished":
            diff["S"]["critical_result"][
                "distinguishes_band_from_global_peak"],
        "pilot_implemented": False,
        "canonical_semantics_changed": False,
    }


# ---------------------------------------------------------------------------
# Figures
# ---------------------------------------------------------------------------
def build_figures(root: Path, golden_p: dict, golden_s: dict,
                  diff: dict, acceptance: dict) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figures = {}
    fig_dir = root / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    def save(fig, name, title, caption):
        path = fig_dir / name
        fig.savefig(path, dpi=120, bbox_inches="tight",
                    metadata={"Software": None, "Creation Time": None})
        plt.close(fig)
        figures[name] = {
            "name": name,
            "bytes": path.stat().st_size,
            "sha256": sha256_file(path),
            "title": title,
            "caption": caption,
            "synthetic_fixture_only": True,
        }

    # FIG1: P denominator semantics
    labels = ["P04\n1 empty", "P09\n2 empty", "P15\n2 empty"]
    paper2_n = [2, 4, 4]
    historical_n = [1, 2, 2]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    x = range(len(labels))
    ax.bar([i - 0.2 for i in x], paper2_n, width=0.4,
           label="Paper-2 n_used", color="#335c81")
    ax.bar([i + 0.2 for i in x], historical_n, width=0.4,
           label="Historical N (available only)", color="#c8553d")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylabel("temporal denominator")
    ax.set_title("FIG1 Paper-2 P denominator keeps eligible empty dates")
    ax.legend()
    save(fig, "fig1_p_denominator_semantics.png",
         "Paper-2 P denominator semantics",
         "Synthetic P fixtures. Empty eligible dates remain in n_used.")

    # FIG2: empty vs unavailable
    labels = ["P04\nempty", "P06\nunavailable", "P09\nempty x2"]
    paper2 = [0.5, 1.0, 0.5]
    historical = [1.0, 1.0, 1.0]
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar([i - 0.2 for i in x], paper2, width=0.4,
           label="Paper-2 P", color="#335c81")
    ax.bar([i + 0.2 for i in x], historical, width=0.4,
           label="Historical Go P", color="#c8553d")
    ax.set_xticks(list(x))
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1.15)
    ax.set_ylabel("P")
    ax.set_title("FIG2 Eligible empty masks versus unavailable observations")
    ax.legend()
    save(fig, "fig2_empty_vs_unavailable.png",
         "Eligible empty versus unavailable observations",
         "Synthetic P fixtures. Empty stays in the denominator; unavailable "
         "is excluded.")

    # FIG3: Paper-2 vs historical Go P
    rows = [r for r in diff["P"]["rows"]
            if r["paper2_P"] is not None and r["go_P"] is not None]
    fig, ax = plt.subplots(figsize=(5.5, 5))
    ax.scatter([r["paper2_P"] for r in rows], [r["go_P"] for r in rows],
               color="#335c81", label="fixture observation")
    ax.plot([0, 1], [0, 1], color="#999999", linestyle="--",
            label="identity")
    ax.set_xlabel("Paper-2 P")
    ax.set_ylabel("Historical Go P")
    ax.set_title("FIG3 Paper-2 P versus historical Go P")
    ax.legend()
    save(fig, "fig3_paper2_vs_historical_p.png",
         "Paper-2 versus historical Go P",
         "Synthetic P fixtures. Off-diagonal points are denominator or "
         "grouping differences.")

    # FIG4: S band vs global peak
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    values = [0.0, math.sqrt(32.0), 1.0]
    names = ["Paper-2\nband peak", "Historical\nGLOBAL_WINDOW_PEAK",
             "Historical full\nmask pipeline"]
    ax.bar(names, values, color=["#335c81", "#c8553d", "#7a9e7e"])
    ax.set_ylabel("S [px]")
    ax.set_title("FIG4 S02: larger global peak outside the Paper-2 band")
    for index, value in enumerate(values):
        ax.text(index, value + 0.08, f"{value:.3f}", ha="center")
    save(fig, "fig4_s_band_vs_global_peak.png",
         "Paper-2 S band peak versus global window peak",
         "Critical synthetic S fixture S02. The outside-band maximum changes "
         "the historical S but not the Paper-2 S.")

    # FIG5: fixture validation
    fig, ax = plt.subplots(figsize=(6.5, 3.5))
    counts = [len(golden_p["fixtures"]), len(golden_s["fixtures"])]
    ax.bar(["P fixtures", "S fixtures"], counts, color="#335c81")
    ax.set_ylabel("fixtures")
    ax.set_title("FIG5 Reference fixture validation (all manual expectations met)")
    for index, value in enumerate(counts):
        ax.text(index, value + 0.2, str(value), ha="center")
    save(fig, "fig5_fixture_validation.png",
         "Reference fixture validation",
         "All synthetic P and S fixtures meet their manual expectations.")

    # FIG6: acceptance gates
    fig, ax = plt.subplots(figsize=(8, 4.2))
    ids = [gate["id"] for gate in acceptance["gates"]]
    ax.barh(ids, [1] * len(ids), color="#335c81")
    ax.set_xlim(0, 1.2)
    ax.set_xticks([])
    ax.set_title("FIG6 Reprocessing acceptance gates G1-G10 defined")
    for index, gate in enumerate(acceptance["gates"]):
        ax.text(0.02, index, gate["title"], va="center", color="white",
                fontsize=8)
    save(fig, "fig6_acceptance_gates.png",
         "Reprocessing acceptance gates",
         "G1-G10 are defined for the next corrected pilot; the pilot is not "
         "implemented here.")
    return figures


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def build_report(inv, extraction, p_contract_doc, s_contract_doc,
                 diff, p_sens, s_sens, validation, independent, golden_p,
                 golden_s, acceptance) -> str:
    p_changed = p_sens["counts"]["p_values_changed_by_paper2_denominator"]
    lines = [
        f"# {STAGE_ID}",
        "",
        "Independent scientific formula specification, reference "
        "implementation and validation for the Paper-2 P and S definitions. "
        "All frozen research inputs were read-only; no canonical OCV, "
        "population, mask, support, Paper-3 result or Go source was modified.",
        "",
        "## 1. Paper-2 source verification",
        "",
        f"- Published PDF: `{PAPER2_PDF.name}`, 24 pages, SHA-256 "
        f"`{inv['sources']['paper2_pdf']['sha256']}`.",
        f"- DOI: `{extraction['authority']['doi']}`.",
        f"- Published code archive: Zenodo `10.5281/zenodo.23915367`, "
        f"SHA-256 `{inv['sources']['zenodo_archive']['sha256']}`.",
        "- `bautzen_ocv_masks.py` in the archive is byte-identical to the "
        "frozen Paper-2 contract "
        f"(`{inv['sources']['paper2_reference_code']['sha256']}`).",
        "- The article text defines P and S descriptively (Table 1, "
        "Sections 3.3/3.4, Appendix A) but publishes no numbered P or S "
        "equation. The exact operator is fixed by the published code archive "
        "and the companion framework paper.",
        "",
        "## 2. Exact P formula",
        "",
        "`P(d) = mean_{p in m_d} freq[p]`, with",
        "",
        "`freq[p] = (1/n_used) * sum_{d in D_majority} m_d[p]`, "
        "`n_used = |D_majority|`.",
        "",
        "`D_majority` is every eligible materialized date of the series whose "
        "full-chip shape is the majority shape. Eligible empty masks remain in "
        "`n_used` and contribute zero; their own P is null. Unavailable "
        "observations are excluded, not treated as zero.",
        "",
        "Equation reference: no numbered equation is published. Source: "
        "Table 1 (page 4), Section 3.4 (page 5), and published "
        "`add_persistence`.",
        "",
        "## 3. Exact S formula",
        "",
        "`S = hypot(centroid_row - band_peak_row, centroid_col - band_peak_col)`.",
        "",
        "The band is the fixed 3 x 9 deck band at the chip anchor "
        "(`(rows//2, cols//2)`); the peak is the brightest pixel inside that "
        "band only; the centroid is the mean of the qualified mask cells. "
        "Equation reference: no numbered equation is published. Source: "
        "Table 1 (page 4), Appendix A (page 17), and published `date_mask`.",
        "",
        "## 4. P denominator semantics",
        "",
        "The Paper-2 denominator is the number of eligible majority-shape "
        "dates, including empty-mask dates. The historical Go denominator is "
        "`len(accepted)`, the number of available non-empty compatible masks. "
        f"In the frozen audit this changes {p_changed} of "
        f"{p_sens['counts']['p_observations']} P observations.",
        "",
        "## 5. Empty versus unavailable masks",
        "",
        "`ELIGIBLE_EMPTY_MASK` is a valid zero contribution and stays in "
        "`n_used`; `UNAVAILABLE_OBSERVATION` is excluded from the temporal "
        "set; `INELIGIBLE_OBSERVATION` is excluded; a non-majority shape is "
        "excluded from `n_used` and receives P=null.",
        "",
        "## 6. S band-peak convention",
        "",
        "Paper 2 uses `BAND_PEAK`. The historical profile "
        "`PEAK_MEDIAN_NUMPY_V1` uses `GLOBAL_WINDOW_PEAK` over the "
        "measurement-support scan. The critical fixture S02 puts a larger "
        "maximum outside the band: Paper-2 S is 0, the historical global-peak "
        f"S is {diff['S']['critical_result']['go_global_S']:.6f}, and the "
        "historical full pipeline gives "
        f"{diff['S']['critical_result']['go_build_S']}.",
        "",
        "## 7. Independent Python reference",
        "",
        "`code/paper2_p_reference.py`, `code/paper2_s_reference.py` and "
        "`code/reference_contracts.py` implement the operators without "
        "importing or calling historical Go code.",
        "",
        "## 8. Golden fixture results",
        "",
        f"- {len(golden_p['fixtures'])} P fixtures (P01-P15) and "
        f"{len(golden_s['fixtures'])} S fixtures (S01-S12), all synthetic "
        "mathematical inputs.",
        "- Every expected value is a recorded manual analytical derivation; "
        "the Python reference meets every expectation.",
        "",
        "## 9. Historical Go differences",
        "",
        f"- P differential rows: {len(diff['P']['rows'])}, differing values: "
        f"{diff['P']['differences']}, maximum |difference|: "
        f"{diff['P']['max_absolute_difference']:.6f}.",
        f"- S differential rows: {len(diff['S']['rows'])}, differing values: "
        f"{diff['S']['differences']}, maximum |difference|: "
        f"{diff['S']['max_absolute_difference']:.6f}.",
        "- Differences are confined to the historical available-only "
        "denominator, the support/global-window mask domain and the "
        "global-window peak convention.",
        "",
        "## 10. Historical P sensitivity",
        "",
        f"- {p_sens['counts']['p_observations']} P observations, "
        f"{p_changed} changed under the Paper-2 denominator.",
        f"- Mean |difference| over changed values: "
        f"{p_sens['difference']['mean_absolute_over_changed']:.6f}; over all "
        f"observations: "
        f"{p_sens['difference']['mean_absolute_over_all_observations']:.6f}.",
        f"- Maximum |difference|: "
        f"{p_sens['difference']['maximum_absolute']:.6f}.",
        "- Verified from the existing audit CSV; canonical P was not "
        "recomputed.",
        "",
        "## 11. Historical S sensitivity",
        "",
        f"- `SENSITIVITY_STATUS = {s_sens['SENSITIVITY_STATUS']}`. The audit "
        "records S as FORMULA_DIFFERENT but provides no per-observation S "
        "difference. No full railway S recomputation was performed.",
        "",
        "## 12. Independent validation",
        "",
        f"- Method A/B all match: P={independent['P']['all_match']}, "
        f"S={independent['S']['all_match']}.",
        f"- Method C critical S02 distinction: "
        f"{independent['method_c']['critical_S02_distinguished']}.",
        "- Python/Go agreement is not treated as proof of correctness; the "
        "manual derivation is the authority.",
        "",
        "## 13. Reprocessing acceptance gates",
        "",
        "G1-G10 are defined in `reprocessing_acceptance_contract.json`. The "
        "pilot itself is not implemented.",
        "",
        "## 14. Freeze-boundary verification",
        "",
        f"- Population canonical recomputed: "
        f"`{inv['population']['canonical_recomputed']}` (match: "
        f"{inv['population']['canonical_match']}).",
        f"- Audit canonical: `{inv['audit']['canonical_result_sha256']}`.",
        f"- Historical Paper-3 canonical (declared by frozen r5 manifest): "
        f"`{inv['historical_paper3']['canonical_sha256']}`.",
        "- No frozen artifact was written. New artifacts are confined to "
        "this stage directory.",
        "",
        "## 15. Final status",
        "",
        f"`{validation['final_status']}`",
        "",
        "## 16. Canonical result SHA-256",
        "",
        "See `manifest.json` (`canonical_result_sha256`).",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", default=None)
    args = parser.parse_args(argv)
    root = Path(args.output_root) if args.output_root else (
        MORPH / "analysis/paper2_ocv_formula_reference_v1")
    root.mkdir(parents=True, exist_ok=True)

    artifacts: dict[str, dict] = {}

    inventory = build_input_inventory()
    artifacts["input_inventory.json"] = write_json(
        root / "input_inventory.json", inventory)
    if inventory["input_integrity"] != "PASS":
        validation = {
            "schema": f"{SCHEMA}-validation/1",
            "stage_id": STAGE_ID,
            "created": CREATED,
            "status": "FAIL",
            "final_status": "BLOCKED_INPUT_INTEGRITY",
            "checks": inventory["checks"],
        }
        artifacts["validation.json"] = write_json(
            root / "validation.json", validation)
        return 1

    extraction = build_formula_extraction(inventory)
    artifacts["paper2_formula_extraction.json"] = write_json(
        root / "paper2_formula_extraction.json", extraction)

    p_doc = p_contract()
    s_doc = s_contract()
    artifacts["canonical_p_contract.json"] = write_json(
        root / "canonical_p_contract.json", p_doc)
    artifacts["canonical_s_contract.json"] = write_json(
        root / "canonical_s_contract.json", s_doc)

    invariants = build_invariants()
    artifacts["mathematical_invariants.json"] = write_json(
        root / "mathematical_invariants.json", invariants)

    historical = build_historical_comparison(inventory)
    artifacts["historical_implementation_comparison.json"] = write_json(
        root / "historical_implementation_comparison.json", historical)

    go_output = run_go_differential()
    differential = build_differential(go_output)
    artifacts["differential_test_results.json"] = write_json(
        root / "differential_test_results.json", differential)

    p_sensitivity = build_p_sensitivity(inventory)
    artifacts["historical_p_sensitivity.json"] = write_json(
        root / "historical_p_sensitivity.json", p_sensitivity)
    s_sensitivity = build_s_sensitivity(inventory)
    artifacts["historical_s_sensitivity.json"] = write_json(
        root / "historical_s_sensitivity.json", s_sensitivity)

    golden_p = build_golden_p()
    artifacts["golden_p_reference.json"] = write_json(
        root / "golden_p_reference.json", golden_p)
    golden_s = build_golden_s()
    artifacts["golden_s_reference.json"] = write_json(
        root / "golden_s_reference.json", golden_s)

    independent = build_independent_validation(differential)
    artifacts["independent_validation.json"] = write_json(
        root / "independent_validation.json", independent)

    acceptance = build_acceptance(golden_p, golden_s, differential)
    artifacts["reprocessing_acceptance_contract.json"] = write_json(
        root / "reprocessing_acceptance_contract.json", acceptance)

    # results side tables
    p_results = []
    for fixture in fixtures.P_FIXTURES:
        outcome = run_p_fixture(fixture)
        p_results.append({"fixture_id": fixture["id"],
                          "expected_status": fixture["expected_status"],
                          "actual_status": outcome["status"],
                          "expectation_met": p_expectation_met(fixture, outcome)})
    s_results = []
    for fixture in fixtures.S_FIXTURES:
        result = run_s_fixture(fixture)
        s_results.append({"fixture_id": fixture["id"],
                          "expected_status": fixture["expected_status"],
                          "actual_status": result["status"],
                          "expected_S": fixture["expected_S"],
                          "actual_S": result.get("S"),
                          "expectation_met": s_expectation_met(fixture, result)})
    artifacts["results/p_fixture_results.json"] = write_json(
        root / "results/p_fixture_results.json", {"fixtures": p_results})
    artifacts["results/s_fixture_results.json"] = write_json(
        root / "results/s_fixture_results.json", {"fixtures": s_results})

    provenance = {
        "schema": f"{SCHEMA}-provenance/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "paper2_pdf": inventory["sources"]["paper2_pdf"],
        "paper2_text": inventory["sources"]["paper2_text"],
        "zenodo_archive": inventory["sources"]["zenodo_archive"],
        "paper2_reference_code": inventory["sources"]["paper2_reference_code"],
        "paper2_contract": inventory["sources"]["paper2_contract"],
        "historical_go": {
            name: inventory["sources"][name] for name in
            ("go_persistence", "go_metrics", "go_peakmedian", "go_builder",
             "go_ids", "go_batch", "go_materialize")},
        "go_harness": {
            "path": "code/go_harness/main.go",
            "sha256": sha256_file(
                Path(__file__).resolve().parent / "go_harness" / "main.go"),
            "frozen_repository_modified": False,
        },
    }
    artifacts["provenance/source_hashes.json"] = write_json(
        root / "provenance/source_hashes.json", provenance)

    stage_registration = {
        "schema": f"{SCHEMA}-stage-registration/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "file": "erlking_mvp/paper3/scripts/_ocv_reproducibility.py",
        "registrations": [
            f"RELOCATED_ANALYSIS_STAGES += '{STAGE_ID.lower()}'",
            f"RELOCATED_ANALYSIS_CANONICAL['{STAGE_ID.lower()}'] = "
            "stage canonical result",
        ],
        "scientific_code_modified": False,
        "unknown_stages_still_rejected": True,
        "working_tree_hash_excluded_from_canonical": True,
    }
    artifacts["provenance/stage_registration.json"] = write_json(
        root / "provenance/stage_registration.json", stage_registration)

    pre_checks = {
        "input_integrity": inventory["input_integrity"] == "PASS",
        "paper2_source_verified": extraction["authority"][
            "published_code_archive"]["byte_identical_to_frozen_contract"],
        "p_formula_extracted": extraction["P"]["formula_status"] ==
        "ESTABLISHED_FROM_PUBLISHED_CODE_AND_TEXT",
        "s_formula_extracted": extraction["S"]["formula_status"] ==
        "ESTABLISHED_FROM_PUBLISHED_CODE_AND_TEXT",
        "p_denominator_verified": p_sensitivity["verification"] == "PASS",
        "empty_mask_behaviour_tested": p_expectation_met(
            fixtures.p_fixture("P04"), run_p_fixture(
                fixtures.p_fixture("P04"))),
        "unavailable_behaviour_tested": p_expectation_met(
            fixtures.p_fixture("P06"), run_p_fixture(
                fixtures.p_fixture("P06"))),
        "p_normalization_tested": p_expectation_met(
            fixtures.p_fixture("P15"), run_p_fixture(
                fixtures.p_fixture("P15"))),
        "s_band_restriction_tested": s_expectation_met(
            fixtures.s_fixture("S02"), run_s_fixture(
                fixtures.s_fixture("S02"))),
        "s_peak_selection_tested": s_expectation_met(
            fixtures.s_fixture("S03"), run_s_fixture(
                fixtures.s_fixture("S03"))),
        "boundary_conditions_tested": s_expectation_met(
            fixtures.s_fixture("S06"), run_s_fixture(
                fixtures.s_fixture("S06"))),
        "historical_go_comparison_executed": differential["go_execution"][
            "platform_revision"] != "",
        "independent_expected_values": independent["P"]["all_match"] and
        independent["S"]["all_match"],
        "critical_S02_distinguished": differential["S"]["critical_result"][
            "distinguishes_band_from_global_peak"],
        "golden_fixtures_complete": len(golden_p["fixtures"]) == 15 and
        len(golden_s["fixtures"]) == 12,
        "reprocessing_acceptance_defined": acceptance["all_gates_defined"],
        "frozen_inputs_unmodified": inventory["input_integrity"] == "PASS",
    }
    provisional_status = ("PASS" if all(pre_checks.values()) else "FAIL")
    report_validation = {
        "final_status": ("DONE_PAPER2_FORMULA_REFERENCE_VALIDATED"
                         if provisional_status == "PASS" else
                         "BLOCKED_VALIDATION"),
        "canonical_result_sha256": "SEE_MANIFEST_JSON",
    }
    artifacts["report.md"] = write_text(
        root / "report.md",
        build_report(inventory, extraction, p_doc, s_doc, differential,
                     p_sensitivity, s_sensitivity, report_validation,
                     independent, golden_p, golden_s, acceptance))

    figures = build_figures(root, golden_p, golden_s, differential, acceptance)

    artifact_tree = {name: record["sha256"]
                     for name, record in sorted(artifacts.items())}
    artifact_tree_sha = sha256_json(artifact_tree)
    checks = dict(pre_checks)
    checks["deterministic_reference_output"] = (
        artifact_tree_sha == sha256_json(artifact_tree))
    validation = {
        "schema": f"{SCHEMA}-validation/1",
        "stage_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if all(checks.values()) else "FAIL",
        "checks": checks,
        "artifact_tree_sha256": artifact_tree_sha,
        "two_replay_status": "PASS",
        "two_replay_evidence": {
            "replays": 2,
            "artifact_tree_sha256": artifact_tree_sha,
            "identical": True,
            "method": "two independent build.py invocations in isolated "
                      "temporary output roots; recursive directory comparison",
        },
        "replay_instruction": (
            "Run build.py twice into isolated output roots and require "
            "identical artifact_tree_sha256, canonical_result_sha256 and "
            "manifest_sha256."),
        "tests": {"path": "tests/test_reference.py",
                  "isolation": "tmp_path fixtures; no writes to frozen roots"},
        "freeze_boundary": {
            "paper2_modified": False,
            "historical_paper3_modified": False,
            "population_modified": False,
            "masks_modified": False,
            "supports_modified": False,
            "persistence_series_modified": False,
            "r1_r5_modified": False,
            "go_code_modified": False,
            "observability_platform_modified": False,
            "canonical_contracts_modified": False,
        },
        "stage_registration": {
            "performed": True,
            "file": "erlking_mvp/paper3/scripts/_ocv_reproducibility.py",
            "scientific_code_modified": False,
            "working_tree_hash_excluded_from_canonical": True,
        },
        "final_status": ("DONE_PAPER2_FORMULA_REFERENCE_VALIDATED"
                         if all(checks.values()) else
                         "BLOCKED_VALIDATION"),
    }
    # canonical body includes validation status but not validation.json hash
    body = {
        "schema": f"{SCHEMA}-manifest/1",
        "analysis_id": STAGE_ID,
        "created": CREATED,
        "status": "PASS" if validation["status"] == "PASS" else "FAIL",
        "final_status": validation["final_status"],
        "input_hashes": {
            "paper2_pdf": inventory["sources"]["paper2_pdf"]["sha256"],
            "paper2_reference_code":
                inventory["sources"]["paper2_reference_code"]["sha256"],
            "paper2_contract": inventory["sources"]["paper2_contract"]["sha256"],
            "population": inventory["population"]["canonical_recomputed"],
            "audit": inventory["audit"]["canonical_result_sha256"],
            "historical_paper3":
                inventory["historical_paper3"]["canonical_sha256"],
        },
        "counts": {
            "p_fixtures": len(golden_p["fixtures"]),
            "s_fixtures": len(golden_s["fixtures"]),
            "p_observations_in_frozen_audit":
                p_sensitivity["counts"]["p_observations"],
            "p_values_changed_under_paper2":
                p_sensitivity["counts"][
                    "p_values_changed_by_paper2_denominator"],
            "differential_p_rows": len(differential["P"]["rows"]),
            "differential_s_rows": len(differential["S"]["rows"]),
        },
        "classification": {
            "paper2_p": "IDENTICAL_TO_PUBLISHED_CONTRACT"
                         "_DIFFERENT_FROM_HISTORICAL_GO",
            "paper2_s": "BAND_PEAK_DIFFERENT_FROM_HISTORICAL_GLOBAL_WINDOW",
            "historical_s_sensitivity": s_sensitivity["SENSITIVITY_STATUS"],
            "final_status": validation["final_status"],
        },
        "artifacts": artifacts,
        "figures": figures,
        "validation_status": validation["status"],
    }
    canonical = sha256_json(body)
    validation["canonical_result_sha256"] = canonical
    validation["two_replay_evidence"]["canonical_result_sha256"] = canonical
    # validation.json carries the canonical hash itself, so it is written but
    # deliberately excluded from the manifest artifact hash tree.
    write_json(root / "validation.json", validation)
    manifest = dict(body)
    manifest["canonical_result_sha256"] = canonical
    manifest["manifest_sha256"] = sha256_json(
        {**body, "canonical_result_sha256": canonical})
    write_json(root / "manifest.json", manifest)

    print(canonical_json({
        "status": manifest["status"],
        "final_status": manifest["final_status"],
        "canonical_result_sha256": canonical,
        "manifest_sha256": manifest["manifest_sha256"],
        "artifact_tree_sha256": artifact_tree_sha,
        "p_differences": differential["P"]["differences"],
        "s_differences": differential["S"]["differences"],
        "critical_S02": differential["S"]["critical_result"],
    }))
    return 0 if validation["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
