package engine

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"sort"
	"sync"
	"time"

	"railwayocv/internal/canon"
	"railwayocv/internal/paper2"
	"railwayocv/internal/support"
)

type persistTask struct {
	series  SeriesIdentity
	results []AcquisitionResult
	at      time.Time
}

func (e *Engine) runPersistence(ctx context.Context, specs []AcquisitionSpec,
	results map[string]AcquisitionResult) ([]SeriesResult, error) {
	groups := make(map[string]*persistTask)
	order := make([]string, 0)
	for _, spec := range specs {
		key := spec.Series.Key()
		task, ok := groups[key]
		if !ok {
			task = &persistTask{series: spec.Series}
			groups[key] = task
			order = append(order, key)
		}
		task.results = append(task.results, results[spec.Identity.JobID()])
	}
	sort.Strings(order)

	queue := e.Config.QueueCapacity
	taskCh := make(chan persistTask, queue)
	resultCh := make(chan SeriesResult, queue)
	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()

	var workWG sync.WaitGroup
	for i := 0; i < e.Config.PersistWorkers; i++ {
		workWG.Add(1)
		go e.persistWorker(runCtx, taskCh, resultCh, &workWG)
	}
	collected := make([]SeriesResult, 0, len(order))
	var collectWG sync.WaitGroup
	collectWG.Add(1)
	go func() {
		defer collectWG.Done()
		for result := range resultCh {
			collected = append(collected, result)
		}
	}()
	var feedWG sync.WaitGroup
	feedWG.Add(1)
	go func() {
		defer feedWG.Done()
		defer close(taskCh)
		for _, key := range order {
			task := *groups[key]
			task.at = time.Now()
			if !send(runCtx, taskCh, task) {
				return
			}
		}
	}()
	feedWG.Wait()
	workWG.Wait()
	close(resultCh)
	collectWG.Wait()
	if ctx.Err() != nil {
		return nil, ctx.Err()
	}
	return collected, nil
}

func (e *Engine) persistWorker(ctx context.Context, input <-chan persistTask,
	output chan<- SeriesResult, wg *sync.WaitGroup) {
	defer wg.Done()
	for task := range input {
		if ctx.Err() != nil {
			return
		}
		enter(&e.Stats.PersistActive, &e.Stats.PersistPeak)
		e.Stats.PersistQueueWaitNS.Add(time.Since(task.at).Nanoseconds())
		e.Stats.PersistTasks.Add(1)
		started := time.Now()
		result, err := e.persistOne(ctx, task)
		e.Stats.PersistBusyNS.Add(time.Since(started).Nanoseconds())
		leave(&e.Stats.PersistActive)
		if err != nil {
			e.Stats.Failed.Add(1)
			continue
		}
		if !send(ctx, output, result) {
			return
		}
	}
}

func (e *Engine) persistOne(ctx context.Context, task persistTask) (SeriesResult, error) {
	ordered := append([]AcquisitionResult(nil), task.results...)
	sort.SliceStable(ordered, func(i, j int) bool {
		a, b := ordered[i], ordered[j]
		if a.Timestamp != b.Timestamp {
			return a.Timestamp < b.Timestamp
		}
		if a.Identity.AcquisitionID != b.Identity.AcquisitionID {
			return a.Identity.AcquisitionID < b.Identity.AcquisitionID
		}
		return a.Identity.JobID() < b.Identity.JobID()
	})
	series := SeriesResult{
		Series: task.series, JobID: task.series.JobID(),
		Acquisitions: summarize(ordered),
	}
	if reason := seriesProblem(ordered); reason != "" {
		series.PStatus = PNotAssessable
		series.Reason = reason
		return e.finishSeries(ctx, series)
	}
	observations := make([]paper2.Observation, 0, len(ordered))
	for _, result := range ordered {
		observations = append(observations, toObservation(result))
	}
	persistence, err := paper2.ComputePersistence(observations)
	if err != nil {
		series.PStatus = PNotAssessable
		series.Reason = FailContractMismatch
		return e.finishSeries(ctx, series)
	}
	series.PStatus = PAssessable
	series.Reason = "ASSESSABLE"
	series.Paper2 = persistence
	return e.finishSeries(ctx, series)
}

