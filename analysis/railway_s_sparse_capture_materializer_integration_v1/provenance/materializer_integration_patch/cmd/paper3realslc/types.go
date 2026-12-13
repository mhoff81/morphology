package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
)

const (
	planSchema    = "paper3-real-slc-materialization-plan/1"
	resultsSchema = "paper3-real-slc-materialization-results/1"
	replaySchema  = "paper3-real-slc-replay-report/1"

	statusMaterialized = "MATERIALIZED"
	statusPartial      = "PARTIAL"
	statusReplayPass   = "PASS"
	statusReplayFail   = "FAIL"

	pPendingCompatibleSeries = "PENDING_COMPATIBLE_SERIES"
)

// GeometryLine is one lon/lat line component.
type GeometryLine [][2]float64

// GeometryPayload is a canonical MultiLineString payload.
type GeometryPayload struct {
	Type  string         `json:"type"`
	Lines []GeometryLine `json:"lines"`
}

// PlanObservation is one frozen Paper-3 observation to measure.
type PlanObservation struct {
	AssetID               string          `json:"asset_id"`
	GeometryVersionID     string          `json:"geometry_version_id"`
	ObservationGeometryID string          `json:"observation_geometry_id"`
	AcquisitionID         string          `json:"acquisition_id"`
	AcquisitionTime       string          `json:"acquisition_time"`
	GeometrySHA256        string          `json:"geometry_sha256"`
	Geometry              GeometryPayload `json:"geometry"`
}

// PlanBurst is one frozen source requirement and its observations.
type PlanBurst struct {
	BurstID               string            `json:"burst_id"`
	RequirementID         string            `json:"requirement_id"`
	Subswath              string            `json:"subswath"`
	Polarization          string            `json:"polarization"`
	ObservationGeometryID string            `json:"observation_geometry_id"`
	OrbitDirection        string            `json:"orbit_direction"`
	RelativeOrbit         uint16            `json:"relative_orbit"`
	Observations          []PlanObservation `json:"observations"`
}

// MaterializationPlan is the frozen Paper-3 real-SLC materialization input.
type MaterializationPlan struct {
	Schema               string      `json:"schema"`
	TenantID             string      `json:"tenant_id"`
	SourceProductID      string      `json:"source_product_id"`
	SourceProductName    string      `json:"source_product_name"`
	SourceProductRoot    string      `json:"source_product_root"`
	ProductContentLength int64       `json:"product_content_length"`
	Provider             string      `json:"provider"`
	ProfileID            string      `json:"profile_id"`
	ProfileVersion       string      `json:"profile_version"`
	Bursts               []PlanBurst `json:"bursts"`
}

func loadPlan(path string) (MaterializationPlan, error) {
	payload, err := os.ReadFile(filepath.Clean(path))
	if err != nil {
		return MaterializationPlan{}, fmt.Errorf("read plan: %w", err)
	}
	var plan MaterializationPlan
	if err := json.Unmarshal(payload, &plan); err != nil {
		return MaterializationPlan{}, fmt.Errorf("parse plan: %w", err)
	}
	if plan.Schema != planSchema {
		return MaterializationPlan{}, fmt.Errorf("unexpected plan schema %q", plan.Schema)
	}
	if plan.SourceProductID == "" || plan.SourceProductRoot == "" ||
		plan.TenantID == "" || len(plan.Bursts) == 0 {
		return MaterializationPlan{}, fmt.Errorf("plan identity is incomplete")
	}
	return plan, nil
}

// SourceFile is one retrieved source object.
type SourceFile struct {
	Path   string `json:"path"`
	Role   string `json:"role"`
	SHA256 string `json:"sha256"`
	Bytes  int64  `json:"bytes"`
}

// SourceProvenance is the actual retrieved source content identity.
type SourceProvenance struct {
	SourceProductID           string       `json:"source_product_id"`
	SourceProductName         string       `json:"source_product_name"`
	Provider                  string       `json:"provider"`
	ProductContentLength      int64        `json:"product_content_length"`
	RetrievedBytes            int64        `json:"retrieved_bytes"`
	RetrievedSourceSHA256     string       `json:"retrieved_source_sha256"`
	InventoryIdentitySHA256   string       `json:"inventory_identity_sha256,omitempty"`
	SourceProvenanceScope     string       `json:"source_provenance_scope"`
	RetrievalDownloads        int          `json:"retrieval_downloads"`
	Files                     []SourceFile `json:"files"`
	SourceRetrieved           bool         `json:"source_retrieved"`
	SLCBytesAfterEviction     int64        `json:"slc_bytes_after_eviction"`
	StagingPathInCanonicalIDs bool         `json:"staging_path_in_canonical_ids"`
}

