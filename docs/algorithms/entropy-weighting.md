# Shannon Entropy Weighting (`mcdm.entropy_weights`)

## 1. Method Overview

The entropy weight method (EWM) assigns objective criteria weights based on the informational dispersion of each normalized column. Criteria whose values are nearly uniform across alternatives carry higher entropy (less discriminating information) and receive smaller weights; criteria with concentrated or widely dispersed values carry lower entropy and receive larger weights.

**Important modeling note:** Entropy weights measure **sample dispersion**, not stakeholder preference or domain importance. Adding or removing alternatives changes the empirical distribution and therefore requires recomputing weights.

## 2. Mathematical Formulation

Given a validated `NormalizedMatrix` $Z = [z_{ij}] \in [0, 1]^{n \times m}$ with $n \ge 2$ and constant-column mask $c \in \{\text{false}, \text{true}\}^m$:

- For each **constant column** ($c_j = \text{true}$):
  $$
  e_j = 1, \qquad d_j = 0, \qquad w_j = 0.
  $$
- For each **varying column** ($c_j = \text{false}$):
  1. Proportion matrix (using column sum $S_j = \sum_{i=0}^{n-1} z_{ij} > 0$):
     $$
     p_{ij} = \frac{z_{ij}}{S_j}.
     $$
  2. Normalized Shannon entropy (with the standard convention $0 \ln 0 = 0$):
     $$
     e_j = -\frac{1}{\ln n} \sum_{i=0}^{n-1} p_{ij} \ln p_{ij} \in [0, 1].
     $$
  3. Information utility (divergence from uniform):
     $$
     d_j = 1 - e_j = \frac{1}{n \ln n} \sum_{i=0}^{n-1} \left( t_{ij} \ln t_{ij} - u_{ij} \right),
     $$
     where $t_{ij} = n p_{ij}$ and $u_{ij} = t_{ij} - 1$. Notice $d_j$ is $1 / \ln n$ times the KL divergence $D_{\mathrm{KL}}(p_{\cdot j} \| \text{Uniform}_n)$.
- **Weights:**
  $$
  w_j = \frac{d_j}{\sum_{k : \neg c_k} d_k}.
  $$

### Adopted Variant

BloodModel uses **proportion normalization on min-max normalized columns** with the exact zero-term convention $0 \ln 0 = 0$ (no arbitrary Laplace smoothing such as $z_{ij} + \varepsilon$ that would bias weights). This matches the standard formulation in Zou et al. (2006) without introducing an undocumented hyperparameter.

## 3. Symbol Definitions

| Symbol | Code | Meaning |
|---|---|---|
| $n$ | `m.rows` | Number of alternatives ($n \ge 2$) |
| $z_{ij}$ | `m.values[i * cols + j]` | Normalized entry in $[0, 1]$ |
| $c_j$ | `m.constant[j]` | Constant-column mask |
| $S_j$ | `sum_val` | Scaled column sum (Neumaier compensated) |
| $t_{ij}, u_{ij}$ | `t, u` | $t_{ij} = n p_{ij}$, $u_{ij} = t_{ij} - 1$ |
| $e_j$ | `entropy[j]` | Normalized Shannon entropy in $[0, 1]$ |
| $d_j$ | `clamped_d` | Divergence / information utility $1 - e_j \in [0, 1]$ |
| $w_j$ | `weights[j]` | Objective weight in $[0, 1]$, summing to $1$ |

## 4. Algorithm Flow

1. Validate shape, bounds ($z_{ij} \in [0, 1]$), finiteness, and `constant` mask consistency via `checked_bounds(m)`.
2. For each non-constant column $j$:
   - Choose an exact power-of-two scale factor `x_scale` (`2^800` if `hi < 1e-200`, `2^400` if `hi < 1e-100`, else `1.0`).
   - Compute column sum `(sum_hi, sum_lo)` using Neumaier compensated summation.
   - Accumulate $\sum_i (t_{ij} \ln t_{ij} - u_{ij})$ with `divergence_term(t, u)` and Neumaier compensation.
   - Compute `d = (div_acc.hi + div_acc.lo) / (n * ln(n))`; reject non-finite values, `d < 0`, or `d > 1 + 1e-12` (`NumericFailure`), then clamp `clamped_d = min(d, 1.0)`.
   - If `clamped_d <= 0.5`, set `entropy[j] = 1.0 - clamped_d`.
   - If `clamped_d > 0.5` (near-zero entropy), recompute `entropy[j]` directly via compensated $-\sum p \ln p / \ln n$ (using `log1p((s - sum_hi - sum_lo) / sum_val)` when $p > 0.5$).
