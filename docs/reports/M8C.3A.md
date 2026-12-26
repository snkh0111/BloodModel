# BloodModel M8C.3A Stage Report — Timing Infrastructure & Pilot Study

## 1. Stage Name and Goal

- **Stage**: M8C.3A — Timing Infrastructure & Pilot Study
- **Status**: `REVIEW_PENDING` — M8C.3B is **not** authorized.
- **Reviewed Baseline**: `d53798ec8c352e5ebf7c60a879e6902aff7b2f0f` (M8C.2R passed).
- **Scope Integrity**: Zero edits to `packages/mcdm/`, `workspace.blood`, `examples/`, `bench/mcdm_bench/`, `validation/`, tags, or releases. **No formal language rankings or promotional performance claims** are published here. All `PILOT` raw samples stay in gitignored local `benchmarks/cross-language/results/raw/pilot_m8c3a.json`.

## 2. Two M8C.2R Audit Fixes

1. **`verify_large._check_properties()` completeness:**
   - Reproduced audit counterexample (`d_plus=[NaN, 0.0]`, reversed `ranks=[1, 2]`): returned `(True, [])` before fix.
   - Fixed to validate required fields, array lengths, finite non-negative distances, `[0, 1]` scores, exact `d_minus / (d_plus + d_minus)` consistency, weight sum `<= 1e-12`, constant-column `entropy==1.0 / weight==0.0`, exact descending order, and non-chaining `1e-12` competition tie grouping. Re-tested: returns `(False, ['distance non-finite or negative at row 0', 'rank mismatch at sorted pos 0 (row 1): got 2, expected 1'])`.
   - When no numerical reference comparison ran, `tolerance_violation_count` and `max_tolerance_ratio` are left `null` (never forged `0.0`), tagged with `evidence_level: "PROPERTY_CHECKED"` vs. `"CONDITIONAL_VERIFIED"`.
2. **Schema `v2.2.0` & `PILOT` isolation (`protocol/results-schema.json`, `harness/common.py`, `protocol/timing-contract.md`):**
   - Protocol-only bump `2.1.0 → 2.2.0` (BloodModel remains `v0.1.0`).
   - Unified `measurement_scope` enum: `compile`, `process_startup`, `runtime_init`, `dataset_load`, `validation`, `pure_compute_kernel`, `validated_api_call`, `end_to_end`, `serialization`.
   - Added `run_phase` (`PILOT`, `FORMAL`, `VALIDATION`, `SYNTHETIC`); `is_eligible_for_ranking()` rejects every non-`FORMAL` record.

## 3. Timing Harnesses, Boundaries & DCE Controls

All four languages **reuse the exact same computation functions** as M8C.2 verification (zero duplicated math):
- **Blood (`impl/blood/runner.blood --mode bench`):** calls `mcdm.{normalize,entropy_weights,topsis,entropy_topsis}`; `std.perf.now_ns()`; per-iteration `.black_box()` sink; post-loop FNV-1a outside timing.
- **Pure Python (`timing/bench_python.py`):** imports `impl/python/runner.py`; `time.perf_counter_ns()`; per-iteration `f64` bit-XOR sink; post-loop FNV-1a.
- **NumPy (`timing/bench_numpy.py`):** imports `impl/numpy/runner.py`; `time.perf_counter_ns()`; per-iteration `uint64` view sink; post-loop FNV-1a.
- **Rust (`impl/rust/src/main.rs --mode bench`):** `std::time::Instant`; per-iteration `std::hint::black_box` on inputs and outputs; post-loop FNV-1a.

Workload scopes: `normalize`, `entropy_weights`, and `topsis` run under `validated_api_call` (with prerequisite `normalize` performed **once before** warmup/timing for `entropy_weights` and `topsis`); `entropy_topsis` runs under `end_to_end`. Blood `v0.1.0` exposes no unvalidated internal kernel, so `pure_compute_kernel` is marked `UNSUPPORTED` rather than altering the core library.

## 4. Verification of Pilot Infrastructure (Non-Ranking Diagnostics)

