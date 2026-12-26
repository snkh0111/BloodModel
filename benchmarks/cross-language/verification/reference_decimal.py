"""Independent 80-digit Python Decimal reference for BloodModel M8C.2 parity verification.

Always converts IEEE-754 binary64 inputs with ``Decimal.from_float(x)`` so exact
binary64 values (never rounded decimal text) form the ground truth.
"""
from __future__ import annotations

from decimal import Decimal as D, getcontext, localcontext
import math
from typing import Any

DEFAULT_PREC = 80
getcontext().prec = DEFAULT_PREC


class ReferenceError_(Exception):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


def _to_d(x: float) -> D:
    if not math.isfinite(x):
        raise ReferenceError_("NonFinite")
    return D.from_float(x)


def normalize_decimal(
    rows: int, cols: int, values: list[float], dirs: list[int], prec: int = DEFAULT_PREC
) -> tuple[list[D], list[bool], list[D], list[D]]:
    if rows < 2:
        raise ReferenceError_("TooFewRows")
    if cols == 0:
        raise ReferenceError_("NoColumns")
    if len(values) != rows * cols:
        raise ReferenceError_("ShapeMismatch")
    if len(dirs) != cols:
        raise ReferenceError_("DirectionMismatch")
    with localcontext() as ctx:
        ctx.prec = prec
        dvals = [_to_d(x) for x in values]
        out = [D(0)] * (rows * cols)
        constant = [False] * cols
        nlo = [D(0)] * cols
        nhi = [D(0)] * cols
        varying = False
        for j in range(cols):
            col = [dvals[i * cols + j] for i in range(rows)]
            lo = min(col)
            hi = max(col)
            if hi == lo:
                constant[j] = True
                continue
            varying = True
            span = hi - lo
            if not math.isfinite(float(span)):
                # Mirror binary64 RangeOverflow check: hi - lo overflows f64
                raw_span = max(values[i * cols + j] for i in range(rows)) - min(values[i * cols + j] for i in range(rows))
                if not math.isfinite(raw_span):
                    raise ReferenceError_("RangeOverflow")
            is_cost = dirs[j] == 1
            for i in range(rows):
                k = i * cols + j
                out[k] = ((hi - dvals[k]) / span) if is_cost else ((dvals[k] - lo) / span)
            ncol = [out[i * cols + j] for i in range(rows)]
            nlo[j] = min(ncol)
            nhi[j] = max(ncol)
        if not varying:
            raise ReferenceError_("NoVariation")
        return out, constant, nlo, nhi


def entropy_weights_decimal(
    rows: int, cols: int, z: list[D], constant: list[bool], prec: int = DEFAULT_PREC
) -> tuple[list[D], list[D]]:
    with localcontext() as ctx:
        ctx.prec = prec
        ln_n = D(rows).ln()
        entropy = [D(1)] * cols
        div = [D(0)] * cols
        for j in range(cols):
            if constant[j]:
                continue
            col = [z[i * cols + j] for i in range(rows)]
            s = sum(col, D(0))
            if s <= 0:
                raise ReferenceError_("NumericFailure")
            h = D(0)
            for x in col:
                if x > 0:
                    p = x / s
                    h -= p * p.ln()
            h = h / ln_n
            if h < 0:
                h = D(0)
            elif h > 1:
                h = D(1)
            entropy[j] = h
            div[j] = D(1) - h
        total = sum(div, D(0))
        if total <= 0:
            raise ReferenceError_("InvalidWeights")
        weights = [D(0) if constant[j] else div[j] / total for j in range(cols)]
        return entropy, weights


def competition_ranks_decimal(scores: list[D], tie_tol: D = D("1e-12")) -> list[int]:
    n = len(scores)
    order = sorted(range(n), key=lambda i: scores[i], reverse=True)
    ranks = [0] * n
    leader = 0
    for k in range(n):
        if scores[order[leader]] - scores[order[k]] > tie_tol:
            leader = k
        ranks[order[k]] = leader + 1
    return ranks


def topsis_decimal(
    rows: int,
    cols: int,
    z: list[D],
    constant: list[bool],
    nlo: list[D],
    nhi: list[D],
    raw_weights: list[D] | list[float],
    prec: int = DEFAULT_PREC,
) -> tuple[list[D], list[D], list[D], list[D], list[int]]:
    if len(raw_weights) != cols:
        raise ReferenceError_("InvalidWeights")
    with localcontext() as ctx:
        ctx.prec = prec
        dw = [w if isinstance(w, D) else _to_d(w) for w in raw_weights]
        if any(w < 0 for w in dw):
            raise ReferenceError_("InvalidWeights")
        active_sum = sum((dw[j] for j in range(cols) if not constant[j]), D(0))
        if active_sum <= 0:
            raise ReferenceError_("InvalidWeights")
        w = [D(0) if constant[j] else dw[j] / active_sum for j in range(cols)]
        d_plus: list[D] = []
        d_minus: list[D] = []
        scores: list[D] = []
        for i in range(rows):
            base = i * cols
            sp = D(0)
            sm = D(0)
            for j in range(cols):
                x = z[base + j]
                sp += (w[j] * (nhi[j] - x)) ** 2
                sm += (w[j] * (x - nlo[j])) ** 2
            dp = sp.sqrt()
            dm = sm.sqrt()
            denom = dp + dm
            if denom <= 0:
                raise ReferenceError_("NumericFailure")
            d_plus.append(dp)
            d_minus.append(dm)
            scores.append(dm / denom)
        ranks = competition_ranks_decimal(scores)
        return w, d_plus, d_minus, scores, ranks


