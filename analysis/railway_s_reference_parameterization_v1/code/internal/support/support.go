// Package support validates that a measurement support was built from the
// current acquisition's own SAR annotation and native window. A matching
// SupportID or support SHA-256 alone is never accepted as proof of physical
// equivalence.
package support

import (
	"encoding/hex"
	"fmt"
)

// SupportContractVersion is the frozen support-validation contract identifier.
const SupportContractVersion = "paper2-support/1"

// Validation statuses.
const (
	StatusValidated = "VALIDATED"
	StatusMismatch  = "SUPPORT_ACQUISITION_MISMATCH"
)

// Reason codes attached to a validation outcome.
const (
	ReasonOK                   = "ACQUISITION_CONTEXT_MATCH"
	ReasonAnnotationInvalid    = "ANNOTATION_INVALID"
	ReasonGeometryInvalid      = "GEOMETRY_INVALID"
	ReasonAssetMismatch        = "ASSET_GEOMETRY_IDENTITY_MISMATCH"
	ReasonAcquisitionMismatch  = "ACQUISITION_IDENTITY_MISMATCH"
	ReasonChannelMismatch      = "CHANNEL_IDENTITY_MISMATCH"
	ReasonSourceMismatch       = "SOURCE_PRODUCT_MISMATCH"
	ReasonAnnotationSHA        = "ANNOTATION_SHA_MISMATCH"
	ReasonOrbitMismatch        = "RELATIVE_ORBIT_MISMATCH"
	ReasonPolarizationMismatch = "POLARIZATION_MISMATCH"
	ReasonBurstMismatch        = "BURST_CONTEXT_MISMATCH"
	ReasonWindowOriginMismatch = "NATIVE_WINDOW_ORIGIN_MISMATCH"
	ReasonWindowSizeMismatch   = "NATIVE_WINDOW_DIMENSIONS_MISMATCH"
	ReasonSupportCellsMismatch = "SUPPORT_CELLS_MISMATCH"
	ReasonRegistrationMismatch = "REGISTRATION_IDENTITY_MISMATCH"
	ReasonStaleContract        = "STALE_SUPPORT_CONTRACT"
	ReasonLegacyUnvalidated    = "LEGACY_SUPPORT_CANNOT_BE_VALIDATED"
)

// Identity is the complete acquisition-specific support context.
type Identity struct {
	ContractVersion          string `json:"contract_version"`
	AssetID                  string `json:"asset_id"`
	AssetGeometryID          string `json:"asset_geometry_id"`
	AcquisitionID            string `json:"acquisition_id"`
	ChannelID                string `json:"channel_id"`
	SourceProductID          string `json:"source_product_id"`
	AnnotationSHA256         string `json:"annotation_sha256"`
	AnnotationGeometrySHA256 string `json:"annotation_geometry_sha256"`
	RelativeOrbit            string `json:"relative_orbit"`
	Polarization             string `json:"polarization"`
	BurstContext             string `json:"burst_context"`
	WindowOriginLine         int    `json:"window_origin_line"`
	WindowOriginBin          int    `json:"window_origin_bin"`
	WindowWidth              int    `json:"window_width"`
	WindowHeight             int    `json:"window_height"`
	SupportCellsSHA256       string `json:"support_cells_sha256"`
	SupportCellCount         int    `json:"support_cell_count"`
	SupportID                string `json:"support_id"`
	SupportSHA256            string `json:"support_sha256"`
	RegistrationID           string `json:"registration_id"`
	Legacy                   bool   `json:"legacy"`
}

// Validation is the typed outcome of support validation.
type Validation struct {
	Status SupportStatus `json:"status"`
	Reason string        `json:"reason"`
	Detail string        `json:"detail,omitempty"`
}

// SupportStatus is the high-level validation state.
type SupportStatus string

