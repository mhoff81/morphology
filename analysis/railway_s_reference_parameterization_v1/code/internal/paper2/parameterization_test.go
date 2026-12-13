package paper2_test

import (
	"math"
	"strings"
	"testing"

	"railwaysref/internal/paper2"
)

func syntheticContext() paper2.ReferenceContext {
	return paper2.ReferenceContext{
		AssetID:              "asset-synthetic",
		AssetGeometryVersion: "geom-synthetic-v1",
		AcquisitionID:        "acq-synthetic",
		AnnotationSHA256:     strings.Repeat("a", 64),
		MeasurementSupportID: "support-synthetic",
		CoordinateSystem:     "native-chip-row-col",
	}
}

func syntheticReference(region paper2.Region,
	context paper2.ReferenceContext) paper2.ReferenceGeometry {
	reference := paper2.ReferenceGeometry{
		ReferenceGeometryID:      "synthetic|rectangle",
		AssetID:                  context.AssetID,
		AssetGeometryVersion:     context.AssetGeometryVersion,
		AcquisitionID:            context.AcquisitionID,
		AnnotationSHA256:         context.AnnotationSHA256,
		MeasurementSupportID:     context.MeasurementSupportID,
		CoordinateSystem:         context.CoordinateSystem,
		Region:                   region,
		ReferenceRegionType:      "RECTANGLE",
		ReferenceGeometrySource:  "synthetic test fixture",
		ReferenceContractVersion: paper2.ReferenceContractVersion,
		Category:                 paper2.CategoryAssetSpecific,
		Scope:                    "TEST",
	}
	paper2.SealReference(&reference)
	return reference
}

func allTrue(rows, cols int) [][]bool {
	grid := make([][]bool, rows)
	for row := range grid {
		grid[row] = make([]bool, cols)
		for col := range grid[row] {
			grid[row][col] = true
		}
	}
	return grid
}

func maskCells(cells [][2]int) [][]int {
	return paper2.DenseMask(cells, 9, 9)
}

func standardMask() [][]int {
	return maskCells([][2]int{{4, 4}, {4, 5}})
}

func flatGrid() [][]float64 {
	grid := make([][]float64, 9)
	for row := range grid {
		grid[row] = make([]float64, 9)
		for col := range grid[row] {
			grid[row][col] = 1.0
		}
	}
	return grid
}

