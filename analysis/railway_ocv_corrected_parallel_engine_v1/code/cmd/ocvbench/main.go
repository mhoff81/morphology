// Command ocvbench measures the corrected engine on identical synthetic
// workloads across the three required worker configurations. All results are
// measured on synthetic data and are not scientific evidence.
package main

import (
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"runtime"
	"sync"
	"sync/atomic"
	"time"

	"railwayocv/internal/engine"
)

type benchConfig struct {
	Name           string `json:"name"`
	SARWorkers     int    `json:"sar_io_workers"`
	ComputeWorkers int    `json:"ocv_compute_workers"`
	PersistWorkers int    `json:"persistence_workers"`
	QueueCapacity  int    `json:"queue_capacity"`
}

type workItem struct {
	spec engine.AcquisitionSpec
	grid [][]float64
}

func main() {
	out := flag.String("out", "", "output JSON path")
	acquisitions := flag.Int("acquisitions", 96, "synthetic acquisition count")
	series := flag.Int("series", 12, "synthetic series count")
	delay := flag.Duration("delay", 2*time.Millisecond, "synthetic per-fetch I/O delay")
	flag.Parse()
	work := buildWork(*acquisitions, *series)
	configs := []benchConfig{
		{"io4_compute4_persist2", 4, 4, 2, 32},
		{"io4_compute8_persist4", 4, 8, 4, 32},
		{"io8_compute8_persist4", 8, 8, 4, 32},
	}
	measurements := make([]map[string]any, 0, len(configs))
	for _, config := range configs {
		measurements = append(measurements, measure(config, work, *delay))
	}
	report := map[string]any{
		"schema":             "railway-ocv-benchmark-results/1",
		"data_label":         "SYNTHETIC_ENGINE_BENCHMARK_NOT_SCIENTIFIC_EVIDENCE",
		"acquisitions":       *acquisitions,
		"series":             *series,
		"synthetic_delay_ns": delay.Nanoseconds(),
		"measurements":       measurements,
		"notes": []string{
			"Identical synthetic workload for every configuration.",
			"Peak heap sampled from runtime.MemStats during the run.",
			"Cache reuse measured by a second run against the same private store.",
			"Timings are volatile and excluded from scientific hashes.",
		},
	}
	data, err := json.MarshalIndent(report, "", "  ")
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	if *out != "" {
		if err := os.WriteFile(*out, data, 0o644); err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(2)
		}
		return
	}
	os.Stdout.Write(data)
}

func measure(config benchConfig, work []workItem, delay time.Duration) map[string]any {
	root, err := os.MkdirTemp("", "ocvbench-*")
	if err != nil {
		panic(err)
	}
	defer os.RemoveAll(root)
	store := engine.NewFileStore(root)
	engConfig := engine.DefaultConfig()
	engConfig.SARWorkers = config.SARWorkers
	engConfig.ComputeWorkers = config.ComputeWorkers
	engConfig.PersistWorkers = config.PersistWorkers
	engConfig.QueueCapacity = config.QueueCapacity
	source := newWorkSource(work, delay)
	eng, err := engine.New(engConfig, source, store)
	if err != nil {
		panic(err)
	}
	stopSample := startPeakSampler()
	started := time.Now()
	report, err := eng.Run(context.Background(), specs(work))
	if err != nil {
		panic(err)
	}
	wall := time.Since(started)
	peakHeap := stopSample()
	resumed, secondFetch := measureReuse(engConfig, work, store, delay)
	return map[string]any{
		"config":                 config,
		"acquisitions":           len(work),
		"series":                 len(report.Series),
		"wall_seconds":           wall.Seconds(),
		"acquisition_throughput": float64(len(work)) / wall.Seconds(),
		"compute_throughput":     float64(eng.Stats.ComputeTasks.Load()) / wall.Seconds(),
		"p_aggregation_total_ms": float64(eng.Stats.PersistBusyNS.Load()) / 1e6,
		"p_aggregation_avg_ms":   float64(eng.Stats.PersistBusyNS.Load()) / 1e6 / float64(len(report.Series)),
		"peak_heap_bytes":        peakHeap,
		"queue_wait": map[string]float64{
			"sar_avg_ms":     averageMS(eng.Stats.SARQueueWaitNS.Load(), eng.Stats.SARTasks.Load()),
			"compute_avg_ms": averageMS(eng.Stats.ComputeQueueWaitNS.Load(), eng.Stats.ComputeTasks.Load()),
			"persist_avg_ms": averageMS(eng.Stats.PersistQueueWaitNS.Load(), eng.Stats.PersistTasks.Load()),
		},
		"worker_utilization": map[string]float64{
			"sar_io":      utilization(eng.Stats.SARBusyNS.Load(), config.SARWorkers, wall),
			"ocv_compute": utilization(eng.Stats.ComputeBusyNS.Load(), config.ComputeWorkers, wall),
			"persistence": utilization(eng.Stats.PersistBusyNS.Load(), config.PersistWorkers, wall),
		},
		"cache_reuse": map[string]any{
			"second_run_resumed": resumed,
			"second_run_fetches": secondFetch,
			"reuse_ratio":        float64(resumed) / float64(len(work)),
		},
		"retry_count":  eng.Stats.Retries.Load(),
		"failed_count": eng.Stats.Failed.Load(),
	}
}

func measureReuse(config engine.Config, work []workItem, store engine.Store,
	delay time.Duration) (int64, int64) {
	source := newWorkSource(work, delay)
	eng, err := engine.New(config, source, store)
	if err != nil {
		panic(err)
	}
	if _, err := eng.Run(context.Background(), specs(work)); err != nil {
		panic(err)
	}
	return eng.Stats.Resumed.Load(), source.fetches.Load()
}

func startPeakSampler() func() uint64 {
	var peak atomic.Uint64
	done := make(chan struct{})
	var wait sync.WaitGroup
	wait.Add(1)
	go func() {
		defer wait.Done()
		ticker := time.NewTicker(2 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-done:
				return
			case <-ticker.C:
				var stats runtime.MemStats
				runtime.ReadMemStats(&stats)
				for {
					current := peak.Load()
					if stats.HeapAlloc <= current || peak.CompareAndSwap(current, stats.HeapAlloc) {
						break
					}
				}
			}
		}
	}()
	return func() uint64 {
		close(done)
		wait.Wait()
		return peak.Load()
	}
}

func averageMS(totalNS, count int64) float64 {
	if count == 0 {
		return 0
	}
	return float64(totalNS) / 1e6 / float64(count)
}

func utilization(busyNS int64, workers int, wall time.Duration) float64 {
	if workers <= 0 || wall <= 0 {
		return 0
	}
	value := float64(busyNS) / float64(wall.Nanoseconds()) / float64(workers)
	if value > 1 {
		return 1
	}
	return value
}
