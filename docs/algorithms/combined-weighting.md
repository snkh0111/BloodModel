# Combined weighting and combined TOPSIS

[简体中文](combined-weighting.zh-CN.md) · [Blood source](../../packages/mcdm/combined.blood) · [Tests](../../packages/mcdm/combined_tests.blood) · [Procurement example](../../examples/combined_procurement/main.blood)

Combined weighting is a native capability on the development branch `main`. It is **not** in the v0.2.0 tag, the Playground or the WebAssembly ABI. All functions are pure native Blood and do not depend on a decision matrix except `combined_topsis`.

## Weight sources and coefficients

`WeightMatrix { sources, criteria, values }` stores $K$ weight vectors of length $M$ in row-major order. Row $k$ is one source (manual weights, equal weights, `EntropyWeights`, `CriticWeights`, an `AhpResult` weight vector or any other legal vector). Column $j$ refers to the same criterion in every source. Sources are never reordered, and the output keeps the original criterion order.

Four objects are kept distinct:

| Object | Field | Meaning |
|---|---|---|
| Input weights | `WeightMatrix.values` | caller-supplied non-negative finite rows $w_{kj}$ |
| Normalized source rows | `CombinedWeights.normalized` | $\tilde w_{kj}=w_{kj}/\sum_{l\in A}w_{kl}$ over the evaluated criteria $A$ |
| Normalized coefficients | `CombinedWeights.coefficients` | $\alpha_k=c_k/\sum_l c_l$ with $\sum_k\alpha_k=1$ |
| Combined weights | `CombinedWeights.weights` | $w_j$ over all $M$ original columns |
| TOPSIS effective weights | `CombinedTopsisResult.evaluation.weights` | constants zeroed, active weights scaled by existing TOPSIS rules |

Every source must pass structural validation before any mathematics: `sources >= 1`, `criteria >= 1`, exactly $K\times M$ values, every value finite and non-negative. Structural checks apply to **all** rows, including rows whose coefficient is zero.

Coefficients $c_k$ must be finite and non-negative with a positive sum. The implementation normalizes them by scaling by the largest coefficient and compensating the sum, so `[2, 3, 5]` becomes `[0.2, 0.3, 0.5]` and `[1e308, 1e308]` becomes `[0.5, 0.5]` without overflow. A strictly positive coefficient that rounds to zero after binary64 normalization (for example `[1e308, 1e-308]`) is rejected with `UnrepresentableCoefficient`, because silently dropping that source would change the model.

`combine_weights_alpha(sources, alpha)` is a two-source linear shortcut. It requires exactly two sources (`SourceCount`) and $\alpha\in[0,1]$ finite (`InvalidAlpha`). $\alpha$ is the share of the first source; the coefficients are `[alpha, 1 - alpha]`.

## Linear combination (weighted arithmetic pooling)

For each participating source $k$ (that is, $\alpha_k>0$), normalize its weights over the evaluated criteria $A$:

$$
\tilde w_{kj}=\frac{w_{kj}}{\sum_{l\in A}w_{kl}},\qquad
w_j=\sum_k \alpha_k\tilde w_{kj}\quad(j\in A),\qquad w_j=0\quad(j\notin A).
$$

With $\alpha_k\ge 0$ and $\sum_k\alpha_k=1$ this is a convex combination of normalized weight vectors. Consequently $w_j\ge 0$, $\sum_j w_j\approx 1$, $w_j$ lies inside the per-criterion interval spanned by the normalized source weights, identical sources are idempotent, multiplying one whole source row by any positive factor changes nothing, and splitting one source into copies whose coefficients sum to the original share changes nothing. The result is not renormalized after summing, which preserves the convex-hull property. Linear pooling allows compensation between criteria: a low weight on one criterion can be offset by high weights elsewhere.

`combine_weights_alpha` returns the exact endpoint weights at $\alpha=0$ and $\alpha=1$. A single source returns its normalized row.

## Weighted geometric combination (logarithmic pooling)

For participating sources, let $\tilde\ell_{kj}=\log\tilde w_{kj}$ be the log normalized source weight. The weighted geometric combination is

$$
g_j=\prod_k \tilde w_{kj}^{\alpha_k},\qquad
w_j=\frac{g_j}{\sum_l g_l},\qquad
L_j=\sum_k \alpha_k\log\tilde w_{kj},\qquad
w_j=\frac{\exp(L_j-M)}{\sum_l \exp(L_l-M)},\quad M=\max_l L_l.
$$

