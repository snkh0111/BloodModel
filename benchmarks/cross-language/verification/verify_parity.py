"""4-layer cross-language numerical parity verifier & 24-combo gate check (M8C.2R).

Fixes from M8C.2 independent review:
1. ``entropy_weights`` verifies constant columns directly against the independent
   reference ``constant_mask``: every constant column MUST satisfy exact
   ``entropy[j] == 1.0`` and ``weights[j] == 0.0`` (never hardcoded True).
2. ``entropy_topsis`` compares ``weights`` STRICTLY ONCE; theoretical float count
   ``expected_float_count(workload, rows, cols)`` is asserted on every comparison.
3. Adds ``build_accuracy_metrics`` + ``--integration-24`` running the full real
   pipeline (BMDS0001 -> Runner -> BMOUT001 -> Decimal ref -> Schema v2.1.0 ->
   is_numerically_eligible / is_eligible_for_ranking) across all 6 x 4 = 24 combos.

No formal performance timings or speed rankings are produced here.
"""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
REPO_ROOT = BENCH_ROOT.parent.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "datasets"))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import generate  # noqa: E402
import reference_decimal as ref_dec  # noqa: E402

WORKLOADS = ("normalize", "entropy_weights", "topsis", "entropy_topsis")


def expected_float_count(workload: str, rows: int, cols: int) -> int:
    if workload == "normalize":
        return rows * cols
    if workload == "entropy_weights":
        return 2 * cols
    if workload == "topsis":
        return cols + 3 * rows
    if workload == "entropy_topsis":
        return rows * cols + 2 * cols + 3 * rows
    raise ValueError(f"Unknown workload: {workload}")


def ulp_distance(a: float, b: float) -> int:
    if math.isnan(a) or math.isnan(b):
        return 1 << 62
    if a == b:
        return 0
    if not (math.isfinite(a) and math.isfinite(b)):
        return 1 << 62
    ia = struct.unpack("<q", struct.pack("<d", a))[0]
    ib = struct.unpack("<q", struct.pack("<d", b))[0]
    if ia < 0:
        ia = (1 << 63) - ia
    if ib < 0:
        ib = (1 << 63) - ib
    return abs(ia - ib)


def compare_arrays(actual: list[float], ref: list[float]) -> dict[str, Any]:
    if len(actual) != len(ref):
        return {
            "count": len(ref),
            "length_mismatch": True,
            "max_abs_error": math.inf,
            "max_rel_error": None,
            "max_ulp_distance": 1 << 62,
            "max_tolerance_ratio": math.inf,
            "tolerance_violation_count": abs(len(actual) - len(ref)) or 1,
            "non_finite_count": 0,
        }
    max_abs = 0.0
    max_rel = 0.0
    rel_seen = False
    max_ulp = 0
    max_ratio = 0.0
    violations = 0
    non_finite = 0
    for a, b in zip(actual, ref):
        if not math.isfinite(a):
            non_finite += 1
            violations += 1
            continue
        diff = abs(a - b)
        tol = common.TOL_ABS + common.TOL_REL * abs(b)
        ratio = diff / tol
        if diff > max_abs:
            max_abs = diff
        if abs(b) >= 1e-12:
            rel = diff / abs(b)
            if rel > max_rel:
                max_rel = rel
            rel_seen = True
        u = ulp_distance(a, b)
        if u > max_ulp:
            max_ulp = u
        if ratio > max_ratio:
            max_ratio = ratio
        if diff > tol:
            violations += 1
    return {
        "count": len(ref),
        "length_mismatch": False,
        "max_abs_error": max_abs,
        "max_rel_error": max_rel if rel_seen else None,
        "max_ulp_distance": max_ulp,
        "max_tolerance_ratio": max_ratio,
        "tolerance_violation_count": violations,
        "non_finite_count": non_finite,
    }


def merge_stats(parts: list[dict[str, Any]]) -> dict[str, Any]:
    max_abs = max((p["max_abs_error"] for p in parts), default=0.0)
    rels = [p["max_rel_error"] for p in parts if p["max_rel_error"] is not None]
    return {
        "count": sum(p["count"] for p in parts),
        "length_mismatch": any(p.get("length_mismatch", False) for p in parts),
        "max_abs_error": max_abs,
        "max_rel_error": max(rels) if rels else None,
        "max_ulp_distance": max((p["max_ulp_distance"] for p in parts), default=0),
        "max_tolerance_ratio": max((p["max_tolerance_ratio"] for p in parts), default=0.0),
        "tolerance_violation_count": sum(p["tolerance_violation_count"] for p in parts),
        "non_finite_count": sum(p["non_finite_count"] for p in parts),
    }


