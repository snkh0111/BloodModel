# Entropy-TOPSIS Pipeline (`mcdm.entropy_topsis`)

## 1. Method Overview

`mcdm.entropy_topsis` combines min-max normalization, Shannon entropy weighting, and TOPSIS evaluation into a single validated pipeline. It returns both intermediate artifacts (`normalized`, `entropy`) and the final TOPSIS evaluation so callers can audit weights or re-run `mcdm.topsis(r.normalized, custom_weights)` without re-normalizing.

## 2. Mathematical Formulation

Given a raw decision matrix $X \in \mathbb{R}^{n \times m}$ and directions $d \in \{\text{Benefit}, \text{Cost}\}^m$:

1. **Normalize:** $(Z, c) = \text{normalize}(X, d)$ (see [normalization.md](normalization.md)).
2. **Weight:** $(e, w) = \text{entropy\_weights}(Z, c)$ (see [entropy-weighting.md](entropy-weighting.md)).
3. **Evaluate:** $(D^+, D^-, C, \text{ranks}) = \text{topsis}(Z, c, w)$ (see [topsis.md](topsis.md)).

No second normalization occurs between steps 1, 2, and 3.

## 3. Symbol Definitions

| Field | Type | Meaning |
|---|---|---|
| `result.normalized` | `NormalizedMatrix` | Output of step 1 (`values`, `constant`, `rows`, `cols`) |
| `result.entropy` | `Vec<f64>` | Per-column normalized Shannon entropy $e_j \in [0, 1]$ |
| `result.evaluation` | `TopsisResult` | `weights`, `d_plus`, `d_minus`, `scores`, `ranks` |

## 4. Algorithm Flow

From `packages/mcdm/entropy.blood`:

```blood
pub fn entropy_topsis(m: DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError } {
    let z = normalize(m)?
    let (lo, hi) = checked_bounds(z)?
    let e = entropy_checked(z, hi)?
    let evaluation = topsis_checked(z, lo, hi, e.weights)?
    EntropyTopsisResult { normalized: move z, entropy: move e.entropy, evaluation: move evaluation }
}
```

Sharing `checked_bounds(z)` eliminates a redundant full-matrix scan compared with calling `entropy_weights(z)` and `topsis(z, e.weights)` separately.

## 5. Inputs and Outputs

- **Input:** `DecisionMatrix`
- **Output:** `EntropyTopsisResult`
- **Errors:** union `fails { MatrixError, TopsisError }`

## 6. Time Complexity

$O(n m + n \log n)$.

## 7. Space Complexity

$O(n m)$ (dominated by the retained `normalized` matrix returned to the caller).

## 8. Boundary Conditions

All validation rules and edge cases from `normalize`, `entropy_weights`, and `topsis` apply unchanged:

- Shape/finiteness/overflow/all-constant errors propagate as `MatrixError`.
- Invalid weights/zero divergence/numeric errors propagate as `TopsisError`.
- Constant columns receive `z = 0.0`, `entropy = 1.0`, `weight = 0.0`, and do not affect scores or rankings of any alternative.

## 9. Numerical Stability

Inherits all numerical protections from the three stages; see [numerical-stability.md](numerical-stability.md). In cross-language testing against an 80-digit Python `Decimal` reference across 301 fixed-seed cases (147,964 checks), maximum errors observed were:

- `normalized`: `2.553e-16` abs / `2.746e-16` rel (2 ULP)
- `entropy`: `2.008e-16` abs / `3.460e-16` rel (3 ULP)
- `weights`: `1.708e-16` abs / `6.333e-16` rel (4 ULP)
- `d_plus`: `1.960e-16` abs / `7.017e-13` rel (3491 ULP, caused by `1 - z` conditioning in `f64`)
- `d_minus`: `1.500e-16` abs / `5.823e-16` rel (4 ULP)
- `scores`: `2.305e-16` abs / `4.869e-16` rel (4 ULP)

## 10. Reproducible Example

```blood
let m = mcdm.DecisionMatrix {
    rows: 3,
    cols: 2,
    directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
}
let r = mcdm.entropy_topsis(m)?
let equal = mcdm.topsis(r.normalized, [1.0, 1.0])?
assert equal.ranks == [1, 3, 1]
assert r.evaluation.ranks == [1, 3, 2]
```

Run `blood run equipment.main` or `python3 validation/compare.py` to reproduce.

## 11. Scope and Limitations

- **Objective weights only:** `entropy_topsis` reflects sample dispersion, not human judgment. Always compare against domain weights (as demonstrated in `examples/equipment` and `examples/supplier`) before making operational decisions.
- **No missing values or qualitative inputs:** Inputs must be dense, finite `f64` matrices.

## 12. References

1. Hwang, C.-L., & Yoon, K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Lecture Notes in Economics and Mathematical Systems, Vol. 186. Springer-Verlag. DOI: [10.1007/978-3-642-48318-9](https://doi.org/10.1007/978-3-642-48318-9)
2. Shannon, C. E. (1948). A Mathematical Theory of Communication. *Bell System Technical Journal*, 27(3), 379–423; 27(4), 623–656. DOI: [10.1002/j.1538-7305.1948.tb00917.x](https://doi.org/10.1002/j.1538-7305.1948.tb00917.x)
3. Zou, Z., Yun, Y., & Sun, J. (2006). Entropy Method for Determination of Weight of Evaluating Indicators in Fuzzy Synthetic Evaluation for Water Quality Assessment. *Journal of Environmental Sciences*, 18(5), 1020–1023. DOI: [10.1016/S1001-0742(06)60032-6](https://doi.org/10.1016/S1001-0742(06)60032-6)
4. Zhu, Y., Tian, D., & Yan, F. (2020). Effectiveness of Entropy Weight Method in Decision-Making. *Mathematical Problems in Engineering*, 2020, Article ID 3564835. DOI: [10.1155/2020/3564835](https://doi.org/10.1155/2020/3564835)
