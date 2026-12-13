package main

import (
	"bytes"
	"context"
	"encoding/binary"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"

	"erlking/internal/evidence/ocv/application"
	"erlking/internal/evidence/ocv/profile"
	"erlking/internal/processing"
	"erlking/internal/sar/complexgrid"

	sparse "sparsecapture/sparse"
)

type sparseCaptureCell struct {
	row       int
	col       int
	valid     bool
	status    int // 0 INVALID_SAMPLE, 1 MISSING_SAMPLE
	intensity uint32
}

type sparseSidecarPayload struct {
	Identity          map[string]any `json:"identity"`
	Cells             [][2]int       `json:"cells"`
	Intensities       []uint32       `json:"intensities"`
	Validity          []int          `json:"validity"`
	InvalidStatuses   []int          `json:"invalid_statuses"`
	Counts            map[string]int `json:"counts"`
	ObservationKey    string         `json:"observation_key"`
	RawValidationPath string         `json:"raw_validation_path,omitempty"`
}

type sparseSidecarResult struct {
	Status              string `json:"status"`
	EvidenceID          string `json:"evidence_id"`
	ArtifactSHA256      string `json:"artifact_sha256"`
	ArtifactBytes       int64  `json:"artifact_bytes"`
	Cells               int    `json:"cells"`
	Error               string `json:"error"`
	NumericalValidation string `json:"numerical_validation"`
	Deduplication       string `json:"deduplication"`
}

func sparseObservationKey(obs PlanObservation) string {
	return obs.AssetID + "|" + obs.AcquisitionID + "|" + obs.ObservationGeometryID
}

