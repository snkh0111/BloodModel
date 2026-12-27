"""Statistical analysis and integrity auditing for sorting study JSONL outputs.

Computes per-cell descriptive stats (n, median, P25, P75, IQR, MAD, min, max)
and paired geometric-mean speedup ratios with fixed-seed paired bootstrap 95% CIs
(>= 10,000 resamples). All ratios satisfy > 1.0 == candidate/newer version faster:
  - version_speedup  = T_0.0.23 / T_0.0.24
  - strategy_speedup = T_s1 / T_candidate
  - s3_vs_s2         = T_s2 / T_s3
  - s3_vs_s4         = T_s4 / T_s3
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any

BOOTSTRAP_RESAMPLES = 10_000
BOOTSTRAP_SEED = 2026122755


def load_jsonl(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Load JSONL records deduplicated by sample_id (keeps first ok=True entry)."""
    by_id: dict[str, dict[str, Any]] = {}
    failed = 0
    if not path.exists():
        return [], 0
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            sid = str(rec.get("sample_id", ""))
            if not rec.get("ok"):
                failed += 1
                continue
            if sid and sid not in by_id:
                by_id[sid] = rec
    return list(by_id.values()), failed


def percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        raise ValueError("empty sample")
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return sorted_vals[f]
    return sorted_vals[f] * (c - k) + sorted_vals[c] * (k - f)


def summarize(vals: list[float]) -> dict[str, float | int]:
    sv = sorted(vals)
    med = statistics.median(sv)
    p25 = percentile(sv, 0.25)
    p75 = percentile(sv, 0.75)
    mad = statistics.median([abs(x - med) for x in sv])
    return {
        "n": len(sv),
        "median": med,
        "p25": p25,
        "p75": p75,
        "iqr": p75 - p25,
        "mad": mad,
        "min": sv[0],
        "max": sv[-1],
    }


