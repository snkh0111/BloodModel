"""Pure Python stdlib runner for BloodModel cross-language benchmarks (Track A & Track B).

Uses strictly Python stdlib (array, json, math, pathlib, struct, sys).
No NumPy, SciPy, Pandas, Numba, Cython, or native extensions.
"""
from __future__ import annotations

import argparse
from array import array
import json
import math
from pathlib import Path
import struct
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "harness"))
import common  # noqa: E402


class RunnerError(Exception):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category
        self.message = message


def _add_comp(hi: float, lo: float, x: float) -> tuple[float, float]:
    t = hi + x
    c = (hi - t) + x if abs(hi) >= abs(x) else (x - t) + hi
    return t, lo + c


def _divergence_term(t: float, u: float) -> float:
    if t == 0.0:
        return 1.0
    if abs(u) < 0.05:
        poly = (
            1.0 / 2.0
            + u
            * (
                -1.0 / 6.0
                + u
                * (
                    1.0 / 12.0
                    + u
                    * (
                        -1.0 / 20.0
                        + u
                        * (
                            1.0 / 30.0
                            + u
                            * (
                                -1.0 / 42.0
                                + u * (1.0 / 56.0 + u * (-1.0 / 72.0 + u * (1.0 / 90.0 + u * (-1.0 / 110.0 + u / 132.0))))
                            )
                        )
                    )
                )
            )
        )
        return u * u * poly
    if 0.5 <= t <= 1.5:
        return t * math.log1p(u) - u
    return t * math.log(t) - u


def _column_pow2_scale(hi: float) -> float:
    if hi < 1e-200:
        return math.ldexp(1.0, 800)
    if hi < 1e-100:
        return math.ldexp(1.0, 400)
    return 1.0


