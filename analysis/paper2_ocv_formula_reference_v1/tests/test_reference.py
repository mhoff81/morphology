#!/usr/bin/env python3
"""Tests for PAPER2_OCV_FORMULA_REFERENCE_V1.

All fixtures are synthetic mathematical inputs.  The tests never write to a
frozen research directory.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path

import pytest

CODE = Path(__file__).resolve().parents[1] / "code"
STAGE = Path(__file__).resolve().parents[1]
PROJECTS = Path("/home/projects")
sys.path.insert(0, str(CODE))

import fixtures  # noqa: E402
import paper2_p_reference as pref  # noqa: E402
import paper2_s_reference as sref  # noqa: E402
from reference_contracts import sha256_file, sha256_json  # noqa: E402

POP = PROJECTS / "research/morphology/data/21_corrected_ocv_population"
OCV = PROJECTS / "research/observability-core-vector"
AUDIT = PROJECTS / "research/morphology/analysis/morphology_p_mask_implementation_audit_v1"


def _run_p(fixture):
    try:
        return pref.compute_persistence(fixture["observations"])
    except pref.DuplicateAcquisitionError:
        return "REJECTED"


def _run_s(fixture):
    return sref.compute_shift(fixtures.materialize_intensity(fixture),
                              valid=fixture.get("valid"))


# ---------------------------------------------------------------------------
# Paper-2 source traceability
# ---------------------------------------------------------------------------
def test_paper2_pdf_hash():
    path = STAGE / "provenance/paper2_rs-11612080_v1.pdf"
    assert path.is_file()
    assert sha256_file(path) == (
        "1d45973c006344f55dd0c31cb617608f2734a4342d13832c7db0736c59e3228e")


def test_paper2_published_code_matches_frozen_contract():
    published = STAGE / "provenance/zenodo_bautzen_ocv_masks.py"
    frozen = OCV / "code/bautzen/bautzen_ocv_masks.py"
    assert published.is_file() and frozen.is_file()
    assert sha256_file(published) == sha256_file(frozen) == (
        "9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7")


def test_paper2_contract_hash():
    contract = (PROJECTS / "research/morphology/contracts/"
                "paper2_measurement_metrics_v1.json")
    assert sha256_file(contract) == (
        "7b56593cc57db3671c9d05601f22eabe86512946da96c9e33ca76edeaec97067")


def test_population_canonical_recomputed():
    manifest = json.loads((POP / "manifest.json").read_text())
    body = {k: v for k, v in manifest.items()
            if k != "canonical_full_run_sha256"}
    assert sha256_json(body) == (
        "55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5")


# ---------------------------------------------------------------------------
# P formula
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("fixture", fixtures.P_FIXTURES,
                         ids=[f["id"] for f in fixtures.P_FIXTURES])
def test_p_fixture_manual_expectation(fixture):
    outcome = _run_p(fixture)
    if fixture["expected_status"] == "REJECTED":
        assert outcome == "REJECTED"
        return
    assert outcome["status"] == fixture["expected_status"]
    if fixture["expected_n_used"] is not None:
        assert outcome["n_used"] == fixture["expected_n_used"]
    if fixture["expected_frequency"] is not None:
        assert outcome["frequency"] == fixture["expected_frequency"]
    actual = {o["observation_id"]: o["P"] for o in outcome["observations"]}
    for key, expected in fixture["expected_P"].items():
        assert pref.close_enough(actual[key], expected), (key, actual[key],
                                                          expected)


def test_p_denominator_keeps_empty_dates():
    for fixture_id, expected in (("P04", 2), ("P09", 4), ("P15", 4)):
        outcome = _run_p(fixtures.p_fixture(fixture_id))
        assert outcome["n_used"] == expected
    # Removing empty dates would change P.
    p09 = _run_p(fixtures.p_fixture("P09"))
    assert p09["n_used"] == 4
    assert pref.close_enough(
        next(o["P"] for o in p09["observations"]
             if o["observation_id"] == "p09-a"), 0.5)


def test_unavailable_is_not_a_zero_observation():
    outcome = _run_p(fixtures.p_fixture("P06"))
    assert outcome["n_used"] == 1
    assert pref.close_enough(
        next(o["P"] for o in outcome["observations"]
             if o["observation_id"] == "p06-a"), 1.0)
    assert outcome["n_excluded_unavailable"] == 1


def test_empty_own_mask_is_null_and_contributes_zero():
    outcome = _run_p(fixtures.p_fixture("P04"))
    by_id = {o["observation_id"]: o for o in outcome["observations"]}
    assert by_id["p04-b"]["P"] is None
    assert by_id["p04-b"]["in_denominator"] is True
    assert outcome["frequency"] == [[0.5, 0.0]]


def test_p_temporal_order_invariance():
    forward = _run_p(fixtures.p_fixture("P03"))
    shuffled = _run_p(fixtures.p_fixture("P13"))
    assert forward["frequency"] == shuffled["frequency"]
    assert forward["n_used"] == shuffled["n_used"]


def test_duplicate_acquisition_fails_closed():
    with pytest.raises(pref.DuplicateAcquisitionError):
        pref.compute_persistence(fixtures.p_fixture("P12")["observations"])


# ---------------------------------------------------------------------------
# S formula
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("fixture", fixtures.S_FIXTURES,
                         ids=[f["id"] for f in fixtures.S_FIXTURES])
def test_s_fixture_manual_expectation(fixture):
    result = _run_s(fixture)
    assert result["status"] == fixture["expected_status"]
    assert sref.close_enough(result.get("S"), fixture["expected_S"])
    assert result.get("has_mask") == fixture["expected_has_mask"]
    assert result.get("band_peak") == fixture["expected_band_peak"]


def test_s_band_restriction_is_critical():
    fixture = fixtures.s_fixture("S02")
    result = _run_s(fixture)
    global_peak = sref.global_peak_cell(fixture["intensity"])
    global_shift = sref.shift_with_peak(fixture["intensity"],
                                        peak=global_peak)["S"]
    assert result["S"] == 0.0
    assert global_global_close(global_shift, math.sqrt(32.0))
    assert global_peak == (0, 0)
    assert result["band_peak"] == [4, 4]


def global_global_close(a, b):
    return abs(a - b) < 1e-12


def test_s_peak_tie_is_row_major_first():
    result = _run_s(fixtures.s_fixture("S03"))
    assert result["band_peak"] == [3, 1]
    assert sref.close_enough(result["S"], math.sqrt(10.0))


def test_s_band_boundary_inclusive():
    result = _run_s(fixtures.s_fixture("S06"))
    assert result["band_peak"] == [3, 0]
    assert sref.close_enough(result["S"], math.sqrt(17.0))


def test_s_empty_mask_is_null():
    assert _run_s(fixtures.s_fixture("S04"))["S"] is None
    assert _run_s(fixtures.s_fixture("S09"))["S"] is None
    assert _run_s(fixtures.s_fixture("S10"))["S"] is None
    assert _run_s(fixtures.s_fixture("S11"))["S"] is None


def test_s_deterministic_repeat():
    first = _run_s(fixtures.s_fixture("S12"))
    second = _run_s(fixtures.s_fixture("S12"))
    assert first == second


# ---------------------------------------------------------------------------
# Stage artifacts and determinism
# ---------------------------------------------------------------------------
def test_golden_fixtures_if_present():
    p_path = STAGE / "golden_p_reference.json"
    s_path = STAGE / "golden_s_reference.json"
    if not p_path.is_file() or not s_path.is_file():
        pytest.skip("golden fixtures not built yet")
    gp = json.loads(p_path.read_text())
    gs = json.loads(s_path.read_text())
    assert len(gp["fixtures"]) == 15
    assert len(gs["fixtures"]) == 12
    for entry in gp["fixtures"]:
        body = {k: v for k, v in entry.items() if k != "fixture_sha256"}
        assert sha256_json(body) == entry["fixture_sha256"]
    for entry in gs["fixtures"]:
        body = {k: v for k, v in entry.items() if k != "fixture_sha256"}
        assert sha256_json(body) == entry["fixture_sha256"]


def test_manifest_canonical_consistency_if_present():
    path = STAGE / "manifest.json"
    if not path.is_file():
        pytest.skip("manifest not built yet")
    manifest = json.loads(path.read_text())
    body = {k: v for k, v in manifest.items()
            if k not in ("canonical_result_sha256", "manifest_sha256")}
    assert sha256_json(body) == manifest["canonical_result_sha256"]
    assert sha256_json({**body,
                        "canonical_result_sha256":
                        manifest["canonical_result_sha256"]}) == \
        manifest["manifest_sha256"]


def test_differential_artifacts_if_present():
    path = STAGE / "differential_test_results.json"
    if not path.is_file():
        pytest.skip("differential results not built yet")
    differential = json.loads(path.read_text())
    assert differential["S"]["critical_fixture"] == "S02"
    critical = differential["S"]["critical_result"]
    assert critical["paper2_S"] == 0.0
    assert critical["go_global_S"] > 1.0
    assert critical["distinguishes_band_from_global_peak"] is True


def test_frozen_inputs_unchanged():
    inventory = json.loads((STAGE / "input_inventory.json").read_text()) \
        if (STAGE / "input_inventory.json").is_file() else None
    if inventory is None:
        pytest.skip("inventory not built yet")
    for name, record in inventory["sources"].items():
        path = PROJECTS / record["path"]
        assert path.is_file(), name
        assert sha256_file(path) == record["sha256"], name


def test_reference_does_not_import_historical_go():
    for name in ("paper2_p_reference.py", "paper2_s_reference.py",
                 "reference_contracts.py"):
        text = (CODE / name).read_text().lower()
        assert "subprocess" not in text
        assert "observability-platform" not in text
        assert "paper3realslc" not in text
