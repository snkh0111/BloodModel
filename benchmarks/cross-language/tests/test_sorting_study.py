"""Unit tests for controlled sorting study analysis and deduplication logic."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

SORT_DIR = Path(__file__).resolve().parent.parent / "profiling" / "sorting"
sys.path.insert(0, str(SORT_DIR))

import analyze_study  # noqa: E402
import run_study  # noqa: E402


class TestSortingStudy(unittest.TestCase):
    def test_python_non_chaining_ranks_matches_expected(self) -> None:
        # Ladder with 0.6e-12 steps: leaders at 0.500000000000, 0.4999999999988, ...
        scores = [0.5 - k * 6e-13 for k in range(5)]
        ranks = run_study.python_non_chaining_ranks(scores)
        # 0: 0.5 (rank 1)
        # 1: -6e-13 (diff 6e-13 <= 1e-12 -> rank 1)
        # 2: -1.2e-12 (diff 1.2e-12 > 1e-12 -> new leader k=2, rank 3)
        # 3: -1.8e-12 (diff from leader 0.6e-12 <= 1e-12 -> rank 3)
        # 4: -2.4e-12 (diff from leader 1.2e-12 > 1e-12 -> new leader k=4, rank 5)
        self.assertEqual(ranks, [1, 1, 3, 3, 5])

    def test_signed_zero_ranks_equal(self) -> None:
        scores = [0.0, -0.0, 1.0]
        self.assertEqual(run_study.python_non_chaining_ranks(scores), [2, 2, 1])

    def test_paired_ratio_bootstrap_direction_and_determinism(self) -> None:
        a = {r: 200.0 + r for r in range(10)}
        b = {r: 100.0 + 0.5 * r for r in range(10)}
        r1 = analyze_study.paired_ratio_bootstrap(a, b, resamples=2000, seed=42)
        r2 = analyze_study.paired_ratio_bootstrap(a, b, resamples=2000, seed=42)
        self.assertEqual(r1, r2)
        self.assertAlmostEqual(r1["geomean_ratio"], 2.0, places=6)
        self.assertAlmostEqual(r1["ci_low"], 2.0, places=6)
        self.assertAlmostEqual(r1["ci_high"], 2.0, places=6)

    def test_jsonl_dedup_and_failed_exclusion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "samples.jsonl"
            rows = [
                {"sample_id": "s1", "ok": False, "sort_ns_per_iter": 999},
                {"sample_id": "s1", "ok": True, "sort_ns_per_iter": 100},
                {"sample_id": "s1", "ok": True, "sort_ns_per_iter": 50},
                {"sample_id": "s2", "ok": True, "sort_ns_per_iter": 200},
            ]
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            recs, failed = analyze_study.load_jsonl(p)
            self.assertEqual(failed, 1)
            self.assertEqual(len(recs), 2)
            by_id = {r["sample_id"]: r["sort_ns_per_iter"] for r in recs}
            self.assertEqual(by_id, {"s1": 100, "s2": 200})


if __name__ == "__main__":
    unittest.main()
