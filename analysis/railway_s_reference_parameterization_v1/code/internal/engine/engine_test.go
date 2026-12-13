package engine_test

import (
	"context"
	"errors"
	"math"
	"strings"
	"testing"

	"railwaysref/internal/engine"
	"railwaysref/internal/paper2"
)

func TestConfigValidation(t *testing.T) {
	if err := engine.DefaultConfig().Validate(); err != nil {
		t.Fatalf("default config: %v", err)
	}
	for name, mutate := range map[string]func(*engine.Config){
		"zero sar":    func(c *engine.Config) { c.SARWorkers = 0 },
		"negative":    func(c *engine.Config) { c.ComputeWorkers = -1 },
		"unbounded":   func(c *engine.Config) { c.PersistWorkers = 100000 },
		"zero queue":  func(c *engine.Config) { c.QueueCapacity = 0 },
		"huge queue":  func(c *engine.Config) { c.QueueCapacity = 1 << 20 },
		"bad retries": func(c *engine.Config) { c.MaxRetries = -1 },
	} {
		config := engine.DefaultConfig()
		mutate(&config)
		if err := config.Validate(); err == nil {
			t.Fatalf("%s: expected validation error", name)
		}
	}
}

func gridSelector(spec engine.AcquisitionSpec) [][]float64 {
	switch {
	case strings.HasPrefix(spec.Identity.AcquisitionID, "empty"):
		return emptyGrid()
	case strings.HasPrefix(spec.Identity.AcquisitionID, "inel"):
		return ineligibleGrid()
	default:
		return nonemptyGrid()
	}
}

func TestEndToEndPersistenceAndStates(t *testing.T) {
	specs := []engine.AcquisitionSpec{
		makeSpec("assetA", "nonemptyA1", "ASC", "seriesA", "2020-01-01"),
		makeSpec("assetA", "nonemptyA2", "ASC", "seriesA", "2020-01-02"),
		makeSpec("assetA", "emptyA3", "ASC", "seriesA", "2020-01-03"),
		makeSpec("assetB", "nonemptyB1", "DESC", "seriesB", "2020-02-01"),
		makeSpec("assetB", "inelB2", "DESC", "seriesB", "2020-02-02"),
	}
	source := matchingSource(gridSelector)
	eng := mustEngine(t, smallConfig(), source, newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	seriesA := findSeries(t, report, "seriesA")
	if seriesA.PStatus != engine.PAssessable || seriesA.Paper2.NUsed != 3 {
		t.Fatalf("seriesA status=%s n_used=%d", seriesA.PStatus, seriesA.Paper2.NUsed)
	}
	for _, observation := range seriesA.Paper2.Observations {
		switch {
		case strings.HasPrefix(observation.AcquisitionID, "empty"):
			if observation.P != nil {
				t.Fatalf("empty observation must be null, got %v", *observation.P)
			}
		default:
			if observation.P == nil || math.Abs(*observation.P-2.0/3.0) > 1e-12 {
				t.Fatalf("%s P=%v", observation.AcquisitionID, observation.P)
			}
		}
	}
	seriesB := findSeries(t, report, "seriesB")
	if seriesB.PStatus != engine.PAssessable || seriesB.Paper2.NUsed != 1 {
		t.Fatalf("seriesB status=%s n_used=%d", seriesB.PStatus, seriesB.Paper2.NUsed)
	}
	for _, observation := range seriesB.Paper2.Observations {
		if observation.AcquisitionID == "inelB2" {
			if observation.Status != paper2.StatusIneligible || observation.P != nil {
				t.Fatalf("ineligible observation %+v", observation)
			}
		}
	}
	if state := report.Results[jobID(specs[4])].State; state != engine.StateIneligible {
		t.Fatalf("inelB2 state %s", state)
	}
}

func TestUnavailableExcludedFromDenominator(t *testing.T) {
	specs := []engine.AcquisitionSpec{
		makeSpec("assetC", "nonemptyC1", "ASC", "seriesC", "2020-03-01"),
		makeSpec("assetC", "unavailC2", "ASC", "seriesC", "2020-03-02"),
	}
	source := &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		if strings.HasPrefix(spec.Identity.AcquisitionID, "unavail") {
			return engine.RawAcquisition{}, engine.ErrSourceUnavailable
		}
		return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
	}}
	config := smallConfig()
	config.MaxRetries = 2
	eng := mustEngine(t, config, source, newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	series := findSeries(t, report, "seriesC")
	if series.Paper2.NUsed != 1 {
		t.Fatalf("unavailable must be excluded: n_used=%d", series.Paper2.NUsed)
	}
	if state := report.Results[jobID(specs[1])].State; state != engine.StateUnavailable {
		t.Fatalf("state %s", state)
	}
	if source.fetches.Load() < 2 {
		t.Fatalf("expected retries, fetches=%d", source.fetches.Load())
	}
}

