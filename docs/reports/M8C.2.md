# BloodModel M8C.2 Stage Report — Cross-Language Implementations & Numerical Parity

## 1. Stage Name and Goal

- **Stage**: M8C.2 — Cross-Language Implementations & Numerical Parity
- **Status**: `REVIEW_PENDING` — M8C.3 is **not** authorized.
- **Reviewed Baseline**: `74630dd88ea706e0ac45fea7cf3a55b303d5307f` (M8C.1R passed).
- **Scope Integrity**: Zero edits to `packages/mcdm/`, `workspace.blood`, `examples/`, `bench/mcdm_bench/`, `validation/{case.csv,reference.py,expected.json}`, tags, or releases. **No C++ implementation**, **no formal performance benchmarks**, and **no language speed rankings** are reported in this stage.

## 2. Actual Toolchain & Implementation Versions (Windows Local)

- **Blood:** `blood 0.0.23 (#5451f8f8, store vintage #ce5d0f30)` + `Clang 20.1.8`
- **BloodModel (`mcdm` dependency):** pinned via `impl/blood/package.lock` to `refs/tags/v0.1.0` commit `45169009a8621cb0f5e6fd3a2489d9fc7e165047` (`blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681`)
- **Python / NumPy / `jsonschema`:** Python `3.13.5`, NumPy `2.4.4`, `jsonschema` `4.26.0`
- **Rust / Cargo:** `rustc 1.97.1 (8bab26f4f 2026-07-14)`, `cargo 1.97.1 (c980f4866 2026-06-30)` (pure `std`, zero external crates, zero `unsafe`, no fast-math, `Cargo.lock` committed)

## 3. Acceptance Matrix (All Four Workloads Verified)

| Implementation | Track | Normalize | Entropy | TOPSIS | Entropy-TOPSIS | Eligible | `max_abs` | `max_rel` | `max_ulp` | `max_ratio` | `viol` | `rank_diff` |
| --- | --- | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bloodmodel` | Track B | PASS | PASS | PASS | PASS | **YES** | `2.220e-16` | `5.733e-16` | `4` | `5.451e-06` | `0` | `0` |
| `python_pure` | Track A | PASS | PASS | PASS | PASS | **YES** | `8.882e-16` | `3.016e-14` | `150` | `9.090e-05` | `0` | `0` |
| `python_pure` | Track B | PASS | PASS | PASS | PASS | **YES** | `2.220e-16` | `5.733e-16` | `4` | `5.451e-06` | `0` | `0` |
| `python_numpy` | Track A | PASS | PASS | PASS | PASS | **YES** | `1.832e-15` | `9.148e-14` | `618` | `3.380e-04` | `0` | `0` |
| `rust` | Track A | PASS | PASS | PASS | PASS | **YES** | `3.519e-14` | `3.286e-13` | `1893` | `2.190e-03` | `0` | `0` |
| `rust` | Track B | PASS | PASS | PASS | PASS | **YES** | `2.220e-16` | `5.733e-16` | `4` | `5.451e-06` | `0` | `0` |

*(Summary across Layers 1–4 in `verify_parity.py`: 288 Layer 1 checks + 312 Layer 2 full 80-digit `Decimal` checks + 40 Layer 3 `M`/`W1` checks + 22 Layer 4 `L`/`W2` checks + 30/30 error-category checks. Tolerance formula: `|actual - ref| <= 1e-12 + 1e-10 * |ref|`.)*

## 4. `10M`-Element Scale Parity Check (`XXL` & `XL`)

Executed against `bloodmodel_b` on `entropy_topsis` (pure Python omitted at `10M` elements for runtime budget; disclosed explicitly):

| Dataset | Implementation | Passed | `max_abs` | `max_ulp` | `max_ratio` | Rank Exact Match |
| --- | --- | :---: | ---: | ---: | ---: | :---: |
| `XXL (1,000,000×10)` | `rust_b` | YES | `0.000e+00` | `0` | `0.000e+00` | YES |
| `XXL (1,000,000×10)` | `python_numpy_a` | YES | `2.331e-15` | `81` | `1.021e-04` | YES |
| `XXL (1,000,000×10)` | `rust_a` | YES | `1.178e-12` | `42094` | `5.320e-02` | YES |
| `XL (100,000×100)` | `rust_b` | YES | `0.000e+00` | `0` | `0.000e+00` | YES |
| `XL (100,000×100)` | `python_numpy_a` | YES | `9.992e-16` | `83` | `7.169e-05` | YES |
| `XL (100,000×100)` | `rust_a` | YES | `1.226e-13` | `10010` | `8.717e-03` | YES |

Observation: `rust_a`'s naive `+=` summation accumulates visible floating-point drift at `1M` rows (`max_ratio = 5.32%` of the tolerance budget), NumPy's pairwise summation stays around `~80 ULP`, and Track B (`rust_b` matching BloodModel's Neumaier + dual-path stabilization) achieves **0-ULP bit-for-bit equality** with `bloodmodel_b` on both `10M`-element matrices.

## 5. Semantic Ranking Gate Fixes (Schema `v2.1.0`)

Upgraded `protocol/results-schema.json` from `2.0.0` to `2.1.0` (benchmark protocol only; BloodModel remains `v0.1.0`) and tightened `common.is_eligible_for_ranking()` so it **never** trusts self-declared `PASS`:

- Added `tolerance_violation_count` and `max_tolerance_ratio` to `accuracy_metrics`.
- Rejected all audit-reproduced bypasses in regression tests:
  - `non_finite_count = 1` → `False`
  - `constant_column_match = False` → `False`
  - `weight_sum_abs_error = 1.0` → `False`
  - `max_abs_error = 1.0` / `tolerance_violation_count = 1` / `max_tolerance_ratio > 1.0` → `False`
  - `full_decimal` with `coverage.checked_count = 0` → `False`
  - `coverage.by_object` incomplete entry → `False`

## 6. Unified `BMDS0001` Read Proof & `BMOUT001` Output Protocol

- Every runner verified identical raw input reads via `input_bytes_read` and `input_values_fnv1a64` (e.g., `493` bytes / `aa8bdff5d1d110df` on `xs_10x5_uniform.bmb` across all four languages).
- All outputs use the 8-byte-aligned little-endian `BMOUT001` binary container with post-computation FNV-1a checksum (`protocol/output-spec.md`), never rounded text.
- On `xs_10x5_uniform.bmb`, Track B checksums differ legitimately between `bloodmodel_b` (`6192a95703d213da`) and `rust_b`/`python_pure_b` (`88c57435ad10ea68`) due to a `1-ULP` `libm`/`fma` difference—confirming M8C.1R's decision not to use cross-language binary checksums as a correctness gate.
- Boundary & error handling: `30/30` canonical error-category matches (`NoVariation`, `InvalidWeights`, `NonFinite`, `TooFewRows`) and `6/6` truncated binary rejections (`FormatError`/`ShapeMismatch`).

## 7. Design Notes by Implementation

- **Blood (`impl/blood/`):** Calls `mcdm.{normalize,entropy_weights,topsis,entropy_topsis}` directly via locked `v0.1.0` dependency (`package.lock`). Track B only (native stabilization).
- **Pure Python (`impl/python/`):** Pure stdlib (`array('d')`, `math`, `struct`); Track A (`math.fsum` + standard `-p * ln(p)`) and Track B (Neumaier, `pow2_scale`, `divergence_term`, dual-path entropy, distance rescaling, exact-sort non-chaining ranks).
- **NumPy (`impl/numpy/`):** Contiguous C-order `float64`, broadcasting, vectorized reductions; Track A only (vectorized `np.argsort` followed by minimal linear non-chaining tie-group scan). Track B scalar compensation loops intentionally omitted and rejected cleanly with `error_category: "Unsupported"`.
- **Rust (`impl/rust/`):** Stable Rust `release` profile (`opt-level = 3`, `codegen-units = 1`, `overflow-checks = false` disclosed explicitly), zero external crates, zero `unsafe`, no fast-math; both Track A and Track B.

## 8. Test Suite & Read-Only M8B Check

- `benchmarks/cross-language/tests/test_infrastructure.py`: **22/22 passed** (`2.765 s`, adding regression coverage for all semantic gate bypasses and `BMOUT001` round-trip/corruption detection).
- Read-only M8B check (`2026-12-26`): no status changes (`ExtraBinoss#59` open, `neiii#71` open / `action_required`, `Ucok23#31` open / `action_required`, `monikalnbo` at `d4774f6`).

