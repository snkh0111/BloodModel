# BloodModel M8C.1R Stage Report — Benchmark Infrastructure Audit Fixes

## 1. Stage Name and Goal

- **Stage**: M8C.1R — Benchmark Infrastructure Audit Fixes
- **Status**: `REVIEW_PENDING` — M8C.2 is **not** authorized.
- **Reviewed Baseline**: `d95b17171021344430011e4145b20c82e254705b` (M8C.1 conditionally passed).
- **Scope Integrity**: Zero changes to `packages/mcdm/`, `examples/`, `bench/mcdm_bench/`, `validation/{case.csv,reference.py,expected.json}`, tags, or releases. No Rust/NumPy benchmark implementations or formal benchmark runs were performed.

## 2. Original Audit Findings Reproduced

1. **Silent `jsonschema` downgrade:** When `jsonschema` was blocked from importing, `common.validate_result_record` fell back to a partial key check and silently returned without error on a record modified with `raw_timing_ns = [-1]` and `accuracy_metrics = {}` (`BUG_REPRODUCED: bad record silently PASSED without jsonschema!`).
2. **Missing coverage schema fields:** `protocol/numerical-contract.md` required recording stratified spot-check indices and coverage counts, but `results-schema.json` `v1.0.0` did not define `checked_count`, `total_count`, `checked_indices`, `checked_rows`, `checked_columns`, `reference_precision`, or `reference_method`.

## 3. Fixes Implemented

- **Fail-closed Draft 2020-12 validation (`harness/common.py`, `requirements-validation.txt`):**
  - Removed the silent fallback path; missing `jsonschema` raises `MissingValidationDependencyError` and `validate_dataset.py` exits non-zero.
  - Added isolated validation dependency file `benchmarks/cross-language/requirements-validation.txt` (`jsonschema>=4.20,<5`); BloodModel core and `datasets/generate.py` remain zero-dependency.
  - Calls `Draft202012Validator.check_schema(schema)` on every validation run.
  - Enforces strict JSON parsing via `parse_constant` rejecting `NaN`, `Infinity`, and `-Infinity`, plus recursive in-memory non-finite float checks.
  - Enforces strict `bool`-as-`int`/`number` rejection.
- **Benchmark Result Schema `v2.0.0` (`protocol/results-schema.json`):**
  - Protocol-only breaking version bump (`1.0.0` → `2.0.0`); BloodModel remains `v0.1.0`.
  - Added `accuracy_metrics.reference_method`, `reference_precision`, and `coverage` (`target`, `checked_count`, `total_count`, unique `checked_indices`/`checked_rows`/`checked_columns`, optional `by_object`).
  - Split `execution_status` (`PASS`/`FAIL`/`SKIPPED`/`TIMEOUT`/`OUT_OF_MEMORY`/`UNSUPPORTED`/`SYNTHETIC`) from `validation_status` (`PASS`/`FAIL`/`NOT_APPLICABLE`/`SKIPPED`/`SYNTHETIC`).
  - Added `timeout_limit_ns`, `elapsed_ns`, `error_type`, `timing_unit`, `memory_unit`, `sample_semantics`, `checksum_scope`, and conditional `allOf` / `if-then-else` rules.
  - Added Python cross-field semantic validation covering `len(raw_timing_ns) == repetitions`, coverage bounds/uniqueness/counts, non-empty indices for `stratified_spot_check`, workload-specific `rank_exact_match`/`weight_sum_abs_error` applicability, non-algorithmic `measurement_scope` rules, and `is_eligible_for_ranking(record)`.
- **CLI enhancement (`harness/validate_dataset.py`):** Added `--result <path>` with clean non-zero `ERROR:` / `VALIDATION FAILED:` output.
- **Protocol decisions synced (`methodology.md`, `timing-contract.md`, `numerical-contract.md`):**
  - M8C.2 languages: Blood, Pure Python, NumPy, Rust (C++ deferred).
  - Platforms: Windows local host primary; Linux `snkh` subsequent reproduction; GitHub Actions smoke tests only.
  - Initial timeout policy: `XS`/`S`/`M` = `30 s`, `L`/`W1`/`W2` = `60 s`, `10M`-element = `120 s` (uniformly adjustable after pilot, frozen before formal runs).
  - DCE & checksum scope: per-iteration observable sink required; FNV-1a scoped strictly to `same_implementation_determinism_only` (never requiring cross-language binary float equality).
- **CI isolation (`.github/workflows/ci.yml`):** Both `linux` and `windows` jobs create `$RUNNER_TEMP/bm-venv`, install `requirements-validation.txt`, verify fixtures, and run all 20 unit tests.

## 4. Test & Rejection Evidence

- Retained all **11** M8C.1 tests and added **9** M8C.1R regression test methods (**20/20 passed** on Windows in `1.646 s`), covering: reproduced negative timing + empty accuracy, missing `jsonschema` fail-closed, missing required/bad types/`bool`-as-`int`, extra fields, non-finite JSON & floats, bad hashes & sample count mismatch, stratified coverage bounds/duplicates/counts, `TIMEOUT`/`SKIPPED`/`FAIL` states, synthetic misuse, and workload/`measurement_scope` applicability.
- CLI rejection check on `raw_timing_ns = [-1], accuracy_metrics = {}`: exited `1` with explicit schema failure message.
- Missing `jsonschema` check: raised `MissingValidationDependencyError` (no silent downgrade).
- Fixture & hygiene checks: verified in stage handoff; `v0.1.0` tag remains `45169009a8621cb0f5e6fd3a2489d9fc7e165047`.

## 5. Files Modified and Added

- Added: `benchmarks/cross-language/requirements-validation.txt`, `docs/reports/M8C.1R.md`
- Modified: `benchmarks/cross-language/README.md`, `benchmarks/cross-language/protocol/{results-schema.json, numerical-contract.md, timing-contract.md, methodology.md}`, `benchmarks/cross-language/harness/{common.py, validate_dataset.py}`, `benchmarks/cross-language/datasets/fixtures/synthetic_result.fixture.json`, `benchmarks/cross-language/tests/test_infrastructure.py`, `.github/workflows/ci.yml`, `ROADMAP.md`, `HANDOFF.md`

## 6. Known Limitations & Next Stage

- Schema `v2.0.0` is intentionally incompatible with `v1.0.0` (no real benchmark runs existed under `v1.0.0`).
- No cross-language implementations or formal benchmark numbers exist yet.
- **Next proposed stage (not authorized):** M8C.2 — Cross-Language Implementations & Numerical Parity (`Blood`, `Pure Python`, `NumPy`, `Rust`).
