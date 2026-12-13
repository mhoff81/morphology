#!/usr/bin/env python3
"""Resumable recovery endurance runner. Survives client close when launched
persistent. State is written atomically after every step."""
import glob, json, math, os, signal, subprocess, sys, time, hashlib

S = "/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_endurance_v1"
IMPL = "/home/projects/observability-platform"
PRIV = "/home/projects/_erlking_sar_c2_operational_readiness_private/endurance"
BIN = "/home/projects/_erlking_sar_c2_operational_readiness_private/bin/sar-executor"
PROFILE = S + "/code/run_profile_tree.py"
SIDECAR = IMPL + "/sar/materializer/sparse_artifact_producer.py"
RES = S + "/results"
PLANROOT = "/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans"
WORKLOAD = "/home/projects/research/morphology/analysis/erlking_sar_c2_recovery_operational_readiness_v1/operational_workload.json"
STATE = os.environ.get("ENDURANCE_STATE", PRIV + "/state.json")
STATUS = os.environ.get("ENDURANCE_STATUS", S + "/results/endurance_status.json")
SKIP_DRILLS = os.environ.get("ENDURANCE_SKIP_DRILLS") == "1"
ENV_RSS = 5905580032
ENV_TEMP = 5637144576
STEP = 256 * 1024 * 1024
EVIDENCE = 2_000_000_000
RESERVE = 1 << 30
BASE = PRIV + "/baseline"
C2 = PRIV + "/c2"
CKPT_BASE = PRIV + "/ckpt_baseline"
CKPT_C2 = PRIV + "/ckpt_c2"
SPARSE_BASE = PRIV + "/sparse_baseline"
SPARSE_C2 = PRIV + "/sparse_c2"


def tag(pid):
    return pid[:8] + "-" + pid[-4:]


def roundup(v):
    return int(math.ceil(v / STEP) * STEP)


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"products": {}, "pairs": {}, "drills": {}, "started": time.time()}


def save_state(st):
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w"), indent=2, sort_keys=True)
    os.replace(tmp, STATE)


def write_status(st, phase, message):
    payload = {"phase": phase, "message": message, "updated": time.time(),
               "products": st["products"], "pairs": st["pairs"], "drills": st["drills"]}
    tmp = STATUS + ".tmp"
    json.dump(payload, open(tmp, "w"), indent=2, sort_keys=True)
    os.replace(tmp, STATUS)


def build_manifest(products, maxp, sario, execid, out, ckpt):
    src, jobs, sel = [], [], set()
    for pid in products:
        plan = json.load(open(f"{PLANROOT}/{pid}.json"))
        src.append({"product_id": pid, "plan_path": f"{PLANROOT}/{pid}.json", "acquisition_id": ""})
        i = 0
        for b in plan.get("bursts", []):
            for o in b.get("observations", []):
                i += 1
                jobs.append({"observation_id": f"{pid}:{i}", "product_id": pid,
                             "asset_id": o["asset_id"], "acquisition_id": o["acquisition_id"],
                             "observation_geometry_id": o["observation_geometry_id"],
                             "scientific_contract_version": "OCV_V2"})
                sel.add("|".join([o["asset_id"], o["acquisition_id"], o["observation_geometry_id"]]))
    m = {"schema": "erlking-sar-execution-manifest/1", "execution_id": execid,
         "manifest_version": "1", "source_products": src, "observation_jobs": jobs,
         "scientific_contracts": {"OCV": "OCV_V2"},
         "resource_limits": {"max_concurrent_source_products": maxp, "global_sar_io_workers": sario,
                             "global_ocv_compute_workers": 3, "global_persistence_workers": 4,
                             "queue_capacity": 32},
         "output_root": out, "checkpoint_root": ckpt,
         "evidence_policy": {"mode": "BEST_EFFORT", "max_durable_evidence_bytes": EVIDENCE},
         "source_provenance": "recovery endurance run"}
    return m, sorted(sel), len(jobs)


def classify(text):
    for t in ("SOURCE_RETRIEVAL_FAILED", "SOURCE_IDENTITY_MISMATCH", "ANNOTATION_INVALID",
              "BURST_RESOLUTION_FAILED", "SUPPORT_INVALID", "SUPPORT_INCOMPLETE",
              "RESOURCE_LIMIT_EXCEEDED", "CHECKPOINT_INVALID", "EVIDENCE_PERSISTENCE_FAILED",
              "EVIDENCE_BUDGET_EXCEEDED", "CANCELLED"):
        if t in text:
            return t
    return "TECHNICAL_FAILURE"


