package engine

import "sync/atomic"

// Stats records engine observability counters. Durations are stored as
// nanoseconds in atomics so worker order cannot affect them.
type Stats struct {
	SARBusyNS          atomic.Int64
	ComputeBusyNS      atomic.Int64
	PersistBusyNS      atomic.Int64
	SARQueueWaitNS     atomic.Int64
	ComputeQueueWaitNS atomic.Int64
	PersistQueueWaitNS atomic.Int64
	SARActive          atomic.Int64
	ComputeActive      atomic.Int64
	PersistActive      atomic.Int64
	SARPeak            atomic.Int64
	ComputePeak        atomic.Int64
	PersistPeak        atomic.Int64
	SARTasks           atomic.Int64
	ComputeTasks       atomic.Int64
	PersistTasks       atomic.Int64
	Retries            atomic.Int64
	Resumed            atomic.Int64
	Failed             atomic.Int64
	CheckpointErrors   atomic.Int64
}

func bumpPeak(peak *atomic.Int64, value int64) {
	for {
		current := peak.Load()
		if value <= current || peak.CompareAndSwap(current, value) {
			return
		}
	}
}

func enter(active, peak *atomic.Int64) {
	value := active.Add(1)
	bumpPeak(peak, value)
}

func leave(active *atomic.Int64) {
	active.Add(-1)
}
