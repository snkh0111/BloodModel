"""Pure Python stdlib statistical primitives for benchmark analysis.

Explicit conventions (all documented in output metadata):
- Quantiles: Type 7 (R-7 / numpy default / Python ``statistics.quantiles(..., method='inclusive')``)
  with linear interpolation between order statistics.
- Standard deviation: Sample standard deviation with Bessel's correction (ddof=1);
  returns ``None`` when ``n < 2``.
- Coefficient of variation (CV): ``sample_stdev / mean``; returns ``None`` when
  ``n < 2`` or ``mean == 0``.
- MAD: Raw unscaled Median Absolute Deviation ``median(|x_i - median(x)|)``.
- Relative MAD: ``MAD / median(x)``; returns ``None`` when ``median(x) == 0``.
- Non-finite values (NaN, +/-Inf) and booleans are strictly rejected with ``ValueError``.
- Paired bootstrap uses deterministic ``common.SplitMix64`` PRNG over **rounds**
  (never naive resampling of batch samples inside rounds).
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Sequence

import sys
from pathlib import Path

_HARNESS = Path(__file__).resolve().parent.parent / "harness"
if str(_HARNESS) not in sys.path:
    sys.path.insert(0, str(_HARNESS))
import common  # noqa: E402

STAT_CONVENTIONS = {
    "quantile_method": "type7_linear_inclusive (h = (n - 1) * p)",
    "stdev_method": "sample_stdev_ddof1 (Bessel-corrected; None for n < 2)",
    "cv_method": "sample_stdev / mean (None for n < 2 or mean == 0)",
    "mad_method": "raw_unscaled_median_abs_deviation (no 1.4826 normal scaling)",
    "relative_mad_method": "mad / median (None for median == 0)",
    "non_finite_policy": "fail_closed_value_error",
    "bootstrap_prng": "splitmix64-v1",
}


def _validate_finite_sequence(values: Sequence[float], name: str = "values") -> list[float]:
    if not values:
        raise ValueError(f"{name} must not be empty")
    out: list[float] = []
    for idx, v in enumerate(values):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"{name}[{idx}] must be a real number, got {type(v).__name__}")
        fv = float(v)
        if not math.isfinite(fv):
            raise ValueError(f"{name}[{idx}] is non-finite: {v!r}")
        out.append(fv)
    return out


def quantile_inclusive(sorted_xs: Sequence[float], p: float) -> float:
    """Compute Type 7 (R-7 / inclusive) quantile on an already-sorted finite sequence."""
    if not (0.0 <= p <= 1.0):
        raise ValueError(f"p must be in [0, 1], got {p}")
    n = len(sorted_xs)
    if n == 0:
        raise ValueError("Cannot compute quantile of empty sequence")
    if n == 1:
        return float(sorted_xs[0])
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_xs[lo])
    frac = pos - lo
    return float(sorted_xs[lo] * (1.0 - frac) + sorted_xs[hi] * frac)


def median(xs: Sequence[float]) -> float:
    vals = sorted(_validate_finite_sequence(xs))
    return quantile_inclusive(vals, 0.5)


def mean(xs: Sequence[float]) -> float:
    vals = _validate_finite_sequence(xs)
    return math.fsum(vals) / len(vals)


def sample_stdev(xs: Sequence[float]) -> float | None:
    vals = _validate_finite_sequence(xs)
    n = len(vals)
    if n < 2:
        return None
    mu = math.fsum(vals) / n
    ss = math.fsum((x - mu) ** 2 for x in vals)
    return math.sqrt(ss / (n - 1))


def coefficient_of_variation(xs: Sequence[float]) -> float | None:
    vals = _validate_finite_sequence(xs)
    if len(vals) < 2:
        return None
    mu = math.fsum(vals) / len(vals)
    if mu == 0.0:
        return None
    sd = sample_stdev(vals)
    assert sd is not None
    return sd / mu


def median_abs_deviation(xs: Sequence[float]) -> float:
    vals = _validate_finite_sequence(xs)
    med = quantile_inclusive(sorted(vals), 0.5)
    devs = sorted(abs(x - med) for x in vals)
    return quantile_inclusive(devs, 0.5)


def relative_mad(xs: Sequence[float]) -> float | None:
    vals = _validate_finite_sequence(xs)
    med = quantile_inclusive(sorted(vals), 0.5)
    if med == 0.0:
        return None
    devs = sorted(abs(x - med) for x in vals)
    return quantile_inclusive(devs, 0.5) / med


def geometric_mean(xs: Sequence[float]) -> float | None:
    vals = _validate_finite_sequence(xs)
    if any(x <= 0.0 for x in vals):
        return None
    return math.exp(math.fsum(math.log(x) for x in vals) / len(vals))


def describe_series(xs: Sequence[float]) -> dict[str, Any]:
    """Compute complete descriptive summary statistics for a finite real sequence."""
    vals = _validate_finite_sequence(xs)
    s = sorted(vals)
    n = len(s)
    mu = math.fsum(s) / n
    med = quantile_inclusive(s, 0.5)
    q1 = quantile_inclusive(s, 0.25)
    q3 = quantile_inclusive(s, 0.75)
    sd = sample_stdev(s)
    cv = (sd / mu) if (sd is not None and mu != 0.0) else None
    mad = quantile_inclusive(sorted(abs(x - med) for x in s), 0.5)
    rel_mad = (mad / med) if med != 0.0 else None
    return {
        "count": n,
        "mean": mu,
        "median": med,
        "min": s[0],
        "max": s[-1],
        "sample_stdev": sd,
        "cv": cv,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "mad": mad,
        "relative_mad": rel_mad,
    }


def _average_ranks(vals: Sequence[float]) -> list[float]:
    n = len(vals)
    order = sorted(range(n), key=vals.__getitem__)
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def spearman_rho(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    """Compute Spearman rank correlation coefficient; None if n < 3 or constant."""
    xvals = _validate_finite_sequence(xs, "xs")
    yvals = _validate_finite_sequence(ys, "ys")
    if len(xvals) != len(yvals):
        raise ValueError(f"Length mismatch: {len(xvals)} != {len(yvals)}")
    if len(xvals) < 3:
        return None
    rx = _average_ranks(xvals)
    ry = _average_ranks(yvals)
    mx = math.fsum(rx) / len(rx)
    my = math.fsum(ry) / len(ry)
    dx = [a - mx for a in rx]
    dy = [b - my for b in ry]
    denom = math.sqrt(math.fsum(a * a for a in dx) * math.fsum(b * b for b in dy))
    if denom == 0.0:
        return None
    return math.fsum(a * b for a, b in zip(dx, dy)) / denom


def round_drift_spearman(round_indices: Sequence[int], round_medians: Sequence[float]) -> float | None:
    if len(round_indices) != len(round_medians) or len(round_indices) < 3:
        return None
    return spearman_rho([float(i) for i in round_indices], round_medians)


def _derive_seed(base_seed: int, salt: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{base_seed}:{salt}".encode("utf-8")).digest()[:8], "little")


def paired_round_analysis(
    numerator_by_round: dict[int, float],
    denominator_by_round: dict[int, float],
    *,
    seed: int = 2026122604,
    salt: str = "",
    n_boot: int = 5000,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Compare paired round-level summaries (``numerator / denominator``).

    Strictly refuses to fabricate confidence intervals when ``n_rounds < 3``:
    - ``n_rounds == 0``: raises ``ValueError`` (no shared rounds).
    - ``n_rounds == 1``: ``descriptive_only_single_round`` (no CI).
    - ``n_rounds == 2``: ``insufficient_replication_descriptive_only`` (no CI, no significance).
    - ``3 <= n_rounds <= 5``: ``exploratory_small_sample_round_bootstrap`` (percentile bootstrap
      explicitly labeled exploratory with under-coverage caveat).
    - ``n_rounds >= 6``: ``paired_round_bootstrap`` (percentile bootstrap on round log-ratios).
    """
    if not (0.0 < alpha < 0.5):
        raise ValueError(f"alpha must be in (0, 0.5), got {alpha}")
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100, got {n_boot}")

    shared_rounds = sorted(set(numerator_by_round).intersection(denominator_by_round))
    if not shared_rounds:
        raise ValueError("No overlapping round indices for paired comparison")
    if set(numerator_by_round) != set(denominator_by_round):
        raise ValueError(
            f"Unmatched round sets for paired comparison: "
            f"num={sorted(numerator_by_round)} den={sorted(denominator_by_round)}"
        )

    num_vals: list[float] = []
    den_vals: list[float] = []
    ratios: list[float] = []
    log_ratios: list[float] = []
    zero_den_rounds: list[int] = []
    zero_num_rounds: list[int] = []

    for r in shared_rounds:
        nv = float(numerator_by_round[r])
        dv = float(denominator_by_round[r])
        if isinstance(numerator_by_round[r], bool) or isinstance(denominator_by_round[r], bool):
            raise ValueError("Boolean value rejected in paired comparison")
        if not (math.isfinite(nv) and math.isfinite(dv)):
            raise ValueError(f"Non-finite round value at round {r}: num={nv}, den={dv}")
        num_vals.append(nv)
        den_vals.append(dv)
        if dv == 0.0:
            zero_den_rounds.append(r)
        elif nv <= 0.0 or dv < 0.0:
            zero_num_rounds.append(r)
        else:
            ratio = nv / dv
            ratios.append(ratio)
            log_ratios.append(math.log(ratio))

    n_rounds = len(shared_rounds)
    if zero_den_rounds or zero_num_rounds:
        return {
            "round_ids": shared_rounds,
            "round_count": n_rounds,
            "numerator_round_medians": num_vals,
            "denominator_round_medians": den_vals,
            "ratio_status": "undefined_non_positive_input",
            "zero_denominator_rounds": zero_den_rounds,
            "non_positive_numerator_or_negative_denominator_rounds": zero_num_rounds,
            "inference_status": "not_applicable_undefined_ratio",
            "exploratory_ci": None,
            "ci_note": "Ratios and log-ratios require strictly positive round medians.",
        }

    s_ratios = sorted(ratios)
    med_ratio = quantile_inclusive(s_ratios, 0.5)
    geom_ratio = math.exp(math.fsum(log_ratios) / len(log_ratios))
    num_faster = sum(1 for r in ratios if r < 1.0)
    den_faster = sum(1 for r in ratios if r > 1.0)
    ties = sum(1 for r in ratios if r == 1.0)

    if num_faster == n_rounds:
        direction = "numerator_consistently_lower"
    elif den_faster == n_rounds:
        direction = "denominator_consistently_lower"
    elif ties == n_rounds:
        direction = "all_rounds_equal"
    else:
        direction = "mixed_direction"

    # Bootstrap policy strictly gated on round count
    exploratory_ci: dict[str, Any] | None = None
    if n_rounds == 1:
        inf_status = "descriptive_only_single_round"
        ci_note = "Single round only; no dispersion or confidence interval can be estimated."
    elif n_rounds == 2:
        inf_status = "insufficient_replication_descriptive_only"
        ci_note = (
            "Only 2 paired rounds available; independent replication is insufficient. "
            "No bootstrap CI or significance claim is produced."
        )
    else:
        is_small = n_rounds <= 5
        inf_status = (
            "exploratory_small_sample_round_bootstrap"
            if is_small
            else "paired_round_bootstrap"
        )
        rng = common.SplitMix64(_derive_seed(seed, salt))
        boot_geom_ratios: list[float] = []
        for _ in range(n_boot):
            acc = 0.0
            for _ in range(n_rounds):
                idx = int(rng.next_u64() % n_rounds)
                acc += log_ratios[idx]
            boot_geom_ratios.append(math.exp(acc / n_rounds))
        boot_geom_ratios.sort()
        lo = quantile_inclusive(boot_geom_ratios, alpha / 2.0)
        hi = quantile_inclusive(boot_geom_ratios, 1.0 - alpha / 2.0)
        exploratory_ci = {
            "method": "paired_round_log_ratio_percentile_bootstrap",
            "estimand": "geometric_mean_round_ratio",
            "level": 1.0 - alpha,
            "n_boot": n_boot,
            "seed": seed,
            "salt": salt,
            "lower": lo,
            "upper": hi,
            "is_exploratory": is_small,
        }
        ci_note = (
            f"Exploratory percentile bootstrap over {n_rounds} paired rounds ONLY. "
            f"With n={n_rounds} clusters, percentile bootstrap CIs have substantial "
            f"under-coverage and discrete resampling artifacts (at most {n_rounds}^{n_rounds} "
            f"samples); do not use for definitive significance claims or rankings."
            if is_small
            else f"Paired round-level percentile bootstrap over {n_rounds} rounds."
        )

    return {
        "round_ids": shared_rounds,
        "round_count": n_rounds,
        "numerator_round_medians": num_vals,
        "denominator_round_medians": den_vals,
        "round_ratios": ratios,
        "round_log_ratios": log_ratios,
        "ratio_status": "ok",
        "median_ratio": med_ratio,
        "geometric_mean_ratio": geom_ratio,
        "ratio_min": s_ratios[0],
        "ratio_max": s_ratios[-1],
        "ratio_range": s_ratios[-1] - s_ratios[0],
        "numerator_lower_rounds": num_faster,
        "denominator_lower_rounds": den_faster,
        "tied_rounds": ties,
        "direction_consistency": direction,
        "inference_status": inf_status,
        "exploratory_ci": exploratory_ci,
        "ci_note": ci_note,
    }
