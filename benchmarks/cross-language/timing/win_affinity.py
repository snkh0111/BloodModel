"""Process-scoped CPU affinity launcher and topology probe (never modifies permanent OS settings).

On Windows: spawns the child process suspended (CREATE_SUSPENDED), applies
``SetProcessAffinityMask`` to the child handle, reads back ``GetProcessAffinityMask``
to verify the effective mask, and only then resumes the main thread. This guarantees
the child executes its very first instruction already pinned to the target core.

On non-Windows platforms, topology probing reports what is safely available via
stdlib/procfs and pinning reports ``unsupported`` unless handled externally.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from typing import Any

CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
STARTF_USESTDHANDLES = 0x00000100
INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
HANDLE_FLAG_INHERIT = 0x00000001
GENERIC_WRITE = 0x40000000
CREATE_ALWAYS = 2
FILE_SHARE_READ = 1
FILE_ATTRIBUTE_NORMAL = 0x80


def probe_cpu_topology() -> dict[str, Any]:
    """Read-only processor topology probe (physical cores, logical IDs, SMT, P/E efficiency class)."""
    if sys.platform != "win32":
        return {
            "platform": sys.platform,
            "supported": False,
            "physical_cores": None,
            "logical_processors": os.cpu_count(),
            "hybrid_pe_detected": None,
            "cores": [],
        }

    RelationProcessorCore = 0
    k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    get_info = k32.GetLogicalProcessorInformationEx
    get_info.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
    get_info.restype = wintypes.BOOL

    needed = wintypes.DWORD(0)
    get_info(RelationProcessorCore, None, ctypes.byref(needed))
    buf = ctypes.create_string_buffer(needed.value)
    if not get_info(RelationProcessorCore, buf, ctypes.byref(needed)):
        raise RuntimeError(f"GetLogicalProcessorInformationEx failed: {ctypes.GetLastError()}")

    raw = buf.raw[: needed.value]
    off = 0
    cores: list[dict[str, Any]] = []
    core_idx = 0
    while off < len(raw):
        rel = int.from_bytes(raw[off : off + 4], "little")
        size = int.from_bytes(raw[off + 4 : off + 8], "little")
        if rel == RelationProcessorCore:
            flags = raw[off + 8]
            eff_class = raw[off + 9]
            group_cnt = int.from_bytes(raw[off + 30 : off + 32], "little")
            groups = []
            logical_ids: list[int] = []
            for g in range(group_cnt):
                goff = off + 32 + g * 16
                mask = int.from_bytes(raw[goff : goff + 8], "little")
                grp = int.from_bytes(raw[goff + 8 : goff + 10], "little")
                lids = [bit for bit in range(64) if (mask >> bit) & 1]
                groups.append({"group": grp, "mask_hex": hex(mask), "logical_ids": lids})
                logical_ids.extend(lids)
            cores.append(
                {
                    "physical_core_id": core_idx,
                    "smt_enabled": bool(flags & 1),
                    "efficiency_class": int(eff_class),
                    "groups": groups,
                    "logical_ids": logical_ids,
                }
            )
            core_idx += 1
        off += size

    eff_classes = sorted({c["efficiency_class"] for c in cores})
    return {
        "platform": "win32",
        "supported": True,
        "physical_cores": len(cores),
        "logical_processors": sum(len(c["logical_ids"]) for c in cores),
        "smt_enabled_cores": sum(1 for c in cores if c["smt_enabled"]),
        "efficiency_classes": eff_classes,
        "hybrid_pe_detected": len(eff_classes) > 1,
        "cores": cores,
    }


def select_pin_target(topo: dict[str, Any], prefer_physical_core_index: int = 2) -> dict[str, Any]:
    """Select one logical processor on a highest-efficiency-class physical core (avoiding core 0 if possible)."""
    if not topo.get("supported") or not topo.get("cores"):
        return {"supported": False, "reason": "CPU topology unavailable"}
    cores = topo["cores"]
    max_eff = max(c["efficiency_class"] for c in cores)
    candidates = [c for c in cores if c["efficiency_class"] == max_eff and c["groups"] and c["groups"][0]["group"] == 0]
    if not candidates:
        return {"supported": False, "reason": "No group-0 core candidates found"}
    chosen = candidates[min(prefer_physical_core_index, len(candidates) - 1)]
    lid = chosen["logical_ids"][0]
    mask = 1 << lid
    return {
        "supported": True,
        "physical_core_id": chosen["physical_core_id"],
        "logical_id": lid,
        "smt_sibling_logical_ids": chosen["logical_ids"][1:],
        "processor_group": 0,
        "affinity_mask_int": mask,
        "affinity_mask_hex": hex(mask),
        "efficiency_class": chosen["efficiency_class"],
        "hybrid_pe_detected": topo["hybrid_pe_detected"],
    }


def available_memory_bytes() -> int | None:
    if sys.platform != "win32":
        return None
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
    ms = MEMORYSTATUSEX()
    ms.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms)):  # type: ignore[attr-defined]
        return int(ms.ullAvailPhys)
    return None


def _build_env_block(env: dict[str, str]) -> ctypes.Array[ctypes.c_wchar]:
    items = sorted(f"{k}={v}" for k, v in env.items())
    block = "\0".join(items) + "\0\0"
    return ctypes.create_unicode_buffer(block)


def run_subprocess_with_affinity(
    cmd: list[str],
    *,
    env: dict[str, str],
    timeout_s: float,
    affinity_mask: int | None = None,
) -> tuple[int, str, str, int, dict[str, Any]]:
    """Run subprocess with optional pre-start affinity pinning.

    Returns ``(returncode, stdout, stderr, wall_ns, affinity_evidence)``.
    When ``affinity_mask`` is ``None``, launches normally via ``subprocess.run``.
    """
    if affinity_mask is None:
        t0 = time.perf_counter_ns()
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout_s, check=False)
        wall_ns = time.perf_counter_ns() - t0
        return (
            proc.returncode,
            proc.stdout,
            proc.stderr,
            wall_ns,
            {"mode": "unpinned", "requested_mask_hex": None, "effective_mask_hex": None, "verified_before_resume": False},
        )

    if sys.platform != "win32":
        raise RuntimeError("Pre-start SetProcessAffinityMask pinning is implemented for Windows only.")

    class SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.c_void_p),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    k32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(SECURITY_ATTRIBUTES), wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.SetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.c_size_t]
    k32.SetProcessAffinityMask.restype = wintypes.BOOL
    k32.GetProcessAffinityMask.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
    k32.GetProcessAffinityMask.restype = wintypes.BOOL
    k32.ResumeThread.argtypes = [wintypes.HANDLE]
    k32.ResumeThread.restype = wintypes.DWORD
    k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    k32.WaitForSingleObject.restype = wintypes.DWORD
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.TerminateProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL

    sa = SECURITY_ATTRIBUTES(ctypes.sizeof(SECURITY_ATTRIBUTES), None, True)
    cmdline = subprocess.list2cmdline(cmd)
    env_buf = _build_env_block(env)
    CREATE_UNICODE_ENVIRONMENT = 0x00000400

    with tempfile.TemporaryDirectory(prefix="bm-aff-") as td:
        out_p = Path(td) / "stdout.txt"
        err_p = Path(td) / "stderr.txt"
        h_out = k32.CreateFileW(str(out_p), GENERIC_WRITE, FILE_SHARE_READ, ctypes.byref(sa), CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, None)
        h_err = k32.CreateFileW(str(err_p), GENERIC_WRITE, FILE_SHARE_READ, ctypes.byref(sa), CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, None)
        if not h_out or h_out == wintypes.HANDLE(-1).value or not h_err or h_err == wintypes.HANDLE(-1).value:
            raise RuntimeError(f"CreateFileW failed for redirected output: {ctypes.GetLastError()}")

        si = STARTUPINFOW()
        si.cb = ctypes.sizeof(STARTUPINFOW)
        si.dwFlags = STARTF_USESTDHANDLES
        si.hStdOutput = h_out
        si.hStdError = h_err
        si.hStdInput = None
        pi = PROCESS_INFORMATION()

        t0 = time.perf_counter_ns()
        ok = k32.CreateProcessW(
            None,
            ctypes.create_unicode_buffer(cmdline),
            None,
            None,
            True,
            CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT,
            env_buf,
            None,
            ctypes.byref(si),
            ctypes.byref(pi),
        )
        # Parent closes its copies of redirected file handles immediately
        k32.CloseHandle(h_out)
        k32.CloseHandle(h_err)
        if not ok:
            raise RuntimeError(f"CreateProcessW failed: {ctypes.GetLastError()} cmd={cmdline}")

        try:
            if not k32.SetProcessAffinityMask(pi.hProcess, ctypes.c_size_t(affinity_mask)):
                err_code = ctypes.GetLastError()
                k32.TerminateProcess(pi.hProcess, 1)
                raise RuntimeError(f"SetProcessAffinityMask({hex(affinity_mask)}) failed: {err_code}")

            proc_mask = ctypes.c_size_t(0)
            sys_mask = ctypes.c_size_t(0)
            if not k32.GetProcessAffinityMask(pi.hProcess, ctypes.byref(proc_mask), ctypes.byref(sys_mask)):
                err_code = ctypes.GetLastError()
                k32.TerminateProcess(pi.hProcess, 1)
                raise RuntimeError(f"GetProcessAffinityMask failed: {err_code}")
            if int(proc_mask.value) != affinity_mask:
                k32.TerminateProcess(pi.hProcess, 1)
                raise RuntimeError(
                    f"Effective affinity mask {hex(proc_mask.value)} != requested {hex(affinity_mask)}"
                )

            resume_rc = k32.ResumeThread(pi.hThread)
            if resume_rc == 0xFFFFFFFF:
                err_code = ctypes.GetLastError()
                k32.TerminateProcess(pi.hProcess, 1)
                raise RuntimeError(f"ResumeThread failed: {err_code}")

            wait_ms = max(1, int(timeout_s * 1000))
            wr = k32.WaitForSingleObject(pi.hProcess, wait_ms)
            wall_ns = time.perf_counter_ns() - t0
            if wr == WAIT_TIMEOUT:
                k32.TerminateProcess(pi.hProcess, 124)
                k32.WaitForSingleObject(pi.hProcess, 5000)
                raise subprocess.TimeoutExpired(cmd, timeout_s)
            if wr != WAIT_OBJECT_0:
                raise RuntimeError(f"WaitForSingleObject failed: {wr}")

            exit_code = wintypes.DWORD(1)
            k32.GetExitCodeProcess(pi.hProcess, ctypes.byref(exit_code))
        finally:
            k32.CloseHandle(pi.hThread)
            k32.CloseHandle(pi.hProcess)

        stdout = out_p.read_text(encoding="utf-8", errors="replace") if out_p.exists() else ""
        stderr = err_p.read_text(encoding="utf-8", errors="replace") if err_p.exists() else ""
        evidence = {
            "mode": "pinned",
            "requested_mask_hex": hex(affinity_mask),
            "effective_mask_hex": hex(int(proc_mask.value)),
            "system_mask_hex": hex(int(sys_mask.value)),
            "verified_before_resume": True,
        }
        return int(exit_code.value), stdout, stderr, wall_ns, evidence
