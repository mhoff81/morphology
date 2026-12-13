package engine_test

import (
	"context"
	"errors"
	"math"
	"math/rand"
	"runtime"
	"sync"
	"testing"
	"time"

	"railwaysref/internal/engine"
)

func uniqueSpecs(count int) []engine.AcquisitionSpec {
	specs := make([]engine.AcquisitionSpec, count)
	for i := 0; i < count; i++ {
		asset := "asset-" + itoa(i)
		specs[i] = makeSpec(asset, "acq-"+itoa(i), "ASC", "series-"+itoa(i),
			"2020-01-"+twoDigits(i%28+1))
	}
	return specs
}

func itoa(value int) string {
	if value == 0 {
		return "0"
	}
	digits := []byte{}
	for value > 0 {
		digits = append([]byte{byte('0' + value%10)}, digits...)
		value /= 10
	}
	return string(digits)
}

func twoDigits(value int) string {
	return itoa(value/10) + itoa(value%10)
}

func TestWorkerBounds(t *testing.T) {
	config := smallConfig()
	config.SARWorkers, config.ComputeWorkers, config.PersistWorkers = 3, 2, 2
	config.QueueCapacity = 2
	source := &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		time.Sleep(2 * time.Millisecond)
		return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
	}}
	eng := mustEngine(t, config, source, newMemStore())
	if _, err := eng.Run(context.Background(), uniqueSpecs(24)); err != nil {
		t.Fatalf("run: %v", err)
	}
	if peak := eng.Stats.SARPeak.Load(); peak > 3 || peak == 0 {
		t.Fatalf("SAR peak %d outside 1..3", peak)
	}
	if peak := eng.Stats.ComputePeak.Load(); peak > 2 || peak == 0 {
		t.Fatalf("compute peak %d outside 1..2", peak)
	}
	if peak := eng.Stats.PersistPeak.Load(); peak > 2 || peak == 0 {
		t.Fatalf("persistence peak %d outside 1..2", peak)
	}
	if source.peak.Load() > 3 {
		t.Fatalf("source concurrency %d exceeded SAR worker bound", source.peak.Load())
	}
}

func TestQueueBackpressureSingleWorker(t *testing.T) {
	config := smallConfig()
	config.SARWorkers, config.ComputeWorkers, config.PersistWorkers = 1, 1, 1
	config.QueueCapacity = 1
	source := &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		time.Sleep(time.Millisecond)
		return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
	}}
	eng := mustEngine(t, config, source, newMemStore())
	if _, err := eng.Run(context.Background(), uniqueSpecs(10)); err != nil {
		t.Fatalf("run: %v", err)
	}
	if source.peak.Load() != 1 || eng.Stats.SARPeak.Load() != 1 {
		t.Fatalf("peak source=%d sar=%d, expected 1", source.peak.Load(), eng.Stats.SARPeak.Load())
	}
}

func TestCancellation(t *testing.T) {
	started := make(chan struct{}, 1)
	source := &testSource{fn: func(ctx context.Context, _ engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		select {
		case started <- struct{}{}:
		default:
		}
		<-ctx.Done()
		return engine.RawAcquisition{}, ctx.Err()
	}}
	config := smallConfig()
	config.QueueCapacity = 2
	eng := mustEngine(t, config, source, newMemStore())
	ctx, cancel := context.WithCancel(context.Background())
	go func() {
		<-started
		time.Sleep(5 * time.Millisecond)
		cancel()
	}()
	done := make(chan error, 1)
	go func() { _, err := eng.Run(ctx, uniqueSpecs(20)); done <- err }()
	select {
	case err := <-done:
		if !errors.Is(err, context.Canceled) {
			t.Fatalf("expected context.Canceled, got %v", err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("Run did not return after cancellation")
	}
}

func TestRetryOnlyTransientFailures(t *testing.T) {
	var mutex sync.Mutex
	attempts := map[string]int{}
	source := &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		mutex.Lock()
		attempts[spec.Identity.AcquisitionID]++
		count := attempts[spec.Identity.AcquisitionID]
		mutex.Unlock()
		switch spec.Identity.AcquisitionID {
		case "transient":
			if count < 3 {
				return engine.RawAcquisition{}, engine.ErrSourceReadFailed
			}
			return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
		case "invalid":
			return engine.RawAcquisition{}, errors.New("deterministic invalidity")
		default:
			return engine.RawAcquisition{Power: nonemptyGrid(), SuppliedSupport: spec.ExpectedSupport}, nil
		}
	}}
	specs := []engine.AcquisitionSpec{
		makeSpec("assetT", "transient", "ASC", "seriesT", "2020-01-01"),
		makeSpec("assetU", "invalid", "ASC", "seriesU", "2020-01-01"),
	}
	config := smallConfig()
	config.MaxRetries = 3
	eng := mustEngine(t, config, source, newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	if report.Results[jobID(specs[0])].State != engine.StateSuccessNonempty {
		t.Fatalf("transient job not recovered: %s", report.Results[jobID(specs[0])].State)
	}
	if report.Results[jobID(specs[0])].Retries != 2 {
		t.Fatalf("retries=%d", report.Results[jobID(specs[0])].Retries)
	}
	mutex.Lock()
	invalidAttempts := attempts["invalid"]
	mutex.Unlock()
	if invalidAttempts != 1 {
		t.Fatalf("deterministic invalidity retried: %d attempts", invalidAttempts)
	}
	if report.Results[jobID(specs[1])].State != engine.StateFailed {
		t.Fatalf("invalid job state %s", report.Results[jobID(specs[1])].State)
	}
}

func TestCheckpointRecovery(t *testing.T) {
	store := newMemStore()
	specs := uniqueSpecs(6)
	source := matchingSource(gridSelector)
	eng := mustEngine(t, smallConfig(), source, store)
	first, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("first run: %v", err)
	}
	fetches := source.fetches.Load()
	secondSource := matchingSource(gridSelector)
	second := mustEngine(t, smallConfig(), secondSource, store)
	secondReport, err := second.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("second run: %v", err)
	}
	if secondSource.fetches.Load() != 0 {
		t.Fatalf("checkpoint recovery re-fetched %d acquisitions", secondSource.fetches.Load())
	}
	if second.Stats.Resumed.Load() != int64(len(specs)) {
		t.Fatalf("resumed %d of %d", second.Stats.Resumed.Load(), len(specs))
	}
	if secondSource.fetches.Load() != 0 && fetches == 0 {
		t.Fatal("unreachable")
	}
	for i := range first.Series {
		if first.Series[i].CanonicalSHA256 != secondReport.Series[i].CanonicalSHA256 {
			t.Fatalf("series %s changed after resume", first.Series[i].JobID)
		}
	}
}

