// Command p2ref executes the historical Go P and S operators on controlled
// mathematical fixtures.  It is built against an unmodified copy of the
// observability-platform module; the frozen repository is never edited.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"strings"

	"erlking/internal/evidence/ocv/profile"
	"erlking/internal/provenance"
	"erlking/internal/raster"
	"erlking/internal/sar/complexgrid"
)

type maskInput struct {
	Acq   string   `json:"acq"`
	Rows  int      `json:"rows"`
	Cols  int      `json:"cols"`
	Cells [][2]int `json:"cells"`
}

type pSeries struct {
	Masks []maskInput `json:"masks"`
}

type sCase struct {
	ID    string      `json:"id"`
	Rows  int         `json:"rows"`
	Cols  int         `json:"cols"`
	Cells [][2]int    `json:"cells"`
	Peak  []int       `json:"peak"`
	Power [][]float64 `json:"power"`
}

type sBuildCase struct {
	ID    string      `json:"id"`
	Rows  int         `json:"rows"`
	Cols  int         `json:"cols"`
	Power [][]float64 `json:"power"`
}

type input struct {
	PSeries     []pSeries    `json:"p_series"`
	SCases      []sCase      `json:"s_cases"`
	SBuildCases []sBuildCase `json:"s_build_cases"`
}

type pOut struct {
	Acq         string    `json:"acq"`
	P           *float64  `json:"P"`
	N           int       `json:"N"`
	Frequencies []float64 `json:"frequencies"`
	Error       string    `json:"error,omitempty"`
}

type sOut struct {
	ID     string   `json:"id"`
	S      *float64 `json:"S"`
	Peak   []int    `json:"peak,omitempty"`
	Error  string   `json:"error,omitempty"`
	Status string   `json:"status"`
}

type sBuildOut struct {
	ID     string   `json:"id"`
	S      *float64 `json:"S"`
	Cells  int      `json:"cells"`
	Peak   []int    `json:"peak,omitempty"`
	Status string   `json:"status"`
	Error  string   `json:"error,omitempty"`
}

func toCells(in [][2]int) []profile.CellIndex {
	out := make([]profile.CellIndex, len(in))
	for i, c := range in {
		out[i] = profile.CellIndex{Row: c[0], Col: c[1]}
	}
	return out
}

func buildMask(in maskInput, index int) profile.OCVEchoMask {
	cells := toCells(in.Cells)
	return profile.OCVEchoMask{
		ProfileID:       profile.ProfileID("P2REF"),
		ProfileVersion:  profile.ProfileVersion("1"),
		Status:          profile.MaskAvailable,
		Rows:            in.Rows,
		Cols:            in.Cols,
		Cells:           cells,
		CellCount:       len(cells),
		CanonicalSHA256: provenance.SHA256(fmt.Sprintf("%064d", index)),
	}
}

func runP(in input) ([]pOut, error) {
	out := []pOut{}
	for _, series := range in.PSeries {
		masks := make([]profile.OCVEchoMask, 0, len(series.Masks))
		for i, m := range series.Masks {
			masks = append(masks, buildMask(m, i))
		}
		if len(masks) == 0 {
			out = append(out, pOut{Error: "no masks"})
			continue
		}
		field, _, err := profile.BuildPersistenceField(masks)
		if err != nil {
			out = append(out, pOut{Error: err.Error()})
			continue
		}
		for i, m := range series.Masks {
			p, _ := profile.ApplyPersistence(masks[i], &field)
			record := pOut{Acq: m.Acq, N: field.N,
				Frequencies: field.Frequencies}
			if p.Present {
				value := p.Value
				record.P = &value
			}
			out = append(out, record)
		}
	}
	return out, nil
}

