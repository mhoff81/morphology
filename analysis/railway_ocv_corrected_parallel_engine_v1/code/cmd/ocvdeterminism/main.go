// Command ocvdeterminism runs the corrected engine twice over an identical
// synthetic population with different worker counts and input order and emits a
// timing-free digest of job identities, checkpoints, and series results.
package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"sort"
	"sync"

	"railwayocv/internal/engine"
	"railwayocv/internal/support"
)

type mapStore struct {
	mu          sync.Mutex
	artifacts   map[string][]byte
	checkpoints map[string][]byte
}

func newMapStore() *mapStore {
	return &mapStore{artifacts: map[string][]byte{}, checkpoints: map[string][]byte{}}
}

func (m *mapStore) WriteImmutable(ctx context.Context, name string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	m.artifacts[name] = append([]byte(nil), data...)
	return nil
}

func (m *mapStore) ReadArtifact(ctx context.Context, name string) ([]byte, error) {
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

func (m *mapStore) WriteCheckpoint(ctx context.Context, jobID string, data []byte) error {
	if err := ctx.Err(); err != nil {
		return err
	}
	m.mu.Lock()
	defer m.mu.Unlock()
	m.checkpoints[jobID] = append([]byte(nil), data...)
	return nil
}

func (m *mapStore) ReadCheckpoint(ctx context.Context, jobID string) ([]byte, error) {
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

type seriesDigest struct {
	JobID           string `json:"job_id"`
	PStatus         string `json:"p_status"`
	NUsed           int    `json:"n_used"`
	CanonicalSHA256 string `json:"canonical_sha256"`
}

type summary struct {
	Acquisitions    []string          `json:"acquisitions"`
	States          map[string]string `json:"states"`
	CheckpointSHA   map[string]string `json:"checkpoint_sha256"`
	Series          []seriesDigest    `json:"series"`
	AggregateDigest string            `json:"aggregate_digest"`
}

func main() {
	work := buildWork()
	first := run(config(1, 1, 1, 1), work)
	reversed := append([]engine.AcquisitionSpec(nil), work...)
	for i, j := 0, len(reversed)-1; i < j; i, j = i+1, j-1 {
		reversed[i], reversed[j] = reversed[j], reversed[i]
	}
	second := run(config(4, 8, 4, 8), reversed)
	report := map[string]any{
		"schema":        "railway-ocv-determinism/1",
		"population":    "SYNTHETIC_DETERMINISM_REPLAY",
		"first":         first,
		"second":        second,
		"digests_equal": first.AggregateDigest == second.AggregateDigest,
	}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(report); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}

func config(io, compute, persist, queue int) engine.Config {
	cfg := engine.DefaultConfig()
	cfg.SARWorkers, cfg.ComputeWorkers, cfg.PersistWorkers, cfg.QueueCapacity = io, compute, persist, queue
	cfg.MaxRetries = 0
	return cfg
}

func run(cfg engine.Config, specs []engine.AcquisitionSpec) summary {
	store := newMapStore()
	source := &sourceImpl{byAcq: map[string][][]float64{}}
	for _, spec := range specs {
		source.byAcq[spec.Identity.AcquisitionID] = gridFor(spec.Identity.AcquisitionID)
	}
	eng, err := engine.New(cfg, source, store)
	if err != nil {
		panic(err)
	}
	report, err := eng.Run(context.Background(), specs)
	if err != nil {
		panic(err)
	}
	result := summary{
		States:        map[string]string{},
		CheckpointSHA: map[string]string{},
	}
	for jobID, acq := range report.Results {
		result.Acquisitions = append(result.Acquisitions, jobID)
		result.States[jobID] = string(acq.State)
	}
	sort.Strings(result.Acquisitions)
	store.mu.Lock()
	for jobID, data := range store.checkpoints {
		digest := sha256.Sum256(data)
		result.CheckpointSHA[jobID] = hex.EncodeToString(digest[:])
	}
	store.mu.Unlock()
	for _, series := range report.Series {
		result.Series = append(result.Series, seriesDigest{
			JobID: series.JobID, PStatus: series.PStatus,
			NUsed: series.Paper2.NUsed, CanonicalSHA256: series.CanonicalSHA256,
		})
	}
	sort.Slice(result.Series, func(i, j int) bool { return result.Series[i].JobID < result.Series[j].JobID })
	data, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	digest := sha256.Sum256(data)
	result.AggregateDigest = hex.EncodeToString(digest[:])
	return result
}

type sourceImpl struct {
	byAcq map[string][][]float64
}

func (s *sourceImpl) Fetch(ctx context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
	if err := ctx.Err(); err != nil {
		return engine.RawAcquisition{}, err
	}
	grid, ok := s.byAcq[spec.Identity.AcquisitionID]
	if !ok {
		return engine.RawAcquisition{}, fmt.Errorf("unknown acquisition")
	}
	return engine.RawAcquisition{Power: grid, SuppliedSupport: spec.ExpectedSupport}, nil
}

func buildWork() []engine.AcquisitionSpec {
	specs := make([]engine.AcquisitionSpec, 0, 24)
	for i := 0; i < 24; i++ {
		asset := fmt.Sprintf("asset-%02d", i%4)
		acquisition := fmt.Sprintf("acq-%03d", i)
		series := fmt.Sprintf("series-%02d", i%4)
		timestamp := fmt.Sprintf("2020-01-%02dT00:00:%02dZ", i%28+1, i%60)
		specs = append(specs, makeSpec(asset, acquisition, "ASC", series, timestamp))
	}
	return specs
}

func gridFor(acquisition string) [][]float64 {
	var index int
	fmt.Sscanf(acquisition, "acq-%03d", &index)
	switch {
	case index%7 == 0 && index != 0:
		return baseGrid(9, 9, 1.0)
	case index%11 == 0:
		return baseGrid(8, 8, 1.0)
	default:
		grid := baseGrid(9, 9, 1.0)
		for r := 3; r <= 5; r++ {
			for c := 0; c <= 8; c++ {
				grid[r][c] = 2.0
			}
		}
		return grid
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
		ExpectedSupport: support.Identity{
			ContractVersion: support.SupportContractVersion, AssetID: asset,
			AssetGeometryID: "geom-" + asset, AcquisitionID: acquisition,
			ChannelID: channel, SourceProductID: product,
			AnnotationSHA256:         sha64("annotation-" + acquisition),
			AnnotationGeometrySHA256: sha64("annotation-geometry-" + acquisition),
			RelativeOrbit:            "REL_1", Polarization: "VV",
			BurstContext: "burst-1", WindowOriginLine: 0, WindowOriginBin: 0,
			WindowWidth: 9, WindowHeight: 9,
			SupportCellsSHA256: sha64("cells-" + acquisition),
			SupportCellCount:   81, SupportID: "proj|" + acquisition,
			SupportSHA256:  sha64("support-" + acquisition),
			RegistrationID: registration,
		},
	}
}

func sha64(seed string) string {
	digest := sha256.Sum256([]byte(seed))
	return hex.EncodeToString(digest[:])
}
