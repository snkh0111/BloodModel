"""In-memory timing harness for vectorized NumPy (Track A).

Directly imports ``impl/numpy/runner.py`` compute functions (zero duplicated math).
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "impl" / "numpy"))

import common  # noqa: E402
import runner as np_runner  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="NumPy in-memory timing harness (Track A).")
    parser.add_argument("--mode", choices=("bench", "init-only", "load-only"), default="bench")
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--workload", choices=("normalize", "entropy_weights", "topsis", "entropy_topsis"), default="entropy_topsis")
    parser.add_argument("--track", choices=("a", "b"), default="a")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--batch", type=int, default=0)
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--target-ms", type=int, default=150)
    parser.add_argument("--max-batch", type=int, default=1_000_000)
    args = parser.parse_args()

    if args.track == "b":
        print(json.dumps({"mode": args.mode, "implementation": "python_numpy", "status": "error", "error_category": "Unsupported", "error_message": "NumPy implements Track A only."}))
        raise SystemExit(1)

    np_ver = importlib.metadata.version("numpy")
    if args.mode == "init-only":
        print(
            json.dumps(
                {
                    "mode": "init-only",
                    "implementation": "python_numpy",
                    "track": "track_a_math_equiv",
                    "implementation_version": f"numpy-{np_ver}",
                    "status": "ok",
                }
            )
        )
        return
    if args.input is None:
        raise SystemExit("--input is required unless --mode init-only")

    scope = "end_to_end" if args.workload == "entropy_topsis" else "validated_api_call"
    t_load0 = time.perf_counter_ns()
    rows, cols, values, raw_weights, dirs, bytes_read, in_hash = np_runner._read_bmds_np(args.input)
    load_dt = time.perf_counter_ns() - t_load0
    if args.mode == "load-only":
        print(
            json.dumps(
                {
                    "mode": "load-only",
                    "implementation": "python_numpy",
                    "track": "track_a_math_equiv",
                    "implementation_version": f"numpy-{np_ver}",
                    "rows": rows,
                    "cols": cols,
                    "input_bytes_read": bytes_read,
                    "input_values_fnv1a64": in_hash,
                    "load_elapsed_ns": load_dt,
                    "status": "ok",
                }
            )
        )
        return
    z_pre = np_runner._normalize(values, dirs) if args.workload in ("entropy_weights", "topsis") else None

    def run_iter() -> int:
        if args.workload == "normalize":
            z, _, _, _ = np_runner._normalize(values, dirs)
            return int(z.ravel().view(np.uint64)[0])
        if args.workload == "entropy_weights":
            assert z_pre is not None
            z, const, _, _ = z_pre
            e, w = np_runner._entropy_weights(z, const)
            return int(w.view(np.uint64)[0]) ^ int(e.view(np.uint64)[0])
        if args.workload == "topsis":
            assert z_pre is not None
            z, const, nlo, nhi = z_pre
            _, _, _, sc, rk = np_runner._topsis(z, const, nlo, nhi, raw_weights)
            return int(sc.view(np.uint64)[0]) ^ int(rk[0])
        z, const, nlo, nhi = np_runner._normalize(values, dirs)
        _, ew = np_runner._entropy_weights(z, const)
        _, _, _, sc, rk = np_runner._topsis(z, const, nlo, nhi, ew)
        return int(sc.view(np.uint64)[0]) ^ int(rk[0])

    # Post-computation verification hash ONCE outside timed loops
    if args.workload == "normalize":
        z, const, _, _ = np_runner._normalize(values, dirs)
        checksum = common.compute_bmout_checksum(3, rows, cols, normalized_values=z.ravel(), constant_mask=const)
    elif args.workload == "entropy_weights":
        assert z_pre is not None
        z, const, _, _ = z_pre
        e, w = np_runner._entropy_weights(z, const)
        checksum = common.compute_bmout_checksum(12, rows, cols, entropy=e, weights=w)
    elif args.workload == "topsis":
        assert z_pre is not None
        z, const, nlo, nhi = z_pre
        w, dp, dm, sc, rk = np_runner._topsis(z, const, nlo, nhi, raw_weights)
        checksum = common.compute_bmout_checksum(248, rows, cols, weights=w, d_plus=dp, d_minus=dm, scores=sc, ranks=rk)
    else:
        z, const, nlo, nhi = np_runner._normalize(values, dirs)
        e, ew = np_runner._entropy_weights(z, const)
        w, dp, dm, sc, rk = np_runner._topsis(z, const, nlo, nhi, ew)
        checksum = common.compute_bmout_checksum(255, rows, cols, normalized_values=z.ravel(), constant_mask=const, entropy=e, weights=w, d_plus=dp, d_minus=dm, scores=sc, ranks=rk)

    sink = 0
    for _ in range(args.warmup):
        sink ^= run_iter()

    e_t0 = time.perf_counter_ns()
    e_sink = 0
    for k in range(10_000):
        e_sink ^= k
    empty_ns = (time.perf_counter_ns() - e_t0) / 10_000.0

    batch = args.batch
    calib_iters = 0
    if batch == 0:
        target_ns = args.target_ms * 1_000_000
        probe = 1
        while True:
            t0 = time.perf_counter_ns()
            for _ in range(probe):
                sink ^= run_iter()
            dt = time.perf_counter_ns() - t0
            calib_iters += probe
            if dt >= target_ns or probe >= args.max_batch:
                batch = probe
                break
            if dt < 1_000_000:
                probe = min(probe * 10, args.max_batch)
            else:
                est = int(math.ceil((target_ns / dt) * probe))
                batch = min(max(est, probe + 1), args.max_batch)
                break
    batch = max(1, batch)

    batch_ns: list[int] = []
    iter_ns: list[float] = []
    for _ in range(args.samples):
        t0 = time.perf_counter_ns()
        for _ in range(batch):
            sink ^= run_iter()
        dt = time.perf_counter_ns() - t0
        batch_ns.append(dt)
        iter_ns.append(dt / batch)

    print(
        json.dumps(
            {
                "mode": "bench",
                "implementation": "python_numpy",
                "track": "track_a_math_equiv",
                "implementation_version": f"numpy-{np_ver}",
                "workload": args.workload,
                "measurement_scope": scope,
                "rows": rows,
                "cols": cols,
                "input_bytes_read": bytes_read,
                "input_values_fnv1a64": in_hash,
                "timer_source": "time.perf_counter_ns",
                "warmup_iterations": args.warmup,
                "calibration_iterations": calib_iters,
                "batch_iterations_per_sample": batch,
                "sample_count": args.samples,
                "empty_loop_ns_per_iter": round(empty_ns, 3),
                "batch_elapsed_ns": batch_ns,
                "time_per_iteration_ns": [round(x, 3) for x in iter_ns],
                "checksum_u64": f"{checksum:016x}",
                "sink_guard": f"{(sink & 0xFFFFFFFFFFFFFFFF):016x}",
                "status": "ok",
                "error_category": None,
                "error_message": None,
            }
        )
    )


if __name__ == "__main__":
    main()
