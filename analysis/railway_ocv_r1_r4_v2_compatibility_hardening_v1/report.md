# RAILWAY_OCV_R1_R4_V2_COMPATIBILITY_HARDENING_V1

Versioned compatibility adapters for frozen R1-R4 and a scoped
ACTIVE_EXECUTION registry contract for the running V2 continuation.
All numerical outputs are DIAGNOSTIC_ONLY.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/`, the required
artifacts, and `provenance/active_execution_authorization.json`.

## 2. Tests executed

- compatibility: 32 passed, 0 failed
- r1: 15 passed, 0 failed
- r2: 13 passed, 0 failed
- r3: 13 passed, 0 failed
- r4: 16 passed, 0 failed
- morphology: 14 passed, 0 failed
- `git diff --check`: PASS

## 3. Input integrity

`PASS`. Pretest canonical, snapshot SHA, frozen
stages, Phase-A, Paper-2, morphology audit, claim boundary and
historical Paper-3 hash were verified read-only.

## 4. Snapshot integrity

- Snapshot: `aa6a93f1b0871a2bab308faea8588ff83351a2dd3e693ab898a013a455965f96`
- Pretest canonical: `cb06198ad05299a6bf80e369f5e1f4ab78871229de8221e84e4ac6b02e86e055`
- No new live V2 snapshot was created.

## 5. Adapter contract

`RAILWAY_OCV_V2_ANALYSIS_ADAPTER_V1` implemented; null-to-zero conversion is
disabled and incompatible fields are not silently mapped.

## 6. Status normalization

- Processing states: {'TERMINAL_FAILURE': 1110, 'PROCESSING_PENDING': 18483, 'COMPLETED': 6251, 'SOURCE_UNRESOLVED': 43}
- Mask states: {'MASK_FAILED': 2232, 'MASK_PENDING': 18483, 'MASK_NOT_ATTEMPTED_TERMINAL': 3222, 'MASK_NO_QUALIFIED_ECHO': 1003, 'MASK_AVAILABLE': 947}

## 7. R1 NOT_ATTEMPTED handling

- Selected: 2586
- Classification: {'MASK_NOT_ATTEMPTED_TERMINAL': 2586}
- Classified MASK_NOT_ATTEMPTED_TERMINAL, not NO_QUALIFIED_ECHO.

## 8. R1 denominator validation

- ASSET_POPULATION: 238
- FROZEN_OBSERVATION_POPULATION: 25887
- SOURCE_BOUND_OBSERVATIONS: 25844
- SOURCE_AVAILABLE_OBSERVATIONS: 6251
- PROCESSING_COMPLETED_OBSERVATIONS: 7361
- SUPPORT_ELIGIBLE_OBSERVATIONS: 4536
- MASK_ATTEMPTED_OBSERVATIONS: 1950
- MASK_QUALIFIED_OBSERVATIONS: 947
- OCV_AVAILABLE_OBSERVATIONS: 947

## 9. R2 dimension eligibility

- Morphology classes: {'ARCH': 50, 'BEAM': 16, 'BOX_GIRDER': 22, 'FRAME': 50, 'PLATE_GIRDER': 50, 'TRUSS': 50}
- Asset-level records: 238
- Dimension availability: {'A': {'eligible_observations': 947, 'eligible_assets': 194}, 'D': {'eligible_observations': 947, 'eligible_assets': 194}, 'F': {'eligible_observations': 947, 'eligible_assets': 194}, 'Gamma2': {'eligible_observations': 947, 'eligible_assets': 194}}
- S excluded numerically; P pending, not substituted.

## 10. R3 model-input compatibility

- Phase-A eta: 0.5404758753513957 (0.540 verified: True)
- Design: {'n_assets_with_A': 194, 'n_columns': 8, 'columns': ['intercept', 'z_log_length', 'orbit_DESCENDING', 'class:BEAM', 'class:BOX_GIRDER', 'class:FRAME', 'class:PLATE_GIRDER', 'class:TRUSS'], 'rank': 8, 'full_column_rank': True, 'condition_number': 7.394512498096403, 'empty_factor_levels': [], 'missing_length_assets': 0, 'missing_orbit_assets': 0, 'relative_orbit_levels': ['117', '139', '146', '15', '168', '37', '44', '66', '73', '95'], 'observation_geometry_count': 18, 'repeated_measure_dependence_present': True, 'model_fitted': False, 'identifiability': 'IDENTIFIABLE'}
- S outcome excluded; no model fitted; no interim coefficients.

## 11. R4 temporal compatibility

- Series: {'PARTIAL_SERIES': 154, 'INSUFFICIENT_OBSERVATIONS': 165}
- Duplicate acquisition IDs: 0
- Duplicate timestamps: 0
- Partial V2 processing is not treated as a complete history.

## 12. Scientific validity preservation

- Axes: {'COMPUTATIONAL_VALIDITY': {'NOT_ASSESSABLE': 4301, 'LIMITED': 1003, 'PASS': 947}, 'GEOMETRIC_ASSET_ASSOCIATION': {'PASS': 4536, 'NOT_ESTABLISHED': 1715}, 'LONGITUDINAL_COMPARABILITY': {'NOT_ESTABLISHED': 6251}, 'ABSOLUTE_ATTRIBUTION': {'NOT_ESTABLISHED': 6251}, 'PHYSICAL_SCATTERER_IDENTITY': {'NOT_ESTABLISHED': 6251}}
- Absolute attribution and scatterer identity remain NOT_ESTABLISHED.

## 13. Registry state handling

- Authorized active stage: `railway_corrected_ocv_population_v2_continuation`
- Allowed mutable paths: ['execution_progress.json', 'input_inventory.json', 'validation.json']
- Overall registry: `PASS`
- Active exception applied: True
- Unknown directories remain fail-closed; no wildcard exclusions.

## 14. Registry safety tests

- T01-T12 executed in `tests/test_registry_state.py`.
- Frozen mutation fails; allowed active mutation passes; forbidden
  active mutation fails; unknown stage/directory fails; unregistered
  declaration fails; finalized mutation fails; R1-R4 remain frozen.

## 15. Analytical regression

- Canonical bundle: `5749fc5a8ced15e030981e1ab0fda73a7c4ba1469f2706cf382ad891bacb4972`
- Adapters executed against the immutable pretest snapshot.

## 16. R1-R4 readiness

- R1: `READY_FOR_FINAL_V2`
- R2: `READY_FOR_FINAL_V2`
- R3: `READY_FOR_FINAL_V2`
- R4: `READY_FOR_FINAL_V2`
- P-series: `NOT_ESTABLISHED`

## 17. Execution isolation

- Read-only V2 access; immutable snapshot; no worker locks, checkpoint
  writes, temporary SLC access, cache or ledger writes.

## 18. Deterministic replay

- Replays: 2; identical: True

## 19. Remaining limitations

- V2 is still ACTIVE_EXECUTION; finalization transition is pending.
- S is NOT_ASSESSABLE; P is pending; no final R1-R4 conclusions.
- Finalized V2 artifacts must be registered with immutable hashes.

## 20. Freeze-boundary verification

- Frozen inputs unchanged: `{'paper2': True, 'morphology_audit': True, 'claim_boundary': True, 'min_calibration': True, 'engine': True, 's_param': True, 'population': True, 'pretest': True, 'snapshot': True, 'historical_paper3': True, 'r1_r4_frozen': True}`
- Historical R1-R4 code and golden hashes unchanged.

## 21. Final status

`DONE_R1_R4_V2_COMPATIBILITY_VALIDATED`

## 22. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
