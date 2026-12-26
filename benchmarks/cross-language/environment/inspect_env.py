"""Read-only, privacy-scrubbed hardware and toolchain inspector for benchmarks.

Explicitly EXCLUDES usernames, home directories, hostnames, IP/MAC addresses,
device serial numbers, hardware UUIDs, SSH configs, tokens, secrets, and
private paths or environment variables.
"""
from __future__ import annotations

import argparse
import ctypes
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from typing import Any

THREAD_ENV_KEYS = (
    "OMP_NUM_THREADS",
    "OPENBLAS_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
    "VECLIB_MAXIMUM_THREADS",
    "RAYON_NUM_THREADS",
)


def _run_first_line(cmd: list[str]) -> str | None:
    exe = shutil.which(cmd[0])
    if exe is None:
        return None
    try:
        proc = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    text = (proc.stdout or proc.stderr or "").strip()
    if not text:
        return None
    line = text.splitlines()[0].strip()
    # Scrub any accidental absolute paths inside tool version banners.
    line = re.sub(r"[A-Za-z]:\\[^\s]+", "<path>", line)
    line = re.sub(r"/home/[^/\s]+", "<home>", line)
    line = re.sub(r"/Users/[^/\s]+", "<home>", line)
    return line


def _cpu_model_and_cores() -> tuple[str, int | None, int | None]:
    logical = os.cpu_count()
    physical: int | None = None
    model = "unavailable"
    sysname = platform.system().lower()
    if sysname == "linux":
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.exists():
            text = cpuinfo.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                if line.lower().startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                    break
            pairs: set[tuple[str, str]] = set()
            phys_id = core_id = None
            for line in text.splitlines():
                if line.startswith("physical id"):
                    phys_id = line.split(":", 1)[1].strip()
                elif line.startswith("core id"):
                    core_id = line.split(":", 1)[1].strip()
                elif not line.strip() and phys_id is not None and core_id is not None:
                    pairs.add((phys_id, core_id))
                    phys_id = core_id = None
            if phys_id is not None and core_id is not None:
                pairs.add((phys_id, core_id))
            if pairs:
                physical = len(pairs)
    elif sysname == "windows":
        proc = platform.processor()
        if proc:
            model = proc.strip()
    elif sysname == "darwin":
        out = _run_first_line(["sysctl", "-n", "machdep.cpu.brand_string"])
        if out:
            model = out
    return model, physical, logical


def _total_memory_bytes() -> int | None:
    sysname = platform.system().lower()
    if sysname == "linux":
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("MemTotal:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) * 1024
    elif sysname == "windows":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
            return int(stat.ullTotalPhys)
    return None


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def collect_environment() -> dict[str, Any]:
    cpu_model, physical_cores, logical_threads = _cpu_model_and_cores()
    sysname = platform.system().lower()
    os_family = sysname if sysname in ("windows", "linux", "darwin") else "other"
    if os_family == "darwin":
        os_family = "macos"

    return {
        "schema_version": "1.0.0",
        "redacted_fields_policy": (
            "Excludes username, home directory, hostname, IP/MAC addresses, "
            "serial numbers, hardware UUIDs, SSH config, tokens, and private paths."
        ),
        "hardware": {
            "cpu_model": cpu_model,
            "physical_cores": physical_cores,
            "logical_threads": logical_threads,
            "memory_total_bytes": _total_memory_bytes(),
        },
        "operating_system": {
            "family": os_family,
            "version": platform.release(),
            "arch": platform.machine(),
        },
        "toolchains": {
            "blood": _run_first_line(["blood", "--version"]),
            "clang": _run_first_line(["clang", "--version"]),
            "python": platform.python_version(),
            "numpy": _pkg_version("numpy"),
            "jsonschema": _pkg_version("jsonschema"),
            "rustc": _run_first_line(["rustc", "--version"]),
            "cargo": _run_first_line(["cargo", "--version"]),
        },
        "thread_env": {k: os.environ.get(k) for k in THREAD_ENV_KEYS if os.environ.get(k) is not None},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Safe read-only benchmark environment inspector.")
    parser.add_argument("--output", type=Path, help="Optional JSON output path (use *.local.json to stay gitignored).")
    args = parser.parse_args()

    payload = json.dumps(collect_environment(), indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
        print(f"Wrote redacted environment snapshot to {args.output.name}")
    else:
        sys.stdout.write(payload)


if __name__ == "__main__":
    main()
