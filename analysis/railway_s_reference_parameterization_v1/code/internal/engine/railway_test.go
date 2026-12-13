package engine_test

import (
	"context"
	"math"
	"testing"

	"railwaysref/internal/engine"
	"railwaysref/internal/paper2"
)

func fullSupport(rows, cols int) [][]bool {
	grid := make([][]bool, rows)
	for row := range grid {
		grid[row] = make([]bool, cols)
		for col := range grid[row] {
			grid[row][col] = true
		}
	}
	return grid
}

func railwayMask() [][]int {
	return paper2.DenseMask([][2]int{{4, 4}, {4, 5}}, 9, 9)
}

func railwaySpec(base engine.AcquisitionSpec) engine.AcquisitionSpec {
	base.SProfile = paper2.RailwayProfileID
	base.Reference = nil
	base.ReferenceContext = paper2.ReferenceContext{
		AssetID:              base.Identity.AssetID,
		AssetGeometryVersion: base.AssetGeometryID,
		AcquisitionID:        base.Identity.AcquisitionID,
		AnnotationSHA256:     base.ExpectedSupport.AnnotationSHA256,
		MeasurementSupportID: "ASSET_PROJECTED_OCV_SUPPORT_V2|" + base.Identity.AcquisitionID,
		CoordinateSystem:     "native-chip-row-col",
	}
	return base
}

func railwaySource(carried engine.CarriedDimensions) *testSource {
	return &testSource{fn: func(_ context.Context,
		spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		return engine.RawAcquisition{
			Power: nonemptyGrid(), SupportMask: fullSupport(9, 9),
			QualifiedMask: railwayMask(), Carried: carried,
			SuppliedSupport: spec.ExpectedSupport,
		}, nil
	}}
}

func floatPtr(value float64) *float64 { return &value }

func ptrEquals(actual *float64, want float64) bool {
	return actual != nil && math.Abs(*actual-want) <= 1e-12
}

func TestS15SUnavailableOtherDimensionsValid(t *testing.T) {
	spec := railwaySpec(makeSpec("assetR", "acqR", "ASC", "seriesR", "2020-01-01"))
	carried := engine.CarriedDimensions{
		A: floatPtr(2), D: floatPtr(1), F: floatPtr(1),
		Gamma2: floatPtr(0.9), P: floatPtr(0.1),
	}
	eng := mustEngine(t, smallConfig(), railwaySource(carried), newMemStore())
	report, err := eng.Run(context.Background(), []engine.AcquisitionSpec{spec})
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	result := report.Results[spec.Identity.JobID()]
	if result.State != engine.StateSuccessNonempty {
		t.Fatalf("state %s", result.State)
	}
	if result.S.Status != paper2.SNotAssessable ||
		result.S.Reason != paper2.ReasonReferenceNotEstablished || result.S.S != nil {
		t.Fatalf("S status=%s reason=%s S=%v", result.S.Status, result.S.Reason, result.S.S)
	}
	if !ptrEquals(result.Carried.A, 2) || !ptrEquals(result.Carried.D, 1) ||
		!ptrEquals(result.Carried.F, 1) || !ptrEquals(result.Carried.Gamma2, 0.9) ||
		!ptrEquals(result.Carried.P, 0.1) {
		t.Fatalf("carried dimensions changed: %+v", result.Carried)
	}
	series := findSeries(t, report, "seriesR")
	if series.PStatus != engine.PAssessable || series.Paper2.NUsed != 1 {
		t.Fatalf("P status=%s n_used=%d", series.PStatus, series.Paper2.NUsed)
	}
	if len(series.Paper2.Observations) != 1 || series.Paper2.Observations[0].P == nil {
		t.Fatal("P was not computed independently of missing S")
	}
}

