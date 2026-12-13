package engine

import (
	"context"

	"railwayocv/internal/support"
)

// writeCheckpoint persists a sealed checkpoint for a terminal acquisition.
func (e *Engine) writeCheckpoint(ctx context.Context, spec AcquisitionSpec, result AcquisitionResult) error {
	if ctx.Err() != nil {
		return ctx.Err()
	}
	checkpoint := NewCheckpoint(spec, result)
	data, err := marshalCheckpoint(checkpoint)
	if err != nil {
		return err
	}
	return e.Store.WriteCheckpoint(ctx, spec.Identity.JobID(), data)
}

// resume loads and verifies a checkpoint. It never bypasses support
// validation: a reusable checkpoint must still revalidate the recorded support
// against the current acquisition context.
func (e *Engine) resume(ctx context.Context, spec AcquisitionSpec) (AcquisitionResult, bool) {
	data, err := e.Store.ReadCheckpoint(ctx, spec.Identity.JobID())
	if err != nil {
		return AcquisitionResult{}, false
	}
	checkpoint, err := unmarshalCheckpoint(data)
	if err != nil {
		return AcquisitionResult{}, false
	}
	if err := checkpoint.Verify(); err != nil {
		return AcquisitionResult{}, false
	}
	if !checkpointMatches(checkpoint, spec) {
		return AcquisitionResult{}, false
	}
	result := checkpoint.Result
	switch result.State {
	case StateSuccessNonempty, StateSuccessEmpty, StateIneligible:
		validation := support.ValidateAcquisition(spec.ExpectedSupport, checkpoint.SuppliedSupport)
		if validation.Status != support.StatusValidated {
			return AcquisitionResult{}, false
		}
	case StateUnavailable:
	default:
		return AcquisitionResult{}, false
	}
	result.Resumed = true
	result.QueueWaitNS = 0
	return result, true
}

func checkpointMatches(checkpoint Checkpoint, spec AcquisitionSpec) bool {
	if checkpoint.JobID != spec.Identity.JobID() ||
		checkpoint.Identity != spec.Identity ||
		checkpoint.Series != spec.Series ||
		checkpoint.ContractVersion != spec.Identity.ProcessingContractVersion {
		return false
	}
	if checkpoint.AnnotationSHA256 != spec.ExpectedSupport.AnnotationSHA256 ||
		checkpoint.AnnotationGeometrySHA256 != spec.ExpectedSupport.AnnotationGeometrySHA256 ||
		checkpoint.AssetGeometryID != spec.AssetGeometryID ||
		checkpoint.RegistrationID != spec.RegistrationID {
		return false
	}
	if checkpoint.CompletionStatus != checkpoint.Result.State {
		return false
	}
	return checkpoint.Result.Identity == spec.Identity &&
		checkpoint.Result.Series == spec.Series
}
