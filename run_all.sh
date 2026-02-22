#!/bin/bash
# run_all.sh — Full hardware benchmark pipeline
#
# Usage:
#   bash run_all.sh
#
# Runs: benchmark → analyze → report
# Output: hardware_monitor/results/report.html

set -euo pipefail

# Always run from the directory that contains this script
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

# Ensure results directory exists
mkdir -p results

echo ""
echo "=========================================="
echo "  Hardware Monitor Benchmark Pipeline"
echo "=========================================="
echo "  Working dir : $SCRIPT_DIR"
echo "  Python      : $(python3 --version 2>&1)"
echo "  Started     : $(date)"
echo "=========================================="
echo ""

echo "=== [1/3] Running Benchmark Scenarios ==="
python3 benchmark.py
echo ""

echo "=== [2/3] Running Analysis ==="
python3 analyze.py
echo ""

echo "=== [3/3] Generating HTML Report ==="
python3 report.py
echo ""

echo "=========================================="
echo "  Pipeline complete."
echo "  Report : $SCRIPT_DIR/results/report.html"
echo "  Finished: $(date)"
echo "=========================================="
