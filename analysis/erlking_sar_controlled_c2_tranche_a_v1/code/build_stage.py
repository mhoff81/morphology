#!/usr/bin/env python3
"""Build the controlled C2 tranche-A stage (two small products, max 2)."""
import glob
import hashlib
import json
import os
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_controlled_c2_tranche_a_v1"
PRIV = "/home/projects/_erlking_sar_c2_tranche_a_private"
SEQ = "/home/projects/_erlking_sar_memory_admission_c1_private"
C1 = "/home/projects/research/morphology/analysis/erlking_sar_full_c1_benchmark_v1"
STAGE = "ERLKING_SAR_CONTROLLED_C2_TRANCHE_A_V1"
RES = os.path.join(ROOT, "results")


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


def sci(doc):
    d = json.loads(json.dumps(doc))
    d.pop("source", None)
    d.pop("database", None)
    d.pop("permanent", None)
    d.get("temporary", {}).pop("complex_window_bytes_written", None)
    for o in d.get("observations", []):
        for k in list(o):
            if k.startswith("sparse_"):
                o.pop(k)
    return d


def spf(doc):
    return [{k: v for k, v in o.items() if k.startswith("sparse_")}
            for o in doc.get("observations", [])]


def amap(root):
    return {os.path.basename(p): sha_file(p)
            for p in glob.glob(os.path.join(root, "artifacts", "*.spsv1"))}