func TestStaleCheckpointRejected(t *testing.T) {
	store := newMemStore()
	spec := makeSpec("assetS", "acqS", "ASC", "seriesS", "2020-01-01")
	source := matchingSource(gridSelector)
	eng := mustEngine(t, smallConfig(), source, store)
	if _, err := eng.Run(context.Background(), []engine.AcquisitionSpec{spec}); err != nil {
		t.Fatalf("first run: %v", err)
	}
	fetches := source.fetches.Load()
	stale := spec
	stale.ExpectedSupport.AnnotationSHA256 = sha64("new-annotation")
	stale.ReferenceContext.AnnotationSHA256 = stale.ExpectedSupport.AnnotationSHA256
	secondSource := matchingSource(gridSelector)
	second := mustEngine(t, smallConfig(), secondSource, store)
	if _, err := second.Run(context.Background(), []engine.AcquisitionSpec{stale}); err != nil {
		t.Fatalf("second run: %v", err)
	}
	if secondSource.fetches.Load() != 1 {
		t.Fatalf("stale checkpoint was reused: fetches=%d", secondSource.fetches.Load())
	}
	if second.Stats.Resumed.Load() != 0 {
		t.Fatalf("stale checkpoint resumed")
	}
	if fetches != 1 {
		t.Fatalf("unexpected first-run fetches %d", fetches)
	}
}

func TestDeterministicAggregationIndependentOfWorkersAndOrder(t *testing.T) {
	specs := make([]engine.AcquisitionSpec, 0, 10)
	for i := 0; i < 10; i++ {
		specs = append(specs, makeSpec("assetDet", "det"+twoDigits(i), "ASC", "seriesDet",
			"2021-01-"+twoDigits(i+1)))
	}
	configA := engine.DefaultConfig()
	configA.SARWorkers, configA.ComputeWorkers, configA.PersistWorkers, configA.QueueCapacity = 1, 1, 1, 1
	first := runDeterministic(t, configA, specs)
	shuffled := append([]engine.AcquisitionSpec(nil), specs...)
	rand.New(rand.NewSource(7)).Shuffle(len(shuffled), func(i, j int) {
		shuffled[i], shuffled[j] = shuffled[j], shuffled[i]
	})
	configB := engine.DefaultConfig()
	configB.SARWorkers, configB.ComputeWorkers, configB.PersistWorkers, configB.QueueCapacity = 4, 8, 4, 8
	second := runDeterministic(t, configB, shuffled)
	if first.JobID != second.JobID || first.CanonicalSHA256 != second.CanonicalSHA256 {
		t.Fatalf("series digest differs across worker/order configurations")
	}
	if first.Paper2.NUsed != second.Paper2.NUsed {
		t.Fatalf("n_used differs: %d vs %d", first.Paper2.NUsed, second.Paper2.NUsed)
	}
	for i := range first.Paper2.Observations {
		a := first.Paper2.Observations[i]
		b := second.Paper2.Observations[i]
		if a.ObservationID != b.ObservationID || !equalPtr(a.P, b.P) {
			t.Fatalf("observation ordering/value differs at %d", i)
		}
	}
}

func runDeterministic(t *testing.T, config engine.Config, specs []engine.AcquisitionSpec) engine.SeriesResult {
	t.Helper()
	eng := mustEngine(t, config, matchingSource(gridSelector), newMemStore())
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		t.Fatalf("run: %v", err)
	}
	for _, series := range report.Series {
		if series.Series.SeriesID == "seriesDet" {
			return series
		}
	}
	t.Fatal("seriesDet not found")
	return engine.SeriesResult{}
}

func equalPtr(a, b *float64) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	return math.Abs(*a-*b) <= 1e-12
}

func TestNoGoroutineLeaks(t *testing.T) {
	baseline := runtime.NumGoroutine()
	for i := 0; i < 5; i++ {
		eng := mustEngine(t, smallConfig(), matchingSource(gridSelector), newMemStore())
		if _, err := eng.Run(context.Background(), uniqueSpecs(8)); err != nil {
			t.Fatalf("run %d: %v", i, err)
		}
	}
	runtime.GC()
	time.Sleep(50 * time.Millisecond)
	after := runtime.NumGoroutine()
	if after > baseline+5 {
		t.Fatalf("goroutine leak: baseline=%d after=%d", baseline, after)
	}
}
