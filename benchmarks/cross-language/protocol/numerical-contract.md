# Numerical Equivalence & Correctness Contract

This contract is pinned to **BloodModel `v0.1.0`** (`packages/mcdm/{matrix,entropy,topsis}.blood`). Existing validation fixtures (`validation/case.csv`, `validation/reference.py`, `validation/expected.json`) and error thresholds are immutable.

## 1. Two Evaluation Tracks

- **Track A — Mathematically Equivalent:** Each language uses idiomatic, efficient code following the exact mathematical definitions, input/output contracts, constant-column rules, and accuracy gates below. Vectorized NumPy belongs here.
- **Track B — Numerically Matched:** Implementations additionally match BloodModel's exact algorithmic stabilization choices: Neumaier compensated summation, `column_pow2_scale`, `divergence_term` Taylor/log1p branches, dual-path `d <= 0.5` entropy computation, underflow distance rescaling, and exact-sort-first non-chaining competition ranking.

Track A and Track B results must **always** be labeled separately. If a language/library cannot reproduce a specific detail (e.g., `fma` or IEEE-754 intermediate rounding in vectorized BLAS/NumPy), disclose the difference explicitly.

## 2. Exact BloodModel `v0.1.0` Algorithm Semantics

### A. Validation & Min-Max Normalization (`normalize`)
- Requirements: `rows >= 2`, `cols >= 1`, overflow-safe `values.len() == rows * cols`, `directions.len() == cols`, all entries finite.
- Column bounds: `lo = min_i x_{i,j}`, `hi = max_i x_{i,j}`.
- Constant column: `hi == lo` ⇒ `constant[j] = true`, all normalized entries in column `j` are `0.0`.
- Range overflow: `span = hi - lo` non-finite ⇒ error `RangeOverflow { col: j }`.
- Orientation: `Benefit => (x - lo) / span`, `Cost => (hi - x) / span`.
- All columns constant ⇒ error `NoVariation`.
- Error enum variants (`MatrixError`): `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`.

### B. Entropy Weighting (`entropy_weights`)
- Pre-check (`checked_bounds`): `rows >= 2`, `cols >= 1`, `constant.len() == cols`, overflow-safe shape, every normalized value finite and in `[0.0, 1.0]`, and `constant[j] == (lo[j] == hi[j])`.
- Constant columns keep `entropy[j] = 1.0`, `weights[j] = 0.0`.
- Power-of-two column scaling before summation: `2^800` if `hi[j] < 1e-200`, `2^400` if `hi[j] < 1e-100`, else `1.0`.
- Neumaier compensated sum (`CompSum { hi, lo }`) splitting `|hi| >= |x|`.
- Sum check: fail `NumericFailure` if `sum_val <= 0.0` or non-finite.
- KL divergence term (`t = n * s / sum`, `u = ((p_hi - sum_hi) + (p_lo - sum_lo)) / sum` using `fma(n, s, -p_hi)`):
  - `t == 0.0 => 1.0`
  - `|u| < 0.05 => u^2 * poly(u)` (10-term Horner series from `1/2` through `u/132`)
  - `0.5 <= t <= 1.5 => t * log1p(u) - u`
  - else `t * ln(t) - u`
- `d = (div_acc.hi + div_acc.lo) / (n * ln(n))`; fail `NumericFailure` if non-finite, `< 0.0`, or `> 1.0 + 1e-12`; clamp `d > 1.0` to `1.0`.
- Dual-path entropy:
  - `d <= 0.5 => entropy[j] = 1.0 - d`
  - `d > 0.5 =>` directly sum `-p * ln(p)` (using `-p * log1p(q)` with `q = ((s - sum_hi) - sum_lo) / sum_val` when `p > 0.5`), divide by `ln(n)`, clamp to `[0.0, 1.0]`.
- Weight normalization: if `peak <= 0.0` fail `InvalidWeights`; divide active `d` by `peak`, Neumaier-sum active scaled values, divide all entries by `total` (fail `InvalidWeights` if `total <= 0.0` or non-finite).