def run(label, products, maxp, sario, out, ckpt, sparse, rssenv, tmpenv, interrupt_after=None):
    m, sel, nobs = build_manifest(products, maxp, sario, f"exec:endurance:{label}", out, ckpt)
    mp = f"{PRIV}/manifest_{label}.json"
    sp = f"{PRIV}/selection_{label}.json"
    json.dump(m, open(mp, "w"), indent=2)
    json.dump(sel, open(sp, "w"), indent=2)
    ram = int(open("/proc/meminfo").read().split("MemAvailable:")[1].split()[0]) * 1024
    sv = os.statvfs("/home/projects")
    disk = sv.f_bavail * sv.f_frsize
    cmd = ["python3", PROFILE, "--output", f"{RES}/{label}_run.json", "--stdout",
           f"{RES}/{label}_stdout.log", "--stderr", f"{RES}/{label}_stderr.log",
           "--env-file", "/home/projects/erlking_mvp/.env", "--sample-seconds", "0.25", "--",
           BIN, "--manifest", mp, "--sparse-enabled", "--sparse-root", sparse,
           "--sparse-sidecar", SIDECAR, "--sparse-selection", sp,
           "--available-ram", str(ram), "--free-disk", str(disk),
           "--envelope-rss", str(rssenv), "--envelope-temp", str(tmpenv)]
    if maxp > 1:
        cmd.append("--authorize-c2")
    if interrupt_after:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(interrupt_after)
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        time.sleep(2)
        return {"label": label, "interrupted": True, "products": products}
    subprocess.run(cmd, capture_output=True, text=True)
    rj = json.load(open(f"{RES}/{label}_run.json"))
    raw = open(f"{RES}/{label}_stdout.log").read().strip()
    o = json.loads(raw) if raw else {}
    err = open(f"{RES}/{label}_stderr.log").read().strip()
    return {"label": label, "products": products, "observations": nobs, "max_products": maxp,
            "returncode": rj["returncode"], "wall_seconds": rj["wall_seconds"],
            "peak_process_tree_rss_bytes": rj["peak_process_tree_rss_bytes"],
            "pool_stats": o.get("pool_stats"), "memory_stats": o.get("memory_stats"),
            "disk_stats": o.get("disk_stats"), "disk_preflight": o.get("disk_preflight"),
            "per_product": o.get("result", {}).get("Products", []),
            "failures": o.get("result", {}).get("Failures", {}), "stderr": err}


def plan_observations(pid):
    plan = json.load(open(f"{PLANROOT}/{pid}.json"))
    keys = set()
    for b in plan.get("bursts", []):
        for o in b.get("observations", []):
            keys.add("|".join([o["asset_id"], o["acquisition_id"], o["observation_geometry_id"]]))
    return len(keys)


def _sci(doc):
    d = json.loads(json.dumps(doc))
    d.pop("source", None); d.pop("database", None); d.pop("permanent", None)
    d.get("temporary", {}).pop("complex_window_bytes_written", None)
    for o in d.get("observations", []):
        for k in list(o):
            if k.startswith("sparse_"):
                o.pop(k)
    return d


def _spf(doc):
    return [{k: v for k, v in o.items() if k.startswith("sparse_")}
            for o in doc.get("observations", [])]


def _files_digest(root):
    out = {}
    for sub in ("supports", "masks", "observations"):
        for path in glob.glob(f"{root}/{sub}/*"):
            if os.path.isfile(path):
                out[f"{sub}/{os.path.basename(path)}"] = hashlib.sha256(
                    open(path, "rb").read()).hexdigest()
    return out


def _sparse_files(root, ids):
    out = {}
    for eid in ids:
        name = eid.replace(":", "_")
        path = f"{root}/artifacts/{name}.spsv1"
        if os.path.exists(path):
            out[eid] = hashlib.sha256(open(path, "rb").read()).hexdigest()
    return out


def product_parity(pid):
    base = json.load(open(f"{BASE}/{pid}/results/materialization_results.json"))
    c2 = json.load(open(f"{C2}/{pid}/results/materialization_results.json"))
    ids_b = sorted(str(o.get("observation_id") or "") for o in base["observations"])
    ids_c = sorted(str(o.get("observation_id") or "") for o in c2["observations"])
    eids = [o.get("sparse_evidence_id") for o in base["observations"]
            if o.get("sparse_evidence_id")]
    return {
        "scientific_identical": _sci(base) == _sci(c2),
        "sparse_identical": _spf(base) == _spf(c2),
        "support_mask_observation_files_identical":
            _files_digest(f"{BASE}/{pid}") == _files_digest(f"{C2}/{pid}"),
        "terminal_observation_ids_identical": ids_b == ids_c,
        "sparse_artifact_files_identical":
            _sparse_files(SPARSE_BASE, eids) == _sparse_files(SPARSE_C2, eids),
    }


