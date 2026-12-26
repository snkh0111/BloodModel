"""Strict, read-only benchmark output integrity auditor.

Independently constructs the expected experimental matrix from
``experiment_config.json`` (never from the records under audit and never using
hardcoded run counts) and validates every artifact without mutating raw files:

- Experiment config SHA-256 (raw bytes + canonical LF bytes) and runner hashes
- Record count, exact expected vs actual experiment ID set (no missing/extra/dup)
- Logical uniqueness of (shape, distribution, workload, implementation, track, scope)
- Schema Draft 2020-12 v2.2.0 and semantic eligibility gates
- Consistent ``dataset_id -> dataset_sha256`` mapping across ALL records
- Full checkpoint-level verification: shape/dist/workload/runner/round/order/
  timestamp/status/warmup/batch/batch_elapsed_ns/time_per_iteration_ns/checksum
- Exact integer-nanosecond sequence reconstruction comparing checkpoint
  ``batch_elapsed_ns`` <-> ``formal_records.raw_timing_ns`` <->
  ``sample_provenance.per_iter_ns``
- No silent skips when required evidence (checkpoints, datasets, eligibility,
  provenance, memory, overhead) is absent or verification is disabled

Statuses:
- ``PASS``: zero issues and all required verifications executed strictly.
- ``INCOMPLETE``: zero integrity violations, but at least one required artifact
  verification was explicitly disabled or unavailable (``NOT_VERIFIED``).
- ``FAIL``: one or more integrity violations detected.
"""
from __future__ import annotations

import hashlib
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


def _is_hex64(val: Any) -> bool:
    return isinstance(val, str) and len(val) == 64 and all(c in "0123456789abcdef" for c in val)


def _is_strict_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def _is_finite_num(val: Any) -> bool:
    return not isinstance(val, bool) and isinstance(val, (int, float)) and math.isfinite(float(val))