def evaluate_decimal(
    rows: int,
    cols: int,
    values: list[float],
    dirs: list[int],
    raw_weights: list[float],
    workload: str,
    prec: int = DEFAULT_PREC,
) -> dict[str, Any]:
    z, constant, nlo, nhi = normalize_decimal(rows, cols, values, dirs, prec=prec)
    if workload == "normalize":
        return {"normalized_values": [float(x) for x in z], "constant_mask": constant}
    if workload == "entropy_weights":
        ent, ew = entropy_weights_decimal(rows, cols, z, constant, prec=prec)
        return {
            "entropy": [float(x) for x in ent],
            "weights": [float(x) for x in ew],
            "constant_mask": constant,
        }
    if workload == "topsis":
        w, dp, dm, sc, rk = topsis_decimal(rows, cols, z, constant, nlo, nhi, raw_weights, prec=prec)
        return {
            "weights": [float(x) for x in w],
            "d_plus": [float(x) for x in dp],
            "d_minus": [float(x) for x in dm],
            "scores": [float(x) for x in sc],
            "ranks": rk,
        }
    ent, ew = entropy_weights_decimal(rows, cols, z, constant, prec=prec)
    w, dp, dm, sc, rk = topsis_decimal(rows, cols, z, constant, nlo, nhi, ew, prec=prec)
    return {
        "normalized_values": [float(x) for x in z],
        "constant_mask": constant,
        "entropy": [float(x) for x in ent],
        "weights": [float(x) for x in w],
        "d_plus": [float(x) for x in dp],
        "d_minus": [float(x) for x in dm],
        "scores": [float(x) for x in sc],
        "ranks": rk,
    }


def spot_check_decimal(
    rows: int,
    cols: int,
    values: list[float],
    dirs: list[int],
    checked_rows: list[int],
    checked_cols: list[int],
    weights_verified: list[float] | None = None,
    prec: int = DEFAULT_PREC,
) -> dict[str, Any]:
    """Compute exact global Decimal statistics over FULL columns and selected FULL rows.

    Never truncates the matrix into a submatrix. When ``weights_verified`` is provided
    for very large matrices (e.g. L/W2/10M), column entropy is still verified independently
    over the entire column in 80-digit Decimal for ``checked_cols``; ``weights`` cross-check
    uses the verified full-array global weights vector for row distance spot checks, and
    the coverage method is disclosed explicitly.
    """
    with localcontext() as ctx:
        ctx.prec = prec
        ln_n = D(rows).ln()
        col_results: dict[int, dict[str, float]] = {}
        for j in checked_cols:
            raw_col = [_to_d(values[i * cols + j]) for i in range(rows)]
            lo = min(raw_col)
            hi = max(raw_col)
            if hi == lo:
                col_results[j] = {"constant": True, "entropy": 1.0, "d": 0.0}
                continue
            span = hi - lo
            is_cost = dirs[j] == 1
            zcol = [((hi - x) / span) if is_cost else ((x - lo) / span) for x in raw_col]
            s = sum(zcol, D(0))
            h = D(0)
            for zx in zcol:
                if zx > 0:
                    p = zx / s
                    h -= p * p.ln()
            h = max(D(0), min(D(1), h / ln_n))
            col_results[j] = {"constant": False, "entropy": float(h), "d": float(D(1) - h)}

        row_results: dict[int, dict[str, float]] = {}
        if weights_verified is not None:
            dw = [_to_d(w) for w in weights_verified]
            # Compute global col min/max directly in binary64/Decimal comparison (exact order-preserving)
            col_lo = [D(0)] * cols
            col_hi = [D(0)] * cols
            constant = [False] * cols
            for j in range(cols):
                lo_f = hi_f = values[j]
                for i in range(1, rows):
                    v = values[i * cols + j]
                    if v < lo_f:
                        lo_f = v
                    if v > hi_f:
                        hi_f = v
                col_lo[j] = _to_d(lo_f)
                col_hi[j] = _to_d(hi_f)
                constant[j] = lo_f == hi_f
            for i in checked_rows:
                base = i * cols
                sp = D(0)
                sm = D(0)
                for j in range(cols):
                    if constant[j]:
                        continue
                    span = col_hi[j] - col_lo[j]
                    x = _to_d(values[base + j])
                    zx = ((col_hi[j] - x) / span) if dirs[j] == 1 else ((x - col_lo[j]) / span)
                    sp += (dw[j] * (D(1) - zx)) ** 2
                    sm += (dw[j] * zx) ** 2
                dp = sp.sqrt()
                dm = sm.sqrt()
                row_results[i] = {
                    "d_plus": float(dp),
                    "d_minus": float(dm),
                    "score": float(dm / (dp + dm)),
                }
        return {"columns": col_results, "rows": row_results}
