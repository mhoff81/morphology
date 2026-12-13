# ERLKING_SAR_SUPPORT_CACHE_ACQUISITION_IDENTITY_V1

**Status: `DONE_SUPPORT_CACHE_IDENTITY_HARDENED`**

- Support-cache key now binds product, acquisition, annotation, scientific contract
  (OCV projected-support id/version), profile, geometry, observation geometry and window.
- Incompatible cache hits fail closed (`SUPPORT_CACHE_IDENTITY_CONFLICT`).
- Cross-product, acquisition, annotation and contract mismatches are rejected.
- Same-identity resume reuses deterministically.
- No process-global source pin; per-product support index roots unchanged.
- Scientific parity preserved: `go test ./...` and `-race` PASS (incl. golden).