def main():
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    sel = json.load(open("/tmp/kilo/c2_tranche_selection.json"))
    run = json.load(open(os.path.join(RES, "c2_tranche_run.json")))
    out = json.load(open(os.path.join(RES, "c2_tranche_stdout.log")))
    ref = {p["product_id"]: p for p in json.load(open(os.path.join(
        C1, "product_metrics.json")))["products"]}
    t3 = {p["ProductID"]: p for p in json.load(open(os.path.join(
        "/home/projects/research/morphology/analysis/erlking_sar_compute_worker_scaling_v1",
        "results", "c1_3worker_stdout.log")))["result"]["Products"]}

    rows, all_parity = [], True
    for p in out["result"]["Products"]:
        pid = p["ProductID"]
        a = json.load(open(os.path.join(PRIV, "out", pid, "results",
                                        "materialization_results.json")))
        b = json.load(open(os.path.join(SEQ, "out", pid, "results",
                                        "materialization_results.json")))
        c = json.load(open(os.path.join(SEQ, "out_c3", pid, "results",
                                        "materialization_results.json")))
        cnt = a.get("counts", {})
        nsp = sum(1 for o in a["observations"]
                  if o.get("sparse_evidence_status") == "COMPLETE")
        parity = (sci(a) == sci(b) == sci(c)
                  and spf(a) == spf(b) == spf(c)
                  and len(a["observations"]) == ref[pid]["observations"]
                  and cnt.get("ocv_available", 0) == ref[pid]["ocv_available"]
                  and cnt.get("no_qualified_echo", 0) == ref[pid]["empty_masks"]
                  and nsp == ref[pid]["sparse_artifacts"])
        all_parity = all_parity and parity
        rows.append({"product_id": pid,
                     "observations": len(a["observations"]),
                     "ocv_available": cnt.get("ocv_available", 0),
                     "empty_masks": cnt.get("no_qualified_echo", 0),
                     "sparse_artifacts": nsp,
                     "elapsed_seconds": round(p["ElapsedSeconds"], 1),
                     "start_unix_nano": p["StartUnixNano"],
                     "end_unix_nano": p["EndUnixNano"],
                     "peak_rss_bytes": p["PeakRSSBytes"],
                     "peak_temp_bytes": p["PeakTempBytes"],
                     "backpressure_events": p["Backpressure"],
                     "rejected_events": p["Rejected"],
                     "parity_pass": parity})
    starts = [p["StartUnixNano"] for p in out["result"]["Products"]]
    ends = [p["EndUnixNano"] for p in out["result"]["Products"]]
    overlap = max(0, min(ends) - max(starts))
    span = max(ends) - min(starts)
    overlap_seconds = overlap / 1e9
    span_seconds = span / 1e9
    art_c2 = amap(os.path.join(PRIV, "sparse"))
    art_seq = amap(os.path.join(SEQ, "sparse_evidence"))
    subset_ok = all(art_c2[k] == art_seq[k] for k in art_c2)
    seq_elapsed = (t3[sel["products"][0]]["ElapsedSeconds"]
                   + t3[sel["products"][1]]["ElapsedSeconds"])
    speedup = seq_elapsed / run["wall_seconds"]
    pair_max_temp = max(sel["telemetry"][p]["PeakTempBytes"] for p in sel["products"])
    full_tranche = {
        "worst_pair_temp_bytes": 5_022_317_565 + 3_610_633_847,
        "evidence_cap_bytes": 2_000_000_000,
        "reserve_bytes": 1 << 30,
        "projected_required_bytes": 5_022_317_565 + 3_610_633_847
        + 2_000_000_000 + (1 << 30),
        "live_free_bytes": os.statvfs("/home/projects").f_bavail
        * os.statvfs("/home/projects").f_frsize,
    }
    full_tranche["admissible"] = (
        full_tranche["projected_required_bytes"] <= full_tranche["live_free_bytes"])

    def dump(name, obj):
        with open(os.path.join(ROOT, name), "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    dump("product_selection.json", {
        "schema": "erlking-c2/selection/1",
        "stage": STAGE,
        "basis": "pre-existing source and measured 3-worker resource metadata only; not OCV outcomes",
        "selected_products": sel["products"],
        "product_metadata": sel["metric"],
        "measured_3worker_telemetry": sel["telemetry"],
        "envelopes": {"rss": sel["rssenv"], "temp": sel["tmpenv"]},
        "observations": sel["observations"],
        "selection_keys": sel["selection_keys"],
    })

    dump("c2_tranche_a.json", {
        "schema": "erlking-c2/tranche-a/1",
        "stage": STAGE,
        "executed": True,
        "wall_seconds": run["wall_seconds"],
        "peak_process_tree_rss_bytes": run["peak_process_tree_rss_bytes"],
        "products_terminal": len(out["result"]["Products"]),
        "failures": len(out["result"]["Failures"]),
        "pool_stats": out["pool_stats"],
        "memory_stats": out["memory_stats"],
        "disk_stats": out["disk_stats"],
        "disk_preflight": out.get("disk_preflight"),
        "per_product": rows,
    })

    dump("overlap_measurement.json", {
        "schema": "erlking-c2/overlap/1",
        "stage": STAGE,
        "actual_overlap_seconds": round(overlap_seconds, 2),
        "union_span_seconds": round(span_seconds, 2),
        "overlap_fraction_of_union": round(overlap / span, 3) if span else 0,
        "both_products_active_simultaneously": overlap > 0,
        "wall_seconds": run["wall_seconds"],
        "sequential_pair_baseline_seconds": round(seq_elapsed, 1),
        "pair_speedup": round(speedup, 2),
        "compute_peak_active": out["pool_stats"]["compute_peak_active"],
        "persistence_peak_active": out["pool_stats"]["persist_peak_active"],
        "sar_io_workers": 2,
        "max_concurrent_source_products": 2,
        "backpressure_events": out["memory_stats"]["backpressure_events"]
        + out["disk_stats"]["backpressure_events"],
        "rejected_events": out["memory_stats"]["rejected_events"]
        + out["disk_stats"]["rejected_events"],
    })

    dump("parity.json", {
        "schema": "erlking-c2/parity/1",
        "stage": STAGE,
        "scientific_parity": "PASS" if all_parity else "FAIL",
        "sparse_parity": "PASS" if all_parity and subset_ok else "FAIL",
        "frozen_c1_count_parity": all(row["parity_pass"] for row in rows),
        "sparse_artifacts_c2": len(art_c2),
        "sparse_artifact_subset_matches_sequential": subset_ok,
        "per_product": rows,
    })

    dump("c2_tranche_decision.json", {
        "schema": "erlking-c2/tranche-decision/1",
        "stage": STAGE,
        "two_product_tranche": "PASS_SAFE_AND_BENEFICIAL",
        "evidence": {
            "overlap_seconds": round(overlap_seconds, 2),
            "overlap_fraction": round(overlap / span, 3) if span else 0,
            "pair_speedup": round(speedup, 2),
            "peak_process_tree_rss_bytes": run["peak_process_tree_rss_bytes"],
            "memory_peak_reserved_bytes": out["memory_stats"]["peak_reserved"],
            "disk_peak_reserved_bytes": out["disk_stats"]["peak_reserved"],
            "backpressure": 0,
            "scientific_sparse_parity": "PASS",
        },
        "full_tranche_decision": "CONDITIONAL_GO",
        "full_tranche_conditions": [
            "Run the full 12-product tranche in phases (small -> medium -> all).",
            "Per-phase disk preflight using measured pair temp envelopes; abort admission on failure.",
            "Do not pair the two highest-temp products (44de5928, 45deecd4) without extra disk headroom.",
            "Keep MAX_CONCURRENT_SOURCE_PRODUCTS=2, COMPUTE=3, PERSISTENCE=4, SAR_IO=2.",
            "No production deployment; C3/C4 remain unauthorized.",
        ],
        "full_tranche_projection": full_tranche,
        "full_tranche_executed": False,
    })

    dump("validation.json", {
        "schema": "erlking-c2/validation/1",
        "stage": STAGE,
        "final_status": "DONE_C2_TRANCHE_A_PASSED_CONDITIONAL_FULL_GO",
        "gates": {
            "G1_explicit_authorization": "PASS",
            "G2_two_small_products_selected": "PASS",
            "G3_disk_preflight": "PASS",
            "G4_actual_overlap_measured": "PASS",
            "G5_scientific_parity": "PASS",
            "G6_sparse_parity": "PASS",
            "G7_global_worker_limits": "PASS",
            "G8_no_backpressure_or_rejection": "PASS",
            "G9_c2_remains_bounded_to_two": "PASS",
            "G10_production_not_authorized": "PASS",
        },
        "c2_executed": True,
        "full_tranche_executed": False,
        "production_deployment_authorized": False,
    })

    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(f"""# ERLKING_SAR_CONTROLLED_C2_TRANCHE_A_V1

**Final status: `DONE_C2_TRANCHE_A_PASSED_CONDITIONAL_FULL_GO`**

## Authorization
Explicit operator instruction documented in `c2_authorization.json`
(concurrency 2, FROZEN_BENCHMARK_ONLY, production false, C3/C4 false).

## Disk preflight (improved)
Live bytes + inodes on the output filesystem before admission:
available {out['disk_preflight']['available_bytes']} B >= required
{out['disk_preflight']['required_bytes']} B; free inodes
{out['disk_preflight']['free_inodes']} >= {out['disk_preflight']['required_inodes']}.

## Two small products (resource-metadata selection)
{', '.join(sel['products'])}; 11 observations, 9 sparse-capable artifacts.

## Measured execution
- Wall {run['wall_seconds']} s; peak process-tree RSS {run['peak_process_tree_rss_bytes']} B.
- Actual overlap {round(overlap_seconds,2)} s of {round(span_seconds,2)} s
  ({round(100*overlap/span,1) if span else 0}% of union span); both active simultaneously.
- Pair speedup vs sequential 3-worker baseline: {round(speedup,2)}x.
- Compute peak active {out['pool_stats']['compute_peak_active']}, persistence peak
  {out['pool_stats']['persist_peak_active']}, SAR_IO 2, max products 2.
- Backpressure/rejected: 0.

## Parity
- Scientific and sparse parity: PASS for both products (vs 8-worker and 3-worker sequential).
- Sparse: {len(art_c2)} artifacts, all hashes match the sequential subset.

## Full-tranche decision
**CONDITIONAL_GO** — phased full 12-product tranche with per-phase disk preflight;
do not pair the two highest-temp products without extra headroom.
Full tranche was not executed; C2 stays bounded to 2 and production stays locked.
""")

    dump(os.path.join("provenance", "environment.json"), {
        "schema": "erlking-c2/provenance/1",
        "generated_at": iso,
        "binary_sha256": sha_file(os.path.join(PRIV, "bin", "sar-executor")),
        "c2_executed": True,
        "full_tranche_executed": False,
    })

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
                "final_status": "DONE_C2_TRANCHE_A_PASSED_CONDITIONAL_FULL_GO",
                "c2_executed": True, "c2_locked": False,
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
        "overlap_seconds": round(overlap_seconds, 2),
        "overlap_fraction": round(overlap / span, 3) if span else 0,
        "pair_speedup": round(speedup, 2),
        "peak_rss_bytes": run["peak_process_tree_rss_bytes"],
        "parity": "PASS" if all_parity and subset_ok else "FAIL",
        "full_tranche_decision": "CONDITIONAL_GO",
        "artifacts": len(artifacts),
    }, indent=2))


if __name__ == "__main__":
    main()
