# CRITIC 赋权设计

[English](critic-design.md) · [参考程序](../../validation/critic_reference.py) · [测试](../../validation/test_critic_reference.py)

当前提供独立 Python 参考程序。正式 Blood 库和在线工作台还没有开放 CRITIC 接口。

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

## 拟议接口与边界

- `critic_weights(NormalizedMatrix) -> CriticWeights` 按原列序返回标准差、冲突度、信息量和权重四个向量，字段为 `sigma`、`conflict`、`information`、`weights`。复用 `checked_bounds` 和现有 `TopsisError` 检查形状、常数掩码和值域。
- `critic_topsis(DecisionMatrix) -> CriticTopsisResult` 返回标准化矩阵、赋权诊断及现有 `TopsisResult`。沿用原有标准化错误与并列排名规则。
- 项目约定常数列的四项输出都为零。原始矩阵全部为常数时沿用 `MatrixError.NoVariation`。直接传入的标准化矩阵若没有有效列，拟返回 `CriticError.NoVariation`。只有一个有效指标时权重为 1，冲突度和信息量仍为零。多个有效指标总信息量为零时拟返回 `CriticError.NoConflict`，不自动改用等权。

## 从仓库根目录复算

```sh
python validation/critic_reference.py
python validation/test_critic_reference.py -v
```

[设备案例](../../validation/case.csv)标准化后为 (0, 1)、(0.5, 0.25)、(1, 0)。两列冲突度都是 1.960768922831，约分后性能权重为 $6/(6+\sqrt{39})$，约 0.489995996797，成本权重约 0.510004003203。两列案例无法检验不同冲突度对权重的影响，因此另测两行三列 (0, 0, 1)、(1, 1, 0)，冲突度应为 (2, 2, 4)，权重应为 (0.25, 0.25, 0.5)。

参考程序仅依赖 Python 标准库。输入为已统一方向的行数据，程序自行识别常数列。用有理数精确计算中心化内积。当内积 $d>0$ 且 $P=s_js_k$ 时，用 $(P-d^2)/(\sqrt{P}(\sqrt{P}+d))$ 避免接近完全正相关时的消减误差。开方和赋权使用 80 位 Decimal。该实现面向小规模对照，有理数的存储和运算成本不适合作为生产跑分依据。

## 原生验收计划

设共有 $m$ 列、$a$ 个有效指标。目标时间复杂度为 $O(nm+na^2)$，除标准化矩阵和输出外使用 $O(m)$ 辅助空间。每对指标只计算一次，同时更新两列。评估平方前缩放、补偿求和，以及近正相关时用中心化单位向量差的平方和除以二计算冲突度。无法可靠计算时应报告数值错误。

VM 和原生引擎均须对照参考结果，覆盖近共线、极小值、掩码错误、行列置换和整表重复，并精确核对 TOPSIS 排名。分别测量高矩阵与宽矩阵的赋权和端到端耗时。AHP 单独接收互反判断矩阵，独立验证一致性。
