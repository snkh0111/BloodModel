# 组合赋权与组合 TOPSIS

[English](combined-weighting.md) · [Blood 源码](../../packages/mcdm/combined.blood) · [测试](../../packages/mcdm/combined_tests.blood) · [采购示例](../../examples/combined_procurement/main.blood)

组合赋权是开发分支 `main` 的原生能力，**尚未包含**在 v0.2.0 标签、Playground 或 WebAssembly ABI 中。除 `combined_topsis` 外，所有函数都不依赖决策矩阵，完全使用原生 Blood 实现。

## 权重来源与组合系数

`WeightMatrix { sources, criteria, values }` 按行主序存储 $K$ 个长度为 $M$ 的权重向量。第 $k$ 行是一个权重来源（手动权重、等权重、`EntropyWeights`、`CriticWeights`、`AhpResult` 的权重向量或其他合法权重向量），第 $j$ 列在所有来源中对应同一指标。来源顺序不会重排，输出保持原指标顺序。

以下五个对象严格区分：

| 对象 | 字段 | 含义 |
|---|---|---|
| 输入权重 | `WeightMatrix.values` | 调用者提供的有限非负行 $w_{kj}$ |
| 标准化来源行 | `CombinedWeights.normalized` | 在所评价指标集 $A$ 上 $\tilde w_{kj}=w_{kj}/\sum_{l\in A}w_{kl}$ |
| 归一化组合系数 | `CombinedWeights.coefficients` | $\alpha_k=c_k/\sum_l c_l$，且 $\sum_k\alpha_k=1$ |
| 组合权重 | `CombinedWeights.weights` | 覆盖全部 $M$ 个原列的 $w_j$ |
| TOPSIS 实际有效权重 | `CombinedTopsisResult.evaluation.weights` | 常数列置零后按现有 TOPSIS 规则缩放的有效权重 |

任何数学运算之前，所有来源都要通过结构检查：$K\ge1$、$M\ge1$、元素个数恰为 $K\times M$、每个元素有限且非负。结构检查覆盖**全部**来源行，包括组合系数为零的行。

组合系数 $c_k$ 须有限、非负且总和为正。实现先除以最大系数再使用补偿求和归一化，因此 `[2, 3, 5]` 得到 `[0.2, 0.3, 0.5]`，`[1e308, 1e308]` 得到 `[0.5, 0.5]`，不会溢出。若严格为正的系数在 binary64 归一化后舍入为零（例如 `[1e308, 1e-308]`），返回 `UnrepresentableCoefficient`，避免悄悄丢弃该来源而改变模型。

`combine_weights_alpha(sources, alpha)` 是双来源线性组合便利接口：要求恰好两个来源（否则 `SourceCount`），且 $\alpha\in[0,1]$ 为有限数（否则 `InvalidAlpha`）。$\alpha$ 是第一个来源的占比，对应系数为 `[alpha, 1 - alpha]`。$\alpha=0$ 与 $\alpha=1$ 精确返回端点。

## 线性组合（加权算术池化）

对每个实际参与的来源 $k$（即 $\alpha_k>0$），先在所评价指标集 $A$ 上独立归一化：

$$
\tilde w_{kj}=\frac{w_{kj}}{\sum_{l\in A}w_{kl}},\qquad
w_j=\sum_k \alpha_k\tilde w_{kj}\quad(j\in A),\qquad w_j=0\quad(j\notin A).
$$

当 $\alpha_k\ge0$ 且 $\sum_k\alpha_k=1$ 时，这是标准化权重向量的凸组合。因此 $w_j\ge0$、$\sum_j w_j\approx1$、$w_j$ 位于各来源在同一指标上的凸包区间内；相同来源幂等；将某一来源整行乘以任意正比例系数结果不变；把一个来源拆成若干相同副本且系数份额之和不变时结果等变。求和后不再二次归一化，以保持凸包性质。线性组合允许指标间补偿：某指标权重较低可由其他指标较高权重抵消。

## 加权几何组合（对数池化）

对参与来源，记 $\tilde\ell_{kj}=\log\tilde w_{kj}$ 为标准化来源权重的对数。加权几何组合为

$$
g_j=\prod_k \tilde w_{kj}^{\alpha_k},\qquad
w_j=\frac{g_j}{\sum_l g_l},\qquad
L_j=\sum_k \alpha_k\log\tilde w_{kj},\qquad
w_j=\frac{\exp(L_j-M)}{\sum_l \exp(L_l-M)},\quad M=\max_l L_l.
$$

