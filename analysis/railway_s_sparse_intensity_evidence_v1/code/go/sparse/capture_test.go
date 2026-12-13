package sparse

import (
	"encoding/binary"
	"testing"
)

func leIQ(i, q int16) [4]byte {
	var b [4]byte
	binary.LittleEndian.PutUint16(b[0:2], uint16(i))
	binary.LittleEndian.PutUint16(b[2:4], uint16(q))
	return b
}

func fixture() []byte {
	values := [][2]int16{{3, 4}, {-5, 12}, {0, 0}, {32767, -32768}}
	raw := make([]byte, 0, len(values)*4)
	for _, v := range values {
		b := leIQ(v[0], v[1])
		raw = append(raw, b[:]...)
	}
	return raw
}

func TestExactIntensity(t *testing.T) {
	raw := fixture()
	got, err := Extract(raw, 2, 2, []Cell{{0, 0}, {0, 1}, {1, 0}, {1, 1}})
	if err != nil {
		t.Fatal(err)
	}
	want := []uint32{25, 169, 0, 2147418113}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("cell %d: got %d want %d", i, got[i], want[i])
		}
	}
}

func TestSubsetOrder(t *testing.T) {
	raw := fixture()
	got, err := Extract(raw, 2, 2, []Cell{{1, 1}, {0, 0}})
	if err != nil {
		t.Fatal(err)
	}
	if got[0] != 2147418113 || got[1] != 25 {
		t.Fatalf("unexpected order: %v", got)
	}
}

func TestOutOfWindow(t *testing.T) {
	if _, err := Extract(fixture(), 2, 2, []Cell{{2, 0}}); err == nil {
		t.Fatal("expected out-of-window error")
	}
}

func TestWrongLength(t *testing.T) {
	if _, err := Extract(fixture()[:15], 2, 2, nil); err == nil {
		t.Fatal("expected length error")
	}
}

func TestDenseParity(t *testing.T) {
	raw := fixture()
	dense, err := ExtractDense(raw, 2, 2)
	if err != nil {
		t.Fatal(err)
	}
	cells := []Cell{{0, 0}, {0, 1}, {1, 0}, {1, 1}}
	subset, err := Extract(raw, 2, 2, cells)
	if err != nil {
		t.Fatal(err)
	}
	for i, c := range cells {
		if dense[c.Row*2+c.Col] != subset[i] {
			t.Fatalf("dense/subset mismatch at %d", i)
		}
	}
}

func TestValidZero(t *testing.T) {
	got, err := Extract(fixture(), 2, 2, []Cell{{1, 0}})
	if err != nil {
		t.Fatal(err)
	}
	if got[0] != 0 {
		t.Fatalf("valid zero expected, got %d", got[0])
	}
}
