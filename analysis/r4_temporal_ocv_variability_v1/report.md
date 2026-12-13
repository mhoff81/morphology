# PAPER3_R4_TEMPORAL_OCV_VARIABILITY_V1

**Final status:** `DONE`

**Canonical result SHA-256:** `18b9e7a293cae4cb66bbd0dd742cf0ac29af8f38841d1aca0332c3574bf17d9b`

## Scope

Read-only analysis of the frozen 238-bridge corrected OCV population. OCV, masks, support geometry and persistence are consumed as frozen; nothing is recomputed or imputed. This stage does not implement change detection, anomaly thresholds or structural-damage inference.

## Population accounting

- Assets: **238**
- Observation records (Population A): **25,887**
- Qualified spatial OCV observations (Population B): **6,832**
- Fully available six-dimensional OCV observations (Population C): **3,558**
- Assets with a persistence-compatible full series: **186**
- Morphology classes: **6** (ARCH=50, BEAM=16, BOX_GIRDER=22, FRAME=50, PLATE_GIRDER=50, TRUSS=50)

## Required questions

### 1. How many assets have usable temporal OCV trajectories?

All **238** assets have temporal observation records. **214** assets meet the predeclared distribution-summary eligibility for A/D/F/S/gamma2 (at least 5 qualified observations); **173** meet it for P. Assets with fewer observations are retained as LIMITED_EVIDENCE or INSUFFICIENT_OBSERVATIONS.

### 2. Which OCV dimensions show the greatest within-asset variability?

Using the dimensionless robust dispersion (robust SD / abs median), the largest all-asset median within-asset variability is **gamma2** (0.5572), followed by A (0.3706), P (0.2965), S (0.2513). Many F and D assets are exactly stable, so a second ranking among assets with non-zero dispersion is also reported; there the largest is **F** (0.7166). Fractions of eligible assets with non-zero dispersion are A=58.4%, D=43.0%, F=13.1%, S=72.4%, P=94.2%, gamma2=100.0%.

### 3. Which dimensions are most stable?

**F** has the smallest all-asset median dimensionless within-asset variability (0.0000). D and F frequently have zero robust dispersion, meaning many assets are exactly repeated at the qualified observations; among assets that do vary, the smallest non-zero median is **P**. Stability here is statistical repeatability on the observed window, not evidence that an asset is undamaged.

### 4. How much variation is within versus between assets?

The one-way random-effects decomposition with unequal-count adjustment gives ICC estimates of A=0.663, D=0.452, F=0.688, S=0.668, P=0.719, gamma2=0.461. For D specifically, ICC = **0.452** and within-asset share = **54.8%**.

### 5. Does D exhibit substantial temporal variability after accounting for its cross-sectional length association?

The fraction of eligible assets with non-zero within-asset D dispersion is **43.0%**; among those assets the median dimensionless D dispersion is **0.4942**. The cross-sectional D variability-versus-length association is rho=0.630 (p=0.0000). D also has its own within-asset change magnitudes, dependence and stationarity output. The existence of within-asset D variation is therefore not solely a restatement of the length association, but D is not treated as a change detector.

### 6. Does morphology explain temporal variability beyond bridge length?

A: adjusted morphology partial R2 0.060; D: adjusted morphology partial R2 0.119; F: adjusted morphology partial R2 0.079; S: adjusted morphology partial R2 0.119; P: adjusted morphology partial R2 0.026; gamma2: adjusted morphology partial R2 0.030. No causal morphology effect is claimed.

### 7. Does SAR observation geometry explain additional variability?

A: geometry incremental partial R2 0.002 (orbit p=0.511); D: geometry incremental partial R2 0.006 (orbit p=0.294); F: geometry incremental partial R2 0.005 (orbit p=0.533); S: geometry incremental partial R2 0.021 (orbit p=0.028); P: geometry incremental partial R2 0.001 (orbit p=0.081); gamma2: geometry incremental partial R2 0.007 (orbit p=0.756). Each asset has one geometry group, so these are between-asset associations and are not within-asset ASC/DESC effects.