这属于加权几何池化，在概率意见池化文献中也称对数池化（Genest 与 Zidek，1986）；比值判断的综合可参考 Aczél 与 Saaty（1983）。它表达乘法比例权衡，不同于线性组合的加法补偿，因此与线性组合行为不同，**并不声称必然更优**。组合系数仍属于决策建模假设。

### 零权重与零系数语义

几何组合对零权重敏感，实现采用以下规则：

1. $\alpha_k=0$ 的来源完全不参与计算：不产生 $0^0$，不进入 $\log$，不增加或删除支持集，也不要求正有效权重总和。
2. 对指标 $j$，若参与来源（$\alpha_k>0$）原始权重 $w_{kj}=0$，则该指标几何组合结果为真实零：$g_j=0$、$w_j=0$。实现绝不直接计算 `log(0)`。
3. 仅当每个参与来源在指标 $j$ 的原始权重都严格为正时，指标 $j$ 才具有**共同支持集**。若没有任何有效指标具备共同支持，则返回 `NoCommonSupport`，不会自动改用等权。
4. 不向任何权重添加 epsilon。
5. 为区分真实零与浮点下溢，标准化对数直接由原始行计算。若 `raw / peak` 下溢为零而原始权重仍为正，则回退到 `ln(raw) - ln(peak) - ln(sum_scaled)`。例如原始行 `[5e-324, 1e300]` 与 `[1e300, 5e-324]` 的微小权重在普通 binary64 归一化中都会变成零；对数空间组合仍正确得到 `[0.5, 0.5]`，而不是误报 `NoCommonSupport`。
6. 有共同支持但数学占比低于最小次正规数、且归一化总和大于 1 的指标，最终 binary64 权重可以合法舍入为 `0.0`。这是正权重的普通舍入，不是支持缺失，不触发 `NoCommonSupport`。此时诊断字段 `CombinedWeights.normalized` 也可能显示 `0.0`，但对数空间计算保留了这个正贡献。

## 组合 TOPSIS 与常数指标

`combined_topsis(decision, sources, method, coefficients)` 按固定顺序处理：

1. 校验原始决策矩阵并做方向感知 Min-Max 标准化（`MatrixError`；全常数报 `NoVariation`）。
2. 校验权重矩阵结构与系数（`WeightingError`），并检查 `sources.criteria == decision.cols`（否则 `CriteriaMismatch`）。
3. 根据常数列掩码确定有效指标集 $A=\{j:\text{第 }j\text{ 列非常数}\}$。
4. 对每个实际参与来源屏蔽常数列，并在 $A$ 上独立重新归一化；正系数来源在有效指标上权重和为零时报 `ZeroSourceSum { source }`。
5. 用指定方法与归一化系数聚合各来源。
6. 调用现有 TOPSIS 计算得分、排名及错误语义。

常数列处理刻意采用**先逐来源屏蔽再聚合**。若先聚合再屏蔽，会改变各来源的实际贡献比例。例如两来源为 `[0.7, 0.2, 0.1]` 与 `[0.2, 0.5, 0.3]`，中间列为常数，等系数下正确有效权重为 `[0.6375, 0, 0.3625]`；先聚合再屏蔽则约为 `[0.6923, 0, 0.3077]`。

`CombinedTopsisResult` 可访问 `normalized`（`NormalizedMatrix`）、`combined.coefficients`、`combined.normalized`、`combined.weights`、`evaluation.weights`（TOPSIS 有效权重）、`evaluation.d_plus`、`evaluation.d_minus`、`evaluation.scores` 与 `evaluation.ranks`。得分沿用 $D^-/(D^++D^-)$，排名沿用精确降序与 `1e-12` 非链式竞赛式并列规则。

## AHP 一致性责任

通用 `WeightMatrix` 只是普通 `Vec<f64>` 行，无法推断权重向量来自 AHP、熵权、CRITIC 还是手动输入。把 AHP 权重放进通用接口**不表示**做过一致性检查。

使用 `AhpResult` 作为来源时，应调用 `ahp_checked_weights(result)`。它对 `ConsistencyStatus.Failed` 返回 `AhpError.Inconsistent`，接受 `Passed`，并按既有 AHP 约定接受一、二阶的 `NotApplicable`；只复制权重，不静默修正不一致判断矩阵。官方组合采购示例先调用该辅助函数，并保留原 `AhpResult` 的诊断输出。调用者若自行把权重复制进通用 `WeightMatrix`，则需自行先检查一致性。

