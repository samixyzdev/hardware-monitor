#!/usr/bin/env python3
"""
benchmark.py - Benchmark orchestrator

Runs predefined stress scenarios sequentially, collects metrics for each,
and writes a summary CSV to results/benchmark_results.csv.

Usage:
    python3 benchmark.py
"""

import os
import csv
import sys
import time
import statistics
import subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(SCRIPT_DIR, 'results')

STRESSOR_SCRIPT = os.path.join(SCRIPT_DIR, 'stressor.py')
MONITOR_SCRIPT  = os.path.join(SCRIPT_DIR, 'monitor.py')
BENCHMARK_CSV   = os.path.join(RESULTS_DIR, 'benchmark_results.csv')

# Predefined scenarios -------------------------------------------------------
SCENARIOS = [
    {'name': 'baseline',    'cpu': 0, 'mem':    0, 'duration': 30},
    {'name': 'light_load',  'cpu': 2, 'mem':  256, 'duration': 30},
    {'name': 'medium_load', 'cpu': 4, 'mem':  512, 'duration': 30},
    {'name': 'heavy_load',  'cpu': 8, 'mem': 1024, 'duration': 30},
    {'name': 'cpu_only',    'cpu': 8, 'mem':    0, 'duration': 30},
    {'name': 'mem_only',    'cpu': 0, 'mem': 1024, 'duration': 30},
]

BENCHMARK_FIELDS = [
    'scenario', 'cpu_workers', 'mem_mb',
    'avg_cpu_pct', 'max_cpu_pct',
    'avg_mem_pct', 'max_mem_pct',
    'avg_freq_mhz', 'duration_s',
]

COOLDOWN_SECS = 5   # pause between scenarios to let the system settle


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_metrics_csv(filepath):
    """Return list of dicts from a scenario metrics CSV."""
    rows = []
    try:
        with open(filepath, 'r') as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                rows.append(row)
    except FileNotFoundError:
        print(f'  [warn] metrics file not found: {filepath}')
    return rows


def _safe_floats(rows, key):
    """Extract a list of floats for `key` from rows, skipping bad values."""
    result = []
    for r in rows:
        try:
            result.append(float(r[key]))
        except (KeyError, ValueError, TypeError):
            pass
    return result


def _scenario_stats(metrics_rows):
    """Compute avg/max summary statistics from a list of metric rows."""
    if not metrics_rows:
        return {'avg_cpu_pct': 0, 'max_cpu_pct': 0,
                'avg_mem_pct': 0, 'max_mem_pct': 0,
                'avg_freq_mhz': 0}

    cpu_vals  = _safe_floats(metrics_rows, 'cpu_usage_pct')
    mem_vals  = _safe_floats(metrics_rows, 'mem_usage_pct')
    freq_vals = _safe_floats(metrics_rows, 'avg_cpu_mhz')

    def _mean(lst): return statistics.mean(lst) if lst else 0.0
    def _max(lst):  return max(lst)              if lst else 0.0

    return {
        'avg_cpu_pct':  round(_mean(cpu_vals),  2),
        'max_cpu_pct':  round(_max(cpu_vals),   2),
        'avg_mem_pct':  round(_mean(mem_vals),  2),
        'max_mem_pct':  round(_max(mem_vals),   2),
        'avg_freq_mhz': round(_mean(freq_vals), 2),
    }


def _terminate_proc(proc, name, timeout=8):
    """Gracefully terminate a subprocess; escalate to SIGKILL if needed."""
    if proc is None or proc.poll() is not None:
        return
    print(f'  [benchmark] Stopping {name} (PID {proc.pid}) ...', flush=True)
    proc.terminate()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f'  [benchmark] {name} did not exit; sending SIGKILL.', flush=True)
        proc.kill()
        proc.wait()


# ---------------------------------------------------------------------------
# Per-scenario runner
# ---------------------------------------------------------------------------

