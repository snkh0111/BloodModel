# API & Data Format Reference (`namespace mcdm`)

Pure native Blood package (`packages/mcdm`) with zero external runtime dependencies, operating on dense, finite, row-major `f64` matrices. Public APIs may evolve before `v1.0.0`.

## Core Types

- **`DecisionMatrix`**: `{ rows: u64, cols: u64, directions: Vec<Direction>, values: Vec<f64> }`
  - Dense row-major storage (`i * cols + j`): rows are alternatives (`rows >= 2`), columns are criteria (`cols >= 1`).
  - `directions` marks each column as `.Benefit` (higher is better) or `.Cost` (lower is better). Column indices are preserved.
- **`NormalizedMatrix`**: `{ rows: u64, cols: u64, values: Vec<f64>, constant: Vec<bool> }`
  - Entries lie in `[0, 1]` oriented so higher is better; constant columns are set to `0.0` with `constant[j] = true`.
- **`EntropyWeights`**: `{ entropy: Vec<f64>, weights: Vec<f64> }`
- **`TopsisResult`**: `{ weights: Vec<f64>, d_plus: Vec<f64>, d_minus: Vec<f64>, scores: Vec<f64>, ranks: Vec<u64> }`
- **`EntropyTopsisResult`**: `{ normalized: NormalizedMatrix, entropy: EntropyWeights, evaluation: TopsisResult }`
- **`CriticWeights`** stores per-criterion `sigma`, `conflict`, `information` and `weights` vectors.
- **`JudgmentMatrix`** stores a square reciprocal comparison matrix in row-major `values` with `size` from 1 to 15.
- **`AhpResult`** includes `weights`, `lambda_max`, `iterations`, `residual`, `consistency_index`, optional `consistency_ratio` and `status` (`Passed`, `Failed` or `NotApplicable`).
- **`WeightMatrix`** stores `sources` rows of `criteria` nonnegative weights in row-major `values`.
- **`CombinedWeights`** contains the `method` (`AggregationMethod.Linear` or `.Geometric`), normalized source rows in `normalized`, normalized `coefficients` and final `weights`.
- **`CriticTopsisResult`**, **`AhpTopsisResult`** and **`CombinedTopsisResult`** each return a `normalized` decision matrix, a weighting result (`critic`, `ahp` or `combined`) and an `evaluation` of type `TopsisResult`.

## Functions

| Function | Signature | Notes |
|---|---|---|
| `validate` | `(DecisionMatrix) fails { MatrixError }` | Checks shape, direction count, and finiteness |
| `normalize` | `(DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` | Validates and applies min-max normalization; preserves column order and `constant` mask |
| `entropy_weights` | `(NormalizedMatrix) -> EntropyWeights fails { TopsisError }` | Returns per-column `entropy` and normalized `weights` (measures sample dispersion, not stakeholder preference) |
| `topsis` | `(NormalizedMatrix, Vec<f64>) -> TopsisResult fails { TopsisError }` | Uses pre-normalized matrix directly (no double normalization); ignores constant-column weights; non-chaining competition ranking (`1e-12`) |
| `entropy_topsis` | `(DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` | Runs normalization and bounds checking once; returns `normalized`, `entropy`, and `evaluation` |

### Additional native functions on main

These APIs are outside the v0.2.0 tag. `critic_topsis`, `ahp_weights` and `ahp_topsis` are also exposed by the experimental WebAssembly ABI as additive operations 7, 8 and 9, and by the experimental Browser SDK (see `bindings/wasm/README.md` and `bindings/wasm/browser/README.md`). The [Playground](../playground/README.md) runs CRITIC-TOPSIS and AHP-TOPSIS, exports all result tables (including CRITIC weight detail, AHP judgment matrix, AHP raw vs effective weights and consistency diagnostics) and generates standalone projects pinned with `rev` to commit `e66a9698ff6374c413035d805d7ad0b71e698b60` for CRITIC-TOPSIS and commit `f811b64048c1ef4c9800882c3b00513b4f4d41a2` for AHP-TOPSIS. **Combined weighting is not yet available in the Playground.**

