"""M4 numerical stability, random batch, extreme stress, property, and precision suite.

Independent 80-digit Decimal reference implementation and cross-language verifier
comparing Blood (VM and native) against Python Decimal using exact IEEE-754 f64
bit patterns. Never modifies validation/expected.json or packages/mcdm.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from decimal import Decimal as D, localcontext
import json
import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PACKAGE = ROOT / "packages" / "mcdm"
FAILURE_LOG = HERE / "m4_failures.json"

DEC_PREC = 80
TOL_ABS = D("1e-12")
TOL_REL = D("1e-10")
TIE_TOL = D("1e-12")


def f64_to_bits(x: float) -> int:
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def bits_to_f64(bits: int) -> float:
    return struct.unpack("<d", struct.pack("<Q", bits))[0]


def ulp_distance(a: float, b: float) -> int:
    """IEEE-754 float64 ULP distance between two finite floats."""
    if not (math.isfinite(a) and math.isfinite(b)):
        return -1
    if a == b:
        return 0
    ia = struct.unpack("<q", struct.pack("<d", a))[0]
    ib = struct.unpack("<q", struct.pack("<d", b))[0]
    if ia < 0:
        ia = (1 << 63) - ia
    if ib < 0:
        ib = (1 << 63) - ib
    return abs(ia - ib)


def dec_from_f64(x: float) -> D:
    return D.from_float(x)


def ref_normalize(
    rows: int, cols: int, values: list[float], directions: list[int]
) -> dict[str, Any]:
    if rows < 2:
        return {"error": "MatrixError.TooFewRows"}
    if cols == 0:
        return {"error": "MatrixError.NoColumns"}
    if len(values) != rows * cols:
        return {"error": "MatrixError.ShapeMismatch"}
    if len(directions) != cols:
        return {"error": "MatrixError.DirectionMismatch"}
    for idx, x in enumerate(values):
        if not math.isfinite(x):
            return {"error": f"MatrixError.NonFinite {idx // cols} {idx % cols}"}

    with localcontext() as ctx:
        ctx.prec = DEC_PREC
        dvals = [dec_from_f64(x) for x in values]
        out = [D(0)] * len(values)
        constant = [False] * cols
        varying = False
        for j in range(cols):
            col_f = [values[i * cols + j] for i in range(rows)]
            lo_f = min(col_f)
            hi_f = max(col_f)
            if hi_f == lo_f:
                constant[j] = True
                continue
            varying = True
            if not math.isfinite(hi_f - lo_f):
                return {"error": f"MatrixError.RangeOverflow {j}"}
            lo = dec_from_f64(lo_f)
            hi = dec_from_f64(hi_f)
            span = hi - lo
            benefit = directions[j] == 0
            for i in range(rows):
                x = dvals[i * cols + j]
                delta = (x - lo) if benefit else (hi - x)
                out[i * cols + j] = delta / span
        if not varying:
            return {"error": "MatrixError.NoVariation"}
        return {"values": out, "constant": constant}


def ref_checked_bounds(
    rows: int, cols: int, z: list[D], constant: list[bool]
) -> dict[str, Any]:
    if rows < 2 or cols == 0 or len(constant) != cols or len(z) != rows * cols:
        return {"error": "TopsisError.InvalidShape"}
    lo = [D(1)] * cols
    hi = [D(0)] * cols
    for i in range(rows):
        for j in range(cols):
            x = z[i * cols + j]
            if not x.is_finite() or x < 0 or x > 1:
                return {"error": f"TopsisError.InvalidValue {i} {j}"}
            if x < lo[j]:
                lo[j] = x
            if x > hi[j]:
                hi[j] = x
    for j in range(cols):
        if constant[j] != (lo[j] == hi[j]):
            return {"error": f"TopsisError.InvalidMask {j}"}
    return {"lo": lo, "hi": hi}


def ref_entropy_weights(
    rows: int, cols: int, z: list[D], constant: list[bool]
) -> dict[str, Any]:
    with localcontext() as ctx:
        ctx.prec = DEC_PREC
        bounds = ref_checked_bounds(rows, cols, z, constant)
        if "error" in bounds:
            return bounds
        ln_n = D(rows).ln()
        entropy = [D(1)] * cols
        div = [D(0)] * cols
        total = D(0)
        for j in range(cols):
            if constant[j]:
                continue
            col = [z[i * cols + j] for i in range(rows)]
            col_sum = sum(col, D(0))
            if col_sum <= 0:
                return {"error": "TopsisError.NumericFailure"}
            # Compute 1 - H directly via relative divergence sum(t*ln(t) - t + 1) / (n*ln(n))
            # In 80-digit Decimal, this agrees with 1 - (-sum(p ln p)/ln n) to ~50+ digits even near uniform.
            n_d = D(rows)
            kl = D(0)
            for x in col:
                if x == 0:
                    kl += D(1)
                else:
                    t = x * n_d / col_sum
                    kl += t * t.ln() - t + D(1)
            d = kl / (n_d * ln_n)
            if d < 0:
                d = D(0)
            if d > 1:
                d = D(1)
            div[j] = d
            if d <= D("0.5"):
                entropy[j] = D(1) - d
            else:
                h_acc = D(0)
                for idx_i, x in enumerate(col):
                    if x > 0:
                        p = x / col_sum
                        if p > D("0.5"):
                            rest = sum((col[k] for k in range(rows) if k != idx_i), D(0))
                            r = rest / col_sum
                            if r == 0:
                                term = D(0)
                            elif r < D("1e-30"):
                                # -ln(1 - r) = r + r^2/2 + r^3/3
                                term = p * (r + r * r / D(2) + r * r * r / D(3))
                            else:
                                term = -p * (D(1) - r).ln()
                        else:
                            term = -p * p.ln()
                        h_acc += term
                h_val = h_acc / ln_n
                entropy[j] = max(D(0), min(D(1), h_val))
            total += d
        if total <= 0:
            return {"error": "TopsisError.InvalidWeights"}
        weights = [d / total for d in div]
        return {"entropy": entropy, "weights": weights}


def ref_competition_ranks(scores: list[D]) -> list[int]:
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    ranks = [0] * len(scores)
    leader = 0
    for k, idx in enumerate(order):
        if scores[order[leader]] - scores[idx] > TIE_TOL:
            leader = k
        ranks[idx] = leader + 1
    return ranks


def ref_topsis(
    rows: int, cols: int, z: list[D], constant: list[bool], weights_f: list[float]
) -> dict[str, Any]:
    with localcontext() as ctx:
        ctx.prec = DEC_PREC
        bounds = ref_checked_bounds(rows, cols, z, constant)
        if "error" in bounds:
            return bounds
        if len(weights_f) != cols:
            return {"error": "TopsisError.InvalidWeights"}
        for w in weights_f:
            if not math.isfinite(w) or w < 0.0:
                return {"error": "TopsisError.InvalidWeights"}
        active = [D(0) if constant[j] else dec_from_f64(weights_f[j]) for j in range(cols)]
        w_sum = sum(active, D(0))
        if w_sum <= 0:
            return {"error": "TopsisError.InvalidWeights"}
        w = [a / w_sum for a in active]
        lo = bounds["lo"]
        hi = bounds["hi"]
        d_plus: list[D] = []
        d_minus: list[D] = []
        scores: list[D] = []
        for i in range(rows):
            sp = D(0)
            sm = D(0)
            for j in range(cols):
                x = z[i * cols + j]
                tp = w[j] * (hi[j] - x)
                tm = w[j] * (x - lo[j])
                sp += tp * tp
                sm += tm * tm
            dp = sp.sqrt()
            dm = sm.sqrt()
            denom = dp + dm
            if denom <= 0:
                return {"error": "TopsisError.NumericFailure"}
            d_plus.append(dp)
            d_minus.append(dm)
            scores.append(dm / denom)
        ranks = ref_competition_ranks(scores)
        return {
            "weights": w,
            "d_plus": d_plus,
            "d_minus": d_minus,
            "scores": scores,
            "ranks": ranks,
        }


def ref_entropy_topsis(
    rows: int, cols: int, values: list[float], directions: list[int]
) -> dict[str, Any]:
    norm = ref_normalize(rows, cols, values, directions)
    if "error" in norm:
        return norm
    ent = ref_entropy_weights(rows, cols, norm["values"], norm["constant"])
    if "error" in ent:
        return ent
    # Note: topsis inside entropy_topsis uses the computed weights directly (Decimal here).
    with localcontext() as ctx:
        ctx.prec = DEC_PREC
        z = norm["values"]
        constant = norm["constant"]
        bounds = ref_checked_bounds(rows, cols, z, constant)
        w = ent["weights"]
        lo = bounds["lo"]
        hi = bounds["hi"]
        d_plus: list[D] = []
        d_minus: list[D] = []
        scores: list[D] = []
        for i in range(rows):
            sp = D(0)
            sm = D(0)
            for j in range(cols):
                x = z[i * cols + j]
                tp = w[j] * (hi[j] - x)
                tm = w[j] * (x - lo[j])
                sp += tp * tp
                sm += tm * tm
            dp = sp.sqrt()
            dm = sm.sqrt()
            denom = dp + dm
            if denom <= 0:
                return {"error": "TopsisError.NumericFailure"}
            d_plus.append(dp)
            d_minus.append(dm)
            scores.append(dm / denom)
        ranks = ref_competition_ranks(scores)
        return {
            "normalized": z,
            "constant": constant,
            "entropy": ent["entropy"],
            "weights": w,
            "d_plus": d_plus,
            "d_minus": d_minus,
            "scores": scores,
            "ranks": ranks,
        }


@dataclass
class Case:
    case_id: str
    category: str
    kind: str  # "entropy_topsis" | "topsis" | "entropy_weights"
    rows: int
    cols: int
    values: list[float]
    directions: list[int] = field(default_factory=list)
    constant: list[bool] = field(default_factory=list)
    weights: list[float] = field(default_factory=list)
    include_vm: bool = False
    allow_tie_boundary_flip: bool = False
    property_meta: dict[str, Any] = field(default_factory=dict)


def build_cases(seed: int = 20260401) -> list[Case]:
    rng = random.Random(seed)
    cases: list[Case] = []

    def add_et(
        cid: str,
        cat: str,
        rows: int,
        cols: int,
        vals: list[float],
        dirs: list[int],
        include_vm: bool = False,
        allow_tie_flip: bool = False,
        meta: dict[str, Any] | None = None,
    ):
        cases.append(
            Case(
                case_id=cid,
                category=cat,
                kind="entropy_topsis",
                rows=rows,
                cols=cols,
                values=vals,
                directions=dirs,
                include_vm=include_vm,
                allow_tie_boundary_flip=allow_tie_flip,
                property_meta=meta or {},
            )
        )

    def add_topsis(
        cid: str,
        cat: str,
        rows: int,
        cols: int,
        vals: list[float],
        const: list[bool],
        weights: list[float],
        include_vm: bool = False,
        allow_tie_flip: bool = False,
        meta: dict[str, Any] | None = None,
    ):
        cases.append(
            Case(
                case_id=cid,
                category=cat,
                kind="topsis",
                rows=rows,
                cols=cols,
                values=vals,
                constant=const,
                weights=weights,
                include_vm=include_vm,
                allow_tie_boundary_flip=allow_tie_flip,
                property_meta=meta or {},
            )
        )

    def add_ew(
        cid: str,
        cat: str,
        rows: int,
        cols: int,
        vals: list[float],
        const: list[bool],
        include_vm: bool = False,
        meta: dict[str, Any] | None = None,
    ):
        cases.append(
            Case(
                case_id=cid,
                category=cat,
                kind="entropy_weights",
                rows=rows,
                cols=cols,
                values=vals,
                constant=const,
                include_vm=include_vm,
                property_meta=meta or {},
            )
        )

    # ------------------------------------------------------------------
    # 1. Batch random matrices across diverse shapes and distributions
    # ------------------------------------------------------------------
    shape_plan = [
        (2, 1, 10),
        (2, 2, 12),
        (3, 2, 12),
        (4, 3, 12),
        (6, 5, 15),
        (10, 6, 18),
        (15, 8, 15),
        (25, 10, 15),
        (50, 12, 12),
        (100, 8, 10),
        (200, 5, 8),
        (500, 4, 4),
        (1000, 3, 3),
        (8, 50, 6),
        (6, 100, 4),
        (4, 200, 3),
    ]
    dists = ["uniform01", "signed", "log", "skew", "gauss", "sparse", "ints", "mixed_const"]
    idx = 0
    for rows, cols, count in shape_plan:
        for k in range(count):
            dist = dists[idx % len(dists)]
            idx += 1
            dirs = [rng.randint(0, 1) for _ in range(cols)]
            vals = [0.0] * (rows * cols)
            for j in range(cols):
                if dist == "mixed_const" and cols > 1 and j == cols // 2:
                    cval = rng.uniform(-50.0, 50.0)
                    for i in range(rows):
                        vals[i * cols + j] = cval
                    continue
                for i in range(rows):
                    if dist == "uniform01":
                        v = rng.random()
                    elif dist == "signed":
                        v = rng.uniform(-1e4, 1e4)
                    elif dist == "log":
                        v = math.copysign(10.0 ** rng.uniform(-6.0, 6.0), rng.choice([-1.0, 1.0]))
                    elif dist == "skew":
                        v = rng.expovariate(0.1) ** 2
                    elif dist == "gauss":
                        v = rng.gauss(100.0, 25.0)
                    elif dist == "sparse":
                        v = 0.0 if rng.random() < 0.75 else rng.uniform(0.1, 100.0)
                    elif dist == "ints":
                        v = float(rng.randint(-5, 5))
                    else:
                        v = rng.uniform(-100.0, 100.0)
                    vals[i * cols + j] = v
                # Ensure at least one column varies so random_batch tests valid solves
                if j == 0 and all(vals[i * cols + j] == vals[j] for i in range(rows)):
                    vals[(rows - 1) * cols + j] = vals[j] + 1.0
            vm_flag = (k == 0 and rows * cols <= 120)
            add_et(f"rand_{idx:03d}_{rows}x{cols}_{dist}", "random_batch", rows, cols, vals, dirs, include_vm=vm_flag)

            # Also add manual TOPSIS on 1 out of 4 random cases
            if idx % 4 == 0 and rows * cols <= 600:
                norm = ref_normalize(rows, cols, vals, dirs)
                if "error" not in norm:
                    zf = [float(x) for x in norm["values"]]
                    const = norm["constant"]
                    w = [0.0 if (cols > 1 and j == 0 and idx % 8 == 0) else rng.uniform(0.01, 10.0) for j in range(cols)]
                    if all(w[j] == 0.0 or const[j] for j in range(cols)):
                        for j in range(cols):
                            if not const[j]:
                                w[j] = 1.0
                                break
                    add_topsis(
                        f"rand_topsis_{idx:03d}_{rows}x{cols}",
                        "random_batch",
                        rows,
                        cols,
                        zf,
                        const,
                        w,
                        include_vm=(k == 0 and rows * cols <= 80),
                    )

    # ------------------------------------------------------------------
    # 2. Extreme data stress tests
    # ------------------------------------------------------------------
    # 2a. Near-uniform columns (small and long!)
    for eps_label, eps in [("1e-6", 1e-6), ("1e-9", 1e-9), ("1e-12", 1e-12), ("1e-14", 1e-14)]:
        # Small 2-col relative weight ratio should be [0.2, 0.8]
        add_ew(
            f"ext_near_uniform_2x2_{eps_label}",
            "extreme_stress",
            2,
            2,
            [1.0, 1.0, 1.0 - eps, 1.0 - 2.0 * eps],
            [False, False],
            include_vm=True,
        )
        # Long column n=1000: 500 ones then 500 (1 - eps) vs reversed order!
        n_long = 1000
        vals_a: list[float] = []
        vals_b: list[float] = []
        for i in range(n_long):
            if i < n_long // 2:
                vals_a.extend([1.0, 1.0])
                vals_b.extend([1.0 - eps, 1.0 - 2.0 * eps])
            else:
                vals_a.extend([1.0 - eps, 1.0 - 2.0 * eps])
                vals_b.extend([1.0, 1.0])
        add_ew(
            f"ext_near_uniform_1000x2_ones_first_{eps_label}",
            "extreme_stress",
            n_long,
            2,
            vals_a,
            [False, False],
        )
        add_ew(
            f"ext_near_uniform_1000x2_small_first_{eps_label}",
            "extreme_stress",
            n_long,
            2,
            vals_b,
            [False, False],
            meta={
                "op": "ew_row_perm",
                "base": f"ext_near_uniform_1000x2_ones_first_{eps_label}",
            },
        )

    # 2b. Long column summation stress (single spike, 1 big + 999 tiny, alternating)
    for n_long in (500, 1000, 2000):
        # Single spike + uniform ramp
        vals = []
        for i in range(n_long):
            c0 = 1.0 if i == 0 else 0.0
            c1 = float(i) / float(n_long - 1)
            vals.extend([c0, c1])
        add_et(f"ext_long_spike_{n_long}x2", "extreme_stress", n_long, 2, vals, [0, 1])

        # 1 big + (n-1) tiny 1e-10 (big-first vs big-last)
        vals_bf = []
        vals_bl = []
        for i in range(n_long):
            v0 = 1.0 if i == 0 else 1e-10
            v1 = 1.0 if i == n_long - 1 else 1e-10
            c_ref = float(i % 7)
            vals_bf.extend([v0, c_ref])
            vals_bl.extend([v1, c_ref])
        add_et(f"ext_long_big_first_{n_long}x2", "extreme_stress", n_long, 2, vals_bf, [0, 0])
        add_et(f"ext_long_big_last_{n_long}x2", "extreme_stress", n_long, 2, vals_bl, [0, 0])

    # 2c. Wide matrix TOPSIS stress (500 cols uniform & extreme weights)
    for ncols in (100, 500):
        rows = 5
        zvals = []
        for i in range(rows):
            for j in range(ncols):
                zvals.append(((i * 37 + j * 13) % 101) / 100.0)
        # Ensure min=0 and max=1 per col
        for j in range(ncols):
            zvals[0 * ncols + j] = 0.0
            zvals[(rows - 1) * ncols + j] = 1.0
        const = [False] * ncols
        add_topsis(f"ext_wide_uniform_5x{ncols}", "extreme_stress", rows, ncols, zvals, const, [1.0] * ncols)
        w_ext = [1.0 if j == 0 else (1e-150 if j % 2 == 0 else 1e-3) for j in range(ncols)]
        add_topsis(f"ext_wide_skew_weights_5x{ncols}", "extreme_stress", rows, ncols, zvals, const, w_ext)
        w_huge = [1e308] * ncols
        add_topsis(f"ext_wide_huge_weights_5x{ncols}", "extreme_stress", rows, ncols, zvals, const, w_huge)

    # 2d. Extreme scales, subnormals, huge offsets, tiny probabilities
    add_et(
        "ext_scale_1e300",
        "extreme_stress",
        4,
        2,
        [1e300, 4e300, 2e300, 3e300, 3e300, 2e300, 4e300, 1e300],
        [0, 1],
        include_vm=True,
    )
    add_et(
        "ext_scale_signed_1e307",
        "extreme_stress",
        3,
        2,
        [-5e307, 5e307, 0.0, 2e307, 5e307, -5e307],
        [0, 1],
        include_vm=True,
    )
    add_et(
        "ext_scale_1e-300",
        "extreme_stress",
        3,
        2,
        [6e-300, 1e-299, 7.5e-300, 1.3e-299, 9e-300, 1.4e-299],
        [0, 1],
        include_vm=True,
    )
    add_et(
        "ext_subnormal_1e-320",
        "extreme_stress",
        3,
        2,
        [1e-320, 4e-320, 2e-320, 3e-320, 4e-320, 1e-320],
        [0, 1],
        include_vm=True,
    )
    add_et(
        "ext_huge_offset_small_span",
        "extreme_stress",
        4,
        2,
        [1e12, -1e12, 1e12 + 1.0, -1e12 - 2.0, 1e12 + 2.0, -1e12 - 3.0, 1e12 + 4.0, -1e12 - 4.0],
        [0, 1],
        include_vm=True,
    )
    add_ew(
        "ext_tiny_prob_1e-300",
        "extreme_stress",
        4,
        2,
        [0.0, 1e-300, 1e-300, 1e-150, 2e-300, 1.0, 0.0, 0.0],
        [False, False],
        include_vm=True,
    )
    add_topsis(
        "ext_tiny_weights_1e-308",
        "extreme_stress",
        3,
        2,
        [0.0, 1.0, 0.5, 0.25, 1.0, 0.0],
        [False, False],
        [1e-308, 1e-308],
        include_vm=True,
    )
    add_topsis(
        "ext_const_huge_weight_ignored",
        "extreme_stress",
        3,
        3,
        [0.0, 0.0, 1.0, 0.5, 0.0, 0.25, 1.0, 0.0, 0.0],
        [False, True, False],
        [1e-300, 1e308, 2e-300],
        include_vm=True,
    )

    # 2e. Duplicate rows & tie clusters
    add_et(
        "ext_duplicate_clusters",
        "extreme_stress",
        8,
        3,
        [
            10.0, 5.0, 100.0,
            10.0, 5.0, 100.0,
            20.0, 5.0, 80.0,
            20.0, 5.0, 80.0,
            20.0, 5.0, 80.0,
            5.0, 5.0, 120.0,
            30.0, 5.0, 60.0,
            5.0, 5.0, 120.0,
        ],
        [0, 0, 1],
        include_vm=True,
    )
    add_et(
        "ext_all_equal_but_one",
        "extreme_stress",
        10,
        2,
        [1.0, 2.0] * 9 + [2.0, 1.0],
        [0, 1],
        include_vm=True,
    )

    # 2f. 1e-12 tie boundary cases (using 1-col topsis where score == z exactly!)
    add_topsis(
        "ext_tie_clearly_inside",
        "extreme_stress",
        4,
        1,
        [0.0, 0.5, 0.5 - 9.5e-13, 1.0],
        [False],
        [1.0],
        include_vm=True,
    )
    add_topsis(
        "ext_tie_clearly_outside",
        "extreme_stress",
        4,
        1,
        [0.0, 0.5, 0.5 - 1.05e-12, 1.0],
        [False],
        [1.0],
        include_vm=True,
    )
    add_topsis(
        "ext_tie_no_chaining",
        "extreme_stress",
        5,
        1,
        [0.0, 8e-13, 1.6e-12, 2.4e-12, 1.0],
        [False],
        [1.0],
        include_vm=True,
    )
    add_topsis(
        "ext_tie_10_step_ladder",
        "extreme_stress",
        10,
        1,
        [0.0] + [0.5 - k * 7e-13 for k in range(8)] + [1.0],
        [False],
        [1.0],
        include_vm=True,
    )
    add_topsis(
        "ext_tie_exact_1e-12_at_zero",
        "extreme_stress",
        3,
        1,
        [0.0, 1e-12, 1.0],
        [False],
        [1.0],
        include_vm=True,
    )
    add_topsis(
        "ext_tie_exact_1e-12_at_half",
        "extreme_stress",
        4,
        1,
        [0.0, 0.5, 0.5 - 1e-12, 1.0],
        [False],
        [1.0],
        include_vm=True,
        allow_tie_flip=True,  # 0.5 - (0.5 - 1e-12) in f64 rounds to 1.0000889e-12!
    )

    # 2g. Expected error cases
    add_et("err_too_few_rows", "error_contract", 1, 2, [1.0, 2.0], [0, 1], include_vm=True)
    add_et("err_no_cols", "error_contract", 2, 0, [], [], include_vm=True)
    add_et("err_shape_mismatch", "error_contract", 2, 2, [1.0, 2.0, 3.0], [0, 1], include_vm=True)
    add_et("err_dir_mismatch", "error_contract", 2, 2, [1.0, 2.0, 3.0, 4.0], [0], include_vm=True)
    add_et("err_nan", "error_contract", 2, 2, [1.0, 2.0, float("nan"), 4.0], [0, 1], include_vm=True)
    add_et("err_inf", "error_contract", 2, 2, [1.0, float("inf"), 3.0, 4.0], [0, 1], include_vm=True)
    add_et("err_range_overflow", "error_contract", 2, 2, [1.0, -1e308, 2.0, 1e308], [0, 1], include_vm=True)
    add_et("err_no_variation", "error_contract", 3, 2, [5.0, -3.0, 5.0, -3.0, 5.0, -3.0], [0, 1], include_vm=True)
    add_topsis("err_neg_weight", "error_contract", 2, 2, [0.0, 1.0, 1.0, 0.0], [False, False], [-0.1, 1.0], include_vm=True)
    add_topsis("err_zero_active_weight", "error_contract", 2, 2, [0.0, 1.0, 0.0, 0.0], [True, False], [5.0, 0.0], include_vm=True)
    add_topsis("err_bad_mask", "error_contract", 2, 1, [0.0, 1.0], [True], [1.0], include_vm=True)
    add_topsis("err_out_of_range", "error_contract", 2, 1, [0.0, 1.0001], [False], [1.0], include_vm=True)

    # ------------------------------------------------------------------
    # 3. Algorithmic property test pairs (base + transformed)
    # ------------------------------------------------------------------
    for p_idx in range(10):
        rows = rng.choice([3, 6, 12, 30])
        cols = rng.choice([2, 4, 7])
        dirs = [rng.randint(0, 1) for _ in range(cols)]
        base_vals = [rng.uniform(-50.0, 150.0) for _ in range(rows * cols)]
        # Make sure col 0 varies
        base_vals[0] = -10.0
        base_vals[(rows - 1) * cols] = 200.0
        base_id = f"prop_{p_idx:02d}_base_{rows}x{cols}"
        vm_p = p_idx < 2
        add_et(base_id, "property_test", rows, cols, base_vals, dirs, include_vm=vm_p)

        # 3a. Row permutation
        rperm = list(range(rows))
        rng.shuffle(rperm)
        rvals = [base_vals[r * cols + j] for r in rperm for j in range(cols)]
        add_et(
            f"prop_{p_idx:02d}_row_perm",
            "property_test",
            rows,
            cols,
            rvals,
            dirs,
            include_vm=vm_p,
            meta={"op": "row_perm", "base": base_id, "rperm": rperm},
        )

        # 3b. Column permutation
        cperm = list(range(cols))
        rng.shuffle(cperm)
        cvals = [base_vals[i * cols + c] for i in range(rows) for c in cperm]
        cdirs = [dirs[c] for c in cperm]
        add_et(
            f"prop_{p_idx:02d}_col_perm",
            "property_test",
            rows,
            cols,
            cvals,
            cdirs,
            include_vm=vm_p,
            meta={"op": "col_perm", "base": base_id, "cperm": cperm},
        )

        # 3c. Positive affine transform a*x + b (different a>0, b per col)
        scales = [10.0 ** rng.uniform(-4.0, 4.0) for _ in range(cols)]
        shifts = [rng.uniform(-1e4, 1e4) for _ in range(cols)]
        avals = [scales[j] * base_vals[i * cols + j] + shifts[j] for i in range(rows) for j in range(cols)]
        add_et(
            f"prop_{p_idx:02d}_affine",
            "property_test",
            rows,
            cols,
            avals,
            dirs,
            include_vm=vm_p,
            meta={"op": "affine", "base": base_id},
        )

        # 3d. Constant column insertion
        ins_pos = rng.randint(0, cols)
        cval = rng.uniform(-100.0, 100.0)
        kdirs = dirs[:ins_pos] + [rng.randint(0, 1)] + dirs[ins_pos:]
        kvals = []
        for i in range(rows):
            row_slice = base_vals[i * cols : (i + 1) * cols]
            kvals.extend(row_slice[:ins_pos] + [cval] + row_slice[ins_pos:])
        add_et(
            f"prop_{p_idx:02d}_const_insert",
            "property_test",
            rows,
            cols + 1,
            kvals,
            kdirs,
            include_vm=vm_p,
            meta={"op": "const_insert", "base": base_id, "ins_pos": ins_pos},
        )

    # 3e. Manual TOPSIS weight positive scaling invariance
    z_w = [0.0, 1.0, 0.2, 0.5, 0.25, 0.8, 1.0, 0.0, 0.4, 0.7, 0.6, 1.0]
    w_base = [0.2, 0.5, 0.3]
    add_topsis("prop_wscale_base", "property_test", 4, 3, z_w, [False, False, False], w_base, include_vm=True)
    for tag, factor in [("1e-200", 1e-200), ("7.5", 7.5), ("1e200", 1e200)]:
        add_topsis(
            f"prop_wscale_{tag}",
            "property_test",
            4,
            3,
            z_w,
            [False, False, False],
            [x * factor for x in w_base],
            include_vm=True,
            meta={"op": "weight_scale", "base": "prop_wscale_base"},
        )

    return cases


BLOOD_RUNNER_SRC = r"""namespace mcdm

