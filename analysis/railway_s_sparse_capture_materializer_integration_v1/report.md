# RAILWAY_S_SPARSE_CAPTURE_MATERIALIZER_INTEGRATION_V1

Real product-pinned materializer integration with the frozen sparse evidence sidecar, artifact format, decoder and budget ledger.

## 1. Files created

`code/`, `tests/`, `results/`, `figures/`, `provenance/` and all required integration artifacts.

## 2. Tests executed

- integration: 25 passed, 0 failed
- paper2: 46 passed, 0 failed
- lifecycle: 18 passed, 0 failed
- pinning: 7 passed, 0 failed
- sparse: 30 passed, 0 failed
- morphology: 14 passed, 0 failed
- go materializer: PASS
- go engine: PASS
- go s_param: PASS
- go sparse: PASS
- `git diff --check`: PASS

## 3. Input integrity

`PASS`; V2/V1/completion/sparse/frozen inputs verified.

## 4. Existing integration points

Project-pinned retrieval, support construction, mask/OCV, complex window lifetime, checkpoint and eviction were identified; sparse capture is invoked in `measureObservation` before `os.Remove(windowPath)`.

## 5. Materializer changes

Go orchestration only: sparse flags, capture call, result status fields, sidecar invocation. No OCV/P/S formula, projection, echo qualification or support eligibility change.

## 6. Sparse capture invocation

34 selected observations captured through the actual materializer; 34 artifacts committed before source eviction.

## 7. Evidence eligibility

Frozen retention selection used; 34 eligible selected, 6 not selected by the policy.

## 8. Source/support identity

Support file SHA and canonical support identity are both verified; annotation, burst, window, support cells and qualified mask are bound.

## 9. Exact intensity parity

Independent raw CInt16 parity: [('study-bridge:0622ea225424b863bd11261a', 'acq:6bd55356b1112f41e7939edb', 'track:ASCENDING:117:IW1', 'PASS:25')]; exact uint32 |z|^2.

## 10. Artifact integrity

34 artifacts independently decoded and hashed; no full native window stored.

## 11. Transactional budget

Committed 766054 bytes, 34 records, 0 reservations, cap 2,000,000,000.

## 12. Checkpoint independence

Scientific checkpoint plus 34 independent evidence checkpoints and index entries.

## 13. BEST_EFFORT failure isolation

Injected sidecar failure: {'NOT_SELECTED_BY_RETENTION_POLICY': 1, 'EVIDENCE_PERSISTENCE_FAILED': 11}; OCV completed with 6 values; ledger empty; source evicted.

## 14. Temporary SLC eviction

Evidence was committed synchronously before window removal; source and complex windows are zero after eviction.

## 15. Real-SLC integration results

Product `045c0cee…`: 40 observations, 34 selected, 34 artifacts, 14 OCV, 20 eligible empty masks.

## 16. Scientific regression

Sparse-enabled vs sparse-disabled scientific differences: 0; replay differences: 0; failure-run differences: 0.

## 17. Deterministic replay

Two materializer executions produced identical scientific outputs and evidence IDs/SHA-256. Source bytes were not retained after eviction; the second run re-retrieved source. Raw parity was tested on the designated 25-cell observation; all artifacts were independently decoded.

## 18. Recovery readiness

`READY_FOR_TARGETED_RECOVERY` for the bounded integration scope; full-population sparse coverage is not established.

## 19. Remaining limitations

- Raw-source intensity parity was sampled to the designated validation observation (25 support cells).
- Source SLC was evicted, so the second materializer execution re-retrieved source bytes.
- Sparse evidence remains optional BEST_EFFORT; railway S remains NOT_ASSESSABLE.

## 20. Freeze-boundary verification

Frozen V2/V1/completion/sparse/pinned/lifecycle/engine/Paper-2/claim/morphology stages unchanged; only this integration stage registered additively.

## 21. Final status

`DONE_SPARSE_CAPTURE_INTEGRATION_VALIDATED`

## 22. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
