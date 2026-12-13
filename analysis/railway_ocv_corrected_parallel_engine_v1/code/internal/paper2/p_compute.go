package paper2

// ComputePersistence applies the Paper-2 P operator to one series.
//
// P(d) = mean over qualified cells of the per-cell temporal recurrence
// frequency. The denominator is every eligible materialized date of the
// majority shape, including eligible empty masks; empty masks contribute zero
// but remain in the denominator. Unavailable and ineligible observations are
// excluded from the temporal set and never converted to zero.
func ComputePersistence(observations []Observation) (Result, error) {
	parsed, err := parseObservations(observations)
	if err != nil {
		return Result{}, err
	}
	if err := checkDuplicates(parsed); err != nil {
		return Result{}, err
	}
	ordered := sortedObservations(parsed)
	result := Result{Observations: make([]ObservationResult, 0, len(ordered))}
	series := make([]parsedObservation, 0, len(ordered))
	for _, item := range ordered {
		switch item.Status {
		case StatusEligibleNonempty, StatusEligibleEmpty:
			series = append(series, item)
		case StatusUnavailable:
			result.NExcludedUnavailable++
		case StatusIneligible:
			result.NExcludedIneligible++
		}
	}
	result.NSeriesObservations = len(series)

	majority, nMajority, ok := majorityShape(series)
	if !ok {
		result.Status = PEmptyMajorityShape
		for _, item := range ordered {
			result.Observations = append(result.Observations, ObservationResult{
				ObservationID: item.ObservationID,
				AcquisitionID: item.AcquisitionID,
				Status:        item.Status,
				Reason:        "NO_ELIGIBLE_MATERIALIZED_OBSERVATION",
			})
		}
		return result, nil
	}
	result.Status = PDefined
	result.MajorityShape = []int{majority.rows, majority.cols}
	result.NMajorityObservations = nMajority
	rows, cols := majority.rows, majority.cols

	counts := make([][]int, rows)
	for r := range counts {
		counts[r] = make([]int, cols)
	}
	nUsed := 0
	for _, item := range series {
		if item.rows != rows || item.cols != cols {
			continue
		}
		nUsed++
		for r := 0; r < rows; r++ {
			for c := 0; c < cols; c++ {
				counts[r][c] += item.mask[r][c]
			}
		}
	}
	result.NUsed = nUsed
	frequency := make([][]float64, rows)
	for r := 0; r < rows; r++ {
		frequency[r] = make([]float64, cols)
		for c := 0; c < cols; c++ {
			frequency[r][c] = float64(counts[r][c]) / float64(nUsed)
		}
	}
	result.Frequency = frequency

	for _, item := range ordered {
		result.Observations = append(result.Observations, applyP(item, frequency, rows, cols))
	}
	for _, item := range series {
		switch {
		case item.rows != rows || item.cols != cols:
			result.NExcludedNonMajority++
		case item.Status == StatusEligibleEmpty:
			result.NDenominatorEmpty++
		}
	}
	return result, nil
}

func applyP(item parsedObservation, frequency [][]float64, rows, cols int) ObservationResult {
	record := ObservationResult{
		ObservationID: item.ObservationID,
		AcquisitionID: item.AcquisitionID,
		Status:        item.Status,
	}
	if !item.eligible {
		record.Reason = "NOT_IN_TEMPORAL_SET"
		return record
	}
	if item.rows != rows || item.cols != cols {
		record.Reason = "NON_MAJORITY_SHAPE"
		return record
	}
	record.InDenominator = true
	if item.Status == StatusEligibleEmpty {
		record.Reason = "EMPTY_OWN_MASK_CONTRIBUTES_ZERO"
		return record
	}
	sum, count, ge50, ge30 := 0.0, 0, 0, 0
	compensation := 0.0
	for r := 0; r < rows; r++ {
		for c := 0; c < cols; c++ {
			if item.mask[r][c] == 0 {
				continue
			}
			value := frequency[r][c]
			adjusted := value - compensation
			next := sum + adjusted
			compensation = (next - sum) - adjusted
			sum = next
			count++
			if value >= 0.5 {
				ge50++
			}
			if value >= 0.3 {
				ge30++
			}
		}
	}
	mean := sum / float64(count)
	frac50 := float64(ge50) / float64(count)
	frac30 := float64(ge30) / float64(count)
	record.P = &mean
	record.PFracGE50 = &frac50
	record.PFracGE30 = &frac30
	record.Reason = "DEFINED"
	return record
}

// PMap returns the per-observation P values keyed by observation identity.
func (r Result) PMap() map[string]*float64 {
	out := make(map[string]*float64, len(r.Observations))
	for _, observation := range r.Observations {
		out[observation.ObservationID] = observation.P
	}
	return out
}
