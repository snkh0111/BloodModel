"""Controlled Windows profiling orchestrator for P1 (phase breakdown), P2 (isolated ranking),
P3 (sorting scaling & distributions), and P5 (minimal reproduction, unpinned & pinned).

Strictly read-only with respect to production packages/ and historical raw datasets.
Saves all outputs under ``--out-dir`` (gitignored raw directory).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import time
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
for _p in (BENCH_ROOT / "timing", BENCH_ROOT / "analysis", BENCH_ROOT / "harness", HERE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import common  # noqa: E402
import formal_runner  # noqa: E402
import gen_scores  # noqa: E402
import replication_stats as rs  # noqa: E402
import stats as stats_mod  # noqa: E402
import win_affinity  # noqa: E402

SINGLE_THREAD_ENV = dict(formal_runner.SINGLE_THREAD_ENV)
SHAPES_10M = ("XL", "XXL", "ISO3", "W3")
SHAPE_FILES = {
    "XL": "xl_100000x100_uniform.bmb",
    "XXL": "xxl_1000000x10_uniform.bmb",
    "ISO3": "iso3_10000x1000_uniform.bmb",
    "W3": "w3_1000x10000_uniform.bmb",
}
P3_SIZES = (1000, 10000, 100000, 250000, 500000, 1000000)
P3_DISTS = ("random", "sorted_desc", "sorted_asc", "many_dups", "nearly_sorted")
BLOOD_VARIANTS = ("direct", "direct_asc_builtin", "index", "index_unstable", "record", "rank_scan")
RUST_VARIANTS = ("direct", "index", "record", "rank_scan")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_json(cmd: list[str], env: dict[str, str], timeout_s: float = 120.0, affinity_mask: int | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    rc, out, err, wall_ns, aff = win_affinity.run_subprocess_with_affinity(cmd, env=env, timeout_s=timeout_s, affinity_mask=affinity_mask)
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    if rc != 0 or not lines:
        raise RuntimeError(f"Command failed rc={rc} cmd={cmd} stderr={err} stdout={out[-400:]}")
    data = json.loads(lines[-1])
    data["subprocess_wall_ns"] = wall_ns
    return data, aff


def _summary_ns(vals: list[float]) -> dict[str, Any]:
    return stats_mod.descriptive_stats(vals)


def _batch_for_size(n: int) -> int:
    if n <= 1000:
        return 200
    if n <= 10000:
        return 20
    if n <= 100000:
        return 3
    return 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Run P1/P2/P3/P5 profiling experiments.")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--datasets-dir", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=2026122607)
    parser.add_argument("--prefer-core", type=int, default=2)
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    ds_dir: Path = args.datasets_dir
    bin_dir = out_dir / "bin"
    scores_dir = out_dir / "scores_inputs"
    scores_dir.mkdir(parents=True, exist_ok=True)

    blood_prof = bin_dir / "profile_topsis_blood.exe"
    rust_prof = out_dir / "rust_target" / "release" / "bm_profile_rust.exe"
    blood_min = bin_dir / "min_sort_repro_blood.exe"
    rust_min = bin_dir / "min_sort_repro_rust.exe"
    prod_blood = BENCH_ROOT / "impl" / "blood" / "target" / "bm_blood.exe"

    import os
    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)
    topo = win_affinity.probe_cpu_topology()
    pin_target = win_affinity.select_pin_target(topo, prefer_physical_core_index=args.prefer_core)

    # Record environment + binary hashes + dataset hashes
    ds_hashes = {}
    for sid, fname in SHAPE_FILES.items():
        p = ds_dir / fname
        ds_hashes[sid] = {"file": fname, "size_bytes": p.stat().st_size, "sha256": common.sha256_file(p)}

    build_manifest = {
        "generated_utc": _utc_now(),
        "binaries": {
            k: {"size_bytes": p.stat().st_size, "sha256": common.sha256_file(p)}
            for k, p in (
                ("profile_topsis_blood", blood_prof),
                ("bm_profile_rust", rust_prof),
                ("min_sort_repro_blood", blood_min),
                ("min_sort_repro_rust", rust_min),
                ("production_bm_blood", prod_blood),
            )
        },
        "datasets": ds_hashes,
        "thread_env": SINGLE_THREAD_ENV,
        "cpu_topology": {
            "physical_cores": topo.get("physical_cores"),
            "logical_processors": topo.get("logical_processors"),
            "hybrid_pe_detected": topo.get("hybrid_pe_detected"),
        },
        "pin_target": pin_target,
    }
    formal_runner.write_utf8_lf_bytes(out_dir / "build_manifest.json", json.dumps(build_manifest, indent=2) + "\n")

    # ---------------- P1: Full TOPSIS phase profiling (4 10M shapes x 2 impls x 10 rounds) ----------------
    print("=== P1: Full TOPSIS Phase Profiling (4 shapes x 2 impls x 10 rounds) ===", flush=True)
    p1_rows: list[dict[str, Any]] = []
    prod_checksums: dict[str, str] = {}
    # Verify against production bm_blood.exe checksum for all 4 10M shapes!
    for sid in SHAPES_10M:
        bmb = ds_dir / SHAPE_FILES[sid]
        tmp_out = out_dir / f"_prod_check_{sid}.bmout"
        prod_d, _ = _run_json([str(prod_blood), "--mode", "verify", "--input", str(bmb), "--output", str(tmp_out), "--workload", "topsis", "--dataset-id", sid], env)
        prod_checksums[sid] = prod_d["checksum_u64"]
        if sid != "XXL":
            tmp_out.unlink(missing_ok=True)
        else:
            # Extract real XXL TOPSIS scores for P2!
            xxl_scores_p = scores_dir / "real_xxl_topsis_scores.bmscr"
            info = gen_scores.extract_scores_from_bmout(tmp_out, xxl_scores_p)
            tmp_out.unlink(missing_ok=True)
            print(f"  [REAL SCORES EXTRACTED] XXL n={info['rows']} sha256={info['output_sha256']}", flush=True)

    for sid in SHAPES_10M:
        bmb = ds_dir / SHAPE_FILES[sid]
        for rnd in range(args.rounds):
            order = formal_runner.deterministic_shuffle(["bloodmodel_b", "rust_b"], args.seed + 1, f"P1|{sid}|r{rnd}")
            for pos, rk in enumerate(order):
                exe = blood_prof if rk == "bloodmodel_b" else rust_prof
                d, _ = _run_json([str(exe), "--mode", "topsis-phases", "--input", str(bmb), "--warmup", "1"], env)
                if d["checksum_u64"] != prod_checksums[sid]:
                    raise RuntimeError(f"Checksum mismatch P1 {sid} {rk}: {d['checksum_u64']} != {prod_checksums[sid]}")
                d["shape_id"] = sid
                d["round"] = rnd
                d["order_in_round"] = pos
                d["timestamp_utc"] = _utc_now()
                d["matches_production_checksum"] = True
                p1_rows.append(d)
            b_r = next(x for x in p1_rows[-2:] if x["impl"] == "bloodmodel_b")
            r_r = next(x for x in p1_rows[-2:] if x["impl"] == "rust_b")
            print(f"  [P1 {sid} r{rnd}] Blood sort={b_r['phase_e_sort_ns']/1e6:.2f}ms/tot={b_r['phases_sum_ns']/1e6:.2f}ms | Rust sort={r_r['phase_e_sort_ns']/1e6:.2f}ms/tot={r_r['phases_sum_ns']/1e6:.2f}ms", flush=True)

    formal_runner.write_utf8_lf_bytes(out_dir / "phase_timings.json", json.dumps({"generated_utc": _utc_now(), "rounds": args.rounds, "production_checksums": prod_checksums, "records": p1_rows}, indent=2) + "\n")

    # ---------------- P2: Isolated ranking path on real XXL TOPSIS scores ----------------
    print("=== P2: Isolated Ranking on Real XXL TOPSIS Scores ===", flush=True)
    xxl_scores_p = scores_dir / "real_xxl_topsis_scores.bmscr"
    xxl_scores_sha = common.sha256_file(xxl_scores_p)
    p2_rows: list[dict[str, Any]] = []
    for rnd in range(args.rounds):
        order = formal_runner.deterministic_shuffle(["bloodmodel_b", "rust_b"], args.seed + 2, f"P2|r{rnd}")
        for pos, rk in enumerate(order):
            exe = blood_prof if rk == "bloodmodel_b" else rust_prof
            d, _ = _run_json([str(exe), "--mode", "rank-only", "--input", str(xxl_scores_p), "--warmup", "1"], env)
            if not (d["monotonic_ok"] and d["perm_ok"]):
                raise RuntimeError(f"P2 correctness failure {rk} r{rnd}: {d}")
            d["round"] = rnd
            d["order_in_round"] = pos
            d["scores_sha256"] = xxl_scores_sha
            d["timestamp_utc"] = _utc_now()
            p2_rows.append(d)
    # Check Blood vs Rust rank checksum equality
    b_cs = {x["rank_checksum_u64"] for x in p2_rows if x["impl"] == "bloodmodel_b"}
    r_cs = {x["rank_checksum_u64"] for x in p2_rows if x["impl"] == "rust_b"}
    if b_cs != r_cs or len(b_cs) != 1:
        raise RuntimeError(f"P2 rank checksum mismatch Blood={b_cs} Rust={r_cs}")
    print(f"  [P2 OK] Blood & Rust rank checksum IDENTICAL: {next(iter(b_cs))}", flush=True)
    formal_runner.write_utf8_lf_bytes(out_dir / "ranking_timings.json", json.dumps({"generated_utc": _utc_now(), "scores_sha256": xxl_scores_sha, "rounds": args.rounds, "records": p2_rows}, indent=2) + "\n")

    # ---------------- P3: Sorting scaling & distributions ----------------
    print("=== P3: Sorting Scaling & Distributions ===", flush=True)
    score_files: dict[tuple[int, str], dict[str, Any]] = {}
    for n in P3_SIZES:
        dists = P3_DISTS if n in (100000, 1000000) else ("random",)
        for dist in dists:
            fp = scores_dir / f"scores_{dist}_{n}.bmscr"
            if not fp.exists():
                vals = gen_scores.generate_scores(n, dist, seed=2026122606)
                sha = gen_scores.write_bmscr(fp, vals)
            else:
                sha = common.sha256_file(fp)
            score_files[(n, dist)] = {"path": str(fp), "sha256": sha}

    p3_rows: list[dict[str, Any]] = []
    # Random scaling across all 6 sizes for all variants (10 rounds)
    for n in P3_SIZES:
        fp = Path(score_files[(n, "random")]["path"])
        sha = score_files[(n, "random")]["sha256"]
        batch = _batch_for_size(n)
        tasks = [("bloodmodel_b", v) for v in BLOOD_VARIANTS] + [("rust_b", v) for v in RUST_VARIANTS]
        for rnd in range(args.rounds):
            ordered = formal_runner.deterministic_shuffle([f"{a}:{b}" for a, b in tasks], args.seed + 3, f"P3|random|{n}|r{rnd}")
            for pos, tok in enumerate(ordered):
                rk, var = tok.split(":", 1)
                exe = blood_prof if rk == "bloodmodel_b" else rust_prof
                d, _ = _run_json([str(exe), "--mode", "sort-scaling", "--input", str(fp), "--variant", var, "--warmup", "1", "--batch", str(batch)], env)
                if not d["ok"]:
                    raise RuntimeError(f"P3 failed random n={n} {rk}:{var}")
                d["dist"] = "random"
                d["round"] = rnd
                d["order_in_round"] = pos
                d["input_sha256"] = sha
                p3_rows.append(d)
        print(f"  [P3 random n={n}] done ({len(tasks)}x{args.rounds} runs, batch={batch})", flush=True)

    # Extra distributions at n=100k and n=1M for core variants (index, index_unstable, direct, direct_asc_builtin, record)
    for n in (100000, 1000000):
        batch = _batch_for_size(n)
        for dist in ("sorted_desc", "sorted_asc", "many_dups", "nearly_sorted"):
            fp = Path(score_files[(n, dist)]["path"])
            sha = score_files[(n, dist)]["sha256"]
            tasks = [("bloodmodel_b", "index"), ("bloodmodel_b", "index_unstable"), ("bloodmodel_b", "direct"), ("bloodmodel_b", "direct_asc_builtin"), ("bloodmodel_b", "record"), ("rust_b", "index"), ("rust_b", "direct"), ("rust_b", "record")]
            for rnd in range(args.rounds):
                ordered = formal_runner.deterministic_shuffle([f"{a}:{b}" for a, b in tasks], args.seed + 4, f"P3|{dist}|{n}|r{rnd}")
                for pos, tok in enumerate(ordered):
                    rk, var = tok.split(":", 1)
                    exe = blood_prof if rk == "bloodmodel_b" else rust_prof
                    d, _ = _run_json([str(exe), "--mode", "sort-scaling", "--input", str(fp), "--variant", var, "--warmup", "1", "--batch", str(batch)], env)
                    if not d["ok"]:
                        raise RuntimeError(f"P3 failed {dist} n={n} {rk}:{var}")
                    d["dist"] = dist
                    d["round"] = rnd
                    d["order_in_round"] = pos
                    d["input_sha256"] = sha
                    p3_rows.append(d)
            print(f"  [P3 {dist} n={n}] done ({len(tasks)}x{args.rounds} runs)", flush=True)

    # Also run P3 real_xxl_topsis_scores across all Blood variants + Rust variants!
    tasks_real = [("bloodmodel_b", v) for v in BLOOD_VARIANTS] + [("rust_b", v) for v in RUST_VARIANTS]
    for rnd in range(args.rounds):
        ordered = formal_runner.deterministic_shuffle([f"{a}:{b}" for a, b in tasks_real], args.seed + 5, f"P3|real_xxl|r{rnd}")
        for pos, tok in enumerate(ordered):
            rk, var = tok.split(":", 1)
            exe = blood_prof if rk == "bloodmodel_b" else rust_prof
            d, _ = _run_json([str(exe), "--mode", "sort-scaling", "--input", str(xxl_scores_p), "--variant", var, "--warmup", "1", "--batch", "1"], env)
            if not d["ok"]:
                raise RuntimeError(f"P3 failed real_xxl {rk}:{var}")
            d["dist"] = "real_xxl_topsis"
            d["round"] = rnd
            d["order_in_round"] = pos
            d["input_sha256"] = xxl_scores_sha
            p3_rows.append(d)
    print(f"  [P3 real_xxl_topsis n=1000000] done ({len(tasks_real)}x{args.rounds} runs)", flush=True)
    formal_runner.write_utf8_lf_bytes(out_dir / "sorting_scaling.json", json.dumps({"generated_utc": _utc_now(), "rounds": args.rounds, "records": p3_rows}, indent=2) + "\n")

    # ---------------- P5: Minimal Reproduction (unpinned + pinned sensitivity) ----------------
    print("=== P5: Minimal Reproduction (n=1,000,000, unpinned & pinned) ===", flush=True)
    p5_rows: list[dict[str, Any]] = []
    for mode_name, mask in (("unpinned", None), ("pinned", pin_target.get("affinity_mask_int"))):
        for rnd in range(args.rounds):
            ordered = formal_runner.deterministic_shuffle(["blood", "rust"], args.seed + 6, f"P5|{mode_name}|r{rnd}")
            for pos, lang in enumerate(ordered):
                exe = blood_min if lang == "blood" else rust_min
                d, aff = _run_json([str(exe), "--n", "1000000", "--warmup", "1"], env, affinity_mask=mask)
                if not d["ok"]:
                    raise RuntimeError(f"P5 failed {mode_name} {lang} r{rnd}")
                d["affinity_mode"] = mode_name
                d["affinity_evidence"] = aff
                d["round"] = rnd
                d["order_in_round"] = pos
                p5_rows.append(d)
    # Verify exact first/last index agreement across all runs
    fset = {(r["first_idx"], r["last_idx"]) for r in p5_rows}
    if len(fset) != 1:
        raise RuntimeError(f"P5 index agreement mismatch: {fset}")
    print(f"  [P5 OK] first/last index identical across all 40 runs: {next(iter(fset))}", flush=True)
    formal_runner.write_utf8_lf_bytes(out_dir / "min_repro_timings.json", json.dumps({"generated_utc": _utc_now(), "rounds": args.rounds, "records": p5_rows}, indent=2) + "\n")

    print("ALL_PROFILING_DONE", flush=True)


if __name__ == "__main__":
    main()