### C. Manual TOPSIS (`topsis`)
- Shares `checked_bounds` validation.
- `effective_weights`: `weights.len() == cols`; every weight finite and `>= 0.0` (including constant columns); `peak = max` over non-constant columns only; fail `InvalidWeights` if `peak == 0.0`; scale active weights by `peak`, Neumaier-sum, divide by `sum` (constant columns yield `0.0`).
- Ideal solutions on already-oriented `[0, 1]` matrix: observed `hi[j]` (positive ideal) and `lo[j]` (negative ideal).
- Weighted Euclidean distances `d_plus`, `d_minus` with Neumaier summation. When `0 < peak < 2^-450`, rescale terms by exact `2^600` before squaring and multiply `sqrt` by `2^-600`.
- `denom = d_plus + d_minus`; fail `NumericFailure` if `<= 0.0` or non-finite; `score = d_minus / denom`.
- **Ranking (`competition_ranks`):**
  1. Sort row indices by exact descending `scores[i]` (never put tolerance in the comparator; preserve deterministic behavior for exact ties).
  2. One linear non-chaining leader pass: update `leader = k` iff `scores[order[leader]] - scores[order[k]] > 1e-12`; assign `ranks[order[k]] = leader + 1` (1-based competition ranks, e.g. `1, 1, 3`).
  3. Output vectors stay in the **original input row order**.

### D. Entropy-TOPSIS (`entropy_topsis`)
- Composes `normalize` → one shared `checked_bounds` pass → `entropy_checked` → `topsis_checked`.

## 3. Correctness Gate & Metrics

Every implementation **must** pass correctness verification **separately from timing** before entering any formal performance table.

| Metric | Formula / Requirement | Gate |
|---|---|---|
| Primary tolerance | `|a - b| <= 1e-12 + 1e-10 * |b|` | Must pass (identical to `validation/compare.py`) |
| Absolute error | `max |a_i - b_i|` | Recorded (essential near zero; never use relative error alone near 0) |
| Relative error | `max |a_i - b_i| / max(|b_i|, eps)` | Recorded when `|b_i| >= 1e-12` |
| ULP distance | Signed IEEE-754 integer distance between `binary64` encodings | Recorded for Track B diagnostics |
| Weight sum accuracy | `|sum(w) - 1.0|` | `<= 1e-12` |
| Non-finite output count | Count of `NaN` / `±Inf` in outputs | Must be `0` |
| Constant-column agreement | Exact boolean mask match + `weight == 0.0`, `entropy == 1.0` | Exact match |
| Ranking agreement | Exact element-wise match on `ranks` | Exact match (unless binary64 tie boundary is explicitly proven & documented) |

## 4. Stratified Verification Strategy for Large Scales

Full 80-digit `Decimal` evaluation over `10M` elements is prohibitively slow, so verification is stratified and recorded explicitly under `accuracy_metrics` in `results-schema.json` (`v2.0.0`):

1. **Small (`XS`, `S`, and fixed `validation/case.csv`):** Full Python `Decimal` (`prec = 80`) reference over every element (`verification_scope: "full_decimal"`).
2. **Medium (`M`, `W1`):** Full cross-language element-wise comparison (all outputs, all ranks) + independent double-precision reference (`verification_scope: "full_cross_language"`).
3. **Large (`L`, `XL`, `XXL`, `W2`, `ISO3`, `W3`):**
   - Full cross-language element-wise comparison on `weights`, `entropy`, `scores`, `d_plus`, `d_minus`, `ranks`, and `constant`.
   - Full-array property checks (bounds `[0, 1]`, finiteness, `sum(w) ≈ 1`, rank monotonicity & valid competition ranks).
   - Fixed-index high-precision `Decimal` spot checks computed over the **entire** column/row contributing to each selected index—**never** by truncating the matrix into a smaller submatrix and treating submatrix global statistics as ground truth (`verification_scope: "stratified_spot_check"`).

### Coverage Metadata (`accuracy_metrics.coverage`)

Every `accuracy_metrics` object records:
- `verification_scope`, `reference_method`, and `reference_precision`
- `coverage.target`: one of `matrix_elements`, `criteria_columns`, `alternative_rows`, `weights`, `scores`, `ranks`, `multiple`
- `coverage.checked_count` and `coverage.total_count` (`0 <= checked_count <= total_count`)
- `coverage.checked_indices`, `coverage.checked_rows`, `coverage.checked_columns` (unique, non-negative, in bounds; **required non-empty** for `stratified_spot_check`, allowed empty for full coverage to avoid oversized JSON)
- `coverage.by_object` (optional per-object `{checked_count, total_count}` breakdown across `matrix_elements`, `criteria_columns`, `alternative_rows`, `weights`, `scores`, `ranks`)

### Workload-Specific Metric Applicability

- `normalize`: produces no weights or ranks ⇒ `weight_sum_abs_error` and `rank_exact_match` must be `null`.
- `entropy_weights`: produces no ranks ⇒ `rank_exact_match` must be `null`.
- `topsis` / `entropy_topsis`: when `validation_status == "PASS"`, `rank_exact_match` must be `true`.
- Cross-language parity is judged strictly by this numerical contract—**never** by requiring identical raw FNV-1a binary checksums across different languages.
