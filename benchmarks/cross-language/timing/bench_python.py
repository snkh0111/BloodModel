"""In-memory timing harness for Pure Python (Track A & B).

Directly imports ``impl/python/runner.py`` compute functions (zero duplicated math).
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import sys
import time

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "impl" / "python"))

import common  # noqa: E402
import runner as py_runner  # noqa: E402

_PACK_D = struct.Struct("<d").pack
_UNPACK_Q = struct.Struct("<Q").unpack


def _f64_bits(x: float) -> int:
    return _UNPACK_Q(_PACK_D(x))[0]


def main() -> None:
    parser = argparse.ArgumentParser(description="Pure Python in-memory timing harness.")
    parser.add_argument("--mode", choices=("bench", "init-only", "load-only"), default="bench")
    parser.add_argument("--input", type=Path, default=None)
    parser.add_argument("--workload", choices=("normalize", "entropy_weights", "topsis", "entropy_topsis"), default="entropy_topsis")
    parser.add_argument("--track", choices=("a", "b"), default="b")
    parser.add_argument("--warmup", type=int, default=3)
    parser.add_argument("--batch", type=int, default=0)
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument("--target-ms", type=int, default=150)
    parser.add_argument("--max-batch", type=int, default=1_000_000)
    args = parser.parse_args()

    track_b = args.track == "b"
    track_name = "track_b_numerically_matched" if track_b else "track_a_math_equiv"
    if args.mode == "init-only":
        print(
            json.dumps(
                {
                    "mode": "init-only",
                    "implementation": "python_pure",
                    "track": track_name,
                    "implementation_version": f"python-{sys.version.split()[0]}",
                    "status": "ok",
                }
            )
        )
        return
    if args.input is None:
        raise SystemExit("--input is required unless --mode init-only")
    scope = "end_to_end" if args.workload == "entropy_topsis" else "validated_api_call"

    t_load0 = time.perf_counter_ns()
    rows, cols, values, raw_weights, dirs, bytes_read, in_hash = py_runner._read_bmds_array(args.input)
    load_dt = time.perf_counter_ns() - t_load0
    if args.mode == "load-only":
        print(
            json.dumps(
                {
                    "mode": "load-only",
                    "implementation": "python_pure",
                    "track": track_name,
                    "implementation_version": f"python-{sys.version.split()[0]}",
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
    z_pre = py_runner._normalize(rows, cols, values, dirs) if args.workload in ("entropy_weights", "topsis") else None

    def run_iter() -> int:
        if args.workload == "normalize":
            z, _, _, _ = py_runner._normalize(rows, cols, values, dirs)
            return _f64_bits(z[0])
        if args.workload == "entropy_weights":
            assert z_pre is not None
            z, const, _, hi_v = z_pre
            e, w = py_runner._entropy_weights_track_b(rows, cols, z, const, hi_v) if track_b else py_runner._entropy_weights_track_a(rows, cols, z, const)
            return _f64_bits(w[0]) ^ _f64_bits(e[0])
        if args.workload == "topsis":
            assert z_pre is not None
            z, const, lo_v, hi_v = z_pre
            _, _, _, sc, rk = py_runner._topsis(rows, cols, z, const, lo_v, hi_v, raw_weights, track_b)
            return _f64_bits(sc[0]) ^ int(rk[0])
        z, const, lo_v, hi_v = py_runner._normalize(rows, cols, values, dirs)
        _, ew = py_runner._entropy_weights_track_b(rows, cols, z, const, hi_v) if track_b else py_runner._entropy_weights_track_a(rows, cols, z, const)
        _, _, _, sc, rk = py_runner._topsis(rows, cols, z, const, lo_v, hi_v, ew, track_b)
        return _f64_bits(sc[0]) ^ int(rk[0])

    # Post-computation verification hash ONCE outside timed loops
    if args.workload == "normalize":
        z, const, _, _ = py_runner._normalize(rows, cols, values, dirs)
        checksum = common.compute_bmout_checksum(3, rows, cols, normalized_values=z, constant_mask=const)
    elif args.workload == "entropy_weights":
        assert z_pre is not None
        z, const, _, hi_v = z_pre
        e, w = py_runner._entropy_weights_track_b(rows, cols, z, const, hi_v) if track_b else py_runner._entropy_weights_track_a(rows, cols, z, const)
        checksum = common.compute_bmout_checksum(12, rows, cols, entropy=e, weights=w)
    elif args.workload == "topsis":
        assert z_pre is not None
        z, const, lo_v, hi_v = z_pre
        w, dp, dm, sc, rk = py_runner._topsis(rows, cols, z, const, lo_v, hi_v, raw_weights, track_b)
        checksum = common.compute_bmout_checksum(248, rows, cols, weights=w, d_plus=dp, d_minus=dm, scores=sc, ranks=rk)
    else:
        z, const, lo_v, hi_v = py_runner._normalize(rows, cols, values, dirs)
        e, ew = py_runner._entropy_weights_track_b(rows, cols, z, const, hi_v) if track_b else py_runner._entropy_weights_track_a(rows, cols, z, const)
        w, dp, dm, sc, rk = py_runner._topsis(rows, cols, z, const, lo_v, hi_v, ew, track_b)
        checksum = common.compute_bmout_checksum(255, rows, cols, normalized_values=z, constant_mask=const, entropy=e, weights=w, d_plus=dp, d_minus=dm, scores=sc, ranks=rk)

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
                "implementation": "python_pure",
                "track": track_name,
                "implementation_version": f"python-{sys.version.split()[0]}",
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
