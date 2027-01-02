# AHP weights and AHP-TOPSIS

[简体中文](ahp.zh-CN.md) · [Blood source](../../packages/mcdm/ahp.blood) · [Procurement example](../../examples/ahp_procurement/main.blood)

AHP and CRITIC are native features on `main`. Neither is in the v0.2.0 tag. The experimental WebAssembly ABI/Browser SDK exposes `ahp_weights` and `ahp_topsis` as additive operations 8 and 9, and the [Playground](../../playground/README.md) runs AHP-TOPSIS (1–15 criteria), exports the judgment matrix, raw vs effective weights and consistency diagnostics as CSV/TSV, and generates a standalone project pinned to commit `f811b64048c1ef4c9800882c3b00513b4f4d41a2` with `rev` for reproduction. The Analytic Hierarchy Process here compares criteria under one goal. TOPSIS then ranks alternatives measured on those criteria.

## Equipment procurement

Run `blood run ahp_procurement.main`. This synthetic example values reliability (uptime) most. Higher performance and uptime are desirable, as are lower purchase price and daily energy use. Keep this column order on both axes of the judgment matrix.

| Model | Performance ↑ | Price (kUSD) ↓ | Uptime (%) ↑ | kWh/day ↓ | Score | Rank |
|---|---:|---:|---:|---:|---:|---:|
| A | 87 | 36 | 99.4 | 9 | 0.505019383 | 3 |
| B | 94 | 47 | 99.7 | 11 | 0.721362081 | 2 |
| C | 81 | 32 | 98.9 | 7 | 0.219992377 | 4 |
| D | 90 | 43 | 99.9 | 10 | 0.782424441 | 1 |

$$
A=\begin{pmatrix}
1&2&1/2&5\\
1/2&1&1/3&2\\
2&3&1&7\\
1/5&1/2&1/7&1
\end{pmatrix}
$$

Entry $a_{ij}$ gives the importance of criterion $i$ relative to $j$. The panel rates uptime three times as important as price. Price still has a positive weight even though cheaper equipment scores higher. On Saaty's scale, 1 means equal importance, 3 moderate, 5 strong, 7 very strong and 9 extreme. Use even numbers for intermediate judgments, reciprocals in reverse and ones on the diagonal.

| Method | Performance | Price | Uptime | Energy |
|---|---:|---:|---:|---:|
| Principal right eigenvector | 0.290786737 | 0.147305614 | 0.494805871 | 0.067101778 |
| Row geometric mean | 0.290548822 | 0.147637372 | 0.494639667 | 0.067174139 |

The principal solution converges in 14 matrix products with $\lambda_{\max}=4.017754735$, CI 0.005918245, RI 0.89 and CR 0.006649713 (Passed). D wins despite B's higher performance because D has the highest uptime and beats B on both costs. All four columns vary, so TOPSIS uses the principal weights unchanged up to rounding.

Change only the performance-to-energy judgment from 5 to 1/9 and its reciprocal from 1/5 to 9. The matrix remains reciprocal. The indirect ratio through price is $2\times2=4$, far from 1/9. The solver converges in 57 products but reports $\lambda_{\max}=5.860640212$, CI 0.620213404 and CR 0.696868993 (Failed). Revisit these comparisons with the panel before ranking. A low CR cannot establish that the panel shares the buyer's priorities or that the ranking is robust to changes in alternatives.

## Input and numerical contract

`validate_judgment(JudgmentMatrix)` checks `size: u64` in 1–15 before squaring (`InvalidSize`), then exactly $n^2$ row-major `values: Vec<f64>` (`InvalidShape`). Values must be finite and strictly positive. Diagonal and reciprocal tests require $|a_{ii}-1|\le10^{-12}$ and $|a_{ij}a_{ji}-1|\le10^{-12}$. Reject obviously oversized pairs before multiplication to prevent overflow. `AhpError` variants `NonFinite`, `NonPositive`, `InvalidDiagonal` and `NonReciprocal` include zero-based row and column. Continuous ratios are allowed. Inputs are never repaired.

`ahp_weights(A)` calls `ahp_weights_with(A, 1e-14, 10000, 0.10)`. Supply finite tolerance in $(0,1)$, a positive iteration limit and a finite positive CR threshold (`InvalidTolerance`, `InvalidIterationLimit`, `InvalidThreshold`). The target is $Aw=\lambda_{\max}w$, $w_i>0$, $\sum_i w_i=1$. Start uniformly and compute

$$
y=Aw,\qquad \lambda=\sum_i y_i,\qquad
d=\max_i |y_i/\lambda-w_i|,\qquad
r=\max_i \frac{|y_i/w_i-\lambda|}{\lambda}.
$$

Return the current $w$ only when both step $d$ and componentwise relative residual $r$ meet tolerance. `AhpResult` exposes `weights`, `lambda_max`, `iterations`, `residual` ($r$) and the three consistency fields below. Otherwise replace $w$ by $y/\lambda$. Compensated sums reduce roundoff. If the aggregate overflows, normalize by the largest row product first and continue. Unrepresentable positive weights or invalid row products raise `NumericFailure`. Exhaustion raises `NonConvergence` without a fallback.

`ahp_geometric_weights(A)` returns `Vec<f64>` via row geometric means (RGMM), with no eigenvalue or CR. The log shift avoids large products and exponential overflow.

