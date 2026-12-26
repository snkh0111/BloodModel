"""Deterministic CLI for benchmark integrity audit and statistical analysis.

Reads a ``formal_runner.py`` output directory strictly read-only and writes
structured JSON outputs to ``--out-dir``:
- ``integrity_audit.json``
- ``descriptive_statistics.json``
- ``round_statistics.json``
- ``paired_comparisons.json``
- ``sensitivity_analysis.json``
- ``memory_analysis.json``
- ``reproducibility_manifest.json``
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
REPO_ROOT = BENCH_ROOT.parent.parent
if str(BENCH_ROOT / "harness") not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT / "harness"))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import audit as audit_mod  # noqa: E402
import common  # noqa: E402
import stats as stats_mod  # noqa: E402

RAW_PROTECTED_FILES = (
    "experiment_config.json",
    "experiment_config.sha256",
    "formal_records.json",
    "sample_provenance.json",
    "eligibility_evidence.json",
    "calibration.json",
    "overhead_measurements.json",
    "memory_measurements.json",
)

COMPARISON_SPECS: tuple[tuple[str, str, str], ...] = (
    ("bloodmodel_b", "python_pure_a", "blood_b_vs_python_a_cross_track"),
    ("bloodmodel_b", "python_pure_b", "blood_b_vs_python_b_same_track"),
    ("bloodmodel_b", "python_numpy_a", "blood_b_vs_numpy_a_cross_track"),
    ("bloodmodel_b", "rust_a", "blood_b_vs_rust_a_cross_track"),
    ("bloodmodel_b", "rust_b", "blood_b_vs_rust_b_same_track"),
    ("python_pure_b", "python_pure_a", "python_track_b_vs_track_a_same_lang"),
    ("rust_b", "rust_a", "rust_track_b_vs_track_a_same_lang"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json_lf(path: Path, payload: Any) -> None:
    text = json.dumps(payload, indent=2, sort_keys=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def _extract_rounds_for_record(rec: dict[str, Any], pv: dict[str, Any]) -> dict[int, list[float]]:
    """Split batch per-iteration times into round buckets using ``sample_order``."""
    batch = int(rec["batch_iterations_per_sample"])
    raw_ns = rec["raw_timing_ns"]
    per_iter = [float(x) / batch for x in raw_ns]
    rounds: dict[int, list[float]] = {}
    cursor = 0
    for sinfo in pv.get("sample_order", []):
        rnd = int(sinfo["round"])
        cnt = int(sinfo["sample_count"])
        chunk = per_iter[cursor : cursor + cnt]
        if len(chunk) != cnt:
            raise ValueError(f"{rec['experiment_id']}: sample_order exceeds raw_timing_ns length")
        if rnd in rounds:
            raise ValueError(f"{rec['experiment_id']}: duplicate round index {rnd}")
        rounds[rnd] = chunk
        cursor += cnt
    if cursor != len(per_iter):
        raise ValueError(f"{rec['experiment_id']}: sample_order total {cursor} != {len(per_iter)}")
    return rounds


def _order_effect_for_group(round_entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Check whether execution position ``order_in_round`` correlates with normalized time."""
    if len(round_entries) < 3:
        return {"status": "insufficient_points", "spearman_rho": None, "n": len(round_entries)}
    orders = [float(e["order_in_round"]) for e in round_entries]
    vals = [float(e["relative_to_combo_median"]) for e in round_entries]
    rho = stats_mod.spearman_rho(orders, vals)
    return {"status": "ok" if rho is not None else "constant", "spearman_rho": rho, "n": len(round_entries)}


def _combined_source_sha256(repo_root: Path, rel_paths: list[str]) -> str | None:
    h = hashlib.sha256()
    for rel in sorted(rel_paths):
        p = repo_root / rel
        if not p.exists():
            return None
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(p.read_bytes())
    return h.hexdigest()


