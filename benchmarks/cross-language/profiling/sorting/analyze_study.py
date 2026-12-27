"""Statistical analysis and integrity auditing for sorting study JSONL outputs.

Computes per-cell descriptive stats (n, median, P25, P75, IQR, MAD, min, max),
paired geometric-mean speedup ratios with fixed-seed paired bootstrap 95% CIs
(>= 10,000 resamples), and explicit ratio-of-medians for comparison.
All ratios satisfy > 1.0 == candidate/newer version faster:
  - version_speedup  = T_0.0.23 / T_0.0.24
  - strategy_speedup = T_s1 / T_candidate
  - s3_vs_s2         = T_s2 / T_s3
  - s3_vs_s4         = T_s4 / T_s3

Strict mode (default) refuses to silently analyze JSONL files containing failed,
duplicate, malformed, incomplete, or mismatched-configuration records.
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
DIST_TARGET_PERTURBATION = {
    "uniform_random": "uniform [0, 1)",
    "descending": "0% (strictly decreasing)",
    "ascending": "100% (strictly increasing)",
    "near_descending_1pct": "1% random pairwise swaps",
    "near_descending_5pct": "5% random pairwise swaps",
    "near_descending_10pct": "10% random pairwise swaps",
    "ties_heavy": "16 discrete levels",
    "all_equal": "0% (all equal)",
}


def format_adj_rate(adj_violations: int, n_items: int) -> str:
    """Format adjacent violation count and rate without rounding tiny nonzero values to 0.00%."""
    if n_items <= 1:
        return "0 / 0 (0.000000%)"
    rate = adj_violations / (n_items - 1)
    if adj_violations == 0:
        return f"0 / {n_items - 1} (0.000000%)"
    if rate < 0.0001:
        return f"{adj_violations} / {n_items - 1} ({rate * 100:.6f}%, {rate:.2e})"
    return f"{adj_violations} / {n_items - 1} ({rate * 100:.4f}%)"


def classify_order_category(dist: str, adj_violations: int, n_items: int) -> str:
    """Classify distribution order distinctly (never conflating tiny nonzero V with descending)."""
    if n_items <= 1 or adj_violations == 0:
        return "monotone_nonincreasing"
    rate = adj_violations / (n_items - 1)
    if "desc_blocks" in dist:
        return "block_descending"
    if dist == "ascending" or rate >= 0.99:
        return "ascending"
    if rate < 0.05:
        return "near_descending_sub5pct"
    if rate < 0.25:
        return "near_descending_moderate"
    return "unordered_or_tied"


def audit_jsonl_records(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Audit JSONL integrity without silently dropping duplicates, failures, or mismatches."""
    by_id: dict[str, dict[str, Any]] = {}
    dup_ok_ids: list[str] = []
    failed_records = 0
    bad_json_lines = 0
    total_lines = 0
    source_shas: set[str] = set()
    binary_shas_by_ver: dict[str, set[str]] = {}
    input_shas_by_dist: dict[str, set[str]] = {}
    config_shas: set[str] = set()

    if not path.exists():
        return [], {
            "exists": False,
            "status": "MISSING",
            "total_lines": 0,
            "valid_unique_records": 0,
            "duplicate_ok_ids": [],
            "failed_records": 0,
            "bad_json_lines": 0,
            "issues": ["file_missing"],
        }

    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            total_lines += 1
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                bad_json_lines += 1
                continue
            sid = str(rec.get("sample_id", ""))
            if not rec.get("ok"):
                failed_records += 1
                continue
            if sid and sid in by_id:
                dup_ok_ids.append(sid)
                continue
            if sid:
                by_id[sid] = rec
            if rec.get("source_sha256"):
                source_shas.add(str(rec["source_sha256"]))
            if rec.get("binary_sha256") and rec.get("version"):
                binary_shas_by_ver.setdefault(str(rec["version"]), set()).add(str(rec["binary_sha256"]))
            if rec.get("input_sha256") and rec.get("dist"):
                input_shas_by_dist.setdefault(str(rec["dist"]), set()).add(str(rec["input_sha256"]))
            if rec.get("config_sha256"):
                config_shas.add(str(rec["config_sha256"]))

    issues: list[str] = []
    if bad_json_lines:
        issues.append(f"bad_json_lines={bad_json_lines}")
    if failed_records:
        issues.append(f"failed_records={failed_records}")
    if dup_ok_ids:
        issues.append(f"duplicate_ok_ids={len(dup_ok_ids)}")
    if len(source_shas) > 1:
        issues.append(f"mixed_source_sha256={len(source_shas)}")
    mixed_bins = {v: sorted(s) for v, s in binary_shas_by_ver.items() if len(s) > 1}
    if mixed_bins:
        issues.append(f"mixed_binary_sha256={list(mixed_bins.keys())}")
    mixed_inps = {d: sorted(s) for d, s in input_shas_by_dist.items() if len(s) > 1}
    if mixed_inps:
        issues.append(f"mixed_input_sha256={list(mixed_inps.keys())}")

    # Check completeness of rounds within each cell and pairing across strategies/versions
    recs = list(by_id.values())
    rounds_by_cell: dict[tuple[str, int, str, str], set[int]] = {}
    for rec in recs:
        key = (str(rec["version"]), int(rec["n"]), str(rec["dist"]), str(rec["strategy"]))
        rounds_by_cell.setdefault(key, set()).add(int(rec["round"]))

    missing_rounds: list[str] = []
    unmatched_pairs: list[str] = []
    if rounds_by_cell:
        expected_rounds = max(len(rs) for rs in rounds_by_cell.values())
        expected_set = set(range(expected_rounds))
        for key, rs in sorted(rounds_by_cell.items()):
            diff = sorted(expected_set - rs)
            if diff:
                missing_rounds.append(f"{key[0]}|{key[1]}|{key[2]}|{key[3]}:missing={diff}")
        groups: dict[tuple[int, str], dict[tuple[str, str], set[int]]] = {}
        for (ver, n, dist, strat), rs in rounds_by_cell.items():
            groups.setdefault((n, dist), {})[(ver, strat)] = rs
        for (n, dist), gmap in sorted(groups.items()):
            sets = list(gmap.values())
            if sets and any(s != sets[0] for s in sets[1:]):
                unmatched_pairs.append(f"{n}|{dist}")

    if missing_rounds:
        issues.append(f"missing_rounds={len(missing_rounds)}")
    if unmatched_pairs:
        issues.append(f"unmatched_pairs={len(unmatched_pairs)}")

    audit = {
        "exists": True,
        "status": "PASS" if not issues else "FAIL",
        "total_lines": total_lines,
        "valid_unique_records": len(recs),
        "duplicate_ok_ids": dup_ok_ids,
        "failed_records": failed_records,
        "bad_json_lines": bad_json_lines,
        "unique_source_sha256": sorted(source_shas),
        "unique_config_sha256": sorted(config_shas),
        "mixed_binary_sha256": mixed_bins,
        "mixed_input_sha256": mixed_inps,
        "missing_rounds": missing_rounds,
        "unmatched_pairs": unmatched_pairs,
        "issues": issues,
    }
    return recs, audit


