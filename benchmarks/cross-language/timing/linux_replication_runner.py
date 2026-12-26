"""Controlled Linux replication runner for L1 (10M unpinned), L2 (affinity), and L3 (memory).

Designed to run on an independent bare-metal Linux host (refuses VM/container/WSL
hosts for official FORMAL runs unless ``--allow-non-bare-metal-smoke`` is passed).
Reuses ``formal_runner``, ``replication_runner``, ``audit``, and ``linux_platform``:
- L1: 4 10M shapes x 4 workloads x 4 runners x 10 unpinned rounds = 640 runs
- L2: 4 target (shape, workload) combos x 3 runners x 2 affinity modes x 10 rounds = 240 runs
- L3: 4 10M shapes x 4 runners x 5 independent ``os.wait4`` staged memory repeats
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
for _p in (
    BENCH_ROOT / "harness",
    BENCH_ROOT / "verification",
    BENCH_ROOT / "analysis",
    HERE,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import audit as audit_mod  # noqa: E402
import common  # noqa: E402
import formal_runner  # noqa: E402
import linux_platform as lp  # noqa: E402
import replication_runner as rr  # noqa: E402

L1_SHAPES = ("XL", "XXL", "ISO3", "W3")
L1_WORKLOADS = ("normalize", "entropy_weights", "topsis", "entropy_topsis")
L1_RUNNERS = ("bloodmodel_b", "rust_b", "rust_a", "python_numpy_a")

L2_COMBOS = (
    ("XXL", "topsis"),
    ("XXL", "entropy_topsis"),
    ("ISO3", "normalize"),
    ("W3", "normalize"),
)
L2_BASE_RUNNERS = ("bloodmodel_b", "rust_b", "python_numpy_a")

L3_SHAPES = ("XL", "XXL", "ISO3", "W3")
L3_RUNNERS = ("bloodmodel_b", "rust_b", "rust_a", "python_numpy_a")
L3_STAGES = ("runtime_init", "dataset_load", "entropy_topsis")


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expected_run_counts(rounds: int = 10, mem_repeats: int = 5) -> dict[str, int]:
    l1 = len(L1_SHAPES) * len(L1_WORKLOADS) * len(L1_RUNNERS) * rounds
    l2 = len(L2_COMBOS) * len(L2_BASE_RUNNERS) * 2 * rounds
    l3 = len(L3_SHAPES) * len(L3_RUNNERS) * len(L3_STAGES) * mem_repeats
    return {"L1": l1, "L2": l2, "L3": l3, "total_timing": l1 + l2, "total_memory_procs": l3}


def require_physical_host(topo: dict[str, Any], *, allow_non_bare_metal_smoke: bool = False) -> None:
    if not topo.get("supported"):
        raise RuntimeError(f"Unsupported platform for Linux replication: {topo}")
    virt = topo.get("virtualization") or {}
    if not virt.get("is_independent_physical_machine") and not allow_non_bare_metal_smoke:
        raise RuntimeError(
            "Refusing to run official bare-metal Linux replication on non-physical/indeterminate host: "
            f"classification={virt.get('classification')} signals={virt}"
        )


def build_transfer_manifest(root_dir: Path) -> dict[str, Any]:
    """Generate SHA-256 manifest of all output files under ``root_dir`` for verified retrieval."""
    entries: list[dict[str, Any]] = []
    for p in sorted(root_dir.rglob("*")):
        if not p.is_file() or p.name == "transfer_manifest.json":
            continue
        rel = p.relative_to(root_dir).as_posix()
        entries.append({"path": rel, "size_bytes": p.stat().st_size, "sha256": common.sha256_file(p)})
    return {
        "generated_utc": _utc_now(),
        "file_count": len(entries),
        "total_bytes": sum(e["size_bytes"] for e in entries),
        "files": entries,
    }


def _run_l3_memory(
    out_dir: Path,
    datasets_dir: Path,
    specs: dict[str, dict[str, Any]],
    *,
    repeats: int,
    env: dict[str, str],
) -> dict[str, Any]:
    mem_dir = out_dir / "L3"
    mem_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {
        "generated_utc": _utc_now(),
        "memory_api": "os.wait4_ru_maxrss_and_proc_status_VmHWM",
        "ru_maxrss_unit": "KiB_x_1024",
        "platform_note": (
            "Linux single-child wait4 ru_maxrss (KiB*1024) and sampled /proc/<pid>/status VmHWM; "
            "NOT directly subtractable or rank-comparable with Windows PeakWorkingSetSize."
        ),
        "repeats": repeats,
        "entries": {},
    }
    for sid in L3_SHAPES:
        entry, in_p = rr._verify_dataset_file(datasets_dir, sid, "uniform")
        timeout_s = formal_runner.TIMEOUT_S_BY_SHAPE[sid]
        for rk in L3_RUNNERS:
            spec = specs[rk]
            stage_data: dict[str, Any] = {}
            for stage in L3_STAGES:
                if stage == "runtime_init":
                    cmd = list(spec["init_cmd"])
                elif stage == "dataset_load":
                    cmd = [*spec["load_cmd"], "--input", str(in_p)]
                else:
                    cmd = [
                        *spec["bench_cmd"],
                        "--input", str(in_p),
                        "--workload", "entropy_topsis",
                        "--track", spec["track_short"],
                        "--warmup", "1",
                        "--batch", "1",
                        "--samples", "1",
                        "--target-ms", "0",
                    ]
                samples = []
                for rep in range(repeats):
                    m = lp.measure_linux_child(cmd, env=env, timeout_s=timeout_s, cpu_id=None)
                    if m["returncode"] != 0:
                        raise RuntimeError(f"L3 {sid} {rk} {stage} r{rep} failed rc={m['returncode']}: {m['stderr']}")
                    samples.append({
                        "repeat": rep,
                        "ru_maxrss_bytes": m["ru_maxrss_bytes"],
                        "ru_maxrss_raw": m["ru_maxrss_raw"],
                        "vmhwm_bytes": m["vmhwm_bytes"],
                        "vmhwm_status": m["vmhwm_status"],
                        "wall_ns": m["wall_ns"],
                    })
                stage_data[stage] = samples
            results["entries"][f"{sid}|{rk}"] = {
                "shape_id": sid,
                "dataset_id": entry["dataset_id"],
                "dataset_sha256": entry["file_sha256"],
                "runner_key": rk,
                "stages": stage_data,
            }
            print(f"  [L3 OK] {sid} {rk} ({repeats}x3 procs)", flush=True)
    formal_runner.write_utf8_lf_bytes(mem_dir / "memory_measurements.json", json.dumps(results, indent=2) + "\n")
    return results


def _run_linux_timing_group(
    group_name: str,
    group_dir: Path,
    datasets_dir: Path,
    combos: list[tuple[str, str, str]],
    specs: dict[str, dict[str, Any]],
    *,
    rounds: int,
    seed: int,
    env_info: dict[str, Any],
    topo: dict[str, Any],
    pin_target: dict[str, Any] | None,
    blas_probe: dict[str, Any],
    env: dict[str, str],
) -> dict[str, Any]:
    group_dir.mkdir(parents=True, exist_ok=True)
    ckpt_dir = group_dir / "checkpoints"
    ckpt_dir.mkdir(exist_ok=True)

    used_rkeys = sorted({rk for _, _, rk in combos})
    used_shapes = sorted({sid for sid, _, _ in combos})
    runners_meta = {rk: rr._runner_meta_dict(specs[rk], env_info) for rk in used_rkeys}

    cfg_path = group_dir / "experiment_config.json"
    sha_path = group_dir / "experiment_config.sha256"
    if cfg_path.exists():
        hc = formal_runner.verify_config_hash(cfg_path, sha_path, allow_legacy_crlf=False)
        cfg = json.loads(cfg_path.read_bytes().decode("utf-8"))
        cfg_sha = hc["recorded_sha256"]
    else:
        combo_dicts = [
            {"group": "core_uniform", "shape_id": s, "distribution": "uniform", "workload": w, "runner_key": r}
            for s, w, r in combos
        ]
        sampling_plan = {
            sid: {"samples": rounds, "rounds": rounds, "per_round": 1, "target_ms": 0, "min_warmup": 1, "warmup_ms": 0}
            for sid in used_shapes
        }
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
            "pin_target": pin_target,
            "blas_thread_probe": blas_probe,
            "thread_env": rr.SINGLE_THREAD_ENV,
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
        cfg_bytes = formal_runner.write_utf8_lf_bytes(cfg_path, json.dumps(cfg, indent=2, sort_keys=True) + "\n")
        cfg_sha = common.sha256_bytes(cfg_bytes)
        formal_runner.write_utf8_lf_bytes(sha_path, f"{cfg_sha}  experiment_config.json\n")

    ds_cache = {sid: rr._verify_dataset_file(datasets_dir, sid, "uniform") for sid in used_shapes}
    # Eligibility verification per runner/binary hash
    elig_path = group_dir / "eligibility_evidence.json"
    elig = json.loads(elig_path.read_text(encoding="utf-8")) if elig_path.exists() else {"generated_utc": _utc_now(), "entries": {}}
    import tempfile
    import verify_large as vl
    import verify_parity as vp

    by_sw: dict[tuple[str, str], list[str]] = {}
    for sid, wl, rk in combos:
        by_sw.setdefault((sid, wl), []).append(rk)

    with tempfile.TemporaryDirectory(prefix=f"bm-linux-elig-{group_name}-") as td:
        tdp = Path(td)
        for (sid, wl), rks in by_sw.items():
            entry, in_p = ds_cache[sid]
            rows, cols = entry["rows"], entry["cols"]
            ds_sha = entry["file_sha256"]
            timeout_s = formal_runner.TIMEOUT_S_BY_SHAPE[sid]
            ref_rkey = next((rk for rk in rks if specs[rk]["implementation"] == "bloodmodel"), rks[0])
            ordered = [ref_rkey] + [rk for rk in rks if rk != ref_rkey]
            ref_bmout = tdp / f"{sid}_{wl}_ref.bmout"
            dedup: dict[tuple[str, str, str | None, str], dict[str, Any]] = {}
            for rk in ordered:
                spec = specs[rk]
                rm = cfg["runners"][rk]
                ck = f"{sid}|uniform|{wl}|{rk}"
                if ck in elig["entries"] and elig["entries"][ck]["dataset_sha256"] == ds_sha:
                    continue
                sig = (spec["implementation"], spec["track"], rm["binary_sha256"], rm["source_sha256"])
                if sig in dedup:
                    elig["entries"][ck] = dict(dedup[sig])
                    continue
                out_p = ref_bmout if rk == ref_rkey else (tdp / f"{sid}_{wl}_{rk}.bmout")
                meta, parsed = vp.run_impl(spec["verify_cmd"], spec["track_short"], in_p, wl, out_p, entry["dataset_id"], timeout_s=timeout_s)
                if meta["status"] != "ok" or parsed is None:
                    raise RuntimeError(f"[{group_name}] Eligibility failed for {ck}: {meta}")
                if rk == ref_rkey and spec["implementation"] == "bloodmodel":
                    acc = formal_runner._verify_blood_stratified(wl, rows, cols, in_p, parsed)
                else:
                    ok, issues = vl._check_properties(parsed, rows, cols, workload=wl)
                    if not ok:
                        raise RuntimeError(f"[{group_name}] Property check failed for {ck}: {issues}")
                    ref_data = common.read_bmout(ref_bmout)
                    cmp_res = vp.compare_outputs(wl, parsed, ref_data, ref_constant_mask=ref_data.get("constant_mask"), rows=rows, cols=cols)
                    if not cmp_res["passed"]:
                        raise RuntimeError(f"[{group_name}] Parity failed for {ck}: {cmp_res}")
                    acc = vp.build_accuracy_metrics(
                        wl, rows, cols, cmp_res,
                        verification_scope="full_cross_language",
                        reference_method="cross_implementation_agreement_vs_verified_bloodmodel_b",
                        reference_precision="ieee754_binary64",
                    )
                ev = {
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
                elig["entries"][ck] = ev
                dedup[sig] = ev
            formal_runner.write_utf8_lf_bytes(elig_path, json.dumps(elig, indent=2) + "\n")

    for (sid, wl), rks in by_sw.items():
        entry, in_p = ds_cache[sid]
        timeout_s = formal_runner.TIMEOUT_S_BY_SHAPE[sid]
        for rnd in range(rounds):
            cp_path = ckpt_dir / f"{sid}__uniform__{wl}__r{rnd}.json"
            if cp_path.exists():
                prev = json.loads(cp_path.read_text(encoding="utf-8"))
                if len(prev.get("runs", [])) == len(rks):
                    continue
            ordered_rks = formal_runner.deterministic_shuffle(rks, seed, f"{group_name}|{sid}|{wl}|r{rnd}")
            runs_out = []
            for pos, rk in enumerate(ordered_rks):
                spec = specs[rk]
                ck = f"{sid}|uniform|{wl}|{rk}"
                ev = elig["entries"][ck]
                cpu_id = spec.get("cpu_id")
                cmd = [
                    *spec["bench_cmd"], "--input", str(in_p), "--workload", wl,
                    "--track", spec["track_short"], "--warmup", "1", "--batch", "1", "--samples", "1", "--target-ms", "0",
                ]
                ts_utc = _utc_now()
                m = lp.measure_linux_child(cmd, env=env, timeout_s=timeout_s, cpu_id=cpu_id)
                lines = [ln.strip() for ln in m["stdout"].splitlines() if ln.strip()]
                if m["returncode"] != 0 or not lines:
                    raise RuntimeError(f"Runner failed {ck} r{rnd}: rc={m['returncode']} {m['stderr']}")
                res = json.loads(lines[-1])
                if res["checksum_u64"] != ev["expected_checksum_u64"]:
                    raise RuntimeError(f"Checksum drift on {ck} r{rnd}")
                runs_out.append({
                    "runner_key": rk,
                    "round": rnd,
                    "order_in_round": pos,
                    "timestamp_utc": ts_utc,
                    "status": "PASS",
                    "warmup_iterations": 1,
                    "batch_iterations_per_sample": 1,
                    "batch_elapsed_ns": [int(v) for v in res["batch_elapsed_ns"]],
                    "time_per_iteration_ns": [float(v) for v in res["time_per_iteration_ns"]],
                    "empty_loop_ns_per_iter": float(res["empty_loop_ns_per_iter"]),
                    "checksum_u64": str(res["checksum_u64"]),
                    "sink_guard": str(res["sink_guard"]),
                    "subprocess_wall_ns": int(m["wall_ns"]),
                    "affinity_evidence": m["affinity_evidence"],
                })
            formal_runner.write_utf8_lf_bytes(
                cp_path,
                json.dumps({"shape_id": sid, "distribution": "uniform", "workload": wl, "round": rnd, "runs": runs_out}, indent=2) + "\n",
            )

    # Assemble formal_records.json + provenance + run strict audit
    hw_profile = formal_runner._build_hw_profile(env_info)
    hw_profile["physical_cores"] = topo.get("physical_cores")
    records, provenance = [], {}
    for sid, wl, rk in combos:
        entry, _ = ds_cache[sid]
        rm = cfg["runners"][rk]
        ck = f"{sid}|uniform|{wl}|{rk}"
        ev = elig["entries"][ck]
        scope = "end_to_end" if wl == "entropy_topsis" else "validated_api_call"
        eid = f"formal-{sid.lower()}-uniform-{wl}-{rk}"
        raw_batch_ns, per_iter_ns, sample_order, empty_loops, sink_guards = [], [], [], [], []
        last_ts = _utc_now()
        for rnd in range(rounds):
            cp = json.loads((ckpt_dir / f"{sid}__uniform__{wl}__r{rnd}.json").read_text(encoding="utf-8"))
            run_e = next(x for x in cp["runs"] if x["runner_key"] == rk)
            last_ts = run_e["timestamp_utc"]
            raw_batch_ns.extend(int(v) for v in run_e["batch_elapsed_ns"])
            per_iter_ns.extend(float(v) for v in run_e["time_per_iteration_ns"])
            empty_loops.append(float(run_e["empty_loop_ns_per_iter"]))
            sink_guards.append(str(run_e["sink_guard"]))
            sample_order.append({"round": rnd, "order_in_round": int(run_e["order_in_round"]), "timestamp_utc": last_ts, "sample_count": len(run_e["batch_elapsed_ns"])})
        rec_hw = dict(hw_profile)
        rec_hw["affinity_pinned"] = (rm.get("affinity_mode") == "pinned")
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
            "operating_system": env_info["operating_system"],
            "thread_count": 1,
            "dataset_id": ev["dataset_id"],
            "dataset_sha256": ev["dataset_sha256"],
            "rows": entry["rows"],
            "cols": entry["cols"],
            "distribution": "uniform",
            "workload": wl,
            "measurement_scope": scope,
            "start_mode": "warm",
            "warmup_iterations": 1,
            "repetitions": len(raw_batch_ns),
            "batch_iterations_per_sample": 1,
            "timing_unit": "ns",
            "memory_unit": "bytes",
            "sample_semantics": rr.SAMPLE_SEMANTICS,
            "raw_timing_ns": raw_batch_ns,
            "timeout_limit_ns": int(formal_runner.TIMEOUT_S_BY_SHAPE[sid] * 1e9),
            "elapsed_ns": float(sum(raw_batch_ns)),
            "peak_rss_bytes": None,
            "accuracy_metrics": ev["accuracy_metrics"],
            "result_checksum": ev["expected_checksum_u64"],
            "checksum_scope": "same_implementation_determinism_only",
            "execution_status": "PASS",
            "validation_status": "PASS",
            "error_type": None,
            "failure_reason": None,
        })
        provenance[eid] = {
            "group": group_name,
            "shape_id": sid,
            "runner_key": rk,
            "affinity_mode": rm.get("affinity_mode"),
            "runner_source_sha256": rm["source_sha256"],
            "runner_binary_sha256": rm["binary_sha256"],
            "thread_env": rr.SINGLE_THREAD_ENV,
            "sample_order": sample_order,
            "per_iter_ns": per_iter_ns,
            "empty_loop_ns_per_iter": empty_loops,
            "sink_guards": sink_guards,
        }
    formal_runner.write_utf8_lf_bytes(
        group_dir / "formal_records.json",
        json.dumps({"run_phase": "FORMAL", "schema_version": common.RESULTS_SCHEMA_VERSION, "config_sha256": cfg_sha, "generated_utc": _utc_now(), "record_count": len(records), "records": records}, indent=2) + "\n",
    )
    formal_runner.write_utf8_lf_bytes(group_dir / "sample_provenance.json", json.dumps(provenance, indent=2) + "\n")
    formal_runner.write_utf8_lf_bytes(group_dir / "overhead_measurements.json", json.dumps({"generated_utc": _utc_now(), "runtime_init": {"samples_ns": {}}, "dataset_load": {}}, indent=2) + "\n")
    formal_runner.write_utf8_lf_bytes(group_dir / "memory_measurements.json", json.dumps({"generated_utc": _utc_now(), "repeats": 0, "entries": {}}, indent=2) + "\n")
    audit_res = audit_mod.audit_experiment_dir(group_dir, allow_legacy_crlf_config=False, verify_datasets_on_disk=True, datasets_dir_override=datasets_dir)
    formal_runner.write_utf8_lf_bytes(group_dir / "integrity_audit.json", json.dumps(audit_res, indent=2) + "\n")
    if audit_res["audit_status"] != "PASS":
        raise RuntimeError(f"[{group_name}] Audit FAILED: {audit_res['issues'][:5]}")
    return audit_res


def main() -> None:
    parser = argparse.ArgumentParser(description="Run independent bare-metal Linux replication groups L1, L2, L3.")
    parser.add_argument("--out-dir", type=Path, default=BENCH_ROOT / "results" / "raw" / "replication_linux")
    parser.add_argument("--datasets-dir", type=Path, required=True)
    parser.add_argument("--groups", nargs="+", default=["L1", "L2", "L3"], choices=["L1", "L2", "L3"])
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--mem-repeats", type=int, default=5)
    parser.add_argument("--seed", type=int, default=2026122606)
    parser.add_argument("--prefer-core", type=int, default=2)
    parser.add_argument("--allow-non-bare-metal-smoke", action="store_true")
    args = parser.parse_args()

    topo = lp.probe_linux_topology()
    require_physical_host(topo, allow_non_bare_metal_smoke=args.allow_non_bare_metal_smoke)

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(rr.SINGLE_THREAD_ENV)
    env_info = formal_runner.env_inspect.collect_environment()
    blas_probe = rr._probe_blas_threads(env)
    pin_target = lp.select_linux_pin_target(topo, prefer_physical_core_index=args.prefer_core)

    base_specs = rr._build_runner_specs(pin_mask=None, pin_meta=None)
    for k in L2_BASE_RUNNERS:
        base_specs[f"{k}__unpinned"]["cpu_id"] = None
        base_specs[f"{k}__pinned"]["cpu_id"] = pin_target.get("logical_id") if pin_target.get("supported") else None
        base_specs[f"{k}__pinned"]["affinity_mask"] = (1 << pin_target["logical_id"]) if pin_target.get("supported") else None

    formal_runner.write_utf8_lf_bytes(
        out_dir / "environment_snapshot.json",
        json.dumps({"captured_utc": _utc_now(), "environment": env_info, "cpu_topology": topo, "pin_target": pin_target, "blas_thread_probe": blas_probe, "thread_env": rr.SINGLE_THREAD_ENV}, indent=2) + "\n",
    )

    if "L1" in args.groups:
        l1_combos = [(s, w, r) for s in L1_SHAPES for w in L1_WORKLOADS for r in L1_RUNNERS]
        _run_linux_timing_group("L1", out_dir / "L1", args.datasets_dir, l1_combos, base_specs, rounds=args.rounds, seed=args.seed + 1, env_info=env_info, topo=topo, pin_target=None, blas_probe=blas_probe, env=env)

    if "L2" in args.groups:
        if not pin_target.get("supported"):
            raise RuntimeError(f"L2 requires verified Linux CPU pinning: {pin_target}")
        l2_combos = [(s, w, f"{r}__{mode}") for s, w in L2_COMBOS for r in L2_BASE_RUNNERS for mode in ("unpinned", "pinned")]
        _run_linux_timing_group("L2", out_dir / "L2", args.datasets_dir, l2_combos, base_specs, rounds=args.rounds, seed=args.seed + 2, env_info=env_info, topo=topo, pin_target=pin_target, blas_probe=blas_probe, env=env)

    if "L3" in args.groups:
        _run_l3_memory(out_dir, args.datasets_dir, base_specs, repeats=args.mem_repeats, env=env)

    manifest = build_transfer_manifest(out_dir)
    formal_runner.write_utf8_lf_bytes(out_dir / "transfer_manifest.json", json.dumps(manifest, indent=2) + "\n")
    print(f"LINUX_REPLICATION_DONE files={manifest['file_count']} bytes={manifest['total_bytes']}", flush=True)


if __name__ == "__main__":
    main()
