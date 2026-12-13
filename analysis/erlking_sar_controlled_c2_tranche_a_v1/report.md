# ERLKING_SAR_CONTROLLED_C2_TRANCHE_A_V1

**Final status: `DONE_C2_TRANCHE_A_PASSED_CONDITIONAL_FULL_GO`**

## Authorization
Explicit operator instruction documented in `c2_authorization.json`
(concurrency 2, FROZEN_BENCHMARK_ONLY, production false, C3/C4 false).

## Disk preflight (improved)
Live bytes + inodes on the output filesystem before admission:
available 12774080512 B >= required
8442450944 B; free inodes
8852762 >= 200000.

## Two small products (resource-metadata selection)
4668280e-85b3-4476-a9a9-b8dd50e2dc13, 458fd33b-6e70-4fc1-9a55-4d2b1d4ec408; 11 observations, 9 sparse-capable artifacts.

## Measured execution
- Wall 58.379 s; peak process-tree RSS 3044376576 B.
- Actual overlap 42.63 s of 58.29 s
  (73.1% of union span); both active simultaneously.
- Pair speedup vs sequential 3-worker baseline: 1.34x.
- Compute peak active 3, persistence peak
  3, SAR_IO 2, max products 2.
- Backpressure/rejected: 0.

## Parity
- Scientific and sparse parity: PASS for both products (vs 8-worker and 3-worker sequential).
- Sparse: 9 artifacts, all hashes match the sequential subset.

## Full-tranche decision
**CONDITIONAL_GO** — phased full 12-product tranche with per-phase disk preflight;
do not pair the two highest-temp products without extra headroom.
Full tranche was not executed; C2 stays bounded to 2 and production stays locked.
