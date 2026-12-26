# BloodModel M8C.2R Stage Report — Numerical Parity Gate Integration

## 1. Stage Name and Goal

- **Stage**: M8C.2R — Numerical Parity Gate Integration
- **Status**: `REVIEW_PENDING` — M8C.3 is **not** authorized.
- **Reviewed Baseline**: `60e8ba2920f05dfb2bb779528c19ec060e7dc42a` (M8C.2).
- **Scope Integrity**: Zero edits to `packages/mcdm/`, `workspace.blood`, `examples/`, `bench/mcdm_bench/`, `validation/{case.csv,reference.py,expected.json}`, tags, or releases. **No formal performance timings or language speed rankings** are reported.

## 2. Reproduction & Root-Cause Fixes of Both Audit Findings

### 2.1 `entropy_weights` Constant-Column Admission Conflict

- **Reproduced before fix:** All six runner tracks returned `passed=True` with `constant_column_match=None`, which `common.is_eligible_for_ranking()` rejected.
- **Fix:** `compare_outputs("entropy_weights", ...)` now validates against the real independent reference `constant_mask` (never hardcoded `True`). Every constant column must satisfy exact `entropy[j] == 1.0` **and** `weights[j] == 0.0`. Missing `ref_constant_mask` returns `None` and fails admission. Negative tests corrupting `entropy[2] = 0.999999` or `weights[2] = 1e-6` on `xs_10x5_partial_constant_cols.bmb` are both rejected (`constant_column_match=False`).

### 2.2 `entropy_topsis` Double-Counting of `weights`

- **Reproduced before fix:** On `xs_10x5_uniform.bmb` (`10×5`), `compare_outputs("entropy_topsis", ...)` reported `actual_count=95` vs. theoretical `10×5 + 2×5 + 3×10 = 90` (`diff=5`, exactly `cols`).
- **Fix:** Each mathematical array is compared strictly once and `expected_float_count(workload, rows, cols)` is asserted on every comparison. Single-element weight corruption regression confirms `tolerance_violation_count == 1` (`per_array["weights"]["tolerance_violation_count"] == 1`, total `count == 90`). Erratum appended to `docs/reports/M8C.2.md` preserving historical text.

## 3. 24-Combo Real Runner Integration Matrix (`uniform` + `partial_constant_cols` = 48 Runs)

Separated `common.is_numerically_eligible(record)` from `common.is_eligible_for_ranking(record)` so untimed `validation`-scope records never pose as ranked timing records (`numerically_eligible=True`, `untimed_ranking_eligible=False`). Verified via `python3 -u benchmarks/cross-language/verification/verify_parity.py --integration-24`:

| Implementation / Track | Normalize (`50/50`) | Entropy (`10/10`) | TOPSIS (`35/35`) | Entropy-TOPSIS (`90/90`) | Schema Valid | Num. Eligible | Untimed Rank Eligible |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `bloodmodel / b` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |
| `python_pure / a` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |
| `python_pure / b` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |
| `python_numpy / a` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |
| `rust / a` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |
| `rust / b` | PASS (`const=True`) | PASS (`const=True`) | PASS (`rank=True`) | PASS (`const=True, rank=True`) | YES | **YES** | NO |

Result: **`48/48` numerically eligible**, `0` schema errors, `0` false ranking admissions.

## 4. Negative / Counterexample Tests

`benchmarks/cross-language/tests/test_infrastructure.py`: **25/25 passed** (`5.770 s`), adding:
- `test_m8c2r_entropy_weights_constant_col_contract_and_negative_cases`: real `partial_constant_cols` pass, missing mask reject, corrupted constant entropy reject, corrupted constant weight reject.
- `test_m8c2r_no_weights_double_count_and_single_corruption_suite`: exact count assertion, single weight corruption counted strictly once (`1`), plus single corruptions of `entropy`, `d_plus`, `d_minus`, `scores`, `NaN`, `ranks`, `constant_mask`, length mismatch, and missing field.
- `test_m8c2r_integration_24_real_runners`: full 6×4 real runner pipeline check when binaries are built.

## 5. Independence of Reference & Evidence Taxonomy

All verification records distinguish:
- `independent_decimal_reference`: 80-digit Python `Decimal` over exact `Decimal.from_float(x)` binary64 inputs (Layers 1–2 and full selected columns on `XL`/`ISO3`/`W3`).
- `conditional_topsis_verification`: full-row 80-digit `Decimal` distance check using verified global weights (`XL`/`ISO3`/`W3` row spot checks).
- `cross_implementation_agreement`: pairwise comparison against `bloodmodel_b` (clearly **not** labeled as independent mathematical ground truth).

