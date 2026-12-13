# RAILWAY_CORRECTED_OCV_POPULATION_V2

RAILWAY_CORRECTED_OCV_POPULATION_V2 reprocesses the frozen 238-bridge
population contract with the existing corrected parallel Go engine.
The historical 3.34 TB Sentinel-1 source payload set was transient and has
been evicted; retained original complex-SAR evidence covers a bounded
subset only. Full-population retrieval exceeds available private storage,
so the full population is reported as BLOCKED_RESOURCE_CAPACITY. No value
is invented. Railway S is NOT_ASSESSABLE throughout.

## 1. Files created

`code/build_v2.py`, `tests/test_v2.py`, `results/`, `figures/` (16),
`provenance/`, and the required stage artifacts listed in `manifest.json`.

## 2. Tests executed

- engine: go test=True, race=True, vet=True
- s_param: go test=True, race=True, vet=True
- Paper-2 golden: True
- Morphology tests: True
- git diff --check: research_morphology=PASS, observability_platform=PASS, erlking_mvp=PASS

## 3. Input integrity

`input_integrity = PASS`. All authoritative
manifests, artifact bytes and golden fixtures were verified read-only.

## 4. Population accounting

- Assets: 238
- Frozen observations: 25887
- Reproduced bounded: 8
- Corrected status counts: {'CORRECTED_BOUNDED_EXECUTED': 2, 'UNAVAILABLE_SOURCE_NOT_RETAINED': 236}

## 5. Acquisition inventory

- Frozen observations: 25887
- Catalogue inventory rows: 84227
- Distinct source products: 2380

## 6. Go worker configuration

SAR_IO_WORKERS=4, OCV_COMPUTE_WORKERS=8, PERSISTENCE_WORKERS=4,
QUEUE_CAPACITY=32, bounded channels, context cancellation,
checkpoint/resume, deterministic aggregation.

## 7. Resource preflight

- Verdict: `BLOCKED_RESOURCE_CAPACITY`
- Free private storage and host capacity: see `resource_preflight.json`.
- Required source bytes: 3339381809816
- Planning potential: 14949529284380
- Retained raw evidence: 23349704 bytes
- Full retrieval started: False

## 8. Real SAR source materialization

No new full SAFE product was downloaded. Existing verified private
bounded complex byte ranges and the frozen real-SLC validation batch were
used. Complete raw products are not retained on this host.

## 9. Cache reuse

Bounded engine binary `fcf345e9132d8260fe4bb01d56c0e93201f5eba036ae8d2e6396c847d153f882`; frozen complex
byte ranges reused without redownload.

## 10. Acquisition-specific supports

Bounded corrected observations: 8. Every one carries its own
acquisition-specific support and registration identity; historical
supports were not reused as corrected inputs.

## 11. Corrected echo masks

The bounded subset uses the frozen, independently validated real-SLC
mask recomputations from the end-to-end SLC validation (decoded from
original complex evidence there). The historical 21-population masks were
not used as corrected inputs. A new population-wide mask recomputation
would require the evicted source payloads and is blocked by capacity.

## 12. A/D/F/gamma2 observations

- study-bridge:0622ea225424b863bd11261a acq:242f1e3bc17c055bfb4b408d: A=3 D=0.75 F=1 gamma2=0.21186602911980246
- study-bridge:0622ea225424b863bd11261a acq:8f4e9deed2c821fbed4affe4: A=2 D=1.0 F=1 gamma2=0.24431960807946432
- study-bridge:0622ea225424b863bd11261a acq:6bd55356b1112f41e7939edb: A=4 D=1.0 F=1 gamma2=0.2635429320973838
- study-bridge:0622ea225424b863bd11261a acq:b6eda26ea114c393c63a2148: A=2 D=1.0 F=1 gamma2=0.9799257543404284
- study-bridge:61624f49c656f5c4fe99cec3 acq:242f1e3bc17c055bfb4b408d: A=62 D=0.058712121212121215 F=19 gamma2=0.01590949610952091
- study-bridge:61624f49c656f5c4fe99cec3 acq:8f4e9deed2c821fbed4affe4: A=94 D=0.0746031746031746 F=23 gamma2=0.023362702083926535
- study-bridge:61624f49c656f5c4fe99cec3 acq:6bd55356b1112f41e7939edb: A=59 D=0.06606942889137737 F=22 gamma2=0.02638322924318946
- study-bridge:61624f49c656f5c4fe99cec3 acq:b6eda26ea114c393c63a2148: A=61 D=0.04586466165413534 F=21 gamma2=0.010082563015010702

## 13. S NOT_ASSESSABLE

All observations: S = null, S_STATUS = NOT_ASSESSABLE,
S_REASON = REFERENCE_GEOMETRY_NOT_ESTABLISHED. No Bautzen 3x9, no global
window peak, no chip-center reference.

## 14. Canonical P availability

- Series: 4
- Technically assessable P: 2

## 15. Longitudinal comparability

Series require asset, compatible channel, native registration and support
identity. Physical comparability remains LIMITED/NOT_ESTABLISHED.

## 16. Scientific validity classifications

Bounded axis counts: {'COMPUTATIONAL_VALIDITY': {'PASS': 8}, 'GEOMETRIC_ASSET_ASSOCIATION': {'PASS': 8}, 'LONGITUDINAL_SUPPORT_COMPARABILITY': {'LIMITED': 8}, 'ABSOLUTE_PHYSICAL_ATTRIBUTION': {'NOT_ESTABLISHED': 8}, 'PHYSICAL_SCATTERER_IDENTITY': {'NOT_ESTABLISHED': 8}}
Absolute physical attribution and scatterer identity are NOT_ESTABLISHED.

## 17. Historical comparison

- Matched: 8
- Transitions: {'UNCHANGED': 7, 'UNQUALIFIED_TO_QUALIFIED': 1}
- S not compared numerically (corrected railway S is NOT_ASSESSABLE).

## 18. Processing performance

- Bounded engine timing and counts are recorded in `performance_report.json`.
- Full-population throughput not substituted by synthetic benchmarks.

## 19. Deterministic replay

- Two engine replays identical: True
- Matches frozen E2E engine run: True

## 20. Scientific limitations

- Full 238-bridge reprocessing is blocked by source capacity; results are a
  bounded corrected subset, not a complete corrected population.
- Absolute physical attribution and scatterer identity are NOT_ESTABLISHED.
- No structural condition, stability, safety or change detection is inferred.

## 21. Freeze-boundary verification

Frozen population, historical Paper 3, Paper-2 code, corrected engine,
S parameterization, claim boundary and all R1-R5.1 artifacts were not
modified. Only the new V2 stage was registered additively.

## 22. Final status

`BLOCKED_RESOURCE_CAPACITY`

## 23. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).

