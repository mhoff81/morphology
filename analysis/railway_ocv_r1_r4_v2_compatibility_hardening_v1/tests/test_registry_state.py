import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, "/home/projects/erlking_mvp/paper3/scripts")
import _ocv_reproducibility as reg

RESEARCH = Path("/home/projects/research/morphology")
FROZEN = "f" * 64
ACTIVE = "a" * 64
OWNER = "o" * 64
OWNER_SLUG = "owner_stage"
ACTIVE_SLUG = "active_stage"
FROZEN_SLUG = "frozen_stage"


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_stage(root: Path, name: str, canonical: str, artifacts=None,
               declared=None, validation="PASS"):
    stage = root / "analysis" / name
    stage.mkdir(parents=True, exist_ok=True)
    artifacts = artifacts or {}
    declared = declared or {}
    records = {}
    for relative, actual in artifacts.items():
        path = stage / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(actual)
        expected = declared.get(relative, actual)
        records[relative] = {"sha256": sha_text(expected),
                             "bytes": len(expected)}
    (stage / "manifest.json").write_text(json.dumps({
        "canonical_result_sha256": canonical,
        "artifacts": records,
    }))
    (stage / "validation.json").write_text(json.dumps({
        "status": validation,
    }))
    return stage


def make_authorization(root: Path, authorized_by=OWNER_SLUG,
                       allowed=("execution_progress.json", "validation.json"),
                       marker=True):
    stage = root / "analysis" / OWNER_SLUG
    (stage / "provenance").mkdir(parents=True, exist_ok=True)
    auth = {
        "schema": "paper3-active-execution-authorization/1",
        "authorized_by_stage": authorized_by,
        "authorized_stage": ACTIVE_SLUG,
        "state": "ACTIVE_EXECUTION",
        "execution_marker": {
            "path": "analysis/active_stage/execution_progress.json",
            "require_milestone": "FULL_POPULATION",
            "require_non_null": "current_product_id",
        },
        "expected_mutable_paths": list(allowed),
        "frozen_dependency_hashes": {FROZEN_SLUG: FROZEN},
    }
    (stage / "provenance" / "active_execution_authorization.json").write_text(
        json.dumps(auth, sort_keys=True))
    marker_path = root / "analysis" / ACTIVE_SLUG / "execution_progress.json"
    marker_path.parent.mkdir(parents=True, exist_ok=True)
    marker_path.write_text(json.dumps({
        "milestone": "FULL_POPULATION",
        "current_product_id": "product" if marker else None,
    }))
    return auth


def install_registry(monkeypatch):
    monkeypatch.setattr(reg, "RELOCATED_ANALYSIS_STAGES",
                        (FROZEN_SLUG, ACTIVE_SLUG, OWNER_SLUG))
    monkeypatch.setattr(reg, "RELOCATED_ANALYSIS_CANONICAL", {
        FROZEN_SLUG: FROZEN,
        ACTIVE_SLUG: ACTIVE,
        OWNER_SLUG: OWNER,
    })
    monkeypatch.setattr(reg, "ACTIVE_EXECUTION_AUTHORIZATION_OWNER",
                        OWNER_SLUG)
    monkeypatch.setattr(reg, "ACTIVE_EXECUTION_AUTHORIZATION_RELATIVE",
                        "analysis/owner_stage/provenance/"
                        "active_execution_authorization.json")


def base_stages(root: Path, active_artifacts=None, active_declared=None,
                active_validation="PASS", active_canonical=ACTIVE):
    make_stage(root, FROZEN_SLUG, FROZEN,
               artifacts={"frozen.json": "frozen"})
    make_stage(root, OWNER_SLUG, OWNER)
    make_stage(root, ACTIVE_SLUG, active_canonical,
               artifacts=active_artifacts,
               declared=active_declared,
               validation=active_validation)


def test_T01_frozen_stage_unchanged_passes(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    base_stages(tmp_path)
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "PASS"


def test_T02_frozen_stage_mutation_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    base_stages(tmp_path)
    (tmp_path / "analysis" / FROZEN_SLUG / "frozen.json").write_text("mutated")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert any(failure["path"] == "frozen.json"
               for failure in result["stages"][FROZEN_SLUG]["artifact_failures"])


def test_T03_active_allowed_mutation_passes(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path)
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": "product",
        })},
        active_declared={"execution_progress.json": "expected"},
        active_validation="PENDING")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "PASS"
    assert result["active_execution"]["applied"] is True
    assert result["stages"][ACTIVE_SLUG]["execution_state"] == \
        "ACTIVE_EXECUTION"
    assert result["stages"][ACTIVE_SLUG]["active_exception_applied"] is True


