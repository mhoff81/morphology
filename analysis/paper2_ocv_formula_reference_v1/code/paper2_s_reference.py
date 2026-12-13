#!/usr/bin/env python3
"""Independent Paper-2 shift S reference.

Implements the operator recorded in reference_contracts.s_contract() from the
published Paper-2 code archive (date_mask).  The peak is the brightest pixel
inside the fixed 3 x 9 deck band, never the global window peak.

No historical Go code is imported or called.
"""
from __future__ import annotations

import math
from statistics import median
from typing import Any

from reference_contracts import (
    ANCHOR_HALF,
    BAND_HALF,
    COL_HALF,
    CONTRAST_DETECT,
    K_LOCAL,
    MIN_N_MASKED,
    REFERENCE_FALLBACK,
    S_TOLERANCE,
    sha256_json,
)


class SInputError(ValueError):
    """Malformed intensity input."""


def _as_grid(value, rows, cols, name, cast=float):
    if len(value) != rows:
        raise SInputError(f"{name} has {len(value)} rows, expected {rows}")
    out = []
    for row in value:
        if len(row) != cols:
            raise SInputError(f"{name} row has {len(row)} cols, expected {cols}")
        out.append([cast(v) for v in row])
    return out


def _band_geometry(rows: int, cols: int):
    anchor_row, anchor_col = rows // 2, cols // 2
    roi = (anchor_row - ANCHOR_HALF, anchor_row + ANCHOR_HALF,
           anchor_col - COL_HALF, anchor_col + COL_HALF)
    band = (anchor_row - BAND_HALF, anchor_row + BAND_HALF,
            anchor_col - COL_HALF, anchor_col + COL_HALF)
    return anchor_row, anchor_col, roi, band


def _inside(r, c, window) -> bool:
    return window[0] <= r <= window[1] and window[2] <= c <= window[3]


