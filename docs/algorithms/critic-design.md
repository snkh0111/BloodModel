# CRITIC weighting design

[简体中文](critic-design.zh-CN.md) · [Reference](../../validation/critic_reference.py) · [Tests](../../validation/test_critic_reference.py)

Available on the development branch in [critic.blood](../../packages/mcdm/critic.blood). The v0.2.0 release tag does not include CRITIC. The [Playground](../../playground/README.md) runs CRITIC-TOPSIS through WebAssembly and can generate a standalone project pinned to commit `e66a9698ff6374c413035d805d7ad0b71e698b60` with `rev` for reproduction.

## Definition

Diakoulaki, Mavrotas and Papayannakis (1995), [Determining objective weights in multiple criteria problems: The CRITIC method](https://doi.org/10.1016/0305-0548%2894%2900059-H), *Computers & Operations Research* 22(7), 763–770.

Apply [direction-aware normalization](normalization.md) once. For each nonconstant column of the resulting matrix, center its values to form $x_j$. Let $n$ be the row count and $A$ the set of nonconstant columns. Use signed Pearson correlations.

$$
s_j = x_j^T x_j, \quad \sigma_j = \sqrt{s_j/n}, \quad
r_{jk} = \frac{x_j^T x_k}{\sqrt{s_j s_k}}
$$

$$
D_j = \sum_{k\in A, k\ne j}(1-r_{jk}), \quad C_j=\sigma_j D_j, \quad
w_j = C_j / \sum_{k\in A} C_k
$$

Population standard deviations fix the reported scale. Sample deviations multiply every information score by the same factor, leaving weights unchanged. Opposite columns contribute 2 to conflict. A duplicate contributes zero to its pair but still interacts with other columns. No automatic deduplication.

## Blood API

- `critic_weights(NormalizedMatrix) -> CriticWeights` returns vectors `sigma`, `conflict`, `information`, `weights` in original column order. Reuse `checked_bounds` and propagate `TopsisError` for invalid shape, mask or values.
- `critic_topsis(DecisionMatrix) -> CriticTopsisResult` returns the normalized matrix, CRITIC diagnostics and existing `TopsisResult`. Propagate normalization errors. Pass the weights to existing TOPSIS without changing its tie rules.
- Project conventions: constant columns contribute zero to all four vectors. Raw all-constant input retains `MatrixError.NoVariation`. Direct normalized input with no active column returns `CriticError.NoVariation`. A sole active column gets weight 1 with zero conflict and information. Multiple active columns with zero total information return `CriticError.NoConflict`. Never substitute uniform weights.

## Independent checks

Run from the repository root with Python 3 and no third-party dependencies.

```sh
python validation/critic_reference.py
python validation/test_critic_reference.py -v
```

For [equipment](../../validation/case.csv), the normalized rows are (0, 1), (0.5, 0.25), (1, 0). Both conflicts equal 1.960768922831. The shared factor cancels, giving performance weight $6/(6+\sqrt{39})$ and cost weight 0.510004003203. Two criteria alone cannot test the influence of differing conflicts. The additional rows (0, 0, 1), (1, 1, 0) yield conflicts (2, 2, 4) and weights (0.25, 0.25, 0.5).

The small-case oracle accepts oriented rows, infers constants and computes centered products as exact fractions. For positive dot product $d$ and $P=s_js_k$, it uses $(P-d^2)/(\sqrt{P}(\sqrt{P}+d))$ to retain tiny gaps. Roots and weights use 80-digit Decimal arithmetic. Fraction storage and bit costs make this unsuitable for timing production workloads.

## Native example and verification

Use in a Blood function with the mcdm dependency and MatrixError, TopsisError and CriticError in its failure set.

```blood
let r = mcdm.critic_topsis(mcdm.DecisionMatrix {
    rows: 3, cols: 2, directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
})?
assert r.evaluation.ranks == [1, 3, 2]
assert r.critic.weights[1] > r.critic.weights[0]
```

The native path rescales each column by its range before centering and uses compensated sums for half the squared distance between centered unit vectors. Below a gap of 1e-8 it centers the column difference directly and recovers the norm change from the difference of squared norms. This switches formulas only. Weights use scaled ranges and conflicts so a diagnostic rounding to zero need not erase the weight. Distinct scaled columns with an unrepresentable zero gap raise TopsisError.NumericFailure. Differences already lost in f64 scaling cannot be recovered.

For $m$ columns and $a$ active columns, weighting takes $O(nm+na^2)$ time and $O(m)$ auxiliary space. The combined call also stores the normalized matrix and TOPSIS outputs and performs ranking. Run 25 VM/native comparisons and benchmark weighting and full evaluation separately at 1000×10 and 50×200. The oracle rounds reference weights to f64 at the independent Decimal TOPSIS boundary. Ranks must match exactly.

```sh
python validation/compare_critic.py
blood bench -k critic bench/mcdm_bench
```
