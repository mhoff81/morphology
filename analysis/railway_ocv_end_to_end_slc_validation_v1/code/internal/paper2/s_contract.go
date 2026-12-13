package paper2

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
)

// S result statuses. NOT_ASSESSABLE is a first-class status, never zero.
const (
	SDefined                   = "DEFINED"
	SNoQualifiedEcho           = "NO_QUALIFIED_ECHO"
	SNotAssessable             = "NOT_ASSESSABLE"
	SMissingBandSupport        = "MISSING_BAND_SUPPORT"
	SInvalidMeasurementSupport = "INVALID_MEASUREMENT_SUPPORT"
	SInvalidInput              = "INVALID_INPUT"
)

// Typed S reasons. A NOT_ASSESSABLE result always carries one of these.
const (
	ReasonReferenceNotEstablished    = "REFERENCE_GEOMETRY_NOT_ESTABLISHED"
	ReasonReferenceOutsideSupport    = "REFERENCE_OUTSIDE_SUPPORT"
	ReasonEmptyReferenceRegion       = "EMPTY_REFERENCE_REGION"
	ReasonAnnotationMismatch         = "ANNOTATION_SHA_MISMATCH"
	ReasonMeasurementSupportMismatch = "MEASUREMENT_SUPPORT_MISMATCH"
	ReasonAssetMismatch              = "ASSET_IDENTITY_MISMATCH"
	ReasonAcquisitionMismatch        = "ACQUISITION_IDENTITY_MISMATCH"
	ReasonCoordinateMismatch         = "COORDINATE_SYSTEM_MISMATCH"
	ReasonReferenceHashMismatch      = "REFERENCE_GEOMETRY_HASH_MISMATCH"
	ReasonReferenceInvalid           = "REFERENCE_GEOMETRY_INVALID"
	ReasonNoPeakCandidate            = "NO_REFERENCE_PEAK_CANDIDATE"
	ReasonLegacyNotAllowed           = "LEGACY_REFERENCE_NOT_ALLOWED"
	ReasonBautzenNotAllowed          = "BAUTZEN_REFERENCE_NOT_ALLOWED"
	ReasonContractMismatch           = "CONTRACT_MISMATCH"
	ReasonNoQualifiedEcho            = "NO_QUALIFIED_ECHO"
)

// ReferenceContractVersion is the frozen versioned reference-geometry contract.
const ReferenceContractVersion = "S_REFERENCE_GEOMETRY_V1"

// ReferenceCategory distinguishes reference-geometry classes. They are not
// interchangeable.
type ReferenceCategory string

const (
	CategoryAssetSpecific        ReferenceCategory = "ASSET_SPECIFIC_REFERENCE"
	CategoryAcquisitionProjected ReferenceCategory = "ACQUISITION_PROJECTED_REFERENCE"
	CategoryBautzen              ReferenceCategory = "BAUTZEN_REFERENCE"
	CategoryLegacy               ReferenceCategory = "LEGACY_REFERENCE"
)

// Region is an inclusive native-chip row/column rectangle.
type Region struct {
	Row0 int `json:"row0"`
	Row1 int `json:"row1"`
	Col0 int `json:"col0"`
	Col1 int `json:"col1"`
}

// Valid reports whether the rectangle is non-empty and ordered.
func (r Region) Valid() bool {
	return r.Row0 >= 0 && r.Col0 >= 0 && r.Row1 >= r.Row0 && r.Col1 >= r.Col0
}

// Empty reports whether the rectangle has no cells.
func (r Region) Empty() bool {
	return r.Row1 < r.Row0 || r.Col1 < r.Col0
}

// Cells enumerates the rectangle row-major.
func (r Region) Cells() [][2]int {
	cells := make([][2]int, 0, (r.Row1-r.Row0+1)*(r.Col1-r.Col0+1))
	for row := r.Row0; row <= r.Row1; row++ {
		for col := r.Col0; col <= r.Col1; col++ {
			cells = append(cells, [2]int{row, col})
		}
	}
	return cells
}

// ReferenceGeometry is the explicit S_REFERENCE_GEOMETRY_V1 payload.
type ReferenceGeometry struct {
	ReferenceGeometryID      string            `json:"reference_geometry_id"`
	AssetID                  string            `json:"asset_id"`
	AssetGeometryVersion     string            `json:"asset_geometry_version"`
	AcquisitionID            string            `json:"acquisition_id"`
	AnnotationSHA256         string            `json:"annotation_sha256"`
	MeasurementSupportID     string            `json:"measurement_support_id"`
	CoordinateSystem         string            `json:"coordinate_system"`
	Region                   Region            `json:"reference_region"`
	ReferenceRegionType      string            `json:"reference_region_type"`
	ReferenceGeometrySource  string            `json:"reference_geometry_source"`
	ReferenceContractVersion string            `json:"reference_contract_version"`
	ReferenceGeometrySHA256  string            `json:"reference_geometry_sha256"`
	Category                 ReferenceCategory `json:"reference_category"`
	Scope                    string            `json:"scope"`
	SubstructureID           string            `json:"substructure_id,omitempty"`
	ReferenceAnchor          string            `json:"reference_anchor,omitempty"`
	GeometricUncertainty     string            `json:"geometric_uncertainty,omitempty"`
	HeightReference          string            `json:"height_reference,omitempty"`
	SourceDocument           string            `json:"source_document,omitempty"`
}

