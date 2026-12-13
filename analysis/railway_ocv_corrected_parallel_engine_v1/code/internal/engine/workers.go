package engine

import (
	"context"
	"errors"
	"sync"
	"time"

	"railwayocv/internal/canon"
	"railwayocv/internal/paper2"
	"railwayocv/internal/support"
)

type dispatchSpec struct {
	spec AcquisitionSpec
	at   time.Time
}

func send[T any](ctx context.Context, channel chan<- T, value T) bool {
	select {
	case channel <- value:
		return true
	case <-ctx.Done():
		return false
	}
}

func (e *Engine) runAcquisitions(ctx context.Context, specs []AcquisitionSpec) (map[string]AcquisitionResult, error) {
	results := make(map[string]AcquisitionResult, len(specs))
	pending := make([]AcquisitionSpec, 0, len(specs))
	for _, spec := range specs {
		if result, ok := e.resume(ctx, spec); ok {
			results[spec.Identity.JobID()] = result
			e.Stats.Resumed.Add(1)
			continue
		}
		pending = append(pending, spec)
	}
	if len(pending) == 0 {
		return results, nil
	}
	return e.runPools(ctx, pending, results)
}

func (e *Engine) runPools(ctx context.Context, pending []AcquisitionSpec,
	results map[string]AcquisitionResult) (map[string]AcquisitionResult, error) {
	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	queue := e.Config.QueueCapacity
	specCh := make(chan dispatchSpec, queue)
	ioCh := make(chan *ioArtifact, queue)
	resultCh := make(chan AcquisitionResult, queue)

	var ioWG sync.WaitGroup
	for i := 0; i < e.Config.SARWorkers; i++ {
		ioWG.Add(1)
		go e.ioWorker(runCtx, specCh, ioCh, &ioWG)
	}
	var computeWG sync.WaitGroup
	for i := 0; i < e.Config.ComputeWorkers; i++ {
		computeWG.Add(1)
		go e.computeWorker(runCtx, ioCh, resultCh, &computeWG)
	}
	var collectWG sync.WaitGroup
	collectWG.Add(1)
	go func() {
		defer collectWG.Done()
		for result := range resultCh {
			results[result.Identity.JobID()] = result
		}
	}()
	var feedWG sync.WaitGroup
	feedWG.Add(1)
	go func() {
		defer feedWG.Done()
		defer close(specCh)
		for _, spec := range pending {
			if !send(runCtx, specCh, dispatchSpec{spec: spec, at: time.Now()}) {
				return
			}
		}
	}()
	feedWG.Wait()
	ioWG.Wait()
	close(ioCh)
	computeWG.Wait()
	close(resultCh)
	collectWG.Wait()
	if ctx.Err() != nil {
		return results, ctx.Err()
	}
	return results, nil
}

func (e *Engine) ioWorker(ctx context.Context, input <-chan dispatchSpec,
	output chan<- *ioArtifact, wg *sync.WaitGroup) {
	defer wg.Done()
	for dispatch := range input {
		if ctx.Err() != nil {
			return
		}
		enter(&e.Stats.SARActive, &e.Stats.SARPeak)
		e.Stats.SARQueueWaitNS.Add(time.Since(dispatch.at).Nanoseconds())
		e.Stats.SARTasks.Add(1)
		started := time.Now()
		artifact := e.fetch(ctx, dispatch.spec)
		e.Stats.SARBusyNS.Add(time.Since(started).Nanoseconds())
		leave(&e.Stats.SARActive)
		artifact.ComputeEnqueue = time.Now().UnixNano()
		if !send(ctx, output, artifact) {
			return
		}
	}
}

func (e *Engine) computeWorker(ctx context.Context, input <-chan *ioArtifact,
	output chan<- AcquisitionResult, wg *sync.WaitGroup) {
	defer wg.Done()
	for artifact := range input {
		if ctx.Err() != nil {
			return
		}
		enter(&e.Stats.ComputeActive, &e.Stats.ComputePeak)
		e.Stats.ComputeQueueWaitNS.Add(
			time.Since(time.Unix(0, artifact.ComputeEnqueue)).Nanoseconds())
		e.Stats.ComputeTasks.Add(1)
		started := time.Now()
		result := e.computeOne(artifact)
		e.Stats.ComputeBusyNS.Add(time.Since(started).Nanoseconds())
		leave(&e.Stats.ComputeActive)
		if err := e.writeCheckpoint(ctx, artifact.Spec, result); err != nil {
			e.Stats.CheckpointErrors.Add(1)
		}
		if !send(ctx, output, result) {
			return
		}
	}
}

