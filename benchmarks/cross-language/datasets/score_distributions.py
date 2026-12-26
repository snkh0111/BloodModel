"""Deterministic synthetic score and decision-matrix distribution generators.

Generates reproducible score profiles (``BMSCR001``) and full decision matrices
(``BMDS0001``) covering ordered, nearly ordered, duplicated, block-swapped,
mixed-run, prefix/suffix, alternating, and tolerance-boundary inputs, along with
exact order-statistic diagnostics (adjacent descending violation count/rate,
duplicate fraction, maximal non-increasing runs, and maximal monotone runs).
"""
from __future__ import annotations

import hashlib
import math
import struct
from typing import Any

import numpy as np

BMDS_MAGIC = b"BMDS0001"
BMSCR_MAGIC = b"BMSCR001"

ALL_DISTRIBUTIONS: tuple[str, ...] = (
    "sorted_desc",
    "sorted_asc",
    "random",
    "nearly_sorted_desc",
    "nearly_sorted_asc",
    "all_equal",
    "many_dups",
    "grouped_ties",
    "two_desc_blocks_swapped",
    "many_desc_blocks_shuffled",
    "variable_len_runs",
    "local_perturbations",
    "long_distance_swaps",
    "random_prefix_sorted_suffix",
    "sorted_prefix_random_suffix",
    "alternating_hi_lo",
    "tolerance_boundary_dense",
)


def compute_score_stats(scores: np.ndarray) -> dict[str, Any]:
    """Compute exact distribution diagnostics on a 1D float64 score array."""
    arr = np.asarray(scores, dtype="<f8")
    n = int(arr.shape[0])
    if n == 0:
        return {
            "n": 0,
            "adj_violations_desc": 0,
            "adj_violation_rate_desc": 0.0,
            "adj_violations_asc": 0,
            "non_increasing_runs": 0,
            "monotone_runs": 0,
            "unique_count": 0,
            "duplicate_fraction": 0.0,
            "min": None,
            "max": None,
        }
    if n == 1:
        v = float(arr[0])
        return {
            "n": 1,
            "adj_violations_desc": 0,
            "adj_violation_rate_desc": 0.0,
            "adj_violations_asc": 0,
            "non_increasing_runs": 1,
            "monotone_runs": 1,
            "unique_count": 1,
            "duplicate_fraction": 0.0,
            "min": v,
            "max": v,
        }
    prev = arr[:-1]
    curr = arr[1:]
    v_desc = int(np.sum(prev < curr))
    v_asc = int(np.sum(prev > curr))
    # Count maximal monotone runs (non-decreasing or non-increasing, direction locked on first strict step)
    diffs = curr - prev
    nz = diffs[diffs != 0.0]
    if nz.size == 0:
        mono_runs = 1
    else:
        signs = np.signbit(nz)  # True for negative (desc), False for positive (asc)
        mono_runs = 1 + int(np.sum(signs[1:] != signs[:-1]))
    uniq = int(np.unique(arr).shape[0])
    return {
        "n": n,
        "adj_violations_desc": v_desc,
        "adj_violation_rate_desc": v_desc / float(n - 1),
        "adj_violations_asc": v_asc,
        "non_increasing_runs": v_desc + 1,
        "monotone_runs": mono_runs,
        "unique_count": uniq,
        "duplicate_fraction": 1.0 - (uniq / float(n)),
        "min": float(arr.min()),
        "max": float(arr.max()),
    }


def _apply_random_swaps(t: np.ndarray, swaps: int, rng: np.random.Generator) -> np.ndarray:
    n = int(t.shape[0])
    if n < 2 or swaps <= 0:
        return t
    ia = rng.integers(0, n, size=swaps)
    ib = rng.integers(0, n, size=swaps)
    for a, b in zip(ia.tolist(), ib.tolist()):
        t[a], t[b] = t[b], t[a]
    return t


