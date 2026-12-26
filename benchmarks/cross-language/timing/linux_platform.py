"""Linux topology probing, pre-start CPU affinity, child-process memory probing,
and cross-platform paired consistency helpers (pure Python stdlib).

Key invariants:
- Never modifies permanent OS settings (governor, scheduler, sysctl, env vars).
- Uses ``os.sched_setaffinity`` / ``taskset`` at child-process launch time only.
- Measures per-child peak RSS strictly via ``os.wait4(pid, 0)`` (never cumulative
  ``RUSAGE_CHILDREN``), converting ``ru_maxrss`` with explicit platform units
  (Linux KiB -> bytes; macOS bytes -> bytes). Never conflates ``VmPeak`` (virtual
  address space) with resident set size.
- Classifies physical-machine vs VM/container using multiple independent signals.
- Cross-platform consistency helpers compare independent paired ratios per host
  and never pool samples across different machines.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

_CPULIST_TOKEN_RE = re.compile(r"^\d+(-\d+)?$")


def parse_cpulist(text: str) -> list[int]:
    """Parse a Linux kernel cpulist string (e.g. ``'0-3,8,10-11'``) into sorted unique ints."""
    raw = text.strip()
    if not raw:
        raise ValueError("Empty cpulist string")
    result: set[int] = set()
    for part in raw.split(","):
        tok = part.strip()
        if not _CPULIST_TOKEN_RE.match(tok):
            raise ValueError(f"Malformed cpulist token: {tok!r}")
        if "-" in tok:
            lo_s, hi_s = tok.split("-", 1)
            lo, hi = int(lo_s), int(hi_s)
            if hi < lo:
                raise ValueError(f"Reversed cpulist range: {tok!r}")
            if hi - lo > 4096:
                raise ValueError(f"Unreasonably large cpulist range: {tok!r}")
            result.update(range(lo, hi + 1))
        else:
            result.add(int(tok))
    return sorted(result)


def _read_text_optional(path: Path) -> str | None:
    try:
        if path.is_file() and os.access(path, os.R_OK):
            return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    return None


def classify_virtualization_signals(signals: dict[str, Any]) -> dict[str, Any]:
    """Combine multiple independent Linux indicators to classify bare-metal vs VM/container.

    Never asserts bare-metal from a single signal alone.
    """
    vm_hits: list[str] = []
    container_hits: list[str] = []
    bare_hits: list[str] = []

    sdv = (signals.get("systemd_detect_virt") or "").strip().lower()
    if sdv:
        if sdv == "none":
            bare_hits.append("systemd-detect-virt=none")
        elif sdv in ("docker", "podman", "lxc", "lxc-libvirt", "systemd-nspawn", "openvz", "wsl"):
            container_hits.append(f"systemd-detect-virt={sdv}")
        else:
            vm_hits.append(f"systemd-detect-virt={sdv}")

    if signals.get("cpuinfo_hypervisor_flag") is True:
        vm_hits.append("cpuinfo_hypervisor_flag=present")
    elif signals.get("cpuinfo_hypervisor_flag") is False:
        bare_hits.append("cpuinfo_hypervisor_flag=absent")

    if signals.get("dockerenv_present") is True:
        container_hits.append("/.dockerenv=present")

    dmi_text = " ".join(
        str(signals.get(k) or "")
        for k in ("dmi_sys_vendor", "dmi_product_name", "dmi_bios_vendor")
    ).lower()
    vm_vendors = ("qemu", "kvm", "vmware", "virtualbox", "microsoft corporation", "xen", "bochs", "google compute", "amazon ec2", "innotek", "parallels", "hyper-v")
    if dmi_text.strip():
        matched = [v for v in vm_vendors if v in dmi_text]
        if matched:
            vm_hits.append(f"dmi_matches={matched}")
        else:
            bare_hits.append("dmi_no_vm_vendor")

    if signals.get("kernel_microsoft_wsl") is True:
        container_hits.append("kernel_release_contains_microsoft_wsl")

    if container_hits:
        cls = "container_or_wsl"
    elif vm_hits:
        cls = "virtual_machine"
    elif len(bare_hits) >= 2:
        cls = "likely_physical_bare_metal"
    else:
        cls = "indeterminate"

    return {
        "classification": cls,
        "is_independent_physical_machine": cls == "likely_physical_bare_metal",
        "bare_metal_signals": bare_hits,
        "vm_signals": vm_hits,
        "container_signals": container_hits,
    }


def probe_linux_topology(sysfs_root: Path = Path("/")) -> dict[str, Any]:
    """Read-only Linux CPU, SMT, NUMA, allowed-CPU, governor, and virtualization probe."""
    if sys.platform != "linux" and sysfs_root == Path("/"):
        return {
            "platform": sys.platform,
            "supported": False,
            "reason": "Non-Linux platform",
            "allowed_cpus": [],
            "online_cpus": [],
            "cores": [],
        }

    online_raw = _read_text_optional(sysfs_root / "sys/devices/system/cpu/online")
    online_cpus = parse_cpulist(online_raw) if online_raw else []

    status_txt = _read_text_optional(sysfs_root / "proc/self/status") or ""
    allowed_raw = None
    mems_allowed_raw = None
    for line in status_txt.splitlines():
        if line.startswith("Cpus_allowed_list:"):
            allowed_raw = line.split(":", 1)[1].strip()
        elif line.startswith("Mems_allowed_list:"):
            mems_allowed_raw = line.split(":", 1)[1].strip()
    allowed_cpus = parse_cpulist(allowed_raw) if allowed_raw else list(online_cpus)

    # Map physical (package_id, core_id) -> logical CPUs and NUMA node
    core_map: dict[tuple[int, int], dict[str, Any]] = {}
    cpu_base = sysfs_root / "sys/devices/system/cpu"
    for cid in online_cpus:
        topo = cpu_base / f"cpu{cid}/topology"
        pkg_s = _read_text_optional(topo / "physical_package_id")
        core_s = _read_text_optional(topo / "core_id")
        sib_s = _read_text_optional(topo / "thread_siblings_list")
        if pkg_s is None or core_s is None:
            continue
        key = (int(pkg_s), int(core_s))
        if key not in core_map:
            numa_node = None
            cpudir = cpu_base / f"cpu{cid}"
            if cpudir.exists():
                for child in sorted(cpudir.glob("node*")):
                    if child.name[4:].isdigit():
                        numa_node = int(child.name[4:])
                        break
            core_map[key] = {
                "package_id": key[0],
                "core_id": key[1],
                "numa_node": numa_node,
                "logical_ids": [],
                "siblings_list_raw": sib_s,
            }
        core_map[key]["logical_ids"].append(cid)

    cores = [
        {
            "physical_core_id": idx,
            "package_id": info["package_id"],
            "core_id": info["core_id"],
            "numa_node": info["numa_node"],
            "logical_ids": sorted(info["logical_ids"]),
            "smt_enabled": len(info["logical_ids"]) > 1,
        }
        for idx, (_, info) in enumerate(sorted(core_map.items()))
    ]

    cpuinfo = _read_text_optional(sysfs_root / "proc/cpuinfo")
    hv_flag: bool | None = None
    if cpuinfo is not None:
        hv_flag = any(
            line.lower().startswith("flags") and " hypervisor" in f" {line.lower()} "
            for line in cpuinfo.splitlines()
        )
    os_release = _read_text_optional(sysfs_root / "proc/sys/kernel/osrelease") or ""
    sdv = None
    if sysfs_root == Path("/"):
        try:
            proc = subprocess.run(["systemd-detect-virt"], capture_output=True, text=True, timeout=5, check=False)
            if proc.stdout.strip():
                sdv = proc.stdout.strip()
        except OSError:
            sdv = None

    signals = {
        "systemd_detect_virt": sdv,
        "cpuinfo_hypervisor_flag": hv_flag,
        "dockerenv_present": (sysfs_root / ".dockerenv").exists(),
        "dmi_sys_vendor": _read_text_optional(sysfs_root / "sys/class/dmi/id/sys_vendor"),
        "dmi_product_name": _read_text_optional(sysfs_root / "sys/class/dmi/id/product_name"),
        "dmi_bios_vendor": _read_text_optional(sysfs_root / "sys/class/dmi/id/bios_vendor"),
        "kernel_microsoft_wsl": ("microsoft" in os_release.lower() or "wsl" in os_release.lower()),
    }
    virt_report = classify_virtualization_signals(signals)

    gov = _read_text_optional(cpu_base / "cpu0/cpufreq/scaling_governor")
    drv = _read_text_optional(cpu_base / "cpu0/cpufreq/scaling_driver")
    cur_freq = _read_text_optional(cpu_base / "cpu0/cpufreq/scaling_cur_freq")

    return {
        "platform": "linux",
        "supported": True,
        "online_cpus": online_cpus,
        "allowed_cpus": allowed_cpus,
        "mems_allowed_list": mems_allowed_raw,
        "physical_cores": len(cores) if cores else None,
        "logical_processors": len(online_cpus) if online_cpus else None,
        "smt_enabled_cores": sum(1 for c in cores if c["smt_enabled"]) if cores else None,
        "scaling_governor_cpu0": gov,
        "scaling_driver_cpu0": drv,
        "scaling_cur_freq_khz_cpu0": int(cur_freq) if (cur_freq and cur_freq.isdigit()) else None,
        "virtualization_signals": signals,
        "virtualization": virt_report,
        "cores": cores,
    }


def select_linux_pin_target(topo: dict[str, Any], prefer_physical_core_index: int = 2) -> dict[str, Any]:
    """Select one allowed logical CPU on a physical core (avoiding core 0 when possible)."""
    allowed = set(topo.get("allowed_cpus") or [])
    cores = [c for c in (topo.get("cores") or []) if any(lid in allowed for lid in c["logical_ids"])]
    if not topo.get("supported") or not cores:
        return {"supported": False, "reason": "No allowed Linux physical cores detected"}
    chosen = cores[min(prefer_physical_core_index, len(cores) - 1)]
    allowed_lids = [lid for lid in chosen["logical_ids"] if lid in allowed]
    lid = allowed_lids[0]
    return {
        "supported": True,
        "physical_core_id": chosen["physical_core_id"],
        "core_id": chosen["core_id"],
        "package_id": chosen["package_id"],
        "numa_node": chosen["numa_node"],
        "logical_id": lid,
        "smt_sibling_logical_ids": [x for x in chosen["logical_ids"] if x != lid],
        "allowed_cpus_count": len(allowed),
        "affinity_mask_hex": hex(1 << lid),
    }


def ru_maxrss_to_bytes(ru_maxrss: int, platform_name: str | None = None) -> tuple[int, str]:
    """Convert POSIX ``rusage.ru_maxrss`` to bytes with explicit unit disclosure.

    Linux reports KiB (1024-byte units); macOS/Darwin reports bytes directly.
    """
    if isinstance(ru_maxrss, bool) or not isinstance(ru_maxrss, int) or ru_maxrss < 0:
        raise ValueError(f"Invalid ru_maxrss value: {ru_maxrss!r}")
    plat = platform_name if platform_name is not None else sys.platform
    if plat == "darwin":
        return ru_maxrss, "bytes"
    if plat.startswith("linux"):
        return ru_maxrss * 1024, "KiB_x_1024"
    raise ValueError(f"Unsupported platform for ru_maxrss conversion: {plat!r}")


def parse_proc_status_vmhwm_bytes(status_text: str) -> int | None:
    """Extract ``VmHWM`` (peak resident set size) in bytes from ``/proc/<pid>/status``.

    Explicitly ignores ``VmPeak`` (virtual address space) and ``VmSize``.
    """
    for line in status_text.splitlines():
        if line.startswith("VmHWM:"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                val = int(parts[1])
                unit = parts[2].lower() if len(parts) >= 3 else "kb"
                if unit == "kb":
                    return val * 1024
                if unit == "mb":
                    return val * 1024 * 1024
                if unit == "b":
                    return val
    return None


def measure_linux_child(
    cmd: list[str],
    *,
    env: dict[str, str],
    timeout_s: float,
    cpu_id: int | None = None,
) -> dict[str, Any]:
    """Run one isolated child process with optional pre-start affinity and ``os.wait4`` RSS.

    Uses ``os.wait4(pid, 0)`` on the exact child PID so ``ru_maxrss`` reflects that
    single invocation rather than cumulative ``RUSAGE_CHILDREN``.
    """
    if sys.platform != "linux":
        raise RuntimeError("measure_linux_child requires Linux")

    def _pin_preexec() -> None:
        if cpu_id is not None:
            os.sched_setaffinity(0, {cpu_id})
            eff = os.sched_getaffinity(0)
            if eff != {cpu_id}:
                raise RuntimeError(f"Effective affinity {sorted(eff)} != requested [{cpu_id}]")

    t0 = time.perf_counter_ns()
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        preexec_fn=_pin_preexec if cpu_id is not None else None,
    )
    vmhwm_bytes: int | None = None
    deadline = time.monotonic() + timeout_s
    while True:
        status_txt = _read_text_optional(Path(f"/proc/{proc.pid}/status"))
        if status_txt:
            cur_hwm = parse_proc_status_vmhwm_bytes(status_txt)
            if cur_hwm is not None:
                vmhwm_bytes = max(vmhwm_bytes, cur_hwm) if vmhwm_bytes is not None else cur_hwm
        wpid, status, rusage = os.wait4(proc.pid, os.WNOHANG)
        if wpid == proc.pid:
            wall_ns = time.perf_counter_ns() - t0
            break
        if time.monotonic() >= deadline:
            proc.kill()
            _, status, rusage = os.wait4(proc.pid, 0)
            raise subprocess.TimeoutExpired(cmd, timeout_s)
        time.sleep(0.005)

    stdout = proc.stdout.read() if proc.stdout else ""
    stderr = proc.stderr.read() if proc.stderr else ""
    if proc.stdout:
        proc.stdout.close()
    if proc.stderr:
        proc.stderr.close()
    rc = os.waitstatus_to_exitcode(status)
    proc.returncode = rc

    rss_bytes, unit = ru_maxrss_to_bytes(int(rusage.ru_maxrss), "linux")
    return {
        "returncode": rc,
        "stdout": stdout,
        "stderr": stderr,
        "wall_ns": wall_ns,
        "ru_maxrss_raw": int(rusage.ru_maxrss),
        "ru_maxrss_unit": unit,
        "ru_maxrss_bytes": rss_bytes,
        "vmhwm_bytes": vmhwm_bytes,
        "vmhwm_status": "sampled" if vmhwm_bytes is not None else "unavailable",
        "memory_metric_scope": "single_child_wait4_process_peak_rss",
        "affinity_evidence": {
            "mode": "pinned" if cpu_id is not None else "unpinned",
            "requested_cpu_id": cpu_id,
            "requested_mask_hex": hex(1 << cpu_id) if cpu_id is not None else None,
            "effective_mask_hex": hex(1 << cpu_id) if cpu_id is not None else None,
            "verified_before_exec": cpu_id is not None,
        },
    }


def validate_cross_platform_dataset_hashes(
    win_hashes: dict[str, str],
    linux_hashes: dict[str, str],
    required_ids: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Verify byte-for-byte SHA-256 identity of BMDS0001 datasets across platforms."""
    keys = sorted(required_ids) if required_ids is not None else sorted(set(win_hashes) | set(linux_hashes))
    mismatches: list[dict[str, str | None]] = []
    for k in keys:
        w = win_hashes.get(k)
        l = linux_hashes.get(k)
        if w is None or l is None or w != l:
            mismatches.append({"dataset": k, "windows_sha256": w, "linux_sha256": l})
    return {
        "matched": len(mismatches) == 0 and len(keys) > 0,
        "checked_count": len(keys),
        "mismatches": mismatches,
    }