priv fn push_f64_bits(mut out: std.bytes.Bytes, x: f64) {
    out.push_u64(std.f64.to_bits(x))
    out.push_str("\n")
}

priv fn push_u64_line(mut out: std.bytes.Bytes, x: u64) {
    out.push_u64(x)
    out.push_str("\n")
}

priv fn push_matrix_err(mut out: std.bytes.Bytes, e: MatrixError) {
    match e {
        .TooFewRows => out.push_str("ERR MatrixError.TooFewRows\n"),
        .NoColumns => out.push_str("ERR MatrixError.NoColumns\n"),
        .ShapeMismatch => out.push_str("ERR MatrixError.ShapeMismatch\n"),
        .DirectionMismatch => out.push_str("ERR MatrixError.DirectionMismatch\n"),
        .NonFinite { row, col } => {
            out.push_str("ERR MatrixError.NonFinite ")
            out.push_u64(row)
            out.push_str(" ")
            out.push_u64(col)
            out.push_str("\n")
        },
        .RangeOverflow { col } => {
            out.push_str("ERR MatrixError.RangeOverflow ")
            out.push_u64(col)
            out.push_str("\n")
        },
        .NoVariation => out.push_str("ERR MatrixError.NoVariation\n"),
    }
}

priv fn push_topsis_err(mut out: std.bytes.Bytes, e: TopsisError) {
    match e {
        .InvalidShape => out.push_str("ERR TopsisError.InvalidShape\n"),
        .InvalidMask { col } => {
            out.push_str("ERR TopsisError.InvalidMask ")
            out.push_u64(col)
            out.push_str("\n")
        },
        .InvalidValue { row, col } => {
            out.push_str("ERR TopsisError.InvalidValue ")
            out.push_u64(row)
            out.push_str(" ")
            out.push_u64(col)
            out.push_str("\n")
        },
        .InvalidWeights => out.push_str("ERR TopsisError.InvalidWeights\n"),
        .NumericFailure => out.push_str("ERR TopsisError.NumericFailure\n"),
    }
}