def run_scenario(scenario, python_exe):
    """
    Execute one benchmark scenario:
      1. Launch stressor (if cpu > 0 or mem > 0)
      2. Wait briefly so workers are fully ramped up
      3. Launch monitor, wait for it to finish naturally
      4. Stop stressor
      5. Compute and return summary stats
    """
    name     = scenario['name']
    cpu      = scenario['cpu']
    mem      = scenario['mem']
    duration = scenario['duration']

    metrics_file = os.path.join(RESULTS_DIR, f'{name}_metrics.csv')

    print(f'\n{"="*62}', flush=True)
    print(f'  Scenario : {name}', flush=True)
    print(f'  CPU wrk  : {cpu}   Mem: {mem} MB   Duration: {duration}s', flush=True)
    print(f'{"="*62}', flush=True)

    stressor_proc = None
    monitor_proc  = None

    try:
        # ---- Start stressor ------------------------------------------------
        if cpu > 0 or mem > 0:
            stressor_cmd = [
                python_exe, STRESSOR_SCRIPT,
                '--cpu',      str(cpu),
                '--mem',      str(mem),
                '--duration', str(duration + COOLDOWN_SECS + 10),  # generous buffer
            ]
            stressor_proc = subprocess.Popen(
                stressor_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            print(f'  [benchmark] Stressor started (PID {stressor_proc.pid})', flush=True)
            # Give workers time to allocate memory / ramp up
            time.sleep(3)
        else:
            print('  [benchmark] No stressor for this scenario.', flush=True)

        # ---- Start monitor -------------------------------------------------
        monitor_cmd = [
            python_exe, MONITOR_SCRIPT,
            '--interval', '1',
            '--duration', str(duration),
            '--output',   metrics_file,
        ]
        monitor_proc = subprocess.Popen(
            monitor_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        print(f'  [benchmark] Monitor started  (PID {monitor_proc.pid})', flush=True)

        # ---- Wait for monitor to finish ------------------------------------
        try:
            stdout, _ = monitor_proc.communicate(timeout=duration + 30)
            for line in stdout.decode('utf-8', errors='replace').splitlines():
                print(f'    {line}', flush=True)
        except subprocess.TimeoutExpired:
            print('  [benchmark] Monitor timed out; terminating.', flush=True)
            monitor_proc.kill()
            monitor_proc.wait()

    finally:
        # Always stop stressor after monitor is done
        _terminate_proc(stressor_proc, 'stressor')

    # ---- Cool-down ---------------------------------------------------------
    print(f'  [benchmark] Scenario done. Cooling down {COOLDOWN_SECS}s ...', flush=True)
    time.sleep(COOLDOWN_SECS)

    # ---- Compute stats -----------------------------------------------------
    metrics_rows = _load_metrics_csv(metrics_file)
    stats = _scenario_stats(metrics_rows)

    result = {
        'scenario':    name,
        'cpu_workers': cpu,
        'mem_mb':      mem,
        'duration_s':  duration,
        **stats,
    }

    print(
        f'  avg_cpu={result["avg_cpu_pct"]}%  max_cpu={result["max_cpu_pct"]}%'
        f'  avg_mem={result["avg_mem_pct"]}%  avg_freq={result["avg_freq_mhz"]} MHz'
        f'  ({len(metrics_rows)} samples)',
        flush=True
    )
    return result


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    python_exe = sys.executable  # same interpreter that launched benchmark.py

    print('=== Hardware Monitor Benchmark Suite ===', flush=True)
    print(f'Python: {python_exe}', flush=True)
    print(f'Results: {RESULTS_DIR}', flush=True)
    print(f'Scenarios: {len(SCENARIOS)}', flush=True)

    results = []
    for scenario in SCENARIOS:
        result = run_scenario(scenario, python_exe)
        results.append(result)

        # Persist after every scenario so partial results survive crashes
        with open(BENCHMARK_CSV, 'w', newline='') as fh:
            writer = csv.DictWriter(fh, fieldnames=BENCHMARK_FIELDS)
            writer.writeheader()
            writer.writerows(results)

    # ---- Final summary table -----------------------------------------------
    print(f'\n{"="*62}', flush=True)
    print('=== Benchmark Complete ===', flush=True)
    print(f'{"="*62}', flush=True)
    col = '{:<14} {:>7} {:>8} {:>9} {:>9}'
    print(col.format('Scenario', 'CPU%', 'MaxCPU%', 'Mem%', 'MHz'), flush=True)
    print('-' * 55, flush=True)
    for r in results:
        print(col.format(
            r['scenario'],
            f"{r['avg_cpu_pct']:.1f}",
            f"{r['max_cpu_pct']:.1f}",
            f"{r['avg_mem_pct']:.1f}",
            f"{r['avg_freq_mhz']:.0f}",
        ), flush=True)
    print(f'\nResults CSV: {BENCHMARK_CSV}', flush=True)


if __name__ == '__main__':
    main()
