# AHP 赋权与 AHP-TOPSIS 综合评价

[English](ahp.md) · [Blood 源码](../../packages/mcdm/ahp.blood) · [采购示例](../../examples/ahp_procurement/main.blood)

AHP 和 CRITIC 均为 `main` 分支的原生能力，v0.2.0 标签尚未包含。实验性 WebAssembly ABI 与浏览器 SDK 已通过加性操作 8、9 提供 `ahp_weights` 与 `ahp_topsis` 接口，在线 [Playground](../../playground/README.md) 已支持运行 AHP-TOPSIS（1–15 个指标）、导出判断矩阵、AHP 原始权重与有效权重以及一致性诊断 CSV/TSV，并可生成以 `rev` 固定到提交 `f811b64048c1ef4c9800882c3b00513b4f4d41a2` 的独立工程用于复算。这里用层次分析法（AHP）比较同一目标下各指标的重要性，再用 TOPSIS 根据各方案的实测指标排名。

## 设备采购

运行 `blood run ahp_procurement.main`。以下为合成教学数据。采购组最重视可靠性，以设备可用率衡量。性能和可用率越高越好，采购价和日耗电量越低越好。判断矩阵的行列都沿用下表的指标顺序。

| 型号 | 性能 ↑ | 采购价（千美元）↓ | 可用率（%）↑ | 日耗电量（kWh）↓ | 得分 | 排名 |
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

$a_{ij}$ 表示指标 $i$ 相对指标 $j$ 的重要性。例如采购组认为可用率的重要性是价格的 3 倍。虽希望价格更低，价格的权重仍为正数。采用 Saaty 标度时，1 表示同等重要，3、5、7、9 依次表示稍微、明显、强烈和极端重要，偶数表示中间程度。反向比较取倒数，对角线填 1。

| 方法 | 性能 | 价格 | 可用率 | 能耗 |
|---|---:|---:|---:|---:|
| 主右特征向量法 | 0.290786737 | 0.147305614 | 0.494805871 | 0.067101778 |
| 行几何平均法 | 0.290548822 | 0.147637372 | 0.494639667 | 0.067174139 |

主特征向量法经 14 次矩阵向量乘法收敛，$\lambda_{\max}=4.017754735$，CI 为 0.005918245，RI 为 0.89，CR 为 0.006649713，通过检验。B 性能最高，但 D 的可用率最高，且比 B 便宜、省电，最终 D 排第一。四列均有变化，TOPSIS 有效权重与主特征向量权重在舍入误差内相同。

将性能相对能耗的重要性从 5 改为 1/9，反向从 1/5 改为 9，仍满足互反性。经价格间接推算得到 $2\times2=4$，与直接比较的 1/9 相差很大。迭代 57 次后收敛，$\lambda_{\max}=5.860640212$，CI 为 0.620213404，CR 为 0.696868993，检验失败。应请采购组复核这三项比较后再排名。即使 CR 较低，也无法证明判断符合实际采购需求或增删方案后排序仍然稳定。

## 输入与数值约定

`validate_judgment(JudgmentMatrix)` 先限定 `size: u64` 为 1–15，再计算平方，避免维度溢出。越界报 `InvalidSize`。按行存储的 `values: Vec<f64>` 必须恰有 $n^2$ 项，否则报 `InvalidShape`。所有元素须为有限正数，且 $|a_{ii}-1|\le10^{-12}$、$|a_{ij}a_{ji}-1|\le10^{-12}$。相乘前先排除明显过大的数对，避免溢出。`AhpError` 的 `NonFinite`、`NonPositive`、`InvalidDiagonal` 和 `NonReciprocal` 均携带从零开始的行列坐标。允许连续比值，不自动修正输入。

`ahp_weights(A)` 等价于 `ahp_weights_with(A, 1e-14, 10000, 0.10)`。容差须为 $(0,1)$ 内有限数，迭代上限须为正整数，CR 阈值须为有限正数，错误分别为 `InvalidTolerance`、`InvalidIterationLimit`、`InvalidThreshold`。求解 $Aw=\lambda_{\max}w$，其中 $w_i>0$ 且 $\sum_i w_i=1$。从均匀权重出发，每次计算

$$
y=Aw,\qquad \lambda=\sum_i y_i,\qquad
d=\max_i |y_i/\lambda-w_i|,\qquad
r=\max_i \frac{|y_i/w_i-\lambda|}{\lambda}.
$$

迭代差值 $d$ 和特征方程逐分量相对残差 $r$ 均不超过容差才返回当前 $w$。`AhpResult` 包含 `weights`、`lambda_max`、`iterations`、`residual`（即 $r$）及下节的三项诊断。否则用 $y/\lambda$ 更新。补偿求和减小舍入误差。若各行结果之和溢出，先除以最大行结果再归一化，继续迭代。正权重无法表示或行结果异常时报 `NumericFailure`。达到上限仍未收敛时报 `NonConvergence`，不回退到其他方法。

`ahp_geometric_weights(A)` 用行几何平均法（RGMM）返回 `Vec<f64>`，不附带特征值或 CR。用对数和与平移避免长乘积和指数溢出。

$$
g_i=\left(\prod_j a_{ij}\right)^{1/n},\quad
u_i=\frac1n\sum_j\log a_{ij},\quad
w_i=\frac{\exp(u_i-\max_k u_k)}{\sum_j\exp(u_j-\max_k u_k)}.
$$

