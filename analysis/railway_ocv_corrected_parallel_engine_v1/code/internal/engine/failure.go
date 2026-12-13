package engine

import "errors"

// Failure codes preserve the exact failure taxonomy in accounting.
const (
	FailSourceUnavailable          = "SOURCE_UNAVAILABLE"
	FailSourceReadFailed           = "SOURCE_READ_FAILED"
	FailAnnotationInvalid          = "ANNOTATION_INVALID"
	FailGeometryInvalid            = "GEOMETRY_INVALID"
	FailSupportAcquisitionMismatch = "SUPPORT_ACQUISITION_MISMATCH"
	FailMaskEmpty                  = "MASK_EMPTY"
	FailMaskIneligible             = "MASK_INELIGIBLE"
	FailOCVNotAssessable           = "OCV_NOT_ASSESSABLE"
	FailPSeriesIncompatible        = "P_SERIES_INCOMPATIBLE"
	FailContractMismatch           = "CONTRACT_MISMATCH"
	FailResourceLimitExceeded      = "RESOURCE_LIMIT_EXCEEDED"
	FailCancelled                  = "CANCELLED"
)

// Sentinel source errors classify transient operational failures.
var (
	ErrSourceUnavailable = errors.New(FailSourceUnavailable)
	ErrSourceReadFailed  = errors.New(FailSourceReadFailed)
	ErrResourceLimit     = errors.New(FailResourceLimitExceeded)
)

// IsTransient reports whether a source failure may be retried. Deterministic
// scientific invalidity is never transient.
func IsTransient(err error) bool {
	return errors.Is(err, ErrSourceUnavailable) ||
		errors.Is(err, ErrSourceReadFailed) ||
		errors.Is(err, ErrResourceLimit)
}