def compute_shift(intensity, valid=None) -> dict:
    """Compute Paper-2 S and its diagnostics for one chip.

    Parameters
    ----------
    intensity : rows x cols of finite real intensity (|z|^2)
    valid : optional rows x cols bool measurement-support validity

    The band geometry is fixed by the Paper-2 contract and cannot be
    overridden.
    """
    rows = len(intensity)
    cols = len(intensity[0]) if rows else 0
    if rows < 2 or cols < 2:
        raise SInputError("intensity grid must be at least 2 x 2")
    grid = _as_grid(intensity, rows, cols, "intensity")
    if valid is None:
        valid_grid = [[True] * cols for _ in range(rows)]
    else:
        valid_grid = _as_grid(valid, rows, cols, "valid", bool)

    anchor_row, anchor_col, roi, band = _band_geometry(rows, cols)
    if (roi[0] < 0 or roi[1] >= rows or roi[2] < 0 or roi[3] >= cols or
            band[0] < 0 or band[1] >= rows or band[2] < 0 or band[3] >= cols):
        return {
            "status": "MISSING_BAND_SUPPORT",
            "S": None,
            "reason": "MISSING_BAND_SUPPORT",
            "anchor": [anchor_row, anchor_col],
            "roi": list(roi),
            "band": list(band),
            "has_mask": False,
            "n_masked": 0,
            "centroid": None,
            "band_peak": None,
        }

    for r in range(roi[0], roi[1] + 1):
        for c in range(roi[2], roi[3] + 1):
            if not valid_grid[r][c]:
                return {
                    "status": "INVALID_MEASUREMENT_SUPPORT",
                    "S": None,
                    "reason": "INVALID_MEASUREMENT_SUPPORT",
                    "anchor": [anchor_row, anchor_col],
                    "roi": list(roi),
                    "band": list(band),
                    "has_mask": False,
                    "n_masked": 0,
                    "centroid": None,
                    "band_peak": None,
                }
            value = grid[r][c]
            if not math.isfinite(value) or value < 0:
                return {
                    "status": "INVALID_INPUT",
                    "S": None,
                    "reason": "INVALID_INPUT",
                    "anchor": [anchor_row, anchor_col],
                    "roi": list(roi),
                    "band": list(band),
                    "has_mask": False,
                    "n_masked": 0,
                    "centroid": None,
                    "band_peak": None,
                }

    reference_values = []
    band_values = []
    band_cells = []
    for r in range(roi[0], roi[1] + 1):
        for c in range(roi[2], roi[3] + 1):
            if _inside(r, c, band):
                band_values.append(grid[r][c])
                band_cells.append((r, c))
            else:
                reference_values.append(grid[r][c])

    reference = float(median(reference_values))
    if reference == 0:
        reference = REFERENCE_FALLBACK
    threshold = K_LOCAL * reference

    mask_cells = [(r, c) for (r, c) in band_cells if grid[r][c] >= threshold]
    n_masked = len(mask_cells)
    band_median = float(median(band_values))
    band_contrast = band_median / reference
    has_mask = n_masked >= MIN_N_MASKED and band_contrast >= CONTRAST_DETECT

    # Band peak: argmax over the band, row-major first on ties.
    peak_value = max(band_values)
    peak_row = peak_col = None
    for r in range(band[0], band[1] + 1):
        for c in range(band[2], band[3] + 1):
            if grid[r][c] == peak_value:
                peak_row, peak_col = r, c
                break
        if peak_row is not None:
            break

    if n_masked == 0:
        return {
            "status": "NO_QUALIFIED_ECHO",
            "S": None,
            "reason": "NO_QUALIFIED_ECHO",
            "anchor": [anchor_row, anchor_col],
            "roi": list(roi),
            "band": list(band),
            "n_masked": 0,
            "n_band_cells": len(band_cells),
            "reference": reference,
            "threshold": threshold,
            "band_median": band_median,
            "band_contrast": band_contrast,
            "has_mask": False,
            "band_peak": [peak_row, peak_col],
            "centroid": None,
            "mask_cells": [],
            "mask_sha256": sha256_json([]),
        }

    centroid_row = math.fsum(r for r, _ in mask_cells) / n_masked
    centroid_col = math.fsum(c for _, c in mask_cells) / n_masked
    shift = math.hypot(centroid_row - peak_row, centroid_col - peak_col)

    return {
        "status": "DEFINED",
        "S": shift,
        "reason": "DEFINED",
        "anchor": [anchor_row, anchor_col],
        "roi": list(roi),
        "band": list(band),
        "n_masked": n_masked,
        "n_band_cells": len(band_cells),
        "reference": reference,
        "threshold": threshold,
        "band_median": band_median,
        "band_contrast": band_contrast,
        "has_mask": has_mask,
        "band_peak": [peak_row, peak_col],
        "band_peak_value": peak_value,
        "centroid": [centroid_row, centroid_col],
        "mask_cells": [list(cell) for cell in mask_cells],
        "mask_sha256": sha256_json([list(cell) for cell in mask_cells]),
    }


def global_peak_cell(intensity) -> tuple[int, int]:
    """Diagnostic only: the historical GLOBAL_WINDOW_PEAK cell.

    This is used to quantify the difference from Paper-2; it is not part of
    the Paper-2 reference.
    """
    best = -math.inf
    best_cell = (0, 0)
    for r, row in enumerate(intensity):
        for c, value in enumerate(row):
            if value > best:
                best = value
                best_cell = (r, c)
    return best_cell


def shift_with_peak(intensity, valid=None, peak=None) -> dict:
    """Diagnostic: Paper-2 S but with an injected peak cell.

    Used for differential fixtures (historical GLOBAL_WINDOW_PEAK).  This is
    not the Paper-2 reference and is never written to a golden fixture.
    """
    result = compute_shift(intensity, valid=valid)
    if result["centroid"] is None or peak is None:
        return result
    centroid_row, centroid_col = result["centroid"]
    result = dict(result)
    result["S"] = math.hypot(centroid_row - peak[0], centroid_col - peak[1])
    result["band_peak_injected"] = list(peak)
    result["peak_convention"] = "INJECTED"
    return result


def close_enough(a, b, tolerance=S_TOLERANCE) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) <= tolerance
