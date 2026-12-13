package engine

import (
	"railwaysref/internal/canon"
	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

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
	rows := len(artifact.Power)
	cols := 0
	if rows > 0 {
		cols = len(artifact.Power[0])
	}
	result.Rows, result.Cols = rows, cols
	result.SProfile = spec.SProfile
	result.Carried = artifact.Carried

	var mask [][]int
	var sResult paper2.SResult
	switch spec.SProfile {
	case paper2.BautzenProfileID:
		bautzen, err := paper2.ComputeBautzen(artifact.Power, artifact.Valid, spec.ReferenceContext)
		if err != nil {
			return failedResult(result, FailOCVNotAssessable, err.Error())
		}
		mask, sResult = bautzen.Mask, bautzen.S
		switch bautzen.Shift.Status {
		case paper2.SDefined:
			result.State = StateSuccessNonempty
		case paper2.SNoQualifiedEcho:
			result.State = StateSuccessEmpty
		case paper2.SMissingBandSupport, paper2.SInvalidMeasurementSupport, paper2.SInvalidInput:
			result.State = StateIneligible
			result.Reason = bautzen.Shift.Status
		default:
			return failedResult(result, FailContractMismatch, bautzen.Shift.Reason)
		}
	case paper2.RailwayProfileID:
		mask = artifact.QualifiedMask
		if mask == nil {
			return failedResult(result, FailContractMismatch,
				"railway qualified echo mask is required")
		}
		support := artifact.SupportMask
		if support == nil {
			support = artifact.Valid
		}
		outcome, err := paper2.ComputeRailway(mask, artifact.Power, support,
			spec.Reference, spec.ReferenceContext)
		if err != nil {
			return failedResult(result, FailOCVNotAssessable, err.Error())
		}
		sResult = outcome
		if maskEmpty(mask) {
			result.State = StateSuccessEmpty
		} else {
			result.State = StateSuccessNonempty
		}
	case paper2.LegacyProfileID:
		if !spec.CompatibilityMode {
			return failedResult(result, FailContractMismatch,
				"legacy S profile requires explicit compatibility mode")
		}
		mask = artifact.QualifiedMask
		if mask == nil {
			return failedResult(result, FailContractMismatch,
				"legacy qualified echo mask is required")
		}
		support := artifact.SupportMask
		if support == nil {
			support = artifact.Valid
		}
		outcome, err := paper2.ComputeLegacy(mask, artifact.Power, support)
		if err != nil {
			return failedResult(result, FailOCVNotAssessable, err.Error())
		}
		sResult = outcome
		if maskEmpty(mask) {
			result.State = StateSuccessEmpty
		} else {
			result.State = StateSuccessNonempty
		}
	default:
		return failedResult(result, FailContractMismatch, "explicit S profile is required")
	}
	result.S = sResult
	result.QualifiedMask = mask
	result.MaskIdentity = maskIdentity(mask, spec.SProfile, rows, cols)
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

func failedResult(result AcquisitionResult, code, reason string) AcquisitionResult {
	result.State = StateFailed
	result.FailureCode = code
	result.Reason = reason
	return result
}

func maskEmpty(mask [][]int) bool {
	for row := range mask {
		for _, value := range mask[row] {
			if value != 0 {
				return false
			}
		}
	}
	return true
}

func maskIdentity(mask [][]int, profile string, rows, cols int) string {
	parts := []string{profile, canon.Int(rows), canon.Int(cols)}
	for row := 0; row < len(mask); row++ {
		for col := 0; col < len(mask[row]); col++ {
			if mask[row][col] != 0 {
				parts = append(parts, canon.Int(row), canon.Int(col))
			}
		}
	}
	return canon.Digest(parts...)
}
