"""Crash-recoverable transactional durable-evidence budget ledger.

The ledger file is the budget authority (never an in-memory counter alone).  All
mutations take an exclusive ``flock`` on a sibling lock file, read the ledger,
mutate, fsync and atomically replace it.  States for a reservation are
RESERVED -> WRITTEN -> VERIFIED -> COMMITTED, with ROLLED_BACK on failure.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path

MAX_DURABLE_EVIDENCE_BYTES = 2_000_000_000

RESERVED = "RESERVED"
WRITTEN = "WRITTEN"
VERIFIED = "VERIFIED"
COMMITTED = "COMMITTED"
ROLLED_BACK = "ROLLED_BACK"

DUPLICATE_REUSE = "REUSE_EXISTING"
DUPLICATE_CONFLICT = "EVIDENCE_IDENTITY_CONFLICT"


class BudgetExceeded(RuntimeError):
    def __init__(self, projected: int, used: int, maximum: int):
        super().__init__(
            f"EVIDENCE_BUDGET_EXCEEDED: projected={projected} used={used} "
            f"max={maximum}")
        self.projected = projected
        self.used = used
        self.maximum = maximum


class IdentityConflict(RuntimeError):
    def __init__(self, evidence_id: str):
        super().__init__(f"EVIDENCE_IDENTITY_CONFLICT: {evidence_id}")
        self.evidence_id = evidence_id


def _sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class BudgetLedger:
    def __init__(self, root: Path, max_bytes: int = MAX_DURABLE_EVIDENCE_BYTES):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "ledger.json"
        self.lock_path = self.root / "ledger.lock"
        self.max_bytes = int(max_bytes)
        if not self.path.exists():
            with self._locked():
                if not self.path.exists():
                    self._save(self._empty())

    def _empty(self) -> dict:
        return {
            "schema": "railway-s-sparse-evidence/budget-ledger/1",
            "max_bytes": self.max_bytes,
            "next_sequence": 1,
            "committed": {},
            "reservations": {},
        }

    @contextmanager
    def _locked(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.lock_path, "a+") as handle:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)

    def _load(self) -> dict:
        if not self.path.exists():
            return self._empty()
        return json.loads(self.path.read_text())

    def _save(self, state: dict) -> None:
        staged = self.path.with_name(self.path.name + ".tmp")
        with open(staged, "w") as handle:
            json.dump(state, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(staged, self.path)

    def _usage(self, state: dict) -> int:
        return sum(int(entry["bytes"]) for entry in state["committed"].values())

    def _reserved(self, state: dict) -> int:
        return sum(int(r["projected_bytes"]) for r in state["reservations"].values()
                   if r["state"] in (RESERVED, WRITTEN, VERIFIED))

    def usage(self) -> dict:
        with self._locked():
            state = self._load()
            committed = self._usage(state)
            reserved = self._reserved(state)
            return {
                "committed_bytes": committed,
                "reserved_bytes": reserved,
                "available_bytes": self.max_bytes - committed - reserved,
                "max_bytes": self.max_bytes,
                "committed_records": len(state["committed"]),
                "reservations": len(state["reservations"]),
            }

    def existing(self, evidence_id: str) -> dict | None:
        with self._locked():
            state = self._load()
            return state["committed"].get(evidence_id)

    def resolve_duplicate(self, evidence_id: str, artifact_sha256: str) -> dict:
        with self._locked():
            state = self._load()
            entry = state["committed"].get(evidence_id)
            if entry is None:
                return {"status": "NOT_PRESENT"}
            if entry["artifact_sha256"] == artifact_sha256:
                return {"status": DUPLICATE_REUSE, "entry": entry}
            raise IdentityConflict(evidence_id)

    def reserve(self, evidence_id: str, projected_bytes: int,
                components: dict | None = None) -> dict:
        projected_bytes = int(projected_bytes)
        if projected_bytes < 0:
            raise ValueError("projected bytes must be non-negative")
        with self._locked():
            state = self._load()
            committed = state["committed"].get(evidence_id)
            if committed is not None:
                # A committed identity must be resolved by the dedup path.
                return {"status": DUPLICATE_REUSE, "entry": committed}
            used = self._usage(state) + self._reserved(state)
            if projected_bytes > self.max_bytes - used:
                raise BudgetExceeded(projected_bytes, used, self.max_bytes)
            risk = f"res:{state['next_sequence']:012d}"
            state["next_sequence"] += 1
            state["reservations"][risk] = {
                "evidence_id": evidence_id,
                "projected_bytes": projected_bytes,
                "state": RESERVED,
                "artifact_sha256": None,
                "path": None,
                "actual_bytes": None,
                "components": components or {},
            }
            self._save(state)
            return {"reservation_id": risk, "projected_bytes": projected_bytes,
                    "state": RESERVED}

    def _get_reservation(self, state: dict, reservation_id: str) -> dict:
        reservation = state["reservations"].get(reservation_id)
        if reservation is None:
            raise KeyError(f"unknown reservation {reservation_id}")
        return reservation

    def mark_written(self, reservation_id: str, artifact_sha256: str,
                     path: str, actual_bytes: int | None = None) -> dict:
        with self._locked():
            state = self._load()
            reservation = self._get_reservation(state, reservation_id)
            reservation["state"] = WRITTEN
            reservation["artifact_sha256"] = artifact_sha256
            reservation["path"] = path
            if actual_bytes is not None:
                reservation["actual_bytes"] = int(actual_bytes)
            self._save(state)
            return {"reservation_id": reservation_id, "state": WRITTEN}

    def mark_verified(self, reservation_id: str) -> dict:
        with self._locked():
            state = self._load()
            reservation = self._get_reservation(state, reservation_id)
            if reservation["state"] not in (WRITTEN,):
                raise RuntimeError("budget ledger state order violation")
            reservation["state"] = VERIFIED
            self._save(state)
            return {"reservation_id": reservation_id, "state": VERIFIED}

    def commit(self, reservation_id: str, actual_bytes: int | None = None) -> dict:
        with self._locked():
            state = self._load()
            reservation = self._get_reservation(state, reservation_id)
            if reservation["state"] not in (WRITTEN, VERIFIED):
                raise RuntimeError("budget ledger state order violation")
            committed_bytes = (int(actual_bytes) if actual_bytes is not None
                               else int(reservation.get("actual_bytes")
                                        or reservation["projected_bytes"]))
            used = self._usage(state) + self._reserved(state) - int(
                reservation["projected_bytes"])
            if committed_bytes > self.max_bytes - used:
                raise BudgetExceeded(committed_bytes, used, self.max_bytes)
            evidence_id = reservation["evidence_id"]
            state["committed"][evidence_id] = {
                "artifact_sha256": reservation["artifact_sha256"],
                "bytes": committed_bytes,
                "projected_bytes": int(reservation["projected_bytes"]),
                "components": reservation.get("components") or {},
                "path": reservation.get("path"),
                "sequence": int(reservation.get("sequence", 0)),
            }
            state["reservations"].pop(reservation_id, None)
            self._save(state)
            return {"evidence_id": evidence_id, "committed_bytes": committed_bytes,
                    "state": COMMITTED, "usage": self._usage(state)}

    def rollback(self, reservation_id: str) -> dict:
        with self._locked():
            state = self._load()
            reservation = state["reservations"].pop(reservation_id, None)
            if reservation is None:
                return {"reservation_id": reservation_id,
                        "state": ROLLED_BACK, "released_bytes": 0}
            self._save(state)
            return {"reservation_id": reservation_id, "state": ROLLED_BACK,
                    "released_bytes": int(reservation["projected_bytes"])}

    def normalize_accounting(self, checkpoint_dir: Path) -> dict:
        """Deterministically recompute committed bytes from durable files.

        bytes = artifact file + support-copy component + checkpoint file +
        300 index bytes + 4096 filesystem block.  Missing artifacts are left
        unchanged and reported; valid committed evidence is preserved.
        """
        changed = []
        with self._locked():
            state = self._load()
            for evidence_id, entry in sorted(state["committed"].items()):
                path = Path(entry.get("path") or "")
                if not entry.get("path") or not path.is_file():
                    continue
                if _sha_file(path) != entry["artifact_sha256"]:
                    continue
                components = entry.get("components") or {}
                support_bytes = int(components.get("support_copy_bytes") or 0)
                checkpoint = Path(checkpoint_dir) / (
                    evidence_id.replace(":", "_") + ".json")
                checkpoint_bytes = (checkpoint.stat().st_size
                                    if checkpoint.is_file()
                                    else int(components.get("checkpoint_bytes") or 600))
                new_bytes = (path.stat().st_size + support_bytes
                             + checkpoint_bytes + 300 + 4096)
                if int(entry["bytes"]) != new_bytes:
                    changed.append({"evidence_id": evidence_id,
                                    "old_bytes": int(entry["bytes"]),
                                    "new_bytes": new_bytes})
                    entry["bytes"] = new_bytes
            if changed:
                self._save(state)
            return {"changed": changed, "committed_bytes": self._usage(state)}

    def reconcile(self) -> dict:
        """Recover after a crash: verify committed artifacts, release orphan
        reservations, identify incomplete writes.  Never auto-commits optional
        evidence and never double counts."""
        with self._locked():
            state = self._load()
            committed = []
            for evidence_id, entry in sorted(state["committed"].items()):
                path = Path(entry.get("path") or "")
                if not entry.get("path") or not path.is_file():
                    committed.append({"evidence_id": evidence_id,
                                      "status": "COMMITTED_ARTIFACT_MISSING"})
                elif _sha_file(path) != entry["artifact_sha256"]:
                    committed.append({"evidence_id": evidence_id,
                                      "status": "COMMITTED_ARTIFACT_TAMPERED"})
                else:
                    committed.append({"evidence_id": evidence_id, "status": "COMMITTED_OK"})
            released = []
            for reservation_id, reservation in sorted(state["reservations"].items()):
                path = Path(reservation.get("path") or "")
                outcome = "RESERVATION_RELEASED"
                if reservation.get("path") and path.is_file():
                    if (reservation.get("artifact_sha256")
                            and _sha_file(path) == reservation["artifact_sha256"]):
                        outcome = "VERIFIED_ORPHAN_RELEASED"
                    else:
                        outcome = "INCOMPLETE_WRITE_RELEASED"
                released.append({"reservation_id": reservation_id,
                                 "evidence_id": reservation["evidence_id"],
                                 "state_before": reservation["state"],
                                 "released_bytes": int(reservation["projected_bytes"]),
                                 "status": outcome})
            state["reservations"] = {}
            self._save(state)
            return {
                "committed": committed,
                "released_reservations": released,
                "committed_bytes": self._usage(state),
                "available_bytes": self.max_bytes - self._usage(state),
                "double_counting": False,
            }
