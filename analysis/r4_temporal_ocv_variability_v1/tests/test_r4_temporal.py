#!/usr/bin/env python3
"""Tests for PAPER3_R4_TEMPORAL_OCV_VARIABILITY_V1."""
from __future__ import annotations

import datetime as dt
import json
import math
import random
import sys
from pathlib import Path

import numpy as np
import pytest

HERE = Path(__file__).resolve()
CODE = HERE.parents[1] / "code"
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

import r4_core as core  # noqa: E402
import r4_analyses as analyses  # noqa: E402


def ts(day):
    return dt.datetime(2024, 1, 1, tzinfo=dt.timezone.utc) + \
        dt.timedelta(days=day)


def observation(asset_id, acquisition_id, day, value, metric="A",
                status="AVAILABLE"):
    values = {name: None for name in core.ALL_METRICS}
    values[metric] = value
    return {
        "asset_id": asset_id,
        "geometry_version_id": "g",
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "acquisition_id": acquisition_id,
        "timestamp": ts(day),
        "timestamp_text": core.iso_timestamp(ts(day)),
        "orbit_direction": "ASCENDING",
        "relative_orbit": "1",
        "subswath": "IW1",
        "polarization": "VV",
        "source_product_id": f"src-{acquisition_id}",
        "source_sha256": "0" * 64,
        "geometry_sha256": "0" * 64,
        "support_status": "ACCEPTED",
        "mask_status": "AVAILABLE",
        "raw_ocv_status": status,
        "ocv_status": status,
        "values": values,
        "persistence_contributing_set_sha256": None,
        "ocv_sha256": "0" * 64,
        "limitations": "",
    }


def asset(asset_id, rows, metric="A"):
    qualified = [row for row in rows
                 if row["ocv_status"] in core.QUALIFIED_STATUSES]
    full = [row for row in rows if row["ocv_status"] == "AVAILABLE"]
    times = [row["timestamp"] for row in rows]
    return {
        "asset_id": asset_id,
        "morphology_class": "ARCH",
        "documented_length_m": 20.0,
        "log_length": math.log(20.0),
        "bridge_azimuth_deg": 0.0,
        "geometry_centerline_length_m": 20.0,
        "observation_geometry_id": "track:ASCENDING:1:IW1",
        "orbit_direction": "ASCENDING",
        "relative_orbit": "1",
        "subswath": "IW1",
        "polarization": "VV",
        "incidence_mid_deg": 35.0,
        "range_pixel_spacing_m": 2.0,
        "azimuth_pixel_spacing_m": 14.0,
        "relative_orientation_deg": 30.0,
        "observations": rows,
        "n_observations": len(rows),
        "n_qualified": len(qualified),
        "n_full": len(full),
        "n_no_qualified_echo": sum(1 for row in rows
                                   if row["ocv_status"] ==
                                   "NO_QUALIFIED_ECHO"),
        "n_not_assessable": sum(1 for row in rows
                                if row["ocv_status"] == "NOT_ASSESSABLE"),
        "n_available": sum(1 for row in rows
                           if row["ocv_status"] == "AVAILABLE"),
        "n_partially_available": sum(
            1 for row in rows
            if row["ocv_status"] == "PARTIALLY_AVAILABLE"),
        "first_acquisition": times[0],
        "last_acquisition": times[-1],
        "span_days": (times[-1] - times[0]).total_seconds() / 86400.0,
        "median_interval_days_all": core.gap_summary(times)["median"],
        "max_gap_days_all": core.gap_summary(times)["maximum"],
        "median_interval_days_qualified":
            core.gap_summary([row["timestamp"] for row in qualified])["median"]
            if qualified else None,
        "max_gap_days_qualified":
            core.gap_summary([row["timestamp"] for row in qualified])["maximum"]
            if qualified else None,
        "median_interval_days_full":
            core.gap_summary([row["timestamp"] for row in full])["median"]
            if full else None,
        "max_gap_days_full":
            core.gap_summary([row["timestamp"] for row in full])["maximum"]
            if full else None,
        "qualified_density": len(qualified) / len(rows),
        "full_density": len(full) / len(rows),
        "observation_density_per_year": None,
        "qualified_density_per_year": None,
        "persistence_series_count": 1 if full else 0,
        "geometry_group_count": 1,
        "qualified_observations": qualified,
        "full_observations": full,
    }


def test_missing_observations_are_not_imputed():
    rows = [observation("a", "q1", 0, 1.0, status="AVAILABLE"),
            observation("a", "q2", 10, None, metric="P",
                        status="NOT_ASSESSABLE")]
    record = asset("a", rows)
    assert core.metric_values(record, "A")[0][2] == 1.0
    assert core.metric_values(record, "P") == []
    coverage = core.build_temporal_coverage([record])[0]
    assert coverage["qualified_observation_count"] == 1
    assert coverage["full_ocv_observation_count"] == 1


def test_duplicate_acquisition_detection():
    rows = [observation("a", "q1", 0, 1.0),
            observation("a", "q1", 1, 2.0)]
    duplicates = core.detect_duplicate_acquisitions(rows)
    assert len(duplicates) == 1
    assert duplicates[0]["acquisition_id"] == "q1"


