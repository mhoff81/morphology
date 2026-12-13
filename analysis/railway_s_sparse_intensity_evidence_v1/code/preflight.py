"""Population storage preflight for sparse intensity evidence.

Uses the actual historical support-cell artifacts (including exact coordinate
varint byte lengths) where available.  Corrected supports do not exist for the
full population, so documented conservative scenarios bound the estimate.
"""
from __future__ import annotations

import glob
import json
import math
from pathlib import Path

MAX_DURABLE_EVIDENCE_BYTES = 2_000_000_000
OBSERVATION_COUNT = 25887
FS_BLOCK = 4096
METADATA_BYTES = 1500
CHECKPOINT_BYTES = 600
INDEX_BYTES = 250
SUPPORT_REFERENCE_BYTES = 400
GLOBAL_FIXED_BYTES = 5_000_000


def uleb_len(value: int) -> int:
    if value < 0:
        raise ValueError("negative")
    length = 1
    while value >= 0x80:
        value >>= 7
        length += 1
    return length


def coords_bytes(cells, width: int) -> int:
    total = 0
    previous = 0
    for cell in cells:
        row = int(cell["row"]) if isinstance(cell, dict) else int(cell[0])
        col = int(cell["col"]) if isinstance(cell, dict) else int(cell[1])
        linear = row * width + col
        total += uleb_len(linear - previous)
        previous = linear
    return total


def support_bytes(support: dict, *,
                  cell_multiplier: float = 1.0,
                  metadata_bytes: int = METADATA_BYTES) -> int:
    cells = support.get("support_cells") or []
    width = int(support.get("window_width") or 1)
    count = int(round(len(cells) * cell_multiplier))
    if cell_multiplier != 1.0:
        # scale coordinate cost by the multiplier without materialising cells
        base_coords = coords_bytes(cells, width) if cells else 0
        coord = int(math.ceil(base_coords * cell_multiplier))
    else:
        coord = coords_bytes(cells, width) if cells else 0
    intensity = count * 4
    validity = (count + 7) // 8
    invalid = 0
    return (72 + metadata_bytes + coord + intensity + validity + invalid
            + SUPPORT_REFERENCE_BYTES + CHECKPOINT_BYTES + INDEX_BYTES + FS_BLOCK)


def load_historical_supports(path: Path) -> list[dict]:
    records = []
    for file_path in glob.glob(str(path / "*.json")):
        try:
            data = json.loads(Path(file_path).read_text())
        except Exception:
            continue
        size = Path(file_path).stat().st_size
        records.append({
            "support_id": data.get("support_id"),
            "cell_count": len(data.get("support_cells") or []),
            "bytes": support_bytes(data),
            "bytes_double_cells": support_bytes(data, cell_multiplier=2.0,
                                                metadata_bytes=METADATA_BYTES * 2),
            "json_bytes": size,
            "support_status": data.get("support_status"),
        })
    return records


def _q(values, q):
    if not values:
        return 0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(q * (len(ordered) - 1)))))
    return ordered[index]


def global_verdict(total_peak_bytes: int, available_bytes: int) -> str:
    return "PASS" if total_peak_bytes <= available_bytes else "BLOCKED_RESOURCE_CAPACITY"


def population_preflight(support_records: list[dict], observation_count: int = OBSERVATION_COUNT,
                         budget: int = MAX_DURABLE_EVIDENCE_BYTES) -> dict:
    if not support_records:
        return {"FULL_RETENTION_FEASIBILITY": "NOT_ESTABLISHED",
                "reason": "no historical support artifacts"}
    per_support = [r["bytes"] for r in support_records]
    per_support_double = [r["bytes_double_cells"] for r in support_records]
    cell_counts = [r["cell_count"] for r in support_records]
    lower_per = _q(per_support, 0.10)
    expected_per = int(round(sum(per_support) / len(per_support)))
    upper_per = max(per_support)
    conservative_per = max(per_support_double)
    lower = lower_per * observation_count + GLOBAL_FIXED_BYTES
    expected = expected_per * observation_count + GLOBAL_FIXED_BYTES
    upper = upper_per * observation_count + GLOBAL_FIXED_BYTES
    conservative = conservative_per * observation_count + GLOBAL_FIXED_BYTES
    if conservative <= budget:
        feasibility = "FEASIBLE_WITH_EVIDENCE"
    elif expected <= budget:
        feasibility = "FEASIBLE_WITH_LIMITATIONS"
    elif lower <= budget:
        feasibility = "NOT_ESTABLISHED"
    else:
        feasibility = "NOT_FEASIBLE"
    return {
        "schema": "railway-s-sparse-evidence/population-storage-preflight/1",
        "observation_count": observation_count,
        "budget_bytes": budget,
        "support_records_used": len(support_records),
        "support_cell_counts": {
            "min": min(cell_counts),
            "p10": _q(cell_counts, 0.10),
            "median": _q(cell_counts, 0.50),
            "mean": round(sum(cell_counts) / len(cell_counts), 2),
            "p95": _q(cell_counts, 0.95),
            "p99": _q(cell_counts, 0.99),
            "max": max(cell_counts),
        },
        "per_observation_bytes": {
            "lower_p10": lower_per,
            "expected_mean": expected_per,
            "upper_max_observed": upper_per,
            "conservative_max_cells_doubled": conservative_per,
        },
        "scenarios_bytes": {
            "LOWER_BOUND_BYTES": lower,
            "EXPECTED_BYTES": expected,
            "CONSERVATIVE_UPPER_BOUND_BYTES": max(conservative, upper),
            "upper_max_observed_scenario": upper,
            "lower_fraction_of_budget": lower / budget,
            "expected_fraction_of_budget": expected / budget,
            "conservative_upper_fraction_of_budget": conservative / budget,
        },
        "assumptions": [
            "One acquisition-specific support per corrected observation; historical "
            "support reuse is NOT assumed (corrected supports are acquisition-specific).",
            "Corrected support cell counts are unknown; the conservative upper bound "
            "doubles the maximum observed historical cell count and doubles metadata "
            "overhead.",
            "Exact support-cell coordinates are embedded in the artifact as the "
            "durable reconstruction fallback, so full support JSON copies are not "
            "required or counted per observation; a lightweight durable support "
            "reference is counted. Overhead includes metadata, coordinate varint "
            "bytes, checkpoint, index entry and one filesystem block per artifact.",
            "Global fixed bytes cover ledger and index roots.",
            "No lossy compression is assumed; zlib measurements are reported separately "
            "and are not part of the canonical bound.",
        ],
        "FULL_RETENTION_FEASIBILITY": feasibility,
        "complete_238_bridge_evidence_coverage_claimed": False,
        "retention_policy_required": feasibility != "FEASIBLE_WITH_EVIDENCE",
    }


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[3] / "data" / "21_corrected_ocv_population" / "supports"
    recs = load_historical_supports(root)
    result = population_preflight(recs)
    print(json.dumps({k: result[k] for k in
                      ("support_records_used", "support_cell_counts",
                       "per_observation_bytes", "scenarios_bytes",
                       "FULL_RETENTION_FEASIBILITY")}, indent=2, sort_keys=True))
