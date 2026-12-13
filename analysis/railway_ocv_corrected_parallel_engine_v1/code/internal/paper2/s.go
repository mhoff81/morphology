package paper2

import (
	"fmt"
	"math"
	"sort"
)

// Fixed Paper-2 S geometry and echo constants. These are contract constants,
// not tunable parameters.
const (
	AnchorHalf        = 4
	ColHalf           = 4
	BandHalf          = 1
	KLocal            = 1.5
	ContrastDetect    = 1.5
	MinNMasked        = 2
	ReferenceFallback = 1.0
	SOperatorVersion  = "PAPER2_S_V1"
)

// S result statuses.
const (
	SDefined                   = "DEFINED"
	SNoQualifiedEcho           = "NO_QUALIFIED_ECHO"
	SMissingBandSupport        = "MISSING_BAND_SUPPORT"
	SInvalidMeasurementSupport = "INVALID_MEASUREMENT_SUPPORT"
	SInvalidInput              = "INVALID_INPUT"
)

// Band is the fixed 3 x 9 deck band as R0,R1,C0,C1 inclusive bounds.
type Band [4]int

// ShiftResult is the complete Paper-2 S outcome for one chip.
type ShiftResult struct {
	Status       string      `json:"status"`
	S            *float64    `json:"S"`
	Band         *Band       `json:"band"`
	BandPeak     *[2]int     `json:"band_peak"`
	Centroid     *[2]float64 `json:"centroid"`
	Reference    *float64    `json:"reference"`
	BandContrast *float64    `json:"band_contrast"`
	HasMask      bool        `json:"has_mask"`
	NMasked      int         `json:"n_masked"`
	MaskCells    [][2]int    `json:"mask_cells,omitempty"`
	Reason       string      `json:"reason"`
}

// Shift applies the Paper-2 S operator. The peak is the brightest pixel inside
// the fixed 3 x 9 deck band only, never the global window peak. The centroid is
// the mean of the qualified echo-mask cells.
func Shift(intensity [][]float64, valid [][]bool) (ShiftResult, error) {
	rows := len(intensity)
	if rows < 2 {
		return ShiftResult{}, fmt.Errorf("intensity grid must have at least 2 rows")
	}
	cols := len(intensity[0])
	if cols < 2 {
		return ShiftResult{}, fmt.Errorf("intensity grid must have at least 2 columns")
	}
	for r, row := range intensity {
		if len(row) != cols {
			return ShiftResult{}, fmt.Errorf("intensity row %d has %d cols, expected %d", r, len(row), cols)
		}
	}
	if valid != nil {
		if len(valid) != rows {
			return ShiftResult{}, fmt.Errorf("valid grid has %d rows, expected %d", len(valid), rows)
		}
		for r, row := range valid {
			if len(row) != cols {
				return ShiftResult{}, fmt.Errorf("valid row %d has %d cols, expected %d", r, len(row), cols)
			}
		}
	}

	anchorRow, anchorCol := rows/2, cols/2
	band := Band{anchorRow - BandHalf, anchorRow + BandHalf,
		anchorCol - ColHalf, anchorCol + ColHalf}
	roi := [4]int{anchorRow - AnchorHalf, anchorRow + AnchorHalf,
		anchorCol - ColHalf, anchorCol + ColHalf}

	if roi[0] < 0 || roi[1] >= rows || roi[2] < 0 || roi[3] >= cols ||
		band[0] < 0 || band[1] >= rows || band[2] < 0 || band[3] >= cols {
		return ShiftResult{Status: SMissingBandSupport, Reason: SMissingBandSupport, Band: &band}, nil
	}
	if !supportValid(valid, roi) {
		return ShiftResult{Status: SInvalidMeasurementSupport,
			Reason: SInvalidMeasurementSupport, Band: &band}, nil
	}
	if !inputFinite(intensity, roi) {
		return ShiftResult{Status: SInvalidInput, Reason: SInvalidInput, Band: &band}, nil
	}

	referenceValues := make([]float64, 0, 54)
	bandValues := make([]float64, 0, 27)
	for r := roi[0]; r <= roi[1]; r++ {
		for c := roi[2]; c <= roi[3]; c++ {
			if inside(r, c, band) {
				bandValues = append(bandValues, intensity[r][c])
			} else {
				referenceValues = append(referenceValues, intensity[r][c])
			}
		}
	}
	reference := median(referenceValues)
	if reference == 0 {
		reference = ReferenceFallback
	}
	threshold := KLocal * reference
	bandMedian := median(bandValues)
	contrast := bandMedian / reference

	maskCells := make([][2]int, 0, len(bandValues))
	for r := band[0]; r <= band[1]; r++ {
		for c := band[2]; c <= band[3]; c++ {
			if intensity[r][c] >= threshold {
				maskCells = append(maskCells, [2]int{r, c})
			}
		}
	}
	hasMask := len(maskCells) >= MinNMasked && contrast >= ContrastDetect
	peakRow, peakCol := bandPeak(intensity, band)
	peak := [2]int{peakRow, peakCol}

	if len(maskCells) == 0 {
		return ShiftResult{
			Status: SNoQualifiedEcho, Reason: SNoQualifiedEcho,
			Band: &band, BandPeak: &peak, Reference: &reference,
			BandContrast: &contrast, HasMask: false, NMasked: 0,
		}, nil
	}
	sumRow, sumCol := 0.0, 0.0
	for _, cell := range maskCells {
		sumRow += float64(cell[0])
		sumCol += float64(cell[1])
	}
	n := float64(len(maskCells))
	centroid := [2]float64{sumRow / n, sumCol / n}
	shift := math.Hypot(centroid[0]-float64(peakRow), centroid[1]-float64(peakCol))
	return ShiftResult{
		Status: SDefined, S: &shift, Band: &band, BandPeak: &peak,
		Centroid: &centroid, Reference: &reference, BandContrast: &contrast,
		HasMask: hasMask, NMasked: len(maskCells), MaskCells: maskCells,
		Reason: SDefined,
	}, nil
}

