"""Unit tests for the independent TOPSIS reference (standard library only)."""

from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction
import math
import unittest

from topsis_reference import (
    DELTA,
    HALF_DELTA,
    distance_above_half_delta,
    max_relative_difference,
    reference_topsis,
    score_above_half_delta,
    weight_above_half_delta,
)


def delta_bits(n: int) -> float:
    return math.ldexp(float(n), -1074)


class HandCases(unittest.TestCase):
    def test_t1_exact_weight_and_subnormal_rounding(self):
        vals = [1.0, 0.0, 0.0, 0.0, 1.0, 1.0]
        ref = reference_topsis(
            2, 3, vals, [False, False, False],
            [delta_bits(2), 1.5, 1.5], digits=160,
        )
        expected = Fraction(2, 1 << 1074) / sum(
            (Fraction(2, 1 << 1074), Fraction(3, 2), Fraction(3, 2)), Fraction(0)
        )
        self.assertEqual(ref["weights_exact"][0], expected)
        self.assertEqual(float(ref["weights"][0]), delta_bits(1))
        self.assertTrue(weight_above_half_delta(ref["weights_exact"][0]))
        self.assertEqual(ref["ranks"], [2, 1])

    def test_t2_exact_scores_and_ranks(self):
        ref = reference_topsis(
            2, 2,
            [delta_bits(3), 0.0, 0.0, delta_bits(4)],
            [False, False], [1.0, 1.0], digits=160,
        )
        self.assertEqual(ref["rows_exact"][0]["d_plus_sq"], (2 * DELTA) ** 2)
        self.assertEqual(ref["rows_exact"][0]["d_minus_sq"], (Fraction(3, 2) * DELTA) ** 2)
        self.assertEqual(ref["rows_exact"][1]["d_plus_sq"], (Fraction(3, 2) * DELTA) ** 2)
        self.assertEqual(ref["rows_exact"][1]["d_minus_sq"], (2 * DELTA) ** 2)
        with localcontext() as ctx:
            ctx.prec = 120
            self.assertLess(abs(ref["scores"][0] - Decimal(3) / Decimal(7)), Decimal("1e-100"))
            self.assertLess(abs(ref["scores"][1] - Decimal(4) / Decimal(7)), Decimal("1e-100"))
        self.assertEqual(ref["ranks"], [2, 1])
        self.assertTrue(distance_above_half_delta(ref["rows_exact"][0]["d_plus_sq"]))
        self.assertTrue(score_above_half_delta(
            ref["rows_exact"][0]["d_plus_sq"], ref["rows_exact"][0]["d_minus_sq"]))

    def test_t3_matches_t2_closeness_and_ranks(self):
        t2 = reference_topsis(
            2, 2, [delta_bits(3), 0.0, 0.0, delta_bits(4)],
            [False, False], [1.0, 1.0], digits=160,
        )
        t3 = reference_topsis(
            2, 2, [0.75, 0.0, 0.0, 1.0],
            [False, False], [1.0, 1.0], digits=160,
        )
        with localcontext() as ctx:
            ctx.prec = 120
            for a, b in zip(t2["scores"], t3["scores"]):
                self.assertLess(abs(a - b), Decimal("1e-100"))
        self.assertEqual(t2["ranks"], t3["ranks"])

    def test_exact_zero_and_final_underflow_classification(self):
        self.assertFalse(distance_above_half_delta(Fraction(0)))
        self.assertFalse(distance_above_half_delta(HALF_DELTA * HALF_DELTA))
        self.assertTrue(distance_above_half_delta(2 * HALF_DELTA * 2 * HALF_DELTA))
        self.assertFalse(weight_above_half_delta(HALF_DELTA))
        self.assertTrue(weight_above_half_delta(2 * HALF_DELTA))
        self.assertFalse(score_above_half_delta(Fraction(1), Fraction(0)))
        self.assertTrue(score_above_half_delta(Fraction(0), Fraction(1)))
        self.assertTrue(score_above_half_delta(Fraction(1), Fraction(1)))

    def test_precision_convergence(self):
        vals = [delta_bits(7), 0.0, 0.0, delta_bits(11)]
        lo = reference_topsis(2, 2, vals, [False, False], [1.0, 3.0], digits=60)
        hi = reference_topsis(2, 2, vals, [False, False], [1.0, 3.0], digits=160)
        self.assertLess(max_relative_difference(lo, hi), Decimal("1e-45"))

    def test_scaling_and_permutation_invariance(self):
        vals = [0.0, 0.25, 0.0, 0.5, 0.75, 0.5, 1.0, 0.25]
        base = reference_topsis(4, 2, vals, [False, False], [1.0, 3.0], digits=160)
        scaled_weights = reference_topsis(4, 2, vals, [False, False],
                                          [2.0 ** 40, 3.0 * 2.0 ** 40], digits=160)
        with localcontext() as ctx:
            ctx.prec = 120
            for a, b in zip(base["scores"], scaled_weights["scores"]):
                self.assertLess(abs(a - b), Decimal("1e-100"))
        self.assertEqual(base["ranks"], scaled_weights["ranks"])

        # Column swap together with weight swap.
        perm_vals = []
        for i in range(4):
            perm_vals += [vals[i * 2 + 1], vals[i * 2]]
        col_swapped = reference_topsis(4, 2, perm_vals, [False, False],
                                       [3.0, 1.0], digits=160)
        self.assertEqual(base["ranks"], col_swapped["ranks"])
        # Row reversal.
        rev_vals = vals[6:] + vals[4:6] + vals[2:4] + vals[0:2]
        row_rev = reference_topsis(4, 2, rev_vals, [False, False], [1.0, 3.0], digits=160)
        self.assertEqual(base["ranks"], list(reversed(row_rev["ranks"])))

    def test_constant_zero_weight_and_tie_tolerance(self):
        vals = [0.5, 0.25, 0.5, 0.5, 0.5, 0.75]
        ref = reference_topsis(3, 2, vals, [True, False], [5.0, 1.0], digits=100)
        self.assertEqual(ref["weights_exact"], [Fraction(0), Fraction(1)])
        self.assertEqual([float(x) for x in ref["scores"]], [0.0, 0.5, 1.0])
        self.assertEqual(ref["ranks"], [3, 2, 1])

        # Single criterion with lo = 0 and hi = 1: scores equal the values.
        near = [0.0, 0.5, 0.5 + 0.8e-12, 0.5 + 1.6e-12, 0.5 + 3.2e-12, 1.0]
        ties = reference_topsis(6, 1, near, [False], [1.0], digits=120)
        self.assertEqual(ties["ranks"], [6, 5, 3, 3, 2, 1])


if __name__ == "__main__":
    unittest.main()