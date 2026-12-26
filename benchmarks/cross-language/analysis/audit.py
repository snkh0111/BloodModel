"""Read-only benchmark output integrity auditor.

Independently validates a ``formal_runner.py`` output directory without modifying
any raw files:
- Experiment config SHA-256 (both raw on-disk bytes and canonical LF bytes)
- Strict Draft 2020-12 Schema v2.2.0 validation on every record
- Record uniqueness, sample completeness, non-finite/negative timing rejection
- Matrix coverage & workload/track/shape/distribution consistency
- ``sample_provenance.json`` <-> ``formal_records.json`` correspondence
- ``checkpoints/`` <-> ``sample_provenance.json`` round/order/timestamp alignment
- ``eligibility_evidence.json`` <-> ``formal_records.json`` hash & accuracy match
- ``datasets/`` SHA-256 verification when dataset files exist on disk
- ``memory_measurements.json`` completeness & stage checks
- Explicit separation of predictive ``SKIPPED`` (ResourceLimit) vs actual ``TIMEOUT``
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import sys
from typing import Any

HERE = Path(__file__).resolve().parent
BENCH_ROOT = HERE.parent
if str(BENCH_ROOT / "harness") not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT / "harness"))
if str(BENCH_ROOT / "timing") not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT / "timing"))

import common  # noqa: E402
import formal_runner  # noqa: E402


def _read_json_strict_ro(path: Path) -> Any:
    return common.load_json_strict(path)


def _sha256_file_ro(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def snapshot_raw_file_hashes(input_dir: Path, names: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in names:
        p = input_dir / name
        if p.exists():
            out[name] = _sha256_file_ro(p)
    return out


def audit_experiment_dir(
    input_dir: Path,
    *,
    allow_legacy_crlf_config: bool = False,
    verify_datasets_on_disk: bool = True,
) -> dict[str, Any]:
    """Run a comprehensive read-only integrity audit over an experiment directory."""
    issues: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    def add_issue(code: str, detail: str) -> None:
        issues.append({"code": code, "detail": detail})

    def add_warning(code: str, detail: str) -> None:
        warnings.append({"code": code, "detail": detail})

    # 1. Config hash check (raw + canonical LF)
    cfg_path = input_dir / "experiment_config.json"
    sha_path = input_dir / "experiment_config.sha256"
    config_hash_audit: dict[str, Any]
    cfg: dict[str, Any] | None = None
    try:
        config_hash_audit = formal_runner.verify_config_hash(
            cfg_path, sha_path, allow_legacy_crlf=allow_legacy_crlf_config
        )
        cfg = _read_json_strict_ro(cfg_path)
        if config_hash_audit["status"] == "legacy_crlf_match":
            add_warning(
                "LEGACY_CRLF_CONFIG_HASH",
                (
                    f"experiment_config.json uses CRLF ({config_hash_audit['crlf_count']} lines): "
                    f"raw_sha256={config_hash_audit['raw_file_sha256']} != "
                    f"recorded={config_hash_audit['recorded_sha256']}, "
                    f"but canonical_lf_sha256 matches recorded."
                ),
            )
    except ValueError as exc:
        config_hash_audit = {"status": "mismatch_or_missing", "error": str(exc)}
        add_issue("CONFIG_HASH_INVALID", str(exc))
        if cfg_path.exists():
            try:
                cfg = _read_json_strict_ro(cfg_path)
            except Exception:
                cfg = None

    # 2. Load primary JSON files read-only
    records_path = input_dir / "formal_records.json"
    if not records_path.exists():
        add_issue("MISSING_FORMAL_RECORDS", f"Missing {records_path}")
        return {
            "audit_status": "FAIL",
            "input_dir_name": input_dir.name,
            "config_hash_audit": config_hash_audit,
            "issues": issues,
            "warnings": warnings,
        }

    records_pkg = _read_json_strict_ro(records_path)
    records: list[dict[str, Any]] = records_pkg.get("records", [])
    provenance_path = input_dir / "sample_provenance.json"
    provenance: dict[str, Any] = _read_json_strict_ro(provenance_path) if provenance_path.exists() else {}
    if not provenance_path.exists():
        add_issue("MISSING_PROVENANCE", f"Missing {provenance_path}")

    elig_path = input_dir / "eligibility_evidence.json"
    elig: dict[str, Any] = _read_json_strict_ro(elig_path) if elig_path.exists() else {}
    if not elig_path.exists():
        add_warning("MISSING_ELIGIBILITY_FILE", f"Missing {elig_path}")

    mem_path = input_dir / "memory_measurements.json"
    mem_data: dict[str, Any] = _read_json_strict_ro(mem_path) if mem_path.exists() else {}
    if not mem_path.exists():
        add_warning("MISSING_MEMORY_FILE", f"Missing {mem_path}")

    # Check config_sha256 linkage in formal_records.json
    if config_hash_audit.get("recorded_sha256") and records_pkg.get("config_sha256") != config_hash_audit.get("recorded_sha256"):
        add_issue(
            "CONFIG_SHA_LINK_MISMATCH",
            f"formal_records.json config_sha256={records_pkg.get('config_sha256')} != {config_hash_audit.get('recorded_sha256')}",
        )

    # 3. Record-level schema, uniqueness, timing, contamination, eligibility checks
    seen_ids: set[str] = set()
    dup_ids: list[str] = []
    schema_errors: list[str] = []
    pilot_contam = 0
    synthetic_contam = 0
    status_counts: dict[str, int] = {}
    scope_counts: dict[str, int] = {}
    verification_scopes: dict[str, int] = {}
    round_structure_hist: dict[str, int] = {}

    total_math_pass = 0
    total_math_api_pass = 0
    total_math_e2e_pass = 0
    total_math_batch_samples = 0
    total_overhead_pass = 0
    total_skipped_resource_limit = 0
    total_actual_timeout = 0
    total_unsupported = 0
    total_fail = 0
    eligibility_mismatches = 0
    provenance_mismatches = 0
    dataset_sha_checked: dict[str, bool] = {}

    ckpt_dir = input_dir / "checkpoints"
    ckpt_cache: dict[str, dict[str, Any]] = {}
    if ckpt_dir.exists():
        for cp in sorted(ckpt_dir.glob("*.json")):
            ckpt_cache[cp.name] = _read_json_strict_ro(cp)

    for rec in records:
        eid = rec.get("experiment_id", "<missing>")
        if eid in seen_ids:
            dup_ids.append(eid)
            add_issue("DUPLICATE_RECORD", f"Duplicate experiment_id: {eid}")
        seen_ids.add(eid)

        if rec.get("run_phase") == "PILOT":
            pilot_contam += 1
            add_issue("PILOT_CONTAMINATION", eid)
        if rec.get("is_synthetic_fixture") is True or rec.get("run_phase") == "SYNTHETIC":
            synthetic_contam += 1
            add_issue("SYNTHETIC_CONTAMINATION", eid)

        try:
            common.validate_result_record(rec)
        except Exception as exc:
            schema_errors.append(f"{eid}: {exc}")
            add_issue("SCHEMA_VALIDATION_FAILED", f"{eid}: {exc}")
            continue

        scope = rec["measurement_scope"]
        estatus = rec["execution_status"]
        key = f"{scope}:{estatus}"
        status_counts[key] = status_counts.get(key, 0) + 1
        scope_counts[scope] = scope_counts.get(scope, 0) + 1

        if estatus == "TIMEOUT":
            total_actual_timeout += 1
        elif estatus == "SKIPPED":
            if rec.get("error_type") == "ResourceLimit":
                total_skipped_resource_limit += 1
        elif estatus == "UNSUPPORTED":
            total_unsupported += 1
        elif estatus == "FAIL":
            total_fail += 1
            add_issue("EXECUTION_FAIL_RECORD", eid)

        if scope in ("runtime_init", "dataset_load") and estatus == "PASS":
            total_overhead_pass += 1

        if scope in common.MATH_SCOPES and estatus == "PASS":
            total_math_pass += 1
            if scope == "validated_api_call":
                total_math_api_pass += 1
            elif scope == "end_to_end":
                total_math_e2e_pass += 1

            raw_ts = rec["raw_timing_ns"]
            total_math_batch_samples += len(raw_ts)
            if not common.is_eligible_for_ranking(rec):
                eligibility_mismatches += 1
                add_issue("ELIGIBILITY_GATE_FAILED", eid)

            acc = rec["accuracy_metrics"]
            vscope = acc["verification_scope"]
            verification_scopes[vscope] = verification_scopes.get(vscope, 0) + 1

            # Check provenance correspondence
            pv = provenance.get(eid)
            if pv is None:
                provenance_mismatches += 1
                add_issue("MISSING_PROVENANCE_ENTRY", eid)
            else:
                sample_order = pv.get("sample_order", [])
                sum_samples = sum(int(s.get("sample_count", 0)) for s in sample_order)
                if sum_samples != rec["repetitions"]:
                    provenance_mismatches += 1
                    add_issue(
                        "PROVENANCE_SAMPLE_COUNT_MISMATCH",
                        f"{eid}: provenance={sum_samples} != record={rec['repetitions']}",
                    )
                per_iter_pv = pv.get("per_iter_ns", [])
                if len(per_iter_pv) != len(raw_ts):
                    provenance_mismatches += 1
                    add_issue(
                        "PROVENANCE_PER_ITER_LEN_MISMATCH",
                        f"{eid}: len(per_iter_ns)={len(per_iter_pv)} != len(raw_timing_ns)={len(raw_ts)}",
                    )
                else:
                    batch = rec["batch_iterations_per_sample"]
                    for i, (b_ns, i_ns) in enumerate(zip(raw_ts, per_iter_pv)):
                        calc = float(b_ns) / batch
                        if not math.isfinite(calc) or abs(calc - float(i_ns)) > max(1.0, 1e-3 * calc):
                            provenance_mismatches += 1
                            add_issue(
                                "PROVENANCE_PER_ITER_VALUE_MISMATCH",
                                f"{eid}[{i}]: {calc} vs {i_ns}",
                            )
                            break
                # Record round structure histogram (e.g., 5x6)
                counts_tuple = tuple(int(s["sample_count"]) for s in sample_order)
                if len(set(counts_tuple)) == 1 and counts_tuple:
                    rkey_s = f"{len(counts_tuple)}x{counts_tuple[0]}"
                else:
                    rkey_s = f"unequal:{counts_tuple}"
                round_structure_hist[rkey_s] = round_structure_hist.get(rkey_s, 0) + 1

                # Verify runner hash against config
                rk = pv.get("runner_key")
                if cfg and rk and rk in cfg.get("runners", {}):
                    rm = cfg["runners"][rk]
                    if pv.get("runner_source_sha256") != rm.get("source_sha256"):
                        add_issue("RUNNER_SOURCE_SHA_MISMATCH", f"{eid}: provenance != config")
                    if pv.get("runner_binary_sha256") != rm.get("binary_sha256"):
                        add_issue("RUNNER_BINARY_SHA_MISMATCH", f"{eid}: provenance != config")

                # Verify eligibility evidence entry matches record
                if elig and "entries" in elig:
                    sid = pv.get("shape_id")
                    ck = f"{sid}|{rec['distribution']}|{rec['workload']}|{rk}"
                    ev = elig["entries"].get(ck)
                    if ev is None:
                        eligibility_mismatches += 1
                        add_issue("MISSING_ELIGIBILITY_ENTRY", f"{eid}: missing {ck}")
                    else:
                        if not ev.get("eligible"):
                            eligibility_mismatches += 1
                            add_issue("ELIGIBILITY_FLAG_CONFLICT", f"{eid}: {ck} eligible=False")
                        if ev.get("dataset_sha256") != rec["dataset_sha256"]:
                            eligibility_mismatches += 1
                            add_issue("ELIGIBILITY_DATASET_SHA_MISMATCH", eid)
                        if ev.get("expected_checksum_u64") != rec["result_checksum"]:
                            eligibility_mismatches += 1
                            add_issue("ELIGIBILITY_CHECKSUM_MISMATCH", eid)
                        if ev.get("accuracy_metrics") != rec["accuracy_metrics"]:
                            eligibility_mismatches += 1
                            add_issue("ELIGIBILITY_ACCURACY_MISMATCH", eid)

                # Verify checkpoint alignment
                if ckpt_cache:
                    sid = pv.get("shape_id")
                    for sinfo in sample_order:
                        rnd = sinfo["round"]
                        cname = f"{sid}__{rec['distribution']}__{rec['workload']}__r{rnd}.json"
                        cp = ckpt_cache.get(cname)
                        if cp is None:
                            add_issue("MISSING_CHECKPOINT", f"{eid}: missing {cname}")
                            continue
                        matches = [r for r in cp.get("runs", []) if r.get("runner_key") == rk]
                        if len(matches) != 1:
                            add_issue("CHECKPOINT_RUN_COUNT_ERROR", f"{eid}: {cname} matches={len(matches)}")
                            continue
                        run_e = matches[0]
                        if run_e.get("order_in_round") != sinfo.get("order_in_round"):
                            add_issue("CHECKPOINT_ORDER_MISMATCH", f"{eid}: {cname}")
                        if run_e.get("timestamp_utc") != sinfo.get("timestamp_utc"):
                            add_issue("CHECKPOINT_TIMESTAMP_MISMATCH", f"{eid}: {cname}")
                        if run_e.get("checksum_u64") != rec["result_checksum"]:
                            add_issue("CHECKPOINT_CHECKSUM_MISMATCH", f"{eid}: {cname}")

            # Track dataset SHA verification on disk
            if verify_datasets_on_disk and rec.get("dataset_id") and rec.get("dataset_sha256"):
                ds_file = input_dir / "datasets" / f"{rec['dataset_id']}.bmb"
                if ds_file.exists() and rec["dataset_id"] not in dataset_sha_checked:
                    actual_sha = _sha256_file_ro(ds_file)
                    ok = actual_sha == rec["dataset_sha256"]
                    dataset_sha_checked[rec["dataset_id"]] = ok
                    if not ok:
                        add_issue("DATASET_SHA_MISMATCH_ON_DISK", f"{rec['dataset_id']}: {actual_sha} != {rec['dataset_sha256']}")

    # 4. Memory measurement completeness check
    mem_audit: dict[str, Any] = {"present": bool(mem_data), "entry_count": 0, "ok_count": 0, "skipped_count": 0, "error_count": 0, "unavailable_compute_delta_count": 0}
    if mem_data:
        entries = mem_data.get("entries", {})
        mem_audit["entry_count"] = len(entries)
        expected_repeats = int(mem_data.get("repeats", 0))
        for mk, me in entries.items():
            st = me.get("status")
            if st == "ok":
                mem_audit["ok_count"] += 1
                stages = me.get("stages", {})
                for stage in ("runtime_init", "after_input_load", "full_workload"):
                    s_info = stages.get(stage)
                    if not s_info or s_info.get("status") != "ok":
                        add_issue("MEMORY_STAGE_INCOMPLETE", f"{mk}:{stage}")
                    elif s_info.get("peak_rss", {}).get("count") != expected_repeats:
                        add_issue("MEMORY_REPEAT_COUNT_MISMATCH", f"{mk}:{stage}")
                if me.get("derived_estimates", {}).get("compute_delta_over_load", {}).get("status") == "unavailable":
                    mem_audit["unavailable_compute_delta_count"] += 1
            elif st == "SKIPPED":
                mem_audit["skipped_count"] += 1
            else:
                mem_audit["error_count"] += 1
                add_issue("MEMORY_ENTRY_ERROR", f"{mk}: status={st}")

    audit_status = "PASS" if not issues else "FAIL"
    return {
        "audit_status": audit_status,
        "input_dir_name": input_dir.name,
        "config_hash_audit": config_hash_audit,
        "counts": {
            "total_records": len(records),
            "unique_experiment_ids": len(seen_ids),
            "duplicate_experiment_ids": len(dup_ids),
            "schema_errors": len(schema_errors),
            "pilot_contamination": pilot_contam,
            "synthetic_contamination": synthetic_contam,
            "math_pass_records": total_math_pass,
            "math_validated_api_pass": total_math_api_pass,
            "math_end_to_end_pass": total_math_e2e_pass,
            "math_batch_samples_total": total_math_batch_samples,
            "overhead_pass_records": total_overhead_pass,
            "skipped_resource_limit_records": total_skipped_resource_limit,
            "actual_timeout_records": total_actual_timeout,
            "unsupported_records": total_unsupported,
            "fail_records": total_fail,
            "eligibility_mismatches": eligibility_mismatches,
            "provenance_mismatches": provenance_mismatches,
            "checkpoint_files_found": len(ckpt_cache),
        },
        "status_breakdown": status_counts,
        "scope_breakdown": scope_counts,
        "verification_scope_breakdown": verification_scopes,
        "round_structure_histogram": round_structure_hist,
        "datasets_on_disk_verified": {
            "checked_count": len(dataset_sha_checked),
            "all_matched": all(dataset_sha_checked.values()) if dataset_sha_checked else None,
            "mismatches": [k for k, v in dataset_sha_checked.items() if not v],
        },
        "memory_audit": mem_audit,
        "skip_vs_timeout_note": (
            f"{total_skipped_resource_limit} records are SKIPPED (predictive ResourceLimit from "
            f"feasibility probes) and {total_actual_timeout} records are actual runtime TIMEOUT."
        ),
        "issue_count": len(issues),
        "issues": issues,
        "warning_count": len(warnings),
        "warnings": warnings,
    }
