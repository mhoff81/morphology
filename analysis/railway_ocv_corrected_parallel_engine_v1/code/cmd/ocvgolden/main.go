// Command ocvgolden executes the corrected Paper-2 P and S entrypoints against
// the authoritative golden fixtures and emits a machine-readable parity report.
package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math"
	"os"
	"strconv"

	"railwayocv/internal/paper2"
)

const tolerance = 1e-12

type pExpected struct {
	Status    string              `json:"status"`
	P         map[string]*float64 `json:"P"`
	NUsed     *int                `json:"n_used"`
	Frequency [][]float64         `json:"frequency"`
}

type pFixture struct {
	FixtureID       string `json:"fixture_id"`
	Input           struct {
		Observations []paper2.Observation `json:"observations"`
	} `json:"input"`
	ExpectedResult  pExpected `json:"expected_result"`
	ReferenceResult pExpected `json:"reference_result"`
}

type sExpected struct {
	Status       string      `json:"status"`
	S            *float64    `json:"S"`
	Band         *[4]int     `json:"band"`
	BandPeak     *[2]int     `json:"band_peak"`
	Centroid     *[2]float64 `json:"centroid"`
	Reference    *float64    `json:"reference"`
	BandContrast *float64    `json:"band_contrast"`
	HasMask      bool        `json:"has_mask"`
}

type sFixture struct {
	FixtureID string `json:"fixture_id"`
	Input     struct {
		Intensity [][]float64       `json:"intensity"`
		Valid     [][]bool          `json:"valid"`
		Nonfinite [][]json.RawMessage `json:"nonfinite_cells"`
	} `json:"input"`
	ExpectedResult  sExpected `json:"expected_result"`
	ReferenceResult sExpected `json:"reference_result"`
}

func main() {
	pPath := flag.String("p", "", "golden P fixture path")
	sPath := flag.String("s", "", "golden S fixture path")
	flag.Parse()
	report, err := build(*pPath, *sPath)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(report); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}

func build(pPath, sPath string) (map[string]any, error) {
	var pFile struct {
		Fixtures []pFixture `json:"fixtures"`
	}
	var sFile struct {
		Fixtures []sFixture `json:"fixtures"`
	}
	pHash, err := load(pPath, &pFile)
	if err != nil {
		return nil, err
	}
	sHash, err := load(sPath, &sFile)
	if err != nil {
		return nil, err
	}
	pRows := make([]map[string]any, 0, len(pFile.Fixtures))
	allP := true
	for _, fixture := range pFile.Fixtures {
		row := runP(fixture)
		if !row["match"].(bool) {
			allP = false
		}
		pRows = append(pRows, row)
	}
	sRows := make([]map[string]any, 0, len(sFile.Fixtures))
	allS := true
	for _, fixture := range sFile.Fixtures {
		row := runS(fixture)
		if !row["match"].(bool) {
			allS = false
		}
		sRows = append(sRows, row)
	}
	return map[string]any{
		"schema": "railway-ocv-golden-parity/1",
		"p": map[string]any{
			"fixture_file_sha256": pHash, "fixtures": pRows,
			"count": len(pRows), "all_match": allP,
		},
		"s": map[string]any{
			"fixture_file_sha256": sHash, "fixtures": sRows,
			"count": len(sRows), "all_match": allS,
		},
		"tolerance": tolerance,
		"all_match": allP && allS,
	}, nil
}

func load(path string, target any) (string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "", fmt.Errorf("read %s: %w", path, err)
	}
	digest := sha256.Sum256(data)
	if err := json.Unmarshal(data, target); err != nil {
		return "", fmt.Errorf("decode %s: %w", path, err)
	}
	return hex.EncodeToString(digest[:]), nil
}

