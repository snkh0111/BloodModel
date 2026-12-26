"""Independent Peak RSS / Peak Working Set probe (runs separately from timing).

Windows: polls process PeakWorkingSetSize & PeakPagefileUsage via
GetProcessMemoryInfo (PROCESS_MEMORY_COUNTERS_EX) every 5 ms and reads final
counters from the terminated handle before CloseHandle.
Linux/macOS: uses wait4 / getrusage ru_maxrss (kilobytes -> bytes on Linux).

Supports staged measurement separating:
  1. runtime_init_baseline_bytes (--mode init-only)
  2. after_input_load_bytes      (--mode load-only)
  3. full_workload_peak_rss_bytes (--mode bench, warmup=0, batch=1, samples=1)
  4. estimated_compute_delta_bytes (full - after_input_load, or unavailable)
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import statistics
import subprocess
import sys
import time
from typing import Any

WINDOWS_LIMITATIONS = (
    "GetProcessMemoryInfo.PeakWorkingSetSize measures full-process physical resident peak "
    "(including OS loader, runtime/interpreter, loaded dataset, and computation buffers). "
    "PeakPagefileUsage measures peak private commit charge. Working-set deltas between "
    "independent processes are estimates affected by page-granularity rounding, allocator "
    "arenas, and OS memory pressure; deltas <= 0 or below 64 KiB noise floor are marked unavailable."
)
POSIX_LIMITATIONS = (
    "os.wait4 ru_maxrss measures full-process maximum resident set size (including runtime "
    "and input matrix). Cross-process RSS deltas are estimates affected by allocator arenas "
    "and page granularity; deltas <= 0 or below 64 KiB noise floor are marked unavailable."
)
MIN_RELIABLE_DELTA_BYTES = 65_536


def _windows_peak_rss(cmd: list[str], env: dict[str, str], timeout_s: float) -> dict[str, Any]:
    class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
            ("PrivateUsage", ctypes.c_size_t),
        ]

    get_mem = ctypes.windll.psapi.GetProcessMemoryInfo  # type: ignore[attr-defined]
    get_mem.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD]
    get_mem.restype = wintypes.BOOL

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    peak_ws = 0
    peak_pf = 0
    t0 = time.perf_counter()
    pmc = PROCESS_MEMORY_COUNTERS_EX()
    pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS_EX)
    while proc.poll() is None:
        if get_mem(wintypes.HANDLE(int(proc._handle)), ctypes.byref(pmc), pmc.cb):  # type: ignore[attr-defined]
            if pmc.PeakWorkingSetSize > peak_ws:
                peak_ws = int(pmc.PeakWorkingSetSize)
            if pmc.PeakPagefileUsage > peak_pf:
                peak_pf = int(pmc.PeakPagefileUsage)
        if time.perf_counter() - t0 > timeout_s:
            proc.kill()
            proc.communicate()
            return {
                "status": "TIMEOUT",
                "peak_rss_bytes": peak_ws or None,
                "peak_commit_bytes": peak_pf or None,
                "method": "GetProcessMemoryInfo.PeakWorkingSetSize",
                "commit_method": "GetProcessMemoryInfo.PeakPagefileUsage",
                "sample_interval_ms": 5,
                "limitations": WINDOWS_LIMITATIONS,
            }
        time.sleep(0.005)
    # Final read on terminated handle (still valid until CloseHandle by Popen GC)
    if get_mem(wintypes.HANDLE(int(proc._handle)), ctypes.byref(pmc), pmc.cb):  # type: ignore[attr-defined]
        if pmc.PeakWorkingSetSize > peak_ws:
            peak_ws = int(pmc.PeakWorkingSetSize)
        if pmc.PeakPagefileUsage > peak_pf:
            peak_pf = int(pmc.PeakPagefileUsage)
    out, err = proc.communicate()
    return {
        "status": "ok" if proc.returncode == 0 else "error",
        "returncode": proc.returncode,
        "peak_rss_bytes": peak_ws or None,
        "peak_commit_bytes": peak_pf or None,
        "method": "GetProcessMemoryInfo.PeakWorkingSetSize",
        "commit_method": "GetProcessMemoryInfo.PeakPagefileUsage",
        "sample_interval_ms": 5,
        "limitations": WINDOWS_LIMITATIONS,
        "stdout_tail": out.strip().splitlines()[-1] if out.strip() else "",
        "stderr_tail": err.strip().splitlines()[-1] if err.strip() else "",
    }


def _posix_peak_rss(cmd: list[str], env: dict[str, str], timeout_s: float) -> dict[str, Any]:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    try:
        _, status, rusage = os.wait4(proc.pid, 0)
    except OSError:
        out, err = proc.communicate(timeout=timeout_s)
        return {
            "status": "error",
            "peak_rss_bytes": None,
            "peak_commit_bytes": None,
            "method": "unavailable",
            "commit_method": "unavailable",
            "sample_interval_ms": None,
            "limitations": POSIX_LIMITATIONS,
            "stdout_tail": out,
            "stderr_tail": err,
        }
    out = proc.stdout.read() if proc.stdout else ""
    err = proc.stderr.read() if proc.stderr else ""
    rss_bytes = int(rusage.ru_maxrss) * (1 if sys.platform == "darwin" else 1024)
    return {
        "status": "ok" if os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0 else "error",
        "peak_rss_bytes": rss_bytes,
        "peak_commit_bytes": None,
        "method": "os.wait4.ru_maxrss",
        "commit_method": "unavailable",
        "sample_interval_ms": None,
        "limitations": POSIX_LIMITATIONS,
        "stdout_tail": out.strip().splitlines()[-1] if out.strip() else "",
        "stderr_tail": err.strip().splitlines()[-1] if err.strip() else "",
    }


def measure_command_peak_rss(cmd: list[str], env: dict[str, str] | None = None, timeout_s: float = 60.0) -> dict[str, Any]:
    merged_env = dict(os.environ)
    if env:
        merged_env.update(env)
    if sys.platform == "win32":
        return _windows_peak_rss(cmd, merged_env, timeout_s)
    return _posix_peak_rss(cmd, merged_env, timeout_s)


def _summarize_samples(samples: list[int]) -> dict[str, Any]:
    if not samples:
        return {"count": 0, "median_bytes": None, "min_bytes": None, "max_bytes": None, "samples_bytes": []}
    return {
        "count": len(samples),
        "median_bytes": int(round(statistics.median(samples))),
        "min_bytes": min(samples),
        "max_bytes": max(samples),
        "samples_bytes": samples,
    }


def measure_staged_memory(
    init_cmd: list[str],
    load_cmd: list[str],
    full_cmd: list[str],
    *,
    env: dict[str, str] | None = None,
    repeats: int = 5,
    timeout_s: float = 120.0,
) -> dict[str, Any]:
    """Run independent repeated probes for init-only, load-only, and full-workload stages."""
    stage_cmds = {
        "runtime_init": init_cmd,
        "after_input_load": load_cmd,
        "full_workload": full_cmd,
    }
    stage_results: dict[str, Any] = {}
    api_method = "unavailable"
    commit_method = "unavailable"
    sample_interval_ms: int | None = None
    limitations = WINDOWS_LIMITATIONS if sys.platform == "win32" else POSIX_LIMITATIONS
    overall_status = "ok"

    for stage_name, cmd in stage_cmds.items():
        rss_vals: list[int] = []
        commit_vals: list[int] = []
        statuses: list[str] = []
        for _ in range(repeats):
            res = measure_command_peak_rss(cmd, env=env, timeout_s=timeout_s)
            api_method = res.get("method", api_method)
            commit_method = res.get("commit_method", commit_method)
            sample_interval_ms = res.get("sample_interval_ms", sample_interval_ms)
            statuses.append(res["status"])
            if res["status"] == "ok" and res.get("peak_rss_bytes") is not None:
                rss_vals.append(int(res["peak_rss_bytes"]))
                if res.get("peak_commit_bytes") is not None:
                    commit_vals.append(int(res["peak_commit_bytes"]))
            elif res["status"] == "TIMEOUT":
                overall_status = "TIMEOUT"
                break
            else:
                overall_status = "error"
        stage_results[stage_name] = {
            "status": "ok" if all(s == "ok" for s in statuses) and len(rss_vals) == repeats else overall_status,
            "peak_rss": _summarize_samples(rss_vals),
            "peak_commit": _summarize_samples(commit_vals),
        }

    load_med = stage_results["after_input_load"]["peak_rss"]["median_bytes"]
    full_med = stage_results["full_workload"]["peak_rss"]["median_bytes"]
    init_med = stage_results["runtime_init"]["peak_rss"]["median_bytes"]

    def _compute_delta(a: int | None, b: int | None) -> dict[str, Any]:
        if a is None or b is None:
            return {"status": "unavailable", "bytes": None, "reason": "missing stage measurement"}
        delta = a - b
        if delta < MIN_RELIABLE_DELTA_BYTES:
            return {
                "status": "unavailable",
                "bytes": None,
                "raw_diff_bytes": delta,
                "reason": f"delta ({delta} B) below {MIN_RELIABLE_DELTA_BYTES} B working-set reliability floor",
            }
        return {"status": "estimated", "bytes": delta, "raw_diff_bytes": delta, "reason": None}

    return {
        "status": overall_status,
        "repeats": repeats,
        "memory_unit": "bytes",
        "measurement_api": api_method,
        "commit_api": commit_method,
        "sample_interval_ms": sample_interval_ms,
        "limitations": limitations,
        "stages": stage_results,
        "derived_estimates": {
            "input_load_delta_over_init": _compute_delta(load_med, init_med),
            "compute_delta_over_load": _compute_delta(full_med, load_med),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Measure Peak RSS / Peak Working Set of a subprocess.")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("cmd", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    if not cmd:
        raise SystemExit("Usage: mem_probe.py -- <command> [args...]")
    print(json.dumps(measure_command_peak_rss(cmd, timeout_s=args.timeout), indent=2))


if __name__ == "__main__":
    main()
