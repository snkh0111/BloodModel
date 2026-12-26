"""Unit tests for deterministic score and decision-matrix distribution generators."""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT / "datasets") not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT / "datasets"))

import score_distributions as sd  # noqa: E402


class TestScoreDistributions(unittest.TestCase):
    def test_all_distributions_generate_finite_bounds_and_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            for dist in sd.ALL_DISTRIBUTIONS:
                arr = sd.generate_score_profile(200, dist, seed=12345, swap_rate=0.02, num_blocks=10)
                self.assertEqual(arr.shape, (200,))
                self.assertTrue(np.all(np.isfinite(arr)))
                self.assertGreaterEqual(float(arr.min()), 0.0)
                self.assertLessEqual(float(arr.max()), 1.0)
                p = tmp / f"{dist}.bmscr"
                sd.write_bmscr(p, arr)
                back = sd.read_bmscr(p)
                np.testing.assert_array_equal(arr, back)

    def test_determinism_and_seed_separation(self) -> None:
        a = sd.generate_score_profile(500, "random", seed=1)
        b = sd.generate_score_profile(500, "random", seed=1)
        c = sd.generate_score_profile(500, "random", seed=2)
        np.testing.assert_array_equal(a, b)
        self.assertFalse(np.array_equal(a, c))

    def test_order_statistics_and_counterexamples(self) -> None:
        desc = sd.generate_score_profile(100, "sorted_desc", seed=1)
        st_desc = sd.compute_score_stats(desc)
        self.assertEqual(st_desc["adj_violations_desc"], 0)
        self.assertEqual(st_desc["adj_violation_rate_desc"], 0.0)
        self.assertEqual(st_desc["non_increasing_runs"], 1)
        self.assertEqual(st_desc["monotone_runs"], 1)

        asc = sd.generate_score_profile(100, "sorted_asc", seed=1)
        st_asc = sd.compute_score_stats(asc)
        self.assertEqual(st_asc["adj_violations_desc"], 99)
        self.assertEqual(st_asc["adj_violation_rate_desc"], 1.0)
        self.assertEqual(st_asc["monotone_runs"], 1)

        eq = sd.generate_score_profile(100, "all_equal", seed=1)
        st_eq = sd.compute_score_stats(eq)
        self.assertEqual(st_eq["adj_violations_desc"], 0)
        self.assertEqual(st_eq["unique_count"], 1)
        self.assertAlmostEqual(st_eq["duplicate_fraction"], 0.99)

        two = sd.generate_score_profile(100, "two_desc_blocks_swapped", seed=1)
        st_two = sd.compute_score_stats(two)
        # Counterexample: globally reversed halves, yet only ONE adjacent violation!
        self.assertEqual(st_two["adj_violations_desc"], 1)
        self.assertAlmostEqual(st_two["adj_violation_rate_desc"], 1.0 / 99.0)

        blocks = sd.generate_score_profile(1000, "many_desc_blocks_shuffled", seed=7, num_blocks=20)
        st_blk = sd.compute_score_stats(blocks)
        self.assertLessEqual(st_blk["adj_violations_desc"], 20)
        self.assertGreater(st_blk["adj_violations_desc"], 0)

        alt = sd.generate_score_profile(100, "alternating_hi_lo", seed=1)
        st_alt = sd.compute_score_stats(alt)
        self.assertGreater(st_alt["adj_violation_rate_desc"], 0.45)

    def test_empty_and_singleton_stats(self) -> None:
        self.assertEqual(sd.compute_score_stats(np.array([], dtype="<f8"))["n"], 0)
        s1 = sd.compute_score_stats(np.array([0.42], dtype="<f8"))
        self.assertEqual(s1["n"], 1)
        self.assertEqual(s1["adj_violations_desc"], 0)
        self.assertEqual(s1["adj_violation_rate_desc"], 0.0)

    def test_bmds_export_header_and_size(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "mat.bmb"
            sha, meta = sd.write_bmds_from_distribution(p, 50, 4, "nearly_sorted_desc", seed=99, swap_rate=0.05)
            self.assertEqual(len(sha), 64)
            self.assertEqual(meta["size_bytes"], 48 + 50 * 4 * 8 + 4 * 8 + 4)
            raw = p.read_bytes()
            self.assertEqual(raw[:8], b"BMDS0001")

    def test_unknown_dist_raises(self) -> None:
        with self.assertRaises(ValueError):
            sd.generate_score_profile(10, "nonexistent", seed=1)


if __name__ == "__main__":
    unittest.main()
