package paper2

import (
	"fmt"
	"math"
	"sort"
)

// Bautzen published configuration. These constants are explicitly Bautzen
// profile parameters, not generic S defaults.
const (
	BautzenProfileID  = "BAUTZEN_OPENBRIDGELAB_S_V1"
	BautzenSourceSHA  = "9c63b5e89e1f51255c66f8e950bdb506da05f8be90de8cce292028a34ab796a7"
	AnchorHalf        = 4
	ColHalf           = 4
	BandHalf          = 1
	KLocal            = 1.5
	ContrastDetect    = 1.5
	MinNMasked        = 2
	ReferenceFallback = 1.0
)

// Band is the Bautzen fixed 3 x 9 deck band as R0,R1,C0,C1 inclusive bounds.
type Band [4]int

// ShiftResult preserves the published Bautzen S output fields.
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

// BautzenResult bundles the published fields, the generic S outcome and the
// dense qualified echo mask.
type BautzenResult struct {
	Shift ShiftResult
	S     SResult
	Mask  [][]int
}

// BautzenReference builds the explicit published 3x9 reference geometry for an
// acquisition context. It is never selected implicitly.
func BautzenReference(rows, cols int, context ReferenceContext) ReferenceGeometry {
	anchorRow, anchorCol := rows/2, cols/2
	reference := ReferenceGeometry{
		ReferenceGeometryID:  BautzenProfileID + "|3x9-deck-band",
		AssetID:              context.AssetID,
		AssetGeometryVersion: context.AssetGeometryVersion,
		AcquisitionID:        context.AcquisitionID,
		AnnotationSHA256:     context.AnnotationSHA256,
		MeasurementSupportID: context.MeasurementSupportID,
		CoordinateSystem:     context.CoordinateSystem,
		Region: Region{Row0: anchorRow - BandHalf, Row1: anchorRow + BandHalf,
			Col0: anchorCol - ColHalf, Col1: anchorCol + ColHalf},
		ReferenceRegionType:      "DECK_BAND_3X9",
		ReferenceGeometrySource:  "Paper-2 published code archive code/bautzen/bautzen_ocv_masks.py sha256 " + BautzenSourceSHA,
		ReferenceContractVersion: ReferenceContractVersion,
		Category:                 CategoryBautzen,
		Scope:                    "PROFILE",
		ReferenceAnchor:          "rows//2,cols//2",
		SourceDocument:           "bautzen_ocv_masks.py module docstring and constants",
	}
	SealReference(&reference)
	return reference
}

// ComputeBautzen reproduces the published Bautzen operator exactly. The 3x9
// band, anchor, thresholds and background reference live only in this profile.
func ComputeBautzen(intensity [][]float64, valid [][]bool,
	context ReferenceContext) (BautzenResult, error) {
	rows := len(intensity)
	if rows < 2 {
		return BautzenResult{}, fmt.Errorf("intensity grid must have at least 2 rows")
	}
	cols := len(intensity[0])
	if cols < 2 {
		return BautzenResult{}, fmt.Errorf("intensity grid must have at least 2 columns")
	}
	for row := range intensity {
		if len(intensity[row]) != cols {
			return BautzenResult{}, fmt.Errorf("intensity row %d has %d cols, expected %d",
				row, len(intensity[row]), cols)
		}
	}
	if valid != nil {
		if len(valid) != rows {
			return BautzenResult{}, fmt.Errorf("valid grid has %d rows, expected %d", len(valid), rows)
		}
		for row := range valid {
			if len(valid[row]) != cols {
				return BautzenResult{}, fmt.Errorf("valid row %d has %d cols, expected %d",
					row, len(valid[row]), cols)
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
		return BautzenResult{Shift: ShiftResult{Status: SMissingBandSupport,
			Reason: SMissingBandSupport, Band: &band}}, nil
	}
	if !supportValid(valid, roi) {
		return BautzenResult{Shift: ShiftResult{Status: SInvalidMeasurementSupport,
			Reason: SInvalidMeasurementSupport, Band: &band}}, nil
	}
	if !inputFinite(intensity, roi) {
		return BautzenResult{Shift: ShiftResult{Status: SInvalidInput,
			Reason: SInvalidInput, Band: &band}}, nil
	}
	referenceValues := make([]float64, 0, 54)
	bandValues := make([]float64, 0, 27)
	for row := roi[0]; row <= roi[1]; row++ {
		for col := roi[2]; col <= roi[3]; col++ {
			if inside(row, col, band) {
				bandValues = append(bandValues, intensity[row][col])
			} else {
				referenceValues = append(referenceValues, intensity[row][col])
			}
		}
	}
	localReference := median(referenceValues)
	if localReference == 0 {
		localReference = ReferenceFallback
	}
	threshold := KLocal * localReference
	bandMedian := median(bandValues)
	contrast := bandMedian / localReference
	maskCells := make([][2]int, 0, len(bandValues))
	for row := band[0]; row <= band[1]; row++ {
		for col := band[2]; col <= band[3]; col++ {
			if intensity[row][col] >= threshold {
				maskCells = append(maskCells, [2]int{row, col})
			}
		}
	}
	hasMask := len(maskCells) >= MinNMasked && contrast >= ContrastDetect
	dense := DenseMask(maskCells, rows, cols)
	reference := BautzenReference(rows, cols, context)
	generic, err := ComputeS(SInput{
		QualifiedMask: dense, Intensity: intensity, Support: valid,
		Reference: reference, Expected: context,
	})
	if err != nil {
		return BautzenResult{}, err
	}
	peak := generic.Peak
	if peak == nil {
		fallbackRow, fallbackCol := bandPeak(intensity, band)
		fallback := [2]int{fallbackRow, fallbackCol}
		peak = &fallback
	}
	shift := ShiftResult{
		Status: generic.Status, S: generic.S, Band: &band, BandPeak: peak,
		Centroid: generic.Centroid, Reference: &localReference,
		BandContrast: &contrast, HasMask: hasMask, NMasked: len(maskCells),
		MaskCells: maskCells, Reason: generic.Reason,
	}
	return BautzenResult{Shift: shift, S: generic, Mask: dense}, nil
}

// DenseMask renders native cells as a dense binary grid.
func DenseMask(cells [][2]int, rows, cols int) [][]int {
	mask := make([][]int, rows)
	for row := range mask {
		mask[row] = make([]int, cols)
	}
	for _, cell := range cells {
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
	for row := roi[0]; row <= roi[1]; row++ {
		for col := roi[2]; col <= roi[3]; col++ {
			if !valid[row][col] {
				return false
			}
		}
	}
	return true
}

func inputFinite(intensity [][]float64, roi [4]int) bool {
	for row := roi[0]; row <= roi[1]; row++ {
		for col := roi[2]; col <= roi[3]; col++ {
			value := intensity[row][col]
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
	for row := band[0]; row <= band[1]; row++ {
		for col := band[2]; col <= band[3]; col++ {
			if intensity[row][col] > best {
				best = intensity[row][col]
				bestRow, bestCol = row, col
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
