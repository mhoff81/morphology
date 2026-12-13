package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sync"
	"sync/atomic"
	"time"

	"railwayocv/internal/engine"
	"railwayocv/internal/support"
)

type workSource struct {
	byAcq     map[string]workItem
	retryOnce map[string]bool
	delay     time.Duration
	fetches   atomic.Int64
	mu        sync.Mutex
	attempts  map[string]int
}

func newWorkSource(work []workItem, delay time.Duration) *workSource {
	byAcq := make(map[string]workItem, len(work))
	for _, item := range work {
		byAcq[item.spec.Identity.AcquisitionID] = item
	}
	retryOnce := map[string]bool{}
	for i, item := range work {
		if i%10 == 0 {
			retryOnce[item.spec.Identity.AcquisitionID] = true
		}
	}
	return &workSource{byAcq: byAcq, retryOnce: retryOnce, delay: delay,
		attempts: map[string]int{}}
}

func (s *workSource) Fetch(ctx context.Context,
	spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
	s.fetches.Add(1)
	select {
	case <-time.After(s.delay):
	case <-ctx.Done():
		return engine.RawAcquisition{}, ctx.Err()
	}
	acquisition := spec.Identity.AcquisitionID
	item, ok := s.byAcq[acquisition]
	if !ok {
		return engine.RawAcquisition{}, fmt.Errorf("unknown acquisition %s", acquisition)
	}
	if s.retryOnce[acquisition] {
		s.mu.Lock()
		s.attempts[acquisition]++
		attempt := s.attempts[acquisition]
		s.mu.Unlock()
		if attempt == 1 {
			return engine.RawAcquisition{}, engine.ErrSourceReadFailed
		}
	}
	return engine.RawAcquisition{Power: item.grid,
		SuppliedSupport: spec.ExpectedSupport}, nil
}

func specs(work []workItem) []engine.AcquisitionSpec {
	out := make([]engine.AcquisitionSpec, len(work))
	for i, item := range work {
		out[i] = item.spec
	}
	return out
}

func buildWork(acquisitions, seriesCount int) []workItem {
	if seriesCount < 1 {
		seriesCount = 1
	}
	work := make([]workItem, acquisitions)
	for i := 0; i < acquisitions; i++ {
		seriesIndex := i % seriesCount
		asset := fmt.Sprintf("asset-%02d", seriesIndex)
		acquisition := fmt.Sprintf("acq-%03d", i)
		series := fmt.Sprintf("series-%02d", seriesIndex)
		timestamp := fmt.Sprintf("2020-01-%02dT00:00:%02dZ", i%28+1, i%60)
		spec := makeSpec(asset, acquisition, "ASC", series, timestamp)
		work[i] = workItem{spec: spec, grid: gridFor(i)}
	}
	return work
}

func gridFor(index int) [][]float64 {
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
