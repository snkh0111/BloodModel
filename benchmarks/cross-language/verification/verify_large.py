"""Automated streaming large-matrix verification & eligibility manifest generator (M8C.2R).

Supports M/W1/L/W2 and 10M-element iso-element shapes (XL, XXL, ISO3, W3) without
holding all languages' large outputs in RAM simultaneously.

Clearly distinguishes evidence types:
  - independent_decimal_reference      (full 80-digit Decimal over selected FULL columns)
  - conditional_topsis_verification    (full-row Decimal distance using verified global weights)
  - cross_implementation_agreement     (pairwise comparison against bloodmodel_b)

No formal performance timings or speed rankings are reported here.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gc
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "datasets"))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import generate  # noqa: E402
import reference_decimal as ref_dec  # noqa: E402
import verify_parity as vp  # noqa: E402


def _check_properties(parsed: dict[str, Any], rows: int, cols: int, workload: str = "entropy_topsis") -> tuple[bool, list[str]]:
    """Strict self-consistency property check for BMOUT001 outputs.

    Note: passing _check_properties alone produces evidence level PROPERTY_CHECKED,
    NOT full numerical verification or formal ranking admission.
    """
    issues: list[str] = []
    required_by_wl = {
        "normalize": ("normalized_values", "constant_mask"),
        "entropy_weights": ("entropy", "weights"),
        "topsis": ("weights", "d_plus", "d_minus", "scores", "ranks"),
        "entropy_topsis": ("normalized_values", "constant_mask", "entropy", "weights", "d_plus", "d_minus", "scores", "ranks"),
    }
    if workload not in required_by_wl:
        return False, [f"unknown workload: {workload}"]
    if not parsed:
        return False, ["empty output"]
    for key in required_by_wl[workload]:
        if key not in parsed:
            issues.append(f"missing required field: {key}")
    if issues:
        return False, issues

    # 1. normalized_values & constant_mask
    const_mask: list[bool] | None = parsed.get("constant_mask")
    if "normalized_values" in parsed:
        z = parsed["normalized_values"]
        if len(z) != rows * cols:
            issues.append(f"normalized_values length {len(z)} != {rows * cols}")
        else:
            for x in z:
                if not math.isfinite(x) or x < 0.0 or x > 1.0:
                    issues.append("normalized value outside [0,1] or non-finite")
                    break
    if const_mask is not None and len(const_mask) != cols:
        issues.append(f"constant_mask length {len(const_mask)} != {cols}")
        const_mask = None

    # 2. entropy & weights
    if "entropy" in parsed:
        ent = parsed["entropy"]
        if len(ent) != cols:
            issues.append(f"entropy length {len(ent)} != {cols}")
        else:
            for j, x in enumerate(ent):
                if not math.isfinite(x) or x < 0.0 or x > 1.0:
                    issues.append(f"entropy[{j}] outside [0,1] or non-finite")
                    break
                if const_mask is not None and const_mask[j] and x != 1.0:
                    issues.append(f"constant column {j} has entropy={x} != 1.0")
                    break
    if "weights" in parsed:
        w = parsed["weights"]
        if len(w) != cols:
            issues.append(f"weights length {len(w)} != {cols}")
        else:
            bad_w = False
            for j, x in enumerate(w):
                if not math.isfinite(x) or x < 0.0:
                    issues.append(f"weights[{j}] negative or non-finite")
                    bad_w = True
                    break
                if const_mask is not None and const_mask[j] and x != 0.0:
                    issues.append(f"constant column {j} has weight={x} != 0.0")
                    bad_w = True
                    break
            if not bad_w:
                w_err = abs(sum(w) - 1.0)
                if w_err > common.WEIGHT_SUM_TOL:
                    issues.append(f"weight sum error {w_err:.3e} > {common.WEIGHT_SUM_TOL:.1e}")

    # 3. distances & score formula consistency
    if "d_plus" in parsed and "d_minus" in parsed and "scores" in parsed:
        dp = parsed["d_plus"]
        dm = parsed["d_minus"]
        sc = parsed["scores"]
        if len(dp) != rows or len(dm) != rows or len(sc) != rows:
            issues.append("d_plus/d_minus/scores length mismatch")
        else:
            for i in range(rows):
                p, m, s = dp[i], dm[i], sc[i]
                if not (math.isfinite(p) and math.isfinite(m) and p >= 0.0 and m >= 0.0):
                    issues.append(f"distance non-finite or negative at row {i}")
                    break
                denom = p + m
                if not math.isfinite(denom) or denom <= 0.0:
                    issues.append(f"distance denominator invalid at row {i}")
                    break
                if not (math.isfinite(s) and 0.0 <= s <= 1.0):
                    issues.append(f"score outside [0,1] or non-finite at row {i}")
                    break
                expected_s = m / denom
                if abs(s - expected_s) > common.TOL_ABS + common.TOL_REL * abs(expected_s):
                    issues.append(f"score formula mismatch at row {i}: {s} vs {expected_s}")
                    break

    # 4. ranks: bounds, descending order, non-chaining 1e-12 competition grouping
    if "ranks" in parsed and "scores" in parsed and len(parsed["ranks"]) == rows and len(parsed["scores"]) == rows:
        rk = parsed["ranks"]
        sc = parsed["scores"]
        if any(not isinstance(r, int) or isinstance(r, bool) or r < 1 or r > rows for r in rk):
            issues.append("rank out of bounds [1..rows]")
        elif all(math.isfinite(x) for x in sc):
            order = sorted(range(rows), key=sc.__getitem__, reverse=True)
            leader = 0
            for k in range(rows):
                if sc[order[leader]] - sc[order[k]] > 1e-12:
                    leader = k
                if rk[order[k]] != leader + 1:
                    issues.append(f"rank mismatch at sorted pos {k} (row {order[k]}): got {rk[order[k]]}, expected {leader + 1}")
                    break

    return (len(issues) == 0), issues


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify large/10M-element shapes with streaming memory usage.")
    parser.add_argument("--shapes", nargs="+", default=["XL", "XXL", "ISO3", "W3"], choices=sorted(common.SHAPE_SPECS))
    parser.add_argument("--distribution", default="uniform", choices=common.VALID_DISTRIBUTIONS)
    parser.add_argument("--implementations", nargs="+", default=["bloodmodel", "python_numpy", "rust"], choices=["bloodmodel", "python_pure", "python_numpy", "rust"])
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--spot-check-cols", action="store_true", help="Run full-column 80-digit Decimal entropy spot check (slow on 1M rows).")
    parser.add_argument("--out-manifest", type=Path, default=None)
    args = parser.parse_args()

    all_specs = vp.runner_specs()
    specs = [s for s in all_specs if s[0] in args.implementations]
    if not specs:
        raise SystemExit("No matching implementations selected.")
    # Ensure bloodmodel_b runs first if included so we can save its BMOUT001 as cross-reference file on disk
    specs.sort(key=lambda s: 0 if (s[0] == "bloodmodel" and s[1] == "b") else 1)

    records: list[dict[str, Any]] = []
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    runner_hashes = {impl: common.sha256_file(vp.runner_source_path(impl)) for impl, _, _ in specs}

    with tempfile.TemporaryDirectory(prefix="bm-large-") as td:
        td_path = Path(td)
        for sid in args.shapes:
            print(f"=== SHAPE {sid} ({args.distribution}) ===", flush=True)
            entry = generate.generate_dataset(sid, args.distribution, td_path)
            in_p = td_path / entry["file"]
            rows, cols = entry["rows"], entry["cols"]
            ds_sha = entry["file_sha256"]
            ref_bmout = td_path / f"{sid}_bloodmodel_b.bmout"
            has_ref = False
            checked_rows = sorted({0, rows // 2, rows - 1})
            checked_cols = sorted({0, cols // 2, cols - 1})

            for impl, track, cmd in specs:
                out_p = td_path / f"{sid}_{impl}_{track}.bmout"
                rec_base: dict[str, Any] = {
                    "implementation": impl,
                    "track": "track_b_numerically_matched" if track == "b" else "track_a_math_equiv",
                    "workload": "entropy_topsis",
                    "dataset_id": entry["dataset_id"],
                    "dataset_sha256": ds_sha,
                    "rows": rows,
                    "cols": cols,
                    "distribution": args.distribution,
                    "numerical_contract_version": common.RESULTS_SCHEMA_VERSION,
                    "runner_source_sha256": runner_hashes[impl],
                    "validation_timestamp_utc": now_utc,
                    "has_formal_timing": False,
                }
                try:
                    meta, _ = vp.run_impl(cmd, track, in_p, "entropy_topsis", out_p, entry["dataset_id"], timeout_s=args.timeout)
                except subprocess.TimeoutExpired:
                    print(f"  {impl}/{track}: TIMEOUT (>{args.timeout}s)", flush=True)
                    records.append({
                        **rec_base,
                        "reference_method": "none",
                        "coverage_type": "none",
                        "correctness_status": "TIMEOUT",
                        "ranking_agreement": None,
                        "tolerance_violation_count": None,
                        "max_tolerance_ratio": None,
                        "notes": f"Exceeded {args.timeout}s single-run verification timeout.",
                    })
                    continue

                if meta["status"] != "ok":
                    print(f"  {impl}/{track}: ERROR ({meta['error_category']})", flush=True)
                    records.append({
                        **rec_base,
                        "reference_method": "none",
                        "coverage_type": "none",
                        "correctness_status": "FAIL",
                        "ranking_agreement": None,
                        "tolerance_violation_count": None,
                        "max_tolerance_ratio": None,
                        "notes": f"{meta['error_category']}: {meta['error_message']}",
                    })
                    continue

                # Streaming read: load one BMOUT001 at a time!
                parsed = common.read_bmout(out_p)
                props_ok, prop_issues = _check_properties(parsed, rows, cols)
                if impl == "bloodmodel" and track == "b":
                    ref_bmout = out_p
                    has_ref = True
                    # Optional independent full-column Decimal spot check + conditional row check
                    spot_note = "full_array_property_check"
                    ref_method = "full_array_properties"
                    evidence_level = "PROPERTY_CHECKED"
                    viol: int | None = None if props_ok else 1
                    max_ratio: float | None = None
                    if args.spot_check_cols and rows <= 100_000:
                        info = common.read_bmds(in_p)
                        spot = ref_dec.spot_check_decimal(
                            rows, cols, info["values"], info["directions"], checked_rows, checked_cols, weights_verified=parsed["weights"]
                        )
                        parts = [
                            vp.compare_arrays([parsed["entropy"][j] for j in checked_cols], [spot["columns"][j]["entropy"] for j in checked_cols]),
                            vp.compare_arrays([parsed["d_plus"][i] for i in checked_rows], [spot["rows"][i]["d_plus"] for i in checked_rows]),
                            vp.compare_arrays([parsed["d_minus"][i] for i in checked_rows], [spot["rows"][i]["d_minus"] for i in checked_rows]),
                            vp.compare_arrays([parsed["scores"][i] for i in checked_rows], [spot["rows"][i]["score"] for i in checked_rows]),
                        ]
                        m = vp.merge_stats(parts)
                        viol = m["tolerance_violation_count"] + (0 if props_ok else 1)
                        max_ratio = m["max_tolerance_ratio"]
                        spot_note = f"stratified_spot_check(rows={checked_rows},cols={checked_cols})"
                        ref_method = "independent_decimal_reference(cols)+conditional_topsis_verification(rows)"
                        evidence_level = "CONDITIONAL_VERIFIED"
                        del info
                    print(f"  {impl}/{track}: props_ok={props_ok} evidence={evidence_level} viol={viol} max_ratio={max_ratio}", flush=True)
                    records.append({
                        **rec_base,
                        "reference_method": ref_method,
                        "evidence_level": evidence_level,
                        "coverage_type": spot_note,
                        "correctness_status": "PASS" if (props_ok and (viol is None or viol == 0)) else "FAIL",
                        "ranking_agreement": None,
                        "tolerance_violation_count": viol,
                        "max_tolerance_ratio": max_ratio,
                        "notes": "; ".join(prop_issues) if prop_issues else "baseline cross-reference saved on disk",
                    })
                elif has_ref:
                    ref_data = common.read_bmout(ref_bmout)
                    cmp_res = vp.compare_outputs("entropy_topsis", parsed, ref_data, rows=rows, cols=cols)
                    del ref_data
                    ok = props_ok and cmp_res["passed"]
                    print(
                        f"  {impl}/{track}: passed={ok} count={cmp_res['count']} "
                        f"max_abs={cmp_res['max_abs_error']:.3e} max_ulp={cmp_res['max_ulp_distance']} "
                        f"max_ratio={cmp_res['max_tolerance_ratio']:.3e} rank_eq={cmp_res['rank_exact_match']}",
                        flush=True,
                    )
                    records.append({
                        **rec_base,
                        "reference_method": "cross_implementation_agreement_vs_bloodmodel_b",
                        "coverage_type": "full_cross_implementation",
                        "correctness_status": "PASS" if ok else "FAIL",
                        "ranking_agreement": cmp_res["rank_exact_match"],
                        "tolerance_violation_count": cmp_res["tolerance_violation_count"],
                        "max_tolerance_ratio": cmp_res["max_tolerance_ratio"],
                        "max_abs_error": cmp_res["max_abs_error"],
                        "max_ulp_distance": cmp_res["max_ulp_distance"],
                        "notes": "; ".join(prop_issues) if prop_issues else "",
                    })
                else:
                    print(f"  {impl}/{track}: props_ok={props_ok} (no bloodmodel_b reference)", flush=True)
                    records.append({
                        **rec_base,
                        "reference_method": "full_array_properties",
                        "coverage_type": "property_only",
                        "correctness_status": "PASS" if props_ok else "FAIL",
                        "ranking_agreement": None,
                        "tolerance_violation_count": 0 if props_ok else 1,
                        "max_tolerance_ratio": None,
                        "notes": "; ".join(prop_issues) if prop_issues else "",
                    })

                if out_p != ref_bmout and out_p.exists():
                    out_p.unlink(missing_ok=True)
                del parsed
                gc.collect()

            if ref_bmout.exists():
                ref_bmout.unlink(missing_ok=True)
            in_p.unlink(missing_ok=True)

    if args.out_manifest:
        args.out_manifest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "manifest_version": "1.0.0",
            "numerical_contract_version": common.RESULTS_SCHEMA_VERSION,
            "generated_utc": now_utc,
            "note": "Traceable per-combination correctness admission records. has_formal_timing=false; not performance rankings.",
            "records": records,
        }
        args.out_manifest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {len(records)} eligibility records to {args.out_manifest}")

    bad = [r for r in records if r["correctness_status"] == "FAIL"]
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
