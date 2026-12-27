"""Strict validator for BloodModel's public research summary CSV/JSON datasets.

Uses Python standard library only; optionally invokes ``jsonschema`` (Draft 2020-12)
if installed. Checks schema compliance, finite positive timings, ratio/CI ordering,
allowed implementation/workload identifiers, commit SHAs, validation totals, and
basic privacy/local-path hygiene.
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
DEFAULT_DATA_DIR = REPO_ROOT / "docs" / "research" / "data"

HEX40 = re.compile(r"^[0-9a-f]{40}$")
ALLOWED_WORKLOADS = {"normalize", "entropy_weights", "topsis", "entropy_topsis"}
ALLOWED_IMPLS = {
    "bloodmodel_b", "rust_a", "rust_b", "python_numpy_a", "python_pure_a", "python_pure_b",
}
FORBIDDEN_REGEXES = (
    ("windows_user_path", re.compile(r"[A-Za-z]:\\\\?Users\\\\?[^\s\"'<>]+", re.IGNORECASE)),
    ("windows_drive_path", re.compile(r"[A-Za-z]:\\\\?(?!Users)[A-Za-z0-9_.-]+\\\\")),
    ("posix_home_path", re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")),
    ("internal_doc_ref", re.compile(r"(?:HANDOFF\.md|AGENTS\.override|docs/reports/|results/raw/)")),
    ("internal_stage_tag", re.compile(r"\bM8[A-Z]\.\d+[A-Z0-9-]*\b")),
)


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        r = csv.DictReader(f)
        assert r.fieldnames is not None, f"Missing CSV header in {path.name}"
        return list(r.fieldnames), list(r)


def _check_finite_float(val: str, ctx: str, *, positive: bool = False, allow_empty: bool = False) -> float | None:
    if val == "" and allow_empty:
        return None
    if val == "":
        raise ValueError(f"Empty required numeric field: {ctx}")
    x = float(val)
    if not math.isfinite(x):
        raise ValueError(f"Non-finite numeric value {val!r}: {ctx}")
    if positive and x <= 0.0:
        raise ValueError(f"Expected strictly positive value, got {x}: {ctx}")
    return x


def _check_pos_int(val: str, ctx: str, *, allow_zero: bool = False) -> int:
    n = int(val)
    if allow_zero and n < 0:
        raise ValueError(f"Expected integer >= 0, got {n}: {ctx}")
    if not allow_zero and n <= 0:
        raise ValueError(f"Expected integer > 0, got {n}: {ctx}")
    return n


def validate_data_dir(data_dir: Path) -> dict[str, Any]:
    issues: list[str] = []
    meta_path = data_dir / "metadata.json"
    schema_path = data_dir / "schema.json"
    if not meta_path.exists() or not schema_path.exists():
        return {"status": "FAIL", "issues": ["Missing metadata.json or schema.json"]}

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    schema = json.loads(schema_path.read_text(encoding="utf-8"))

    # Optional strict Draft 2020-12 JSON Schema check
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

    for rk in ("latest_released_commit", "current_main_commit"):
        if not HEX40.match(str(meta.get(rk, ""))):
            issues.append(f"metadata.{rk} is not a 40-hex commit SHA")

    # Privacy scan across all files in data_dir
    for p in sorted(data_dir.iterdir()):
        if not p.is_file() or p.suffix.lower() not in {".csv", ".json", ".md"}:
            continue
        txt = p.read_text(encoding="utf-8")
        for label, rx in FORBIDDEN_REGEXES:
            m = rx.search(txt)
            if m:
                issues.append(f"Forbidden pattern ({label}: {m.group(0)!r}) found in {p.name}")

    # 1. runtime_summary.csv
    rt_req = [
        "experiment_family", "shape_id", "rows", "cols", "distribution", "workload",
        "measurement_scope", "implementation", "algorithm_variant", "independent_rounds",
        "median_ms", "iqr_ms", "cv_pct", "min_ms", "max_ms",
        "verification_scope", "source_revision", "platform_category",
    ]
    rt_cols, rt_rows = _read_csv(data_dir / "runtime_summary.csv")
    if rt_cols != rt_req:
        issues.append(f"runtime_summary.csv columns mismatch: {rt_cols}")
    for i, r in enumerate(rt_rows):
        ctx = f"runtime_summary[{i}]"
        try:
            if r["workload"] not in ALLOWED_WORKLOADS:
                raise ValueError(f"Unknown workload {r['workload']!r}")
            if r["implementation"] not in ALLOWED_IMPLS:
                raise ValueError(f"Unknown implementation {r['implementation']!r}")
            if not HEX40.match(r["source_revision"]):
                raise ValueError("Invalid source_revision")
            _check_pos_int(r["rows"], f"{ctx}.rows")
            _check_pos_int(r["cols"], f"{ctx}.cols")
            _check_pos_int(r["independent_rounds"], f"{ctx}.independent_rounds")
            med = _check_finite_float(r["median_ms"], f"{ctx}.median_ms", positive=True)
            mn = _check_finite_float(r["min_ms"], f"{ctx}.min_ms", positive=True)
            mx = _check_finite_float(r["max_ms"], f"{ctx}.max_ms", positive=True)
            iqr = _check_finite_float(r["iqr_ms"], f"{ctx}.iqr_ms")
            _check_finite_float(r["cv_pct"], f"{ctx}.cv_pct")
            assert mn is not None and med is not None and mx is not None and iqr is not None
            if not (mn <= med <= mx):
                raise ValueError(f"Ordering violation min={mn} med={med} max={mx}")
            if iqr < 0:
                raise ValueError(f"Negative IQR={iqr}")
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 2. paired_ratios.csv
    pr_req = [
        "experiment_family", "shape_id", "rows", "cols", "workload", "comparison",
        "numerator", "denominator", "independent_rounds",
        "geometric_mean_ratio", "ci_lower_95", "ci_upper_95", "p_holm",
        "ratio_direction", "source_revision", "platform_category",
    ]
    pr_cols, pr_rows = _read_csv(data_dir / "paired_ratios.csv")
    if pr_cols != pr_req:
        issues.append(f"paired_ratios.csv columns mismatch: {pr_cols}")
    for i, r in enumerate(pr_rows):
        ctx = f"paired_ratios[{i}]"
        try:
            if r["workload"] not in ALLOWED_WORKLOADS:
                raise ValueError(f"Unknown workload {r['workload']!r}")
            if not HEX40.match(r["source_revision"]):
                raise ValueError("Invalid source_revision")
            _check_pos_int(r["independent_rounds"], f"{ctx}.independent_rounds")
            gm = _check_finite_float(r["geometric_mean_ratio"], f"{ctx}.gm", positive=True)
            lo = _check_finite_float(r["ci_lower_95"], f"{ctx}.ci_lo", positive=True)
            hi = _check_finite_float(r["ci_upper_95"], f"{ctx}.ci_hi", positive=True)
            assert lo is not None and gm is not None and hi is not None
            if not (lo <= gm <= hi):
                raise ValueError(f"CI violation: {lo} <= {gm} <= {hi}")
            ph = _check_finite_float(r["p_holm"], f"{ctx}.p_holm", allow_empty=True)
            if ph is not None and not (0.0 <= ph <= 1.0):
                raise ValueError(f"Invalid p_holm={ph}")
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 3. phase_breakdown.csv
    pb_cols, pb_rows = _read_csv(data_dir / "phase_breakdown.csv")
    for i, r in enumerate(pb_rows):
        ctx = f"phase_breakdown[{i}]"
        try:
            if r["implementation"] not in ALLOWED_IMPLS:
                raise ValueError(f"Unknown implementation {r['implementation']!r}")
            if not HEX40.match(r["source_revision"]):
                raise ValueError("Invalid source_revision")
            psum = _check_finite_float(r["phases_sum_ms"], f"{ctx}.phases_sum_ms", positive=True)
            psort = _check_finite_float(r["phase_sort_ms"], f"{ctx}.phase_sort_ms")
            share = _check_finite_float(r["sort_share_pct"], f"{ctx}.sort_share_pct")
            assert psum is not None and psort is not None and share is not None
            if not (0.0 <= share <= 100.0):
                raise ValueError(f"sort_share_pct out of range: {share}")
            expected_share = (psort / psum) * 100.0
            if abs(share - expected_share) > 0.05:
                raise ValueError(f"sort_share_pct {share} != {expected_share:.3f}")
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 4. sorting_scaling.csv
    sc_cols, sc_rows = _read_csv(data_dir / "sorting_scaling.csv")
    for i, r in enumerate(sc_rows):
        ctx = f"sorting_scaling[{i}]"
        try:
            _check_pos_int(r["n"], f"{ctx}.n")
            _check_finite_float(r["median_ms"], f"{ctx}.median_ms", positive=True)
            _check_finite_float(r["ns_per_nlog2n"], f"{ctx}.ns_per_nlog2n", positive=True)
            if not HEX40.match(r["source_revision"]):
                raise ValueError("Invalid source_revision")
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 5. distribution_regression.csv
    dr_cols, dr_rows = _read_csv(data_dir / "distribution_regression.csv")
    for i, r in enumerate(dr_rows):
        ctx = f"distribution_regression[{i}]"
        try:
            if r["workload"] not in ALLOWED_WORKLOADS:
                raise ValueError(f"Unknown workload {r['workload']!r}")
            for prefix in ("unstable", "adaptive"):
                gm = _check_finite_float(r[f"{prefix}_over_baseline"], f"{ctx}.{prefix}_gm", positive=True)
                lo = _check_finite_float(r[f"{prefix}_ci_lower_95"], f"{ctx}.{prefix}_lo", positive=True)
                hi = _check_finite_float(r[f"{prefix}_ci_upper_95"], f"{ctx}.{prefix}_hi", positive=True)
                assert lo is not None and gm is not None and hi is not None
                if not (lo <= gm <= hi):
                    raise ValueError(f"{prefix} CI violation: {lo} <= {gm} <= {hi}")
                ph = _check_finite_float(r[f"{prefix}_p_holm"], f"{ctx}.{prefix}_p_holm")
                assert ph is not None
                if not (0.0 <= ph <= 1.0):
                    raise ValueError(f"{prefix} p_holm out of [0,1]: {ph}")
            if not HEX40.match(r["source_revision"]):
                raise ValueError("Invalid source_revision")
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")

    # 6. validation_summary.csv
    vs_cols, vs_rows = _read_csv(data_dir / "validation_summary.csv")
    total_checks = 0
    total_fails = 0
    for i, r in enumerate(vs_rows):
        ctx = f"validation_summary[{i}]"
        try:
            total_checks += _check_pos_int(r["checks"], f"{ctx}.checks")
            total_fails += _check_pos_int(r["failures"], f"{ctx}.failures", allow_zero=True)
            _check_finite_float(r["max_abs_err"], f"{ctx}.max_abs_err")
            _check_finite_float(r["max_rel_err"], f"{ctx}.max_rel_err")
            _check_pos_int(r["max_ulp"], f"{ctx}.max_ulp", allow_zero=True)
        except Exception as exc:
            issues.append(f"{ctx}: {exc}")
    if total_checks != int(meta["validation_totals"]["numerical_checks"]):
        issues.append(f"validation_summary checks sum {total_checks} != metadata {meta['validation_totals']['numerical_checks']}")
    if total_fails != int(meta["validation_totals"]["failures"]):
        issues.append(f"validation_summary failures sum {total_fails} != metadata {meta['validation_totals']['failures']}")

    return {
        "status": "PASS" if not issues else "FAIL",
        "schema_engine": schema_engine,
        "counts": {
            "runtime_summary": len(rt_rows),
            "paired_ratios": len(pr_rows),
            "phase_breakdown": len(pb_rows),
            "sorting_scaling": len(sc_rows),
            "distribution_regression": len(dr_rows),
            "validation_summary": len(vs_rows),
            "validation_checks_sum": total_checks,
        },
        "issues": issues,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate public research summary data.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    args = parser.parse_args()
    res = validate_data_dir(args.data_dir)
    print(json.dumps(res, indent=2))
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