// BurstResult is one reconciled burst extraction.
type BurstResult struct {
	BurstID              string `json:"burst_id"`
	RequirementID        string `json:"requirement_id"`
	CatalogueAzimuthTime string `json:"catalogue_azimuth_time"`
	LineStart            int    `json:"line_start"`
	LineCount            int    `json:"line_count"`
	SampleStart          int    `json:"sample_start"`
	SampleCount          int    `json:"sample_count"`
	RasterLines          int    `json:"raster_lines"`
	RasterBins           int    `json:"raster_bins"`
	ComplexWindowBytes   int64  `json:"complex_window_bytes"`
	ComplexWindowSHA256  string `json:"complex_window_sha256"`
	ComplexWindowEvicted bool   `json:"complex_window_evicted"`
	ObservationCount     int    `json:"observation_count"`
	Status               string `json:"status"`
	Limitation           string `json:"limitation,omitempty"`
}

// SupportCell is one window-local support cell.
type SupportCell struct {
	Row int `json:"row"`
	Col int `json:"col"`
}

// ObservationResult is one reconciled Paper-3 observation.
type ObservationResult struct {
	AssetID                    string   `json:"asset_id"`
	GeometryVersionID          string   `json:"geometry_version_id"`
	ObservationGeometryID      string   `json:"observation_geometry_id"`
	AcquisitionID              string   `json:"acquisition_id"`
	AcquisitionTime            string   `json:"acquisition_time"`
	RequirementID              string   `json:"requirement_id"`
	BurstID                    string   `json:"burst_id"`
	Subswath                   string   `json:"subswath"`
	Polarization               string   `json:"polarization"`
	OrbitDirection             string   `json:"orbit_direction"`
	RelativeOrbit              uint16   `json:"relative_orbit"`
	GeometrySHA256             string   `json:"geometry_sha256"`
	GeolocationID              string   `json:"geolocation_id,omitempty"`
	GeolocationSHA256          string   `json:"geolocation_sha256,omitempty"`
	GeolocationPath            string   `json:"geolocation_path,omitempty"`
	WindowSpecificationID      string   `json:"window_specification_id,omitempty"`
	WindowSpecificationSHA256  string   `json:"window_specification_sha256,omitempty"`
	WindowSpecificationPath    string   `json:"window_specification_path,omitempty"`
	SupportID                  string   `json:"support_id,omitempty"`
	SupportStatus              string   `json:"support_status"`
	SupportCellCount           int      `json:"support_cell_count"`
	SupportSHA256              string   `json:"support_sha256,omitempty"`
	SupportPath                string   `json:"support_path,omitempty"`
	MaskStatus                 string   `json:"mask_status"`
	MaskCellCount              int      `json:"mask_cell_count"`
	MaskSHA256                 string   `json:"mask_sha256,omitempty"`
	MaskPath                   string   `json:"mask_path,omitempty"`
	NMasked                    *int     `json:"n_masked,omitempty"`
	SSRe                       *float64 `json:"ss_re,omitempty"`
	SSIm                       *float64 `json:"ss_im,omitempty"`
	SSAbs2                     *float64 `json:"ss_abs2,omitempty"`
	SufficientStatisticsSHA256 string   `json:"sufficient_statistics_sha256,omitempty"`
	Gamma2                     *float64 `json:"Gamma2,omitempty"`
	P                          *float64 `json:"P,omitempty"`
	PStatus                    string   `json:"P_status"`
	D                          *float64 `json:"D,omitempty"`
	F                          *int     `json:"F,omitempty"`
	A                          *int     `json:"A,omitempty"`
	S                          *float64 `json:"S,omitempty"`
	OCVStatus                  string   `json:"OCV_status"`
	OCVSHA256                  string   `json:"OCV_sha256,omitempty"`
	OCVPath                    string   `json:"OCV_path,omitempty"`
	ReadinessStatus            string   `json:"readiness_status"`
	TypedLimitation            string   `json:"typed_limitation,omitempty"`

	SparseEvidenceStatus     string `json:"sparse_evidence_status,omitempty"`
	SparseEvidenceID         string `json:"sparse_evidence_id,omitempty"`
	SparseEvidenceSHA256     string `json:"sparse_evidence_sha256,omitempty"`
	SparseEvidenceBytes      int64  `json:"sparse_evidence_bytes,omitempty"`
	SparseEvidenceCells      int    `json:"sparse_evidence_cells,omitempty"`
	SparseEvidenceError      string `json:"sparse_evidence_error,omitempty"`
	SparseEvidenceValidation string `json:"sparse_evidence_validation,omitempty"`

	Reproduction Reproduction `json:"reproduction"`
}

// Reproduction records the first (pre-eviction) reproduction gate.
type Reproduction struct {
	Applicable bool `json:"applicable"`
	APass      bool `json:"A_pass"`
	DPass      bool `json:"D_pass"`
	FPass      bool `json:"F_pass"`
	SPass      bool `json:"S_pass"`
	Gamma2Pass bool `json:"gamma2_pass"`
	MaskPass   bool `json:"mask_hash_pass"`
	SSPass     bool `json:"sufficient_statistics_hash_pass"`
}

