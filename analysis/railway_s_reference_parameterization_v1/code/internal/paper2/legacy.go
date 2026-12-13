package paper2

import "math"

// Legacy historical profile. It is exposed only through an explicit
// compatibility path and never selected silently by corrected S.
const (
	LegacyProfileID           = "PEAK_MEDIAN_NUMPY_V1/1"
	LegacyReferenceConvention = "GLOBAL_WINDOW_PEAK"
	LegacyReferenceGeometryID = "PEAK_MEDIAN_NUMPY_V1|GLOBAL_WINDOW_PEAK"
)

// ComputeLegacy reproduces the historical global-window-peak S for reading and
// compatibility. It does not rewrite historical values and is not a corrected
// Paper-2 reference.
func ComputeLegacy(mask [][]int, intensity [][]float64, support [][]bool) (SResult, error) {
	rows := len(intensity)
	if rows == 0 {
		return SResult{}, nil
	}
	cols := len(intensity[0])
	result := SResult{
		ReferenceGeometryID:      LegacyReferenceGeometryID,
		ReferenceContractVersion: LegacyProfileID,
		ReferenceCategory:        CategoryLegacy,
		NMasked:                  countQualified(mask),
		Legacy:                   true,
	}
	best := [2]int{0, 0}
	bestValue := math.Inf(-1)
	found := false
	for row := 0; row < rows && row < len(mask); row++ {
		if len(mask[row]) != cols {
			continue
		}
		for col := 0; col < cols; col++ {
			if support != nil && (row >= len(support) || col >= len(support[row]) || !support[row][col]) {
				continue
			}
			value := intensity[row][col]
			if math.IsNaN(value) || math.IsInf(value, 0) {
				continue
			}
			if !found || value > bestValue {
				bestValue = value
				best = [2]int{row, col}
				found = true
			}
		}
	}
	if !found {
		result.Status = SNotAssessable
		result.Reason = ReasonNoPeakCandidate
		return result, nil
	}
	result.Peak = &best
	if result.NMasked == 0 {
		result.Status = SNoQualifiedEcho
		result.Reason = ReasonNoQualifiedEcho
		return result, nil
	}
	sumRow, sumCol := 0.0, 0.0
	for row := 0; row < rows; row++ {
		for col := 0; col < cols && col < len(mask[row]); col++ {
			if mask[row][col] != 0 {
				sumRow += float64(row)
				sumCol += float64(col)
			}
		}
	}
	centroid := [2]float64{sumRow / float64(result.NMasked), sumCol / float64(result.NMasked)}
	shift := math.Hypot(centroid[0]-float64(best[0]), centroid[1]-float64(best[1]))
	result.Centroid = &centroid
	result.S = &shift
	result.Status = SDefined
	result.Reason = SDefined
	return result, nil
}
