# PAPER3_ANALYSIS_FREEZE_BOUNDARY_FIX_V1

- Task: correct the historical analysis freeze boundary so versioned research
  analyses can coexist with the frozen Paper 3 artifacts.
- Final status: **DONE**
- No scientific data, frozen artifact, historical golden hash, R1 output, OCV
  value, morphology classification, or production contract was modified.

## 1. Original failure mechanism

`erlking_mvp/tests/test_paper3_ocv_reproducibility.py::test_preserved_roots_unchanged`
called `preserved_hashes()`, which computed `tree_sha256()` over the entire
mutable parent `research/morphology/data/analysis/`.

After the approved R1 analysis was added at
`data/analysis/r1_observability_coverage_v1/`, the parent tree hash changed even
though the two historical analysis files were byte-identical:

| State | `historical_analysis` hash |
|---|---|
| Frozen expected | `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d` |
| With R1 included (old boundary) | `33f896c477683dd5e115c48224521a5a2765ba569d3c1bfbd7d95298d45b0832` |
| Historical files only (corrected boundary) | `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d` |

The failure was an additive-directory scope conflict, not historical corruption.

## 2. Authoritative historical freeze scope

The historical freeze membership was retrieved from existing frozen records,
not inferred from the current directory listing:

- `research/morphology/data/observations/echo_artifact_manifest_v1.json`
  (the frozen echo artifact inventory) lists exactly two analysis files:
  - `bridge_observability_summary.csv` — 152,716 bytes,
    SHA-256 `80fef66f1bfb4d2efee0dff9555133a741b7a9bd6fa69cbffabdb1150b8863a6`
  - `morphology_class_summary.csv` — 2,930 bytes,
    SHA-256 `bbcf07a3b79052e1331ba71e4483a56014c9e7b434e92d654ba93f61be902a28`
- `research/morphology/data/21_corrected_ocv_population/manifest.json`
  (`preserved_roots_before` and `preserved_roots_after`) records the frozen
  `historical_analysis` entry:
  - files: **2**
  - bytes: **155,646** (= 152,716 + 2,930)
  - SHA-256: **`52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`**

The file count and byte total reconcile exactly with the two inventory files.

## 3. Exact correction

`paper3/scripts/_ocv_reproducibility.py` now:

- Computes the historical analysis hash with an explicit, version-specific
  top-level additive-directory allowlist:
  `HISTORICAL_ANALYSIS_ALLOWED_ADDITIVE_DIRS = ("r1_observability_coverage_v1",)`.
- Uses `tree_sha256(root, excluded_top_level=...)`, which skips only those exact
  top-level names. It is not a glob, not a timestamp rule, and not a broad
  `data/analysis/*` exclusion.
- Keeps the same hash algorithm, path normalization, ordering, golden hash, and
  file/byte accounting.
- Adds `verify_historical_analysis_freeze()`, which validates each historical
  file independently against the frozen echo artifact inventory and compares
  the resulting inventory (files, bytes, SHA-256) to the frozen
  `preserved_roots_before/after` record.

Any addition to the historical root other than the explicitly allowed versioned
directory changes the hash and fails closed. A future analysis directory is not
ignored automatically; it requires a deliberate boundary update.

## 4. Historical hash verification

| Check | Result |
|---|---|
| Frozen expected | `52137400…` |
| Corrected boundary | `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d` |
| Files | 2 |
| Bytes | 155,646 |
| Golden hash updated? | **No** |
| Frozen manifests regenerated? | **No** |
| Historical files modified? | **No** |

## 5. R1 independent integrity

`provenance/verify_analysis_freeze_boundary_v1.py` verifies the R1 analysis
independently of the historical freeze:

- Canonical result SHA-256:
  `90cd0d0dcc035d579834c589b026c7ca87a09d7f7a1875e5b8b9643903c75ae2`
- Manifest SHA-256:
  `4f8755a174d7e73954720d5cb1ee4066cf84cd96e56ff8a577124c9b65fde5e0`
- Manifest file SHA-256:
  `085f561ad81d92d3a021ff8c5b17fefedea91d94c61dce969e017254b04030fe`
- Artifacts verified: 16
- Figures verified: 10
- Validation status: PASS
- R1 is **not** incorporated into the historical Paper 3 freeze and its outputs
  were not modified.