This is weighted geometric pooling, also called logarithmic pooling in the probabilistic opinion-pooling literature (Genest and Zidek, 1986); for ratio judgments, see also Aczél and Saaty (1983). It encodes multiplicative proportional trade-offs rather than additive compensation, so it behaves differently from linear pooling and is **not** claimed to be universally better. Coefficients remain modeling assumptions.

### Zero weights and zero coefficients

Geometric pooling is sensitive to zero weights. The implementation applies these rules:

1. A source with $\alpha_k=0$ is ignored completely. It never forms $0^0$, never enters $\log$, never creates or removes support, and does not need a positive effective weight sum.
2. For a criterion $j$, a participating source ($\alpha_k>0$) with raw weight $w_{kj}=0$ contributes a true zero factor: $g_j=0$ and $w_j=0$. `log(0)` is never evaluated.
3. Criterion $j$ has **common support** only when every participating source has a strictly positive raw weight there. If no active criterion has common support, the call fails with `NoCommonSupport`. Uniform weights are never substituted.
4. No epsilon is added to any weight.
5. To distinguish a true zero from floating-point underflow, log normalized weights are computed from the raw rows. If `raw / peak` underflows to zero while the raw weight is still positive, the implementation falls back to `ln(raw) - ln(peak) - ln(sum_scaled)`. For example, rows `[5e-324, 1e300]` and `[1e300, 5e-324]` contain positive weights where an intermediate binary64 normalization would round both tiny entries to zero; geometric pooling still yields `[0.5, 0.5]` instead of `NoCommonSupport`.
6. A supported criterion can still round to zero in the final binary64 vector when its mathematical share lies below the smallest subnormal number and the normalization sum is larger than one. That is ordinary rounding of a positive weight, not a support failure, and it does not raise `NoCommonSupport`. The reported diagnostic row `CombinedWeights.normalized` may show `0.0` in such extreme cases even though the log-space calculation kept the positive contribution.

## Combined TOPSIS and constant criteria

`combined_topsis(decision, sources, method, coefficients)` processes a decision matrix in this fixed order:

1. Validate and direction-aware min-max normalize the raw matrix (`MatrixError`; all-constant data raise `NoVariation`).
2. Validate the weight matrix structure and coefficients (`WeightingError`), then require `sources.criteria == decision.cols` (`CriteriaMismatch`).
3. Determine active criteria from the constant mask: $A=\{j:\text{column }j\text{ is not constant}\}$.
4. For every participating source, mask constant columns and renormalize that source independently over $A$; a participating source with zero effective sum fails with `ZeroSourceSum { source }`.
5. Aggregate the renormalized sources with the selected method and normalized coefficients.
6. Run the existing TOPSIS with the combined weights and reuse its ranking and failure rules.

Masking is deliberately done **per source before aggregation**. Aggregating first and masking afterwards would reweight the sources and silently change the specified contribution shares. For example, with sources `[0.7, 0.2, 0.1]` and `[0.2, 0.5, 0.3]` where the middle column is constant, equal coefficients give active weights `[0.6375, 0, 0.3625]`; aggregate-then-mask would produce about `[0.6923, 0, 0.3077]`.

`CombinedTopsisResult` exposes `normalized` (`NormalizedMatrix`), `combined.coefficients`, `combined.normalized`, `combined.weights`, `evaluation.weights` (TOPSIS effective weights), `evaluation.d_plus`, `evaluation.d_minus`, `evaluation.scores` and `evaluation.ranks`. Scores and ranks use the existing $D^-/(D^++D^-)$ formula and the exact descending order with non-chaining `1e-12` competition ties.

## AHP consistency responsibility

The generic `WeightMatrix` contains plain `Vec<f64>` rows and cannot know whether a vector came from AHP, entropy, CRITIC or manual input. Passing an AHP vector through the generic interface does **not** imply any consistency check.

Use `ahp_checked_weights(result)` when using `AhpResult` as a source. It rejects `ConsistencyStatus.Failed` with `AhpError.Inconsistent`, accepts `Passed`, and accepts `NotApplicable` for orders 1 and 2 by the existing AHP convention. It returns a copy of the weights and never repairs an inconsistent judgment matrix. The official combined procurement example calls this helper and preserves the diagnostics printed from the original `AhpResult`. Callers who copy weight vectors into a generic `WeightMatrix` themselves are responsible for checking consistency first.