// ReferenceContext is the acquisition-specific identity that a reference must
// match before S may be computed.
type ReferenceContext struct {
	AssetID              string `json:"asset_id"`
	AssetGeometryVersion string `json:"asset_geometry_version"`
	AcquisitionID        string `json:"acquisition_id"`
	AnnotationSHA256     string `json:"annotation_sha256"`
	MeasurementSupportID string `json:"measurement_support_id"`
	CoordinateSystem     string `json:"coordinate_system"`
}

// ReferenceValidation is the typed outcome of reference validation.
type ReferenceValidation struct {
	OK     bool   `json:"ok"`
	Reason string `json:"reason"`
	Detail string `json:"detail,omitempty"`
}

func invalid(reason, detail string) ReferenceValidation {
	return ReferenceValidation{OK: false, Reason: reason, Detail: detail}
}

// SealReference computes the canonical reference hash.
func SealReference(reference *ReferenceGeometry) {
	reference.ReferenceGeometrySHA256 = referenceDigest(*reference)
}

func referenceDigest(reference ReferenceGeometry) string {
	copy := reference
	copy.ReferenceGeometrySHA256 = ""
	data, _ := json.Marshal(copy)
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:])
}

// ValidateReference checks identity, provenance, coordinates and support
// containment. It never validates by array shape alone.
func ValidateReference(reference ReferenceGeometry, expected ReferenceContext,
	support [][]bool) ReferenceValidation {
	required := []struct{ name, value string }{
		{"reference_geometry_id", reference.ReferenceGeometryID},
		{"asset_id", reference.AssetID},
		{"asset_geometry_version", reference.AssetGeometryVersion},
		{"acquisition_id", reference.AcquisitionID},
		{"annotation_sha256", reference.AnnotationSHA256},
		{"measurement_support_id", reference.MeasurementSupportID},
		{"coordinate_system", reference.CoordinateSystem},
		{"reference_region_type", reference.ReferenceRegionType},
		{"reference_geometry_source", reference.ReferenceGeometrySource},
		{"reference_contract_version", reference.ReferenceContractVersion},
		{"reference_geometry_sha256", reference.ReferenceGeometrySHA256},
		{"scope", reference.Scope},
		{"reference_category", string(reference.Category)},
	}
	for _, field := range required {
		if field.value == "" {
			return invalid(ReasonReferenceInvalid, field.name+" is empty")
		}
	}
	switch reference.Category {
	case CategoryAssetSpecific, CategoryAcquisitionProjected, CategoryBautzen:
	case CategoryLegacy:
		return invalid(ReasonLegacyNotAllowed, "legacy reference is not a corrected S reference")
	default:
		return invalid(ReasonReferenceInvalid, "unknown reference category")
	}
	if reference.ReferenceContractVersion != ReferenceContractVersion {
		return invalid(ReasonContractMismatch, "reference contract version is not "+ReferenceContractVersion)
	}
	if reference.ReferenceGeometrySHA256 != referenceDigest(reference) {
		return invalid(ReasonReferenceHashMismatch, "reference geometry hash does not match its payload")
	}
	if reference.AssetID != expected.AssetID {
		return invalid(ReasonAssetMismatch, "asset identity differs from the acquisition")
	}
	if reference.AcquisitionID != expected.AcquisitionID {
		return invalid(ReasonAcquisitionMismatch, "acquisition identity differs")
	}
	if reference.AnnotationSHA256 != expected.AnnotationSHA256 {
		return invalid(ReasonAnnotationMismatch, "annotation SHA differs")
	}
	if reference.MeasurementSupportID != expected.MeasurementSupportID {
		return invalid(ReasonMeasurementSupportMismatch, "measurement support identity differs")
	}
	if reference.CoordinateSystem != expected.CoordinateSystem {
		return invalid(ReasonCoordinateMismatch, "coordinate system differs")
	}
	if !reference.Region.Valid() || reference.Region.Empty() {
		return invalid(ReasonEmptyReferenceRegion, "reference region is empty or malformed")
	}
	if support != nil {
		rows, cols := len(support), 0
		if rows > 0 {
			cols = len(support[0])
		}
		if reference.Region.Row1 >= rows || reference.Region.Col1 >= cols {
			return invalid(ReasonReferenceOutsideSupport, "reference region exceeds the support grid")
		}
		for _, cell := range reference.Region.Cells() {
			if !support[cell[0]][cell[1]] {
				return invalid(ReasonReferenceOutsideSupport,
					fmt.Sprintf("reference cell (%d,%d) is outside the eligible measurement support", cell[0], cell[1]))
			}
		}
	}
	return ReferenceValidation{OK: true}
}

// SInput is the generic S operator input. The qualified mask is authoritative
// and is not redefined here.
type SInput struct {
	QualifiedMask [][]int
	Intensity     [][]float64
	Support       [][]bool
	Reference     ReferenceGeometry
	Expected      ReferenceContext
}

// SResult is the generic S operator result.
type SResult struct {
	Status                   string            `json:"status"`
	Reason                   string            `json:"reason"`
	S                        *float64          `json:"S"`
	ReferenceGeometryID      string            `json:"reference_geometry_id,omitempty"`
	ReferenceGeometrySHA256  string            `json:"reference_geometry_sha256,omitempty"`
	ReferenceContractVersion string            `json:"reference_contract_version,omitempty"`
	ReferenceCategory        ReferenceCategory `json:"reference_category,omitempty"`
	Peak                     *[2]int           `json:"reference_peak,omitempty"`
	Centroid                 *[2]float64       `json:"centroid,omitempty"`
	NMasked                  int               `json:"n_masked"`
	Legacy                   bool              `json:"legacy"`
}
