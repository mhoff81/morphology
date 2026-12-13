"""Isolated synthetic diagnostics for the S reference-geometry audit.

The authoritative Python reference from the Paper-2 formula-reference stage is
used as an executable oracle. It is imported read-only; no fixture, engine or
historical result is modified. Where the published operator exposes no
reference-region parameter, the diagnostic is NOT_ESTABLISHED and no expected
value is manufactured.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def _import_reference(paper2_code: Path):
    sys.path.insert(0, str(paper2_code))
    import paper2_s_reference as reference  # noqa: PLC0415
    return reference


def _grid(rows: int, cols: int, fill: float = 1.0):
    return [[fill for _ in range(cols)] for _ in range(rows)]


def _band_grid() -> list[list[float]]:
    grid = _grid(9, 9, 1.0)
    for row in range(3, 6):
        for col in range(0, 9):
            grid[row][col] = 2.0
    return grid


def _observed(result: dict) -> dict:
    return {
        "status": result.get("status"),
        "S": result.get("S"),
        "band": result.get("band"),
        "band_peak": result.get("band_peak"),
        "has_mask": result.get("has_mask"),
    }


def _case(test_id, description, status, observed, expected, notes) -> dict:
    return {
        "test_id": test_id,
        "description": description,
        "test_status": status,
        "observed": observed,
        "authoritative_expected": expected,
        "notes": notes,
    }


def run(paper2_code: Path, golden_path: Path, go_golden_parity: dict) -> dict:
    reference = _import_reference(paper2_code)
    golden = json.loads(golden_path.read_text())
    fixtures = {item["fixture_id"]: item for item in golden["fixtures"]}

    def fixture_result(fixture_id):
        fixture = fixtures[fixture_id]
        return reference.compute_shift(fixture["input"]["intensity"], None)

    cases = []

    result = fixture_result("S01")
    cases.append(_case(
        "S01", "Bautzen 3x9 reference", "ESTABLISHED", _observed(result),
        fixtures["S01"]["expected_result"],
        "Centered 3x9 band on a 9x9 chip: centroid, band peak and distance are "
        "the Bautzen reference configuration."))

    cases.append(_case(
        "S02", "Different reference-region size", "NOT_ESTABLISHED",
        {"reference_region_parameter": None,
         "observed_band": fixture_result("S01").get("band")},
        None,
        "The operator accepts only intensity and validity; band size is a "
        "module constant. No authoritative expected S exists for another size."))

    cases.append(_case(
        "S03", "Different reference-region position", "NOT_ESTABLISHED",
        {"reference_region_parameter": None,
         "anchor": "rows//2, cols//2"},
        None,
        "The anchor is the chip center and is not an input. No authoritative "
        "expected S exists for another position."))

    first = reference.compute_shift(_band_grid(), None)
    second = reference.compute_shift(_band_grid(), None)
    cases.append(_case(
        "S04", "Same mask, different valid reference geometry", "NOT_ESTABLISHED",
        {"first_S": first.get("S"), "second_S": second.get("S"),
         "identical_because_reference_geometry_not_an_input": True},
        None,
        "Measurement-support identity is not an input to Shift; two supports "
        "with identical intensity produce identical S by construction."))

    result = fixture_result("S02")
    cases.append(_case(
        "S05", "Peak outside reference region", "ESTABLISHED", _observed(result),
        fixtures["S02"]["expected_result"],
        "The global window maximum is outside the band; the band peak is used, "
        "so S is measured to the in-band peak only."))

    result = fixture_result("S09")
    cases.append(_case(
        "S06", "Missing reference geometry", "ESTABLISHED", _observed(result),
        fixtures["S09"]["expected_result"],
        "An 8x8 chip cannot carry the 9x9 ROI and is refused with "
        "MISSING_BAND_SUPPORT; this is chip support, not a configurable "
        "reference-region input."))

    valid = [[True for _ in range(9)] for _ in range(9)]
    valid[0][0] = False
    result = reference.compute_shift(_band_grid(), valid)
    cases.append(_case(
        "S07", "Reference region outside support", "ESTABLISHED", _observed(result),
        {"status": "INVALID_MEASUREMENT_SUPPORT"},
        "A validity hole inside the ROI is refused; the ROI is fixed, not "
        "derived from the asset measurement support."))

    r11 = reference.compute_shift(fixtures["S07"]["input"]["intensity"], None)
    r921 = reference.compute_shift(fixtures["S08"]["input"]["intensity"], None)
    cases.append(_case(
        "S08", "Different chip dimensions", "ESTABLISHED",
        {"11x11": _observed(r11), "9x21": _observed(r921)},
        {"11x11": fixtures["S07"]["expected_result"],
         "9x21": fixtures["S08"]["expected_result"]},
        "Different rectangular chips keep the chip-center anchor and 3x9 band; "
        "no asset-specific anchor is accepted."))

    cases.append(_case(
        "S09", "Different acquisition projection", "NOT_ESTABLISHED",
        {"projection_parameter": None, "coordinate_system": "native chip row/col"},
        None,
        "The operator is pixel-space only; projection and resampling are "
        "outside its interface. No authoritative expected S exists across "
        "projections."))

    result = fixture_result("S04")
    cases.append(_case(
        "S10", "Empty qualified mask", "ESTABLISHED", _observed(result),
        fixtures["S04"]["expected_result"],
        "No qualified band echo yields S null and NO_QUALIFIED_ECHO."))

    intensity = _grid(9, 9, 1.0)
    intensity[4][4] = float("nan")
    result = reference.compute_shift(intensity, None)
    cases.append(_case(
        "S11", "Nonfinite intensity values", "ESTABLISHED", _observed(result),
        {"status": "INVALID_INPUT"},
        "A nonfinite value in the ROI yields S null and INVALID_INPUT."))

    cases.append(_case(
        "S12", "Ambiguous reference geometry", "NOT_ESTABLISHED",
        {"reference_geometry_parameter": None,
         "ambiguity_representable": False},
        None,
        "The operator cannot represent an ambiguous reference geometry because "
        "the reference region is a fixed constant; no expected value exists."))

    return {
        "schema": "s-reference-geometry-audit/diagnostic-results/1",
        "oracle": "authoritative Python paper2_s_reference.compute_shift (read-only import)",
        "engine_under_audit": "corrected Go paper2.Shift (same fixed constants)",
        "synthetic_data_only": True,
        "new_scientific_semantics_defined": False,
        "golden_parity_evidence": go_golden_parity,
        "cases": cases,
    }
