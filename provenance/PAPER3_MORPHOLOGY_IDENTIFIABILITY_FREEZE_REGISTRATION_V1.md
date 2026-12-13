# PAPER3 Morphology Identifiability Freeze Registration

- Task: `PAPER3_MORPHOLOGY_IDENTIFIABILITY_V1`
- Registered directory: `morphology_identifiability_v1`
- Frozen scientific files modified: **No**
- Historical golden hash changed: **No**

## Boundary mechanism

The strict historical analysis freeze uses the explicit, version-specific
allowlist in `paper3/scripts/_ocv_reproducibility.py`:

```python
HISTORICAL_ANALYSIS_ALLOWED_ADDITIVE_DIRS = (
    "r1_observability_coverage_v1",
    "r2_ocv_signatures_v1",
    "morphology_identifiability_v1",
)
```

No wildcard, glob, timestamp rule, or broad `data/analysis/*` exclusion exists.
Any other added file or directory in `data/analysis/` changes the historical
hash and fails closed.

## Historical freeze verification

- Historical hash: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Files / bytes: 2 / 155,646
- Status: **PASS, unchanged**

## R1 integrity

- R1 canonical: `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- Status: **PASS, unchanged**

## R2 integrity

- R2 canonical: `e0f9c5a8d053a2d727abfd2ade710bb877283c4523f5089f76116f14c75ee2a8`
- Status: **PASS, unchanged**

## Identifiability integrity

- Canonical result: `ed0acbd6fca505915f46c0f3be3ac3f3f24c99a86f37a4885c988dbecbb4f18d`
- Manifest hash: `c60003c296940248614d8f93d8a795872e56ecbb29286a3750bda54bdfc4b250`
- Manifest file: `521ab80e2d41afbb957630bb1b5bd3616e0c992efd288c978e6dde6363d8c5eb`
- Validation: **PASS**
- Deterministic replay: **PASS** (two independent replays plus a post-patch
  verification replay; all artifact and figure hashes identical)
- The experiment is not part of the historical scientific freeze.

## Negative integrity tests

`erlking_mvp/tests/test_paper3_analysis_freeze_boundary.py` passes, including:

- historical file modified / removed / replaced / renamed → FAIL;
- approved R1, R2 and identifiability directories present → PASS;
- R1 artifact corrupted → R1 FAIL, historical independent PASS;
- unexpected historical-root file → FAIL;
- unknown analysis directory → not auto-accepted / FAIL;
- allowed directory name used as a file → FAIL;
- deterministic verification → PASS.

## Verification record

`research/morphology/provenance/PAPER3_ANALYSIS_FREEZE_BOUNDARY_VERIFICATION_V1.json`

- Overall status: **PASS**
- Historical hash: `52137400…`
- Allowed additive directories: `r1_observability_coverage_v1`,
  `r2_ocv_signatures_v1`, `morphology_identifiability_v1`
- R1 integrity: PASS
- Canonical verification SHA-256:
  `3b06bc2d69178507a0ec7b34719e229f5eab861812000a254f3d1c3c5cd2b0dd`

## Scope distinction

**HISTORICAL_FROZEN_ANALYSIS** remains the exact two-file historical inventory
and its original golden hash. **NEW_VERSIONED_RESEARCH_ANALYSIS** entries (R1,
R2, identifiability) are additive siblings with their own manifests, canonical
hashes, validation, and replay evidence. This registration does not retroactively
alter the historical freeze.
