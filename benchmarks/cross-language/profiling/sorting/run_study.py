"""Orchestrator for controlled dual-toolchain indirect sorting experiments.

Runs:
  - correctness gate (edge cases + all sizes/distributions + Python reference rank check)
  - T1: 2 versions x 4 strategies x 2 sizes x 8 distributions x 10 paired rounds (1,280 procs)
  - T2: real TOPSIS score ranking-phase benchmark (scores loaded from BMSCR001 files)
  - M1: isolated Windows PeakWorkingSetSize / PeakPagefileUsage probes (1M, 3 dists, baseline+S1..S4)

Supports strict single-threaded serial execution, within-round deterministic randomization,
unique sample IDs, checkpointed JSONL resume, and SHA-256 provenance manifests.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent.parent
sys.path.insert(0, str(BENCH_ROOT / "timing"))
import mem_probe  # noqa: E402

STRATEGIES = ("s1", "s2", "s3", "s4")
T1_SIZES = (100_000, 1_000_000)
T1_DISTS = (
    "uniform_random",
    "descending",
    "ascending",
    "near_descending_1pct",
    "near_descending_5pct",
    "near_descending_10pct",
    "ties_heavy",
    "all_equal",
)
M1_DISTS = ("uniform_random", "near_descending_1pct", "ties_heavy")
M1_STRATEGIES = ("baseline", "s1", "s2", "s3", "s4")
VERIFY_SIZES = (0, 1, 2, 10, 255, 256, 257, 400, 10_000, 1_000_000)

SINGLE_THREAD_ENV = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "RAYON_NUM_THREADS": "1",
    "BLIS_NUM_THREADS": "1",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_done_ids(jsonl_path: Path) -> set[str]:
    done: set[str] = set()
    if not jsonl_path.exists():
        return done
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if rec.get("ok") is True and "sample_id" in rec:
                    done.add(str(rec["sample_id"]))
            except json.JSONDecodeError:
                continue
    return done


def append_jsonl(jsonl_path: Path, record: dict[str, Any]) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=False) + "\n")


def python_non_chaining_ranks(scores: list[float]) -> list[int]:
    n = len(scores)
    if n == 0:
        return []
    order = sorted(range(n), key=lambda i: (-scores[i], i))
    ranks = [0] * n
    leader = 0
    for k in range(n):
        if scores[order[leader]] - scores[order[k]] > 1e-12:
            leader = k
        ranks[order[k]] = leader + 1
    return ranks


def fnv_u64_list(xs: list[int]) -> str:
    h = 14695981039346656037
    mask = (1 << 64) - 1
    for x in xs:
        h = ((h ^ x) * 1099511628211) & mask
    return f"{h:016x}"


def run_child_json(cmd: list[str], env: dict[str, str], timeout_s: float = 120.0) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout_s)
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    payload: dict[str, Any] = {}
    if lines:
        try:
            payload = json.loads(lines[-1])
        except json.JSONDecodeError:
            payload = {"raw_stdout": lines[-1]}
    return proc.returncode, payload, proc.stderr.strip()[:400]


def make_child_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(SINGLE_THREAD_ENV)
    return env


def run_correctness_gate(bins: dict[str, Path], out_dir: Path) -> dict[str, Any]:
    env = make_child_env()
    results: list[dict[str, Any]] = []
    # Independent Python reference digests for edge cases (matching sorting_study.blood verify-edges)
    py_edges = {
        "n0_empty": [],
        "n1_single": [0.42],
        "n2_asc": [0.2, 0.8],
        "signed_zero_tiny": [0.0, -0.0, 0.5, -0.0, 0.0, 1.0, 1e-308, 5e-324, 0.0, -0.0],
        "non_chaining_ladder": [0.5 - k * 6e-13 for k in range(10)],
        "tie_boundary_1e12": [0.5, 0.5 - 5e-13, 0.5 - 1e-12, 0.5 - 1.0001e-12, 0.5 + 1e-12, 0.5],
    }
    py_edge_fnv = {k: fnv_u64_list(python_non_chaining_ranks(v)) for k, v in py_edges.items()}

    all_ok = True
    for ver, exe in bins.items():
        # 1. verify-edges
        proc = subprocess.run([str(exe), "--mode", "verify-edges"], env=env, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            all_ok = False
            results.append({"version": ver, "case": "verify-edges", "ok": False, "error": proc.stderr[:300]})
            continue
        for ln in proc.stdout.splitlines():
            ln = ln.strip()
            if not ln.startswith("{"):
                continue
            rec = json.loads(ln)
            lbl = rec["label"]
            py_match = rec["rank_fnv"] == py_edge_fnv.get(lbl)
            ok = bool(rec["all_ok"]) and py_match
            if not ok:
                all_ok = False
            rec["version"] = ver
            rec["py_ref_match"] = py_match
            rec["ok"] = ok
            results.append(rec)

        # 2. All sizes across key distributions
        for sz in VERIFY_SIZES:
            dists = ("uniform_random",) if sz == 1_000_000 else T1_DISTS
            if sz == 1_000_000:
                dists = ("uniform_random", "descending", "ascending", "near_descending_1pct", "ties_heavy", "all_equal")
            for dist in dists:
                if sz == 0 and dist != "uniform_random":
                    continue
                seed = 2026122700 + sz % 997
                rc, rec, err = run_child_json(
                    [str(exe), "--mode", "verify", "--n", str(sz), "--dist", dist, "--seed", str(seed)],
                    env=env,
                    timeout_s=120,
                )
                ok = rc == 0 and bool(rec.get("all_ok"))
                if not ok:
                    all_ok = False
                rec.update({"version": ver, "case": f"n={sz}/{dist}", "rc": rc, "ok": ok, "stderr": err})
                results.append(rec)

    summary = {"timestamp_utc": utc_now(), "all_ok": all_ok, "total_checks": len(results), "checks": results}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "correctness_gate.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def t1_seed(round_idx: int, n: int, dist: str) -> int:
    dist_idx = T1_DISTS.index(dist)
    size_tag = 1 if n == 100_000 else 2
    return 2026122711 + round_idx * 1009 + size_tag * 97 + dist_idx * 13


def run_t1(bins: dict[str, Path], out_dir: Path, rounds: int, versions: list[str], resume: bool = True) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "t1_samples.jsonl"
    done = load_done_ids(jsonl) if resume else set()
    if not resume and jsonl.exists():
        jsonl.unlink()

    completed = 0
    skipped_done = 0
    failed = 0
    t_start = time.perf_counter()

    for r in range(rounds):
        rng = random.Random(2026122799 + r)
        for n in T1_SIZES:
            warmup = 2 if n == 100_000 else 1
            for dist in T1_DISTS:
                repeats = (20 if n == 100_000 else 5) if dist in ("descending", "all_equal") else 1
                seed = t1_seed(r, n, dist)
                tasks = [(ver, strat) for ver in versions for strat in STRATEGIES]
                rng.shuffle(tasks)
                for order_pos, (ver, strat) in enumerate(tasks):
                    sid = f"T1|{ver}|{n}|{dist}|{strat}|r{r:02d}"
                    if sid in done:
                        skipped_done += 1
                        continue
                    exe = bins[ver]
                    cmd = [
                        str(exe),
                        "--mode", "bench",
                        "--strategy", strat,
                        "--n", str(n),
                        "--dist", dist,
                        "--seed", str(seed),
                        "--warmup", str(warmup),
                        "--repeats", str(repeats),
                    ]
                    rc, payload, err = run_child_json(cmd, env=env, timeout_s=120)
                    ok = rc == 0 and payload.get("ok") is True
                    rec = {
                        "sample_id": sid,
                        "experiment": "T1",
                        "timestamp_utc": utc_now(),
                        "version": ver,
                        "n": n,
                        "dist": dist,
                        "strategy": strat,
                        "round": r,
                        "exec_order_pos": order_pos,
                        "seed": seed,
                        "rc": rc,
                        "ok": ok,
                        "sort_ns_per_iter": (payload.get("sort_ns_total", 0) / repeats) if ok else None,
                        "repeats": repeats,
                        "warmup": warmup,
                        "adj_violations": payload.get("adj_violations"),
                        "adj_rate": (payload.get("adj_violations", 0) / (n - 1)) if (n > 1 and payload.get("adj_violations") is not None) else 0.0,
                        "branch": payload.get("branch"),
                        "stable": payload.get("stable"),
                        "order_sample_fnv": payload.get("order_sample_fnv"),
                        "first_idx": payload.get("first_idx"),
                        "last_idx": payload.get("last_idx"),
                        "stderr": err if not ok else "",
                    }
                    append_jsonl(jsonl, rec)
                    if ok:
                        completed += 1
                    else:
                        failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": str(jsonl),
    }


def run_t2(bins: dict[str, Path], score_specs: list[tuple[str, Path]], out_dir: Path, rounds: int, versions: list[str], resume: bool = True) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "t2_samples.jsonl"
    done = load_done_ids(jsonl) if resume else set()
    if not resume and jsonl.exists():
        jsonl.unlink()

    completed = 0
    skipped_done = 0
    failed = 0
    t_start = time.perf_counter()

    for r in range(rounds):
        rng = random.Random(2026122899 + r)
        for label, path in score_specs:
            # Read n from BMSCR001 header
            raw_hdr = path.read_bytes()[:16]
            if len(raw_hdr) < 16 or raw_hdr[:8] != b"BMSCR001":
                raise ValueError(f"Invalid BMSCR001 header: {path}")
            n = struct.unpack("<Q", raw_hdr[8:16])[0]
            warmup = 2 if n <= 100_000 else 1
            tasks = [(ver, strat) for ver in versions for strat in STRATEGIES]
            rng.shuffle(tasks)
            for order_pos, (ver, strat) in enumerate(tasks):
                sid = f"T2|{ver}|{n}|{label}|{strat}|r{r:02d}"
                if sid in done:
                    skipped_done += 1
                    continue
                cmd = [
                    str(bins[ver]),
                    "--mode", "bench",
                    "--strategy", strat,
                    "--input", str(path),
                    "--warmup", str(warmup),
                    "--repeats", "1",
                    "--with-ranks",
                ]
                rc, payload, err = run_child_json(cmd, env=env, timeout_s=120)
                ok = rc == 0 and payload.get("ok") is True
                rec = {
                    "sample_id": sid,
                    "experiment": "T2",
                    "timestamp_utc": utc_now(),
                    "version": ver,
                    "n": n,
                    "dist": label,
                    "input_file": path.name,
                    "strategy": strat,
                    "round": r,
                    "exec_order_pos": order_pos,
                    "rc": rc,
                    "ok": ok,
                    "sort_ns_per_iter": payload.get("sort_ns_total") if ok else None,
                    "rank_ns_per_iter": payload.get("rank_ns_total") if ok else None,
                    "total_rank_ns_per_iter": payload.get("total_rank_ns_total") if ok else None,
                    "repeats": 1,
                    "warmup": warmup,
                    "adj_violations": payload.get("adj_violations"),
                    "adj_rate": (payload.get("adj_violations", 0) / (n - 1)) if (n > 1 and payload.get("adj_violations") is not None) else 0.0,
                    "branch": payload.get("branch"),
                    "stable": payload.get("stable"),
                    "rank_fnv": payload.get("rank_fnv"),
                    "stderr": err if not ok else "",
                }
                append_jsonl(jsonl, rec)
                if ok:
                    completed += 1
                else:
                    failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": str(jsonl),
    }


def run_m1(bins: dict[str, Path], out_dir: Path, rounds: int, versions: list[str], resume: bool = True) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "m1_samples.jsonl"
    done = load_done_ids(jsonl) if resume else set()
    if not resume and jsonl.exists():
        jsonl.unlink()

    completed = 0
    skipped_done = 0
    failed = 0
    t_start = time.perf_counter()
    n = 1_000_000

    for r in range(rounds):
        rng = random.Random(2026122999 + r)
        for dist in M1_DISTS:
            seed = t1_seed(r, n, dist)
            tasks = [(ver, strat) for ver in versions for strat in M1_STRATEGIES]
            rng.shuffle(tasks)
            for order_pos, (ver, strat) in enumerate(tasks):
                sid = f"M1|{ver}|{n}|{dist}|{strat}|r{r:02d}"
                if sid in done:
                    skipped_done += 1
                    continue
                cmd = [
                    str(bins[ver]),
                    "--mode", "mem",
                    "--strategy", strat,
                    "--n", str(n),
                    "--dist", dist,
                    "--seed", str(seed),
                ]
                res = mem_probe.measure_command_peak_rss(cmd, env=env, timeout_s=120.0)
                tail = res.get("stdout_tail") or ""
                payload: dict[str, Any] = {}
                if tail.startswith("{"):
                    try:
                        payload = json.loads(tail)
                    except json.JSONDecodeError:
                        pass
                ok = res.get("status") == "ok" and payload.get("ok") is True
                rec = {
                    "sample_id": sid,
                    "experiment": "M1",
                    "timestamp_utc": utc_now(),
                    "version": ver,
                    "n": n,
                    "dist": dist,
                    "strategy": strat,
                    "round": r,
                    "exec_order_pos": order_pos,
                    "seed": seed,
                    "ok": ok,
                    "peak_rss_bytes": res.get("peak_rss_bytes"),
                    "peak_commit_bytes": res.get("peak_commit_bytes"),
                    "method": res.get("method"),
                    "commit_method": res.get("commit_method"),
                    "branch": payload.get("branch"),
                    "adj_violations": payload.get("adj_violations"),
                    "stderr": res.get("stderr_tail", "") if not ok else "",
                }
                append_jsonl(jsonl, rec)
                if ok:
                    completed += 1
                else:
                    failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": str(jsonl),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run controlled dual-toolchain sorting study.")
    parser.add_argument("--bin-023", type=Path, required=True)
    parser.add_argument("--bin-024", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--phase", choices=("all", "verify", "t1", "t2", "m1"), default="all")
    parser.add_argument("--t1-rounds", type=int, default=10)
    parser.add_argument("--t2-rounds", type=int, default=10)
    parser.add_argument("--m1-rounds", type=int, default=5)
    parser.add_argument("--t2-input", action="append", default=[], help="LABEL=PATH to BMSCR001 file")
    parser.add_argument("--no-resume", action="store_true")
    args = parser.parse_args()

    bins = {"0.0.23": args.bin_023, "0.0.24": args.bin_024}
    versions = ["0.0.23", "0.0.24"]
    args.out_dir.mkdir(parents=True, exist_ok=True)

    manifest = {
        "timestamp_utc": utc_now(),
        "source_sha256": file_sha256(HERE / "sorting_study.blood"),
        "binaries": {v: {"path": str(p), "sha256": file_sha256(p)} for v, p in bins.items()},
        "t1_rounds": args.t1_rounds,
        "t2_rounds": args.t2_rounds,
        "m1_rounds": args.m1_rounds,
        "t2_inputs": [],
    }
    score_specs: list[tuple[str, Path]] = []
    for spec in args.t2_input:
        label, path_str = spec.split("=", 1)
        p = Path(path_str)
        score_specs.append((label, p))
        manifest["t2_inputs"].append({"label": label, "name": p.name, "size": p.stat().st_size, "sha256": file_sha256(p)})

    (args.out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    resume = not args.no_resume
    report: dict[str, Any] = {}
    if args.phase in ("all", "verify"):
        vg = run_correctness_gate(bins, args.out_dir)
        report["verify"] = {"all_ok": vg["all_ok"], "total_checks": vg["total_checks"]}
        print(f"CORRECTNESS_GATE: all_ok={vg['all_ok']} total_checks={vg['total_checks']}", flush=True)
        if not vg["all_ok"]:
            raise SystemExit("Correctness gate failed; aborting timing experiments.")

    if args.phase in ("all", "t1"):
        r1 = run_t1(bins, args.out_dir, args.t1_rounds, versions, resume=resume)
        report["t1"] = r1
        print(f"T1_DONE: {r1}", flush=True)

    if args.phase in ("all", "t2") and score_specs:
        r2 = run_t2(bins, score_specs, args.out_dir, args.t2_rounds, versions, resume=resume)
        report["t2"] = r2
        print(f"T2_DONE: {r2}", flush=True)

    if args.phase in ("all", "m1"):
        rm = run_m1(bins, args.out_dir, args.m1_rounds, versions, resume=resume)
        report["m1"] = rm
        print(f"M1_DONE: {rm}", flush=True)

    (args.out_dir / f"run_summary_{args.phase}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
