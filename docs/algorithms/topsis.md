# TOPSIS (`mcdm.topsis`)

## 1. Method Overview

The Technique for Order of Preference by Similarity to Ideal Solution (TOPSIS) ranks alternatives by comparing each alternative's weighted Euclidean distance to a positive ideal solution (best observed value on every criterion) and a negative ideal solution (worst observed value on every criterion).

BloodModel implements TOPSIS directly on a pre-normalized, benefit-oriented `NormalizedMatrix` (from `mcdm.normalize`) so it does **not** perform a second vector normalization.

## 2. Mathematical Formulation

Given a `NormalizedMatrix` $Z = [z_{ij}] \in [0, 1]^{n \times m}$, constant mask $c \in \{\text{false}, \text{true}\}^m$, and user weights $\tilde{w} = (\tilde{w}_0, \dots, \tilde{w}_{m-1})$ with $\tilde{w}_j \ge 0$ finite:

1. **Effective weights** (ignoring constant columns):
   $$
   w_j = \begin{cases}
   0, & c_j = \text{true}, \\
   \dfrac{\tilde{w}_j}{\sum_{k : \neg c_k} \tilde{w}_k}, & c_j = \text{false}.
   \end{cases}
   $$
2. **Observed ideal points** (since $Z$ is already benefit-oriented):
   $$
   z_j^+ = \max_{0 \le i < n} z_{ij}, \qquad z_j^- = \min_{0 \le i < n} z_{ij}.
   $$
   (For outputs of `mcdm.normalize`, every varying column satisfies $z_j^+ = 1$ and $z_j^- = 0$.)
3. **Weighted Euclidean distances:**
   $$
   D_i^+ = \sqrt{\sum_{j=0}^{m-1} \left[ w_j (z_j^+ - z_{ij}) \right]^2}, \qquad
   D_i^- = \sqrt{\sum_{j=0}^{m-1} \left[ w_j (z_{ij} - z_j^-) \right]^2}.
   $$
4. **Relative closeness (score):**
   $$
   C_i = \frac{D_i^-}{D_i^+ + D_i^-} \in [0, 1].
   $$
5. **Competition ranking with non-chaining tolerance:**
   - Sort indices $\pi$ in **exact** descending order of unrounded $C_i$.
   - Initialize `leader = 0`. For each position $k = 0, \dots, n - 1$:
     - If $C_{\pi[\text{leader}]} - C_{\pi[k]} > 10^{-12}$, update `leader = k`.
     - Assign `ranks[π[k]] = leader + 1`.
   - Output `ranks` in original input row order.

## 3. Symbol Definitions

| Symbol | Code | Meaning |
|---|---|---|
| $z_{ij}$ | `m.values[i * cols + j]` | Normalized entry in $[0, 1]$ |
| $\tilde{w}_j$ | `weights[j]` | Raw caller-supplied non-negative weight |
| $w_j$ | `result.weights[j]` | Effective normalized weight (constant columns = `0.0`) |
| $z_j^+, z_j^-$ | `hi[j], lo[j]` | Observed column maximum and minimum |
| $D_i^+, D_i^-$ | `d_plus[i], d_minus[i]` | Distance to positive and negative ideal points |
| $C_i$ | `scores[i]` | Relative closeness score in $[0, 1]$ |
| `ranks[i]` | `ranks[i]` | 1-based competition rank (e.g., `1, 1, 3`) |

## 4. Algorithm Flow

1. `checked_bounds(m)`: validate shape, $[0, 1]$ bounds, finiteness, compute `lo[j]` / `hi[j]`, and check `constant[j] == (lo[j] == hi[j])`.
2. `effective_weights(m, weights)`: validate length, finiteness, non-negativity, find largest active weight `peak`, divide active weights by `peak`, sum via Neumaier compensation, and normalize.
3. For each row $i$ (single pass in the normal case):
   - Accumulate `sp = Σ (w_j (hi_j - x))^2` and `sm = Σ (w_j (x - lo_j))^2` with Neumaier compensation while tracking `peak_p` and `peak_m`.
   - If `peak_p == 0.0`, set `dp = 0.0`; else if `peak_p < 2^-450`, recompute `dp` via `rescaled_distance` (multiplying weighted gaps by `2^600` and scaling the root by `2^-600`); else `dp = sqrt(sp.hi + sp.lo)`. Same for `dm`.
   - Reject `denom = dp + dm <= 0.0` or non-finite (`NumericFailure`).
   - Store `dp`, `dm`, and `dm / denom`.
4. Compute `competition_ranks(scores)`.

## 5. Inputs and Outputs