## 公共 API 与错误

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

`AggregationMethod` 为 `.Linear` 或 `.Geometric`。`WeightingError` 为 `Copy + Eq` 枚举：

| 枚举项 | 条件 |
|---|---|
| `NoSources`、`NoCriteria` | $K=0$ 或 $M=0$ |
| `ShapeMismatch` | `values.len() != K * M`（先除后判，避免乘积溢出） |
| `CriteriaMismatch` | `combined_topsis` 中权重矩阵列数与决策矩阵列数不同 |
| `CoefficientCount` | 系数个数不等于 $K$ |
| `NonFiniteWeight { source, col }`、`NegativeWeight { source, col }` | 权重非法（0 基来源行与列） |
| `NonFiniteCoefficient { index }`、`NegativeCoefficient { index }` | 组合系数非法（0 基下标） |
| `ZeroCoefficientSum` | 全部系数为零 |
| `UnrepresentableCoefficient { index }` | 严格为正的系数归一化后舍入为零 |
| `InvalidAlpha`、`SourceCount` | `combine_weights_alpha` 的 alpha 非有限或越界，或来源数不是 2 |
| `ZeroSourceSum { source }` | 参与来源在有效指标上没有正有效权重和 |
| `NoCommonSupport` | 几何组合没有任何指标具备共同正支持集 |
| `NumericFailure` | 中间或最终数值非有限或不可靠 |

`combined_topsis` 中，标准化产生的 `MatrixError` 优先，其后依次为权重结构错误、`CriteriaMismatch`、系数错误、来源/支持集错误与现有 `TopsisError`。零系数来源行仍参与结构校验，因此其中的 NaN、负权重或长度错误都会被报告而不会忽略。

## 数值稳定性与限制

- 组合系数、来源归一化总和与最终权重均使用 Neumaier 补偿求和。
- 系数与来源行都先除以各自最大值再求和，即使接近 `1e308` 也不会溢出。
- 几何组合由原始权重计算对数，用补偿求和计算 $L_j$，指数化前减去 $M=\max L_j$，支持集由原始零判断而不是由舍入后的权重判断。
- 不使用 NaN 哨兵，不通过 epsilon 修改用户权重；输入必须有限。
- 输入 binary64 中已丢失的差异无法恢复。几何组合中标准化占比可舍入为零的正权重输出为 `0.0`，但不会被误判为支持缺失。
- 适用范围边界：`combine_weights` 本身不依赖决策矩阵；常数列掩码只存在于 `combined_topsis`。

## 时间复杂度与空间复杂度

设来源数 $K$、指标/列数 $M$、有效指标数 $A\le M$、方案数 $n$。线性与几何聚合（含校验与几何对数）均耗时 $O(KM)$。`CombinedWeights` 需保存 $K\times M$ 个标准化值（几何组合另需对数工作区）及 $O(K+M)$ 的系数和权重。`combined_topsis` 另含标准化与 TOPSIS 的 $O(nM+n\log n)$ 时间和 $O(nM)$ 空间（标准化矩阵与结果向量）。逐来源常数列掩码为 $O(KM)$，不改变上述阶数。

## 最小原生用法

在失败集合包含 `WeightingError`（组合 TOPSIS 还需 `MatrixError`、`TopsisError`）的函数中调用：

```blood
// 不依赖决策矩阵的组合：系数 [2, 3] 归一化为 [0.4, 0.6]。
let sources = mcdm.WeightMatrix {
    sources: 2, criteria: 3,
    values: [0.5, 0.3, 0.2, 0.1, 0.6, 0.3]
}
let linear = mcdm.combine_weights_linear(sources, [2.0, 3.0])?
let geometric = mcdm.combine_weights_geometric(sources, [2.0, 3.0])?

// 先逐来源屏蔽常数列再聚合，然后由 TOPSIS 排名。
let decision = mcdm.DecisionMatrix {
    rows: 3, cols: 2, directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
}
let two = mcdm.WeightMatrix { sources: 2, criteria: 2, values: [0.7, 0.3, 0.25, 0.75] }
let result = mcdm.combined_topsis(decision, two, .Linear, [1.0, 3.0])?
assert result.evaluation.ranks.len() == 3
```