## API and errors

```blood
pub fn combine_weights(sources: WeightMatrix, method: AggregationMethod,
    coefficients: Vec<f64>) -> CombinedWeights fails { WeightingError }
pub fn combine_weights_linear(sources: WeightMatrix, coefficients: Vec<f64>) -> CombinedWeights fails { WeightingError }
pub fn combine_weights_geometric(sources: WeightMatrix, coefficients: Vec<f64>) -> CombinedWeights fails { WeightingError }
pub fn combine_weights_alpha(sources: WeightMatrix, alpha: f64) -> CombinedWeights fails { WeightingError }
pub fn ahp_checked_weights(r: AhpResult) -> Vec<f64> fails { AhpError }
pub fn combined_topsis(m: DecisionMatrix, sources: WeightMatrix, method: AggregationMethod,
    coefficients: Vec<f64>) -> CombinedTopsisResult fails { MatrixError, WeightingError, TopsisError }
```

`AggregationMethod` is `.Linear` or `.Geometric`. `WeightingError` is a `Copy + Eq` enum:

| Variant | Condition |
|---|---|
| `NoSources`, `NoCriteria` | $K=0$ or $M=0$ |
| `ShapeMismatch` | `values.len() != K * M` (checked without overflowing the product) |
| `CriteriaMismatch` | weight matrix columns differ from decision matrix columns in `combined_topsis` |
| `CoefficientCount` | coefficient vector length differs from $K$ |
| `NonFiniteWeight { source, col }`, `NegativeWeight { source, col }` | invalid weight entry (zero-based row and column) |
| `NonFiniteCoefficient { index }`, `NegativeCoefficient { index }` | invalid coefficient entry (zero-based) |
| `ZeroCoefficientSum` | all coefficients are zero |
| `UnrepresentableCoefficient { index }` | strictly positive coefficient rounds to zero during normalization |
| `InvalidAlpha`, `SourceCount` | `combine_weights_alpha` range/non-finite alpha, or not exactly two sources |
| `ZeroSourceSum { source }` | participating source has no positive effective weight on the evaluated criteria |
| `NoCommonSupport` | geometric pooling has no criterion with common positive support |
| `NumericFailure` | non-finite or unreliable intermediate/final value |

In `combined_topsis` decision-matrix errors from normalization take precedence, followed by weight-structure errors, `CriteriaMismatch`, coefficient errors, source/support errors and existing `TopsisError` failures. Zero-coefficient rows still participate in structural validation, so a NaN, negative value or wrong length there is reported rather than ignored.

## Numerical stability and limits

- Neumaier compensated summation combines coefficients, source normalization sums and final weights.
- Coefficients and source rows are scaled by their maximum before summing, avoiding overflow even near `1e308`.
- Geometric pooling evaluates logs from raw values, uses compensated sums for $L_j$, subtracts $M=\max L_j$ before exponentiation, and counts support from raw zeros instead of rounded weights.
- No NaN sentinel and no epsilon adjustment are used. Inputs must be finite.
- Differences already lost in the binary64 input cannot be recovered. For geometric pooling, a positive weight whose normalized share rounds to zero is reported as `0.0` without being mistaken for missing support.
- Reachability limits: `combine_weights` itself is independent of a decision matrix; constant masking only exists in `combined_topsis`.

## Complexity

Let $K$ be the number of sources, $M$ the number of criteria / columns, $A\le M$ the active criteria and $n$ the number of alternatives. Linear and geometric aggregation each take $O(KM)$ time, including validation and logarithms for geometric pooling. `CombinedWeights` keeps $O(KM)$ normalized (and, for geometric, log) storage plus $O(K+M)$ vectors and coefficients. `combined_topsis` adds normalization and TOPSIS work of $O(nM+n\log n)$ time and $O(nM)$ storage for the normalized matrix and result vectors. Per-source masking is $O(KM)$ and does not change these bounds.

## Quick native usage

Inside a function whose failure set includes `WeightingError` (and `MatrixError`, `TopsisError` for combined TOPSIS):

