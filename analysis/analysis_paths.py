"""Authoritative filesystem roots for versioned morphology analysis.

The public research data root is ``research/morphology/data``. Versioned
analysis stages live under ``research/morphology/analysis`` and are not part of
the authoritative scientific data population.
"""
from __future__ import annotations

from pathlib import Path

ANALYSIS_DIR_NAME = "analysis"


def analysis_root(research_root: Path | None = None) -> Path:
    if research_root is None:
        return Path(__file__).resolve().parent
    return Path(research_root).expanduser().resolve() / ANALYSIS_DIR_NAME


def stage_root(research_root: Path, stage_name: str) -> Path:
    return analysis_root(research_root) / stage_name
