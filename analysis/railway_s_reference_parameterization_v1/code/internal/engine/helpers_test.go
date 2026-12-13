package engine_test

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"os"
	"sync"
	"sync/atomic"
	"testing"

	"railwaysref/internal/engine"
	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

type memStore struct {
	mu          sync.Mutex
	artifacts   map[string][]byte
	checkpoints map[string][]byte
}

func newMemStore() *memStore {
	return &memStore{artifacts: map[string][]byte{}, checkpoints: map[string][]byte{}}
}

func (m *memStore) WriteImmutable(ctx context.Context, name string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	if existing, ok := m.artifacts[name]; ok {
		if bytes.Equal(existing, data) {
			return engine.ErrArtifactExists
		}
		return engine.ErrArtifactExists
	}
	m.artifacts[name] = append([]byte(nil), data...)
	return nil
}

func (m *memStore) ReadArtifact(ctx context.Context, name string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	data, ok := m.artifacts[name]
	if !ok {
		return nil, os.ErrNotExist
	}
	return append([]byte(nil), data...), nil
}

func (m *memStore) WriteCheckpoint(ctx context.Context, jobID string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	m.checkpoints[jobID] = append([]byte(nil), data...)
	return nil
}

func (m *memStore) ReadCheckpoint(ctx context.Context, jobID string) ([]byte, error) {
	if err := ctx.Err(); err != nil {
		return nil, err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	data, ok := m.checkpoints[jobID]
	if !ok {
		return nil, engine.ErrCheckpointAbsent
	}
	return append([]byte(nil), data...), nil
}

type testSource struct {
	fn      func(context.Context, engine.AcquisitionSpec) (engine.RawAcquisition, error)
	fetches atomic.Int64
	active  atomic.Int64
	peak    atomic.Int64
}

func (s *testSource) Fetch(ctx context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
	s.fetches.Add(1)
	value := s.active.Add(1)
	for {
		current := s.peak.Load()
		if value <= current || s.peak.CompareAndSwap(current, value) {
			break
		}
	}
	defer s.active.Add(-1)
	return s.fn(ctx, spec)
}

func sha64(seed string) string {
	digest := sha256.Sum256([]byte(seed))
	return hex.EncodeToString(digest[:])
}

func supportFor(asset, acquisition, channel, product, registration string) support.Identity {
	return support.Identity{
		ContractVersion:          support.SupportContractVersion,
		AssetID:                  asset,
		AssetGeometryID:          "geom-" + asset,
		AcquisitionID:            acquisition,
		ChannelID:                channel,
		SourceProductID:          product,
		AnnotationSHA256:         sha64("annotation-" + acquisition),
		AnnotationGeometrySHA256: sha64("annotation-geometry-" + acquisition),
		RelativeOrbit:            "REL_1",
		Polarization:             "VV",
		BurstContext:             "burst-1",
		WindowOriginLine:         0,
		WindowOriginBin:          0,
		WindowWidth:              9,
		WindowHeight:             9,
		SupportCellsSHA256:       sha64("cells-" + acquisition),
		SupportCellCount:         81,
		SupportID:                "proj|" + acquisition,
		SupportSHA256:            sha64("support-" + acquisition),
		RegistrationID:           registration,
	}
}

func makeSpec(asset, acquisition, channel, series, timestamp string) engine.AcquisitionSpec {
	product := "product-" + acquisition
	registration := "reg-" + asset
	return engine.AcquisitionSpec{
		Identity: engine.AcquisitionIdentity{
			AssetID: asset, AcquisitionID: acquisition, ChannelID: channel,
			SourceProductID: product, ProcessingContractVersion: "proc-1",
		},
		Series: engine.SeriesIdentity{
			AssetID: asset, ChannelID: channel, SeriesID: series,
			PersistenceContractVersion: "persist-1",
		},
		Timestamp:       timestamp,
		AssetGeometryID: "geom-" + asset,
		RegistrationID:  registration,
		ExpectedSupport: supportFor(asset, acquisition, channel, product, registration),
		SProfile:        paper2.BautzenProfileID,
		ReferenceContext: paper2.ReferenceContext{
			AssetID: asset, AssetGeometryVersion: "geom-" + asset,
			AcquisitionID:        acquisition,
			AnnotationSHA256:     sha64("annotation-" + acquisition),
			MeasurementSupportID: "support-" + acquisition,
			CoordinateSystem:     "native-chip-row-col",
		},
	}
}

func baseGrid(rows, cols int, fill float64) [][]float64 {
	grid := make([][]float64, rows)
	for r := range grid {
		grid[r] = make([]float64, cols)
		for c := range grid[r] {
			grid[r][c] = fill
		}
	}
	return grid
}

func nonemptyGrid() [][]float64 {
	grid := baseGrid(9, 9, 1.0)
	for r := 3; r <= 5; r++ {
		for c := 0; c <= 8; c++ {
			grid[r][c] = 2.0
		}
	}
	return grid
}

func emptyGrid() [][]float64 { return baseGrid(9, 9, 1.0) }

func ineligibleGrid() [][]float64 { return baseGrid(8, 8, 1.0) }

func matchingSource(grid func(engine.AcquisitionSpec) [][]float64) *testSource {
	return &testSource{fn: func(_ context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
		return engine.RawAcquisition{
			Power: grid(spec), Valid: nil,
			SuppliedSupport: spec.ExpectedSupport,
		}, nil
	}}
}

func mustEngine(t *testing.T, config engine.Config, source engine.Source, store engine.Store) *engine.Engine {
	t.Helper()
	eng, err := engine.New(config, source, store)
	if err != nil {
		t.Fatalf("new engine: %v", err)
	}
	return eng
}

func smallConfig() engine.Config {
	config := engine.DefaultConfig()
	config.SARWorkers = 2
	config.ComputeWorkers = 2
	config.PersistWorkers = 2
	config.QueueCapacity = 4
	config.MaxRetries = 3
	return config
}
