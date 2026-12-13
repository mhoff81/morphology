# ERLKING_SAR_C2_ENDURANCE_RERUN_V2

**Status: `DONE_C2_FULL_ENDURANCE_RERUN_VALIDATED`**

## Completeness
- 20/20 products terminal; planned 331 = terminal 331; pending 0; failed products 0.

## Parity
- 10/10 pairs identical (scientific, sparse, support/mask/observation files, terminal IDs, sparse artifact files).
- Concurrent pairs: ['pair0', 'pair1', 'pair6', 'pair9']
- Sequential fallback pairs: ['pair2', 'pair3', 'pair4', 'pair5', 'pair7', 'pair8']

## Resume
- Abort/resume drill DONE with scientific+sparse parity; rollback DONE.

## Resources
- Calibration 1320.4 s; pair/fallback 1131.1 s; campaign ≈ 2451.5 s.
- Peak pair process RSS 4470095872 B; peak pair disk reserved 6784397983 B; max product temp 5118276189 B; backpressure 0.

## Limits
- Six pairs fell back sequentially under disk capacity; concurrent C2 not demonstrated for those pairs.
- Production not authorized; C3/C4 not executed.