### 8. How strongly do cadence and missingness influence the results?

Observation-count and gap associations are reported per dimension. Downsampling to five qualified observations gives median subsample/full variability ratios of A=0.750, D=0.667, F=0.667, S=0.863, P=0.796, gamma2=0.812. All observed median ratios are below one, so five-observation subsampling understates rather than inflates measured dispersion. Sparse observations therefore cannot be read as stability. Missingness is not assumed random, and low measured variability from sparse data is not interpreted as stability.

### 9. Are spatial and behavioural OCV dimensions temporally different?

Among **173** complete-case assets, the median paired spatial-minus-behavioural difference is **-0.1853** (bootstrap 95% CI -0.2549 to -0.1553; Wilcoxon p=0.0000; rank-biserial=-0.682).

### 10. How many assets show possible sustained trajectory departures?

**178** assets contain at least one predeclared candidate sustained-departure pattern. Counts by dimension: A=30, D=27, F=9, S=130, P=28, gamma2=114.

### 11. Are these departures independently attributable to structural events?

**No.** `EVENT_ATTRIBUTION = NOT_ESTABLISHED`. There is no independent event evidence in this stage. Candidate patterns may reflect gaps, cadence, asset-specific variability or geometry differences, and are not structural-damage findings.

### 12. How many assets are ready for R5?

- READY_FOR_R5: **159**
- LIMITED_TEMPORAL_EVIDENCE: **50**
- INSUFFICIENT_TEMPORAL_EVIDENCE: **29**

R5 readiness requires all six dimensions distribution-eligible, five dimensions with feasible reference and held-out evaluation windows, and at least 365 days of span. These are research study-design categories, not commercial monitoring eligibility.

### 13. Which modelling assumptions are supported by R4?

- Repeated acquisitions are not independent assets; asset-level summaries and hierarchical variance components are used.
- Within-asset dispersion is estimable for most dimensions, but counts are unequal and often sparse.
- Morphology and length associations are observational and cross-sectional.
- One observation geometry per asset prevents within-asset geometry identification.
- A stationary reference distribution is a reasonable first description for many but not all asset-dimension trajectories; possible nonstationarity is retained as a research diagnostic.

### 14. What remains scientifically unresolved?

- Causal attribution of morphology, length or orbit effects.
- Whether candidate sustained departures correspond to structural events; independent event evidence is absent.
- Within-asset ASC/DESC effects, which the current design cannot identify.
- Separation of physical variability from non-random missingness and sampling artefacts.
- Long-horizon behaviour beyond the observed window.

## Hypothesis assessment

| Hypothesis | Status |
| --- | --- |
| R4-H0 | SUPPORTED |
| R4-H1 | SUPPORTED |
| R4-H2 | SUPPORTED |
| R4-H3 | INCONCLUSIVE |
| R4-H4 | SUPPORTED |
| R4-H5 | SUPPORTED |
| R4-H6 | SUPPORTED |

## Temporal dependence and stationarity

A=NOT_ESTABLISHED, D=NOT_ESTABLISHED, F=NOT_ESTABLISHED, S=NOT_ESTABLISHED, P=NOT_ESTABLISHED, gamma2=NOT_ESTABLISHED. Possible nonstationarity counts are A=6, D=11, F=0, S=74, P=12, gamma2=35. These are descriptive research diagnostics, not damage labels or alert thresholds.

## Freeze boundary

- Historical analysis SHA-256: `52137400a47d397d9182dc0c66df561d39ec84be19bbe31b1d74b57b7562377d`
- Registered relocated stage: `analysis/r4_temporal_ocv_variability_v1` (registered=True)
- Corrected OCV population, R1, R2, R3, asset dimension audit, morphology identifiability and TRUSS length-matched comparison were verified unchanged.
- No frozen artifact was modified.

## Validation

Validation status: **PASS** (25 checks).

Final status: `DONE`.