def paired_ratio_bootstrap(
    num_by_round: dict[int, float],
    den_by_round: dict[int, float],
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Compute geometric mean of num/den across matched rounds with paired bootstrap 95% CI."""
    common = sorted(set(num_by_round) & set(den_by_round))
    if not common:
        return {"n_pairs": 0, "geomean_ratio": None, "ci_low": None, "ci_high": None, "abs_diff_med": None}
    diffs_abs = [num_by_round[r] - den_by_round[r] for r in common]
    valid_logs = []
    for r in common:
        a = num_by_round[r]
        b = den_by_round[r]
        if a > 0 and b > 0:
            valid_logs.append(math.log(a / b))
    if len(valid_logs) != len(common):
        return {
            "n_pairs": len(common),
            "geomean_ratio": None,
            "ci_low": None,
            "ci_high": None,
            "abs_diff_med": statistics.median(diffs_abs),
            "note": "zero_or_nonpositive_timing",
        }
    k = len(valid_logs)
    gm = math.exp(sum(valid_logs) / k)
    rng = random.Random(seed)
    boots = []
    for _ in range(resamples):
        acc = 0.0
        for _ in range(k):
            acc += valid_logs[rng.randrange(k)]
        boots.append(math.exp(acc / k))
    boots.sort()
    return {
        "n_pairs": k,
        "geomean_ratio": gm,
        "ci_low": percentile(boots, 0.025),
        "ci_high": percentile(boots, 0.975),
        "abs_diff_med": statistics.median(diffs_abs),
    }


def analyze_timing_file(path: Path, field: str = "sort_ns_per_iter") -> dict[str, Any]:
    recs, failed_count = load_jsonl(path)
    cells: dict[tuple[str, int, str, str], dict[int, float]] = {}
    branches: dict[tuple[str, int, str, str], set[int]] = {}
    adj_rates: dict[tuple[int, str], list[float]] = {}
    rank_fnvs: dict[tuple[int, str], set[str]] = {}

    for rec in recs:
        val = rec.get(field)
        if val is None:
            continue
        key = (rec["version"], int(rec["n"]), rec["dist"], rec["strategy"])
        cells.setdefault(key, {})[int(rec["round"])] = float(val)
        if rec.get("branch") is not None:
            branches.setdefault(key, set()).add(int(rec["branch"]))
        if rec.get("adj_rate") is not None:
            adj_rates.setdefault((int(rec["n"]), rec["dist"]), []).append(float(rec["adj_rate"]))
        if rec.get("rank_fnv") and rec["rank_fnv"] != "0000000000000000":
            rank_fnvs.setdefault((int(rec["n"]), rec["dist"]), set()).add(str(rec["rank_fnv"]))

    summary_rows = []
    for (ver, n, dist, strat), rmap in sorted(cells.items()):
        s = summarize(list(rmap.values()))
        s.update({
            "version": ver,
            "n_items": n,
            "dist": dist,
            "strategy": strat,
            "branches": sorted(branches.get((ver, n, dist, strat), set())),
        })
        summary_rows.append(s)

    # Ratios
    version_ratios = []
    strategy_ratios = []
    sizes_dists = sorted({(k[1], k[2]) for k in cells})
    versions = sorted({k[0] for k in cells})
    strategies = sorted({k[3] for k in cells})

    for n, dist in sizes_dists:
        if "0.0.23" in versions and "0.0.24" in versions:
            for strat in strategies:
                a = cells.get(("0.0.23", n, dist, strat), {})
                b = cells.get(("0.0.24", n, dist, strat), {})
                if a and b:
                    pr = paired_ratio_bootstrap(a, b, seed=BOOTSTRAP_SEED + 11)
                    pr.update({"n_items": n, "dist": dist, "strategy": strat, "ratio_name": "version_speedup_23_over_24"})
                    version_ratios.append(pr)

        for ver in versions:
            s1 = cells.get((ver, n, dist, "s1"), {})
            s2 = cells.get((ver, n, dist, "s2"), {})
            s3 = cells.get((ver, n, dist, "s3"), {})
            s4 = cells.get((ver, n, dist, "s4"), {})
            for name, num, den in [
                ("s1_over_s2", s1, s2),
                ("s1_over_s3", s1, s3),
                ("s1_over_s4", s1, s4),
                ("s2_over_s3", s2, s3),
                ("s4_over_s3", s4, s3),
            ]:
                if num and den:
                    pr = paired_ratio_bootstrap(num, den, seed=BOOTSTRAP_SEED + 29)
                    pr.update({"version": ver, "n_items": n, "dist": dist, "ratio_name": name})
                    strategy_ratios.append(pr)

    rank_consistency = {
        f"{n}|{dist}": {"unique_rank_fnvs": sorted(v), "consistent": len(v) == 1}
        for (n, dist), v in sorted(rank_fnvs.items())
    }
    adj_summary = {
        f"{n}|{dist}": {
            "min": min(vs),
            "median": statistics.median(vs),
            "max": max(vs),
        }
        for (n, dist), vs in sorted(adj_rates.items())
    }

    return {
        "valid_records": len(recs),
        "failed_records": failed_count,
        "field": field,
        "summary": summary_rows,
        "version_ratios": version_ratios,
        "strategy_ratios": strategy_ratios,
        "adj_rates": adj_summary,
        "rank_consistency": rank_consistency,
    }


def analyze_memory_file(path: Path) -> dict[str, Any]:
    recs, failed_count = load_jsonl(path)
    rss_cells: dict[tuple[str, int, str, str], list[float]] = {}
    pf_cells: dict[tuple[str, int, str, str], list[float]] = {}
    for rec in recs:
        key = (rec["version"], int(rec["n"]), rec["dist"], rec["strategy"])
        if rec.get("peak_rss_bytes") is not None:
            rss_cells.setdefault(key, []).append(float(rec["peak_rss_bytes"]))
        if rec.get("peak_commit_bytes") is not None:
            pf_cells.setdefault(key, []).append(float(rec["peak_commit_bytes"]))

    rows = []
    for key in sorted(rss_cells):
        ver, n, dist, strat = key
        sr = summarize(rss_cells[key])
        sp = summarize(pf_cells[key]) if key in pf_cells else None
        base_rss = rss_cells.get((ver, n, dist, "baseline"))
        base_pf = pf_cells.get((ver, n, dist, "baseline"))
        delta_rss = (sr["median"] - statistics.median(base_rss)) if (base_rss and strat != "baseline") else 0.0
        delta_pf = (sp["median"] - statistics.median(base_pf)) if (sp and base_pf and strat != "baseline") else 0.0
        rows.append({
            "version": ver,
            "n_items": n,
            "dist": dist,
            "strategy": strat,
            "rss_bytes": sr,
            "commit_bytes": sp,
            "desc_delta_rss_mib": delta_rss / (1024 * 1024),
            "desc_delta_rss_bytes_per_elem": delta_rss / n,
            "desc_delta_commit_mib": delta_pf / (1024 * 1024),
        })
    return {"valid_records": len(recs), "failed_records": failed_count, "summary": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze controlled sorting study outputs.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    out_path = args.out or (args.data_dir / "analysis.json")
    result: dict[str, Any] = {
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
    }
    t1_path = args.data_dir / "t1_samples.jsonl"
    if t1_path.exists():
        result["t1"] = analyze_timing_file(t1_path, "sort_ns_per_iter")
    t2_path = args.data_dir / "t2_samples.jsonl"
    if t2_path.exists():
        result["t2_sort"] = analyze_timing_file(t2_path, "sort_ns_per_iter")
        result["t2_rank_write"] = analyze_timing_file(t2_path, "rank_ns_per_iter")
        result["t2_total_rank"] = analyze_timing_file(t2_path, "total_rank_ns_per_iter")
    m1_path = args.data_dir / "m1_samples.jsonl"
    if m1_path.exists():
        result["m1"] = analyze_memory_file(m1_path)

    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"ANALYSIS_WRITTEN: {out_path}")
    for k in ("t1", "t2_total_rank", "m1"):
        if k in result:
            print(f"  {k}: valid={result[k]['valid_records']} failed={result[k]['failed_records']}")


if __name__ == "__main__":
    main()
