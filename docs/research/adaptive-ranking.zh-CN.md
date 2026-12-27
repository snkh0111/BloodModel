# Blood 中的自适应排名：百万方案 TOPSIS 的性能剖析与优化

[English](adaptive-ranking.md) | **简体中文**

**项目：** [BloodModel](https://github.com/snkh0111/BloodModel) · **项目发起人与维护者：** `snkh0111` · **实测工具链：** Blood `0.0.23`、Clang `20.1.8`、Rust `1.97.1`、Python `3.13.5`、NumPy `2.4.4`

> **版本说明：** 本文所述的自适应排名策略最初合入提交 [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)，现已随正式版本 [`v0.2.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.2.0)（提交 [`e50eb1d`](https://github.com/snkh0111/BloodModel/commit/e50eb1d342b4f04104dd5a31c28002d33af5f588)）发布。更早的 [`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/45169009a8621cb0f5e6fd3a2489d9fc7e165047) 标签使用原始稳定排序 `order.sort_by`，**不包含**自适应排名。

---

## 1. 摘要

BloodModel 由 `snkh0111` 发起，旨在探索使用 [Blood](https://github.com/anomalyco/blood) 进行数学建模与科学计算。本报告记录了一项在单台 Windows 11 机器上开展的单线程、千万元素稠密数值稳定多准则决策（Entropy-TOPSIS）基准与优化研究，覆盖四种矩阵形状（`XL 100k×100`、`XXL 1M×10`、`ISO3 10k×1k`、`W3 1k×10k`）。

在平衡型与宽矩阵（`ISO3`、`W3`）上，原始 BloodModel B 实现的端到端 `entropy_topsis` 耗时与数值策略对齐的 Rust B（`overflow-checks=false`）相差仅 `1.04–1.08×`；但在瘦高型 `XXL (1,000,000×10)` 矩阵上，`TOPSIS` 稳定比 Rust B 慢 **`4.778×`**。在分阶段插桩对比中，排序主导了观测到的耗时差距（`order.sort_by` 为 `312.4 ms` vs. `30.8 ms`，净差约 **`282 ms`**），且其归一化成本 $T(n)/(n\log_2 n)$ 在 $n > 250{,}000$ 后急剧上升。

直接将 `order.sort_by` 替换为 `order.sort_unstable_by` 可将随机 `XXL TOPSIS` 加速 `2.88×`，但在近乎降序输入上引入了可复现的 `>10%` 完整 API 回退（在乱序降序区块上回退达 `1.56–1.79×`）。为此，我们设计并验证了一种 `O(1)` 额外空间的相邻降序违反率自适应调度策略（`classify_sort_mode`，阈值 `1/20 = 5%`，含提前终止与 `V = 0` 跳过排序快路径），完全保留精确 `f64` 比较与 `1e-12` 非链式竞赛排名语义。正式确认实验（每组 `n = 10` 轮独立进程交错配对）中，`XXL TOPSIS` 中位耗时从 **`295.50 ms` 降至 `113.23 ms`**（配对几何平均加速 **`2.671×`，95% t-CI `[2.493, 2.862]`**），`XXL Entropy-TOPSIS` 从 **`634.32 ms` 降至 `421.04 ms`**（**`1.495×`，`[1.440, 1.553]`**）；关键确认场景中未观察到满足既定统计拦截规则的 `>10%` 回退（其中两项 `100k` 近乎降序单元格因区间较宽跨过 `1.10×` 而如实标为统计不确定）。全部 **301** 个高精度 Decimal 案例（`147,964` 项检查）、**66** 项自动化 Blood 测试及 **34/34** 组完整 `BMOUT001` 逐字节校验均 0 失败通过。

---

## 2. 研究动机

对于 pre-alpha 阶段系统语言中的科学计算库，首要问题是：*开启数值稳定性保护后，真实性能瓶颈究竟在哪里？* 我们没有凭直觉猜测克隆、边界检查或补偿求和的开销，而是按严格中立、可复现的实验流程分四步推进：

1. 建立跨语言数值等效基准并在单线程 Windows 环境下完成千万元素受控复测。
2. 对 `TOPSIS` 执行分段剖析并构造零依赖最小复现程序。
3. 在均匀及对抗输入分布上评估简单不稳定排序候选。
4. 冻结并独立确认轻量级自适应排名调度策略。

---

## 3. 数学与数值设计

`mcdm` 包处理稠密、有限、行优先决策矩阵 $X \in \mathbb{R}^{n \times m}$（$n \ge 2$ 套方案，$m \ge 1$ 项指标），每列标记效益型（`.Benefit`）或成本型（`.Cost`）：

- **极差标准化（`normalize`）：** 非常量列按 $(x_{ij}-x_j^{\min})/(x_j^{\max}-x_j^{\min})$ 或 $(x_j^{\max}-x_{ij})/(x_j^{\max}-x_j^{\min})$ 映射至 $[0,1]$；常量列置 `0.0` 并标记 `constant[j] = true`；全常量输入返回 `MatrixError.NoVariation`。
- **熵权法（`entropy_weights`）：** 按 $0\ln 0 = 0$ 计算香农熵 $e_j$ 与信息效用权重 $w_j \propto 1 - e_j$，结合 Neumaier 补偿求和 [2]、精确 2 的幂次缩放以及近均匀/近零熵双路径抗抵消保护。
- **TOPSIS（`topsis`）：** 直接基于已标准化矩阵计算（不重复标准化）；有效权重先按最大活跃权重缩放再补偿求和（可安全处理 `[1e308, 1e308]`）；欧氏距离使用补偿平方和及 `2^-450` 下溢重缩放冷路径。
- **非链式竞赛排名：** 先按未舍入 `f64` **精确降序**排序（比较器内绝不使用容差），再以 `leader = 0` 扫描：若 $C_{\text{order}[\text{leader}]} - C_{\text{order}[k]} > 10^{-12}$ 则更新 `leader = k`，随后按原始行序回填 `ranks[order[k]] = leader + 1`。

### 为什么稳定排序与不稳定排序产生完全一致的 `ranks`

合法输入经前置校验保证 `scores[i] ∈ [0, 1]` 且无 `NaN`，故 IEEE-754 `<` / `>` / `==`（视 `+0.0 == -0.0`）构成严格弱序。稳定与不稳定降序排序仅在**严格相等分值**内部允许重排顺序；同一等值块内所有元素相对于 `scores[order[leader]]` 的差值相同、共享同一名次 `leader + 1`，并按各自原始索引 `order[k]` 回填，因此输出 `ranks` 与排序稳定性无关。

完整规格见 [`docs/algorithms/topsis.md`](../algorithms/topsis.md)。

---

## 4. 实验设置

所有正式性能结论均来自同一台 Windows 11 (`x86_64`) 主机上**彼此独立、绝不合并样本**的实验族：

| 维度 | 配置 |
|---|---|
| 操作系统 / 硬件 | Windows 11 (`x86_64`)，AMD Ryzen 9 8945HX（16 物理核 / 32 逻辑线程），31.8 GiB 内存 |
| Blood | `0.0.23`，Clang `20.1.8`，`--release --opt 3`（默认开启整数溢出检查） |
| Rust | `1.97.1`，`opt-level=3`，`lto=false`，`codegen-units=1`，`overflow-checks=false` |
| Python / NumPy | Python `3.13.5`，NumPy `2.4.4`（单线程 OpenBLAS） |
| 线程控制 | `OMP`、`OPENBLAS`、`MKL`、`NUMEXPR`、`VECLIB_MAXIMUM`、`RAYON`、`BLIS` 均设为 `1` |
| 实验协议 | 交错随机化独立进程轮次（`n = 10`），UTF-8 LF 配置哈希，无损 `BMDS0001` / `BMOUT001`，FNV-1a 防 DCE 校验 |

严格区分两条数值路线：**Track A**（`rust_a`、`python_numpy_a`，常规浮点实现）与 **Track B**（`bloodmodel_b`、`rust_b`，数值补偿与稳定化对齐）。主配对估计量为几何平均比 $\exp(\frac{1}{n}\sum_r \ln(T_{\text{num},r}/T_{\text{den},r}))$，并分别报告未校正 95% 配对对数比率 Student-$t$ 置信区间与分族 Holm-Bonferroni 校正 `p` 值。

---

## 5. 跨语言基准（10M 受控复测）

来自 `windows_controlled_replication`（源码 [`830d1af`](https://github.com/snkh0111/BloodModel/commit/830d1aff38fc51f69efa215140d5c8c1194dd679)，原始 `sort_by`，`n = 10` 轮，`uniform [0, 1]`）：

![Figure 1. 四种千万元素矩阵形状跨语言性能对照](figures/01_topsis_matrix_shapes.svg)

| 矩阵形状 | 工作负载 | BloodModel B (ms) | Rust B (ms) | Rust A (ms) | NumPy A (ms) | Blood B / Rust B [95% t-CI] | NumPy A / Blood B |
|---|---|---:|---:|---:|---:|---:|---:|
| `XL (100k×100)` | `topsis` | 34.7 | 22.0 | 14.3 | 128.8 | 1.577× `[1.489, 1.670]` | 3.709× |
| `XXL (1M×10)` | `topsis` | **420.5** | **95.2** | 79.1 | 644.1 | **4.778×** `[4.288, 5.324]` | 1.353× |
| `ISO3 (10k×1k)` | `topsis` | 24.2 | 20.9 | 13.3 | 117.1 | 1.170× `[1.106, 1.237]` | 4.820× |
| `W3 (1k×10k)` | `topsis` | 24.5 | 20.0 | 12.7 | 112.2 | 1.224× `[1.179, 1.271]` | 4.515× |
| `XL (100k×100)` | `entropy_topsis` | 328.1 | 266.1 | 139.9 | 455.4 | 1.252× `[1.204, 1.302]` | 1.342× |
| `XXL (1M×10)` | `entropy_topsis` | 664.6 | 336.3 | 221.7 | 840.5 | 1.923× `[1.836, 2.014]` | 1.295× |
| `ISO3 (10k×1k)` | `entropy_topsis` | 298.1 | 286.9 | 162.6 | 435.3 | 1.040× `[1.020, 1.060]` | 1.464× |
| `W3 (1k×10k)` | `entropy_topsis` | 261.4 | 239.9 | 118.2 | 383.2 | 1.080× `[1.051, 1.111]` | 1.471× |

*(完整表格见 [`data/runtime_summary.csv`](data/runtime_summary.csv) 与 [`data/paired_ratios.csv`](data/paired_ratios.csv)。注意在单独 `entropy_weights` 上，NumPy A 在全部 4 种 10M 形状均快于 BloodModel B：`NumPy A / Blood B = 0.758–0.855×`。)*

独立的 Rust `overflow-checks=yes` vs `no` 对照显示该选项对 `entropy_weights` 仅增加 `5.5%–7.3%` 开销，对 `XXL topsis` 几乎无影响（`1.002× [0.961, 1.045]`），说明 `~4.8×` 差距并非由整数溢出检查引起。

---

## 6. 排名性能瓶颈定位

借助独立插桩剖析程序（[`bb453af`](https://github.com/snkh0111/BloodModel/commit/bb453af96a1d2b1bd9e48bf670bbef231b78c0e1)），我们将 `TOPSIS` 拆分为 7 个阶段：`(A)` 边界检查、`(B)` 有效权重、`(C)` 距离与得分、`(D)` 索引分配、`(E)` `order.sort_by`、`(F)` 排名回填与 `(G)` 结果构造。

![Figure 2. 10M 形状 TOPSIS 分阶段插桩剖析](figures/02_topsis_phase_breakdown.svg)

在 `XXL (1,000,000×10)` 上，`order.sort_by` 耗时 **`312.419 ms`**（占 Blood 分段中位和 `86.6%` / 占每轮总和中位数 `362.550 ms` 的 **`86.2%`**），而 Rust B 为 **`30.811 ms`**（占 `37.1%`），净差 **`+281.608 ms`**。若以“各阶段中位数之和的差值”（`360.912 − 80.649 = 280.264 ms`）为分母，占比为 **`100.48%`**；若以“每轮分段总和的中位数之差”（`362.550 − 82.974 = 279.576 ms`）为分母，占比为 **`100.73%`**。单阶段占比略超 `100%` 是因为 BloodModel B 在边界检查（`-0.649 ms`）与排名回填（`-1.000 ms`）上略快于 Rust B；同时中位数之和通常不等于和的中位数。其余所有阶段（包括 `distances + scores` 的 `23.557` vs `23.526 ms`）基本持平。基准运行器中的矩阵复制位于计时区间之外。

隔离排序规模扩展实验（`n = 1k..1M`，随机均匀分布）：

![Figure 3. 隔离排序时间随输入规模变化（对数坐标）](figures/03_sorting_cost_vs_size.svg)

![Figure 4. 归一化排序成本 T(n) / (n log2 n)](figures/04_normalized_sorting_cost.svg)

Blood 的 `index sort_by` 在 `n > 250k` 后从 `5.89` 急剧攀升至 `14.65 ns/(n log₂ n)`，而 `Rust index sort_by` 平稳维持在 `1.03–1.53`，Blood 的 `sort_unstable_by` 保持在 `~2.6–3.9`。直接浮点升序 `std.slice.sort_f64_stable` 在 1M 上仅 `12.83 ms`（仅作吞吐上界参考）。因实验为有限规模，图 4 仅表述有限区间观测，**不**等同于渐进复杂度变化证明。

60 行零依赖最小复现程序（[`min_sort_repro.blood`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.blood)、[`min_sort_repro.rs`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.rs)）完整复现 **`9.03×`**（`unpinned`）/ **`9.27×`**（`pinned`）差距。优化前 IR 显示 `std.sort_core` 对 `n > 256` 走 `std.sort_indexed_core` 且含间接闭包调用与边界检查，但在未核验 LLVM O3 最终汇编前不能仅据此断定优化失败原因。

---

## 7. 简单不稳定排序候选评估

![Figure 5. 1M 元素不同分布下不稳定排序的性能权衡](figures/05_unstable_sort_tradeoff.svg)

将 `order.sort_by` 直接替换为 `order.sort_unstable_by`（可从 [`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567) 一行重建）使随机、真实 `XXL` 与重复输入提速 `3.7–6.0×`，但在 `nearly_sorted`（`1%` 交换）上从 `56.6 ms` 回退至 `78.7 ms`，并在完整 API 门禁中出现多组 `>10%` 显著回退（以及 `many_desc_blocks_shuffled` 上 `1.56–1.79×` 回退），因此**未获合入**。

---

## 8. 输入分布敏感性与反例

独立开发集（与确认集种子隔离）的 `1M` 扰动扫描显示：随机交换比例不等同于相邻降序违反率 $r$；交叉点位于约 `2%` 交换（$r \approx 0.0384$，此时 `unstable / baseline = 0.99×`），`0.01%–1%` 交换下 `unstable` 慢 `1.43–2.84×`，`5%–10%` 交换下快 `0.64–0.72×`。

同时，相邻违反率并非排序难度的完备代理：双降序块互换（$r \approx 10^{-6}$）与多降序块乱序（$r \approx 3.5\times 10^{-5}$）强烈偏好 `stable`，而 `variable_len_runs`、`random_prefix_sorted_suffix`、`sorted_prefix_random_suffix`（需扫描 `90%` 才提前退出）与 `alternating_hi_lo` 构成明确反例。

---

## 9. 自适应排名策略

已合入 `main`（[`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)）的实现仅新增私有函数 `classify_sort_mode`，采用纯整数判定（无浮点除法与乘法溢出）：

$$V = \sum_{i=1}^{n-1} \mathbf{1}[\text{scores}[i-1] < \text{scores}[i]], \qquad \text{limit} = \left\lfloor \frac{n - 1}{20} \right\rfloor.$$

![Figure 6. mcdm.topsis 自适应排名决策流程](figures/06_adaptive_decision_flow.svg)

- `n < 2` 或 `V = 0`：模式 `0`，跳过排序。
- `0 < V ≤ floor((n - 1) / 20)`：模式 `1`，调用 `order.sort_by`。
- `V > floor((n - 1) / 20)`：提前终止扫描，模式 `2`，调用 `order.sort_unstable_by`。

`5%` 是基于独立开发集选定的**工程策略阈值**，非普遍数学最优值。**检测**最坏时间 $O(n)$、额外空间 **`O(1)`**（随机与真实 `XXL` 仅扫描 `~10%`）；**完整排名**仍持有 `order` 与 `ranks` 数组，总空间复杂度为 **$O(n)$**。

---

## 10. 生产 API 性能结果

独立确认实验共 `1,100` 条正式独立进程记录（`1,100/1,100` checkpoint 一致）：

![Figure 7. 自适应排名合入前后生产 API 加速比](figures/07_production_before_after.svg)

- **`XXL TOPSIS`**：`295.501 → 113.233 ms`，配对几何加速 **`2.671×` `[2.493, 2.862]`**（`p_Holm = 1.60e-09`）。
- **`XXL Entropy-TOPSIS`**：`634.321 → 421.043 ms`，配对几何加速 **`1.495×` `[1.440, 1.553]`**（`p_Holm = 1.92e-08`）。

![Figure 8. 关键输入分布下完整 API 回退修复对比](figures/08_regression_recovery.svg)

- 历史 `100k` / `1M` `nearly_sorted_desc topsis`：`1.526× → 1.008×`、`1.235× → 1.004×`。
- 新种子 `1M many_desc_blocks_shuffled`：`1.794× → 1.027×`；`grouped_ties / random / many_dups` 保留 `4.93× / 2.59× / 2.52×` 加速。
- 同条件下简单 `unstable` 触发 `8` 项 `>10%` 统计显著回退，`adaptive` 为 **`0` 项**。
- **两项统计不确定单元格**（区间较宽跨过 `1.10×`，不能排除 `>10%` 退化）：新种子 `100k nearly_sorted_desc topsis`（`1.025× [0.902, 1.164]`）、历史 `100k nearly_sorted_desc entropy_topsis`（`1.046× [0.976, 1.120]`）。

![Figure 10. 同路线千万元素相对 Rust B 对照](figures/10_adaptive_vs_rust_b.svg)

同轮次 `vs Rust B`（`overflow-checks=false`）：`XXL TOPSIS` 从 **`4.258×`** 降至 **`1.594×`**；`XXL Entropy-TOPSIS` 从 **`1.919×`** 降至 **`1.284×`**。

---

## 11. 正确性与数值验证

![Figure 9. 301 个高精度 Decimal 验证用例总览](figures/09_numerical_validation_overview.svg)

- `validation/compare.py`：**`301`** 用例、**`147,964 / 147,964`** 检查 **0 失败**、`276/276` 排名精确一致、`47` 组性质对照（最大漂移 `7.094e-12`）、`53/53` VM 代表性案例。
- `main` 自动化测试：**`66/66`**（VM 与原生双引擎），直接覆盖 `mode 0 / 1 / 2`、精确 `5%` 阈值与小规模边界。
- **`34/34`** 组完整 `BMOUT001` 输出逐字节一致（最大 `112 MB`），并完成独立原生 1M 闭式排名及非法全相等错误合同验证。

---

## 12. 局限性

1. 正式性能数据均来自单台 Windows 11 主机，不能直接推广到其他平台或硬件。
2. Linux 双平台功能 CI 已通过，但独立 Linux 物理机性能复现尚待完成（CI 通过不等于性能复现）。
3. `n = 10` 独立轮次属于小样本，两项 `100k` 近乎降序区间仍跨过 `1.10×`。
4. 95% 配对区间与分族 Holm 校正 `p` 值含义不同，不得混淆。
5. `validated_api_call` 与 `end_to_end`、Track A 与 Track B、溢出检查开关差异必须分开说明。
6. Windows `PeakWorkingSetSize` 衡量进程级总峰值内存（`XXL` 约 `271.45 MiB`），无法隔离算法独占分配。
7. 历史 10M 复测中曾出现跨实现同步台阶漂移，已通过交错配对降低影响。
8. `5%` 相邻违反率阈值无全局最优保证，并存在已知反例。
9. 本研究仅针对 BloodModel 特定工作负载，不作任何全语言通用快慢宣称。

---

## 13. 可复现性

详见 [reproduction.md](reproduction.md) 与 [`benchmarks/cross-language/reporting/README.md`](../../benchmarks/cross-language/reporting/README.md)。公开仓库可在干净目录下直接校验全部汇总 CSV 并重绘全部 10 张图表；本机原始逐轮计时文件未公开，如需重新计算原始统计推断请使用公开测试工具重新测量。

---

## 14. 后续方向

- 在独立 Linux 物理机完成跨平台性能复现。
- 研究 `std.slice.sort_f64_stable` 或 Blood 上游 `std.Vec.sort_by` 改进能否进一步缩小 `XXL TOPSIS` 与 `Rust B` 剩余 `~1.59×` 差距。
- 按同样数值验证规范扩展 AHP、CRITIC、VIKOR 等多准则决策方法。

---

## 15. 参考文献

1. Hwang, C.-L., & Yoon, K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Lecture Notes in Economics and Mathematical Systems, Vol. 186. Springer-Verlag. DOI: [10.1007/978-3-642-48318-9](https://doi.org/10.1007/978-3-642-48318-9)
2. Neumaier, A. (1974). Rundungsfehleranalyse einiger Verfahren zur Summation endlicher Summen. *ZAMM*, 54(1), 39–51. DOI: [10.1002/zamm.19740540106](https://doi.org/10.1002/zamm.19740540106)
3. Shannon, C. E. (1948). A Mathematical Theory of Communication. *Bell System Technical Journal*, 27(3), 379–423. DOI: [10.1002/j.1538-7305.1948.tb01338.x](https://doi.org/10.1002/j.1538-7305.1948.tb01338.x)
4. Holm, S. (1979). A Simple Sequentially Rejective Multiple Test Procedure. *Scandinavian Journal of Statistics*, 6(2), 65–70.
5. Blood Language (`0.0.23`): [github.com/anomalyco/blood](https://github.com/anomalyco/blood).
6. BloodModel 源码版本：[`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/45169009a8621cb0f5e6fd3a2489d9fc7e165047)、[`c0e087e`](https://github.com/snkh0111/BloodModel/commit/c0e087ee1fb043dc7c376a61ab4cf7a95703a41f)、[`830d1af`](https://github.com/snkh0111/BloodModel/commit/830d1aff38fc51f69efa215140d5c8c1194dd679)、[`bb453af`](https://github.com/snkh0111/BloodModel/commit/bb453af96a1d2b1bd9e48bf670bbef231b78c0e1)、[`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567)、[`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)。
