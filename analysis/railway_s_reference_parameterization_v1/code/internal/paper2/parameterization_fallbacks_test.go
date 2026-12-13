package paper2_test

import (
	"testing"

	"railwaysref/internal/paper2"
)

func TestParameterizationFallbacks(t *testing.T) {
	t.Run("S13", func(t *testing.T) {
		grid := flatGrid()
		grid[0][0] = 100.0
		railway, err := paper2.ComputeRailway(standardMask(), grid, allTrue(9, 9), nil,
			syntheticContext())
		if err != nil {
			t.Fatalf("railway: %v", err)
		}
		legacy, err := paper2.ComputeLegacy(standardMask(), grid, allTrue(9, 9))
		if err != nil {
			t.Fatalf("legacy: %v", err)
		}
		if railway.S != nil || railway.Reason != paper2.ReasonReferenceNotEstablished {
			t.Fatalf("railway fell back: %v", railway.S)
		}
		if legacy.S == nil || !legacy.Legacy || legacy.ReferenceCategory != paper2.CategoryLegacy {
			t.Fatalf("legacy path not explicit: %+v", legacy)
		}
	})

	t.Run("S14b", func(t *testing.T) {
		context := syntheticContext()
		reference := paper2.BautzenReference(9, 9, context)
		result, err := paper2.ComputeRailway(standardMask(), flatGrid(), allTrue(9, 9),
			&reference, context)
		if err != nil {
			t.Fatalf("railway: %v", err)
		}
		if result.Status != paper2.SNotAssessable ||
			result.Reason != paper2.ReasonBautzenNotAllowed || result.S != nil {
			t.Fatalf("railway accepted Bautzen reference: %+v", result)
		}
	})

	t.Run("S14", func(t *testing.T) {
		grid := flatGrid()
		for row := 3; row <= 5; row++ {
			for col := 0; col <= 8; col++ {
				grid[row][col] = 2.0
			}
		}
		railway, err := paper2.ComputeRailway(standardMask(), grid, allTrue(9, 9), nil,
			syntheticContext())
		if err != nil {
			t.Fatalf("railway: %v", err)
		}
		bautzen, err := paper2.ComputeBautzen(grid, nil, bautzenTestContext())
		if err != nil {
			t.Fatalf("bautzen: %v", err)
		}
		if railway.S != nil {
			t.Fatal("railway silently reused the Bautzen configuration")
		}
		if bautzen.Shift.Status != paper2.SDefined {
			t.Fatalf("bautzen status %s", bautzen.Shift.Status)
		}
	})
}
