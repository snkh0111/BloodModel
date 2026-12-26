"""Synthetic regression tests for statistical analysis and integrity audit tools.

Runs completely without private raw benchmark data using minimal synthetic fixtures.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from pathlib import Path
import statistics
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "timing"))
sys.path.insert(0, str(BENCH_ROOT / "analysis"))

import audit as audit_mod  # noqa: E402
import common  # noqa: E402
import formal_runner  # noqa: E402
import run_analysis  # noqa: E402
import stats as stats_mod  # noqa: E402


def _make_synthetic_formal_dir(
    td: Path,
    *,
    rounds_map: dict[str, list[list[int]]],
    crlf_config: bool = False,
    dup_second: bool = False,
    mismatch_dataset_pair: bool = False,
    batch_iters: int = 1,
    include_overhead: bool = True,
    include_memory: bool = True,
    include_datasets: bool = True,
) -> Path:
    """Build a complete, strict schema-v2.2.0 synthetic experiment directory."""
    td.mkdir(parents=True, exist_ok=True)
    src_sha = "1" * 64
    bin_sha = "4" * 64
    ds_dir = td / "datasets"
    ds_bytes = b"BMDS0001-synthetic-dataset-payload"
    ds_bytes_alt = b"BMDS0001-synthetic-dataset-ALT"
    if include_datasets:
        ds_dir.mkdir(exist_ok=True)
        (ds_dir / "xs_10x5_uniform.bmb").write_bytes(ds_bytes)
        if mismatch_dataset_pair:
            (ds_dir / "xs_10x5_uniform_alt.bmb").write_bytes(ds_bytes_alt)
    ds_sha = hashlib.sha256(ds_bytes).hexdigest()
    ds_sha_alt = hashlib.sha256(ds_bytes_alt).hexdigest()

    runners = {
        k: {
            "implementation": impl,
            "language": lang,
            "track": trk,
            "source_files": [],
            "source_sha256": src_sha,
            "binary_sha256": bin_sha,
            "optimization_flags": ["synthetic"],
        }
        for k, impl, lang, trk in (
            ("bloodmodel_b", "bloodmodel", "blood", "track_b_numerically_matched"),
            ("rust_b", "rust", "rust", "track_b_numerically_matched"),
        )
        if k in rounds_map
    }
    first_rnds = next(iter(rounds_map.values()))
    cfg = {
        "config_version": formal_runner.CONFIG_VERSION,
        "config_hash_rule": formal_runner.CONFIG_HASH_RULE,
        "schema_version": common.RESULTS_SCHEMA_VERSION,
        "run_phase": "FORMAL",
        "generated_utc": "2026-12-26T00:00:00Z",
        "git_commit_sha": "a" * 40,
        "schedule_seed": 12345,
        "environment": {
            "hardware": {"cpu_model": "Synthetic CPU", "physical_cores": 2, "logical_threads": 4, "memory_total_bytes": 1073741824},
            "operating_system": {"family": "linux", "version": "6.0", "arch": "x86_64"},
            "toolchains": {"python": "3.13.0"},
        },
        "thread_env": {"OMP_NUM_THREADS": "1"},
        "sampling_plan": {
            "XS": {
                "samples": sum(len(r) for r in first_rnds),
                "rounds": len(first_rnds),
                "per_round": len(first_rnds[0]),
                "target_ms": 0,
                "min_warmup": 5,
                "warmup_ms": 0,
            }
        },
        "runners": runners,
        "manifest_counts": {
            "core_uniform": len(rounds_map),
            "extended_stress": 0,
            "unsupported": 0,
            "overhead_runtime_init": 0,
            "overhead_dataset_load": 0,
        },
        "combos": {
            "core_uniform": [
                {
                    "group": "core_uniform",
                    "shape_id": "XS",
                    "distribution": "uniform",
                    "workload": "entropy_topsis",
                    "runner_key": rkey,
                }
                for rkey in rounds_map
            ],
            "extended_stress": [],
            "unsupported": [],
        },
    }
    cfg_text = json.dumps(cfg, indent=2, sort_keys=True) + "\n"
    cfg_bytes = cfg_text.encode("utf-8")
    cfg_sha = hashlib.sha256(cfg_bytes).hexdigest()
    if crlf_config:
        (td / "experiment_config.json").write_bytes(cfg_text.replace("\n", "\r\n").encode("utf-8"))
    else:
        formal_runner.write_utf8_lf_bytes(td / "experiment_config.json", cfg_text)
    formal_runner.write_utf8_lf_bytes(td / "experiment_config.sha256", f"{cfg_sha}  experiment_config.json\n")

    records = []
    provenance = {}
    elig_entries = {}
    ckpt_dir = td / "checkpoints"
    ckpt_dir.mkdir(exist_ok=True)
    ckpts: dict[str, list[dict]] = {}

    acc = {
        "verification_scope": "full_decimal",
        "reference_method": "python_decimal",
        "reference_precision": 80,
        "max_abs_error": 1e-16,
        "max_rel_error": 1e-15,
        "max_ulp_distance": 1,
        "tolerance_violation_count": 0,
        "max_tolerance_ratio": 1e-5,
        "weight_sum_abs_error": 1e-16,
        "non_finite_count": 0,
        "constant_column_match": True,
        "rank_exact_match": True,
        "coverage": {
            "target": "matrix_elements",
            "checked_count": 50,
            "total_count": 50,
            "checked_indices": [],
            "checked_rows": [],
            "checked_columns": [],
            "by_object": {
                "matrix_elements": {"checked_count": 50, "total_count": 50},
                "weights": {"checked_count": 5, "total_count": 5},
                "ranks": {"checked_count": 10, "total_count": 10},
            },
        },
    }

    for rkey, rnd_lists in rounds_map.items():
        rm = runners[rkey]
        raw_ns = [x for r in rnd_lists for x in r]
        sample_order = []
        per_iter_ns = [round(float(x) / batch_iters, 3) for x in raw_ns]
        cur_ds_id = "xs_10x5_uniform_alt" if (mismatch_dataset_pair and rkey == "rust_b") else "xs_10x5_uniform"
        cur_ds_sha = ds_sha_alt if (mismatch_dataset_pair and rkey == "rust_b") else ds_sha
        for rnd_idx, vals in enumerate(rnd_lists):
            ts = f"2026-12-26T00:0{rnd_idx}:00Z"
            oir = 0 if rkey == "bloodmodel_b" else 1
            sample_order.append({"round": rnd_idx, "order_in_round": oir, "timestamp_utc": ts, "sample_count": len(vals)})
            cname = f"XS__uniform__entropy_topsis__r{rnd_idx}.json"
            ckpts.setdefault(cname, []).append({
                "runner_key": rkey,
                "round": rnd_idx,
                "order_in_round": oir,
                "timestamp_utc": ts,
                "status": "PASS",
                "warmup_iterations": 5,
                "batch_iterations_per_sample": batch_iters,
                "batch_elapsed_ns": list(vals),
                "time_per_iteration_ns": [round(float(v) / batch_iters, 3) for v in vals],
                "checksum_u64": "0123456789abcdef",
            })
        eid = f"formal-xs-uniform-entropy_topsis-{rkey}"
        rec = {
            "schema_version": common.RESULTS_SCHEMA_VERSION,
            "is_synthetic_fixture": False,
            "run_phase": "FORMAL",
            "experiment_id": eid,
            "timestamp_utc": "2026-12-26T00:00:00Z",
            "git_commit_sha": "a" * 40,
            "track": rm["track"],
            "implementation": rm["implementation"],
            "language": rm["language"],
            "compiler_version": "0.0.23",
            "runtime_version": "native",
            "optimization_flags": ["synthetic"],
            "hardware_profile": {
                "cpu_model": "Synthetic CPU",
                "physical_cores": 2,
                "logical_threads": 4,
                "memory_total_bytes": 1073741824,
                "affinity_pinned": False,
            },
            "operating_system": {"family": "linux", "version": "6.0", "arch": "x86_64"},
            "thread_count": 1,
            "dataset_id": cur_ds_id,
            "dataset_sha256": cur_ds_sha,
            "rows": 10,
            "cols": 5,
            "distribution": "uniform",
            "workload": "entropy_topsis",
            "measurement_scope": "end_to_end",
            "start_mode": "warm",
            "warmup_iterations": 5,
            "repetitions": len(raw_ns),
            "batch_iterations_per_sample": batch_iters,
            "timing_unit": "ns",
            "memory_unit": "bytes",
            "sample_semantics": "raw_timing_ns[i] is elapsed nanoseconds for batch_iterations_per_sample iterations; per_iteration_ns = raw_timing_ns[i] / batch_iterations_per_sample",
            "raw_timing_ns": raw_ns,
            "timeout_limit_ns": 30_000_000_000,
            "elapsed_ns": float(sum(raw_ns)),
            "peak_rss_bytes": None,
            "accuracy_metrics": copy.deepcopy(acc),
            "result_checksum": "0123456789abcdef",
            "checksum_scope": "same_implementation_determinism_only",
            "execution_status": "PASS",
            "validation_status": "PASS",
            "error_type": None,
            "failure_reason": None,
        }
        records.append(rec)
        if dup_second and rkey == "rust_b":
            records.append(copy.deepcopy(rec))
        provenance[eid] = {
            "group": "core_uniform",
            "shape_id": "XS",
            "runner_key": rkey,
            "runner_source_sha256": src_sha,
            "runner_binary_sha256": bin_sha,
            "sample_order": sample_order,
            "per_iter_ns": per_iter_ns,
        }
        elig_entries[f"XS|uniform|entropy_topsis|{rkey}"] = {
            "eligible": True,
            "status": "PASS",
            "dataset_id": cur_ds_id,
            "dataset_sha256": cur_ds_sha,
            "expected_checksum_u64": "0123456789abcdef",
            "runner_source_sha256": src_sha,
            "runner_binary_sha256": bin_sha,
            "accuracy_metrics": copy.deepcopy(acc),
        }

    for cname, runs in ckpts.items():
        rnd_idx = int(cname.split("__r")[1].split(".")[0])
        formal_runner.write_utf8_lf_bytes(
            ckpt_dir / cname,
            json.dumps({"shape_id": "XS", "distribution": "uniform", "workload": "entropy_topsis", "round": rnd_idx, "runs": runs}, indent=2) + "\n",
        )

    formal_runner.write_utf8_lf_bytes(
        td / "formal_records.json",
        json.dumps({"run_phase": "FORMAL", "schema_version": common.RESULTS_SCHEMA_VERSION, "config_sha256": cfg_sha, "record_count": len(records), "records": records}, indent=2) + "\n",
    )
    formal_runner.write_utf8_lf_bytes(td / "sample_provenance.json", json.dumps(provenance, indent=2) + "\n")
    formal_runner.write_utf8_lf_bytes(td / "eligibility_evidence.json", json.dumps({"entries": elig_entries}, indent=2) + "\n")
    if include_overhead:
        formal_runner.write_utf8_lf_bytes(
            td / "overhead_measurements.json",
            json.dumps({"generated_utc": "2026-12-26T00:00:00Z", "runtime_init": {"samples_ns": {}}, "dataset_load": {}}, indent=2) + "\n",
        )
    if include_memory:
        formal_runner.write_utf8_lf_bytes(
            td / "memory_measurements.json",
            json.dumps({"generated_utc": "2026-12-26T00:00:00Z", "repeats": 2, "entries": {}}, indent=2) + "\n",
        )
    return td


class AnalysisAndConfigHashTests(unittest.TestCase):
    def test_known_statistics_quantiles_mad_cv(self) -> None:
        xs = [10.0, 20.0, 30.0, 40.0, 50.0]
        st = stats_mod.describe_series(xs)
        self.assertEqual(st["count"], 5)
        self.assertAlmostEqual(st["mean"], 30.0)
        self.assertAlmostEqual(st["median"], 30.0)
        self.assertAlmostEqual(st["min"], 10.0)
        self.assertAlmostEqual(st["max"], 50.0)
        self.assertAlmostEqual(st["sample_stdev"], statistics.stdev(xs))
        self.assertAlmostEqual(st["cv"], statistics.stdev(xs) / 30.0)
        qs = statistics.quantiles(xs, n=4, method="inclusive")
        self.assertAlmostEqual(st["q1"], qs[0])
        self.assertAlmostEqual(st["q3"], qs[2])
        self.assertAlmostEqual(st["iqr"], qs[2] - qs[0])
        self.assertAlmostEqual(st["mad"], 10.0)
        self.assertAlmostEqual(st["relative_mad"], 10.0 / 30.0)

    def test_single_sample_and_zero_denominators(self) -> None:
        one = stats_mod.describe_series([42.0])
        self.assertEqual(one["count"], 1)
        self.assertIsNone(one["sample_stdev"])
        self.assertIsNone(one["cv"])
        self.assertAlmostEqual(one["mad"], 0.0)

        zeros = stats_mod.describe_series([0.0, 0.0, 0.0])
        self.assertIsNone(zeros["cv"])
        self.assertIsNone(zeros["relative_mad"])

        pa_zero = stats_mod.paired_round_analysis({0: 10.0, 1: 12.0}, {0: 0.0, 1: 10.0})
        self.assertEqual(pa_zero["ratio_status"], "undefined_non_positive_input")
        self.assertIsNone(pa_zero["exploratory_ci"])

    def test_non_finite_and_bool_rejected(self) -> None:
        for bad in ([1.0, math.nan], [1.0, math.inf], [1.0, -math.inf], [True, 2.0], []):
            with self.assertRaises(ValueError):
                stats_mod.describe_series(bad)
        with self.assertRaises(ValueError):
            stats_mod.paired_round_analysis({0: math.nan}, {0: 1.0})

    def test_two_round_no_ci_and_small_sample_exploratory_limit(self) -> None:
        pa1 = stats_mod.paired_round_analysis({0: 100.0}, {0: 50.0})
        self.assertEqual(pa1["inference_status"], "descriptive_only_single_round")
        self.assertIsNone(pa1["exploratory_ci"])

        pa2 = stats_mod.paired_round_analysis({0: 100.0, 1: 110.0}, {0: 50.0, 1: 55.0})
        self.assertEqual(pa2["inference_status"], "insufficient_replication_descriptive_only")
        self.assertIsNone(pa2["exploratory_ci"])
        self.assertAlmostEqual(pa2["median_ratio"], 2.0)
        self.assertEqual(pa2["direction_consistency"], "denominator_consistently_lower")

        pa4 = stats_mod.paired_round_analysis(
            {0: 100.0, 1: 105.0, 2: 98.0, 3: 102.0},
            {0: 50.0, 1: 51.0, 2: 49.0, 3: 52.0},
            seed=99,
            n_boot=500,
        )
        self.assertEqual(pa4["inference_status"], "exploratory_small_sample_round_bootstrap")
        self.assertIsNotNone(pa4["exploratory_ci"])
        self.assertTrue(pa4["exploratory_ci"]["is_exploratory"])

        pa6 = stats_mod.paired_round_analysis(
            {i: 100.0 + i for i in range(6)},
            {i: 50.0 + i for i in range(6)},
            seed=99,
            n_boot=500,
        )
        self.assertEqual(pa6["inference_status"], "paired_round_bootstrap")
        self.assertFalse(pa6["exploratory_ci"]["is_exploratory"])

    def test_bootstrap_determinism(self) -> None:
        num = {0: 10.0, 1: 12.0, 2: 11.0, 3: 13.0, 4: 9.5}
        den = {0: 5.0, 1: 5.5, 2: 5.2, 3: 5.8, 4: 5.1}
        a = stats_mod.paired_round_analysis(num, den, seed=42, salt="k", n_boot=600)
        b = stats_mod.paired_round_analysis(num, den, seed=42, salt="k", n_boot=600)
        c = stats_mod.paired_round_analysis(num, den, seed=43, salt="k", n_boot=600)
        self.assertEqual(a["exploratory_ci"], b["exploratory_ci"])
        self.assertNotEqual(a["exploratory_ci"]["lower"], c["exploratory_ci"]["lower"])

    def test_wrong_and_missing_pairing_rejected(self) -> None:
        with self.assertRaises(ValueError):
            stats_mod.paired_round_analysis({0: 10.0, 1: 11.0}, {0: 5.0, 2: 6.0})
        with self.assertRaises(ValueError):
            stats_mod.paired_round_analysis({}, {})

    def test_config_hash_lf_crlf_tamper_and_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            cfg_p = p / "experiment_config.json"
            sha_p = p / "experiment_config.sha256"
            text = '{\n  "a": 1,\n  "b": 2\n}\n'
            raw_lf = formal_runner.write_utf8_lf_bytes(cfg_p, text)
            digest = hashlib.sha256(raw_lf).hexdigest()
            formal_runner.write_utf8_lf_bytes(sha_p, f"{digest}  experiment_config.json\n")

            ok = formal_runner.verify_config_hash(cfg_p, sha_p)
            self.assertEqual(ok["status"], "ok")
            self.assertEqual(ok["raw_file_sha256"], ok["canonical_lf_sha256"])

            cfg_p.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
            with self.assertRaises(ValueError):
                formal_runner.verify_config_hash(cfg_p, sha_p, allow_legacy_crlf=False)
            leg = formal_runner.verify_config_hash(cfg_p, sha_p, allow_legacy_crlf=True)
            self.assertEqual(leg["status"], "legacy_crlf_match")
            self.assertNotEqual(leg["raw_file_sha256"], leg["canonical_lf_sha256"])

            cfg_p.write_bytes(text.replace("2", "3").replace("\n", "\r\n").encode("utf-8"))
            with self.assertRaises(ValueError):
                formal_runner.verify_config_hash(cfg_p, sha_p, allow_legacy_crlf=True)

            sha_p.unlink()
            with self.assertRaises(ValueError):
                formal_runner.verify_config_hash(cfg_p, sha_p, allow_legacy_crlf=True)

    def test_audit_detects_duplicates_missing_files_and_bad_pair(self) -> None:
        with tempfile.TemporaryDirectory() as td1, tempfile.TemporaryDirectory() as td2, tempfile.TemporaryDirectory() as td3:
            d_dup = _make_synthetic_formal_dir(
                Path(td1),
                rounds_map={"bloodmodel_b": [[100, 102], [101, 103]], "rust_b": [[90, 91], [92, 93]]},
                dup_second=True,
            )
            a_dup = audit_mod.audit_experiment_dir(d_dup)
            self.assertEqual(a_dup["audit_status"], "FAIL")
            self.assertEqual(a_dup["counts"]["duplicate_experiment_ids"], 1)

            d_miss = _make_synthetic_formal_dir(
                Path(td2),
                rounds_map={"bloodmodel_b": [[100, 102]]},
            )
            (d_miss / "sample_provenance.json").unlink()
            a_miss = audit_mod.audit_experiment_dir(d_miss)
            self.assertEqual(a_miss["audit_status"], "FAIL")

            d_badpair = _make_synthetic_formal_dir(
                Path(td3),
                rounds_map={"bloodmodel_b": [[100, 102], [101, 103]], "rust_b": [[90, 91], [92, 93]]},
                mismatch_dataset_pair=True,
            )
            out_bp = Path(td3) / "out"
            summary_bp = run_analysis.run_full_analysis(d_badpair, out_bp, n_boot=200)
            self.assertEqual(summary_bp["paired_comparisons"], 0)
            pc = json.loads((out_bp / "paired_comparisons.json").read_text(encoding="utf-8"))
            self.assertEqual(pc["skipped_pair_count"], 7)
            reasons = {p["comparison"]: p["reason"] for p in pc["skipped_pairs"]}
            self.assertEqual(reasons["blood_b_vs_rust_b_same_track"], "dataset_or_boundary_mismatch")
            self.assertEqual(sum(1 for r in reasons.values() if r == "missing_comparable_record"), 6)

    def test_full_pipeline_unequal_rounds_readonly_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as td_in, tempfile.TemporaryDirectory() as td_out:
            in_dir = _make_synthetic_formal_dir(
                Path(td_in),
                rounds_map={
                    "bloodmodel_b": [[100, 102, 104], [101, 103]],
                    "rust_b": [[80, 82, 84], [81, 83]],
                },
                crlf_config=True,
            )
            pre = audit_mod.snapshot_raw_file_hashes(in_dir, run_analysis.RAW_PROTECTED_FILES)
            with self.assertRaises(RuntimeError):
                run_analysis.run_full_analysis(in_dir, Path(td_out), allow_legacy_crlf_config=False, n_boot=200)

            res = run_analysis.run_full_analysis(in_dir, Path(td_out), allow_legacy_crlf_config=True, n_boot=200)
            post = audit_mod.snapshot_raw_file_hashes(in_dir, run_analysis.RAW_PROTECTED_FILES)
            self.assertEqual(pre, post)
            self.assertTrue(res["raw_files_read_only_verified"])
            self.assertEqual(res["paired_comparisons"], 1)

            audit_out = json.loads((Path(td_out) / "integrity_audit.json").read_text(encoding="utf-8"))
            self.assertEqual(audit_out["audit_status"], "PASS")
            self.assertIn("unequal:(3, 2)", audit_out["round_structure_histogram"])

            pa_out = json.loads((Path(td_out) / "paired_comparisons.json").read_text(encoding="utf-8"))
            self.assertEqual(pa_out["comparisons"][0]["inference_status"], "insufficient_replication_descriptive_only")
            self.assertIsNone(pa_out["comparisons"][0]["exploratory_ci"])

            win_users_prefix = "C:\\" + "Users\\"
            local_drive_marker = "D:\\" + "BloodModel"
            token_prefix = "gh" + "p_"
            for jf in Path(td_out).glob("*.json"):
                txt = jf.read_text(encoding="utf-8")
                self.assertNotIn(win_users_prefix, txt)
                self.assertNotIn(local_drive_marker, txt)
                self.assertNotIn(token_prefix, txt)


if __name__ == "__main__":
    unittest.main()
