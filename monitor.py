#!/usr/bin/env python3
"""
monitor.py - Core hardware metrics collector

Reads from /proc filesystem and logs metrics to CSV.
No root access required; no external packages required.

Usage:
    python3 monitor.py [--interval SECONDS] [--duration SECONDS] [--output FILE]
"""

import os
import csv
import time
import argparse
import datetime

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(SCRIPT_DIR, 'results')

FIELDNAMES = [
    'timestamp', 'cpu_usage_pct', 'mem_used_kb', 'mem_total_kb',
    'mem_usage_pct', 'avg_cpu_mhz', 'load_avg_1m', 'swap_used_kb'
]


# ---------------------------------------------------------------------------
# /proc readers
# ---------------------------------------------------------------------------

def _read_cpu_stat():
    """Return list of ints from the aggregate 'cpu' line of /proc/stat."""
    with open('/proc/stat', 'r') as fh:
        for line in fh:
            if line.startswith('cpu '):
                return [int(x) for x in line.split()[1:]]
    return []


def _compute_cpu_pct(stat_a, stat_b):
    """
    Compute CPU usage percentage between two /proc/stat snapshots.
    Fields: user nice system idle iowait irq softirq steal guest guest_nice
    """
    if not stat_a or not stat_b:
        return 0.0
    total_a = sum(stat_a)
    total_b = sum(stat_b)
    # idle = idle (index 3) + iowait (index 4, if present)
    idle_a = stat_a[3] + (stat_a[4] if len(stat_a) > 4 else 0)
    idle_b = stat_b[3] + (stat_b[4] if len(stat_b) > 4 else 0)
    total_delta = total_b - total_a
    idle_delta = idle_b - idle_a
    if total_delta == 0:
        return 0.0
    usage = 100.0 * (1.0 - idle_delta / total_delta)
    return max(0.0, min(100.0, usage))


def _read_cpu_mhz():
    """Return average CPU MHz across all cores from /proc/cpuinfo."""
    freqs = []
    with open('/proc/cpuinfo', 'r') as fh:
        for line in fh:
            if line.startswith('cpu MHz'):
                parts = line.split(':', 1)
                if len(parts) == 2:
                    try:
                        freqs.append(float(parts[1].strip()))
                    except ValueError:
                        pass
    return sum(freqs) / len(freqs) if freqs else 0.0


def _read_meminfo():
    """Return dict of key values from /proc/meminfo (all in kB)."""
    info = {}
    with open('/proc/meminfo', 'r') as fh:
        for line in fh:
            parts = line.split()
            if len(parts) >= 2:
                key = parts[0].rstrip(':')
                try:
                    info[key] = int(parts[1])
                except ValueError:
                    pass
    return info


def _read_loadavg():
    """Return (1-min, 5-min, 15-min) load averages from /proc/loadavg."""
    with open('/proc/loadavg', 'r') as fh:
        parts = fh.read().split()
    return float(parts[0]), float(parts[1]), float(parts[2])


# ---------------------------------------------------------------------------
# Snapshot collector
# ---------------------------------------------------------------------------

def collect_metrics(delta_secs=0.5):
    """
    Collect one metrics snapshot.

    Sleeps `delta_secs` internally to compute the CPU delta; callers should
    account for this in their outer sleep/timing logic.
    """
    stat_a = _read_cpu_stat()
    time.sleep(delta_secs)
    stat_b = _read_cpu_stat()

    cpu_pct = _compute_cpu_pct(stat_a, stat_b)
    avg_mhz = _read_cpu_mhz()

    mem = _read_meminfo()
    mem_total = mem.get('MemTotal', 0)
    mem_available = mem.get('MemAvailable', 0)
    mem_used = mem_total - mem_available
    mem_pct = 100.0 * mem_used / mem_total if mem_total else 0.0
    swap_total = mem.get('SwapTotal', 0)
    swap_free = mem.get('SwapFree', 0)
    swap_used = swap_total - swap_free

    load_1m, _load_5m, _load_15m = _read_loadavg()

    return {
        'timestamp':     datetime.datetime.now().isoformat(),
        'cpu_usage_pct': round(cpu_pct, 2),
        'mem_used_kb':   mem_used,
        'mem_total_kb':  mem_total,
        'mem_usage_pct': round(mem_pct, 2),
        'avg_cpu_mhz':   round(avg_mhz, 2),
        'load_avg_1m':   load_1m,
        'swap_used_kb':  swap_used,
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description='Hardware metrics collector')
    parser.add_argument('--interval', type=float, default=1.0,
                        help='Sampling interval in seconds (default: 1)')
    parser.add_argument('--duration', type=float, default=60.0,
                        help='Total collection duration in seconds (default: 60)')
    parser.add_argument('--output', type=str, default=None,
                        help='Output CSV path (default: results/metrics_log.csv)')
    args = parser.parse_args()

    os.makedirs(RESULTS_DIR, exist_ok=True)
    output_path = args.output or os.path.join(RESULTS_DIR, 'metrics_log.csv')

    # delta used for the internal CPU measurement sleep
    delta = min(0.5, args.interval * 0.5)

    print(f"[monitor] duration={args.duration}s  interval={args.interval}s  → {output_path}")

    start = time.monotonic()
    try:
        with open(output_path, 'w', newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=FIELDNAMES)
            writer.writeheader()

            while True:
                loop_start = time.monotonic()
                elapsed_total = loop_start - start
                if elapsed_total >= args.duration:
                    break

                metrics = collect_metrics(delta_secs=delta)
                writer.writerow(metrics)
                csvfile.flush()

                print(
                    f"  [{metrics['timestamp']}]"
                    f"  CPU: {metrics['cpu_usage_pct']:5.1f}%"
                    f"  Mem: {metrics['mem_usage_pct']:5.1f}%"
                    f"  Freq: {metrics['avg_cpu_mhz']:7.1f} MHz"
                    f"  Load: {metrics['load_avg_1m']:.2f}",
                    flush=True
                )

                # sleep for the remainder of the requested interval
                loop_elapsed = time.monotonic() - loop_start
                remaining_interval = args.interval - loop_elapsed
                remaining_total = args.duration - (time.monotonic() - start)
                sleep_time = min(remaining_interval, remaining_total)
                if sleep_time > 0:
                    time.sleep(sleep_time)

    except KeyboardInterrupt:
        print('\n[monitor] Interrupted by user.')

    print(f'[monitor] Done. Metrics written to {output_path}')


if __name__ == '__main__':
    main()