def load_jsonl(path: Path) -> tuple[list[dict[str, Any]], int]:
    """Load JSONL records deduplicated by sample_id (keeps first ok=True entry)."""
    recs, audit = audit_jsonl_records(path)
    return recs, int(audit["failed_records"])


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
        return {
            "n_pairs": 0,
            "geomean_ratio": None,
            "ratio_of_medians": None,
            "ci_low": None,
            "ci_high": None,
            "abs_diff_med": None,
        }
    num_vals = [num_by_round[r] for r in common]
    den_vals = [den_by_round[r] for r in common]
    num_med = statistics.median(num_vals)
    den_med = statistics.median(den_vals)
    ratio_of_med = (num_med / den_med) if den_med > 0 else None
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
            "ratio_of_medians": ratio_of_med,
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
        "ratio_of_medians": ratio_of_med,
        "ci_low": percentile(boots, 0.025),
        "ci_high": percentile(boots, 0.975),
        "abs_diff_med": statistics.median(diffs_abs),
    }


def analyze_timing_file(
    path: Path,
    field: str = "sort_ns_per_iter",
    *,
    strict: bool = True,
    scope: str = "sort_only",
) -> dict[str, Any]:
    recs, integrity = audit_jsonl_records(path)
    if strict and integrity["status"] != "PASS":
        raise ValueError(f"Integrity check failed for {path.name}: {integrity['issues']}")

    cells: dict[tuple[str, int, str, str], dict[int, float]] = {}
    branches: dict[tuple[str, int, str, str], set[int]] = {}
    adj_rates: dict[tuple[int, str], list[float]] = {}
    adj_counts: dict[tuple[int, str], list[int]] = {}
    rank_fnvs: dict[tuple[int, str], set[str]] = {}
    s4_branches_by_input: dict[tuple[int, str], set[int]] = {}

    for rec in recs:
        val = rec.get(field)
        if val is None:
            continue
        key = (rec["version"], int(rec["n"]), rec["dist"], rec["strategy"])
        cells.setdefault(key, {})[int(rec["round"])] = float(val)
        if rec.get("branch") is not None:
            branches.setdefault(key, set()).add(int(rec["branch"]))
            if rec["strategy"] == "s4":
                s4_branches_by_input.setdefault((int(rec["n"]), rec["dist"]), set()).add(int(rec["branch"]))
        if rec.get("adj_rate") is not None:
            adj_rates.setdefault((int(rec["n"]), rec["dist"]), []).append(float(rec["adj_rate"]))
        if rec.get("adj_violations") is not None:
            adj_counts.setdefault((int(rec["n"]), rec["dist"]), []).append(int(rec["adj_violations"]))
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
    adj_summary = {}
    for (n, dist), vs in sorted(adj_rates.items()):
        cnts = adj_counts.get((n, dist), [])
        med_cnt = int(round(statistics.median(cnts))) if cnts else 0
        adj_summary[f"{n}|{dist}"] = {
            "target_perturbation": DIST_TARGET_PERTURBATION.get(dist, "real_topsis_scores"),
            "order_category": classify_order_category(dist, med_cnt, n),
            "adj_violations_min": min(cnts) if cnts else None,
            "adj_violations_median": med_cnt if cnts else None,
            "adj_violations_max": max(cnts) if cnts else None,
            "min": min(vs),
            "median": statistics.median(vs),
            "max": max(vs),
            "display": format_adj_rate(med_cnt, n) if cnts else f"{statistics.median(vs) * 100:.6f}%",
            "s4_branches": sorted(s4_branches_by_input.get((n, dist), set())),
        }

    return {
        "scope": scope,
        "integrity_status": integrity["status"],
        "integrity": integrity,
        "valid_records": len(recs),
        "failed_records": integrity["failed_records"],
        "field": field,
        "summary": summary_rows,
        "version_ratios": version_ratios,
        "strategy_ratios": strategy_ratios,
        "adj_rates": adj_summary,
        "rank_consistency": rank_consistency,
    }