pub fn main() fails { std.sys.IoError, std.Malformed, std.Overflow } {
    provide { std.sys.Host } {
        let raw = std.sys.Fs.read_text("batch_in.txt")?
        let lines = raw.lines()
        let pos = 0u64
        let count = std.num.parse_u64(lines[pos])?
        pos = pos + 1
        let out = std.bytes.Bytes.with_capacity(1048576)
        for _ in 0..count {
            let kind = std.num.parse_u64(lines[pos])?
            let rows = std.num.parse_u64(lines[pos + 1])?
            let cols = std.num.parse_u64(lines[pos + 2])?
            let vlen = std.num.parse_u64(lines[pos + 3])?
            pos = pos + 4
            let vals = Vec.with_capacity<f64>(vlen)
            for _ in 0..vlen {
                let bits = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                vals.push(std.f64.from_bits(bits))
            }
            if kind == 0 {
                let dlen = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                let dirs = Vec.with_capacity<Direction>(dlen)
                for _ in 0..dlen {
                    let d = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    dirs.push(if d == 0 { .Benefit } else { .Cost })
                }
                let m = DecisionMatrix { rows: rows, cols: cols, values: move vals, directions: move dirs }
                try {
                    let r = entropy_topsis(m)?
                    out.push_str("OK_ET\n")
                    for x in r.normalized.values { push_f64_bits(mut out, x) }
                    for c in r.normalized.constant { push_u64_line(mut out, if c { 1 } else { 0 }) }
                    for x in r.entropy { push_f64_bits(mut out, x) }
                    for x in r.evaluation.weights { push_f64_bits(mut out, x) }
                    for x in r.evaluation.d_plus { push_f64_bits(mut out, x) }
                    for x in r.evaluation.d_minus { push_f64_bits(mut out, x) }
                    for x in r.evaluation.scores { push_f64_bits(mut out, x) }
                    for rk in r.evaluation.ranks { push_u64_line(mut out, rk) }
                } catch {
                    MatrixError.TooFewRows => out.push_str("ERR MatrixError.TooFewRows\n"),
                    MatrixError.NoColumns => out.push_str("ERR MatrixError.NoColumns\n"),
                    MatrixError.ShapeMismatch => out.push_str("ERR MatrixError.ShapeMismatch\n"),
                    MatrixError.DirectionMismatch => out.push_str("ERR MatrixError.DirectionMismatch\n"),
                    MatrixError.NonFinite { row, col } => {
                        out.push_str("ERR MatrixError.NonFinite ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    MatrixError.RangeOverflow { col } => {
                        out.push_str("ERR MatrixError.RangeOverflow ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    MatrixError.NoVariation => out.push_str("ERR MatrixError.NoVariation\n"),
                    TopsisError.InvalidShape => out.push_str("ERR TopsisError.InvalidShape\n"),
                    TopsisError.InvalidMask { col } => {
                        out.push_str("ERR TopsisError.InvalidMask ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    TopsisError.InvalidValue { row, col } => {
                        out.push_str("ERR TopsisError.InvalidValue ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    TopsisError.InvalidWeights => out.push_str("ERR TopsisError.InvalidWeights\n"),
                    TopsisError.NumericFailure => out.push_str("ERR TopsisError.NumericFailure\n"),
                }
            } else if kind == 1 {
                let clen = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                let consts = Vec.with_capacity<bool>(clen)
                for _ in 0..clen {
                    let c = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    consts.push(c != 0)
                }
                let wlen = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                let weights = Vec.with_capacity<f64>(wlen)
                for _ in 0..wlen {
                    let bits = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    weights.push(std.f64.from_bits(bits))
                }
                let z = NormalizedMatrix { rows: rows, cols: cols, values: move vals, constant: move consts }
                try {
                    let r = topsis(z, weights)?
                    out.push_str("OK_TOPSIS\n")
                    for x in r.weights { push_f64_bits(mut out, x) }
                    for x in r.d_plus { push_f64_bits(mut out, x) }
                    for x in r.d_minus { push_f64_bits(mut out, x) }
                    for x in r.scores { push_f64_bits(mut out, x) }
                    for rk in r.ranks { push_u64_line(mut out, rk) }
                } catch {
                    e => push_topsis_err(mut out, e),
                }
            } else {
                let clen = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                let consts = Vec.with_capacity<bool>(clen)
                for _ in 0..clen {
                    let c = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    consts.push(c != 0)
                }
                let z = NormalizedMatrix { rows: rows, cols: cols, values: move vals, constant: move consts }
                try {
                    let e = entropy_weights(z)?
                    out.push_str("OK_EW\n")
                    for x in e.entropy { push_f64_bits(mut out, x) }
                    for x in e.weights { push_f64_bits(mut out, x) }
                } catch {
                    e => push_topsis_err(mut out, e),
                }
            }
        }
        std.sys.write_text("batch_out.txt", out.to_str()?)?
    }
}
"""


def write_batch_input(path: Path, cases: list[Case]) -> None:
    lines = [str(len(cases))]
    for c in cases:
        kind_num = {"entropy_topsis": 0, "topsis": 1, "entropy_weights": 2}[c.kind]
        lines.extend([str(kind_num), str(c.rows), str(c.cols), str(len(c.values))])
        lines.extend(str(f64_to_bits(x)) for x in c.values)
        if c.kind == "entropy_topsis":
            lines.append(str(len(c.directions)))
            lines.extend(str(d) for d in c.directions)
        elif c.kind == "topsis":
            lines.append(str(len(c.constant)))
            lines.extend("1" if b else "0" for b in c.constant)
            lines.append(str(len(c.weights)))
            lines.extend(str(f64_to_bits(w)) for w in c.weights)
        else:
            lines.append(str(len(c.constant)))
            lines.extend("1" if b else "0" for b in c.constant)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_batch_output(path: Path, cases: list[Case]) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pos = 0
    results: list[dict[str, Any]] = []
    for c in cases:
        tag = lines[pos]
        pos += 1
        if tag.startswith("ERR "):
            results.append({"error": tag[4:]})
            continue
        if tag == "OK_ET":
            nvals = c.rows * c.cols
            norm = [bits_to_f64(int(lines[pos + k])) for k in range(nvals)]
            pos += nvals
            const = [lines[pos + k] == "1" for k in range(c.cols)]
            pos += c.cols
            ent = [bits_to_f64(int(lines[pos + k])) for k in range(c.cols)]
            pos += c.cols
            weights = [bits_to_f64(int(lines[pos + k])) for k in range(c.cols)]
            pos += c.cols
            dp = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            dm = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            scores = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            ranks = [int(lines[pos + k]) for k in range(c.rows)]
            pos += c.rows
            results.append(
                {
                    "normalized": norm,
                    "constant": const,
                    "entropy": ent,
                    "weights": weights,
                    "d_plus": dp,
                    "d_minus": dm,
                    "scores": scores,
                    "ranks": ranks,
                }
            )
        elif tag == "OK_TOPSIS":
            weights = [bits_to_f64(int(lines[pos + k])) for k in range(c.cols)]
            pos += c.cols
            dp = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            dm = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            scores = [bits_to_f64(int(lines[pos + k])) for k in range(c.rows)]
            pos += c.rows
            ranks = [int(lines[pos + k]) for k in range(c.rows)]
            pos += c.rows
            results.append(
                {"weights": weights, "d_plus": dp, "d_minus": dm, "scores": scores, "ranks": ranks}
            )
        elif tag == "OK_EW":
            ent = [bits_to_f64(int(lines[pos + k])) for k in range(c.cols)]
            pos += c.cols
            weights = [bits_to_f64(int(lines[pos + k])) for k in range(c.cols)]
            pos += c.cols
            results.append({"entropy": ent, "weights": weights})
        else:
            raise RuntimeError(f"Unexpected tag {tag!r} for case {c.case_id}")
    return results


def run_native_batch(cases: list[Case]) -> list[dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="bloodmodel-m4-native-") as tmp:
        tmp_path = Path(tmp)
        for path in PACKAGE.glob("*.blood"):
            if not path.name.endswith("_tests.blood"):
                shutil.copyfile(path, tmp_path / path.name)
        (tmp_path / "runner.blood").write_text(BLOOD_RUNNER_SRC, encoding="utf-8")
        write_batch_input(tmp_path / "batch_in.txt", cases)
        exe_path = tmp_path / ("m4_runner.exe" if sys.platform == "win32" else "m4_runner")
        subprocess.run(
            ["blood", "build", "mcdm.main", "-o", str(exe_path), "--release"],
            cwd=tmp_path,
            check=True,
        )
        subprocess.run([str(exe_path)], cwd=tmp_path, check=True)
        return parse_batch_output(tmp_path / "batch_out.txt", cases)


def generate_vm_test_source(cases: list[Case], refs: dict[str, dict[str, Any]]) -> str:
    """Generate pure Blood tests (runnable on BOTH VM and native) for representative cases."""
    blocks = ["namespace mcdm\n"]

    def f64_vec(xs: list[float]) -> str:
        return "[" + ", ".join(f"std.f64.from_bits({f64_to_bits(x)}u64)" for x in xs) + "]"

    def bool_vec(bs: list[bool]) -> str:
        return "[" + ", ".join("true" if b else "false" for b in bs) + "]"

    def dir_vec(ds: list[int]) -> str:
        return "[" + ", ".join(".Benefit" if d == 0 else ".Cost" for d in ds) + "]"

    def assert_near(expr: str, dec_val: D) -> str:
        bits = f64_to_bits(float(dec_val))
        return (
            f"    {{ let exp = std.f64.from_bits({bits}u64)\n"
            f"      assert std.f64.abs({expr} - exp) <= 1e-12 + 1e-10 * std.f64.abs(exp) }}"
        )

    for c in cases:
        if not c.include_vm:
            continue
        ref = refs[c.case_id]
        lines = [f'test "m4_vm_{c.case_id}" {{']
        if "error" in ref:
            err = ref["error"]
            parts = err.split()
            if parts[0] == "MatrixError.NonFinite":
                pat = f"MatrixError.NonFinite {{ row, col }} => row == {parts[1]} && col == {parts[2]}"
            elif parts[0] == "MatrixError.RangeOverflow":
                pat = f"MatrixError.RangeOverflow {{ col }} => col == {parts[1]}"
            elif parts[0] == "TopsisError.InvalidMask":
                pat = f"TopsisError.InvalidMask {{ col }} => col == {parts[1]}"
            elif parts[0] == "TopsisError.InvalidValue":
                pat = f"TopsisError.InvalidValue {{ row, col }} => row == {parts[1]} && col == {parts[2]}"
            else:
                pat = f"{parts[0]} => true"
            if c.kind == "entropy_topsis":
                lines.append("    let caught = try {")
                lines.append(
                    f"        let _ = entropy_topsis(DecisionMatrix {{ rows: {c.rows}, cols: {c.cols}, "
                    f"values: {f64_vec(c.values)}, directions: {dir_vec(c.directions)} }})?"
                )
                lines.append("        false")
                lines.append(f"    }} catch {{ {pat}, _ => false }}")
                lines.append("    assert caught")
            elif c.kind == "topsis":
                lines.append("    let caught = try {")
                lines.append(
                    f"        let _ = topsis(NormalizedMatrix {{ rows: {c.rows}, cols: {c.cols}, "
                    f"values: {f64_vec(c.values)}, constant: {bool_vec(c.constant)} }}, {f64_vec(c.weights)})?"
                )
                lines.append("        false")
                lines.append(f"    }} catch {{ {pat}, _ => false }}")
                lines.append("    assert caught")
        elif c.kind == "entropy_topsis":
            lines.append(
                f"    let r = entropy_topsis(DecisionMatrix {{ rows: {c.rows}, cols: {c.cols}, "
                f"values: {f64_vec(c.values)}, directions: {dir_vec(c.directions)} }})?"
            )
            for idx, v in enumerate(ref["normalized"]):
                lines.append(assert_near(f"r.normalized.values[{idx}]", v))
            for j, v in enumerate(ref["entropy"]):
                lines.append(assert_near(f"r.entropy[{j}]", v))
                lines.append(assert_near(f"r.evaluation.weights[{j}]", ref["weights"][j]))
            for i in range(c.rows):
                lines.append(assert_near(f"r.evaluation.d_plus[{i}]", ref["d_plus"][i]))
                lines.append(assert_near(f"r.evaluation.d_minus[{i}]", ref["d_minus"][i]))
                lines.append(assert_near(f"r.evaluation.scores[{i}]", ref["scores"][i]))
                if not c.allow_tie_boundary_flip:
                    lines.append(f'    assert r.evaluation.ranks[{i}] == {ref["ranks"][i]}')
        elif c.kind == "topsis":
            lines.append(
                f"    let r = topsis(NormalizedMatrix {{ rows: {c.rows}, cols: {c.cols}, "
                f"values: {f64_vec(c.values)}, constant: {bool_vec(c.constant)} }}, {f64_vec(c.weights)})?"
            )
            for j, v in enumerate(ref["weights"]):
                lines.append(assert_near(f"r.weights[{j}]", v))
            for i in range(c.rows):
                lines.append(assert_near(f"r.d_plus[{i}]", ref["d_plus"][i]))
                lines.append(assert_near(f"r.d_minus[{i}]", ref["d_minus"][i]))
                lines.append(assert_near(f"r.scores[{i}]", ref["scores"][i]))
                if not c.allow_tie_boundary_flip:
                    lines.append(f'    assert r.ranks[{i}] == {ref["ranks"][i]}')
        else:
            lines.append(
                f"    let ew = entropy_weights(NormalizedMatrix {{ rows: {c.rows}, cols: {c.cols}, "
                f"values: {f64_vec(c.values)}, constant: {bool_vec(c.constant)} }})?"
            )
            for j, v in enumerate(ref["entropy"]):
                lines.append(assert_near(f"ew.entropy[{j}]", v))
                lines.append(assert_near(f"ew.weights[{j}]", ref["weights"][j]))
        lines.append("}\n")
        blocks.append("\n".join(lines))
    return "\n".join(blocks)


def run_vm_suite(cases: list[Case], refs: dict[str, dict[str, Any]], run_native: bool = True) -> int:
    vm_cases = [c for c in cases if c.include_vm]
    src = generate_vm_test_source(vm_cases, refs)
    with tempfile.TemporaryDirectory(prefix="bloodmodel-m4-vm-") as tmp:
        tmp_path = Path(tmp)
        for path in PACKAGE.glob("*.blood"):
            if not path.name.endswith("_tests.blood"):
                shutil.copyfile(path, tmp_path / path.name)
        (tmp_path / "m4_vm_tests.blood").write_text(src, encoding="utf-8")
        engines = [["--engine", "vm"]] + ([[]] if run_native else [])
        for flags in engines:
            subprocess.run(["blood", "test", *flags, "-k", "m4_vm_"], cwd=tmp_path, check=True)
    return len(vm_cases)


def compute_reference(c: Case) -> dict[str, Any]:
    if c.kind == "entropy_topsis":
        return ref_entropy_topsis(c.rows, c.cols, c.values, c.directions)
    if c.kind == "topsis":
        z = [dec_from_f64(x) for x in c.values]
        return ref_topsis(c.rows, c.cols, z, c.constant, c.weights)
    z = [dec_from_f64(x) for x in c.values]
    return ref_entropy_weights(c.rows, c.cols, z, c.constant)


def analyze_results(
    cases: list[Case],
    refs: dict[str, dict[str, Any]],
    actuals: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    field_stats: dict[str, dict[str, Any]] = {}
    cat_stats: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    boundary_notes: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}

    def touch_stat(bucket: dict[str, dict[str, Any]], key: str) -> dict[str, Any]:
        if key not in bucket:
            bucket[key] = {
                "count": 0,
                "max_abs": 0.0,
                "max_abs_case": "",
                "max_rel": 0.0,
                "max_rel_case": "",
                "max_ulp": 0,
                "max_ulp_case": "",
                "failures": 0,
            }
        return bucket[key]

    def check_vec(
        case: Case, fname: str, got: list[float], want: list[D]
    ) -> None:
        fs = touch_stat(field_stats, fname)
        cs = touch_stat(cat_stats, case.category)
        with localcontext() as ctx:
            ctx.prec = DEC_PREC
            for idx, (g, w) in enumerate(zip(got, want)):
                fs["count"] += 1
                cs["count"] += 1
                if not math.isfinite(g):
                    fs["failures"] += 1
                    cs["failures"] += 1
                    failures.append(
                        {
                            "case_id": case.case_id,
                            "category": case.category,
                            "field": fname,
                            "index": idx,
                            "got": repr(g),
                            "expected": str(w),
                            "reason": "non-finite",
                        }
                    )
                    continue
                gd = dec_from_f64(g)
                abs_err_d = abs(gd - w)
                abs_err = float(abs_err_d)
                rel_err = float(abs_err_d / abs(w)) if abs(w) > D("1e-15") else 0.0
                ulp = ulp_distance(g, float(w))
                for st in (fs, cs):
                    if abs_err > st["max_abs"]:
                        st["max_abs"] = abs_err
                        st["max_abs_case"] = f"{case.case_id}[{idx}]"
                    if rel_err > st["max_rel"]:
                        st["max_rel"] = rel_err
                        st["max_rel_case"] = f"{case.case_id}[{idx}]"
                    if ulp > st["max_ulp"]:
                        st["max_ulp"] = ulp
                        st["max_ulp_case"] = f"{case.case_id}[{idx}]"
                limit = TOL_ABS + TOL_REL * abs(w)
                if abs_err_d > limit:
                    fs["failures"] += 1
                    cs["failures"] += 1
                    failures.append(
                        {
                            "case_id": case.case_id,
                            "category": case.category,
                            "field": fname,
                            "index": idx,
                            "got": repr(g),
                            "expected": str(w),
                            "abs_err": abs_err,
                            "rel_err": rel_err,
                            "ulp": ulp,
                            "limit": float(limit),
                        }
                    )

    rank_total = 0
    rank_exact = 0
    for case, act in zip(cases, actuals):
        by_id[case.case_id] = act
        ref = refs[case.case_id]
        cs = touch_stat(cat_stats, case.category)
        if "error" in ref or "error" in act:
            cs["count"] += 1
            if ref.get("error") != act.get("error"):
                cs["failures"] += 1
                failures.append(
                    {
                        "case_id": case.case_id,
                        "category": case.category,
                        "field": "error",
                        "got": act.get("error", "OK"),
                        "expected": ref.get("error", "OK"),
                    }
                )
            continue

        for fname in ("normalized", "entropy", "weights", "d_plus", "d_minus", "scores"):
            if fname in ref:
                check_vec(case, fname, act[fname], ref[fname])
        if "constant" in ref and act["constant"] != ref["constant"]:
            cs["failures"] += 1
            failures.append(
                {
                    "case_id": case.case_id,
                    "category": case.category,
                    "field": "constant",
                    "got": act["constant"],
                    "expected": ref["constant"],
                }
            )
        if "ranks" in ref:
            rank_total += 1
            if act["ranks"] == ref["ranks"]:
                rank_exact += 1
            elif case.allow_tie_boundary_flip:
                boundary_notes.append(
                    {
                        "case_id": case.case_id,
                        "got_ranks": act["ranks"],
                        "decimal_ranks": ref["ranks"],
                        "note": "Expected f64 rounding sensitivity right on the 1e-12 tie threshold.",
                    }
                )
            else:
                cs["failures"] += 1
                failures.append(
                    {
                        "case_id": case.case_id,
                        "category": case.category,
                        "field": "ranks",
                        "got": act["ranks"],
                        "expected": ref["ranks"],
                        "got_scores": [repr(s) for s in act["scores"]],
                        "expected_scores": [str(s) for s in ref["scores"]],
                    }
                )

    # Property consistency checks (Blood transformed vs Blood base!)
    prop_checks = 0
    prop_max_diff = 0.0
    for case in cases:
        meta = case.property_meta
        if not meta:
            continue
        base_act = by_id[meta["base"]]
        act = by_id[case.case_id]
        if "error" in base_act or "error" in act:
            continue
        op = meta["op"]
        prop_checks += 1
        if op == "row_perm":
            rperm = meta["rperm"]
            for new_i, old_i in enumerate(rperm):
                diff = abs(act["scores"][new_i] - base_act["scores"][old_i])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-12 or act["ranks"][new_i] != base_act["ranks"][old_i]:
                    failures.append(
                        {
                            "case_id": case.case_id,
                            "category": "property_invariance",
                            "op": op,
                            "row_new": new_i,
                            "row_old": old_i,
                            "score_diff": diff,
                            "rank_got": act["ranks"][new_i],
                            "rank_base": base_act["ranks"][old_i],
                        }
                    )
        elif op == "col_perm":
            cperm = meta["cperm"]
            for new_j, old_j in enumerate(cperm):
                diff = abs(act["weights"][new_j] - base_act["weights"][old_j])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-12:
                    failures.append(
                        {"case_id": case.case_id, "category": "property_invariance", "op": op, "weight_diff": diff}
                    )
            for i in range(case.rows):
                diff = abs(act["scores"][i] - base_act["scores"][i])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-12 or act["ranks"][i] != base_act["ranks"][i]:
                    failures.append(
                        {"case_id": case.case_id, "category": "property_invariance", "op": op, "row": i, "score_diff": diff}
                    )
        elif op in ("affine", "weight_scale"):
            for i in range(case.rows):
                diff = abs(act["scores"][i] - base_act["scores"][i])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-11 or act["ranks"][i] != base_act["ranks"][i]:
                    failures.append(
                        {"case_id": case.case_id, "category": "property_invariance", "op": op, "row": i, "score_diff": diff}
                    )
        elif op == "ew_row_perm":
            for j in range(case.cols):
                diff = abs(act["weights"][j] - base_act["weights"][j])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-12:
                    failures.append(
                        {"case_id": case.case_id, "category": "property_invariance", "op": op, "col": j, "weight_diff": diff}
                    )
        elif op == "const_insert":
            ins = meta["ins_pos"]
            if act["entropy"][ins] != 1.0 or act["weights"][ins] != 0.0:
                failures.append(
                    {
                        "case_id": case.case_id,
                        "category": "property_invariance",
                        "op": op,
                        "ins_entropy": act["entropy"][ins],
                        "ins_weight": act["weights"][ins],
                    }
                )
            for i in range(case.rows):
                diff = abs(act["scores"][i] - base_act["scores"][i])
                prop_max_diff = max(prop_max_diff, diff)
                if diff > 1e-12 or act["ranks"][i] != base_act["ranks"][i]:
                    failures.append(
                        {"case_id": case.case_id, "category": "property_invariance", "op": op, "row": i, "score_diff": diff}
                    )

    summary = {
        "total_cases": len(cases),
        "rank_total": rank_total,
        "rank_exact": rank_exact,
        "boundary_notes": boundary_notes,
        "property_checks": prop_checks,
        "property_max_diff": prop_max_diff,
        "field_stats": field_stats,
        "category_stats": cat_stats,
        "failure_count": len(failures),
    }
    return summary, failures


def print_report(summary: dict[str, Any], vm_count: int | None) -> None:
    print(f"\n=== M4 Cross-Language Precision Analysis (Blood f64 vs Python {DEC_PREC}-digit Decimal) ===")
    print(
        f"Cases: {summary['total_cases']} | Rank matches: {summary['rank_exact']}/{summary['rank_total']} "
        f"| Property pairs: {summary['property_checks']} (max score/weight drift: {summary['property_max_diff']:.3e})"
    )
    if vm_count is not None:
        print(f"VM representative cases passed: {vm_count}")
    print("\nBy output field:")
    print(f"  {'Field':<12} {'Count':>8} {'MaxAbsErr':>12} {'MaxRelErr':>12} {'MaxULP':>10} {'Fail':>6}  Worst Case")
    for fname in ("normalized", "entropy", "weights", "d_plus", "d_minus", "scores"):
        st = summary["field_stats"].get(fname)
        if not st:
            continue
        print(
            f"  {fname:<12} {st['count']:>8} {st['max_abs']:>12.3e} {st['max_rel']:>12.3e} "
            f"{st['max_ulp']:>10} {st['failures']:>6}  {st['max_rel_case'] or st['max_abs_case']}"
        )
    print("\nBy category:")
    print(f"  {'Category':<16} {'Checks':>8} {'MaxAbsErr':>12} {'MaxRelErr':>12} {'MaxULP':>10} {'Fail':>6}")
    for cat, st in summary["category_stats"].items():
        print(
            f"  {cat:<16} {st['count']:>8} {st['max_abs']:>12.3e} {st['max_rel']:>12.3e} "
            f"{st['max_ulp']:>10} {st['failures']:>6}"
        )
    if summary["boundary_notes"]:
        print("\nBoundary notes (1e-12 floating-point threshold sensitivity):")
        for note in summary["boundary_notes"]:
            print(f"  - {note['case_id']}: Blood={note['got_ranks']} vs Decimal={note['decimal_ranks']} ({note['note']})")


def run_suite(seed: int = 20260401, vm_only: bool = False, skip_vm: bool = False) -> int:
    cases = build_cases(seed=seed)
    refs = {c.case_id: compute_reference(c) for c in cases}

    vm_count: int | None = None
    if vm_only:
        vm_count = run_vm_suite(cases, refs, run_native=False)
        print(f"M4 VM suite passed ({vm_count} representative cases).")
        return 0

    if not skip_vm:
        vm_count = run_vm_suite(cases, refs, run_native=True)

    actuals = run_native_batch(cases)
    summary, failures = analyze_results(cases, refs, actuals)
    print_report(summary, vm_count)

    if failures:
        FAILURE_LOG.write_text(
            json.dumps({"seed": seed, "summary": summary, "failures": failures[:100]}, indent=2),
            encoding="utf-8",
        )
        print(f"\nFAILED: {len(failures)} discrepancies recorded in {FAILURE_LOG}")
        for f in failures[:10]:
            print("  FAIL:", f)
        return 1

    if FAILURE_LOG.exists():
        FAILURE_LOG.unlink()
    print("\nPASS: All M4 random batch, extreme stress, property, and error checks passed.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Run BloodModel M4 cross-language validation suite.")
    parser.add_argument("--seed", type=int, default=20260401, help="Fixed RNG seed.")
    parser.add_argument("--vm-only", action="store_true", help="Run only pure VM representative checks.")
    parser.add_argument("--skip-vm", action="store_true", help="Run only native full-batch precision analysis.")
    args = parser.parse_args()
    raise SystemExit(run_suite(seed=args.seed, vm_only=args.vm_only, skip_vm=args.skip_vm))


if __name__ == "__main__":
    main()
