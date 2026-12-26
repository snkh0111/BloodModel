"""Negative regression tests for strict benchmark integrity auditing.

Uses strictly synthetic temporary fixtures (zero private or real benchmark data).
Covers all 25 required integrity, checkpoint, matrix, missing-evidence, and
fail-closed cases.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

BENCH_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "analysis"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import audit as audit_mod  # noqa: E402
import run_analysis  # noqa: E402
from test_analysis import _make_synthetic_formal_dir  # noqa: E402


def _codes(res: dict) -> set[str]:
    return {x["code"] for x in res.get("issues", [])}


class AuditHardeningNegativeTests(unittest.TestCase):
    def _base(self, td: Path) -> Path:
        return _make_synthetic_formal_dir(
            td,
            rounds_map={
                "bloodmodel_b": [[1000, 1020], [1010, 1030]],
                "rust_b": [[800, 820], [810, 830]],
            },
            batch_iters=10,
        )

    def test_01_valid_complete_input_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "PASS", res["issues"])
            self.assertEqual(res["counts"]["checkpoint_samples_verified"], 8)

    def test_02_delete_one_formal_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"] = [r for r in fr["records"] if r["experiment_id"] != "formal-xs-uniform-entropy_topsis-bloodmodel_b"]
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_EXPECTED_RECORD", _codes(res))
            self.assertIn("RECORD_COUNT_MISMATCH", _codes(res))

    def test_03_delete_record_and_update_record_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"] = [r for r in fr["records"] if r["experiment_id"] != "formal-xs-uniform-entropy_topsis-bloodmodel_b"]
            fr["record_count"] = len(fr["records"])
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_EXPECTED_RECORD", _codes(res))

    def test_04_add_extra_unexpected_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            extra = copy.deepcopy(fr["records"][0])
            extra["experiment_id"] = "formal-unexpected-extra"
            extra["dataset_id"] = "xs_10x5_extra"
            fr["records"].append(extra)
            fr["record_count"] = len(fr["records"])
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("UNEXPECTED_RECORD", _codes(res))

    def test_05_duplicate_record(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"].append(copy.deepcopy(fr["records"][0]))
            fr["record_count"] = len(fr["records"])
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("DUPLICATE_RECORD", _codes(res))

    def test_06_rename_experiment_id_same_logical_combo(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"][0]["experiment_id"] = "formal-renamed-id"
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("UNEXPECTED_RECORD", _codes(res))
            self.assertIn("MISSING_EXPECTED_RECORD", _codes(res))

    def test_07_tamper_single_checkpoint_timing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            cp_p = d / "checkpoints" / "XS__uniform__entropy_topsis__r0.json"
            cp = json.loads(cp_p.read_text(encoding="utf-8"))
            cp["runs"][0]["batch_elapsed_ns"][0] += 1000000
            cp_p.write_text(json.dumps(cp), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertTrue(_codes(res) & {"CHECKPOINT_RAW_TIMING_MISMATCH", "CHECKPOINT_PER_ITER_CONVERSION_MISMATCH"})

    def test_08_tamper_single_raw_timing_ns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"][0]["raw_timing_ns"][0] += 5
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_RAW_TIMING_MISMATCH", _codes(res))

    def test_09_tamper_record_and_provenance_leaving_checkpoint_intact(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            pv = json.loads((d / "sample_provenance.json").read_text(encoding="utf-8"))
            eid = fr["records"][0]["experiment_id"]
            fr["records"][0]["raw_timing_ns"][0] += 1000
            pv[eid]["per_iter_ns"][0] = round(fr["records"][0]["raw_timing_ns"][0] / 10.0, 3)
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            (d / "sample_provenance.json").write_text(json.dumps(pv), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_RAW_TIMING_MISMATCH", _codes(res))

    def test_10_swap_two_batches_with_different_durations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            cp_p = d / "checkpoints" / "XS__uniform__entropy_topsis__r0.json"
            cp = json.loads(cp_p.read_text(encoding="utf-8"))
            cp["runs"][0]["batch_elapsed_ns"][0], cp["runs"][0]["batch_elapsed_ns"][1] = (
                cp["runs"][0]["batch_elapsed_ns"][1],
                cp["runs"][0]["batch_elapsed_ns"][0],
            )
            cp["runs"][0]["time_per_iteration_ns"][0], cp["runs"][0]["time_per_iteration_ns"][1] = (
                cp["runs"][0]["time_per_iteration_ns"][1],
                cp["runs"][0]["time_per_iteration_ns"][0],
            )
            cp_p.write_text(json.dumps(cp), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_RAW_TIMING_MISMATCH", _codes(res))

    def test_11_delete_entire_checkpoints_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            shutil.rmtree(d / "checkpoints")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_CHECKPOINTS_DIR", _codes(res))

    def test_12_delete_single_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            (d / "checkpoints" / "XS__uniform__entropy_topsis__r1.json").unlink()
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_CHECKPOINT", _codes(res))

    def test_13_delete_single_dataset_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            (d / "datasets" / "xs_10x5_uniform.bmb").unlink()
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_DATASET_FILE", _codes(res))

    def test_14_delete_entire_datasets_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            shutil.rmtree(d / "datasets")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_DATASETS_DIR", _codes(res))

    def test_15_same_dataset_id_conflicting_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            fr = json.loads((d / "formal_records.json").read_text(encoding="utf-8"))
            fr["records"][1]["dataset_sha256"] = "9" * 64
            (d / "formal_records.json").write_text(json.dumps(fr), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("DATASET_ID_CONFLICTING_SHA256", _codes(res))

    def test_16_missing_eligibility_evidence_file(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            (d / "eligibility_evidence.json").unlink()
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("MISSING_ELIGIBILITY_FILE", _codes(res))

    def test_17_orphan_provenance_entry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            pv = json.loads((d / "sample_provenance.json").read_text(encoding="utf-8"))
            pv["orphan-experiment-id"] = {"runner_key": "rust_b"}
            (d / "sample_provenance.json").write_text(json.dumps(pv), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("ORPHAN_PROVENANCE_ENTRY", _codes(res))

    def test_18_duplicate_round_in_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            pv = json.loads((d / "sample_provenance.json").read_text(encoding="utf-8"))
            eid = "formal-xs-uniform-entropy_topsis-bloodmodel_b"
            pv[eid]["sample_order"][1]["round"] = 0
            (d / "sample_provenance.json").write_text(json.dumps(pv), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("DUPLICATE_ROUND", _codes(res))

    def test_19_wrong_round_index_in_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            cp_p = d / "checkpoints" / "XS__uniform__entropy_topsis__r0.json"
            cp = json.loads(cp_p.read_text(encoding="utf-8"))
            cp["runs"][0]["round"] = 9
            cp_p.write_text(json.dumps(cp), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_ROUND_MISMATCH", _codes(res))

    def test_20_wrong_runner_in_provenance(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            pv = json.loads((d / "sample_provenance.json").read_text(encoding="utf-8"))
            pv["formal-xs-uniform-entropy_topsis-bloodmodel_b"]["runner_key"] = "rust_b"
            (d / "sample_provenance.json").write_text(json.dumps(pv), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("PROVENANCE_RUNNER_MISMATCH", _codes(res))

    def test_21_wrong_batch_iterations_in_checkpoint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            cp_p = d / "checkpoints" / "XS__uniform__entropy_topsis__r0.json"
            cp = json.loads(cp_p.read_text(encoding="utf-8"))
            cp["runs"][0]["batch_iterations_per_sample"] = 20
            cp_p.write_text(json.dumps(cp), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_BATCH_ITERS_MISMATCH", _codes(res))

    def test_22_wrong_per_iteration_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            cp_p = d / "checkpoints" / "XS__uniform__entropy_topsis__r0.json"
            cp = json.loads(cp_p.read_text(encoding="utf-8"))
            cp["runs"][0]["time_per_iteration_ns"][0] += 50.0
            cp_p.write_text(json.dumps(cp), encoding="utf-8")
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "FAIL")
            self.assertIn("CHECKPOINT_PER_ITER_CONVERSION_MISMATCH", _codes(res))

    def test_23_incomplete_audit_never_reports_pass(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            res = audit_mod.audit_experiment_dir(d, verify_datasets_on_disk=False)
            self.assertEqual(res["audit_status"], "INCOMPLETE")
            self.assertEqual(res["datasets_on_disk_verified"]["status"], "NOT_VERIFIED")
            self.assertGreaterEqual(res["not_verified_count"], 1)

    def test_24_failed_or_incomplete_audit_blocks_statistical_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as td_in, tempfile.TemporaryDirectory() as td_out:
            d = self._base(Path(td_in))
            out = Path(td_out)
            with self.assertRaises(RuntimeError):
                run_analysis.run_full_analysis(d, out, verify_datasets_on_disk=False, n_boot=200)
            self.assertTrue((out / "integrity_audit.json").exists())
            self.assertFalse((out / "paired_comparisons.json").exists())
            self.assertFalse((out / "descriptive_statistics.json").exists())

    def test_25_raw_data_remains_read_only_during_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = self._base(Path(td))
            pre = audit_mod.snapshot_raw_file_hashes(d, run_analysis.RAW_PROTECTED_FILES)
            res = audit_mod.audit_experiment_dir(d)
            post = audit_mod.snapshot_raw_file_hashes(d, run_analysis.RAW_PROTECTED_FILES)
            self.assertEqual(res["audit_status"], "PASS")
            self.assertEqual(pre, post)

    def test_26_identical_legitimate_batch_values_allowed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = _make_synthetic_formal_dir(
                Path(td),
                rounds_map={
                    "bloodmodel_b": [[1000, 1000], [1000, 1000]],
                    "rust_b": [[800, 800], [800, 800]],
                },
                batch_iters=10,
            )
            res = audit_mod.audit_experiment_dir(d)
            self.assertEqual(res["audit_status"], "PASS", res["issues"])


if __name__ == "__main__":
    unittest.main()
