// Command e2eengine runs the validated corrected parallel engine over
// materialized real-SLC masks prepared by the pilot source adapter.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"time"

	"railwaysref/internal/engine"
	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

type carriedJSON struct {
	A      *float64 `json:"A,omitempty"`
	D      *float64 `json:"D,omitempty"`
	F      *float64 `json:"F,omitempty"`
	Gamma2 *float64 `json:"gamma2,omitempty"`
	P      *float64 `json:"P,omitempty"`
}

type observationJob struct {
	Identity          engine.AcquisitionIdentity `json:"identity"`
	Timestamp         string                     `json:"timestamp"`
	AssetGeometryID   string                     `json:"asset_geometry_id"`
	RegistrationID    string                     `json:"registration_id"`
	ExpectedSupport   support.Identity           `json:"expected_support"`
	SupportMask       [][]bool                   `json:"support_mask"`
	QualifiedMask     [][]int                    `json:"qualified_mask"`
	Carried           carriedJSON                `json:"carried"`
	Rows              int                        `json:"rows"`
	Cols              int                        `json:"cols"`
}

type seriesJob struct {
	Series       engine.SeriesIdentity `json:"series"`
	Observations []observationJob      `json:"observations"`
}

type jobsFile struct {
	StoreRoot string      `json:"store_root"`
	Series    []seriesJob `json:"series"`
}

type source struct {
	jobs map[string]observationJob
	spec map[string]engine.AcquisitionSpec
}

func (s *source) Fetch(ctx context.Context, spec engine.AcquisitionSpec) (engine.RawAcquisition, error) {
	if err := ctx.Err(); err != nil {
		return engine.RawAcquisition{}, err
	}
	job, ok := s.jobs[spec.Identity.JobID()]
	if !ok {
		return engine.RawAcquisition{}, engine.ErrSourceUnavailable
	}
	if len(job.QualifiedMask) != job.Rows || len(job.SupportMask) != job.Rows {
		return engine.RawAcquisition{}, fmt.Errorf("mask shape mismatch")
	}
	power := make([][]float64, job.Rows)
	for r := range power {
		power[r] = make([]float64, job.Cols)
	}
	var a, d, f, g, p *float64
	if job.Carried.A != nil {
		v := *job.Carried.A
		a = &v
	}
	if job.Carried.D != nil {
		v := *job.Carried.D
		d = &v
	}
	if job.Carried.F != nil {
		v := *job.Carried.F
		f = &v
	}
	if job.Carried.Gamma2 != nil {
		v := *job.Carried.Gamma2
		g = &v
	}
	if job.Carried.P != nil {
		v := *job.Carried.P
		p = &v
	}
	return engine.RawAcquisition{
		Power:           power,
		Valid:           job.SupportMask,
		SuppliedSupport: job.ExpectedSupport,
		SupportMask:     job.SupportMask,
		QualifiedMask:   job.QualifiedMask,
		Carried: engine.CarriedDimensions{
			A: a, D: d, F: f, Gamma2: g, P: p,
		},
	}, nil
}

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: pilotengine <jobs.json> <output.json>")
		os.Exit(2)
	}
	data, err := os.ReadFile(os.Args[1])
	if err != nil {
		fail(err)
	}
	var input jobsFile
	if err := json.Unmarshal(data, &input); err != nil {
		fail(err)
	}
	src := &source{jobs: make(map[string]observationJob)}
	var specs []engine.AcquisitionSpec
	for _, series := range input.Series {
		for _, observation := range series.Observations {
			if observation.Rows <= 0 || observation.Cols <= 0 {
				fail(fmt.Errorf("invalid grid for %s", observation.Identity.AcquisitionID))
			}
			if len(observation.QualifiedMask) != observation.Rows ||
				len(observation.SupportMask) != observation.Rows {
				fail(fmt.Errorf("mask shape mismatch for %s", observation.Identity.AcquisitionID))
			}
			spec := engine.AcquisitionSpec{
				Identity:        observation.Identity,
				Series:          series.Series,
				Timestamp:       observation.Timestamp,
				AssetGeometryID: observation.AssetGeometryID,
				RegistrationID:  observation.RegistrationID,
				ExpectedSupport: observation.ExpectedSupport,
				SProfile:        paper2.RailwayProfileID,
				Reference:       nil,
				ReferenceContext: paper2.ReferenceContext{
					AssetID:              observation.Identity.AssetID,
					AssetGeometryVersion: observation.AssetGeometryID,
					AcquisitionID:        observation.Identity.AcquisitionID,
					AnnotationSHA256:     observation.ExpectedSupport.AnnotationSHA256,
					MeasurementSupportID: observation.ExpectedSupport.SupportID,
					CoordinateSystem:     "native-chip-row-col",
				},
			}
			jobID := spec.Identity.JobID()
			src.jobs[jobID] = observation
			specs = append(specs, spec)
		}
	}
	if err := os.MkdirAll(input.StoreRoot, 0o755); err != nil {
		fail(err)
	}
	store := engine.NewFileStore(filepath.Join(input.StoreRoot, "store"))
	config := engine.DefaultConfig()
	config.SARWorkers = 2
	config.ComputeWorkers = 4
	config.PersistWorkers = 2
	config.QueueCapacity = 16
	eng, err := engine.New(config, src, store)
	if err != nil {
		fail(err)
	}
	started := time.Now()
	report, err := eng.Run(context.Background(), specs)
	elapsed := time.Since(started).Nanoseconds()
	if err != nil {
		fail(err)
	}
	output := map[string]any{
		"report": report,
		"stats":  eng.Stats,
		"elapsed_ns": elapsed,
	}
	encoded, err := json.MarshalIndent(output, "", "  ")
	if err != nil {
		fail(err)
	}
	if err := os.WriteFile(os.Args[2], append(encoded, '\n'), 0o644); err != nil {
		fail(err)
	}
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "pilotengine:", err)
	os.Exit(1)
}