$$
g_i=\left(\prod_j a_{ij}\right)^{1/n},\quad
u_i=\frac1n\sum_j\log a_{ij},\quad
w_i=\frac{\exp(u_i-\max_k u_k)}{\sum_j\exp(u_j-\max_k u_k)}.
$$

For $a_{ij}=p_i/p_j$ both methods recover $p/\sum_i p_i$ and $\lambda_{\max}=n$. For inconsistent judgments, RGMM fits log ratios by least squares and can differ from the eigenvector, as above. With $k$ products the principal method costs $O(kn^2)$ time, RGMM $O(n^2)$. Both use $O(n)$ extra space beyond the input.

## Consistency and ranking

`consistency_index` is $\mathrm{CI}=(\lambda_{\max}-n)/(n-1)$ for $n>1$, zero by convention at 1. A negative difference within $32n\,2^{-52}$ rounds to zero for CI only. A larger deficit raises `NumericFailure`, even if approximate reciprocity passed validation. `consistency_ratio` is $\mathrm{CR}=\mathrm{CI}/\mathrm{RI}(n)$ for $n\ge3$. At orders 1 and 2 it is `None` with `status` set to `NotApplicable`.

The random index estimates mean CI under random scale judgments. All entries come from Saaty (2013), Table 4. The accompanying text mentions orders through 10, but the printed table extends to 15. There is no extrapolation.

| n | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RI | 0 | 0 | 0.52 | 0.89 | 1.11 | 1.25 | 1.35 | 1.40 | 1.45 | 1.49 | 1.52 | 1.54 | 1.56 | 1.58 | 1.59 |

`status` is `Passed` strictly below the threshold and `Failed` at or above it. The library default of 0.10 is a screening choice. Saaty (2013) recommends CR below 0.05 for order 3, below 0.09 for 4 and roughly 0.10 for larger matrices. For a stricter policy inspect `ahp_weights_with` before ranking. The base solver returns diagnostics even on failure of this check.

`ahp_topsis(decision, judgments)` requires the original column count (`CriteriaMismatch`) and blocks `Failed` with `Inconsistent`. `AhpTopsisResult` keeps `normalized` and `ahp` intact. `evaluation.weights` zeros constants and divides active weights by their sum. All-constant data raise `MatrixError.NoVariation`. Other `MatrixError` and `TopsisError` failures propagate. For $m$ alternatives, [normalization](normalization.md) and [TOPSIS](topsis.md) add $O(mn+m\log m)$ time including ranking and $O(mn)$ storage including normalized data. Scores $D^-/(D^++D^-)$ retain the existing competition tie rule.

## Reproduction

Use Blood 0.0.23 from the repository root and activate an isolated Python environment first. The [reference](../../validation/ahp_reference.py) uses high-precision eigendecomposition.

The oracle solves a diagonally similar matrix with `mpmath.eig` at 95 decimal digits (180 for selected difficult cases). It computes RGMM directly from products. Seed 20261228 generates 105 matrices, augmented by 13 permutations, one extreme ratio and two threshold cases. Both engines check $|x-x_{ref}|\le 10^{-12}+10^{-10}|x_{ref}|$ and exact ranks. Native output also allows the residual to be recomputed from the returned weights and eigenvalue.

```sh
blood run ahp_procurement.main
blood test --engine vm
blood test
python -m pip install mpmath==1.3.0
python validation/test_ahp_reference.py
python validation/compare_ahp.py
blood bench -k ahp --samples 5 --warmup-ms 20 --min-ms 50 bench/mcdm_bench
```

[Benchmarks](../../bench/mcdm_bench/ahp.blood) start from $a_{ij}=(i+1)/(j+1)$ with zero-based indices. The perturbed case sets both entries of pair (0,1) to 1. All runs converge under the default policy. Consistent cases take two products. RGMM and full evaluation use the perturbed matrix. The latter includes normalization and ranking of 1,000 synthetic rows.

Local medians in ns per call, Blood 0.0.23 `-O3`, Windows 11 build 26300, Ryzen 9 8945HX. These five-sample measurements illustrate this workload only. Peak process RSS was 3.8 MiB for weighting and 4.0–4.3 MiB for full evaluation.

| n | Consistent | Perturbed | Perturbed products | Perturbed CR | RGMM | Full |
|---|---:|---:|---:|---:|---:|---:|
| 3 | 113.8 | 561.9 | 17 | 0.051559 | 158.7 | 71811 |
| 5 | 206.8 | 951.3 | 16 | 0.013202 | 310.2 | 72065 |
| 10 | 578.2 | 2821.7 | 14 | 0.002959 | 1184.4 | 126641 |
| 15 | 1071.6 | 4164.9 | 12 | 0.001293 | 2277.6 | 134398 |

## References

- T. L. Saaty (1977), [A scaling method for priorities in hierarchical structures](https://www.sciencedirect.com/science/article/pii/0022249677900335), *Journal of Mathematical Psychology* 15, 234–281.
- G. Crawford and C. Williams (1985), [A note on the analysis of subjective judgment matrices](https://www.sciencedirect.com/science/article/pii/0022249685900021), *Journal of Mathematical Psychology* 29, 387–405.
- T. L. Saaty (2013), [On the Measurement of Intangibles](https://www.decisionlens.com/hubfs/Assets/Content/AHP/Saaty-On-the-Measurement-of-Intangibles.pdf#page=9), *Notices of the AMS* 60(2), Table 4, p. 200.
