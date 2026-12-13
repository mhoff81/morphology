"""Temporary SLC lifecycle manager for corrected railway OCV processing.

This module implements only resource lifecycle concerns:

* an authorized temporary workspace,
* per-source-product ownership with multiple consumers,
* atomic staging and durable-output-gated cleanup,
* crash recovery that never deletes by modification time alone,
* disk-pressure backpressure.

It contains no OCV, P, S, support, projection or mask formula.  Scientific
processing remains owned by the frozen corrected Go engine and the frozen
real-SLC evidence.

The design mirrors the historical railway materializer: a source product is
evicted only after its durable derivatives are committed and verified, and only
when no consumer still needs it.  It never sums the whole source archive as a
simultaneous disk requirement.
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import shutil
import threading
from pathlib import Path

STAGE_ID = "RAILWAY_OCV_TEMPORARY_SLC_LIFECYCLE_FIX_V1"

DEFAULT_WORKSPACE_OVERHEAD_BYTES = 64 << 20
DEFAULT_SAFETY_RESERVE_BYTES = 1 << 30

RETENTION_TEMPORARY = "TEMPORARY"
RETENTION_REUSABLE_CACHE = "REUSABLE_CACHE"
RETENTION_DURABLE = "DURABLE_SCIENTIFIC_ARTIFACT"
RETENTION_FROZEN = "FROZEN_HISTORICAL_ARTIFACT"

CLEANUP_CLEANED = "CLEANED"
CLEANUP_DEFERRED = "CLEANUP_DEFERRED"


class LifecycleError(RuntimeError):
    """Fail-closed lifecycle contract violation."""


def canonical_json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False)


def sha256_file(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def directory_bytes(root: Path) -> int:
    total = 0
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and not path.is_symlink():
            total += path.stat().st_size
    return total


def _atomic_write(path: Path, data: bytes) -> dict:
    import hashlib
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    with open(staged, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(staged, path)
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


class LifecycleManager:
    """Authorized temporary workspace with product-level ownership."""

    def __init__(self, temp_root: Path, protected_roots=(),
                 reserve_bytes: int = DEFAULT_SAFETY_RESERVE_BYTES,
                 overhead_bytes: int = DEFAULT_WORKSPACE_OVERHEAD_BYTES,
                 free_bytes_fn=None, stage_id: str = STAGE_ID):
        self.temp_root = Path(temp_root)
        self.temp_root.mkdir(parents=True, exist_ok=True)
        self.root_real = self.temp_root.resolve()
        self.protected_roots = [Path(root).resolve()
                                for root in protected_roots]
        self.reserve_bytes = int(reserve_bytes)
        self.overhead_bytes = int(overhead_bytes)
        self.free_bytes_fn = free_bytes_fn or self._statvfs_free
        self.stage_id = stage_id
        self.ownership_root = self.root_real / "ownership"
        self.staging_root = self.root_real / "staging"
        self.checkpoint_root = self.root_real / "checkpoints"
        self.consumer_root = self.root_real / "consumers"
        for path in (self.ownership_root, self.staging_root,
                     self.checkpoint_root, self.consumer_root):
            path.mkdir(parents=True, exist_ok=True)
        self._thread_locks: dict[str, threading.Lock] = {}
        self._registry_guard = threading.Lock()

    # -- path safety -------------------------------------------------
    def safe_path(self, candidate: Path) -> Path:
        """Resolve a path and require it to stay inside the temp root."""
        path = Path(candidate)
        if not path.is_absolute():
            raise LifecycleError(f"path must be absolute: {path}")
        resolved = path.resolve()
        if resolved != self.root_real and not resolved.is_relative_to(
                self.root_real):
            raise LifecycleError(f"path escapes authorized temp root: {path}")
        return resolved

    def _require_temporary(self, path: Path) -> Path:
        resolved = self.safe_path(path)
        for protected in self.protected_roots:
            if resolved == protected or resolved.is_relative_to(protected):
                raise LifecycleError(
                    f"refusing to touch protected artifact: {resolved}")
        return resolved

    def _assert_no_symlink_components(self, path: Path) -> None:
        current = Path(path)
        while current != self.root_real and current != current.parent:
            if current.is_symlink():
                raise LifecycleError(f"symlink component rejected: {current}")
            current = current.parent

    # -- locks -------------------------------------------------------
    def _thread_lock(self, product_id: str) -> threading.Lock:
        with self._registry_guard:
            lock = self._thread_locks.get(product_id)
            if lock is None:
                lock = threading.Lock()
                self._thread_locks[product_id] = lock
            return lock

    class _ProductLock:
        def __init__(self, manager, product_id):
            self.manager = manager
            self.product_id = product_id
            self.thread_lock = manager._thread_lock(product_id)
            self.handle = None

        def __enter__(self):
            self.thread_lock.acquire()
            lock_path = self.manager.ownership_root / f"{self.product_id}.lock"
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            self.handle = open(lock_path, "a+")
            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
            return self

        def __exit__(self, *exc):
            try:
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
            finally:
                self.handle.close()
                self.thread_lock.release()
            return False

    # -- records -----------------------------------------------------
    def _record_path(self, product_id: str) -> Path:
        return self.safe_path(self.ownership_root / f"{product_id}.json")

    def _read_record(self, product_id: str):
        path = self._record_path(product_id)
        if not path.is_file():
            return None
        return json.loads(path.read_text())

    def _write_record(self, product_id: str, record: dict) -> None:
        _atomic_write(self._record_path(product_id),
                      (json.dumps(record, indent=2, sort_keys=True)
                       + "\n").encode())

    def _staging_dir(self, product_id: str) -> Path:
        return self.safe_path(self.staging_root / product_id)

    # -- lifecycle ---------------------------------------------------
    def acquire(self, product_id: str, consumer_id: str, source_identity: str,
                temp_artifact_identity: str) -> dict:
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                record = {
                    "product_id": product_id,
                    "source_identity": source_identity,
                    "temp_artifact_identity": temp_artifact_identity,
                    "active_consumers": [],
                    "pending_consumers": [],
                    "completed_consumers": [],
                    "cleanup_eligible": False,
                    "cleanup_status": "NOT_EVALUATED",
                    "payload_retention": "NOT_STAGED",
                    "eviction_state": "NOT_EVICTED",
                    "bytes_staged": 0,
                    "bytes_released": 0,
                    "fencing_token": 0,
                    "stage_owner": self.stage_id,
                    "sealed": False,
                }
            if record.get("stage_owner") != self.stage_id:
                raise LifecycleError(
                    f"foreign stage owns product {product_id}")
            if consumer_id not in record["active_consumers"]:
                record["active_consumers"].append(consumer_id)
            if consumer_id not in record["pending_consumers"]:
                record["pending_consumers"].append(consumer_id)
            record["fencing_token"] += 1
            self._write_record(product_id, record)
            return record

    def stage(self, product_id: str, relative: str, data: bytes) -> dict:
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise LifecycleError(f"unsafe staging relative path: {relative}")
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                raise LifecycleError(f"product not acquired: {product_id}")
            directory = self._staging_dir(product_id)
            self._assert_no_symlink_components(directory.parent)
            directory.mkdir(parents=True, exist_ok=True)
            target = self._require_temporary(directory / relative_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            written = _atomic_write(target, data)
            marker = directory / ".lifecycle.json"
            if not marker.exists():
                _atomic_write(marker, (json.dumps({
                    "stage_id": self.stage_id,
                    "product_id": product_id,
                    "source_identity": record["source_identity"],
                }, indent=2, sort_keys=True) + "\n").encode())
            record["payload_retention"] = "RETAINED"
            record["bytes_staged"] = directory_bytes(directory)
            self._write_record(product_id, record)
            return {"path": str(target), **written}

    def seal_checkpoint(self, product_id: str, payload: dict) -> dict:
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                raise LifecycleError(f"product not acquired: {product_id}")
            document = {
                "schema": "railway-ocv-temporary-slc-lifecycle/checkpoint/1",
                "stage_id": self.stage_id,
                "product_id": product_id,
                "source_identity": record["source_identity"],
                "temp_artifact_identity": record["temp_artifact_identity"],
                "payload": payload,
            }
            written = _atomic_write(
                self.safe_path(self.checkpoint_root / f"{product_id}.json"),
                (json.dumps(document, indent=2, sort_keys=True)
                 + "\n").encode())
            record["sealed"] = True
            record["checkpoint_sha256"] = written["sha256"]
            self._write_record(product_id, record)
            return {"path": str(self.checkpoint_root / f"{product_id}.json"),
                    **written}

    def consumer_complete(self, product_id: str, consumer_id: str,
                          durable_verified: bool) -> dict:
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                raise LifecycleError(f"product not acquired: {product_id}")
            if consumer_id in record["pending_consumers"]:
                record["pending_consumers"].remove(consumer_id)
            if consumer_id in record["active_consumers"]:
                record["active_consumers"].remove(consumer_id)
            if durable_verified:
                if consumer_id not in record["completed_consumers"]:
                    record["completed_consumers"].append(consumer_id)
            record["cleanup_eligible"] = self._eligible(record)
            self._write_record(product_id, record)
            return record

    def cancel(self, product_id: str, consumer_id: str,
               safe_to_release: bool) -> dict:
        """Cancel a consumer.  Temporary bytes are kept unless it is safe."""
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                return {"status": "NO_RECORD", "product_id": product_id}
            if consumer_id in record["pending_consumers"]:
                record["pending_consumers"].remove(consumer_id)
            if consumer_id in record["active_consumers"]:
                record["active_consumers"].remove(consumer_id)
            record["cleanup_eligible"] = bool(safe_to_release) and \
                self._eligible(record)
            self._write_record(product_id, record)
            return record

    def _eligible(self, record: dict) -> bool:
        return (record.get("sealed") is True
                and not record["active_consumers"]
                and not record["pending_consumers"]
                and record.get("payload_retention") == "RETAINED")

    def _durable_verified(self, record: dict) -> bool:
        if not record.get("sealed"):
            return False
        for consumer in record.get("completed_consumers") or []:
            if consumer not in self._dependencies(record["product_id"]):
                return False
        return True

    def register_dependency(self, product_id: str, consumer_id: str,
                            durable_path: Path, durable_sha256: str,
                            verified: bool) -> dict:
        path = self.safe_path(self.consumer_root / product_id /
                              f"{consumer_id}.json")
        document = {
            "product_id": product_id,
            "consumer_id": consumer_id,
            "durable_path": str(durable_path),
            "durable_sha256": durable_sha256,
            "verified": bool(verified),
        }
        written = _atomic_write(
            path, (json.dumps(document, indent=2, sort_keys=True)
                   + "\n").encode())
        return {"path": str(path), **written}

    def _dependencies(self, product_id: str) -> set:
        directory = self.safe_path(self.consumer_root / product_id)
        verified = set()
        if not directory.is_dir():
            return verified
        for path in sorted(directory.glob("*.json")):
            document = json.loads(path.read_text())
            if not document.get("verified"):
                continue
            durable = Path(document["durable_path"])
            if durable.is_file() and sha256_file(durable) == \
                    document["durable_sha256"]:
                verified.add(document["consumer_id"])
        return verified

    def cleanup(self, product_id: str) -> dict:
        with LifecycleManager._ProductLock(self, product_id):
            record = self._read_record(product_id)
            if record is None:
                return {"status": CLEANUP_DEFERRED,
                        "reason": "NO_OWNERSHIP_RECORD",
                        "product_id": product_id}
            reasons = []
            if not record.get("sealed"):
                reasons.append("CHECKPOINT_NOT_SEALED")
            if record["active_consumers"]:
                reasons.append("ACTIVE_CONSUMERS_REMAIN")
            if record["pending_consumers"]:
                reasons.append("PENDING_CONSUMERS_REMAIN")
            if not self._durable_verified(record):
                reasons.append("DURABLE_OUTPUT_NOT_VERIFIED")
            if record.get("payload_retention") == "EVICTED":
                return {"status": CLEANUP_CLEANED,
                        "reason": "ALREADY_EVICTED",
                        "product_id": product_id,
                        "bytes_released": 0}
            if reasons:
                record["cleanup_status"] = CLEANUP_DEFERRED
                record["cleanup_reason"] = reasons
                self._write_record(product_id, record)
                return {"status": CLEANUP_DEFERRED, "reason": reasons,
                        "product_id": product_id, "bytes_released": 0}
            directory = self._staging_dir(product_id)
            self._assert_no_symlink_components(directory.parent)
            target = self._require_temporary(directory)
            released = directory_bytes(target) if target.exists() else 0
            if target.exists():
                if target.is_symlink():
                    raise LifecycleError(
                        f"refusing to delete symlink: {target}")
                shutil.rmtree(target)
            if target.exists() and any(target.iterdir()):
                raise LifecycleError(
                    f"eviction verification failed: {target}")
            record["payload_retention"] = "EVICTED"
            record["eviction_state"] = "EVICTED"
            record["cleanup_status"] = CLEANUP_CLEANED
            record["cleanup_reason"] = "DURABLE_VERIFIED_AND_RELEASED"
            record["bytes_released"] = released
            self._write_record(product_id, record)
            return {"status": CLEANUP_CLEANED, "product_id": product_id,
                    "bytes_released": released,
                    "reason": "DURABLE_VERIFIED_AND_RELEASED"}

    # -- disk pressure ----------------------------------------------
    def _statvfs_free(self) -> int:
        try:
            stat = os.statvfs(self.root_real)
        except OSError as exc:
            raise LifecycleError(f"statvfs failed: {exc}")
        return int(stat.f_bavail) * int(stat.f_frsize)

    def disk_state(self, required_bytes: int = 0) -> dict:
        free = int(self.free_bytes_fn())
        required = int(required_bytes) + self.overhead_bytes + \
            self.reserve_bytes
        return {
            "free_bytes": free,
            "required_peak_bytes": required,
            "reserve_bytes": self.reserve_bytes,
            "overhead_bytes": self.overhead_bytes,
            "pressure": free < required,
            "sufficient": free >= required,
        }

    # -- crash recovery ---------------------------------------------
    def scan_recovery(self) -> dict:
        records = {}
        for path in sorted(self.ownership_root.glob("*.json")):
            record = json.loads(path.read_text())
            product_id = record["product_id"]
            staging = self._staging_dir(product_id)
            durable = self._durable_verified(record)
            if record["active_consumers"] or record["pending_consumers"]:
                state = "INTERRUPTED_RECOVERABLE"
            elif durable and self._eligible(record):
                state = "SAFE_TO_CLEAN"
            elif record.get("payload_retention") == "EVICTED":
                state = "ALREADY_EVICTED"
            else:
                state = "RETAINED_UNRESOLVED"
            records[product_id] = {
                "state": state,
                "staging_present": staging.exists(),
                "durable_verified": durable,
                "active_consumers": record["active_consumers"],
                "pending_consumers": record["pending_consumers"],
            }
        orphans = []
        known = set(records)
        for directory in sorted(self.staging_root.iterdir()):
            if not directory.is_dir() or directory.name in known:
                continue
            marker_path = directory / ".lifecycle.json"
            marker = (json.loads(marker_path.read_text())
                      if marker_path.is_file() else None)
            classified = "ORPHAN_UNVERIFIED"
            if marker and marker.get("stage_id") == self.stage_id:
                classified = "ORPHAN_VERIFIED"
            orphans.append({"directory": directory.name,
                            "classification": classified,
                            "bytes": directory_bytes(directory),
                            "marker": marker})
        return {"products": records, "orphans": orphans}

    def recover(self, delete_verified_orphans: bool = False) -> dict:
        scan = self.scan_recovery()
        actions = []
        for product_id, item in sorted(scan["products"].items()):
            if item["state"] == "SAFE_TO_CLEAN":
                actions.append({"product_id": product_id,
                                "action": self.cleanup(product_id)})
        for orphan in scan["orphans"]:
            if (delete_verified_orphans
                    and orphan["classification"] == "ORPHAN_VERIFIED"):
                target = self._require_temporary(
                    self.staging_root / orphan["directory"])
                shutil.rmtree(target)
                actions.append({"directory": orphan["directory"],
                                "action": {"status": CLEANUP_CLEANED,
                                           "bytes_released": orphan["bytes"]}})
            else:
                actions.append({"directory": orphan["directory"],
                                "action": {"status": CLEANUP_DEFERRED,
                                           "reason": orphan["classification"]}})
        return {"scan": scan, "actions": actions}
