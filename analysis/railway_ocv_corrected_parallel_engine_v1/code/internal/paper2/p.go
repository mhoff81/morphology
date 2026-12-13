package paper2

import (
	"errors"
	"fmt"
	"sort"
	"strconv"
)

// Observation eligibility vocabulary frozen by the Paper-2 contract.
const (
	StatusEligibleNonempty = "ELIGIBLE_NONEMPTY_MASK"
	StatusEligibleEmpty    = "ELIGIBLE_EMPTY_MASK"
	StatusUnavailable      = "UNAVAILABLE_OBSERVATION"
	StatusIneligible       = "INELIGIBLE_OBSERVATION"
)

// Result statuses returned by ComputePersistence.
const (
	PDefined             = "DEFINED"
	PEmptyMajorityShape  = "EMPTY_MAJORITY_SHAPE_POPULATION"
	POperatorVersion     = "PAPER2_P_V1"
	PContractVersionNote = "paper2-p/1"
)

// ErrDuplicateAcquisition is returned when two eligible observations share an
// acquisition identity. Paper 2 is silent on duplicates, so the operator fails
// closed rather than double-counting one acquisition.
var ErrDuplicateAcquisition = errors.New("duplicate eligible acquisition identity")

// Observation is one temporal observation supplied to the P operator.
type Observation struct {
	ObservationID string  `json:"observation_id"`
	AcquisitionID string  `json:"acquisition_id"`
	Timestamp     string  `json:"timestamp"`
	Status        string  `json:"status"`
	Shape         []int   `json:"shape"`
	Mask          [][]int `json:"mask"`
}

// ObservationResult is the per-observation P outcome.
type ObservationResult struct {
	ObservationID string   `json:"observation_id"`
	AcquisitionID string   `json:"acquisition_id"`
	Status        string   `json:"status"`
	P             *float64 `json:"P"`
	PFracGE50     *float64 `json:"P_frac_ge_50pct"`
	PFracGE30     *float64 `json:"P_frac_ge_30pct"`
	Reason        string   `json:"reason"`
	InDenominator bool     `json:"in_denominator"`
}

// Result is the complete P operator result for one series.
type Result struct {
	Status                string              `json:"status"`
	MajorityShape         []int               `json:"majority_shape"`
	NUsed                 int                 `json:"n_used"`
	Frequency             [][]float64         `json:"frequency"`
	Observations          []ObservationResult `json:"observations"`
	NMajorityObservations int                 `json:"n_majority_observations"`
	NSeriesObservations   int                 `json:"n_series_observations"`
	NDenominatorEmpty     int                 `json:"n_denominator_empty"`
	NExcludedNonMajority  int                 `json:"n_excluded_non_majority_shape"`
	NExcludedUnavailable  int                 `json:"n_excluded_unavailable"`
	NExcludedIneligible   int                 `json:"n_excluded_ineligible"`
}

type parsedObservation struct {
	Observation
	rows, cols int
	eligible   bool
	mask       [][]int
}

func parseObservations(observations []Observation) ([]parsedObservation, error) {
	parsed := make([]parsedObservation, 0, len(observations))
	for _, observation := range observations {
		item, err := parseObservation(observation)
		if err != nil {
			return nil, err
		}
		parsed = append(parsed, item)
	}
	return parsed, nil
}

func parseObservation(observation Observation) (parsedObservation, error) {
	item := parsedObservation{Observation: observation}
	switch observation.Status {
	case StatusEligibleNonempty, StatusEligibleEmpty:
		item.eligible = true
	case StatusUnavailable, StatusIneligible:
		item.eligible = false
	default:
		return item, fmt.Errorf("unknown observation status %q", observation.Status)
	}
	if len(observation.Shape) != 2 || observation.Shape[0] <= 0 || observation.Shape[1] <= 0 {
		return item, fmt.Errorf("invalid shape %v", observation.Shape)
	}
	item.rows, item.cols = observation.Shape[0], observation.Shape[1]
	if observation.Mask != nil {
		mask, err := validateMask(observation.Mask, item.rows, item.cols)
		if err != nil {
			return item, err
		}
		item.mask = mask
	} else if item.eligible {
		return item, fmt.Errorf("eligible observation %q has no mask", observation.ObservationID)
	}
	if item.eligible {
		nonempty := maskNonempty(item.mask)
		if observation.Status == StatusEligibleNonempty && !nonempty {
			return item, fmt.Errorf("ELIGIBLE_NONEMPTY_MASK %q carries an empty mask", observation.ObservationID)
		}
		if observation.Status == StatusEligibleEmpty && nonempty {
			return item, fmt.Errorf("ELIGIBLE_EMPTY_MASK %q carries a non-empty mask", observation.ObservationID)
		}
	}
	return item, nil
}

func validateMask(mask [][]int, rows, cols int) ([][]int, error) {
	if len(mask) != rows {
		return nil, fmt.Errorf("mask has %d rows, expected %d", len(mask), rows)
	}
	out := make([][]int, rows)
	for r, row := range mask {
		if len(row) != cols {
			return nil, fmt.Errorf("mask row %d has %d cols, expected %d", r, len(row), cols)
		}
		clean := make([]int, cols)
		for c, value := range row {
			if value != 0 && value != 1 {
				return nil, fmt.Errorf("mask cell (%d,%d)=%d is not binary", r, c, value)
			}
			clean[c] = value
		}
		out[r] = clean
	}
	return out, nil
}

func maskNonempty(mask [][]int) bool {
	for _, row := range mask {
		for _, value := range row {
			if value != 0 {
				return true
			}
		}
	}
	return false
}

func checkDuplicates(parsed []parsedObservation) error {
	seen := make(map[string]string, len(parsed))
	for _, item := range parsed {
		if !item.eligible {
			continue
		}
		if _, exists := seen[item.AcquisitionID]; exists {
			return fmt.Errorf("%w %q", ErrDuplicateAcquisition, item.AcquisitionID)
		}
		seen[item.AcquisitionID] = item.ObservationID
	}
	return nil
}

func sortedObservations(parsed []parsedObservation) []parsedObservation {
	ordered := append([]parsedObservation(nil), parsed...)
	sort.SliceStable(ordered, func(i, j int) bool {
		a, b := ordered[i], ordered[j]
		if a.Timestamp != b.Timestamp {
			return a.Timestamp < b.Timestamp
		}
		if a.AcquisitionID != b.AcquisitionID {
			return a.AcquisitionID < b.AcquisitionID
		}
		return a.ObservationID < b.ObservationID
	})
	return ordered
}

func shapeKey(rows, cols int) string {
	return strconv.Itoa(rows) + "x" + strconv.Itoa(cols)
}

func majorityShape(series []parsedObservation) (parsedObservation, int, bool) {
	counts := map[string]int{}
	first := map[string]int{}
	order := make([]string, 0, len(series))
	for index, item := range series {
		key := shapeKey(item.rows, item.cols)
		if _, seen := first[key]; !seen {
			first[key] = index
			order = append(order, key)
		}
		counts[key]++
	}
	if len(order) == 0 {
		return parsedObservation{}, 0, false
	}
	var best parsedObservation
	bestKey := ""
	bestCount := -1
	for _, key := range order {
		if counts[key] > bestCount {
			bestCount = counts[key]
			bestKey = key
		}
	}
	for _, item := range series {
		if shapeKey(item.rows, item.cols) == bestKey {
			best = item
			break
		}
	}
	return best, bestCount, true
}
