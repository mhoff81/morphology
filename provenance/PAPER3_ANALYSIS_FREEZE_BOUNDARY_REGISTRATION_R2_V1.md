# PAPER3 Analysis Freeze Boundary Registration: R2

- Task: `PAPER3_R2_MORPHOLOGY_OCV_SIGNATURES_V1`
- Registration: additive versioned research analysis
- Registered directory: `r2_ocv_signatures_v1`
- Historical golden hash changed: **No**
- Frozen scientific files modified: **No**

## Boundary mechanism

The historical analysis freeze uses an explicit, version-specific top-level
allowlist in `paper3/scripts/_ocv_reproducibility.py`:

```python
HISTORICAL_ANALYSIS_ALLOWED_ADDITIVE_DIRS = (
    "r1_observability_coverage_v1",
    "r2_ocv_signatures_v1",
)
```

No wildcard, glob, timestamp rule, or broad `data/analysis/*` exclusion exists.
Any other added file or directory in `data/analysis/` changes the historical
hash and fails closed.

## Historical freeze verification

- Historical analysis root: `research/morphology/data/analysis/`
- Frozen membership: two files recorded by the frozen echo artifact inventory
  (`bridge_observability_summary.csv`, `morphology_class_summary.csv`)
- Historical hash: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Files / bytes: 2 / 155,646
- Status: **PASS, unchanged**

## R1 independence

- R1 canonical result:
  `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- R1 manifest, artifacts, and figures: **PASS, unchanged**

## R2 independence

- R2 canonical result:
  `e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8`
- R2 manifest:
  `d8e73b1aee6392037be7afd25321872159c4a5b17d69ba4b5add6304d421702c`
- R2 manifest file:
  `9913ccc557e0cfc40f34fb129b917117f82bc969827fc369748031b670456ad1`
- R2 validation: **PASS**
- R2 deterministic replay: **PASS** (two independent replays, all artifacts
  and figure hashes identical)
- R2 is not part of the historical scientific freeze.

## Negative integrity tests

`erlking_mvp/tests/test_paper3_analysis_freeze_boundary.py` still passes,
including:

- historical file modified / removed / replaced / renamed → FAIL;
- approved R1 directory present → PASS;
- approved R2 directory present → PASS;
- R1 artifact corrupted → R1 FAIL, historical independent PASS;
- unexpected historical-root file → FAIL;
- unknown analysis directory → not auto-accepted / FAIL;
- allowed directory name used as a file → FAIL;
- deterministic verification → PASS.

## Verification record

`research/morphology/provenance/PAPER3_ANALYSIS_FREEZE_BOUNDARY_VERIFICATION_V1.json`

- Overall status: **PASS**
- Historical hash: `52137400…`
- Allowed additive directories:
  `r1_observability_coverage_v1`, `r2_ocv_signatures_v1`
- R1 integrity: PASS
- Canonical verification SHA-256:
  `e25574bed9eb4119827926107415dbcd19ba524be9cc0ab62cb25fe13933c171`

## Scope distinction

**HISTORICAL_FROZEN_ANALYSIS** remains the exact two-file historical inventory
and its original golden hash. **NEW_VERSIONED_RESEARCH_ANALYSIS** entries (R1,
R2) are additive siblings with their own manifests, canonical hashes,
validation, and replay evidence. R2 registration does not retroactively alter
the historical freeze.
