# ERLKING_SAR_INTERRUPTED_STAGING_RESUME_HARDENING_V1

**Status: `DONE_INTERRUPTED_STAGING_RESUME_HARDENED`**

## Staging hardening
- Verified staging completion marker (`staging_complete.json`: product id, manifest SHA, file sizes).
- Incomplete/unverified staging for the *owned product only* is quarantined to `_staging_quarantine/<product>-<ts>`; verified complete sources are retained.
- No blanket deletion of `_staging/`; sibling product staging untouched (unit-tested).
- Missing product root now yields typed `SOURCE_STAGING_INCOMPLETE`.
- Evidence ledger/index reconciliation retained (journal-based, reservations rolled back).

## Abort/resume drill (fresh, process-group abort)
- Baseline succeeded; abort killed the whole process group; partial staging was quarantined (None entry).
- Resume rc None, no failures.
- Parity: scientific True, sparse True, support/mask/observation files True, sparse artifacts True.

## Runner parity fix
- Calibration writes `baseline/<ProductID>`; paired/fallback writes `c2/<ProductID>`; separate checkpoint and sparse roots.
- Per-product parity compares scientific, sparse, support/mask/observation files, terminal observation ids and sparse artifact files.
- Reconciliation now counts calibrated products as terminal.

## Full endurance re-run
Relaunched persistently as `bgp_265292acf001nOkdTbpFlfUnQq`; final reconciliation/parity pending.