func TestParameterization(t *testing.T) {
	t.Run("S01", func(t *testing.T) {
		grid := flatGrid()
		for row := 3; row <= 5; row++ {
			for col := 0; col <= 8; col++ {
				grid[row][col] = 2.0
			}
		}
		result, err := paper2.ComputeBautzen(grid, nil, bautzenTestContext())
		if err != nil {
			t.Fatalf("bautzen: %v", err)
		}
		if result.Shift.Status != paper2.SDefined || result.S.ReferenceCategory != paper2.CategoryBautzen {
			t.Fatalf("status=%s category=%s", result.Shift.Status, result.S.ReferenceCategory)
		}
	})

	t.Run("S02", func(t *testing.T) {
		result, err := paper2.ComputeRailway(standardMask(), flatGrid(), allTrue(9, 9), nil, syntheticContext())
		if err != nil {
			t.Fatalf("railway: %v", err)
		}
		if result.Status != paper2.SNotAssessable ||
			result.Reason != paper2.ReasonReferenceNotEstablished || result.S != nil {
			t.Fatalf("status=%s reason=%s S=%v", result.Status, result.Reason, result.S)
		}
	})

	t.Run("S03", func(t *testing.T) {
		grid := flatGrid()
		grid[4][3] = 5.0
		reference := syntheticReference(paper2.Region{Row0: 3, Row1: 5, Col0: 3, Col1: 5},
			syntheticContext())
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
			Intensity: grid, Support: allTrue(9, 9), Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		if result.Status != paper2.SDefined || result.S == nil ||
			math.Abs(*result.S-1.5) > 1e-12 {
			t.Fatalf("status=%s S=%v", result.Status, result.S)
		}
	})

	t.Run("S04", func(t *testing.T) {
		grid := flatGrid()
		grid[2][2] = 9.0
		reference := syntheticReference(paper2.Region{Row0: 2, Row1: 2, Col0: 2, Col1: 2},
			syntheticContext())
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
			Intensity: grid, Support: allTrue(9, 9), Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		want := math.Hypot(2.0, 2.5)
		if result.Status != paper2.SDefined || result.S == nil ||
			math.Abs(*result.S-want) > 1e-12 {
			t.Fatalf("status=%s S=%v want %v", result.Status, result.S, want)
		}
	})

	t.Run("S05", func(t *testing.T) {
		support := allTrue(9, 9)
		support[0][0] = false
		reference := syntheticReference(paper2.Region{Row0: 0, Row1: 0, Col0: 0, Col1: 0},
			syntheticContext())
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
			Intensity: flatGrid(), Support: support, Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		if result.Status != paper2.SNotAssessable ||
			result.Reason != paper2.ReasonReferenceOutsideSupport {
			t.Fatalf("status=%s reason=%s", result.Status, result.Reason)
		}
	})

	t.Run("S05b", func(t *testing.T) {
		reference := syntheticReference(paper2.Region{Row0: 3, Row1: 5, Col0: 3, Col1: 5},
			syntheticContext())
		reference.ReferenceGeometrySHA256 = strings.Repeat("0", 64)
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
			Intensity: flatGrid(), Support: allTrue(9, 9), Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		if result.Status != paper2.SNotAssessable ||
			result.Reason != paper2.ReasonReferenceHashMismatch {
			t.Fatalf("status=%s reason=%s", result.Status, result.Reason)
		}
	})

	for _, tc := range []struct {
		name   string
		mutate func(*paper2.ReferenceContext)
		reason string
	}{
		{"S06", func(c *paper2.ReferenceContext) { c.AnnotationSHA256 = strings.Repeat("b", 64) },
			paper2.ReasonAnnotationMismatch},
		{"S07", func(c *paper2.ReferenceContext) { c.MeasurementSupportID = "other" },
			paper2.ReasonMeasurementSupportMismatch},
		{"S08", func(c *paper2.ReferenceContext) { c.AssetID = "other" },
			paper2.ReasonAssetMismatch},
	} {
		tc := tc
		t.Run(tc.name, func(t *testing.T) {
			context := syntheticContext()
			reference := syntheticReference(paper2.Region{Row0: 3, Row1: 5, Col0: 3, Col1: 5},
				context)
			tc.mutate(&context)
			result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
				Intensity: flatGrid(), Support: allTrue(9, 9), Reference: reference,
				Expected: context})
			if err != nil {
				t.Fatalf("compute: %v", err)
			}
			if result.Status != paper2.SNotAssessable || result.Reason != tc.reason {
				t.Fatalf("status=%s reason=%s want %s", result.Status, result.Reason, tc.reason)
			}
		})
	}

	t.Run("S09", func(t *testing.T) {
		reference := syntheticReference(paper2.Region{Row0: 5, Row1: 4, Col0: 3, Col1: 3},
			syntheticContext())
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: standardMask(),
			Intensity: flatGrid(), Support: allTrue(9, 9), Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		if result.Status != paper2.SNotAssessable ||
			result.Reason != paper2.ReasonEmptyReferenceRegion {
			t.Fatalf("status=%s reason=%s", result.Status, result.Reason)
		}
	})

	t.Run("S10", func(t *testing.T) {
		empty := paper2.DenseMask(nil, 9, 9)
		reference := syntheticReference(paper2.Region{Row0: 3, Row1: 5, Col0: 3, Col1: 5},
			syntheticContext())
		result, err := paper2.ComputeS(paper2.SInput{QualifiedMask: empty,
			Intensity: flatGrid(), Support: allTrue(9, 9), Reference: reference,
			Expected: syntheticContext()})
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		if result.Status != paper2.SNoQualifiedEcho || result.S != nil || result.Peak == nil {
			t.Fatalf("status=%s S=%v peak=%v", result.Status, result.S, result.Peak)
		}
	})

	t.Run("S11", func(t *testing.T) {
		reference := syntheticReference(paper2.Region{Row0: 3, Row1: 5, Col0: 3, Col1: 5},
			syntheticContext())
		input := paper2.SInput{QualifiedMask: standardMask(), Intensity: flatGrid(),
			Support: allTrue(9, 9), Reference: reference, Expected: syntheticContext()}
		first, err := paper2.ComputeS(input)
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		second, err := paper2.ComputeS(input)
		if err != nil {
			t.Fatalf("compute: %v", err)
		}
		want := [2]int{3, 3}
		if first.Peak == nil || *first.Peak != want ||
			second.Peak == nil || *second.Peak != want {
			t.Fatalf("peak=%v/%v want %v", first.Peak, second.Peak, want)
		}
		if first.S == nil || second.S == nil || *first.S != *second.S {
			t.Fatalf("tie result not deterministic")
		}
	})
}
