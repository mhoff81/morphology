package engine

import (
	"context"
	"strings"
	"sync"
	"testing"

	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

type internalStore struct {
	mu          sync.Mutex
	checkpoints map[string][]byte
}

func newInternalStore() *internalStore {
	return &internalStore{checkpoints: map[string][]byte{}}
}

func (s *internalStore) WriteImmutable(context.Context, string, []byte) error { return nil }
func (s *internalStore) ReadArtifact(context.Context, string) ([]byte, error) {
	return nil, ErrArtifactExists
}
func (s *internalStore) WriteCheckpoint(_ context.Context, jobID string, data []byte) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.checkpoints[jobID] = append([]byte(nil), data...)
	return nil
}
func (s *internalStore) ReadCheckpoint(_ context.Context, jobID string) ([]byte, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	data, ok := s.checkpoints[jobID]
	if !ok {
		return nil, ErrCheckpointAbsent
	}
	return data, nil
}

func internalSpec() AcquisitionSpec {
	annotation := strings.Repeat("a", 64)
	geometry := strings.Repeat("b", 64)
	identity := AcquisitionIdentity{
		AssetID: "asset", AcquisitionID: "acq", ChannelID: "ASC",
		SourceProductID: "product", ProcessingContractVersion: "proc-1",
	}
	return AcquisitionSpec{
		Identity:        identity,
		Series:          SeriesIdentity{AssetID: "asset", ChannelID: "ASC", SeriesID: "s", PersistenceContractVersion: "persist-1"},
		Timestamp:       "2020-01-01",
		AssetGeometryID: "geom",
		RegistrationID:  "reg",
		SProfile:        paper2.BautzenProfileID,
		ReferenceContext: paper2.ReferenceContext{
			AssetID: "asset", AssetGeometryVersion: "geom", AcquisitionID: "acq",
			AnnotationSHA256: annotation, MeasurementSupportID: "proj|acq",
			CoordinateSystem: "native-chip-row-col",
		},
		ExpectedSupport: support.Identity{
			ContractVersion: support.SupportContractVersion, AssetID: "asset",
			AssetGeometryID: "geom", AcquisitionID: "acq", ChannelID: "ASC",
			SourceProductID: "product", AnnotationSHA256: annotation,
			AnnotationGeometrySHA256: geometry, RelativeOrbit: "REL_1",
			Polarization: "VV", BurstContext: "burst", WindowOriginLine: 0,
			WindowOriginBin: 0, WindowWidth: 9, WindowHeight: 9,
			SupportCellsSHA256: strings.Repeat("c", 64), SupportCellCount: 81,
			SupportID: "proj|acq", SupportSHA256: strings.Repeat("d", 64),
			RegistrationID: "reg",
		},
	}
}

func successResult(spec AcquisitionSpec, supplied support.Identity) AcquisitionResult {
	reference := paper2.BautzenReference(spec.ExpectedSupport.WindowHeight,
		spec.ExpectedSupport.WindowWidth, spec.ReferenceContext)
	return AcquisitionResult{
		Identity: spec.Identity, Series: spec.Series, Timestamp: spec.Timestamp,
		AssetGeometryID: spec.AssetGeometryID, RegistrationID: spec.RegistrationID,
		State: StateSuccessNonempty,
		S: paper2.SResult{Status: paper2.SDefined,
			ReferenceGeometryID:      reference.ReferenceGeometryID,
			ReferenceGeometrySHA256:  reference.ReferenceGeometrySHA256,
			ReferenceContractVersion: reference.ReferenceContractVersion,
			ReferenceCategory:        reference.Category},
		SProfile: paper2.BautzenProfileID,
		Rows:     9, Cols: 9, SuppliedSupport: supplied,
		SupportStatus: support.StatusValidated, SupportReason: support.ReasonOK,
	}
}

func TestCheckpointTamperDetected(t *testing.T) {
	spec := internalSpec()
	checkpoint := NewCheckpoint(spec, successResult(spec, spec.ExpectedSupport))
	if err := checkpoint.Verify(); err != nil {
		t.Fatalf("fresh checkpoint invalid: %v", err)
	}
	checkpoint.ResultHash = "tampered"
	if err := checkpoint.Verify(); err == nil {
		t.Fatal("tampered output hash accepted")
	}
	checkpoint = NewCheckpoint(spec, successResult(spec, spec.ExpectedSupport))
	checkpoint.CheckpointSHA256 = "tampered"
	if err := checkpoint.Verify(); err == nil {
		t.Fatal("tampered checkpoint self-hash accepted")
	}
}

func TestResumeCannotBypassSupportValidation(t *testing.T) {
	spec := internalSpec()
	mismatched := spec.ExpectedSupport
	mismatched.WindowOriginLine = 99
	result := successResult(spec, mismatched)
	checkpoint := NewCheckpoint(spec, result)
	data, err := marshalCheckpoint(checkpoint)
	if err != nil {
		t.Fatalf("marshal: %v", err)
	}
	store := newInternalStore()
	if err := store.WriteCheckpoint(context.Background(), spec.Identity.JobID(), data); err != nil {
		t.Fatalf("write checkpoint: %v", err)
	}
	eng := &Engine{Config: DefaultConfig(), Store: store, Stats: &Stats{}}
	if _, ok := eng.resume(context.Background(), spec); ok {
		t.Fatal("resume bypassed acquisition-context support validation")
	}
}

func TestResumeRejectsStaleContract(t *testing.T) {
	spec := internalSpec()
	result := successResult(spec, spec.ExpectedSupport)
	checkpoint := NewCheckpoint(spec, result)
	checkpoint.ContractVersion = "proc-0"
	checkpoint.CheckpointSHA256 = checkpointDigest(checkpoint)
	data, err := marshalCheckpoint(checkpoint)
	if err != nil {
		t.Fatalf("marshal: %v", err)
	}
	store := newInternalStore()
	_ = store.WriteCheckpoint(context.Background(), spec.Identity.JobID(), data)
	eng := &Engine{Config: DefaultConfig(), Store: store, Stats: &Stats{}}
	if _, ok := eng.resume(context.Background(), spec); ok {
		t.Fatal("stale contract checkpoint accepted")
	}
}