使用 AHP 输入时，先通过 `mcdm.ahp_checked_weights(mcdm.ahp_weights(judgments)?)?` 提取权重，再把返回向量放入 `WeightMatrix` 的一行。

## 教学案例：设备采购

运行 `blood run combined_procurement.main`。示例复用 [AHP-TOPSIS](ahp.zh-CN.md) 中的四设备合成数据与一致性合格的判断矩阵，不修改原始数据。四列依次为性能（+）、采购价（-，千美元）、可用率（+，%）、日耗电量（-，kWh/天）。

独立复算的三组基础权重（AHP 为 `Passed`，CR 0.006649713，迭代 14 次）：

| 方法 | 性能 | 价格 | 可用率 | 能耗 | 最优设备 |
|---|---:|---:|---:|---:|---|
| AHP | 0.290787 | 0.147306 | 0.494806 | 0.067102 | D |
| Entropy | 0.224332 | 0.269867 | 0.217590 | 0.288210 | C |
| CRITIC | 0.251377 | 0.255325 | 0.247900 | 0.245397 | A |

单来源 TOPSIS 按 A、B、C、D 排列的排名为：AHP `[3,2,4,1]`，Entropy `[2,4,1,3]`，CRITIC `[1,4,3,2]`。示例在输出中完整展示 AHP + Entropy 与 AHP + CRITIC 在线性和几何组合下固定网格 $\alpha=0, 0.25, 0.50, 0.75, 1$ 的权重、得分与排名。节选结果：

| 组合方式 | 权重（性能、价格、可用率、能耗） | 得分 A/B/C/D | 排名 A/B/C/D |
|---|---|---|---|
| AHP + Entropy，线性，$\alpha=0.5$ | 0.257559, 0.208587, 0.356198, 0.177656 | 0.527407, 0.575695, 0.383980, 0.650102 | 3, 2, 4, 1 |
| AHP + Entropy，几何，$\alpha=0.5$ | 0.277021, 0.216254, 0.355891, 0.150835 | 0.528163, 0.592597, 0.368933, 0.658552 | 3, 2, 4, 1 |
| AHP + CRITIC，线性，$\alpha=0.5$ | 0.271082, 0.201315, 0.371353, 0.156250 | 0.523266, 0.602406, 0.356611, 0.671505 | 3, 2, 4, 1 |
| AHP + CRITIC，几何，$\alpha=0.5$ | 0.286752, 0.205689, 0.371459, 0.136100 | 0.523126, 0.615856, 0.344515, 0.677987 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC，等系数，线性 | 0.255499, 0.224166, 0.320099, 0.200236 | 0.534362, 0.540672, 0.423262, 0.612946 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC，等系数，几何 | 0.271003, 0.230957, 0.318782, 0.179259 | 0.535474, 0.554291, 0.411331, 0.619698 | 3, 2, 4, 1 |
| AHP + Entropy + CRITIC，`2:3:5` 线性 | 0.251146, 0.238084, 0.288188, 0.222582 | 0.541019, 0.507397, 0.460222, 0.577739 | 2, 3, 4, 1 |
| AHP + Entropy + CRITIC，`2:3:5` 几何 | 0.261876, 0.243492, 0.286594, 0.208039 | 0.542297, 0.516860, 0.452041, 0.582332 | 2, 3, 4, 1 |

$\alpha=0$ 的 Entropy 端点由 C 排第一，CRITIC 端点由 A 排第一；从 $\alpha=0.25$ 到 1，以 AHP 为主导的组合均由 D 排第一。在 `2:3:5` 系数下，A 与 B 的名次相对等系数发生互换。线性与几何权重数值不同，但本案例中首选设备一致。

组合系数属于**决策建模假设**。没有额外优化目标与依据时，不能声称 $\alpha=0.5$ 是最优比例；这里有限个固定 $\alpha$ 的教学展示不等于完整的敏感性分析系统。示例通过 `ahp_checked_weights` 提取 AHP 权重，因此不一致判断矩阵会阻止组合评价。

## 本机基准记录

Blood 0.0.23 `-O3`，Windows 11 build 26300，AMD Ryzen 9 8945HX，`--samples 5 --warmup-ms 20 --min-ms 50`，表中为每次调用中位耗时（ns）。仅描述此次本机负载。全部基准进程峰值 RSS 为 3.8–4.2 MiB。

