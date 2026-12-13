#!/usr/bin/env python3
"""Repository-local offline Paper-3 analysis replay. Reads only versioned data."""
import collections, hashlib, json, statistics, sys

ROOT = "/home/projects/research/morphology"
PAPER = f"{ROOT}/data/paper3_population"
R4 = f"{ROOT}/analysis/r4_temporal_ocv_variability_v1"


def load(p):
    with open(p) as f: return json.load(f)


def opt(v):
    if isinstance(v, dict) and "Present" in v: return v.get("Value") if v.get("Present") else None
    return v


def main():
    out_path = sys.argv[1]
    manifest = load(f"{PAPER}/population_manifest.json")
    obs = load(f"{PAPER}/observation_index.json")
    morph = load(f"{PAPER}/morphology_index.json")
    r4 = load(f"{R4}/departure_diagnostics.json")
    dims = ["A", "D", "F", "S", "P", "gamma2"]
    vals = {k: [] for k in dims}
    status = collections.Counter(); cohort = collections.Counter(); classes = collections.Counter()
    for oid, row in obs.items():
        cohort[row.get("cohort")] += 1; status[row.get("status")] += 1
        m = morph.get(row.get("asset_id"), {})
        if m.get("class"): classes[m["class"]] += 1
        for k in dims:
            v = row.get(k)
            if v is not None: vals[k].append(float(v))
    def summary(xs):
        if not xs: return {"n": 0}
        xs = sorted(xs)
        return {"n": len(xs), "median": round(statistics.median(xs), 6)}
    result = {
        "schema": "paper3-recovery-integration/replay-result/1",
        "canonical_population_id": manifest.get("canonical_population_id"),
        "bridges": manifest.get("bridges"), "observations": len(obs),
        "masks": manifest.get("masks"), "supports": manifest.get("supports"),
        "cohorts": dict(cohort), "status_counts": dict(status),
        "morphology_classes": dict(classes),
        "dimension_summary": {k: summary(v) for k, v in vals.items()},
        "r4_candidate_assets": r4.get("assets_with_any_candidate"),
        "r4_by_metric": {k: len(v.get("candidate_asset_ids") or []) for k, v in (r4.get("by_metric") or {}).items()},
        "no_private_root": True, "no_cdse": True,
    }
    result["canonical_sha256"] = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with open(out_path, "w") as f: json.dump(result, f, indent=2, sort_keys=True)
    print(result["canonical_sha256"])


if __name__ == "__main__":
    main()