def _read_bmds_array(path: Path) -> tuple[int, int, array, array, bytes, int, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise RunnerError("IoError", str(exc)) from exc
    if len(data) < common.HEADER_SIZE:
        raise RunnerError("FormatError", "Truncated BMDS0001 header")
    magic, version, flags, rows, cols, w_len, d_len = common.HEADER_STRUCT.unpack_from(data, 0)
    if magic != common.MAGIC:
        raise RunnerError("FormatError", "Invalid BMDS0001 magic")
    if version != common.FORMAT_VERSION or flags != common.FLAG_LE_F64_ROW_MAJOR:
        raise RunnerError("FormatError", "Unsupported BMDS0001 version or flags")
    if rows > (1 << 32) or cols > (1 << 32):
        raise RunnerError("ShapeMismatch", "Implausible dimensions")
    n_elems = rows * cols
    expected = common.HEADER_SIZE + (n_elems + w_len) * 8 + d_len
    if len(data) != expected:
        raise RunnerError("ShapeMismatch", f"File size {len(data)} != expected {expected}")
    if rows < 2:
        raise RunnerError("TooFewRows", f"rows={rows} < 2")
    if cols == 0:
        raise RunnerError("NoColumns", "cols == 0")
    if d_len != cols:
        raise RunnerError("DirectionMismatch", f"directions_len={d_len} != cols={cols}")
    if w_len != cols:
        raise RunnerError("InvalidWeights", f"weights_len={w_len} != cols={cols}")

    off = common.HEADER_SIZE
    vals = array("d")
    vals.frombytes(data[off : off + n_elems * 8])
    off += n_elems * 8
    weights = array("d")
    weights.frombytes(data[off : off + w_len * 8])
    off += w_len * 8
    dirs = data[off : off + d_len]
    if sys.byteorder != "little":
        vals.byteswap()
        weights.byteswap()
    if any(b not in (0, 1) for b in dirs):
        raise RunnerError("FormatError", "Invalid direction byte")

    in_hash = common.fnv1a_f64_seq(vals)
    return rows, cols, vals, weights, dirs, len(data), in_hash


def _validate_raw(rows: int, cols: int, values: array, dirs: bytes) -> None:
    if rows < 2:
        raise RunnerError("TooFewRows", "rows < 2")
    if cols == 0:
        raise RunnerError("NoColumns", "cols == 0")
    if len(values) != rows * cols:
        raise RunnerError("ShapeMismatch", "values length mismatch")
    if len(dirs) != cols:
        raise RunnerError("DirectionMismatch", "directions length mismatch")
    for idx, x in enumerate(values):
        if not math.isfinite(x):
            raise RunnerError("NonFinite", f"non-finite value at row={idx // cols} col={idx % cols}")


def _normalize(rows: int, cols: int, values: array, dirs: bytes) -> tuple[array, list[bool], array, array]:
    _validate_raw(rows, cols, values, dirs)
    out = array("d", [0.0]) * (rows * cols)
    constant = [False] * cols
    lo_vec = array("d", [0.0]) * cols
    hi_vec = array("d", [0.0]) * cols
    varying = False
    for j in range(cols):
        lo = hi = values[j]
        for i in range(1, rows):
            x = values[i * cols + j]
            if x < lo:
                lo = x
            if x > hi:
                hi = x
        if hi == lo:
            constant[j] = True
            lo_vec[j] = 0.0
            hi_vec[j] = 0.0
            continue
        varying = True
        span = hi - lo
        if not math.isfinite(span):
            raise RunnerError("RangeOverflow", f"range overflow in col={j}")
        is_cost = dirs[j] == 1
        lo_vec[j] = 0.0
        hi_vec[j] = 1.0
        for i in range(rows):
            k = i * cols + j
            x = values[k]
            out[k] = (hi - x) / span if is_cost else (x - lo) / span
        # Compute observed normalized bounds matching checked_bounds
        nlo = nhi = out[j]
        for i in range(1, rows):
            nx = out[i * cols + j]
            if nx < nlo:
                nlo = nx
            if nx > nhi:
                nhi = nx
        lo_vec[j] = nlo
        hi_vec[j] = nhi
    if not varying:
        raise RunnerError("NoVariation", "all columns are constant")
    return out, constant, lo_vec, hi_vec


def _entropy_weights_track_a(
    rows: int, cols: int, z: array, constant: list[bool]
) -> tuple[array, array]:
    n = float(rows)
    ln_n = math.log(n)
    entropy = array("d", [1.0]) * cols
    div = array("d", [0.0]) * cols
    peak = 0.0
    for j in range(cols):
        if constant[j]:
            continue
        col_sum = math.fsum(z[i * cols + j] for i in range(rows))
        if col_sum <= 0.0 or not math.isfinite(col_sum):
            raise RunnerError("NumericFailure", f"invalid column sum col={j}")
        terms = []
        for i in range(rows):
            val = z[i * cols + j]
            if val > 0.0:
                p = val / col_sum
                terms.append(-p * math.log(p))
        h = math.fsum(terms) / ln_n
        if h < 0.0:
            h = 0.0
        elif h > 1.0:
            h = 1.0
        d = 1.0 - h
        if d < 0.0 or d > 1.0 + 1e-12 or not math.isfinite(d):
            raise RunnerError("NumericFailure", f"invalid divergence col={j}")
        clamped_d = 1.0 if d > 1.0 else d
        entropy[j] = h
        div[j] = clamped_d
        if clamped_d > peak:
            peak = clamped_d
    if peak <= 0.0:
        raise RunnerError("InvalidWeights", "all divergences are zero")
    scaled = [0.0 if constant[j] else div[j] / peak for j in range(cols)]
    total = math.fsum(scaled)
    if total <= 0.0 or not math.isfinite(total):
        raise RunnerError("InvalidWeights", "invalid divergence total")
    weights = array("d", [s / total for s in scaled])
    return entropy, weights


def _entropy_weights_track_b(
    rows: int, cols: int, z: array, constant: list[bool], hi_vec: array
) -> tuple[array, array]:
    n = float(rows)
    ln_n = math.log(n)
    scale = n * ln_n
    entropy = array("d", [1.0]) * cols
    weights = array("d", [0.0]) * cols
    peak = 0.0
    for j in range(cols):
        if constant[j]:
            continue
        x_scale = _column_pow2_scale(hi_vec[j])
        s_hi = 0.0
        s_lo = 0.0
        for i in range(rows):
            s_hi, s_lo = _add_comp(s_hi, s_lo, z[i * cols + j] * x_scale)
        sum_hi = s_hi + s_lo
        sum_lo = (s_hi - sum_hi) + s_lo
        sum_val = sum_hi
        if sum_val <= 0.0 or not math.isfinite(sum_val):
            raise RunnerError("NumericFailure", f"invalid column sum col={j}")
        d_hi = 0.0
        d_lo = 0.0
        for i in range(rows):
            s = z[i * cols + j] * x_scale
            if s == 0.0:
                d_hi, d_lo = _add_comp(d_hi, d_lo, 1.0)
            else:
                p_hi = n * s
                p_lo = math.fma(n, s, -p_hi) if hasattr(math, "fma") else 0.0
                t = p_hi / sum_val
                u = ((p_hi - sum_hi) + (p_lo - sum_lo)) / sum_val
                d_hi, d_lo = _add_comp(d_hi, d_lo, _divergence_term(t, u))
        d = (d_hi + d_lo) / scale
        if not math.isfinite(d) or d < 0.0 or d > 1.0 + 1e-12:
            raise RunnerError("NumericFailure", f"invalid divergence col={j}")
        clamped_d = 1.0 if d > 1.0 else d
        weights[j] = clamped_d
        if clamped_d > peak:
            peak = clamped_d
        if clamped_d <= 0.5:
            entropy[j] = 1.0 - clamped_d
        else:
            h_hi = 0.0
            h_lo = 0.0
            for i in range(rows):
                s = z[i * cols + j] * x_scale
                if s > 0.0:
                    p = s / sum_val
                    if p > 0.5:
                        q = ((s - sum_hi) - sum_lo) / sum_val
                        term = -p * math.log1p(q)
                    else:
                        term = -p * math.log(p)
                    h_hi, h_lo = _add_comp(h_hi, h_lo, term)
            h = (h_hi + h_lo) / ln_n
            entropy[j] = 0.0 if h < 0.0 else (1.0 if h > 1.0 else h)
    if peak <= 0.0:
        raise RunnerError("InvalidWeights", "all divergences are zero")
    t_hi = 0.0
    t_lo = 0.0
    for j in range(cols):
        if not constant[j]:
            sc = weights[j] / peak
            weights[j] = sc
            t_hi, t_lo = _add_comp(t_hi, t_lo, sc)
    total = t_hi + t_lo
    if total <= 0.0 or not math.isfinite(total):
        raise RunnerError("InvalidWeights", "invalid total divergence")
    for j in range(cols):
        weights[j] = weights[j] / total
    return entropy, weights


def _effective_weights(cols: int, constant: list[bool], raw_weights: array, track_b: bool) -> array:
    if len(raw_weights) != cols:
        raise RunnerError("InvalidWeights", "weights length mismatch")
    peak = 0.0
    for j in range(cols):
        w = raw_weights[j]
        if not math.isfinite(w) or w < 0.0:
            raise RunnerError("InvalidWeights", f"invalid weight col={j}")
        if not constant[j] and w > peak:
            peak = w
    if peak == 0.0:
        raise RunnerError("InvalidWeights", "all active weights are zero")
    scaled = [0.0 if constant[j] else raw_weights[j] / peak for j in range(cols)]
    if track_b:
        a_hi = 0.0
        a_lo = 0.0
        for j in range(cols):
            if not constant[j]:
                a_hi, a_lo = _add_comp(a_hi, a_lo, scaled[j])
        total = a_hi + a_lo
    else:
        total = math.fsum(scaled)
    return array("d", [s / total for s in scaled])


def _competition_ranks(scores: array) -> array:
    n = len(scores)
    order = sorted(range(n), key=scores.__getitem__, reverse=True)
    ranks = array("Q", [0]) * n
    leader = 0
    for k in range(n):
        if scores[order[leader]] - scores[order[k]] > 1e-12:
            leader = k
        ranks[order[k]] = leader + 1
    return ranks


def _topsis(
    rows: int,
    cols: int,
    z: array,
    constant: list[bool],
    lo_vec: array,
    hi_vec: array,
    raw_weights: array,
    track_b: bool,
) -> tuple[array, array, array, array, array]:
    w = _effective_weights(cols, constant, raw_weights, track_b)
    d_plus = array("d", [0.0]) * rows
    d_minus = array("d", [0.0]) * rows
    scores = array("d", [0.0]) * rows
    tiny = math.ldexp(1.0, -450)
    up = math.ldexp(1.0, 600)
    down = math.ldexp(1.0, -600)
    for i in range(rows):
        base = i * cols
        peak_p = 0.0
        peak_m = 0.0
        sp_hi = sp_lo = 0.0
        sm_hi = sm_lo = 0.0
        for j in range(cols):
            x = z[base + j]
            tp = w[j] * (hi_vec[j] - x)
            tm = w[j] * (x - lo_vec[j])
            if tp > peak_p:
                peak_p = tp
            if tm > peak_m:
                peak_m = tm
            if track_b:
                sp_hi, sp_lo = _add_comp(sp_hi, sp_lo, tp * tp)
                sm_hi, sm_lo = _add_comp(sm_hi, sm_lo, tm * tm)
            else:
                sp_hi += tp * tp
                sm_hi += tm * tm
        if peak_p == 0.0:
            dp = 0.0
        elif peak_p < tiny:
            acc_hi = acc_lo = 0.0
            for j in range(cols):
                t = w[j] * (hi_vec[j] - z[base + j]) * up
                acc_hi, acc_lo = _add_comp(acc_hi, acc_lo, t * t)
            dp = math.sqrt(acc_hi + acc_lo) * down
        else:
            dp = math.sqrt(sp_hi + sp_lo)
        if peak_m == 0.0:
            dm = 0.0
        elif peak_m < tiny:
            acc_hi = acc_lo = 0.0
            for j in range(cols):
                t = w[j] * (z[base + j] - lo_vec[j]) * up
                acc_hi, acc_lo = _add_comp(acc_hi, acc_lo, t * t)
            dm = math.sqrt(acc_hi + acc_lo) * down
        else:
            dm = math.sqrt(sm_hi + sm_lo)
        denom = dp + dm
        if denom <= 0.0 or not math.isfinite(denom):
            raise RunnerError("NumericFailure", f"invalid denominator row={i}")
        d_plus[i] = dp
        d_minus[i] = dm
        scores[i] = dm / denom
    ranks = _competition_ranks(scores)
    return w, d_plus, d_minus, scores, ranks


def main() -> None:
    parser = argparse.ArgumentParser(description="Pure Python BMDS0001 runner.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--workload", choices=("normalize", "entropy_weights", "topsis", "entropy_topsis"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--track", choices=("a", "b"), default="a")
    parser.add_argument("--dataset-id", default=None)
    args = parser.parse_args()

    dataset_id = args.dataset_id or args.input.stem
    track_name = "track_b_numerically_matched" if args.track == "b" else "track_a_math_equiv"
    meta: dict = {
        "format": "BMOUT001",
        "implementation": "python_pure",
        "track": track_name,
        "implementation_version": f"python-{sys.version.split()[0]}",
        "workload": args.workload,
        "dataset_id": dataset_id,
        "rows": None,
        "cols": None,
        "input_bytes_read": 0,
        "input_values_fnv1a64": None,
        "status": "error",
        "error_category": None,
        "error_message": None,
        "checksum_u64": None,
        "output_file": None,
    }
    try:
        rows, cols, values, raw_weights, dirs, bytes_read, in_hash = _read_bmds_array(args.input)
        meta["rows"] = rows
        meta["cols"] = cols
        meta["input_bytes_read"] = bytes_read
        meta["input_values_fnv1a64"] = in_hash

        z, constant, lo_vec, hi_vec = _normalize(rows, cols, values, dirs)
        flags = common.WORKLOAD_FLAGS[args.workload]
        kwargs: dict = {}
        track_b = args.track == "b"
        if args.workload == "normalize":
            kwargs = {"normalized_values": z, "constant_mask": constant}
        elif args.workload == "entropy_weights":
            ent, ew = _entropy_weights_track_b(rows, cols, z, constant, hi_vec) if track_b else _entropy_weights_track_a(rows, cols, z, constant)
            kwargs = {"entropy": ent, "weights": ew}
        elif args.workload == "topsis":
            w, dp, dm, sc, rk = _topsis(rows, cols, z, constant, lo_vec, hi_vec, raw_weights, track_b)
            kwargs = {"weights": w, "d_plus": dp, "d_minus": dm, "scores": sc, "ranks": rk}
        else:
            ent, ew = _entropy_weights_track_b(rows, cols, z, constant, hi_vec) if track_b else _entropy_weights_track_a(rows, cols, z, constant)
            w, dp, dm, sc, rk = _topsis(rows, cols, z, constant, lo_vec, hi_vec, ew, track_b)
            kwargs = {
                "normalized_values": z,
                "constant_mask": constant,
                "entropy": ent,
                "weights": w,
                "d_plus": dp,
                "d_minus": dm,
                "scores": sc,
                "ranks": rk,
            }
        checksum = common.write_bmout(args.output, rows, cols, flags, **kwargs)
        meta["status"] = "ok"
        meta["checksum_u64"] = f"{checksum:016x}"
        meta["output_file"] = str(args.output)
    except RunnerError as exc:
        meta["error_category"] = exc.category
        meta["error_message"] = exc.message
    except (OSError, ValueError, struct.error) as exc:
        meta["error_category"] = "FormatError"
        meta["error_message"] = str(exc)

    print(json.dumps(meta))
    if meta["status"] != "ok":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