当 $a_{ij}=p_i/p_j$ 时，两种方法都恢复 $p/\sum_i p_i$，且 $\lambda_{\max}=n$。不一致时，RGMM 按对数最小二乘拟合比值，与主特征向量可能不同，见上例。若需 $k$ 次矩阵向量乘法，主特征向量法用时 $O(kn^2)$，RGMM 用时 $O(n^2)$。除输入外，两者均需 $O(n)$ 空间。

## 一致性与排名

$n>1$ 时 `consistency_index` 为 $\mathrm{CI}=(\lambda_{\max}-n)/(n-1)$，一阶约定为零。若特征值略低于 $n$，差值不超过 $32n\,2^{-52}$ 时仅将 CI 归零。差值更大时即使通过近似互反检查也报 `NumericFailure`。$n\ge3$ 时 `consistency_ratio` 为 $\mathrm{CR}=\mathrm{CI}/\mathrm{RI}(n)$。一、二阶返回 `None`，`status` 为 `NotApplicable`。

随机一致性指标 RI 估计从标度随机抽取判断时的平均 CI。以下全部采用 Saaty（2013）表 4。正文提到 10 阶，印刷表格实际列至 15 阶，不做外推。

| n | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| RI | 0 | 0 | 0.52 | 0.89 | 1.11 | 1.25 | 1.35 | 1.40 | 1.45 | 1.49 | 1.52 | 1.54 | 1.56 | 1.58 | 1.59 |

CR 严格小于阈值时 `status` 为 `Passed`，等于或超过阈值时为 `Failed`。默认 0.10 是经验筛查规则。Saaty（2013）建议三阶低于 0.05，四阶低于 0.09，更高阶参考约 0.10。若需更严格的标准，可先检查 `ahp_weights_with` 的结果。一致性检验失败时基础接口仍返回权重与诊断。

`ahp_topsis(decision, judgments)` 要求阶数与原始指标数相同（`CriteriaMismatch`），遇 `Failed` 报 `Inconsistent`。`AhpTopsisResult` 保留 `normalized` 和完整的 `ahp`。`evaluation.weights` 将常数列置零，其余权重除以有效权重之和。全常数时报 `MatrixError.NoVariation`，其余 `MatrixError` 与 `TopsisError` 原样传递。对于 $m$ 个方案，[归一化](normalization.md)和 [TOPSIS](topsis.md) 额外需要 $O(mn+m\log m)$ 时间（含排序）与 $O(mn)$ 空间（含归一化矩阵）。得分 $D^-/(D^++D^-)$ 沿用现有竞赛式并列排名规则。

## 复现

使用 Blood 0.0.23，激活独立 Python 虚拟环境，在仓库根目录执行。[独立参考实现](../../validation/ahp_reference.py)使用高精度特征分解。

参考程序对对角相似变换后的矩阵调用 `mpmath.eig`，使用 95 位十进制精度，部分困难案例提高到 180 位。行几何平均独立采用直接连乘开方。种子 20261228 生成 105 个矩阵，另有 13 个置换、1 个极端比例和 2 个阈值案例。两种引擎均检查 $|x-x_{ref}|\le 10^{-12}+10^{-10}|x_{ref}|$，名次要求完全相同。原生输出还用于高精度重算特征方程残差。

```sh
blood run ahp_procurement.main
blood test --engine vm
blood test
python -m pip install mpmath==1.3.0
python validation/test_ahp_reference.py
python validation/compare_ahp.py
blood bench -k ahp --samples 5 --warmup-ms 20 --min-ms 50 bench/mcdm_bench
```

[基准](../../bench/mcdm_bench/ahp.blood)以 $a_{ij}=(i+1)/(j+1)$ 为起点，下标从零开始。扰动时把 (0,1) 和 (1,0) 同时改为 1。全部主特征对均收敛并通过默认检验，一致矩阵均需 2 次乘法。RGMM 和组合评价使用扰动矩阵，组合评价包含 1,000 行合成数据的归一化与排名。

下表为 Blood 0.0.23 `-O3`、Windows 11 build 26300、Ryzen 9 8945HX 上 5 个样本的中位耗时，单位 ns/次。仅描述此次本机负载。进程峰值 RSS 在单独赋权时为 3.8 MiB，组合评价时为 4.0–4.3 MiB。

| 阶数 | 一致矩阵 | 扰动矩阵 | 扰动后乘法次数 | 扰动后 CR | RGMM | 组合评价 |
|---|---:|---:|---:|---:|---:|---:|
| 3 | 113.8 | 561.9 | 17 | 0.051559 | 158.7 | 71811 |
| 5 | 206.8 | 951.3 | 16 | 0.013202 | 310.2 | 72065 |
| 10 | 578.2 | 2821.7 | 14 | 0.002959 | 1184.4 | 126641 |
| 15 | 1071.6 | 4164.9 | 12 | 0.001293 | 2277.6 | 134398 |

## 参考文献

- T. L. Saaty (1977), [A scaling method for priorities in hierarchical structures](https://www.sciencedirect.com/science/article/pii/0022249677900335), *Journal of Mathematical Psychology* 15, 234–281.
- G. Crawford and C. Williams (1985), [A note on the analysis of subjective judgment matrices](https://www.sciencedirect.com/science/article/pii/0022249685900021), *Journal of Mathematical Psychology* 29, 387–405.
- T. L. Saaty (2013), [On the Measurement of Intangibles](https://www.decisionlens.com/hubfs/Assets/Content/AHP/Saaty-On-the-Measurement-of-Intangibles.pdf#page=9), *Notices of the AMS* 60(2), Table 4, p. 200.
