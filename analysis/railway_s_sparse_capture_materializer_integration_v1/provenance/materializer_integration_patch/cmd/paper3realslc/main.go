package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"erlking/adapters/sentinel"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "paper3realslc:", err)
		os.Exit(1)
	}
}

func run() error {
	flags := flag.NewFlagSet("paper3realslc", flag.ContinueOnError)
	var planPath, root, mode, stagingRoot, workspaceRoot, replayPath string
	var supportIndex, supportIndexOut, batchIndex string
	var sparseRoot, sparseSidecar, sparseSelection, sparseValidationObservation, sparseRawDir string
	var sparseEnabled bool
	flags.StringVar(&planPath, "plan", "", "materialization plan JSON")
	flags.StringVar(&root, "output-root", "", "Paper-3 result root")
	flags.StringVar(&mode, "mode", "materialize", "materialize or replay")
	flags.StringVar(&stagingRoot, "staging-root", "", "bounded source staging root")
	flags.StringVar(&workspaceRoot, "workspace-root", "", "transient workspace root")
	flags.StringVar(&replayPath, "replay-out", "", "replay report path")
	flags.StringVar(&supportIndex, "support-index", "", "canonical support index directory")
	flags.StringVar(&supportIndexOut, "support-index-out", "", "canonical support index output directory")
	flags.StringVar(&batchIndex, "batch-index", "", "batch artifact index JSON")
	flags.BoolVar(&sparseEnabled, "sparse-enabled", false, "invoke sparse intensity capture before source eviction")
	flags.StringVar(&sparseRoot, "sparse-root", "", "durable sparse evidence root")
	flags.StringVar(&sparseSidecar, "sparse-sidecar", "", "existing sparse evidence writer sidecar")
	flags.StringVar(&sparseSelection, "sparse-selection", "", "frozen selected observation identity JSON list")
	flags.StringVar(&sparseValidationObservation, "sparse-validation-observation", "", "observation identity for raw support-window numerical parity")
	flags.StringVar(&sparseRawDir, "sparse-validation-raw-dir", "", "temporary raw support-window directory for parity validation")
	if err := flags.Parse(os.Args[1:]); err != nil {
		return err
	}
	if root == "" {
		return fmt.Errorf("--output-root is required")
	}
	root = filepath.Clean(root)
	switch mode {
	case "materialize":
		if planPath == "" || stagingRoot == "" || workspaceRoot == "" {
			return fmt.Errorf("materialize requires --plan, --staging-root and --workspace-root")
		}
		plan, err := loadPlan(planPath)
		if err != nil {
			return err
		}
		// PRODUCT_PINNED_SOURCE_V1: bind every catalogue burst lookup to the
		// exact source product named by the frozen execution plan.  An absolute
		// burst id may occur in several products, so product identity is the
		// primary lookup constraint and there is no cross-product fallback.
		if strings.TrimSpace(plan.SourceProductID) == "" {
			return fmt.Errorf("SOURCE_PRODUCT_NOT_FOUND: execution plan has no source_product_id")
		}
		sentinel.SetPinnedSourceProduct(plan.SourceProductID)
		materializer := newMaterializer(plan, root, filepath.Clean(stagingRoot), filepath.Clean(workspaceRoot))
		if supportIndex != "" {
			materializer.supportIndex = filepath.Clean(supportIndex)
		}
		if supportIndexOut == "" {
			supportIndexOut = supportIndex
		}
		if supportIndexOut != "" {
			materializer.supportIndexOut = filepath.Clean(supportIndexOut)
		}
		if sparseEnabled {
			if sparseRoot == "" || sparseSidecar == "" || sparseSelection == "" {
				return fmt.Errorf("sparse-enabled requires --sparse-root, --sparse-sidecar and --sparse-selection")
			}
			materializer.sparseEnabled = true
			materializer.sparseRoot = filepath.Clean(sparseRoot)
			materializer.sparseSidecar = filepath.Clean(sparseSidecar)
			materializer.sparsePython = os.Getenv("SPARSE_PYTHON")
			if materializer.sparsePython == "" {
				materializer.sparsePython = "python3"
			}
			materializer.sparseValidationObservation = sparseValidationObservation
			if sparseRawDir != "" {
				materializer.sparseRawDir = filepath.Clean(sparseRawDir)
			}
			payload, err := os.ReadFile(filepath.Clean(sparseSelection))
			if err != nil {
				return fmt.Errorf("read sparse selection: %w", err)
			}
			var selected []string
			if err := json.Unmarshal(payload, &selected); err != nil {
				return fmt.Errorf("parse sparse selection: %w", err)
			}
			materializer.sparseSelection = make(map[string]bool, len(selected))
			for _, key := range selected {
				materializer.sparseSelection[key] = true
			}
		}
		return materializer.run(context.Background())
	case "persist":
		if batchIndex == "" {
			return fmt.Errorf("persist requires --batch-index")
		}
		report, err := persistBatch(root, batchIndex)
		if err != nil {
			return err
		}
		return writeJSON(filepath.Join(root, "results", "persistence_report.json"), report)
	case "replay-batch":
		if batchIndex == "" {
			return fmt.Errorf("replay-batch requires --batch-index")
		}
		report, err := replayBatch(root, batchIndex)
		if err != nil {
			return err
		}
		if replayPath == "" {
			replayPath = filepath.Join(root, "results", "replay_report.json")
		}
		return writeJSON(replayPath, report)
	case "replay":
		report, err := replay(root)
		if err != nil {
			return err
		}
		if replayPath == "" {
			replayPath = filepath.Join(root, "results", "replay_report.json")
		}
		return writeJSON(replayPath, report)
	default:
		return fmt.Errorf("unknown mode %q", mode)
	}
}

func loadResults(root string) (Results, error) {
	path := filepath.Join(root, "results", "materialization_results.json")
	payload, err := os.ReadFile(filepath.Clean(path))
	if err != nil {
		return Results{}, fmt.Errorf("read materialization results: %w", err)
	}
	var results Results
	if err := json.Unmarshal(payload, &results); err != nil {
		return Results{}, fmt.Errorf("parse materialization results: %w", err)
	}
	return results, nil
}