def reconcile(st):
    total_planned = total_terminal = total_failed = pending = 0
    rows = []
    for pid, rec in st["products"].items():
        planned = plan_observations(pid)
        terminal = rec.get("terminal_observations", 0) if rec.get("status") in (
            "CALIBRATED", "MATERIALIZED") else 0
        failed = 1 if rec.get("status") == "FAILED" else 0
        total_planned += planned
        total_terminal += terminal
        total_failed += failed
        pending += 0 if rec.get("status") in (
            "CALIBRATED", "MATERIALIZED", "FAILED") else planned
        rows.append({"product_id": pid, "planned": planned, "terminal": terminal,
                     "status": rec.get("status"), "failure_type": rec.get("failure_type")})
    return {"planned_observations": total_planned, "terminal_observations": total_terminal,
            "failed_products": total_failed, "pending_observations": pending, "products": rows}


def main():
    print("ENDURANCE_STARTED", flush=True)
    for d in (BASE, C2, CKPT_BASE, CKPT_C2, SPARSE_BASE, SPARSE_C2):
        os.makedirs(d, exist_ok=True)
    os.makedirs(RES, exist_ok=True)
    st = load_state()
    workload = json.load(open(WORKLOAD))["products"]
    ids = [p["product_id"] for p in workload]
    if not st["products"]:
        for pid in ids:
            st["products"][pid] = {"status": "PENDING"}
        st["order"] = sorted(ids, key=lambda p: (plan_observations(p), p))
        save_state(st)
    order = st["order"]
    limit = int(os.environ.get("ENDURANCE_LIMIT", "0"))
    if limit > 0:
        order = order[:limit]
    # Phase A: calibrate each product sequentially.
    for pid in order:
        rec = st["products"][pid]
        if rec["status"] not in ("PENDING", "CALIBRATING"):
            continue
        rec["status"] = "CALIBRATING"
        save_state(st); write_status(st, "CALIBRATE", pid)
        for attempt in range(2):
            r = run(f"cal_{tag(pid)}", [pid], 1, 1, BASE, CKPT_BASE,
                    SPARSE_BASE, ENV_RSS, ENV_TEMP)
            if r["returncode"] == 0 and not r["failures"] and r["per_product"]:
                p = r["per_product"][0]
                rec.update({"status": "CALIBRATED", "rss": p["PeakRSSBytes"],
                            "temp": p["PeakTempBytes"], "wall": r["wall_seconds"],
                            "terminal_observations": r["observations"]})
                break
            failure = classify(r.get("stderr", "") + json.dumps(r.get("failures", {})))
            if failure == "SOURCE_RETRIEVAL_FAILED" and attempt == 0:
                time.sleep(5)
                continue
            rec.update({"status": "FAILED", "failure_type": failure})
            break
        save_state(st)
    # Phase B: pair calibrated products by measured size.
    cal = [p for p in order if st["products"][p]["status"] == "CALIBRATED"]
    cal.sort(key=lambda p: (st["products"][p]["rss"], st["products"][p]["temp"], p))
    pairs = [cal[i:i + 2] for i in range(0, len(cal), 2)]
    for idx, pair in enumerate(pairs):
        key = f"pair{idx}"
        if st["pairs"].get(key, {}).get("status") in ("DONE", "SEQUENTIAL_FALLBACK", "PARITY_FAILED"):
            continue
        st["pairs"][key] = {"status": "RUNNING", "products": pair}
        save_state(st); write_status(st, "PAIR", key)
        if len(pair) == 1:
            st["pairs"][key] = {"status": "DONE", "products": pair, "note": "single leftover"}
            save_state(st); continue
        rssenv = roundup(max(st["products"][p]["rss"] for p in pair) * 1.10)
        tmpenv = roundup(max(st["products"][p]["temp"] for p in pair) * 1.10)
        sv = os.statvfs("/home/projects")
        need = 2 * tmpenv + EVIDENCE + RESERVE
        if sv.f_bavail * sv.f_frsize < need or sv.f_ffree < 200_000:
            runs = [run(f"{key}_seq_{tag(p)}", [p], 1, 1, C2, CKPT_C2, SPARSE_C2,
                        ENV_RSS, ENV_TEMP) for p in pair]
            r = {"status": "SEQUENTIAL_FALLBACK", "products": pair,
                 "reason": "preflight denied concurrent pair", "required_bytes": need,
                 "runs": runs}
        else:
            r = run(f"{key}", pair, 2, 2, C2, CKPT_C2, SPARSE_C2, rssenv, tmpenv)
            r["status"] = "DONE" if (r["returncode"] == 0 and not r["failures"]) else "FAILED"
        try:
            parity = {p: product_parity(p) for p in pair}
            r["parity"] = parity
            if r["status"] in ("DONE", "SEQUENTIAL_FALLBACK") and not all(
                    all(v.values()) for v in parity.values()):
                r["status"] = "PARITY_FAILED"
        except Exception:
            r["parity"] = "NOT_AVAILABLE"
        if r["status"] in ("FAILED", "PARITY_FAILED") and len(pair) == 2:
            runs = [run(f"{key}_fallback_{tag(p)}", [p], 1, 1, C2, CKPT_C2,
                        SPARSE_C2, ENV_RSS, ENV_TEMP) for p in pair]
            try:
                parity = {p: product_parity(p) for p in pair}
                r = {"status": "SEQUENTIAL_FALLBACK", "products": pair,
                     "reason": "pair failure/contention; sequential fallback",
                     "runs": runs, "parity": parity}
                if not all(all(v.values()) for v in parity.values()):
                    r["status"] = "PARITY_FAILED"
            except Exception:
                r = {"status": "FAILED", "products": pair, "runs": runs,
                     "reason": "fallback parity unavailable"}
        st["pairs"][key] = r
        save_state(st)
    # Phase C: drills.
    if SKIP_DRILLS:
        st["drills"].setdefault("abort_resume", {"status": "SKIPPED", "reason": "skip"})
        st["drills"].setdefault("rollback", {"status": "SKIPPED", "reason": "skip"})
    elif st["drills"].get("abort_resume", {}).get("status") not in ("DONE", "SKIPPED"):
        victim = next((p for p in order if st["products"][p]["status"] == "CALIBRATED"), None)
        if victim:
            run(f"abort_{tag(victim)}", [victim], 1, 1, C2, CKPT_C2,
                SPARSE_C2, ENV_RSS, ENV_TEMP, interrupt_after=6)
            rr = run(f"resume_{tag(victim)}", [victim], 1, 1, C2, CKPT_C2,
                     SPARSE_C2, ENV_RSS, ENV_TEMP)
            try:
                drill_parity = product_parity(victim) if rr["returncode"] == 0 else None
            except Exception:
                drill_parity = None
            quarantine = glob.glob(C2 + "/_staging/_staging_quarantine/*")
            st["drills"]["abort_resume"] = {
                "status": "DONE" if rr["returncode"] == 0 and drill_parity and
                all(drill_parity.values()) else "FAILED",
                "victim": victim, "parity": drill_parity,
                "quarantine_entries": len(quarantine)}
        else:
            st["drills"]["abort_resume"] = {"status": "SKIPPED", "reason": "no calibrated product"}
        save_state(st)
    if not SKIP_DRILLS and st["drills"].get("rollback", {}).get("status") not in ("DONE", "FAILED"):
        p = subprocess.run(["go", "test", "./sar/materializer", "-run", "TestEvidenceCrashRecovery",
                            "-count=1"], cwd=IMPL, capture_output=True, text=True)
        st["drills"]["rollback"] = {"status": "DONE" if p.returncode == 0 else "FAILED"}
        save_state(st)
    recon = reconcile(st)
    st["reconciliation"] = recon
    st["finished"] = time.time()
    save_state(st)
    write_status(st, "FINAL", "reconciliation complete")
    json.dump({"finished": st.get("finished"), "reconciliation": recon,
               "drills": st["drills"],
               "pairs": {k: {"status": v.get("status"), "products": v.get("products")}
                         for k, v in st["pairs"].items()},
               "products": {k: {"status": v.get("status"), "failure_type": v.get("failure_type"),
                                "rss": v.get("rss"), "temp": v.get("temp")}
                            for k, v in st["products"].items()}},
              open(S + "/results/endurance_result.json", "w"), indent=2, sort_keys=True)
    print("ENDURANCE_FINISHED", flush=True)
    ok = recon["pending_observations"] == 0 and \
        st["drills"].get("abort_resume", {}).get("status") == "DONE" and \
        st["drills"].get("rollback", {}).get("status") == "DONE"
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
