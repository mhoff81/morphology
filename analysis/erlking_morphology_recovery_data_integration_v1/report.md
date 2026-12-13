# ERLKING_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_V1

**Status: `DONE_MORPHOLOGY_RECOVERY_DATA_INTEGRATION_WITH_LIMITATIONS`**

- Frozen: 238 bridges, 16772 observations, 16772 masks, 6874 supports (canonical 55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5).
- Recovery snapshot: 1770 products, 19571 observations promoted; 0 unstable.
- Identity reconciliation: exact 7609, metadata-only 2361, conflicts 4727, new 4874.
- Canonical population: 21646 observations (frozen 16772 + recovered-new 4874); conflicts preserved but excluded.
- Contracts: observation V2, support V2/schema paper3-real-slc-support/1; no V1 artifacts.
- R4: 238 bridges, 178 candidate bridges (descriptive only).
- Offline replay: PASS (1172e90635a32856b318fe03bbeafc69b45afe3ed65f5474d00066d83d72f279).
- Reproducibility achieved: ANALYSIS_REPLAY (not materialization/source-level).
- Limitations: 4727 conflicts excluded; 11 recovery products unresolved; recovered-new uses alternate windows; clean checkout not tested.
