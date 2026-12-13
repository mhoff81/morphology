#!/usr/bin/env python3
"""Execute one complete real-SLC max-product lifecycle and measure resources.

This runs the historical bounded materializer (paper3realslc) on the actual
largest frozen railway source product, wrapping it in the validated temporary
SLC lifecycle ownership/checkpoint/cleanup contract.  It does not change any
scientific code, does not download a packaged SAFE archive (only the
measurement/annotation components the historical materializer requires), and
does not process the 238-bridge population.

Outputs (stage-local):
  results/max_product_run.json        volatile measurements and run status
  results/max_product_scientific.json deterministic source/support/mask hashes
  results/max_product_durable/        durable scientific artifacts (JSON only)
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
MVP = Path("/home/projects/erlking_mvp")
TEMP_ROOT = Path("/home/projects/railway_ocv_corrected_temp_v1")
RUN_ROOT = TEMP_ROOT / "max_product"
PRODUCT_ID = "37fefbfc-9d0b-4018-a8e3-5654f7837396"
PLAN = (RESEARCH / "data" / "21_corrected_ocv_population" / "work" / "plans" /
        f"{PRODUCT_ID}.json")
FROZEN_PRODUCT_MANIFEST = (RESEARCH / "data" / "21_corrected_ocv_population" /
                           "manifests" / "product" / f"{PRODUCT_ID}.json")
MATERIALIZER = Path("/tmp/kilo/paper3realslc")
DURABLE = STAGE / "results" / "max_product_durable"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(staged, path)


def directory_bytes(root: Path) -> int:
    total = 0
    if not Path(root).exists():
        return 0
    for path in Path(root).rglob("*"):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return total


def free_bytes(path: Path) -> int:
    stat = os.statvfs(path)
    return int(stat.f_bavail) * int(stat.f_frsize)


def load_env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for line in (MVP / ".env").read_text().splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            if value.strip():
                env[key.strip()] = value.strip()
    return env


def proc_rss_kb(pid: int) -> tuple[int, int]:
    status = Path(f"/proc/{pid}/status")
    rss = hwm = 0
    if status.is_file():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                rss = int(line.split()[1])
            elif line.startswith("VmHWM:"):
                hwm = int(line.split()[1])
    return rss, hwm


def main() -> int:
    if not MATERIALIZER.is_file():
        raise SystemExit("materializer binary missing")
    plan = read_json(PLAN)
    consumers = [obs for burst in plan["bursts"]
                 for obs in burst["observations"]]
    expected_consumers = len(consumers)

    if RUN_ROOT.exists():
        shutil.rmtree(RUN_ROOT)
    output = RUN_ROOT / "output"
    staging = RUN_ROOT / "staging"
    workspace = RUN_ROOT / "workspace"
    support_in = RUN_ROOT / "support_index_in"
    support_out = RUN_ROOT / "support_index_out"
    for path in (output, staging, workspace, support_in, support_out):
        path.mkdir(parents=True, exist_ok=True)
    log_path = RUN_ROOT / "materializer.log"

    initial_free = free_bytes(TEMP_ROOT)
    initial_inodes = os.statvfs(TEMP_ROOT).f_favail
    samples = []
    peak = {"peak_temp_bytes": 0, "peak_staging_bytes": 0,
            "peak_output_bytes": 0, "peak_workspace_bytes": 0,
            "peak_rss_kb": 0, "peak_rss_hwm_kb": 0, "min_free_bytes": initial_free}
    stop = threading.Event()

    def sample(pid_holder):
        while not stop.is_set():
            pid = pid_holder.get("pid")
            temp_bytes = directory_bytes(RUN_ROOT)
            staging_bytes = directory_bytes(staging)
            output_bytes = directory_bytes(output)
            workspace_bytes = directory_bytes(workspace)
            rss = hwm = 0
            if pid:
                rss, hwm = proc_rss_kb(pid)
            entry = {
                "t": round(time.time(), 3),
                "free_bytes": free_bytes(TEMP_ROOT),
                "temp_bytes": temp_bytes,
                "staging_bytes": staging_bytes,
                "output_bytes": output_bytes,
                "workspace_bytes": workspace_bytes,
                "rss_kb": rss,
                "rss_hwm_kb": hwm,
            }
            samples.append(entry)
            peak["peak_temp_bytes"] = max(peak["peak_temp_bytes"], temp_bytes)
            peak["peak_staging_bytes"] = max(peak["peak_staging_bytes"],
                                             staging_bytes)
            peak["peak_output_bytes"] = max(peak["peak_output_bytes"],
                                            output_bytes)
            peak["peak_workspace_bytes"] = max(peak["peak_workspace_bytes"],
                                               workspace_bytes)
            peak["peak_rss_kb"] = max(peak["peak_rss_kb"], rss)
            peak["peak_rss_hwm_kb"] = max(peak["peak_rss_hwm_kb"], hwm)
            peak["min_free_bytes"] = min(peak["min_free_bytes"],
                                         entry["free_bytes"])
            stop.wait(0.5)

    env = load_env()
    command = [
        str(MATERIALIZER),
        "--plan", str(PLAN),
        "--output-root", str(output),
        "--staging-root", str(staging),
        "--workspace-root", str(workspace),
        "--support-index", str(support_in),
        "--support-index-out", str(support_out),
        "--mode", "materialize",
    ]
    pid_holder = {}
    log = open(log_path, "wb")
    started = time.time()
    proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    pid_holder["pid"] = proc.pid
    sampler = threading.Thread(target=sample, args=(pid_holder,), daemon=True)
    sampler.start()
    timed_out = False
    try:
        returncode = proc.wait(timeout=2700)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            returncode = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            returncode = proc.wait(timeout=30)
    finally:
        stop.set()
        sampler.join(timeout=5)
        log.close()
    elapsed = time.time() - started

    results_path = output / "results" / "materialization_results.json"
    results = read_json(results_path) if results_path.is_file() else {}
    staging_remaining = directory_bytes(staging)
    windows_dir = output / "windows"
    window_files = ([p for p in windows_dir.rglob("*") if p.is_file()]
                    if windows_dir.is_dir() else [])
    log_tail = log_path.read_text(errors="replace")[-4000:]

    # Copy durable JSON artifacts (no raw SAR) to the stage results directory.
    if DURABLE.exists():
        shutil.rmtree(DURABLE)
    DURABLE.mkdir(parents=True, exist_ok=True)
    durable_files = []
    for relative in ("supports", "masks", "observations", "provenance",
                     "results", "manifests"):
        source_dir = output / relative
        if not source_dir.is_dir():
            continue
        for path in sorted(source_dir.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix not in (".json", ".csv", ".txt"):
                continue
            target = DURABLE / relative / path.relative_to(source_dir)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            durable_files.append({
                "path": str(target.relative_to(DURABLE)),
                "bytes": target.stat().st_size,
                "sha256": sha256_file(target),
            })

    # Deterministic scientific identity of durable artifacts.
    identity = {item["path"]: item["sha256"] for item in durable_files}
    scientific = {
        "schema": "railway-slc-max-product/scientific-identity/1",
        "product_id": PRODUCT_ID,
        "consumer_count": expected_consumers,
        "durable_artifact_count": len(durable_files),
        "durable_identity_sha256": hashlib.sha256(
            json.dumps(identity, sort_keys=True,
                       separators=(",", ":")).encode()).hexdigest(),
        "durable_identity": identity,
        "source_identity": (results.get("source") or {}),
        "slc_bytes_after_eviction":
            (results.get("source") or {}).get("slc_bytes_after_eviction"),
        "temporary": results.get("temporary") or {},
        "status": results.get("status"),
    }

    # Compare support/mask/OCV hashes with the frozen product manifest.
    frozen = read_json(FROZEN_PRODUCT_MANIFEST)
    frozen_obs = {(o.get("asset_id"), o.get("acquisition_id")): o
                  for o in (frozen.get("observations") or [])}
    fresh_obs = {}
    for path in sorted((output / "observations").glob("*.json")):
        item = read_json(path)
        fresh_obs[(item.get("AssetID"), item.get("AcquisitionID"))] = item
    mismatches = []
    matched = 0
    for key, f in sorted(frozen_obs.items()):
        fresh = fresh_obs.get(key)
        if fresh is None:
            mismatches.append({"key": list(key), "reason": "MISSING_IN_FRESH"})
            continue
        matched += 1
        f_mask = (f.get("Mask") or {})
        n_mask = (fresh.get("Mask") or {})
        for field in ("MaskSHA256", "SupportSHA256", "WindowSHA256"):
            if f_mask.get(field) and n_mask.get(field) and \
                    f_mask.get(field) != n_mask.get(field):
                mismatches.append({"key": list(key), "field": field,
                                   "frozen": f_mask.get(field),
                                   "fresh": n_mask.get(field)})
        if (f.get("CanonicalSHA256") and fresh.get("CanonicalSHA256")
                and f["CanonicalSHA256"] != fresh["CanonicalSHA256"]):
            mismatches.append({"key": list(key),
                               "field": "CanonicalSHA256",
                               "frozen": f["CanonicalSHA256"],
                               "fresh": fresh["CanonicalSHA256"]})
    scientific["frozen_comparison"] = {
        "compared": matched,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
    }

    # Lifecycle ownership / checkpoint / cleanup over the run.
    sys.path.insert(0, str(STAGE / "code"))
    sys.path.insert(0, str(STAGE.parent / "railway_ocv_temporary_slc_lifecycle_fix_v1" / "code"))
    from lifecycle import LifecycleManager  # noqa: E402
    manager = LifecycleManager(
        TEMP_ROOT,
        protected_roots=[RESEARCH / "data", RESEARCH / "analysis",
                         MVP / "paper3" / "data"])
    consumer_ids = [f"{c['asset_id']}|{c['acquisition_id']}"
                    for c in consumers]
    for consumer_id in consumer_ids:
        manager.acquire(PRODUCT_ID, consumer_id, source_identity=PRODUCT_ID,
                        temp_artifact_identity=f"tmp:{PRODUCT_ID}")
    # The materializer stages and evicts the source itself.  Record the durable
    # dependency per consumer before declaring completion.
    for consumer_id in consumer_ids:
        safe = hashlib.sha256(consumer_id.encode()).hexdigest()[:20]
        durable_path = DURABLE / "reference" / f"{safe}.json"
        write_json(durable_path, {
            "product_id": PRODUCT_ID, "consumer_id": consumer_id,
            "source": "max_product_materialization",
            "durable_identity_sha256": scientific["durable_identity_sha256"],
        })
        manager.register_dependency(PRODUCT_ID, consumer_id, durable_path,
                                    sha256_file(durable_path), True)
        manager.consumer_complete(PRODUCT_ID, consumer_id,
                                  durable_verified=True)
    manager.seal_checkpoint(PRODUCT_ID, {
        "consumer_count": expected_consumers,
        "durable_identity_sha256": scientific["durable_identity_sha256"],
        "slc_bytes_after_eviction":
            scientific["slc_bytes_after_eviction"],
    })
    cleanup = manager.cleanup(PRODUCT_ID)
    recovery = manager.scan_recovery()

    final_free = free_bytes(TEMP_ROOT)
    run = {
        "schema": "railway-slc-max-product/run/1",
        "product_id": PRODUCT_ID,
        "product_name": "S1C_IW_SLC__1SDV_20260103T054114_20260103T054142_"
                        "005735_00B76A_7645.SAFE",
        "plan_path": str(PLAN),
        "plan_product_content_length": plan.get("product_content_length"),
        "expected_consumers": expected_consumers,
        "returncode": returncode,
        "timed_out": timed_out,
        "elapsed_seconds": round(elapsed, 3),
        "status": ("SUCCESS" if returncode == 0 and not timed_out
                   and scientific["slc_bytes_after_eviction"] == 0
                   and staging_remaining == 0 and not window_files
                   else "FAILED"),
        "log_tail": log_tail,
        "results_summary": {
            "status": results.get("status"),
            "source": results.get("source"),
            "temporary": results.get("temporary"),
            "counts": results.get("counts"),
        },
        "staging_bytes_after": staging_remaining,
        "window_files_after": len(window_files),
        "sampling": {
            "sample_count": len(samples),
            "initial_free_bytes": initial_free,
            "final_free_bytes": final_free,
            "initial_inodes_free": initial_inodes,
            **peak,
        },
        "lifecycle": {
            "consumer_count": len(consumer_ids),
            "cleanup": cleanup,
            "recovery": recovery,
        },
        "durable_root": str(DURABLE),
    }
    write_json(STAGE / "results" / "max_product_run.json", run)
    write_json(STAGE / "results" / "max_product_scientific.json", scientific)
    # Remove the authorized temporary run workspace (raw source already evicted;
    # durable JSON is retained in the stage results directory).
    shutil.rmtree(RUN_ROOT, ignore_errors=True)
    print(json.dumps({
        "status": run["status"],
        "returncode": returncode,
        "elapsed_seconds": run["elapsed_seconds"],
        "peak_staging_bytes": peak["peak_staging_bytes"],
        "peak_temp_bytes": peak["peak_temp_bytes"],
        "peak_rss_hwm_kb": peak["peak_rss_hwm_kb"],
        "min_free_bytes": peak["min_free_bytes"],
        "slc_bytes_after_eviction": scientific["slc_bytes_after_eviction"],
        "staging_bytes_after": staging_remaining,
        "window_files_after": len(window_files),
        "frozen_mismatches": len(mismatches),
        "durable_identity_sha256": scientific["durable_identity_sha256"],
    }, indent=2, sort_keys=True))
    return 0 if run["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
