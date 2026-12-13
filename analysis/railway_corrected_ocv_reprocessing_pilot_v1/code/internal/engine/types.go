package engine

import (
	"context"

	"railwaysref/internal/canon"
	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

// CarriedDimensions are frozen non-S OCV quantities supplied by the caller and
// passed through unchanged. The engine does not recompute them.
type CarriedDimensions struct {
	A      *float64 `json:"A,omitempty"`
	D      *float64 `json:"D,omitempty"`
	F      *float64 `json:"F,omitempty"`
	Gamma2 *float64 `json:"gamma2,omitempty"`
	P      *float64 `json:"P,omitempty"`
}

// AcquisitionSpec is one bounded acquisition job input. SProfile must be an
// explicit profile; there is no default.
type AcquisitionSpec struct {
	Identity          AcquisitionIdentity       `json:"identity"`
	Series            SeriesIdentity            `json:"series"`
	Timestamp         string                    `json:"timestamp"`
	AssetGeometryID   string                    `json:"asset_geometry_id"`
	RegistrationID    string                    `json:"registration_id"`
	ExpectedSupport   support.Identity          `json:"expected_support"`
	SProfile          string                    `json:"s_profile"`
	Reference         *paper2.ReferenceGeometry `json:"reference,omitempty"`
	ReferenceContext  paper2.ReferenceContext   `json:"reference_context"`
	CompatibilityMode bool                      `json:"compatibility_mode"`
}

// RawAcquisition is the bounded SAR retrieval and annotation result.
type RawAcquisition struct {
	Power           [][]float64       `json:"power"`
	Valid           [][]bool          `json:"valid"`
	SuppliedSupport support.Identity  `json:"supplied_support"`
	SupportMask     [][]bool          `json:"support_mask,omitempty"`
	QualifiedMask   [][]int           `json:"qualified_mask,omitempty"`
	Carried         CarriedDimensions `json:"carried_dimensions"`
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
	S               paper2.SResult        `json:"s"`
	SProfile        string                `json:"s_profile"`
	QualifiedMask   [][]int               `json:"qualified_mask,omitempty"`
	Carried         CarriedDimensions     `json:"carried_dimensions"`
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
		string(r.State), r.FailureCode, r.Reason, r.S.Status, r.S.Reason, shiftValue,
		r.S.ReferenceGeometryID, r.S.ReferenceGeometrySHA256,
		r.S.ReferenceContractVersion, string(r.S.ReferenceCategory), r.SProfile,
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
	SupportMask     [][]bool
	QualifiedMask   [][]int
	Carried         CarriedDimensions
	SuppliedSupport support.Identity
	FailureCode     string
	Retries         int
	SARQueueWaitNS  int64
	ComputeEnqueue  int64
}
