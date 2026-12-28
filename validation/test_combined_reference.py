"""Analytic, property and error-contract tests for combined_reference.py."""

import unittest

from mpmath import mp

from combined_reference import (
    DIGITS, MIN_SUBNORMAL, affine_decision_columns, ahp_checked_weights,
    combine_weights, combine_weights_alpha, combine_weights_geometric,
    combine_weights_linear, combined_topsis, competition_ranks,
    convex_hull_holds, hand_alpha_cases, hand_constant_mask_topsis,
    hand_linear_mixture, hand_single_source_linear, hand_sqrt3_geometric,
    hand_supported_tiny_geometric, hand_underflow_geometric, is_error,
    normalize_matrix, permute_criteria, permute_sources, reference_topsis,
    scale_sources, split_source, to_f64,
)


class ReferenceTestCase(unittest.TestCase):
    def assertVecClose(self, actual, expected, tol="1e-90"):
        self.assertEqual(len(actual), len(expected))
        with mp.workdps(160):
            bound = mp.mpf(tol)
            for a, b in zip(actual, expected):
                self.assertLess(abs(mp.mpf(a) - mp.mpf(b)), bound, (a, b))

    def assertVecRelClose(self, actual, expected, tol="1e-80"):
        self.assertEqual(len(actual), len(expected))
        with mp.workdps(160):
            bound = mp.mpf(tol)
            for a, b in zip(actual, expected):
                self.assertLess(abs(mp.mpf(a) / mp.mpf(b) - 1), bound, (a, b))