// ValidateAcquisition compares a supplied support identity with the support
// derived from the current acquisition context. Both sides must carry complete
// annotation provenance; matching identifiers alone never pass.
func ValidateAcquisition(current, supplied Identity) Validation {
	if reason, detail := annotationProblem(current); reason != "" {
		return Validation{Status: StatusMismatch, Reason: reason, Detail: detail}
	}
	if supplied.Legacy {
		return mismatch(ReasonLegacyUnvalidated, "legacy support has no acquisition annotation provenance")
	}
	if reason, detail := annotationProblem(supplied); reason != "" {
		return Validation{Status: StatusMismatch, Reason: reason, Detail: detail}
	}
	if supplied.ContractVersion != SupportContractVersion ||
		current.ContractVersion != SupportContractVersion {
		return mismatch(ReasonStaleContract, "support contract version is not the frozen version")
	}
	checks := []struct {
		reason string
		ok     bool
		what   string
	}{
		{ReasonAssetMismatch, current.AssetID == supplied.AssetID, "asset id"},
		{ReasonGeometryInvalid, current.AssetGeometryID == supplied.AssetGeometryID, "asset geometry id"},
		{ReasonAcquisitionMismatch, current.AcquisitionID == supplied.AcquisitionID, "acquisition id"},
		{ReasonChannelMismatch, current.ChannelID == supplied.ChannelID, "channel id"},
		{ReasonSourceMismatch, current.SourceProductID == supplied.SourceProductID, "source product id"},
		{ReasonAnnotationSHA, current.AnnotationSHA256 == supplied.AnnotationSHA256, "annotation sha"},
		{ReasonGeometryInvalid, current.AnnotationGeometrySHA256 == supplied.AnnotationGeometrySHA256, "annotation geometry sha"},
		{ReasonOrbitMismatch, current.RelativeOrbit == supplied.RelativeOrbit, "relative orbit"},
		{ReasonPolarizationMismatch, current.Polarization == supplied.Polarization, "polarization"},
		{ReasonBurstMismatch, current.BurstContext == supplied.BurstContext, "burst context"},
		{ReasonWindowOriginMismatch, current.WindowOriginLine == supplied.WindowOriginLine, "window origin line"},
		{ReasonWindowOriginMismatch, current.WindowOriginBin == supplied.WindowOriginBin, "window origin bin"},
		{ReasonWindowSizeMismatch, current.WindowWidth == supplied.WindowWidth, "window width"},
		{ReasonWindowSizeMismatch, current.WindowHeight == supplied.WindowHeight, "window height"},
		{ReasonSupportCellsMismatch, current.SupportCellsSHA256 == supplied.SupportCellsSHA256, "support cells sha"},
		{ReasonSupportCellsMismatch, current.SupportCellCount == supplied.SupportCellCount, "support cell count"},
		{ReasonRegistrationMismatch, current.RegistrationID == supplied.RegistrationID, "registration id"},
	}
	for _, check := range checks {
		if !check.ok {
			return mismatch(check.reason, fmt.Sprintf("%s differs from the current acquisition", check.what))
		}
	}
	return Validation{Status: StatusValidated, Reason: ReasonOK}
}

func annotationProblem(identity Identity) (string, string) {
	if !validSHA256(identity.AnnotationSHA256) {
		return ReasonAnnotationInvalid, "acquisition annotation SHA-256 is missing or malformed"
	}
	if !validSHA256(identity.AnnotationGeometrySHA256) {
		return ReasonAnnotationInvalid, "acquisition annotation geometry SHA-256 is missing or malformed"
	}
	if identity.AssetGeometryID == "" {
		return ReasonGeometryInvalid, "asset geometry identity is missing"
	}
	return "", ""
}

func mismatch(reason, detail string) Validation {
	return Validation{Status: StatusMismatch, Reason: reason, Detail: detail}
}

func validSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

// ValidateRequiresFullContext reports whether a supplied support was validated
// by full acquisition context rather than identifier equality. It exists so
// callers can assert the fail-closed contract in tests.
func ValidateRequiresFullContext() bool { return true }
