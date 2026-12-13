package engine

import (
	"context"
	"errors"
	"fmt"
	"sort"

	"railwaysref/internal/paper2"
	"railwaysref/internal/support"
)

// Engine is the bounded, deterministic three-pool reprocessing engine.
type Engine struct {
	Config Config
	Source Source
	Store  Store
	Stats  *Stats
}

// New validates configuration and dependencies.
func New(config Config, source Source, store Store) (*Engine, error) {
	if err := config.Validate(); err != nil {
		return nil, err
	}
	if source == nil {
		return nil, errors.New("source is required")
	}
	if store == nil {
		return nil, errors.New("store is required")
	}
	return &Engine{Config: config, Source: source, Store: store, Stats: &Stats{}}, nil
}

// Run processes the acquisition population and returns a deterministic report.
// Persistence never begins until every required acquisition job is terminal.
func (e *Engine) Run(ctx context.Context, specs []AcquisitionSpec) (Report, error) {
	if err := validateSpecs(specs); err != nil {
		return Report{}, err
	}
	results, err := e.runAcquisitions(ctx, specs)
	if err != nil {
		return Report{}, err
	}
	for _, spec := range specs {
		jobID := spec.Identity.JobID()
		if _, ok := results[jobID]; ok {
			continue
		}
		results[jobID] = AcquisitionResult{
			Identity: spec.Identity, Series: spec.Series, Timestamp: spec.Timestamp,
			AssetGeometryID: spec.AssetGeometryID, RegistrationID: spec.RegistrationID,
			State: StateFailed, FailureCode: FailCancelled, Reason: FailCancelled,
		}
	}
	series, err := e.runPersistence(ctx, specs, results)
	if err != nil {
		return Report{}, err
	}
	sort.SliceStable(series, func(i, j int) bool { return series[i].JobID < series[j].JobID })
	return buildReport(series, results), nil
}

func validateSpecs(specs []AcquisitionSpec) error {
	if len(specs) == 0 {
		return errors.New("at least one acquisition specification is required")
	}
	seen := make(map[string]struct{}, len(specs))
	for _, spec := range specs {
		if spec.Identity.AssetID == "" || spec.Identity.AcquisitionID == "" ||
			spec.Identity.ChannelID == "" || spec.Identity.SourceProductID == "" ||
			spec.Identity.ProcessingContractVersion == "" {
			return fmt.Errorf("acquisition identity is incomplete: %+v", spec.Identity)
		}
		if spec.Series.AssetID == "" || spec.Series.ChannelID == "" ||
			spec.Series.SeriesID == "" || spec.Series.PersistenceContractVersion == "" {
			return fmt.Errorf("series identity is incomplete: %+v", spec.Series)
		}
		if spec.Series.AssetID != spec.Identity.AssetID ||
			spec.Series.ChannelID != spec.Identity.ChannelID {
			return fmt.Errorf("series does not match acquisition asset/channel for %s", spec.Identity.AcquisitionID)
		}
		if spec.ExpectedSupport.AnnotationSHA256 == "" ||
			spec.ExpectedSupport.AnnotationGeometrySHA256 == "" {
			return fmt.Errorf("acquisition %s has no annotation provenance", spec.Identity.AcquisitionID)
		}
		if spec.ExpectedSupport.ContractVersion != support.SupportContractVersion {
			return fmt.Errorf("acquisition %s support contract is stale", spec.Identity.AcquisitionID)
		}
		if spec.SProfile == "" {
			return fmt.Errorf("acquisition %s has no explicit S profile", spec.Identity.AcquisitionID)
		}
		switch spec.SProfile {
		case paper2.BautzenProfileID, paper2.RailwayProfileID:
			if err := validateReferenceContext(spec); err != nil {
				return err
			}
		case paper2.LegacyProfileID:
			if !spec.CompatibilityMode {
				return fmt.Errorf("acquisition %s legacy S profile requires compatibility mode",
					spec.Identity.AcquisitionID)
			}
		default:
			return fmt.Errorf("acquisition %s has unknown S profile %q",
				spec.Identity.AcquisitionID, spec.SProfile)
		}
		jobID := spec.Identity.JobID()
		if _, exists := seen[jobID]; exists {
			return fmt.Errorf("duplicate acquisition identity %s", jobID)
		}
		seen[jobID] = struct{}{}
	}
	return nil
}

func validateReferenceContext(spec AcquisitionSpec) error {
	context := spec.ReferenceContext
	if context.AssetID == "" || context.AssetGeometryVersion == "" ||
		context.AcquisitionID == "" || context.AnnotationSHA256 == "" ||
		context.MeasurementSupportID == "" || context.CoordinateSystem == "" {
		return fmt.Errorf("acquisition %s S reference context is incomplete",
			spec.Identity.AcquisitionID)
	}
	if context.AssetID != spec.Identity.AssetID ||
		context.AcquisitionID != spec.Identity.AcquisitionID ||
		context.AssetGeometryVersion != spec.AssetGeometryID ||
		context.AnnotationSHA256 != spec.ExpectedSupport.AnnotationSHA256 {
		return fmt.Errorf("acquisition %s S reference context does not match the acquisition",
			spec.Identity.AcquisitionID)
	}
	return nil
}

func buildReport(series []SeriesResult, results map[string]AcquisitionResult) Report {
	summaries := make([]AcquisitionSummary, 0, len(results))
	for _, result := range results {
		summaries = append(summaries, AcquisitionSummary{
			JobID: result.Identity.JobID(), AcquisitionID: result.Identity.AcquisitionID,
			Timestamp: result.Timestamp, State: result.State,
			FailureCode: result.FailureCode, ObservationStatus: result.ObservationStatus(),
		})
	}
	sort.SliceStable(summaries, func(i, j int) bool {
		if summaries[i].Timestamp != summaries[j].Timestamp {
			return summaries[i].Timestamp < summaries[j].Timestamp
		}
		return summaries[i].JobID < summaries[j].JobID
	})
	return Report{Series: series, Acquisitions: summaries, Results: results}
}
