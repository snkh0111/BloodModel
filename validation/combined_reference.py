"""Independent high-precision reference for multi-source weighting and combined TOPSIS.

Every numeric decision is computed with mpmath at 110 decimal digits (>= 80).
The module never imports or mechanically translates Blood code; it implements
the mathematical contract directly:

* coefficient normalization rejects non-finite/negative coefficients, scales by
  the peak and rejects strictly positive coefficients that would round to zero
  in binary64;
* linear pooling normalizes every source independently over active criteria and
  forms the convex combination without a second normalization;
* geometric pooling works in log space from the raw weights, requires common
  support from every participating source, and normalizes exp(L - max L);
* combined TOPSIS masks constant columns per participating source before the
  per-source normalization, aggregates, then renormalizes effective weights on
  non-constant columns for ideal distances, scores and competition ranks
  (1e-12 tie threshold).

Numeric outputs are high-precision mpmath.mpf values; to_f64 lowers vectors to
binary64 for comparison while the high-precision values drive error statistics.
"""

from __future__ import annotations

import math

from mpmath import mp

DIGITS = 110
# Binary64 value of the 1e-12 tie threshold used by competition ranking.
TIE_TOLERANCE = 1e-12
MIN_SUBNORMAL = math.ldexp(1.0, -1074)  # 5e-324, bit pattern 1


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def _err(family, variant, **params):
    result = {"error": f"{family}.{variant}"}
    result.update(params)
    return result


def is_error(result):
    return isinstance(result, dict) and "error" in result


def to_f64(values):
    """Lower an mpf (or sequence of mpf) to binary64 for assertions."""
    if isinstance(values, (list, tuple)):
        return [float(x) for x in values]
    return float(values)


def _canonical_method(method):
    text = str(method).lower()
    if text == "linear":
        return "linear"
    if text == "geometric":
        return "geometric"
    raise ValueError(f"unknown aggregation method: {method!r}")


def _is_cost(direction):
    if isinstance(direction, str):
        return direction.lower() == "cost"
    return bool(direction)


# ---------------------------------------------------------------------------
# structural checks
# ---------------------------------------------------------------------------

def check_weight_matrix(sources):
    """Validate a list of K source rows with M criteria.

    Returns None when valid, otherwise an error dictionary.  Mirrors the
    contract: structure is checked for every source, including rows whose
    coefficient will later be zero.  Ragged rows are ShapeMismatch.
    """
    k = len(sources)
    if k == 0:
        return _err("WeightingError", "NoSources")
    m = len(sources[0])
    if m == 0:
        return _err("WeightingError", "NoCriteria")
    for row in sources:
        if len(row) != m:
            return _err("WeightingError", "ShapeMismatch")
    for i, row in enumerate(sources):
        for j, x in enumerate(row):
            if not math.isfinite(x):
                return _err("WeightingError", "NonFiniteWeight", source=i, col=j)
            if x < 0.0:
                return _err("WeightingError", "NegativeWeight", source=i, col=j)
    return None


def normalize_coefficients(coefficients, count, digits=DIGITS):
    """Normalize K coefficients to simplex shares with f64 representability guard."""
    coeffs = list(coefficients)
    if len(coeffs) != count:
        return _err("WeightingError", "CoefficientCount")
    peak = 0.0
    for i, c in enumerate(coeffs):
        if not math.isfinite(c):
            return _err("WeightingError", "NonFiniteCoefficient", index=i)
        if c < 0.0:
            return _err("WeightingError", "NegativeCoefficient", index=i)
        if c > peak:
            peak = c
    if peak == 0.0:
        return _err("WeightingError", "ZeroCoefficientSum")
    # Representability is an IEEE binary64 semantic question: a strictly
    # positive coefficient whose normalized share rounds to 0 must be rejected.
    # This is the only float arithmetic used here and it decides an error state,
    # never a numeric result.
    scaled = [c / peak for c in coeffs]
    total_f = math.fsum(scaled)
    if total_f <= 0.0 or not math.isfinite(total_f):
        return _err("WeightingError", "NumericFailure")
    for i, c in enumerate(coeffs):
        if c > 0.0 and scaled[i] / total_f == 0.0:
            return _err("WeightingError", "UnrepresentableCoefficient", index=i)
    with mp.workdps(digits):
        exact = [mp.mpf(c) for c in coeffs]
        total = mp.fsum(exact)
        alpha = [c / total for c in exact]
    return {"coefficients": alpha}


# ---------------------------------------------------------------------------
# linear aggregation
# ---------------------------------------------------------------------------

