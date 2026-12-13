"""Stage tests for product-pinned source resolution and reproduction."""
from __future__ import annotations

import csv
import json
from pathlib import Path

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
POP = RESEARCH / "data" / "21_corrected_ocv_population"
PRODUCT_ID = "37fefbfc-9d0b-4018-a8e3-5654f7837396"
MISSING = ("study-bridge:d72304e56bab9278faf7bf99",
           "acq:fe92e1968504102a4aaa546f")


def read_json(path):
    return json.loads(Path(path).read_text())


def test_pinned_materialization_succeeded_and_evicted():
    run = read_json(STAGE / "results" / "pinned_materialization.json")
    assert run["status"] == "SUCCESS"
    assert run["results_status"] == "MATERIALIZED"
    counts = run["counts"]
    assert counts["observations_reconciled"] == 27
    assert counts["observations_expected"] == 27
    assert run["source"]["slc_bytes_after_eviction"] == 0
    assert run["staging_bytes_after"] == 0
    assert run["window_files_after"] == 0


def test_fresh_observation_count_and_single_not_attempted():
    sci = read_json(STAGE / "results" / "fresh_scientific.json")
    assert sci["fresh_observation_count"] == 26
    assert len(sci["mismatches"]) == 1
    assert sci["mismatches"][0]["reason"] == "MISSING_FRESH"
    assert tuple(sci["mismatches"][0]["key"]) == MISSING


def test_fresh_identities_match_frozen_observations():
    sci = read_json(STAGE / "results" / "fresh_scientific.json")
    fresh = {(o["asset_id"], o["acquisition_id"]): o
             for o in sci["corrected_observations"]}
    frozen = read_json(POP / "manifests" / "product" / f"{PRODUCT_ID}.json")
    compared = 0
    for item in frozen["observations"]:
        key = (item["asset_id"], item["acquisition_id"])
        if key not in fresh:
            continue
        frozen_obs = read_json(POP / item["OCV_path"])
        fm = frozen_obs.get("Mask") or {}
        nm = fresh[key]
        for field, fresh_field in (("MaskSHA256", "mask_sha256"),
                                   ("SupportSHA256", "support_sha256"),
                                   ("WindowSHA256", "window_sha256")):
            assert nm[fresh_field] == fm[field]
        compared += 1
    assert compared == 26


def test_corrected_s_not_assessable_and_p_not_forced():
    corrected = read_json(STAGE / "results" / "corrected_observations.json")
    observations = corrected["observations"]
    assert len(observations) == 26
    for item in observations:
        assert item["S"] is None
        assert item["S_status"] == "NOT_ASSESSABLE"
        assert item["S_reason"] == "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
        assert item["P"] is None


def test_missing_consumer_is_typed_not_attempted():
    with open(POP / "results" / "corrected_ocv_acquisitions.csv", newline="",
              encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            if (row["AssetID"], row["AcquisitionID"]) == MISSING:
                assert row["support_status"] == "NOT_ATTEMPTED"
                assert row["mask_status"] == "NOT_ATTEMPTED"
                assert "GEOLOCATION_NOT_MATERIALIZED" in row["limitations"]
                return
    raise AssertionError("consumer not found")


def test_pinned_resolver_source_present():
    import hashlib
    base = Path("/home/projects/erlking_mvp/paper3/tools/go/cmd/paper3realslc")
    main_go = base / "main.go"
    adapter = Path("/home/projects/observability-platform/adapters/sentinel/"
                   "cdse_catalogue.go")
    assert "SetPinnedSourceProduct" in main_go.read_text()
    assert "filterPinnedRecords" in adapter.read_text()
    materialize = base / "materialize.go"
    digest = hashlib.sha256(materialize.read_bytes()).hexdigest()
    assert digest == ("d3582c593dc473ba72ee0947b9c17e7d71ed700726275914f5f03e6a10318b6f")


def test_peak_measurements_recorded():
    run = read_json(STAGE / "results" / "pinned_materialization.json")
    peak = run["peak"]
    assert peak["peak_staging_bytes"] == 4_306_916_456
    assert peak["peak_temp_bytes"] > peak["peak_staging_bytes"]
    assert peak["peak_rss_hwm_kb"] > 1_000_000
    assert peak["min_free_bytes"] > (1 << 30)