```blood
// Combine without a decision matrix: coefficients [2, 3] normalize to [0.4, 0.6].
let sources = mcdm.WeightMatrix {
    sources: 2, criteria: 3,
    values: [0.5, 0.3, 0.2, 0.1, 0.6, 0.3]
}
let linear = mcdm.combine_weights_linear(sources, [2.0, 3.0])?
let geometric = mcdm.combine_weights_geometric(sources, [2.0, 3.0])?

// Constant columns are masked per source before aggregating, then TOPSIS ranks.
let decision = mcdm.DecisionMatrix {
    rows: 3, cols: 2, directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
}
let two = mcdm.WeightMatrix { sources: 2, criteria: 2, values: [0.7, 0.3, 0.25, 0.75] }
let result = mcdm.combined_topsis(decision, two, .Linear, [1.0, 3.0])?
assert result.evaluation.ranks.len() == 3
```

For AHP input, extract weights with `mcdm.ahp_checked_weights(mcdm.ahp_weights(judgments)?)?` and place the returned vector in a row of `WeightMatrix`.

## Teaching example: equipment procurement

Run `blood run combined_procurement.main`. The example reuses the synthetic four-device data and the consistent judgment matrix from [AHP-TOPSIS](ahp.md) without changing them. The four columns are Performance (+), Price (-, kUSD), Uptime (+, %), Energy (-, kWh/day).

Independently recomputed base weights (AHP is `Passed`, CR 0.006649713, 14 iterations):

| Method | Performance | Price | Uptime | Energy | Best device |
|---|---:|---:|---:|---:|---|
| AHP | 0.290787 | 0.147306 | 0.494806 | 0.067102 | D |
| Entropy | 0.224332 | 0.269867 | 0.217590 | 0.288210 | C |
| CRITIC | 0.251377 | 0.255325 | 0.247900 | 0.245397 | A |

Single-source TOPSIS ranks in A, B, C, D order are `[3,2,4,1]` for AHP, `[2,4,1,3]` for Entropy and `[1,4,3,2]` for CRITIC. The example prints the full fixed $\alpha$ grid $0, 0.25, 0.50, 0.75, 1$ for AHP + Entropy and AHP + CRITIC under both linear and geometric pooling. Selected results:

| Combination | Weights (Performance, Price, Uptime, Energy) | Scores A/B/C/D | Ranks A/B/C/D |
|---|---|---|---|
| AHP + Entropy, linear, $\alpha=0.5$ | 0.257559, 0.208587, 0.356198, 0.177656 | 0.527407, 0.575695, 0.383980, 0.650102 | 3, 2, 4, 1 |
| AHP + Entropy, geometric, $\alpha=0.5$ | 0.277021, 0.216254, 0.355891, 0.150835 | 0.528163, 0.592597, 0.368933, 0.658552 | 3, 2, 4, 1 |
| AHP + CRITIC, linear, $\alpha=0.5$ | 0.271082, 0.201315, 0.371353, 0.156250 | 0.523266, 0.602406, 0.356611, 0.671505 | 3, 2, 4, 1 |
| AHP + CRITIC, geometric, $\alpha=0.5$ | 0.286752, 0.205689, 0.371459, 0.136100 | 0.523126, 0.615856, 0.344515, 0.677987 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC, equal, linear | 0.255499, 0.224166, 0.320099, 0.200236 | 0.534362, 0.540672, 0.423262, 0.612946 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC, equal, geometric | 0.271003, 0.230957, 0.318782, 0.179259 | 0.535474, 0.554291, 0.411331, 0.619698 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC, `2:3:5` linear | 0.251146, 0.238084, 0.288188, 0.222582 | 0.541019, 0.507397, 0.460222, 0.577739 | 2, 3, 4, 1 |
| AHP + Entropy + CRITIC, `2:3:5` geometric | 0.261876, 0.243492, 0.286594, 0.208039 | 0.542297, 0.516860, 0.452041, 0.582332 | 2, 3, 4, 1 |

At $\alpha=0$ the Entropy endpoint ranks C first and the CRITIC endpoint ranks A first; from $\alpha=0.25$ through 1 the AHP-dominated combinations rank D first. Under the `2:3:5` coefficients, A and B swap their middle positions relative to equal coefficients. Linear and geometric weights differ even though the top device agrees here.

Coefficients are **modeling assumptions**. Without an additional optimization objective and supporting basis, $\alpha=0.5$ cannot be claimed to be optimal, and this fixed grid is not a sensitivity-analysis system. AHP weight extraction uses `ahp_checked_weights`, so an inconsistent judgment matrix stops the combined evaluation.

## Local benchmark notes

Blood 0.0.23 `-O3` on Windows 11 build 26300, AMD Ryzen 9 8945HX, 5 samples with `--warmup-ms 20 --min-ms 50`; medians in ns per call. These numbers describe only this local workload. Peak process RSS was 3.8–4.2 MiB for every benchmark.

