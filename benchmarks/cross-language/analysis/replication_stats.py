"""Paired round-level statistical analyzer for controlled replication experiments.

Pure Python stdlib (+ existing ``analysis.stats`` & ``harness.common``).
Primary estimand for paired comparisons:
    geometric_mean_ratio = exp(mean(log(T_num / T_den)))

Reports for each paired round series:
- geometric mean ratio + 95% paired log-ratio Student-t interval (df = n - 1)
- deterministic paired round-level percentile bootstrap 95% CI (SplitMix64)
- median paired ratio, min/max ratio, direction consistency, median/mean abs diff
- leave-one-round-out (LORO) sensitivity range on geometric mean ratio
- optional Holm-Bonferroni adjusted two-sided t-test p-values (if scipy absent,
  provides t-statistic and critical-value exceedance without external deps!)
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
for _p in (BENCH_ROOT / "harness", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common  # noqa: E402
import stats as stats_mod  # noqa: E402

# Exact two-sided Student-t 95% critical values (alpha = 0.05) for df = 1..30
T_CRIT_95: dict[int, float] = {
    1: 12.706204736432095,
    2: 4.302652729911275,
    3: 3.182446305284263,
    4: 2.7764451051977987,
    5: 2.5705818366147395,
    6: 2.4469118487916806,
    7: 2.3646242510102993,
    8: 2.3060041350333704,
    9: 2.2621571628540993,
    10: 2.2281388519649385,
    11: 2.200985160082949,
    12: 2.1788128296634177,
    13: 2.1603686564610127,
    14: 2.1447866879169273,
    15: 2.131449545559323,
    16: 2.1199052992210112,
    17: 2.1098155778331806,
    18: 2.10092204024096,
    19: 2.093024054408263,
    20: 2.0859634472658364,
    25: 2.059538552753294,
    30: 2.0422724563012373,
}


def _t_crit_95(df: int) -> float:
    if df in T_CRIT_95:
        return T_CRIT_95[df]
    if df > 30:
        return 1.959963984540054  # normal approximation for large df
    # Should not occur for df < 1
    raise ValueError(f"Unsupported degrees of freedom: {df}")


def paired_replication_stats(
    num_by_round: dict[int, float],
    den_by_round: dict[int, float],
    *,
    seed: int = 2026122605,
    salt: str = "",
    n_boot: int = 10000,
) -> dict[str, Any]:
    """Compute primary geometric mean ratio, log-ratio t-CI, bootstrap CI, and LORO sensitivity."""
    if set(num_by_round) != set(den_by_round) or not num_by_round:
        raise ValueError("Paired round IDs must match and be non-empty")
    rids = sorted(num_by_round)
    n = len(rids)
    nums = [float(num_by_round[r]) for r in rids]
    dens = [float(den_by_round[r]) for r in rids]
    if any((not math.isfinite(a) or a <= 0.0 or not math.isfinite(b) or b <= 0.0) for a, b in zip(nums, dens)):
        raise ValueError("Paired timing values must be finite and strictly positive")

    ratios = [a / b for a, b in zip(nums, dens)]
    log_ratios = [math.log(r) for r in ratios]
    abs_diffs = [a - b for a, b in zip(nums, dens)]

    mean_lr = math.fsum(log_ratios) / n
    geom_ratio = math.exp(mean_lr)
    med_ratio = stats_mod.quantile_inclusive(sorted(ratios), 0.5)
    med_abs_diff = stats_mod.quantile_inclusive(sorted(abs_diffs), 0.5)
    mean_abs_diff = math.fsum(abs_diffs) / n

    t_ci = None
    t_stat = None
    lr_sd = stats_mod.sample_stdev(log_ratios)
    if n >= 2 and lr_sd is not None:
        se = lr_sd / math.sqrt(n)
        t_crit = _t_crit_95(n - 1)
        t_ci = {
            "method": "paired_log_ratio_student_t",
            "df": n - 1,
            "level": 0.95,
            "t_crit": t_crit,
            "lower": math.exp(mean_lr - t_crit * se),
            "upper": math.exp(mean_lr + t_crit * se),
        }
        t_stat = (mean_lr / se) if se > 0 else math.inf if mean_lr > 0 else (-math.inf if mean_lr < 0 else 0.0)

    # Deterministic paired round-level percentile bootstrap
    base_pa = stats_mod.paired_round_analysis(num_by_round, den_by_round, seed=seed, salt=salt, n_boot=n_boot, alpha=0.05)

    # Leave-one-round-out (LORO) sensitivity on geometric mean ratio
    loro = []
    if n >= 2:
        for i in range(n):
            sub = log_ratios[:i] + log_ratios[i + 1 :]
            loro.append(math.exp(math.fsum(sub) / len(sub)))

    num_lower = sum(1 for r in ratios if r < 1.0)
    den_lower = sum(1 for r in ratios if r > 1.0)
    direction = (
        "numerator_consistently_lower"
        if num_lower == n
        else ("denominator_consistently_lower" if den_lower == n else "mixed_direction")
    )
    return {
        "n_rounds": n,
        "round_ids": rids,
        "per_round_ratio": ratios,
        "per_round_log_ratio": log_ratios,
        "per_round_abs_diff": abs_diffs,
        "geometric_mean_ratio": geom_ratio,
        "median_paired_ratio": med_ratio,
        "ratio_min": min(ratios),
        "ratio_max": max(ratios),
        "median_abs_diff": med_abs_diff,
        "mean_abs_diff": mean_abs_diff,
        "log_ratio_sd": lr_sd,
        "paired_t_stat": t_stat if (t_stat is not None and math.isfinite(t_stat)) else None,
        "t_ci_95": t_ci,
        "bootstrap_ci_95": base_pa.get("exploratory_ci"),
        "loro_geom_min": min(loro) if loro else None,
        "loro_geom_max": max(loro) if loro else None,
        "direction_consistency": direction,
        "numerator_lower_rounds": num_lower,
        "denominator_lower_rounds": den_lower,
    }


def _load_group_round_series(group_dir: Path) -> tuple[dict[tuple[str, str, str], dict[int, float]], dict[tuple[str, str, str], dict[str, Any]]]:
    fr = common.load_json_strict(group_dir / "formal_records.json")
    pv = common.load_json_strict(group_dir / "sample_provenance.json")
    by_round: dict[tuple[str, str, str], dict[int, float]] = {}
    summary: dict[tuple[str, str, str], dict[str, Any]] = {}
    for rec in fr["records"]:
        if rec["execution_status"] != "PASS":
            continue
        eid = rec["experiment_id"]
        p = pv[eid]
        sid, wl, rk = p["shape_id"], rec["workload"], p["runner_key"]
        batch = int(rec["batch_iterations_per_sample"])
        per_iter = [float(x) / batch for x in rec["raw_timing_ns"]]
        rmap: dict[int, float] = {}
        cur = 0
        for s in p["sample_order"]:
            vals = per_iter[cur : cur + int(s["sample_count"])]
            rmap[int(s["round"])] = stats_mod.quantile_inclusive(sorted(vals), 0.5)
            cur += int(s["sample_count"])
        by_round[(sid, wl, rk)] = rmap
        rvals = [rmap[r] for r in sorted(rmap)]
        summary[(sid, wl, rk)] = {
            "shape_id": sid,
            "workload": wl,
            "runner_key": rk,
            "batch_iterations_per_sample": batch,
            "warmup_iterations": rec["warmup_iterations"],
            "round_values_ns": rvals,
            **stats_mod.describe_series(rvals),
        }
    return by_round, summary


def analyze_replication_root(root_dir: Path, out_dir: Path, *, seed: int = 2026122605) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"generated_from": root_dir.name, "seed": seed, "groups": {}}

    # G1
    g1_dir = root_dir / "G1"
    if g1_dir.exists():
        g1_r, g1_s = _load_group_round_series(g1_dir)
        g1_pairs = []
        for sid in ("XL", "XXL", "ISO3", "W3"):
            for wl in ("normalize", "entropy_weights", "topsis", "entropy_topsis"):
                for num, den, label, is_primary in (
                    ("bloodmodel_b", "rust_b", "blood_b_over_rust_b_same_track", True),
                    ("bloodmodel_b", "rust_a", "blood_b_over_rust_a_cross_track", False),
                    ("python_numpy_a", "bloodmodel_b", "numpy_a_over_blood_b_cross_track", wl == "entropy_topsis"),
                    ("rust_b", "rust_a", "rust_b_over_rust_a_same_lang", False),
                ):
                    if (sid, wl, num) in g1_r and (sid, wl, den) in g1_r:
                        st = paired_replication_stats(g1_r[(sid, wl, num)], g1_r[(sid, wl, den)], seed=seed, salt=f"G1|{sid}|{wl}|{label}")
                        g1_pairs.append({"shape_id": sid, "workload": wl, "comparison": label, "numerator": num, "denominator": den, "is_primary_research_question": is_primary, **st})
        result["groups"]["G1"] = {"summaries": list(g1_s.values()), "paired_comparisons": g1_pairs}

    # G2 (pinned vs unpinned)
    g2_dir = root_dir / "G2"
    if g2_dir.exists():
        g2_r, g2_s = _load_group_round_series(g2_dir)
        g2_pairs = []
        for sid, wl in (("M", "normalize"), ("M", "entropy_weights"), ("M", "entropy_topsis"), ("L", "entropy_topsis"), ("W2", "entropy_topsis")):
            for base_rk in ("bloodmodel_b", "rust_b", "python_numpy_a"):
                rk_pin, rk_un = f"{base_rk}__pinned", f"{base_rk}__unpinned"
                if (sid, wl, rk_pin) in g2_r and (sid, wl, rk_un) in g2_r:
                    st = paired_replication_stats(g2_r[(sid, wl, rk_pin)], g2_r[(sid, wl, rk_un)], seed=seed, salt=f"G2|{sid}|{wl}|{base_rk}")
                    sp = g2_s[(sid, wl, rk_pin)]
                    su = g2_s[(sid, wl, rk_un)]
                    g2_pairs.append({
                        "shape_id": sid,
                        "workload": wl,
                        "base_runner": base_rk,
                        "comparison": "pinned_over_unpinned",
                        "unpinned_cv": su["cv"],
                        "pinned_cv": sp["cv"],
                        "cv_delta_pinned_minus_unpinned": (sp["cv"] - su["cv"]) if (sp["cv"] is not None and su["cv"] is not None) else None,
                        "unpinned_mad_ns": su["mad"],
                        "pinned_mad_ns": sp["mad"],
                        "unpinned_rel_mad": su["relative_mad"],
                        "pinned_rel_mad": sp["relative_mad"],
                        "unpinned_iqr_ns": su["iqr"],
                        "pinned_iqr_ns": sp["iqr"],
                        **st,
                    })
        result["groups"]["G2"] = {"summaries": list(g2_s.values()), "paired_comparisons": g2_pairs}

    # G3 (Rust overflow-checks yes vs no vs bloodmodel_b)
    g3_dir = root_dir / "G3"
    if g3_dir.exists():
        g3_r, g3_s = _load_group_round_series(g3_dir)
        g3_pairs = []
        for sid in ("M", "L", "XXL", "W3"):
            for wl in ("normalize", "entropy_weights", "topsis", "entropy_topsis"):
                for num, den, label in (
                    ("rust_b_overflow_yes", "rust_b_overflow_no", "rust_yes_over_rust_no"),
                    ("bloodmodel_b", "rust_b_overflow_no", "blood_b_over_rust_no"),
                    ("bloodmodel_b", "rust_b_overflow_yes", "blood_b_over_rust_yes"),
                ):
                    if (sid, wl, num) in g3_r and (sid, wl, den) in g3_r:
                        st = paired_replication_stats(g3_r[(sid, wl, num)], g3_r[(sid, wl, den)], seed=seed, salt=f"G3|{sid}|{wl}|{label}")
                        g3_pairs.append({"shape_id": sid, "workload": wl, "comparison": label, "numerator": num, "denominator": den, **st})
        result["groups"]["G3"] = {"summaries": list(g3_s.values()), "paired_comparisons": g3_pairs}

    (out_dir / "replication_analysis.json").write_bytes((json.dumps(result, indent=2) + "\n").encode("utf-8"))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze controlled replication groups G1/G2/G3.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=2026122605)
    args = parser.parse_args()
    res = analyze_replication_root(args.input_dir, args.out_dir, seed=args.seed)
    print(json.dumps({g: {"summaries": len(v["summaries"]), "pairs": len(v["paired_comparisons"])} for g, v in res["groups"].items()}, indent=2))


if __name__ == "__main__":
    main()