// Counts reconciles the product fan-out.
type Counts struct {
	SourceProductsExpected       int   `json:"source_products_expected"`
	SourceProductsRetrieved      int   `json:"source_products_retrieved"`
	SourceRequirementsExpected   int   `json:"source_requirements_expected"`
	SourceRequirementsReconciled int   `json:"source_requirements_reconciled"`
	ObservationsExpected         int   `json:"observations_expected"`
	ObservationsReconciled       int   `json:"observations_reconciled"`
	GeolocationArtifacts         int   `json:"real_geolocation_artifacts"`
	WindowSpecifications         int   `json:"window_specifications"`
	TemporaryComplexWindows      int   `json:"temporary_complex_windows_materialized"`
	ProjectedSupports            int   `json:"real_projected_supports"`
	SupportAvailable             int   `json:"support_available"`
	OCVMasks                     int   `json:"real_ocv_masks"`
	OCVAvailable                 int   `json:"ocv_available"`
	NoQualifiedEcho              int   `json:"no_qualified_echo"`
	NotAssessable                int   `json:"not_assessable"`
	AReproductionsPass           int   `json:"a_reproductions_pass"`
	DReproductionsPass           int   `json:"d_reproductions_pass"`
	FReproductionsPass           int   `json:"f_reproductions_pass"`
	SReproductionsPass           int   `json:"s_reproductions_pass"`
	Gamma2ReproductionsPass      int   `json:"gamma2_reproductions_pass"`
	PReproductionsPass           int   `json:"p_reproductions_pass"`
	PPendingCompatibleSeries     int   `json:"p_pending_compatible_series"`
	OCVHashReproductionsPass     int   `json:"ocv_hash_reproductions_pass"`
	ComplexWindowBytesEvicted    int64 `json:"complex_window_bytes_after_eviction"`
	SLCBytesAfterEviction        int64 `json:"slc_bytes_after_eviction"`
	ReplayDownloads              int   `json:"replay_downloads"`
	DatabaseReads                int   `json:"database_reads"`
	DatabaseWrites               int   `json:"database_writes"`
}

// Results is the deterministic materialization summary.
type Results struct {
	Schema                       string              `json:"schema"`
	Status                       string              `json:"status"`
	SufficientStatisticsContract string              `json:"sufficient_statistics_contract"`
	Source                       SourceProvenance    `json:"source"`
	Bursts                       []BurstResult       `json:"bursts"`
	Observations                 []ObservationResult `json:"observations"`
	Counts                       Counts              `json:"counts"`
	Database                     map[string]int      `json:"database"`
	Temporary                    map[string]int64    `json:"temporary"`
	Permanent                    map[string]int64    `json:"permanent"`
}

// ReplayObservation is one artifact-only reproduction outcome.
type ReplayObservation struct {
	AssetID                          string `json:"asset_id"`
	AcquisitionID                    string `json:"acquisition_id"`
	ObservationGeometryID            string `json:"observation_geometry_id"`
	OCVStatus                        string `json:"OCV_status"`
	Applicable                       bool   `json:"applicable"`
	GeolocationHashPass              bool   `json:"geolocation_hash_pass"`
	WindowSpecHashPass               bool   `json:"window_spec_hash_pass"`
	MaskHashPass                     bool   `json:"mask_hash_pass"`
	SupportLinkPass                  bool   `json:"support_link_pass"`
	SSHashPass                       bool   `json:"sufficient_statistics_hash_pass"`
	APass                            bool   `json:"A_pass"`
	DPass                            bool   `json:"D_pass"`
	FPass                            bool   `json:"F_pass"`
	SPass                            bool   `json:"S_pass"`
	Gamma2Pass                       bool   `json:"gamma2_pass"`
	OCVHashPass                      bool   `json:"ocv_hash_pass"`
	PPass                            bool   `json:"p_pass,omitempty"`
	PStatus                          string `json:"p_status,omitempty"`
	PersistenceContributingSetSHA256 string `json:"persistence_contributing_set_sha256,omitempty"`
	Overall                          string `json:"overall"`
	Limitation                       string `json:"limitation,omitempty"`
}

// ReplayReport is the artifact-only replay result.
type ReplayReport struct {
	Schema         string              `json:"schema"`
	Status         string              `json:"status"`
	Observations   []ReplayObservation `json:"observations"`
	Counts         map[string]int      `json:"counts"`
	Downloads      int                 `json:"replay_downloads"`
	DatabaseReads  int                 `json:"database_reads"`
	DatabaseWrites int                 `json:"database_writes"`
}

func writeJSON(path string, value any) error {
	if err := os.MkdirAll(filepath.Dir(filepath.Clean(path)), 0o750); err != nil {
		return fmt.Errorf("create directory: %w", err)
	}
	payload, err := json.MarshalIndent(value, "", "  ")
	if err != nil {
		return fmt.Errorf("encode json: %w", err)
	}
	payload = append(payload, '\n')
	staged := filepath.Clean(path) + ".tmp"
	if err := os.WriteFile(staged, payload, 0o640); err != nil {
		return fmt.Errorf("write json: %w", err)
	}
	return os.Rename(staged, filepath.Clean(path))
}
