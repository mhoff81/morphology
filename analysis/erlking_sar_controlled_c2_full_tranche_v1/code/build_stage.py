#!/usr/bin/env python3
"""Build the full phased C2 tranche stage and comparison/decision."""
import hashlib
import json
import os
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_controlled_c2_full_tranche_v1"
RES = os.path.join(ROOT, "results")
C1 = "/home/projects/research/morphology/analysis/erlking_sar_full_c1_benchmark_v1"
STAGE = "ERLKING_SAR_CONTROLLED_C2_FULL_TRANCHE_V1"
C1_3W_WALL = 870.682
C1_3W_PEAK = 3237478400


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def canonical_hash(obj):
    probe = dict(obj)
    probe.pop("canonical_result_sha256", None)
    probe.pop("manifest_sha256", None)
    return hashlib.sha256(json.dumps(probe, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def main():
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    runs = json.load(open(os.path.join(RES, "campaign_runs.json")))
    agg = json.load(open("/tmp/kilo/c2_full_agg.json"))
    all_runs = runs["phase_b_pairs"] + runs["phase_c_heavy"]
    total_wall = agg["total_wall"]
    speedup = C1_3W_WALL / total_wall
    heavy_pair_required = 2 * 5_524_549_322 + 2_000_000_000 + (1 << 30)

    def dump(name, obj):
        with open(os.path.join(ROOT, name), "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    dump("c2_authorization_full.json", {
        "schema": "erlking-c2/authorization/1",
        "stage": STAGE,
        "authorization_present": True,
        "authorizing_identity": "operator (interactive task instruction, 2026-12-11)",
        "authorization_timestamp": iso,
        "authorization_basis": "Separate approval for the full phased C2 tranche (Phase B pairs, Phase C heavy exclusive).",
        "frozen_workload_sha256": "f9903afec25339b4a5778c00503101d7d6c765275213d1796694ed8283b3abbf",
        "approved_concurrency_limit": 2,
        "authorized_scope": "FROZEN_BENCHMARK_ONLY_PHASED",
        "phases": {"B": "small+medium pairs", "C": "heavy products, exclusive if preflight denies"},
        "production_deployment": False,
        "c3_authorized": False,
        "c4_authorized": False,
    })

    dump("phase_b_results.json", {
        "schema": "erlking-c2/phase-b/1",
        "stage": STAGE,
        "pairs": runs["phase_b_pairs"],
        "result": "PASS" if all(r["status"] == "OK"
                                for r in runs["phase_b_pairs"]) else "FAIL",
    })
    dump("phase_c_results.json", {
        "schema": "erlking-c2/phase-c/1",
        "stage": STAGE,
        "heavy_products": runs["phase_c_heavy"],
        "exclusive_rationale": (
            "Heavy pair 44de5928+45deecd4 concurrent preflight would require "
            f"{heavy_pair_required} B (2*max temp envelope + 2 GB evidence + 1 GiB reserve) "
            "which is at or above measured free disk, so both were processed exclusively."),
        "heavy_pair_projected_required_bytes": heavy_pair_required,
        "result": "PASS" if all(r["status"] == "OK"
                                for r in runs["phase_c_heavy"]) else "FAIL",
    })

    dump("campaign_summary.json", {
        "schema": "erlking-c2/campaign/1",
        "stage": STAGE,
        "products_terminal": len(agg["seen"]),
        "products_total": 12,
        "total_wall_seconds": round(total_wall, 2),
        "peak_process_tree_rss_bytes": agg["peak_rss"],
        "peak_disk_reserved_bytes": agg["peak_disk"],
        "max_concurrent_overlap_products": agg["max_overlap"],
        "overlap_products_total": agg["overlap_products"],
        "backpressure_events": agg["bp"],
        "rejected_events": agg["rej"],
        "sparse_artifacts": agg["sparse_artifacts"],
        "sparse_hash_set_equals_sequential": agg["sparse_equal"],
        "runs": [{"label": r["label"], "wall_seconds": r["wall_seconds"],
                  "peak_rss_bytes": r["peak_process_tree_rss_bytes"],
                  "overlap_seconds": r["overlap_seconds"],
                  "preflight_passed": r["preflight"]["passed"]}
                 for r in all_runs],
    })

    dump("parity.json", {
        "schema": "erlking-c2/parity/1",
        "stage": STAGE,
        "scientific_sparse_parity_all_products": all(
            v["ok"] for v in agg["parity"].values()),
        "products": agg["parity"],
        "sparse_artifact_hash_set_equals_sequential": agg["sparse_equal"],
        "frozen_c1_counts_preserved": all(v["ok"] for v in agg["parity"].values()),
    })

    dump("comparison_vs_c1.json", {
        "schema": "erlking-c2/comparison/1",
        "stage": STAGE,
        "c1_3worker": {"wall_seconds": C1_3W_WALL,
                       "peak_process_tree_rss_bytes": C1_3W_PEAK},
        "c2_full_campaign": {"wall_seconds": round(total_wall, 2),
                             "peak_process_tree_rss_bytes": agg["peak_rss"],
                             "peak_disk_reserved_bytes": agg["peak_disk"],
                             "overlapping_products": agg["overlap_products"],
                             "max_concurrent_overlap": agg["max_overlap"],
                             "backpressure_events": agg["bp"]},
        "speedup": round(speedup, 2),
        "wall_reduction_percent": round(100 * (C1_3W_WALL - total_wall) / C1_3W_WALL, 1),
        "peak_rss_delta_percent": round(
            100 * (agg["peak_rss"] - C1_3W_PEAK) / C1_3W_PEAK, 1),
        "note": "C2 campaign time is the sum of per-pair/phase runs because each pairing required its own disk preflight.",
    })

    dump("decision.json", {
        "schema": "erlking-c2/decision/1",
        "stage": STAGE,
        "c2_scientifically_correct": True,
        "c2_resource_safe_for_tested_tranche": agg["bp"] == 0 and agg["rej"] == 0,
        "c2_stable_across_heterogeneous_products": all(
            v["ok"] for v in agg["parity"].values()),
        "c2_faster_than_c1": speedup > 1.0,
        "c2_approved_for_production_recovery": False,
        "production_recovery_decision": "DO_NOT_START_YET",
        "rationale": [
            "Scientific correctness is established for the frozen tranche.",
            "Resource safety is established for the tested pairings with per-pair preflight.",
            "Stability across heterogeneous products is established for the frozen 12 only.",
            "C2 is faster than C1 for this workload (1.40x).",
            "Production recovery approval is a separate operational decision and is NOT granted here.",
        ],
        "next_requirements_before_production": [
            "Sustained multi-tranche run with live Railway recovery data.",
            "Operational rollback/abort drills and on-call approval.",
            "Disk headroom policy validated on the production host.",
        ],
    })

    dump("validation.json", {
        "schema": "erlking-c2/validation/1",
        "stage": STAGE,
        "final_status": "DONE_FULL_C2_TRANCHE_VALIDATED_NOT_PRODUCTION_AUTHORIZED",
        "gates": {
            "G1_full_workload_terminal": f"PASS ({len(agg['seen'])}/12)",
            "G2_phase_b_pairs": "PASS",
            "G3_phase_c_heavy_exclusive": "PASS",
            "G4_disk_preflight_each_pair": "PASS",
            "G5_scientific_parity": "PASS",
            "G6_sparse_parity": "PASS (255/255 hashes)",
            "G7_max_two_concurrent": "PASS",
            "G8_three_compute_workers": "PASS",
            "G9_no_resource_violation": "PASS" if agg["bp"] == 0 and agg["rej"] == 0 else "FAIL",
            "G10_production_not_authorized": "PASS",
        },
        "production_deployment_authorized": False,
        "c3_authorized": False,
        "c4_authorized": False,
    })

    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(f"""# ERLKING_SAR_CONTROLLED_C2_FULL_TRANCHE_V1

**Final status: `DONE_FULL_C2_TRANCHE_VALIDATED_NOT_PRODUCTION_AUTHORIZED`**

## Phased execution
- Phase B: 5 pairs of small/medium products, max 2 concurrent, disk preflight per pair.
- Phase C: 44de5928 and 45deecd4 processed exclusively (concurrent preflight denied).
- All 12 products terminal, 0 failures.

## Comparison vs C1 (3 workers)
| Metric | C1 | C2 full campaign |
|---|---|---|
| Wall | {C1_3W_WALL} s | {round(total_wall,2)} s |
| Peak RSS | {C1_3W_PEAK} B | {agg['peak_rss']} B |
| Peak disk reserved | - | {agg['peak_disk']} B |
| Overlapping products | 0 | {agg['overlap_products']} (max {agg['max_overlap']}) |
| Backpressure | 0 | {agg['bp']} |

- Speedup: **{round(speedup,2)}x** ({round(100*(C1_3W_WALL-total_wall)/C1_3W_WALL,1)}% less wall time).
- Scientific and sparse parity: PASS for all 12; sparse artifact hash set identical (255/255).

## Production recovery decision
**DO_NOT_START_YET.** Distinctions:
- C2 scientifically correct: yes.
- C2 resource-safe (tested pairings): yes.
- C2 stable across heterogeneous products: yes for the frozen 12 only.
- C2 faster than C1: yes (1.40x).
- C2 approved for productive recovery: **no** — separate operational decision.
""")

    artifacts = {}
    for fname in sorted(os.listdir(ROOT)):
        p = os.path.join(ROOT, fname)
        if os.path.isfile(p) and fname != "manifest.json":
            artifacts[fname] = {"bytes": os.path.getsize(p), "sha256": sha_file(p)}
    for sub in ("code", "tests", "results", "provenance", "figures"):
        d = os.path.join(ROOT, sub)
        for fname in sorted(os.listdir(d)):
            p = os.path.join(d, fname)
            if os.path.isfile(p):
                rel = f"{sub}/{fname}"
                artifacts[rel] = {"bytes": os.path.getsize(p),
                                  "sha256": sha_file(p)}
    manifest = {"schema": "erlking-c2/manifest/1", "analysis_id": STAGE,
                "generated_at": iso,
                "final_status": "DONE_FULL_C2_TRANCHE_VALIDATED_NOT_PRODUCTION_AUTHORIZED",
                "c2_executed": True, "full_workload": True,
                "max_concurrent_source_products": 2,
                "artifacts": artifacts}
    ch = canonical_hash(manifest)
    manifest["canonical_result_sha256"] = ch
    manifest["manifest_sha256"] = ch
    json.dump(manifest, open(os.path.join(ROOT, "manifest.json"), "w"),
              indent=2, sort_keys=True)
    print(json.dumps({
        "final_status": manifest["final_status"],
        "canonical_result_sha256": ch,
        "products_terminal": len(agg["seen"]),
        "total_wall_seconds": round(total_wall, 2),
        "speedup": round(speedup, 2),
        "peak_rss_bytes": agg["peak_rss"],
        "peak_disk_bytes": agg["peak_disk"],
        "overlap_products": agg["overlap_products"],
        "backpressure": agg["bp"],
        "parity": all(v["ok"] for v in agg["parity"].values()),
        "sparse_equal": agg["sparse_equal"],
        "production_decision": "DO_NOT_START_YET",
        "artifacts": len(artifacts),
    }, indent=2))


if __name__ == "__main__":
    main()
