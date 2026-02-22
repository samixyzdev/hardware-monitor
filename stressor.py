#!/usr/bin/env python3
"""
stressor.py - CPU and memory load generator

Uses only Python standard library (multiprocessing).
No external tools or root access required.

Usage:
    python3 stressor.py [--cpu N] [--mem MB] [--duration SECS]
"""

import os
import sys
import time
import signal
import argparse
import multiprocessing


# ---------------------------------------------------------------------------
# Worker functions (run in child processes)
# ---------------------------------------------------------------------------

def _cpu_worker():
    """
    CPU stress worker: runs a tight integer-math loop indefinitely.
    Terminated externally by the parent via SIGTERM / process.terminate().
    """
    # Suppress KeyboardInterrupt in worker so parent handles it cleanly
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # Tight loop: modular arithmetic is cheap to JIT and keeps a core busy
    x = 0
    while True:
        for i in range(1, 500_001):
            x = (x + i * i) % 999_983   # never branch-predicts to zero


def _memory_worker(size_mb):
    """
    Memory stress worker: allocates `size_mb` MB, touches every page to
    force physical allocation, then holds it until terminated.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    size_bytes = size_mb * 1024 * 1024
    buf = bytearray(size_bytes)
    # Touch every OS page (4 KiB) so memory is actually resident
    page = 4096
    for i in range(0, size_bytes, page):
        buf[i] = i & 0xFF
    # Spin at low frequency while holding the allocation
    while True:
        time.sleep(1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description='CPU and memory stress generator')
    parser.add_argument('--cpu', type=int, default=2,
                        help='Number of CPU worker processes (default: 2)')
    parser.add_argument('--mem', type=int, default=256,
                        help='Megabytes of memory to allocate (default: 256)')
    parser.add_argument('--duration', type=int, default=30,
                        help='Duration in seconds (default: 30)')
    args = parser.parse_args()

    processes = []

    # ---- CPU workers -------------------------------------------------------
    if args.cpu > 0:
        print(f'[stressor] Starting {args.cpu} CPU worker(s)...', flush=True)
        for _ in range(args.cpu):
            p = multiprocessing.Process(target=_cpu_worker, daemon=True)
            p.start()
            processes.append(p)
        print(f'[stressor] CPU workers running  (PIDs: {[p.pid for p in processes]})', flush=True)

    # ---- Memory worker -----------------------------------------------------
    if args.mem > 0:
        print(f'[stressor] Starting memory worker ({args.mem} MB)...', flush=True)
        mp = multiprocessing.Process(target=_memory_worker, args=(args.mem,), daemon=True)
        mp.start()
        processes.append(mp)
        print(f'[stressor] Memory worker running (PID: {mp.pid})', flush=True)

    if not processes:
        print('[stressor] No workers requested (cpu=0, mem=0); sleeping for duration.', flush=True)

    # ---- Cleanup helper ----------------------------------------------------
    def _stop_all(signum=None, frame=None):
        print('\n[stressor] Stopping all workers...', flush=True)
        for p in processes:
            if p.is_alive():
                p.terminate()
        for p in processes:
            p.join(timeout=5)
            if p.is_alive():
                p.kill()
                p.join(timeout=2)
        print('[stressor] All workers stopped.', flush=True)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _stop_all)
    signal.signal(signal.SIGINT,  _stop_all)

    # ---- Run for requested duration ----------------------------------------
    print(f'[stressor] Stress running for {args.duration}s ...', flush=True)
    try:
        time.sleep(args.duration)
    except SystemExit:
        pass

    _stop_all()


if __name__ == '__main__':
    # Required on macOS; harmless on Linux
    multiprocessing.set_start_method('fork')
    main()
