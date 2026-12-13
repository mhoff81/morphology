# RAILWAY_S_FUTURE_REFERENCE_EVIDENCE_V1

Implements S_REFERENCE_EVIDENCE_V1: durable, versioned, exact native
intensity |z|^2 evidence for the complete native OCV analysis window,
bound to the product-pinned acquisition/annotation/support identity.
No railway S geometry is defined and no S is computed.

## 1. Files created

`code/evidence_format.py`, `code/independent_evidence_decoder.py`,
`code/run_evidence.py`, `code/build_v1.py`, `tests/`, `results/`,
`figures/`, `provenance/`, and all required artifacts. Private evidence:
`/home/projects/railway_s_reference_evidence_v1_private`.

## 2. Tests executed

- engine: pass=True
- s_param: pass=True
- Paper-2 golden: True
- Lifecycle tests: True
- Morphology tests: True
- Evidence stage tests: True
- git diff --check: research_morphology=PASS, observability_platform=PASS, erlking_mvp=PASS

## 3. Input integrity

`input_integrity = PASS`. S parameterization,
S geometry audit, Paper-2, corrected engine, lifecycle, pinned resolution,
claim boundary, blocked V2, frozen population and golden fixtures verified.

## 4. Evidence contract

`S_REFERENCE_EVIDENCE_V1` binds asset geometry, acquisition, product,
manifest, measurement component, annotation, annotation geometry, channel,
polarization, subswath, burst, native window origin/dimensions, support,
mask, intensity domain, encoding and hashes. Missing mandatory identity
fields fail closed.

## 5. Intensity semantics

Native power |z|^2 = I^2 + Q^2 for CInt16 I/Q, matching the frozen
qualification/S-reference intensity semantics. No amplitude, log, dB,
normalization or clipping is substituted.

## 6. Numerical precision

Exact integer intensity as little-endian uint32 (max 2*32768^2 = 2^31 <
2^32, no overflow), uint8 validity, no quantization, no NaN/Inf (integer).

## 7. Native spatial coverage

- Real window rows/cols: [[1501, 22694], [1500, 23170], [1508, 23247]]
- Evidence sufficiency: ['EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN', 'EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN', 'EVIDENCE_COMPLETE_FOR_RETAINED_DOMAIN']
- The complete native OCV analysis window is retained, including support
  and non-support pixels; the qualified mask is not used to shrink it.

## 8. Artifact format

Deterministic header (magic, schema, header/metadata length, dimensions,
native origin, dtypes, payload SHA-256) + canonical metadata JSON + exact
uint32 intensity + uint8 validity. No timestamps in canonical identity.

## 9. Source and support provenance

- Pinned source files verified: 3
- Each artifact binds product id, manifest, measurement component,
  annotation, annotation geometry, support id, support cells SHA and mask
  identity. Support SHA alone is never used as physical attribution.

## 10. Existing Go worker integration

Corrected/S-parameterized Go workers are unchanged. Evidence persistence
is an additive sidecar during the bounded OCV phase; it reads native
complex samples before temporary SLC eviction and does not alter worker
ordering, job identities or OCV formulas.

## 11. Durable commit and SLC eviction

- All raw windows evicted: True
- Peak temporary bytes: 143709052
- Evidence was written, hashed and independently decoded before eviction;
  lookup still works after eviction.

## 12. Independent decoder

- Artifacts decoded independently: 3
- All payload/file hashes match: True
- Separate module (struct + numpy) does not import the writer.

## 13. Numerical regression

- Exact intensity equality vs raw CInt16 recompute: True
- Edge cases covered by tests: zero, maximum, equal peaks, invalid,
  window boundary, sparse support, non-support pixel, wrong annotation.

## 14. Future reference lookup

- Controlled 3x9 lookups matched: True
- Outside-domain and incomplete-sample lookups fail closed; wrong
  acquisition/support/annotation are rejected. No S is calculated.

## 15. Real-SLC validation

- Targets: 3 (2 end-to-end, 1 large max-product)
- Source bytes fetched: 415500680
- Peak RSS: 1852956 kB

## 16. Storage measurements

- Artifact bytes: [170320130, 173776659, 175284039]
- Per-pixel bytes: [5.000049, 5.000048, 5.000047]
- Full-population estimate: 3.1189 TB (masks=16772, distinct dims=97)
- Fits available storage: False

## 17. Scientific regression

- Scientific outputs unchanged: True
- Corrected engine replays identical: True
- Paper-2 golden unchanged: True
- Evidence persistence does not modify masks, A/D/F/gamma2, P or S.

## 18. Checkpoint/resume

- Checkpoints verified: True
- Checkpoint binds job, source, annotation, support, evidence id/sha and
  contract version; tamper/missing evidence is rejected.

## 19. Deterministic replay

- Deterministic artifact rebuild: True
- Engine replays identical: True

## 20. Scientific limitations

- Railway S remains NOT_ASSESSABLE; no S geometry was defined and no S
  was computed. Lookup is limited to the retained native intensity domain.
- Full-population complete-window retention is estimated at 3.1189 TB, far above the available 12.02 GB, so the
  stage is a validated bounded implementation, not a full-population
  retention solution. A retention policy or additional storage is needed.

## 21. Freeze-boundary verification

Frozen population, historical Paper 3, Paper-2, corrected engine, S
parameterization, geometry audit, lifecycle, pinned resolution, claim
boundary, blocked V2 and R1-R5.1 unchanged. Only this stage was registered
additively.

## 22. Final status

`DONE_PARTIAL_S_EVIDENCE_PERSISTENCE`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).

