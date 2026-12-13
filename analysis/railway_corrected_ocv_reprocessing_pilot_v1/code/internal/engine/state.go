package engine

import "railwaysref/internal/paper2"

// TerminalState is the terminal state of one acquisition job.
type TerminalState string

// Frozen terminal states.
const (
	StateSuccessNonempty TerminalState = "SUCCESS_NONEMPTY"
	StateSuccessEmpty    TerminalState = "SUCCESS_EMPTY"
	StateUnavailable     TerminalState = "UNAVAILABLE"
	StateIneligible      TerminalState = "INELIGIBLE"
	StateFailed          TerminalState = "FAILED"
)

// Valid reports whether the terminal state is frozen.
func (s TerminalState) Valid() bool {
	switch s {
	case StateSuccessNonempty, StateSuccessEmpty, StateUnavailable,
		StateIneligible, StateFailed:
		return true
	default:
		return false
	}
}

// Paper2Status maps a successful terminal state to the Paper-2 observation
// eligibility vocabulary. FAILED is intentionally not mapped: it is handled at
// the persistence barrier as NOT_ASSESSABLE, never as a zero observation.
func (s TerminalState) Paper2Status() string {
	switch s {
	case StateSuccessNonempty:
		return paper2.StatusEligibleNonempty
	case StateSuccessEmpty:
		return paper2.StatusEligibleEmpty
	case StateUnavailable:
		return paper2.StatusUnavailable
	case StateIneligible:
		return paper2.StatusIneligible
	default:
		return ""
	}
}
