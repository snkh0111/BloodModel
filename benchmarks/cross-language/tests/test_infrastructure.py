"""Automated tests for BloodModel cross-language benchmark infrastructure (M8C.1 + M8C.1R)."""
from __future__ import annotations

import builtins
import copy
import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = BENCH_ROOT.parent.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "datasets"))

import common  # noqa: E402
import generate  # noqa: E402
import validate_dataset  # noqa: E402

_env_spec = importlib.util.spec_from_file_location("bm_env_inspect", BENCH_ROOT / "environment" / "inspect_env.py")
assert _env_spec is not None and _env_spec.loader is not None
env_inspect = importlib.util.module_from_spec(_env_spec)
_env_spec.loader.exec_module(env_inspect)


def _load_synthetic() -> dict:
    return common.load_json_strict(common.FIXTURES_DIR / "synthetic_result.fixture.json")


def _make_valid_real_record(**overrides) -> dict:
    rec = _load_synthetic()
    rec.update(
        {
            "is_synthetic_fixture": False,
            "run_phase": "FORMAL",
            "experiment_id": "test-valid-real-001",
            "git_commit_sha": "a" * 40,
            "track": "track_a_math_equiv",
            "implementation": "bloodmodel",
            "language": "blood",
            "compiler_version": "0.0.23",
            "runtime_version": "native",
            "dataset_sha256": "b" * 64,
            "repetitions": 2,
            "raw_timing_ns": [12345, 12350],
            "result_checksum": "0123456789abcdef",
            "execution_status": "PASS",
            "validation_status": "PASS",
            "accuracy_metrics": {
                "verification_scope": "full_decimal",
                "reference_method": "python_decimal",
                "reference_precision": 80,
                "max_abs_error": 1e-15,
                "max_rel_error": 1e-14,
                "max_ulp_distance": 2,
                "tolerance_violation_count": 0,
                "max_tolerance_ratio": 1e-4,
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
            },
        }
    )
    rec.update(overrides)
    return rec


