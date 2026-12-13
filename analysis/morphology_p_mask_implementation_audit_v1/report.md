# MORPHOLOGY_P_MASK_IMPLEMENTATION_AUDIT_V1

Read-only scientific Python implementation audit of the corrected 238-railway-bridge OCV population. No frozen artifact, canonical OCV, P value, mask or support was modified.

## 1. Historical revision

- Morphology research repository: `b4c296f2144891e5957c9f9fa29666d565ef60b4`.
- Paper-3 product repository: `32e53901164b598a75791eaba9a2e60469473a18`.
- Reference Go platform: `548d4ccdb83791f67e32ce2aa03547163d1d5a16`.
- The executable path is Python orchestration plus the frozen Go runner `paper3realslc` and platform packages. The exact uncommitted Python working-tree state was not recovered as a git revision.

## 2. Files created

All 20 required artifacts, `code/`, `tests/`, `results/`, `figures/` and `provenance/`.

## 3. Input integrity

Canonical population `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5` recomputed as `55fe8e363477757a3e8747941805b39fc36c66e7742a6f20715df72cc32573c5`; input integrity **PASS**.

## 4. Actual calculation path

`PHYSICAL_BRIDGE_GEOMETRY -> SAR_ACQUISITION -> ACQUISITION_ANNOTATION -> SAR_PROJECTION -> NATIVE_READ_WINDOW -> MEASUREMENT_SUPPORT -> QUALIFIED_ECHO_MASK -> PERSISTENCE_SERIES -> CANONICAL_P -> R5_PREDICTION`.
Python does not implement P; the Go runner and platform packages do.

## 5. Paper-2 formula parity

Classification: `FORMULA_DIFFERENT`. The historical P denominator is the number of available masks; Paper 2 keeps empty majority-shape dates in the denominator. 3211 of 3558 P values change under the Paper-2 definition (max |delta| 0.613636363636).

## 6. Support construction

6626 support artifacts are used; 193 are reused across acquisitions with different annotations (7437 observations). The support key omits AcquisitionID and AnnotationSHA256.

## 7. Annotation binding

Historical reuse: `ANNOTATION_NOT_VALIDATED`. 7244 mask-bearing observations have an annotation different from the support reference; 101 P series have no matching observation annotation.

## 8. Support identity

Support-reference and support-cells hashes reproduce for 186/186 and 186/186 series. Matching hashes do not prove physical support identity because the identity excludes the acquisition annotation.

## 9. Echo-mask implementation

16772 masks; 6832 available OCV observations. The mask is acquisition-bound, but its support is not.

## 10. Persistence series

238 assets, 25887 observation records, 16772 materialized observations, 198 persistence files, 186 unique series, 3558 P observations. The 12 duplicate files are stale partial writes, not independent series.

## 11. Physical support validity

Authoritative resampling: `{'PHYSICAL_SUPPORT_VIOLATION': 186}`. 186/186 P series are physical-support violations; 0 are validated. The prior recovery reported 183/3 using proxy pair counts; this audit corrects the evidence basis.

## 12. Other OCV dimensions

A/D/F/S/gamma2: 6832 available observations, 3476 with an annotation-mismatched support, 3356 valid reference/single-acquisition observations. Overall `PARTIALLY_VALIDATED`.

## 13. Confirmed defects and contract gaps

F1 CONFIRMED_IMPLEMENTATION_DEFECT: Acquisition-agnostic support reuse; F2 CONFIRMED_IMPLEMENTATION_DEFECT: P denominator excludes unavailable masks; F3 CONFIRMED_CONTRACT_GAP: Support identity is not annotation-bound; F4 PROVENANCE_LIMITATION: Prior recovery physical counts used a proxy; F5 PROVENANCE_LIMITATION: Historical Python revision not committed; F6 SCIENTIFIC_VALIDITY_RISK: P compatibility depends on support reuse; F7 CONFIRMED_CONTRACT_GAP: S peak convention differs from Paper 2

## 14. Affected observations

7437 mask-bearing observations; 3476 available OCV observations; 186 P series / 3558 P observations.

## 15. Reprocessing

`TARGETED_ACQUISITION_REPROCESSING`. Support, mask and formula corrections are required; no reprocessing was executed. The complex SAR windows were transient, so mask re-qualification requires targeted re-materialization.

## 16. Paper 3 impact

Statistical reproducibility: `INTACT`; technical contract validity: `FAIL`; physical attribution validity: `FAIL`. R5/R5.1 numerical scores remain reproducible but are not physically attributable.

## 17. Hypotheses

H1=NOT_SUPPORTED; H2=SUPPORTED; H3=SUPPORTED; H4=SUPPORTED; H5=NOT_SUPPORTED; H6=SUPPORTED

## 18. Scientific limitations

- Absolute geolocation and height uncertainty are unpublished.
- The historical exact Python revision was not committed.
- The projected-support artifact canonical input is not fully serialized; artifact-level hash reproduction is input-incomplete.
- The 15 m / 50 m displacement thresholds are diagnostic conventions, not frozen scientific thresholds.

## 19. Freeze-boundary verification

The frozen population, Paper-3 results, R5/R5.1, masks, supports, annotations and Go code were not modified. The only non-audit edit is an additive stage-registration entry in `erlking_mvp/paper3/scripts/_ocv_reproducibility.py`; it changes no scientific code. Its working-tree hash is excluded from the audit canonical to avoid a registration circularity, and unknown analysis directories still fail closed.

## 20. Final status

`DONE_MORPHOLOGY_DEFECT_CONFIRMED`

## 21. Canonical result SHA-256

See `manifest.json` (`canonical_result_sha256`).