Verification record:
`provenance/PAPER3_ANALYSIS_FREEZE_BOUNDARY_VERIFICATION_V1.json`

## 6. Negative integrity tests (isolated fixtures)

`erlking_mvp/tests/test_paper3_analysis_freeze_boundary.py` adds 11 tests using
temporary fixtures only; no real frozen file is corrupted.

| Case | Expected | Result |
|---|---|---|
| A. Historical file modified | FAIL | PASS |
| B. Historical file removed | FAIL | PASS |
| C. Historical file replaced | FAIL | PASS |
| D. Historical path renamed | FAIL | PASS |
| E. Approved R1 directory present | PASS | PASS |
| F. R1 artifact corrupted | R1 FAIL, historical independent PASS | PASS |
| G. Unexpected historical-root file | FAIL | PASS |
| H. Unknown analysis directory | not auto-accepted, FAIL | PASS |
| Allowed directory name used as a file | FAIL | PASS |
| Empty allowlist equals baseline tree hash | PASS | PASS |
| Verification deterministic | PASS | PASS |

## 7. Determinism

The standalone verifier was executed twice in independent processes:

- Output files byte-identical: **YES**
- Verification file SHA-256: `b383a228362a018e938dbb46d4a7d57c698c6de6a29a58b33c11c9a6a4ce936f`
- Canonical verification SHA-256: `0438639300d56b74b5384a34aa063826fb48150ac0288ef2f59f88079267e2f8`
- No volatile timestamps are included in the canonical verification result.

## 8. Regression results

- New freeze-boundary tests: **11 passed, 0 failed**
- Relevant Paper 3 suites (OCV reproducibility, corrected OCV population,
  multichannel validation, repository boundary, new boundary tests):
  **38 passed, 0 failed**
- R1 analysis tests: **15 passed, 0 failed**
- `git diff --check`: clean in both repositories

Frozen population re-verified:

- Content inventory:
  `742be6ff1358bbeb2860bcd5799dfd1fc2f056ebd2f249ed1d59bafab9e0bc7e`
- Canonical full-run SHA-256:
  `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- Unchanged.

## 9. Scope distinction

**HISTORICAL_FROZEN_ANALYSIS** is the exact two-file inventory above. It is
immutable, individually hash-verified, and anchored by the frozen Paper 3
manifests. Its golden hash remains `52137400…`.

**NEW_VERSIONED_RESEARCH_ANALYSIS** is an additive sibling directory such as
`data/analysis/r1_observability_coverage_v1/`. It has its own versioned
manifest, canonical result hash, validation, and replay evidence. It is excluded
from the historical hash only by an explicit version-specific allowlist and is
never silently folded into the historical freeze.

This correction clarifies the existing boundary; it does not retroactively
redefine the original scientific freeze.

## 10. Files changed

- `erlking_mvp/paper3/scripts/_ocv_reproducibility.py`
  — explicit additive allowlist, excluded-tree hash, historical freeze verifier.
- `erlking_mvp/tests/test_paper3_analysis_freeze_boundary.py`
  — new isolated negative and deterministic boundary tests.
- `research/morphology/provenance/verify_analysis_freeze_boundary_v1.py`
  — independent deterministic verifier.
- `research/morphology/provenance/PAPER3_ANALYSIS_FREEZE_BOUNDARY_VERIFICATION_V1.json`
  — verifier output (two identical runs).
- `research/morphology/provenance/PAPER3_ANALYSIS_FREEZE_BOUNDARY_FIX_V1.md`
  — this report.

## 11. Remaining limitations

- The allowlist is deliberately code-governed. Adding a future versioned
  analysis requires an explicit, reviewed allowlist update; this is the intended
  fail-closed behavior.
- Historical file membership is read from the frozen echo artifact inventory.
  If that frozen inventory changes, the separate `historical_observations`
  preserved-root check fails closed.
- The correction does not evaluate scientific validity; it only fixes the
  freeze-membership boundary.

## 12. Final status

**DONE**

Historical hash unchanged (`52137400…`), R1 independently verified
(`90cd0d0d…`), negative integrity tests pass, relevant regressions pass,
verification is deterministic, and no scientific artifact was modified.
