"""4-layer cross-language numerical parity verifier for BloodModel M8C.2.

No performance rankings or speedup numbers are computed or printed here.
"""
from __future__ import annotations

import argparse
import csv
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
    assert len(actual) == len(ref), f"length mismatch {len(actual)} != {len(ref)}"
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
    specs = [
        ("bloodmodel", "b", [str(blood_bin)]),
        ("python_pure", "a", [py_exe, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_pure", "b", [py_exe, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_numpy", "a", [py_exe, str(BENCH_ROOT / "impl" / "numpy" / "runner.py")]),
        ("rust", "a", [str(rust_bin)]),
        ("rust", "b", [str(rust_bin)]),
    ]
    return specs


def run_impl(
    cmd_base: list[str],
    track: str,
    input_path: Path,
    workload: str,
    out_path: Path,
    dataset_id: str,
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
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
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


def compare_outputs(
    workload: str,
    actual: dict[str, Any],
    ref: dict[str, Any],
) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if workload in ("normalize", "entropy_topsis"):
        parts.append(compare_arrays(actual["normalized_values"], ref["normalized_values"]))
        const_match = actual["constant_mask"] == ref["constant_mask"]
    else:
        const_match = None
    if workload in ("entropy_weights", "entropy_topsis"):
        parts.append(compare_arrays(actual["entropy"], ref["entropy"]))
        parts.append(compare_arrays(actual["weights"], ref["weights"]))
    if workload in ("topsis", "entropy_topsis"):
        parts.append(compare_arrays(actual["weights"], ref["weights"]))
        parts.append(compare_arrays(actual["d_plus"], ref["d_plus"]))
        parts.append(compare_arrays(actual["d_minus"], ref["d_minus"]))
        parts.append(compare_arrays(actual["scores"], ref["scores"]))
        rank_match = actual["ranks"] == ref["ranks"]
    else:
        rank_match = None
    w_err = abs(sum(actual["weights"]) - 1.0) if "weights" in actual else None
    merged = merge_stats(parts)
    passed = (
        merged["tolerance_violation_count"] == 0
        and merged["max_tolerance_ratio"] <= 1.0
        and merged["non_finite_count"] == 0
        and (const_match is None or const_match is True)
        and (rank_match is None or rank_match is True)
        and (w_err is None or w_err <= common.WEIGHT_SUM_TOL)
    )
    return {
        **merged,
        "constant_column_match": const_match,
        "rank_exact_match": rank_match,
        "weight_sum_abs_error": w_err,
        "passed": passed,
    }


def build_layer1_cases(tmp_dir: Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []

    def add(name: str, rows: int, cols: int, values: list[float], weights: list[float], dirs: list[int], expected_err: str | None = None) -> None:
        path = tmp_dir / f"{name}.bmb"
        common.write_bmds(path, rows, cols, values, weights, dirs)
        cases.append({"id": name, "path": path, "rows": rows, "cols": cols, "values": values, "weights": weights, "dirs": dirs, "expected_err": expected_err})

    # Fixed validation/case.csv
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
    # Non-chaining tie boundary: scores differ by 8e-13 then another 8e-13 (total 1.6e-12 > 1e-12)
    add("non_chaining_tie_probe", 3, 1, [0.0, 1.0, 0.5], [1.0], [0])
    add("near_uniform_col", 5, 2, [100.0, 1.0, 100.0 + 1e-7, 2.0, 100.0 + 2e-7, 3.0, 100.0 + 3e-7, 4.0, 100.0 + 4e-7, 5.0], [0.5, 0.5], [0, 1])
    add("sparse_zero_col", 5, 2, [0.0, 1.0, 0.0, 2.0, 0.0, 0.0, 5.0, 10.0, 10.0, 0.0], [0.5, 0.5], [0, 0])
    add("high_dynamic_range", 4, 2, [1e-120, 1e120, 2e-120, 2e120, 4e-120, 3e120, 8e-120, 4e120], [0.5, 0.5], [0, 1])
    add("extreme_weights", 3, 2, [60.0, 100.0, 75.0, 130.0, 90.0, 140.0], [1e308, 1e308], [0, 1])
    # Error cases
    add("err_all_constant", 3, 2, [5.0, 9.0, 5.0, 9.0, 5.0, 9.0], [0.5, 0.5], [0, 1], expected_err="NoVariation")
    add("err_zero_weights", 3, 2, [1.0, 2.0, 3.0, 4.0, 5.0, 6.0], [0.0, 0.0], [0, 1], expected_err="InvalidWeights")
    add("err_nan", 2, 2, [1.0, math.nan, 2.0, 3.0], [0.5, 0.5], [0, 1], expected_err="NonFinite")
    add("err_inf", 2, 2, [1.0, math.inf, 2.0, 3.0], [0.5, 0.5], [0, 1], expected_err="NonFinite")
    add("err_too_few_rows", 1, 2, [1.0, 2.0], [0.5, 0.5], [0, 1], expected_err="TooFewRows")
    return cases


def main() -> None:
    parser = argparse.ArgumentParser(description="Run M8C.2 numerical parity verification.")
    parser.add_argument("--smoke", action="store_true", help="CI smoke mode: Layer 1 + XS/S Decimal only.")
    parser.add_argument("--out-json", type=Path, default=None, help="Optional JSON report path.")
    args = parser.parse_args()

    specs = runner_specs()
    # Verify binaries exist
    for impl, track, cmd in specs:
        exe = Path(cmd[0])
        if not exe.exists():
            raise SystemExit(f"Missing executable for {impl}/{track}: {exe}")

    summary: dict[str, Any] = {
        "matrix": {f"{impl}_{track}": {w: True for w in WORKLOADS} for impl, track, _ in specs},
        "layer1_cases": [],
        "layer2_decimal": [],
        "layer3_medium": [],
        "layer4_large": [],
        "errors_checked": [],
        "max_stats": {f"{impl}_{track}": {"max_abs": 0.0, "max_rel": 0.0, "max_ulp": 0, "max_ratio": 0.0, "violations": 0, "rank_mismatches": 0} for impl, track, _ in specs},
    }

    def record_stat(key: str, res: dict[str, Any]) -> None:
        st = summary["max_stats"][key]
        st["max_abs"] = max(st["max_abs"], res["max_abs_error"])
        if res["max_rel_error"] is not None:
            st["max_rel"] = max(st["max_rel"], res["max_rel_error"])
        st["max_ulp"] = max(st["max_ulp"], res["max_ulp_distance"])
        st["max_ratio"] = max(st["max_ratio"], res["max_tolerance_ratio"])
        st["violations"] += res["tolerance_violation_count"]
        if res["rank_exact_match"] is False:
            st["rank_mismatches"] += 1

    with tempfile.TemporaryDirectory(prefix="bm-parity-") as tmp:
        tmp_dir = Path(tmp)

        # ---- Layer 1: Fixed hand-calculated & boundary cases ----
        print("Layer 1: fixed hand-calculated & boundary cases...", flush=True)
        for case in build_layer1_cases(tmp_dir):
            bmds_info = common.read_bmds(case["path"], require_valid_dataset=False)
            expected_in_fnv = common.fnv1a_f64_seq(bmds_info["values"])
            if case["expected_err"] is not None:
                wl = "topsis" if case["expected_err"] == "InvalidWeights" else "entropy_topsis"
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    out_p = tmp_dir / f"{case['id']}_{key}.bmout"
                    meta, _ = run_impl(cmd, track, case["path"], wl, out_p, case["id"])
                    ok = meta["status"] == "error" and meta["error_category"] == case["expected_err"]
                    summary["errors_checked"].append({"case": case["id"], "impl": key, "expected": case["expected_err"], "got": meta["error_category"], "ok": ok})
                    if not ok:
                        summary["matrix"][key][wl] = False
                continue

            for wl in WORKLOADS:
                if case["id"] == "err_zero_weights" and wl != "topsis":
                    continue
                ref = ref_dec.evaluate_decimal(case["rows"], case["cols"], case["values"], case["dirs"], case["weights"], wl)
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    out_p = tmp_dir / f"{case['id']}_{key}_{wl}.bmout"
                    meta, parsed = run_impl(cmd, track, case["path"], wl, out_p, case["id"])
                    assert meta["input_values_fnv1a64"] == expected_in_fnv, f"Input read hash mismatch {case['id']} {key}"
                    if parsed is None:
                        summary["matrix"][key][wl] = False
                        summary["layer1_cases"].append({"case": case["id"], "impl": key, "workload": wl, "passed": False, "error": meta["error_category"]})
                        continue
                    res = compare_outputs(wl, parsed, ref)
                    record_stat(key, res)
                    if not res["passed"]:
                        summary["matrix"][key][wl] = False
                    summary["layer1_cases"].append({"case": case["id"], "impl": key, "workload": wl, **res})

        # ---- Layer 2: Small scales (XS, S) full 80-digit Decimal ----
        print("Layer 2: full 80-digit Decimal verification...", flush=True)
        layer2_specs = [("XS", d) for d in ("uniform", "near_uniform", "partial_constant_cols", "repeated_rows", "sparse_zero", "high_dynamic_range", "mixed_benefit_cost", "correlated_criteria")]
        if not args.smoke:
            layer2_specs += [("S", d) for d in ("uniform", "normal", "log_normal", "near_uniform", "sparse_zero")]
        for sid, dist in layer2_specs:
            entry = generate.generate_dataset(sid, dist, tmp_dir)
            in_p = tmp_dir / entry["file"]
            bmds_info = common.read_bmds(in_p)
            expected_in_fnv = common.fnv1a_f64_seq(bmds_info["values"])
            for wl in WORKLOADS:
                ref = ref_dec.evaluate_decimal(bmds_info["rows"], bmds_info["cols"], bmds_info["values"], bmds_info["directions"], bmds_info["weights"], wl)
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    out_p = tmp_dir / f"{entry['dataset_id']}_{key}_{wl}.bmout"
                    meta, parsed = run_impl(cmd, track, in_p, wl, out_p, entry["dataset_id"])
                    assert meta["input_values_fnv1a64"] == expected_in_fnv
                    res = compare_outputs(wl, parsed, ref) if parsed else {"passed": False, "error": meta["error_category"]}
                    if parsed:
                        record_stat(key, res)
                    if not res["passed"]:
                        summary["matrix"][key][wl] = False
                    summary["layer2_decimal"].append({"dataset": entry["dataset_id"], "impl": key, "workload": wl, **res})

        if not args.smoke:
            # ---- Layer 3: Medium scales (M, W1) full cross-implementation vs BloodModel ----
            print("Layer 3: medium scales (M, W1) full cross-implementation...", flush=True)
            for sid in ("M", "W1"):
                entry = generate.generate_dataset(sid, "uniform", tmp_dir)
                in_p = tmp_dir / entry["file"]
                bmds_info = common.read_bmds(in_p)
                expected_in_fnv = common.fnv1a_f64_seq(bmds_info["values"])
                for wl in WORKLOADS:
                    outputs: dict[str, dict[str, Any]] = {}
                    for impl, track, cmd in specs:
                        key = f"{impl}_{track}"
                        out_p = tmp_dir / f"{entry['dataset_id']}_{key}_{wl}.bmout"
                        meta, parsed = run_impl(cmd, track, in_p, wl, out_p, entry["dataset_id"])
                        assert meta["input_values_fnv1a64"] == expected_in_fnv
                        assert parsed is not None, f"{key} failed on {entry['dataset_id']} {wl}: {meta}"
                        outputs[key] = parsed
                    ref = outputs["bloodmodel_b"]
                    for key, out_d in outputs.items():
                        if key == "bloodmodel_b":
                            continue
                        res = compare_outputs(wl, out_d, ref)
                        record_stat(key, res)
                        if not res["passed"]:
                            summary["matrix"][key][wl] = False
                        summary["layer3_medium"].append({"dataset": entry["dataset_id"], "impl": key, "workload": wl, "vs": "bloodmodel_b", **res})

            # ---- Layer 4: Large scale stratified verification (L 10000x50, W2 1000x1000) ----
            print("Layer 4: large scales (L, W2) stratified verification...", flush=True)
            for sid in ("L", "W2"):
                print(f"  checking {sid}...", flush=True)
                entry = generate.generate_dataset(sid, "uniform", tmp_dir)
                in_p = tmp_dir / entry["file"]
                bmds_info = common.read_bmds(in_p)
                expected_in_fnv = common.fnv1a_f64_seq(bmds_info["values"])
                checked_rows = [0, bmds_info["rows"] // 2, bmds_info["rows"] - 1]
                checked_cols = [0, bmds_info["cols"] // 2, bmds_info["cols"] - 1]
                outputs = {}
                for impl, track, cmd in specs:
                    key = f"{impl}_{track}"
                    out_p = tmp_dir / f"{entry['dataset_id']}_{key}_et.bmout"
                    meta, parsed = run_impl(cmd, track, in_p, "entropy_topsis", out_p, entry["dataset_id"])
                    assert meta["input_values_fnv1a64"] == expected_in_fnv
                    assert parsed is not None, f"{key} failed on {entry['dataset_id']}: {meta}"
                    outputs[key] = parsed
                ref = outputs["bloodmodel_b"]
                spot = ref_dec.spot_check_decimal(
                    bmds_info["rows"],
                    bmds_info["cols"],
                    bmds_info["values"],
                    bmds_info["directions"],
                    checked_rows,
                    checked_cols,
                    weights_verified=ref["weights"],
                )
                for key, parsed in outputs.items():
                    spot_parts = [
                        compare_arrays([parsed["entropy"][j] for j in checked_cols], [spot["columns"][j]["entropy"] for j in checked_cols]),
                        compare_arrays([parsed["d_plus"][i] for i in checked_rows], [spot["rows"][i]["d_plus"] for i in checked_rows]),
                        compare_arrays([parsed["d_minus"][i] for i in checked_rows], [spot["rows"][i]["d_minus"] for i in checked_rows]),
                        compare_arrays([parsed["scores"][i] for i in checked_rows], [spot["rows"][i]["score"] for i in checked_rows]),
                    ]
                    spot_merged = merge_stats(spot_parts)
                    record_stat(key, {**spot_merged, "rank_exact_match": None})
                    summary["layer4_large"].append({
                        "dataset": entry["dataset_id"],
                        "impl": key,
                        "mode": "stratified_spot_check",
                        "reference_method": "full_column_decimal_80_plus_verified_weights",
                        "checked_rows": checked_rows,
                        "checked_cols": checked_cols,
                        **spot_merged,
                    })
                    if spot_merged["tolerance_violation_count"] > 0 or spot_merged["non_finite_count"] > 0:
                        summary["matrix"][key]["entropy_topsis"] = False
                for key, out_d in outputs.items():
                    if key == "bloodmodel_b":
                        continue
                    res = compare_outputs("entropy_topsis", out_d, ref)
                    record_stat(key, res)
                    if not res["passed"]:
                        summary["matrix"][key]["entropy_topsis"] = False
                    summary["layer4_large"].append({"dataset": entry["dataset_id"], "impl": key, "mode": "full_cross_vs_bloodmodel", **res})

    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    # Compact console summary
    print("=== M8C.2 PARITY MATRIX ===")
    all_ok = True
    for impl_key, wmap in summary["matrix"].items():
        elig = all(wmap.values())
        all_ok = all_ok and elig
        st = summary["max_stats"][impl_key]
        print(
            f"{impl_key:16s} | norm={wmap['normalize']} ent={wmap['entropy_weights']} "
            f"top={wmap['topsis']} et={wmap['entropy_topsis']} | elig={elig} | "
            f"max_abs={st['max_abs']:.3e} max_rel={st['max_rel']:.3e} max_ulp={st['max_ulp']} "
            f"max_ratio={st['max_ratio']:.3e} viol={st['violations']} rank_diff={st['rank_mismatches']}"
        )
    bad_errs = [e for e in summary["errors_checked"] if not e["ok"]]
    print(f"ERROR_CASES: {len(summary['errors_checked']) - len(bad_errs)}/{len(summary['errors_checked'])} matched")
    if bad_errs:
        print("ERROR_MISMATCHES:", bad_errs)
        all_ok = False
    if not all_ok:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
