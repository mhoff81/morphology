# ERLKING_SAR_SUPPORT_CACHE_CONTRACT_COMPATIBILITY_AUDIT_V1

**Status: `DONE_SUPPORT_CACHE_CONTRACT_AUDIT_WITH_LIMITATIONS`**

## Findings
- `contract_version=1` = `ASSET_PROJECTED_OCV_SUPPORT_V1` (area geometries).
- `contract_version=2` = `ASSET_PROJECTED_OCV_SUPPORT_V2` (LineString/MultiLineString; railway morphology).
- Same contract ID `erlking-ocv-projected-support`; **different scientific versions, not interchangeable**.
- The earlier conflict was a metadata-binding bug: the cache identity hardcoded V1 while linear supports are V2. It was not incompatible science in the artifacts.
- Historical artifacts: 303 support files, all contract V2 / schema `paper3-real-slc-support/1`; no active V1 artifact under current keys.

## Current gap
The corrective change removed ContractID/Version from key and verification, and schema is not verified. Identity-level fields (product, acquisition, annotation, geometry, profile, window) are proven safe, but a support artifact with a mismatched scientific contract or schema at the same key would be **reused**, not rejected (negative controls E and H).

## Recommendation
CORRECTION_REQUIRED: derive the expected contract with `projected.ContractForGeometry`, bind contract id/version (and schema) in the key and post-hit verification, fail closed on mismatch, and never hardcode "1". Not implemented in this read-only audit.

## Verification
Inputs 4/4 verified; `go build/vet/test/race` PASS; `git diff --check` PASS; no SAR execution; no frozen artifacts modified; deterministic content digest stable.
