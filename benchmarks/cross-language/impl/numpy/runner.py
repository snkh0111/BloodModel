"""Vectorized NumPy runner for BloodModel cross-language benchmarks (Track A).

Uses contiguous C-order float64 arrays, broadcasting, and vectorized reductions.
Only the non-chaining competition-rank leader pass after argsort uses a short
linear scan (disclosed in protocol/methodology.md and docs/reports/M8C.2.md).
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
import struct
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "harness"))
import common  # noqa: E402


class RunnerError(Exception):
    def __init__(self, category: str, message: str) -> None:
        super().__init__(message)
        self.category = category
        self.message = message


def _read_bmds_np(path: Path) -> tuple[int, int, np.ndarray, np.ndarray, np.ndarray, int, str]:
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
    values = np.frombuffer(data, dtype="<f8", count=n_elems, offset=off).reshape((rows, cols)).astype(np.float64, order="C", copy=False)
    off += n_elems * 8
    weights = np.frombuffer(data, dtype="<f8", count=w_len, offset=off).astype(np.float64, copy=False)
    off += w_len * 8
    dirs = np.frombuffer(data, dtype=np.uint8, count=d_len, offset=off)
    if np.any((dirs != 0) & (dirs != 1)):
        raise RunnerError("FormatError", "Invalid direction byte")
    if not np.all(np.isfinite(values)):
        raise RunnerError("NonFinite", "Non-finite value in decision matrix")

    # Vectorized uint64 view for exact input-read proof
    in_hash = common.fnv1a_f64_seq(values.ravel().tolist())
    return rows, cols, values, weights, dirs, len(data), in_hash


def _normalize(values: np.ndarray, dirs: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    lo = values.min(axis=0)
    hi = values.max(axis=0)
    constant = hi == lo
    if np.all(constant):
        raise RunnerError("NoVariation", "All columns are constant")
    span = hi - lo
    if not np.all(np.isfinite(span[~constant])):
        raise RunnerError("RangeOverflow", "Column range overflow")

    active = ~constant
    out = np.zeros_like(values, dtype=np.float64, order="C")
    if np.any(active):
        act_span = span[active]
        act_vals = values[:, active]
        act_cost = dirs[active] == 1
        delta = np.where(act_cost, hi[active] - act_vals, act_vals - lo[active])
        out[:, active] = delta / act_span
    nlo = out.min(axis=0)
    nhi = out.max(axis=0)
    return out, constant, nlo, nhi


def _entropy_weights(z: np.ndarray, constant: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rows, cols = z.shape
    ln_n = float(np.log(rows))
    entropy = np.ones(cols, dtype=np.float64)
    div = np.zeros(cols, dtype=np.float64)
    active = ~constant
    if np.any(active):
        za = z[:, active]
        col_sums = za.sum(axis=0)
        if np.any(~np.isfinite(col_sums)) or np.any(col_sums <= 0.0):
            raise RunnerError("NumericFailure", "Invalid column sum in entropy")
        p = za / col_sums
        with np.errstate(divide="ignore", invalid="ignore"):
            terms = np.where(p > 0.0, -p * np.log(np.where(p > 0.0, p, 1.0)), 0.0)
        h = np.clip(terms.sum(axis=0) / ln_n, 0.0, 1.0)
        d = 1.0 - h
        if np.any(~np.isfinite(d)) or np.any(d < 0.0) or np.any(d > 1.0 + 1e-12):
            raise RunnerError("NumericFailure", "Invalid divergence in entropy")
        entropy[active] = h
        div[active] = np.minimum(d, 1.0)
    peak = float(div.max())
    if peak <= 0.0:
        raise RunnerError("InvalidWeights", "All divergences are zero")
    scaled = np.where(active, div / peak, 0.0)
    total = float(scaled.sum())
    if total <= 0.0 or not np.isfinite(total):
        raise RunnerError("InvalidWeights", "Invalid divergence sum")
    return entropy, scaled / total


def _competition_ranks(scores: np.ndarray) -> np.ndarray:
    n = scores.shape[0]
    order = np.argsort(-scores, kind="mergesort")
    sorted_scores = scores[order]
    # Non-chaining competition-rank leader grouping (exact descending order first)
    ranks_sorted = np.empty(n, dtype=np.uint64)
    leader = 0
    for k in range(n):
        if sorted_scores[leader] - sorted_scores[k] > 1e-12:
            leader = k
        ranks_sorted[k] = leader + 1
    ranks = np.empty(n, dtype=np.uint64)
    ranks[order] = ranks_sorted
    return ranks


def _topsis(
    z: np.ndarray,
    constant: np.ndarray,
    nlo: np.ndarray,
    nhi: np.ndarray,
    raw_weights: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    if raw_weights.shape[0] != z.shape[1]:
        raise RunnerError("InvalidWeights", "Weights length mismatch")
    if np.any(~np.isfinite(raw_weights)) or np.any(raw_weights < 0.0):
        raise RunnerError("InvalidWeights", "Non-finite or negative weight")
    active = ~constant
    peak = float(raw_weights[active].max()) if np.any(active) else 0.0
    if peak == 0.0:
        raise RunnerError("InvalidWeights", "All active weights are zero")
    scaled = np.where(active, raw_weights / peak, 0.0)
    w = scaled / float(scaled.sum())

    dp_terms = w * (nhi - z)
    dm_terms = w * (z - nlo)
    peak_p = dp_terms.max(axis=1)
    peak_m = dm_terms.max(axis=1)
    tiny = float(np.ldexp(1.0, -450))
    up = float(np.ldexp(1.0, 600))
    down = float(np.ldexp(1.0, -600))

    d_plus = np.sqrt((dp_terms * dp_terms).sum(axis=1))
    d_minus = np.sqrt((dm_terms * dm_terms).sum(axis=1))
    small_p = (peak_p > 0.0) & (peak_p < tiny)
    if np.any(small_p):
        t = dp_terms[small_p] * up
        d_plus[small_p] = np.sqrt((t * t).sum(axis=1)) * down
    small_m = (peak_m > 0.0) & (peak_m < tiny)
    if np.any(small_m):
        t = dm_terms[small_m] * up
        d_minus[small_m] = np.sqrt((t * t).sum(axis=1)) * down

    denom = d_plus + d_minus
    if np.any(~np.isfinite(denom)) or np.any(denom <= 0.0):
        raise RunnerError("NumericFailure", "Zero or non-finite TOPSIS denominator")
    scores = d_minus / denom
    ranks = _competition_ranks(scores)
    return w, d_plus, d_minus, scores, ranks


def main() -> None:
    parser = argparse.ArgumentParser(description="Vectorized NumPy BMDS0001 runner (Track A).")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--workload", choices=("normalize", "entropy_weights", "topsis", "entropy_topsis"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--track", choices=("a", "b"), default="a")
    parser.add_argument("--dataset-id", default=None)
    args = parser.parse_args()

    np_ver = importlib.metadata.version("numpy")
    dataset_id = args.dataset_id or args.input.stem
    meta: dict = {
        "format": "BMOUT001",
        "implementation": "python_numpy",
        "track": "track_a_math_equiv",
        "implementation_version": f"numpy-{np_ver}",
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
    if args.track == "b":
        meta["error_category"] = "Unsupported"
        meta["error_message"] = "Vectorized NumPy implements Track A only; Track B compensated scalar loops are intentionally omitted."
        print(json.dumps(meta))
        raise SystemExit(1)

    try:
        rows, cols, values, raw_weights, dirs, bytes_read, in_hash = _read_bmds_np(args.input)
        meta["rows"] = rows
        meta["cols"] = cols
        meta["input_bytes_read"] = bytes_read
        meta["input_values_fnv1a64"] = in_hash

        z, constant, nlo, nhi = _normalize(values, dirs)
        flags = common.WORKLOAD_FLAGS[args.workload]
        kwargs: dict = {}
        if args.workload == "normalize":
            kwargs = {"normalized_values": z.ravel(), "constant_mask": constant}
        elif args.workload == "entropy_weights":
            ent, ew = _entropy_weights(z, constant)
            kwargs = {"entropy": ent, "weights": ew}
        elif args.workload == "topsis":
            w, dp, dm, sc, rk = _topsis(z, constant, nlo, nhi, raw_weights)
            kwargs = {"weights": w, "d_plus": dp, "d_minus": dm, "scores": sc, "ranks": rk}
        else:
            ent, ew = _entropy_weights(z, constant)
            w, dp, dm, sc, rk = _topsis(z, constant, nlo, nhi, ew)
            kwargs = {
                "normalized_values": z.ravel(),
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
