"""Analytic checks for the QR and direct-product reference."""

import unittest

from ahp_reference import evaluate, mp, reference


class ReferenceTests(unittest.TestCase):
    @mp.workdps(95)
    def test_known_priorities(self):
        for n in range(1, 16):
            w = [2**i for i in range(n)]
            a = [[x / y for y in w] for x in w]
            r = reference(a)
            for key in ("weights", "geometric"):
                for actual, expected in zip(r[key], w):
                    self.assertLess(abs(actual * sum(w) / expected - 1), mp.mpf("1e-80"))
            self.assertLess(abs(r["lambda_max"] - n), mp.mpf("1e-80"))
            self.assertLess(abs(r["consistency_index"]), mp.mpf("1e-80"))
            self.assertEqual(r["consistency_ratio"] is None, n < 3)

    @mp.workdps(95)
    def test_cycle(self):
        r = reference([[1, 2, .5], [.5, 1, 2], [2, .5, 1]])
        self.assertLess(abs(r["lambda_max"] - 3.5), mp.mpf("1e-80"))
        self.assertLess(abs(r["consistency_ratio"] * 52 - 25), mp.mpf("1e-80"))
        self.assertEqual(r["status"], "Failed")

    @mp.workdps(95)
    def test_precision(self):
        for a in ([[1, 1e280], [1e-280, 1]],
                  [[1, 2, 6.000000001], [.5, 1, 3], [1 / 6.000000001, 1 / 3, 1]]):
            low, high = reference(a), reference(a, 180)
            for key in ("weights", "geometric"):
                for x, y in zip(low[key], high[key]):
                    self.assertLess(abs(x / y - 1), mp.mpf("1e-80"))
            self.assertLess(abs(low["lambda_max"] - high["lambda_max"]), mp.mpf("1e-80"))

    def test_inconsistent(self):
        a = [[1, 2, 1, 1], [.5, 1, 2, 1], [1, .5, 1, 2], [1, 1, .5, 1]]
        r = reference(a)
        self.assertGreater(abs(r["weights"][0] - r["geometric"][0]), .001)

    def test_ties_and_constants(self):
        t = evaluate([[0, 7, 1], [1, 7, 0], [1, 7, 0]], [False, True, True], [1, 4, 1])
        self.assertEqual(t["weights"], [.5, 0, .5])
        self.assertEqual(t["scores"], [0, 1, 1])
        self.assertEqual(t["ranks"], [3, 1, 1])


if __name__ == "__main__":
    unittest.main()