- **Inputs:** `NormalizedMatrix`, `weights: Vec<f64>`
- **Output:** `TopsisResult { weights: Vec<f64>, d_plus: Vec<f64>, d_minus: Vec<f64>, scores: Vec<f64>, ranks: Vec<u64> }`
- **Errors (`TopsisError`):** `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.

## 6. Time Complexity

$O(n m + n \log n)$: $O(n m)$ for bounds checking and row distances, plus $O(n \log n)$ for sorting scores.

## 7. Space Complexity

$O(n + m)$ beyond the input matrix.

## 8. Boundary Conditions

- **Scale-invariant weights:** Scaling all active weights by a positive constant (including `[1e308, 1e308]` or `[1e-300, 1e-300]`) leaves results unchanged because weights are divided by `peak` before summing.
- **Constant columns with positive caller weight:** Caller weight on a constant column is ignored (`effective_weight = 0.0`).
- **All-zero active weights:** Fails with `TopsisError.InvalidWeights` even if a constant column had a non-zero caller weight.
- **Duplicate alternatives:** Receive identical `d_plus`, `d_minus`, `scores`, and `ranks`.
- **Single-criterion matrices:** Work identically ($D_i^+ = 1 - z_{i0}$, $D_i^- = z_{i0}$, $C_i = z_{i0}$).
- **Non-chaining ties:** Grouping compares strictly against `scores[order[leader]]`, never against the previous adjacent item, preventing transitive chaining across a sequence of `7e-13` steps.

## 9. Numerical Stability

- **No tolerance in the comparator:** Both sorting branches use exact comparisons (`>`, `<`, `==`), preserving strict weak ordering over finite `f64` scores.
- **Adaptive ranking sort (`O(1)` auxiliary space):** Before sorting index vector `order = 0..n`, `classify_sort_mode` scans adjacent descending violations $V = \sum_{i=1}^{n-1} \mathbf{1}[C_{i-1} < C_i]$ with exact integer limit $\lfloor (n - 1) / 20 \rfloor$ ($5\%$ adjacent violation rate) and early exit:
  - $V = 0$ (already non-increasing): skip sorting; `order` is already valid for finite scores.
  - $0 < V \le \lfloor (n - 1) / 20 \rfloor$: use `order.sort_by` (preserves fast behavior on nearly descending and block-ordered inputs).
  - $V > \lfloor (n - 1) / 20 \rfloor$: stop scanning immediately and use `order.sort_unstable_by`.
  Because tied scores receive identical competition ranks via the non-chaining `leader` rule and results are written back by original index `order[k]`, all three paths produce identical `ranks` for every valid finite input.
- **No overflow for normal weights:** Because $w_j \in [0, 1]$ and $z_j^+ - z_{ij} \in [0, 1]$, every weighted gap is at most `1.0` and squared sums cannot overflow `f64`.
- **Underflow guard:** Only rows whose largest weighted gap falls below $2^{-450}$ trigger the cold `rescaled_distance` path ($2^{600}$ up-scale, $2^{-600}$ down-scale).
- **Binary floating-point tie boundary note:** In IEEE-754 `f64`, expressions like `0.5 - (0.5 - 1e-12)` evaluate to approximately `1.0000889e-12 > 1e-12`, so the exact threshold applies to the rounded `f64` scores actually produced.

## 10. Reproducible Example

Hand-worked two-alternative test (`packages/mcdm/topsis_tests.blood`):

- Normalized rows: `(0.0, 1.0)` and `(1.0, 0.0)` with weights `(0.7, 0.3)`
- Row 0: $D_0^+ = 0.7$, $D_0^- = 0.3$, $C_0 = 0.3$ (rank 2)
- Row 1: $D_1^+ = 0.3$, $D_1^- = 0.7$, $C_1 = 0.7$ (rank 1)

## 11. Scope and Limitations

- **Adopted variant:** Min-max normalized TOPSIS with observed-extrema ideal points and Euclidean ($L_2$) distance. Results may differ from implementations that use vector ($L_2$) normalization or fixed external target points.
- **Rank reversal:** Because ideal points are defined by observed column extrema, adding or deleting alternatives can change existing rankings.
- **Not supported in v0.1.0:** Fuzzy TOPSIS, interval TOPSIS, or alternative distance metrics ($L_1$, $L_\infty$, Mahalanobis).

## 12. References

1. Hwang, C.-L., & Yoon, K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Lecture Notes in Economics and Mathematical Systems, Vol. 186. Springer-Verlag. DOI: [10.1007/978-3-642-48318-9](https://doi.org/10.1007/978-3-642-48318-9)
2. Neumaier, A. (1974). Rundungsfehleranalyse einiger Verfahren zur Summation endlicher Summen. *Zeitschrift für Angewandte Mathematik und Mechanik*, 54(1), 39–51. DOI: [10.1002/zamm.19740540106](https://doi.org/10.1002/zamm.19740540106)