func (e *Engine) fetch(ctx context.Context, spec AcquisitionSpec) *ioArtifact {
	artifact := &ioArtifact{Spec: spec}
	attempts := 0
	for {
		raw, err := e.Source.Fetch(ctx, spec)
		if err == nil {
			artifact.Power, artifact.Valid = raw.Power, raw.Valid
			artifact.SuppliedSupport = raw.SuppliedSupport
			artifact.Retries = attempts
			return artifact
		}
		if ctx.Err() != nil {
			artifact.FailureCode = FailCancelled
			return artifact
		}
		if !IsTransient(err) || attempts >= e.Config.MaxRetries {
			artifact.FailureCode = classifySourceError(err)
			artifact.Retries = attempts
			if artifact.FailureCode != FailSourceUnavailable {
				e.Stats.Failed.Add(1)
			}
			return artifact
		}
		attempts++
		e.Stats.Retries.Add(1)
		if !sleepBackoff(ctx, e.Config.InitialBackoff, e.Config.MaxBackoff, attempts) {
			artifact.FailureCode = FailCancelled
			return artifact
		}
	}
}

func classifySourceError(err error) string {
	switch {
	case errors.Is(err, ErrSourceUnavailable):
		return FailSourceUnavailable
	case errors.Is(err, ErrSourceReadFailed):
		return FailSourceReadFailed
	case errors.Is(err, ErrResourceLimit):
		return FailResourceLimitExceeded
	default:
		return FailSourceReadFailed
	}
}

func sleepBackoff(ctx context.Context, initial, maximum time.Duration, attempt int) bool {
	delay := initial
	for i := 1; i < attempt && delay < maximum; i++ {
		delay *= 2
	}
	if delay > maximum {
		delay = maximum
	}
	timer := time.NewTimer(delay)
	defer timer.Stop()
	select {
	case <-timer.C:
		return true
	case <-ctx.Done():
		return false
	}
}

func (e *Engine) computeOne(artifact *ioArtifact) AcquisitionResult {
	spec := artifact.Spec
	result := AcquisitionResult{
		Identity: spec.Identity, Series: spec.Series, Timestamp: spec.Timestamp,
		AssetGeometryID: spec.AssetGeometryID, RegistrationID: spec.RegistrationID,
		SuppliedSupport: artifact.SuppliedSupport, Retries: artifact.Retries,
		QueueWaitNS: artifact.SARQueueWaitNS,
		Rows:        spec.ExpectedSupport.WindowHeight,
		Cols:        spec.ExpectedSupport.WindowWidth,
	}
	if artifact.FailureCode != "" {
		result.FailureCode = artifact.FailureCode
		result.Reason = artifact.FailureCode
		if artifact.FailureCode == FailSourceUnavailable {
			result.State = StateUnavailable
		} else {
			result.State = StateFailed
		}
		return result
	}
	validation := support.ValidateAcquisition(spec.ExpectedSupport, artifact.SuppliedSupport)
	result.SupportStatus = validation.Status
	result.SupportReason = validation.Reason
	if validation.Status != support.StatusValidated {
		result.State = StateFailed
		result.FailureCode = classifySupportFailure(validation.Reason)
		result.Reason = validation.Detail
		return result
	}
	shift, err := paper2.Shift(artifact.Power, artifact.Valid)
	if err != nil {
		result.State = StateFailed
		result.FailureCode = FailOCVNotAssessable
		result.Reason = err.Error()
		return result
	}
	result.S = shift
	result.Rows = len(artifact.Power)
	if result.Rows > 0 {
		result.Cols = len(artifact.Power[0])
	}
	result.MaskIdentity = maskIdentity(shift, result.Rows, result.Cols)
	switch shift.Status {
	case paper2.SDefined:
		result.State = StateSuccessNonempty
	case paper2.SNoQualifiedEcho:
		result.State = StateSuccessEmpty
	case paper2.SMissingBandSupport, paper2.SInvalidMeasurementSupport, paper2.SInvalidInput:
		result.State = StateIneligible
		result.Reason = shift.Status
	default:
		result.State = StateFailed
		result.FailureCode = FailOCVNotAssessable
		result.Reason = shift.Status
	}
	return result
}

func classifySupportFailure(reason string) string {
	switch reason {
	case support.ReasonAnnotationInvalid:
		return FailAnnotationInvalid
	case support.ReasonGeometryInvalid:
		return FailGeometryInvalid
	case support.ReasonStaleContract:
		return FailContractMismatch
	default:
		return FailSupportAcquisitionMismatch
	}
}

func maskIdentity(shift paper2.ShiftResult, rows, cols int) string {
	parts := []string{paper2.SOperatorVersion, canon.Int(rows), canon.Int(cols), shift.Status}
	for _, cell := range shift.MaskCells {
		parts = append(parts, canon.Int(cell[0]), canon.Int(cell[1]))
	}
	return canon.Digest(parts...)
}