func (m *materializer) captureSparse(ctx context.Context, item PlanBurst,
	obs PlanObservation, extraction processing.BurstExtraction,
	supportEnvelope application.SupportEnvelope,
	mask profile.OCVEchoMask, grid complexgrid.ComplexGrid,
	result *ObservationResult) {
	result.SparseEvidenceStatus = "NOT_SELECTED_BY_RETENTION_POLICY"
	key := sparseObservationKey(obs)
	if !m.sparseSelection[key] {
		return
	}
	if !supportEnvelope.Accepted() || supportEnvelope.Support.CellCount <= 0 ||
		supportEnvelope.Support.Cells.Grid.Width <= 0 ||
		result.SupportPath == "" {
		result.SparseEvidenceStatus = "NOT_RETAINED_SOURCE"
		result.SparseEvidenceError = "SUPPORT_NOT_AVAILABLE"
		return
	}
	if result.MaskPath == "" ||
		(result.MaskStatus != "AVAILABLE" &&
			result.MaskStatus != "NO_QUALIFIED_ECHO") {
		result.SparseEvidenceStatus = "NOT_RETAINED_SOURCE"
		result.SparseEvidenceError = "QUALIFIED_MASK_NOT_AVAILABLE"
		return
	}
	width := supportEnvelope.Support.Window.Grid.Width
	height := supportEnvelope.Support.Window.Grid.Height
	originLine := supportEnvelope.Support.Window.LineOrigin
	originBin := supportEnvelope.Support.Window.BinOrigin
	if width <= 0 || height <= 0 {
		result.SparseEvidenceStatus = "INVALID"
		result.SparseEvidenceError = "EVIDENCE_ENCODING_INVALID: support window"
		return
	}
	cells := make([]sparseCaptureCell, 0, len(supportEnvelope.Support.Cells.Data))
	for index, present := range supportEnvelope.Support.Cells.Data {
		if !present {
			continue
		}
		cells = append(cells, sparseCaptureCell{
			row: index / supportEnvelope.Support.Cells.Grid.Width,
			col: index % supportEnvelope.Support.Cells.Grid.Width,
		})
	}
	if len(cells) == 0 {
		result.SparseEvidenceStatus = "NOT_RETAINED_SOURCE"
		result.SparseEvidenceError = "SUPPORT_CELLS_EMPTY"
		return
	}
	sort.Slice(cells, func(i, j int) bool {
		if cells[i].row != cells[j].row {
			return cells[i].row < cells[j].row
		}
		return cells[i].col < cells[j].col
	})
	lineBase := originLine - extraction.LineStart
	binBase := originBin - extraction.SampleStart
	if grid.Grid.Height == supportEnvelope.Support.Window.Grid.Height ||
		grid.Grid.Height == extraction.LineCount {
		lineBase = 0
	}
	if grid.Grid.Width == supportEnvelope.Support.Window.Grid.Width ||
		grid.Grid.Width == extraction.SampleCount {
		binBase = 0
	}
	if lineBase < 0 || binBase < 0 ||
		lineBase+height > grid.Grid.Height || binBase+width > grid.Grid.Width {
		result.SparseEvidenceStatus = "INVALID"
		result.SparseEvidenceError = "SOURCE_SAMPLES_UNAVAILABLE: support window"
		return
	}
	raw := make([]byte, width*height*4)
	goCells := make([]sparse.Cell, len(cells))
	for index := range cells {
		cell := &cells[index]
		nativeRow := lineBase + cell.row
		nativeCol := binBase + cell.col
		value, valid, err := grid.At(nativeRow, nativeCol)
		if err != nil || !valid {
			cell.valid = false
			cell.status = 1 // MISSING_SAMPLE
			goCells[index] = sparse.Cell{Row: cell.row, Col: cell.col}
			continue
		}
		re := real(value)
		im := imag(value)
		i16 := int16(re)
		q16 := int16(im)
		if float64(i16) != re || float64(q16) != im {
			cell.valid = false
			cell.status = 0 // INVALID_SAMPLE
			goCells[index] = sparse.Cell{Row: cell.row, Col: cell.col}
			continue
		}
		offset := (cell.row*width + cell.col) * 4
		binary.LittleEndian.PutUint16(raw[offset:offset+2], uint16(i16))
		binary.LittleEndian.PutUint16(raw[offset+2:offset+4], uint16(q16))
		cell.valid = true
		goCells[index] = sparse.Cell{Row: cell.row, Col: cell.col}
	}
	intensities, err := sparse.Extract(raw, width, height, goCells)
	if err != nil {
		result.SparseEvidenceStatus = "INVALID"
		result.SparseEvidenceError = err.Error()
		return
	}
	validity := make([]int, len(cells))
	invalidStatuses := make([]int, 0)
	counts := map[string]int{"support_cells": len(cells), "valid": 0,
		"valid_zero": 0, "valid_nonzero": 0, "invalid": 0, "missing": 0}
	cellPairs := make([][2]int, len(cells))
	for index := range cells {
		cell := &cells[index]
		cellPairs[index] = [2]int{cell.row, cell.col}
		if cell.valid {
			cell.intensity = intensities[index]
			validity[index] = 1
			counts["valid"]++
			if cell.intensity == 0 {
				counts["valid_zero"]++
			} else {
				counts["valid_nonzero"]++
			}
		} else {
			validity[index] = 0
			invalidStatuses = append(invalidStatuses, cell.status)
			if cell.status == 0 {
				counts["invalid"]++
			} else {
				counts["missing"]++
			}
		}
	}
	payload := sparseSidecarPayload{
		Identity: map[string]any{
			"asset_id":                    obs.AssetID,
			"asset_geometry_sha256":       result.GeometrySHA256,
			"acquisition_id":              obs.AcquisitionID,
			"source_product_id":           m.plan.SourceProductID,
			"measurement_component_id":    item.RequirementID,
			"annotation_sha256":           string(supportEnvelope.AnnotationSHA256),
			"annotation_geometry_sha256":  result.GeometrySHA256,
			"channel_id":                  obs.ObservationGeometryID,
			"polarization":                item.Polarization,
			"subswath":                    item.Subswath,
			"burst_identity":              item.BurstID,
			"native_window_origin":        []int{originLine, originBin},
			"native_window_dimensions":    []int{height, width},
			"measurement_support_id":      result.SupportID,
			"support_cells_sha256":        "",
			"support_artifact_sha256":     result.SupportSHA256,
			"support_artifact_location":   "pending",
			"support_retention_guarantee": "EXACT_MEASUREMENT_SUPPORT_CELLS",
			"qualified_mask_identity":     result.MaskSHA256,
			"intensity_encoding":          "|z|^2=I^2+Q^2;uint32_le;exact",
			"validity_encoding":           "bitmap_lsb_first+2bit_invalid_status",
			"evidence_contract_version":   "S_REFERENCE_SPARSE_EVIDENCE_V1",
			"evidence_coverage_contract":  "EVIDENCE_COVERAGE_CONTRACT_V1",
		},
		Cells:           cellPairs,
		Intensities:     make([]uint32, len(cells)),
		Validity:        validity,
		InvalidStatuses: invalidStatuses,
		Counts:          counts,
		ObservationKey:  key,
	}
	for index := range cells {
		payload.Intensities[index] = cells[index].intensity
	}
	if key == m.sparseValidationObservation && m.sparseRawDir != "" {
		if err := os.MkdirAll(m.sparseRawDir, 0o750); err != nil {
			result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
			result.SparseEvidenceError = err.Error()
			return
		}
		rawPath := filepath.Join(m.sparseRawDir, sanitizeSparseKey(key)+".cint16")
		if err := os.WriteFile(rawPath, raw, 0o600); err != nil {
			result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
			result.SparseEvidenceError = err.Error()
			return
		}
		payload.RawValidationPath = rawPath
	}
	payloadDir := filepath.Join(m.sparseRoot, "payloads")
	if err := os.MkdirAll(payloadDir, 0o750); err != nil {
		result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
		result.SparseEvidenceError = err.Error()
		return
	}
	payloadPath := filepath.Join(payloadDir, sanitizeSparseKey(key)+".json")
	encoded, err := json.Marshal(payload)
	if err != nil {
		result.SparseEvidenceStatus = "EVIDENCE_ENCODING_INVALID"
		result.SparseEvidenceError = err.Error()
		return
	}
	if err := os.WriteFile(payloadPath, encoded, 0o600); err != nil {
		result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
		result.SparseEvidenceError = err.Error()
		return
	}
	defer os.Remove(payloadPath)
	if payload.RawValidationPath != "" {
		defer os.Remove(payload.RawValidationPath)
	}
	args := []string{m.sparseSidecar, "--payload", payloadPath,
		"--root", m.sparseRoot,
		"--support", filepath.Join(m.root, filepath.FromSlash(result.SupportPath)),
		"--support-sha", result.SupportSHA256,
		"--mask-sha", result.MaskSHA256}
	if payload.RawValidationPath != "" {
		args = append(args, "--raw-validation", payload.RawValidationPath)
	}
	if failMode := os.Getenv("SPARSE_SIDECAR_FAIL"); failMode != "" {
		args = append(args, "--fail", failMode)
	}
	cmd := exec.CommandContext(ctx, m.sparsePython, args...)
	output, err := cmd.CombinedOutput()
	if err != nil {
		result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
		result.SparseEvidenceError = strings.TrimSpace(string(output))
		if result.SparseEvidenceError == "" {
			result.SparseEvidenceError = err.Error()
		}
		return
	}
	line := lastSparseJSONLine(output)
	if line == "" {
		result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
		result.SparseEvidenceError = "sidecar returned no status JSON"
		return
	}
	var side sparseSidecarResult
	if err := json.Unmarshal([]byte(line), &side); err != nil {
		result.SparseEvidenceStatus = "EVIDENCE_PERSISTENCE_FAILED"
		result.SparseEvidenceError = err.Error()
		return
	}
	result.SparseEvidenceStatus = side.Status
	result.SparseEvidenceID = side.EvidenceID
	result.SparseEvidenceSHA256 = side.ArtifactSHA256
	result.SparseEvidenceBytes = side.ArtifactBytes
	result.SparseEvidenceCells = side.Cells
	result.SparseEvidenceError = side.Error
	result.SparseEvidenceValidation = side.NumericalValidation
}

func sanitizeSparseKey(key string) string {
	replacer := strings.NewReplacer(":", "_", "|", "_", "/", "_", " ", "_")
	return replacer.Replace(key)
}

func lastSparseJSONLine(output []byte) string {
	lines := bytes.Split(output, []byte("\n"))
	for index := len(lines) - 1; index >= 0; index-- {
		text := strings.TrimSpace(string(lines[index]))
		if strings.HasPrefix(text, "{") && strings.HasSuffix(text, "}") {
			return text
		}
	}
	return ""
}