def test_T04_active_forbidden_mutation_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path)
    base_stages(
        tmp_path,
        active_artifacts={
            "execution_progress.json": json.dumps({
                "milestone": "FULL_POPULATION",
                "current_product_id": "product",
            }),
            "forbidden.json": "mutated",
        },
        active_declared={
            "execution_progress.json": "expected",
            "forbidden.json": "expected",
        },
        active_validation="PENDING")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert result["stages"][ACTIVE_SLUG]["active_exception_applied"] is False


def test_T05_unknown_stage_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    base_stages(tmp_path)
    (tmp_path / "analysis" / "unknown_stage").mkdir()
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert "unknown_stage" in result["unexpected_analysis_dirs"]


def test_T06_unknown_directory_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    base_stages(tmp_path)
    (tmp_path / "analysis" / "unknown_directory").mkdir()
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert "unknown_directory" in result["unexpected_analysis_dirs"]


def test_T07_unregistered_active_declaration_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path, authorized_by="unknown_owner")
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": "product",
        })},
        active_declared={"execution_progress.json": "expected"},
        active_validation="PENDING")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert result["stages"][ACTIVE_SLUG]["active_exception_applied"] is False


def test_T08_active_marker_missing_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path, marker=False)
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": None,
        })},
        active_declared={"execution_progress.json": "expected"},
        active_validation="PENDING")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert result["stages"][ACTIVE_SLUG]["active_exception_applied"] is False


def test_T09_finalized_stage_mutation_fails(tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path, marker=False)
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": None,
        })},
        active_declared={"execution_progress.json": "expected"},
        active_validation="PASS")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"
    assert result["stages"][ACTIVE_SLUG]["execution_state"] == "FINALIZED"


def test_T10_active_to_finalized_transition_requires_complete_manifest(
        tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path, marker=False)
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": None,
        })},
        active_declared={},
        active_validation="PASS")
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "PASS"
    assert result["stages"][ACTIVE_SLUG]["execution_state"] == "FINALIZED"
    (tmp_path / "analysis" / ACTIVE_SLUG / "manifest.json").unlink()
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "FAIL"


def test_T11_historical_r1_r4_remain_frozen():
    result = reg.verify_relocated_analysis_stages(RESEARCH)
    for name in ("r1_observability_coverage_v1", "r2_ocv_signatures_v1",
                 "r3_morphology_geometry_v1",
                 "r4_temporal_ocv_variability_v1"):
        assert result["stages"][name]["status"] == "PASS"
        assert result["stages"][name]["execution_state"] == "FROZEN"


def test_T12_r2_r3_freeze_tests_pass_under_active_contract():
    paths = [
        RESEARCH / "analysis" / "r2_ocv_signatures_v1" / "tests" /
        "test_r2_ocv_signatures.py::test_freeze_boundary_registration_integrity",
        RESEARCH / "analysis" / "r3_morphology_geometry_v1" / "tests" /
        "test_r3_morphology_geometry.py::test_freeze_boundary_registration_integrity",
    ]
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
         *[str(path) for path in paths]],
        cwd=str(RESEARCH), capture_output=True, text=True,
        env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_T13_finalized_authorized_stage_validation_status_fallback(
        tmp_path, monkeypatch):
    install_registry(monkeypatch)
    make_authorization(tmp_path, marker=False)
    base_stages(
        tmp_path,
        active_artifacts={"execution_progress.json": json.dumps({
            "milestone": "FULL_POPULATION",
            "current_product_id": None,
        })},
        active_declared={},
        active_validation="PASS")
    (tmp_path / "analysis" / ACTIVE_SLUG / "validation.json").write_text(
        json.dumps({"validation_status": "PASS"}))
    result = reg.verify_relocated_analysis_stages(tmp_path)
    assert result["status"] == "PASS"
    assert result["stages"][ACTIVE_SLUG]["execution_state"] == "FINALIZED"
    assert result["stages"][ACTIVE_SLUG]["status"] == "PASS"
