"""Strict-whitelist exporter for public sorting performance summary datasets.

Reads repaired sorting-study analysis JSON outputs (never copies raw JSONL files
or private manifests) and emits desensitized aggregate CSV/JSON files under
``docs/research/sorting-data/`` with zero local paths, hostnames, usernames,
timestamps, or internal tracking tags.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT_DIR = REPO_ROOT / "docs" / "research" / "sorting-data"

MIB = 1024.0 * 1024.0
NS_PER_MS = 1_000_000.0

RATIO_DESCRIPTIONS = {
    "s1_over_s2": "T(S1 sort_by) / T(S2 sort_unstable_by); >1 means S2 is faster",
    "s1_over_s3": "T(S1 sort_by) / T(S3 sort_by_key); >1 means S3 is faster",
    "s1_over_s4": "T(S1 sort_by) / T(S4 adaptive_5pct); >1 means S4 is faster",
    "s2_over_s3": "T(S2 sort_unstable_by) / T(S3 sort_by_key); >1 means S3 is faster",
    "s4_over_s3": "T(S4 adaptive_5pct) / T(S3 sort_by_key); >1 means S3 is faster",
    "version_speedup_23_over_24": "T(Blood 0.0.23) / T(Blood 0.0.24); >1 means 0.0.24 is faster",
}


def _fmt(val: float | None, digits: int = 6) -> str:
    if val is None:
        return ""
    return f"{val:.{digits}f}"


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fieldnames})


def export_all(
    analysis_path: Path,
    out_dir: Path,
    *,
    memory_analysis_path: Path | None = None,
) -> dict[str, int]:
    data = json.loads(analysis_path.read_text(encoding="utf-8"))
    if memory_analysis_path is not None:
        mdata = json.loads(memory_analysis_path.read_text(encoding="utf-8"))
        if "m1" in mdata:
            data["m1"] = mdata["m1"]

    for req_key in ("t1", "t2_total_rank", "t2_sort", "t2_rank_write", "m1"):
        if req_key not in data:
            raise ValueError(f"Missing required section {req_key!r} in input analysis JSON")
    if data["m1"].get("integrity_status") != "PASS":
        raise ValueError(f"Memory analysis integrity is not PASS: {data['m1'].get('integrity_status')}")
    if "symmetric_o1_bounds_xor" not in data["m1"].get("mem_checks", []):
        raise ValueError("Refusing to export memory summary without symmetric_o1_bounds_xor check")

    out_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}

    # 1. t1_summary.csv — synthetic indirect u64 index sort over f64 scores
    t1_adj = data["t1"].get("adj_rates", {})
    t1_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["t1"]["summary"],
        key=lambda x: (x["version"], int(x["n_items"]), x["dist"], x["strategy"]),
    ):
        adj_info = t1_adj.get(f"{int(r['n_items'])}|{r['dist']}", {})
        s4_br = adj_info.get("s4_branches", [])
        t1_rows.append({
            "workload": "synthetic_indirect_sort",
            "compiler_version": str(r["version"]),
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "strategy": str(r["strategy"]),
            "sample_count": int(r["n"]),
            "actual_adj_violations_median": adj_info.get("adj_violations_median", ""),
            "actual_adj_rate_median": _fmt(adj_info.get("median"), 8),
            "order_category": adj_info.get("order_category", ""),
            "s4_branch": int(s4_br[0]) if len(s4_br) == 1 else "",
            "time_median_ms": _fmt(r["median"] / NS_PER_MS, 4),
            "time_p25_ms": _fmt(r["p25"] / NS_PER_MS, 4),
            "time_p75_ms": _fmt(r["p75"] / NS_PER_MS, 4),
            "time_iqr_ms": _fmt(r["iqr"] / NS_PER_MS, 4),
            "time_min_ms": _fmt(r["min"] / NS_PER_MS, 4),
            "time_max_ms": _fmt(r["max"] / NS_PER_MS, 4),
            "units": "ms",
        })
    t1_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy", "sample_count",
        "actual_adj_violations_median", "actual_adj_rate_median", "order_category", "s4_branch",
        "time_median_ms", "time_p25_ms", "time_p75_ms", "time_iqr_ms",
        "time_min_ms", "time_max_ms", "units",
    ]
    _write_csv(out_dir / "t1_summary.csv", t1_fields, t1_rows)
    counts["t1_summary.csv"] = len(t1_rows)

    # 2. t1_strategy_ratios.csv
    t1r_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["t1"]["strategy_ratios"],
        key=lambda x: (x["version"], int(x["n_items"]), x["dist"], x["ratio_name"]),
    ):
        rn = str(r["ratio_name"])
        t1r_rows.append({
            "workload": "synthetic_indirect_sort",
            "compiler_version": str(r["version"]),
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "ratio_name": rn,
            "ratio_direction": RATIO_DESCRIPTIONS.get(rn, rn),
            "paired_rounds": int(r["n_pairs"]),
            "paired_geomean_ratio": _fmt(r["geomean_ratio"], 6),
            "ratio_of_medians": _fmt(r["ratio_of_medians"], 6),
            "ci95_low": _fmt(r["ci_low"], 6),
            "ci95_high": _fmt(r["ci_high"], 6),
            "abs_diff_median_ms": _fmt(r["abs_diff_med"] / NS_PER_MS, 4) if r["abs_diff_med"] is not None else "",
            "units": "ratio (dimensionless); abs_diff_median_ms in ms",
        })
    ratio_fields = [
        "workload", "compiler_version", "n", "distribution", "ratio_name",
        "ratio_direction", "paired_rounds", "paired_geomean_ratio",
        "ratio_of_medians", "ci95_low", "ci95_high", "abs_diff_median_ms", "units",
    ]
    _write_csv(out_dir / "t1_strategy_ratios.csv", ratio_fields, t1r_rows)
    counts["t1_strategy_ratios.csv"] = len(t1r_rows)

    # 3. t1_version_ratios.csv
    t1v_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["t1"]["version_ratios"],
        key=lambda x: (int(x["n_items"]), x["dist"], x["strategy"]),
    ):
        rn = str(r["ratio_name"])
        t1v_rows.append({
            "workload": "synthetic_indirect_sort",
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "strategy": str(r["strategy"]),
            "ratio_name": rn,
            "ratio_direction": RATIO_DESCRIPTIONS.get(rn, rn),
            "paired_rounds": int(r["n_pairs"]),
            "paired_geomean_ratio": _fmt(r["geomean_ratio"], 6),
            "ratio_of_medians": _fmt(r["ratio_of_medians"], 6),
            "ci95_low": _fmt(r["ci_low"], 6),
            "ci95_high": _fmt(r["ci_high"], 6),
            "abs_diff_median_ms": _fmt(r["abs_diff_med"] / NS_PER_MS, 4) if r["abs_diff_med"] is not None else "",
            "units": "ratio (dimensionless); abs_diff_median_ms in ms",
        })
    ver_fields = [
        "workload", "n", "distribution", "strategy", "ratio_name",
        "ratio_direction", "paired_rounds", "paired_geomean_ratio",
        "ratio_of_medians", "ci95_low", "ci95_high", "abs_diff_median_ms", "units",
    ]
    _write_csv(out_dir / "t1_version_ratios.csv", ver_fields, t1v_rows)
    counts["t1_version_ratios.csv"] = len(t1v_rows)

    # 4. t2_ranking_summary.csv — real TOPSIS score ranking phase only (sort + competition ranks)
    t2_adj = data["t2_total_rank"].get("adj_rates", {})
    t2_rank_cons = data["t2_total_rank"].get("rank_consistency", {})
    sort_med = {
        (r["version"], int(r["n_items"]), r["dist"], r["strategy"]): r["median"] / NS_PER_MS
        for r in data["t2_sort"]["summary"]
    }
    rw_med = {
        (r["version"], int(r["n_items"]), r["dist"], r["strategy"]): r["median"] / NS_PER_MS
        for r in data["t2_rank_write"]["summary"]
    }
    t2_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["t2_total_rank"]["summary"],
        key=lambda x: (x["version"], int(x["n_items"]), x["dist"], x["strategy"]),
    ):
        key = (r["version"], int(r["n_items"]), r["dist"], r["strategy"])
        adj_info = t2_adj.get(f"{int(r['n_items'])}|{r['dist']}", {})
        s4_br = adj_info.get("s4_branches", [])
        cons = t2_rank_cons.get(f"{int(r['n_items'])}|{r['dist']}", {}).get("consistent", False)
        t2_rows.append({
            "workload": "topsis_ranking_phase_only",
            "compiler_version": str(r["version"]),
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "strategy": str(r["strategy"]),
            "sample_count": int(r["n"]),
            "actual_adj_violations": adj_info.get("adj_violations_median", ""),
            "actual_adj_rate": _fmt(adj_info.get("median"), 8),
            "order_category": adj_info.get("order_category", ""),
            "s4_branch": int(s4_br[0]) if len(s4_br) == 1 else "",
            "rank_hash_consistent": "true" if cons else "false",
            "sort_median_ms": _fmt(sort_med.get(key), 4),
            "rank_write_median_ms": _fmt(rw_med.get(key), 4),
            "total_rank_median_ms": _fmt(r["median"] / NS_PER_MS, 4),
            "total_rank_p25_ms": _fmt(r["p25"] / NS_PER_MS, 4),
            "total_rank_p75_ms": _fmt(r["p75"] / NS_PER_MS, 4),
            "total_rank_iqr_ms": _fmt(r["iqr"] / NS_PER_MS, 4),
            "total_rank_min_ms": _fmt(r["min"] / NS_PER_MS, 4),
            "total_rank_max_ms": _fmt(r["max"] / NS_PER_MS, 4),
            "units": "ms",
        })
    t2_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy", "sample_count",
        "actual_adj_violations", "actual_adj_rate", "order_category", "s4_branch",
        "rank_hash_consistent", "sort_median_ms", "rank_write_median_ms",
        "total_rank_median_ms", "total_rank_p25_ms", "total_rank_p75_ms",
        "total_rank_iqr_ms", "total_rank_min_ms", "total_rank_max_ms", "units",
    ]
    _write_csv(out_dir / "t2_ranking_summary.csv", t2_fields, t2_rows)
    counts["t2_ranking_summary.csv"] = len(t2_rows)

    # 5. t2_strategy_ratios.csv
    t2r_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["t2_total_rank"]["strategy_ratios"],
        key=lambda x: (x["version"], int(x["n_items"]), x["dist"], x["ratio_name"]),
    ):
        rn = str(r["ratio_name"])
        t2r_rows.append({
            "workload": "topsis_ranking_phase_only",
            "compiler_version": str(r["version"]),
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "ratio_name": rn,
            "ratio_direction": RATIO_DESCRIPTIONS.get(rn, rn),
            "paired_rounds": int(r["n_pairs"]),
            "paired_geomean_ratio": _fmt(r["geomean_ratio"], 6),
            "ratio_of_medians": _fmt(r["ratio_of_medians"], 6),
            "ci95_low": _fmt(r["ci_low"], 6),
            "ci95_high": _fmt(r["ci_high"], 6),
            "abs_diff_median_ms": _fmt(r["abs_diff_med"] / NS_PER_MS, 4) if r["abs_diff_med"] is not None else "",
            "units": "ratio (dimensionless); abs_diff_median_ms in ms",
        })
    _write_csv(out_dir / "t2_strategy_ratios.csv", ratio_fields, t2r_rows)
    counts["t2_strategy_ratios.csv"] = len(t2r_rows)

    # 6. memory_summary.csv — isolated-process peak memory (symmetric O(1) post-sort check)
    mem_rows: list[dict[str, Any]] = []
    for r in sorted(
        data["m1"]["summary"],
        key=lambda x: (x["version"], int(x["n_items"]), x["dist"], x["strategy"]),
    ):
        rss = r["rss_bytes"]
        com = r["commit_bytes"]
        mem_rows.append({
            "workload": "isolated_process_peak_memory",
            "compiler_version": str(r["version"]),
            "n": int(r["n_items"]),
            "distribution": str(r["dist"]),
            "strategy": str(r["strategy"]),
            "baseline_strategy": "baseline",
            "sample_count": int(rss["n"]),
            "peak_rss_median_mib": _fmt(rss["median"] / MIB, 4),
            "peak_rss_p25_mib": _fmt(rss["p25"] / MIB, 4),
            "peak_rss_p75_mib": _fmt(rss["p75"] / MIB, 4),
            "peak_rss_min_mib": _fmt(rss["min"] / MIB, 4),
            "peak_rss_max_mib": _fmt(rss["max"] / MIB, 4),
            "peak_commit_median_mib": _fmt(com["median"] / MIB, 4) if com else "",
            "delta_rss_vs_baseline_mib": _fmt(r["desc_delta_rss_mib"], 4),
            "delta_rss_bytes_per_elem": _fmt(r["desc_delta_rss_bytes_per_elem"], 4),
            "delta_commit_vs_baseline_mib": _fmt(r["desc_delta_commit_mib"], 4),
            "probe_method": "GetProcessMemoryInfo (5 ms polling + final read)",
            "mem_check_method": "symmetric_o1_bounds_xor",
            "units": "MiB (1024^2 bytes); delta_rss_bytes_per_elem in B/elem",
        })
    mem_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy",
        "baseline_strategy", "sample_count", "peak_rss_median_mib",
        "peak_rss_p25_mib", "peak_rss_p75_mib", "peak_rss_min_mib", "peak_rss_max_mib",
        "peak_commit_median_mib", "delta_rss_vs_baseline_mib",
        "delta_rss_bytes_per_elem", "delta_commit_vs_baseline_mib",
        "probe_method", "mem_check_method", "units",
    ]
    _write_csv(out_dir / "memory_summary.csv", mem_fields, mem_rows)
    counts["memory_summary.csv"] = len(mem_rows)

    # 7. metadata.json
    metadata = {
        "schema_version": "1.0.0",
        "study_id": "blood-indirect-sorting-topsis-2026",
        "project": "BloodModel",
        "repository": "https://github.com/snkh0111/BloodModel",
        "maintainer": "snkh0111",
        "production_release": "v0.2.0",
        "production_release_commit": "e50eb1d342b4f04104dd5a31c28002d33af5f588",
        "study_harness_commit": "2717fc7d4e48b9861d0408807792bd8c35b984e3",
        "repaired_harness_commit": "d2a0ad27f0c86e7688a272a6f43c12868619017f",
        "production_algorithm_changed": False,
        "strategies": {
            "baseline": "No sort (identical score and index initialization control for memory probes)",
            "s1": "std.Vec.sort_by (stable exact descending f64 comparator)",
            "s2": "std.Vec.sort_unstable_by (unstable exact descending f64 comparator)",
            "s3": "std.Vec.sort_by_key (stable descending finite key -scores[i])",
            "s4": "Current BloodModel v0.2.0 adaptive strategy (skip if V==0, sort_by if V<=floor((n-1)/20), else sort_unstable_by)",
        },
        "environment_generic": {
            "os": "Windows 11 (x86_64)",
            "cpu_model": "AMD Ryzen 9 8945HX",
            "physical_cores": 16,
            "logical_threads": 32,
            "memory_gib": 31.8,
            "compilers_tested": ["0.0.23", "0.0.24"],
            "blood_compiler_commits": {
                "0.0.23": "#5451f8f8",
                "0.0.24": "#2f887fb2",
            },
            "clang": "20.1.8",
            "python": "3.13.5",
            "build_flags": "--release --opt 3",
            "execution_mode": "single-threaded, isolated OS processes",
        },
        "sample_counts": {
            "synthetic_sort_timing_records": int(data["t1"]["valid_records"]),
            "topsis_ranking_phase_records": int(data["t2_total_rank"]["valid_records"]),
            "isolated_memory_probe_records": int(data["m1"]["valid_records"]),
            "timing_rounds_per_cell": 10,
            "memory_rounds_per_cell": 5,
            "bootstrap_resamples": int(data["bootstrap_resamples"]),
            "bootstrap_seed": int(data["bootstrap_seed"]),
        },
        "statistical_notes": {
            "ratio_metric": "Paired geometric mean of per-round ratios across matched rounds (primary), alongside ratio of medians (secondary reference)",
            "ci_method": "Percentile 95% paired bootstrap over log-ratios with fixed seed",
            "memory_metric": "Descriptive cross-process PeakWorkingSetSize / PeakPagefileUsage deltas versus baseline; includes OS loader, allocator arenas, and page rounding",
        },
        "limitations": [
            "Single Windows 11 machine; results do not generalize automatically to all CPUs, operating systems, or future Blood compiler versions.",
            "TOPSIS real-score timings measure the ranking phase only (sort + competition rank assignment), not end-to-end TOPSIS execution.",
            "The original runtime manifest snapshot recording T2 input hashes was overwritten during the initial study run; all seven T2 input files were subsequently cross-verified via retained logs, existing files, and post-hoc Python reference ranking digests.",
            "Post-hoc SHA-256 digests are not represented as original runtime manifest hashes.",
            "Independent Python reference verification for synthetic T1 inputs covered 16 representative Round-0 inputs (8 distributions x 2 sizes), not element-wise verification of every single timed process.",
            "Historical T2 runs retained 64-bit FNV ranking digests rather than full element-wise rank arrays.",
            "Cross-process peak memory deltas are descriptive process metrics, not exact algorithmic auxiliary space bounds.",
            "The combined candidate (V==0 skip + sort_by_key) has not been formally benchmarked in this dataset.",
        ],
        "reproducibility_notice": "Whitelisted aggregate summaries only; raw per-round JSONL logs are not published. Figures can be regenerated identically from these CSV files, while original bootstrap CIs cannot be re-derived from aggregates alone.",
    }
    (out_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8",
    )
    counts["metadata.json"] = 1
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Export whitelisted sorting research summary data.")
    parser.add_argument("--analysis", type=Path, required=True, help="Path to repaired analysis JSON")
    parser.add_argument("--memory-analysis", type=Path, default=None, help="Optional override analysis JSON for memory")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    counts = export_all(args.analysis, args.out_dir, memory_analysis_path=args.memory_analysis)
    print(f"EXPORTED_SORTING_DATA: {args.out_dir}")
    for name, n in sorted(counts.items()):
        print(f"  {name}: {n}")


if __name__ == "__main__":
    main()
