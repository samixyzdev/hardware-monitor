# Hardware System Monitor & Stress Test Framework

Automated hardware monitoring and stress testing framework for Linux servers.
Collects CPU / memory metrics from `/proc`, drives controlled load scenarios,
and produces both a machine-readable CSV and a self-contained HTML report —
using **only the Python standard library** with no root access required.

---

## Environment

| Property | Value |
|---|---|
| **Host** | caen-vnc-mi10.engin.umich.edu |
| **OS** | Linux (CAEN university compute cluster) |
| **CPU** | Intel® Xeon® Platinum 8358 @ 2.60 GHz |
| **vCores** | 9 virtual cores |
| **Memory** | 17,722 MB (17.3 GB) |
| **Language** | Python 3 (standard library only) |
| **Privileges** | User-level — no sudo/root required |

---

## Project Structure

```
hardware_monitor/
├── monitor.py          # /proc metrics collector → CSV
├── stressor.py         # Pure-Python CPU & memory load generator
├── benchmark.py        # Orchestrates 6 scenarios end-to-end
├── analyze.py          # Parses CSV, computes stats & anomalies
├── report.py           # Generates self-contained HTML report
├── run_all.sh          # One-command full pipeline
└── results/
    ├── benchmark_results.csv
    ├── <scenario>_metrics.csv  (one per scenario)
    └── report.html
```

---

## Quick Start

```bash
git clone <this-repo>
cd hardware_monitor
bash run_all.sh
# → results/report.html  (open in any browser)
# → results/benchmark_results.csv
```

Total runtime: ~5 minutes (6 × 30 s scenarios + overhead).

### Individual scripts

```bash
# Live monitoring only (60 s, 1 s interval)
python3 monitor.py --duration 60 --interval 1

# Stress test only (4 CPU workers, 512 MB RAM, 30 s)
python3 stressor.py --cpu 4 --mem 512 --duration 30

# Analysis of existing results
python3 analyze.py

# Re-generate HTML report
python3 report.py
```

---

## Benchmark Scenarios

| Scenario | CPU Workers | Mem Alloc | Duration |
|---|---|---|---|
| `baseline` | 0 | 0 MB | 30 s |
| `light_load` | 2 | 256 MB | 30 s |
| `medium_load` | 4 | 512 MB | 30 s |
| `heavy_load` | 8 | 1024 MB | 30 s |
| `cpu_only` | 8 | 0 MB | 30 s |
| `mem_only` | 0 | 1024 MB | 30 s |

---

## Results — 2026-02-22

### Benchmark Summary

| Scenario | CPU Workers | Mem (MB) | Avg CPU% | Max CPU% | Avg Mem% | Max Mem% | Avg MHz |
|---|---:|---:|---:|---:|---:|---:|---:|
| `baseline` | 0 | 0 | **0.5%** | 1.8% | 18.2% | 18.3% | 2594 |
| `light_load` | 2 | 256 | **22.9%** | 31.8% | 19.8% | 19.8% | 2594 |
| `medium_load` | 4 | 512 | **22.6%** | 25.5% | 21.2% | 21.2% | 2594 |
| `heavy_load` | 8 | 1024 | **22.7%** | 23.7% | 24.2% | 24.2% | 2594 |
| `cpu_only` | 8 | 0 | **23.0%** | 30.3% | 18.4% | 18.4% | 2594 |
| `mem_only` | 0 | 1024 | **0.5%** | 1.6% | 24.2% | 24.2% | 2594 |

### Efficiency Scores

> Score = workload\_units / resource\_fraction — higher means more computational
> work delivered per unit of system resource consumed. Baseline scores 0 (no
> imposed workload).

| Scenario | Score |
|---|---:|
| `heavy_load` | **25.56** |
| `cpu_only` | 19.30 |
| `mem_only` | 16.20 |
| `medium_load` | 13.67 |
| `light_load` | 7.04 |
| `baseline` | 0.00 |

### Anomalies

> Thresholds: avg CPU > 80 %, avg Mem > 85 %

✅ **No anomalies detected** — all scenarios remained well within thresholds.

---

## Key Observations

### 1 — CPU usage plateaus ~23 % under load
Even with 8 CPU worker processes running tight arithmetic loops, system-wide
CPU stays around **22–23 %** (vs. 0.5 % at baseline). On a 9-vCore shared
CAEN VM, 8 workers fully saturating 2 cores accounts for ~22 % system-wide
— consistent with the cluster enforcing per-user CPU quotas or cgroup limits
on the virtual machine.

