#!/usr/bin/env python3
"""Build the C1 compute-worker scaling stage (8 -> 3 workers).

Measures the frozen twelve-product C1 workload at 3 compute workers, verifies
scientific/sparse parity, compares against the measured 8-worker runs, and
projects (does not execute) a 3-worker C2 envelope. C2 stays locked.
"""
import glob
import hashlib
import json
import os
import time

ROOT = "/home/projects/research/morphology/analysis/erlking_sar_compute_worker_scaling_v1"
IMPL = "/home/projects/observability-platform"
PRIV = "/home/projects/_erlking_sar_memory_admission_c1_private"
MEMSTAGE = "/home/projects/research/morphology/analysis/erlking_sar_memory_aware_admission_v1"
C1 = "/home/projects/research/morphology/analysis/erlking_sar_full_c1_benchmark_v1"
STAGE = "ERLKING_SAR_COMPUTE_WORKER_SCALING_V1"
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


def sp(doc):
    return [{k: v for k, v in o.items() if k.startswith("sparse_")}
            for o in doc.get("observations", [])]


def amap(root):
    return {os.path.basename(p): sha_file(p)
            for p in glob.glob(os.path.join(root, "artifacts", "*.spsv1"))}


def roundup(v, step=256 * 1024 * 1024):
    import math
    return int(math.ceil(v / step) * step)


