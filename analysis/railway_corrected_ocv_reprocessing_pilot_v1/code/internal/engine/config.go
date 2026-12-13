package engine

import (
	"fmt"
	"time"
)

// Default benchmark-derived pilot concurrency. The values are defaults, not
// proven optima.
const (
	DefaultSARWorkers     = 4
	DefaultComputeWorkers = 8
	DefaultPersistWorkers = 4
	DefaultQueueCapacity  = 32
	DefaultMaxRetries     = 3
	DefaultInitialBackoff = 5 * time.Millisecond
	DefaultMaxBackoff     = 200 * time.Millisecond
	maxWorkerCount        = 256
	maxQueueCapacity      = 16384
	maxRetryCount         = 16
)

// Config is the validated engine concurrency configuration.
type Config struct {
	SARWorkers     int           `json:"sar_io_workers"`
	ComputeWorkers int           `json:"ocv_compute_workers"`
	PersistWorkers int           `json:"persistence_workers"`
	QueueCapacity  int           `json:"queue_capacity"`
	MaxRetries     int           `json:"max_retries"`
	InitialBackoff time.Duration `json:"initial_backoff_ns"`
	MaxBackoff     time.Duration `json:"max_backoff_ns"`
}

// DefaultConfig returns the pilot benchmark defaults.
func DefaultConfig() Config {
	return Config{
		SARWorkers:     DefaultSARWorkers,
		ComputeWorkers: DefaultComputeWorkers,
		PersistWorkers: DefaultPersistWorkers,
		QueueCapacity:  DefaultQueueCapacity,
		MaxRetries:     DefaultMaxRetries,
		InitialBackoff: DefaultInitialBackoff,
		MaxBackoff:     DefaultMaxBackoff,
	}
}

// Validate rejects zero, negative, or unbounded concurrency values.
func (c Config) Validate() error {
	for _, field := range []struct {
		name  string
		value int
		max   int
	}{
		{"sar_io_workers", c.SARWorkers, maxWorkerCount},
		{"ocv_compute_workers", c.ComputeWorkers, maxWorkerCount},
		{"persistence_workers", c.PersistWorkers, maxWorkerCount},
		{"queue_capacity", c.QueueCapacity, maxQueueCapacity},
	} {
		if field.value < 1 {
			return fmt.Errorf("%s must be at least 1", field.name)
		}
		if field.value > field.max {
			return fmt.Errorf("%s exceeds the bounded maximum %d", field.name, field.max)
		}
	}
	if c.MaxRetries < 0 || c.MaxRetries > maxRetryCount {
		return fmt.Errorf("max_retries must be within [0,%d]", maxRetryCount)
	}
	if c.InitialBackoff < 0 || c.MaxBackoff < 0 || c.MaxBackoff < c.InitialBackoff {
		return fmt.Errorf("backoff bounds are invalid")
	}
	return nil
}
