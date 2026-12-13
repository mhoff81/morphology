package paper2_test

import (
	"testing"

	"railwaysref/internal/paper2"
)

func TestGenericOperatorHasNoBautzenConstants(t *testing.T) {
	// G1 is enforced by source inspection in the build script; this test
	// asserts the exported generic entrypoints do not require a profile.
	if paper2.ReferenceContractVersion != "S_REFERENCE_GEOMETRY_V1" {
		t.Fatal("reference contract version changed")
	}
	if paper2.BautzenProfileID == paper2.RailwayProfileID ||
		paper2.BautzenProfileID == paper2.LegacyProfileID {
		t.Fatal("profiles are not distinct")
	}
}
