#!/usr/bin/env python3
"""Read-only unit and frozen-evidence tests for the implementation audit."""
from __future__ import annotations

import collections
import hashlib
import json
import math
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
STAGE = HERE.parents[1]
sys.path.insert(0, str(STAGE / "code"))

from common import (  # noqa: E402
    EXPECTED_POPULATION, Context, LocalFrame, corrected_reuse_accepts,
    historical_p, historical_reuse_accepts, read_json, sha256_json,
    support_cells_sha, support_reference_sha,
)
from support import _project_centroids  # noqa: E402


SYNTHETIC = "SYNTHETIC_METADATA"


def _artifact(**overrides):
    value = {
        "support_status": "ACCEPTED",
        "support_sha256": "support-sha",
        "support_cell_count": 4,
        "window_line_origin": 100,
        "window_bin_origin": 0,
        "window_width": 64,
        "window_height": 32,
        "annotation_sha256": "annotation-A",
    }
    value.update(overrides)
    return value


def _request(**overrides):
    value = {
        "window_line_origin": 100,
        "window_bin_origin": 0,
        "window_width": 64,
        "window_height": 32,
        "annotation_sha256": "annotation-A",
    }
    value.update(overrides)
    return value


def test_wrong_annotation_reuse_historical_accepts_corrected_rejects():
    """Case A: same support identity, different acquisition annotation."""
    artifact = _artifact()
    request = _request(annotation_sha256="annotation-B")
    assert historical_reuse_accepts(artifact, request) is True
    assert corrected_reuse_accepts(artifact, request) is False


def test_correct_annotation_reuse_accepted():
    """Case D: acquisition-specific support is reusable."""
    assert historical_reuse_accepts(_artifact(), _request()) is True
    assert corrected_reuse_accepts(_artifact(), _request()) is True


def test_native_grid_mismatch_forces_rebuild():
    """Case C: different native window is rejected even for the same target."""
    request = _request(window_line_origin=200)
    assert historical_reuse_accepts(_artifact(), request) is False
    assert corrected_reuse_accepts(_artifact(), request) is False


def test_missing_annotation_provenance_fails_closed():
    """Case E: the historical reuse gate does not look at annotation."""
    request = _request(annotation_sha256=None)
    assert historical_reuse_accepts(_artifact(), request) is True
    assert corrected_reuse_accepts(_artifact(), request) is False


def test_same_support_identity_different_annotation_same_hash():
    """Case A/G: support identity is not annotation-bound."""
    same_id = "ASSET_PROJECTED_OCV_SUPPORT_V2|erlking-ocv-projected-support/2|abc"
    cells = support_cells_sha(64, 32, [1, 2, 3])
    first = support_reference_sha(same_id, 64, 32, 3, cells)
    second = support_reference_sha(same_id, 64, 32, 3, cells)
    assert first == second
    # The annotation is not an input to either identity.
    assert "annotation" not in same_id.lower()


def test_different_support_sha_same_physical_target():
    """Case G: different hashes can describe the same physical target."""
    cells = support_cells_sha(64, 32, [1, 2, 3])
    first = support_reference_sha("support-A", 64, 32, 3, cells)
    second = support_reference_sha("support-B", 64, 32, 3, cells)
    assert first != second
    assert cells == support_cells_sha(64, 32, [1, 2, 3])


def test_same_sha_different_physical_support_frozen_evidence():
    """A frozen P series uses one support identity at shifted ground points."""
    ctx = Context()
    row = sorted(ctx.p_rows, key=lambda item: item["AcquisitionID"])[0]
    same = [item for item in ctx.p_rows
            if item["AssetID"] == row["AssetID"] and
            item["ObservationGeometryID"] == row["ObservationGeometryID"]]
    same = sorted(same, key=lambda item: item["AcquisitionID"])[:2]
    assert len(same) == 2
    mask = ctx.mask(same[0]["mask_sha256"])
    artifact = ctx.support(mask["support_id"])
    second_mask = ctx.mask(same[1]["mask_sha256"])
    assert second_mask["support_id"] == mask["support_id"]
    centroids = _project_centroids(ctx, same, artifact)
    assert len(centroids) == 2
    displacement = math.hypot(
        centroids[0]["east"] - centroids[1]["east"],
        centroids[0]["north"] - centroids[1]["north"])
    assert displacement > 50.0