3. Reject if max divergence `peak <= 0.0` (`InvalidWeights`).
4. Divide each active `d_j` by `peak` before summing with Neumaier compensation, then divide by the compensated total to produce `weights`.

## 5. Inputs and Outputs

- **Input:** `NormalizedMatrix`
- **Output:** `EntropyWeights { entropy: Vec<f64>, weights: Vec<f64> }`
- **Errors (`TopsisError`):** `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.

## 6. Time Complexity

$O(n m)$: each active column performs 2 linear passes (3 passes when $d_j > 0.5$ to avoid cancellation in $e_j$).

## 7. Space Complexity

$O(m)$ beyond the input matrix (for `entropy`, `weights`, and bounds arrays).

## 8. Boundary Conditions

- **Constant columns:** Skipped; receive `entropy = 1.0` and `weight = 0.0`.
- **Zero entries in varying columns:** Contribute `1.0` to the divergence term ($0 \ln 0 - (-1) = 1$) and `0.0` to the direct entropy sum.
- **Nearly uniform columns:** Preserves full accuracy of $d_j = 1 - e_j$ via direct KL-divergence evaluation instead of subtracting two numbers near `1.0`.
- **Degenerate single-spike columns ($e_j \approx 0$):** Direct entropy summation avoids cancellation in $1 - d_j$.
- **All-constant or zero-divergence input:** Fails with `InvalidWeights`.

## 9. Numerical Stability

See [numerical-stability.md](numerical-stability.md) for full details on:

- Exact power-of-two column scaling (`2^400`, `2^800`) constructed via IEEE-754 bit patterns.
- `std.f64.fma(n, s, -p_hi)` error-free product splitting for $u = t - 1$.
- 12th-order Horner polynomial for $t \ln t - (t - 1)$ when $|u| < 0.05$, and `log1p(u)` for $t \in [0.5, 1.5]$.
- Dual-path entropy computation switching at $d = 0.5$.
- Neumaier compensated summation for sums, divergences, and weight normalization.

## 10. Reproducible Example

From `validation/case.csv` normalized matrix `[(0, 1), (0.5, 0.25), (1, 0)]`:

- Column 0: $p = [0, 1/3, 2/3]$, $e_0 \approx 0.579380$, $d_0 \approx 0.420620$
- Column 1: $p = [0.8, 0.2, 0]$, $e_1 \approx 0.455486$, $d_1 \approx 0.544514$
- Weights: $w \approx [0.435815, 0.564185]$

Verified against 50-digit Python `Decimal` in `validation/expected.json`.

## 11. Scope and Limitations

- **Not a preference model:** If a critical criterion happens to vary little across current candidates, entropy weighting assigns it a small weight (Zhu et al., 2020).
- **Sensitivity to outliers and sample set:** A single extreme alternative can sharply compress normalized values for all other alternatives, altering column entropy.
- **No smoothing parameter:** Exact zeros contribute `0` to entropy; columns with many zeros may receive high weight purely from sparsity.

## 12. References

1. Shannon, C. E. (1948). A Mathematical Theory of Communication. *Bell System Technical Journal*, 27(3), 379–423; 27(4), 623–656. DOI: [10.1002/j.1538-7305.1948.tb00917.x](https://doi.org/10.1002/j.1538-7305.1948.tb00917.x)
2. Zeleny, M. (1982). *Multiple Criteria Decision Making*. McGraw-Hill. ISBN: 978-0-07-072795-3.
3. Zou, Z., Yun, Y., & Sun, J. (2006). Entropy Method for Determination of Weight of Evaluating Indicators in Fuzzy Synthetic Evaluation for Water Quality Assessment. *Journal of Environmental Sciences*, 18(5), 1020–1023. DOI: [10.1016/S1001-0742(06)60032-6](https://doi.org/10.1016/S1001-0742(06)60032-6)
4. Zhu, Y., Tian, D., & Yan, F. (2020). Effectiveness of Entropy Weight Method in Decision-Making. *Mathematical Problems in Engineering*, 2020, Article ID 3564835. DOI: [10.1155/2020/3564835](https://doi.org/10.1155/2020/3564835)