class BenchmarkInfrastructureTests(unittest.TestCase):
    # ---- Original 11 M8C.1 tests (preserved) ----

    def test_committed_fixtures_and_manifest_valid(self) -> None:
        validate_dataset.validate_all_fixtures()

    def test_determinism_same_seed_byte_identical(self) -> None:
        with tempfile.TemporaryDirectory() as t1, tempfile.TemporaryDirectory() as t2:
            a = generate.generate_dataset("S", "uniform", Path(t1))
            b = generate.generate_dataset("S", "uniform", Path(t2))
            self.assertEqual(a["seed"], b["seed"])
            self.assertEqual(a["file_sha256"], b["file_sha256"])
            self.assertEqual(a["values_sha256"], b["values_sha256"])
            self.assertEqual(
                (Path(t1) / a["file"]).read_bytes(),
                (Path(t2) / b["file"]).read_bytes(),
            )

    def test_bmds_header_endianness_alignment_and_row_major(self) -> None:
        rows, cols = 2, 3
        values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
        weights = [0.2, 0.3, 0.5]
        directions = [0, 1, 0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tiny.bmb"
            common.write_bmds(path, rows, cols, values, weights, directions)
            raw = path.read_bytes()
            self.assertEqual(raw[:8], b"BMDS0001")
            version, flags, r, c, wl, dl = struct.unpack_from("<IIQQQQ", raw, 8)
            self.assertEqual((version, flags, r, c, wl, dl), (1, 1, rows, cols, cols, cols))
            self.assertEqual(len(raw), 48 + (rows * cols + cols) * 8 + cols)
            elem_1_2 = struct.unpack_from("<d", raw, 48 + (1 * cols + 2) * 8)[0]
            self.assertEqual(elem_1_2, 6.0)
            w_off = 48 + rows * cols * 8
            self.assertEqual(w_off % 8, 0)
            self.assertEqual(list(struct.unpack_from("<3d", raw, w_off)), weights)
            self.assertEqual(list(raw[w_off + cols * 8 :]), directions)

    def test_all_ten_distributions_generate_valid_datasets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            for dist in common.VALID_DISTRIBUTIONS:
                entry = generate.generate_dataset("XS", dist, tmp_dir)
                parsed = common.read_bmds(tmp_dir / entry["file"], require_valid_dataset=True)
                self.assertEqual(parsed["rows"], 10)
                self.assertEqual(parsed["cols"], 5)
                self.assertEqual(parsed["file_sha256"], entry["file_sha256"])
                self.assertTrue(all(math.isfinite(x) for x in parsed["values"]))

    def test_partial_constant_cols_and_repeated_rows_properties(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            e_const = generate.generate_dataset("S", "partial_constant_cols", tmp_dir)
            p_const = common.read_bmds(tmp_dir / e_const["file"])
            col2 = [p_const["values"][i * 10 + 2] for i in range(100)]
            self.assertEqual(set(col2), {42.0})
            col0 = [p_const["values"][i * 10 + 0] for i in range(100)]
            self.assertGreater(len(set(col0)), 1)

            e_rep = generate.generate_dataset("S", "repeated_rows", tmp_dir)
            p_rep = common.read_bmds(tmp_dir / e_rep["file"])
            rows = [tuple(p_rep["values"][i * 10 : (i + 1) * 10]) for i in range(100)]
            self.assertEqual(len(set(rows)), 8)

    def test_corrupted_file_and_invalid_configs_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            entry = generate.generate_dataset("XS", "uniform", tmp_dir)
            path = tmp_dir / entry["file"]
            raw = bytearray(path.read_bytes())

            bad_magic = tmp_dir / "bad_magic.bmb"
            bad_magic.write_bytes(b"NOPE0001" + raw[8:])
            with self.assertRaises(ValueError):
                common.read_bmds(bad_magic)

            trunc = tmp_dir / "trunc.bmb"
            trunc.write_bytes(raw[:-3])
            with self.assertRaises(ValueError):
                common.read_bmds(trunc)

            flipped = tmp_dir / "flipped.bmb"
            data = bytearray(raw)
            data[48] ^= 0x01
            flipped.write_bytes(data)
            self.assertNotEqual(common.sha256_file(flipped), entry["file_sha256"])

            bad_dir = tmp_dir / "bad_dir.bmb"
            data = bytearray(raw)
            data[-1] = 2
            bad_dir.write_bytes(data)
            with self.assertRaises(ValueError):
                common.read_bmds(bad_dir)

            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_len.bmb", 2, 2, [1.0, 2.0], [1.0, 1.0], [0, 1])
            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_w.bmb", 2, 2, [1.0, 2.0, 3.0, 4.0], [1.0], [0, 1])
            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_d.bmb", 2, 2, [1.0, 2.0, 3.0, 4.0], [1.0, 1.0], [0])

            manifest = json.loads(common.MANIFEST_PATH.read_text(encoding="utf-8"))
            for inv in manifest["invalid_boundary_fixtures"]:
                inv_path = common.FIXTURES_DIR / inv["file"]
                if inv["expected_error"] == "NoVariation":
                    parsed = common.read_bmds(inv_path, require_valid_dataset=True)
                    cols = [
                        {parsed["values"][i * parsed["cols"] + j] for i in range(parsed["rows"])}
                        for j in range(parsed["cols"])
                    ]
                    self.assertTrue(all(len(c) == 1 for c in cols))
                else:
                    with self.assertRaises(ValueError, msg=inv["dataset_id"]):
                        common.read_bmds(inv_path, require_valid_dataset=True)

    def test_medium_shape_generation_and_roundtrip_without_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            entry = generate.generate_dataset("M", "uniform", Path(tmp))
            parsed = common.read_bmds(Path(tmp) / entry["file"])
            self.assertEqual((parsed["rows"], parsed["cols"]), (1000, 20))
            self.assertEqual(parsed["file_sha256"], entry["file_sha256"])

    def test_results_schema_accepts_synthetic_and_rejects_bad_record(self) -> None:
        synth = _load_synthetic()
        self.assertTrue(synth["is_synthetic_fixture"])
        self.assertFalse(common.is_eligible_for_ranking(synth))
        common.validate_result_record(synth)

        bad = copy.deepcopy(synth)
        bad["raw_timing_ns"] = []
        with self.assertRaises(Exception):
            common.validate_result_record(bad)

        bad2 = copy.deepcopy(synth)
        bad2["extra_untracked_field"] = 123
        with self.assertRaises(Exception):
            common.validate_result_record(bad2)

    def test_environment_inspector_privacy_scrubbing(self) -> None:
        env = env_inspect.collect_environment()
        text = json.dumps(env)
        for forbidden_key in ("username", "hostname", "home", "ip", "mac", "serial", "uuid", "ssh"):
            self.assertNotIn(f'"{forbidden_key}"', text.lower())
        self.assertIn("hardware", env)
        self.assertIn("operating_system", env)
        self.assertIn("toolchains", env)
        self.assertIsNotNone(env["toolchains"]["python"])

    def test_gitignore_blocks_generated_and_raw_outputs(self) -> None:
        for rel in (
            "benchmarks/cross-language/datasets/generated/xxl_1000000x10_uniform.bmb",
            "benchmarks/cross-language/results/raw/run.json",
            "benchmarks/cross-language/environment/host.local.json",
        ):
            proc = subprocess.run(["git", "check-ignore", "-q", rel], cwd=REPO_ROOT, check=False)
            self.assertEqual(proc.returncode, 0, f"Expected git to ignore {rel}")

    def test_existing_validation_baseline_intact(self) -> None:
        ref = json.loads(
            subprocess.check_output([sys.executable, str(REPO_ROOT / "validation" / "reference.py")], text=True)
        )
        expected = json.loads((REPO_ROOT / "validation" / "expected.json").read_text(encoding="utf-8"))
        self.assertEqual(ref, expected)

    # ---- M8C.1R regression tests ----

    def test_reproduced_negative_timing_and_empty_accuracy_rejected(self) -> None:
        bad = _load_synthetic()
        bad["raw_timing_ns"] = [-1]
        bad["accuracy_metrics"] = {}
        with self.assertRaises(Exception):
            common.validate_result_record(bad)

    def test_missing_jsonschema_dependency_fails_closed(self) -> None:
        real_import = builtins.__import__

        def block_jsonschema(name, *args, **kwargs):
            if name == "jsonschema" or name.startswith("jsonschema."):
                raise ImportError("simulated missing jsonschema")
            return real_import(name, *args, **kwargs)

        builtins.__import__ = block_jsonschema
        try:
            with self.assertRaises(common.MissingValidationDependencyError):
                common.validate_result_record(_load_synthetic())
        finally:
            builtins.__import__ = real_import

    def test_schema_rejects_missing_required_and_bad_types_including_bool(self) -> None:
        rec = _make_valid_real_record()
        common.validate_result_record(rec)
        self.assertTrue(common.is_eligible_for_ranking(rec))

        missing = copy.deepcopy(rec)
        del missing["dataset_sha256"]
        with self.assertRaises(Exception):
            common.validate_result_record(missing)

        bool_as_int = copy.deepcopy(rec)
        bool_as_int["thread_count"] = True
        with self.assertRaises(Exception):
            common.validate_result_record(bool_as_int)

        bool_as_num = copy.deepcopy(rec)
        bool_as_num["raw_timing_ns"] = [True, False]
        with self.assertRaises(Exception):
            common.validate_result_record(bool_as_num)

        bad_nested = copy.deepcopy(rec)
        bad_nested["hardware_profile"]["unexpected"] = "x"
        with self.assertRaises(Exception):
            common.validate_result_record(bad_nested)

        bad_cov_obj = copy.deepcopy(rec)
        bad_cov_obj["accuracy_metrics"]["coverage"]["unknown"] = 1
        with self.assertRaises(Exception):
            common.validate_result_record(bad_cov_obj)

    def test_non_finite_json_and_in_memory_floats_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for token in ("NaN", "Infinity", "-Infinity"):
                p = Path(tmp) / f"bad_{token}.json"
                raw = (common.FIXTURES_DIR / "synthetic_result.fixture.json").read_text(encoding="utf-8")
                p.write_text(raw.replace('"raw_timing_ns": [0]', f'"raw_timing_ns": [{token}]'), encoding="utf-8")
                with self.assertRaises(ValueError):
                    common.load_and_validate_result_file(p)

        for val in (math.nan, math.inf, -math.inf):
            bad = _make_valid_real_record(raw_timing_ns=[val, 1.0])
            with self.assertRaises(ValueError):
                common.validate_result_record(bad)

    def test_invalid_hashes_and_sample_count_mismatch_rejected(self) -> None:
        bad_sha = _make_valid_real_record(dataset_sha256="XYZ" + "0" * 61)
        with self.assertRaises(Exception):
            common.validate_result_record(bad_sha)

        bad_fnv = _make_valid_real_record(result_checksum="1234")
        with self.assertRaises(Exception):
            common.validate_result_record(bad_fnv)

        mismatch = _make_valid_real_record(repetitions=3, raw_timing_ns=[10.0, 11.0])
        with self.assertRaises(ValueError):
            common.validate_result_record(mismatch)

    def test_stratified_coverage_validation(self) -> None:
        valid_spot = _make_valid_real_record()
        valid_spot["accuracy_metrics"]["verification_scope"] = "stratified_spot_check"
        valid_spot["accuracy_metrics"]["coverage"] = {
            "target": "alternative_rows",
            "checked_count": 3,
            "total_count": 10,
            "checked_indices": [],
            "checked_rows": [0, 4, 9],
            "checked_columns": [],
            "by_object": None,
        }
        common.validate_result_record(valid_spot)

        oob = copy.deepcopy(valid_spot)
        oob["accuracy_metrics"]["coverage"]["checked_rows"] = [0, 4, 10]
        with self.assertRaises(ValueError):
            common.validate_result_record(oob)

        dup = copy.deepcopy(valid_spot)
        dup["accuracy_metrics"]["coverage"]["checked_rows"] = [0, 4, 4]
        with self.assertRaises(Exception):
            common.validate_result_record(dup)

        bad_cnt = copy.deepcopy(valid_spot)
        bad_cnt["accuracy_metrics"]["coverage"]["checked_count"] = 2
        with self.assertRaises(ValueError):
            common.validate_result_record(bad_cnt)

        empty_spot = copy.deepcopy(valid_spot)
        empty_spot["accuracy_metrics"]["coverage"]["checked_rows"] = []
        with self.assertRaises(ValueError):
            common.validate_result_record(empty_spot)

        gt_total = copy.deepcopy(valid_spot)
        gt_total["accuracy_metrics"]["coverage"]["checked_count"] = 11
        with self.assertRaises(ValueError):
            common.validate_result_record(gt_total)

    def test_timeout_skipped_and_validation_failure_states(self) -> None:
        valid_timeout = _make_valid_real_record(
            execution_status="TIMEOUT",
            validation_status="NOT_APPLICABLE",
            repetitions=0,
            raw_timing_ns=None,
            result_checksum=None,
            accuracy_metrics=None,
            timeout_limit_ns=30_000_000_000,
            elapsed_ns=30_050_000_000,
            error_type="TimeoutError",
            failure_reason="Exceeded 30s single-execution timeout.",
        )
        common.validate_result_record(valid_timeout)
        self.assertFalse(common.is_eligible_for_ranking(valid_timeout))

        bad_timeout = copy.deepcopy(valid_timeout)
        bad_timeout["raw_timing_ns"] = [100.0]
        with self.assertRaises(Exception):
            common.validate_result_record(bad_timeout)

        bad_timeout2 = copy.deepcopy(valid_timeout)
        bad_timeout2["elapsed_ns"] = None
        with self.assertRaises(Exception):
            common.validate_result_record(bad_timeout2)

        valid_skipped = _make_valid_real_record(
            execution_status="SKIPPED",
            validation_status="SKIPPED",
            repetitions=0,
            raw_timing_ns=None,
            result_checksum=None,
            accuracy_metrics=None,
            error_type="PolicySkip",
            failure_reason="Host memory below threshold for 10M-element matrix.",
        )
        common.validate_result_record(valid_skipped)
        self.assertFalse(common.is_eligible_for_ranking(valid_skipped))

        val_fail = _make_valid_real_record(
            execution_status="FAIL",
            validation_status="FAIL",
            error_type="ValidationError",
            failure_reason="Rank mismatch on tie boundary.",
        )
        common.validate_result_record(val_fail)
        self.assertFalse(common.is_eligible_for_ranking(val_fail))

        illegal_pass = _make_valid_real_record(execution_status="PASS", validation_status="FAIL")
        with self.assertRaises(Exception):
            common.validate_result_record(illegal_pass)

    def test_synthetic_misuse_rejected(self) -> None:
        bad_track = _make_valid_real_record(track="synthetic_only")
        with self.assertRaises(Exception):
            common.validate_result_record(bad_track)

        bad_scope = _make_valid_real_record()
        bad_scope["accuracy_metrics"]["verification_scope"] = "synthetic_only"
        with self.assertRaises(ValueError):
            common.validate_result_record(bad_scope)

        bad_status = _make_valid_real_record(execution_status="SYNTHETIC")
        with self.assertRaises(Exception):
            common.validate_result_record(bad_status)

    def test_workload_and_measurement_scope_applicability(self) -> None:
        norm_ok = _make_valid_real_record(workload="normalize")
        norm_ok["accuracy_metrics"]["weight_sum_abs_error"] = None
        norm_ok["accuracy_metrics"]["rank_exact_match"] = None
        common.validate_result_record(norm_ok)

        norm_bad_rank = copy.deepcopy(norm_ok)
        norm_bad_rank["accuracy_metrics"]["rank_exact_match"] = True
        with self.assertRaises(ValueError):
            common.validate_result_record(norm_bad_rank)

        ew_bad_rank = _make_valid_real_record(workload="entropy_weights")
        ew_bad_rank["accuracy_metrics"]["rank_exact_match"] = True
        with self.assertRaises(ValueError):
            common.validate_result_record(ew_bad_rank)

        compile_ok = _make_valid_real_record(
            run_phase="FORMAL",
            measurement_scope="compile",
            workload=None,
            dataset_id=None,
            dataset_sha256=None,
            rows=None,
            cols=None,
            distribution=None,
            accuracy_metrics=None,
            result_checksum=None,
            validation_status="NOT_APPLICABLE",
        )
        common.validate_result_record(compile_ok)
        self.assertFalse(common.is_eligible_for_ranking(compile_ok))

        compile_bad = copy.deepcopy(compile_ok)
        compile_bad["validation_status"] = "PASS"
        with self.assertRaises(ValueError):
            common.validate_result_record(compile_bad)

    # ---- M8C.2 semantic gate & BMOUT001 regression tests ----

    def test_audit_semantic_gate_rejects_self_declared_pass_violations(self) -> None:
        base = _make_valid_real_record()
        self.assertTrue(common.is_eligible_for_ranking(base))

        bad_nonfinite = copy.deepcopy(base)
        bad_nonfinite["accuracy_metrics"]["non_finite_count"] = 1
        self.assertFalse(common.is_eligible_for_ranking(bad_nonfinite))

        bad_const = copy.deepcopy(base)
        bad_const["accuracy_metrics"]["constant_column_match"] = False
        self.assertFalse(common.is_eligible_for_ranking(bad_const))

        bad_wsum = copy.deepcopy(base)
        bad_wsum["accuracy_metrics"]["weight_sum_abs_error"] = 1.0
        self.assertFalse(common.is_eligible_for_ranking(bad_wsum))

        bad_tol_viol = copy.deepcopy(base)
        bad_tol_viol["accuracy_metrics"]["max_abs_error"] = 1.0
        bad_tol_viol["accuracy_metrics"]["tolerance_violation_count"] = 1
        bad_tol_viol["accuracy_metrics"]["max_tolerance_ratio"] = 5.0
        self.assertFalse(common.is_eligible_for_ranking(bad_tol_viol))

        bad_ratio_only = copy.deepcopy(base)
        bad_ratio_only["accuracy_metrics"]["max_tolerance_ratio"] = 1.0001
        self.assertFalse(common.is_eligible_for_ranking(bad_ratio_only))

        bad_missing_tol = copy.deepcopy(base)
        bad_missing_tol["accuracy_metrics"]["tolerance_violation_count"] = None
        self.assertFalse(common.is_eligible_for_ranking(bad_missing_tol))

        bad_full_zero = copy.deepcopy(base)
        bad_full_zero["accuracy_metrics"]["coverage"]["checked_count"] = 0
        self.assertFalse(common.is_eligible_for_ranking(bad_full_zero))

        bad_by_obj = copy.deepcopy(base)
        bad_by_obj["accuracy_metrics"]["coverage"]["by_object"]["weights"]["checked_count"] = 4
        self.assertFalse(common.is_eligible_for_ranking(bad_by_obj))

    def test_bmout_roundtrip_and_corruption_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "out.bmout"
            checksum = common.write_bmout(
                p,
                2,
                2,
                0xFF,
                normalized_values=[0.0, 1.0, 1.0, 0.0],
                constant_mask=[False, False],
                entropy=[0.5, 0.5],
                weights=[0.5, 0.5],
                d_plus=[0.5, 0.5],
                d_minus=[0.5, 0.5],
                scores=[0.5, 0.5],
                ranks=[1, 1],
            )
            parsed = common.read_bmout(p)
            self.assertEqual(parsed["checksum_u64"], checksum)
            self.assertEqual(parsed["ranks"], [1, 1])
            self.assertEqual(parsed["constant_mask"], [False, False])

            raw = bytearray(p.read_bytes())
            raw[56] ^= 0x01
            p.write_bytes(raw)
            with self.assertRaises(ValueError):
                common.read_bmout(p)

    # ---- M8C.2R regression tests (entropy_weights gate, double-count, negative suite) ----

    def test_m8c2r_entropy_weights_constant_col_contract_and_negative_cases(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "verification"))
        import reference_decimal as ref_dec
        import verify_parity as vp

        inp = common.FIXTURES_DIR / "xs_10x5_partial_constant_cols.bmb"
        info = common.read_bmds(inp)
        rows, cols = info["rows"], info["cols"]
        ref_ew = ref_dec.evaluate_decimal(rows, cols, info["values"], info["directions"], info["weights"], "entropy_weights")
        # Column 2 is constant in partial_constant_cols fixture
        self.assertTrue(ref_ew["constant_mask"][2])

        good_out = {"entropy": list(ref_ew["entropy"]), "weights": list(ref_ew["weights"])}
        r_good = vp.compare_outputs("entropy_weights", good_out, ref_ew, ref_constant_mask=ref_ew["constant_mask"], rows=rows, cols=cols)
        self.assertTrue(r_good["passed"])
        self.assertIs(r_good["constant_column_match"], True)
        self.assertEqual(r_good["count"], 2 * cols)
        acc_good = vp.build_accuracy_metrics("entropy_weights", rows, cols, r_good)
        rec_good = vp.build_validation_record("python_pure", "b", "entropy_weights", inp.stem, info["file_sha256"], rows, cols, "partial_constant_cols", "0" * 16, acc_good, r_good["passed"])
        self.assertTrue(common.is_numerically_eligible(rec_good))
        self.assertFalse(common.is_eligible_for_ranking(rec_good))  # untimed validation scope

        # Missing ref_constant_mask must NOT hardcode True -> rejected by gate
        r_nomask = vp.compare_outputs("entropy_weights", good_out, {"entropy": ref_ew["entropy"], "weights": ref_ew["weights"]})
        self.assertIsNone(r_nomask["constant_column_match"])
        self.assertFalse(r_nomask["passed"])

        # Corrupted constant-column entropy (must be exactly 1.0)
        bad_ent = copy.deepcopy(good_out)
        bad_ent["entropy"][2] = 0.999999
        r_ent = vp.compare_outputs("entropy_weights", bad_ent, ref_ew, ref_constant_mask=ref_ew["constant_mask"], rows=rows, cols=cols)
        self.assertIs(r_ent["constant_column_match"], False)
        self.assertFalse(r_ent["passed"])

        # Corrupted constant-column weight (must be exactly 0.0)
        bad_w = copy.deepcopy(good_out)
        bad_w["weights"][2] = 1e-6
        r_w = vp.compare_outputs("entropy_weights", bad_w, ref_ew, ref_constant_mask=ref_ew["constant_mask"], rows=rows, cols=cols)
        self.assertIs(r_w["constant_column_match"], False)
        self.assertFalse(r_w["passed"])

    def test_m8c2r_no_weights_double_count_and_single_corruption_suite(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "verification"))
        import reference_decimal as ref_dec
        import verify_parity as vp

        inp = common.FIXTURES_DIR / "xs_10x5_uniform.bmb"
        info = common.read_bmds(inp)
        rows, cols = info["rows"], info["cols"]
        ref_et = ref_dec.evaluate_decimal(rows, cols, info["values"], info["directions"], info["weights"], "entropy_topsis")
        expected_cnt = rows * cols + 2 * cols + 3 * rows
        self.assertEqual(vp.expected_float_count("entropy_topsis", rows, cols), expected_cnt)

        clean = copy.deepcopy(ref_et)
        r_clean = vp.compare_outputs("entropy_topsis", clean, ref_et, rows=rows, cols=cols)
        self.assertTrue(r_clean["passed"])
        self.assertEqual(r_clean["count"], expected_cnt)

        # Single corrupted weight MUST be counted STRICTLY ONCE (regression for M8C.2 double-count bug)
        bad_w = copy.deepcopy(ref_et)
        bad_w["weights"][1] += 1e-6
        r_bw = vp.compare_outputs("entropy_topsis", bad_w, ref_et, rows=rows, cols=cols)
        self.assertFalse(r_bw["passed"])
        self.assertEqual(r_bw["count"], expected_cnt)
        self.assertEqual(r_bw["tolerance_violation_count"], 1)
        self.assertEqual(r_bw["per_array"]["weights"]["tolerance_violation_count"], 1)

        # Single corruptions: entropy, d_plus, d_minus, scores, ranks, non-finite, missing field, wrong length
        for field, mut in (
            ("entropy", lambda d: d["entropy"].__setitem__(0, d["entropy"][0] + 1e-6)),
            ("d_plus", lambda d: d["d_plus"].__setitem__(0, d["d_plus"][0] + 1e-6)),
            ("d_minus", lambda d: d["d_minus"].__setitem__(0, d["d_minus"][0] + 1e-6)),
            ("scores", lambda d: d["scores"].__setitem__(0, d["scores"][0] + 1e-6)),
            ("scores_nan", lambda d: d["scores"].__setitem__(0, math.nan)),
            ("ranks", lambda d: d["ranks"].__setitem__(0, d["ranks"][0] + 1)),
            ("const_mask", lambda d: d["constant_mask"].__setitem__(0, True)),
            ("len_mismatch", lambda d: d["weights"].pop()),
            ("missing_field", lambda d: d.pop("scores")),
        ):
            bad = copy.deepcopy(ref_et)
            mut(bad)
            r = vp.compare_outputs("entropy_topsis", bad, ref_et)
            self.assertFalse(r["passed"], f"Expected rejection for corruption={field}")

    def test_m8c2r_integration_24_real_runners(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "verification"))
        import verify_parity as vp

        blood_exe = BENCH_ROOT / "impl" / "blood" / "target" / ("bm_blood.exe" if sys.platform == "win32" else "bm_blood")
        rust_exe = BENCH_ROOT / "impl" / "rust" / "target" / "release" / ("bm_rust.exe" if sys.platform == "win32" else "bm_rust")
        if not (blood_exe.exists() and rust_exe.exists()):
            self.skipTest("Compiled bm_blood/bm_rust runners not present yet")
        res = vp.run_integration_24("xs_10x5_uniform.bmb", "uniform")
        self.assertEqual(len(res), 24)
        for row in res:
            self.assertTrue(row["schema_valid"], row)
            self.assertTrue(row["numerically_eligible"], row)
            self.assertFalse(row["untimed_ranking_eligible"], row)
            self.assertEqual(row["float_count"], row["expected_float_count"], row)

    # ---- M8C.3A regression tests (_check_properties, PILOT isolation, scope alignment) ----

    def test_m8c3a_check_properties_rejects_audit_counterexample_and_more(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "verification"))
        import verify_large as vl

        # Exact audit counterexample: d_plus has NaN + reversed ranks
        audit_bad = {
            "normalized_values": [0.0, 1.0],
            "constant_mask": [False],
            "entropy": [0.0],
            "weights": [1.0],
            "d_plus": [math.nan, 0.0],
            "d_minus": [0.0, 1.0],
            "scores": [0.0, 1.0],
            "ranks": [1, 2],
        }
        ok, issues = vl._check_properties(audit_bad, 2, 1)
        self.assertFalse(ok)
        self.assertTrue(len(issues) >= 1)

        # Valid 2x1 baseline
        good = {
            "normalized_values": [0.0, 1.0],
            "constant_mask": [False],
            "entropy": [0.0],
            "weights": [1.0],
            "d_plus": [1.0, 0.0],
            "d_minus": [0.0, 1.0],
            "scores": [0.0, 1.0],
            "ranks": [2, 1],
        }
        ok_g, issues_g = vl._check_properties(good, 2, 1)
        self.assertTrue(ok_g, issues_g)

        for name, mut in (
            ("empty", lambda _: {}),
            ("missing_ranks", lambda d: (d.pop("ranks"), d)[1]),
            ("wrong_len", lambda d: (d.__setitem__("scores", [0.0]), d)[1]),
            ("neg_dist", lambda d: (d.__setitem__("d_plus", [-1.0, 0.0]), d)[1]),
            ("bad_score_formula", lambda d: (d.__setitem__("scores", [0.5, 1.0]), d)[1]),
            ("bad_weight_sum", lambda d: (d.__setitem__("weights", [0.5]), d)[1]),
            ("reversed_ranks", lambda d: (d.__setitem__("ranks", [1, 2]), d)[1]),
        ):
            cand = mut(copy.deepcopy(good))
            ok_c, _ = vl._check_properties(cand, 2, 1)
            self.assertFalse(ok_c, f"Expected _check_properties failure for {name}")

        # Constant column rules
        const_bad = {
            "normalized_values": [0.0, 0.0, 0.0, 1.0],
            "constant_mask": [True, False],
            "entropy": [0.9, 0.0],
            "weights": [0.1, 0.9],
            "d_plus": [0.9, 0.0],
            "d_minus": [0.0, 0.9],
            "scores": [0.0, 1.0],
            "ranks": [2, 1],
        }
        ok_cb, _ = vl._check_properties(const_bad, 2, 2)
        self.assertFalse(ok_cb)

        # Non-chaining tie grouping: scores [1.0, 1.0-8e-13, 1.0-1.6e-12] -> ranks [1, 1, 3]
        tie_ok = {
            "d_plus": [0.0, 8e-13, 1.6e-12],
            "d_minus": [1.0, 1.0 - 8e-13, 1.0 - 1.6e-12],
            "scores": [1.0, 1.0 - 8e-13, 1.0 - 1.6e-12],
            "ranks": [1, 1, 3],
            "weights": [1.0],
        }
        self.assertTrue(vl._check_properties(tie_ok, 3, 1, workload="topsis")[0])
        tie_bad = copy.deepcopy(tie_ok)
        tie_bad["ranks"] = [1, 1, 1]  # illegally chained tie!
        self.assertFalse(vl._check_properties(tie_bad, 3, 1, workload="topsis")[0])

    def test_m8c3a_pilot_phase_isolated_from_formal_ranking(self) -> None:
        pilot_rec = _make_valid_real_record(run_phase="PILOT")
        common.validate_result_record(pilot_rec)
        self.assertTrue(common.is_numerically_eligible(pilot_rec))
        self.assertFalse(common.is_eligible_for_ranking(pilot_rec))

        formal_rec = _make_valid_real_record(run_phase="FORMAL")
        common.validate_result_record(formal_rec)
        self.assertTrue(common.is_eligible_for_ranking(formal_rec))

        # Old scope names must be rejected in v2.2.0
        old_scope = _make_valid_real_record(measurement_scope="core_kernel")
        with self.assertRaises(Exception):
            common.validate_result_record(old_scope)

    def test_m8c3a_timing_harness_python_smoke(self) -> None:
        inp = common.FIXTURES_DIR / "xs_10x5_uniform.bmb"
        proc = subprocess.run(
            [
                sys.executable,
                str(BENCH_ROOT / "timing" / "bench_python.py"),
                "--input",
                str(inp),
                "--workload",
                "entropy_topsis",
                "--track",
                "b",
                "--warmup",
                "1",
                "--batch",
                "5",
                "--samples",
                "2",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["measurement_scope"], "end_to_end")
        self.assertEqual(data["batch_iterations_per_sample"], 5)
        self.assertEqual(len(data["batch_elapsed_ns"]), 2)
        for b_ns, i_ns in zip(data["batch_elapsed_ns"], data["time_per_iteration_ns"]):
            self.assertAlmostEqual(i_ns, b_ns / 5.0, delta=0.01)

    # ---- Formal measurement & staged memory probe tests ----

    def test_init_only_and_load_only_modes(self) -> None:
        inp = common.FIXTURES_DIR / "xs_10x5_uniform.bmb"
        expected_fnv = common.fnv1a_f64_seq(common.read_bmds(inp)["values"])
        for script in ("bench_python.py", "bench_numpy.py"):
            p_init = subprocess.run(
                [sys.executable, str(BENCH_ROOT / "timing" / script), "--mode", "init-only", "--track", "a"],
                capture_output=True, text=True, check=True,
            )
            d_init = json.loads(p_init.stdout.strip().splitlines()[-1])
            self.assertEqual(d_init["status"], "ok")
            self.assertEqual(d_init["mode"], "init-only")

            p_load = subprocess.run(
                [sys.executable, str(BENCH_ROOT / "timing" / script), "--mode", "load-only", "--input", str(inp), "--track", "a"],
                capture_output=True, text=True, check=True,
            )
            d_load = json.loads(p_load.stdout.strip().splitlines()[-1])
            self.assertEqual(d_load["status"], "ok")
            self.assertEqual(d_load["mode"], "load-only")
            self.assertEqual(d_load["input_values_fnv1a64"], expected_fnv)
            self.assertGreaterEqual(d_load["load_elapsed_ns"], 0)

    def test_staged_memory_probe_structure_and_unavailable_floor(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "timing"))
        import mem_probe

        inp = common.FIXTURES_DIR / "xs_10x5_uniform.bmb"
        base = [sys.executable, str(BENCH_ROOT / "timing" / "bench_python.py"), "--track", "a"]
        staged = mem_probe.measure_staged_memory(
            [*base, "--mode", "init-only"],
            [*base, "--mode", "load-only", "--input", str(inp)],
            [*base, "--mode", "bench", "--input", str(inp), "--workload", "entropy_topsis", "--warmup", "0", "--batch", "1", "--samples", "1"],
            repeats=2,
            timeout_s=30.0,
        )
        self.assertEqual(staged["status"], "ok")
        self.assertEqual(staged["memory_unit"], "bytes")
        for stage in ("runtime_init", "after_input_load", "full_workload"):
            self.assertEqual(staged["stages"][stage]["peak_rss"]["count"], 2)
            self.assertGreater(staged["stages"][stage]["peak_rss"]["median_bytes"], 0)
        # XS (493 B) compute delta is well below noise floor or small -> structured status present
        delta_est = staged["derived_estimates"]["compute_delta_over_load"]
        self.assertIn(delta_est["status"], ("estimated", "unavailable"))

    def test_formal_runner_deterministic_shuffle_and_freeze_config(self) -> None:
        sys.path.insert(0, str(BENCH_ROOT / "timing"))
        import formal_runner

        items = ["a", "b", "c", "d", "e", "f"]
        s1 = formal_runner.deterministic_shuffle(items, 2026122601, "M|uniform|topsis|r0")
        s2 = formal_runner.deterministic_shuffle(items, 2026122601, "M|uniform|topsis|r0")
        s3 = formal_runner.deterministic_shuffle(items, 2026122601, "M|uniform|topsis|r1")
        self.assertEqual(s1, s2)
        self.assertEqual(sorted(s1), items)
        self.assertNotEqual(s1, s3)

        with tempfile.TemporaryDirectory() as td:
            cfg, sha = formal_runner.freeze_config(Path(td), schedule_seed=2026122601)
            self.assertEqual(len(sha), 64)
            self.assertEqual(cfg["run_phase"], "FORMAL")
            self.assertEqual(cfg["schema_version"], common.RESULTS_SCHEMA_VERSION)
            self.assertEqual(len(cfg["runners"]), 6)
            self.assertEqual(cfg["manifest_counts"]["core_uniform"], 240)
            self.assertEqual(cfg["manifest_counts"]["extended_stress"], 48)
            self.assertTrue((Path(td) / "experiment_config.sha256").exists())

    def test_formal_overhead_and_unsupported_records_schema_valid(self) -> None:
        init_rec = _make_valid_real_record(
            measurement_scope="runtime_init",
            start_mode="cold",
            workload=None,
            dataset_id=None,
            dataset_sha256=None,
            rows=None,
            cols=None,
            distribution=None,
            accuracy_metrics=None,
            result_checksum=None,
            validation_status="NOT_APPLICABLE",
        )
        common.validate_result_record(init_rec)
        self.assertFalse(common.is_eligible_for_ranking(init_rec))

        load_rec = _make_valid_real_record(
            measurement_scope="dataset_load",
            start_mode="cold",
            workload=None,
            accuracy_metrics=None,
            result_checksum=None,
            validation_status="NOT_APPLICABLE",
        )
        common.validate_result_record(load_rec)
        self.assertFalse(common.is_eligible_for_ranking(load_rec))

        unsup_rec = _make_valid_real_record(
            measurement_scope="pure_compute_kernel",
            execution_status="UNSUPPORTED",
            validation_status="NOT_APPLICABLE",
            repetitions=0,
            raw_timing_ns=None,
            result_checksum=None,
            accuracy_metrics=None,
            error_type="Unsupported",
            failure_reason="Validated public API only.",
        )
        common.validate_result_record(unsup_rec)
        self.assertFalse(common.is_eligible_for_ranking(unsup_rec))

    def test_version_consistency_and_runner_override(self) -> None:
        import re as _re
        sys.path.insert(0, str(BENCH_ROOT / "timing"))
        import formal_runner

        pkg_text = (REPO_ROOT / "packages" / "mcdm" / "package.blood").read_text(encoding="utf-8")
        m_pkg = _re.search(r'version:\s*"([^"]+)"', pkg_text)
        self.assertIsNotNone(m_pkg)
        self.assertEqual(m_pkg.group(1), "0.2.0")

        lock_text = (BENCH_ROOT / "impl" / "blood" / "package.lock").read_text(encoding="utf-8")
        m_lock = _re.search(r'version:\s*"([^"]+)"', lock_text)
        self.assertIsNotNone(m_lock)
        self.assertEqual(formal_runner._blood_package_version(), m_lock.group(1))

        # Historical metadata must preserve v0.1.0 as the latest released tag reference.
        meta_path = REPO_ROOT / "docs" / "research" / "data" / "metadata.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            self.assertEqual(meta["latest_released_version"], "v0.1.0")

        blood_exe = BENCH_ROOT / "impl" / "blood" / "target" / ("bm_blood.exe" if sys.platform == "win32" else "bm_blood")
        if not blood_exe.exists():
            self.skipTest("Compiled bm_blood runner not present")
        p_def = subprocess.run([str(blood_exe), "--mode", "init-only"], capture_output=True, text=True, check=True)
        rec_def = json.loads(p_def.stdout.strip())
        self.assertEqual(rec_def["implementation_version"], f"mcdm-{m_lock.group(1)}")

        p_ovr = subprocess.run(
            [str(blood_exe), "--mode", "init-only", "--impl-version", "mcdm-0.2.0-rc"],
            capture_output=True,
            text=True,
            check=True,
        )
        rec_ovr = json.loads(p_ovr.stdout.strip())
        self.assertEqual(rec_ovr["implementation_version"], "mcdm-0.2.0-rc")


if __name__ == "__main__":
    unittest.main()
