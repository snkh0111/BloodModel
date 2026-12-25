# Min-Max Normalization (`mcdm.normalize`)

## 1. Method Overview

Min-max (range) normalization rescales each column of a real-valued decision matrix to the closed unit interval $[0, 1]$ while orienting both benefit criteria (higher is better) and cost criteria (lower is better) into a common benefit orientation.

BloodModel deliberately uses **min-max normalization** rather than vector (Euclidean $L_2$) normalization or sum normalization. This choice allows arbitrary finite real inputs (including negative values and large offsets) and preserves exact affine invariance per column.

## 2. Mathematical Formulation

Given a decision matrix $X = [x_{ij}] \in \mathbb{R}^{n \times m}$ with $n \ge 2$ alternatives and $m \ge 1$ criteria, and direction vector $d = (d_1, \dots, d_m) \in \{\text{Benefit}, \text{Cost}\}^m$:

For each criterion $j \in \{0, \dots, m - 1\}$:

$$
x_j^{\min} = \min_{0 \le i < n} x_{ij}, \qquad x_j^{\max} = \max_{0 \le i < n} x_{ij}, \qquad r_j = x_j^{\max} - x_j^{\min}.
$$

- **Constant column** ($x_j^{\max} = x_j^{\min}$):
  $$
  z_{ij} = 0, \qquad c_j = \text{true}.
  $$
- **Varying benefit column** ($d_j = \text{Benefit},\ r_j > 0$):
  $$
  z_{ij} = \frac{x_{ij} - x_j^{\min}}{r_j}, \qquad c_j = \text{false}.
  $$
- **Varying cost column** ($d_j = \text{Cost},\ r_j > 0$):
  $$
  z_{ij} = \frac{x_j^{\max} - x_{ij}}{r_j}, \qquad c_j = \text{false}.
  $$

## 3. Symbol Definitions

| Symbol | Code | Meaning |
|---|---|---|
| $n$ | `m.rows` | Number of alternatives ($n \ge 2$) |
| $m$ | `m.cols` | Number of criteria ($m \ge 1$) |
| $x_{ij}$ | `m.values[i * cols + j]` | Raw finite `f64` entry (row-major, zero-based) |
| $d_j$ | `m.directions[j]` | `Direction.Benefit` or `Direction.Cost` |
| $r_j$ | `span` | Column range $x_j^{\max} - x_j^{\min}$ |
| $z_{ij}$ | `values[i * cols + j]` | Normalized value in $[0, 1]$ |
| $c_j$ | `constant[j]` | Constant-column mask (`true` when $x_j^{\max} = x_j^{\min}$) |

## 4. Algorithm Flow

1. Run `validate(m)`:
   - Reject `rows < 2` (`TooFewRows`) and `cols == 0` (`NoColumns`).
   - Verify shape using division and modulo (`len / cols != rows || len % cols != 0`) to avoid integer overflow in `rows * cols` (`ShapeMismatch`).
   - Verify `directions.len() == cols` (`DirectionMismatch`).
   - Scan all entries for finiteness (`NonFinite { row, col }`).
2. For each column $j$:
   - Find `lo` and `hi` in one pass over rows $0 \dots n - 1$.
   - If `hi == lo`, leave normalized entries at `0.0`, set `constant[j] = true`, and continue.
   - Compute `span = hi - lo`; reject non-finite overflow (`RangeOverflow { col }`).
   - Map each row using `(x - lo) / span` (`.Benefit`) or `(hi - x) / span` (`.Cost`).
3. If every column is constant (`!varying`), fail with `NoVariation`.
4. Return `NormalizedMatrix` preserving original row and column indices.

## 5. Inputs and Outputs

- **Input:** `DecisionMatrix { rows: u64, cols: u64, values: Vec<f64>, directions: Vec<Direction> }`
- **Output:** `NormalizedMatrix { rows: u64, cols: u64, values: Vec<f64>, constant: Vec<bool> }`
- **Errors (`MatrixError`):** `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`. All coordinates are zero-based.

## 6. Time Complexity

$O(n m)$: one linear pass for validation plus two passes per column (extrema scan and scaling).

## 7. Space Complexity

$O(n m)$ for the output matrix `values` plus $O(m)$ for the `constant` mask.

## 8. Boundary Conditions

- **Negative values and mixed signs:** Supported directly because `x - lo` and `hi - x` are always non-negative.
- **Constant columns:** Mapped to `0.0` with `constant[j] = true`, never renumbered or dropped.
- **All-constant matrix:** Fails with `MatrixError.NoVariation`.
- **Single alternative ($n < 2$) or zero criteria ($m = 0$):** Fails with `TooFewRows` / `NoColumns`.
- **Non-finite inputs (`NaN`, `±inf`):** Fails with `NonFinite { row, col }` at the first offending zero-based index in row-major order.

## 9. Numerical Stability

- **Shape-check overflow protection:** Uses `len / cols != rows || len % cols != 0` instead of `rows * cols`.
- **Range overflow detection:** If `hi` and `lo` are finite values of opposite sign whose difference overflows `f64` (e.g., `1e308` and `-1e308`), `hi - lo` becomes `+inf` and returns `RangeOverflow { col }` instead of silently producing `0.0` or `NaN`.
- **Extreme scales and subnormals:** Because `lo`, `hi`, and `x` share magnitude, values like `[1e-320, 2e-320, 4e-320]` or `[6e300, 7.5e300, 9e300]` normalize cleanly without underflow or overflow.
- **Large constant offsets:** Adding a large shift (e.g. `1e12`) introduces precision loss in the raw `f64` inputs before normalization; `matrix.blood` preserves whatever precision remains in `x - lo` and `hi - lo`.

## 10. Reproducible Example

With `validation/case.csv` (3 devices, 2 criteria: performance `+`, cost `-`):

```text
Raw:
  A: (60, 100)
  B: (75, 130)
  C: (90, 140)

Column bounds:
  col 0 (Benefit): lo = 60, hi = 90, span = 30
  col 1 (Cost):    lo = 100, hi = 140, span = 40

Normalized:
  A: (0.0, 1.0)
  B: (0.5, 0.25)
  C: (1.0, 0.0)
```

Verified in `packages/mcdm/matrix_tests.blood` and `validation/compare.py`.

## 11. Scope and Limitations

- **Variant note:** Min-max normalization depends on observed column extrema. Adding or removing an alternative that changes `min` or `max` alters normalized values for all remaining alternatives (a known source of rank reversal in MCDM).
- **Zero endpoints:** Every varying column has at least one `0.0` and one `1.0`. Downstream entropy weighting handles zero probabilities as $0 \ln 0 = 0$.
- **Not supported in v0.1.0:** Vector ($L_2$) normalization, sum normalization, interval criteria, target-value (ideal-interval) criteria, or missing-value imputation.

## 12. References

1. Hwang, C.-L., & Yoon, K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Lecture Notes in Economics and Mathematical Systems, Vol. 186. Springer-Verlag. DOI: [10.1007/978-3-642-48318-9](https://doi.org/10.1007/978-3-642-48318-9)
2. Zeleny, M. (1982). *Multiple Criteria Decision Making*. McGraw-Hill. ISBN: 978-0-07-072795-3.
