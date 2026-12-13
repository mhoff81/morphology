package paper2

import (
	"fmt"
	"math"
)

// ComputeS is the general S operator: centroid of the authoritative qualified
// echo mask to a reference peak selected inside a validated explicit reference
// region. It contains no asset-specific constants and performs no fallback.
func ComputeS(input SInput) (SResult, error) {
	rows := len(input.Intensity)
	if rows == 0 {
		return SResult{}, fmt.Errorf("intensity grid is empty")
	}
	cols := len(input.Intensity[0])
	for row := range input.Intensity {
		if len(input.Intensity[row]) != cols {
			return SResult{}, fmt.Errorf("intensity row %d has %d cols, expected %d",
				row, len(input.Intensity[row]), cols)
		}
	}
	if input.Support != nil {
		if len(input.Support) != rows {
			return SResult{}, fmt.Errorf("support has %d rows, expected %d", len(input.Support), rows)
		}
		for row := range input.Support {
			if len(input.Support[row]) != cols {
				return SResult{}, fmt.Errorf("support row %d has %d cols, expected %d",
					row, len(input.Support[row]), cols)
			}
		}
	}
	if len(input.QualifiedMask) != rows {
		return SResult{}, fmt.Errorf("qualified mask has %d rows, expected %d",
			len(input.QualifiedMask), rows)
	}
	result := SResult{
		ReferenceGeometryID:      input.Reference.ReferenceGeometryID,
		ReferenceGeometrySHA256:  input.Reference.ReferenceGeometrySHA256,
		ReferenceContractVersion: input.Reference.ReferenceContractVersion,
		ReferenceCategory:        input.Reference.Category,
	}
	for row := 0; row < rows; row++ {
		if len(input.QualifiedMask[row]) != cols {
			return SResult{}, fmt.Errorf("qualified mask row %d has %d cols, expected %d",
				row, len(input.QualifiedMask[row]), cols)
		}
		for col := 0; col < cols; col++ {
			if input.QualifiedMask[row][col] != 0 {
				result.NMasked++
			}
		}
	}
	validation := ValidateReference(input.Reference, input.Expected, input.Support)
	if !validation.OK {
		result.Status = SNotAssessable
		result.Reason = validation.Reason
		return result, nil
	}
	peak, found := selectReferencePeak(input)
	if !found {
		result.Status = SNotAssessable
		result.Reason = ReasonNoPeakCandidate
		return result, nil
	}
	result.Peak = &peak
	if result.NMasked == 0 {
		result.Status = SNoQualifiedEcho
		result.Reason = ReasonNoQualifiedEcho
		return result, nil
	}
	sumRow, sumCol := 0.0, 0.0
	for row := 0; row < rows; row++ {
		for col := 0; col < cols; col++ {
			if input.QualifiedMask[row][col] != 0 {
				sumRow += float64(row)
				sumCol += float64(col)
			}
		}
	}
	centroid := [2]float64{sumRow / float64(result.NMasked), sumCol / float64(result.NMasked)}
	shift := math.Hypot(centroid[0]-float64(peak[0]), centroid[1]-float64(peak[1]))
	result.Centroid = &centroid
	result.S = &shift
	result.Status = SDefined
	result.Reason = SDefined
	return result, nil
}

func selectReferencePeak(input SInput) ([2]int, bool) {
	best := [2]int{0, 0}
	bestValue := math.Inf(-1)
	found := false
	for row := input.Reference.Region.Row0; row <= input.Reference.Region.Row1; row++ {
		for col := input.Reference.Region.Col0; col <= input.Reference.Region.Col1; col++ {
			if input.Support != nil && !input.Support[row][col] {
				continue
			}
			value := input.Intensity[row][col]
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
	return best, found
}