class HandCases(ReferenceTestCase):
    def test_single_source_linear(self):
        case = hand_single_source_linear()
        r = case["result"]
        self.assertFalse(is_error(r))
        self.assertEqual(r["method"], "Linear")
        self.assertVecClose(r["weights"], case["expected_weights"])
        self.assertVecClose(r["normalized"], case["expected_weights"])
        self.assertEqual(r["coefficients"], [mp.mpf(1)])
        self.assertEqual(to_f64(r["weights"]), [float(1 / 3), 1 / 6, 0.5])

    def test_linear_mixture_hand_values(self):
        case = hand_linear_mixture()
        r = case["result"]
        self.assertFalse(is_error(r))
        self.assertVecClose(r["weights"], case["expected_weights"], "1e-15")
        self.assertVecClose(r["coefficients"], [mp.mpf("0.5")] * 2)
        self.assertVecClose(r["normalized"], case["sources"][0] + case["sources"][1],
                            "1e-15")

    def test_alpha_endpoints_midpoint_and_quarters(self):
        hand = hand_alpha_cases()
        sources = hand["sources"]
        for case in hand["cases"]:
            r = case["result"]
            self.assertFalse(is_error(r))
            self.assertEqual(r["method"], "Linear")
            self.assertVecClose(r["weights"], case["expected_weights"], "1e-15")
            alpha = case["alpha"]
            self.assertVecClose(r["coefficients"],
                                [mp.mpf(alpha), mp.mpf(1 - alpha)], "1e-90")
        # Endpoints equal direct single-source normalization.
        single_low = combine_weights_linear([sources[1]], [1.0])
        single_high = combine_weights_linear([sources[0]], [1.0])
        self.assertVecClose(hand["cases"][0]["result"]["weights"],
                            single_low["weights"], "1e-90")
        self.assertVecClose(hand["cases"][3]["result"]["weights"],
                            single_high["weights"], "1e-90")

    def test_geometric_sqrt3_analytic_and_endpoints(self):
        case = hand_sqrt3_geometric()
        r = case["result"]
        self.assertFalse(is_error(r))
        self.assertEqual(r["method"], "Geometric")
        self.assertVecClose(r["weights"], case["expected_weights"], "1e-90")
        with mp.workdps(160):
            root3 = mp.sqrt(3)
            self.assertLess(abs(r["weights"][1] / r["weights"][0] - root3),
                            mp.mpf("1e-90"))
        self.assertVecClose(r["normalized"], [mp.mpf("0.5"), mp.mpf("0.5"),
                                              mp.mpf("0.25"), mp.mpf("0.75")])
        low = combine_weights_geometric(case["sources"], [0.0, 1.0])
        high = combine_weights_geometric(case["sources"], [1.0, 0.0])
        self.assertVecClose(low["weights"], [mp.mpf("0.25"), mp.mpf("0.75")])
        self.assertVecClose(high["weights"], [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertEqual(low["coefficients"], [mp.mpf(0), mp.mpf(1)])
        self.assertEqual(high["coefficients"], [mp.mpf(1), mp.mpf(0)])

    def test_geometric_single_source_and_idempotence(self):
        r = combine_weights_geometric([[4.0, 1.0, 1.0]], [7.0])
        with mp.workdps(160):
            expected = [mp.mpf(2) / 3, mp.mpf(1) / 6, mp.mpf(1) / 6]
        self.assertVecClose(r["weights"], expected, "1e-90")
        same = [[0.2, 0.5, 0.3], [0.4, 1.0, 0.6], [3.2, 8.0, 4.8]]
        g = combine_weights_geometric(same, [0.2, 0.3, 0.5])
        self.assertLess(abs(g["weights"][0] / mp.mpf(0.2) - 1), mp.mpf("1e-15"))
        with mp.workdps(160):
            # The rows are exact powers-of-two copies; ratios are exactly equal.
            self.assertLess(abs(g["weights"][1] / g["weights"][0]
                                - mp.mpf(0.5) / mp.mpf(0.2)), mp.mpf("1e-90"))
            self.assertLess(abs(g["weights"][2] / g["weights"][0]
                                - mp.mpf(0.3) / mp.mpf(0.2)), mp.mpf("1e-90"))

    def test_constant_mask_hand_case(self):
        case = hand_constant_mask_topsis()
        r = case["result"]
        self.assertFalse(is_error(r))
        self.assertEqual(r["normalized"]["constant"], case["expected_constant"])
        self.assertVecClose(r["combined"]["coefficients"],
                            case["expected_coefficients"], "1e-90")
        self.assertVecClose(r["combined"]["normalized"],
                            case["expected_normalized"], "1e-14")
        self.assertVecClose(r["combined"]["weights"],
                            case["expected_weights"], "1e-14")
        self.assertEqual(r["combined"]["weights"][1], 0)
        self.assertEqual(r["evaluation"]["weights"][1], 0)
        self.assertVecClose(r["evaluation"]["weights"], case["expected_weights"],
                            "1e-14")
        manual = reference_topsis(r["normalized"]["values"], 3, 3,
                                  r["normalized"]["constant"],
                                  r["combined"]["weights"])
        self.assertVecClose(r["evaluation"]["scores"], manual["scores"], "1e-90")
        self.assertEqual(r["evaluation"]["ranks"], manual["ranks"])
        self.assertEqual(len(r["evaluation"]["ranks"]), 3)

    def test_constant_mask_geometric_shares_masking(self):
        case = hand_constant_mask_topsis()
        r = combined_topsis(case["rows"], case["cols"], case["values"],
                            case["directions"], case["sources"], "geometric",
                            case["coefficients"])
        self.assertFalse(is_error(r))
        self.assertEqual(r["combined"]["method"], "Geometric")
        self.assertEqual(r["normalized"]["constant"], [False, True, False])
        self.assertVecClose(r["combined"]["normalized"],
                            case["expected_normalized"], "1e-14")
        self.assertEqual(r["combined"]["weights"][1], 0)
        self.assertEqual(r["evaluation"]["weights"][1], 0)
        with mp.workdps(160):
            self.assertLess(abs(mp.fsum(r["combined"]["weights"]) - 1),
                            mp.mpf("1e-90"))
            self.assertLess(abs(mp.fsum(r["evaluation"]["weights"]) - 1),
                            mp.mpf("1e-90"))

    def test_two_by_two_hand_topsis_tie_and_ranking(self):
        tie = combined_topsis(2, 2, [0.0, 1.0, 1.0, 0.0],
                              ["Benefit", "Benefit"], [[1.0, 1.0]],
                              "linear", [1.0])
        self.assertFalse(is_error(tie))
        self.assertVecClose(tie["combined"]["weights"],
                            [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertVecClose(tie["evaluation"]["d_plus"],
                            [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertVecClose(tie["evaluation"]["d_minus"],
                            [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertVecClose(tie["evaluation"]["scores"],
                            [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertEqual(tie["evaluation"]["ranks"], [1, 1])

        masked = combined_topsis(2, 2, [0.0, 1.0, 1.0, 1.0],
                                 ["Benefit", "Cost"], [[1.0, 1.0]],
                                 "linear", [1.0])
        self.assertFalse(is_error(masked))
        self.assertEqual(masked["normalized"]["constant"], [False, True])
        self.assertEqual(masked["combined"]["weights"], [mp.mpf(1), mp.mpf(0)])
        self.assertEqual(masked["evaluation"]["weights"], [mp.mpf(1), mp.mpf(0)])
        self.assertVecClose(masked["evaluation"]["scores"],
                            [mp.mpf(0), mp.mpf(1)])
        self.assertEqual(masked["evaluation"]["ranks"], [2, 1])


class LinearProperties(ReferenceTestCase):
    def test_unnormalized_and_extreme_coefficients(self):
        sources = [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]]
        r = combine_weights_linear(sources, [2.0, 3.0, 5.0])
        with mp.workdps(160):
            coeff_expected = [mp.mpf(2) / 10, mp.mpf(3) / 10, mp.mpf(5) / 10]
            weight_expected = [mp.mpf(45) / 100, mp.mpf(55) / 100]
        self.assertVecClose(r["coefficients"], coeff_expected)
        self.assertVecClose(r["weights"], weight_expected)
        huge = combine_weights_linear(sources, [6e307, 9e307, 1.5e308])
        self.assertVecClose(huge["coefficients"], r["coefficients"], "1e-15")
        self.assertVecClose(huge["weights"], r["weights"], "1e-15")
        tiny = combine_weights_linear(sources, [6e-307, 9e-307, 1.5e-306])
        self.assertVecClose(tiny["coefficients"], r["coefficients"], "1e-15")
        self.assertVecClose(tiny["weights"], r["weights"], "1e-15")

    def test_source_scale_invariance_and_idempotence(self):
        base = [[0.2, 0.5, 0.3], [0.6, 0.1, 0.3]]
        scaled = scale_sources(base, [8.0, 64.0])
        a = combine_weights_linear(base, [0.25, 0.75])
        b = combine_weights_linear(scaled, [0.25, 0.75])
        self.assertVecClose(a["weights"], b["weights"])
        self.assertVecClose(a["normalized"], b["normalized"])
        single = combine_weights_linear([base[0]], [1.0])
        same = [[x * f for x in base[0]] for f in (1.0, 4.0, 32.0)]
        c = combine_weights_linear(same, [1.0, 2.0, 3.0])
        self.assertVecClose(c["weights"], single["weights"])
        self.assertVecClose(c["weights"], c["normalized"][:3])
        self.assertVecClose(c["normalized"], single["normalized"] + single["normalized"] + single["normalized"])

    def test_convex_hull(self):
        sources = [[0.9, 0.05, 0.05], [0.1, 0.8, 0.1],
                   [0.2, 0.2, 0.6], [0.4, 0.4, 0.2]]
        r = combine_weights_linear(sources, [1.0, 2.0, 3.0, 4.0])
        self.assertTrue(convex_hull_holds(r))
        with mp.workdps(160):
            self.assertLess(abs(mp.fsum(r["weights"]) - 1), mp.mpf("1e-90"))
            # coefficients [1,2,3,4] normalized -> [.1,.2,.3,.4]
            self.assertVecClose(r["weights"],
                                [0.9 * 0.1 + 0.1 * 0.2 + 0.2 * 0.3 + 0.4 * 0.4,
                                 0.05 * 0.1 + 0.8 * 0.2 + 0.2 * 0.3 + 0.4 * 0.4,
                                 0.05 * 0.1 + 0.1 * 0.2 + 0.6 * 0.3 + 0.2 * 0.4],
                                "1e-15")

    def test_zero_coefficient_row_is_ignored_but_normalized(self):
        sources = [[0.5, 0.5], [0.2, 0.8]]
        r = combine_weights_linear(sources, [1.0, 0.0])
        self.assertVecClose(r["weights"], [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertEqual(r["coefficients"], [mp.mpf(1), mp.mpf(0)])
        # Zero-coefficient source rows are still reported normalized.
        self.assertVecClose(r["normalized"],
                            [mp.mpf("0.5"), mp.mpf("0.5"),
                             mp.mpf("0.2"), mp.mpf("0.8")], "1e-15")

    def test_linear_disjoint_support_succeeds(self):
        r = combine_weights_linear([[1.0, 0.0], [0.0, 1.0]], [1.0, 1.0])
        self.assertFalse(is_error(r))
        self.assertVecClose(r["weights"], [mp.mpf("0.5"), mp.mpf("0.5")])
        self.assertVecClose(r["normalized"], [mp.mpf(1), mp.mpf(0),
                                              mp.mpf(0), mp.mpf(1)])


class GeometricProperties(ReferenceTestCase):
    def test_shared_support_and_zero_coefficients(self):
        r = combine_weights_geometric([[0.4, 0.0, 0.6], [0.5, 0.25, 0.0]],
                                      [0.5, 0.5])
        self.assertFalse(is_error(r))
        self.assertEqual(r["weights"][1], 0)
        self.assertEqual(r["weights"][2], 0)
        self.assertVecClose([r["weights"][0]], [mp.mpf(1)])
        both_zero = combine_weights_geometric([[0.0, 1.0], [0.0, 2.0]],
                                              [1.0, 3.0])
        self.assertEqual(both_zero["weights"], [mp.mpf(0), mp.mpf(1)])
        zero_row = combine_weights_geometric([[1.0, 0.0], [0.0, 0.0]],
                                             [1.0, 0.0])
        self.assertEqual(zero_row["weights"], [mp.mpf(1), mp.mpf(0)])
        self.assertEqual(zero_row["coefficients"], [mp.mpf(1), mp.mpf(0)])
        self.assertEqual(zero_row["normalized"],
                         [mp.mpf(1), mp.mpf(0), mp.mpf(0), mp.mpf(0)])
        disjoint = combine_weights_geometric([[0.0, 1.0], [1.0, 0.0]],
                                             [0.0, 1.0])
        self.assertEqual(disjoint["weights"], [mp.mpf(1), mp.mpf(0)])

    def test_no_common_support_and_empty_positive_source(self):
        r = combine_weights_geometric([[1.0, 0.0], [0.0, 1.0]], [1.0, 1.0])
        self.assertEqual(r["error"], "WeightingError.NoCommonSupport")
        empty = combine_weights_geometric([[1.0, 0.0], [0.0, 0.0]], [1.0, 1.0])
        self.assertEqual(empty["error"], "WeightingError.ZeroSourceSum")
        self.assertEqual(empty["source"], 1)

    def test_underflow_distinguishes_positive_from_structural_zero(self):
        case = hand_underflow_geometric()
        r = case["result"]
        self.assertFalse(is_error(r))
        self.assertVecClose(r["weights"], [mp.mpf("0.5"), mp.mpf("0.5")], "1e-90")
        self.assertEqual(to_f64(r["weights"]), [0.5, 0.5])
        # A supported tiny weight remains strictly positive at high precision.
        tiny_case = hand_supported_tiny_geometric()
        tiny_r = tiny_case["result"]
        self.assertFalse(is_error(tiny_r))
        with mp.workdps(160):
            self.assertGreater(tiny_r["weights"][3], 0)
            self.assertLess(abs(tiny_r["weights"][3]
                                / tiny_case["expected_tiny_hp"] - 1),
                            mp.mpf("1e-80"))
            self.assertLess(abs(tiny_r["weights"][0] - mp.mpf(1) / 3),
                            mp.mpf("1e-80"))
        self.assertEqual(to_f64(tiny_r["weights"])[3], 0.0)
        # Structural zeros are exactly zero at high precision.
        structural = combine_weights_geometric([[0.4, 0.0, 0.6], [0.5, 0.25, 0.0]],
                                               [0.5, 0.5])
        self.assertEqual(structural["weights"][1], 0)
        self.assertEqual(structural["weights"][2], 0)
        # Linear tiny normalized entry can round to zero in f64 but stays positive here.
        linear = combine_weights_linear([[MIN_SUBNORMAL, 1e300]], [1.0])
        self.assertFalse(is_error(linear))
        with mp.workdps(160):
            self.assertGreater(linear["weights"][0], 0)
            self.assertLess(abs(linear["weights"][1] - 1), mp.mpf("1e-80"))
        self.assertEqual(to_f64(linear["weights"])[0], 0.0)

    def test_analytic_log_ratio_with_extreme_raw(self):
        tiny = 1e-300
        r = combine_weights_geometric([[tiny, 1.0], [1.0, 1.0]], [0.5, 0.5])
        self.assertFalse(is_error(r))
        with mp.workdps(160):
            expected_ratio = mp.sqrt(mp.mpf(tiny))
            self.assertLess(abs(r["weights"][0] / r["weights"][1]
                                / expected_ratio - 1), mp.mpf("1e-85"))
            expected_w0 = expected_ratio / (1 + expected_ratio)
            self.assertLess(abs(r["weights"][0] / expected_w0 - 1),
                            mp.mpf("1e-85"))
        self.assertGreater(to_f64(r["weights"])[0], 0.0)

    def test_geometric_permutation_split_and_scale_identities(self):
        sources = [[0.6, 0.2, 0.2], [0.1, 0.7, 0.2], [0.3, 0.3, 0.4]]
        coefficients = [1.0, 2.0, 3.0]
        for method in ("linear", "geometric"):
            base = combine_weights(sources, method, coefficients)
            order = [2, 0, 1]
            ps, pc = permute_sources(sources, coefficients, order)
            perm = combine_weights(ps, method, pc)
            self.assertVecClose(perm["weights"], base["weights"])
            pcri = permute_criteria(sources, [2, 0, 1])
            crit = combine_weights(pcri, method, coefficients)
            self.assertVecClose(crit["weights"],
                                [base["weights"][2], base["weights"][0],
                                 base["weights"][1]])
            for k in range(3):
                self.assertVecClose(crit["normalized"][k * 3:k * 3 + 3],
                                    [base["normalized"][k * 3 + 2],
                                     base["normalized"][k * 3 + 0],
                                     base["normalized"][k * 3 + 1]])
            scaled = scale_sources(sources, [8.0, 0.25, 32.0])
            sres = combine_weights(scaled, method, coefficients)
            self.assertVecClose(sres["weights"], base["weights"])
            self.assertVecClose(sres["normalized"], base["normalized"])

        two_sources = [[0.3, 0.5, 0.2], [0.6, 0.1, 0.3]]
        for method in ("linear", "geometric"):
            base = combine_weights(two_sources, method, [0.4, 0.6])
            split_s, split_c = split_source(two_sources, [0.4, 0.6], 0, [0.1, 0.3])
            split = combine_weights(split_s, method, split_c)
            self.assertVecClose(split["weights"], base["weights"], "1e-14")
            with mp.workdps(160):
                split_expected = [mp.mpf("0.1"), mp.mpf("0.3"), mp.mpf("0.6")]
            self.assertVecClose(split["coefficients"], split_expected, "1e-14")


class CombinedTopsisProperties(ReferenceTestCase):
    def test_constant_positions_and_added_criterion(self):
        small_values = [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
        small_dirs = ["Benefit", "Cost"]
        small_sources = [[0.6, 0.4], [0.3, 0.7]]
        coefficients = [0.25, 0.75]
        variants = {
            "first": ([7.0, 60.0, 100.0, 7.0, 75.0, 130.0, 7.0, 90.0, 140.0],
                      ["Benefit", "Benefit", "Cost"],
                      [[0.9, 0.6, 0.4], [0.5, 0.3, 0.7]]),
            "middle": ([60.0, 7.0, 100.0, 75.0, 7.0, 130.0, 90.0, 7.0, 140.0],
                       ["Benefit", "Benefit", "Cost"],
                       [[0.6, 0.9, 0.4], [0.3, 0.5, 0.7]]),
            "last": ([60.0, 100.0, 7.0, 75.0, 130.0, 7.0, 90.0, 140.0, 7.0],
                     ["Benefit", "Cost", "Benefit"],
                     [[0.6, 0.4, 0.9], [0.3, 0.7, 0.5]]),
        }
        for method in ("linear", "geometric"):
            base = combined_topsis(3, 2, small_values, small_dirs,
                                   small_sources, method, coefficients)
            self.assertFalse(is_error(base))
            for position, (values, dirs, sources) in variants.items():
                big = combined_topsis(3, 3, values, dirs, sources, method,
                                      coefficients)
                self.assertFalse(is_error(big), (method, position))
                # constant column is the one whose value repeats across rows (7.0)
                const = [j for j in range(3) if all(
                    values[i * 3 + j] == 7.0 for i in range(3))]
                self.assertEqual(len(const), 1, (method, position))
                const_index = const[0]
                active = [j for j in range(3) if j != const_index]
                self.assertEqual(big["normalized"]["constant"][const_index], True)
                self.assertEqual(big["combined"]["weights"][const_index], 0)
                self.assertEqual(big["evaluation"]["weights"][const_index], 0)
                for x_index, a_index in zip(active, [0, 1]):
                    self.assertLess(
                        abs(big["combined"]["weights"][x_index]
                            - base["combined"]["weights"][a_index]),
                        mp.mpf("1e-14"))
                    self.assertLess(
                        abs(big["evaluation"]["weights"][x_index]
                            - base["evaluation"]["weights"][a_index]),
                        mp.mpf("1e-14"))
                self.assertVecClose(big["evaluation"]["scores"],
                                    base["evaluation"]["scores"], "1e-13")
                self.assertEqual(big["evaluation"]["ranks"],
                                 base["evaluation"]["ranks"])

    def test_endpoints_equal_single_source_topsis(self):
        rows, cols = 4, 3
        values = [87.0, 36.0, 99.4, 94.0, 47.0, 99.7,
                  81.0, 32.0, 98.9, 90.0, 43.0, 99.9]
        dirs = ["Benefit", "Cost", "Benefit"]
        sources = [[0.5, 0.2, 0.3], [0.1, 0.6, 0.3]]
        for method in ("linear", "geometric"):
            single = {}
            for k in range(2):
                single[k] = combined_topsis(rows, cols, values, dirs,
                                            [sources[k]], method, [1.0])
            low = combined_topsis(rows, cols, values, dirs, sources, method,
                                  [0.0, 1.0])
            high = combined_topsis(rows, cols, values, dirs, sources, method,
                                   [1.0, 0.0])
            for combined, k in ((low, 1), (high, 0)):
                self.assertFalse(is_error(combined))
                self.assertVecClose(combined["combined"]["weights"],
                                    single[k]["combined"]["weights"], "1e-30")
                self.assertVecClose(combined["evaluation"]["weights"],
                                    single[k]["evaluation"]["weights"], "1e-30")
                self.assertVecClose(combined["evaluation"]["d_plus"],
                                    single[k]["evaluation"]["d_plus"], "1e-30")
                self.assertVecClose(combined["evaluation"]["d_minus"],
                                    single[k]["evaluation"]["d_minus"], "1e-30")
                self.assertVecClose(combined["evaluation"]["scores"],
                                    single[k]["evaluation"]["scores"], "1e-30")
                self.assertEqual(combined["evaluation"]["ranks"],
                                 single[k]["evaluation"]["ranks"])

    def test_zero_coefficient_masks_source_with_no_active_weight(self):
        rows, cols = 3, 2
        values = [1.0, 5.0, 2.0, 5.0, 4.0, 5.0]
        dirs = ["Benefit", "Cost"]
        sources = [[0.0, 1.0], [0.5, 0.5]]
        for method in ("linear", "geometric"):
            bad = combined_topsis(rows, cols, values, dirs, sources, method,
                                  [0.5, 0.5])
            self.assertEqual(bad["error"], "WeightingError.ZeroSourceSum")
            self.assertEqual(bad["source"], 0)
            ok = combined_topsis(rows, cols, values, dirs, sources, method,
                                 [0.0, 1.0])
            self.assertFalse(is_error(ok))
            self.assertEqual(ok["combined"]["weights"], [mp.mpf(1), mp.mpf(0)])
            self.assertEqual(ok["evaluation"]["weights"], [mp.mpf(1), mp.mpf(0)])
            self.assertEqual(ok["evaluation"]["ranks"], [3, 2, 1])
            self.assertVecClose(ok["evaluation"]["scores"],
                                [mp.mpf(0), mp.mpf(1) / 3, mp.mpf(1)], "1e-14")
            only = combined_topsis(rows, cols, values, dirs, [[0.5, 0.5]],
                                   method, [1.0])
            self.assertVecClose(ok["evaluation"]["scores"],
                                only["evaluation"]["scores"], "1e-90")

    def test_duplicate_rows_tie_competition_ranking(self):
        values = [1.0, 5.0, 2.0, 5.0, 4.0, 5.0, 2.0, 5.0]
        dirs = ["Benefit", "Cost"]
        sources = [[0.7, 0.3], [0.2, 0.8]]
        for method in ("linear", "geometric"):
            r = combined_topsis(4, 2, values, dirs, sources, method, [0.4, 0.6])
            self.assertFalse(is_error(r))
            self.assertEqual(r["evaluation"]["ranks"], [4, 2, 1, 2])
            self.assertEqual(r["evaluation"]["scores"][1],
                             r["evaluation"]["scores"][3])

    def test_competition_rank_threshold(self):
        with mp.workdps(160):
            scores = [mp.mpf("0.9"), mp.mpf("0.9") - mp.mpf("5e-13"),
                      mp.mpf("0.9") - mp.mpf("2e-12")]
        self.assertEqual(competition_ranks(scores), [1, 1, 3])
        self.assertEqual(competition_ranks([0.2, 0.5, 0.5, 0.9]),
                         [4, 2, 2, 1])
        self.assertEqual(competition_ranks([1.0, 1.0, 1.0]), [1, 1, 1])
        self.assertEqual(competition_ranks([0.5, 0.4, 0.3]), [1, 2, 3])

    def test_decision_affine_invariance(self):
        rows, cols = 4, 3
        base_values = [12.0, -5.0, 4.0, 30.0, 8.0, 9.0,
                       -2.0, 0.0, 1.0, 17.0, 3.0, 7.0]
        dirs = ["Benefit", "Cost", "Benefit"]
        sources = [[0.6, 0.3, 0.1], [0.2, 0.5, 0.3], [0.4, 0.4, 0.2]]
        coefficients = [1.0, 2.0, 3.0]
        scales = [2.0, 0.5, 4.0]
        shifts = [4.0, -6.0, 2.0]
        transformed = affine_decision_columns(rows, cols, base_values, scales, shifts)
        for method in ("linear", "geometric"):
            a = combined_topsis(rows, cols, base_values, dirs, sources, method,
                                coefficients)
            b = combined_topsis(rows, cols, transformed, dirs, sources, method,
                                coefficients)
            self.assertFalse(is_error(a))
            self.assertFalse(is_error(b))
            self.assertVecClose(a["normalized"]["values"],
                                b["normalized"]["values"], "1e-12")
            self.assertVecClose(a["combined"]["weights"],
                                b["combined"]["weights"], "1e-90")
            self.assertVecClose(a["evaluation"]["scores"],
                                b["evaluation"]["scores"], "1e-12")
            self.assertEqual(a["evaluation"]["ranks"], b["evaluation"]["ranks"])

    def test_wide_and_tall_shapes(self):
        # K=2, M=10 wide source matrix.
        sources = []
        for k, base in enumerate((0.3, 0.7)):
            row = [base + 0.1 * j for j in range(10)]
            row[3] = 0.0 if k == 1 else row[3]  # still shares support on col 0
            sources.append(row)
        for method in ("linear", "geometric"):
            r = combine_weights(sources, method, [1.0, 3.0])
            self.assertFalse(is_error(r))
            self.assertEqual(len(r["weights"]), 10)
            with mp.workdps(160):
                self.assertLess(abs(mp.fsum(r["weights"]) - 1), mp.mpf("1e-80"))
        # Tall decision matrix with 12 rows.
        rows, cols = 12, 2
        values = []
        for i in range(rows):
            values.extend([float(i * 3 + 1), 5.0])
        dirs = ["Benefit", "Cost"]
        r = combined_topsis(rows, cols, values, dirs, [[0.5, 0.5]], "linear", [1.0])
        self.assertFalse(is_error(r))
        self.assertEqual(len(r["evaluation"]["ranks"]), 12)
        self.assertEqual(r["evaluation"]["ranks"][0], 12)
        self.assertEqual(r["evaluation"]["ranks"][-1], 1)


class ErrorContracts(ReferenceTestCase):
    def test_weight_and_coefficient_errors(self):
        nan = float("nan")
        inf = float("inf")
        cases = [
            (combine_weights_linear([], [1.0]), "WeightingError.NoSources", {}),
            (combine_weights_linear([[], []], [1.0, 1.0]),
             "WeightingError.NoCriteria", {}),
            (combine_weights_linear([[1.0, 2.0], [3.0]], [1.0, 1.0]),
             "WeightingError.ShapeMismatch", {}),
            (combine_weights_linear([[1.0, 2.0], [3.0, 4.0]], [1.0]),
             "WeightingError.CoefficientCount", {}),
            (combine_weights_linear([[1.0, 2.0], [3.0, nan]], [1.0, 0.0]),
             "WeightingError.NonFiniteWeight", {"source": 1, "col": 1}),
            (combine_weights_geometric([[1.0, 2.0], [-3.0, 1.0]], [0.0, 1.0]),
             "WeightingError.NegativeWeight", {"source": 1, "col": 0}),
            (combine_weights_linear([[1.0, 2.0], [3.0, 4.0]], [1.0, inf]),
             "WeightingError.NonFiniteCoefficient", {"index": 1}),
            (combine_weights_linear([[1.0, 2.0], [3.0, 4.0]], [1.0, nan]),
             "WeightingError.NonFiniteCoefficient", {"index": 1}),
            (combine_weights_geometric([[1.0, 2.0], [3.0, 4.0]], [1.0, -0.5]),
             "WeightingError.NegativeCoefficient", {"index": 1}),
            (combine_weights_linear([[1.0, 2.0], [3.0, 4.0]], [0.0, 0.0]),
             "WeightingError.ZeroCoefficientSum", {}),
            (combine_weights_linear([[1.0, 2.0], [3.0, 4.0]], [1e308, 1e-308]),
             "WeightingError.UnrepresentableCoefficient", {"index": 1}),
            (combine_weights_linear([[0.0, 0.0], [1.0, 2.0]], [0.5, 0.5]),
             "WeightingError.ZeroSourceSum", {"source": 0}),
            (combine_weights_geometric([[0.0, 0.0], [1.0, 2.0]], [0.5, 0.5]),
             "WeightingError.ZeroSourceSum", {"source": 0}),
            (combine_weights_geometric([[1.0, 0.0], [0.0, 1.0]], [1.0, 1.0]),
             "WeightingError.NoCommonSupport", {}),
        ]
        for result, error, params in cases:
            self.assertEqual(result.get("error"), error, result)
            for key, value in params.items():
                self.assertEqual(result[key], value, (result, key))

    def test_alpha_validation_and_priority(self):
        two = [[0.5, 0.3, 0.2], [0.1, 0.6, 0.3]]
        for alpha in (-0.001, 1.001, float("nan"), float("inf")):
            r = combine_weights_alpha(two, alpha)
            self.assertEqual(r["error"], "WeightingError.InvalidAlpha", alpha)
        one = combine_weights_alpha([[1.0, 2.0, 3.0]], 0.5)
        self.assertEqual(one["error"], "WeightingError.SourceCount")
        three = combine_weights_alpha([[1.0, 2.0], [0.0, 1.0], [0.5, 0.5]],
                                      2.0)
        self.assertEqual(three["error"], "WeightingError.SourceCount")
        # Weight matrix structure is checked before source count and alpha.
        bad_matrix = combine_weights_alpha([[1.0, 2.0], [-1.0, 1.0]], 2.0)
        self.assertEqual(bad_matrix["error"], "WeightingError.NegativeWeight")
        self.assertEqual((bad_matrix["source"], bad_matrix["col"]), (1, 0))

    def test_matrix_normalization_errors(self):
        good_sources = [[0.5, 0.5]]
        cases = [
            (combined_topsis(1, 2, [1.0, 2.0], ["Benefit", "Cost"],
                             good_sources, "linear", [1.0]),
             "MatrixError.TooFewRows", {}),
            (combined_topsis(2, 0, [], [], [[], []], "linear", [1.0]),
             "MatrixError.NoColumns", {}),
            (combined_topsis(2, 2, [1.0, 2.0, 3.0], ["Benefit", "Cost"],
                             good_sources, "linear", [1.0]),
             "MatrixError.ShapeMismatch", {}),
            (combined_topsis(2, 2, [1.0, 2.0, 3.0, 4.0], ["Benefit"],
                             good_sources, "linear", [1.0]),
             "MatrixError.DirectionMismatch", {}),
            (combined_topsis(2, 2, [1.0, 2.0, 3.0, float("nan")],
                             ["Benefit", "Cost"], good_sources, "linear", [1.0]),
             "MatrixError.NonFinite", {"row": 1, "col": 1}),
            (combined_topsis(2, 2, [1.0, 1e308, 2.0, -1e308],
                             ["Benefit", "Cost"], good_sources, "linear", [1.0]),
             "MatrixError.RangeOverflow", {"col": 1}),
            (normalize_matrix(2, 2, [1.0, 2.0, 1.0, 2.0],
                              ["Benefit", "Cost"]),
             "MatrixError.NoVariation", {}),
        ]
        for result, error, params in cases:
            self.assertEqual(result.get("error"), error, result)
            for key, value in params.items():
                self.assertEqual(result[key], value, (result, key))

    def test_combined_topsis_error_priority(self):
        # MatrixError precedes WeightingError even with an invalid source matrix.
        flat = combined_topsis(2, 2, [5.0, 7.0, 5.0, 7.0], ["Benefit", "Cost"],
                               [[1.0, -1.0], [1.0, 1.0]], "linear", [1.0, 1.0])
        self.assertEqual(flat["error"], "MatrixError.NoVariation")
        # check_weight_matrix precedes CriteriaMismatch.
        mismatch_weight = combined_topsis(2, 2, [1.0, 2.0, 3.0, 4.0],
                                          ["Benefit", "Benefit"],
                                          [[1.0, -1.0, 2.0]], "linear", [1.0])
        self.assertEqual(mismatch_weight["error"], "WeightingError.NegativeWeight")
        self.assertEqual(mismatch_weight["col"], 1)
        # CriteriaMismatch precedes coefficient validation.
        mismatch = combined_topsis(2, 2, [1.0, 2.0, 3.0, 4.0],
                                   ["Benefit", "Benefit"],
                                   [[0.2, 0.3, 0.5]], "linear", [1.0, 2.0])
        self.assertEqual(mismatch["error"], "WeightingError.CriteriaMismatch")
        # Coefficient validation precedes aggregation errors.
        bad_coeff = combined_topsis(2, 2, [1.0, 2.0, 3.0, 4.0],
                                    ["Benefit", "Benefit"],
                                    [[1.0, 2.0], [0.0, 0.0]], "linear", [1.0])
        self.assertEqual(bad_coeff["error"], "WeightingError.CoefficientCount")
        # Constant masking can empty a participating source.
        masked = combined_topsis(3, 2, [1.0, 5.0, 2.0, 5.0, 4.0, 5.0],
                                 ["Benefit", "Cost"],
                                 [[0.0, 1.0], [0.5, 0.5]], "linear", [0.5, 0.5])
        self.assertEqual(masked["error"], "WeightingError.ZeroSourceSum")
        self.assertEqual(masked["source"], 0)
        # Geometric common support after masking.
        disjoint = combined_topsis(3, 2, [1.0, 10.0, 2.0, 20.0, 3.0, 30.0],
                                   ["Benefit", "Cost"],
                                   [[1.0, 0.0], [0.0, 1.0]], "geometric",
                                   [1.0, 1.0])
        self.assertEqual(disjoint["error"], "WeightingError.NoCommonSupport")


class ExtremeRange(ReferenceTestCase):
    def test_cross_products(self):
        for digits in (720, 900):
            with mp.workdps(digits):
                for a, b, c, d in (
                        (MIN_SUBNORMAL, 1.5, 1., MIN_SUBNORMAL),
                        (1e-300, 1.5e23, 1e23, 1e-300),
                        (1e-300, 1.5e23, 1.5e23, 1.01e-300)):
                    left = mp.sqrt(mp.mpf(a) * c)
                    right = mp.sqrt(mp.mpf(b) * d)
                    expected = [left / (left + right), right / (left + right)]
                    result = combine_weights_geometric([[a, b], [c, d]], [1., 1.], digits)
                    self.assertVecClose(result["weights"], expected, "1e-700")
                    self.assertEqual(to_f64(result["weights"]), to_f64(expected))

    def test_subnormal_rounding(self):
        with mp.workdps(720):
            x = mp.mpf(MIN_SUBNORMAL)
            # Distinguish exact halfway from an increment lost in a
            # prematurely rounded 53-bit significand.
            self.assertEqual(to_f64([x / 2, x / 2 + x*x, 3*x / 2, 3*x / 2 - x*x]),
                             [0., MIN_SUBNORMAL, 2 * MIN_SUBNORMAL, MIN_SUBNORMAL])
        for digits in (720, 900):
            for k in (2, 3, 4, 8, 16):
                result = combine_weights_linear([[MIN_SUBNORMAL, 1.]] * k,
                                                [1.] * k, digits)
                self.assertEqual(to_f64(result["weights"]), [MIN_SUBNORMAL, 1.])

    def test_coefficient_representability(self):
        rows = [[1., 0.], [0., 1.], [0., 1.]]
        ok = combine_weights_linear(rows, [MIN_SUBNORMAL, .75, .75], 720)
        self.assertEqual(to_f64(ok["weights"]), [MIN_SUBNORMAL, 1.])
        bad = combine_weights_linear(rows, [MIN_SUBNORMAL, 1., 1.], 720)
        self.assertEqual(bad["error"], "WeightingError.UnrepresentableCoefficient")


class PrecisionAndGate(ReferenceTestCase):
    def test_precision_and_types(self):
        case = hand_sqrt3_geometric()
        r = case["result"]
        with mp.workdps(160):
            root3 = mp.sqrt(3)
            self.assertLess(abs(r["weights"][0] * (1 + root3) - 1),
                            mp.mpf("1e-100"))
        self.assertTrue(all(isinstance(x, mp.mpf) for x in r["weights"]))
        self.assertTrue(all(isinstance(x, float) for x in to_f64(r["weights"])))
        same_f64 = to_f64(hand_linear_mixture()["result"]["weights"])
        self.assertEqual(len(same_f64), 3)
        # Precision is stable far beyond 80 digits.
        big = combine_weights_linear(
            [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]],
            [6e307, 9e307, 1.5e308])
        with mp.workdps(160):
            self.assertLess(abs(big["weights"][0] - mp.mpf("0.45")),
                            mp.mpf("1e-15"))

    def test_ahp_checked_weights_gate(self):
        passed = ahp_checked_weights("Passed", [0.2, 0.5, 0.3])
        self.assertFalse(is_error(passed))
        self.assertVecClose(passed["weights"],
                            [mp.mpf("0.2"), mp.mpf("0.5"), mp.mpf("0.3")],
                            "1e-90")
        not_applicable = ahp_checked_weights("NotApplicable", [0.5, 0.5])
        self.assertFalse(is_error(not_applicable))
        failed = ahp_checked_weights("Failed", [0.2, 0.5, 0.3])
        self.assertEqual(failed["error"], "AhpError.Inconsistent")


if __name__ == "__main__":
    unittest.main()
