package paper2_test

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"railwaysref/internal/paper2"
)

const (
	goldenPDir  = "../../../tests/golden"
	goldenPFile = "golden_p_reference.json"
	goldenSFile = "golden_s_reference.json"
	goldenPSHA  = "6b8017093d87d44223c40c8f306aad8405d31e211600c0011acc1936568fbe62"
	goldenSSHA  = "09f6f2dd264d3cf145cc537b71ffc0273516e17f38f64089516b4135c74ef5f8"
	tolerance   = 1e-12
)

type pExpected struct {
	Status    string              `json:"status"`
	P         map[string]*float64 `json:"P"`
	NUsed     *int                `json:"n_used"`
	Frequency [][]float64         `json:"frequency"`
}

type pFixture struct {
	FixtureID string `json:"fixture_id"`
	Input     struct {
		Observations []paper2.Observation `json:"observations"`
	} `json:"input"`
	ExpectedResult  pExpected `json:"expected_result"`
	ReferenceResult pExpected `json:"reference_result"`
}

type pFile struct {
	Fixtures []pFixture `json:"fixtures"`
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
		Intensity [][]float64         `json:"intensity"`
		Valid     [][]bool            `json:"valid"`
		Nonfinite [][]json.RawMessage `json:"nonfinite_cells"`
	} `json:"input"`
	ExpectedResult  sExpected `json:"expected_result"`
	ReferenceResult sExpected `json:"reference_result"`
}

type sFile struct {
	Fixtures []sFixture `json:"fixtures"`
}

func loadJSON(t *testing.T, name string, target any) {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(goldenPDir, name))
	if err != nil {
		t.Fatalf("read %s: %v", name, err)
	}
	digest := sha256.Sum256(data)
	sum := hex.EncodeToString(digest[:])
	want := goldenPSHA
	if name == goldenSFile {
		want = goldenSSHA
	}
	if sum != want {
		t.Fatalf("%s sha256 %s != authoritative %s", name, sum, want)
	}
	if err := json.Unmarshal(data, target); err != nil {
		t.Fatalf("decode %s: %v", name, err)
	}
}

func TestGoldenPHashMatchesManifest(t *testing.T) {
	var file pFile
	loadJSON(t, goldenPFile, &file)
	if len(file.Fixtures) != 15 {
		t.Fatalf("expected 15 P fixtures, got %d", len(file.Fixtures))
	}
}

func TestGoldenSHashMatchesManifest(t *testing.T) {
	var file sFile
	loadJSON(t, goldenSFile, &file)
	if len(file.Fixtures) != 12 {
		t.Fatalf("expected 12 S fixtures, got %d", len(file.Fixtures))
	}
}

func TestGoldenPParity(t *testing.T) {
	var file pFile
	loadJSON(t, goldenPFile, &file)
	for _, fixture := range file.Fixtures {
		fixture := fixture
		t.Run(fixture.FixtureID, func(t *testing.T) {
			runPFixxture(t, fixture)
		})
	}
}

func runPFixxture(t *testing.T, fixture pFixture) {
	t.Helper()
	result, err := paper2.ComputePersistence(fixture.Input.Observations)
	if fixture.ExpectedResult.Status == "REJECTED" {
		if !errors.Is(err, paper2.ErrDuplicateAcquisition) {
			t.Fatalf("expected duplicate rejection, got err=%v", err)
		}
		if fixture.ReferenceResult.Status != "REJECTED" {
			t.Fatalf("reference status %q", fixture.ReferenceResult.Status)
		}
		return
	}
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if result.Status != fixture.ExpectedResult.Status || result.Status != fixture.ReferenceResult.Status {
		t.Fatalf("status %q, expected %q reference %q", result.Status,
			fixture.ExpectedResult.Status, fixture.ReferenceResult.Status)
	}
	if fixture.ExpectedResult.NUsed != nil && result.NUsed != *fixture.ExpectedResult.NUsed {
		t.Fatalf("n_used %d, expected %d", result.NUsed, *fixture.ExpectedResult.NUsed)
	}
	compareFrequency(t, result.Frequency, fixture.ExpectedResult.Frequency)
	compareFrequency(t, result.Frequency, fixture.ReferenceResult.Frequency)
	actual := result.PMap()
	for key, want := range fixture.ExpectedResult.P {
		if !closePtr(actual[key], want) {
			t.Fatalf("P[%s]=%v, expected %v", key, formatPtr(actual[key]), formatPtr(want))
		}
	}
	for key, want := range fixture.ReferenceResult.P {
		if !closePtr(actual[key], want) {
			t.Fatalf("P[%s]=%v, reference %v", key, formatPtr(actual[key]), formatPtr(want))
		}
	}
}

func TestGoldenSParity(t *testing.T) {
	var file sFile
	loadJSON(t, goldenSFile, &file)
	for _, fixture := range file.Fixtures {
		fixture := fixture
		t.Run(fixture.FixtureID, func(t *testing.T) {
			intensity, err := materializeIntensity(fixture)
			if err != nil {
				t.Fatalf("materialize intensity: %v", err)
			}
			bautzen, err := paper2.ComputeBautzen(intensity, fixture.Input.Valid,
				bautzenTestContext())
			if err != nil {
				t.Fatalf("unexpected error: %v", err)
			}
			result := bautzen.Shift
			want := fixture.ExpectedResult
			ref := fixture.ReferenceResult
			if result.Status != want.Status || result.Status != ref.Status {
				t.Fatalf("status %q want %q reference %q", result.Status, want.Status, ref.Status)
			}
			if !closePtr(result.S, want.S) || !closePtr(result.S, ref.S) {
				t.Fatalf("S=%v want %v reference %v", formatPtr(result.S), formatPtr(want.S), formatPtr(ref.S))
			}
			if result.HasMask != want.HasMask {
				t.Fatalf("has_mask=%v want %v", result.HasMask, want.HasMask)
			}
			if !equalInt2(result.BandPeak, want.BandPeak) || !equalInt2(result.BandPeak, ref.BandPeak) {
				t.Fatalf("band_peak=%v want %v reference %v", result.BandPeak, want.BandPeak, ref.BandPeak)
			}
			compareCentroid(t, result.Centroid, want.Centroid)
			compareCentroid(t, result.Centroid, ref.Centroid)
			compareFloat(t, result.Reference, want.Reference, "reference")
			compareFloat(t, result.Reference, ref.Reference, "reference")
			compareFloat(t, result.BandContrast, want.BandContrast, "band_contrast")
			compareFloat(t, result.BandContrast, ref.BandContrast, "band_contrast")
			if want.Band != nil && !equalBand(result.Band, want.Band) {
				t.Fatalf("band=%v want %v", result.Band, want.Band)
			}
			if ref.Band != nil && !equalBand(result.Band, ref.Band) {
				t.Fatalf("band=%v reference %v", result.Band, ref.Band)
			}
		})
	}
}
