package engine

import (
	"context"

	"railwayocv/internal/canon"
	"railwayocv/internal/paper2"
	"railwayocv/internal/support"
)

// AcquisitionSpec is one bounded acquisition job input.
type AcquisitionSpec struct {
	Identity        AcquisitionIdentity `json:"identity"`
	Series          SeriesIdentity      `json:"series"`
	Timestamp       string              `json:"timestamp"`
	AssetGeometryID string              `json:"asset_geometry_id"`
	RegistrationID  string              `json:"registration_id"`
	ExpectedSupport support.Identity    `json:"expected_support"`
}

// RawAcquisition is the bounded SAR retrieval and annotation result.
type RawAcquisition struct {
	Power           [][]float64      `json:"power"`
	Valid           [][]bool         `json:"valid"`
	SuppliedSupport support.Identity `json:"supplied_support"`
}

// Source retrieves one acquisition's SAR data and support.
type Source interface {
	Fetch(ctx context.Context, spec AcquisitionSpec) (RawAcquisition, error)
}

// AcquisitionResult is the terminal outcome of one acquisition job.
type AcquisitionResult struct {
	Identity        AcquisitionIdentity   `json:"identity"`
	Series          SeriesIdentity        `json:"series"`
	Timestamp       string                `json:"timestamp"`
	AssetGeometryID string                `json:"asset_geometry_id"`
	RegistrationID  string                `json:"registration_id"`
	State           TerminalState         `json:"state"`
	FailureCode     string                `json:"failure_code"`
	Reason          string                `json:"reason"`
	S               paper2.ShiftResult    `json:"s"`
	Rows            int                   `json:"rows"`
	Cols            int                   `json:"cols"`
	MaskIdentity    string                `json:"mask_identity"`
	SupportStatus   support.SupportStatus `json:"support_status"`
	SupportReason   string                `json:"support_reason"`
	SuppliedSupport support.Identity      `json:"supplied_support"`
	Retries         int                   `json:"retries"`
	Resumed         bool                  `json:"resumed"`
	QueueWaitNS     int64                 `json:"queue_wait_ns"`
}

// ResultHash is the deterministic output-artifact hash for a result.
func (r AcquisitionResult) ResultHash() string {
	shiftValue := "null"
	if r.S.S != nil {
		shiftValue = canon.Float(*r.S.S)
	}
	return canon.Digest(
		string(r.State), r.FailureCode, r.Reason, r.S.Status, shiftValue,
		canon.Int(r.Rows), canon.Int(r.Cols), r.MaskIdentity,
		string(r.SupportStatus), r.SupportReason)
}

// ObservationStatus maps the terminal state to the Paper-2 vocabulary.
func (r AcquisitionResult) ObservationStatus() string {
	return r.State.Paper2Status()
}

// P statuses for a persistence job.
const (
	PAssessable    = "ASSESSABLE"
	PNotAssessable = "NOT_ASSESSABLE"
)

// AcquisitionSummary is the barrier accounting record for one acquisition.
type AcquisitionSummary struct {
	JobID             string        `json:"job_id"`
	AcquisitionID     string        `json:"acquisition_id"`
	Timestamp         string        `json:"timestamp"`
	State             TerminalState `json:"state"`
	FailureCode       string        `json:"failure_code"`
	ObservationStatus string        `json:"observation_status"`
}

// SeriesResult is the persisted corrected persistence outcome.
type SeriesResult struct {
	Series          SeriesIdentity       `json:"series"`
	JobID           string               `json:"job_id"`
	PStatus         string               `json:"p_status"`
	Reason          string               `json:"reason"`
	Paper2          paper2.Result        `json:"paper2_result"`
	Acquisitions    []AcquisitionSummary `json:"acquisitions"`
	CanonicalSHA256 string               `json:"canonical_sha256"`
}

// Report is the deterministic engine report. Timing lives only in Stats.
type Report struct {
	Series       []SeriesResult               `json:"series"`
	Acquisitions []AcquisitionSummary         `json:"acquisitions"`
	Results      map[string]AcquisitionResult `json:"results"`
}

type ioArtifact struct {
	Spec            AcquisitionSpec
	Power           [][]float64
	Valid           [][]bool
	SuppliedSupport support.Identity
	FailureCode     string
	Retries         int
	SARQueueWaitNS  int64
	ComputeEnqueue  int64
}