def test_irregular_intervals_and_rate_safeguard():
    rows = [observation("a", "q1", 0, 1.0),
            observation("a", "q2", 2, 3.0),
            observation("a", "q3", 15, 5.0)]
    record = asset("a", rows)
    differences = core.build_temporal_differences([record])
    values = [row for row in differences if row["metric"] == "A"]
    assert [row["elapsed_days"] for row in values] == [2.0, 13.0]
    assert values[0]["delta"] == 2.0
    assert values[0]["rate_per_year"] == pytest.approx(
        2.0 / 2.0 * core.RATE_YEAR_DAYS)


def test_short_interval_rate_is_suppressed():
    rows = [observation("a", "q1", 0, 1.0),
            observation("a", "q2", 0.25, 3.0)]
    record = asset("a", rows)
    differences = core.build_temporal_differences([record])
    value = [row for row in differences if row["metric"] == "A"][0]
    assert value["rate_per_year"] is None


def test_long_gap_summary():
    rows = [observation("a", "q1", 0, 1.0),
            observation("a", "q2", 30, 2.0),
            observation("a", "q3", 400, 3.0)]
    record = asset("a", rows)
    coverage = core.build_temporal_coverage([record])[0]
    assert coverage["maximum_acquisition_gap_days"] == 370.0


def test_zero_variance_trajectory():
    rows = [observation("a", f"q{index}", index * 10, 4.0)
            for index in range(6)]
    record = asset("a", rows)
    values = core.metric_values(record, "A")
    dispersion = core.relative_dispersion([value for _t, _a, value, _s
                                          in values])
    assert dispersion["relative_dispersion"] == 0.0
    assert dispersion["dispersion_scale"] == "robust_sd_over_abs_median"


def test_sparse_series_eligibility():
    assert core.variability_eligibility(0, "A") == \
        "INSUFFICIENT_OBSERVATIONS"
    assert core.variability_eligibility(2, "A") == "LIMITED_EVIDENCE"
    assert core.variability_eligibility(5, "A") == "ELIGIBLE"
    sparse = [observation("a", "q1", 0, 1.0),
              observation("a", "q2", 10, 2.0)]
    summary = core.stationarity_diagnostic(
        core.metric_values(asset("a", sparse), "A"))
    assert summary["classification"] == "INSUFFICIENT_EVIDENCE"


def test_missing_p_and_partial_availability():
    rows = [observation("a", "q1", 0, 3.0, status="PARTIALLY_AVAILABLE"),
            observation("a", "q2", 10, 4.0, status="AVAILABLE")]
    for row in rows:
        if row["ocv_status"] == "AVAILABLE":
            row["values"]["P"] = 0.2
    record = asset("a", rows)
    assert len(core.metric_values(record, "A")) == 2
    assert len(core.metric_values(record, "P")) == 1


def test_temporal_dependence_detects_persistence():
    rng = random.Random(7)
    rows = []
    value = 10.0
    for index in range(30):
        value = 0.8 * value + rng.gauss(0, 0.5)
        rows.append(observation("a", f"q{index:03d}", index * 7, value))
    result = core.asset_dependence(core.metric_values(asset("a", rows), "A"))
    assert result is not None
    assert result["lag1_spearman"]["rho"] is not None
    assert result["lag1_spearman"]["rho"] > 0


def test_stationarity_detects_drift():
    rows = [observation("a", f"q{index:03d}", index * 10, index * 2.0)
            for index in range(20)]
    result = core.stationarity_diagnostic(
        core.metric_values(asset("a", rows), "A"))
    assert result["classification"] == "POSSIBLE_NONSTATIONARITY"
    assert result["flags"]["drift"] is True


def test_asset_level_bootstrap():
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    result = core.bootstrap_median(values, "test-bootstrap", replicates=500)
    assert result["low"] <= result["median"] <= result["high"]


def test_variance_component_estimation():
    groups = [[1.0, 1.1, 0.9], [5.0, 5.1, 4.9], [10.0, 10.1, 9.9]]
    result = analyses.variance_components(groups)
    assert result["assets"] == 3
    assert result["sigma_between_squared"] > result["sigma_within_squared"]
    assert 0.0 <= result["icc"] <= 1.0


def test_cadence_subsample_sensitivity():
    rows = [observation("a", f"q{index:03d}", index * 5,
                        1.0 + (index % 4))
            for index in range(20)]
    result = analyses.subsample_sensitivity(asset("a", rows), "A")
    assert result is not None
    assert result["valid_replicates"] == core.SUBSAMPLE_REPLICATES
    assert result["full"] >= 0.0


def test_deterministic_serialization(tmp_path):
    value = {"b": [1, 2, 3], "a": {"z": 1.0}}
    first = core.write_json(tmp_path / "one.json", value)
    first_payload = (tmp_path / "one.json").read_bytes()
    second = core.write_json(tmp_path / "one.json", value)
    assert first == second
    assert (tmp_path / "one.json").read_bytes() == first_payload
    assert core.canonical_json(value) == core.canonical_json(value)


def test_population_manifest_canonical():
    manifest = core.read_json(
        core.research_root() / "data" / "21_corrected_ocv_population" /
        "manifest.json")
    body = {key: value for key, value in manifest.items()
            if key != "canonical_full_run_sha256"}
    assert core.sha256_json(body) == core.POPULATION_CANONICAL
    assert manifest["counts"]["assets"] == 238
    assert manifest["counts"]["observations"] == 25887


def test_freeze_boundary_inputs():
    verified = core.verify_inputs(core.research_root())
    assert verified["population_canonical"] == core.POPULATION_CANONICAL
    assert all(item["status"] == "PASS" for item in verified["checks"])
    assert len(verified["selected_ids"]) == 238
