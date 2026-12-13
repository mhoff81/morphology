package paper2_test

import (
	"encoding/json"
	"math"
	"strconv"
	"testing"

	"railwayocv/internal/paper2"
)

func materializeIntensity(fixture sFixture) ([][]float64, error) {
	grid := make([][]float64, len(fixture.Input.Intensity))
	for r, row := range fixture.Input.Intensity {
		grid[r] = append([]float64(nil), row...)
	}
	for _, cell := range fixture.Input.Nonfinite {
		var row, col int
		var token string
		if err := json.Unmarshal(cell[0], &row); err != nil {
			return nil, err
		}
		if err := json.Unmarshal(cell[1], &col); err != nil {
			return nil, err
		}
		if err := json.Unmarshal(cell[2], &token); err != nil {
			return nil, err
		}
		value, err := strconv.ParseFloat(token, 64)
		if err != nil {
			return nil, err
		}
		grid[row][col] = value
	}
	return grid, nil
}

func closePtr(a, b *float64) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	return math.Abs(*a-*b) <= tolerance
}

func formatPtr(value *float64) any {
	if value == nil {
		return nil
	}
	return *value
}

func compareFrequency(t *testing.T, actual, want [][]float64) {
	t.Helper()
	if want == nil {
		return
	}
	if len(actual) != len(want) {
		t.Fatalf("frequency rows %d want %d", len(actual), len(want))
	}
	for r := range want {
		if len(actual[r]) != len(want[r]) {
			t.Fatalf("frequency row %d cols %d want %d", r, len(actual[r]), len(want[r]))
		}
		for c := range want[r] {
			if math.Abs(actual[r][c]-want[r][c]) > tolerance {
				t.Fatalf("frequency[%d][%d]=%v want %v", r, c, actual[r][c], want[r][c])
			}
		}
	}
}

func compareCentroid(t *testing.T, actual, want *[2]float64) {
	t.Helper()
	if want == nil {
		return
	}
	if actual == nil {
		t.Fatalf("centroid nil want %v", *want)
	}
	for i := range want {
		if math.Abs(actual[i]-want[i]) > tolerance {
			t.Fatalf("centroid[%d]=%v want %v", i, actual[i], want[i])
		}
	}
}

func compareFloat(t *testing.T, actual, want *float64, name string) {
	t.Helper()
	if want == nil {
		return
	}
	if actual == nil {
		t.Fatalf("%s nil want %v", name, *want)
	}
	if math.Abs(*actual-*want) > tolerance {
		t.Fatalf("%s=%v want %v", name, *actual, *want)
	}
}

func equalInt2(actual *[2]int, want *[2]int) bool {
	if actual == nil || want == nil {
		return actual == nil && want == nil
	}
	return *actual == *want
}

func equalBand(actual *paper2.Band, want *[4]int) bool {
	if actual == nil || want == nil {
		return actual == nil && want == nil
	}
	return [4]int(*actual) == *want
}
