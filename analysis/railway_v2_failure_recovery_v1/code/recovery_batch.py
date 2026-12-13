#!/usr/bin/env python3
"""Bounded, selective V2 recovery batch.

Uses the existing paper3realslc Go materializer. The only orchestration changes:
  * an empty read-only support index forces support construction against the
    current acquisition annotation (no annotation-mismatched cache reuse);
  * a fresh support-output directory;
  * disk preflight and terminal failed-root cleanup.

No V2 stage, checkpoint, or scientific output is modified. All recovery
artifacts live under the recovery private root.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

MVP = Path("/home/projects/erlking_mvp")
BIN = Path("/home/projects/railway_ocv_corrected_v2_continuation_private/bin/paper3realslc")
PRIV = Path("/home/projects/railway_v2_failure_recovery_v1_private")
PRODUCTS = PRIV / "products"
STAGING_ROOT = PRIV / "TEMPORARY_SLC"
EMPTY_INDEX = PRIV / "empty_read_support_index"
SUPPORT_OUT = PRIV / "support_out"
SUMMARY = PRIV / "recovery_batch_results.json"
FROZEN_PLANS = Path("/home/projects/research/morphology/data/21_corrected_ocv_population/work/plans")
VALIDATION_PLANS = Path("/home/projects/erlking_mvp/paper3/data/20_real_slc_validation_batch/work/plans")

BATCH = [
    {"product_id": "35d827ba-cbea-40bb-afff-4311bab1c4c6",
     "reason": "SUPPORT_CACHE_ACQUISITION_ANNOTATION_ISOLATION",
     "category": "SUPPORT_FIX"},
    {"product_id": "9484cbcc-c1d0-48d8-0de6-0107564e5922",
     "reason": "DISK_CAPACITY_INSUFFICIENT_RETRY_AFTER_RECLAIM",
     "category": "DISK"},
    {"product_id": "9bbb6f6c-4322-476e-bb54-415ee43748fb",
     "reason": "DISK_CAPACITY_INSUFFICIENT_RETRY_AFTER_RECLAIM",
     "category": "DISK"},
    {"product_id": "78ab2894-15db-4fe1-b45d-3c7abd8ae9ab",
     "reason": "DISK_CAPACITY_INSUFFICIENT_RETRY_AFTER_RECLAIM",
     "category": "DISK"},
    {"product_id": "4cca80d6-9dbb-4f8e-bd05-47ca61f1b089",
     "reason": "CDSE_STATUS_500_TRANSIENT_SOURCE_RETRY",
     "category": "CDSE500"},
]


def free_bytes(path: Path) -> int:
    st = os.statvfs(path)
    return int(st.f_bavail) * int(st.f_frsize)


def load_env() -> dict:
    env = dict(os.environ)
    for line in (MVP / ".env").read_text().splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        if value.strip():
            env[key.strip()] = value.strip()
    for key in ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD",
                "DATABASE_URL"):
        env.pop(key, None)
    return env


def plan_path(product_id: str) -> Path | None:
    for root in (FROZEN_PLANS, VALIDATION_PLANS):
        path = root / f"{product_id}.json"
        if path.is_file():
            return path
    return None


def read_json(path: Path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def dir_bytes(path: Path) -> int:
    total = 0
    if not path.exists():
        return 0
    for root, dirs, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def main() -> int:
    PRIV.mkdir(parents=True, exist_ok=True)
    PRODUCTS.mkdir(parents=True, exist_ok=True)
    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    EMPTY_INDEX.mkdir(parents=True, exist_ok=True)
    SUPPORT_OUT.mkdir(parents=True, exist_ok=True)
    # The read index must remain empty; the materializer must never reuse a
    # support across acquisition/annotation identities.
    for path in EMPTY_INDEX.iterdir():
        if path.is_file():
            path.unlink()
    env = load_env()
    results = {"schema": "railway-v2-failure-recovery/batch/1",
               "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "policy": {
                   "empty_read_support_index": True,
                   "max_concurrent_source_products": 1,
                   "failed_root_cleanup": True,
                   "v2_modified": False,
               },
               "products": []}
    for entry in BATCH:
        product_id = entry["product_id"]
        plan = plan_path(product_id)
        record = dict(entry, plan_path=str(plan) if plan else None)
        if plan is None:
            record.update({"state": "SKIPPED", "reason_code": "PLAN_UNAVAILABLE"})
            results["products"].append(record)
            SUMMARY.write_text(json.dumps(results, indent=2, sort_keys=True))
            continue
        plan_data = read_json(plan)
        content_length = int(plan_data.get("product_content_length") or 0)
        required = max(content_length // 2, 2_640_850_688) + 1_073_741_824
        free = free_bytes(PRIV)
        record["free_bytes_before"] = free
        record["required_bytes"] = required
        if free < required:
            record.update({"state": "SKIPPED",
                           "reason_code": "RESOURCE_LIMIT_EXCEEDED"})
            results["products"].append(record)
            SUMMARY.write_text(json.dumps(results, indent=2, sort_keys=True))
            continue
        out = PRODUCTS / product_id
        staging = STAGING_ROOT / product_id
        workspace = STAGING_ROOT / "workspace" / product_id
        for path in (out, staging, workspace):
            shutil.rmtree(path, ignore_errors=True)
        for path in (out, staging, workspace):
            path.mkdir(parents=True, exist_ok=True)
        cmd = [str(BIN), "--plan", str(plan.resolve()),
               "--output-root", str(out.resolve()),
               "--staging-root", str(staging.resolve()),
               "--workspace-root", str(workspace.resolve()),
               "--support-index", str(EMPTY_INDEX.resolve()),
               "--support-index-out", str(SUPPORT_OUT.resolve()),
               "--mode", "materialize"]
        started = time.time()
        proc = subprocess.run(cmd, cwd=str(MVP), env=env, capture_output=True,
                              text=True, timeout=2400)
        elapsed = time.time() - started
        result_path = out / "results" / "materialization_results.json"
        record["elapsed_seconds"] = round(elapsed, 2)
        record["returncode"] = proc.returncode
        record["stderr_tail"] = (proc.stderr or "")[-800:]
        if proc.returncode == 0 and result_path.is_file():
            result = read_json(result_path)
            source = result.get("source") or {}
            counts = result.get("counts") or {}
            ok = (result.get("status") == "MATERIALIZED" and
                  int(source.get("slc_bytes_after_eviction", 1)) == 0)
            record.update({
                "state": "RECOVERED" if ok else "FAILED",
                "result_status": result.get("status"),
                "counts": counts,
                "retrieved_bytes": source.get("retrieved_bytes"),
                "source_sha256": source.get("retrieved_source_sha256"),
                "slc_bytes_after_eviction":
                    source.get("slc_bytes_after_eviction"),
                "product_root": str(out),
            })
            if not ok:
                record["reason_code"] = "RESULT_NOT_EVICTED"
                shutil.rmtree(out, ignore_errors=True)
        else:
            record.update({"state": "FAILED",
                           "reason_code": "SOURCE_RETRIEVAL_OR_MATERIALIZATION"})
            error = (proc.stderr or "")[-2000:]
            if "DISK_CAPACITY_INSUFFICIENT" in error:
                record["reason_code"] = "RESOURCE_LIMIT_EXCEEDED"
            elif "SOURCE_IDENTITY_MISMATCH" in error:
                record["reason_code"] = "SOURCE_IDENTITY_MISMATCH"
            shutil.rmtree(out, ignore_errors=True)
        shutil.rmtree(staging, ignore_errors=True)
        shutil.rmtree(workspace, ignore_errors=True)
        record["free_bytes_after"] = free_bytes(PRIV)
        results["products"].append(record)
        SUMMARY.write_text(json.dumps(results, indent=2, sort_keys=True))
    results["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    results["summary"] = {
        "attempted": len(results["products"]),
        "recovered": sum(1 for item in results["products"]
                         if item.get("state") == "RECOVERED"),
        "failed": sum(1 for item in results["products"]
                      if item.get("state") == "FAILED"),
        "skipped": sum(1 for item in results["products"]
                       if item.get("state") == "SKIPPED"),
    }
    SUMMARY.write_text(json.dumps(results, indent=2, sort_keys=True))
    print(json.dumps(results["summary"], indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
