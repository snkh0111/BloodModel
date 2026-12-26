"""Controlled replication and sensitivity experiment runner (G1, G2, G3).

Runs each experiment group in its own isolated subdirectory with:
- Deterministic UTF-8 LF config hashing (``sha256-utf8-lf-v1``)
- Read-only reuse of existing BMDS0001 datasets with SHA-256 verification
- Fresh numerical eligibility verification per runner/binary hash
- Unique, unambiguous ``runner_key`` and ``experiment_id`` per condition
  (e.g., ``bloodmodel_b__pinned``, ``rust_b_overflow_yes``)
- Pre-start child-process CPU affinity pinning via ``win_affinity``
- Single-thread environment enforcement + live BLAS thread count probe
- Resumable per-round checkpoints and strict ``audit.py`` validation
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
import statistics
import subprocess
import sys
import tempfile
import time
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
REPO_ROOT = BENCH_ROOT.parent.parent
for _p in (
    BENCH_ROOT / "harness",
    BENCH_ROOT / "datasets",
    BENCH_ROOT / "verification",
    BENCH_ROOT / "analysis",
    HERE,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import audit as audit_mod  # noqa: E402
import common  # noqa: E402
import formal_runner  # noqa: E402
import win_affinity  # noqa: E402

SINGLE_THREAD_ENV = dict(formal_runner.SINGLE_THREAD_ENV)
MIN_FREE_MEM_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB safety pause threshold
SAMPLE_SEMANTICS = formal_runner.SAMPLE_SEMANTICS

G1_SHAPES = ("XL", "XXL", "ISO3", "W3")
G1_WORKLOADS = ("normalize", "entropy_weights", "topsis", "entropy_topsis")
G1_RUNNERS = ("bloodmodel_b", "rust_b", "rust_a", "python_numpy_a")

G2_COMBOS = (
    ("M", "normalize"),
    ("M", "entropy_weights"),
    ("M", "entropy_topsis"),
    ("L", "entropy_topsis"),
    ("W2", "entropy_topsis"),
)
G2_BASE_RUNNERS = ("bloodmodel_b", "rust_b", "python_numpy_a")

G3_SHAPES = ("M", "L", "XXL", "W3")
G3_WORKLOADS = ("normalize", "entropy_weights", "topsis", "entropy_topsis")
G3_RUNNERS = ("rust_b_overflow_no", "rust_b_overflow_yes", "bloodmodel_b")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _probe_blas_threads(env: dict[str, str]) -> dict[str, Any]:
    cmd = [
        sys.executable,
        "-c",
        "import json, numpy as np, threadpoolctl; print(json.dumps(threadpoolctl.threadpool_info()))",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=15, check=True)
        info = json.loads(proc.stdout.strip().splitlines()[-1])
        return {"status": "verified", "info": info}
    except Exception as exc:
        return {"status": "unavailable", "error": str(exc)}


def _build_runner_specs(
    *,
    rust_ovf_yes_bin: Path | None = None,
    pin_mask: int | None = None,
    pin_meta: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    base = {r["key"]: r for r in formal_runner.runner_catalog()}
    exe = ".exe" if sys.platform == "win32" else ""
    ovf_yes_path = rust_ovf_yes_bin or (
        BENCH_ROOT / "impl" / "rust" / "target_ovf_yes" / "release" / f"bm_rust{exe}"
    )

    specs: dict[str, dict[str, Any]] = {}
    for k in ("bloodmodel_b", "rust_b", "rust_a", "python_numpy_a"):
        r = dict(base[k])
        r["affinity_mode"] = "unpinned"
        r["affinity_mask"] = None
        r["overflow_checks"] = "enabled" if k == "bloodmodel_b" else ("disabled" if k.startswith("rust_") else "n/a")
        specs[k] = r

    # G2 pinned/unpinned condition-tagged runner keys
    for k in G2_BASE_RUNNERS:
        r_un = dict(specs[k])
        r_un["key"] = f"{k}__unpinned"
        r_un["affinity_mode"] = "unpinned"
        r_un["affinity_mask"] = None
        specs[r_un["key"]] = r_un

        r_pin = dict(specs[k])
        r_pin["key"] = f"{k}__pinned"
        r_pin["affinity_mode"] = "pinned"
        r_pin["affinity_mask"] = pin_mask
        r_pin["pin_target"] = pin_meta
        specs[r_pin["key"]] = r_pin

    # G3 Rust overflow-checks yes/no condition-tagged runner keys
    r_no = dict(base["rust_b"])
    r_no["key"] = "rust_b_overflow_no"
    r_no["affinity_mode"] = "unpinned"
    r_no["affinity_mask"] = None
    r_no["overflow_checks"] = "disabled"
    r_no["optimization_flags"] = ["opt-level=3", "lto=false", "codegen-units=1", "overflow-checks=false"]
    specs[r_no["key"]] = r_no

    r_yes = dict(base["rust_b"])
    r_yes["key"] = "rust_b_overflow_yes"
    r_yes["binary_path"] = str(ovf_yes_path)
    r_yes["verify_cmd"] = [str(ovf_yes_path)]
    r_yes["bench_cmd"] = [str(ovf_yes_path), "--mode", "bench"]
    r_yes["init_cmd"] = [str(ovf_yes_path), "--mode", "init-only"]
    r_yes["load_cmd"] = [str(ovf_yes_path), "--mode", "load-only"]
    r_yes["affinity_mode"] = "unpinned"
    r_yes["affinity_mask"] = None
    r_yes["overflow_checks"] = "enabled"
    r_yes["optimization_flags"] = ["opt-level=3", "lto=false", "codegen-units=1", "overflow-checks=true"]
    specs[r_yes["key"]] = r_yes

    return specs


def _verify_dataset_file(datasets_dir: Path, shape_id: str, distribution: str = "uniform") -> tuple[dict[str, Any], Path]:
    rows, cols, _ = common.SHAPE_SPECS[shape_id]
    fname = f"{shape_id.lower()}_{rows}x{cols}_{distribution}.bmb"
    bmb_p = datasets_dir / fname
    meta_p = datasets_dir / f"{fname}.meta.json"
    if not bmb_p.exists() or not meta_p.exists():
        raise FileNotFoundError(f"Required read-only dataset missing: {bmb_p}")
    entry = json.loads(meta_p.read_text(encoding="utf-8"))
    actual_sha = common.sha256_file(bmb_p)
    if actual_sha != entry["file_sha256"]:
        raise RuntimeError(f"Dataset SHA mismatch for {fname}: {actual_sha} != {entry['file_sha256']}")
    return entry, bmb_p


def _runner_meta_dict(spec: dict[str, Any], env_info: dict[str, Any]) -> dict[str, Any]:
    bin_p = Path(spec["binary_path"]) if spec.get("binary_path") else None
    comp_v, rt_v = formal_runner._compiler_and_runtime_versions(env_info, spec["implementation"])
    return {
        "implementation": spec["implementation"],
        "language": spec["language"],
        "track": spec["track"],
        "source_files": spec["source_files"],
        "source_sha256": formal_runner._combined_source_sha256(spec["source_files"]),
        "binary_sha256": common.sha256_file(bin_p) if (bin_p and bin_p.exists()) else None,
        "compiler_version": comp_v,
        "runtime_version": rt_v,
        "optimization_flags": spec["optimization_flags"],
        "overflow_checks": spec.get("overflow_checks"),
        "affinity_mode": spec.get("affinity_mode", "unpinned"),
        "affinity_mask_hex": hex(spec["affinity_mask"]) if spec.get("affinity_mask") is not None else None,
        "numerical_notes": spec["numerical_notes"],
    }


def _check_memory_safety() -> None:
    avail = win_affinity.available_memory_bytes()
    if avail is not None and avail < MIN_FREE_MEM_BYTES:
        raise RuntimeError(
            f"Safety pause: available physical RAM {avail / (1024**3):.2f} GiB < 2.0 GiB limit."
        )


def _run_group(
    group_name: str,
    group_dir: Path,
    datasets_dir: Path,
    combos: list[tuple[str, str, str]],  # (shape_id, workload, runner_key)
    all_specs: dict[str, dict[str, Any]],
    *,
    rounds: int,
    seed: int,
    env_info: dict[str, Any],
    topo: dict[str, Any],
    pin_target: dict[str, Any],
    blas_probe: dict[str, Any],
    use_calibration: bool,
) -> dict[str, Any]:
    group_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir = group_dir / "checkpoints"
    ckpt_dir.mkdir(exist_ok=True)

    used_rkeys = sorted({rk for _, _, rk in combos})
    used_shapes = sorted({sid for sid, _, _ in combos})
    runners_meta = {rk: _runner_meta_dict(all_specs[rk], env_info) for rk in used_rkeys}

    cfg_path = group_dir / "experiment_config.json"
    sha_path = group_dir / "experiment_config.sha256"
    sampling_plan = {
        sid: {
            "samples": rounds,
            "rounds": rounds,
            "per_round": 1,
            "target_ms": 0 if sid in formal_runner.ISO_10M_SHAPES else 40,
            "min_warmup": 1 if sid in formal_runner.ISO_10M_SHAPES else 5,
            "warmup_ms": 0 if sid in formal_runner.ISO_10M_SHAPES else 200,
        }
        for sid in used_shapes
    }
    combo_dicts = [
        {
            "group": "core_uniform",
            "shape_id": sid,
            "distribution": "uniform",
            "workload": wl,
            "runner_key": rk,
        }
        for sid, wl, rk in combos
    ]

    if cfg_path.exists():
        hc = formal_runner.verify_config_hash(cfg_path, sha_path, allow_legacy_crlf=False)
        cfg = json.loads(cfg_path.read_bytes().decode("utf-8"))
        cfg_sha = hc["recorded_sha256"]
    else:
        cfg = {
            "config_version": formal_runner.CONFIG_VERSION,
            "config_hash_rule": formal_runner.CONFIG_HASH_RULE,
            "schema_version": common.RESULTS_SCHEMA_VERSION,
            "run_phase": "FORMAL",
            "experiment_group": group_name,
            "generated_utc": _utc_now(),
            "git_commit_sha": formal_runner.git_head_sha(),
            "schedule_seed": seed,
            "environment": env_info,
            "cpu_topology": topo,
            "pin_target": pin_target if any(all_specs[rk].get("affinity_mask") for rk in used_rkeys) else None,
            "blas_thread_probe": blas_probe,
            "thread_env": SINGLE_THREAD_ENV,
            "timeout_policy": formal_runner.TIMEOUT_S_BY_SHAPE,
            "sampling_plan": sampling_plan,
            "runners": runners_meta,
            "manifest_counts": {
                "core_uniform": len(combo_dicts),
                "extended_stress": 0,
                "unsupported": 0,
                "overhead_runtime_init": 0,
                "overhead_dataset_load": 0,
            },
            "combos": {"core_uniform": combo_dicts, "extended_stress": [], "unsupported": []},
        }
        cfg_text = json.dumps(cfg, indent=2, sort_keys=True) + "\n"
        cfg_bytes = formal_runner.write_utf8_lf_bytes(cfg_path, cfg_text)
        cfg_sha = common.sha256_bytes(cfg_bytes)
        formal_runner.write_utf8_lf_bytes(sha_path, f"{cfg_sha}  experiment_config.json\n")
        print(f"[{group_name}] FROZEN_CONFIG SHA256={cfg_sha} ({len(combo_dicts)} combos x {rounds} rounds)", flush=True)

    # Verify datasets read-only
    ds_cache: dict[str, tuple[dict[str, Any], Path]] = {}
    for sid in used_shapes:
        ds_cache[sid] = _verify_dataset_file(datasets_dir, sid, "uniform")

    # Fresh numerical eligibility verification per unique (binary/source hash, shape, workload)
    elig_path = group_dir / "eligibility_evidence.json"
    if elig_path.exists():
        elig = json.loads(elig_path.read_text(encoding="utf-8"))
    else:
        elig = {"generated_utc": _utc_now(), "entries": {}}

    import verify_large as vl
    import verify_parity as vp

    print(f"[{group_name}] VERIFYING ELIGIBILITY...", flush=True)
    with tempfile.TemporaryDirectory(prefix=f"bm-elig-{group_name}-") as td:
        tdp = Path(td)
        # Group by (shape_id, workload)
        by_sw: dict[tuple[str, str], list[str]] = {}
        for sid, wl, rk in combos:
            by_sw.setdefault((sid, wl), []).append(rk)
        for (sid, wl), rks in by_sw.items():
            entry, in_p = ds_cache[sid]
            rows, cols = entry["rows"], entry["cols"]
            ds_sha = entry["file_sha256"]
            timeout_s = formal_runner.TIMEOUT_S_BY_SHAPE[sid]
            # Check if all cached with matching hashes
            if all(
                (
                    f"{sid}|uniform|{wl}|{rk}" in elig["entries"]
                    and elig["entries"][f"{sid}|uniform|{wl}|{rk}"]["dataset_sha256"] == ds_sha
                    and elig["entries"][f"{sid}|uniform|{wl}|{rk}"]["runner_source_sha256"] == cfg["runners"][rk]["source_sha256"]
                    and elig["entries"][f"{sid}|uniform|{wl}|{rk}"]["runner_binary_sha256"] == cfg["runners"][rk]["binary_sha256"]
                )
                for rk in rks
            ):
                continue

            # Ensure bloodmodel_b reference is computed first for cross-language comparison
            ref_rkey = next((rk for rk in rks if all_specs[rk]["implementation"] == "bloodmodel"), rks[0])
            ordered = [ref_rkey] + [rk for rk in rks if rk != ref_rkey]
            ref_bmout = tdp / f"{sid}_{wl}_ref.bmout"
            dedup_cache: dict[tuple[str, str, str | None, str], dict[str, Any]] = {}

            for rk in ordered:
                spec = all_specs[rk]
                rm = cfg["runners"][rk]
                dedup_sig = (spec["implementation"], spec["track"], rm["binary_sha256"], rm["source_sha256"])
                ck = f"{sid}|uniform|{wl}|{rk}"
                if dedup_sig in dedup_cache:
                    cached = dict(dedup_cache[dedup_sig])
                    elig["entries"][ck] = cached
                    continue
                out_p = ref_bmout if rk == ref_rkey else (tdp / f"{sid}_{wl}_{rk}.bmout")
                meta, parsed = vp.run_impl(spec["verify_cmd"], spec["track_short"], in_p, wl, out_p, entry["dataset_id"], timeout_s=timeout_s)
                if meta["status"] != "ok" or parsed is None:
                    raise RuntimeError(f"[{group_name}] Eligibility failed for {ck}: {meta}")
                if rk == ref_rkey and spec["implementation"] == "bloodmodel":
                    acc = formal_runner._verify_blood_stratified(wl, rows, cols, in_p, parsed)
                else:
                    props_ok, prop_issues = vl._check_properties(parsed, rows, cols, workload=wl)
                    if not props_ok:
                        raise RuntimeError(f"[{group_name}] Property check failed for {ck}: {prop_issues}")
                    ref_data = common.read_bmout(ref_bmout)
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
                        raise RuntimeError(f"[{group_name}] Parity failed for {ck}: {cmp_res}")
                    acc = vp.build_accuracy_metrics(
                        wl,
                        rows,
                        cols,
                        cmp_res,
                        verification_scope="full_cross_language",
                        reference_method="cross_implementation_agreement_vs_verified_bloodmodel_b",
                        reference_precision="ieee754_binary64",
                    )
                ev_rec = {
                    "eligible": True,
                    "status": "PASS",
                    "dataset_id": entry["dataset_id"],
                    "dataset_sha256": ds_sha,
                    "input_values_fnv1a64": meta["input_values_fnv1a64"],
                    "expected_checksum_u64": meta["checksum_u64"],
                    "runner_source_sha256": rm["source_sha256"],
                    "runner_binary_sha256": rm["binary_sha256"],
                    "accuracy_metrics": acc,
                    "verified_utc": _utc_now(),
                }
                elig["entries"][ck] = ev_rec
                dedup_cache[dedup_sig] = ev_rec
                if out_p != ref_bmout and out_p.exists():
                    out_p.unlink(missing_ok=True)
                del parsed
                gc.collect()
            if ref_bmout.exists():
                ref_bmout.unlink(missing_ok=True)
            elig_path.write_text(json.dumps(elig, indent=2) + "\n", encoding="utf-8")
            print(f"  [ELIG OK] {sid} {wl} ({len(rks)} runners)", flush=True)

    # Fixed warmup & batch calibration (shared across pinned/unpinned & rust_b yes/no pairs!)
    cal_path = group_dir / "calibration.json"
    if cal_path.exists():
        cal = json.loads(cal_path.read_text(encoding="utf-8"))
    else:
        cal = {"generated_utc": _utc_now(), "combos": {}}

    env = dict(os.environ)
    env.update(SINGLE_THREAD_ENV)
    base_cal_cache: dict[tuple[str, str, str], dict[str, int]] = {}
    for sid, wl, rk in combos:
        ck = f"{sid}|uniform|{wl}|{rk}"
        if ck in cal["combos"]:
            continue
        if not use_calibration or sid in formal_runner.ISO_10M_SHAPES:
            cal["combos"][ck] = {"batch_iterations_per_sample": 1, "warmup_iterations": 1}
            continue
        impl = all_specs[rk]["implementation"]
        sig = (sid, wl, impl)
        if sig in base_cal_cache:
            cal["combos"][ck] = dict(base_cal_cache[sig])
            continue
        entry, in_p = ds_cache[sid]
        # Calibrate using unpinned / base runner once so paired conditions share IDENTICAL warmup & batch!
        spec = all_specs[rk]
        rc, out, err, _, _ = win_affinity.run_subprocess_with_affinity(
            [*spec["bench_cmd"], "--input", str(in_p), "--workload", wl, "--track", spec["track_short"], "--warmup", "5", "--batch", "0", "--samples", "3", "--target-ms", "40"],
            env=env,
            timeout_s=formal_runner.TIMEOUT_S_BY_SHAPE[sid],
            affinity_mask=None,
        )
        if rc != 0:
            raise RuntimeError(f"[{group_name}] Calibration failed {ck}: {err}")
        data = json.loads([ln for ln in out.splitlines() if ln.strip()][-1])
        est_ns = float(statistics.median(data["time_per_iteration_ns"]))
        batch = max(1, int(data["batch_iterations_per_sample"]))
        warmup = min(5000, max(5, int(math.ceil((200.0 * 1e6) / est_ns)))) if est_ns > 0 else 5
        cal_val = {"batch_iterations_per_sample": batch, "warmup_iterations": warmup}
        base_cal_cache[sig] = cal_val
        cal["combos"][ck] = dict(cal_val)
        print(f"  [CAL] {sid} {wl} {impl}: batch={batch} warmup={warmup} (est={est_ns/1e3:.1f} us)", flush=True)
    cal_path.write_text(json.dumps(cal, indent=2) + "\n", encoding="utf-8")

    # Execute balanced randomized interleaved rounds
    by_sw: dict[tuple[str, str], list[str]] = {}
    for sid, wl, rk in combos:
        by_sw.setdefault((sid, wl), []).append(rk)

    t_group_start = _utc_now()
    t_group_ns0 = time.perf_counter_ns()
    affinity_log: dict[str, list[dict[str, Any]]] = {}

    for g_idx, ((sid, wl), rks) in enumerate(by_sw.items(), start=1):
        entry, in_p = ds_cache[sid]
        timeout_s = formal_runner.TIMEOUT_S_BY_SHAPE[sid]
        print(f"=== [{group_name} {g_idx}/{len(by_sw)}] {sid} {wl} ({len(rks)} runners x {rounds} rounds) ===", flush=True)
        for rnd in range(rounds):
            cp_path = ckpt_dir / f"{sid}__uniform__{wl}__r{rnd}.json"
            if cp_path.exists():
                prev = json.loads(cp_path.read_text(encoding="utf-8"))
                if len(prev.get("runs", [])) == len(rks):
                    continue
            ordered_rks = formal_runner.deterministic_shuffle(rks, seed, f"{group_name}|{sid}|{wl}|r{rnd}")
            runs_out: list[dict[str, Any]] = []
            for pos, rk in enumerate(ordered_rks):
                _check_memory_safety()
                spec = all_specs[rk]
                ck = f"{sid}|uniform|{wl}|{rk}"
                ev = elig["entries"][ck]
                cal_c = cal["combos"][ck]
                batch = int(cal_c["batch_iterations_per_sample"])
                warmup = int(cal_c["warmup_iterations"])
                cmd = [
                    *spec["bench_cmd"],
                    "--input", str(in_p),
                    "--workload", wl,
                    "--track", spec["track_short"],
                    "--warmup", str(warmup),
                    "--batch", str(batch),
                    "--samples", "1",
                    "--target-ms", "0",
                ]
                ts_utc = _utc_now()
                try:
                    rc, out, err, wall_ns, aff_ev = win_affinity.run_subprocess_with_affinity(
                        cmd, env=env, timeout_s=timeout_s, affinity_mask=spec.get("affinity_mask")
                    )
                    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
                    if rc != 0 or not lines:
                        raise RuntimeError(f"Runner failed rc={rc} stderr={err}")
                    res = json.loads(lines[-1])
                    if res.get("status") != "ok":
                        raise RuntimeError(f"Runner error status: {res}")
                    if res["input_values_fnv1a64"] != ev["input_values_fnv1a64"]:
                        raise RuntimeError(f"Input FNV mismatch on {ck} r{rnd}")
                    if res["checksum_u64"] != ev["expected_checksum_u64"]:
                        raise RuntimeError(f"Checksum drift on {ck} r{rnd}: {res['checksum_u64']} != {ev['expected_checksum_u64']}")
                    if int(res["batch_iterations_per_sample"]) != batch:
                        raise RuntimeError(f"Batch mismatch on {ck} r{rnd}")
                    runs_out.append({
                        "runner_key": rk,
                        "round": rnd,
                        "order_in_round": pos,
                        "timestamp_utc": ts_utc,
                        "status": "PASS",
                        "warmup_iterations": warmup,
                        "batch_iterations_per_sample": batch,
                        "batch_elapsed_ns": [int(v) for v in res["batch_elapsed_ns"]],
                        "time_per_iteration_ns": [float(v) for v in res["time_per_iteration_ns"]],
                        "empty_loop_ns_per_iter": float(res["empty_loop_ns_per_iter"]),
                        "checksum_u64": str(res["checksum_u64"]),
                        "sink_guard": str(res["sink_guard"]),
                        "subprocess_wall_ns": int(wall_ns),
                        "affinity_evidence": aff_ev,
                    })
                    affinity_log.setdefault(rk, []).append({"shape_id": sid, "workload": wl, "round": rnd, **aff_ev})
                except subprocess.TimeoutExpired:
                    print(f"  [TIMEOUT] {ck} r{rnd} (>{timeout_s}s)", flush=True)
                    runs_out.append({
                        "runner_key": rk,
                        "round": rnd,
                        "order_in_round": pos,
                        "timestamp_utc": ts_utc,
                        "status": "TIMEOUT",
                        "timeout_limit_ns": int(timeout_s * 1e9),
                        "elapsed_ns": float(timeout_s * 1e9),
                    })
            cp_payload = {
                "shape_id": sid,
                "distribution": "uniform",
                "workload": wl,
                "round": rnd,
                "runs": runs_out,
            }
            formal_runner.write_utf8_lf_bytes(cp_path, json.dumps(cp_payload, indent=2) + "\n")
            msg = " | ".join(
                f"{x['runner_key']}={x['time_per_iteration_ns'][0]/1e3:.1f}us" if x["status"] == "PASS" else f"{x['runner_key']}=TIMEOUT"
                for x in runs_out
            )
            print(f"  r{rnd}: {msg}", flush=True)

    t_group_end = _utc_now()
    group_wall_s = (time.perf_counter_ns() - t_group_ns0) / 1e9

    # Assemble strict Schema v2.2.0 formal_records.json + sample_provenance.json + overhead/memory empty manifests
    hw_profile = formal_runner._build_hw_profile(env_info)
    hw_profile["physical_cores"] = topo.get("physical_cores")
    os_info = env_info["operating_system"]
    records: list[dict[str, Any]] = []
    provenance: dict[str, Any] = {}

    for sid, wl, rk in combos:
        entry, _ = ds_cache[sid]
        rm = cfg["runners"][rk]
        ck = f"{sid}|uniform|{wl}|{rk}"
        ev = elig["entries"][ck]
        cal_c = cal["combos"][ck]
        batch = int(cal_c["batch_iterations_per_sample"])
        warmup = int(cal_c["warmup_iterations"])
        scope = "end_to_end" if wl == "entropy_topsis" else "validated_api_call"
        eid = f"formal-{sid.lower()}-uniform-{wl}-{rk}"
        timeout_ns = int(formal_runner.TIMEOUT_S_BY_SHAPE[sid] * 1e9)

        raw_batch_ns: list[int] = []
        per_iter_ns: list[float] = []
        sample_order: list[dict[str, Any]] = []
        empty_loops: list[float] = []
        sink_guards: list[str] = []
        timed_out = False
        last_ts = _utc_now()
        for rnd in range(rounds):
            cp = json.loads((ckpt_dir / f"{sid}__uniform__{wl}__r{rnd}.json").read_text(encoding="utf-8"))
            run_e = next(x for x in cp["runs"] if x["runner_key"] == rk)
            last_ts = run_e["timestamp_utc"]
            if run_e["status"] != "PASS":
                timed_out = True
                break
            raw_batch_ns.extend(int(v) for v in run_e["batch_elapsed_ns"])
            per_iter_ns.extend(float(v) for v in run_e["time_per_iteration_ns"])
            empty_loops.append(float(run_e["empty_loop_ns_per_iter"]))
            sink_guards.append(str(run_e["sink_guard"]))
            sample_order.append({
                "round": rnd,
                "order_in_round": int(run_e["order_in_round"]),
                "timestamp_utc": run_e["timestamp_utc"],
                "sample_count": len(run_e["batch_elapsed_ns"]),
            })

        rec_hw = dict(hw_profile)
        rec_hw["affinity_pinned"] = (rm.get("affinity_mode") == "pinned")
        rec_hw["notes"] = (
            f"group={group_name}; affinity={rm.get('affinity_mode')}; mask={rm.get('affinity_mask_hex')}; "
            f"overflow_checks={rm.get('overflow_checks')}; single-thread env enforced."
        )
        records.append({
            "schema_version": common.RESULTS_SCHEMA_VERSION,
            "is_synthetic_fixture": False,
            "run_phase": "FORMAL",
            "experiment_id": eid,
            "timestamp_utc": last_ts,
            "git_commit_sha": cfg["git_commit_sha"],
            "track": rm["track"],
            "implementation": rm["implementation"],
            "language": rm["language"],
            "compiler_version": rm["compiler_version"],
            "runtime_version": rm["runtime_version"],
            "optimization_flags": rm["optimization_flags"],
            "hardware_profile": rec_hw,
            "operating_system": os_info,
            "thread_count": 1,
            "dataset_id": ev["dataset_id"],
            "dataset_sha256": ev["dataset_sha256"],
            "rows": entry["rows"],
            "cols": entry["cols"],
            "distribution": "uniform",
            "workload": wl,
            "measurement_scope": scope,
            "start_mode": "warm",
            "warmup_iterations": warmup,
            "repetitions": 0 if timed_out else len(raw_batch_ns),
            "batch_iterations_per_sample": batch,
            "timing_unit": "ns",
            "memory_unit": "bytes",
            "sample_semantics": SAMPLE_SEMANTICS,
            "raw_timing_ns": None if timed_out else raw_batch_ns,
            "timeout_limit_ns": timeout_ns,
            "elapsed_ns": float(timeout_ns) if timed_out else float(sum(raw_batch_ns)),
            "peak_rss_bytes": None,
            "accuracy_metrics": None if timed_out else ev["accuracy_metrics"],
            "result_checksum": None if timed_out else ev["expected_checksum_u64"],
            "checksum_scope": "same_implementation_determinism_only",
            "execution_status": "TIMEOUT" if timed_out else "PASS",
            "validation_status": "NOT_APPLICABLE" if timed_out else "PASS",
            "error_type": "TimeoutError" if timed_out else None,
            "failure_reason": f"Exceeded {timeout_ns / 1e9}s timeout." if timed_out else None,
        })
        provenance[eid] = {
            "group": group_name,
            "shape_id": sid,
            "runner_key": rk,
            "affinity_mode": rm.get("affinity_mode"),
            "affinity_mask_hex": rm.get("affinity_mask_hex"),
            "overflow_checks": rm.get("overflow_checks"),
            "runner_source_sha256": rm["source_sha256"],
            "runner_binary_sha256": rm["binary_sha256"],
            "thread_env": SINGLE_THREAD_ENV,
            "sample_order": sample_order,
            "per_iter_ns": per_iter_ns,
            "empty_loop_ns_per_iter": empty_loops,
            "sink_guards": sink_guards,
            "calibration": cal_c,
        }

    formal_runner.write_utf8_lf_bytes(
        group_dir / "formal_records.json",
        json.dumps(
            {
                "run_phase": "FORMAL",
                "schema_version": common.RESULTS_SCHEMA_VERSION,
                "config_sha256": cfg_sha,
                "generated_utc": _utc_now(),
                "record_count": len(records),
                "records": records,
            },
            indent=2,
        ) + "\n",
    )
    formal_runner.write_utf8_lf_bytes(group_dir / "sample_provenance.json", json.dumps(provenance, indent=2) + "\n")
    formal_runner.write_utf8_lf_bytes(
        group_dir / "overhead_measurements.json",
        json.dumps({"generated_utc": _utc_now(), "runtime_init": {"samples_ns": {}}, "dataset_load": {}}, indent=2) + "\n",
    )
    formal_runner.write_utf8_lf_bytes(
        group_dir / "memory_measurements.json",
        json.dumps({"generated_utc": _utc_now(), "repeats": 0, "entries": {}}, indent=2) + "\n",
    )
    formal_runner.write_utf8_lf_bytes(
        group_dir / "run_metadata.json",
        json.dumps(
            {
                "group": group_name,
                "started_utc": t_group_start,
                "finished_utc": t_group_end,
                "elapsed_seconds": round(group_wall_s, 3),
                "expected_combos": len(combos),
                "expected_runs": len(combos) * rounds,
                "rounds": rounds,
                "affinity_verified_count": sum(
                    1 for xs in affinity_log.values() for x in xs if x.get("mode") == "pinned" and x.get("verified_before_resume")
                ),
                "affinity_total_pinned_count": sum(
                    1 for xs in affinity_log.values() for x in xs if x.get("mode") == "pinned"
                ),
            },
            indent=2,
        ) + "\n",
    )

    audit_res = audit_mod.audit_experiment_dir(
        group_dir,
        allow_legacy_crlf_config=False,
        verify_datasets_on_disk=True,
        datasets_dir_override=datasets_dir,
    )
    formal_runner.write_utf8_lf_bytes(group_dir / "integrity_audit.json", json.dumps(audit_res, indent=2) + "\n")
    print(f"[{group_name}] DONE in {group_wall_s:.1f}s | audit={audit_res['audit_status']} issues={audit_res['issue_count']} verified_samples={audit_res['counts']['checkpoint_samples_verified']}", flush=True)
    if audit_res["audit_status"] != "PASS":
        raise RuntimeError(f"[{group_name}] Audit FAILED: {audit_res['issues'][:5]}")
    return audit_res


def main() -> None:
    parser = argparse.ArgumentParser(description="Run controlled Windows replication groups G1, G2, G3.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=BENCH_ROOT / "results" / "raw" / "replication_windows",
    )
    parser.add_argument(
        "--datasets-dir",
        type=Path,
        default=BENCH_ROOT / "results" / "raw" / "formal" / "datasets",
    )
    parser.add_argument("--groups", nargs="+", default=["G1", "G2", "G3"], choices=["G1", "G2", "G3"])
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--seed", type=int, default=2026122605)
    parser.add_argument("--prefer-core", type=int, default=2)
    parser.add_argument("--rust-ovf-yes-bin", type=Path, default=None)
    args = parser.parse_args()

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    env_info = formal_runner.env_inspect.collect_environment()
    topo = win_affinity.probe_cpu_topology()
    pin_target = win_affinity.select_pin_target(topo, prefer_physical_core_index=args.prefer_core)
    env_t = dict(os.environ)
    env_t.update(SINGLE_THREAD_ENV)
    blas_probe = _probe_blas_threads(env_t)
    specs = _build_runner_specs(
        rust_ovf_yes_bin=args.rust_ovf_yes_bin,
        pin_mask=pin_target.get("affinity_mask_int"),
        pin_meta=pin_target,
    )

    formal_runner.write_utf8_lf_bytes(
        out_dir / "environment_snapshot.json",
        json.dumps(
            {
                "captured_utc": _utc_now(),
                "environment": env_info,
                "cpu_topology": topo,
                "pin_target": pin_target,
                "blas_thread_probe": blas_probe,
                "thread_env": SINGLE_THREAD_ENV,
                "available_memory_bytes_start": win_affinity.available_memory_bytes(),
            },
            indent=2,
        ) + "\n",
    )

    if "G1" in args.groups:
        g1_combos = [(s, w, r) for s in G1_SHAPES for w in G1_WORKLOADS for r in G1_RUNNERS]
        _run_group(
            "G1", out_dir / "G1", args.datasets_dir, g1_combos, specs,
            rounds=args.rounds, seed=args.seed + 1, env_info=env_info, topo=topo,
            pin_target=pin_target, blas_probe=blas_probe, use_calibration=False,
        )

    if "G2" in args.groups:
        if not pin_target.get("supported"):
            raise RuntimeError(f"G2 requires verified CPU pinning support: {pin_target}")
        g2_combos = [
            (s, w, f"{r}__{mode}")
            for s, w in G2_COMBOS
            for r in G2_BASE_RUNNERS
            for mode in ("unpinned", "pinned")
        ]
        _run_group(
            "G2", out_dir / "G2", args.datasets_dir, g2_combos, specs,
            rounds=args.rounds, seed=args.seed + 2, env_info=env_info, topo=topo,
            pin_target=pin_target, blas_probe=blas_probe, use_calibration=True,
        )

    if "G3" in args.groups:
        g3_combos = [(s, w, r) for s in G3_SHAPES for w in G3_WORKLOADS for r in G3_RUNNERS]
        _run_group(
            "G3", out_dir / "G3", args.datasets_dir, g3_combos, specs,
            rounds=args.rounds, seed=args.seed + 3, env_info=env_info, topo=topo,
            pin_target=pin_target, blas_probe=blas_probe, use_calibration=True,
        )


if __name__ == "__main__":
    main()