def run_full_analysis(
    input_dir: Path,
    out_dir: Path,
    *,
    seed: int = 2026122604,
    n_boot: int = 5000,
    allow_legacy_crlf_config: bool = False,
    verify_datasets_on_disk: bool = True,
    repo_root: Path | None = None,
    high_cv_threshold: float = 0.10,
) -> dict[str, Any]:
    """Execute read-only audit + statistical analysis and write all JSON reports."""
    out_dir.mkdir(parents=True, exist_ok=True)
    pre_hashes = audit_mod.snapshot_raw_file_hashes(input_dir, RAW_PROTECTED_FILES)

    # 1. Strict integrity audit (fail-closed: never emit statistical comparisons on FAIL or INCOMPLETE!)
    audit_res = audit_mod.audit_experiment_dir(
        input_dir,
        allow_legacy_crlf_config=allow_legacy_crlf_config,
        verify_datasets_on_disk=verify_datasets_on_disk,
    )
    _write_json_lf(out_dir / "integrity_audit.json", audit_res)
    if audit_res["audit_status"] != "PASS":
        raise RuntimeError(
            f"Integrity audit {audit_res['audit_status']} "
            f"(issues={audit_res['issue_count']}, not_verified={audit_res['not_verified_count']}); "
            f"refusing to emit formal statistical comparisons. See {out_dir / 'integrity_audit.json'}"
        )

    cfg = common.load_json_strict(input_dir / "experiment_config.json")
    records_pkg = common.load_json_strict(input_dir / "formal_records.json")
    provenance = common.load_json_strict(input_dir / "sample_provenance.json")
    mem_path = input_dir / "memory_measurements.json"
    mem_data = common.load_json_strict(mem_path) if mem_path.exists() else {}

    records: list[dict[str, Any]] = records_pkg["records"]

    # 2. Descriptive (batch-level) + round-level statistics
    desc_math: list[dict[str, Any]] = []
    desc_overhead: list[dict[str, Any]] = []
    round_math: list[dict[str, Any]] = []
    skipped_and_unsupported: list[dict[str, Any]] = []

    # Lookup map for paired comparisons: (shape_id, distribution, workload, scope, runner_key) -> entry
    pair_map: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    order_observations_by_runner: dict[str, list[dict[str, Any]]] = {}

    for rec in records:
        eid = rec["experiment_id"]
        scope = rec["measurement_scope"]
        estatus = rec["execution_status"]

        if estatus in ("SKIPPED", "TIMEOUT", "UNSUPPORTED"):
            skipped_and_unsupported.append(
                {
                    "experiment_id": eid,
                    "implementation": rec["implementation"],
                    "track": rec["track"],
                    "workload": rec["workload"],
                    "distribution": rec["distribution"],
                    "rows": rec["rows"],
                    "cols": rec["cols"],
                    "measurement_scope": scope,
                    "execution_status": estatus,
                    "error_type": rec["error_type"],
                    "failure_reason": rec["failure_reason"],
                }
            )
            continue

        if scope in ("runtime_init", "dataset_load") and estatus == "PASS":
            st = stats_mod.describe_series(rec["raw_timing_ns"])
            desc_overhead.append(
                {
                    "experiment_id": eid,
                    "measurement_scope": scope,
                    "implementation": rec["implementation"],
                    "track": rec["track"],
                    "dataset_id": rec["dataset_id"],
                    "rows": rec["rows"],
                    "cols": rec["cols"],
                    "unit": "ns",
                    "start_mode": rec["start_mode"],
                    "statistics": st,
                }
            )
            continue

        if scope not in common.MATH_SCOPES or estatus != "PASS":
            continue

        pv = provenance[eid]
        batch = int(rec["batch_iterations_per_sample"])
        per_iter_ns = [float(x) / batch for x in rec["raw_timing_ns"]]
        batch_stats = stats_mod.describe_series(per_iter_ns)
        rounds_map = _extract_rounds_for_record(rec, pv)
        round_ids = sorted(rounds_map)
        round_medians_map = {r: stats_mod.describe_series(rounds_map[r])["median"] for r in round_ids}
        round_medians_list = [round_medians_map[r] for r in round_ids]
        round_summary = stats_mod.describe_series(round_medians_list)
        drift_rho = stats_mod.round_drift_spearman(round_ids, round_medians_list)

        sid = pv.get("shape_id") or f"{rec['rows']}x{rec['cols']}"
        rkey = pv.get("runner_key") or f"{rec['implementation']}_{rec['track']}"
        combo_med = batch_stats["median"]

        order_by_round = {int(s["round"]): int(s["order_in_round"]) for s in pv.get("sample_order", [])}
        per_round_detail = []
        for r in round_ids:
            rmed = round_medians_map[r]
            rel = (rmed / combo_med) if combo_med > 0 else 1.0
            oir = order_by_round.get(r)
            per_round_detail.append(
                {
                    "round": r,
                    "order_in_round": oir,
                    "sample_count": len(rounds_map[r]),
                    "round_median_ns": rmed,
                    "round_min_ns": min(rounds_map[r]),
                    "round_max_ns": max(rounds_map[r]),
                    "relative_to_combo_median": rel,
                }
            )
            if oir is not None:
                order_observations_by_runner.setdefault(rkey, []).append(
                    {"order_in_round": oir, "relative_to_combo_median": rel}
                )

        desc_entry = {
            "experiment_id": eid,
            "group": pv.get("group"),
            "shape_id": sid,
            "rows": rec["rows"],
            "cols": rec["cols"],
            "distribution": rec["distribution"],
            "workload": rec["workload"],
            "measurement_scope": scope,
            "runner_key": rkey,
            "implementation": rec["implementation"],
            "track": rec["track"],
            "dataset_id": rec["dataset_id"],
            "dataset_sha256": rec["dataset_sha256"],
            "batch_iterations_per_sample": batch,
            "warmup_iterations": rec["warmup_iterations"],
            "unit": "ns_per_iteration",
            "observation_level": "batch_level_descriptive_only",
            "round_count": len(round_ids),
            "batch_statistics": batch_stats,
            "round_median_summary": {
                "round_medians_ns": round_medians_list,
                "round_median_of_medians_ns": round_summary["median"],
                "round_min_ns": round_summary["min"],
                "round_max_ns": round_summary["max"],
                "round_range_ns": round_summary["max"] - round_summary["min"],
            },
            "accuracy_summary": {
                "verification_scope": rec["accuracy_metrics"]["verification_scope"],
                "reference_method": rec["accuracy_metrics"]["reference_method"],
                "max_abs_error": rec["accuracy_metrics"]["max_abs_error"],
                "max_ulp_distance": rec["accuracy_metrics"]["max_ulp_distance"],
                "max_tolerance_ratio": rec["accuracy_metrics"]["max_tolerance_ratio"],
                "tolerance_violation_count": rec["accuracy_metrics"]["tolerance_violation_count"],
            },
        }
        desc_math.append(desc_entry)

        round_entry = {
            "experiment_id": eid,
            "shape_id": sid,
            "rows": rec["rows"],
            "cols": rec["cols"],
            "distribution": rec["distribution"],
            "workload": rec["workload"],
            "measurement_scope": scope,
            "runner_key": rkey,
            "implementation": rec["implementation"],
            "track": rec["track"],
            "round_count": len(round_ids),
            "observation_level": "round_level_primary_inference_unit",
            "round_statistics": round_summary,
            "round_drift_spearman_rho": drift_rho,
            "rounds": per_round_detail,
        }
        round_math.append(round_entry)

        pair_map[(sid, rec["distribution"], rec["workload"], scope, rkey)] = {
            "record": rec,
            "provenance": pv,
            "round_medians_map": round_medians_map,
            "batch_stats": batch_stats,
            "round_entry": round_entry,
        }

    # 3. Paired round-level comparisons (strictly verified comparability)
    contexts = sorted({(k[0], k[1], k[2], k[3]) for k in pair_map})
    paired_results: list[dict[str, Any]] = []
    skipped_pairs: list[dict[str, Any]] = []

    for sid, dist, wl, scope in contexts:
        for num_key, den_key, comp_label in COMPARISON_SPECS:
            num_item = pair_map.get((sid, dist, wl, scope, num_key))
            den_item = pair_map.get((sid, dist, wl, scope, den_key))
            if num_item is None or den_item is None:
                skipped_pairs.append(
                    {
                        "shape_id": sid,
                        "distribution": dist,
                        "workload": wl,
                        "measurement_scope": scope,
                        "comparison": comp_label,
                        "numerator_runner": num_key,
                        "denominator_runner": den_key,
                        "reason": "missing_comparable_record",
                    }
                )
                continue

            nr, dr = num_item["record"], den_item["record"]
            if (
                nr["dataset_sha256"] != dr["dataset_sha256"]
                or nr["workload"] != dr["workload"]
                or nr["measurement_scope"] != dr["measurement_scope"]
                or nr["rows"] != dr["rows"]
                or nr["cols"] != dr["cols"]
            ):
                skipped_pairs.append(
                    {
                        "shape_id": sid,
                        "distribution": dist,
                        "workload": wl,
                        "measurement_scope": scope,
                        "comparison": comp_label,
                        "numerator_runner": num_key,
                        "denominator_runner": den_key,
                        "reason": "dataset_or_boundary_mismatch",
                    }
                )
                continue

            # Check actual round pairing alignment
            num_r = num_item["round_medians_map"]
            den_r = den_item["round_medians_map"]
            if set(num_r) != set(den_r):
                skipped_pairs.append(
                    {
                        "shape_id": sid,
                        "distribution": dist,
                        "workload": wl,
                        "measurement_scope": scope,
                        "comparison": comp_label,
                        "numerator_runner": num_key,
                        "denominator_runner": den_key,
                        "reason": "unmatched_round_ids",
                    }
                )
                continue

            same_track = nr["track"] == dr["track"]
            same_lang = nr["language"] == dr["language"]
            salt = f"{sid}|{dist}|{wl}|{scope}|{num_key}_over_{den_key}"
            pa = stats_mod.paired_round_analysis(
                num_r, den_r, seed=seed, salt=salt, n_boot=n_boot, alpha=0.05
            )
            paired_results.append(
                {
                    "shape_id": sid,
                    "rows": nr["rows"],
                    "cols": nr["cols"],
                    "distribution": dist,
                    "workload": wl,
                    "measurement_scope": scope,
                    "dataset_id": nr["dataset_id"],
                    "dataset_sha256": nr["dataset_sha256"],
                    "comparison": comp_label,
                    "numerator_runner": num_key,
                    "denominator_runner": den_key,
                    "numerator_track": nr["track"],
                    "denominator_track": dr["track"],
                    "same_numerical_track": same_track,
                    "same_language": same_lang,
                    "ratio_definition": f"{num_key} / {den_key} (< 1.0 means numerator is faster)",
                    "attribution_caveat": (
                        "Same-track cross-language comparison (still includes compiler/overflow-check/runtime differences)."
                        if (same_track and not same_lang)
                        else (
                            "Same-language track comparison (isolates stabilization/track overhead within runner)."
                            if same_lang
                            else "Cross-track comparison: combines numerical strategy differences and implementation/runtime differences; do not attribute solely to language."
                        )
                    ),
                    **pa,
                }
            )

    # 4. Sensitivity analysis (high CV, IQR/MAD, order effect, round drift, leave-one-round-out)
    high_cv_records: list[dict[str, Any]] = []
    cv_by_runner: dict[str, list[float]] = {}
    cv_values_all: list[float] = []
    drift_flagged: list[dict[str, Any]] = []

    round_lookup = {r["experiment_id"]: r for r in round_math}
    for entry in desc_math:
        st = entry["batch_statistics"]
        cv = st["cv"]
        if cv is None:
            continue
        cv_values_all.append(cv)
        cv_by_runner.setdefault(entry["runner_key"], []).append(cv)
        re = round_lookup[entry["experiment_id"]]
        drift_rho = re["round_drift_spearman_rho"]
        if drift_rho is not None and abs(drift_rho) >= 0.9:
            drift_flagged.append(
                {
                    "experiment_id": entry["experiment_id"],
                    "shape_id": entry["shape_id"],
                    "workload": entry["workload"],
                    "runner_key": entry["runner_key"],
                    "round_count": re["round_count"],
                    "round_drift_spearman_rho": drift_rho,
                }
            )
        if cv > high_cv_threshold:
            # Leave-one-round-out sensitivity on round median (never deleting from primary analysis)
            rmeds = entry["round_median_summary"]["round_medians_ns"]
            loro_meds = []
            if len(rmeds) >= 3:
                for i in range(len(rmeds)):
                    sub = rmeds[:i] + rmeds[i + 1 :]
                    loro_meds.append(stats_mod.describe_series(sub)["median"])
            # Trimmed extremes sensitivity (drop single min & max batch sample only for diagnostic delta)
            pv = provenance[entry["experiment_id"]]
            per_iter = sorted(float(x) / entry["batch_iterations_per_sample"] for x in pair_map[
                (entry["shape_id"], entry["distribution"], entry["workload"], entry["measurement_scope"], entry["runner_key"])
            ]["record"]["raw_timing_ns"])
            trimmed_med = stats_mod.describe_series(per_iter[1:-1])["median"] if len(per_iter) >= 4 else st["median"]
            high_cv_records.append(
                {
                    "experiment_id": entry["experiment_id"],
                    "shape_id": entry["shape_id"],
                    "distribution": entry["distribution"],
                    "workload": entry["workload"],
                    "runner_key": entry["runner_key"],
                    "round_count": entry["round_count"],
                    "sample_count": st["count"],
                    "median_ns": st["median"],
                    "mean_ns": st["mean"],
                    "min_ns": st["min"],
                    "max_ns": st["max"],
                    "iqr_ns": st["iqr"],
                    "mad_ns": st["mad"],
                    "relative_mad": st["relative_mad"],
                    "cv": cv,
                    "trimmed_one_each_median_ns": trimmed_med,
                    "trimmed_median_pct_shift": ((trimmed_med - st["median"]) / st["median"] * 100.0) if st["median"] else 0.0,
                    "loro_median_min_ns": min(loro_meds) if loro_meds else None,
                    "loro_median_max_ns": max(loro_meds) if loro_meds else None,
                    "round_drift_spearman_rho": drift_rho,
                }
            )
    high_cv_records.sort(key=lambda x: x["cv"], reverse=True)

    sensitivity_payload = {
        "stat_conventions": stats_mod.STAT_CONVENTIONS,
        "high_cv_threshold": high_cv_threshold,
        "note": "Primary analysis retains ALL valid samples without outlier deletion. Leave-one-round-out and trimmed statistics are diagnostic sensitivity checks only.",
        "overall_cv_distribution": stats_mod.describe_series(cv_values_all) if cv_values_all else None,
        "cv_distribution_by_runner": {
            rk: stats_mod.describe_series(vs) for rk, vs in sorted(cv_by_runner.items())
        },
        "high_cv_count": len(high_cv_records),
        "high_cv_count_by_runner": {
            rk: sum(1 for x in high_cv_records if x["runner_key"] == rk)
            for rk in sorted(cv_by_runner)
        },
        "order_effect_by_runner": {
            rk: _order_effect_for_group(obs) for rk, obs in sorted(order_observations_by_runner.items())
        },
        "strong_monotonic_round_drift_count": len(drift_flagged),
        "strong_monotonic_round_drift": drift_flagged,
        "high_cv_records": high_cv_records,
    }

    # 5. Memory analysis (strictly respecting OS measurement boundaries)
    mem_entries_out: list[dict[str, Any]] = []
    for mk, me in sorted(mem_data.get("entries", {}).items()):
        if me.get("status") != "ok":
            mem_entries_out.append(
                {
                    "key": mk,
                    "shape_id": me.get("shape_id"),
                    "workload": me.get("workload"),
                    "runner_key": me.get("runner_key"),
                    "status": me.get("status"),
                    "reason": me.get("reason"),
                }
            )
            continue
        stages = me["stages"]
        i_med = stages["runtime_init"]["peak_rss"]["median_bytes"]
        l_med = stages["after_input_load"]["peak_rss"]["median_bytes"]
        f_med = stages["full_workload"]["peak_rss"]["median_bytes"]
        fc_med = stages["full_workload"]["peak_commit"]["median_bytes"]
        raw_load_minus_init = (l_med - i_med) if (l_med is not None and i_med is not None) else None
        raw_full_minus_load = (f_med - l_med) if (f_med is not None and l_med is not None) else None
        mem_entries_out.append(
            {
                "key": mk,
                "shape_id": me["shape_id"],
                "rows": me["rows"],
                "cols": me["cols"],
                "workload": me["workload"],
                "runner_key": me["runner_key"],
                "implementation": me["implementation"],
                "track": me["track"],
                "status": "ok",
                "repeats": me["repeats"],
                "measurement_api": me.get("measurement_api"),
                "commit_api": me.get("commit_api"),
                "runtime_init_peak_ws_bytes": i_med,
                "after_load_peak_ws_bytes": l_med,
                "full_workload_peak_ws_bytes": f_med,
                "full_workload_peak_commit_bytes": fc_med,
                "raw_cross_process_load_minus_init_bytes": raw_load_minus_init,
                "raw_cross_process_full_minus_load_bytes": raw_full_minus_load,
                "reported_compute_delta_status": me["derived_estimates"]["compute_delta_over_load"]["status"],
                "caveat": (
                    "Cross-process PeakWorkingSetSize differences are NOT algorithm-exclusive memory. "
                    "Source-level differences (buffer lifetime, input cloning, Python/NumPy object conversions, "
                    "and OS page granularity) are potential confounding factors not isolated by controlled experiments."
                ),
            }
        )

    memory_payload = {
        "measurement_caveats": [
            "Windows GetProcessMemoryInfo.PeakWorkingSetSize reports full-process physical resident peak, not pure algorithm heap allocation.",
            "PeakWorkingSetSize deltas across separate init/load/full processes are confounded by buffer lifetime, allocator arenas, and page granularity.",
            "Linux getrusage(RUSAGE_CHILDREN).ru_maxrss is not directly comparable 1:1 to Windows PeakWorkingSetSize without disclosing paging/RSS semantics.",
        ],
        "harness_allocation_disclosures": {
            "python_numpy_a": "impl/numpy/runner.py calls values.ravel().tolist() during dataset load to compute FNV-1a proof hash, creating a temporary Python list of boxed floats.",
            "bloodmodel_b": "impl/blood/runner.blood run_bench_mode clones inp.values into m.values before calling normalize, retaining an extra copy of the input matrix.",
            "rust_a_and_b": "impl/rust/src/main.rs drops the raw Vec<u8> file buffer inside read_bmds before computing normalize, allowing allocator slot reuse across load/compute phases.",
        },
        "entries": mem_entries_out,
    }

    # 6. Reproducibility manifest (version & hash mapping)
    current_git_head = None
    try:
        current_git_head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=(repo_root or REPO_ROOT), text=True
        ).strip()
    except Exception:
        current_git_head = None

    root_for_hash = repo_root or REPO_ROOT
    runner_mapping: dict[str, Any] = {}
    for rk, rm in sorted(cfg.get("runners", {}).items()):
        cur_src_sha = _combined_source_sha256(root_for_hash, rm.get("source_files", []))
        runner_mapping[rk] = {
            "source_files": rm.get("source_files"),
            "recorded_source_sha256": rm.get("source_sha256"),
            "current_source_sha256": cur_src_sha,
            "matches_current_workspace": (cur_src_sha == rm.get("source_sha256")) if cur_src_sha else None,
            "recorded_binary_sha256": rm.get("binary_sha256"),
            "optimization_flags": rm.get("optimization_flags"),
        }

    repro_manifest = {
        "generated_utc": _utc_now(),
        "analysis_seed": seed,
        "bootstrap_iterations": n_boot,
        "config_git_commit_sha": cfg.get("git_commit_sha"),
        "current_git_head": current_git_head,
        "config_hash_audit": audit_res["config_hash_audit"],
        "version_mapping_note": (
            "config_git_commit_sha reflects the HEAD commit at the time the experiment started; "
            "if runner sources were uncommitted at measurement time, use runner source/binary "
            "SHA-256 matches to identify the exact reproducible commit."
        ),
        "runners": runner_mapping,
        "environment_summary": cfg.get("environment"),
        "thread_env": cfg.get("thread_env"),
        "raw_files_sha256_before_analysis": pre_hashes,
        "stat_conventions": stats_mod.STAT_CONVENTIONS,
    }

    # Write outputs
    _write_json_lf(
        out_dir / "descriptive_statistics.json",
        {
            "generated_utc": _utc_now(),
            "notice": "Batch-level statistics are descriptive only; use round_statistics.json and paired_comparisons.json for inference.",
            "stat_conventions": stats_mod.STAT_CONVENTIONS,
            "math_record_count": len(desc_math),
            "overhead_record_count": len(desc_overhead),
            "skipped_and_unsupported_count": len(skipped_and_unsupported),
            "math_records": desc_math,
            "overhead_records": desc_overhead,
            "skipped_and_unsupported": skipped_and_unsupported,
        },
    )
    _write_json_lf(
        out_dir / "round_statistics.json",
        {
            "generated_utc": _utc_now(),
            "stat_conventions": stats_mod.STAT_CONVENTIONS,
            "round_record_count": len(round_math),
            "round_structure_histogram": audit_res["round_structure_histogram"],
            "records": round_math,
        },
    )
    _write_json_lf(
        out_dir / "paired_comparisons.json",
        {
            "generated_utc": _utc_now(),
            "seed": seed,
            "n_boot": n_boot,
            "stat_conventions": stats_mod.STAT_CONVENTIONS,
            "comparison_count": len(paired_results),
            "skipped_pair_count": len(skipped_pairs),
            "comparisons": paired_results,
            "skipped_pairs": skipped_pairs,
        },
    )
    _write_json_lf(out_dir / "sensitivity_analysis.json", sensitivity_payload)
    _write_json_lf(out_dir / "memory_analysis.json", memory_payload)

    # Verify read-only preservation of raw inputs!
    post_hashes = audit_mod.snapshot_raw_file_hashes(input_dir, RAW_PROTECTED_FILES)
    if post_hashes != pre_hashes:
        raise RuntimeError("READ-ONLY VIOLATION: raw input file hash changed during analysis!")
    repro_manifest["raw_files_read_only_verified"] = True
    _write_json_lf(out_dir / "reproducibility_manifest.json", repro_manifest)

    return {
        "audit_status": audit_res["audit_status"],
        "math_records": len(desc_math),
        "overhead_records": len(desc_overhead),
        "paired_comparisons": len(paired_results),
        "high_cv_count": len(high_cv_records),
        "raw_files_read_only_verified": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic benchmark integrity audit and statistical analysis.")
    parser.add_argument("--input-dir", type=Path, required=True, help="Path to formal_runner.py output directory (read-only).")
    parser.add_argument("--out-dir", type=Path, required=True, help="Path for JSON analysis outputs.")
    parser.add_argument("--seed", type=int, default=2026122604)
    parser.add_argument("--n-boot", type=int, default=5000)
    parser.add_argument("--high-cv-threshold", type=float, default=0.10)
    parser.add_argument("--allow-legacy-crlf-config", action="store_true")
    parser.add_argument("--skip-disk-dataset-hash", action="store_true")
    args = parser.parse_args()

    summary = run_full_analysis(
        args.input_dir,
        args.out_dir,
        seed=args.seed,
        n_boot=args.n_boot,
        allow_legacy_crlf_config=args.allow_legacy_crlf_config,
        verify_datasets_on_disk=not args.skip_disk_dataset_hash,
        high_cv_threshold=args.high_cv_threshold,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
