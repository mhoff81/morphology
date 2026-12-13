# ERLKING_SAR_C2_ADMISSION_AND_RESUME_CORRECTNESS_V1

**Status: `DONE_C2_ADMISSION_RESUME_CORRECTNESS_WITH_LIMITATIONS`**

## Fixes
- Bounded, context-aware resource waiting (60s max, 100ms→1s backoff) with permanent-capacity classification.
- Temporary admission pressure now returns typed operational `RESOURCE_RETRYABLE` / `RESOURCE_CAPACITY_BLOCKED`; it no longer emits scientific missingness.
- Product-scoped partial-output quarantine (`product_complete.json` marker) plus existing staging hardening; resume re-materializes cleanly.
- Support-cache contract-version conflict removed from key/verify (artifact bytes unchanged); evidence dedup now returns artifact bytes, fixing `sparse_evidence_bytes` drift.

## Targeted G2
Previously failing products now parity PASS via safe sequential fallback (disk-constrained):
{"pair0": "SEQUENTIAL_FALLBACK", "pair1": "SEQUENTIAL_FALLBACK", "pair2": "SEQUENTIAL_FALLBACK"}

## Targeted G3
Abort/resume victim: scientific True, sparse True, support/mask files True, quarantine 44.

## Limitations
- Pairs fell back sequentially under current disk capacity; concurrent C2 for those pairs not demonstrated.
- Full endurance not re-run; production not authorized; C3/C4 not executed.