def analyze_memory_file(path: Path, *, strict: bool = True) -> dict[str, Any]:
    recs, integrity = audit_jsonl_records(path)
    if strict and integrity["status"] != "PASS":
        raise ValueError(f"Integrity check failed for {path.name}: {integrity['issues']}")

    rss_cells: dict[tuple[str, int, str, str], list[float]] = {}
    pf_cells: dict[tuple[str, int, str, str], list[float]] = {}
    mem_checks: set[str] = set()
    for rec in recs:
        key = (rec["version"], int(rec["n"]), rec["dist"], rec["strategy"])
        if rec.get("peak_rss_bytes") is not None:
            rss_cells.setdefault(key, []).append(float(rec["peak_rss_bytes"]))
        if rec.get("peak_commit_bytes") is not None:
            pf_cells.setdefault(key, []).append(float(rec["peak_commit_bytes"]))
        if rec.get("mem_check"):
            mem_checks.add(str(rec["mem_check"]))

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
    return {
        "integrity_status": integrity["status"],
        "integrity": integrity,
        "mem_checks": sorted(mem_checks),
        "limitations": (
            "Cross-process PeakWorkingSetSize / PeakPagefileUsage deltas are descriptive "
            "measurements including OS loader, runtime, allocator arenas, and page-granularity "
            "rounding; they are not exact algorithmic auxiliary space complexity bounds."
        ),
        "valid_records": len(recs),
        "failed_records": integrity["failed_records"],
        "summary": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze controlled sorting study outputs.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--allow-incomplete", action="store_true", help="Analyze despite integrity issues (marks status PARTIAL/FAIL)")
    args = parser.parse_args()

    strict = not args.allow_incomplete
    out_path = args.out or (args.data_dir / "analysis.json")
    result: dict[str, Any] = {
        "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "strict_mode": strict,
    }
    t1_path = args.data_dir / "t1_samples.jsonl"
    if t1_path.exists():
        result["t1"] = analyze_timing_file(t1_path, "sort_ns_per_iter", strict=strict, scope="synthetic_sort_only")
    t2_path = args.data_dir / "t2_samples.jsonl"
    if t2_path.exists():
        t2_scope = "ranking_phase_only (sort + competition_ranks); not end-to-end TOPSIS"
        result["t2_sort"] = analyze_timing_file(t2_path, "sort_ns_per_iter", strict=strict, scope=t2_scope)
        result["t2_rank_write"] = analyze_timing_file(t2_path, "rank_ns_per_iter", strict=strict, scope=t2_scope)
        result["t2_total_rank"] = analyze_timing_file(t2_path, "total_rank_ns_per_iter", strict=strict, scope=t2_scope)
    m1_path = args.data_dir / "m1_samples.jsonl"
    if m1_path.exists():
        result["m1"] = analyze_memory_file(m1_path, strict=strict)

    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"ANALYSIS_WRITTEN: {out_path}")
    for k in ("t1", "t2_total_rank", "m1"):
        if k in result:
            print(f"  {k}: status={result[k]['integrity_status']} valid={result[k]['valid_records']} failed={result[k]['failed_records']}")


if __name__ == "__main__":
    main()
