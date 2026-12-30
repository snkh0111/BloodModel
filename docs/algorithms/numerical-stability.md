# Numerical Stability Contract

## 1. Method Overview

Naive IEEE-754 `f64` implementations of entropy weighting and TOPSIS lose precision or fail silently on near-uniform long columns, near-zero entropy columns, extreme magnitudes (subnormals or near `f64::MAX`), wide matrices with disparate weights, and near-tied scores. This document specifies the exact numerical techniques implemented in `packages/mcdm` and the verified error bounds.

## 2. Mathematical Formulation of Core Techniques

### Neumaier Compensated Summation

For a running pair $(s, c)$ and next term $x$:

$$
t = s + x, \qquad c \leftarrow c + \begin{cases}
(s - t) + x, & |s| \ge |x|, \\
(x - t) + s, & |s| < |x|,
\end{cases} \qquad s \leftarrow t.
$$

The final sum is $s + c$. Unlike standard Kahan summation, Neumaier summation preserves accuracy even when $|x| > |s|$ (Neumaier, 1974).

### Cancellation-Free KL Divergence Form

Define $t_i = n p_i = \frac{n z_i}{S}$ and $u_i = t_i - 1$. Because $\sum_{i=0}^{n-1} u_i = 0$:

$$
1 - e = 1 + \frac{1}{\ln n} \sum_{i=0}^{n-1} \frac{t_i}{n} \ln\!\left(\frac{t_i}{n}\right)
= \frac{1}{n \ln n} \sum_{i=0}^{n-1} \bigl(t_i \ln t_i - u_i\bigr).
$$

Each summand $f(u) = (1 + u)\ln(1 + u) - u$ is non-negative and behaves as $\frac{1}{2} u^2 - \frac{1}{6} u^3 + \frac{1}{12} u^4 - \cdots$ near $u = 0$.

- When $|u| < 0.05$, BloodModel evaluates $u^2 \sum_{k=0}^{10} \frac{(-u)^k}{(k+2)(k+1)}$ using Horner's scheme (degree 12 in $u$; truncation error $< 10^{-16}$).
- When $t \in [0.5, 1.5]$ and $|u| \ge 0.05$, BloodModel evaluates $t \cdot \mathrm{log1p}(u) - u$.
- Otherwise, BloodModel evaluates $t \ln t - u$.
- For $t = 0$, the exact limit is $1$.

### Error-Free Product Splitting for $u_i$

To avoid catastrophic cancellation when $n s_i \approx S$:

$$
p_{\text{hi}} = \mathrm{fl}(n \cdot s_i), \qquad
p_{\text{lo}} = \mathrm{fma}(n, s_i, -p_{\text{hi}}), \qquad
u_i = \frac{(p_{\text{hi}} - S_{\text{hi}}) + (p_{\text{lo}} - S_{\text{lo}})}{S_{\text{hi}}},
$$

where $(S_{\text{hi}}, S_{\text{lo}})$ is the compensated column sum.

### Dual-Path Entropy Evaluation

- When $d \le 0.5$: compute $e = 1 - d$ (at most 1 bit lost from subtraction).
- When $d > 0.5$ (near-zero entropy): compute $e = -\frac{1}{\ln n} \sum_{s_i > 0} p_i \ln p_i$ directly with Neumaier compensation, using $p_i \mathrm{log1p}(((s_i - S_{\text{hi}}) - S_{\text{lo}}) / S_{\text{hi}})$ whenever $p_i > 0.5$.

### Exact Power-of-Two Scaling

All scaling factors are constructed via IEEE-754 bit patterns $(1023 + k) \ll 52$ with zero mantissa bits so multiplication/division shifts only the binary exponent without rounding error:

| Purpose | Condition | Scale up | Scale down | Bit literal |
|---|---|---|---|---|
| Tiny entropy column | `hi < 1e-200` | $2^{800}$ | (cancels in ratio) | `8210062120696414208` |
| Small entropy column | `hi < 1e-100` | $2^{400}$ | (cancels in ratio) | `6408622269748215808` |
| Tiny TOPSIS gap | `peak < 2^-450` or underflow / lossy subnormal weight | mantissa alignment by floor exponents | restore per side | `2580562586483294208` / `7309342195222315008` / `1905022642377719808` |

### Extreme ranges in combined weighting

