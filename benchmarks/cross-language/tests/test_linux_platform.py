"""Synthetic unit tests for Linux topology/affinity, wait4 RSS conversion,
and cross-platform consistency classification (safe on both Windows and Linux CI).
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH_ROOT / "timing"))

import linux_platform as lp  # noqa: E402
import linux_replication_runner as lrr  # noqa: E402


class LinuxPlatformTests(unittest.TestCase):
    def test_parse_cpulist_valid_and_invalid(self) -> None:
        self.assertEqual(lp.parse_cpulist("0-3,8,10-11"), [0, 1, 2, 3, 8, 10, 11])
        self.assertEqual(lp.parse_cpulist("4,2,2,0-1\n"), [0, 1, 2, 4])
        for bad in ("", "3-1", "a-b", "0,,2", "-1"):
            with self.assertRaises(ValueError):
                lp.parse_cpulist(bad)

    def test_ru_maxrss_unit_conversion(self) -> None:
        self.assertEqual(lp.ru_maxrss_to_bytes(2048, "linux"), (2048 * 1024, "KiB_x_1024"))
        self.assertEqual(lp.ru_maxrss_to_bytes(2048, "darwin"), (2048, "bytes"))
        with self.assertRaises(ValueError):
            lp.ru_maxrss_to_bytes(-1, "linux")
        with self.assertRaises(ValueError):
            lp.ru_maxrss_to_bytes(True, "linux")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            lp.ru_maxrss_to_bytes(1024, "win32")

    def test_vmhwm_parser_ignores_vmpeak_virtual_size(self) -> None:
        sample = "Name:\ttest\nVmPeak:\t999999 kB\nVmSize:\t888888 kB\nVmHWM:\t  12345 kB\nVmRSS:\t  10000 kB\n"
        self.assertEqual(lp.parse_proc_status_vmhwm_bytes(sample), 12345 * 1024)
        self.assertIsNone(lp.parse_proc_status_vmhwm_bytes("VmPeak:\t999999 kB\n"))

    def test_virtualization_classifier_multi_signal(self) -> None:
        bare = lp.classify_virtualization_signals({
            "systemd_detect_virt": "none",
            "cpuinfo_hypervisor_flag": False,
            "dockerenv_present": False,
            "dmi_sys_vendor": "LENOVO",
            "dmi_product_name": "ThinkStation",
            "dmi_bios_vendor": "AMI",
            "kernel_microsoft_wsl": False,
        })
        self.assertTrue(bare["is_independent_physical_machine"])
        self.assertEqual(bare["classification"], "likely_physical_bare_metal")

        vm = lp.classify_virtualization_signals({
            "systemd_detect_virt": "kvm",
            "cpuinfo_hypervisor_flag": True,
            "dmi_sys_vendor": "QEMU",
        })
        self.assertFalse(vm["is_independent_physical_machine"])
        self.assertEqual(vm["classification"], "virtual_machine")

        wsl = lp.classify_virtualization_signals({
            "systemd_detect_virt": "wsl",
            "kernel_microsoft_wsl": True,
        })
        self.assertFalse(wsl["is_independent_physical_machine"])
        self.assertEqual(wsl["classification"], "container_or_wsl")

    def test_probe_synthetic_linux_sysfs_and_pin_target(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "proc/self").mkdir(parents=True)
            (root / "proc/sys/kernel").mkdir(parents=True)
            (root / "sys/devices/system/cpu").mkdir(parents=True)
            (root / "sys/devices/system/cpu/online").write_text("0-3\n", encoding="utf-8")
            (root / "proc/self/status").write_text("Cpus_allowed_list:\t0-3\nMems_allowed_list:\t0\n", encoding="utf-8")
            (root / "proc/cpuinfo").write_text("flags\t: fpu sse4_2\n", encoding="utf-8")
            (root / "proc/sys/kernel/osrelease").write_text("6.8.0-generic\n", encoding="utf-8")
            for cid, core_id in ((0, 0), (1, 0), (2, 1), (3, 1)):
                tdir = root / f"sys/devices/system/cpu/cpu{cid}/topology"
                tdir.mkdir(parents=True)
                (tdir / "physical_package_id").write_text("0\n", encoding="utf-8")
                (tdir / "core_id").write_text(f"{core_id}\n", encoding="utf-8")
                (root / f"sys/devices/system/cpu/cpu{cid}/node0").mkdir()
            topo = lp.probe_linux_topology(sysfs_root=root)
            self.assertEqual(topo["physical_cores"], 2)
            self.assertEqual(topo["logical_processors"], 4)
            self.assertEqual(topo["allowed_cpus"], [0, 1, 2, 3])
            target = lp.select_linux_pin_target(topo, prefer_physical_core_index=1)
            self.assertTrue(target["supported"])
            self.assertEqual(target["logical_id"], 2)
            self.assertEqual(target["smt_sibling_logical_ids"], [3])
            self.assertEqual(target["numa_node"], 0)

    def test_cross_platform_dataset_hash_validation(self) -> None:
        h = {"xl": "a" * 64, "xxl": "b" * 64}
        self.assertTrue(lp.validate_cross_platform_dataset_hashes(h, dict(h))["matched"])
        bad = {"xl": "a" * 64, "xxl": "c" * 64}
        res = lp.validate_cross_platform_dataset_hashes(h, bad)
        self.assertFalse(res["matched"])
        self.assertEqual(len(res["mismatches"]), 1)

    def test_cross_platform_consistency_tiers_a_to_e(self) -> None:
        def _mk(shape: str, wl: str, comp: str, gm: float, lo: float, hi: float) -> dict:
            return {"shape_id": shape, "workload": wl, "comparison": comp, "geometric_mean_ratio": gm, "t_ci_95": {"lower": lo, "upper": hi}}

        self.assertEqual(lp.classify_cross_platform_consistency(_mk("XL", "topsis", "b/r", 1.5, 1.4, 1.6), _mk("XL", "topsis", "b/r", 1.6, 1.5, 1.7))["tier"], "A")
        self.assertEqual(lp.classify_cross_platform_consistency(_mk("XXL", "topsis", "b/r", 4.7, 4.3, 5.2), _mk("XXL", "topsis", "b/r", 2.0, 1.8, 2.2))["tier"], "B")
        self.assertEqual(lp.classify_cross_platform_consistency(_mk("XL", "topsis", "b/r", 1.1, 0.9, 1.3), _mk("XL", "topsis", "b/r", 1.5, 1.4, 1.6))["tier"], "C")
        self.assertEqual(lp.classify_cross_platform_consistency(_mk("W3", "normalize", "b/r", 0.74, 0.7, 0.78), _mk("W3", "normalize", "b/r", 1.3, 1.2, 1.4))["tier"], "D")
        self.assertEqual(lp.classify_cross_platform_consistency(_mk("W3", "normalize", "b/r", 0.74, 0.7, 0.78), _mk("XL", "normalize", "b/r", 0.74, 0.7, 0.78))["tier"], "E")
        self.assertEqual(lp.classify_cross_platform_consistency(None, _mk("XL", "topsis", "b/r", 1.5, 1.4, 1.6))["tier"], "E")

    def test_measure_linux_child_on_linux_ci_only(self) -> None:
        if sys.platform != "linux":
            self.skipTest("Linux-only os.wait4 / sched_setaffinity check")
        topo = lp.probe_linux_topology()
        cpu_id = topo["allowed_cpus"][0] if topo.get("allowed_cpus") else None
        res = lp.measure_linux_child([sys.executable, "-c", "print('LINUX_OK')"], env={"PATH": "/usr/bin:/bin"}, timeout_s=15.0, cpu_id=cpu_id)
        self.assertEqual(res["returncode"], 0)
        self.assertIn("LINUX_OK", res["stdout"])
        self.assertGreater(res["ru_maxrss_bytes"], 0)
        self.assertEqual(res["ru_maxrss_unit"], "KiB_x_1024")
        self.assertEqual(res["memory_metric_scope"], "single_child_wait4_process_peak_rss")
        if cpu_id is not None:
            self.assertTrue(res["affinity_evidence"]["verified_before_exec"])

    def test_linux_replication_manifest_counts_and_bare_metal_gate(self) -> None:
        counts = lrr.expected_run_counts(rounds=10, mem_repeats=5)
        self.assertEqual(counts, {"L1": 640, "L2": 240, "L3": 240, "total_timing": 880, "total_memory_procs": 240})
        # Reject VM/container hosts unless explicit smoke flag passed
        vm_topo = {"supported": True, "virtualization": {"is_independent_physical_machine": False, "classification": "virtual_machine"}}
        with self.assertRaises(RuntimeError):
            lrr.require_physical_host(vm_topo, allow_non_bare_metal_smoke=False)
        lrr.require_physical_host(vm_topo, allow_non_bare_metal_smoke=True)
        bare_topo = {"supported": True, "virtualization": {"is_independent_physical_machine": True, "classification": "likely_physical_bare_metal"}}
        lrr.require_physical_host(bare_topo, allow_non_bare_metal_smoke=False)

    def test_transfer_manifest_hashes_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "a.json").write_text("{\"ok\": true}\n", encoding="utf-8")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_text("hello\n", encoding="utf-8")
            m = lrr.build_transfer_manifest(root)
            self.assertEqual(m["file_count"], 2)
            self.assertEqual(sorted(f["path"] for f in m["files"]), ["a.json", "sub/b.txt"])


if __name__ == "__main__":
    unittest.main()