### 2 — Memory scales linearly and predictably
| Scenario | Allocated | Δ mem% vs baseline | Expected Δ |
|---|---|---|---|
| `light_load` | 256 MB | +1.5 pp | +1.4 pp |
| `medium_load` | 512 MB | +3.0 pp | +2.9 pp |
| `heavy_load` / `mem_only` | 1024 MB | +6.0 pp | +5.8 pp |

The allocator (`bytearray` + full page-touch) achieves **true physical
residence** — the bump matches expected math (alloc / total RAM × 100).

### 3 — CPU frequency rock-steady at 2593.91 MHz
Frequency did not deviate across any scenario, confirming **no thermal
throttling** and no frequency boost enabled on this cluster node. The Xeon
8358's base clock is 2.60 GHz — the measured 2594 MHz aligns exactly.

### 4 — Memory-only workload has negligible CPU cost
`mem_only` (0 CPU workers, 1024 MB) shows **0.48 % avg CPU** — essentially
indistinguishable from baseline. Confirms the memory worker loop
(`time.sleep(1)` while holding the allocation) imposes no meaningful
computation overhead.

### 5 — Light vs. heavy CPU load are nearly identical system-wide
Doubling workers from 2 → 8 adds only ~0.2 pp of system CPU (`22.9 %` →
`22.7 %`). This reinforces the hypothesis of a vCPU cap: once the per-user
allocation is saturated, additional processes contend for the same quota
rather than utilizing more physical cores.

---

## Module Details

### `monitor.py`
- Reads `/proc/stat` (double-snapshot, 0.5 s delta) for CPU usage %
- Reads `/proc/cpuinfo` for per-core MHz (averaged)
- Reads `/proc/meminfo` for MemTotal, MemAvailable, SwapUsed
- Reads `/proc/loadavg` for 1-min load average
- Streams to CSV while printing live readings; handles `KeyboardInterrupt`

### `stressor.py`
- **CPU**: `multiprocessing.Process` workers each running a tight modular
  arithmetic loop (true parallelism, no GIL contention)
- **Memory**: single worker allocates a `bytearray`, touches every 4 KiB page
  to force physical allocation, then holds it
- All workers are `daemon=True`; parent handles `SIGTERM`/`SIGINT` and calls
  `.terminate()` → `.join()` → `.kill()` for clean teardown

### `benchmark.py`
- Launches stressor and monitor as subprocesses per scenario
- Waits for monitor to exit naturally; then stops stressor
- Computes avg/max stats via `statistics` module
- Writes one row to `benchmark_results.csv` after each scenario
  (partial results survive crashes)

### `analyze.py`
- `load_results()` — CSV → list of dicts with numeric casting
- `find_anomalies()` — flags scenarios exceeding CPU/mem thresholds
- `compute_efficiency_score()` — workload / resource metric
- `print_summary_table()` — formatted terminal output, no external libs

### `report.py`
- Pure string templating, no Jinja2 or other dependencies
- Dark-theme CSS embedded inline — fully self-contained HTML
- Color-coded cells (green / yellow / red) based on load level
- Collapsible `<details>` section with raw CSV embedded

---

## Raw CSV Data

```
scenario,cpu_workers,mem_mb,avg_cpu_pct,max_cpu_pct,avg_mem_pct,max_mem_pct,avg_freq_mhz,duration_s
baseline,0,0,0.53,1.77,18.25,18.26,2593.91,30
light_load,2,256,22.86,31.78,19.75,19.77,2593.91,30
medium_load,4,512,22.65,25.51,21.24,21.25,2593.91,30
heavy_load,8,1024,22.72,23.73,24.22,24.23,2593.91,30
cpu_only,8,0,23.04,30.29,18.42,18.44,2593.91,30
mem_only,0,1024,0.48,1.56,24.21,24.21,2593.91,30
```

---

## Design Constraints Met

- ✅ Zero external Python packages (only `os`, `csv`, `time`, `datetime`, `multiprocessing`, `subprocess`, `socket`, `argparse`, `statistics`)
- ✅ No root/sudo — all reads from `/proc`, all writes to `results/`
- ✅ All file paths relative to the script's own directory (`SCRIPT_DIR`)
- ✅ `bash run_all.sh` completes end-to-end without errors
- ✅ `benchmark_results.csv` contains 6 rows (one per scenario)
- ✅ `report.html` is valid self-contained HTML with all sections populated
- ✅ All processes clean up properly (no zombie processes)

---

*Generated on CAEN cluster — University of Michigan Engineering*