def classify_cross_platform_consistency(
    win_pair: dict[str, Any] | None,
    linux_pair: dict[str, Any] | None,
    *,
    effect_divergence_log_threshold: float = math.log(1.35),
) -> dict[str, Any]:
    """Classify Windows vs Linux paired-ratio consistency into tiers A–E.

    Tiers:
    - ``A``: Same direction supported by both 95% CIs, similar effect size.
    - ``B``: Same direction supported by both 95% CIs, materially different magnitude.
    - ``C``: Insufficient precision on at least one host (95% CI spans 1.0).
    - ``D``: Opposite directions supported by both 95% CIs.
    - ``E``: Missing, incompatible, or non-comparable evidence.
    """
    if not win_pair or not linux_pair:
        return {"tier": "E", "reason": "Missing Windows or Linux paired estimate"}

    for field in ("shape_id", "workload", "comparison"):
        if win_pair.get(field) != linux_pair.get(field):
            return {"tier": "E", "reason": f"Incompatible comparison field: {field}"}

    try:
        wr = float(win_pair["geometric_mean_ratio"])
        lr = float(linux_pair["geometric_mean_ratio"])
        wlo, whi = float(win_pair["t_ci_95"]["lower"]), float(win_pair["t_ci_95"]["upper"])
        llo, lhi = float(linux_pair["t_ci_95"]["lower"]), float(linux_pair["t_ci_95"]["upper"])
    except (KeyError, TypeError, ValueError):
        return {"tier": "E", "reason": "Malformed paired estimate or CI fields"}

    if not all(math.isfinite(v) and v > 0.0 for v in (wr, lr, wlo, whi, llo, lhi)):
        return {"tier": "E", "reason": "Non-finite or non-positive estimate/CI"}

    def _dir(lo: float, hi: float) -> int:
        if lo > 1.0:
            return 1
        if hi < 1.0:
            return -1
        return 0

    wd, ld = _dir(wlo, whi), _dir(llo, lhi)
    if wd == 0 or ld == 0:
        return {"tier": "C", "reason": "At least one platform 95% CI spans parity (1.0)", "windows_ratio": wr, "linux_ratio": lr}
    if wd != ld:
        return {"tier": "D", "reason": "Opposite directions supported by 95% CIs", "windows_ratio": wr, "linux_ratio": lr}

    log_gap = abs(math.log(wr) - math.log(lr))
    if log_gap > effect_divergence_log_threshold:
        return {
            "tier": "B",
            "reason": f"Same direction but ratio magnitude differs by {math.exp(log_gap):.3f}x",
            "windows_ratio": wr,
            "linux_ratio": lr,
        }
    return {
        "tier": "A",
        "reason": f"Same direction with comparable magnitude (ratio-of-ratios {math.exp(log_gap):.3f}x)",
        "windows_ratio": wr,
        "linux_ratio": lr,
    }