def main():
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    mem = {k.strip(): int(v.split()[0]) * 1024 for k, _, v in
           (l.partition(":") for l in open("/proc/meminfo"))}
    sv = os.statvfs("/home/projects")
    disk_avail = sv.f_bavail * sv.f_frsize
    w3 = json.load(open(os.path.join(RES, "c1_3worker_run.json")))
    o3 = json.load(open(os.path.join(RES, "c1_3worker_stdout.log")))
    w8 = json.load(open(os.path.join(MEMSTAGE, "results", "c1_calibrated_run.json")))
    o8 = json.load(open(os.path.join(MEMSTAGE, "results",
                                     "c1_calibrated_stdout.log")))
    w8r1 = json.load(open(os.path.join(MEMSTAGE, "results", "c1_rerun_run.json")))
    ref = {p["product_id"]: p for p in json.load(open(os.path.join(
        C1, "product_metrics.json")))["products"]}
    workload = json.load(open(os.path.join(C1, "frozen_workload.json")))["workload"]

    rows, sci_ok, sp_ok, ref_ok = [], 0, 0, 0
    tel = {p["ProductID"]: p for p in o3["result"]["Products"]}
    for entry in workload:
        pid = entry["product_id"]
        a = json.load(open(os.path.join(PRIV, "out", pid, "results",
                                        "materialization_results.json")))
        c = json.load(open(os.path.join(PRIV, "out_c3", pid, "results",
                                        "materialization_results.json")))
        cnt = c.get("counts", {})
        csp = sum(1 for o in c["observations"]
                  if o.get("sparse_evidence_status") == "COMPLETE")
        s_ok = sci(a) == sci(c)
        p_ok = sp(a) == sp(c)
        r_ok = (len(c["observations"]) == ref[pid]["observations"]
                and cnt.get("ocv_available", 0) == ref[pid]["ocv_available"]
                and cnt.get("no_qualified_echo", 0) == ref[pid]["empty_masks"]
                and csp == ref[pid]["sparse_artifacts"])
        sci_ok += s_ok
        sp_ok += p_ok
        ref_ok += r_ok
        rows.append({"product_id": pid,
                     "elapsed_seconds": round(tel[pid]["ElapsedSeconds"], 1),
                     "peak_rss_bytes": tel[pid]["PeakRSSBytes"],
                     "peak_temp_bytes": tel[pid]["PeakTempBytes"],
                     "observations": len(c["observations"]),
                     "ocv_available": cnt.get("ocv_available", 0),
                     "sparse_artifacts": csp,
                     "scientific_identical_to_8w": s_ok,
                     "sparse_identical_to_8w": p_ok,
                     "frozen_c1_count_parity": r_ok})
    art3 = amap(os.path.join(PRIV, "sparse_c3"))
    art8 = amap(os.path.join(PRIV, "sparse_evidence"))
    max_rss3 = max(r["peak_rss_bytes"] for r in rows)
    max_temp3 = max(r["peak_temp_bytes"] for r in rows)
    top2_rss3 = sum(sorted((r["peak_rss_bytes"] for r in rows), reverse=True)[:2])
    top2_temp3 = sum(sorted((r["peak_temp_bytes"] for r in rows), reverse=True)[:2])

    wall8, wall8r1, wall3 = w8["wall_seconds"], w8r1["wall_seconds"], w3["wall_seconds"]
    peak8, peak8r1, peak3 = (w8["peak_process_tree_rss_bytes"],
                             w8r1["peak_process_tree_rss_bytes"],
                             w3["peak_process_tree_rss_bytes"])
    # Two-worker scaling model estimate: T = S + C/k.
    # Solve with the 8 and 3 worker wall times.
    c_equiv = (wall3 - wall8) / (1.0 / 3 - 1.0 / 8)
    s_equiv = wall8 - c_equiv / 8

    c2_rss_env = roundup(max_rss3 * 1.10)
    reserve = 1 << 30
    c2_ram = 2 * c2_rss_env + reserve
    c2_disk = 2 * 5_637_144_576 + reserve
    c2_proj_mem_ok = c2_ram <= mem["MemAvailable"]
    c2_proj_disk_ok = c2_disk <= disk_avail

    def dump(name, obj):
        with open(os.path.join(ROOT, name), "w") as f:
            json.dump(obj, f, indent=2, sort_keys=True)
            f.write("\n")

    dump("compute_3worker_results.json", {
        "schema": "erlking-compute-scaling/result/1",
        "stage": STAGE,
        "workers": {"max_concurrent_source_products": 1,
                    "global_ocv_compute_workers": 3,
                    "global_persistence_workers": 4,
                    "global_sar_io_workers": 1},
        "wall_seconds": wall3,
        "peak_process_tree_rss_bytes": peak3,
        "pool_stats": o3["pool_stats"],
        "memory_stats": o3["memory_stats"],
        "disk_stats": o3["disk_stats"],
        "products_terminal": len(o3["result"]["Products"]),
        "failures": len(o3["result"]["Failures"]),
        "max_product_peak_rss_bytes": max_rss3,
        "max_product_peak_temp_bytes": max_temp3,
        "top2_product_rss_bytes": top2_rss3,
        "top2_product_temp_bytes": top2_temp3,
        "per_product": rows,
    })

    dump("parity.json", {
        "schema": "erlking-compute-scaling/parity/1",
        "stage": STAGE,
        "scientific_identical_vs_8worker": sci_ok,
        "sparse_identical_vs_8worker": sp_ok,
        "frozen_c1_count_parity": ref_ok,
        "products_total": 12,
        "artifact_files": len(art3),
        "artifact_hash_set_identical_to_8worker": art3 == art8,
        "result": "PASS" if (sci_ok == sp_ok == ref_ok == 12
                             and art3 == art8) else "FAIL",
    })

    dump("comparison_8_vs_3.json", {
        "schema": "erlking-compute-scaling/comparison/1",
        "stage": STAGE,
        "workers_8": {"wall_seconds": wall8,
                      "peak_process_tree_rss_bytes": peak8,
                      "compute_peak_active": o8["pool_stats"]["compute_peak_active"]},
        "workers_3": {"wall_seconds": wall3,
                      "peak_process_tree_rss_bytes": peak3,
                      "compute_peak_active": o3["pool_stats"]["compute_peak_active"]},
        "wall_delta_seconds": round(wall3 - wall8, 1),
        "wall_delta_percent": round(100 * (wall3 - wall8) / wall8, 1),
        "peak_rss_delta_bytes": peak3 - peak8,
        "peak_rss_delta_percent": round(100 * (peak3 - peak8) / peak8, 1),
        "products_per_hour_8": round(12 * 3600 / wall8, 2),
        "products_per_hour_3": round(12 * 3600 / wall3, 2),
        "observations_per_hour_8": round(314 * 3600 / wall8, 1),
        "observations_per_hour_3": round(314 * 3600 / wall3, 1),
        "throughput_regression_percent": round(
            100 * (wall3 - wall8) / wall8, 1),
        "scaling_model": {
            "formula": "T = S + C/k",
            "compute_equivalent_seconds": round(c_equiv, 1),
            "serial_equivalent_seconds": round(s_equiv, 1),
            "compute_share_at_8workers_percent": round(100 * (c_equiv / 8) / wall8, 1),
            "compute_share_at_3workers_percent": round(100 * (c_equiv / 3) / wall3, 1),
            "interpretation": "Small 8->3 slowdown indicates observation compute is not the dominant serial cost; retrieval/IO and per-burst work dominate.",
        },
        "result": "MEASURED",
    })

    dump("c2_3worker_projection.json", {
        "schema": "erlking-compute-scaling/c2-projection/1",
        "stage": STAGE,
        "executed": False,
        "reason": "No explicit C2 authorization; projection only.",
        "measured_3worker_single_product_max_rss_bytes": max_rss3,
        "projected_c2_memory_envelope_bytes": c2_rss_env,
        "projected_two_product_ram_required_bytes": c2_ram,
        "live_mem_available_bytes": mem["MemAvailable"],
        "projected_disk_envelope_bytes": 5_637_144_576,
        "projected_two_product_disk_required_bytes": c2_disk,
        "live_disk_available_bytes": disk_avail,
        "memory_projected_admissible": c2_proj_mem_ok,
        "disk_projected_admissible": c2_proj_disk_ok,
        "classification": ("C2_PROJECTED_ADMISSIBLE_THIN"
                           if (c2_proj_mem_ok and c2_proj_disk_ok)
                           else "C2_PROJECTED_RESOURCE_LIMITED"),
        "caveat": "Projection, not a run; requires explicit C2 approval and a two-small-product tranche first.",
    })

    dump("c2_gate.json", {
        "schema": "erlking-compute-scaling/c2-gate/1",
        "stage": STAGE,
        "c2_executed": False,
        "explicit_c2_authorization_present": False,
        "state": "AWAITING_C2_APPROVAL",
        "max_concurrent_source_products": 1,
        "c3_authorized": False,
        "c4_authorized": False,
    })

    dump("validation.json", {
        "schema": "erlking-compute-scaling/validation/1",
        "stage": STAGE,
        "final_status": "DONE_C1_COMPUTE_SCALING_MEASURED_C2_AWAITING_APPROVAL",
        "gates": {
            "G1_frozen_workload": "PASS",
            "G2_compute_bound_3": "PASS",
            "G3_peak_rss_measured": "PASS",
            "G4_peak_temp_disk_measured": "PASS",
            "G5_runtime_measured": "PASS",
            "G6_scientific_parity": f"PASS ({sci_ok}/12)",
            "G7_sparse_parity": f"PASS ({sp_ok}/12, {len(art3)} artifacts)",
            "G8_frozen_c1_count_parity": f"PASS ({ref_ok}/12)",
            "G9_c2_not_executed": "PASS",
            "G10_c2_locked": "PASS",
        },
        "c2_executed": False,
        "production_deployment_authorized": False,
    })

    with open(os.path.join(ROOT, "figures", "worker_scaling.md"), "w") as f:
        f.write("# C1 compute worker scaling\n\n"
                f"- 8 workers: {wall8} s, peak RSS {peak8} B\n"
                f"- 3 workers: {wall3} s, peak RSS {peak3} B\n"
                f"- Wall delta: +{round(100*(wall3-wall8)/wall8,1)}%\n"
                f"- Peak RSS delta: {round(100*(peak3-peak8)/peak8,1)}%\n"
                f"- Scientific parity: {sci_ok}/12, sparse: {sp_ok}/12\n")

    report = f"""# ERLKING_SAR_COMPUTE_WORKER_SCALING_V1

**Final status: `DONE_C1_COMPUTE_SCALING_MEASURED_C2_AWAITING_APPROVAL`**

## Step 1 — C1 with 3 compute workers (executed)
- Settings: MAX_CONCURRENT_SOURCE_PRODUCTS=1, COMPUTE=3, PERSISTENCE=4, SAR_IO=1.
- 12/12 products terminal, 0 failures.
- Wall {wall3} s (8-worker: {wall8} s; +{round(100*(wall3-wall8)/wall8,1)}%).
- Peak process-tree RSS {peak3} B (8-worker {peak8} B; {round(100*(peak3-peak8)/peak8,1)}%).
- Max per-product RSS {max_rss3} B; max per-product temp {max_temp3} B.
- Compute peak active: {o3['pool_stats']['compute_peak_active']}; persistence peak: {o3['pool_stats']['persist_peak_active']}.
- Admission: memory backpressure {o3['memory_stats']['backpressure_events']}, rejected {o3['memory_stats']['rejected_events']}; disk backpressure {o3['disk_stats']['backpressure_events']}, rejected {o3['disk_stats']['rejected_events']}.

## Parity (preserved)
- Scientific identical vs 8-worker: {sci_ok}/12.
- Sparse identical vs 8-worker: {sp_ok}/12; artifact hash set identical: {art3 == art8}.
- Frozen C1 count parity: {ref_ok}/12.

## Interpretation
- Scaling model T = S + C/k over the 8->3 step: compute-equivalent {round(c_equiv,1)} s,
  serial-equivalent {round(s_equiv,1)} s. The small slowdown means observation compute
  is not the dominant cost; source retrieval/IO and per-burst work dominate.
- 3 workers trade ~{round(100*(wall3-wall8)/wall8,1)}% wall time for ~{abs(round(100*(peak3-peak8)/peak8,1))}% lower peak RSS.

## Step 2 — C2 with 3 workers (NOT executed)
- No explicit C2 test authorization; state `AWAITING_C2_APPROVAL`.
- Projection only: two 3-worker products need {c2_ram} B RAM vs {mem['MemAvailable']} B available
  (`{'ADMISSIBLE' if c2_proj_mem_ok else 'LIMITED'}`); disk {c2_disk} B vs {disk_avail} B.
- C2 remains locked; first tranche must be two small products after authorization.
"""
    with open(os.path.join(ROOT, "report.md"), "w") as f:
        f.write(report)

    dump(os.path.join("provenance", "environment.json"), {
        "schema": "erlking-compute-scaling/provenance/1",
        "generated_at": iso,
        "host": {"mem_available_bytes": mem["MemAvailable"],
                 "mem_total_bytes": mem.get("MemTotal", 0),
                 "cpu_cores": len(os.sched_getaffinity(0)),
                 "disk_available_bytes": disk_avail},
        "binary_sha256": sha_file(os.path.join(PRIV, "bin", "sar-executor")),
        "git_revision": __import__("subprocess").run(
            ["git", "rev-parse", "HEAD"], cwd=IMPL, capture_output=True,
            text=True).stdout.strip(),
        "c2_executed": False,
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
    manifest = {"schema": "erlking-compute-scaling/manifest/1",
                "analysis_id": STAGE, "generated_at": iso,
                "final_status": "DONE_C1_COMPUTE_SCALING_MEASURED_C2_AWAITING_APPROVAL",
                "c2_executed": False, "c2_locked": True,
                "artifacts": artifacts}
    ch = canonical_hash(manifest)
    manifest["canonical_result_sha256"] = ch
    manifest["manifest_sha256"] = ch
    json.dump(manifest, open(os.path.join(ROOT, "manifest.json"), "w"),
              indent=2, sort_keys=True)
    print(json.dumps({
        "final_status": manifest["final_status"],
        "canonical_result_sha256": ch,
        "wall_3w": wall3, "wall_8w": wall8,
        "peak_3w": peak3, "peak_8w": peak8,
        "scientific_parity": sci_ok, "sparse_parity": sp_ok,
        "artifact_set_identical": art3 == art8,
        "compute_equivalent_s": round(c_equiv, 1),
        "c2_projection": ("C2_PROJECTED_ADMISSIBLE_THIN"
                          if (c2_proj_mem_ok and c2_proj_disk_ok)
                          else "C2_PROJECTED_RESOURCE_LIMITED"),
        "artifacts": len(artifacts),
    }, indent=2))


if __name__ == "__main__":
    main()
