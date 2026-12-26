"""Independent Peak RSS / Peak Working Set probe (runs separately from timing).

Windows: polls process PeakWorkingSetSize via GetProcessMemoryInfo (psapi/kernel32)
every 5 ms and reads final PeakWorkingSetSize before closing handle.
Linux: uses wait4 / getrusage ru_maxrss (kilobytes -> bytes).
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import subprocess
import sys
import time
from typing import Any


def _windows_peak_rss(cmd: list[str], env: dict[str, str], timeout_s: float) -> dict[str, Any]:
    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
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
        ]

    get_mem = ctypes.windll.psapi.GetProcessMemoryInfo  # type: ignore[attr-defined]
    get_mem.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
    get_mem.restype = wintypes.BOOL

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    peak_ws = 0
    t0 = time.perf_counter()
    pmc = PROCESS_MEMORY_COUNTERS()
    pmc.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    while proc.poll() is None:
        if get_mem(wintypes.HANDLE(int(proc._handle)), ctypes.byref(pmc), pmc.cb):  # type: ignore[attr-defined]
            if pmc.PeakWorkingSetSize > peak_ws:
                peak_ws = int(pmc.PeakWorkingSetSize)
        if time.perf_counter() - t0 > timeout_s:
            proc.kill()
            proc.communicate()
            return {"status": "TIMEOUT", "peak_rss_bytes": peak_ws or None, "method": "GetProcessMemoryInfo.PeakWorkingSetSize", "sample_interval_ms": 5}
        time.sleep(0.005)
    # Final read on terminated handle (still valid until CloseHandle by Popen GC)
    if get_mem(wintypes.HANDLE(int(proc._handle)), ctypes.byref(pmc), pmc.cb):  # type: ignore[attr-defined]
        if pmc.PeakWorkingSetSize > peak_ws:
            peak_ws = int(pmc.PeakWorkingSetSize)
    out, err = proc.communicate()
    return {
        "status": "ok" if proc.returncode == 0 else "error",
        "returncode": proc.returncode,
        "peak_rss_bytes": peak_ws or None,
        "method": "GetProcessMemoryInfo.PeakWorkingSetSize",
        "sample_interval_ms": 5,
        "stdout_tail": out.strip().splitlines()[-1] if out.strip() else "",
        "stderr_tail": err.strip().splitlines()[-1] if err.strip() else "",
    }


def _posix_peak_rss(cmd: list[str], env: dict[str, str], timeout_s: float) -> dict[str, Any]:
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
    try:
        _, status, rusage = os.wait4(proc.pid, 0)
    except OSError:
        out, err = proc.communicate(timeout=timeout_s)
        return {"status": "error", "peak_rss_bytes": None, "method": "unavailable", "stdout_tail": out, "stderr_tail": err}
    out = proc.stdout.read() if proc.stdout else ""
    err = proc.stderr.read() if proc.stderr else ""
    rss_bytes = int(rusage.ru_maxrss) * (1 if sys.platform == "darwin" else 1024)
    return {
        "status": "ok" if os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0 else "error",
        "peak_rss_bytes": rss_bytes,
        "method": "os.wait4.ru_maxrss",
        "sample_interval_ms": None,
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
