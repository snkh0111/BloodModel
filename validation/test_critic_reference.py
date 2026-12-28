import unittest
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import permutations

from critic_reference import critic, equipment


class CriticReferenceTests(unittest.TestCase):
    def test_equipment(self):
        rows = equipment()
        self.assertEqual(rows, [[0, 1], [0.5, 0.25], [1, 0]])
        # With two active criteria the conflict factor cancels.
        with localcontext() as ctx:
            ctx.prec = 80
            result = critic(rows)
            expected = 6 / (6 + Decimal(39).sqrt())
            self.assertLess(abs(result["weights"][0] - expected), Decimal("1e-76"))
            self.assertLess(abs(result["sigma"][0] - (Decimal(1)/6).sqrt()), Decimal("1e-76"))

    def test_signed_correlation_and_duplicates(self):
        result = critic([[0, 0, 1], [1, 1, 0]])
        self.assertEqual(result["conflict"], [2, 2, 4])
        self.assertEqual(result["weights"], [0.25, 0.25, 0.5])

    def test_orthogonal_and_constant(self):
        result = critic([[0, 0.5, 0], [0, 0.5, 1], [1, 0.5, 0], [1, 0.5, 1]])
        self.assertEqual(result["conflict"], [1, 0, 1])
        self.assertEqual(result["weights"], [0.5, 0, 0.5])

    def test_degeneracy(self):
        self.assertEqual(critic([[1, 0], [1, 1]])["weights"], [0, 1])
        with self.assertRaisesRegex(ValueError, "NoVariation"):
            critic([[1, 0], [1, 0]])
        with self.assertRaisesRegex(ValueError, "NoConflict"):
            critic([[0, 0.25], [0.5, 0.5], [1, 0.75]])

    def test_near_collinear(self):
        rows = [[0, 0], [0.5, Fraction(1, 2) + Fraction(1, 2**50)], [1, 1]]
        gap = critic(rows)["conflict"][0]
        self.assertGreater(gap, 0)
        self.assertLess(gap, Decimal("1e-29"))

    def test_tiny(self):
        tiny = 2.0 ** -1074
        self.assertEqual(critic([[tiny, 0], [0, tiny]])["weights"], [0.5, 0.5])

    def test_permutations_and_replication(self):
        rows = [[0, 1, 0], [0.5, 0.25, 1], [1, 0, 0.25]]
        weights = critic(rows)["weights"]
        for order in permutations(range(3)):
            self.assertEqual(critic([rows[i] for i in order])["weights"], weights)
            self.assertEqual(critic([[row[i] for i in order] for row in rows])["weights"],
                             [weights[i] for i in order])
        self.assertEqual(critic(rows * 2)["weights"], weights)
        with localcontext() as ctx:
            ctx.prec = 80
            self.assertLess(abs(sum(weights) - 1), Decimal("1e-76"))
            self.assertTrue(all(w >= 0 for w in weights))

    def test_invalid_inputs(self):
        for rows in ([], [[]], [[0]], [[1], [1, 0]]):
            with self.assertRaisesRegex(ValueError, "InvalidShape"):
                critic(rows)
        for x in (-1, 2, float("inf"), float("nan"), Decimal("NaN")):
            with self.assertRaisesRegex(ValueError, "InvalidValue"):
                critic([[x], [0]])


if __name__ == "__main__":
    unittest.main()