def _aggregate(sources, alpha, method, active, digits=DIGITS):
    k_total = len(sources)
    m = len(sources[0])
    participating = [a > 0 for a in alpha]
    with mp.workdps(digits):
        normalized = [mp.mpf(0)] * (k_total * m)
        weights = [mp.mpf(0)] * m
        if method == "linear":
            for k in range(k_total):
                row = sources[k]
                peak = 0.0
                for j in range(m):
                    if active[j] and row[j] > peak:
                        peak = row[j]
                if peak == 0.0:
                    if participating[k]:
                        return _err("WeightingError", "ZeroSourceSum", source=k)
                    continue
                total = mp.fsum(mp.mpf(row[j]) if active[j] else mp.mpf(0)
                                for j in range(m))
                if total <= 0 or not mp.isfinite(total):
                    return _err("WeightingError", "NumericFailure")
                for j in range(m):
                    if active[j]:
                        normalized[k * m + j] = mp.mpf(row[j]) / total
            for j in range(m):
                if not active[j]:
                    continue
                w = mp.fsum(alpha[k] * normalized[k * m + j]
                            for k in range(k_total) if participating[k])
                if w < 0 or not mp.isfinite(w):
                    return _err("WeightingError", "NumericFailure")
                weights[j] = w
        elif method == "geometric":
            logs = [mp.mpf(0)] * (k_total * m)
            for k in range(k_total):
                row = sources[k]
                peak = 0.0
                for j in range(m):
                    if active[j] and row[j] > peak:
                        peak = row[j]
                if peak == 0.0:
                    if participating[k]:
                        return _err("WeightingError", "ZeroSourceSum", source=k)
                    continue
                total = mp.fsum(mp.mpf(row[j]) if active[j] else mp.mpf(0)
                                for j in range(m))
                if total <= 0 or not mp.isfinite(total):
                    return _err("WeightingError", "NumericFailure")
                ln_total = mp.log(total)
                for j in range(m):
                    if active[j] and row[j] > 0.0:
                        x = mp.mpf(row[j])
                        logs[k * m + j] = mp.log(x) - ln_total
                        normalized[k * m + j] = x / total
            # Common support: every participating source must have raw > 0.
            supported = [False] * m
            any_supported = False
            for j in range(m):
                if not active[j]:
                    continue
                ok = True
                for k in range(k_total):
                    if participating[k] and sources[k][j] == 0.0:
                        ok = False
                        break
                supported[j] = ok
                if ok:
                    any_supported = True
            if not any_supported:
                return _err("WeightingError", "NoCommonSupport")
            log_g = [mp.mpf(0)] * m
            peak_l = None
            for j in range(m):
                if not supported[j]:
                    continue
                value = mp.fsum(alpha[k] * logs[k * m + j]
                                for k in range(k_total) if participating[k])
                if not mp.isfinite(value):
                    return _err("WeightingError", "NumericFailure")
                log_g[j] = value
                if peak_l is None or value > peak_l:
                    peak_l = value
            raw = [mp.mpf(0)] * m
            for j in range(m):
                if supported[j]:
                    raw[j] = mp.exp(log_g[j] - peak_l)
            total = mp.fsum(raw[j] for j in range(m) if supported[j])
            if total <= 0 or not mp.isfinite(total):
                return _err("WeightingError", "NumericFailure")
            for j in range(m):
                if supported[j]:
                    weights[j] = raw[j] / total
        else:
            raise ValueError(f"unknown aggregation method: {method!r}")
        return {
            "method": "Linear" if method == "linear" else "Geometric",
            "normalized": normalized,
            "coefficients": list(alpha),
            "weights": weights,
        }


def combine_weights(sources, method, coefficients, digits=DIGITS):
    """Public combined-weights oracle over a list of K source rows."""
    problem = check_weight_matrix(sources)
    if problem is not None:
        return problem
    method_key = _canonical_method(method)
    normalized = normalize_coefficients(coefficients, len(sources), digits)
    if is_error(normalized):
        return normalized
    active = [True] * len(sources[0])
    return _aggregate(sources, normalized["coefficients"], method_key, active, digits)


def combine_weights_linear(sources, coefficients, digits=DIGITS):
    return combine_weights(sources, "linear", coefficients, digits)


def combine_weights_geometric(sources, coefficients, digits=DIGITS):
    return combine_weights(sources, "geometric", coefficients, digits)


