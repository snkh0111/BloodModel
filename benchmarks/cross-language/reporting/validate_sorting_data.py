"""Strict validator for public sorting performance summary datasets.

Uses Python standard library only (optionally invokes ``jsonschema`` Draft
2020-12 if installed). Verifies schema compliance, row counts, finite positive
timings, percentile/CI ordering, exact adjacent-violation invariants, and
privacy/local-path/internal-tag hygiene.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "docs" / "research" / "sorting-data"

HEX40 = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_STRATEGIES = {"baseline", "s1", "s2", "s3", "s4"}
ALLOWED_VERSIONS = {"0.0.23", "0.0.24"}

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_public_data import FORBIDDEN_REGEXES as _BASE_FORBIDDEN_REGEXES  # noqa: E402

FORBIDDEN_REGEXES = _BASE_FORBIDDEN_REGEXES + (
    ("internal_experiment_code", re.compile(r"\bM1" + r"-R\b")),
)


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        assert r.fieldnames is not None, f"Missing header in {path.name}"
        return list(r.fieldnames), list(r)


def _f(val: str, ctx: str, *, positive: bool = False, allow_empty: bool = False) -> float | None:
    if val == "" and allow_empty:
        return None
    if val == "":
        raise ValueError(f"Empty required float: {ctx}")
    x = float(val)
    if not math.isfinite(x):
        raise ValueError(f"Non-finite float {val!r}: {ctx}")
    if positive and x <= 0.0:
        raise ValueError(f"Expected > 0, got {x}: {ctx}")
    return x


def _i(val: str, ctx: str, *, allow_zero: bool = False) -> int:
    n = int(val)
    if allow_zero and n < 0:
        raise ValueError(f"Expected >= 0, got {n}: {ctx}")
    if not allow_zero and n <= 0:
        raise ValueError(f"Expected > 0, got {n}: {ctx}")
    return n


def validate_sorting_data(data_dir: Path) -> dict[str, Any]:
    issues: list[str] = []
    meta_path = data_dir / "metadata.json"
    schema_path = data_dir / "schema.json"
    if not meta_path.exists() or not schema_path.exists():
        return {"status": "FAIL", "issues": ["Missing metadata.json or schema.json"]}

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    schema_engine = "stdlib-structural"
    try:
        import jsonschema  # type: ignore
        jsonschema.Draft202012Validator(schema).validate(meta)
        schema_engine = "jsonschema-draft2020-12"
    except ImportError:
        for k in schema["required"]:
            if k not in meta:
                issues.append(f"metadata.json missing required key: {k}")
    except Exception as exc:
        issues.append(f"metadata.json schema violation: {exc}")

    for rk in ("production_release_commit", "study_harness_commit", "repaired_harness_commit"):
        if not HEX40.match(str(meta.get(rk, ""))):
            issues.append(f"metadata.{rk} is not a 40-hex commit SHA")

    if meta.get("production_algorithm_changed") is not False:
        issues.append("metadata.production_algorithm_changed must be false")

    # Privacy scan across all text files in data_dir
    for p in sorted(data_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in {".csv", ".json", ".md"}:
            continue
        txt = p.read_text(encoding="utf-8")
        for label, rx in FORBIDDEN_REGEXES:
            m = rx.search(txt)
            if m:
                issues.append(f"Forbidden pattern ({label}: {m.group(0)!r}) in {p.name}")

    # 1. t1_summary.csv
    t1_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy", "sample_count",
        "actual_adj_violations_median", "actual_adj_rate_median", "order_category", "s4_branch",
        "time_median_ms", "time_p25_ms", "time_p75_ms", "time_iqr_ms",
        "time_min_ms", "time_max_ms", "units",
    ]
    cols, rows = _read_csv(data_dir / "t1_summary.csv")
    if cols != t1_fields:
        issues.append(f"t1_summary.csv header mismatch: {cols}")
    if len(rows) != 128:
        issues.append(f"t1_summary.csv expected 128 rows, got {len(rows)}")
    for i, r in enumerate(rows):
        ctx = f"t1_summary[{i}]"
        try:
            if r["compiler_version"] not in ALLOWED_VERSIONS:
                raise ValueError(f"Bad version {r['compiler_version']!r}")
            if r["strategy"] not in {"s1", "s2", "s3", "s4"}:
                raise ValueError(f"Bad strategy {r['strategy']!r}")
            n = _i(r["n"], ctx)
            _i(r["sample_count"], ctx)
            _i(r["actual_adj_violations_median"], ctx, allow_zero=True)
            rate = _f(r["actual_adj_rate_median"], ctx)
            assert rate is not None and 0.0 <= rate <= 1.0, f"Rate out of [0,1]: {rate}"
            mn = _f(r["time_min_ms"], ctx, positive=True)
            p25 = _f(r["time_p25_ms"], ctx, positive=True)
            med = _f(r["time_median_ms"], ctx, positive=True)
            p75 = _f(r["time_p75_ms"], ctx, positive=True)
            mx = _f(r["time_max_ms"], ctx, positive=True)
            iqr = _f(r["time_iqr_ms"], ctx)
            assert mn <= p25 <= med <= p75 <= mx, f"Ordering violated: {mn},{p25},{med},{p75},{mx}"
            assert abs((p75 - p25) - iqr) < 1e-3, f"IQR mismatch: {p75 - p25} vs {iqr}"
            assert n in (100_000, 1_000_000)
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 2. t1_strategy_ratios.csv & t2_strategy_ratios.csv
    ratio_fields = [
        "workload", "compiler_version", "n", "distribution", "ratio_name",
        "ratio_direction", "paired_rounds", "paired_geomean_ratio",
        "ratio_of_medians", "ci95_low", "ci95_high", "abs_diff_median_ms", "units",
    ]
    for fname, expected_rows in (("t1_strategy_ratios.csv", 160), ("t2_strategy_ratios.csv", 70)):
        cols, rows = _read_csv(data_dir / fname)
        if cols != ratio_fields:
            issues.append(f"{fname} header mismatch: {cols}")
        if len(rows) != expected_rows:
            issues.append(f"{fname} expected {expected_rows} rows, got {len(rows)}")
        for i, r in enumerate(rows):
            ctx = f"{fname}[{i}]"
            try:
                if r["compiler_version"] not in ALLOWED_VERSIONS:
                    raise ValueError(f"Bad version {r['compiler_version']!r}")
                _i(r["n"], ctx)
                _i(r["paired_rounds"], ctx)
                gm = _f(r["paired_geomean_ratio"], ctx, positive=True)
                _f(r["ratio_of_medians"], ctx, positive=True)
                lo = _f(r["ci95_low"], ctx, positive=True)
                hi = _f(r["ci95_high"], ctx, positive=True)
                assert lo <= gm <= hi, f"CI ordering violated: {lo} <= {gm} <= {hi}"
            except Exception as exc:
                issues.append(f"{ctx}: {exc}")

    # 3. t1_version_ratios.csv
    ver_fields = [
        "workload", "n", "distribution", "strategy", "ratio_name",
        "ratio_direction", "paired_rounds", "paired_geomean_ratio",
        "ratio_of_medians", "ci95_low", "ci95_high", "abs_diff_median_ms", "units",
    ]
    cols, rows = _read_csv(data_dir / "t1_version_ratios.csv")
    if cols != ver_fields:
        issues.append(f"t1_version_ratios.csv header mismatch: {cols}")
    if len(rows) != 64:
        issues.append(f"t1_version_ratios.csv expected 64 rows, got {len(rows)}")
    for i, r in enumerate(rows):
        ctx = f"t1_version_ratios[{i}]"
        try:
            _i(r["n"], ctx)
            _i(r["paired_rounds"], ctx)
            gm = _f(r["paired_geomean_ratio"], ctx, positive=True)
            _f(r["ratio_of_medians"], ctx, positive=True)
            lo = _f(r["ci95_low"], ctx, positive=True)
            hi = _f(r["ci95_high"], ctx, positive=True)
            assert lo <= gm <= hi, f"CI ordering violated: {lo} <= {gm} <= {hi}"
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 4. t2_ranking_summary.csv
    t2_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy", "sample_count",
        "actual_adj_violations", "actual_adj_rate", "order_category", "s4_branch",
        "rank_hash_consistent", "sort_median_ms", "rank_write_median_ms",
        "total_rank_median_ms", "total_rank_p25_ms", "total_rank_p75_ms",
        "total_rank_iqr_ms", "total_rank_min_ms", "total_rank_max_ms", "units",
    ]
    cols, rows = _read_csv(data_dir / "t2_ranking_summary.csv")
    if cols != t2_fields:
        issues.append(f"t2_ranking_summary.csv header mismatch: {cols}")
    if len(rows) != 56:
        issues.append(f"t2_ranking_summary.csv expected 56 rows, got {len(rows)}")
    saw_desc_blocks_nonzero = False
    for i, r in enumerate(rows):
        ctx = f"t2_ranking_summary[{i}]"
        try:
            n = _i(r["n"], ctx)
            v = _i(r["actual_adj_violations"], ctx, allow_zero=True)
            rate = _f(r["actual_adj_rate"], ctx)
            expected_rate = v / (n - 1) if n > 1 else 0.0
            assert abs(rate - expected_rate) < 1e-6, f"Rate mismatch: {rate} vs {expected_rate}"
            if r["distribution"] == "real_1m_desc_blocks":
                if v != 32:
                    raise ValueError(f"Expected real_1m_desc_blocks V=32, got {v}")
                if r["order_category"] == "monotone_nonincreasing":
                    raise ValueError("real_1m_desc_blocks must not be labeled monotone_nonincreasing")
                saw_desc_blocks_nonzero = True
            if r["rank_hash_consistent"] != "true":
                raise ValueError(f"rank_hash_consistent is not true for {r['distribution']}")
            mn = _f(r["total_rank_min_ms"], ctx, positive=True)
            p25 = _f(r["total_rank_p25_ms"], ctx, positive=True)
            med = _f(r["total_rank_median_ms"], ctx, positive=True)
            p75 = _f(r["total_rank_p75_ms"], ctx, positive=True)
            mx = _f(r["total_rank_max_ms"], ctx, positive=True)
            assert mn <= p25 <= med <= p75 <= mx, f"Ordering violated: {mn},{p25},{med},{p75},{mx}"
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")
    if not saw_desc_blocks_nonzero:
        issues.append("Missing real_1m_desc_blocks invariant check")

    # 5. memory_summary.csv
    mem_fields = [
        "workload", "compiler_version", "n", "distribution", "strategy",
        "baseline_strategy", "sample_count", "peak_rss_median_mib",
        "peak_rss_p25_mib", "peak_rss_p75_mib", "peak_rss_min_mib", "peak_rss_max_mib",
        "peak_commit_median_mib", "delta_rss_vs_baseline_mib",
        "delta_rss_bytes_per_elem", "delta_commit_vs_baseline_mib",
        "probe_method", "mem_check_method", "units",
    ]
    cols, rows = _read_csv(data_dir / "memory_summary.csv")
    if cols != mem_fields:
        issues.append(f"memory_summary.csv header mismatch: {cols}")
    if len(rows) != 30:
        issues.append(f"memory_summary.csv expected 30 rows, got {len(rows)}")
    for i, r in enumerate(rows):
        ctx = f"memory_summary[{i}]"
        try:
            if r["compiler_version"] not in ALLOWED_VERSIONS:
                raise ValueError(f"Bad version {r['compiler_version']!r}")
            if r["strategy"] not in ALLOWED_STRATEGIES:
                raise ValueError(f"Bad strategy {r['strategy']!r}")
            if r["mem_check_method"] != "symmetric_o1_bounds_xor":
                raise ValueError(f"Expected symmetric_o1_bounds_xor, got {r['mem_check_method']!r}")
            mn = _f(r["peak_rss_min_mib"], ctx, positive=True)
            p25 = _f(r["peak_rss_p25_mib"], ctx, positive=True)
            med = _f(r["peak_rss_median_mib"], ctx, positive=True)
            p75 = _f(r["peak_rss_p75_mib"], ctx, positive=True)
            mx = _f(r["peak_rss_max_mib"], ctx, positive=True)
            assert mn <= p25 <= med <= p75 <= mx, f"RSS ordering violated: {mn},{p25},{med},{p75},{mx}"
            _f(r["delta_rss_vs_baseline_mib"], ctx)
            _f(r["delta_rss_bytes_per_elem"], ctx)
            if r["strategy"] == "baseline":
                assert float(r["delta_rss_vs_baseline_mib"]) == 0.0
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    return {
        "status": "PASS" if not issues else "FAIL",
        "schema_engine": schema_engine,
        "data_dir": str(data_dir.name),
        "sample_counts": meta.get("sample_counts", {}),
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate public sorting research summary datasets.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()

    res = validate_sorting_data(args.data_dir)
    print(json.dumps(res, indent=2))
    if res["status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