## 9. Files Added and Modified

- **Added:** `benchmarks/cross-language/protocol/output-spec.md`, `benchmarks/cross-language/impl/blood/{package.blood, package.lock, runner.blood}`, `benchmarks/cross-language/impl/python/runner.py`, `benchmarks/cross-language/impl/numpy/runner.py`, `benchmarks/cross-language/impl/rust/{Cargo.toml, Cargo.lock, src/main.rs}`, `benchmarks/cross-language/verification/{reference_decimal.py, verify_parity.py}`, `docs/reports/M8C.2.md`
- **Modified:** `.gitignore`, `.github/workflows/ci.yml`, `ROADMAP.md`, `HANDOFF.md`, `benchmarks/cross-language/README.md`, `benchmarks/cross-language/protocol/results-schema.json`, `benchmarks/cross-language/harness/common.py`, `benchmarks/cross-language/datasets/fixtures/synthetic_result.fixture.json`, `benchmarks/cross-language/tests/test_infrastructure.py`

## 10. Risks & Next Proposed Stage

- `ISO3 (10,000×1,000)` and `W3 (1,000×10,000)` were not yet executed in M8C.2 and should be parity-checked at the start of M8C.3 before timing.
- Rust `release` defaults to `overflow-checks = false` whereas Blood `0.0.23` enables integer overflow checks; M8C.3 must disclose this explicitly (and optionally add an overflow-checked Rust Track B build).
- **Next proposed stage (not authorized):** M8C.3 — Controlled single-threaded performance and Peak RSS measurements on the approved Windows local host.

---

## Erratum (M8C.2R)

An independent review of M8C.2 identified two issues in `verification/verify_parity.py`, both fixed in M8C.2R (see `docs/reports/M8C.2R.md`):

1. **`entropy_weights` constant-column admission conflict:** `compare_outputs("entropy_weights", ...)` previously returned `constant_column_match = None`, which `common.is_eligible_for_ranking()` rejected. Fixed by verifying constant columns (`entropy[j] == 1.0` and `weights[j] == 0.0`) directly against the independent reference `constant_mask`.
2. **`entropy_topsis` double-counting of `weights`:** `weights` was previously compared in both the `entropy_weights` and `topsis` branches, inflating `count` by `cols` (e.g., `95` instead of `90` on `10×5`). Fixed so each mathematical array is compared strictly once and `expected_float_count(workload, rows, cols)` is asserted. Original error/ULP/rank conclusions were unaffected (`0` violations, `0` rank mismatches).