Let $d=2^{-1074}$ be the least positive binary64 value. A compensated sum cannot recover products already rounded to zero. For instance, two equal contributions of $d/2$ each round to zero in isolation, although their sum is exactly $d$. Linear pooling scales the factors by powers of two before multiplication and restores the output scale after compensated summation.

Geometric pooling uses raw positive inputs to determine common support. When a positive ratio to a row maximum falls below the normal range, even a nonzero quotient may have lost most of its significant bits. The implementation takes the difference of the two logs in this range. The row-dependent centering constant cancels when normalizing across criteria. See [combined weighting](combined-weighting.md) for formulas and examples.

### Extreme ranges in TOPSIS

Effective weight normalization scales by the largest active raw weight `peak` before summing, so `[1e308, 1e308]` remains finite. If a positive quotient after the two divisions is below the minimum normal $2^{-1022}$, the implementation recomputes it from the raw weight as `((raw * 2^600) / peak / sum) * 2^-600`; this avoids double rounding when the final value is subnormal. For example, with weights `[2d, 1.5, 1.5]`, the first effective weight rounds to `d` (bit pattern `1`), not zero.

Normal rows keep the single-pass compensated weighted-gap fast path. The cold path is selected when any positive normalized weight is subnormal, a side has a zero weighted-gap peak although a positive weight and gap exist, or a side's largest weighted gap is below $2^{-450}$. It splits positive raw weights and gaps into mantissa/exponent pairs without copying the matrix, aligns each side's normalized products to its largest floor exponent with exact powers of two, omits terms more than 600 binary exponents below the side maximum, and accumulates squares with Neumaier compensation. Both side norms are compared on one common binary scale to compute $C_i = D_i^-/(D_i^+ + D_i^-)$ before restoring output distances separately through the active raw-weight total. This preserves ratios such as `3/7` and `4/7` for `[[3d, 0], [0, 4d]]`, and retains the contribution of a positive criterion whose returned effective weight rounds to zero.

Exact zero distances and final rounding underflow are distinct: an exact zero side yields score `0.0` or `1.0`, while a positive exact distance below $d/2$ may round to `0.0` in `d_plus`/`d_minus` even though a nonzero score above the boundary is still returned. All-zero exact distances fail with `NumericFailure`. Zero weights, constant columns, compensated summation, error types, the exact descending sort and the non-chaining `1e-12` tie rule are unchanged.

## 3. Symbol Definitions

| Symbol | Meaning |
|---|---|
| `CompSum { hi, lo }` | Neumaier compensated running sum accumulator |
| `std.f64.fma` | IEEE-754 fused multiply-add (single rounding) |
| `std.f64.from_bits` | Exact IEEE-754 bit reinterpretation |
| ULP | Unit in the last place for `f64` |

## 4. Algorithm Flow

1. Validate shape safely (division/modulo, no `rows * cols` overflow).
2. Scale tiny columns / rows only with exact powers of two.
3. Accumulate all column sums, divergences, direct entropies, weight totals, and squared distances with Neumaier compensation.
4. Normalize weights by dividing by the largest active weight before summing.
5. Sort exact unrounded scores before applying the non-chaining `1e-12` tie tolerance.

## 5. Inputs and Outputs

Applies to all public functions in `namespace mcdm`: `validate`, `normalize`, `entropy_weights`, `topsis`, `entropy_topsis`.

## 6. Time Complexity

Neumaier compensation adds a constant number of floating-point operations per term; asymptotic complexity remains $O(nm)$ for normalization/entropy and $O(nm + n \log n)$ for TOPSIS. The cold TOPSIS path adds a second compensated pass over the same row and a one-time raw-weight total scan; it does not copy the matrix, so peak auxiliary space remains $O(n+m)$.

## 7. Space Complexity

$O(1)$ auxiliary state for `CompSum` accumulators.

## 8. Boundary Conditions

- `hi == lo` → constant column (`constant[j] = true`).
- `hi - lo` non-finite → `MatrixError.RangeOverflow { col }`.
- `d > 1.0 + 1e-12` or `d < 0.0` or non-finite → `TopsisError.NumericFailure`.
- `d_plus + d_minus <= 0.0` or non-finite → `TopsisError.NumericFailure` (evaluated in the cold path on scaled nonzero norms; exact zero on both sides also fails).
- `weights = [1e308, 1e308]` → normalized safely to `[0.5, 0.5]`.
- A positive exact distance below $d/2$ may be returned as `0.0`; exact zero distances return `0.0` with score `0.0` (negative ideal only) or `1.0` (positive ideal only).

