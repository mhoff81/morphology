#!/usr/bin/env python3
"""Retrieve, verify and evict the actual largest product source payload.

Downloads exactly the frozen product's manifest, annotation and VV measurement
files (the historical bounded materialization payload) through verified CDSE
S3 range/object reads, verifies every byte count and SHA-256 against the frozen
product manifest, measures peak local disk and process RSS continuously, then
evicts the staged payload and verifies release.

No packaged SAFE archive is downloaded; only the components the frozen
materializer records as its source files.  No scientific code is executed or
changed here.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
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
PAYLOAD_ROOT = TEMP_ROOT / "max_product_payload"
PRODUCT_ID = "37fefbfc-9d0b-4018-a8e3-5654f7837396"
FROZEN_MANIFEST = (RESEARCH / "data" / "21_corrected_ocv_population" /
                   "manifests" / "product" / f"{PRODUCT_ID}.json")
S3_BASE = ("https://eodata.dataspace.copernicus.eu/eodata/Sentinel-1/SAR/"
           "IW_SLC__1S/2026/01/03/"
           "S1C_IW_SLC__1SDV_20260103T054114_20260103T054142_005735_00B76A_"
           "7645.SAFE")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(4 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def free_bytes(path: Path) -> int:
    stat = os.statvfs(path)
    return int(stat.f_bavail) * int(stat.f_frsize)


def directory_bytes(root: Path) -> int:
    total = 0
    if not Path(root).exists():
        return 0
    for path in Path(root).rglob("*"):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return total


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(staged, path)


def load_env() -> dict:
    env = dict(os.environ)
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
    frozen = json.loads(FROZEN_MANIFEST.read_text())
    files = frozen.get("source", {}).get("files") or []
    expected_total = sum(int(item["bytes"]) for item in files)
    expected_sha_by_path = {item["path"]: item["sha256"] for item in files}
    expected_bytes_by_path = {item["path"]: int(item["bytes"]) for item in files}

    if PAYLOAD_ROOT.exists():
        shutil.rmtree(PAYLOAD_ROOT)
    staging = PAYLOAD_ROOT / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    env = load_env()
    initial_free = free_bytes(TEMP_ROOT)
    peak = {"peak_staging_bytes": 0, "min_free_bytes": initial_free,
            "peak_rss_kb": 0, "peak_rss_hwm_kb": 0}
    samples = []
    holder = {}
    stop = threading.Event()

    def sample():
        while not stop.is_set():
            staging_bytes = directory_bytes(staging)
            entry = {"free_bytes": free_bytes(TEMP_ROOT),
                     "staging_bytes": staging_bytes,
                     "rss_kb": 0, "rss_hwm_kb": 0}
            pid = holder.get("pid")
            if pid:
                rss, hwm = proc_rss_kb(pid)
                entry["rss_kb"] = rss
                entry["rss_hwm_kb"] = hwm
                peak["peak_rss_kb"] = max(peak["peak_rss_kb"], rss)
                peak["peak_rss_hwm_kb"] = max(peak["peak_rss_hwm_kb"], hwm)
            peak["peak_staging_bytes"] = max(peak["peak_staging_bytes"],
                                             staging_bytes)
            peak["min_free_bytes"] = min(peak["min_free_bytes"],
                                         entry["free_bytes"])
            samples.append(entry)
            stop.wait(0.4)

    thread = threading.Thread(target=sample, daemon=True)
    thread.start()
    transfers = []
    failures = []
    started = time.time()
    try:
        for item in files:
            relative = item["path"]
            destination = staging / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            url = f"{S3_BASE}/{relative}"
            command = [
                "curl", "-sS", "--fail", "--retry", "4", "--retry-delay", "3",
                "--aws-sigv4", "aws:amz:us-east-1:s3",
                "--user", env["AWS_ACCESS_KEY_ID"] + ":" +
                env["AWS_SECRET_ACCESS_KEY"],
                "-o", str(destination), url,
            ]
            file_started = time.time()
            proc = subprocess.Popen(command, env=env,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE)
            holder["pid"] = proc.pid
            _, stderr = proc.communicate()
            holder["pid"] = None
            elapsed = time.time() - file_started
            if proc.returncode != 0:
                failures.append({"path": relative, "returncode": proc.returncode,
                                 "stderr": stderr.decode(errors="replace")[-500:]})
                break
            size = destination.stat().st_size
            digest = sha256_file(destination)
            ok = (size == expected_bytes_by_path[relative]
                  and digest == expected_sha_by_path[relative])
            transfers.append({
                "path": relative,
                "bytes": size,
                "expected_bytes": expected_bytes_by_path[relative],
                "sha256": digest,
                "expected_sha256": expected_sha_by_path[relative],
                "verified": ok,
                "elapsed_seconds": round(elapsed, 3),
                "throughput_bytes_per_s": (round(size / elapsed, 1)
                                           if elapsed > 0 else None),
            })
            if not ok:
                failures.append({"path": relative, "reason": "HASH_OR_SIZE_MISMATCH"})
                break
    finally:
        stop.set()
        thread.join(timeout=5)
    total_elapsed = time.time() - started
    verified_total = sum(t["bytes"] for t in transfers if t["verified"])
    staging_before_evict = directory_bytes(staging)
    # Evict only after every file is verified.
    evicted = False
    if not failures and verified_total == expected_total:
        shutil.rmtree(staging)
        evicted = not staging.exists() or not any(staging.rglob("*"))
    final_free = free_bytes(TEMP_ROOT)
    result = {
        "schema": "railway-slc-max-product/payload-capacity/1",
        "product_id": PRODUCT_ID,
        "source_payload_scope": "frozen product manifest source files "
                                "(manifest + 3 annotations + 3 VV measurements)",
        "expected_file_count": len(files),
        "expected_total_bytes": expected_total,
        "verified_total_bytes": verified_total,
        "all_verified": (not failures and verified_total == expected_total),
        "transfers": transfers,
        "failures": failures,
        "total_elapsed_seconds": round(total_elapsed, 3),
        "aggregate_throughput_bytes_per_s":
            (round(verified_total / total_elapsed, 1)
             if total_elapsed > 0 else None),
        "staging_bytes_before_evict": staging_before_evict,
        "evicted": evicted,
        "initial_free_bytes": initial_free,
        "min_free_bytes": peak["min_free_bytes"],
        "final_free_bytes": final_free,
        "peak_staging_bytes": peak["peak_staging_bytes"],
        "workspace_overhead_bytes": 64 << 20,
        "peak_local_storage_bytes": peak["peak_staging_bytes"] + (64 << 20),
        "peak_rss_kb": peak["peak_rss_kb"],
        "peak_rss_hwm_kb": peak["peak_rss_hwm_kb"],
        "sample_count": len(samples),
        "samples": samples[-200:],
        "full_safe_archive_downloaded": False,
        "measurement_components_downloaded": True,
        "eviction_verified": evicted,
    }
    write_json(STAGE / "results" / "max_product_payload_capacity.json", result)
    print(json.dumps({
        "all_verified": result["all_verified"],
        "verified_total_bytes": verified_total,
        "expected_total_bytes": expected_total,
        "peak_staging_bytes": result["peak_staging_bytes"],
        "peak_local_storage_bytes": result["peak_local_storage_bytes"],
        "min_free_bytes": result["min_free_bytes"],
        "final_free_bytes": result["final_free_bytes"],
        "peak_rss_hwm_kb": result["peak_rss_hwm_kb"],
        "evicted": evicted,
        "failures": failures,
        "elapsed_seconds": result["total_elapsed_seconds"],
        "throughput": result["aggregate_throughput_bytes_per_s"],
    }, indent=2, sort_keys=True))
    return 0 if result["all_verified"] and evicted else 1


if __name__ == "__main__":
    raise SystemExit(main())
