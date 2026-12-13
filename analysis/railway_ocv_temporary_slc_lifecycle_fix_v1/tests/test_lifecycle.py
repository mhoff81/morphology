"""Cleanup, ownership, crash-recovery and concurrency tests (T01-T18)."""
from __future__ import annotations

import hashlib
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "code"))
from lifecycle import LifecycleError, LifecycleManager, directory_bytes, sha256_file  # noqa: E402


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_manager(tmp_path: Path, free=None, protected=()):
    temp = tmp_path / "temp"
    manager = LifecycleManager(temp, protected_roots=protected,
                               reserve_bytes=1024,
                               overhead_bytes=1024,
                               free_bytes_fn=free)
    return manager, temp


def durable(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / "durable" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def prepare(manager, product, consumer, tmp_path, verified=True,
            seal=True, payload=b"payload"):
    manager.acquire(product, consumer, f"src:{product}", f"tmp:{product}")
    manager.stage(product, "window.bin", payload)
    if seal:
        manager.seal_checkpoint(product, {"consumer": consumer})
    path = durable(tmp_path, f"{product}-{consumer}.json",
                   json.dumps({"consumer": consumer}).encode())
    manager.register_dependency(product, consumer, path, sha256_file(path),
                                verified)
    return path


def test_t01_single_consumer_cleanup(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    manager.consumer_complete("p1", "c1", durable_verified=True)
    result = manager.cleanup("p1")
    assert result["status"] == "CLEANED"
    assert result["bytes_released"] > 0
    assert not (manager.staging_root / "p1").exists()


def test_t02_multiple_consumers_share_product(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path, seal=False)
    prepare(manager, "p1", "c2", tmp_path, seal=False)
    record = manager._read_record("p1")
    assert set(record["active_consumers"]) == {"c1", "c2"}
    assert record["payload_retention"] == "RETAINED"


def test_t03_cleanup_waits_for_final_consumer(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    prepare(manager, "p1", "c2", tmp_path, seal=False)
    manager.seal_checkpoint("p1", {"consumers": 2})
    manager.consumer_complete("p1", "c1", durable_verified=True)
    deferred = manager.cleanup("p1")
    assert deferred["status"] == "CLEANUP_DEFERRED"
    assert "ACTIVE_CONSUMERS_REMAIN" in deferred["reason"]
    manager.consumer_complete("p1", "c2", durable_verified=True)
    cleaned = manager.cleanup("p1")
    assert cleaned["status"] == "CLEANED"


def test_t04_output_commit_failure_prevents_deletion(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path, verified=False)
    manager.consumer_complete("p1", "c1", durable_verified=True)
    result = manager.cleanup("p1")
    assert result["status"] == "CLEANUP_DEFERRED"
    assert "DURABLE_OUTPUT_NOT_VERIFIED" in result["reason"]
    assert (manager.staging_root / "p1").exists()


def test_t05_checkpoint_failure_preserves_recovery(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path, seal=False)
    manager.consumer_complete("p1", "c1", durable_verified=True)
    result = manager.cleanup("p1")
    assert result["status"] == "CLEANUP_DEFERRED"
    assert "CHECKPOINT_NOT_SEALED" in result["reason"]
    assert (manager.staging_root / "p1").exists()


def test_t06_cancellation_releases_safe_temporary(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    manager.cancel("p1", "c1", safe_to_release=True)
    manager.seal_checkpoint("p1", {"cancelled": True})
    result = manager.cleanup("p1")
    assert result["status"] == "CLEANED"


def test_t07_crash_leaves_recoverable_state(tmp_path):
    manager, temp = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    scan = manager.scan_recovery()
    assert scan["products"]["p1"]["state"] == "INTERRUPTED_RECOVERABLE"
    assert scan["products"]["p1"]["staging_present"] is True


def test_t08_restart_identifies_orphans(tmp_path):
    manager, temp = make_manager(tmp_path)
    verified = manager.staging_root / "orphan-verified"
    verified.mkdir(parents=True)
    (verified / "x.bin").write_bytes(b"x")
    (verified / ".lifecycle.json").write_text(json.dumps(
        {"stage_id": manager.stage_id, "product_id": "orphan-verified"}))
    unknown = manager.staging_root / "orphan-unknown"
    unknown.mkdir(parents=True)
    (unknown / "y.bin").write_bytes(b"y")
    scan = manager.scan_recovery()
    classes = {o["directory"]: o["classification"] for o in scan["orphans"]}
    assert classes["orphan-verified"] == "ORPHAN_VERIFIED"
    assert classes["orphan-unknown"] == "ORPHAN_UNVERIFIED"
    recovery = manager.recover(delete_verified_orphans=True)
    assert not verified.exists()
    assert unknown.exists()
    actions = {a.get("directory"): a["action"] for a in recovery["actions"]}
    assert actions["orphan-verified"]["status"] == "CLEANED"
    assert actions["orphan-unknown"]["status"] == "CLEANUP_DEFERRED"


def test_t09_cleanup_cannot_escape_temp_root(tmp_path):
    manager, _ = make_manager(tmp_path)
    with pytest.raises(LifecycleError):
        manager.safe_path(Path("/tmp/outside"))
    with pytest.raises(LifecycleError):
        manager.acquire("p1", "c1", "src", "tmp")
        manager.stage("p1", "../escape.bin", b"x")


def test_t10_symlink_escape_rejected(tmp_path):
    manager, _ = make_manager(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    manager.acquire("p1", "c1", "src", "tmp")
    manager.stage("p1", "ok.bin", b"ok")
    link = manager.staging_root / "p1" / "link"
    link.symlink_to(outside)
    with pytest.raises(LifecycleError):
        manager.stage("p1", "link/evil.bin", b"evil")
    with pytest.raises(LifecycleError):
        manager._require_temporary(link / "evil.bin")


def test_t11_immutable_cache_never_deleted(tmp_path):
    cache = tmp_path / "immutable_cache"
    cache.mkdir()
    (cache / "product.bin").write_bytes(b"cached")
    manager, _ = make_manager(tmp_path, protected=[cache])
    with pytest.raises(LifecycleError):
        manager._require_temporary(cache / "product.bin")


def test_t12_frozen_artifacts_never_deleted(tmp_path):
    frozen = tmp_path / "frozen_population"
    frozen.mkdir()
    (frozen / "manifest.json").write_bytes(b"{}")
    manager, _ = make_manager(tmp_path, protected=[frozen])
    with pytest.raises(LifecycleError):
        manager._require_temporary(frozen / "manifest.json")


def test_t13_disk_pressure_pauses_scheduling(tmp_path):
    manager, _ = make_manager(tmp_path, free=lambda: 100)
    state = manager.disk_state(required_bytes=10_000)
    assert state["pressure"] is True
    assert state["sufficient"] is False


def test_t14_resource_recovery_resumes(tmp_path):
    values = iter([100, 10 ** 9])
    manager, _ = make_manager(tmp_path, free=lambda: next(values))
    assert manager.disk_state(required_bytes=10_000)["pressure"] is True
    assert manager.disk_state(required_bytes=10_000)["pressure"] is False


def test_t15_repeated_execution_idempotent(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    manager.consumer_complete("p1", "c1", durable_verified=True)
    first = manager.cleanup("p1")
    second = manager.cleanup("p1")
    assert first["status"] == "CLEANED"
    assert second["status"] == "CLEANED"
    assert second["reason"] == "ALREADY_EVICTED"
    assert second["bytes_released"] == 0


def test_t16_worker_ordering_does_not_change_outputs(tmp_path):
    def run(order):
        manager, _ = make_manager(tmp_path / f"run-{order[0]}")
        for consumer in order:
            prepare(manager, "p1", consumer, tmp_path / f"run-{order[0]}",
                    seal=False)
        manager.seal_checkpoint("p1", {"order": "irrelevant"})
        for consumer in order:
            manager.consumer_complete("p1", consumer, durable_verified=True)
        cleanup = manager.cleanup("p1")
        record = manager._read_record("p1")
        return {
            "consumers": sorted(record["completed_consumers"]),
            "evicted": record["eviction_state"],
            "status": cleanup["status"],
        }

    assert run(["c1", "c2"]) == run(["c2", "c1"])


def test_t17_no_thread_leak(tmp_path):
    before = threading.active_count()
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path)
    manager.consumer_complete("p1", "c1", durable_verified=True)
    manager.cleanup("p1")
    manager.scan_recovery()
    assert threading.active_count() == before


def test_t18_no_concurrent_cleanup_race(tmp_path):
    manager, _ = make_manager(tmp_path)
    prepare(manager, "p1", "c1", tmp_path, seal=False)
    prepare(manager, "p1", "c2", tmp_path, seal=False)
    manager.seal_checkpoint("p1", {"consumers": 2})
    errors = []

    def worker(consumer):
        try:
            manager.consumer_complete("p1", consumer, durable_verified=True)
            manager.cleanup("p1")
        except Exception as exc:  # pragma: no cover - failure path
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(c,))
               for c in ("c1", "c2")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    record = manager._read_record("p1")
    assert record["eviction_state"] == "EVICTED"
    assert not (manager.staging_root / "p1").exists()
