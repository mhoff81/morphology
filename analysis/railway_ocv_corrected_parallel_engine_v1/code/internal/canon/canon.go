// Package canon provides deterministic, order-independent digest helpers.
//
// Every identity and result hash in the engine is derived from a
// length-prefixed byte encoding rather than from JSON float formatting. This
// keeps digests stable across platforms and independent of worker execution
// order. It is deliberately not the Paper-2 canonical artifact writer; the
// stage build script owns the canonical ASCII JSON artifact hashes.
package canon

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"strconv"
)

// Digest returns the SHA-256 of the length-prefixed parts in order.
func Digest(parts ...string) string {
	hasher := sha256.New()
	var length [8]byte
	for _, part := range parts {
		binary.LittleEndian.PutUint64(length[:], uint64(len(part)))
		_, _ = hasher.Write(length[:])
		_, _ = hasher.Write([]byte(part))
	}
	return hex.EncodeToString(hasher.Sum(nil))
}

// Float renders a float deterministically using the shortest round-trip form.
func Float(value float64) string {
	return strconv.FormatFloat(value, 'g', -1, 64)
}

// Int renders an integer deterministically.
func Int(value int) string {
	return strconv.Itoa(value)
}
