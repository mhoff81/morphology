# ERLKING_SAR_SUPPORT_CACHE_CONTRACT_BINDING_FIX_V1

**Status: `DONE_SUPPORT_CACHE_CONTRACT_BINDING_FIX_VALIDATED`**

## Implemented
- Expected contract derived via `projected.ContractForGeometry` (linear=V2, area=V1); no hardcoded "1".
- ContractID/ContractVersion and artifact Schema bound in the cache key; legacy key read-only fallback preserves valid V2 reuse.
- Post-hit verification checks identity, contract, schema and recomputes the canonical support hash (`projected.CanonicalSupportSHA`).
- Contract/schema/corrupt hits are rejected and safely recomputed; identity conflicts remain operational fail-closed.
- Never converts cache incompatibility into scientific NOT_ASSESSABLE.

## Negative controls
E (contract) and H (schema) rejected; corrupt rejected; valid V2 and legacy V2 reuse accepted.

## Parity
Targeted pairs: {"pair0": "SEQUENTIAL_FALLBACK", "pair1": "SEQUENTIAL_FALLBACK", "pair2": "SEQUENTIAL_FALLBACK"}; drill DONE with identical scientific/sparse artifacts. Reconciliation pending 0.

## Unchanged
303 historical V2 support artifacts untouched; no SAR execution during the fix; full Go tests and race PASS.

## Limits
Targeted pairs used sequential fallback; full endurance not re-run; production not authorized.