| Combined weight calculation only | Linear (ns) | Geometric (ns) |
|---|---:|---:|
| $2\times4$ | 145.1 | 484.9 |
| $3\times10$ | 235.1 | 1143.0 |
| $5\times100$ | 2307.8 | 13148 |
| $10\times1000$ | 64711 | 348350 |

| Combination + TOPSIS with prepared sources | Linear (ns) | Geometric (ns) |
|---|---:|---:|
| $1000\times10$ | 150202 | 128912 |
| $100\times100$ | 81684 | 100209 |

| Full flow including source computation | Included methods | Linear (ns) | Geometric (ns) |
|---|---|---:|---:|
| $1000\times10$ | normalize + AHP + entropy + CRITIC + combined TOPSIS | 607888 | 587306 |
| $100\times100$ | normalize + entropy + CRITIC + equal manual source + combined TOPSIS | 2333600 | 2389925 |

The prepared-source TOPSIS rows exclude AHP, entropy and CRITIC computation; only the last table is a full AHP/entropy/CRITIC flow for 1000×10. AHP supports at most 15 criteria, so the 100×100 full flow uses an equal manual source instead.

## Reproduction

Run from the repository root with Blood 0.0.23. The independent reference needs `mpmath==1.3.0` (the same isolated environment used for AHP verification).

```sh
blood run combined_procurement.main
blood test --engine vm
blood test
python validation/test_combined_reference.py -v
python validation/compare_combined.py
blood bench bench/mcdm_bench -k combined --samples 5 --warmup-ms 20 --min-ms 50
```

[combined_reference.py](../../validation/combined_reference.py) implements linear pooling, log-space geometric pooling, per-source normalization, constant masking, combined TOPSIS and error states with high-precision mpmath arithmetic, independent of the Blood code. [test_combined_reference.py](../../validation/test_combined_reference.py) checks analytic cases and identities; [compare_combined.py](../../validation/compare_combined.py) generates fixed-seed cases and runs them on both VM and native engines with the project tolerance $|x-x_{\text{ref}}|\le10^{-12}+10^{-10}|x_{\text{ref}}|$, exact rank matches, exact structural zeros and extra relative-error and sign checks for tiny positive weights.

Seed 20261229 generates 180 cases (154 numeric, 26 error-state) spanning 1–5 sources, 2–10 criteria, 3–12 alternatives, mixed directions, constant-column positions, permutations, splits, idempotence, scaling, ties, endpoints, large/small coefficients, subnormal weights, extreme ranges and explicit error enums. Both VM and native pass 180/180; each engine performs 6,211 numerical checks and 64 ranking assertions (366 exact rank entries). Native maximum absolute error is 2.227e-16 and maximum relative error for $|x_{\text{ref}}|\ge10^{-12}$ is 7.361e-15. In the tiny-positive band $10^{-250}<x_{\text{ref}}<10^{-12}$, 174 checks all have positive actual values with relative error at most 1.08e-13 (assertion bound 1e-8); 1,336 structural-zero checks are exactly `0.0`. The reference unit suite runs 31 tests.

[Benchmarks](../../bench/mcdm_bench/combined.blood) cover linear and geometric weighting for $2\times4$, $3\times10$, $5\times100$ and $10\times1000$ weight matrices; combination plus TOPSIS for $1000\times10$ and $100\times100$ with prepared sources; and a full flow that includes the original source computations. The prepared-source and full-flow timings are named separately and must not be confused: the prepared $1000\times10$ case does not include AHP, entropy or CRITIC computation, while the full $1000\times10$ case includes AHP + entropy + CRITIC + combined TOPSIS and the full $100\times100$ case includes entropy + CRITIC + equal weights + combined TOPSIS because AHP is limited to 15 criteria.

## References

- C. Genest and J. V. Zidek (1986), [Combining Probability Distributions: A Critique and an Annotated Bibliography](https://doi.org/10.1214/ss/1177013825), *Statistical Science* 1(1), 114–135.
- J. Aczél and T. L. Saaty (1983), [Procedures for synthesizing ratio judgements](https://doi.org/10.1016/0022-2496(83)90028-7), *Journal of Mathematical Psychology* 27(1), 93–102.
- AHP consistency and Saaty scale references are listed in [AHP weights and AHP-TOPSIS](ahp.md#references).
