"""Independent exact-rational and high-precision Decimal reference for TOPSIS.

The implementation follows the mathematical contract directly from the exact
binary64 inputs: effective weights are exact rationals over non-constant
columns, weighted gaps and squared distances are exact Fractions, and square
roots and closeness scores are evaluated with Decimal at caller-selected
precision.  No Blood source is imported or translated.

Classification helpers compare exact Fraction squared distances with the
binary64 rounding boundary (delta / 2, delta = 2**-1074) so that a legitimate
final underflow to zero is never confused with a lost positive value.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from fractions import Fraction
import math

DELTA = Fraction(1, 1 << 1074)          # smallest positive binary64 subnormal
HALF_DELTA = Fraction(1, 1 << 1075)     # nearest-even rounding boundary to zero
# Exact binary64 value of the 1e-12 ranking threshold used by BloodModel.
TIE_TOLERANCE = Fraction(float(1e-12))
DEFAULT_DIGITS = 120


def exact_f64(x: float) -> Fraction:
    """Exact rational value of a Python binary64 float."""
    if not math.isfinite(x):
        raise ValueError(f"non-finite input: {x!r}")
    return Fraction(x)


def _to_decimal(value: Fraction, digits: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = digits + 20
        return Decimal(value.numerator) / Decimal(value.denominator)


def reference_topsis(
    rows: int,
    cols: int,
    values: list[float],
    constant: list[bool],
    weights: list[float],
    digits: int = DEFAULT_DIGITS,
) -> dict:
    """Compute TOPSIS from exact binary64 inputs at a chosen Decimal precision."""
    if rows < 2 or cols == 0 or len(values) != rows * cols or len(constant) != cols:
        raise ValueError("invalid shape")
    if len(weights) != cols:
        raise ValueError("invalid weight count")
    for x in values:
        if not math.isfinite(x) or x < 0.0 or x > 1.0:
            raise ValueError("invalid normalized value")
    for w in weights:
        if not math.isfinite(w) or w < 0.0:
            raise ValueError("invalid weight")
    exact_values = [exact_f64(x) for x in values]
    lo = []
    hi = []
    for j in range(cols):
        column = [exact_values[i * cols + j] for i in range(rows)]
        lo.append(min(column))
        hi.append(max(column))
    for j in range(cols):
        if constant[j] != (lo[j] == hi[j]):
            raise ValueError(f"constant mask mismatch at column {j}")

    raw = [Fraction(0) if constant[j] else exact_f64(weights[j]) for j in range(cols)]
    total = sum(raw, Fraction(0))
    if total <= 0:
        raise ValueError("invalid weights")
    w_exact = [x / total for x in raw]

    with localcontext() as ctx:
        ctx.prec = digits
        tie = Decimal(TIE_TOLERANCE.numerator) / Decimal(TIE_TOLERANCE.denominator)
        w_dec = [_to_decimal(x, digits) for x in w_exact]
        d_plus: list[Decimal] = []
        d_minus: list[Decimal] = []
        scores: list[Decimal] = []
        row_exact = []
        for i in range(rows):
            sp = Fraction(0)
            sm = Fraction(0)
            for j in range(cols):
                x = exact_values[i * cols + j]
                tp = w_exact[j] * (hi[j] - x)
                tm = w_exact[j] * (x - lo[j])
                sp += tp * tp
                sm += tm * tm
            dp = _to_decimal(sp, digits).sqrt() if sp else Decimal(0)
            dm = _to_decimal(sm, digits).sqrt() if sm else Decimal(0)
            denom = dp + dm
            if denom <= 0:
                raise ValueError("NumericFailure")
            d_plus.append(dp)
            d_minus.append(dm)
            scores.append(dm / denom)
            row_exact.append({"d_plus_sq": sp, "d_minus_sq": sm})
        order = sorted(range(rows), key=lambda i: scores[i], reverse=True)
        ranks = [0] * rows
        leader = 0
        for k, idx in enumerate(order):
            if scores[order[leader]] - scores[idx] > tie:
                leader = k
            ranks[idx] = leader + 1
    return {
        "weights_exact": w_exact,
        "weights": w_dec,
        "d_plus": d_plus,
        "d_minus": d_minus,
        "scores": scores,
        "ranks": ranks,
        "rows_exact": row_exact,
        "digits": digits,
    }


def distance_above_half_delta(squared: Fraction) -> bool:
    """True when the exact positive distance exceeds delta/2 (so rounding to 0 is wrong)."""
    return squared > HALF_DELTA * HALF_DELTA


def score_above_half_delta(d_plus_sq: Fraction, d_minus_sq: Fraction) -> bool:
    """Exact test of dm / (dp + dm) > delta/2 using only rational squares."""
    if d_minus_sq == 0:
        return False
    if d_plus_sq == 0:
        return True
    t = HALF_DELTA
    return d_minus_sq * (1 - t) * (1 - t) > t * t * d_plus_sq


def weight_above_half_delta(weight: Fraction) -> bool:
    return weight > HALF_DELTA


def max_relative_difference(left: dict, right: dict) -> Decimal:
    """Maximum relative difference between two reference runs at different precisions."""
    max_diff = Decimal(0)
    for field in ("weights", "d_plus", "d_minus", "scores"):
        for a, b in zip(left[field], right[field]):
            if a == 0 and b == 0:
                continue
            scale = abs(b) if abs(b) > abs(a) else abs(a)
            diff = abs(a - b) / scale
            if diff > max_diff:
                max_diff = diff
    return max_diff