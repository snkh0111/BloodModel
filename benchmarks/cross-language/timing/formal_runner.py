"""Reproducible, checkpointed formal performance and memory benchmark driver.

Implements controlled single-threaded timing with:
- Frozen machine-readable experiment configuration + SHA-256
- Fresh pre-formal numerical eligibility verification tied to current runner hashes
- Dedicated calibration phase (uniform batch size & >=200 ms warmup per combo)
- DCE 2x batch linearity verification on current binaries
- Interleaved randomized multi-round isolated-process execution (deterministic seed)
- Resumable per-round checkpoints and strict Schema v2.2.0 validation
- Independent runtime_init / dataset_load overhead measurements
- Separate multi-stage Peak RSS / Peak Commit memory probing
- Preliminary local diagnostic summary (median, min, max, IQR, MAD, CV)
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gc
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import time
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
REPO_ROOT = BENCH_ROOT.parent.parent
sys.path.insert(0, str(BENCH_ROOT / "harness"))
sys.path.insert(0, str(BENCH_ROOT / "datasets"))
sys.path.insert(0, str(BENCH_ROOT / "verification"))
sys.path.insert(0, str(HERE))

import common  # noqa: E402
import generate  # noqa: E402
import mem_probe  # noqa: E402
import reference_decimal as ref_dec  # noqa: E402
import verify_large as vl  # noqa: E402
import verify_parity as vp  # noqa: E402

_env_spec = importlib.util.spec_from_file_location(
    "bm_env_inspect_formal", BENCH_ROOT / "environment" / "inspect_env.py"
)
assert _env_spec is not None and _env_spec.loader is not None
env_inspect = importlib.util.module_from_spec(_env_spec)
_env_spec.loader.exec_module(env_inspect)

SINGLE_THREAD_ENV = {
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "RAYON_NUM_THREADS": "1",
    "BLIS_NUM_THREADS": "1",
}

CORE_SHAPES = ("XS", "S", "M", "W1", "L", "W2", "XL", "XXL", "ISO3", "W3")
ISO_10M_SHAPES = ("XL", "XXL", "ISO3", "W3")
EXTENDED_SHAPES = ("M", "L")
EXTENDED_DISTRIBUTIONS = ("near_uniform", "sparse_zero", "partial_constant_cols", "repeated_rows")
WORKLOADS = ("normalize", "entropy_weights", "topsis", "entropy_topsis")
MEMORY_SHAPES = ("XS", "M", "L", "W2", "XL", "XXL", "ISO3", "W3")
OVERHEAD_LOAD_SHAPES = ("M", "L", "XL")

DEFAULT_SCHEDULE_SEED = 2026122601
MAX_PROJECTED_COMBO_WALL_S = 180.0
SAMPLE_SEMANTICS = (
    "raw_timing_ns[i] is elapsed nanoseconds for batch_iterations_per_sample iterations; "
    "per_iteration_ns = raw_timing_ns[i] / batch_iterations_per_sample"
)

TIMEOUT_S_BY_SHAPE: dict[str, float] = {
    "XS": 30.0,
    "S": 30.0,
    "M": 30.0,
    "W1": 60.0,
    "L": 60.0,
    "W2": 60.0,
    "XL": 120.0,
    "XXL": 120.0,
    "ISO3": 120.0,
    "W3": 120.0,
}

# (total_samples, interleaved_rounds, samples_per_round, target_batch_ms, min_warmup_iters, min_warmup_ms)
SAMPLING_PLAN: dict[str, dict[str, int]] = {
    "XS": {"samples": 30, "rounds": 5, "per_round": 6, "target_ms": 30, "min_warmup": 10, "warmup_ms": 200},
    "S": {"samples": 30, "rounds": 5, "per_round": 6, "target_ms": 30, "min_warmup": 10, "warmup_ms": 200},
    "M": {"samples": 30, "rounds": 5, "per_round": 6, "target_ms": 40, "min_warmup": 5, "warmup_ms": 200},
    "W1": {"samples": 30, "rounds": 5, "per_round": 6, "target_ms": 40, "min_warmup": 5, "warmup_ms": 200},
    "L": {"samples": 20, "rounds": 4, "per_round": 5, "target_ms": 80, "min_warmup": 5, "warmup_ms": 200},
    "W2": {"samples": 20, "rounds": 4, "per_round": 5, "target_ms": 80, "min_warmup": 5, "warmup_ms": 200},
    "XL": {"samples": 10, "rounds": 2, "per_round": 5, "target_ms": 0, "min_warmup": 3, "warmup_ms": 0},
    "XXL": {"samples": 10, "rounds": 2, "per_round": 5, "target_ms": 0, "min_warmup": 3, "warmup_ms": 0},
    "ISO3": {"samples": 10, "rounds": 2, "per_round": 5, "target_ms": 0, "min_warmup": 3, "warmup_ms": 0},
    "W3": {"samples": 10, "rounds": 2, "per_round": 5, "target_ms": 0, "min_warmup": 3, "warmup_ms": 0},
}


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def git_head_sha() -> str:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
        if len(out) == 40:
            return out
    except Exception:
        pass
    return "0" * 40


def runner_catalog() -> list[dict[str, Any]]:
    """Return metadata and commands for the 6 cross-language implementation/track pairs."""
    exe = ".exe" if sys.platform == "win32" else ""
    blood_bin = BENCH_ROOT / "impl" / "blood" / "target" / f"bm_blood{exe}"
    rust_bin = BENCH_ROOT / "impl" / "rust" / "target" / "release" / f"bm_rust{exe}"
    py = sys.executable
    py_runner = BENCH_ROOT / "impl" / "python" / "runner.py"
    np_runner = BENCH_ROOT / "impl" / "numpy" / "runner.py"
    py_bench = HERE / "bench_python.py"
    np_bench = HERE / "bench_numpy.py"
    blood_src = BENCH_ROOT / "impl" / "blood" / "runner.blood"
    rust_src = BENCH_ROOT / "impl" / "rust" / "src" / "main.rs"

    return [
        {
            "key": "bloodmodel_b",
            "implementation": "bloodmodel",
            "language": "blood",
            "track_short": "b",
            "track": "track_b_numerically_matched",
            "source_files": [str(blood_src.relative_to(REPO_ROOT).as_posix())],
            "binary_path": str(blood_bin),
            "verify_cmd": [str(blood_bin)],
            "bench_cmd": [str(blood_bin), "--mode", "bench"],
            "init_cmd": [str(blood_bin), "--mode", "init-only"],
            "load_cmd": [str(blood_bin), "--mode", "load-only"],
            "optimization_flags": ["--release", "--opt", "3", "overflow-checks=enabled(blood-default)"],
            "numerical_notes": (
                "Native BloodModel v0.1.0 (Neumaier compensated sum, FMA p_lo, dual-path entropy, "
                "distance underflow rescaling, exact descending sort + non-chaining 1e-12 ranks, "
                "integer overflow checks enabled by default; normalize calls validate() and "
                "entropy_weights/topsis call checked_bounds() on every API call)."
            ),
        },
        {
            "key": "python_pure_a",
            "implementation": "python_pure",
            "language": "python",
            "track_short": "a",
            "track": "track_a_math_equiv",
            "source_files": [
                str(py_runner.relative_to(REPO_ROOT).as_posix()),
                str(py_bench.relative_to(REPO_ROOT).as_posix()),
            ],
            "binary_path": None,
            "verify_cmd": [py, str(py_runner)],
            "bench_cmd": [py, str(py_bench), "--mode", "bench"],
            "init_cmd": [py, str(py_bench), "--mode", "init-only"],
            "load_cmd": [py, str(py_bench), "--mode", "load-only"],
            "optimization_flags": ["cpython-default", "gc=enabled"],
            "numerical_notes": (
                "Pure Python stdlib (array('d'), math.fsum, standard -p*ln(p), sorted() Timsort, "
                "CPython default cyclic GC enabled; _normalize checks isfinite on raw values; "
                "entropy_weights/topsis reuse pre-normalized bounds without re-scanning z)."
            ),
        },
        {
            "key": "python_pure_b",
            "implementation": "python_pure",
            "language": "python",
            "track_short": "b",
            "track": "track_b_numerically_matched",
            "source_files": [
                str(py_runner.relative_to(REPO_ROOT).as_posix()),
                str(py_bench.relative_to(REPO_ROOT).as_posix()),
            ],
            "binary_path": None,
            "verify_cmd": [py, str(py_runner)],
            "bench_cmd": [py, str(py_bench), "--mode", "bench"],
            "init_cmd": [py, str(py_bench), "--mode", "init-only"],
            "load_cmd": [py, str(py_bench), "--mode", "load-only"],
            "optimization_flags": ["cpython-default", "gc=enabled"],
            "numerical_notes": (
                "Pure Python stdlib matching BloodModel Track B (Neumaier compensated sum, math.fma, "
                "pow2 column scaling, dual-path divergence_term, distance rescaling, Timsort, "
                "CPython default cyclic GC enabled)."
            ),
        },
        {
            "key": "python_numpy_a",
            "implementation": "python_numpy",
            "language": "python",
            "track_short": "a",
            "track": "track_a_math_equiv",
            "source_files": [
                str(np_runner.relative_to(REPO_ROOT).as_posix()),
                str(np_bench.relative_to(REPO_ROOT).as_posix()),
            ],
            "binary_path": None,
            "verify_cmd": [py, str(np_runner)],
            "bench_cmd": [py, str(np_bench), "--mode", "bench"],
            "init_cmd": [py, str(np_bench), "--mode", "init-only"],
            "load_cmd": [py, str(np_bench), "--mode", "load-only"],
            "optimization_flags": ["numpy-vectorized-float64-c-order", "single-thread-blas-env", "gc=enabled"],
            "numerical_notes": (
                "Vectorized NumPy float64 C-order arrays, pairwise summation, full-matrix temporary "
                "allocations, np.argsort(kind='mergesort') + linear non-chaining leader scan; "
                "isfinite validated on load, not re-scanned inside normalize/entropy_weights/topsis."
            ),
        },
        {
            "key": "rust_a",
            "implementation": "rust",
            "language": "rust",
            "track_short": "a",
            "track": "track_a_math_equiv",
            "source_files": [str(rust_src.relative_to(REPO_ROOT).as_posix())],
            "binary_path": str(rust_bin),
            "verify_cmd": [str(rust_bin)],
            "bench_cmd": [str(rust_bin), "--mode", "bench"],
            "init_cmd": [str(rust_bin), "--mode", "init-only"],
            "load_cmd": [str(rust_bin), "--mode", "load-only"],
            "optimization_flags": ["opt-level=3", "lto=false", "codegen-units=1", "overflow-checks=false"],
            "numerical_notes": (
                "Rust release profile (opt-level=3, codegen-units=1, lto=false, overflow-checks=false "
                "explicitly disclosed; naive += summation, standard -p*ln(p), slice::sort_by; "
                "isfinite validated during read_bmds load, not re-scanned inside normalize/entropy/topsis)."
            ),
        },
        {
            "key": "rust_b",
            "implementation": "rust",
            "language": "rust",
            "track_short": "b",
            "track": "track_b_numerically_matched",
            "source_files": [str(rust_src.relative_to(REPO_ROOT).as_posix())],
            "binary_path": str(rust_bin),
            "verify_cmd": [str(rust_bin)],
            "bench_cmd": [str(rust_bin), "--mode", "bench"],
            "init_cmd": [str(rust_bin), "--mode", "init-only"],
            "load_cmd": [str(rust_bin), "--mode", "load-only"],
            "optimization_flags": ["opt-level=3", "lto=false", "codegen-units=1", "overflow-checks=false"],
            "numerical_notes": (
                "Rust release profile matching BloodModel Track B (opt-level=3, codegen-units=1, lto=false, "
                "overflow-checks=false explicitly disclosed; Neumaier compensated sum, f64::mul_add, "
                "pow2 column scaling, dual-path divergence_term, distance rescaling, slice::sort_by; "
                "isfinite validated during read_bmds load)."
            ),
        },
    ]


def _combined_source_sha256(rel_paths: list[str]) -> str:
    h = hashlib.sha256()
    for rel in sorted(rel_paths):
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update((REPO_ROOT / rel).read_bytes())
    return h.hexdigest()


def deterministic_shuffle(items: list[Any], seed: int, salt: str) -> list[Any]:
    """Deterministically permute items using SplitMix64 (independent of Python hash randomization)."""
    digest = int.from_bytes(hashlib.sha256(f"{seed}:{salt}".encode("utf-8")).digest()[:8], "little")
    rng = common.SplitMix64(digest)
    out = list(items)
    for i in range(len(out) - 1, 0, -1):
        j = rng.next_u64() % (i + 1)
        out[i], out[j] = out[j], out[i]
    return out


def summary_stats(xs: list[float]) -> dict[str, float]:
    s = sorted(xs)
    n = len(s)
    med = statistics.median(s)
    mean = statistics.fmean(s)
    stdev = statistics.stdev(s) if n >= 2 else 0.0
    if n >= 2:
        qs = statistics.quantiles(s, n=4, method="inclusive")
        q1, q3 = qs[0], qs[2]
    else:
        q1 = q3 = s[0]
    mad = statistics.median([abs(x - med) for x in s])
    return {
        "count": n,
        "median_ns": med,
        "min_ns": s[0],
        "max_ns": s[-1],
        "q1_ns": q1,
        "q3_ns": q3,
        "iqr_ns": q3 - q1,
        "mad_ns": mad,
        "mean_ns": mean,
        "stdev_ns": stdev,
        "cv": (stdev / mean) if mean > 0 else 0.0,
    }


def _blood_package_version() -> str:
    """Read the pinned mcdm version from impl/blood/package.lock (fallback '0.1.0')."""
    lock_path = BENCH_ROOT / "impl" / "blood" / "package.lock"
    try:
        text = lock_path.read_text(encoding="utf-8")
        m = re.search(r'version:\s*"([^"]+)"', text)
        if m:
            return m.group(1)
    except OSError:
        pass
    return "0.1.0"


def _compiler_and_runtime_versions(env_info: dict[str, Any], impl: str) -> tuple[str | None, str | None]:
    tc = env_info["toolchains"]
    if impl == "bloodmodel":
        comp = tc.get("blood") or "blood 0.0.23"
        if tc.get("clang"):
            comp = f"{comp}; {tc['clang']}"
        return comp, f"native (mcdm-{_blood_package_version()})"
    if impl == "rust":
        return tc.get("rustc") or "rustc", "native (bm_rust-0.1.0)"
    if impl == "python_pure":
        return None, f"CPython {tc.get('python')}"
    if impl == "python_numpy":
        return None, f"CPython {tc.get('python')} + NumPy {tc.get('numpy')}"
    return None, None


def _build_hw_profile(env_info: dict[str, Any]) -> dict[str, Any]:
    hw = env_info["hardware"]
    return {
        "cpu_model": hw["cpu_model"],
        "physical_cores": hw["physical_cores"],
        "logical_threads": hw["logical_threads"],
        "memory_total_bytes": hw["memory_total_bytes"],
        "affinity_pinned": False,
        "notes": "Single-threaded env vars enforced per subprocess; unpinned Windows scheduler; interleaved randomized rounds.",
    }


CONFIG_HASH_RULE = "sha256-utf8-lf-v1"
CONFIG_VERSION = "1.1.0"


def _detect_line_ending(raw: bytes) -> str:
    has_crlf = b"\r\n" in raw
    without_crlf = raw.replace(b"\r\n", b"")
    has_lf = b"\n" in without_crlf
    has_cr = b"\r" in without_crlf
    if has_crlf and not has_lf and not has_cr:
        return "crlf"
    if has_lf and not has_crlf and not has_cr:
        return "lf"
    if not has_crlf and not has_lf and not has_cr:
        return "none"
    return "mixed"


def write_utf8_lf_bytes(path: Path, text: str) -> bytes:
    """Write UTF-8 bytes with deterministic LF line endings across all OSes."""
    canonical = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical)
    return canonical


def verify_config_hash(
    cfg_path: Path,
    sha_path: Path,
    *,
    allow_legacy_crlf: bool = False,
) -> dict[str, Any]:
    """Strictly verify ``experiment_config.json`` against ``experiment_config.sha256``.

    Always computes both the raw on-disk byte SHA-256 and the CRLF->LF canonical
    SHA-256. Raises ``ValueError`` when the hash file is missing, malformed, or
    does not match. Historical CRLF-translated files are rejected unless
    ``allow_legacy_crlf=True`` is passed explicitly.
    """
    if not cfg_path.exists():
        raise ValueError(f"Missing experiment config file: {cfg_path}")
    if not sha_path.exists():
        raise ValueError(f"Missing experiment config hash file: {sha_path}")

    sha_text = sha_path.read_text(encoding="utf-8").strip()
    if not sha_text:
        raise ValueError(f"Empty experiment config hash file: {sha_path}")
    recorded = sha_text.split()[0].lower()
    if len(recorded) != 64 or any(c not in "0123456789abcdef" for c in recorded):
        raise ValueError(f"Malformed SHA-256 in {sha_path}: {recorded!r}")

    raw_bytes = cfg_path.read_bytes()
    canonical_bytes = raw_bytes.replace(b"\r\n", b"\n")
    raw_sha = common.sha256_bytes(raw_bytes)
    canonical_sha = common.sha256_bytes(canonical_bytes)
    line_ending = _detect_line_ending(raw_bytes)

    result: dict[str, Any] = {
        "config_path": cfg_path.name,
        "hash_path": sha_path.name,
        "hash_rule": CONFIG_HASH_RULE,
        "recorded_sha256": recorded,
        "raw_file_sha256": raw_sha,
        "canonical_lf_sha256": canonical_sha,
        "raw_size_bytes": len(raw_bytes),
        "canonical_lf_size_bytes": len(canonical_bytes),
        "crlf_count": raw_bytes.count(b"\r\n"),
        "line_ending": line_ending,
    }

    if raw_sha == recorded:
        result["status"] = "ok"
        return result

    if canonical_sha == recorded and line_ending == "crlf":
        result["status"] = "legacy_crlf_match"
        if allow_legacy_crlf:
            return result
        raise ValueError(
            f"Config byte hash mismatch (CRLF line endings detected): "
            f"raw={raw_sha} != recorded={recorded} (canonical_lf={canonical_sha}). "
            f"Pass allow_legacy_crlf=True / --allow-legacy-crlf-config only when "
            f"auditing historical pre-fix configs."
        )

    raise ValueError(
        f"Config SHA-256 mismatch: raw={raw_sha}, canonical_lf={canonical_sha}, "
        f"recorded={recorded} (line_ending={line_ending})."
    )


def freeze_config(out_dir: Path, schedule_seed: int = DEFAULT_SCHEDULE_SEED) -> tuple[dict[str, Any], str]:
    """Generate and freeze the machine-readable formal experiment configuration + SHA-256."""
    out_dir.mkdir(parents=True, exist_ok=True)
    env_info = env_inspect.collect_environment()
    cat = runner_catalog()
    runners_meta: dict[str, Any] = {}
    for spec in cat:
        bin_p = Path(spec["binary_path"]) if spec["binary_path"] else None
        comp_v, rt_v = _compiler_and_runtime_versions(env_info, spec["implementation"])
        runners_meta[spec["key"]] = {
            "implementation": spec["implementation"],
            "language": spec["language"],
            "track": spec["track"],
            "source_files": spec["source_files"],
            "source_sha256": _combined_source_sha256(spec["source_files"]),
            "binary_sha256": common.sha256_file(bin_p) if (bin_p and bin_p.exists()) else None,
            "compiler_version": comp_v,
            "runtime_version": rt_v,
            "optimization_flags": spec["optimization_flags"],
            "numerical_notes": spec["numerical_notes"],
        }

    core_combos = [
        {
            "group": "core_uniform",
            "shape_id": sid,
            "distribution": "uniform",
            "workload": wl,
            "runner_key": r["key"],
            "requires_feasibility_gate": (sid in ISO_10M_SHAPES and r["implementation"] == "python_pure"),
        }
        for sid in CORE_SHAPES
        for wl in WORKLOADS
        for r in cat
    ]
    extended_combos = [
        {
            "group": "extended_stress",
            "shape_id": sid,
            "distribution": dist,
            "workload": "entropy_topsis",
            "runner_key": r["key"],
            "requires_feasibility_gate": False,
        }
        for sid in EXTENDED_SHAPES
        for dist in EXTENDED_DISTRIBUTIONS
        for r in cat
    ]
    unsupported_combos = [
        {
            "group": "unsupported",
            "runner_key": "bloodmodel_b",
            "measurement_scope": "pure_compute_kernel",
            "workload": "entropy_topsis",
            "reason": "BloodModel v0.1.0 exposes validated public APIs only; unvalidated bare compute kernel is intentionally unsupported without modifying core library.",
        },
        {
            "group": "unsupported",
            "runner_key": "python_numpy_a",
            "track_requested": "track_b_numerically_matched",
            "measurement_scope": "end_to_end",
            "workload": "entropy_topsis",
            "reason": "Vectorized NumPy implements Track A only; scalar Neumaier compensation loops are intentionally omitted.",
        },
    ]

    cfg: dict[str, Any] = {
        "config_version": CONFIG_VERSION,
        "config_hash_rule": CONFIG_HASH_RULE,
        "schema_version": common.RESULTS_SCHEMA_VERSION,
        "run_phase": "FORMAL",
        "generated_utc": utc_now(),
        "git_commit_sha": git_head_sha(),
        "schedule_seed": schedule_seed,
        "environment": env_info,
        "thread_env": SINGLE_THREAD_ENV,
        "timeout_policy": {
            "single_iteration_timeout_s_by_shape": TIMEOUT_S_BY_SHAPE,
            "subprocess_round_timeout_s_by_shape": TIMEOUT_S_BY_SHAPE,
            "max_projected_combo_wall_s": MAX_PROJECTED_COMBO_WALL_S,
        },
        "sampling_plan": SAMPLING_PLAN,
        "runners": runners_meta,
        "manifest_counts": {
            "core_uniform": len(core_combos),
            "extended_stress": len(extended_combos),
            "unsupported": len(unsupported_combos),
            "overhead_runtime_init": 4,
            "overhead_dataset_load": 4 * len(OVERHEAD_LOAD_SHAPES),
            "memory_staged_groups": len(MEMORY_SHAPES) + 2 * 3,
        },
        "combos": {
            "core_uniform": core_combos,
            "extended_stress": extended_combos,
            "unsupported": unsupported_combos,
        },
    }
    cfg_path = out_dir / "experiment_config.json"
    cfg_text = json.dumps(cfg, indent=2, sort_keys=True) + "\n"
    cfg_bytes = write_utf8_lf_bytes(cfg_path, cfg_text)
    cfg_sha = common.sha256_bytes(cfg_bytes)
    write_utf8_lf_bytes(out_dir / "experiment_config.sha256", f"{cfg_sha}  experiment_config.json\n")
    print(f"FROZEN_CONFIG: {cfg_path} SHA256={cfg_sha} ({CONFIG_HASH_RULE})", flush=True)
    return cfg, cfg_sha


def _ensure_dataset(datasets_dir: Path, shape_id: str, distribution: str) -> tuple[dict[str, Any], Path]:
    rows, cols, _ = common.SHAPE_SPECS[shape_id]
    fname = f"{shape_id.lower()}_{rows}x{cols}_{distribution}.bmb"
    meta_p = datasets_dir / f"{fname}.meta.json"
    bmb_p = datasets_dir / fname
    if bmb_p.exists() and meta_p.exists():
        entry = json.loads(meta_p.read_text(encoding="utf-8"))
        if entry.get("file_sha256") == common.sha256_file(bmb_p):
            return entry, bmb_p
    entry = generate.generate_dataset(shape_id, distribution, datasets_dir)
    meta_p.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    return entry, datasets_dir / entry["file"]


def _verify_blood_stratified(
    workload: str,
    rows: int,
    cols: int,
    in_path: Path,
    parsed: dict[str, Any],
) -> dict[str, Any]:
    """Run independent 80-digit Decimal stratified spot check on bloodmodel/b for large shapes."""
    props_ok, prop_issues = vl._check_properties(parsed, rows, cols, workload=workload)
    if not props_ok:
        raise RuntimeError(f"bloodmodel/b failed property check ({workload} {rows}x{cols}): {prop_issues}")

    checked_rows = sorted({0, rows // 2, rows - 1})
    checked_cols = sorted({0, cols // 2, cols - 1}) if rows <= 100_000 else sorted({0, cols - 1})
    info = common.read_bmds(in_path)
    vals = info["values"]
    dirs = info["directions"]
    raw_weights = info["weights"]

    parts: list[dict[str, Any]] = []
    w_err: float | None = None
    const_match: bool | None = None
    rank_match: bool | None = None

    if workload == "normalize":
        # Exact 80-digit Decimal normalization for full checked_cols
        from decimal import Decimal as D, localcontext
        with localcontext() as ctx:
            ctx.prec = ref_dec.DEFAULT_PREC
            act_flat: list[float] = []
            ref_flat: list[float] = []
            const_ok = True
            for j in range(cols):
                lo_f = hi_f = vals[j]
                for i in range(1, rows):
                    v = vals[i * cols + j]
                    if v < lo_f:
                        lo_f = v
                    if v > hi_f:
                        hi_f = v
                if parsed["constant_mask"][j] != (lo_f == hi_f):
                    const_ok = False
            for j in checked_cols:
                raw_col = [D.from_float(vals[i * cols + j]) for i in range(rows)]
                lo = min(raw_col)
                hi = max(raw_col)
                if hi == lo:
                    for i in range(rows):
                        act_flat.append(parsed["normalized_values"][i * cols + j])
                        ref_flat.append(0.0)
                else:
                    span = hi - lo
                    is_cost = dirs[j] == 1
                    for i in range(rows):
                        act_flat.append(parsed["normalized_values"][i * cols + j])
                        ref_flat.append(float(((hi - raw_col[i]) / span) if is_cost else ((raw_col[i] - lo) / span)))
            parts.append(vp.compare_arrays(act_flat, ref_flat))
            const_match = const_ok
        ref_method = "independent_decimal_reference(full_cols)"
        cov_rows: list[int] = []
        cov_cols = checked_cols
    elif workload == "entropy_weights":
        spot = ref_dec.spot_check_decimal(rows, cols, vals, dirs, [], checked_cols, weights_verified=None)
        parts.append(
            vp.compare_arrays(
                [parsed["entropy"][j] for j in checked_cols],
                [spot["columns"][j]["entropy"] for j in checked_cols],
            )
        )
        w_err = abs(sum(parsed["weights"]) - 1.0)
        # Verify constant columns directly against raw matrix
        const_ok = True
        for j in range(cols):
            lo_f = hi_f = vals[j]
            for i in range(1, rows):
                v = vals[i * cols + j]
                if v < lo_f:
                    lo_f = v
                if v > hi_f:
                    hi_f = v
            if lo_f == hi_f and (parsed["entropy"][j] != 1.0 or parsed["weights"][j] != 0.0):
                const_ok = False
        const_match = const_ok
        ref_method = "independent_decimal_reference(full_cols)+full_array_properties"
        cov_rows = []
        cov_cols = checked_cols
    elif workload == "topsis":
        # Independently verify effective weights in 80-digit Decimal directly from raw_weights
        from decimal import Decimal as D, localcontext
        with localcontext() as ctx:
            ctx.prec = ref_dec.DEFAULT_PREC
            const_flags: list[bool] = []
            for j in range(cols):
                lo_f = hi_f = vals[j]
                for i in range(1, rows):
                    v = vals[i * cols + j]
                    if v < lo_f:
                        lo_f = v
                    if v > hi_f:
                        hi_f = v
                const_flags.append(lo_f == hi_f)
            dw = [D.from_float(w) for w in raw_weights]
            act_sum = sum((dw[j] for j in range(cols) if not const_flags[j]), D(0))
            ref_eff_w = [0.0 if const_flags[j] else float(dw[j] / act_sum) for j in range(cols)]
        parts.append(vp.compare_arrays(parsed["weights"], ref_eff_w))
        spot = ref_dec.spot_check_decimal(rows, cols, vals, dirs, checked_rows, [], weights_verified=parsed["weights"])
        w_err = abs(sum(parsed["weights"]) - 1.0)
        parts.append(vp.compare_arrays([parsed["d_plus"][i] for i in checked_rows], [spot["rows"][i]["d_plus"] for i in checked_rows]))
        parts.append(vp.compare_arrays([parsed["d_minus"][i] for i in checked_rows], [spot["rows"][i]["d_minus"] for i in checked_rows]))
        parts.append(vp.compare_arrays([parsed["scores"][i] for i in checked_rows], [spot["rows"][i]["score"] for i in checked_rows]))
        rank_match = True  # verified exact descending & non-chaining 1e-12 grouping on all rows by _check_properties
        ref_method = "independent_decimal_weights+conditional_topsis_decimal_verification(full_rows)+full_array_properties"
        cov_rows = checked_rows
        cov_cols = []
    else:
        spot = ref_dec.spot_check_decimal(rows, cols, vals, dirs, checked_rows, checked_cols, weights_verified=parsed["weights"])
        parts.append(vp.compare_arrays([parsed["entropy"][j] for j in checked_cols], [spot["columns"][j]["entropy"] for j in checked_cols]))
        parts.append(vp.compare_arrays([parsed["d_plus"][i] for i in checked_rows], [spot["rows"][i]["d_plus"] for i in checked_rows]))
        parts.append(vp.compare_arrays([parsed["d_minus"][i] for i in checked_rows], [spot["rows"][i]["d_minus"] for i in checked_rows]))
        parts.append(vp.compare_arrays([parsed["scores"][i] for i in checked_rows], [spot["rows"][i]["score"] for i in checked_rows]))
        w_err = abs(sum(parsed["weights"]) - 1.0)
        const_match = True
        rank_match = True
        ref_method = "independent_decimal_reference(full_cols)+conditional_topsis_verification(full_rows)"
        cov_rows = checked_rows
        cov_cols = checked_cols

    del info
    merged = vp.merge_stats(parts)
    if merged["tolerance_violation_count"] != 0 or merged["max_tolerance_ratio"] > 1.0:
        raise RuntimeError(f"bloodmodel/b Decimal spot check failed ({workload} {rows}x{cols}): {merged}")

    return {
        "verification_scope": "stratified_spot_check",
        "reference_method": ref_method,
        "reference_precision": ref_dec.DEFAULT_PREC,
        "max_abs_error": float(merged["max_abs_error"]),
        "max_rel_error": None if merged["max_rel_error"] is None else float(merged["max_rel_error"]),
        "max_ulp_distance": int(merged["max_ulp_distance"]),
        "tolerance_violation_count": int(merged["tolerance_violation_count"]),
        "max_tolerance_ratio": float(merged["max_tolerance_ratio"]),
        "weight_sum_abs_error": w_err,
        "non_finite_count": int(merged["non_finite_count"]),
        "constant_column_match": const_match,
        "rank_exact_match": rank_match,
        "coverage": {
            "target": "multiple",
            "checked_count": int(merged["count"]),
            "total_count": vp.expected_float_count(workload, rows, cols),
            "checked_indices": [],
            "checked_rows": cov_rows,
            "checked_columns": cov_cols,
            "by_object": None,
        },
    }


def verify_eligibility(out_dir: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    """Run fresh numerical eligibility checks for every combo under current runner hashes."""
    elig_path = out_dir / "eligibility_evidence.json"
    if elig_path.exists():
        elig = json.loads(elig_path.read_text(encoding="utf-8"))
    else:
        elig = {"generated_utc": utc_now(), "entries": {}, "feasibility_probes": {}}

    datasets_dir = out_dir / "datasets"
    cat = {r["key"]: r for r in runner_catalog()}
    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)

    # Group required (shape_id, distribution) -> workloads
    work_groups: list[tuple[str, str, list[str]]] = []
    for sid in CORE_SHAPES:
        work_groups.append((sid, "uniform", list(WORKLOADS)))
    for sid in EXTENDED_SHAPES:
        for dist in EXTENDED_DISTRIBUTIONS:
            work_groups.append((sid, dist, ["entropy_topsis"]))

    for sid, dist, wls in work_groups:
        entry, in_p = _ensure_dataset(datasets_dir, sid, dist)
        rows, cols = entry["rows"], entry["cols"]
        ds_sha = entry["file_sha256"]
        timeout_s = TIMEOUT_S_BY_SHAPE[sid]

        # Check if all combos for this (sid, dist) are already verified with matching hashes
        all_keys_done = True
        for wl in wls:
            for rkey in cat:
                ck = f"{sid}|{dist}|{wl}|{rkey}"
                prev = elig["entries"].get(ck)
                if prev is None:
                    all_keys_done = False
                    break
                if prev.get("dataset_sha256") != ds_sha or prev.get("runner_source_sha256") != cfg["runners"][rkey]["source_sha256"]:
                    all_keys_done = False
                    break
                if prev.get("runner_binary_sha256") != cfg["runners"][rkey]["binary_sha256"]:
                    all_keys_done = False
                    break
            if not all_keys_done:
                break
        if all_keys_done:
            print(f"[ELIG CACHED] {sid} {dist}", flush=True)
            continue

        print(f"=== VERIFY ELIGIBILITY: {sid} ({rows}x{cols}) {dist} ===", flush=True)
        use_full_decimal = (rows * cols) <= 1_000

        # Independent feasibility probe for python_pure on 10M shapes (once per shape)
        py_10m_skip: dict[str, dict[str, Any]] = {}
        if sid in ISO_10M_SHAPES:
            for py_key in ("python_pure_a", "python_pure_b"):
                pk = f"{sid}|{dist}|{py_key}"
                if pk in elig["feasibility_probes"]:
                    py_10m_skip[py_key] = elig["feasibility_probes"][pk]
                    continue
                r = cat[py_key]
                t0 = time.perf_counter()
                try:
                    proc = subprocess.run(
                        [*r["bench_cmd"], "--input", str(in_p), "--workload", "entropy_topsis", "--track", r["track_short"], "--warmup", "0", "--batch", "1", "--samples", "1"],
                        capture_output=True, text=True, env=env, timeout=timeout_s, check=False,
                    )
                    wall_s = time.perf_counter() - t0
                    data = json.loads([ln for ln in proc.stdout.splitlines() if ln.strip()][-1])
                    iter_ns = float(data["time_per_iteration_ns"][0])
                    iter_s = iter_ns / 1e9
                    # Projected cost for 2 rounds x (1 checksum + 3 warmup + 5 samples) = 18 iterations
                    proj_round_s = 9.0 * iter_s + max(0.0, wall_s - 2.0 * iter_s)
                    proj_total_s = 2.0 * proj_round_s
                    fits = (proj_round_s < timeout_s) and (proj_total_s <= MAX_PROJECTED_COMBO_WALL_S)
                    probe_rec = {
                        "status": "FEASIBLE" if fits else "RESOURCE_LIMIT",
                        "single_iter_ns": iter_ns,
                        "single_iter_s": round(iter_s, 3),
                        "probe_wall_s": round(wall_s, 3),
                        "projected_round_s": round(proj_round_s, 2),
                        "projected_combo_wall_s": round(proj_total_s, 2),
                        "budget_round_timeout_s": timeout_s,
                        "budget_combo_wall_s": MAX_PROJECTED_COMBO_WALL_S,
                    }
                except subprocess.TimeoutExpired:
                    probe_rec = {
                        "status": "TIMEOUT",
                        "single_iter_ns": None,
                        "single_iter_s": None,
                        "probe_wall_s": timeout_s,
                        "projected_round_s": None,
                        "projected_combo_wall_s": None,
                        "budget_round_timeout_s": timeout_s,
                        "budget_combo_wall_s": MAX_PROJECTED_COMBO_WALL_S,
                    }
                elig["feasibility_probes"][pk] = probe_rec
                py_10m_skip[py_key] = probe_rec
                print(f"  [FEASIBILITY 10M] {sid} {py_key}: {probe_rec}", flush=True)

        with tempfile.TemporaryDirectory(prefix=f"bm-elig-{sid}-") as td:
            tdp = Path(td)
            info_small = common.read_bmds(in_p) if use_full_decimal else None
            for wl in wls:
                ref_dec_out = (
                    ref_dec.evaluate_decimal(rows, cols, info_small["values"], info_small["directions"], info_small["weights"], wl)
                    if use_full_decimal and info_small is not None
                    else None
                )
                ref_bmout_path = tdp / f"{sid}_{dist}_{wl}_bloodmodel_b.bmout"
                # Always run bloodmodel_b first
                ordered_keys = ["bloodmodel_b"] + [k for k in cat if k != "bloodmodel_b"]
                for rkey in ordered_keys:
                    ck = f"{sid}|{dist}|{wl}|{rkey}"
                    r = cat[rkey]
                    if rkey in py_10m_skip and py_10m_skip[rkey]["status"] != "FEASIBLE":
                        pr = py_10m_skip[rkey]
                        elig["entries"][ck] = {
                            "eligible": False,
                            "status": pr["status"],
                            "dataset_id": entry["dataset_id"],
                            "dataset_sha256": ds_sha,
                            "runner_source_sha256": cfg["runners"][rkey]["source_sha256"],
                            "runner_binary_sha256": cfg["runners"][rkey]["binary_sha256"],
                            "feasibility": pr,
                            "verified_utc": utc_now(),
                        }
                        continue

                    out_p = ref_bmout_path if rkey == "bloodmodel_b" else (tdp / f"{sid}_{dist}_{wl}_{rkey}.bmout")
                    meta, parsed = vp.run_impl(r["verify_cmd"], r["track_short"], in_p, wl, out_p, entry["dataset_id"], timeout_s=timeout_s)
                    if meta["status"] != "ok" or parsed is None:
                        raise RuntimeError(f"Verification failed for {ck}: {meta}")

                    if use_full_decimal and ref_dec_out is not None:
                        cmp_res = vp.compare_outputs(
                            wl, parsed, ref_dec_out, ref_constant_mask=ref_dec_out.get("constant_mask"), rows=rows, cols=cols
                        )
                        if not cmp_res["passed"]:
                            raise RuntimeError(f"Decimal parity failed for {ck}: {cmp_res}")
                        acc = vp.build_accuracy_metrics(wl, rows, cols, cmp_res)
                    elif rkey == "bloodmodel_b":
                        acc = _verify_blood_stratified(wl, rows, cols, in_p, parsed)
                    else:
                        props_ok, prop_issues = vl._check_properties(parsed, rows, cols, workload=wl)
                        if not props_ok:
                            raise RuntimeError(f"Property check failed for {ck}: {prop_issues}")
                        ref_data = common.read_bmout(ref_bmout_path)
                        # For entropy_weights, provide exact constant_mask from raw matrix
                        ref_cm = ref_data.get("constant_mask")
                        if wl == "entropy_weights" and ref_cm is None:
                            raw_info = common.read_bmds(in_p)
                            vals_r = raw_info["values"]
                            ref_cm = []
                            for j in range(cols):
                                lo_f = hi_f = vals_r[j]
                                for i in range(1, rows):
                                    v = vals_r[i * cols + j]
                                    if v < lo_f:
                                        lo_f = v
                                    if v > hi_f:
                                        hi_f = v
                                ref_cm.append(lo_f == hi_f)
                            del raw_info
                        cmp_res = vp.compare_outputs(wl, parsed, ref_data, ref_constant_mask=ref_cm, rows=rows, cols=cols)
                        del ref_data
                        if not cmp_res["passed"]:
                            raise RuntimeError(f"Cross-impl parity failed for {ck}: {cmp_res}")
                        acc = vp.build_accuracy_metrics(
                            wl,
                            rows,
                            cols,
                            cmp_res,
                            verification_scope="full_cross_language",
                            reference_method="cross_implementation_agreement_vs_verified_bloodmodel_b",
                            reference_precision="ieee754_binary64",
                        )

                    elig["entries"][ck] = {
                        "eligible": True,
                        "status": "PASS",
                        "dataset_id": entry["dataset_id"],
                        "dataset_sha256": ds_sha,
                        "input_values_fnv1a64": meta["input_values_fnv1a64"],
                        "expected_checksum_u64": meta["checksum_u64"],
                        "runner_source_sha256": cfg["runners"][rkey]["source_sha256"],
                        "runner_binary_sha256": cfg["runners"][rkey]["binary_sha256"],
                        "accuracy_metrics": acc,
                        "verified_utc": utc_now(),
                    }
                    print(
                        f"  [OK] {sid:4s} {dist:21s} {wl:15s} {rkey:14s} | scope={acc['verification_scope']} "
                        f"max_abs={acc['max_abs_error']:.2e} max_ratio={acc['max_tolerance_ratio']:.2e} chk={meta['checksum_u64']}",
                        flush=True,
                    )
                    if out_p != ref_bmout_path and out_p.exists():
                        out_p.unlink(missing_ok=True)
                    del parsed
                    gc.collect()
                if ref_bmout_path.exists():
                    ref_bmout_path.unlink(missing_ok=True)
        elig_path.write_text(json.dumps(elig, indent=2) + "\n", encoding="utf-8")
    return elig


def _run_bench_subprocess(
    bench_cmd: list[str],
    track_short: str,
    input_path: Path,
    workload: str,
    *,
    warmup: int,
    batch: int,
    samples: int,
    target_ms: int,
    timeout_s: float,
) -> dict[str, Any]:
    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)
    cmd = [
        *bench_cmd,
        "--input",
        str(input_path),
        "--workload",
        workload,
        "--track",
        track_short,
        "--warmup",
        str(warmup),
        "--batch",
        str(batch),
        "--samples",
        str(samples),
        "--target-ms",
        str(target_ms),
    ]
    t0 = time.perf_counter_ns()
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout_s, check=False)
    wall_ns = time.perf_counter_ns() - t0
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if not lines:
        raise RuntimeError(f"Empty bench stdout ({cmd}): stderr={proc.stderr}")
    data = json.loads(lines[-1])
    if proc.returncode != 0 or data.get("status") != "ok":
        raise RuntimeError(f"Bench command failed ({cmd}): {data} stderr={proc.stderr}")
    data["_subprocess_wall_ns"] = wall_ns
    return data


def calibrate_all(out_dir: Path, cfg: dict[str, Any], elig: dict[str, Any]) -> dict[str, Any]:
    """Run DCE 2x linearity check and freeze batch/warmup calibration per eligible combo."""
    cal_path = out_dir / "calibration.json"
    if cal_path.exists():
        cal = json.loads(cal_path.read_text(encoding="utf-8"))
    else:
        cal = {"generated_utc": utc_now(), "dce_2x_checks": [], "combos": {}}

    datasets_dir = out_dir / "datasets"
    cat = {r["key"]: r for r in runner_catalog()}

    # 1. DCE 2x batch linearity check on S (100x10) entropy_topsis
    if len(cal["dce_2x_checks"]) < len(cat):
        print("=== DCE 2x BATCH LINEARITY CHECK (S 100x10, entropy_topsis) ===", flush=True)
        _, s_in = _ensure_dataset(datasets_dir, "S", "uniform")
        cal["dce_2x_checks"] = []
        for rkey, r in cat.items():
            r1 = _run_bench_subprocess(r["bench_cmd"], r["track_short"], s_in, "entropy_topsis", warmup=20, batch=0, samples=5, target_ms=40, timeout_s=30.0)
            b1 = int(r1["batch_iterations_per_sample"])
            r2 = _run_bench_subprocess(r["bench_cmd"], r["track_short"], s_in, "entropy_topsis", warmup=20, batch=b1 * 2, samples=5, target_ms=40, timeout_s=30.0)
            m1 = statistics.median(r1["batch_elapsed_ns"])
            m2 = statistics.median(r2["batch_elapsed_ns"])
            ratio = m2 / m1 if m1 > 0 else 0.0
            ok = 1.6 <= ratio <= 2.4
            print(f"  {rkey:14s}: batch={b1}->{b1*2} | ratio={ratio:.3f} | ok={ok}", flush=True)
            cal["dce_2x_checks"].append({
                "runner_key": rkey,
                "batch_1x": b1,
                "batch_2x": b1 * 2,
                "median_1x_ns": m1,
                "median_2x_ns": m2,
                "ratio_2x_over_1x": ratio,
                "linear_ok": ok,
            })
        cal_path.write_text(json.dumps(cal, indent=2) + "\n", encoding="utf-8")

    # 2. Per-combo batch & warmup calibration
    all_combos = cfg["combos"]["core_uniform"] + cfg["combos"]["extended_stress"]
    for c in all_combos:
        sid, dist, wl, rkey = c["shape_id"], c["distribution"], c["workload"], c["runner_key"]
        ck = f"{sid}|{dist}|{wl}|{rkey}"
        ev = elig["entries"].get(ck)
        if not ev or not ev.get("eligible"):
            continue
        if ck in cal["combos"]:
            continue
        plan = SAMPLING_PLAN[sid]
        if sid in ISO_10M_SHAPES:
            cal["combos"][ck] = {
                "batch_iterations_per_sample": 1,
                "warmup_iterations": plan["min_warmup"],
                "est_iter_ns": None,
                "calibration_iterations": 0,
            }
            continue
        _, in_p = _ensure_dataset(datasets_dir, sid, dist)
        r = cat[rkey]
        res = _run_bench_subprocess(
            r["bench_cmd"],
            r["track_short"],
            in_p,
            wl,
            warmup=plan["min_warmup"],
            batch=0,
            samples=3,
            target_ms=plan["target_ms"],
            timeout_s=TIMEOUT_S_BY_SHAPE[sid],
        )
        est_ns = float(statistics.median(res["time_per_iteration_ns"]))
        batch = int(res["batch_iterations_per_sample"])
        # Ensure warmup runs at least warmup_ms (e.g. 200 ms) AND at least min_warmup iters, capped at 5000
        if est_ns > 0 and plan["warmup_ms"] > 0:
            w_by_time = int(math.ceil((plan["warmup_ms"] * 1e6) / est_ns))
        else:
            w_by_time = plan["min_warmup"]
        warmup_iters = min(5000, max(plan["min_warmup"], w_by_time))
        # Guard against slow python_pure on L/W2 exceeding round timeout:
        # round wall ~ (1 checksum + warmup + per_round * batch) * est_ns
        max_round_ns = TIMEOUT_S_BY_SHAPE[sid] * 0.65 * 1e9
        while batch > 1 and (1 + warmup_iters + plan["per_round"] * batch) * est_ns > max_round_ns:
            batch = max(1, batch // 2)
        cal["combos"][ck] = {
            "batch_iterations_per_sample": batch,
            "warmup_iterations": warmup_iters,
            "est_iter_ns": round(est_ns, 3),
            "calibration_iterations": int(res["calibration_iterations"]),
        }
        print(f"  [CAL] {ck:45s} | est={est_ns/1e3:9.1f} us | batch={batch:5d} | warmup={warmup_iters:4d}", flush=True)
        cal_path.write_text(json.dumps(cal, indent=2) + "\n", encoding="utf-8")

    return cal


def run_formal_timing(out_dir: Path, cfg: dict[str, Any], elig: dict[str, Any], cal: dict[str, Any]) -> None:
    """Execute interleaved randomized formal rounds with per-round checkpoints."""
    ckpt_dir = out_dir / "checkpoints"
    ckpt_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = out_dir / "datasets"
    cat = {r["key"]: r for r in runner_catalog()}
    seed = int(cfg["schedule_seed"])

    # Group combos by (shape_id, distribution, workload) for interleaved rounds across implementations
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for c in cfg["combos"]["core_uniform"] + cfg["combos"]["extended_stress"]:
        gk = (c["shape_id"], c["distribution"], c["workload"])
        groups.setdefault(gk, []).append(c)

    total_groups = len(groups)
    for g_idx, ((sid, dist, wl), items) in enumerate(groups.items(), start=1):
        plan = SAMPLING_PLAN[sid]
        n_rounds = plan["rounds"]
        per_round = plan["per_round"]
        timeout_s = TIMEOUT_S_BY_SHAPE[sid]
        entry, in_p = _ensure_dataset(datasets_dir, sid, dist)

        eligible_items = [
            c for c in items if elig["entries"].get(f"{sid}|{dist}|{wl}|{c['runner_key']}", {}).get("eligible")
        ]
        print(f"=== FORMAL [{g_idx}/{total_groups}] {sid} {dist} {wl} ({len(eligible_items)} impls x {n_rounds} rounds x {per_round} samples) ===", flush=True)

        for rnd in range(n_rounds):
            rnd_ckpt = ckpt_dir / f"{sid}__{dist}__{wl}__r{rnd}.json"
            if rnd_ckpt.exists():
                prev = json.loads(rnd_ckpt.read_text(encoding="utf-8"))
                if len(prev.get("runs", [])) == len(eligible_items):
                    continue
            ordered = deterministic_shuffle(eligible_items, seed, f"{sid}|{dist}|{wl}|r{rnd}")
            runs_out: list[dict[str, Any]] = []
            for pos, c in enumerate(ordered):
                rkey = c["runner_key"]
                ck = f"{sid}|{dist}|{wl}|{rkey}"
                ev = elig["entries"][ck]
                cal_c = cal["combos"][ck]
                r = cat[rkey]
                batch = int(cal_c["batch_iterations_per_sample"])
                warmup = int(cal_c["warmup_iterations"])
                t_start_utc = utc_now()
                try:
                    res = _run_bench_subprocess(
                        r["bench_cmd"],
                        r["track_short"],
                        in_p,
                        wl,
                        warmup=warmup,
                        batch=batch,
                        samples=per_round,
                        target_ms=0,
                        timeout_s=timeout_s,
                    )
                    if res["input_values_fnv1a64"] != ev["input_values_fnv1a64"]:
                        raise RuntimeError(f"Input FNV mismatch on {ck} r{rnd}")
                    if res["checksum_u64"] != ev["expected_checksum_u64"]:
                        raise RuntimeError(
                            f"Checksum mismatch on {ck} r{rnd}: got {res['checksum_u64']} != verified {ev['expected_checksum_u64']}"
                        )
                    if int(res["batch_iterations_per_sample"]) != batch:
                        raise RuntimeError(f"Batch mismatch on {ck} r{rnd}")
                    runs_out.append({
                        "runner_key": rkey,
                        "round": rnd,
                        "order_in_round": pos,
                        "timestamp_utc": t_start_utc,
                        "status": "PASS",
                        "warmup_iterations": warmup,
                        "batch_iterations_per_sample": batch,
                        "batch_elapsed_ns": res["batch_elapsed_ns"],
                        "time_per_iteration_ns": res["time_per_iteration_ns"],
                        "empty_loop_ns_per_iter": res["empty_loop_ns_per_iter"],
                        "checksum_u64": res["checksum_u64"],
                        "sink_guard": res["sink_guard"],
                        "subprocess_wall_ns": res["_subprocess_wall_ns"],
                    })
                except subprocess.TimeoutExpired:
                    print(f"  [TIMEOUT] {ck} r{rnd} (>{timeout_s}s)", flush=True)
                    runs_out.append({
                        "runner_key": rkey,
                        "round": rnd,
                        "order_in_round": pos,
                        "timestamp_utc": t_start_utc,
                        "status": "TIMEOUT",
                        "timeout_limit_ns": int(timeout_s * 1e9),
                        "elapsed_ns": float(timeout_s * 1e9),
                    })
            rnd_ckpt.write_text(
                json.dumps({"shape_id": sid, "distribution": dist, "workload": wl, "round": rnd, "runs": runs_out}, indent=2) + "\n",
                encoding="utf-8",
            )
            med_summary = " | ".join(
                f"{x['runner_key']}={statistics.median(x['time_per_iteration_ns'])/1e3:.1f}us"
                if x["status"] == "PASS"
                else f"{x['runner_key']}=TIMEOUT"
                for x in runs_out
            )
            print(f"  r{rnd}: {med_summary}", flush=True)


def run_overhead(out_dir: Path, cfg: dict[str, Any]) -> dict[str, Any]:
    """Measure cold runtime_init (20 samples) and dataset_load (10 samples on M/L/XL)."""
    ov_path = out_dir / "overhead_measurements.json"
    if ov_path.exists():
        print(f"[OVERHEAD CACHED] {ov_path}", flush=True)
        return json.loads(ov_path.read_text(encoding="utf-8"))

    cat = {r["key"]: r for r in runner_catalog()}
    runtime_keys = ["bloodmodel_b", "python_pure_a", "python_numpy_a", "rust_a"]
    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)
    seed = int(cfg["schedule_seed"])
    datasets_dir = out_dir / "datasets"

    print("=== OVERHEAD: runtime_init (4 runtimes x 20 interleaved cold starts) ===", flush=True)
    init_samples: dict[str, list[int]] = {k: [] for k in runtime_keys}
    init_order: list[dict[str, Any]] = []
    for rnd in range(20):
        order = deterministic_shuffle(runtime_keys, seed, f"runtime_init|r{rnd}")
        for pos, rkey in enumerate(order):
            r = cat[rkey]
            t0 = time.perf_counter_ns()
            proc = subprocess.run([*r["init_cmd"], "--track", r["track_short"]], capture_output=True, text=True, env=env, timeout=30, check=True)
            dt = time.perf_counter_ns() - t0
            data = json.loads([ln for ln in proc.stdout.splitlines() if ln.strip()][-1])
            assert data["status"] == "ok"
            init_samples[rkey].append(int(dt))
            init_order.append({"round": rnd, "pos": pos, "runner_key": rkey, "elapsed_ns": int(dt)})
    for rkey in runtime_keys:
        st = summary_stats([float(x) for x in init_samples[rkey]])
        print(f"  runtime_init {rkey:14s}: med={st['median_ns']/1e6:7.2f} ms | min={st['min_ns']/1e6:6.2f} | max={st['max_ns']/1e6:6.2f}", flush=True)

    print("=== OVERHEAD: dataset_load (4 runtimes x M/L/XL x 10 interleaved cold loads) ===", flush=True)
    load_results: dict[str, Any] = {}
    for sid in OVERHEAD_LOAD_SHAPES:
        entry, in_p = _ensure_dataset(datasets_dir, sid, "uniform")
        samples_map: dict[str, list[int]] = {k: [] for k in runtime_keys}
        order_log: list[dict[str, Any]] = []
        for rnd in range(10):
            order = deterministic_shuffle(runtime_keys, seed, f"dataset_load|{sid}|r{rnd}")
            for pos, rkey in enumerate(order):
                r = cat[rkey]
                proc = subprocess.run(
                    [*r["load_cmd"], "--input", str(in_p), "--track", r["track_short"]],
                    capture_output=True, text=True, env=env, timeout=TIMEOUT_S_BY_SHAPE[sid], check=True,
                )
                data = json.loads([ln for ln in proc.stdout.splitlines() if ln.strip()][-1])
                assert data["status"] == "ok"
                dt = int(data["load_elapsed_ns"])
                samples_map[rkey].append(dt)
                order_log.append({"round": rnd, "pos": pos, "runner_key": rkey, "load_elapsed_ns": dt})
        load_results[sid] = {
            "dataset_id": entry["dataset_id"],
            "dataset_sha256": entry["file_sha256"],
            "rows": entry["rows"],
            "cols": entry["cols"],
            "samples_ns": samples_map,
            "sample_order": order_log,
        }
        for rkey in runtime_keys:
            st = summary_stats([float(x) for x in samples_map[rkey]])
            print(f"  dataset_load {sid:4s} {rkey:14s}: med={st['median_ns']/1e6:8.2f} ms | min={st['min_ns']/1e6:7.2f} | max={st['max_ns']/1e6:7.2f}", flush=True)

    payload = {
        "generated_utc": utc_now(),
        "runtime_init": {"samples_ns": init_samples, "sample_order": init_order},
        "dataset_load": load_results,
    }
    ov_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def run_memory_measurements(out_dir: Path, cfg: dict[str, Any], elig: dict[str, Any]) -> dict[str, Any]:
    """Run independent multi-stage Peak RSS / Peak Commit probes across representative shapes."""
    mem_path = out_dir / "memory_measurements.json"
    if mem_path.exists():
        mem_data = json.loads(mem_path.read_text(encoding="utf-8"))
    else:
        mem_data = {"generated_utc": utc_now(), "repeats": 5, "entries": {}}

    cat = {r["key"]: r for r in runner_catalog()}
    datasets_dir = out_dir / "datasets"

    targets: list[tuple[str, str]] = [(sid, "entropy_topsis") for sid in MEMORY_SHAPES]
    for sid in ("L", "XL"):
        for wl in ("normalize", "entropy_weights", "topsis"):
            targets.append((sid, wl))

    for sid, wl in targets:
        entry, in_p = _ensure_dataset(datasets_dir, sid, "uniform")
        timeout_s = TIMEOUT_S_BY_SHAPE[sid]
        print(f"=== MEMORY PROBE: {sid} ({entry['rows']}x{entry['cols']}) {wl} ===", flush=True)
        for rkey, r in cat.items():
            mk = f"{sid}|uniform|{wl}|{rkey}"
            if mk in mem_data["entries"]:
                continue
            ev = elig["entries"].get(mk)
            if not ev or not ev.get("eligible"):
                mem_data["entries"][mk] = {
                    "shape_id": sid,
                    "workload": wl,
                    "runner_key": rkey,
                    "status": "SKIPPED",
                    "reason": "Skipped due to feasibility resource limit on 10M shape.",
                }
                continue
            init_cmd = [*r["init_cmd"], "--track", r["track_short"]]
            load_cmd = [*r["load_cmd"], "--input", str(in_p), "--track", r["track_short"]]
            full_cmd = [
                *r["bench_cmd"],
                "--input", str(in_p),
                "--workload", wl,
                "--track", r["track_short"],
                "--warmup", "0",
                "--batch", "1",
                "--samples", "1",
            ]
            staged = mem_probe.measure_staged_memory(
                init_cmd, load_cmd, full_cmd, env=SINGLE_THREAD_ENV, repeats=5, timeout_s=timeout_s
            )
            mem_data["entries"][mk] = {
                "shape_id": sid,
                "dataset_id": entry["dataset_id"],
                "dataset_sha256": entry["file_sha256"],
                "rows": entry["rows"],
                "cols": entry["cols"],
                "workload": wl,
                "runner_key": rkey,
                "implementation": r["implementation"],
                "track": r["track"],
                **staged,
            }
            init_mb = (staged["stages"]["runtime_init"]["peak_rss"]["median_bytes"] or 0) / (1024 * 1024)
            load_mb = (staged["stages"]["after_input_load"]["peak_rss"]["median_bytes"] or 0) / (1024 * 1024)
            full_mb = (staged["stages"]["full_workload"]["peak_rss"]["median_bytes"] or 0) / (1024 * 1024)
            delta_info = staged["derived_estimates"]["compute_delta_over_load"]
            delta_str = f"{delta_info['bytes']/(1024*1024):.2f} MiB" if delta_info["status"] == "estimated" else "unavailable"
            print(
                f"  {rkey:14s}: init={init_mb:6.2f} MiB | load={load_mb:7.2f} MiB | full={full_mb:7.2f} MiB | compute_delta={delta_str}",
                flush=True,
            )
            mem_path.write_text(json.dumps(mem_data, indent=2) + "\n", encoding="utf-8")
    return mem_data


def assemble_validate_and_summarize(
    out_dir: Path,
    cfg: dict[str, Any],
    cfg_sha: str,
    elig: dict[str, Any],
    cal: dict[str, Any],
    ov: dict[str, Any] | None,
    mem_data: dict[str, Any] | None,
) -> dict[str, Any]:
    """Assemble strict Schema v2.2.0 FORMAL records, validate all, and emit preliminary diagnostics."""
    ckpt_dir = out_dir / "checkpoints"
    env_info = cfg["environment"]
    hw_profile = _build_hw_profile(env_info)
    os_info = env_info["operating_system"]
    git_sha = cfg["git_commit_sha"]

    records: list[dict[str, Any]] = []
    provenance: dict[str, Any] = {}
    all_combos = cfg["combos"]["core_uniform"] + cfg["combos"]["extended_stress"]

    def _lookup_peak_rss(sid: str, dist: str, wl: str, rkey: str) -> int | None:
        if not mem_data or dist != "uniform":
            return None
        me = mem_data.get("entries", {}).get(f"{sid}|uniform|{wl}|{rkey}")
        if not me or me.get("status") != "ok":
            return None
        return me["stages"]["full_workload"]["peak_rss"]["median_bytes"]

    for c in all_combos:
        sid, dist, wl, rkey = c["shape_id"], c["distribution"], c["workload"], c["runner_key"]
        ck = f"{sid}|{dist}|{wl}|{rkey}"
        rm = cfg["runners"][rkey]
        ev = elig["entries"].get(ck, {})
        rows, cols, _ = common.SHAPE_SPECS[sid]
        scope = "end_to_end" if wl == "entropy_topsis" else "validated_api_call"
        exp_id = f"formal-{sid.lower()}-{dist}-{wl}-{rkey}"
        timeout_ns = int(TIMEOUT_S_BY_SHAPE[sid] * 1e9)
        plan = SAMPLING_PLAN[sid]

        if not ev.get("eligible"):
            pr = ev.get("feasibility", {})
            st = pr.get("status", "RESOURCE_LIMIT")
            exec_status = "TIMEOUT" if st == "TIMEOUT" else "SKIPPED"
            reason = (
                f"Independent 10M feasibility check exceeded budget: "
                f"single_iter={pr.get('single_iter_s')}s, projected_round={pr.get('projected_round_s')}s "
                f"(limit {pr.get('budget_round_timeout_s')}s), projected_combo={pr.get('projected_combo_wall_s')}s "
                f"(limit {pr.get('budget_combo_wall_s')}s)."
            )
            rec = {
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "is_synthetic_fixture": False,
                "run_phase": "FORMAL",
                "experiment_id": exp_id,
                "timestamp_utc": ev.get("verified_utc", utc_now()),
                "git_commit_sha": git_sha,
                "track": rm["track"],
                "implementation": rm["implementation"],
                "language": rm["language"],
                "compiler_version": rm["compiler_version"],
                "runtime_version": rm["runtime_version"],
                "optimization_flags": rm["optimization_flags"],
                "hardware_profile": hw_profile,
                "operating_system": os_info,
                "thread_count": 1,
                "dataset_id": ev.get("dataset_id", f"{sid.lower()}_{rows}x{cols}_{dist}"),
                "dataset_sha256": ev.get("dataset_sha256"),
                "rows": rows,
                "cols": cols,
                "distribution": dist,
                "workload": wl,
                "measurement_scope": scope,
                "start_mode": "warm",
                "warmup_iterations": 0,
                "repetitions": 0,
                "batch_iterations_per_sample": 1,
                "timing_unit": "ns",
                "memory_unit": "bytes",
                "sample_semantics": SAMPLE_SEMANTICS,
                "raw_timing_ns": None,
                "timeout_limit_ns": timeout_ns,
                "elapsed_ns": float(pr["single_iter_ns"]) if pr.get("single_iter_ns") is not None else float(timeout_ns),
                "peak_rss_bytes": None,
                "accuracy_metrics": None,
                "result_checksum": None,
                "checksum_scope": "same_implementation_determinism_only",
                "execution_status": exec_status,
                "validation_status": "SKIPPED",
                "error_type": "TimeoutError" if exec_status == "TIMEOUT" else "ResourceLimit",
                "failure_reason": reason,
            }
            records.append(rec)
            provenance[exp_id] = {
                "group": c["group"],
                "runner_source_sha256": rm["source_sha256"],
                "runner_binary_sha256": rm["binary_sha256"],
                "thread_env": SINGLE_THREAD_ENV,
                "feasibility": pr,
            }
            continue

        # Collect all rounds from checkpoints
        raw_batch_ns: list[int] = []
        per_iter_ns: list[float] = []
        sample_order: list[dict[str, Any]] = []
        empty_loops: list[float] = []
        sink_guards: list[str] = []
        timed_out = False
        last_ts = utc_now()
        batch_val = int(cal["combos"][ck]["batch_iterations_per_sample"])
        warmup_val = int(cal["combos"][ck]["warmup_iterations"])

        for rnd in range(plan["rounds"]):
            rnd_ckpt = ckpt_dir / f"{sid}__{dist}__{wl}__r{rnd}.json"
            if not rnd_ckpt.exists():
                raise RuntimeError(f"Missing checkpoint {rnd_ckpt}")
            data = json.loads(rnd_ckpt.read_text(encoding="utf-8"))
            match = [x for x in data["runs"] if x["runner_key"] == rkey]
            if not match:
                raise RuntimeError(f"Missing {rkey} in {rnd_ckpt}")
            run_entry = match[0]
            last_ts = run_entry["timestamp_utc"]
            if run_entry["status"] != "PASS":
                timed_out = True
                break
            raw_batch_ns.extend(int(v) for v in run_entry["batch_elapsed_ns"])
            per_iter_ns.extend(float(v) for v in run_entry["time_per_iteration_ns"])
            empty_loops.append(float(run_entry["empty_loop_ns_per_iter"]))
            sink_guards.append(str(run_entry["sink_guard"]))
            sample_order.append({
                "round": rnd,
                "order_in_round": run_entry["order_in_round"],
                "timestamp_utc": run_entry["timestamp_utc"],
                "sample_count": len(run_entry["batch_elapsed_ns"]),
            })

        if timed_out:
            rec = {
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "is_synthetic_fixture": False,
                "run_phase": "FORMAL",
                "experiment_id": exp_id,
                "timestamp_utc": last_ts,
                "git_commit_sha": git_sha,
                "track": rm["track"],
                "implementation": rm["implementation"],
                "language": rm["language"],
                "compiler_version": rm["compiler_version"],
                "runtime_version": rm["runtime_version"],
                "optimization_flags": rm["optimization_flags"],
                "hardware_profile": hw_profile,
                "operating_system": os_info,
                "thread_count": 1,
                "dataset_id": ev["dataset_id"],
                "dataset_sha256": ev["dataset_sha256"],
                "rows": rows,
                "cols": cols,
                "distribution": dist,
                "workload": wl,
                "measurement_scope": scope,
                "start_mode": "warm",
                "warmup_iterations": warmup_val,
                "repetitions": 0,
                "batch_iterations_per_sample": batch_val,
                "timing_unit": "ns",
                "memory_unit": "bytes",
                "sample_semantics": SAMPLE_SEMANTICS,
                "raw_timing_ns": None,
                "timeout_limit_ns": timeout_ns,
                "elapsed_ns": float(timeout_ns),
                "peak_rss_bytes": None,
                "accuracy_metrics": None,
                "result_checksum": None,
                "checksum_scope": "same_implementation_determinism_only",
                "execution_status": "TIMEOUT",
                "validation_status": "NOT_APPLICABLE",
                "error_type": "TimeoutError",
                "failure_reason": f"Subprocess exceeded {TIMEOUT_S_BY_SHAPE[sid]}s round timeout.",
            }
        else:
            rec = {
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "is_synthetic_fixture": False,
                "run_phase": "FORMAL",
                "experiment_id": exp_id,
                "timestamp_utc": last_ts,
                "git_commit_sha": git_sha,
                "track": rm["track"],
                "implementation": rm["implementation"],
                "language": rm["language"],
                "compiler_version": rm["compiler_version"],
                "runtime_version": rm["runtime_version"],
                "optimization_flags": rm["optimization_flags"],
                "hardware_profile": hw_profile,
                "operating_system": os_info,
                "thread_count": 1,
                "dataset_id": ev["dataset_id"],
                "dataset_sha256": ev["dataset_sha256"],
                "rows": rows,
                "cols": cols,
                "distribution": dist,
                "workload": wl,
                "measurement_scope": scope,
                "start_mode": "warm",
                "warmup_iterations": warmup_val,
                "repetitions": len(raw_batch_ns),
                "batch_iterations_per_sample": batch_val,
                "timing_unit": "ns",
                "memory_unit": "bytes",
                "sample_semantics": SAMPLE_SEMANTICS,
                "raw_timing_ns": raw_batch_ns,
                "timeout_limit_ns": timeout_ns,
                "elapsed_ns": float(sum(raw_batch_ns)),
                "peak_rss_bytes": _lookup_peak_rss(sid, dist, wl, rkey),
                "accuracy_metrics": ev["accuracy_metrics"],
                "result_checksum": ev["expected_checksum_u64"],
                "checksum_scope": "same_implementation_determinism_only",
                "execution_status": "PASS",
                "validation_status": "PASS",
                "error_type": None,
                "failure_reason": None,
            }
        records.append(rec)
        provenance[exp_id] = {
            "group": c["group"],
            "shape_id": sid,
            "runner_key": rkey,
            "runner_source_sha256": rm["source_sha256"],
            "runner_binary_sha256": rm["binary_sha256"],
            "thread_env": SINGLE_THREAD_ENV,
            "sample_order": sample_order,
            "per_iter_ns": per_iter_ns,
            "empty_loop_ns_per_iter": empty_loops,
            "sink_guards": sink_guards,
            "calibration": cal["combos"].get(ck),
        }

    # Explicit UNSUPPORTED records
    for u in cfg["combos"]["unsupported"]:
        rkey = u["runner_key"]
        rm = cfg["runners"][rkey]
        exp_id = f"formal-unsupported-{rkey}-{u['measurement_scope']}"
        records.append({
            "schema_version": common.RESULTS_SCHEMA_VERSION,
            "is_synthetic_fixture": False,
            "run_phase": "FORMAL",
            "experiment_id": exp_id,
            "timestamp_utc": utc_now(),
            "git_commit_sha": git_sha,
            "track": u.get("track_requested", rm["track"]),
            "implementation": rm["implementation"],
            "language": rm["language"],
            "compiler_version": rm["compiler_version"],
            "runtime_version": rm["runtime_version"],
            "optimization_flags": rm["optimization_flags"],
            "hardware_profile": hw_profile,
            "operating_system": os_info,
            "thread_count": 1,
            "dataset_id": None,
            "dataset_sha256": None,
            "rows": None,
            "cols": None,
            "distribution": None,
            "workload": u["workload"],
            "measurement_scope": u["measurement_scope"],
            "start_mode": "warm",
            "warmup_iterations": 0,
            "repetitions": 0,
            "batch_iterations_per_sample": 1,
            "timing_unit": "ns",
            "memory_unit": "bytes",
            "sample_semantics": SAMPLE_SEMANTICS,
            "raw_timing_ns": None,
            "timeout_limit_ns": None,
            "elapsed_ns": None,
            "peak_rss_bytes": None,
            "accuracy_metrics": None,
            "result_checksum": None,
            "checksum_scope": "same_implementation_determinism_only",
            "execution_status": "UNSUPPORTED",
            "validation_status": "NOT_APPLICABLE",
            "error_type": "Unsupported",
            "failure_reason": u["reason"],
        })

    # Overhead records (runtime_init and dataset_load)
    if ov:
        for rkey, samples in ov["runtime_init"]["samples_ns"].items():
            rm = cfg["runners"][rkey]
            exp_id = f"formal-overhead-runtime-init-{rkey}"
            records.append({
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "is_synthetic_fixture": False,
                "run_phase": "FORMAL",
                "experiment_id": exp_id,
                "timestamp_utc": ov["generated_utc"],
                "git_commit_sha": git_sha,
                "track": rm["track"],
                "implementation": rm["implementation"],
                "language": rm["language"],
                "compiler_version": rm["compiler_version"],
                "runtime_version": rm["runtime_version"],
                "optimization_flags": rm["optimization_flags"],
                "hardware_profile": hw_profile,
                "operating_system": os_info,
                "thread_count": 1,
                "dataset_id": None,
                "dataset_sha256": None,
                "rows": None,
                "cols": None,
                "distribution": None,
                "workload": None,
                "measurement_scope": "runtime_init",
                "start_mode": "cold",
                "warmup_iterations": 0,
                "repetitions": len(samples),
                "batch_iterations_per_sample": 1,
                "timing_unit": "ns",
                "memory_unit": "bytes",
                "sample_semantics": SAMPLE_SEMANTICS,
                "raw_timing_ns": samples,
                "timeout_limit_ns": 30_000_000_000,
                "elapsed_ns": float(sum(samples)),
                "peak_rss_bytes": None,
                "accuracy_metrics": None,
                "result_checksum": None,
                "checksum_scope": "same_implementation_determinism_only",
                "execution_status": "PASS",
                "validation_status": "NOT_APPLICABLE",
                "error_type": None,
                "failure_reason": None,
            })
        for sid, linfo in ov["dataset_load"].items():
            for rkey, samples in linfo["samples_ns"].items():
                rm = cfg["runners"][rkey]
                exp_id = f"formal-overhead-dataset-load-{sid.lower()}-{rkey}"
                records.append({
                    "schema_version": common.RESULTS_SCHEMA_VERSION,
                    "is_synthetic_fixture": False,
                    "run_phase": "FORMAL",
                    "experiment_id": exp_id,
                    "timestamp_utc": ov["generated_utc"],
                    "git_commit_sha": git_sha,
                    "track": rm["track"],
                    "implementation": rm["implementation"],
                    "language": rm["language"],
                    "compiler_version": rm["compiler_version"],
                    "runtime_version": rm["runtime_version"],
                    "optimization_flags": rm["optimization_flags"],
                    "hardware_profile": hw_profile,
                    "operating_system": os_info,
                    "thread_count": 1,
                    "dataset_id": linfo["dataset_id"],
                    "dataset_sha256": linfo["dataset_sha256"],
                    "rows": linfo["rows"],
                    "cols": linfo["cols"],
                    "distribution": "uniform",
                    "workload": None,
                    "measurement_scope": "dataset_load",
                    "start_mode": "cold",
                    "warmup_iterations": 0,
                    "repetitions": len(samples),
                    "batch_iterations_per_sample": 1,
                    "timing_unit": "ns",
                    "memory_unit": "bytes",
                    "sample_semantics": SAMPLE_SEMANTICS,
                    "raw_timing_ns": samples,
                    "timeout_limit_ns": int(TIMEOUT_S_BY_SHAPE[sid] * 1e9),
                    "elapsed_ns": float(sum(samples)),
                    "peak_rss_bytes": None,
                    "accuracy_metrics": None,
                    "result_checksum": None,
                    "checksum_scope": "same_implementation_determinism_only",
                    "execution_status": "PASS",
                    "validation_status": "NOT_APPLICABLE",
                    "error_type": None,
                    "failure_reason": None,
                })

    # Strict validation & data quality audit across ALL records
    seen_ids: set[str] = set()
    schema_errors: list[str] = []
    ranking_eligible_count = 0
    pilot_contamination_count = 0
    synthetic_count = 0
    status_counts: dict[str, int] = {}
    math_diagnostics: list[dict[str, Any]] = []
    high_cv_anomalies: list[dict[str, Any]] = []

    for rec in records:
        eid = rec["experiment_id"]
        if eid in seen_ids:
            schema_errors.append(f"Duplicate experiment_id: {eid}")
        seen_ids.add(eid)
        if rec["run_phase"] == "PILOT":
            pilot_contamination_count += 1
        if rec["is_synthetic_fixture"]:
            synthetic_count += 1
        st_key = f"{rec['measurement_scope']}:{rec['execution_status']}"
        status_counts[st_key] = status_counts.get(st_key, 0) + 1
        try:
            common.validate_result_record(rec)
        except Exception as exc:
            schema_errors.append(f"{eid}: {exc}")
            continue
        if rec["measurement_scope"] in common.MATH_SCOPES and rec["execution_status"] == "PASS":
            if not common.is_eligible_for_ranking(rec):
                schema_errors.append(f"{eid}: PASS math record failed is_eligible_for_ranking()")
            else:
                ranking_eligible_count += 1
            per_iter = [x / rec["batch_iterations_per_sample"] for x in rec["raw_timing_ns"]]
            diag = summary_stats(per_iter)
            prov = provenance.get(eid, {})
            entry_diag = {
                "experiment_id": eid,
                "group": prov.get("group"),
                "shape_id": prov.get("shape_id"),
                "distribution": rec["distribution"],
                "workload": rec["workload"],
                "runner_key": prov.get("runner_key"),
                "implementation": rec["implementation"],
                "track": rec["track"],
                "batch_iterations_per_sample": rec["batch_iterations_per_sample"],
                "warmup_iterations": rec["warmup_iterations"],
                "peak_rss_bytes": rec["peak_rss_bytes"],
                **diag,
            }
            math_diagnostics.append(entry_diag)
            if diag["cv"] > 0.10:
                high_cv_anomalies.append(entry_diag)

    (out_dir / "formal_records.json").write_text(
        json.dumps(
            {
                "run_phase": "FORMAL",
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "config_sha256": cfg_sha,
                "generated_utc": utc_now(),
                "record_count": len(records),
                "records": records,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (out_dir / "sample_provenance.json").write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")

    summary = {
        "notice": "Preliminary formal measurements. Pending independent statistical review.",
        "generated_utc": utc_now(),
        "config_sha256": cfg_sha,
        "git_commit_sha": git_sha,
        "total_records": len(records),
        "schema_valid_records": len(records) - len(schema_errors),
        "schema_error_count": len(schema_errors),
        "schema_errors": schema_errors,
        "ranking_eligible_math_records": ranking_eligible_count,
        "pilot_contamination_count": pilot_contamination_count,
        "synthetic_contamination_count": synthetic_count,
        "status_counts": status_counts,
        "dce_2x_checks": cal.get("dce_2x_checks", []),
        "high_cv_gt_0_10_count": len(high_cv_anomalies),
        "high_cv_anomalies": high_cv_anomalies,
        "math_diagnostics": math_diagnostics,
    }
    (out_dir / "preliminary_diagnostics.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"VALIDATION_COMPLETE: total={len(records)} schema_errors={len(schema_errors)} "
        f"ranking_eligible={ranking_eligible_count} pilot_contamination={pilot_contamination_count} "
        f"high_cv_gt_10pct={len(high_cv_anomalies)}",
        flush=True,
    )
    if schema_errors:
        for e in schema_errors[:20]:
            print(f"  SCHEMA_ERR: {e}", flush=True)
        raise SystemExit(1)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="BloodModel formal cross-language benchmark driver.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=BENCH_ROOT / "results" / "raw" / "formal_run",
        help="Output directory (gitignored under results/raw/).",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SCHEDULE_SEED)
    parser.add_argument("--freeze-config", action="store_true")
    parser.add_argument(
        "--allow-legacy-crlf-config",
        action="store_true",
        help="Allow resuming historical CRLF-encoded config if canonical LF SHA-256 matches.",
    )
    parser.add_argument("--verify-eligibility", action="store_true")
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--run-formal", action="store_true")
    parser.add_argument("--run-overhead", action="store_true")
    parser.add_argument("--run-memory", action="store_true")
    parser.add_argument("--validate-and-summarize", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = out_dir / "experiment_config.json"
    sha_path = out_dir / "experiment_config.sha256"

    if args.freeze_config or args.all or not cfg_path.exists():
        cfg, cfg_sha = freeze_config(out_dir, schedule_seed=args.seed)
    else:
        hash_check = verify_config_hash(
            cfg_path,
            sha_path,
            allow_legacy_crlf=args.allow_legacy_crlf_config,
        )
        cfg = json.loads(cfg_path.read_bytes().decode("utf-8"))
        cfg_sha = hash_check["recorded_sha256"]
        if hash_check["status"] == "legacy_crlf_match":
            print(
                f"WARNING: Resuming legacy CRLF config ({hash_check['raw_file_sha256']} -> "
                f"canonical LF {hash_check['canonical_lf_sha256']}).",
                flush=True,
            )

    elig_path = out_dir / "eligibility_evidence.json"
    if args.verify_eligibility or args.all:
        elig = verify_eligibility(out_dir, cfg)
    elif elig_path.exists():
        elig = json.loads(elig_path.read_text(encoding="utf-8"))
    else:
        elig = {"entries": {}}

    cal_path = out_dir / "calibration.json"
    if args.calibrate or args.all:
        cal = calibrate_all(out_dir, cfg, elig)
    elif cal_path.exists():
        cal = json.loads(cal_path.read_text(encoding="utf-8"))
    else:
        cal = {"combos": {}}

    if args.run_formal or args.all:
        run_formal_timing(out_dir, cfg, elig, cal)

    ov_path = out_dir / "overhead_measurements.json"
    if args.run_overhead or args.all:
        ov = run_overhead(out_dir, cfg)
    elif ov_path.exists():
        ov = json.loads(ov_path.read_text(encoding="utf-8"))
    else:
        ov = None

    mem_path = out_dir / "memory_measurements.json"
    if args.run_memory or args.all:
        mem_data = run_memory_measurements(out_dir, cfg, elig)
    elif mem_path.exists():
        mem_data = json.loads(mem_path.read_text(encoding="utf-8"))
    else:
        mem_data = None

    if args.validate_and_summarize or args.all:
        assemble_validate_and_summarize(out_dir, cfg, cfg_sha, elig, cal, ov, mem_data)


if __name__ == "__main__":
    main()