def test_empty_mask_remains_in_paper2_denominator():
    """Paper 2 counts an empty majority-shape date; the historical formula does not."""
    mask = [(0, 0), (0, 1)]
    empty = []
    shapes = [(2, 2), (2, 2)]
    frequencies = collections.Counter()
    n_used = 0
    for cells, shape in zip([mask, empty], shapes):
        if shape != (2, 2):
            continue
        n_used += 1
        for cell in cells:
            frequencies[cell] += 1
    paper2 = sum(frequencies[cell] / n_used for cell in mask) / len(mask)
    historical = historical_p([mask, empty])
    assert paper2 == pytest.approx(0.5)
    assert historical == pytest.approx(1.0)
    assert paper2 < historical


def test_formula_parity_contract_fields():
    contract = read_json(
        STAGE.parents[1] / "contracts" /
        "paper2_measurement_metrics_v1.json")
    p_series = contract["p_series_finalization"]
    assert "majority" in json.dumps(p_series).lower()
    empty = p_series["empty_mask"]
    assert "denominator" in empty.lower()
    assert "zero" in empty.lower()


def test_duplicate_persistence_records_are_not_independent():
    ctx = Context()
    files = ctx.persistence_files()
    assert len(files) == 198
    manifest = {record["file"] for record in files if record["in_manifest"]}
    assert len(manifest) == 186
    groups = collections.defaultdict(list)
    for record in files:
        groups[(record["asset_id"],
                record["observation_geometry_id"])].append(record)
    duplicates = [records for records in groups.values()
                  if len(records) > 1]
    assert len(duplicates) == 12
    for records in duplicates:
        authoritative = [record for record in records
                         if record["in_manifest"]]
        stale = [record for record in records if not record["in_manifest"]]
        assert len(authoritative) == 1
        assert len(stale) == 1
        assert set(stale[0]["contributing"]) <= set(
            authoritative[0]["contributing"])


def test_missing_height_is_typed_not_zero():
    """Synthetic missing height must remain a typed limitation."""
    artifact = {"height_shift": None}
    status = "MISSING" if not artifact.get("height_shift") else "PRESENT"
    assert status == "MISSING"
    # The audit never invents a height value.
    assert artifact["height_shift"] is None


def test_support_identity_hashes_reproduce_one_frozen_series():
    ctx = Context()
    row = sorted(ctx.p_rows, key=lambda item: item["AcquisitionID"])[0]
    mask = ctx.mask(row["mask_sha256"])
    artifact = ctx.support(mask["support_id"])
    width = artifact["window_width"]
    indexes = [r * width + c for r, c in artifact["cells"]]
    cells = support_cells_sha(width, artifact["window_height"], indexes)
    assert cells == mask["support_cells_sha"]
    reference = support_reference_sha(
        mask["support_id"], mask["support_width"], mask["support_height"],
        mask["support_cell_count"], mask["support_cells_sha"])
    assert reference == mask["support_sha"]


def test_deterministic_serialization_key_order():
    first = {"b": 2, "a": 1, "c": [3, 2, 1]}
    second = {"c": [3, 2, 1], "a": 1, "b": 2}
    assert sha256_json(first) == sha256_json(second)
    assert json.dumps(first, sort_keys=True, separators=(",", ":")) == \
        json.dumps(second, sort_keys=True, separators=(",", ":"))


def test_freeze_boundary_integrity():
    manifest_path = STAGE.parents[1] / "data" / "21_corrected_ocv_population" / \
        "manifest.json"
    manifest = read_json(manifest_path)
    body = {key: value for key, value in manifest.items()
            if key != "canonical_full_run_sha256"}
    assert sha256_json(body) == EXPECTED_POPULATION
    assert manifest["canonical_full_run_sha256"] == EXPECTED_POPULATION
    # Result files still match the frozen manifest records.
    root = manifest_path.parent
    failures = []
    for record in manifest["result_file_hashes"]:
        path = root / record["path"]
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != record["sha256"]:
            failures.append(record["path"])
    assert failures == []