def runner_specs() -> list[tuple[str, str, list[str]]]:
    exe_suffix = ".exe" if sys.platform == "win32" else ""
    blood_bin = BENCH_ROOT / "impl" / "blood" / "target" / f"bm_blood{exe_suffix}"
    rust_bin = BENCH_ROOT / "impl" / "rust" / "target" / "release" / f"bm_rust{exe_suffix}"
    py_exe = sys.executable
    return [
        ("bloodmodel", "b", [str(blood_bin)]),
        ("python_pure", "a", [py_exe, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_pure", "b", [py_exe, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_numpy", "a", [py_exe, str(BENCH_ROOT / "impl" / "numpy" / "runner.py")]),
        ("rust", "a", [str(rust_bin)]),
        ("rust", "b", [str(rust_bin)]),
    ]


def runner_source_path(impl: str) -> Path:
    mapping = {
        "bloodmodel": BENCH_ROOT / "impl" / "blood" / "runner.blood",
        "python_pure": BENCH_ROOT / "impl" / "python" / "runner.py",
        "python_numpy": BENCH_ROOT / "impl" / "numpy" / "runner.py",
        "rust": BENCH_ROOT / "impl" / "rust" / "src" / "main.rs",
    }
    return mapping[impl]


def run_impl(
    cmd_base: list[str],
    track: str,
    input_path: Path,
    workload: str,
    out_path: Path,
    dataset_id: str,
    *,
    timeout_s: float | None = None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    cmd = [
        *cmd_base,
        "--input",
        str(input_path),
        "--workload",
        workload,
        "--output",
        str(out_path),
        "--track",
        track,
        "--dataset-id",
        dataset_id,
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=timeout_s)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"Empty stdout from {cmd}: stderr={proc.stderr}")
    meta = json.loads(lines[-1])
    if meta["status"] == "ok":
        parsed = common.read_bmout(out_path)
        if parsed["checksum_hex"] != meta["checksum_u64"]:
            raise RuntimeError(f"Checksum mismatch between stdout and BMOUT001: {meta}")
        return meta, parsed
    return meta, None


def _verify_constant_columns_for_ew(
    actual_entropy: list[float],
    actual_weights: list[float],
    ref_constant_mask: list[bool] | None,
) -> bool | None:
    if ref_constant_mask is None:
        return None
    if len(actual_entropy) != len(ref_constant_mask) or len(actual_weights) != len(ref_constant_mask):
        return False
    for j, is_const in enumerate(ref_constant_mask):
        if is_const:
            if actual_entropy[j] != 1.0 or actual_weights[j] != 0.0:
                return False
    return True


def compare_outputs(
    workload: str,
    actual: dict[str, Any],
    ref: dict[str, Any],
    *,
    ref_constant_mask: list[bool] | None = None,
    rows: int | None = None,
    cols: int | None = None,
) -> dict[str, Any]:
    """Compare each mathematical output array STRICTLY ONCE (no double counting)."""
    per_array: dict[str, dict[str, Any]] = {}
    parts: list[dict[str, Any]] = []
    missing_fields: list[str] = []

    def check_field(name: str) -> None:
        if name not in actual or name not in ref:
            missing_fields.append(name)
            return
        st = compare_arrays(actual[name], ref[name])
        per_array[name] = st
        parts.append(st)

    const_match: bool | None = None
    rank_match: bool | None = None

    if workload == "normalize":
        check_field("normalized_values")
        if "constant_mask" in actual and "constant_mask" in ref:
            const_match = actual["constant_mask"] == ref["constant_mask"]
        else:
            missing_fields.append("constant_mask")
            const_match = False
    elif workload == "entropy_weights":
        check_field("entropy")
        check_field("weights")
        mask = ref_constant_mask if ref_constant_mask is not None else ref.get("constant_mask")
        if "entropy" in actual and "weights" in actual:
            const_match = _verify_constant_columns_for_ew(actual["entropy"], actual["weights"], mask)
        else:
            const_match = False
    elif workload == "topsis":
        check_field("weights")
        check_field("d_plus")
        check_field("d_minus")
        check_field("scores")
        if "ranks" in actual and "ranks" in ref:
            rank_match = actual["ranks"] == ref["ranks"]
        else:
            missing_fields.append("ranks")
            rank_match = False
    elif workload == "entropy_topsis":
        check_field("normalized_values")
        check_field("entropy")
        check_field("weights")  # Checked STRICTLY ONCE
        check_field("d_plus")
        check_field("d_minus")
        check_field("scores")
        if "constant_mask" in actual and "constant_mask" in ref:
            mask_ok = actual["constant_mask"] == ref["constant_mask"]
            ew_const_ok = _verify_constant_columns_for_ew(
                actual.get("entropy", []), actual.get("weights", []), ref["constant_mask"]
            )
            const_match = bool(mask_ok and ew_const_ok)
        else:
            missing_fields.append("constant_mask")
            const_match = False
        if "ranks" in actual and "ranks" in ref:
            rank_match = actual["ranks"] == ref["ranks"]
        else:
            missing_fields.append("ranks")
            rank_match = False
    else:
        raise ValueError(f"Unknown workload: {workload}")

    w_err: float | None = None
    if workload in ("entropy_weights", "topsis", "entropy_topsis"):
        if "weights" in actual and all(math.isfinite(x) for x in actual["weights"]):
            w_err = abs(sum(actual["weights"]) - 1.0)
        elif "weights" in actual:
            w_err = math.inf

    merged = merge_stats(parts)
    if rows is not None and cols is not None and not missing_fields and not merged["length_mismatch"]:
        expected_cnt = expected_float_count(workload, rows, cols)
        if merged["count"] != expected_cnt:
            raise AssertionError(
                f"Float check count mismatch for {workload} ({rows}x{cols}): "
                f"got {merged['count']} != expected {expected_cnt}"
            )

    passed = (
        not missing_fields
        and not merged["length_mismatch"]
        and merged["tolerance_violation_count"] == 0
        and merged["max_tolerance_ratio"] <= 1.0
        and merged["non_finite_count"] == 0
        and (workload not in ("normalize", "entropy_weights", "entropy_topsis") or const_match is True)
        and (workload not in ("topsis", "entropy_topsis") or rank_match is True)
        and (w_err is None or w_err <= common.WEIGHT_SUM_TOL)
    )
    return {
        **merged,
        "missing_fields": missing_fields,
        "per_array": per_array,
        "constant_column_match": const_match,
        "rank_exact_match": rank_match,
        "weight_sum_abs_error": w_err,
        "passed": passed,
    }


def build_accuracy_metrics(
    workload: str,
    rows: int,
    cols: int,
    cmp_res: dict[str, Any],
    *,
    verification_scope: str = "full_decimal",
    reference_method: str = "independent_decimal_reference",
    reference_precision: int | str | None = 80,
) -> dict[str, Any]:
    """Construct Schema v2.1.0 accuracy_metrics directly from compare_outputs (zero hardcoding)."""
    total_floats = expected_float_count(workload, rows, cols)
    by_obj: dict[str, dict[str, int]] = {}
    if workload in ("normalize", "entropy_topsis"):
        by_obj["matrix_elements"] = {"checked_count": rows * cols, "total_count": rows * cols}
        by_obj["criteria_columns"] = {"checked_count": cols, "total_count": cols}
    if workload in ("entropy_weights", "topsis", "entropy_topsis"):
        by_obj["weights"] = {"checked_count": cols, "total_count": cols}
    if workload in ("topsis", "entropy_topsis"):
        by_obj["scores"] = {"checked_count": rows, "total_count": rows}
        by_obj["ranks"] = {"checked_count": rows, "total_count": rows}

    def safe_num(val: float | None) -> float | None:
        if val is None or not math.isfinite(val):
            return None
        return float(val)

    return {
        "verification_scope": verification_scope,
        "reference_method": reference_method,
        "reference_precision": reference_precision,
        "max_abs_error": safe_num(cmp_res["max_abs_error"]),
        "max_rel_error": safe_num(cmp_res["max_rel_error"]),
        "max_ulp_distance": None if cmp_res["max_ulp_distance"] >= (1 << 60) else int(cmp_res["max_ulp_distance"]),
        "tolerance_violation_count": int(cmp_res["tolerance_violation_count"]),
        "max_tolerance_ratio": safe_num(cmp_res["max_tolerance_ratio"]),
        "weight_sum_abs_error": safe_num(cmp_res["weight_sum_abs_error"]) if workload != "normalize" else None,
        "non_finite_count": int(cmp_res["non_finite_count"]),
        "constant_column_match": cmp_res["constant_column_match"] if workload in ("normalize", "entropy_weights", "entropy_topsis") else None,
        "rank_exact_match": cmp_res["rank_exact_match"] if workload in ("topsis", "entropy_topsis") else None,
        "coverage": {
            "target": "multiple",
            "checked_count": int(cmp_res["count"]),
            "total_count": total_floats,
            "checked_indices": [],
            "checked_rows": [],
            "checked_columns": [],
            "by_object": by_obj,
        },
    }


def build_validation_record(
    impl: str,
    track: str,
    workload: str,
    dataset_id: str,
    dataset_sha256: str,
    rows: int,
    cols: int,
    distribution: str,
    checksum_hex: str,
    accuracy_metrics: dict[str, Any],
    passed: bool,
    *,
    validation_scope: str = "validation",
    git_commit_sha: str = "0" * 40,
) -> dict[str, Any]:
    """Build a schema-valid v2.1.0 record strictly for gate verification (never formal timing)."""
    track_name = "track_b_numerically_matched" if track == "b" else "track_a_math_equiv"
    lang_map = {"bloodmodel": "blood", "python_pure": "python", "python_numpy": "python", "rust": "rust"}
    return {
        "schema_version": common.RESULTS_SCHEMA_VERSION,
        "is_synthetic_fixture": False,
        "run_phase": "VALIDATION",
        "experiment_id": f"m8c2r-parity-{impl}-{track}-{workload}-{dataset_id}",
        "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_commit_sha": git_commit_sha,
        "track": track_name,
        "implementation": impl,
        "language": lang_map[impl],
        "compiler_version": None,
        "runtime_version": None,
        "optimization_flags": [],
        "hardware_profile": {
            "cpu_model": "parity_check_non_timed",
            "physical_cores": None,
            "logical_threads": None,
            "memory_total_bytes": None,
            "affinity_pinned": False,
        },
        "operating_system": {"family": "other", "version": "parity_check", "arch": "parity_check"},
        "thread_count": 1,
        "dataset_id": dataset_id,
        "dataset_sha256": dataset_sha256,
        "rows": rows,
        "cols": cols,
        "distribution": distribution,
        "workload": workload,
        "measurement_scope": validation_scope,
        "start_mode": "warm",
        "warmup_iterations": 0,
        "repetitions": 1,
        "batch_iterations_per_sample": 1,
        "timing_unit": "ns",
        "memory_unit": "bytes",
        "sample_semantics": "raw_timing_ns[i] is elapsed nanoseconds for batch_iterations_per_sample iterations; per_iteration_ns = raw_timing_ns[i] / batch_iterations_per_sample",
        "raw_timing_ns": [0],
        "timeout_limit_ns": None,
        "elapsed_ns": None,
        "peak_rss_bytes": None,
        "accuracy_metrics": accuracy_metrics,
        "result_checksum": checksum_hex,
        "checksum_scope": "same_implementation_determinism_only",
        "execution_status": "PASS" if passed else "FAIL",
        "validation_status": "PASS" if passed else "FAIL",
        "error_type": None if passed else "ValidationError",
        "failure_reason": None if passed else "Numerical parity gate rejected output.",
    }


def run_integration_24(fixture_name: str = "xs_10x5_uniform.bmb", dist: str = "uniform") -> list[dict[str, Any]]:
    """Run all 6 x 4 = 24 real Runner -> BMOUT001 -> Decimal -> Schema -> Gate checks."""
    inp = common.FIXTURES_DIR / fixture_name
    info = common.read_bmds(inp)
    expected_in_fnv = common.fnv1a_f64_seq(info["values"])
    specs = runner_specs()
    rows, cols = info["rows"], info["cols"]
    rows_out: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="bm-int24-") as td:
        td_path = Path(td)
        for wl in WORKLOADS:
            ref = ref_dec.evaluate_decimal(rows, cols, info["values"], info["directions"], info["weights"], wl)
            for impl, track, cmd in specs:
                out_p = td_path / f"{impl}_{track}_{wl}.bmout"
                meta, parsed = run_impl(cmd, track, inp, wl, out_p, inp.stem)
                assert meta["input_values_fnv1a64"] == expected_in_fnv
                assert parsed is not None, f"{impl}/{track}/{wl} failed: {meta}"
                cmp_res = compare_outputs(wl, parsed, ref, ref_constant_mask=ref.get("constant_mask"), rows=rows, cols=cols)
                acc = build_accuracy_metrics(wl, rows, cols, cmp_res)
                val_rec = build_validation_record(
                    impl, track, wl, inp.stem, info["file_sha256"], rows, cols, dist, parsed["checksum_hex"], acc, cmp_res["passed"],
                    validation_scope="validation",
                )
                common.validate_result_record(val_rec)
                num_ok = common.is_numerically_eligible(val_rec)
                # Untimed validation record MUST NOT be ranking-eligible!
                assert not common.is_eligible_for_ranking(val_rec), "Untimed validation record must not be ranking-eligible"
                rows_out.append({
                    "implementation": impl,
                    "track": track,
                    "workload": wl,
                    "dataset_id": inp.stem,
                    "dataset_sha256": info["file_sha256"],
                    "float_count": cmp_res["count"],
                    "expected_float_count": expected_float_count(wl, rows, cols),
                    "constant_column_match": cmp_res["constant_column_match"],
                    "rank_exact_match": cmp_res["rank_exact_match"],
                    "max_abs_error": cmp_res["max_abs_error"],
                    "max_tolerance_ratio": cmp_res["max_tolerance_ratio"],
                    "tolerance_violation_count": cmp_res["tolerance_violation_count"],
                    "compare_passed": cmp_res["passed"],
                    "schema_valid": True,
                    "numerically_eligible": num_ok,
                    "untimed_ranking_eligible": False,
                })
    return rows_out


