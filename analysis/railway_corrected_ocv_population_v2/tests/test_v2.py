"""Validation tests for RAILWAY_CORRECTED_OCV_POPULATION_V2."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

STAGE = Path(__file__).resolve().parent.parent


def read_json(name: str):
    return json.loads((STAGE / name).read_text())


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def test_manifest_canonical_is_self_consistent():
    manifest = read_json("manifest.json")
    body = {key: value for key, value in manifest.items()
            if key not in {"canonical_result_sha256", "manifest_sha256",
                           "figures",
                           "volatile_artifacts_excluded_from_canonical"}}
    canonical = hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False, allow_nan=False).encode()).hexdigest()
    assert canonical == manifest["canonical_result_sha256"]


def test_manifest_artifacts_exist_and_match():
    manifest = read_json("manifest.json")
    for name, record in manifest["artifacts"].items():
        path = STAGE / name
        assert path.is_file(), name
        assert path.stat().st_size == record["bytes"], name
        assert sha256_file(path) == record["sha256"], name
    for name, record in manifest["figures"].items():
        path = STAGE / "figures" / record["name"]
        assert path.is_file(), name
        assert path.stat().st_size == record["bytes"], name
        assert sha256_file(path) == record["sha256"], name


def test_population_contract_is_238_assets():
    contract = read_json("population_contract.json")
    assert contract["asset_count"] == 238
    assert len(contract["assets"]) == 238
    assert len({row["asset_id"] for row in contract["assets"]}) == 238


def test_acquisition_inventory_and_selection_cover_25887():
    inventory = read_json("acquisition_inventory.json")
    selection = read_json("acquisition_selection.json")
    assert inventory["frozen_observation_count"] == 25887
    assert len(inventory["observations"]) == 25887
    assert len(selection["acquisitions"]) == 25887
    allowed = {"SUCCESS_NONEMPTY", "SUCCESS_EMPTY", "UNAVAILABLE",
               "INELIGIBLE", "FAILED"}
    assert all(row["terminal_state"] in allowed
               for row in selection["acquisitions"])
    assert selection["reprocessed_count"] == 8


def test_corrected_observations_are_bounded_and_s_not_assessable():
    with open(STAGE / "corrected_ocv_observations.csv", newline="",
              encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 8
    for row in rows:
        assert row["S"] == ""
        assert row["S_status"] == "NOT_ASSESSABLE"
        assert row["S_reason"] == "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
        assert row["COMPUTATIONAL_VALIDITY"] == "PASS"
        assert row["ABSOLUTE_PHYSICAL_ATTRIBUTION"] == "NOT_ESTABLISHED"


def test_p_only_for_compatible_series():
    p = read_json("corrected_p_observations.json")
    assert p["P_contract"] == "PAPER2_P_V1"
    assert p["eligible_empty_masks_in_denominator"] is True
    assert p["unavailable_as_zero"] is False
    for series in p["series"]:
        if series["P_status"] == "NOT_ASSESSABLE":
            assert series["P"] is None
        else:
            assert series["P"] is not None


def test_resource_block_and_final_status():
    preflight = read_json("resource_preflight.json")
    validation = read_json("validation.json")
    assert preflight["verdict"] == "BLOCKED_RESOURCE_CAPACITY"
    assert preflight["full_retrieval_started"] is False
    assert validation["status"] == "PASS"
    assert validation["final_status"] == "BLOCKED_RESOURCE_CAPACITY"
    assert validation["full_population_reprocessing_executed"] is False


def test_historical_comparison_does_not_use_historical_inputs():
    comparison = read_json("historical_comparison.json")
    assert comparison["historical_values_used_as_inputs"] is False
    assert comparison["s_compared_numerically"] is False
    assert comparison["matched"] == 8


def test_determinism_report():
    determinism = read_json("determinism_report.json")
    assert determinism["replays"] == 2
    assert determinism["bounded_engine_deterministic"] is True
    assert determinism["bounded_engine_matches_frozen_e2e_run"] is True
    assert len(set(determinism["bounded_engine_digests"])) == 1


def test_sixteen_figures():
    figures = read_json("manifest.json")["figures"]
    assert len(figures) == 16
