# CRITIC 赋权设计

[English](critic-design.md) · [参考程序](../../validation/critic_reference.py) · [测试](../../validation/test_critic_reference.py)

[原生实现](../../packages/mcdm/critic.blood)已在开发分支提供。v0.2.0 发布标签暂不包含 CRITIC。在线 [Playground](../../playground/README.md) 已通过 WebAssembly 运行 CRITIC-TOPSIS，并可生成以 `rev` 固定到提交 `e66a9698ff6374c413035d805d7ad0b71e698b60` 的独立工程用于复算。

## 数学定义

Diakoulaki、Mavrotas 和 Papayannakis 在 [1995 年的原论文](https://doi.org/10.1016/0305-0548%2894%2900059-H) 中提出用指标的对比强度和冲突性赋权。这里沿用项目的[效益型与成本型标准化](normalization.md)，只转换一次指标方向。

设有 $n$ 行，$A$ 为非常数列集合，$x_j$ 为第 $j$ 列减去列均值后的向量。采用总体标准差和保留正负号的 Pearson 相关系数。

$$
s_j=x_j^T x_j,\quad \sigma_j=\sqrt{s_j/n},\quad
r_{jk}=\frac{x_j^T x_k}{\sqrt{s_j s_k}}
$$

$$
D_j=\sum_{k\in A,k\ne j}(1-r_{jk}),\quad C_j=\sigma_j D_j,\quad
w_j=C_j/\sum_{k\in A} C_k
$$

改用样本标准差只会让各列信息量乘上相同系数，不改变最终权重。完全负相关的两列贡献 2，完全正相关贡献 0。重复列仍会参与和其他列的计算，不自动去重。

## 原生接口与边界

- `critic_weights(NormalizedMatrix) -> CriticWeights` 按原列序返回标准差、冲突度、信息量和权重四个向量，字段为 `sigma`、`conflict`、`information`、`weights`。复用 `checked_bounds` 和现有 `TopsisError` 检查形状、常数掩码和值域。
- `critic_topsis(DecisionMatrix) -> CriticTopsisResult` 返回标准化矩阵、赋权诊断及现有 `TopsisResult`。沿用原有标准化错误与并列排名规则。
- 项目约定常数列的四项输出都为零。原始矩阵全部为常数时沿用 `MatrixError.NoVariation`。直接传入的标准化矩阵若没有有效列，返回 `CriticError.NoVariation`。只有一个有效指标时权重为 1，冲突度和信息量仍为零。多个有效指标总信息量为零时返回 `CriticError.NoConflict`，不自动改用等权。

## 从仓库根目录复算

```sh
python validation/critic_reference.py
python validation/test_critic_reference.py -v
```

[设备案例](../../validation/case.csv)标准化后为 (0, 1)、(0.5, 0.25)、(1, 0)。两列冲突度都是 1.960768922831，约分后性能权重为 $6/(6+\sqrt{39})$，约 0.489995996797，成本权重约 0.510004003203。两列案例无法检验不同冲突度对权重的影响，因此另测两行三列 (0, 0, 1)、(1, 1, 0)，冲突度应为 (2, 2, 4)，权重应为 (0.25, 0.25, 0.5)。

参考程序仅依赖 Python 标准库。输入为已统一方向的行数据，程序自行识别常数列。用有理数精确计算中心化内积。当内积 $d>0$ 且 $P=s_js_k$ 时，用 $(P-d^2)/(\sqrt{P}(\sqrt{P}+d))$ 避免接近完全正相关时的消减误差。开方和赋权使用 80 位 Decimal。该实现面向小规模对照，有理数的存储和运算成本不适合作为生产跑分依据。

## 原生实现与复算

在已有 mcdm 依赖且能传播 MatrixError、TopsisError 和 CriticError 的 Blood 函数中调用：

```blood
let r = mcdm.critic_topsis(mcdm.DecisionMatrix {
    rows: 3, cols: 2, directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
})?
assert r.evaluation.ranks == [1, 3, 2]
assert r.critic.weights[1] > r.critic.weights[0]
```

原生实现先按各列极差缩放再中心化，用补偿求和计算单位向量差的平方和的一半。冲突度小于 1e-8 时，先计算两列之差再中心化，并用平方范数之差恢复范数变化。该阈值只切换数值公式，不把微小冲突当作零。计算权重时先按最大极差和最大冲突度缩放，极小标准差或信息量即使向下舍入为零也不直接作为权重。若不同的缩放列产生不可表示的零冲突则返回 TopsisError.NumericFailure。若输入经 f64 缩放后已经相同，则无法恢复原有差异。

指标总数为 $m$、有效指标数为 $a$ 时，赋权耗时 $O(nm+na^2)$，辅助空间 $O(m)$。组合接口另需保存标准化矩阵、距离、得分及名次，并执行 TOPSIS 排序。下列命令分别核对 25 组 VM 与原生结果、测量 1000×10 和 50×200 的单独赋权及完整评价。参考权重先舍入到 f64 再交给独立 Decimal TOPSIS 实现。名次逐项精确对照。

```sh
python validation/compare_critic.py
blood bench -k critic bench/mcdm_bench
```