def combine_weights_alpha(sources, alpha, digits=DIGITS):
    problem = check_weight_matrix(sources)
    if problem is not None:
        return problem
    if len(sources) != 2:
        return _err("WeightingError", "SourceCount")
    if not math.isfinite(alpha) or alpha < 0.0 or alpha > 1.0:
        return _err("WeightingError", "InvalidAlpha")
    normalized = normalize_coefficients([alpha, 1.0 - alpha], 2, digits)
    if is_error(normalized):
        return normalized
    active = [True] * len(sources[0])
    return _aggregate(sources, normalized["coefficients"], "linear", active, digits)


def ahp_checked_weights(status, weights, digits=DIGITS):
    """Reference for the explicit AHP status gate."""
    if status == "Failed":
        return _err("AhpError", "Inconsistent")
    with mp.workdps(digits):
        return {"weights": [mp.mpf(w) for w in weights]}


# ---------------------------------------------------------------------------
# decision normalization, TOPSIS and combined TOPSIS
# ---------------------------------------------------------------------------

def normalize_matrix(rows, cols, values, directions, digits=DIGITS):
    if rows < 2:
        return _err("MatrixError", "TooFewRows")
    if cols == 0:
        return _err("MatrixError", "NoColumns")
    if len(values) != rows * cols:
        return _err("MatrixError", "ShapeMismatch")
    if len(directions) != cols:
        return _err("MatrixError", "DirectionMismatch")
    for i in range(rows):
        for j in range(cols):
            if not math.isfinite(values[i * cols + j]):
                return _err("MatrixError", "NonFinite", row=i, col=j)
    with mp.workdps(digits):
        out = [mp.mpf(0)] * len(values)
        constant = [False] * cols
        varying = False
        for j in range(cols):
            column = [values[i * cols + j] for i in range(rows)]
            lo = min(column)
            hi = max(column)
            if hi == lo:
                constant[j] = True
                continue
            varying = True
            span_f = hi - lo
            if not math.isfinite(span_f):
                return _err("MatrixError", "RangeOverflow", col=j)
            lo_mp = mp.mpf(lo)
            span_mp = mp.mpf(hi) - lo_mp
            cost = _is_cost(directions[j])
            for i in range(rows):
                x = mp.mpf(values[i * cols + j])
                delta = (mp.mpf(hi) - x) if cost else (x - lo_mp)
                out[i * cols + j] = delta / span_mp
        if not varying:
            return _err("MatrixError", "NoVariation")
    return {"values": out, "constant": constant}


def competition_ranks(scores, digits=DIGITS):
    """Competition ranking with fixed 1e-12 tolerance, descending scores."""
    with mp.workdps(digits):
        values = [mp.mpf(x) for x in scores]
        tol = mp.mpf(TIE_TOLERANCE)
        order = sorted(range(len(values)), key=lambda i: values[i], reverse=True)
        ranks = [0] * len(values)
        leader = 0
        for k in range(len(order)):
            if values[order[leader]] - values[order[k]] > tol:
                leader = k
            ranks[order[k]] = leader + 1
        return ranks


def reference_topsis(normalized_values, rows, cols, constant, weights, digits=DIGITS):
    """TOPSIS on an already normalized matrix with masked-weight renormalization."""
    with mp.workdps(digits):
        z = [mp.mpf(x) for x in normalized_values]
        w_in = [mp.mpf(x) for x in weights]
        if len(w_in) != cols:
            return _err("TopsisError", "InvalidWeights")
        lo = [mp.mpf(1)] * cols
        hi = [mp.mpf(0)] * cols
        for i in range(rows):
            for j in range(cols):
                x = z[i * cols + j]
                if not mp.isfinite(x) or x < 0 or x > 1:
                    return _err("TopsisError", "InvalidValue", row=i, col=j)
                if x < lo[j]:
                    lo[j] = x
                if x > hi[j]:
                    hi[j] = x
        for j in range(cols):
            if constant[j] != (lo[j] == hi[j]):
                return _err("TopsisError", "InvalidMask", col=j)
        peak = mp.mpf(0)
        for j in range(cols):
            w = w_in[j]
            if not mp.isfinite(w) or w < 0:
                return _err("TopsisError", "InvalidWeights")
            if not constant[j] and w > peak:
                peak = w
        if peak == 0:
            return _err("TopsisError", "InvalidWeights")
        active_total = mp.fsum(w_in[j] for j in range(cols) if not constant[j])
        effective = [mp.mpf(0)] * cols
        for j in range(cols):
            if not constant[j]:
                effective[j] = w_in[j] / active_total
        d_plus = []
        d_minus = []
        scores = []
        for i in range(rows):
            sp = mp.fsum((effective[j] * (hi[j] - z[i * cols + j])) ** 2
                         for j in range(cols))
            sm = mp.fsum((effective[j] * (z[i * cols + j] - lo[j])) ** 2
                         for j in range(cols))
            dp = mp.sqrt(sp)
            dm = mp.sqrt(sm)
            denom = dp + dm
            if denom <= 0 or not mp.isfinite(denom):
                return _err("TopsisError", "NumericFailure")
            d_plus.append(dp)
            d_minus.append(dm)
            scores.append(dm / denom)
        ranks = competition_ranks(scores, digits)
    return {
        "weights": effective,
        "d_plus": d_plus,
        "d_minus": d_minus,
        "scores": scores,
        "ranks": ranks,
    }


