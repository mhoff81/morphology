#!/usr/bin/env python3
"""Verify the historical freeze boundary and relocated analysis stages.

The historical ``data/analysis`` root contains only its frozen artifacts.
Versioned stages are verified independently under ``analysis/``.  Deterministic:
no wall-clock timestamps are included in the canonical verification result.
Run it twice to confirm identical output.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_json(value) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True)
    return sha256_bytes(text.encode("utf-8"))


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_r1_manifest(root: Path) -> dict:
    root = Path(root)
    manifest_path = root / "manifest.json"
    if not manifest_path.is_file():
        return {"status": "FAIL", "error": "manifest.json missing",
                "root": str(root)}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    canonical_body = {
        key: value for key, value in manifest.items()
        if key not in ("canonical_result_sha256", "manifest_sha256", "paths")}
    canonical_recomputed = sha256_json(canonical_body)
    manifest_body = {
        key: value for key, value in manifest.items()
        if key not in ("manifest_sha256", "paths")}
    manifest_recomputed = sha256_json(manifest_body)

    checks = {
        "canonical_result_match":
            canonical_recomputed == manifest.get("canonical_result_sha256"),
        "manifest_hash_match":
            manifest_recomputed == manifest.get("manifest_sha256"),
        "manifest_status_pass": manifest.get("status") == "PASS",
        "validation_status_pass": False,
    }
    validation_path = root / "validation.json"
    if validation_path.is_file():
        try:
            checks["validation_status_pass"] = json.loads(
                validation_path.read_text(encoding="utf-8")).get(
                    "status") == "PASS"
        except json.JSONDecodeError:
            checks["validation_status_pass"] = False

    artifact_failures = []
    artifacts = manifest.get("artifacts") or {}
    for name, record in sorted(artifacts.items()):
        path = root / name
        if not path.is_file():
            artifact_failures.append({"path": name, "reason": "missing"})
            continue
        if path.stat().st_size != record.get("bytes"):
            artifact_failures.append({"path": name, "reason": "size"})
            continue
        if file_sha256(path) != record.get("sha256"):
            artifact_failures.append({"path": name, "reason": "sha256"})

    figure_failures = []
    figures = manifest.get("figures") or {}
    for _key, record in sorted(figures.items()):
        name = record.get("name", "")
        path = root / "figures" / name
        if not path.is_file():
            figure_failures.append({"path": f"figures/{name}",
                                    "reason": "missing"})
            continue
        if path.stat().st_size != record.get("bytes"):
            figure_failures.append({"path": f"figures/{name}",
                                    "reason": "size"})
            continue
        if file_sha256(path) != record.get("sha256"):
            figure_failures.append({"path": f"figures/{name}",
                                    "reason": "sha256"})

    status = "PASS" if all(checks.values()) and not artifact_failures \
        and not figure_failures else "FAIL"
    return {
        "schema": "paper3-r1-integrity-verification/1",
        "root": str(root),
        "canonical_result_sha256": manifest.get("canonical_result_sha256"),
        "canonical_result_recomputed": canonical_recomputed,
        "manifest_sha256": manifest.get("manifest_sha256"),
        "manifest_recomputed": manifest_recomputed,
        "checks": checks,
        "artifacts_checked": len(artifacts),
        "figures_checked": len(figures),
        "artifact_failures": artifact_failures,
        "figure_failures": figure_failures,
        "status": status,
    }


def verify_all(research_root: Path, r1_root: Path, erlking_root: Path) -> dict:
    scripts = Path(erlking_root) / "paper3" / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import _ocv_reproducibility as repro  # noqa: WPS433

    historical = repro.verify_historical_analysis_freeze(Path(research_root))
    relocated = repro.verify_relocated_analysis_stages(Path(research_root))
    r1 = verify_r1_manifest(Path(r1_root))
    body = {
        "schema": "paper3-analysis-freeze-boundary-verification/1",
        "historical_freeze": historical,
        "relocated_analysis": relocated,
        "r1_integrity": r1,
        "status": "PASS" if historical["status"] == "PASS" and
        relocated["status"] == "PASS" and
        r1["status"] == "PASS" else "FAIL",
    }
    body["canonical_verification_sha256"] = sha256_json(body)
    return body


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify_analysis_freeze_boundary_v1.py")
    parser.add_argument(
        "--research-root",
        default="/home/projects/research/morphology")
    parser.add_argument(
        "--r1-root",
        default=("/home/projects/research/morphology/analysis/"
                 "r1_observability_coverage_v1"))
    parser.add_argument("--erlking-root", default="/home/projects/erlking_mvp")
    parser.add_argument("--output", default=None)
    args = parser.parse_args(argv)
    result = verify_all(Path(args.research_root), Path(args.r1_root),
                        Path(args.erlking_root))
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    print(text, end="")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