| Function | Signature | Notes |
|---|---|---|
| `critic_weights` | `(NormalizedMatrix) -> CriticWeights fails { CriticError, TopsisError }` | Uses signed Pearson correlation |
| `critic_topsis` | `(DecisionMatrix) -> CriticTopsisResult fails { MatrixError, CriticError, TopsisError }` | Normalizes before CRITIC |
| `validate_judgment` | `(JudgmentMatrix) fails { AhpError }` | Checks shape, positivity, diagonal and reciprocity |
| `ahp_weights` | `(JudgmentMatrix) -> AhpResult fails { AhpError }` | Principal eigenvector with consistency diagnostics |
| `ahp_weights_with` | `(JudgmentMatrix, f64, u64, f64) -> AhpResult fails { AhpError }` | Tolerance, iteration limit and consistency threshold default to `1e-14`, `10000`, `0.10` in `ahp_weights` |
| `ahp_geometric_weights` | `(JudgmentMatrix) -> Vec<f64> fails { AhpError }` | Row geometric means |
| `ahp_checked_weights` | `(AhpResult) -> Vec<f64> fails { AhpError }` | Rejects `Failed` with `Inconsistent` |
| `ahp_topsis` | `(DecisionMatrix, JudgmentMatrix) -> AhpTopsisResult fails { MatrixError, AhpError, TopsisError }` | Requires matching criteria and passes through the consistency gate |
| `combine_weights` | `(WeightMatrix, AggregationMethod, Vec<f64>) -> CombinedWeights fails { WeightingError }` | One coefficient per source |
| `combine_weights_linear`, `combine_weights_geometric` | `(WeightMatrix, Vec<f64>) -> CombinedWeights fails { WeightingError }` | Selects the named method |
| `combine_weights_alpha` | `(WeightMatrix, f64) -> CombinedWeights fails { WeightingError }` | Two-source linear pooling with shares α and 1 − α |
| `combined_topsis` | `(DecisionMatrix, WeightMatrix, AggregationMethod, Vec<f64>) -> CombinedTopsisResult fails { MatrixError, WeightingError, TopsisError }` | Masks constant criteria in each source before pooling |

## Error Enums

All error coordinates (`row`, `col`) are **zero-based**:

- **`MatrixError`**: `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`.
- **`TopsisError`**: `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.

- **`CriticError`** — `NoVariation`, `NoConflict`.
- **`AhpError`** — `InvalidSize`, `InvalidShape`, `NonFinite { row, col }`, `NonPositive { row, col }`, `InvalidDiagonal { row, col }`, `NonReciprocal { row, col }`, `InvalidTolerance`, `InvalidIterationLimit`, `InvalidThreshold`, `NonConvergence`, `NumericFailure`, `CriteriaMismatch`, `Inconsistent`.
- **`WeightingError`** — `NoSources`, `NoCriteria`, `ShapeMismatch`, `CriteriaMismatch`, `CoefficientCount`, `NonFiniteWeight { source, col }`, `NegativeWeight { source, col }`, `NonFiniteCoefficient { index }`, `NegativeCoefficient { index }`, `ZeroCoefficientSum`, `UnrepresentableCoefficient { index }`, `InvalidAlpha`, `SourceCount`, `ZeroSourceSum { source }`, `NoCommonSupport`, `NumericFailure`. Source and coefficient indices also start at zero.

## Mathematical Specifications

- [Normalization](algorithms/normalization.md)
- [Entropy Weighting](algorithms/entropy-weighting.md)
- [CRITIC](algorithms/critic-design.md)
- [AHP](algorithms/ahp.md)
- [Combined Weighting](algorithms/combined-weighting.md)
- [TOPSIS](algorithms/topsis.md)
- [Entropy-TOPSIS Pipeline](algorithms/entropy-topsis.md)
- [Numerical Stability Contract](algorithms/numerical-stability.md)

## Known Limitations

- Blood itself is pre-alpha (`0.0.23`); compiler APIs and tooling may change across upstream releases.
- Min-max normalization and entropy weighting depend on observed sample extrema and distributions; adding or removing alternatives can cause rank reversal.
- `1.0 - z` subtraction in `d_plus` amplifies rounding error when `z` is very close to `1.0` (observed max relative error `7.017e-13`, inside the `1e-10` contract).
- Binary floating-point representation at the exact `1e-12` tie boundary follows IEEE-754 `f64` arithmetic (e.g., `0.5 - (0.5 - 1e-12) ≈ 1.0000889e-12 > 1e-12`).
- Positive TOPSIS distances or effective weights below half the smallest binary64 subnormal round to `0.0`; the cold path still preserves the exact raw-weight ratio in scores before separately restoring distances. Returned effective weights remain rounded `f64` values.
- Example datasets for `supplier` and `sustainability` are synthetic and intended solely for demonstration.
- Missing-value imputation, interval/fuzzy criteria, plotting, and optimization solvers are not yet included. See [ROADMAP.md](../ROADMAP.md).
