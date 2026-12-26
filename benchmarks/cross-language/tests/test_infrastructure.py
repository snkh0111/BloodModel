"""Automated self-tests for BloodModel cross-language benchmark infrastructure (M8C.1)."""
from __future__ import annotations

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


class BenchmarkInfrastructureTests(unittest.TestCase):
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
            # Check exact IEEE-754 LE row-major layout: element (1, 2) == 6.0
            elem_1_2 = struct.unpack_from("<d", raw, 48 + (1 * cols + 2) * 8)[0]
            self.assertEqual(elem_1_2, 6.0)
            # Weights follow values at an 8-byte aligned offset
            w_off = 48 + rows * cols * 8
            self.assertEqual(w_off % 8, 0)
            self.assertEqual(list(struct.unpack_from("<3d", raw, w_off)), weights)
            # Directions follow weights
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
            # Column 2 is constant 42.0
            col2 = [p_const["values"][i * 10 + 2] for i in range(100)]
            self.assertEqual(set(col2), {42.0})
            # Column 0 varies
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

            # Bad magic
            bad_magic = tmp_dir / "bad_magic.bmb"
            bad_magic.write_bytes(b"NOPE0001" + raw[8:])
            with self.assertRaises(ValueError):
                common.read_bmds(bad_magic)

            # Truncated file
            trunc = tmp_dir / "trunc.bmb"
            trunc.write_bytes(raw[:-3])
            with self.assertRaises(ValueError):
                common.read_bmds(trunc)

            # Bit flip detected via SHA-256
            flipped = tmp_dir / "flipped.bmb"
            data = bytearray(raw)
            data[48] ^= 0x01
            flipped.write_bytes(data)
            self.assertNotEqual(common.sha256_file(flipped), entry["file_sha256"])

            # Invalid direction byte
            bad_dir = tmp_dir / "bad_dir.bmb"
            data = bytearray(raw)
            data[-1] = 2
            bad_dir.write_bytes(data)
            with self.assertRaises(ValueError):
                common.read_bmds(bad_dir)

            # Wrong weights/values lengths
            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_len.bmb", 2, 2, [1.0, 2.0], [1.0, 1.0], [0, 1])
            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_w.bmb", 2, 2, [1.0, 2.0, 3.0, 4.0], [1.0], [0, 1])
            with self.assertRaises(ValueError):
                common.write_bmds(tmp_dir / "bad_d.bmb", 2, 2, [1.0, 2.0, 3.0, 4.0], [1.0, 1.0], [0])

            # Invalid fixtures: structural/numeric ones fail read_bmds(require_valid_dataset=True);
            # all-constant matrix is structurally valid and rejected at normalize() time (NoVariation).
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
        synth_path = common.FIXTURES_DIR / "synthetic_result.fixture.json"
        synth = json.loads(synth_path.read_text(encoding="utf-8"))
        self.assertTrue(synth["is_synthetic_fixture"])
        common.validate_result_record(synth)

        bad = dict(synth)
        bad["raw_timing_ns"] = []
        with self.assertRaises(Exception):
            common.validate_result_record(bad)

        bad2 = dict(synth)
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


if __name__ == "__main__":
    unittest.main()
