"""Synthetic unit tests for controlled replication helpers and paired statistics."""
from __future__ import annotations

import math
from pathlib import Path
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH_ROOT / "timing"))
sys.path.insert(0, str(BENCH_ROOT / "analysis"))
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit as audit_mod  # noqa: E402
import replication_runner as rr  # noqa: E402
import replication_stats as rs  # noqa: E402
import win_affinity  # noqa: E402
from test_analysis import _make_synthetic_formal_dir  # noqa: E402


class ReplicationToolingTests(unittest.TestCase):
    def test_distinct_affinity_and_rust_build_runner_keys(self) -> None:
        specs = rr._build_runner_specs(pin_mask=0x10, pin_meta={"logical_id": 4})
        self.assertNotEqual(specs["bloodmodel_b__pinned"]["key"], specs["bloodmodel_b__unpinned"]["key"])
        self.assertEqual(specs["bloodmodel_b__pinned"]["affinity_mode"], "pinned")
        self.assertEqual(specs["bloodmodel_b__unpinned"]["affinity_mode"], "unpinned")
        self.assertEqual(specs["bloodmodel_b__pinned"]["affinity_mask"], 0x10)
        self.assertIsNone(specs["bloodmodel_b__unpinned"]["affinity_mask"])

        self.assertNotEqual(specs["rust_b_overflow_no"]["key"], specs["rust_b_overflow_yes"]["key"])
        self.assertEqual(specs["rust_b_overflow_no"]["overflow_checks"], "disabled")
        self.assertEqual(specs["rust_b_overflow_yes"]["overflow_checks"], "enabled")
        self.assertNotEqual(specs["rust_b_overflow_no"]["binary_path"], specs["rust_b_overflow_yes"]["binary_path"])

    def test_paired_geometric_mean_t_ci_and_determinism(self) -> None:
        num = {i: 120.0 + i for i in range(10)}
        den = {i: 100.0 + i for i in range(10)}
        a = rs.paired_replication_stats(num, den, seed=77, salt="test", n_boot=1000)
        b = rs.paired_replication_stats(num, den, seed=77, salt="test", n_boot=1000)
        self.assertEqual(a["bootstrap_ci_95"], b["bootstrap_ci_95"])
        self.assertEqual(a["n_rounds"], 10)
        self.assertAlmostEqual(a["geometric_mean_ratio"], math.exp(math.fsum(math.log(num[i] / den[i]) for i in range(10)) / 10))
        self.assertIsNotNone(a["t_ci_95"])
        self.assertEqual(a["t_ci_95"]["df"], 9)
        self.assertLessEqual(a["t_ci_95"]["lower"], a["geometric_mean_ratio"])
        self.assertGreaterEqual(a["t_ci_95"]["upper"], a["geometric_mean_ratio"])
        self.assertEqual(a["direction_consistency"], "denominator_consistently_lower")
        self.assertLessEqual(a["loro_geom_min"], a["geometric_mean_ratio"])
        self.assertGreaterEqual(a["loro_geom_max"], a["geometric_mean_ratio"])

    def test_mismatched_round_ids_rejected(self) -> None:
        with self.assertRaises(ValueError):
            rs.paired_replication_stats({0: 10.0, 1: 11.0}, {0: 5.0, 2: 6.0})

    def test_non_positive_values_rejected(self) -> None:
        with self.assertRaises(ValueError):
            rs.paired_replication_stats({0: 0.0, 1: 1.0}, {0: 1.0, 1: 1.0})

    def test_thread_env_contains_all_required_keys(self) -> None:
        for k in (
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "MKL_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
            "VECLIB_MAXIMUM_THREADS",
            "RAYON_NUM_THREADS",
            "BLIS_NUM_THREADS",
        ):
            self.assertEqual(rr.SINGLE_THREAD_ENV.get(k), "1")

    def test_affinity_pin_target_and_windows_execution(self) -> None:
        topo = win_affinity.probe_cpu_topology()
        if not topo.get("supported"):
            self.skipTest("Non-Windows topology probe")
        target = win_affinity.select_pin_target(topo, prefer_physical_core_index=2)
        self.assertTrue(target["supported"])
        rc, out, err, wall_ns, ev = win_affinity.run_subprocess_with_affinity(
            [sys.executable, "-c", "print('PIN_OK')"],
            env=dict(rr.SINGLE_THREAD_ENV, **{"PATH": ""}),
            timeout_s=15.0,
            affinity_mask=target["affinity_mask_int"],
        )
        self.assertEqual(rc, 0, err)
        self.assertIn("PIN_OK", out)
        self.assertTrue(ev["verified_before_resume"])
        self.assertEqual(ev["effective_mask_hex"], target["affinity_mask_hex"])
        self.assertGreater(wall_ns, 0)

    def test_audit_datasets_dir_override_backwards_compat(self) -> None:
        with tempfile.TemporaryDirectory() as td_exp, tempfile.TemporaryDirectory() as td_ds:
            exp = _make_synthetic_formal_dir(
                Path(td_exp),
                rounds_map={"bloodmodel_b": [[100, 102], [101, 103]]},
            )
            # Move dataset to separate dir to simulate read-only shared dataset pool
            ds_src = exp / "datasets" / "xs_10x5_uniform.bmb"
            ds_dst = Path(td_ds) / "xs_10x5_uniform.bmb"
            ds_dst.write_bytes(ds_src.read_bytes())
            ds_src.unlink()
            (exp / "datasets").rmdir()

            # Default fails without override
            res_fail = audit_mod.audit_experiment_dir(exp)
            self.assertEqual(res_fail["audit_status"], "FAIL")

            # Override passes cleanly
            res_ok = audit_mod.audit_experiment_dir(exp, datasets_dir_override=Path(td_ds))
            self.assertEqual(res_ok["audit_status"], "PASS", res_ok["issues"])

    def test_manifest_counts_match_expected_g1_g2_g3_plan(self) -> None:
        g1 = len(rr.G1_SHAPES) * len(rr.G1_WORKLOADS) * len(rr.G1_RUNNERS) * 10
        g2 = len(rr.G2_COMBOS) * len(rr.G2_BASE_RUNNERS) * 2 * 10
        g3 = len(rr.G3_SHAPES) * len(rr.G3_WORKLOADS) * len(rr.G3_RUNNERS) * 10
        self.assertEqual((g1, g2, g3, g1 + g2 + g3), (640, 300, 480, 1420))

    def test_audit_condition_tagged_affinity_and_overflow_checks(self) -> None:
        import json

        with tempfile.TemporaryDirectory() as td:
            exp = _make_synthetic_formal_dir(
                Path(td),
                rounds_map={"rust_b": [[100], [102]]},
            )
            cfg = json.loads((exp / "experiment_config.json").read_text(encoding="utf-8"))
            fr = json.loads((exp / "formal_records.json").read_text(encoding="utf-8"))
            prov = json.loads((exp / "sample_provenance.json").read_text(encoding="utf-8"))
            elig = json.loads((exp / "eligibility_evidence.json").read_text(encoding="utf-8"))
            cp0_path = next((exp / "checkpoints").glob("*r0.json"))
            cp1_path = next((exp / "checkpoints").glob("*r1.json"))
            cp0 = json.loads(cp0_path.read_text(encoding="utf-8"))
            cp1 = json.loads(cp1_path.read_text(encoding="utf-8"))

            base_rec = fr["records"][0]
            base_eid = base_rec["experiment_id"]
            base_pv = prov[base_eid]
            base_sid = base_pv["shape_id"]
            base_dist = base_rec["distribution"]
            base_wl = base_rec["workload"]
            base_ev = next(iter(elig["entries"].values()))

            # Replace single rust_b with pinned + unpinned pair (same impl/track/shape/workload)
            base_rm = dict(cfg["runners"]["rust_b"])
            rm_no = dict(base_rm, affinity_mode="unpinned", overflow_checks="disabled", optimization_flags=["opt-level=3", "overflow-checks=false"])
            rm_yes = dict(base_rm, affinity_mode="pinned", overflow_checks="enabled", optimization_flags=["opt-level=3", "overflow-checks=true"])
            cfg["runners"] = {"rust_b_no": rm_no, "rust_b_yes": rm_yes}
            cfg["combos"]["core_uniform"] = [
                {"group": "core_uniform", "shape_id": base_sid, "distribution": base_dist, "workload": base_wl, "runner_key": "rust_b_no"},
                {"group": "core_uniform", "shape_id": base_sid, "distribution": base_dist, "workload": base_wl, "runner_key": "rust_b_yes"},
            ]
            cfg["manifest_counts"]["core_uniform"] = 2

            r_no = json.loads(json.dumps(base_rec))
            r_no["experiment_id"] = f"formal-{base_sid.lower()}-{base_dist}-{base_wl}-rust_b_no"
            r_no["optimization_flags"] = ["opt-level=3", "overflow-checks=false"]
            r_no["hardware_profile"]["affinity_pinned"] = False

            r_yes = json.loads(json.dumps(base_rec))
            r_yes["experiment_id"] = f"formal-{base_sid.lower()}-{base_dist}-{base_wl}-rust_b_yes"
            r_yes["optimization_flags"] = ["opt-level=3", "overflow-checks=true"]
            r_yes["hardware_profile"]["affinity_pinned"] = True

            fr["records"] = [r_no, r_yes]
            fr["record_count"] = 2
            prov = {
                r_no["experiment_id"]: dict(base_pv, runner_key="rust_b_no"),
                r_yes["experiment_id"]: dict(base_pv, runner_key="rust_b_yes"),
            }
            elig["entries"] = {
                f"{base_sid}|{base_dist}|{base_wl}|rust_b_no": base_ev,
                f"{base_sid}|{base_dist}|{base_wl}|rust_b_yes": base_ev,
            }
            for cp in (cp0, cp1):
                run_base = cp["runs"][0]
                cp["runs"] = [
                    dict(run_base, runner_key="rust_b_no", order_in_round=0),
                    dict(run_base, runner_key="rust_b_yes", order_in_round=1),
                ]
            prov[r_no["experiment_id"]]["sample_order"] = [dict(s, order_in_round=0) for s in base_pv["sample_order"]]
            prov[r_yes["experiment_id"]]["sample_order"] = [dict(s, order_in_round=1) for s in base_pv["sample_order"]]

            import formal_runner as fr_mod
            cfg_bytes = fr_mod.write_utf8_lf_bytes(exp / "experiment_config.json", json.dumps(cfg, indent=2) + "\n")
            import common as cm_mod
            cfg_sha = cm_mod.sha256_bytes(cfg_bytes)
            fr_mod.write_utf8_lf_bytes(exp / "experiment_config.sha256", f"{cfg_sha}  experiment_config.json\n")
            fr["config_sha256"] = cfg_sha
            fr_mod.write_utf8_lf_bytes(exp / "formal_records.json", json.dumps(fr, indent=2) + "\n")
            fr_mod.write_utf8_lf_bytes(exp / "sample_provenance.json", json.dumps(prov, indent=2) + "\n")
            fr_mod.write_utf8_lf_bytes(exp / "eligibility_evidence.json", json.dumps(elig, indent=2) + "\n")
            fr_mod.write_utf8_lf_bytes(cp0_path, json.dumps(cp0, indent=2) + "\n")
            fr_mod.write_utf8_lf_bytes(cp1_path, json.dumps(cp1, indent=2) + "\n")

            res_ok = audit_mod.audit_experiment_dir(exp)
            self.assertEqual(res_ok["audit_status"], "PASS", res_ok["issues"])

            # Tamper affinity_pinned on r_yes -> must FAIL with MATRIX_CONDITION_MISMATCH
            fr["records"][1]["hardware_profile"]["affinity_pinned"] = False
            fr_mod.write_utf8_lf_bytes(exp / "formal_records.json", json.dumps(fr, indent=2) + "\n")
            res_bad = audit_mod.audit_experiment_dir(exp)
            self.assertEqual(res_bad["audit_status"], "FAIL")
            codes = {i["code"] for i in res_bad["issues"]}
            self.assertIn("MATRIX_CONDITION_MISMATCH", codes)


if __name__ == "__main__":
    unittest.main()
