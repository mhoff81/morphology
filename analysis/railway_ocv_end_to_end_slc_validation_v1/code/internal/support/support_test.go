package support_test

import (
	"strings"
	"testing"

	"railwaysref/internal/support"
)

func sha(ch string) string { return strings.Repeat(ch, 64) }

func validIdentity() support.Identity {
	return support.Identity{
		ContractVersion:          support.SupportContractVersion,
		AssetID:                  "asset-1",
		AssetGeometryID:          sha("1"),
		AcquisitionID:            "acq-1",
		ChannelID:                "ch-ASC",
		SourceProductID:          "prod-1",
		AnnotationSHA256:         sha("2"),
		AnnotationGeometrySHA256: sha("3"),
		RelativeOrbit:            "REL_1",
		Polarization:             "VV",
		BurstContext:             "burst-1",
		WindowOriginLine:         100,
		WindowOriginBin:          200,
		WindowWidth:              9,
		WindowHeight:             9,
		SupportCellsSHA256:       sha("4"),
		SupportCellCount:         81,
		SupportID:                "proj|1",
		SupportSHA256:            sha("5"),
		RegistrationID:           "reg-1",
	}
}

func TestCorrectAnnotationAccepted(t *testing.T) {
	result := support.ValidateAcquisition(validIdentity(), validIdentity())
	if result.Status != support.StatusValidated {
		t.Fatalf("status %s reason %s", result.Status, result.Reason)
	}
}

func TestWrongAnnotationRejected(t *testing.T) {
	current := validIdentity()
	supplied := validIdentity()
	supplied.AnnotationSHA256 = sha("9")
	result := support.ValidateAcquisition(current, supplied)
	if result.Status != support.StatusMismatch || result.Reason != support.ReasonAnnotationSHA {
		t.Fatalf("status %s reason %s", result.Status, result.Reason)
	}
}

func TestSameSHAWithDifferentProjectionRejected(t *testing.T) {
	current := validIdentity()
	supplied := validIdentity()
	supplied.WindowOriginLine = 101
	if supplied.SupportID != current.SupportID || supplied.SupportSHA256 != current.SupportSHA256 {
		t.Fatal("test precondition: identifiers must match")
	}
	result := support.ValidateAcquisition(current, supplied)
	if result.Status != support.StatusMismatch {
		t.Fatalf("expected mismatch, got %s", result.Status)
	}
}

func TestMissingAnnotationRejected(t *testing.T) {
	current := validIdentity()
	supplied := validIdentity()
	supplied.AnnotationSHA256 = ""
	result := support.ValidateAcquisition(current, supplied)
	if result.Status != support.StatusMismatch || result.Reason != support.ReasonAnnotationInvalid {
		t.Fatalf("status %s reason %s", result.Status, result.Reason)
	}
}

func TestMissingAnnotationGeometryRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.AnnotationGeometrySHA256 = ""
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonAnnotationInvalid {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongNativeOriginRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.WindowOriginBin = 201
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonWindowOriginMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongWindowDimensionsRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.WindowWidth = 21
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonWindowSizeMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongPolarizationRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.Polarization = "VH"
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonPolarizationMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongRelativeOrbitRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.RelativeOrbit = "REL_2"
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonOrbitMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongSupportCellsRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.SupportCellsSHA256 = sha("8")
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonSupportCellsMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestWrongRegistrationRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.RegistrationID = "reg-2"
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Reason != support.ReasonRegistrationMismatch {
		t.Fatalf("reason %s", result.Reason)
	}
}

func TestStaleSupportRejected(t *testing.T) {
	supplied := validIdentity()
	supplied.ContractVersion = "paper2-support/0"
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Status != support.StatusMismatch || result.Reason != support.ReasonStaleContract {
		t.Fatalf("status %s reason %s", result.Status, result.Reason)
	}
}

func TestLegacyReadableButCannotBypassValidation(t *testing.T) {
	supplied := validIdentity()
	supplied.Legacy = true
	result := support.ValidateAcquisition(validIdentity(), supplied)
	if result.Status != support.StatusMismatch || result.Reason != support.ReasonLegacyUnvalidated {
		t.Fatalf("status %s reason %s", result.Status, result.Reason)
	}
	if !support.ValidateRequiresFullContext() {
		t.Fatal("full-context validation must be required")
	}
}

func TestValidationDoesNotMutateFrozenHashes(t *testing.T) {
	current := validIdentity()
	supplied := validIdentity()
	supportSHA := supplied.SupportSHA256
	supportID := supplied.SupportID
	_ = support.ValidateAcquisition(current, supplied)
	if supplied.SupportSHA256 != supportSHA || supplied.SupportID != supportID {
		t.Fatal("validation mutated frozen support identity")
	}
}
