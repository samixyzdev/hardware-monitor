#!/usr/bin/env python3
"""
analyze.py - Data analysis for benchmark results

Loads benchmark_results.csv, computes insights, detects anomalies, and
pretty-prints a summary table — all using only the Python standard library.

Usage:
    python3 analyze.py
"""

import os
import csv
import statistics

SCRIPT_DIR       = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR      = os.path.join(SCRIPT_DIR, 'results')
BENCHMARK_RESULTS = os.path.join(RESULTS_DIR, 'benchmark_results.csv')

NUMERIC_FIELDS = [
    'cpu_workers', 'mem_mb',
    'avg_cpu_pct', 'max_cpu_pct',
    'avg_mem_pct', 'max_mem_pct',
    'avg_freq_mhz', 'duration_s',
]


# ---------------------------------------------------------------------------
# Public API functions (used by report.py too)
# ---------------------------------------------------------------------------

def load_results(filepath):
    """
    Load benchmark results CSV.

    Returns:
        list[dict]: One dict per scenario with numeric fields pre-cast to float.
    """
    results = []
    with open(filepath, 'r', newline='') as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            for key in NUMERIC_FIELDS:
                if key in row:
                    try:
                        row[key] = float(row[key])
                    except (ValueError, TypeError):
                        pass
            results.append(row)
    return results


def find_anomalies(data, cpu_threshold=80.0, mem_threshold=85.0):
    """
    Find scenarios where average CPU or memory exceeded the given thresholds.

    Args:
        data:           list of scenario dicts from load_results()
        cpu_threshold:  avg CPU % above which a scenario is flagged
        mem_threshold:  avg Mem % above which a scenario is flagged

    Returns:
        list[dict]: Each entry has keys 'scenario' and 'issues' (list[str]).
    """
    anomalies = []
    for row in data:
        issues = []
        avg_cpu = row.get('avg_cpu_pct', 0)
        avg_mem = row.get('avg_mem_pct', 0)
        if isinstance(avg_cpu, float) and avg_cpu > cpu_threshold:
            issues.append(f'CPU avg {avg_cpu:.1f}% > threshold {cpu_threshold:.0f}%')
        if isinstance(avg_mem, float) and avg_mem > mem_threshold:
            issues.append(f'Mem avg {avg_mem:.1f}% > threshold {mem_threshold:.0f}%')
        if issues:
            anomalies.append({'scenario': row['scenario'], 'issues': issues})
    return anomalies


def compute_efficiency_score(row):
    """
    Custom efficiency metric: workload intensity / resource consumption.

    Workload = cpu_workers + mem_mb / 256   (normalised units)
    Resource = (avg_cpu_pct / 100) + (avg_mem_pct / 100) + epsilon

    Higher score → more work per unit of resource used.
    Baseline (workload = 0) always returns 0.0.
    """
    cpu_workers = float(row.get('cpu_workers', 0))
    mem_mb      = float(row.get('mem_mb',      0))
    avg_cpu     = float(row.get('avg_cpu_pct', 0))
    avg_mem     = float(row.get('avg_mem_pct', 0))

    workload = cpu_workers + (mem_mb / 256.0)
    if workload == 0:
        return 0.0

    resource = (avg_cpu / 100.0) + (avg_mem / 100.0) + 1e-6
    return round(workload / resource, 4)


def print_summary_table(data):
    """
    Pretty-print the benchmark summary table to stdout.
    No external libraries; uses only string formatting.
    """
    headers = [
        'Scenario', 'CPU#', 'MemMB',
        'AvgCPU%', 'MaxCPU%',
        'AvgMem%', 'MaxMem%',
        'MHz', 'EffScore',
    ]
    widths = [15, 5, 6, 9, 9, 9, 9, 7, 10]

    header_row = '  '.join(h.ljust(w) for h, w in zip(headers, widths))
    separator  = '-' * len(header_row)

    print(separator)
    print(header_row)
    print(separator)

    for row in data:
        eff = compute_efficiency_score(row)
        cols = [
            str(row.get('scenario', '')).ljust(widths[0]),
            str(int(row.get('cpu_workers', 0))).ljust(widths[1]),
            str(int(row.get('mem_mb',      0))).ljust(widths[2]),
            f"{float(row.get('avg_cpu_pct',  0)):.1f}%".ljust(widths[3]),
            f"{float(row.get('max_cpu_pct',  0)):.1f}%".ljust(widths[4]),
            f"{float(row.get('avg_mem_pct',  0)):.1f}%".ljust(widths[5]),
            f"{float(row.get('max_mem_pct',  0)):.1f}%".ljust(widths[6]),
            f"{float(row.get('avg_freq_mhz', 0)):.0f}".ljust(widths[7]),
            f"{eff:.4f}".ljust(widths[8]),
        ]
        print('  '.join(cols))

    print(separator)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print('=== Hardware Benchmark Analysis ===\n')

    try:
        data = load_results(BENCHMARK_RESULTS)
    except FileNotFoundError:
        print(f'Error: {BENCHMARK_RESULTS} not found.')
        print('Run benchmark.py first.')
        return

    print(f'Loaded {len(data)} scenario(s).\n')

    # ---- Summary table -----------------------------------------------------
    print_summary_table(data)

    # ---- Key findings -------------------------------------------------------
    print('\n--- Key Findings ---')

    max_cpu_row = max(data, key=lambda r: float(r.get('avg_cpu_pct', 0)))
    max_mem_row = max(data, key=lambda r: float(r.get('avg_mem_pct', 0)))

    print(f'  Highest avg CPU : {max_cpu_row["scenario"]}'
          f'  ({float(max_cpu_row["avg_cpu_pct"]):.1f}% avg,'
          f' {float(max_cpu_row["max_cpu_pct"]):.1f}% peak)')

    print(f'  Highest avg Mem : {max_mem_row["scenario"]}'
          f'  ({float(max_mem_row["avg_mem_pct"]):.1f}% avg,'
          f' {float(max_mem_row["max_mem_pct"]):.1f}% peak)')

    # Most stable freq: closest to the cross-scenario mean
    freq_vals = [float(r.get('avg_freq_mhz', 0)) for r in data]
    if freq_vals:
        mean_freq = statistics.mean(freq_vals)
        most_stable = min(data,
                         key=lambda r: abs(float(r.get('avg_freq_mhz', 0)) - mean_freq))
        print(f'  Most stable freq: {most_stable["scenario"]}'
              f'  ({float(most_stable["avg_freq_mhz"]):.0f} MHz,'
              f' mean={mean_freq:.0f} MHz)')

    # ---- Anomalies ---------------------------------------------------------
    print('\n--- Anomalies (cpu>80%, mem>85%) ---')
    anomalies = find_anomalies(data)
    if anomalies:
        for a in anomalies:
            print(f'  {a["scenario"]}: {", ".join(a["issues"])}')
    else:
        print('  None — all scenarios within thresholds.')

    # ---- Efficiency scores -------------------------------------------------
    print('\n--- Efficiency Scores (workload / resource_use) ---')
    scored = sorted(data, key=compute_efficiency_score, reverse=True)
    for row in scored:
        score = compute_efficiency_score(row)
        bar = '#' * int(score * 5)
        print(f'  {row["scenario"]:<15}  {score:7.4f}  {bar}')


if __name__ == '__main__':
    main()