## 6. Streaming `10M`-Element Verification (`XL`, `XXL`, `ISO3`, `W3`)

Automated entry point: `benchmarks/cross-language/verification/verify_large.py` (loads one `BMOUT001` at a time, frees before next). Compact manifest saved to `benchmarks/cross-language/verification/eligibility_manifest_10m.json` (`16` records, `has_formal_timing=false`):

| Shape `(rows × cols)` | Exact Float Count | `bloodmodel_b` Reference Method | `python_numpy_a` | `rust_a` | `rust_b` |
| --- | ---: | --- | --- | --- | --- |
| `XL (100,000 × 100)` | `10,300,200` | `indep_decimal(cols) + cond_topsis(rows)`: `viol=0, ratio=0` | `9.992e-16` / `83 ULP` (`rank_eq=True`) | `1.226e-13` / `10,010 ULP` (`ratio=8.717e-03`) | `0.000e+00` / **`0 ULP`** |
| `XXL (1,000,000 × 10)` | `13,000,020` | `full_array_properties`: `viol=0` | `2.331e-15` / `81 ULP` (`rank_eq=True`) | `1.178e-12` / `42,094 ULP` (`ratio=5.320e-02`) | `0.000e+00` / **`0 ULP`** |
| `ISO3 (10,000 × 1,000)` | `10,032,000` | `indep_decimal(cols) + cond_topsis(rows)`: `viol=0, ratio=2.121e-06` | `4.441e-16` / `131 ULP` (`rank_eq=True`) | `1.188e-14` / `3,705 ULP` (`ratio=5.076e-04`) | `1.110e-16` / **`2 ULP`** |
| `W3 (1,000 × 10,000)` | `10,023,000` | `indep_decimal(cols) + cond_topsis(rows)`: `viol=0, ratio=1.099e-06` | `3.331e-16` / `79 ULP` (`rank_eq=True`) | `3.886e-15` / `1,006 ULP` (`ratio=3.952e-05`) | `1.110e-16` / **`3 ULP`** |

*(All 16 records: `0` tolerance violations, `0` rank mismatches. Naive `rust_a` summation drift shrinks strictly monotonically as `rows` drops from `1M → 100k → 10k → 1k`.)*

## 7. Known Unverified Combinations

- `python_pure` (Track A & B) was intentionally **not** run on `10M`-element shapes (`XL`/`XXL`/`ISO3`/`W3`) due to runtime budget.
- Independent 80-digit `Decimal` column spot checks were not run on `XXL` (`1,000,000` rows); `XXL` used full-array property checks + cross-implementation agreement against `rust_b` (`0 ULP`) and `python_numpy_a` (`81 ULP`).
- Extended distributions (`normal`, `log_normal`, `near_uniform`, etc.) were verified on smaller scales (`XS`/`S`), not on `10M`-element shapes.

## 8. Implementation Fairness Audit

Updated `protocol/timing-contract.md` Section 6: M8C.2 parity runners perform disk I/O, prerequisite `normalize` inside `entropy_weights`/`topsis`, validation, and `BMOUT001` serialization—so M8C.3 **must** use dedicated in-memory timing harnesses separating `pure_compute_kernel`, `validated_api_call`, `end_to_end`, `startup`, `dataset_load`, and `serialization`.

## 9. Read-Only M8B External Status (`2026-12-26`)

No status changes: `ExtraBinoss#59` (`OPEN`), `neiii#71` (`OPEN`, CI `action_required`), `Ucok23#31` (`OPEN`, CI `action_required`), `monikalnbo/awesome-blood` (`d4774f6`, `ALREADY_LISTED`).

## 10. Files Added and Modified

- **Added:** `benchmarks/cross-language/verification/verify_large.py`, `benchmarks/cross-language/verification/eligibility_manifest_10m.json`, `docs/reports/M8C.2R.md`
- **Modified:** `benchmarks/cross-language/harness/common.py`, `benchmarks/cross-language/verification/{reference_decimal.py, verify_parity.py}`, `benchmarks/cross-language/tests/test_infrastructure.py`, `benchmarks/cross-language/protocol/timing-contract.md`, `benchmarks/cross-language/README.md`, `docs/reports/M8C.2.md` (erratum), `ROADMAP.md`, `HANDOFF.md`

## 11. Next Proposed Stage (Not Authorized)

M8C.3 — Build dedicated in-memory timing harnesses (separate from M8C.2 parity runners) and execute controlled single-threaded runtime & Peak RSS measurements on the approved Windows local host following the frozen timeout policy.