func runP(fixture pFixture) map[string]any {
	result, err := paper2.ComputePersistence(fixture.Input.Observations)
	row := map[string]any{
		"fixture_id":       fixture.FixtureID,
		"expected_status":  fixture.ExpectedResult.Status,
		"reference_status": fixture.ReferenceResult.Status,
		"tolerance":        tolerance,
	}
	if fixture.ExpectedResult.Status == "REJECTED" {
		match := errors.Is(err, paper2.ErrDuplicateAcquisition) &&
			fixture.ReferenceResult.Status == "REJECTED"
		row["actual_status"] = "REJECTED"
		row["match"] = match
		return row
	}
	if err != nil {
		row["actual_status"] = "ERROR"
		row["error"] = err.Error()
		row["match"] = false
		return row
	}
	match := result.Status == fixture.ExpectedResult.Status &&
		result.Status == fixture.ReferenceResult.Status
	if fixture.ExpectedResult.NUsed != nil && result.NUsed != *fixture.ExpectedResult.NUsed {
		match = false
	}
	match = match && frequencyMatch(result.Frequency, fixture.ExpectedResult.Frequency)
	actual := result.PMap()
	for key, want := range fixture.ExpectedResult.P {
		if !closePtr(actual[key], want) {
			match = false
		}
	}
	row["actual_status"] = result.Status
	row["n_used"] = result.NUsed
	row["P"] = actual
	row["match"] = match
	return row
}

func runS(fixture sFixture) map[string]any {
	intensity, err := materialize(fixture)
	if err != nil {
		return map[string]any{"fixture_id": fixture.FixtureID, "match": false, "error": err.Error()}
	}
	result, err := paper2.Shift(intensity, fixture.Input.Valid)
	if err != nil {
		return map[string]any{"fixture_id": fixture.FixtureID, "match": false, "error": err.Error()}
	}
	want, ref := fixture.ExpectedResult, fixture.ReferenceResult
	match := result.Status == want.Status && result.Status == ref.Status
	match = match && closePtr(result.S, want.S) && closePtr(result.S, ref.S)
	match = match && result.HasMask == want.HasMask
	match = match && equalInt2(result.BandPeak, want.BandPeak) && equalInt2(result.BandPeak, ref.BandPeak)
	match = match && centroidMatch(result.Centroid, want.Centroid)
	match = match && centroidMatch(result.Centroid, ref.Centroid)
	match = match && floatMatch(result.Reference, want.Reference)
	match = match && floatMatch(result.Reference, ref.Reference)
	match = match && floatMatch(result.BandContrast, want.BandContrast)
	match = match && floatMatch(result.BandContrast, ref.BandContrast)
	if ref.Band != nil && !equalBand(result.Band, ref.Band) {
		match = false
	}
	return map[string]any{
		"fixture_id": fixture.FixtureID, "expected_status": want.Status,
		"reference_status": ref.Status, "actual_status": result.Status,
		"S": result.S, "has_mask": result.HasMask, "band_peak": result.BandPeak,
		"centroid": result.Centroid, "reference": result.Reference,
		"band_contrast": result.BandContrast, "band": result.Band,
		"tolerance": tolerance, "match": match,
	}
}

func materialize(fixture sFixture) ([][]float64, error) {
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

func floatMatch(actual, want *float64) bool {
	if want == nil {
		return true
	}
	return closePtr(actual, want)
}

func centroidMatch(actual, want *[2]float64) bool {
	if want == nil {
		return true
	}
	if actual == nil {
		return false
	}
	return math.Abs(actual[0]-want[0]) <= tolerance && math.Abs(actual[1]-want[1]) <= tolerance
}

func equalInt2(actual, want *[2]int) bool {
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

func frequencyMatch(actual, want [][]float64) bool {
	if want == nil {
		return true
	}
	if len(actual) != len(want) {
		return false
	}
	for r := range want {
		if len(actual[r]) != len(want[r]) {
			return false
		}
		for c := range want[r] {
			if math.Abs(actual[r][c]-want[r][c]) > tolerance {
				return false
			}
		}
	}
	return true
}
