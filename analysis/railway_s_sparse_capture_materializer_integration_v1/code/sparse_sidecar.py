#!/usr/bin/env python3
"""Sparse evidence writer sidecar for the product-pinned materializer.

Uses the frozen S_REFERENCE_SPARSE_EVIDENCE_V1 format, independent decoder and
transactional budget ledger. It never computes S and never changes OCV.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

SPARSE_CODE = Path("/home/projects/research/morphology/analysis/"
                   "railway_s_sparse_intensity_evidence_v1/code")
sys.path.insert(0, str(SPARSE_CODE))
import sparse_format as fmt  # noqa: E402
import budget_ledger as bl  # noqa: E402
import sparse_decoder as decoder  # noqa: E402

import numpy as np  # noqa: E402

MAX_BYTES = 2_000_000_000


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".tmp")
    staged.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(staged, path)


def result(status: str, **extra) -> None:
    payload = {"status": status}
    payload.update(extra)
    print(json.dumps(payload, sort_keys=True))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--payload", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--support", required=True)
    parser.add_argument("--support-sha", required=True)
    parser.add_argument("--mask-sha", default="")
    parser.add_argument("--raw-validation", default="")
    parser.add_argument("--fail", default="")
    args = parser.parse_args()
    payload = json.loads(Path(args.payload).read_text())
    root = Path(args.root)
    for directory in ("artifacts", "checkpoints", "supports", "budget", "index"):
        (root / directory).mkdir(parents=True, exist_ok=True)
    support = Path(args.support)
    if not support.is_file():
        result("NOT_RETAINED_SOURCE", error="support artifact missing")
        return 0
    support_file_sha = sha_file(support)
    try:
        support_record = json.loads(support.read_text())
    except Exception as exc:
        result("INVALID", error=f"EVIDENCE_SUPPORT_IDENTITY_MISMATCH: {exc}")
        return 0
    if args.support_sha and support_record.get("support_sha256") != args.support_sha:
        result("INVALID", error="EVIDENCE_SUPPORT_IDENTITY_MISMATCH: canonical")
        return 0
    support_artifact_sha = support_file_sha
    support_target = root / "supports" / f"{support_artifact_sha}.json"
    support_bytes = support.stat().st_size
    if not support_target.is_file():
        support_target.write_bytes(support.read_bytes())
    if sha_file(support_target) != support_artifact_sha:
        result("INVALID", error="EVIDENCE_SUPPORT_IDENTITY_MISMATCH: copy")
        return 0
    identity = dict(payload["identity"])
    identity["support_artifact_location"] = (
        f"supports/{support_artifact_sha}.json")
    identity["support_artifact_sha256"] = support_artifact_sha
    if args.mask_sha:
        identity["qualified_mask_identity"] = args.mask_sha
    cells = payload["cells"]
    intensities = payload["intensities"]
    validity = payload["validity"]
    invalid_statuses = payload["invalid_statuses"]
    ordered = sorted(zip(cells, intensities, validity),
                     key=lambda item: (item[0][0], item[0][1]))
    identity["support_cells_sha256"] = fmt.support_cells_sha256(
        [cell for cell, _, _ in ordered])
    identity.setdefault("evidence_contract_version",
                        fmt.S_EVIDENCE_CONTRACT_VERSION)
    identity.setdefault("evidence_coverage_contract",
                        "EVIDENCE_COVERAGE_CONTRACT_V1")
    try:
        fmt.validate_identity(identity)
    except ValueError as exc:
        result("INVALID", error=str(exc))
        return 0
    counts = {
        "support_cells": len(ordered),
        "valid": 0,
        "valid_zero": 0,
        "valid_nonzero": 0,
        "invalid": 0,
        "missing": 0,
    }
    flags = []
    values = []
    statuses = []
    for cell, intensity, valid in ordered:
        flags.append(int(valid))
        values.append(int(intensity))
        if valid:
            counts["valid"] += 1
            if int(intensity) == 0:
                counts["valid_zero"] += 1
            else:
                counts["valid_nonzero"] += 1
    for status in invalid_statuses:
        statuses.append(int(status))
        if int(status) == 0:
            counts["invalid"] += 1
        else:
            counts["missing"] += 1
    extraction = {
        "cells": [tuple(cell) for cell, _, _ in ordered],
        "intensity": np.asarray(values, dtype="<u4"),
        "validity_bits": flags,
        "invalid_statuses": statuses,
        "counts": counts,
    }
    numerical = "NOT_REQUESTED"
    if args.raw_validation:
        raw_path = Path(args.raw_validation)
        if not raw_path.is_file():
            result("INVALID", error="SOURCE_SAMPLES_UNAVAILABLE")
            return 0
        raw = raw_path.read_bytes()
        width = int(identity["native_window_dimensions"][1])
        height = int(identity["native_window_dimensions"][0])
        try:
            dense_intensity, _ = fmt.intensity_from_complex_le(raw, width, height)
        except ValueError as exc:
            result("INVALID", error=f"EVIDENCE_ENCODING_INVALID: {exc}")
            return 0
        mismatches = 0
        checked = 0
        for (row, col), intensity, valid in ordered:
            if not valid:
                continue
            checked += 1
            if int(dense_intensity[row, col]) != int(intensity):
                mismatches += 1
        numerical = "PASS" if mismatches == 0 else "FAIL"
        if mismatches:
            result("INVALID", error="NUMERICAL_PARITY_FAILED",
                   numerical_validation=f"FAIL:{mismatches}/{checked}")
            return 0
        numerical = f"PASS:{checked}"
    artifact, info = fmt.build_artifact(identity, extraction)
    evidence_id = info["metadata"]["evidence_id"]
    artifact_path = root / "artifacts" / f"{evidence_id.replace(':', '_')}.spsv1"
    ledger = bl.BudgetLedger(root / "budget", max_bytes=MAX_BYTES)
    existing = ledger.existing(evidence_id)
    if existing is not None:
        if existing.get("artifact_sha256") != info["artifact_sha256"]:
            result("EVIDENCE_IDENTITY_CONFLICT",
                   error="EVIDENCE_IDENTITY_CONFLICT")
            return 0
        if not artifact_path.is_file() or sha_file(artifact_path) != \
                existing["artifact_sha256"]:
            result("INVALID", error="EVIDENCE_HASH_MISMATCH: existing artifact")
            return 0
        result("COMPLETE", evidence_id=evidence_id,
               artifact_sha256=info["artifact_sha256"],
               artifact_bytes=int(existing["bytes"]),
               cells=len(ordered), numerical_validation=numerical,
               deduplication=bl.DUPLICATE_REUSE)
        return 0
    projected = info["bytes"] + support_bytes + 8192 + 4096
    try:
        reservation = ledger.reserve(evidence_id, projected, {
            "artifact_bytes": info["bytes"],
            "support_copy_bytes": support_bytes,
            "checkpoint_bytes": 2048,
            "index_bytes": 4096,
            "filesystem_block": 4096,
        })
    except bl.BudgetExceeded as exc:
        result("NOT_RETAINED_BUDGET", error=str(exc))
        return 0
    except bl.IdentityConflict:
        result("EVIDENCE_IDENTITY_CONFLICT",
               error="EVIDENCE_IDENTITY_CONFLICT")
        return 0
    rid = reservation["reservation_id"]
    if args.fail == "after-reserve":
        ledger.rollback(rid)
        result("EVIDENCE_PERSISTENCE_FAILED",
               error="EVIDENCE_PERSISTENCE_FAILED: injected after reserve")
        return 0
    written = None
    try:
        fmt.write_artifact_atomic(artifact_path, artifact)
        written = {"path": str(artifact_path),
                   "artifact_sha256": info["artifact_sha256"],
                   "bytes": artifact_path.stat().st_size}
        if sha_file(artifact_path) != info["artifact_sha256"]:
            raise RuntimeError("EVIDENCE_HASH_MISMATCH: artifact")
        ledger.mark_written(rid, info["artifact_sha256"], str(artifact_path),
                            actual_bytes=written["bytes"])
        if args.fail == "after-write":
            raise RuntimeError("EVIDENCE_PERSISTENCE_FAILED: injected after write")
        checkpoint = {
            "schema": "railway-s-sparse-evidence/checkpoint/1",
            "evidence_id": evidence_id,
            "source_product_id": identity["source_product_id"],
            "acquisition_id": identity["acquisition_id"],
            "annotation_sha256": identity["annotation_sha256"],
            "support_identity": identity["measurement_support_id"],
            "support_artifact_sha256": support_artifact_sha,
            "support_canonical_sha256": args.support_sha,
            "support_cells_sha256": identity["support_cells_sha256"],
            "evidence_contract_version": fmt.S_EVIDENCE_CONTRACT_VERSION,
            "artifact_sha256": info["artifact_sha256"],
            "artifact_path": str(artifact_path.relative_to(root)),
            "budget_ledger_reference": rid,
            "status": "COMMITTED",
            "s_computed": False,
        }
        checkpoint_path = root / "checkpoints" / f"{evidence_id.replace(':', '_')}.json"
        atomic_json(checkpoint_path, checkpoint)
        index_path = root / "index" / "evidence_index.json"
        index = json.loads(index_path.read_text()) if index_path.is_file() else {
            "schema": "railway-s-sparse-evidence/index/1", "entries": {}}
        index["entries"][evidence_id] = {
            "artifact_sha256": info["artifact_sha256"],
            "artifact_path": str(artifact_path.relative_to(root)),
            "checkpoint_path": str(checkpoint_path.relative_to(root)),
            "support_artifact_sha256": support_artifact_sha,
            "support_canonical_sha256": args.support_sha,
            "status": "COMMITTED",
        }
        atomic_json(index_path, index)
        decoded = decoder.decode(artifact_path,
                                 expected_sha256=info["artifact_sha256"])
        if [list(cell) for cell in decoded["cells"]] != [
                list(cell) for cell, _, _ in ordered]:
            raise RuntimeError("EVIDENCE_ENCODING_INVALID: cell order")
        if len(decoded["intensity"]) != len(values):
            raise RuntimeError("EVIDENCE_ENCODING_INVALID: intensity count")
        for decoded_value, expected, valid in zip(decoded["intensity"],
                                                  values, flags):
            if valid and int(decoded_value) != int(expected):
                raise RuntimeError("EVIDENCE_HASH_MISMATCH: decoded intensity")
        if [int(bit) for bit in decoded["validity"]] != [int(bit) for bit in flags]:
            raise RuntimeError("EVIDENCE_ENCODING_INVALID: validity")
        ledger.mark_verified(rid)
        actual = (artifact_path.stat().st_size + support_target.stat().st_size +
                  checkpoint_path.stat().st_size + index_path.stat().st_size + 4096)
        committed = ledger.commit(rid, actual_bytes=actual)
        result("COMPLETE", evidence_id=evidence_id,
               artifact_sha256=info["artifact_sha256"],
               artifact_bytes=written["bytes"], cells=len(ordered),
               numerical_validation=numerical,
               deduplication="NEW_COMMIT",
               budget_committed_bytes=committed.get("committed_bytes"))
        return 0
    except bl.BudgetExceeded as exc:
        ledger.rollback(rid)
        if artifact_path.is_file():
            artifact_path.unlink()
        result("NOT_RETAINED_BUDGET", error=str(exc))
        return 0
    except Exception as exc:
        ledger.rollback(rid)
        if artifact_path.is_file():
            artifact_path.unlink()
        checkpoint_path = root / "checkpoints" / f"{evidence_id.replace(':', '_')}.json"
        if checkpoint_path.is_file():
            checkpoint_path.unlink()
        index_path = root / "index" / "evidence_index.json"
        if index_path.is_file():
            try:
                index = json.loads(index_path.read_text())
                index.get("entries", {}).pop(evidence_id, None)
                atomic_json(index_path, index)
            except Exception:
                pass
        result("EVIDENCE_PERSISTENCE_FAILED", error=str(exc))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
