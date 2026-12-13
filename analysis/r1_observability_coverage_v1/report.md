# PAPER3 R1 Morphology Observability Coverage V1

Read-only analysis of the frozen 238-bridge corrected OCV population.

## Integrity and accounting

- Population canonical SHA-256: `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`
- Assets: 238
- Source products: 2380
- Observation records: 25887
- OCV masks: 16772
- Projected support records: 16772 (unique support artifacts: 6874)
- Compatible persistence series: 186

Status normalization: raw OCV `NOT_AVAILABLE` is the `NO_QUALIFIED_ECHO` mask status (7,038 observations); `PARTIALLY_AVAILABLE` means a qualified mask but no compatible persistence series. These are preserved as distinct categories.

## Overall coverage (all eligible observations)

| Metric | Numerator | Denominator | Rate |
|---|---:|---:|---:|
| assessability | 13870 | 25887 | 53.6% |
| echo_qualification | 6832 | 13870 | 49.3% |
| full_ocv_availability | 3558 | 25887 | 13.7% |
| partial_availability | 3274 | 25887 | 12.6% |
| no_qualified_echo | 7038 | 13870 | 50.7% |
| not_assessable | 12017 | 25887 | 46.4% |

Each asset belongs to exactly one observation-geometry group, so geometry is a between-asset factor in this population.

## Morphology classes

The authoritative classification is `structure_class` from the frozen morphology taxonomy (single-label, six classes).

Class columns below are **equal-asset-weighted means of asset-level rates**; the overall table above is observation-weighted. Both are reported.

| Class | Assets | Observations | Assessability | Qualification | Full OCV | Partial | No qualified echo | Not assessable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| ARCH | 50 | 5479 | 60.7% | 44.7% | 15.2% | 14.2% | 55.3% | 39.3% |
| BEAM | 16 | 1917 | 69.3% | 45.1% | 12.7% | 17.6% | 54.9% | 30.7% |
| BOX_GIRDER | 22 | 2525 | 55.6% | 66.9% | 11.9% | 24.4% | 33.1% | 44.4% |
| FRAME | 50 | 5526 | 50.2% | 34.7% | 12.8% | 5.7% | 65.3% | 49.8% |
| PLATE_GIRDER | 50 | 5198 | 48.5% | 36.9% | 10.8% | 7.6% | 63.1% | 51.5% |
| TRUSS | 50 | 5242 | 56.5% | 66.1% | 19.1% | 18.3% | 33.9% | 43.5% |

## Answers to the final questions

1. **How many morphology classes exist?** Six: ARCH, BEAM, BOX_GIRDER, FRAME, PLATE_GIRDER, TRUSS.
2. **How many assets belong to each class?** ARCH=50, BEAM=16, BOX_GIRDER=22, FRAME=50, PLATE_GIRDER=50, TRUSS=50.
3. **Highest assessability (asset-level mean):** BEAM (69.3%), ARCH (60.7%), TRUSS (56.5%).
4. **Highest echo qualification:** BOX_GIRDER (66.9%), TRUSS (66.1%), BEAM (45.1%).
5. **Highest full OCV availability:** TRUSS (19.1%), ARCH (15.2%), FRAME (12.8%).
6. **Greatest within-class variability (assessability IQR):** FRAME (IQR 45.5%), PLATE_GIRDER (IQR 43.9%), BEAM (IQR 39.8%).
7. **Acquisition-geometry association:** Yes. Morphology classes differ in track/orbit/subswath or incidence geometry, so coverage differences are confounded and cannot be read as causal morphology effects.
8. **Technical measurement failures:** The largest technical category is SOURCE_RETRIEVAL_FAILED_AMBIGUOUS (6796 observations); the highest technical-failure share is PLATE_GIRDER (52.0%). Technical failures are kept separate from valid negative echo observations.
9. **Temporal observations:** all 238 assets have at least two observations; observation timestamps span 729.5 days (2024-07-01T05:34:27.688992Z to 2026-06-30T17:15:19.045123Z). Temporal coverage is descriptive because the complete acquisition-opportunity schedule is unavailable.
10. **Suitable for R2 OCV signature analysis:** ARCH, BEAM, BOX_GIRDER, FRAME, PLATE_GIRDER, TRUSS.
11. **Suitable for later trajectory analysis:** ARCH, BEAM, BOX_GIRDER, FRAME, PLATE_GIRDER, TRUSS (classes with compatible persistence series and repeated assessable observations).
12. **Limitations preventing stronger conclusions:** observational design, one geometry group per asset, morphology-geometry confounding, source-retrieval ambiguity, and the absence of a complete acquisition-opportunity schedule. No causal claim is made.

## Readiness

| Class | Assets | Assessable | Qualified | Full OCV | Persistence | Repeated assessable | Readiness |
|---|---:|---:|---:|---:|---:|---:|---|
| ARCH | 50 | 48 | 47 | 41 | 41 | 47 | SUFFICIENT_FOR_NEXT_STAGE |
| BEAM | 16 | 16 | 16 | 16 | 16 | 16 | SUFFICIENT_FOR_NEXT_STAGE |
| BOX_GIRDER | 22 | 20 | 20 | 9 | 9 | 20 | SUFFICIENT_FOR_NEXT_STAGE |
| FRAME | 50 | 47 | 45 | 38 | 38 | 45 | SUFFICIENT_FOR_NEXT_STAGE |
| PLATE_GIRDER | 50 | 44 | 44 | 34 | 34 | 44 | SUFFICIENT_FOR_NEXT_STAGE |
| TRUSS | 50 | 48 | 48 | 48 | 48 | 48 | SUFFICIENT_FOR_NEXT_STAGE |

Readiness thresholds are explicit study-design requirements, not OCV properties: {"limited_min_assets_qualified": 3, "min_assets_assessable_for_next_stage": 10, "min_assets_full_ocv_for_next_stage": 5, "min_assets_qualified_for_next_stage": 10, "min_assets_repeated_assessable": 5}

## Missingness

Technical failures are kept distinct from valid negative echo observations. `NO_QUALIFIED_ECHO` and `PERSISTENCE_ABSENT` are scientific outcomes, not technical failures.

| Category | Observations |
|---|---:|
| NONE | 3558 |
| NO_QUALIFIED_ECHO | 7038 |
| PERSISTENCE_ABSENT | 3274 |
| SOURCE_RETRIEVAL_FAILED_AMBIGUOUS | 6796 |
| SOURCE_RETRIEVAL_FAILED_OTHER | 85 |
| NO_INTERSECTING_BURST | 43 |
| GEOLOCATION_NOT_MATERIALIZED | 2191 |
| INCOMPLETE_MEASUREMENT_SUPPORT | 2902 |

## Statistical note

Between-class comparisons are exploratory Kruskal-Wallis tests on asset-level rates, with Bonferroni correction across the six primary metrics. Effect sizes and bootstrap intervals are reported; repeated observations are never treated as independent assets. No universal observability threshold or composite ranking is introduced.

## Outputs

All artifacts are in `data/analysis/r1_observability_coverage_v1/`; see `manifest.json` for hashes and `validation.json` for checks. Observation-level traceability is in `observation_coverage.csv`.