func seriesProblem(results []AcquisitionResult) string {
	first := results[0]
	for _, result := range results {
		if result.State == StateFailed {
			if result.FailureCode != "" {
				return "ACQUISITION_FAILED:" + result.FailureCode
			}
			return "ACQUISITION_FAILED"
		}
		if result.AssetGeometryID != first.AssetGeometryID ||
			result.RegistrationID != first.RegistrationID {
			return FailPSeriesIncompatible
		}
		if result.State != StateUnavailable && result.SupportStatus != support.StatusValidated {
			return FailPSeriesIncompatible
		}
	}
	return ""
}

func toObservation(result AcquisitionResult) paper2.Observation {
	observation := paper2.Observation{
		ObservationID: result.Identity.JobID(),
		AcquisitionID: result.Identity.AcquisitionID,
		Timestamp:     result.Timestamp,
		Status:        result.ObservationStatus(),
		Shape:         []int{result.Rows, result.Cols},
	}
	if observation.Status == paper2.StatusEligibleNonempty ||
		observation.Status == paper2.StatusEligibleEmpty {
		observation.Mask = paper2.QualifiedMask(result.S, result.Rows, result.Cols)
	}
	return observation
}

func summarize(results []AcquisitionResult) []AcquisitionSummary {
	summaries := make([]AcquisitionSummary, len(results))
	for i, result := range results {
		summaries[i] = AcquisitionSummary{
			JobID: result.Identity.JobID(), AcquisitionID: result.Identity.AcquisitionID,
			Timestamp: result.Timestamp, State: result.State,
			FailureCode: result.FailureCode, ObservationStatus: result.ObservationStatus(),
		}
	}
	return summaries
}

func (e *Engine) finishSeries(ctx context.Context, series SeriesResult) (SeriesResult, error) {
	series.CanonicalSHA256 = seriesDigest(series)
	data, err := json.MarshalIndent(series, "", "  ")
	if err != nil {
		return SeriesResult{}, fmt.Errorf("encode series result: %w", err)
	}
	name := "series-" + series.JobID + ".json"
	if err := e.Store.WriteImmutable(ctx, name, data); err != nil {
		return e.acceptExisting(ctx, name, data, series, err)
	}
	return series, nil
}

func (e *Engine) acceptExisting(ctx context.Context, name string, data []byte,
	series SeriesResult, writeErr error) (SeriesResult, error) {
	if !errors.Is(writeErr, ErrArtifactExists) {
		return SeriesResult{}, writeErr
	}
	existing, err := e.Store.ReadArtifact(ctx, name)
	if err != nil {
		return SeriesResult{}, err
	}
	if !bytes.Equal(existing, data) {
		return SeriesResult{}, fmt.Errorf("immutable artifact %s exists with different content", name)
	}
	return series, nil
}

func seriesDigest(series SeriesResult) string {
	parts := []string{
		"railway-ocv-series/1", series.JobID,
		series.Series.AssetID, series.Series.ChannelID, series.Series.SeriesID,
		series.Series.PersistenceContractVersion, series.PStatus, series.Reason,
		series.Paper2.Status, canon.Int(series.Paper2.NUsed),
	}
	for _, row := range series.Paper2.Frequency {
		parts = append(parts, "row")
		for _, value := range row {
			parts = append(parts, canon.Float(value))
		}
	}
	for _, observation := range series.Paper2.Observations {
		pValue := "null"
		if observation.P != nil {
			pValue = canon.Float(*observation.P)
		}
		parts = append(parts, observation.ObservationID, observation.Status, pValue, observation.Reason)
	}
	for _, acquisition := range series.Acquisitions {
		parts = append(parts, acquisition.JobID, string(acquisition.State),
			acquisition.FailureCode, acquisition.ObservationStatus)
	}
	return canon.Digest(parts...)
}
