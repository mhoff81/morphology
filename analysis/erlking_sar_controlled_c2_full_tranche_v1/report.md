# ERLKING_SAR_CONTROLLED_C2_FULL_TRANCHE_V1

**Final status: `DONE_FULL_C2_TRANCHE_VALIDATED_NOT_PRODUCTION_AUTHORIZED`**

## Phased execution
- Phase B: 5 pairs of small/medium products, max 2 concurrent, disk preflight per pair.
- Phase C: 44de5928 and 45deecd4 processed exclusively (concurrent preflight denied).
- All 12 products terminal, 0 failures.

## Comparison vs C1 (3 workers)
| Metric | C1 | C2 full campaign |
|---|---|---|
| Wall | 870.682 s | 620.13 s |
| Peak RSS | 3237478400 B | 4172275712 B |
| Peak disk reserved | - | 6880893774 B |
| Overlapping products | 0 | 10 (max 2) |
| Backpressure | 0 | 0 |

- Speedup: **1.4x** (28.8% less wall time).
- Scientific and sparse parity: PASS for all 12; sparse artifact hash set identical (255/255).

## Production recovery decision
**DO_NOT_START_YET.** Distinctions:
- C2 scientifically correct: yes.
- C2 resource-safe (tested pairings): yes.
- C2 stable across heterogeneous products: yes for the frozen 12 only.
- C2 faster than C1: yes (1.40x).
- C2 approved for productive recovery: **no** — separate operational decision.
