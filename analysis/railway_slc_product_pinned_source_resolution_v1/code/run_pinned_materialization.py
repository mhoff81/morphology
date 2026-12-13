#!/usr/bin/env python3
"""Run the product-pinned materializer on the largest frozen railway product.

Uses the pinned resolver build (PRODUCT_PINNED_SOURCE_V1) so every catalogue
burst lookup is bound to the execution plan's exact source product.  Measures
peak disk/memory, verifies fresh scientific identities against the frozen
authoritative product manifest, applies the corrected S NOT_ASSESSABLE policy to
the corrected observation records, and evicts the temporary source payload.

No scientific formula is changed.  No full SAFE archive is downloaded; only the
measurement/annotation/manifest components the materializer records.  No
238-bridge reprocessing.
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
RUN_ROOT = TEMP_ROOT / "pinned_resolution"
PRODUCT_ID = "37fefbfc-9d0b-4018-a8e3-5654f7837396"
PLAN = (RESEARCH / "data" / "21_corrected_ocv_population" / "work" / "plans" /
        f"{PRODUCT_ID}.json")
FROZEN_PRODUCT_MANIFEST = (RESEARCH / "data" / "21_corrected_ocv_population" /
                           "manifests" / "product" / f"{PRODUCT_ID}.json")
MATERIALIZER = Path("/tmp/kilo/paper3realslc_pinned")
DURABLE = STAGE / "results" / "durable"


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
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
        except FileNotFoundError:
            # Atomic writers rename .tmp files during the walk; ignore.
            continue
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


def obs_value(item, name):
    value = item.get(name) or {}
    return value.get("Value") if value.get("Present") else None


def main() -> int:
    plan = read_json(PLAN)
    consumers = [obs for burst in plan["bursts"] for obs in burst["observations"]]
    frozen = read_json(FROZEN_PRODUCT_MANIFEST)
    frozen_by_key = {(o["asset_id"], o["acquisition_id"]): o
                     for o in (frozen.get("observations") or [])}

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
    peak = {"peak_staging_bytes": 0, "peak_output_bytes": 0,
            "peak_workspace_bytes": 0, "peak_temp_bytes": 0,
            "min_free_bytes": initial_free, "peak_rss_kb": 0,
            "peak_rss_hwm_kb": 0}
    samples = []
    holder = {}
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            pid = holder.get("pid")
            entry = {
                "free_bytes": free_bytes(TEMP_ROOT),
                "staging_bytes": directory_bytes(staging),
                "output_bytes": directory_bytes(output),
                "workspace_bytes": directory_bytes(workspace),
                "temp_bytes": directory_bytes(RUN_ROOT),
                "rss_kb": 0, "rss_hwm_kb": 0,
            }
            if pid:
                rss, hwm = proc_rss_kb(pid)
                entry["rss_kb"] = rss
                entry["rss_hwm_kb"] = hwm
                peak["peak_rss_kb"] = max(peak["peak_rss_kb"], rss)
                peak["peak_rss_hwm_kb"] = max(peak["peak_rss_hwm_kb"], hwm)
            for key in ("staging_bytes", "output_bytes", "workspace_bytes",
                        "temp_bytes"):
                peak["peak_" + key] = max(peak["peak_" + key], entry[key])
            peak["min_free_bytes"] = min(peak["min_free_bytes"],
                                         entry["free_bytes"])
            samples.append(entry)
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
    log = open(log_path, "wb")
    started = time.time()
    proc = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                            env=env, start_new_session=True)
    holder["pid"] = proc.pid
    sampler = threading.Thread(target=sample, daemon=True)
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
    windows = output / "windows"
    window_files = ([p for p in windows.rglob("*") if p.is_file()]
                    if windows.is_dir() else [])
    staging_after = directory_bytes(staging)
    log_tail = log_path.read_text(errors="replace")[-4000:]

    # Copy durable JSON derivatives (no raw SAR) into the stage results dir.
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
            if path.is_file() and path.suffix in (".json", ".csv", ".txt", ".xml"):
                target = DURABLE / relative / path.relative_to(source_dir)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
                durable_files.append({"path": str(target.relative_to(DURABLE)),
                                      "bytes": target.stat().st_size,
                                      "sha256": sha256_file(target)})

    # Fresh observations and comparison to the frozen authoritative manifest.
    fresh = {}
    for path in sorted((output / "observations").glob("*.json")):
        item = read_json(path)
        fresh[(item["AssetID"], item["AcquisitionID"])] = item
    mismatches = []
    corrected = []
    s_present_fresh = 0
    for key, frozen_obs in sorted(frozen_by_key.items()):
        item = fresh.get(key)
        if item is None:
            mismatches.append({"key": list(key), "reason": "MISSING_FRESH"})
            continue
        frozen_item = (read_json(RESEARCH / "data" /
                                 "21_corrected_ocv_population" /
                                 frozen_obs["OCV_path"])
                       if frozen_obs.get("OCV_path") else {})
        fm = frozen_item.get("Mask") or {}
        nm = item.get("Mask") or {}
        for field in ("MaskSHA256", "SupportSHA256", "WindowSHA256",
                      "WindowRegistrationSHA256"):
            if fm.get(field) and nm.get(field) != fm.get(field):
                mismatches.append({"key": list(key), "field": field,
                                   "frozen": fm.get(field),
                                   "fresh": nm.get(field)})
        dims = {}
        for name in ("A", "D", "F", "Gamma2", "P"):
            fresh_value = obs_value(item, name)
            frozen_value = obs_value(frozen_item, name)
            dims[name] = fresh_value
            if name != "P" and fresh_value != frozen_value:
                mismatches.append({"key": list(key), "field": name,
                                   "frozen": frozen_value,
                                   "fresh": fresh_value})
        if (item.get("S") or {}).get("Present"):
            s_present_fresh += 1
        corrected.append({
            "asset_id": key[0], "acquisition_id": key[1],
            "A": dims["A"], "D": dims["D"], "F": dims["F"],
            "gamma2": dims["Gamma2"], "P": dims["P"],
            "S": None, "S_status": "NOT_ASSESSABLE",
            "S_reason": "REFERENCE_GEOMETRY_NOT_ESTABLISHED",
            "mask_status": (item.get("Mask") or {}).get("Status")
                           or item.get("Status"),
            "support_sha256": nm.get("SupportSHA256"),
            "mask_sha256": nm.get("MaskSHA256"),
            "window_sha256": nm.get("WindowSHA256"),
            "fresh_s_present": (item.get("S") or {}).get("Present"),
            "canonical_sha256": item.get("CanonicalSHA256"),
        })

    identity = {f["path"]: f["sha256"] for f in durable_files}
    scientific = {
        "schema": "railway-slc-product-pinned/scientific/1",
        "product_id": PRODUCT_ID,
        "consumer_count": len(consumers),
        "fresh_observation_count": len(fresh),
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "fresh_s_present_count": s_present_fresh,
        "durable_artifact_count": len(durable_files),
        "durable_identity_sha256": hashlib.sha256(
            json.dumps(identity, sort_keys=True,
                       separators=(",", ":")).encode()).hexdigest(),
        "durable_identity": identity,
        "corrected_observations": corrected,
        "status": results.get("status"),
        "source": results.get("source"),
        "temporary": results.get("temporary"),
        "counts": results.get("counts"),
    }

    # Lifecycle ownership / checkpoint / cleanup.
    sys.path.insert(0, str(STAGE / "code"))
    sys.path.insert(0, str(STAGE.parent /
                           "railway_ocv_temporary_slc_lifecycle_fix_v1" /
                           "code"))
    from lifecycle import LifecycleManager  # noqa: E402
    manager = LifecycleManager(TEMP_ROOT, protected_roots=[
        RESEARCH / "data", RESEARCH / "analysis", MVP / "paper3" / "data"])
    consumer_ids = [f"{c['asset_id']}|{c['acquisition_id']}" for c in consumers]
    for consumer_id in consumer_ids:
        manager.acquire(PRODUCT_ID, consumer_id, source_identity=PRODUCT_ID,
                        temp_artifact_identity=f"tmp:{PRODUCT_ID}")
    for consumer_id in consumer_ids:
        safe = hashlib.sha256(consumer_id.encode()).hexdigest()[:20]
        durable_path = DURABLE / "reference" / f"{safe}.json"
        write_json(durable_path, {"product_id": PRODUCT_ID,
                                  "consumer_id": consumer_id})
        manager.register_dependency(PRODUCT_ID, consumer_id, durable_path,
                                    sha256_file(durable_path), True)
        manager.consumer_complete(PRODUCT_ID, consumer_id,
                                  durable_verified=True)
    manager.seal_checkpoint(PRODUCT_ID, {
        "consumer_count": len(consumer_ids),
        "durable_identity_sha256": scientific["durable_identity_sha256"],
    })
    cleanup = manager.cleanup(PRODUCT_ID)
    recovery = manager.scan_recovery()

    run = {
        "schema": "railway-slc-product-pinned/run/1",
        "product_id": PRODUCT_ID,
        "returncode": returncode,
        "timed_out": timed_out,
        "elapsed_seconds": round(elapsed, 3),
        "status": ("SUCCESS" if returncode == 0 and not timed_out
                   and (results.get("source") or {}).get(
                       "slc_bytes_after_eviction") == 0
                   and staging_after == 0 and not window_files
                   else "FAILED"),
        "results_status": results.get("status"),
        "counts": results.get("counts"),
        "source": results.get("source"),
        "temporary": results.get("temporary"),
        "staging_bytes_after": staging_after,
        "window_files_after": len(window_files),
        "log_tail": log_tail,
        "peak": peak,
        "initial_free_bytes": initial_free,
        "final_free_bytes": free_bytes(TEMP_ROOT),
        "sample_count": len(samples),
        "lifecycle": {"consumer_count": len(consumer_ids),
                      "cleanup": cleanup, "recovery": recovery},
        "durable_root": str(DURABLE),
        "scientific_mismatch_count": len(mismatches),
    }
    write_json(STAGE / "results" / "pinned_materialization.json", run)
    write_json(STAGE / "results" / "fresh_scientific.json", scientific)
    write_json(STAGE / "results" / "corrected_observations.json", {
        "schema": "railway-slc-product-pinned/corrected-observations/1",
        "product_id": PRODUCT_ID,
        "observations": corrected,
    })
    shutil.rmtree(RUN_ROOT, ignore_errors=True)
    print(json.dumps({
        "status": run["status"],
        "returncode": returncode,
        "elapsed_seconds": run["elapsed_seconds"],
        "fresh_observations": len(fresh),
        "scientific_mismatches": len(mismatches),
        "s_present_fresh": s_present_fresh,
        "peak_staging_bytes": peak["peak_staging_bytes"],
        "peak_temp_bytes": peak["peak_temp_bytes"],
        "peak_rss_hwm_kb": peak["peak_rss_hwm_kb"],
        "min_free_bytes": peak["min_free_bytes"],
        "slc_bytes_after_eviction":
            (results.get("source") or {}).get("slc_bytes_after_eviction"),
        "staging_bytes_after": staging_after,
        "window_files_after": len(window_files),
        "log_tail": log_tail[-800:],
    }, indent=2, sort_keys=True))
    return 0 if run["status"] == "SUCCESS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