## 9. Verification Contract and Error Tolerance

Cross-language tests in `validation/compare.py` and `validation/m4_suite.py` compare Blood IEEE-754 `f64` bit patterns against an independent **80-digit Python `Decimal`** reference using:

$$
|a - b| \le 10^{-12} + 10^{-10} \cdot |b|,
$$

and require **exact integer rank agreement** (`276/276` across the 301-case suite). Fixed golden fixture `validation/expected.json` uses 50-digit `Decimal` and is never overwritten automatically.

Combined weighting additionally checks structural zeros exactly and compares subnormal outputs with binary64 references in units of $d$. Selected analytic regressions require bit equality. With nearest-even rounding, shares at or below $d/2$ round to zero. General floating-point evaluation does not guarantee correct rounding at every midpoint, especially after logarithms and exponentials.

Extreme TOPSIS has a separate standard-library reference (`validation/topsis_reference.py`) built from exact `Fraction` inputs and Decimal square roots evaluated at 120 and 220 digits; convergence is checked before comparison. `validation/compare_topsis.py` runs 149 deterministic cases on VM and native engines and reports exact zero, final underflow and mandatory-positive classifications separately. Relative tolerance is $5 \times 10^{-13}$ plus $2d$ absolute, and a positive reference above $d/2$ must never return zero (no absolute tolerance can hide a lost value). The same suite covers subnormal/normal boundaries, huge/tiny weights, constant and zero-weight columns, one-sided and both-sided tiny distances, true ties, tolerance ladders, weight scaling and row/column permutation groups.

## 10. Reproducible Verification

```sh
blood test --engine vm
blood test
python3 validation/compare.py
python3 validation/test_topsis_reference.py -v
python3 validation/compare_topsis.py
```

For independent CRITIC, AHP and combined weighting checks, see the [validation commands](../validation.md#running-verification).

In-package regression tests in `packages/mcdm/stability_tests.blood` verify exact power-of-two constants against repeated doubling, bit-exact round-tripping for `3e-301`, tiny weighted gaps (`3e-200`, `4e-200`), 500-row near-uniform columns (`1 - 1e-14`), near-zero entropy (`~2.5e-148`), extreme skew, 200-column wide matrices, subnormals (`1e-320`), huge offsets (`1e12`), and the 10-step non-chaining tie ladder.

## 11. Known Limitations

- **`1 - z` conditioning in `d_plus`:** When a normalized entry $z_{ij}$ is very close to `1.0`, the IEEE-754 subtraction `1.0 - z_{ij}` amplifies rounding error already present in `z_{ij}` (observed max relative error `7.017e-13`, ~3,491 ULP, still well within the `1e-10` relative contract).
- **Binary representation at the `1e-12` tie boundary:** `0.5 - (0.5 - 1e-12)` evaluates to approximately `1.0000889e-12 > 1e-12` in `f64`, so tie decisions strictly reflect the computed binary floats.
- **TOPSIS final rounding at subnormal scale:** Returned distances and effective weights are single binary64 values; exact positive values below $d/2$ round to zero, and evaluations close to that boundary may differ by one subnormal ULP. Scores are computed on a common scaled norm before distance restoration, so a stored zero distance does not erase a representable score ratio.
- **No arbitrary-precision arithmetic:** Very large offsets (e.g. `1e15 + x`) lose mantissa digits before entering `mcdm`.

## 12. References

1. Goldberg, D. (1991). What Every Computer Scientist Should Know About Floating-Point Arithmetic. *ACM Computing Surveys*, 23(1), 5–48. DOI: [10.1145/103162.103163](https://doi.org/10.1145/103162.103163)
2. Neumaier, A. (1974). Rundungsfehleranalyse einiger Verfahren zur Summation endlicher Summen. *Zeitschrift für Angewandte Mathematik und Mechanik*, 54(1), 39–51. DOI: [10.1002/zamm.19740540106](https://doi.org/10.1002/zamm.19740540106)
3. Higham, N. J. (2002). *Accuracy and Stability of Numerical Algorithms* (2nd ed.). SIAM. DOI: [10.1137/1.9780898718027](https://doi.org/10.1137/1.9780898718027)