def snapshot_raw_file_hashes(input_dir: Path, names: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in names:
        p = input_dir / name
        if p.exists():
            out[name] = _sha256_file_ro(p)
    return out


def build_expected_matrix(
    cfg: dict[str, Any],
    overhead_data: dict[str, Any] | None,
) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """Independently derive expected experiment records from config (+ overhead spec).

    Returns ``(expected_by_id, matrix_issues, matrix_warnings)``.
    Zero hardcoded experiment counts are used.
    """
    expected: dict[str, dict[str, Any]] = {}
    issues: list[str] = []
    warnings: list[str] = []

    runners = cfg.get("runners")
    combos = cfg.get("combos")
    if not isinstance(runners, dict) or not isinstance(combos, dict):
        issues.append("experiment_config.json missing required 'runners' or 'combos' mapping")
        return expected, issues, warnings

    sampling_plan = cfg.get("sampling_plan") or {}
    math_groups = ("core_uniform", "extended_stress")
    for grp in math_groups:
        items = combos.get(grp)
        if items is None:
            continue
        if not isinstance(items, list):
            issues.append(f"combos.{grp} must be a list")
            continue
        for c in items:
            sid = c["shape_id"]
            dist = c["distribution"]
            wl = c["workload"]
            rkey = c["runner_key"]
            if rkey not in runners:
                issues.append(f"combos.{grp} references unknown runner_key={rkey!r}")
                continue
            if sid not in common.SHAPE_SPECS:
                issues.append(f"combos.{grp} references unknown shape_id={sid!r}")
                continue
            rm = runners[rkey]
            rows, cols, _ = common.SHAPE_SPECS[sid]
            scope = "end_to_end" if wl == "entropy_topsis" else "validated_api_call"
            eid = f"formal-{sid.lower()}-{dist}-{wl}-{rkey}"
            if eid in expected:
                issues.append(f"Duplicate expected experiment_id in config: {eid}")
                continue
            plan = sampling_plan.get(sid)
            expected[eid] = {
                "category": "math",
                "group": grp,
                "shape_id": sid,
                "rows": rows,
                "cols": cols,
                "distribution": dist,
                "workload": wl,
                "runner_key": rkey,
                "implementation": rm["implementation"],
                "language": rm["language"],
                "track": rm["track"],
                "measurement_scope": scope,
                "expected_rounds": int(plan["rounds"]) if isinstance(plan, dict) and "rounds" in plan else None,
                "expected_per_round": int(plan["per_round"]) if isinstance(plan, dict) and "per_round" in plan else None,
                "expected_total_samples": int(plan["samples"]) if isinstance(plan, dict) and "samples" in plan else None,
            }

    for u in combos.get("unsupported", []):
        rkey = u["runner_key"]
        if rkey not in runners:
            issues.append(f"combos.unsupported references unknown runner_key={rkey!r}")
            continue
        rm = runners[rkey]
        scope = u["measurement_scope"]
        eid = f"formal-unsupported-{rkey}-{scope}"
        if eid in expected:
            issues.append(f"Duplicate expected unsupported experiment_id: {eid}")
            continue
        expected[eid] = {
            "category": "unsupported",
            "group": "unsupported",
            "shape_id": None,
            "rows": None,
            "cols": None,
            "distribution": None,
            "workload": u["workload"],
            "runner_key": rkey,
            "implementation": rm["implementation"],
            "language": rm["language"],
            "track": u.get("track_requested", rm["track"]),
            "measurement_scope": scope,
            "expected_reason": u.get("reason"),
        }

    # Overhead records: manifest_counts specifies expected counts; overhead_measurements.json lists exact keys/shapes
    manifest_counts = cfg.get("manifest_counts") or {}
    exp_init_cnt = manifest_counts.get("overhead_runtime_init")
    exp_load_cnt = manifest_counts.get("overhead_dataset_load")
    if overhead_data is not None:
        init_map = overhead_data.get("runtime_init", {}).get("samples_ns", {})
        if isinstance(exp_init_cnt, int) and len(init_map) != exp_init_cnt:
            issues.append(
                f"overhead_measurements runtime_init count ({len(init_map)}) != manifest_counts ({exp_init_cnt})"
            )
        for rkey in init_map:
            if rkey not in runners:
                issues.append(f"overhead runtime_init references unknown runner_key={rkey!r}")
                continue
            rm = runners[rkey]
            eid = f"formal-overhead-runtime-init-{rkey}"
            expected[eid] = {
                "category": "overhead",
                "group": "overhead_runtime_init",
                "shape_id": None,
                "rows": None,
                "cols": None,
                "distribution": None,
                "workload": None,
                "runner_key": rkey,
                "implementation": rm["implementation"],
                "language": rm["language"],
                "track": rm["track"],
                "measurement_scope": "runtime_init",
                "expected_total_samples": len(init_map[rkey]),
            }

        load_map = overhead_data.get("dataset_load", {})
        actual_load_cnt = sum(len(info.get("samples_ns", {})) for info in load_map.values())
        if isinstance(exp_load_cnt, int) and actual_load_cnt != exp_load_cnt:
            issues.append(
                f"overhead_measurements dataset_load count ({actual_load_cnt}) != manifest_counts ({exp_load_cnt})"
            )
        for sid, info in load_map.items():
            for rkey, samples in info.get("samples_ns", {}).items():
                if rkey not in runners:
                    issues.append(f"overhead dataset_load references unknown runner_key={rkey!r}")
                    continue
                rm = runners[rkey]
                eid = f"formal-overhead-dataset-load-{sid.lower()}-{rkey}"
                expected[eid] = {
                    "category": "overhead",
                    "group": "overhead_dataset_load",
                    "shape_id": sid,
                    "rows": info.get("rows"),
                    "cols": info.get("cols"),
                    "distribution": "uniform",
                    "workload": None,
                    "runner_key": rkey,
                    "implementation": rm["implementation"],
                    "language": rm["language"],
                    "track": rm["track"],
                    "measurement_scope": "dataset_load",
                    "expected_dataset_id": info.get("dataset_id"),
                    "expected_dataset_sha256": info.get("dataset_sha256"),
                    "expected_total_samples": len(samples),
                }
    elif (isinstance(exp_init_cnt, int) and exp_init_cnt > 0) or (isinstance(exp_load_cnt, int) and exp_load_cnt > 0):
        warnings.append(
            "overhead_measurements.json absent while manifest_counts expects overhead records; "
            "overhead IDs cannot be independently reconstructed from config alone."
        )

    return expected, issues, warnings


def _float_matches_rounded(actual: float, expected: float) -> bool:
    """Compare JSON-serialized per-iteration ns (3 decimals or full precision)."""
    return _is_finite_num(actual) and _is_finite_num(expected) and abs(float(actual) - float(expected)) <= max(1e-2, 1e-6 * abs(float(expected)))


def audit_experiment_dir(
    input_dir: Path,
    *,
    allow_legacy_crlf_config: bool = False,
    verify_datasets_on_disk: bool = True,
    datasets_dir_override: Path | None = None,
    require_overhead: bool = True,
    require_memory: bool = True,
    require_checkpoints: bool = True,
    require_eligibility: bool = True,
    require_binary_hashes_for_native: bool = True,
) -> dict[str, Any]:
    """Run a comprehensive, fail-closed read-only integrity audit."""
    issues: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    not_verified: list[dict[str, str]] = []

    def add_issue(code: str, detail: str) -> None:
        issues.append({"code": code, "detail": detail})

    def add_warning(code: str, detail: str) -> None:
        warnings.append({"code": code, "detail": detail})

    def add_not_verified(code: str, detail: str) -> None:
        not_verified.append({"code": code, "detail": detail})

    # 1. Config & hash verification
    cfg_path = input_dir / "experiment_config.json"
    sha_path = input_dir / "experiment_config.sha256"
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
                    f"canonical_lf_sha256 matches recorded."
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

    # Validate runner source & binary hash evidence presence
    if cfg and isinstance(cfg.get("runners"), dict):
        for rk, rm in sorted(cfg["runners"].items()):
            if not _is_hex64(rm.get("source_sha256")):
                add_issue("RUNNER_SOURCE_HASH_MISSING", f"{rk}: missing/invalid source_sha256")
            if require_binary_hashes_for_native and rm.get("language") in ("blood", "rust", "cpp"):
                if not _is_hex64(rm.get("binary_sha256")):
                    add_issue("RUNNER_BINARY_HASH_MISSING", f"{rk}: missing/invalid binary_sha256 for native runner")

    # 2. Load required JSON artifacts read-only (no silent skips!)
    records_path = input_dir / "formal_records.json"
    if not records_path.exists():
        add_issue("MISSING_FORMAL_RECORDS", f"Missing {records_path.name}")
        return {
            "audit_status": "FAIL",
            "input_dir_name": input_dir.name,
            "config_hash_audit": config_hash_audit,
            "not_verified": not_verified,
            "issue_count": len(issues),
            "issues": issues,
            "warning_count": len(warnings),
            "warnings": warnings,
        }

    records_pkg = _read_json_strict_ro(records_path)
    records: list[dict[str, Any]] = records_pkg.get("records", [])
    if "record_count" in records_pkg:
        if records_pkg["record_count"] != len(records):
            add_issue(
                "RECORD_COUNT_MISMATCH",
                f"formal_records.json record_count={records_pkg['record_count']} != len(records)={len(records)}",
            )
    else:
        add_warning("MISSING_RECORD_COUNT_FIELD", "formal_records.json does not include record_count header field")

    if config_hash_audit.get("recorded_sha256") and records_pkg.get("config_sha256") != config_hash_audit.get("recorded_sha256"):
        add_issue(
            "CONFIG_SHA_LINK_MISMATCH",
            f"formal_records.json config_sha256={records_pkg.get('config_sha256')} != {config_hash_audit.get('recorded_sha256')}",
        )

    provenance_path = input_dir / "sample_provenance.json"
    if provenance_path.exists():
        provenance: dict[str, Any] = _read_json_strict_ro(provenance_path)
    else:
        provenance = {}
        add_issue("MISSING_PROVENANCE", f"Missing {provenance_path.name}")

    elig_path = input_dir / "eligibility_evidence.json"
    if elig_path.exists():
        elig: dict[str, Any] = _read_json_strict_ro(elig_path)
    else:
        elig = {}
        if require_eligibility:
            add_issue("MISSING_ELIGIBILITY_FILE", f"Missing required {elig_path.name}")
        else:
            add_not_verified("ELIGIBILITY_NOT_VERIFIED", f"{elig_path.name} absent")

    overhead_path = input_dir / "overhead_measurements.json"
    overhead_data: dict[str, Any] | None = None
    if overhead_path.exists():
        overhead_data = _read_json_strict_ro(overhead_path)
    elif require_overhead:
        add_issue("MISSING_OVERHEAD_FILE", f"Missing required {overhead_path.name}")
    else:
        add_not_verified("OVERHEAD_NOT_VERIFIED", f"{overhead_path.name} absent")

    mem_path = input_dir / "memory_measurements.json"
    mem_data: dict[str, Any] | None = None
    if mem_path.exists():
        mem_data = _read_json_strict_ro(mem_path)
    elif require_memory:
        add_issue("MISSING_MEMORY_FILE", f"Missing required {mem_path.name}")
    else:
        add_not_verified("MEMORY_NOT_VERIFIED", f"{mem_path.name} absent")

    ckpt_dir = input_dir / "checkpoints"
    ckpt_cache: dict[str, dict[str, Any]] = {}
    if ckpt_dir.exists() and ckpt_dir.is_dir():
        for cp in sorted(ckpt_dir.glob("*.json")):
            ckpt_cache[cp.name] = _read_json_strict_ro(cp)
        if require_checkpoints and not ckpt_cache:
            add_issue("EMPTY_CHECKPOINTS_DIR", "checkpoints/ directory contains no JSON files")
    elif require_checkpoints:
        add_issue("MISSING_CHECKPOINTS_DIR", "Missing required checkpoints/ directory")
    else:
        add_not_verified("CHECKPOINTS_NOT_VERIFIED", "checkpoints/ directory absent")

    # 3. Independently build expected matrix from config (+ overhead measurements)
    expected_matrix: dict[str, dict[str, Any]] = {}
    if cfg is not None:
        expected_matrix, mat_issues, mat_warnings = build_expected_matrix(cfg, overhead_data)
        for msg in mat_issues:
            add_issue("EXPECTED_MATRIX_ERROR", msg)
        for msg in mat_warnings:
            add_not_verified("EXPECTED_OVERHEAD_MATRIX_INCOMPLETE", msg)
    else:
        add_issue("CANNOT_BUILD_EXPECTED_MATRIX", "experiment_config.json could not be loaded")

    # 4. Iterate actual records: uniqueness, logical uniqueness, schema, matrix match, dataset SHA consistency
    seen_ids: set[str] = set()
    dup_ids: list[str] = []
    seen_logical: dict[tuple[Any, ...], str] = {}
    dataset_sha_by_id: dict[str, set[str]] = {}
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
    checkpoint_samples_verified = 0
    checkpoint_samples_expected = 0
    referenced_checkpoints: set[str] = set()
    math_record_ids: set[str] = set()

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

        # Track dataset_id -> SHA-256 across ALL records (not just first occurrence!)
        ds_id = rec.get("dataset_id")
        ds_sha = rec.get("dataset_sha256")
        if ds_id is not None and ds_sha is not None:
            dataset_sha_by_id.setdefault(ds_id, set()).add(ds_sha)

        # Match against expected matrix first so we can verify condition tags if configured
        exp = expected_matrix.get(eid)
        cfg_runners = cfg.get("runners", {}) if cfg and isinstance(cfg.get("runners"), dict) else {}
        has_cond_affinity = any("affinity_mode" in rm for rm in cfg_runners.values() if isinstance(rm, dict))
        has_cond_ovf = any("overflow_checks" in rm for rm in cfg_runners.values() if isinstance(rm, dict))

        rec_aff_pinned: bool | None = None
        if has_cond_affinity:
            rec_aff_pinned = bool(rec.get("hardware_profile", {}).get("affinity_pinned"))
        rec_ovf_mode: str | None = None
        if has_cond_ovf and rec.get("language") == "rust":
            oflags = rec.get("optimization_flags") or []
            if "overflow-checks=true" in oflags:
                rec_ovf_mode = "enabled"
            elif "overflow-checks=false" in oflags:
                rec_ovf_mode = "disabled"

        # Logical uniqueness check (detects two different IDs representing same experiment combo)
        logical_key = (
            rec["measurement_scope"],
            rec["implementation"],
            rec["track"],
            rec["workload"],
            rec["rows"],
            rec["cols"],
            rec["distribution"],
            rec["dataset_id"],
            rec_aff_pinned,
            rec_ovf_mode,
        )
        if logical_key in seen_logical:
            add_issue(
                "DUPLICATE_LOGICAL_COMBO",
                f"{eid} duplicates logical combo of {seen_logical[logical_key]}: {logical_key}",
            )
        else:
            seen_logical[logical_key] = eid

        if expected_matrix and exp is None:
            add_issue("UNEXPECTED_RECORD", f"Record {eid} not in expected experiment matrix")
        elif exp is not None:
            for field in ("implementation", "language", "track", "measurement_scope", "workload", "rows", "cols", "distribution"):
                if rec[field] != exp[field]:
                    add_issue(
                        "MATRIX_FIELD_MISMATCH",
                        f"{eid}: {field}={rec[field]!r} != expected {exp[field]!r}",
                    )
            if exp["category"] == "math":
                rm_exp = cfg_runners.get(exp["runner_key"], {})
                if has_cond_affinity and "affinity_mode" in rm_exp:
                    exp_pinned = rm_exp["affinity_mode"] == "pinned"
                    if rec_aff_pinned != exp_pinned:
                        add_issue(
                            "MATRIX_CONDITION_MISMATCH",
                            f"{eid}: affinity_pinned={rec_aff_pinned!r} != expected {exp_pinned!r}",
                        )
                if has_cond_ovf and rm_exp.get("language") == "rust" and rm_exp.get("overflow_checks") in ("enabled", "disabled"):
                    if rec_ovf_mode != rm_exp["overflow_checks"]:
                        add_issue(
                            "MATRIX_CONDITION_MISMATCH",
                            f"{eid}: overflow_checks={rec_ovf_mode!r} != expected {rm_exp['overflow_checks']!r}",
                        )
            if exp["category"] == "unsupported":
                if rec["execution_status"] != "UNSUPPORTED" or not rec.get("failure_reason"):
                    add_issue("UNSUPPORTED_STATUS_INVALID", f"{eid}: status={rec['execution_status']} reason={rec.get('failure_reason')!r}")
            elif exp["category"] == "overhead":
                if exp.get("expected_dataset_sha256") and rec["dataset_sha256"] != exp["expected_dataset_sha256"]:
                    add_issue("OVERHEAD_DATASET_SHA_MISMATCH", eid)
                if exp.get("expected_total_samples") is not None and rec["repetitions"] != exp["expected_total_samples"]:
                    add_issue("OVERHEAD_SAMPLE_COUNT_MISMATCH", f"{eid}: {rec['repetitions']} != {exp['expected_total_samples']}")

        scope = rec["measurement_scope"]
        estatus = rec["execution_status"]
        status_counts[f"{scope}:{estatus}"] = status_counts.get(f"{scope}:{estatus}", 0) + 1
        scope_counts[scope] = scope_counts.get(scope, 0) + 1

        if estatus == "TIMEOUT":
            total_actual_timeout += 1
            if not rec.get("failure_reason") or rec.get("timeout_limit_ns") is None or rec.get("elapsed_ns") is None:
                add_issue("TIMEOUT_METADATA_INVALID", eid)
        elif estatus == "SKIPPED":
            if not rec.get("failure_reason"):
                add_issue("SKIPPED_REASON_MISSING", eid)
            if rec.get("error_type") == "ResourceLimit":
                total_skipped_resource_limit += 1
        elif estatus == "UNSUPPORTED":
            total_unsupported += 1
            if not rec.get("failure_reason"):
                add_issue("UNSUPPORTED_REASON_MISSING", eid)
        elif estatus == "FAIL":
            total_fail += 1
            add_issue("EXECUTION_FAIL_RECORD", eid)

        if scope in ("runtime_init", "dataset_load") and estatus == "PASS":
            total_overhead_pass += 1

        # Track skipped math records against eligibility evidence
        if exp is not None and exp["category"] == "math":
            math_record_ids.add(eid)
            if estatus == "SKIPPED" and elig and "entries" in elig:
                ck = f"{exp['shape_id']}|{rec['distribution']}|{rec['workload']}|{exp['runner_key']}"
                ev = elig["entries"].get(ck)
                if ev is None:
                    eligibility_mismatches += 1
                    add_issue("MISSING_ELIGIBILITY_ENTRY_SKIPPED", f"{eid}: missing {ck}")
                elif ev.get("eligible") is True:
                    eligibility_mismatches += 1
                    add_issue("ELIGIBILITY_SKIP_CONFLICT", f"{eid}: marked SKIPPED but eligibility says eligible=True")

        if scope not in common.MATH_SCOPES or estatus != "PASS":
            continue

        total_math_pass += 1
        if scope == "validated_api_call":
            total_math_api_pass += 1
        elif scope == "end_to_end":
            total_math_e2e_pass += 1

        raw_ts = rec["raw_timing_ns"]
        total_math_batch_samples += len(raw_ts)
        checkpoint_samples_expected += len(raw_ts)
        if any(not _is_strict_int(v) or v < 0 for v in raw_ts):
            add_issue("RAW_TIMING_NOT_NONNEG_INT", f"{eid}: raw_timing_ns must be non-negative integers")

        if not common.is_eligible_for_ranking(rec):
            eligibility_mismatches += 1
            add_issue("ELIGIBILITY_GATE_FAILED", eid)

        acc = rec["accuracy_metrics"]
        vscope = acc["verification_scope"]
        verification_scopes[vscope] = verification_scopes.get(vscope, 0) + 1

        # Provenance & full checkpoint reconciliation
        pv = provenance.get(eid)
        if pv is None:
            provenance_mismatches += 1
            add_issue("MISSING_PROVENANCE_ENTRY", eid)
            continue

        rk = pv.get("runner_key")
        sid = pv.get("shape_id")
        if exp is not None:
            if rk != exp["runner_key"]:
                provenance_mismatches += 1
                add_issue("PROVENANCE_RUNNER_MISMATCH", f"{eid}: {rk} != {exp['runner_key']}")
            if sid != exp["shape_id"]:
                provenance_mismatches += 1
                add_issue("PROVENANCE_SHAPE_MISMATCH", f"{eid}: {sid} != {exp['shape_id']}")

        # Runner hash check against config
        if cfg and rk and rk in cfg.get("runners", {}):
            rm = cfg["runners"][rk]
            if pv.get("runner_source_sha256") != rm.get("source_sha256"):
                add_issue("RUNNER_SOURCE_SHA_MISMATCH", f"{eid}: provenance != config")
            if pv.get("runner_binary_sha256") != rm.get("binary_sha256"):
                add_issue("RUNNER_BINARY_SHA_MISMATCH", f"{eid}: provenance != config")

        # Eligibility evidence match
        if elig and "entries" in elig:
            ck = f"{sid}|{rec['distribution']}|{rec['workload']}|{rk}"
            ev = elig["entries"].get(ck)
            if ev is None:
                eligibility_mismatches += 1
                add_issue("MISSING_ELIGIBILITY_ENTRY", f"{eid}: missing {ck}")
            else:
                if ev.get("eligible") is not True:
                    eligibility_mismatches += 1
                    add_issue("ELIGIBILITY_FLAG_CONFLICT", f"{eid}: {ck} eligible={ev.get('eligible')}")
                if ev.get("dataset_sha256") != rec["dataset_sha256"]:
                    eligibility_mismatches += 1
                    add_issue("ELIGIBILITY_DATASET_SHA_MISMATCH", eid)
                if ev.get("expected_checksum_u64") != rec["result_checksum"]:
                    eligibility_mismatches += 1
                    add_issue("ELIGIBILITY_CHECKSUM_MISMATCH", eid)
                if ev.get("accuracy_metrics") != rec["accuracy_metrics"]:
                    eligibility_mismatches += 1
                    add_issue("ELIGIBILITY_ACCURACY_MISMATCH", eid)

        # Round structure & duplicate round check
        sample_order = pv.get("sample_order", [])
        if not sample_order:
            provenance_mismatches += 1
            add_issue("EMPTY_SAMPLE_ORDER", eid)
            continue

        seen_rounds: set[int] = set()
        sum_samples = 0
        counts_tuple_list: list[int] = []
        for sinfo in sample_order:
            rnd = sinfo.get("round")
            sc = sinfo.get("sample_count")
            if not _is_strict_int(rnd) or rnd < 0:
                provenance_mismatches += 1
                add_issue("INVALID_ROUND_INDEX", f"{eid}: round={rnd!r}")
                continue
            if rnd in seen_rounds:
                provenance_mismatches += 1
                add_issue("DUPLICATE_ROUND", f"{eid}: duplicate round {rnd}")
                continue
            seen_rounds.add(rnd)
            if not _is_strict_int(sc) or sc <= 0:
                provenance_mismatches += 1
                add_issue("INVALID_SAMPLE_COUNT", f"{eid} r{rnd}: sample_count={sc!r}")
                continue
            sum_samples += sc
            counts_tuple_list.append(sc)

        if sum_samples != rec["repetitions"]:
            provenance_mismatches += 1
            add_issue("PROVENANCE_SAMPLE_COUNT_MISMATCH", f"{eid}: provenance={sum_samples} != record={rec['repetitions']}")

        if exp is not None and exp.get("expected_rounds") is not None:
            exp_rnd_set = set(range(exp["expected_rounds"]))
            if seen_rounds != exp_rnd_set:
                add_issue("ROUND_SET_MISMATCH", f"{eid}: actual={sorted(seen_rounds)} != expected={sorted(exp_rnd_set)}")

        counts_tuple = tuple(counts_tuple_list)
        if counts_tuple and len(set(counts_tuple)) == 1:
            rkey_s = f"{len(counts_tuple)}x{counts_tuple[0]}"
        else:
            rkey_s = f"unequal:{counts_tuple}"
        round_structure_hist[rkey_s] = round_structure_hist.get(rkey_s, 0) + 1

        # Reconstruct full sequence from provenance per_iter_ns & verify against raw_timing_ns
        per_iter_pv = pv.get("per_iter_ns", [])
        batch = rec["batch_iterations_per_sample"]
        if len(per_iter_pv) != len(raw_ts):
            provenance_mismatches += 1
            add_issue("PROVENANCE_PER_ITER_LEN_MISMATCH", f"{eid}: len(per_iter_ns)={len(per_iter_pv)} != len(raw_timing_ns)={len(raw_ts)}")
        else:
            for i, (b_ns, i_ns) in enumerate(zip(raw_ts, per_iter_pv)):
                if not _is_finite_num(i_ns):
                    provenance_mismatches += 1
                    add_issue("PROVENANCE_PER_ITER_NONFINITE", f"{eid}[{i}]: {i_ns!r}")
                    break
                calc = float(b_ns) / batch
                if not _float_matches_rounded(i_ns, calc):
                    provenance_mismatches += 1
                    add_issue("PROVENANCE_PER_ITER_VALUE_MISMATCH", f"{eid}[{i}]: pv={i_ns} != calc={calc}")
                    break

        # FULL per-item checkpoint reconstruction and exact integer-ns comparison!
        if require_checkpoints or ckpt_cache:
            reconstructed_batch_ns: list[int] = []
            reconstructed_per_iter: list[float] = []
            ckpt_ok_for_record = True
            for sinfo in sample_order:
                rnd = sinfo.get("round")
                sc = sinfo.get("sample_count")
                if not _is_strict_int(rnd) or not _is_strict_int(sc):
                    ckpt_ok_for_record = False
                    continue
                cname = f"{sid}__{rec['distribution']}__{rec['workload']}__r{rnd}.json"
                referenced_checkpoints.add(cname)
                cp = ckpt_cache.get(cname)
                if cp is None:
                    add_issue("MISSING_CHECKPOINT", f"{eid}: missing {cname}")
                    ckpt_ok_for_record = False
                    continue
                # Verify checkpoint header metadata
                for hk, hv in (
                    ("shape_id", sid),
                    ("distribution", rec["distribution"]),
                    ("workload", rec["workload"]),
                    ("round", rnd),
                ):
                    if cp.get(hk) != hv:
                        add_issue("CHECKPOINT_HEADER_MISMATCH", f"{cname}: {hk}={cp.get(hk)!r} != expected {hv!r}")
                        ckpt_ok_for_record = False
                runs_list = cp.get("runs", [])
                matches = [r for r in runs_list if r.get("runner_key") == rk]
                if len(matches) != 1:
                    add_issue("CHECKPOINT_RUN_COUNT_ERROR", f"{eid}: {cname} matches={len(matches)}")
                    ckpt_ok_for_record = False
                    continue
                run_e = matches[0]
                if run_e.get("round") != rnd:
                    add_issue("CHECKPOINT_ROUND_MISMATCH", f"{eid}: {cname} run.round={run_e.get('round')} != {rnd}")
                    ckpt_ok_for_record = False
                if run_e.get("order_in_round") != sinfo.get("order_in_round"):
                    add_issue("CHECKPOINT_ORDER_MISMATCH", f"{eid}: {cname}")
                    ckpt_ok_for_record = False
                if run_e.get("timestamp_utc") != sinfo.get("timestamp_utc"):
                    add_issue("CHECKPOINT_TIMESTAMP_MISMATCH", f"{eid}: {cname}")
                    ckpt_ok_for_record = False
                if run_e.get("status") != rec["execution_status"]:
                    add_issue("CHECKPOINT_STATUS_MISMATCH", f"{eid}: {cname} status={run_e.get('status')} != {rec['execution_status']}")
                    ckpt_ok_for_record = False
                if run_e.get("warmup_iterations") != rec["warmup_iterations"]:
                    add_issue("CHECKPOINT_WARMUP_MISMATCH", f"{eid}: {cname}")
                    ckpt_ok_for_record = False
                if run_e.get("batch_iterations_per_sample") != batch:
                    add_issue("CHECKPOINT_BATCH_ITERS_MISMATCH", f"{eid}: {cname} ckpt={run_e.get('batch_iterations_per_sample')} != rec={batch}")
                    ckpt_ok_for_record = False
                if run_e.get("checksum_u64") != rec["result_checksum"]:
                    add_issue("CHECKPOINT_CHECKSUM_MISMATCH", f"{eid}: {cname}")
                    ckpt_ok_for_record = False

                cb = run_e.get("batch_elapsed_ns")
                ci = run_e.get("time_per_iteration_ns")
                if not isinstance(cb, list) or len(cb) != sc:
                    add_issue("CHECKPOINT_BATCH_LEN_MISMATCH", f"{eid}: {cname} len(cb)={len(cb) if isinstance(cb, list) else None} != sample_count={sc}")
                    ckpt_ok_for_record = False
                    continue
                if not isinstance(ci, list) or len(ci) != sc:
                    add_issue("CHECKPOINT_PER_ITER_LEN_MISMATCH", f"{eid}: {cname} len(ci)={len(ci) if isinstance(ci, list) else None} != sample_count={sc}")
                    ckpt_ok_for_record = False
                    continue
                for b_idx, (bv, iv) in enumerate(zip(cb, ci)):
                    if not _is_strict_int(bv) or bv < 0:
                        add_issue("CHECKPOINT_BATCH_VALUE_INVALID", f"{eid}: {cname}[{b_idx}]={bv!r}")
                        ckpt_ok_for_record = False
                    else:
                        reconstructed_batch_ns.append(bv)
                        calc_i = float(bv) / batch
                        if not _float_matches_rounded(iv, calc_i):
                            add_issue("CHECKPOINT_PER_ITER_CONVERSION_MISMATCH", f"{eid}: {cname}[{b_idx}] iv={iv} != {calc_i}")
                            ckpt_ok_for_record = False
                        reconstructed_per_iter.append(float(iv))

            if ckpt_ok_for_record:
                if reconstructed_batch_ns != raw_ts:
                    # Find first differing index for actionable diagnostics
                    diff_idx = next(
                        (i for i, (a, b) in enumerate(zip(reconstructed_batch_ns, raw_ts)) if a != b),
                        min(len(reconstructed_batch_ns), len(raw_ts)),
                    )
                    add_issue(
                        "CHECKPOINT_RAW_TIMING_MISMATCH",
                        f"{eid}: reconstructed len={len(reconstructed_batch_ns)} vs raw len={len(raw_ts)}, "
                        f"first diff idx={diff_idx}",
                    )
                elif len(reconstructed_per_iter) == len(per_iter_pv):
                    for idx, (ci_v, pv_v) in enumerate(zip(reconstructed_per_iter, per_iter_pv)):
                        if not _float_matches_rounded(ci_v, pv_v):
                            add_issue(
                                "CHECKPOINT_PROVENANCE_PER_ITER_MISMATCH",
                                f"{eid}[{idx}]: ckpt={ci_v} != prov={pv_v}",
                            )
                            break
                    else:
                        checkpoint_samples_verified += len(reconstructed_batch_ns)

    # 5. Check missing expected records from matrix
    if expected_matrix:
        missing_ids = sorted(set(expected_matrix) - seen_ids)
        for mid in missing_ids:
            add_issue("MISSING_EXPECTED_RECORD", f"Expected record missing from formal_records.json: {mid}")

    # 6. Check orphan provenance entries
    if provenance:
        orphan_prov = sorted(set(provenance) - math_record_ids)
        for op in orphan_prov:
            provenance_mismatches += 1
            add_issue("ORPHAN_PROVENANCE_ENTRY", f"Provenance entry has no matching math record: {op}")

    # 7. Check unexpected extra checkpoint files
    if ckpt_cache:
        extra_ckpts = sorted(set(ckpt_cache) - referenced_checkpoints)
        for ec in extra_ckpts:
            add_issue("UNEXPECTED_CHECKPOINT_FILE", f"Checkpoint file not referenced by any record: {ec}")

    # 8. Check dataset_id -> SHA-256 conflicts across ALL records
    conflicting_dataset_ids = {k: sorted(v) for k, v in dataset_sha_by_id.items() if len(v) > 1}
    for ds_id, shas in conflicting_dataset_ids.items():
        add_issue("DATASET_ID_CONFLICTING_SHA256", f"{ds_id} maps to multiple SHA-256 values: {shas}")

    # 9. Verify datasets on disk (NO silent skip when dir or files missing!)
    datasets_dir = datasets_dir_override if datasets_dir_override is not None else (input_dir / "datasets")
    ds_verified_map: dict[str, bool] = {}
    ds_missing: list[str] = []
    if not verify_datasets_on_disk:
        add_not_verified("DATASETS_DISK_HASH_NOT_VERIFIED", "Disk dataset SHA-256 verification explicitly disabled")
        ds_disk_status = "NOT_VERIFIED"
    elif not dataset_sha_by_id:
        ds_disk_status = "NO_DATASETS_REFERENCED"
    elif not datasets_dir.exists() or not datasets_dir.is_dir():
        add_issue("MISSING_DATASETS_DIR", "datasets/ directory missing while verify_datasets_on_disk=True")
        ds_disk_status = "MISSING_DIR"
    else:
        for ds_id, shas in sorted(dataset_sha_by_id.items()):
            ds_file = datasets_dir / f"{ds_id}.bmb"
            if not ds_file.exists():
                ds_missing.append(ds_id)
                add_issue("MISSING_DATASET_FILE", f"Missing dataset file: datasets/{ds_id}.bmb")
                continue
            if len(shas) != 1:
                continue  # already reported as conflicting
            exp_sha = next(iter(shas))
            actual_sha = _sha256_file_ro(ds_file)
            ok = actual_sha == exp_sha
            ds_verified_map[ds_id] = ok
            if not ok:
                add_issue("DATASET_SHA_MISMATCH_ON_DISK", f"{ds_id}: actual={actual_sha} != expected={exp_sha}")
        if ds_missing or any(not v for v in ds_verified_map.values()):
            ds_disk_status = "FAIL"
        else:
            ds_disk_status = "PASS"

    # 10. Memory measurement completeness check
    mem_audit: dict[str, Any] = {
        "present": mem_data is not None,
        "entry_count": 0,
        "ok_count": 0,
        "skipped_count": 0,
        "error_count": 0,
        "unavailable_compute_delta_count": 0,
    }
    if mem_data is not None:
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

    # Final status: FAIL > INCOMPLETE > PASS
    if issues:
        audit_status = "FAIL"
    elif not_verified:
        audit_status = "INCOMPLETE"
    else:
        audit_status = "PASS"

    return {
        "audit_status": audit_status,
        "input_dir_name": input_dir.name,
        "config_hash_audit": config_hash_audit,
        "counts": {
            "expected_matrix_records": len(expected_matrix),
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
            "checkpoint_samples_expected": checkpoint_samples_expected,
            "checkpoint_samples_verified": checkpoint_samples_verified,
            "overhead_pass_records": total_overhead_pass,
            "skipped_resource_limit_records": total_skipped_resource_limit,
            "actual_timeout_records": total_actual_timeout,
            "unsupported_records": total_unsupported,
            "fail_records": total_fail,
            "eligibility_mismatches": eligibility_mismatches,
            "provenance_mismatches": provenance_mismatches,
            "checkpoint_files_found": len(ckpt_cache),
            "checkpoint_files_referenced": len(referenced_checkpoints),
            "conflicting_dataset_ids": len(conflicting_dataset_ids),
        },
        "status_breakdown": status_counts,
        "scope_breakdown": scope_counts,
        "verification_scope_breakdown": verification_scopes,
        "round_structure_histogram": round_structure_hist,
        "datasets_on_disk_verified": {
            "status": ds_disk_status,
            "checked_count": len(ds_verified_map),
            "missing": ds_missing,
            "all_matched": all(ds_verified_map.values()) if (ds_disk_status == "PASS" and ds_verified_map) else None,
            "mismatches": [k for k, v in ds_verified_map.items() if not v],
            "conflicting_ids": conflicting_dataset_ids,
        },
        "memory_audit": mem_audit,
        "skip_vs_timeout_note": (
            f"{total_skipped_resource_limit} records are SKIPPED (predictive ResourceLimit from "
            f"feasibility probes) and {total_actual_timeout} records are actual runtime TIMEOUT."
        ),
        "not_verified_count": len(not_verified),
        "not_verified": not_verified,
        "issue_count": len(issues),
        "issues": issues,
        "warning_count": len(warnings),
        "warnings": warnings,
    }