- **72/72 `PILOT` combos completed** (`XS`, `S`, `M` × `4` workloads × `6` tracks, `7` samples/combo, `3` warmup, `target_ms = 120`, single-thread env vars set per subprocess):
  - **72/72** timing-mode FNV-1a checksums matched ordinary verification-mode outputs bit-for-bit.
  - Timer overhead ratio (`empty_loop_ns_per_iter / median_ns`): max `0.0040` (`0.4%`, `XS normalize`), `<= 0.0002` across `S` and `M`.
- **DCE `2×` batch linearity check (`S 100×10`, `entropy_topsis`):**
  - `bloodmodel/b`: `2.10` (`PASS`)
  - `python_pure/a`: `1.99` (`PASS`)
  - `python_pure/b`: `2.00` (`PASS`)
  - `python_numpy/a`: `1.98` (`PASS`)
  - `rust/a`: `1.80` (`PASS`)
  - `rust/b`: `2.00` (`PASS`)
- **Noise finding guiding M8C.3B:** `XS` and `S` showed low CV (`0.003–0.058`). At `M (1,000×20)`, `python_numpy/a` exhibited higher spread (`CV 0.112–0.436`), and occasional OS scheduling spikes appeared in compiled runners (e.g., `rust/b entropy_topsis`: median `278,409 ns`, MAD `570 ns`, single spike `403,912 ns` raising CV to `0.156`). M8C.3B should use `>= 30` samples on small/mid scales, interleaved/randomized run order, optional core affinity, and report median + IQR + MAD + bootstrap 95% CI.
- **Separate Peak RSS probe (`timing/mem_probe.py`, `M 1,000×20` `entropy_topsis`, `GetProcessMemoryInfo.PeakWorkingSetSize`):** measures full process peak working set (including runtime + input matrix), kept strictly separate from timing loops.

## 5. Unit Tests & CI

- `benchmarks/cross-language/tests/test_infrastructure.py`: **28/28 passed** (`6.258 s`), adding regression coverage for the `_check_properties` audit counterexample, constant-column rules, non-chaining tie grouping, `PILOT` isolation, legacy `measurement_scope` rejection, and `bench_python.py` batch arithmetic smoke check.
- `.github/workflows/ci.yml`: added `pilot_runner.py --smoke` on both `linux` and `windows` (functional smoke only; CI timings are never used for rankings).

## 6. M8B External Status (Read-Only, `2026-12-26`)

Unchanged: `ExtraBinoss#59` (`OPEN`), `neiii#71` (`OPEN`, CI `action_required`), `Ucok23#31` (`OPEN`, CI `action_required`), `monikalnbo/awesome-blood` (`d4774f6`, `ALREADY_LISTED`).

## 7. Files Added and Modified

- **Added:** `benchmarks/cross-language/timing/{bench_python.py, bench_numpy.py, mem_probe.py, pilot_runner.py}`, `docs/reports/M8C.3A.md`
- **Modified:** `benchmarks/cross-language/impl/blood/runner.blood`, `benchmarks/cross-language/impl/rust/src/main.rs`, `benchmarks/cross-language/verification/{verify_large.py, verify_parity.py}`, `benchmarks/cross-language/protocol/{results-schema.json, timing-contract.md}`, `benchmarks/cross-language/harness/common.py`, `benchmarks/cross-language/datasets/fixtures/synthetic_result.fixture.json`, `benchmarks/cross-language/tests/test_infrastructure.py`, `benchmarks/cross-language/README.md`, `.github/workflows/ci.yml`, `ROADMAP.md`, `HANDOFF.md`

## 8. Next Proposed Stage (Not Authorized)

M8C.3B — Formal Performance & Memory Measurements on the approved Windows local host using frozen timeouts (`30 s` / `60 s` / `120 s`), interleaved randomized rounds, `30`/`20`/`10` samples across scales, separate Peak RSS measurements, and explicit disclosure of `overflow-checks`, NumPy temporary allocations, and skipped `python_pure` `10M` runs.
