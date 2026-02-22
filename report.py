#!/usr/bin/env python3
"""
report.py - HTML report generator

Generates a self-contained, browser-viewable HTML report from
benchmark_results.csv using only the Python standard library.

Output: results/report.html
"""

import os
import csv
import socket
import datetime
import statistics

SCRIPT_DIR       = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR      = os.path.join(SCRIPT_DIR, 'results')
BENCHMARK_CSV    = os.path.join(RESULTS_DIR, 'benchmark_results.csv')
REPORT_HTML      = os.path.join(RESULTS_DIR, 'report.html')

NUMERIC_FIELDS = [
    'cpu_workers', 'mem_mb',
    'avg_cpu_pct', 'max_cpu_pct',
    'avg_mem_pct', 'max_mem_pct',
    'avg_freq_mhz', 'duration_s',
]


# ---------------------------------------------------------------------------
# System info helpers
# ---------------------------------------------------------------------------

def _cpu_model():
    try:
        with open('/proc/cpuinfo', 'r') as fh:
            for line in fh:
                if line.startswith('model name'):
                    return line.split(':', 1)[1].strip()
    except OSError:
        pass
    return 'Unknown'


def _total_memory_str():
    try:
        with open('/proc/meminfo', 'r') as fh:
            for line in fh:
                if line.startswith('MemTotal'):
                    kb = int(line.split()[1])
                    gb = kb / (1024 * 1024)
                    return f'{kb // 1024:,} MB  ({gb:.1f} GB)'
    except OSError:
        pass
    return 'Unknown'


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def _load_results(filepath):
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


def _load_raw_csv(filepath):
    try:
        with open(filepath, 'r') as fh:
            return fh.read()
    except FileNotFoundError:
        return '(file not found)'


# ---------------------------------------------------------------------------
# Analysis helpers
# ---------------------------------------------------------------------------

def _cell_class(value, low=30, high=70):
    """Return CSS class based on value: green / yellow / red."""
    if value < low:
        return 'c-green'
    if value < high:
        return 'c-yellow'
    return 'c-red'


def _find_anomalies(data, cpu_thr=80, mem_thr=85):
    out = []
    for row in data:
        issues = []
        if float(row.get('avg_cpu_pct', 0)) > cpu_thr:
            issues.append(f'CPU avg {float(row["avg_cpu_pct"]):.1f}% &gt; {cpu_thr}%')
        if float(row.get('avg_mem_pct', 0)) > mem_thr:
            issues.append(f'Mem avg {float(row["avg_mem_pct"]):.1f}% &gt; {mem_thr}%')
        if issues:
            out.append({'scenario': row['scenario'], 'issues': issues})
    return out


def _efficiency_score(row):
    cpu_workers = float(row.get('cpu_workers', 0))
    mem_mb      = float(row.get('mem_mb',      0))
    avg_cpu     = float(row.get('avg_cpu_pct', 0))
    avg_mem     = float(row.get('avg_mem_pct', 0))
    workload = cpu_workers + (mem_mb / 256.0)
    if workload == 0:
        return 0.0
    resource = (avg_cpu / 100.0) + (avg_mem / 100.0) + 1e-6
    return round(workload / resource, 4)


# ---------------------------------------------------------------------------
# HTML builder
# ---------------------------------------------------------------------------

CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
    font-family: 'Courier New', Courier, monospace;
    background: #0d1117;
    color: #c9d1d9;
    padding: 24px;
}
.wrap { max-width: 1140px; margin: 0 auto; }
h1 { color: #58a6ff; border-bottom: 2px solid #21262d; padding-bottom: 10px; margin-bottom: 20px; }
h2 { color: #79c0ff; margin: 32px 0 12px; }
.meta-grid {
    display: grid; grid-template-columns: 1fr 1fr;
    gap: 10px; background: #161b22; border: 1px solid #30363d;
    border-radius: 8px; padding: 16px; margin-bottom: 24px;
}
.meta-item .label { color: #8b949e; font-size: .82em; margin-bottom: 2px; }
.meta-item .value { color: #e6edf3; font-weight: bold; }
table { width: 100%; border-collapse: collapse; font-size: .9em; }
th {
    background: #161b22; color: #58a6ff;
    padding: 10px 12px; text-align: left;
    border: 1px solid #30363d;
}
td { padding: 8px 12px; border: 1px solid #21262d; }
tr:nth-child(even) td { background: #161b22; }
tr:hover td { background: #1c2128; }
.c-green  { background: #0d2818 !important; color: #3fb950; font-weight: bold; }
.c-yellow { background: #2b2900 !important; color: #d29922; font-weight: bold; }
.c-red    { background: #2d0f0f !important; color: #f85149; font-weight: bold; }
.legend { font-size: .82em; margin-bottom: 12px; }
.legend span { padding: 2px 8px; border-radius: 4px; margin-right: 8px; }
.box {
    background: #161b22; border: 1px solid #30363d;
    border-radius: 8px; padding: 16px; margin-bottom: 16px;
}
.box ul { padding-left: 20px; }
.box li { margin: 6px 0; }
.hl { color: #ffa657; }
.ok { color: #3fb950; }
.err { color: #f85149; }
details { margin-bottom: 12px; }
summary {
    cursor: pointer; color: #79c0ff;
    padding: 10px 14px; background: #161b22;
    border: 1px solid #30363d; border-radius: 6px;
    user-select: none;
}
summary:hover { background: #1c2128; }
pre {
    background: #0d1117; color: #8b949e;
    padding: 14px; border-radius: 4px;
    overflow: auto; max-height: 420px;
    font-size: .8em; margin-top: 8px;
    border: 1px solid #21262d;
}
.eff-bar { display: inline-block; background: #1f6feb; height: 10px;
           border-radius: 3px; vertical-align: middle; margin-left: 6px; }
"""


def _build_table_rows(data):
    rows_html = []
    for row in data:
        cpu_pct = float(row.get('avg_cpu_pct', 0))
        mem_pct = float(row.get('avg_mem_pct', 0))
        rows_html.append(f"""
        <tr>
          <td><strong>{row['scenario']}</strong></td>
          <td>{int(float(row.get('cpu_workers', 0)))}</td>
          <td>{int(float(row.get('mem_mb',      0)))}</td>
          <td class="{_cell_class(cpu_pct)}">{cpu_pct:.1f}%</td>
          <td>{float(row.get('max_cpu_pct',  0)):.1f}%</td>
          <td class="{_cell_class(mem_pct)}">{mem_pct:.1f}%</td>
          <td>{float(row.get('max_mem_pct',  0)):.1f}%</td>
          <td>{float(row.get('avg_freq_mhz', 0)):.0f}</td>
          <td>{int(float(row.get('duration_s', 0)))}</td>
        </tr>""")
    return '\n'.join(rows_html)


def _build_findings(data):
    max_cpu_row = max(data, key=lambda r: float(r.get('avg_cpu_pct', 0)))
    max_mem_row = max(data, key=lambda r: float(r.get('avg_mem_pct', 0)))
    freq_vals   = [float(r.get('avg_freq_mhz', 0)) for r in data if float(r.get('avg_freq_mhz', 0)) > 0]
    mean_freq   = statistics.mean(freq_vals) if freq_vals else 0
    stable_row  = min(data, key=lambda r: abs(float(r.get('avg_freq_mhz', 0)) - mean_freq))

    return f"""
    <ul>
      <li>Highest CPU usage:
          <span class="hl">{max_cpu_row['scenario']}</span>
          &mdash; avg {float(max_cpu_row['avg_cpu_pct']):.1f}%,
          peak {float(max_cpu_row['max_cpu_pct']):.1f}%
      </li>
      <li>Highest memory usage:
          <span class="hl">{max_mem_row['scenario']}</span>
          &mdash; avg {float(max_mem_row['avg_mem_pct']):.1f}%,
          peak {float(max_mem_row['max_mem_pct']):.1f}%
      </li>
      <li>Most stable CPU frequency:
          <span class="hl">{stable_row['scenario']}</span>
          &mdash; {float(stable_row['avg_freq_mhz']):.0f} MHz
          (cross-scenario mean: {mean_freq:.0f} MHz)
      </li>
    </ul>"""


def _build_anomalies(data):
    anomalies = _find_anomalies(data)
    if not anomalies:
        return '<p class="ok">&#10003; No anomalies &mdash; all scenarios within thresholds (CPU&lt;80%, Mem&lt;85%).</p>'
    items = '\n'.join(
        f'<li class="err"><strong>{a["scenario"]}</strong>: {", ".join(a["issues"])}</li>'
        for a in anomalies
    )
    return f'<ul>{items}</ul>'


def _build_efficiency_table(data):
    scored = sorted(data, key=_efficiency_score, reverse=True)
    max_score = max(_efficiency_score(r) for r in data) or 1
    rows = []
    for row in scored:
        score = _efficiency_score(row)
        bar_w = int(120 * score / max_score)
        rows.append(
            f'<tr><td>{row["scenario"]}</td><td>{score:.4f}'
            f'<span class="eff-bar" style="width:{bar_w}px"></span></td></tr>'
        )
    return f'<table><tr><th>Scenario</th><th>Efficiency Score</th></tr>{"".join(rows)}</table>'


def generate_html(data, raw_csv):
    ts       = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    hostname = socket.gethostname()
    cpu_mod  = _cpu_model()
    total_mem = _total_memory_str()

    table_rows     = _build_table_rows(data)
    findings_html  = _build_findings(data)
    anomalies_html = _build_anomalies(data)
    eff_table      = _build_efficiency_table(data)

    # Escape raw CSV for embedding in <pre>
    safe_csv = raw_csv.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Hardware Benchmark Report &mdash; {hostname}</title>
  <style>{CSS}</style>
</head>
<body>
<div class="wrap">

  <h1>&#128202; Hardware Benchmark Report</h1>

  <!-- System metadata -->
  <div class="meta-grid">
    <div class="meta-item">
      <div class="label">Generated</div>
      <div class="value">{ts}</div>
    </div>
    <div class="meta-item">
      <div class="label">Hostname</div>
      <div class="value">{hostname}</div>
    </div>
    <div class="meta-item">
      <div class="label">CPU Model</div>
      <div class="value">{cpu_mod}</div>
    </div>
    <div class="meta-item">
      <div class="label">Total Memory</div>
      <div class="value">{total_mem}</div>
    </div>
  </div>

  <!-- Scenario table -->
  <h2>Benchmark Results Summary</h2>
  <p class="legend">
    Color coding:
    <span class="c-green">&#9632; Low (&lt;30%)</span>
    <span class="c-yellow">&#9632; Medium (30&ndash;70%)</span>
    <span class="c-red">&#9632; High (&gt;70%)</span>
  </p>
  <table>
    <thead>
      <tr>
        <th>Scenario</th>
        <th>CPU Workers</th>
        <th>Mem (MB)</th>
        <th>Avg CPU%</th>
        <th>Max CPU%</th>
        <th>Avg Mem%</th>
        <th>Max Mem%</th>
        <th>Avg MHz</th>
        <th>Duration (s)</th>
      </tr>
    </thead>
    <tbody>
      {table_rows}
    </tbody>
  </table>

  <!-- Key findings -->
  <h2>Key Findings</h2>
  <div class="box">
    {findings_html}
  </div>

  <!-- Anomalies -->
  <h2>Anomalies</h2>
  <div class="box">
    {anomalies_html}
  </div>

  <!-- Efficiency scores -->
  <h2>Efficiency Scores</h2>
  <p style="font-size:.85em;margin-bottom:10px;">
    Score = workload_units / resource_fraction &mdash; higher means more
    computational work delivered per unit of system resource consumed.
    Baseline (no load) always scores 0.
  </p>
  <div class="box">
    {eff_table}
  </div>

  <!-- Raw data -->
  <h2>Raw Data</h2>
  <details>
    <summary>&#128196; Click to expand full benchmark CSV</summary>
    <pre>{safe_csv}</pre>
  </details>

</div><!-- /.wrap -->
</body>
</html>"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)

    try:
        data = _load_results(BENCHMARK_CSV)
    except FileNotFoundError:
        print(f'Error: {BENCHMARK_CSV} not found.')
        print('Run benchmark.py first.')
        return

    raw_csv = _load_raw_csv(BENCHMARK_CSV)
    html    = generate_html(data, raw_csv)

    with open(REPORT_HTML, 'w', encoding='utf-8') as fh:
        fh.write(html)

    print(f'[report] Report written: {REPORT_HTML}')
    print(f'[report] Scenarios included: {len(data)}')
    print(f'[report] Open in a browser or inspect with: cat {REPORT_HTML}')


if __name__ == '__main__':
    main()