| 仅组合权重计算 | 线性（ns） | 几何（ns） |
|---|---:|---:|
| $2\times4$ | 145.1 | 484.9 |
| $3\times10$ | 235.1 | 1143.0 |
| $5\times100$ | 2307.8 | 13148 |
| $10\times1000$ | 64711 | 348350 |

| 组合 + TOPSIS（使用预计算来源） | 线性（ns） | 几何（ns） |
|---|---:|---:|
| $1000\times10$ | 150202 | 128912 |
| $100\times100$ | 81684 | 100209 |

| 含原始来源计算的完整流程 | 包含的方法 | 线性（ns） | 几何（ns） |
|---|---|---:|---:|
| $1000\times10$ | 标准化 + AHP + 熵权 + CRITIC + 组合 TOPSIS | 607888 | 587306 |
| $100\times100$ | 标准化 + 熵权 + CRITIC + 等权手动来源 + 组合 TOPSIS | 2333600 | 2389925 |

预计算来源 TOPSIS 两行不包含 AHP、熵权与 CRITIC 计算；只有最后一张表是 1000×10 的 AHP/熵权/CRITIC 完整流程。AHP 最多支持 15 个指标，因此 100×100 完整流程使用等权手动来源。

## 复现

在仓库根目录使用 Blood 0.0.23。独立参考需要 `mpmath==1.3.0`（与 AHP 验证相同的隔离环境）。

```sh
blood run combined_procurement.main
blood test --engine vm
blood test
python validation/test_combined_reference.py -v
python validation/compare_combined.py
blood bench bench/mcdm_bench -k combined --samples 5 --warmup-ms 20 --min-ms 50
```

[combined_reference.py](../../validation/combined_reference.py) 使用高精度 mpmath 独立实现线性组合、对数空间几何组合、来源归一化、常数列屏蔽、组合 TOPSIS 与错误状态；[test_combined_reference.py](../../validation/test_combined_reference.py) 检查解析案例与数学恒等式；[compare_combined.py](../../validation/compare_combined.py) 生成固定种子案例，在 VM 与原生双引擎实际运行，沿用项目容差 $|x-x_{\text{ref}}|\le10^{-12}+10^{-10}|x_{\text{ref}}|$、名次精确一致、结构零精确为 0，并对极小正权重增加合理的相对误差与符号检查。

种子 20261229 生成 180 个案例（154 个数值例、26 个错误状态例），覆盖 1–5 个来源、2–10 个指标、3–12 个方案、混合方向、常数列位置、置换、拆分、幂等、缩放、并列、端点、大/小系数、次正规权重、极端范围及显式错误枚举。VM 与原生各 180/180 通过；每引擎执行 6,211 项数值检查与 64 组排名断言（366 个名次逐项一致）。原生最大绝对误差 2.227e-16，$|x_{\text{ref}}|\ge10^{-12}$ 区间最大相对误差 7.361e-15。在 $10^{-250}<x_{\text{ref}}<10^{-12}$ 的极小正权重区间，174 项检查实际值均大于 0 且相对误差不超过 1.08e-13（断言上限 1e-8）；1,336 项结构零检查精确为 `0.0`。参考单元测试共 31 项。

[性能基准](../../bench/mcdm_bench/combined.blood)分别覆盖：$2\times4$、$3\times10$、$5\times100$、$10\times1000$ 权重矩阵的线性与几何组合赋权；$1000\times10$ 与 $100\times100$ 使用预计算来源的组合 + TOPSIS；以及包含原始来源计算的完整流程。预计算来源与完整流程的名称严格区分：预计算 $1000\times10$ 不包含 AHP、熵权或 CRITIC 计算；完整 $1000\times10$ 包含 AHP + 熵权 + CRITIC + 组合 TOPSIS；完整 $100\times100$ 因 AHP 最多支持 15 个指标，包含熵权 + CRITIC + 等权手动来源 + 组合 TOPSIS。

## 参考文献

- C. Genest and J. V. Zidek (1986), [Combining Probability Distributions: A Critique and an Annotated Bibliography](https://doi.org/10.1214/ss/1177013825), *Statistical Science* 1(1), 114–135.
- J. Aczél and T. L. Saaty (1983), [Procedures for synthesizing ratio judgements](https://doi.org/10.1016/0022-2496(83)90028-7), *Journal of Mathematical Psychology* 27(1), 93–102.
- AHP 一致性检验与 Saaty 标度参考文献见 [AHP 赋权与 AHP-TOPSIS](ahp.zh-CN.md#参考文献)。