// QualifiedMask renders the qualified echo-mask cells as a dense binary grid.
func QualifiedMask(result ShiftResult, rows, cols int) [][]int {
	mask := make([][]int, rows)
	for r := range mask {
		mask[r] = make([]int, cols)
	}
	for _, cell := range result.MaskCells {
		if cell[0] >= 0 && cell[0] < rows && cell[1] >= 0 && cell[1] < cols {
			mask[cell[0]][cell[1]] = 1
		}
	}
	return mask
}

func inside(row, col int, band Band) bool {
	return row >= band[0] && row <= band[1] && col >= band[2] && col <= band[3]
}

func supportValid(valid [][]bool, roi [4]int) bool {
	if valid == nil {
		return true
	}
	for r := roi[0]; r <= roi[1]; r++ {
		for c := roi[2]; c <= roi[3]; c++ {
			if !valid[r][c] {
				return false
			}
		}
	}
	return true
}

func inputFinite(intensity [][]float64, roi [4]int) bool {
	for r := roi[0]; r <= roi[1]; r++ {
		for c := roi[2]; c <= roi[3]; c++ {
			value := intensity[r][c]
			if math.IsNaN(value) || math.IsInf(value, 0) || value < 0 {
				return false
			}
		}
	}
	return true
}

func bandPeak(intensity [][]float64, band Band) (int, int) {
	bestRow, bestCol := band[0], band[2]
	best := math.Inf(-1)
	for r := band[0]; r <= band[1]; r++ {
		for c := band[2]; c <= band[3]; c++ {
			if intensity[r][c] > best {
				best = intensity[r][c]
				bestRow, bestCol = r, c
			}
		}
	}
	return bestRow, bestCol
}

func median(values []float64) float64 {
	sorted := append([]float64(nil), values...)
	sort.Float64s(sorted)
	n := len(sorted)
	if n == 0 {
		return 0
	}
	if n%2 == 1 {
		return sorted[n/2]
	}
	return (sorted[n/2-1] + sorted[n/2]) / 2.0
}