def combined_topsis(rows, cols, values, directions, sources, method, coefficients,
                    digits=DIGITS):
    """Full combined TOPSIS oracle; error order: Matrix -> Weighting -> Topsis."""
    matrix = normalize_matrix(rows, cols, values, directions, digits)
    if is_error(matrix):
        return matrix
    problem = check_weight_matrix(sources)
    if problem is not None:
        return problem
    if len(sources[0]) != cols:
        return _err("WeightingError", "CriteriaMismatch")
    method_key = _canonical_method(method)
    normalized = normalize_coefficients(coefficients, len(sources), digits)
    if is_error(normalized):
        return normalized
    active = [not c for c in matrix["constant"]]
    combined = _aggregate(sources, normalized["coefficients"], method_key, active, digits)
    if is_error(combined):
        return combined
    evaluation = reference_topsis(matrix["values"], rows, cols, matrix["constant"],
                                  combined["weights"], digits)
    if is_error(evaluation):
        return evaluation
    return {
        "normalized": {
            "rows": rows,
            "cols": cols,
            "values": matrix["values"],
            "constant": matrix["constant"],
        },
        "combined": combined,
        "evaluation": evaluation,
    }


# ---------------------------------------------------------------------------
# hand-verifiable cases
# ---------------------------------------------------------------------------

def hand_linear_mixture(digits=DIGITS):
    """Two [0.5,0.3,0.2] / [0.1,0.6,0.3] sources at 0.5 give [0.3,0.45,0.25]."""
    sources = [[0.5, 0.3, 0.2], [0.1, 0.6, 0.3]]
    coefficients = [0.5, 0.5]
    result = combine_weights_linear(sources, coefficients, digits)
    with mp.workdps(digits):
        expected = [mp.mpf("0.3"), mp.mpf("0.45"), mp.mpf("0.25")]
    return {"sources": sources, "coefficients": coefficients,
            "result": result, "expected_weights": expected}


def hand_alpha_cases(digits=DIGITS):
    """Convex alpha shortcut on the same fixture with hand-computed weights."""
    sources = [[0.5, 0.3, 0.2], [0.1, 0.6, 0.3]]
    table = [
        (0.0, [mp.mpf("0.1"), mp.mpf("0.6"), mp.mpf("0.3")]),
        (0.25, [mp.mpf("0.2"), mp.mpf("0.525"), mp.mpf("0.275")]),
        (0.5, [mp.mpf("0.3"), mp.mpf("0.45"), mp.mpf("0.25")]),
        (1.0, [mp.mpf("0.5"), mp.mpf("0.3"), mp.mpf("0.2")]),
    ]
    cases = []
    for alpha, expected in table:
        cases.append({
            "alpha": alpha,
            "result": combine_weights_alpha(sources, alpha, digits),
            "expected_weights": expected,
        })
    return {"sources": sources, "cases": cases}


def hand_sqrt3_geometric(digits=DIGITS):
    """sqrt(0.5)*sqrt(0.25) vs sqrt(0.5)*sqrt(0.75) gives ratio sqrt(3)."""
    sources = [[0.5, 0.5], [0.25, 0.75]]
    coefficients = [0.5, 0.5]
    result = combine_weights_geometric(sources, coefficients, digits)
    with mp.workdps(digits):
        root3 = mp.sqrt(3)
        expected = [1 / (1 + root3), root3 / (1 + root3)]
    return {"sources": sources, "coefficients": coefficients,
            "result": result, "expected_weights": expected}


def hand_single_source_linear(digits=DIGITS):
    sources = [[4.0, 2.0, 6.0]]
    coefficients = [5.0]
    result = combine_weights_linear(sources, coefficients, digits)
    with mp.workdps(digits):
        expected = [mp.mpf(1) / 3, mp.mpf(1) / 6, mp.mpf(1) / 2]
    return {"sources": sources, "coefficients": coefficients,
            "result": result, "expected_weights": expected}