func runS(in input) ([]sOut, error) {
	ctx := context.Background()
	out := []sOut{}
	for _, c := range in.SCases {
		rows, cols := c.Rows, c.Cols
		data := make([]complex128, rows*cols)
		valid := complexgrid.AllValid(rows * cols)
		for r := 0; r < rows; r++ {
			for col := 0; col < cols; col++ {
				value := 1.0
				if r < len(c.Power) && col < len(c.Power[r]) {
					value = c.Power[r][col]
				}
				data[r*cols+col] = complex(value, 0)
			}
		}
		grid := raster.GridGeometry{Width: cols, Height: rows,
			Kind: raster.GridKindRadar, PixelConvention: raster.PixelRadarLineSample}
		obs := profile.ComplexObservation{
			Grid: complexgrid.ComplexGrid{Grid: grid, Data: data, Valid: valid},
		}
		peak := profile.CellIndex{Row: c.Peak[0], Col: c.Peak[1]}
		cells := toCells(c.Cells)
		mask := profile.OCVEchoMask{
			ProfileID:      profile.ProfileID("P2REF"),
			ProfileVersion: profile.ProfileVersion("1"),
			Status:         profile.MaskAvailable,
			Rows:           rows,
			Cols:           cols,
			Cells:          cells,
			CellCount:      len(cells),
			PeakCell:       &peak,
			Reference:      profile.ReferenceStatistics{SupportCells: 1, ReferenceCells: 1},
		}
		metrics, err := profile.ComputeMetrics(ctx, obs, mask)
		record := sOut{ID: c.ID, Status: "OK", Peak: []int{peak.Row, peak.Col}}
		if err != nil {
			record.Error = err.Error()
			record.Status = "ERROR"
			out = append(out, record)
			continue
		}
		if metrics.S.Present {
			value := metrics.S.Value
			record.S = &value
		}
		out = append(out, record)
	}
	return out, nil
}

func runSBuild(in input) ([]sBuildOut, error) {
	ctx := context.Background()
	out := []sBuildOut{}
	for _, c := range in.SBuildCases {
		rows, cols := c.Rows, c.Cols
		data := make([]complex128, rows*cols)
		valid := complexgrid.AllValid(rows * cols)
		for r := 0; r < rows; r++ {
			for col := 0; col < cols; col++ {
				value := 1.0
				if r < len(c.Power) && col < len(c.Power[r]) {
					value = c.Power[r][col]
				}
				data[r*cols+col] = complex(value, 0)
			}
		}
		grid := raster.GridGeometry{Width: cols, Height: rows,
			Kind: raster.GridKindRadar, PixelConvention: raster.PixelRadarLineSample}
		obs := profile.ComplexObservation{
			Grid: complexgrid.ComplexGrid{Grid: grid, Data: data, Valid: valid},
		}
		allTrue := make([]bool, rows*cols)
		for i := range allTrue {
			allTrue[i] = true
		}
		supportMask := &raster.BoolGrid{Grid: grid, Data: allTrue}
		fakeSHA := provenance.SHA256(strings.Repeat("a", 64))
		window := profile.WindowReference{Width: cols, Height: rows,
			SHA256: fakeSHA, SourceSHA256: fakeSHA}
		support := &profile.SupportReference{Width: cols, Height: rows,
			CellCount: rows * cols, SHA256: fakeSHA, CellsSHA256: fakeSHA}
		mc := profile.MeasurementContext{Window: window, Support: support,
			SupportMask: supportMask}
		mask, err := profile.NewPeakMedianNumPy().BuildMask(ctx, obs, mc)
		record := sBuildOut{ID: c.ID, Status: string(mask.Status)}
		if err != nil {
			record.Error = err.Error()
			record.Status = "ERROR"
			out = append(out, record)
			continue
		}
		record.Cells = mask.CellCount
		if mask.PeakCell != nil {
			record.Peak = []int{mask.PeakCell.Row, mask.PeakCell.Col}
		}
		metrics, err := profile.ComputeMetrics(ctx, obs, mask)
		if err != nil {
			record.Error = err.Error()
			out = append(out, record)
			continue
		}
		if metrics.S.Present {
			value := metrics.S.Value
			record.S = &value
		}
		out = append(out, record)
	}
	return out, nil
}

func main() {
	if len(os.Args) != 2 {
		fmt.Fprintln(os.Stderr, "usage: p2ref <input.json>")
		os.Exit(2)
	}
	raw, err := os.ReadFile(os.Args[1])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	var in input
	if err := json.Unmarshal(raw, &in); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	p, err := runP(in)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	s, err := runS(in)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	sb, err := runSBuild(in)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	out := map[string]any{"p": p, "s": s, "s_build": sb}
	encoder := json.NewEncoder(os.Stdout)
	encoder.SetIndent("", "  ")
	if err := encoder.Encode(out); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}
