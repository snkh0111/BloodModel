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

## Functions

| Function | Signature | Notes |
|---|---|---|
| `validate` | `(DecisionMatrix) fails { MatrixError }` | Checks shape, direction count, and finiteness |
| `normalize` | `(DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` | Validates and applies min-max normalization; preserves column order and `constant` mask |
| `entropy_weights` | `(NormalizedMatrix) -> EntropyWeights fails { TopsisError }` | Returns per-column `entropy` and normalized `weights` (measures sample dispersion, not stakeholder preference) |
| `topsis` | `(NormalizedMatrix, Vec<f64>) -> TopsisResult fails { TopsisError }` | Uses pre-normalized matrix directly (no double normalization); ignores constant-column weights; non-chaining competition ranking (`1e-12`) |
| `entropy_topsis` | `(DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` | Runs normalization and bounds checking once; returns `normalized`, `entropy`, and `evaluation` |

## Error Enums

All error coordinates (`row`, `col`) are **zero-based**:

- **`MatrixError`**: `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`.
- **`TopsisError`**: `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.

## Mathematical Specifications

- [Normalization](algorithms/normalization.md)
- [Entropy Weighting](algorithms/entropy-weighting.md)
- [TOPSIS](algorithms/topsis.md)
- [Entropy-TOPSIS Pipeline](algorithms/entropy-topsis.md)
- [Numerical Stability Contract](algorithms/numerical-stability.md)

## Known Limitations

- Blood itself is pre-alpha (`0.0.23`); compiler APIs and tooling may change across upstream releases.
- Min-max normalization and entropy weighting depend on observed sample extrema and distributions; adding or removing alternatives can cause rank reversal.
- `1.0 - z` subtraction in `d_plus` amplifies rounding error when `z` is very close to `1.0` (observed max relative error `7.017e-13`, inside the `1e-10` contract).
- Binary floating-point representation at the exact `1e-12` tie boundary follows IEEE-754 `f64` arithmetic (e.g., `0.5 - (0.5 - 1e-12) ≈ 1.0000889e-12 > 1e-12`).
- Example datasets for `supplier` and `sustainability` are synthetic and intended solely for demonstration.
- Missing-value imputation, interval/fuzzy criteria, AHP, CRITIC, plotting, and optimization solvers are not yet included. See [ROADMAP.md](../ROADMAP.md).