func TestS12CheckpointReferenceMismatch(t *testing.T) {
	bautzen := makeSpec("assetX", "acqX", "ASC", "seriesX", "2020-02-01")
	store1 := newMemStore()
	first := mustEngine(t, smallConfig(), matchingSource(gridSelector), store1)
	if _, err := first.Run(context.Background(),
		[]engine.AcquisitionSpec{bautzen}); err != nil {
		t.Fatalf("bautzen run: %v", err)
	}
	data, err := store1.ReadCheckpoint(context.Background(), bautzen.Identity.JobID())
	if err != nil {
		t.Fatalf("read checkpoint: %v", err)
	}
	store2 := newMemStore()
	if err := store2.WriteCheckpoint(context.Background(),
		bautzen.Identity.JobID(), data); err != nil {
		t.Fatalf("copy checkpoint: %v", err)
	}
	railway := railwaySpec(bautzen)
	source := railwaySource(engine.CarriedDimensions{})
	second := mustEngine(t, smallConfig(), source, store2)
	report, err := second.Run(context.Background(),
		[]engine.AcquisitionSpec{railway})
	if err != nil {
		t.Fatalf("railway run: %v", err)
	}
	if second.Stats.Resumed.Load() != 0 {
		t.Fatal("Bautzen checkpoint was reused for railway S")
	}
	if source.fetches.Load() != 1 {
		t.Fatalf("railway acquisition was not recomputed: fetches=%d", source.fetches.Load())
	}
	if report.Results[railway.Identity.JobID()].SProfile != paper2.RailwayProfileID {
		t.Fatal("railway profile not applied")
	}
}

func TestLegacyRequiresExplicitCompatibility(t *testing.T) {
	base := makeSpec("assetL", "acqL", "ASC", "seriesL", "2020-03-01")
	legacy := railwaySpec(base)
	legacy.SProfile = paper2.LegacyProfileID
	legacy.CompatibilityMode = false
	source := railwaySource(engine.CarriedDimensions{})
	eng := mustEngine(t, smallConfig(), source, newMemStore())
	if _, err := eng.Run(context.Background(),
		[]engine.AcquisitionSpec{legacy}); err == nil {
		t.Fatal("legacy profile ran without explicit compatibility mode")
	}

	legacy.CompatibilityMode = true
	source = railwaySource(engine.CarriedDimensions{})
	eng = mustEngine(t, smallConfig(), source, newMemStore())
	report, err := eng.Run(context.Background(), []engine.AcquisitionSpec{legacy})
	if err != nil {
		t.Fatalf("legacy run: %v", err)
	}
	result := report.Results[legacy.Identity.JobID()]
	if !result.S.Legacy || result.S.ReferenceCategory != paper2.CategoryLegacy ||
		result.S.ReferenceContractVersion != paper2.LegacyProfileID {
		t.Fatalf("legacy result not labelled: %+v", result.S)
	}
}

func TestExplicitProfileRequired(t *testing.T) {
	spec := makeSpec("assetP", "acqP", "ASC", "seriesP", "2020-04-01")
	spec.SProfile = ""
	eng := mustEngine(t, smallConfig(), matchingSource(gridSelector), newMemStore())
	if _, err := eng.Run(context.Background(),
		[]engine.AcquisitionSpec{spec}); err == nil {
		t.Fatal("engine accepted an acquisition without an explicit S profile")
	}
}

func TestLegacyCheckpointNotReused(t *testing.T) {
	base := makeSpec("assetY", "acqY", "ASC", "seriesY", "2020-05-01")
	legacy := railwaySpec(base)
	legacy.SProfile = paper2.LegacyProfileID
	legacy.CompatibilityMode = true
	store1 := newMemStore()
	first := mustEngine(t, smallConfig(), railwaySource(engine.CarriedDimensions{}), store1)
	if _, err := first.Run(context.Background(), []engine.AcquisitionSpec{legacy}); err != nil {
		t.Fatalf("legacy run: %v", err)
	}
	data, err := store1.ReadCheckpoint(context.Background(), legacy.Identity.JobID())
	if err != nil {
		t.Fatalf("read legacy checkpoint: %v", err)
	}
	store2 := newMemStore()
	if err := store2.WriteCheckpoint(context.Background(), legacy.Identity.JobID(), data); err != nil {
		t.Fatalf("copy legacy checkpoint: %v", err)
	}
	railway := railwaySpec(base)
	source := railwaySource(engine.CarriedDimensions{})
	second := mustEngine(t, smallConfig(), source, store2)
	if _, err := second.Run(context.Background(), []engine.AcquisitionSpec{railway}); err != nil {
		t.Fatalf("railway run: %v", err)
	}
	if second.Stats.Resumed.Load() != 0 || source.fetches.Load() != 1 {
		t.Fatal("legacy checkpoint was reused for corrected railway S")
	}
}
