// Package sparse implements the exact CInt16 -> uint32 |z|^2 capture primitive
// used by the additive OCV_COMPUTE sparse-evidence sidecar.
//
// It never computes S, never modifies OCV semantics and never resamples SLC.
package sparse

import (
	"encoding/binary"
	"fmt"
)

// Cell is an authoritative measurement-support cell relative to the native
// window origin (row-major). It is not a railway S reference geometry.
type Cell struct {
	Row int
	Col int
}

// MaxIntensity is 2 * 32768^2 = 2^31, strictly below uint32 range.
const MaxIntensity = uint64(1) << 31

// Extract returns exact |z|^2 = I^2 + Q^2 for the requested cells from
// little-endian interleaved CInt16 I/Q samples, in the order requested.
func Extract(raw []byte, width, height int, cells []Cell) ([]uint32, error) {
	if width <= 0 || height <= 0 {
		return nil, fmt.Errorf("EVIDENCE_ENCODING_INVALID: bad dimensions")
	}
	if len(raw) != width*height*4 {
		return nil, fmt.Errorf("EVIDENCE_ENCODING_INVALID: raw length %d != %d",
			len(raw), width*height*4)
	}
	out := make([]uint32, len(cells))
	for index, cell := range cells {
		if cell.Row < 0 || cell.Row >= height || cell.Col < 0 || cell.Col >= width {
			return nil, fmt.Errorf("SUPPORT_CELL_OUT_OF_WINDOW: (%d,%d)", cell.Row, cell.Col)
		}
		offset := (cell.Row*width + cell.Col) * 4
		i := int64(int16(binary.LittleEndian.Uint16(raw[offset : offset+2])))
		q := int64(int16(binary.LittleEndian.Uint16(raw[offset+2 : offset+4])))
		power := i*i + q*q
		if uint64(power) > MaxIntensity {
			return nil, fmt.Errorf("EVIDENCE_ENCODING_INVALID: intensity overflow")
		}
		out[index] = uint32(power)
	}
	return out, nil
}

// ExtractDense returns the exact full-window |z|^2 array in row-major order.
func ExtractDense(raw []byte, width, height int) ([]uint32, error) {
	if width <= 0 || height <= 0 {
		return nil, fmt.Errorf("EVIDENCE_ENCODING_INVALID: bad dimensions")
	}
	if len(raw) != width*height*4 {
		return nil, fmt.Errorf("EVIDENCE_ENCODING_INVALID: raw length")
	}
	out := make([]uint32, width*height)
	for n := 0; n < width*height; n++ {
		i := int64(int16(binary.LittleEndian.Uint16(raw[n*4 : n*4+2])))
		q := int64(int16(binary.LittleEndian.Uint16(raw[n*4+2 : n*4+4])))
		out[n] = uint32(i*i + q*q)
	}
	return out, nil
}