func TestEmptyEligibleStaysInDenominator(t *testing.T) {
	specs := []engine.AcquisitionSpec{
		makeSpec("assetD", "nonemptyD1", "ASC", "seriesD", "2020-04-01"),
		makeSpec("assetD", "emptyD2", "ASC", "seriesD", "2020-04-02"),
	}
	eng := mustEngine(t, smallConfig(), matchingSource(gridSelector), newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	series := findSeries(t, report, "seriesD")
	if series.Paper2.NUsed != 2 {
		t.Fatalf("empty eligible must stay in denominator: n_used=%d", series.Paper2.NUsed)
	}
	for _, observation := range series.Paper2.Observations {
		if observation.AcquisitionID == "nonemptyD1" {
			if observation.P == nil || math.Abs(*observation.P-0.5) > 1e-12 {
				t.Fatalf("P=%v", observation.P)
			}
		}
	}
}

func TestPartialFailureAccounting(t *testing.T) {
	specs := []engine.AcquisitionSpec{
		makeSpec("assetE", "nonemptyE1", "ASC", "seriesE", "2020-05-01"),
		makeSpec("assetE", "failE2", "ASC", "seriesE", "2020-05-02"),
		makeSpec("assetF", "nonemptyF1", "ASC", "seriesF", "2020-05-01"),
	}
	source := &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		if spec.Identity.AcquisitionID == "failE2" {
			return engine.RawAcquisition{}, errors.New("deterministic read failure")
		}
		return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
	}}
	eng := mustEngine(t, smallConfig(), source, newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	seriesE := findSeries(t, report, "seriesE")
	if seriesE.PStatus != engine.PNotAssessable {
		t.Fatalf("failed acquisition must make series NOT_ASSESSABLE, got %s", seriesE.PStatus)
	}
	if !strings.Contains(seriesE.Reason, engine.FailSourceReadFailed) {
		t.Fatalf("reason %q", seriesE.Reason)
	}
	if seriesE.Paper2.Status != "" {
		t.Fatalf("P must not be computed from an incomplete series")
	}
	if report.Results[jobID(specs[1])].State != engine.StateFailed {
		t.Fatalf("expected FAILED state")
	}
	if seriesF := findSeries(t, report, "seriesF"); seriesF.PStatus != engine.PAssessable {
		t.Fatalf("unrelated series affected")
	}
	if eng.Stats.Failed.Load() == 0 {
		t.Fatal("failure not accounted")
	}
}

func TestSeriesRegistrationIncompatibilityNotAssessable(t *testing.T) {
	specs := []engine.AcquisitionSpec{
		makeSpec("assetG", "nonemptyG1", "ASC", "seriesG", "2020-06-01"),
		makeSpec("assetG", "nonemptyG2", "ASC", "seriesG", "2020-06-02"),
	}
	specs[1].RegistrationID = "reg-other"
	specs[1].ExpectedSupport.RegistrationID = "reg-other"
	eng := mustEngine(t, smallConfig(), matchingSource(gridSelector), newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	series := findSeries(t, report, "seriesG")
	if series.PStatus != engine.PNotAssessable || series.Reason != engine.FailPSeriesIncompatible {
		t.Fatalf("status=%s reason=%s", series.PStatus, series.Reason)
	}
}

func TestDuplicateAcquisitionRejected(t *testing.T) {
	spec := makeSpec("assetH", "dup", "ASC", "seriesH", "2020-07-01")
	eng := mustEngine(t, smallConfig(), matchingSource(gridSelector), newMemStore())
	_, err := eng.Run(context.Background(), []engine.AcquisitionSpec{spec, spec})
	if err == nil || !strings.Contains(err.Error(), "duplicate acquisition identity") {
		t.Fatalf("expected duplicate rejection, got %v", err)
	}
}

func jobID(spec engine.AcquisitionSpec) string { return spec.Identity.JobID() }

func findSeries(t *testing.T, report engine.Report, seriesID string) engine.SeriesResult {
	t.Helper()
	for _, series := range report.Series {
		if series.Series.SeriesID == seriesID {
			return series
		}
	}
	t.Fatalf("series %s not found", seriesID)
	return engine.SeriesResult{}
}