def build_layer1_cases(tmp_dir: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    def add(name: str, rows: int, cols: int, values: list[float], weights: list[float], dirs: list[int], expected_err: str | None = None) -> None:
        path = tmp_dir / f"{name}.bmb"
        common.write_bmds(path, rows, cols, values, weights, dirs)
        cases.append({"id": name, "path": path, "rows": rows, "cols": cols, "values": values, "weights": weights, "dirs": dirs, "expected_err": expected_err})

    with (REPO_ROOT / "validation" / "case.csv").open(encoding="utf-8-sig") as f:
        _, *csv_rows = csv.reader(f)
    vals = [float(v) for r in csv_rows for v in r[1:]]
    add("case_csv_equipment", len(csv_rows), 2, vals, [0.5, 0.5], [0, 1])
    add("single_criterion", 4, 1, [10.0, 20.0, 40.0, 20.0], [1.0], [0])
    add("two_col_symmetric", 4, 2, [1.0, 4.0, 2.0, 3.0, 3.0, 2.0, 4.0, 1.0], [0.5, 0.5], [0, 0])
    add("reversed_directions", 3, 2, [60.0, 100.0, 75.0, 130.0, 90.0, 140.0], [0.7, 0.3], [1, 0])
    add("repeated_rows_exact_ties", 4, 2, [10.0, 5.0, 20.0, 2.0, 10.0, 5.0, 20.0, 2.0], [0.4, 0.6], [0, 1])
    add("negative_values", 4, 2, [-10.0, -5.0, -2.0, -20.0, 0.0, -1.0, -5.0, -10.0], [0.6, 0.4], [0, 1])
    add("partial_constant_col", 4, 3, [1.0, 7.0, 10.0, 2.0, 7.0, 5.0, 3.0, 7.0, 8.0, 4.0, 7.0, 2.0], [0.3, 9.0, 0.7], [0, 0, 1])
    add("non_chaining_tie_probe", 3, 1, [0.0, 1.0, 0.5], [1.0], [0])
    add("near_uniform_col", 5, 2, [100.0, 1.0, 100.0 + 1e-7, 2.0, 100.0 + 2e-7, 3.0, 100.0 + 3e-7, 4.0, 100.0 + 4e-7, 5.0], [0.5, 0.5], [0, 1])
    add("sparse_zero_col", 5, 2, [0.0, 1.0, 0.0, 2.0, 0.0, 0.0, 5.0, 10.0, 10.0, 0.0], [0.5, 0.5], [0, 0])
    add("high_dynamic_range", 4, 2, [1e-120, 1e120, 2e-120, 2e120, 4e-120, 3e120, 8e-120, 4e120], [0.5, 0.5], [0, 1])
    add("extreme_weights", 3, 2, [60.0, 100.0, 75.0, 130.0, 90.0, 140.0], [1e308, 1e308], [0, 1])
    add("err_all_constant", 3, 2, [5.0, 9.0, 5.0, 9.0, 5.0, 9.0], [0.5, 0.5], [0, 1], expected_err="NoVariation")
    add("err_zero_weights", 3, 2, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], [0.0, 0.0], [0, 1], expected_err="InvalidWeights")
    add("err_nan", 2, 2, [1.0, math.nan, 2.0, 3.0], [0.5, 0.5], [0, 1], expected_err="NonFinite")
    add("err_inf", 2, 2, [1.0, math.inf, 2.0, 3.0], [0.5, 0.5], [0, 1], expected_err="NonFinite")
    add("err_too_few_rows", 1, 2, [1.0, 2.0], [0.5, 0.5], [0, 1], expected_err="TooFewRows")
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description="Run M8C.2R numerical parity & 24-combo gate verification.")
    parser.add_argument("--smoke", action="store_true", help="CI smoke mode: Layer 1 + XS Decimal + 24-combo gate.")
    parser.add_argument("--integration-24", action="store_true", help="Run only the 6x4=24 real gate integration matrix.")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    if args.integration_24:
        res_u = run_integration_24("xs_10x5_uniform.bmb", "uniform")
        res_c = run_integration_24("xs_10x5_partial_constant_cols.bmb", "partial_constant_cols")
        all_rows = res_u + res_c
        print(f"=== 24-COMBO REAL INTEGRATION (uniform + partial_constant_cols = {len(all_rows)} runs) ===")
        for r in res_u:
            print(f"{r['implementation']:12s}/{r['track']} | {r['workload']:15s} | floats={r['float_count']}/{r['expected_float_count']} | const={str(r['constant_column_match']):5s} | rank={str(r['rank_exact_match']):5s} | num_elig={r['numerically_eligible']}")
        ok = all(r["numerically_eligible"] and not r["untimed_ranking_eligible"] for r in all_rows)
        if args.out_json:
            args.out_json.parent.mkdir(parents=True, exist_ok=True)
            args.out_json.write_text(json.dumps({"uniform": res_u, "partial_constant_cols": res_c}, indent=2) + "\n", encoding="utf-8")
        if not ok:
            raise SystemExit(1)
        print(f"INTEGRATION_24_ALL_OK: {len(all_rows)}/{len(all_rows)} numerically eligible (untimed ranking_eligible=False)")
        return

    specs = runner_specs()
    for impl, track, cmd in specs:
        if not Path(cmd[0]).exists():
            raise SystemExit(f"Missing executable for {impl}/{track}: {cmd[0]}")

    summary: dict[str, Any] = {
        "matrix": {f"{impl}_{track}": {w: True for w in WORKLOADS} for impl, track, _ in specs},
        "max_stats": {f"{impl}_{track}": {"max_abs": 0.0, "max_rel": 0.0, "max_ulp": 0, "max_ratio": 0.0, "violations": 0, "rank_mismatches": 0, "float_checks": 0} for impl, track, _ in specs},
        "errors_checked": [],
        "integration_24_ok": False,
    }

    def record_stat(key: str, res: dict[str, Any]) -> None:
        st = summary["max_stats"][key]
        st["max_abs"] = max(st["max_abs"], res["max_abs_error"])
        if res["max_rel_error"] is not None:
            st["max_rel"] = max(st["max_rel"], res["max_rel_error"])
        st["max_ulp"] = max(st["max_ulp"], res["max_ulp_distance"])
        st["max_ratio"] = max(st["max_ratio"], res["max_tolerance_ratio"])
        st["violations"] += res["tolerance_violation_count"]
        st["float_checks"] += res["count"]
        if res["rank_exact_match"] is False:
            st["rank_mismatches"] += 1

    with tempfile.TemporaryDirectory(prefix="bm-parity-") as tmp:
        tmp_dir = Path(tmp)
        print("Layer 1: fixed hand-calculated & boundary cases...", flush=True)
        for case in build_layer1_cases(tmp_dir):
            bmds_info = common.read_bmds(case["path"], require_valid_dataset=False)
            expected_in_fnv = common.fnv1a_f64_seq(bmds_info["values"])
            if case["expected_err"] is not None:
                wl = "topsis" if case["expected_err"] == "InvalidWeights" else "entropy_topsis"
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    meta, _ = run_impl(cmd, track, case["path"], wl, tmp_dir / f"{case['id']}_{key}.bmout", case["id"])
                    ok = meta["status"] == "error" and meta["error_category"] == case["expected_err"]
                    summary["errors_checked"].append({"case": case["id"], "impl": key, "expected": case["expected_err"], "got": meta["error_category"], "ok": ok})
                    if not ok:
                        summary["matrix"][key][wl] = False
                continue
            for wl in WORKLOADS:
                ref = ref_dec.evaluate_decimal(case["rows"], case["cols"], case["values"], case["dirs"], case["weights"], wl)
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    meta, parsed = run_impl(cmd, track, case["path"], wl, tmp_dir / f"{case['id']}_{key}_{wl}.bmout", case["id"])
                    assert meta["input_values_fnv1a64"] == expected_in_fnv
                    if parsed is None:
                        summary["matrix"][key][wl] = False
                        continue
                    res = compare_outputs(wl, parsed, ref, ref_constant_mask=ref.get("constant_mask"), rows=case["rows"], cols=case["cols"])
                    record_stat(key, res)
                    if not res["passed"]:
                        summary["matrix"][key][wl] = False

        print("Layer 2: full 80-digit Decimal verification...", flush=True)
        layer2_specs = [("XS", d) for d in ("uniform", "near_uniform", "partial_constant_cols", "repeated_rows", "sparse_zero", "high_dynamic_range", "mixed_benefit_cost", "correlated_criteria")]
        if not args.smoke:
            layer2_specs += [("S", d) for d in ("uniform", "normal", "log_normal", "near_uniform", "sparse_zero")]
        for sid, dist in layer2_specs:
            entry = generate.generate_dataset(sid, dist, tmp_dir)
            in_p = tmp_dir / entry["file"]
            info = common.read_bmds(in_p)
            expected_in_fnv = common.fnv1a_f64_seq(info["values"])
            for wl in WORKLOADS:
                ref = ref_dec.evaluate_decimal(info["rows"], info["cols"], info["values"], info["directions"], info["weights"], wl)
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    meta, parsed = run_impl(cmd, track, in_p, wl, tmp_dir / f"{entry['dataset_id']}_{key}_{wl}.bmout", entry["dataset_id"])
                    assert meta["input_values_fnv1a64"] == expected_in_fnv
                    if parsed is None:
                        summary["matrix"][key][wl] = False
                        continue
                    res = compare_outputs(wl, parsed, ref, ref_constant_mask=ref.get("constant_mask"), rows=info["rows"], cols=info["cols"])
                    record_stat(key, res)
                    if not res["passed"]:
                        summary["matrix"][key][wl] = False

    print("Integration: 6x4=24 real pipeline gate checks (uniform + partial_constant_cols)...", flush=True)
    int_u = run_integration_24("xs_10x5_uniform.bmb", "uniform")
    int_c = run_integration_24("xs_10x5_partial_constant_cols.bmb", "partial_constant_cols")
    summary["integration_24_ok"] = all(r["numerically_eligible"] and not r["untimed_ranking_eligible"] for r in (int_u + int_c))

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    all_ok = summary["integration_24_ok"]
    print("=== M8C.2R PARITY & GATE MATRIX ===")
    for impl_key, wmap in summary["matrix"].items():
        elig = all(wmap.values())
        all_ok = all_ok and elig
        st = summary["max_stats"][impl_key]
        print(
            f"{impl_key:16s} | norm={wmap['normalize']} ent={wmap['entropy_weights']} "
            f"top={wmap['topsis']} et={wmap['entropy_topsis']} | num_elig={elig} | "
            f"checks={st['float_checks']} max_abs={st['max_abs']:.3e} max_ulp={st['max_ulp']} "
            f"max_ratio={st['max_ratio']:.3e} viol={st['violations']} rank_diff={st['rank_mismatches']}"
        )
    bad_errs = [e for e in summary["errors_checked"] if not e["ok"]]
    print(f"ERROR_CASES: {len(summary['errors_checked']) - len(bad_errs)}/{len(summary['errors_checked'])} matched")
    print(f"INTEGRATION_24_OK: {summary['integration_24_ok']}")
    if bad_errs or not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
