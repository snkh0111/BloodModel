"""Orchestrator for controlled dual-toolchain indirect sorting experiments.

Runs:
  - correctness gate (edge cases + sizes/distributions + Python reference rank checks)
  - T1: 2 versions x 4 strategies x 2 sizes x 8 distributions x paired rounds
  - T2: real TOPSIS score ranking-phase benchmark (scores loaded from BMSCR001 files)
  - M1: isolated PeakWorkingSetSize / PeakPagefileUsage probes (symmetric O(1) mem check)

Traceability guarantees:
  - Every invocation writes an immutable append-only manifest under <out-dir>/runs/<run_id>.json
    using atomic write-and-replace.
  - The aggregate <out-dir>/manifest.json merges phased runs without erasing prior phases,
    rounds, or T2 input provenance.
  - Resuming or adding samples refuses mismatched source, binary, config, or T2 input hashes.
  - Failed and retried attempts are preserved in JSONL with explicit attempt numbers.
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
import uuid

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
DIST_TARGET_PERTURBATION = {
    "uniform_random": "uniform [0, 1)",
    "descending": "0% (strictly decreasing)",
    "ascending": "100% (strictly increasing)",
    "near_descending_1pct": "1% random pairwise swaps",
    "near_descending_5pct": "5% random pairwise swaps",
    "near_descending_10pct": "10% random pairwise swaps",
    "ties_heavy": "16 discrete levels",
    "all_equal": "0% (all equal)",
}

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


def make_run_id(phase: str) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{ts}_{phase}_{uuid.uuid4().hex[:8]}"


def canonical_sha256(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_json_records(jsonl_path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not jsonl_path.exists():
        return records
    with jsonl_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                if isinstance(rec, dict):
                    records.append(rec)
            except json.JSONDecodeError:
                continue
    return records


def load_resume_state(
    jsonl_path: Path,
    *,
    expected_source_sha256: str | None = None,
    expected_binary_sha256s: dict[str, str] | None = None,
    expected_input_sha256s: dict[str, str] | None = None,
    expected_config_sha256: str | None = None,
    strict_config: bool = False,
) -> tuple[set[str], dict[str, int]]:
    """Return (done_ok_ids, attempt_counts) and refuse incompatible resume records."""
    done: set[str] = set()
    attempts: dict[str, int] = {}
    for rec in read_json_records(jsonl_path):
        sid = str(rec.get("sample_id", ""))
        if not sid:
            continue
        attempts[sid] = attempts.get(sid, 0) + 1
        rec_src = rec.get("source_sha256")
        if expected_source_sha256 and rec_src and rec_src != expected_source_sha256:
            raise ValueError(
                f"Resume refused for {jsonl_path.name} ({sid}): source_sha256 mismatch "
                f"(existing={rec_src[:12]}, current={expected_source_sha256[:12]})"
            )
        ver = rec.get("version")
        rec_bin = rec.get("binary_sha256")
        if expected_binary_sha256s and ver in expected_binary_sha256s and rec_bin:
            if rec_bin != expected_binary_sha256s[ver]:
                raise ValueError(
                    f"Resume refused for {jsonl_path.name} ({sid}): binary_sha256 mismatch for {ver} "
                    f"(existing={rec_bin[:12]}, current={expected_binary_sha256s[ver][:12]})"
                )
        lbl = rec.get("dist")
        rec_inp = rec.get("input_sha256")
        if expected_input_sha256s and lbl in expected_input_sha256s and rec_inp:
            if rec_inp != expected_input_sha256s[lbl]:
                raise ValueError(
                    f"Resume refused for {jsonl_path.name} ({sid}): input_sha256 mismatch for {lbl} "
                    f"(existing={rec_inp[:12]}, current={expected_input_sha256s[lbl][:12]})"
                )
        rec_cfg = rec.get("config_sha256")
        if strict_config and expected_config_sha256 and rec_cfg and rec_cfg != expected_config_sha256:
            raise ValueError(
                f"Resume refused for {jsonl_path.name} ({sid}): config_sha256 mismatch "
                f"(existing={rec_cfg[:12]}, current={expected_config_sha256[:12]})"
            )
        if rec.get("ok") is True:
            done.add(sid)
    return done, attempts


def load_done_ids(jsonl_path: Path) -> set[str]:
    done, _ = load_resume_state(jsonl_path)
    return done


def append_jsonl(jsonl_path: Path, record: dict[str, Any]) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    with jsonl_path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=False) + "\n")
        f.flush()


def update_aggregate_manifest(
    out_dir: Path,
    invocation: dict[str, Any],
    *,
    allow_mixed: bool = False,
) -> dict[str, Any]:
    """Merge an invocation manifest into aggregate manifest.json without losing prior phases."""
    manifest_path = out_dir / "manifest.json"
    if manifest_path.exists():
        agg = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        agg = {
            "schema_version": 2,
            "created_utc": invocation["timestamp_utc"],
            "source_sha256": invocation["source_sha256"],
            "binaries": invocation["binaries"],
            "compilers": invocation.get("compilers", {}),
            "t1_rounds": 0,
            "t2_rounds": 0,
            "m1_rounds": 0,
            "t2_inputs": [],
            "invocations": [],
        }

    if not allow_mixed:
        if agg.get("source_sha256") and agg["source_sha256"] != invocation["source_sha256"]:
            raise ValueError(
                "Manifest source_sha256 mismatch; refusing to mix runs in the same directory "
                f"(existing={agg['source_sha256'][:12]}, current={invocation['source_sha256'][:12]})."
            )
        for ver, info in invocation["binaries"].items():
            prev = agg.get("binaries", {}).get(ver)
            if prev and prev.get("sha256") != info["sha256"]:
                raise ValueError(
                    f"Manifest binary_sha256 mismatch for {ver}; refusing to mix runs "
                    f"(existing={prev['sha256'][:12]}, current={info['sha256'][:12]})."
                )
        for ver, info in invocation.get("compilers", {}).items():
            prev = agg.get("compilers", {}).get(ver)
            if prev and prev.get("sha256") != info["sha256"]:
                raise ValueError(
                    f"Manifest compiler_sha256 mismatch for {ver}; refusing to mix runs."
                )

    agg["schema_version"] = 2
    agg["updated_utc"] = invocation["timestamp_utc"]
    agg.setdefault("binaries", {}).update(invocation["binaries"])
    if invocation.get("compilers"):
        agg.setdefault("compilers", {}).update(invocation["compilers"])

    # Merge T2 inputs by label; never erase existing entries and refuse conflicting hashes.
    by_label = {item["label"]: item for item in agg.get("t2_inputs", [])}
    for item in invocation.get("t2_inputs", []):
        prev = by_label.get(item["label"])
        if prev and prev.get("sha256") != item["sha256"] and not allow_mixed:
            raise ValueError(
                f"Manifest t2_input sha256 mismatch for {item['label']} "
                f"(existing={prev['sha256'][:12]}, current={item['sha256'][:12]})."
            )
        by_label[item["label"]] = item
    agg["t2_inputs"] = [by_label[k] for k in sorted(by_label)]

    # Preserve highest recorded round count per phase (never zero out another phase).
    phase = invocation["phase"]
    cfg = invocation.get("config", {})
    if phase in ("all", "t1"):
        agg["t1_rounds"] = max(int(agg.get("t1_rounds", 0)), int(cfg.get("t1_rounds", 0)))
    if phase in ("all", "t2"):
        agg["t2_rounds"] = max(int(agg.get("t2_rounds", 0)), int(cfg.get("t2_rounds", 0)))
    if phase in ("all", "m1"):
        agg["m1_rounds"] = max(int(agg.get("m1_rounds", 0)), int(cfg.get("m1_rounds", 0)))

    # Keep append-only reference list to per-invocation manifests (replace same run_id on status update).
    refs = [r for r in agg.get("invocations", []) if r.get("run_id") != invocation["run_id"]]
    refs.append({
        "run_id": invocation["run_id"],
        "manifest_file": f"runs/{invocation['run_id']}.json",
        "phase": phase,
        "status": invocation["status"],
        "timestamp_utc": invocation["timestamp_utc"],
        "config_sha256": invocation["config_sha256"],
    })
    agg["invocations"] = refs

    atomic_write_json(manifest_path, agg)
    return agg


def write_invocation_manifest(out_dir: Path, invocation: dict[str, Any]) -> Path:
    inv_path = out_dir / "runs" / f"{invocation['run_id']}.json"
    atomic_write_json(inv_path, invocation)
    return inv_path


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


def read_bmscr_header_n(path: Path) -> int:
    raw_hdr = path.read_bytes()[:16]
    if len(raw_hdr) < 16 or raw_hdr[:8] != b"BMSCR001":
        raise ValueError(f"Invalid BMSCR001 header: {path.name}")
    n = struct.unpack("<Q", raw_hdr[8:16])[0]
    expected_size = 16 + n * 8
    actual_size = path.stat().st_size
    if actual_size != expected_size:
        raise ValueError(f"Invalid BMSCR001 size for {path.name}: expected={expected_size}, got={actual_size}")
    return n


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


def run_correctness_gate(
    bins: dict[str, Path],
    out_dir: Path,
    *,
    run_id: str = "",
    source_sha256: str = "",
    binary_sha256s: dict[str, str] | None = None,
) -> dict[str, Any]:
    env = make_child_env()
    results: list[dict[str, Any]] = []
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
            rec["verification_kind"] = "python_reference_digest_and_internal"
            rec["ok"] = ok
            results.append(rec)

        for sz in VERIFY_SIZES:
            dists = ("uniform_random", "descending", "ascending", "near_descending_1pct", "ties_heavy", "all_equal") if sz == 1_000_000 else T1_DISTS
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
                rec.update({
                    "version": ver,
                    "case": f"n={sz}/{dist}",
                    "rc": rc,
                    "ok": ok,
                    "verification_kind": "internal_blood_crosscheck_only",
                    "stderr": err,
                })
                results.append(rec)

    summary = {
        "run_id": run_id,
        "timestamp_utc": utc_now(),
        "source_sha256": source_sha256,
        "binary_sha256s": binary_sha256s or {},
        "all_ok": all_ok,
        "total_checks": len(results),
        "checks": results,
    }
    atomic_write_json(out_dir / "correctness_gate.json", summary)
    return summary


def t1_seed(round_idx: int, n: int, dist: str) -> int:
    dist_idx = T1_DISTS.index(dist)
    size_tag = 1 if n == 100_000 else 2
    return 2026122711 + round_idx * 1009 + size_tag * 97 + dist_idx * 13


def run_t1(
    bins: dict[str, Path],
    out_dir: Path,
    rounds: int,
    versions: list[str],
    *,
    resume: bool = True,
    run_id: str = "",
    config_sha256: str = "",
    source_sha256: str = "",
    binary_sha256s: dict[str, str] | None = None,
) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "t1_samples.jsonl"
    if not resume and jsonl.exists():
        jsonl.unlink()
    done, attempts = load_resume_state(
        jsonl,
        expected_source_sha256=source_sha256 or None,
        expected_binary_sha256s=binary_sha256s,
        expected_config_sha256=config_sha256 or None,
    ) if resume else (set(), {})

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
                    attempt = attempts.get(sid, 0) + 1
                    attempts[sid] = attempt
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
                    adj_v = payload.get("adj_violations")
                    rec = {
                        "sample_id": sid,
                        "attempt": attempt,
                        "run_id": run_id,
                        "config_sha256": config_sha256,
                        "source_sha256": source_sha256,
                        "binary_sha256": (binary_sha256s or {}).get(ver, ""),
                        "experiment": "T1",
                        "timestamp_utc": utc_now(),
                        "version": ver,
                        "n": n,
                        "dist": dist,
                        "target_perturbation": DIST_TARGET_PERTURBATION.get(dist, ""),
                        "strategy": strat,
                        "round": r,
                        "exec_order_pos": order_pos,
                        "seed": seed,
                        "rc": rc,
                        "ok": ok,
                        "sort_ns_per_iter": (payload.get("sort_ns_total", 0) / repeats) if ok else None,
                        "repeats": repeats,
                        "warmup": warmup,
                        "adj_violations": adj_v,
                        "adj_rate": (adj_v / (n - 1)) if (n > 1 and adj_v is not None) else 0.0,
                        "branch": payload.get("branch"),
                        "stable": payload.get("stable"),
                        "order_sample_fnv": payload.get("order_sample_fnv"),
                        "first_idx": payload.get("first_idx"),
                        "last_idx": payload.get("last_idx"),
                        "stderr": err if not ok else "",
                    }
                    append_jsonl(jsonl, rec)
                    if ok:
                        done.add(sid)
                        completed += 1
                    else:
                        failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": jsonl.name,
    }


def run_t2(
    bins: dict[str, Path],
    score_specs: list[tuple[str, Path]],
    out_dir: Path,
    rounds: int,
    versions: list[str],
    *,
    resume: bool = True,
    run_id: str = "",
    config_sha256: str = "",
    source_sha256: str = "",
    binary_sha256s: dict[str, str] | None = None,
    input_sha256s: dict[str, str] | None = None,
) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "t2_samples.jsonl"
    if not resume and jsonl.exists():
        jsonl.unlink()
    in_hashes = input_sha256s or {label: file_sha256(path) for label, path in score_specs}
    done, attempts = load_resume_state(
        jsonl,
        expected_source_sha256=source_sha256 or None,
        expected_binary_sha256s=binary_sha256s,
        expected_input_sha256s=in_hashes,
        expected_config_sha256=config_sha256 or None,
    ) if resume else (set(), {})

    completed = 0
    skipped_done = 0
    failed = 0
    t_start = time.perf_counter()

    for r in range(rounds):
        rng = random.Random(2026122899 + r)
        for label, path in score_specs:
            n = read_bmscr_header_n(path)
            warmup = 2 if n <= 100_000 else 1
            tasks = [(ver, strat) for ver in versions for strat in STRATEGIES]
            rng.shuffle(tasks)
            for order_pos, (ver, strat) in enumerate(tasks):
                sid = f"T2|{ver}|{n}|{label}|{strat}|r{r:02d}"
                if sid in done:
                    skipped_done += 1
                    continue
                attempt = attempts.get(sid, 0) + 1
                attempts[sid] = attempt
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
                adj_v = payload.get("adj_violations")
                rec = {
                    "sample_id": sid,
                    "attempt": attempt,
                    "run_id": run_id,
                    "config_sha256": config_sha256,
                    "source_sha256": source_sha256,
                    "binary_sha256": (binary_sha256s or {}).get(ver, ""),
                    "input_sha256": in_hashes[label],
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
                    "adj_violations": adj_v,
                    "adj_rate": (adj_v / (n - 1)) if (n > 1 and adj_v is not None) else 0.0,
                    "branch": payload.get("branch"),
                    "stable": payload.get("stable"),
                    "rank_fnv": payload.get("rank_fnv"),
                    "stderr": err if not ok else "",
                }
                append_jsonl(jsonl, rec)
                if ok:
                    done.add(sid)
                    completed += 1
                else:
                    failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": jsonl.name,
    }


def run_m1(
    bins: dict[str, Path],
    out_dir: Path,
    rounds: int,
    versions: list[str],
    *,
    resume: bool = True,
    run_id: str = "",
    config_sha256: str = "",
    source_sha256: str = "",
    binary_sha256s: dict[str, str] | None = None,
    correctness_gate_ref: str = "",
) -> dict[str, Any]:
    env = make_child_env()
    jsonl = out_dir / "m1_samples.jsonl"
    if not resume and jsonl.exists():
        jsonl.unlink()
    done, attempts = load_resume_state(
        jsonl,
        expected_source_sha256=source_sha256 or None,
        expected_binary_sha256s=binary_sha256s,
        expected_config_sha256=config_sha256 or None,
    ) if resume else (set(), {})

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
                attempt = attempts.get(sid, 0) + 1
                attempts[sid] = attempt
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
                adj_v = payload.get("adj_violations")
                rec = {
                    "sample_id": sid,
                    "attempt": attempt,
                    "run_id": run_id,
                    "config_sha256": config_sha256,
                    "source_sha256": source_sha256,
                    "binary_sha256": (binary_sha256s or {}).get(ver, ""),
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
                    "mem_check": payload.get("mem_check"),
                    "correctness_gate_ref": correctness_gate_ref,
                    "peak_rss_bytes": res.get("peak_rss_bytes"),
                    "peak_commit_bytes": res.get("peak_commit_bytes"),
                    "method": res.get("method"),
                    "commit_method": res.get("commit_method"),
                    "branch": payload.get("branch"),
                    "adj_violations": adj_v,
                    "adj_rate": (adj_v / (n - 1)) if (n > 1 and adj_v is not None) else 0.0,
                    "stderr": res.get("stderr_tail", "") if not ok else "",
                }
                append_jsonl(jsonl, rec)
                if ok:
                    done.add(sid)
                    completed += 1
                else:
                    failed += 1

    return {
        "completed_new": completed,
        "skipped_existing": skipped_done,
        "failed": failed,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "output": jsonl.name,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run controlled dual-toolchain sorting study.")
    parser.add_argument("--bin-023", type=Path, required=True)
    parser.add_argument("--bin-024", type=Path, required=True)
    parser.add_argument("--compiler-023", type=Path, default=None)
    parser.add_argument("--compiler-024", type=Path, default=None)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--phase", choices=("all", "verify", "t1", "t2", "m1"), default="all")
    parser.add_argument("--t1-rounds", type=int, default=10)
    parser.add_argument("--t2-rounds", type=int, default=10)
    parser.add_argument("--m1-rounds", type=int, default=5)
    parser.add_argument("--t2-input", action="append", default=[], help="LABEL=PATH to BMSCR001 file")
    parser.add_argument("--no-resume", action="store_true")
    parser.add_argument("--allow-mixed", action="store_true", help="Allow mixing runs with different hashes")
    args = parser.parse_args()

    bins = {"0.0.23": args.bin_023, "0.0.24": args.bin_024}
    versions = ["0.0.23", "0.0.24"]
    args.out_dir.mkdir(parents=True, exist_ok=True)

    source_sha = file_sha256(HERE / "sorting_study.blood")
    binary_sha256s = {v: file_sha256(p) for v, p in bins.items()}
    compilers: dict[str, dict[str, str]] = {}
    for ver, cpath in (("0.0.23", args.compiler_023), ("0.0.24", args.compiler_024)):
        if cpath is not None and cpath.exists():
            compilers[ver] = {"name": cpath.name, "sha256": file_sha256(cpath)}

    score_specs: list[tuple[str, Path]] = []
    t2_input_records: list[dict[str, Any]] = []
    input_sha256s: dict[str, str] = {}
    for spec in args.t2_input:
        label, path_str = spec.split("=", 1)
        p = Path(path_str)
        ih = file_sha256(p)
        n_val = read_bmscr_header_n(p)
        score_specs.append((label, p))
        input_sha256s[label] = ih
        t2_input_records.append({
            "label": label,
            "name": p.name,
            "n": n_val,
            "size": p.stat().st_size,
            "sha256": ih,
        })

    config = {
        "phase": args.phase,
        "t1_rounds": args.t1_rounds,
        "t2_rounds": args.t2_rounds,
        "m1_rounds": args.m1_rounds,
        "t1_sizes": list(T1_SIZES),
        "t1_dists": list(T1_DISTS),
        "m1_dists": list(M1_DISTS),
        "m1_strategies": list(M1_STRATEGIES),
        "strategies": list(STRATEGIES),
        "source_sha256": source_sha,
        "binary_sha256s": binary_sha256s,
        "compiler_sha256s": {v: d["sha256"] for v, d in compilers.items()},
        "t2_inputs": {d["label"]: d["sha256"] for d in t2_input_records},
        "resume": not args.no_resume,
    }
    cfg_sha = canonical_sha256(config)
    run_id = make_run_id(args.phase)

    invocation: dict[str, Any] = {
        "run_id": run_id,
        "timestamp_utc": utc_now(),
        "phase": args.phase,
        "status": "running",
        "source_sha256": source_sha,
        "binaries": {v: {"name": p.name, "sha256": binary_sha256s[v]} for v, p in bins.items()},
        "compilers": compilers,
        "config": config,
        "config_sha256": cfg_sha,
        "t2_inputs": t2_input_records,
        "results": {},
    }

    # Validate compatibility against aggregate manifest BEFORE mutating any sample file.
    update_aggregate_manifest(args.out_dir, invocation, allow_mixed=args.allow_mixed)
    write_invocation_manifest(args.out_dir, invocation)

    resume = not args.no_resume
    report: dict[str, Any] = {}
    try:
        if args.phase in ("all", "verify"):
            vg = run_correctness_gate(
                bins,
                args.out_dir,
                run_id=run_id,
                source_sha256=source_sha,
                binary_sha256s=binary_sha256s,
            )
            report["verify"] = {"all_ok": vg["all_ok"], "total_checks": vg["total_checks"]}
            print(f"CORRECTNESS_GATE: all_ok={vg['all_ok']} total_checks={vg['total_checks']}", flush=True)
            if not vg["all_ok"]:
                raise SystemExit("Correctness gate failed; aborting timing experiments.")

        if args.phase in ("all", "t1"):
            r1 = run_t1(
                bins,
                args.out_dir,
                args.t1_rounds,
                versions,
                resume=resume,
                run_id=run_id,
                config_sha256=cfg_sha,
                source_sha256=source_sha,
                binary_sha256s=binary_sha256s,
            )
            report["t1"] = r1
            print(f"T1_DONE: {r1}", flush=True)

        if args.phase in ("all", "t2") and score_specs:
            r2 = run_t2(
                bins,
                score_specs,
                args.out_dir,
                args.t2_rounds,
                versions,
                resume=resume,
                run_id=run_id,
                config_sha256=cfg_sha,
                source_sha256=source_sha,
                binary_sha256s=binary_sha256s,
                input_sha256s=input_sha256s,
            )
            report["t2"] = r2
            print(f"T2_DONE: {r2}", flush=True)

        if args.phase in ("all", "m1"):
            cg_path = args.out_dir / "correctness_gate.json"
            cg_ref = file_sha256(cg_path) if cg_path.exists() else ""
            rm = run_m1(
                bins,
                args.out_dir,
                args.m1_rounds,
                versions,
                resume=resume,
                run_id=run_id,
                config_sha256=cfg_sha,
                source_sha256=source_sha,
                binary_sha256s=binary_sha256s,
                correctness_gate_ref=cg_ref,
            )
            report["m1"] = rm
            print(f"M1_DONE: {rm}", flush=True)

        invocation["status"] = "completed"
    except BaseException as exc:
        invocation["status"] = "failed"
        invocation["error"] = str(exc)[:500]
        invocation["results"] = report
        write_invocation_manifest(args.out_dir, invocation)
        update_aggregate_manifest(args.out_dir, invocation, allow_mixed=args.allow_mixed)
        raise

    invocation["results"] = report
    invocation["completed_utc"] = utc_now()
    write_invocation_manifest(args.out_dir, invocation)
    update_aggregate_manifest(args.out_dir, invocation, allow_mixed=args.allow_mixed)
    atomic_write_json(args.out_dir / f"run_summary_{args.phase}_{run_id}.json", report)


if __name__ == "__main__":
    main()
