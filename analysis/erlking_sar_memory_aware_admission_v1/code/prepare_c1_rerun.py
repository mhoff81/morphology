#!/usr/bin/env python3
"""Prepare the frozen 12-product C1 manifest and union sparse selection.

Reconstructs the manifest and the S_REFERENCE_SPARSE_EVIDENCE_V1 union
selection deterministically from the frozen plans. No scientific value is
chosen here; selection is the union of every observation key.
"""
import json
import os

WORKLOAD = ("/home/projects/research/morphology/analysis/"
            "erlking_sar_full_c1_benchmark_v1/frozen_workload.json")
PRIV = "/home/projects/_erlking_sar_memory_admission_c1_private"
SIDECAR = ("/home/projects/observability-platform/sar/materializer/"
           "sparse_artifact_producer.py")


def observation_key(obs):
    return "|".join([obs["asset_id"], obs["acquisition_id"],
                     obs["observation_geometry_id"]])


def main():
    workload = json.load(open(WORKLOAD))["workload"]
    products, jobs, selection = [], [], set()
    for entry in workload:
        plan = json.load(open(entry["plan"]))
        pid = entry["product_id"]
        products.append({"product_id": pid, "plan_path": entry["plan"],
                         "acquisition_id": ""})
        index = 0
        for burst in plan.get("bursts", []):
            for obs in burst.get("observations", []):
                index += 1
                jobs.append({
                    "observation_id": f"{pid}:{index}",
                    "product_id": pid,
                    "asset_id": obs["asset_id"],
                    "acquisition_id": obs["acquisition_id"],
                    "observation_geometry_id": obs["observation_geometry_id"],
                    "scientific_contract_version": "OCV_V2",
                })
                selection.add(observation_key(obs))
    manifest = {
        "schema": "erlking-sar-execution-manifest/1",
        "execution_id": "exec:memory-admission-c1:12",
        "manifest_version": "1",
        "source_products": products,
        "observation_jobs": jobs,
        "scientific_contracts": {"OCV": "OCV_V2"},
        "resource_limits": {
            "max_concurrent_source_products": 1,
            "global_sar_io_workers": 1,
            "global_ocv_compute_workers": 8,
            "global_persistence_workers": 4,
            "queue_capacity": 32,
        },
        "output_root": f"{PRIV}/out",
        "checkpoint_root": f"{PRIV}/ckpt",
        "evidence_policy": {
            "mode": "BEST_EFFORT",
            "max_durable_evidence_bytes": 2000000000,
        },
        "source_provenance": "frozen full C1 workload; union sparse selection",
    }
    for path in ("out", "ckpt", "sparse_evidence", "bin"):
        os.makedirs(os.path.join(PRIV, path), exist_ok=True)
    json.dump(manifest, open(os.path.join(PRIV, "manifest.json"), "w"),
              indent=2)
    json.dump(sorted(selection),
              open(os.path.join(PRIV, "selection.json"), "w"), indent=2)
    print(json.dumps({
        "products": len(products), "observations": len(jobs),
        "selection_keys": len(selection),
        "sidecar": SIDECAR,
    }, indent=2))


if __name__ == "__main__":
    main()
