#!/usr/bin/env python3
"""Execute the phased full C2 tranche (Phase B pairs, Phase C heavy exclusive).

Each pairing gets a live disk preflight; execution stops on any resource or
parity violation. All twelve frozen products must terminate.
"""
import json
import math
import os
import subprocess
import sys
import time

S = "/home/projects/research/morphology/analysis/erlking_sar_controlled_c2_full_tranche_v1"
PRIV = "/home/projects/_erlking_sar_c2_full_private"
C1 = "/home/projects/research/morphology/analysis/erlking_sar_full_c1_benchmark_v1"
SEQ = "/home/projects/_erlking_sar_memory_admission_c1_private"
PROFILE = S + "/code/run_profile_tree.py"
SIDECAR = "/home/projects/observability-platform/sar/materializer/sparse_artifact_producer.py"
BIN = PRIV + "/bin/sar-executor"
STAGE = "ERLKING_SAR_CONTROLLED_C2_FULL_TRANCHE_V1"
RES = S + "/results"
HEAVY = ["44de5928-d7d7-49b4-a60d-0651911598ed",
         "45deecd4-73cb-470c-adda-66a3cd36502e"]
RESERVE = 1 << 30
EVIDENCE = 2_000_000_000
STEP = 256 * 1024 * 1024


def roundup(v):
    return int(math.ceil(v / STEP) * STEP)


def build_manifest(products, max_products, sar_io, execution_id):
    work = {p["product_id"]: p for p in json.load(
        open(C1 + "/frozen_workload.json"))["workload"]}
    src, jobs, sel = [], [], set()
    for pid in products:
        plan = json.load(open(work[pid]["plan"]))
        src.append({"product_id": pid, "plan_path": work[pid]["plan"],
                    "acquisition_id": ""})
        index = 0
        for b in plan.get("bursts", []):
            for o in b.get("observations", []):
                index += 1
                jobs.append({"observation_id": f"{pid}:{index}",
                             "product_id": pid, "asset_id": o["asset_id"],
                             "acquisition_id": o["acquisition_id"],
                             "observation_geometry_id": o["observation_geometry_id"],
                             "scientific_contract_version": "OCV_V2"})
                sel.add("|".join([o["asset_id"], o["acquisition_id"],
                                  o["observation_geometry_id"]]))
    manifest = {
        "schema": "erlking-sar-execution-manifest/1",
        "execution_id": execution_id, "manifest_version": "1",
        "source_products": src, "observation_jobs": jobs,
        "scientific_contracts": {"OCV": "OCV_V2"},
        "resource_limits": {"max_concurrent_source_products": max_products,
                            "global_sar_io_workers": sar_io,
                            "global_ocv_compute_workers": 3,
                            "global_persistence_workers": 4,
                            "queue_capacity": 32},
        "output_root": PRIV + "/out", "checkpoint_root": PRIV + "/ckpt",
        "evidence_policy": {"mode": "BEST_EFFORT",
                            "max_durable_evidence_bytes": EVIDENCE},
        "source_provenance": "frozen C1 workload; full phased C2 tranche",
    }
    return manifest, sorted(sel), len(jobs)


def preflight(max_products, temp_env):
    sv = os.statvfs("/home/projects")
    required = max_products * temp_env + EVIDENCE + RESERVE
    inodes = max_products * 100_000
    return {"available_bytes": sv.f_bavail * sv.f_frsize,
            "free_inodes": sv.f_ffree, "required_bytes": required,
            "required_inodes": inodes,
            "passed": sv.f_bavail * sv.f_frsize >= required
            and sv.f_ffree >= inodes}


