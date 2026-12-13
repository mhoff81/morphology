# RAILWAY_OCV_MINIMUM_POPULATION_CALIBRATION_V1

Read-only Phase-A population design, sampling and resource calibration for corrected railway-bridge OCV research. No SAR was downloaded, no CDSE access was made, and no OCV/P/S value was recomputed.

## 1. Files created
`code/build.py`, `tests/`, `results/`, `figures/` (12), `provenance/`, and the required stage artifacts listed in `manifest.json`.

## 2. Tests executed
- calibration tests: 15 passed (`tests/test_calibration.py`)
- morphology audit + Paper-2 golden tests: 60 passed
- git diff --check: research_morphology=PASS, erlking_mvp=PASS, observability_platform=PASS

## 3. Input integrity
`input_integrity = PASS`. Frozen population, historical Paper 3, morphology audit, corrected engine, S parameterization, claim boundary, pinned resolution, lifecycle and future-S evidence were verified read-only.

## 4. Population accounting
- Assets: 238
- Frozen observations: 25887
- Distinct source products: 2380

## 5. Morphology stratification
- Classes: 6 -> {'ARCH': 50, 'BEAM': 16, 'BOX_GIRDER': 22, 'FRAME': 50, 'PLATE_GIRDER': 50, 'TRUSS': 50}
- Rare classes: ['BEAM', 'BOX_GIRDER']
- Imbalance max/min: 3.125
- Morphology-length association (log length eta^2): 0.540

## 6. Bridge-length stratification
- Boundaries (m): {'P25': 7.0, 'P50': 15.5, 'P75': 42.0, 'P90': 114.30000000000001}
- Strata counts: {'L1_Q1': 73, 'L2_Q2': 46, 'L3_Q3': 62, 'L4_Q4': 33, 'L5_EXTREME': 24}

## 7. SAR geometry coverage
- Direction counts (assets): ASC=119 DESC=119 BOTH=0
- Relative orbits (observations): {'117': 6661, '139': 6875, '73': 420, '66': 5310, '146': 1892, '44': 139, '15': 3494, '37': 136, '168': 468, '95': 492}
- Subswath signatures (assets): {'IW1': 100, 'IW1+IW2': 54, 'IW2+IW3': 10, 'IW2': 58, 'IW3': 4, 'IW1+IW2+IW3': 7, 'IW1+IW3': 5}

## 8. Observation availability
- Source-available fraction (asset): {'count': 238, 'mean': 0.7306154372304615, 'std': 0.09009041176653575, 'min': 0.45588235294117646, 'p25': 0.6764705882352942, 'median': 0.7352941176470589, 'p75': 0.7450980392156863, 'p90': 0.8509316770186336, 'max': 0.9428571428571428}
- Availability tiers: {'HIGH_GE_0.75': 57, 'MEDIUM_0.50_TO_0.75': 180, 'LOW_LT_0.50': 1}
- All corrected eligibility remains CORRECTED_ELIGIBILITY_UNKNOWN.

## 9. Candidate sample sizes
- n=20: DESIGN_INFEASIBLE; infeasible objectives=['PER_CLASS_INFERENCE', 'CROSS_STRATUM_COVERAGE']
- n=30: FEASIBLE; infeasible objectives=[]
- n=50: FEASIBLE; infeasible objectives=[]
- n=75: FEASIBLE; infeasible objectives=[]
- n=100: FEASIBLE; infeasible objectives=[]
- n=150: FEASIBLE; infeasible objectives=[]
- n=238: FEASIBLE; infeasible objectives=[]

## 10. Sampling strategies
A SRS; B morphology-stratified; C morphology+length-stratified; D balanced morphology/geometry; E cost-aware stratified. None reads OCV.

## 11. Representativeness
Reported per dimension (morphology deviation, length KS, direction, relative orbit, rare-class presence, availability deviation, product count); no single arbitrary score.

## 12. Statistical precision limitations
Corrected OCV precision is `NOT_ESTABLISHED` because no corrected observations exist. Prospective targets are provisional. Design-based inventory precision is reported for proportions and mean length.

## 13. Source-product costs
- Full population products: 2380
- Recommended n=75 products: 1870
- Product sharing is strong: a 75-bridge sample still needs ~79% of the full product set, so bridge subsampling saves only sublinear SAR I/O. Runtime must be modelled from product dependencies, not bridge count.

## 14. Estimated processing times
- Recommended estimate (hours): [5.766520487105684, 19.04449646540735]
- Historical full-population baseline: 60.0 h

## 15. Cost-aware sample recommendations
Cost-aware selection reduces unique products but is not a probability sample; population inference requires explicit weights. See `cost_aware_samples.json`.

## 16. Adaptive Phase-B design
B1 initial corrected sample (n=75) -> B2 precision assessment -> B3 +25 stratified increments -> B4 final, maximum 238.

## 17. Stopping rule
Seven prospective conditions in `stopping_rule.json`; a minimum is not declared in Phase A.

## 18. Scientific limitations
- No corrected-outcome variance exists, so no definitive minimum is declared.
- n=20 is DESIGN_INFEASIBLE (cannot give five bridges per class or cover all 24 non-empty morphology x length cells); n=30 is the smallest structurally feasible size.
- Rare classes (BEAM=16, BOX_GIRDER=22) bound attainable rare-class precision: even a full 238-bridge population detects only large (~0.6-0.7 SMD) rare-class contrasts.
- Estimated runtime is a range from measured retrieval throughput and the historical 60 h baseline; it is not a guaranteed corrected runtime.
- Bridge length is strongly associated with morphology; length-stratified designs are required.
- Each bridge is observed in one orbit direction; ASC/DESC are not interchangeable.
- S remains NOT_ASSESSABLE; P is an outcome, not a sampling guarantee.
- No structural damage, safety, change detection or predictive model is inferred.

## 19. Freeze-boundary verification
Frozen population, historical Paper 3, morphology/geometry, R1-R5.1, corrected Go engines and scientific contracts were not modified. Only this stage was registered additively.

## 20. Final status
`DONE_PHASE_A_DESIGN_VALIDATED`

## 21. Canonical result SHA-256
See `manifest.json` (`canonical_result_sha256`).
