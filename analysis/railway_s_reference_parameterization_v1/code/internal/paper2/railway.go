package paper2

// RailwayProfileID names the corrected railway S profile. It starts fail-closed:
// no reference geometry is approved, so S is NOT_ASSESSABLE until an explicit
// asset reference is supplied.
const RailwayProfileID = "RAILWAY_S_REFERENCE_V1"

// RailwayReferenceStatus is the initial scientific status of the railway
// reference geometry.
const RailwayReferenceStatus = "REFERENCE_NOT_ESTABLISHED"

// ComputeRailway computes railway S only from an explicit, validated reference.
// Missing reference fails closed. Bautzen and legacy references are refused.
func ComputeRailway(mask [][]int, intensity [][]float64, support [][]bool,
	reference *ReferenceGeometry, context ReferenceContext) (SResult, error) {
	if reference == nil {
		return SResult{
			Status: SNotAssessable, Reason: ReasonReferenceNotEstablished,
			ReferenceContractVersion: RailwayProfileID,
			NMasked:                  countQualified(mask),
		}, nil
	}
	switch reference.Category {
	case CategoryAssetSpecific, CategoryAcquisitionProjected:
		return ComputeS(SInput{QualifiedMask: mask, Intensity: intensity,
			Support: support, Reference: *reference, Expected: context})
	case CategoryBautzen:
		return SResult{Status: SNotAssessable, Reason: ReasonBautzenNotAllowed,
			ReferenceContractVersion: RailwayProfileID,
			NMasked:                  countQualified(mask)}, nil
	case CategoryLegacy:
		return SResult{Status: SNotAssessable, Reason: ReasonLegacyNotAllowed,
			ReferenceContractVersion: RailwayProfileID,
			NMasked:                  countQualified(mask)}, nil
	default:
		return SResult{Status: SNotAssessable, Reason: ReasonReferenceInvalid,
			ReferenceContractVersion: RailwayProfileID,
			NMasked:                  countQualified(mask)}, nil
	}
}

func countQualified(mask [][]int) int {
	count := 0
	for row := range mask {
		for _, value := range mask[row] {
			if value != 0 {
				count++
			}
		}
	}
	return count
}
