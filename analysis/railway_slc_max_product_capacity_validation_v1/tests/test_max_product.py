"""Stage tests for the largest-product capacity validation."""
from __future__ import annotations

import json
import sys
from pathlib import Path

STAGE = Path(__file__).resolve().parent.parent
RESEARCH = STAGE.parents[1]
sys.path.insert(0, str(STAGE / "code"))
sys.path.insert(0, str(STAGE.parent / "railway_ocv_temporary_slc_lifecycle_fix_v1" / "code"))

from lifecycle import LifecycleManager  # noqa: E402

PRODUCT_ID = "37fefbfc-9d0b-4018-a8e3-5654f7837396"
EXPECTED_BYTES = 4_306_916_456


def read_json(path):
    return json.loads(Path(path).read_text())


def test_payload_verified_against_frozen_manifest():
    payload = read_json(STAGE / "results" / "max_product_payload_capacity.json")
    assert payload["expected_total_bytes"] == EXPECTED_BYTES
    assert payload["verified_total_bytes"] == EXPECTED_BYTES
    assert payload["all_verified"] is True
    assert all(item["verified"] for item in payload["transfers"])


def test_payload_peak_storage_and_eviction():
    payload = read_json(STAGE / "results" / "max_product_payload_capacity.json")
    assert payload["peak_staging_bytes"] == EXPECTED_BYTES
    assert payload["peak_local_storage_bytes"] > EXPECTED_BYTES
    assert payload["min_free_bytes"] > (1 << 30)
    assert payload["evicted"] is True
    assert payload["eviction_verified"] is True
    assert payload["final_free_bytes"] >= payload["min_free_bytes"]


def test_largest_product_selection():
    manifest = read_json(RESEARCH / "data" / "21_corrected_ocv_population" /
                         "manifests" / "product" / f"{PRODUCT_ID}.json")
    total = sum(int(item["bytes"]) for item in manifest["source"]["files"])
    assert total == EXPECTED_BYTES
    assert (manifest["counts"]["observations_expected"] == 27)


def test_frozen_materializer_failed_closed_on_ambiguity():
    run = read_json(STAGE / "results" / "max_product_run.json")
    assert run["status"] == "FAILED"
    assert "SOURCE_IDENTITY_MISMATCH" in (run.get("log_tail") or "")


def test_consumer_plan_count():
    plan = read_json(RESEARCH / "data" / "21_corrected_ocv_population" /
                     "work" / "plans" / f"{PRODUCT_ID}.json")
    observations = [obs for burst in plan["bursts"] for obs in burst["observations"]]
    assert len(observations) == 27
    assert len(plan["bursts"]) == 8


def test_shared_product_not_deleted_until_last_consumer(tmp_path):
    manager = LifecycleManager(tmp_path / "temp")
    manager.acquire("p", "c1", "src", "tmp")
    manager.acquire("p", "c2", "src", "tmp")
    manager.stage("p", "w.bin", b"w")
    assert manager.cleanup("p")["status"] == "CLEANUP_DEFERRED"
    for consumer in ("c1", "c2"):
        durable = tmp_path / f"{consumer}.json"
        durable.write_bytes(consumer.encode())
        manager.register_dependency("p", consumer, durable,
                                    __import__("hashlib").sha256(
                                        durable.read_bytes()).hexdigest(), True)
        manager.consumer_complete("p", consumer, durable_verified=True)
    manager.seal_checkpoint("p", {"c": 2})
    assert manager.cleanup("p")["status"] == "CLEANED"


def test_backpressure_pause_and_resume(tmp_path):
    values = iter([100, 10 ** 12])
    manager = LifecycleManager(tmp_path / "temp", reserve_bytes=1 << 30,
                               overhead_bytes=1 << 20,
                               free_bytes_fn=lambda: next(values))
    assert manager.disk_state(required_bytes=EXPECTED_BYTES)["pressure"] is True
    assert manager.disk_state(required_bytes=EXPECTED_BYTES)["sufficient"] is True