def generate_score_profile(
    n: int,
    dist: str,
    seed: int,
    *,
    swap_rate: float = 0.01,
    num_blocks: int = 64,
    num_levels: int = 16,
    group_levels: int = 100,
    prefix_frac: float = 0.2,
    local_window: int = 4,
) -> np.ndarray:
    """Generate a deterministic 1D float64 vector in [0, 1] for ``dist``."""
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    rng = np.random.default_rng(seed)

    if dist == "sorted_desc":
        return np.linspace(1.0, 0.0, n, dtype="<f8")
    if dist == "sorted_asc":
        return np.linspace(0.0, 1.0, n, dtype="<f8")
    if dist == "random":
        t = rng.uniform(0.0, 1.0, size=n).astype("<f8")
        if n >= 2:
            t[0] = 0.0
            t[1] = 1.0
        return t
    if dist == "nearly_sorted_desc":
        t = np.linspace(1.0, 0.0, n, dtype="<f8")
        swaps = max(1, int(round(n * swap_rate))) if swap_rate > 0.0 else 0
        return _apply_random_swaps(t, swaps, rng)
    if dist == "nearly_sorted_asc":
        t = np.linspace(0.0, 1.0, n, dtype="<f8")
        swaps = max(1, int(round(n * swap_rate))) if swap_rate > 0.0 else 0
        return _apply_random_swaps(t, swaps, rng)
    if dist == "all_equal":
        return np.full(n, 0.5, dtype="<f8")
    if dist == "many_dups":
        levels = np.linspace(0.0, 1.0, max(2, num_levels), dtype="<f8")
        t = levels[rng.integers(0, levels.shape[0], size=n)]
        if n >= 2:
            t[0] = 0.0
            t[1] = 1.0
        return t
    if dist == "grouped_ties":
        gl = max(2, min(group_levels, n))
        levels = np.linspace(0.0, 1.0, gl, dtype="<f8")[::-1]
        block = max(1, n // gl)
        t = np.repeat(levels, block)
        if t.shape[0] < n:
            t = np.concatenate([t, np.zeros(n - t.shape[0], dtype="<f8")])
        elif t.shape[0] > n:
            t = t[:n]
        t = t[rng.permutation(n)]
        return t.astype("<f8", copy=False)
    if dist == "two_desc_blocks_swapped":
        t = np.linspace(1.0, 0.0, n, dtype="<f8")
        mid = n // 2
        return np.concatenate([t[mid:], t[:mid]]).astype("<f8", copy=False)
    if dist == "many_desc_blocks_shuffled":
        nb = max(2, min(num_blocks, n))
        base = np.linspace(1.0, 0.0, n, dtype="<f8")
        edges = np.linspace(0, n, nb + 1, dtype=np.int64)
        blocks = [base[edges[i] : edges[i + 1]] for i in range(nb)]
        perm = rng.permutation(nb)
        return np.concatenate([blocks[i] for i in perm]).astype("<f8", copy=False)
    if dist == "variable_len_runs":
        t = np.empty(n, dtype="<f8")
        pos = 0
        run_idx = 0
        while pos < n:
            rem = n - pos
            # Pseudo-random lengths spanning short to long runs
            span = int(rng.integers(max(1, n // 200), max(2, n // 25) + 1))
            span = min(span, rem)
            lo = float(rng.uniform(0.0, 0.6))
            hi = float(rng.uniform(lo + 0.05, 1.0))
            if run_idx % 2 == 0:
                t[pos : pos + span] = np.linspace(hi, lo, span, dtype="<f8")
            else:
                t[pos : pos + span] = np.linspace(lo, hi, span, dtype="<f8")
            pos += span
            run_idx += 1
        if n >= 2:
            t[0] = 0.0
            t[-1] = 1.0
        return t
    if dist == "local_perturbations":
        t = np.linspace(1.0, 0.0, n, dtype="<f8")
        swaps = max(1, int(round(n * swap_rate))) if swap_rate > 0.0 else 0
        w = max(1, min(local_window, n - 1))
        for _ in range(swaps):
            i = int(rng.integers(0, n - 1))
            off = int(rng.integers(1, min(w, n - 1 - i) + 1))
            j = i + off
            t[i], t[j] = t[j], t[i]
        return t
    if dist == "long_distance_swaps":
        t = np.linspace(1.0, 0.0, n, dtype="<f8")
        swaps = max(1, int(round(n * swap_rate))) if swap_rate > 0.0 else 0
        min_gap = max(1, n // 4)
        if n >= 4:
            for _ in range(swaps):
                i = int(rng.integers(0, n - min_gap))
                j = int(rng.integers(i + min_gap, n))
                t[i], t[j] = t[j], t[i]
        elif n >= 2:
            t[0], t[-1] = t[-1], t[0]
        return t
    if dist == "random_prefix_sorted_suffix":
        split = max(1, min(n - 1, int(round(n * prefix_frac))))
        head = rng.uniform(0.0, 1.0, size=split).astype("<f8")
        tail = np.linspace(1.0, 0.0, n - split, dtype="<f8")
        return np.concatenate([head, tail]).astype("<f8", copy=False)
    if dist == "sorted_prefix_random_suffix":
        split = max(1, min(n - 1, int(round(n * (1.0 - prefix_frac)))))
        head = np.linspace(1.0, 0.0, split, dtype="<f8")
        tail = rng.uniform(0.0, 1.0, size=n - split).astype("<f8")
        return np.concatenate([head, tail]).astype("<f8", copy=False)
    if dist == "alternating_hi_lo":
        idx = np.arange(n, dtype="<f8")
        half = (idx // 2) / max(1.0, float(n))
        t = np.where((np.arange(n) % 2) == 0, 1.0 - half, half).astype("<f8")
        if n >= 2:
            t[0] = 1.0
            t[1] = 0.0
        return t
    if dist == "tolerance_boundary_dense":
        # Cluster values around 0.5 in steps straddling 1e-12, plus exact anchors 0.0 and 1.0
        t = np.empty(n, dtype="<f8")
        offsets = np.array([-2.2e-12, -1.1e-12, -1.0e-12, -8.0e-13, -4.0e-13, 0.0, 4.0e-13, 8.0e-13, 1.0e-12, 1.1e-12, 2.2e-12], dtype="<f8")
        # Interleave clusters at 0.25, 0.5, 0.75 so sort faces dense near-ties
        anchors = np.array([0.25, 0.5, 0.75], dtype="<f8")
        a_idx = rng.integers(0, anchors.shape[0], size=n)
        o_idx = rng.integers(0, offsets.shape[0], size=n)
        t = anchors[a_idx] + offsets[o_idx]
        if n >= 2:
            t[0] = 0.0
            t[1] = 1.0
        return t.astype("<f8", copy=False)
    raise ValueError(f"Unknown distribution: {dist!r}")


def write_bmscr(path: Any, scores: np.ndarray) -> str:
    arr = np.asarray(scores, dtype="<f8")
    header = BMSCR_MAGIC + struct.pack("<Q", int(arr.shape[0]))
    blob = header + arr.tobytes()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


def read_bmscr(path: Any) -> np.ndarray:
    raw = path.read_bytes()
    if len(raw) < 16 or raw[:8] != BMSCR_MAGIC:
        raise ValueError(f"Invalid BMSCR001 file: {path}")
    (n,) = struct.unpack("<Q", raw[8:16])
    if len(raw) != 16 + n * 8:
        raise ValueError(f"Truncated BMSCR001 file: {path}")
    return np.frombuffer(raw[16:], dtype="<f8").copy()


def write_bmds_from_matrix(
    path: Any,
    mat: np.ndarray,
    weights: list[float] | None = None,
    dirs: list[int] | None = None,
) -> str:
    arr = np.asarray(mat, dtype="<f8")
    rows, cols = int(arr.shape[0]), int(arr.shape[1])
    if weights is None:
        weights = [1.0 / cols] * cols
    if dirs is None:
        dirs = [0] * cols
    hdr = BMDS_MAGIC + struct.pack("<IIQQQQ", 1, 1, rows, cols, len(weights), len(dirs))
    wb = struct.pack(f"<{len(weights)}d", *weights)
    db = bytes(dirs)
    blob = hdr + arr.tobytes() + wb + db
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()


def write_bmds_from_distribution(
    path: Any,
    rows: int,
    cols: int,
    dist: str,
    seed: int,
    **kwargs: Any,
) -> tuple[str, dict[str, Any]]:
    """Build a valid non-constant ``BMDS0001`` matrix for ``dist``.

    For ``dist == "random"``, fills every entry independently from Uniform(0, 1).
    For all other distributions, repeats the generated 1D profile across all
    benefit columns with equal weights so the theoretical TOPSIS score matches
    the profile (except ``all_equal``, which intentionally triggers ``NoVariation``).
    """
    if dist == "random":
        rng = np.random.default_rng(seed)
        mat = rng.uniform(0.0, 1.0, size=(rows, cols)).astype("<f8")
        mat[0, :] = 0.0
        mat[1, :] = 1.0
        profile_stats = compute_score_stats(mat[:, 0])
    else:
        t = generate_score_profile(rows, dist, seed, **kwargs)
        mat = np.repeat(t[:, None], cols, axis=1)
        profile_stats = compute_score_stats(t)
    sha = write_bmds_from_matrix(path, mat)
    return sha, {
        "file": path.name,
        "rows": rows,
        "cols": cols,
        "distribution": dist,
        "seed": seed,
        "params": dict(kwargs),
        "sha256": sha,
        "size_bytes": path.stat().st_size,
        "profile_stats": profile_stats,
    }