def run(label, products, max_products, sar_io, exec_id):
    t3 = {p["ProductID"]: p for p in json.load(open(
        "/home/projects/research/morphology/analysis/erlking_sar_compute_worker_scaling_v1/results/c1_3worker_stdout.log"
    ))["result"]["Products"]}
    rss_env = max(roundup(t3[p]["PeakRSSBytes"] * 1.10) for p in products)
    temp_env = max(roundup(t3[p]["PeakTempBytes"] * 1.10) for p in products)
    pf = preflight(max_products, temp_env)
    if not pf["passed"]:
        return {"label": label, "status": "PREFLIGHT_FAILED", "preflight": pf,
                "products": products, "temp_env": temp_env, "rss_env": rss_env}
    manifest, selection, nobs = build_manifest(products, max_products,
                                                sar_io, exec_id)
    mpath = PRIV + f"/manifest_{label}.json"
    spath = PRIV + f"/selection_{label}.json"
    json.dump(manifest, open(mpath, "w"), indent=2)
    json.dump(selection, open(spath, "w"), indent=2)
    ram = int(open("/proc/meminfo").read().split("MemAvailable:")[1].split()[0]) * 1024
    disk = os.statvfs("/home/projects").f_bavail * os.statvfs("/home/projects").f_frsize
    cmd = ["python3", PROFILE, "--output", f"{RES}/{label}_run.json",
           "--stdout", f"{RES}/{label}_stdout.log", "--stderr",
           f"{RES}/{label}_stderr.log", "--env-file",
           "/home/projects/erlking_mvp/.env", "--sample-seconds", "0.2", "--",
           BIN, "--manifest", mpath, "--sparse-enabled", "--sparse-root",
           PRIV + "/sparse", "--sparse-sidecar", SIDECAR,
           "--sparse-selection", spath, "--available-ram", str(ram),
           "--free-disk", str(disk), "--envelope-rss", str(rss_env),
           "--envelope-temp", str(temp_env)]
    if max_products > 1:
        cmd.append("--authorize-c2")
    started = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    run_json = json.load(open(f"{RES}/{label}_run.json"))
    stdout = json.load(open(f"{RES}/{label}_stdout.log"))
    prods = stdout["result"]["Products"]
    starts = [p["StartUnixNano"] for p in prods]
    ends = [p["EndUnixNano"] for p in prods]
    overlap = max(0, min(ends) - max(starts)) / 1e9 if len(prods) > 1 else 0.0
    record = {"label": label, "status": "OK" if run_json["returncode"] == 0
              and not stdout["result"]["Failures"] else "FAILED",
              "products": products, "observations": nobs,
              "max_products": max_products, "sar_io": sar_io,
              "wall_seconds": run_json["wall_seconds"],
              "peak_process_tree_rss_bytes": run_json["peak_process_tree_rss_bytes"],
              "overlap_seconds": round(overlap, 2),
              "preflight": pf, "rss_env": rss_env, "temp_env": temp_env,
              "pool_stats": stdout["pool_stats"],
              "memory_stats": stdout["memory_stats"],
              "disk_stats": stdout["disk_stats"],
              "disk_preflight": stdout.get("disk_preflight"),
              "per_product": prods,
              "failures": stdout["result"]["Failures"]}
    print(json.dumps({k: record[k] for k in
                      ("label", "status", "wall_seconds",
                       "peak_process_tree_rss_bytes", "overlap_seconds")}))
    return record


def main():
    for d in ("out", "ckpt", "sparse", "bin"):
        os.makedirs(PRIV + "/" + d, exist_ok=True)
    t3 = {p["ProductID"]: p for p in json.load(open(
        "/home/projects/research/morphology/analysis/erlking_sar_compute_worker_scaling_v1/results/c1_3worker_stdout.log"
    ))["result"]["Products"]}
    phase_b = [p for p in t3 if p not in HEAVY]
    phase_b.sort(key=lambda p: (t3[p]["PeakRSSBytes"], p))
    pairs = [phase_b[i:i + 2] for i in range(0, len(phase_b), 2)]
    results = {"phase_b_pairs": [], "phase_c_heavy": [], "stopped": None}
    for i, pair in enumerate(pairs, 1):
        rec = run(f"phaseB_pair{i}", sorted(pair), 2, 2,
                  f"exec:c2-full:phaseB:pair{i}")
        results["phase_b_pairs"].append(rec)
        if rec["status"] != "OK":
            results["stopped"] = f"phaseB_pair{i}:{rec['status']}"
            break
    if results["stopped"] is None:
        for pid in HEAVY:
            rec = run(f"phaseC_{pid[:8]}", [pid], 1, 1,
                      f"exec:c2-full:phaseC:{pid[:8]}")
            results["phase_c_heavy"].append(rec)
            if rec["status"] != "OK":
                results["stopped"] = f"phaseC_{pid[:8]}:{rec['status']}"
                break
    json.dump(results, open(RES + "/campaign_runs.json", "w"), indent=2,
              sort_keys=True)
    print("campaign_stopped", results["stopped"])


if __name__ == "__main__":
    main()