def hand_constant_mask_topsis(digits=DIGITS):
    """Middle column constant; per-source masking yields hand weights [0.6375,0,0.3625]."""
    rows, cols = 3, 3
    values = [1.0, 7.0, 3.0, 2.0, 7.0, 1.0, 4.0, 7.0, 2.0]
    directions = ["Benefit", "Cost", "Benefit"]
    sources = [[0.7, 0.2, 0.1], [0.2, 0.5, 0.3]]
    coefficients = [0.5, 0.5]
    result = combined_topsis(rows, cols, values, directions, sources,
                             "linear", coefficients, digits)
    with mp.workdps(digits):
        expected_normalized = [mp.mpf("0.875"), mp.mpf(0), mp.mpf("0.125"),
                               mp.mpf("0.4"), mp.mpf(0), mp.mpf("0.6")]
        expected_weights = [mp.mpf("0.6375"), mp.mpf(0), mp.mpf("0.3625")]
        expected_coefficients = [mp.mpf("0.5"), mp.mpf("0.5")]
    return {
        "rows": rows, "cols": cols, "values": values,
        "directions": directions, "sources": sources,
        "coefficients": coefficients, "method": "linear",
        "result": result,
        "expected_constant": [False, True, False],
        "expected_normalized": expected_normalized,
        "expected_weights": expected_weights,
        "expected_coefficients": expected_coefficients,
    }


def hand_underflow_geometric(digits=DIGITS):
    """Subnormal versus 1e300 on a symmetric 2x2 matrix gives exact [0.5, 0.5]."""
    tiny = MIN_SUBNORMAL
    huge = 1e300
    sources = [[tiny, huge], [huge, tiny]]
    coefficients = [0.5, 0.5]
    result = combine_weights_geometric(sources, coefficients, digits)
    return {"tiny": tiny, "huge": huge, "sources": sources,
            "coefficients": coefficients, "result": result}


def hand_supported_tiny_geometric(digits=DIGITS):
    """A supported tiny weight stays positive in high precision but may be 0.0 in f64."""
    tiny = MIN_SUBNORMAL
    sources = [[1.0, 1.0, 1.0, tiny]]
    coefficients = [1.0]
    result = combine_weights_geometric(sources, coefficients, digits)
    with mp.workdps(digits):
        expected_tiny = mp.mpf(tiny) / (mp.mpf(3) + mp.mpf(tiny))
    return {"tiny": tiny, "sources": sources, "coefficients": coefficients,
            "result": result, "expected_tiny_hp": expected_tiny}


# ---------------------------------------------------------------------------
# identity helpers (permutation, scaling, splitting, affine decisions, hull)
# ---------------------------------------------------------------------------

def permute_sources(sources, coefficients, order):
    new_sources = [list(sources[i]) for i in order]
    new_coefficients = [coefficients[i] for i in order]
    return new_sources, new_coefficients


def permute_criteria(sources, order):
    return [[row[j] for j in order] for row in sources]


def scale_sources(sources, factors):
    return [[x * f for x in row] for row, f in zip(sources, factors)]


def split_source(sources, coefficients, index, pieces):
    """Replace one source by identical copies whose coefficient pieces sum to it."""
    new_sources = []
    new_coefficients = []
    for k, (row, c) in enumerate(zip(sources, coefficients)):
        if k == index:
            for piece in pieces:
                new_sources.append(list(row))
                new_coefficients.append(float(piece))
        else:
            new_sources.append(list(row))
            new_coefficients.append(float(c))
    return new_sources, new_coefficients


def affine_decision_columns(rows, cols, values, scales, shifts):
    """Apply x -> scale*x + shift per column (positive scales preserve directions)."""
    out = [0.0] * len(values)
    for i in range(rows):
        for j in range(cols):
            out[i * cols + j] = values[i * cols + j] * scales[j] + shifts[j]
    return out


def convex_hull_holds(result, digits=DIGITS):
    """Check linear-combination weights lie inside the per-criterion convex hull."""
    if is_error(result):
        return False
    with mp.workdps(digits):
        normalized = result["normalized"]
        weights = result["weights"]
        alpha = result["coefficients"]
        k_total = len(alpha)
        m = len(weights)
        if k_total == 0 or m == 0:
            return False
        for j in range(m):
            participating = [normalized[k * m + j] for k in range(k_total)
                             if alpha[k] > 0]
            if not participating:
                continue
            lo = min(participating)
            hi = max(participating)
            if weights[j] < lo - mp.mpf(10) ** (-(digits - 10)):
                return False
            if weights[j] > hi + mp.mpf(10) ** (-(digits - 10)):
                return False
        total = mp.fsum(weights)
        return abs(total - 1) < mp.mpf(10) ** (-(digits - 10))
