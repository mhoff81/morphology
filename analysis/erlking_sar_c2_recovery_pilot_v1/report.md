# ERLKING_SAR_C2_RECOVERY_PILOT_V1

**Status: `DONE_RECOVERY_PILOT_TWO_SMALL_PRODUCTS_VALIDATED`**

## Authorization
Limited to the two small recovery products listed in `operational_authorization.json`.
No blanket approval of the 20-product workload; no production recovery; no C3/C4.

## Calibration (single product, max 1)
- 4922e1a8-c250-402b-b42a-5275ec3bff12: 40.193 s, peak 1538654208 B,
  temp 2244808399 B.
- 9484cbcc-c1d0-48d8-0de6-0107560caf95: 40.195 s, peak 1114550272 B,
  temp 2144046892 B.

## Concurrent pair (max 2, compute 3, persist 4, sar_io 2)
- Wall 41.046 s; peak process-tree RSS 2389037056 B.
- Actual overlap 40.86 s of 40.86 s; both active.
- Pair speedup 1.96x (this pair only; not generalized).
- Disk preflight PASS; backpressure 0; rejected 0.

## Parity
Scientific and sparse parity PASS for both products vs independent single-product replay;
pair sparse artifacts match the calibration subset (1).

## Source-identity finding
The second product initially failed with `SOURCE_IDENTITY_MISMATCH … ambiguous`; the fresh
resolver in `burst_exec.go` lacked the per-product pin. Fixed by pinning the fresh resolver
per product; retest MATERIALIZED. No process-global pin.

## Scope limits
Larger product pairs and the remaining workload were not executed and require separate approval.
The measured speedup is not a recovery-wide guarantee.
