"""PILOT-only timing driver for BloodModel M8C.3A (NOT a formal benchmark ranking).

Every record emitted carries ``run_phase = "PILOT"`` and is strictly excluded from
formal ranking eligibility by ``common.is_eligible_for_ranking()``.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "datasets"))
sys.path.insert(0, str(BENCH_ROOT / "verification"))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import generate  # noqa: E402
import mem_probe  # noqa: E402

SINGLE_THREAD_ENV = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "RAYON_NUM_THREADS": "1",
    "BLIS_NUM_THREADS": "1",
}


def bench_specs() -> list[tuple[str, str, list[str], list[str]]]:
    """Return ``(impl, track, bench_cmd_base, verify_cmd_base)``."""
    exe = ".exe" if sys.platform == "win32" else ""
    blood_bin = str(BENCH_ROOT / "impl" / "blood" / "target" / f"bm_blood{exe}")
    rust_bin = str(BENCH_ROOT / "impl" / "rust" / "target" / "release" / f"bm_rust{exe}")
    py = sys.executable
    return [
        ("bloodmodel", "b", [blood_bin, "--mode", "bench"], [blood_bin]),
        ("python_pure", "a", [py, str(HERE / "bench_python.py")], [py, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_pure", "b", [py, str(HERE / "bench_python.py")], [py, str(BENCH_ROOT / "impl" / "python" / "runner.py")]),
        ("python_numpy", "a", [py, str(HERE / "bench_numpy.py")], [py, str(BENCH_ROOT / "impl" / "numpy" / "runner.py")]),
        ("rust", "a", [rust_bin, "--mode", "bench"], [rust_bin]),
        ("rust", "b", [rust_bin, "--mode", "bench"], [rust_bin]),
    ]


def _summary_stats(xs: list[float]) -> dict[str, float]:
    s = sorted(xs)
    n = len(s)
    med = statistics.median(s)
    mean = statistics.fmean(s)
    stdev = statistics.stdev(s) if n >= 2 else 0.0
    q1 = statistics.quantiles(s, n=4, method="inclusive")[0] if n >= 2 else s[0]
    q3 = statistics.quantiles(s, n=4, method="inclusive")[2] if n >= 2 else s[0]
    mad = statistics.median([abs(x - med) for x in s])
    return {
        "median_ns": med,
        "min_ns": s[0],
        "max_ns": s[-1],
        "iqr_ns": q3 - q1,
        "mad_ns": mad,
        "stdev_ns": stdev,
        "cv": (stdev / mean) if mean > 0 else 0.0,
    }


def run_bench_cmd(
    cmd_base: list[str],
    track: str,
    input_path: Path,
    workload: str,
    *,
    warmup: int,
    batch: int,
    samples: int,
    target_ms: int,
    timeout_s: float = 30.0,
) -> dict[str, Any]:
    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)
    cmd = [
        *cmd_base,
        "--input",
        str(input_path),
        "--workload",
        workload,
        "--track",
        track,
        "--warmup",
        str(warmup),
        "--batch",
        str(batch),
        "--samples",
        str(samples),
        "--target-ms",
        str(target_ms),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout_s, check=False)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"Empty bench stdout: {cmd} stderr={proc.stderr}")
    data = json.loads(lines[-1])
    if proc.returncode != 0 or data.get("status") != "ok":
        raise RuntimeError(f"Bench failed: {data} stderr={proc.stderr}")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="Run M8C.3A PILOT timing study (72 combos).")
    parser.add_argument("--shapes", nargs="+", default=["XS", "S", "M"], choices=["XS", "S", "M", "W1"])
    parser.add_argument("--distribution", default="uniform", choices=["uniform", "partial_constant_cols"])
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--target-ms", type=int, default=120)
    parser.add_argument("--smoke", action="store_true", help="Fast CI smoke: XS entropy_topsis, 2 samples, 20ms target.")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args()

    shapes = ["XS"] if args.smoke else args.shapes
    workloads = ["entropy_topsis"] if args.smoke else ["normalize", "entropy_weights", "topsis", "entropy_topsis"]
    samples = 2 if args.smoke else args.samples
    target_ms = 20 if args.smoke else args.target_ms
    warmup = 1 if args.smoke else args.warmup

    specs = bench_specs()
    pilot_records: list[dict[str, Any]] = []
    dce_checks: list[dict[str, Any]] = []
    mem_checks: list[dict[str, Any]] = []
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    with tempfile.TemporaryDirectory(prefix="bm-pilot-") as td:
        td_path = Path(td)
        for sid in shapes:
            entry = generate.generate_dataset(sid, args.distribution, td_path)
            in_p = td_path / entry["file"]
            info = common.read_bmds(in_p)
            exp_fnv = common.fnv1a_f64_seq(info["values"])
            print(f"=== PILOT SHAPE {sid} ({entry['rows']}x{entry['cols']}, {args.distribution}) ===", flush=True)

            for wl in workloads:
                for impl, track, b_cmd, v_cmd in specs:
                    res = run_bench_cmd(
                        b_cmd, track, in_p, wl, warmup=warmup, batch=0, samples=samples, target_ms=target_ms
                    )
                    assert res["input_values_fnv1a64"] == exp_fnv, f"Input hash mismatch {impl}/{track}/{sid}/{wl}"
                    # Verify batch/per-iter arithmetic
                    for b_ns, i_ns in zip(res["batch_elapsed_ns"], res["time_per_iteration_ns"]):
                        calc = b_ns / res["batch_iterations_per_sample"]
                        assert abs(calc - i_ns) <= max(1.0, 1e-3 * calc), f"Batch arithmetic mismatch: {calc} vs {i_ns}"
                    # Verify checksum matches ordinary verify runner mode!
                    out_bm = td_path / f"{sid}_{impl}_{track}_{wl}.bmout"
                    v_proc = subprocess.run(
                        [*v_cmd, "--input", str(in_p), "--workload", wl, "--output", str(out_bm), "--track", track],
                        capture_output=True, text=True, check=False,
                    )
                    v_meta = json.loads([ln for ln in v_proc.stdout.splitlines() if ln.strip()][-1])
                    assert v_meta["status"] == "ok", f"Verify failed: {v_meta}"
                    checksum_match = v_meta["checksum_u64"] == res["checksum_u64"]
                    assert checksum_match, f"Bench/verify checksum mismatch {impl}/{track}/{sid}/{wl}: {res['checksum_u64']} vs {v_meta['checksum_u64']}"
                    out_bm.unlink(missing_ok=True)

                    stats = _summary_stats(res["time_per_iteration_ns"])
                    timer_oh = (
                        res["empty_loop_ns_per_iter"] / stats["median_ns"] if stats["median_ns"] > 0 else math.inf
                    )
                    print(
                        f"  {impl:12s}/{track} | {wl:15s} | batch={res['batch_iterations_per_sample']:6d} | "
                        f"med={stats['median_ns']:10.1f} ns | cv={stats['cv']:.3f} | oh={timer_oh:.4f} | chk=OK",
                        flush=True,
                    )
                    pilot_records.append(
                        {
                            "run_phase": "PILOT",
                            "is_formal_ranking": False,
                            "timestamp_utc": now_utc,
                            "implementation": impl,
                            "track": res["track"],
                            "implementation_version": res["implementation_version"],
                            "shape_id": sid,
                            "dataset_id": entry["dataset_id"],
                            "dataset_sha256": entry["file_sha256"],
                            "rows": entry["rows"],
                            "cols": entry["cols"],
                            "distribution": args.distribution,
                            "workload": wl,
                            "measurement_scope": res["measurement_scope"],
                            "timer_source": res["timer_source"],
                            "warmup_iterations": res["warmup_iterations"],
                            "calibration_iterations": res["calibration_iterations"],
                            "batch_iterations_per_sample": res["batch_iterations_per_sample"],
                            "sample_count": res["sample_count"],
                            "empty_loop_ns_per_iter": res["empty_loop_ns_per_iter"],
                            "batch_elapsed_ns": res["batch_elapsed_ns"],
                            "time_per_iteration_ns": res["time_per_iteration_ns"],
                            "checksum_u64": res["checksum_u64"],
                            "verify_checksum_match": checksum_match,
                            "sink_guard": res["sink_guard"],
                            "timer_overhead_ratio": timer_oh,
                            "diagnostics": stats,
                            "thread_env": SINGLE_THREAD_ENV,
                        }
                    )

        if not args.smoke:
            # DCE 2x batch linearity check on S (100x10) entropy_topsis
            print("=== DCE 2x BATCH LINEARITY CHECK (S 100x10, entropy_topsis) ===", flush=True)
            s_entry = generate.generate_dataset("S", "uniform", td_path)
            s_in = td_path / s_entry["file"]
            for impl, track, b_cmd, _ in specs:
                r1 = run_bench_cmd(b_cmd, track, s_in, "entropy_topsis", warmup=2, batch=0, samples=3, target_ms=80)
                b1 = r1["batch_iterations_per_sample"]
                r2 = run_bench_cmd(b_cmd, track, s_in, "entropy_topsis", warmup=2, batch=b1 * 2, samples=3, target_ms=80)
                med1 = statistics.median(r1["batch_elapsed_ns"])
                med2 = statistics.median(r2["batch_elapsed_ns"])
                ratio = med2 / med1 if med1 > 0 else 0.0
                ok = 1.6 <= ratio <= 2.4
                print(f"  {impl:12s}/{track}: batch={b1}->{b1*2} | med={med1/1e6:.1f}ms->{med2/1e6:.1f}ms | ratio={ratio:.2f} | ok={ok}", flush=True)
                dce_checks.append({
                    "implementation": impl,
                    "track": track,
                    "batch_1x": b1,
                    "batch_2x": b1 * 2,
                    "median_batch_1x_ns": med1,
                    "median_batch_2x_ns": med2,
                    "ratio_2x_over_1x": ratio,
                    "linear_ok": ok,
                })

            # Separate Peak RSS probe on M (1000x20) entropy_topsis (1 sample, separate process)
            print("=== PEAK RSS PROBE (M 1000x20, entropy_topsis, separate from timing) ===", flush=True)
            m_entry = generate.generate_dataset("M", "uniform", td_path)
            m_in = td_path / m_entry["file"]
            for impl, track, b_cmd, _ in specs:
                cmd = [*b_cmd, "--input", str(m_in), "--workload", "entropy_topsis", "--track", track, "--warmup", "1", "--batch", "1", "--samples", "1"]
                mp = mem_probe.measure_command_peak_rss(cmd, env=SINGLE_THREAD_ENV, timeout_s=30.0)
                print(f"  {impl:12s}/{track}: peak_rss_bytes={mp['peak_rss_bytes']} method={mp['method']} status={mp['status']}", flush=True)
                mem_checks.append({"implementation": impl, "track": track, "shape_id": "M", "workload": "entropy_topsis", **mp})

    payload = {
        "run_phase": "PILOT",
        "is_formal_ranking": False,
        "generated_utc": now_utc,
        "note": "M8C.3A PILOT study strictly for harness/calibration/noise diagnostics. Excluded from formal rankings.",
        "combo_count": len(pilot_records),
        "thread_env": SINGLE_THREAD_ENV,
        "records": pilot_records,
        "dce_2x_checks": dce_checks,
        "peak_rss_probes": mem_checks,
    }
    if args.out_json:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote PILOT data ({len(pilot_records)} combos) to {args.out_json}")
    print(f"PILOT_COMPLETE: {len(pilot_records)} combos verified.")


if __name__ == "__main__":
    main()
