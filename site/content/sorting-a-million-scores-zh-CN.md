# 我用 Blood 写了一个数学建模库，然后发现百万级间接排序可以快 14 倍

在用原生 [Blood](https://github.com/anomalyco/blood) 开发数学建模与多准则决策（MCDM）库 [BloodModel](https://github.com/snkh0111/BloodModel) 时，把矩阵规模推到百万级方案后，最先暴露的性能瓶颈并不在矩阵归一化、信息熵对数或欧氏距离计算，而在最后一步：**按 `f64` 综合得分对 `1,000,000` 个 `u64` 方案索引做间接降序排序**。

在一台 Windows 11 `x86_64` 主机（`AMD Ryzen 9 8945HX`，Blood `0.0.24`，Clang `20.1.8`，`--release --opt 3`，单线程独立进程）上的受控对比实验中，针对百万随机有限 `f64` 分数的间接索引排序，`std.Vec.sort_by_key` 将中位数耗时从 `std.Vec.sort_by` 的 **431.35 ms** 降到了 **29.00 ms**，配对几何平均加速比达到 **14.56×**（95% 配对自助法置信区间 `[13.39, 15.79]`）。

这组数据完全可复现，但也必须带清边界来看：它在已测量的三类分布上带来约 **+30.57 MiB** 的描述性峰值工作集增量（`+32.06 B/elem`），在有序或全相等输入上反而慢于 `sort_by` 与跳过排序快路径，且 **BloodModel `v0.2.0` 的生产排序算法尚未切换至 `sort_by_key`**。下文从 TOPSIS 的实际工程问题出发，拆解这组实验现象、标准库实现机制与取舍边界。

---

## 一、数学建模里的间接排序问题

**TOPSIS（逼近理想解排序法）** 是多准则决策中的经典方法。设决策矩阵 $X \in \mathbb{R}^{n \times m}$ 包含 **$n$ 个待评价方案**（行）与 **$m$ 个评价指标**（列），核心流程为四步：

1. **指标同向化与归一化**：将效益型指标与成本型指标统一映射到 $Z \in [0, 1]^{n \times m}$。
2. **权重确定**：使用用户偏好权重，或由信息熵权法（Shannon Entropy Weighting）从列分布离散度计算客观权重 $w \in \mathbb{R}^m$。
3. **正负理想解距离**：对每个方案 $i \in \{0, \dots, n - 1\}$ 计算加权欧氏距离 $d_i^+$ 与 $d_i^-$。
4. **贴近度与排名**：计算综合得分 $C_i = d_i^- / (d_i^+ + d_i^-) \in [0, 1]$，按得分从高到低输出排名。

在真实的算法库接口中，不能直接把 `scores` 原地排序，因为第 $i$ 行绑定了具体的评价对象，调用方需要按原始行号拿到每个方案的名次。因此必须构造索引数组 `order = [0, 1, ..., n - 1]`（`Vec<u64>`），依据 `scores[i]` 做**间接降序排序**，再把排名回填到 `ranks[order[k]]`。

这里有一个极容易踩坑的数值细节：**不能把并列容差（如 `1e-12`）写进排序比较器里。** 带容差的近似相等不满足传递性（$a \approx b$ 且 $b \approx c$ 不代表 $a \approx c$），会破坏排序算法依赖的**严格弱序（Strict Weak Ordering）**前提。BloodModel 将排序与判并列彻底拆开：先按 IEEE-754 精确 `f64` 大小做严格降序排序，再顺序扫描，将当前方案与当前名次组的领跑者（`leader`）比较，输出非链式竞赛排名（如 `1, 1, 3`）：

```blood
// packages/mcdm/topsis.blood（BloodModel v0.2.0）
let ranks = Vec.filled<u64>(n, 0)
let leader = 0u64
for k in 0..order.len() {
    if scores[order[leader]] - scores[order[k]] > 1e-12 { leader = k }
    ranks[order[k]] = leader + 1
}
```

每次只与 `leader` 作差而不是与相邻前一项作差，可以避免大量相近得分把本来差距明显的方案一路串联成同一名次。

## 二、先立住数值正确性，再谈性能

性能优化前，BloodModel 先建立了一套独立于 Blood 本身的 80 位 Python `Decimal` 参考验证（`validation/compare.py`），覆盖 **301 个验证用例**与 **147,964 项数值检查**（包含固定种子随机矩阵、Neumaier 补偿求和与精确 2 的幂次缩放处理的极端尺度、0 基类型化错误契约与数学性质不变性），结果为 **0 失败**、**276/276 排名精确一致**；同时包含 **66 项自动化 Blood 测试**，在 VM 与原生双引擎、Linux 与 Windows 双平台 CI 上持续验证。

经验验证不是对所有可能浮点输入的形式化零误差证明，但它提供了可靠的性能优化回归护栏。

## 三、从 `v0.2.0` 的自适应排名到 `sort_by_key`

在前期针对 $n \times m = 1{,}000{,}000 \times 10$ 瘦高矩阵的 Windows 11 剖析中，`order.sort_by` 占去了主要耗时。直接替换为 `order.sort_unstable_by` 虽然加速了随机分布，却在近乎降序的得分数组（约 `1%–2%` 相邻逆序）上出现可复现的性能回退。

为此，BloodModel `v0.2.0` 加入了 `O(1)` 额外空间的相邻降序违反率调度器（`classify_sort_mode`），统计相邻逆序数 $V = |\{i \in [1, n - 1] : \text{scores}[i - 1] < \text{scores}[i]\}|$：

- $V = 0$：直接跳过排序；
- $0 < V \le \lfloor(n - 1) / 20\rfloor$（`5%` 经验阈值）：调用 `std.Vec.sort_by`；
- $V > \lfloor(n - 1) / 20\rfloor$（提前退出扫描）：调用 `std.Vec.sort_unstable_by`。

该方案让 `1M × 10` 端到端 TOPSIS 相对 BloodModel 自身原稳定排序实现提速 `2.67×`（`295.50 → 113.23 ms`）。接下来自然要追问：在同样的百万级 `u64` 间接索引排序上，Blood 标准库提供的 `std.Vec.sort_by_key` 表现如何？

## 四、Blood `0.0.24` 标准库三种排序的实现机制

直接对照 Blood `v0.0.24` 官方标准库源码，可以清楚看到三个接口的行为差异：

- **`std.Vec.sort_by`（`std/slice.blood`，`v0.0.23` 与 `v0.0.24` 逐字节一致）：** 在 $n > \text{SORT\_STACK\_MAX} = 256$ 时进入 `sort_indexed_by_with`（`sort_indexed_core`）。它会先检测已有序或严格降序切片（此时零堆分配），否则分配一组 `2n` 长度的 `u32` 索引缓冲平面（约 `8 B/elem`），在归并过程中通过闭包间接调用比较器（`UseClosure`）。上游议题 [#2543](https://github.com/anomalyco/blood/issues/2543) 与 [#2542](https://github.com/anomalyco/blood/issues/2542) 讨论了索引归并随机访存与非内联闭包调用开销。
- **`std.Vec.sort_unstable_by`（`std/slice.blood`，`v0.0.23` 与 `v0.0.24` 逐字节一致）：** 先做一次 $O(n)$ 的 `run_of` 升降序检测，随后原地运行模式破坏快速排序（`sort_unstable_core_by`），无需额外堆内存，但每次比较仍需经过闭包调用与 `scores[a]` 间接查表。
- **`std.Vec.sort_by_key`（`std/sort.blood`，`v0.0.24` 含 PR [#4247](https://github.com/anomalyco/blood/pull/4247) 与 [#6359](https://github.com/anomalyco/blood/pull/6359)）：** 当 $n > 32$ 且键类型为内置原始标量（`sort_radix_key_kind<f64>() != 0`）时，进入 `sort_big_raw`。对 `T = u64`（`vbytes = 8`）与 `K = f64`，每个 `(radix_key: u64, val: u64)` 键值对占 16 字节（`n << 4`）。函数先分配主缓冲区 `ps_b`（`16n` 字节），逐元素调用一次 `key` 闭包（$O(n)$ 次）并转为可基数排序的位键（`sort_read_radix_key`）；若已升序、常值或逆序则在此提前返回。仅对非单调输入才会继续分配第二个 `16n` 字节暂存缓冲区 `sc_b`（两块合计 `32n` 字节，在 $n = 10^6$ 时约 `30.52 MiB`），执行自适应基数排序（`sort_dispatch_raw`），最后在 `sort_permute_done` 中走标量顺序写回路径（`vbytes != 0`，未经过 PR `#6359` 针对大体积非标量结构体优化的多路轮换搬运路径）。

仓库内零依赖最小复现程序（`benchmarks/cross-language/profiling/sorting/minimal/main.blood`）的策略分发代码如下：

```blood
priv fn sort_with_strategy(mut order: Vec<u64>, scores: [f64], strat: u64) {
    if strat == 0u64 {
        order.sort_by { (a: u64, b: u64) -> Ordering =>
            if scores[a] > scores[b] { .Less }
            else if scores[a] < scores[b] { .Greater }
            else { .Equal }
        }
    } else if strat == 1u64 {
        order.sort_unstable_by { (a: u64, b: u64) -> Ordering =>
            if scores[a] > scores[b] { .Less }
            else if scores[a] < scores[b] { .Greater }
            else { .Equal }
        }
    } else {
        order.sort_by_key { (i: u64) -> f64 => -scores[i] }
    }
}
```

用 `-scores[i]` 实现降序排序，前提是所有分数都为**有限 `f64` 值**（`std.f64.is_finite`，即既不是 `NaN` 也不是 `±∞`）。不能把“无 `NaN`（`!NaN`）”等同于有限值，因为 `+∞` 与 `-∞` 同样不是有限值；TOPSIS 在进入排名阶段前已强制完成有限性校验。

## 五、合成随机分数实验结果（`T1`）

实验在同一台 Windows 11 `x86_64` 主机上对比了 Blood `0.0.23`（`#5451f8f8`）与 `0.0.24`（`#2f887fb2`），共采集 **1,280 条**合成间接排序计时（8 种确定性分布 × 两种规模 $n \in \{100{,}000, 1{,}000{,}000\}$ × 4 种策略 × 10 轮配对独立进程）以及 **150 条** $n = 1{,}000{,}000$ 独立进程峰值内存探测。

在 Blood `0.0.24`、合成均匀随机分布 `uniform_random`（$n = 1{,}000{,}000$，纯排序计时）上：

| 策略（Blood `0.0.24`，合成 `uniform_random`，$n = 10^6$） | 排序中位数耗时 | 相对 `sort_by_key` 配对几何加速比 [95% CI] | 独立进程峰值内存（相对 baseline 增量） |
|---|---:|---|---:|
| `baseline`（不排序基线） | — | — | `19.23 MiB`（`+0.00 MiB`） |
| `sort_by`（`S1`） | `431.35 ms` | **`14.56×`** `[13.39, 15.79]` | `26.89 MiB`（`+7.66 MiB`） |
| `sort_unstable_by`（`S2`） | `166.80 ms` | **`5.16×`** `[4.50, 5.85]` | `19.23 MiB`（`+0.00 MiB`） |
| 当前 `v0.2.0` 自适应策略（`S4`） | `176.85 ms` | **`5.43×`** `[4.74, 6.08]` | `19.24 MiB`（`+0.01 MiB`） |
| **`sort_by_key`（`S3`）** | **`29.00 ms`** | `1.00×`（对照基准） | **`49.80 MiB`（`+30.57 MiB`）** |

![Blood 0.0.23 与 0.0.24 下百万随机 f64 间接索引排序对比]({{BASE}}/assets/research/sorting-figures/01_random_1m_sorting.svg)

统计口径上需要注意：直接将两个中位数相除得到 `431.35 / 29.00 = 14.87×`，而研究的主指标是 **`14.56×`**。两者属于不同的统计估计量——主指标按配对轮次逐轮计算 $T_r(A) / T_r(B)$ 后求**配对几何平均**，并以 10,000 次配对自助法计算 95% 置信区间，从而保留同轮系统状态的配对结构。

对比 Blood `0.0.23` 与 `0.0.24`，在 $n = 1{,}000{,}000$ 的 32 组 `(分布, 策略)` 单元中，配对版本比 `T(0.0.23) / T(0.0.24)` 普遍落在 `1.0×` 附近（其中 29 组的 95% CI 跨越 `1.0`）。这与源码核查吻合：`std/slice.blood` 两版完全相同，而 `u64` 标量路径也没有走 PR `#6359` 的多路轮换搬运分支。

## 六、真实 TOPSIS 得分排名阶段结果（`T2`）

为了区分合成随机分数与实际算法输出，实验单独设置了 `T2` 组（**560 条**计时），直接读取 BloodModel TOPSIS 流程生成的 7 组 `BMSCR001` 真实贴近度得分数组，仅测量**排名阶段（排序 + `1e-12` 非链式竞赛排名写入）**。

在 Blood `0.0.24` 的 `real_1m_random`（$n = 1{,}000{,}000$）上，排名阶段中位数耗时从当前自适应策略 `S4` 的 **224.55 ms**（其中排序中位数 `211.52 ms`、排名写入 `11.79 ms`）降至 `sort_by_key` 的 **45.37 ms**（排序中位数 `33.03 ms`、排名写入 `13.03 ms`），配对几何加速比为 **4.86×**（`[4.29, 5.46]`；`S1 / S3 = 11.76×` `[11.15, 12.48]`）。

解读 `5.43×` 与 `4.86×` 时必须明确两点：

1. **两者来自不同工作负载与不同测量范围，不能把差异完全归因于排名写入开销。** `5.43×` 对应合成 `uniform_random` 纯排序实验（`176.85 ms` vs `29.00 ms`），而 `4.86×` 对应真实 TOPSIS 计算产生的得分数组 `real_1m_random`（即便只看纯排序部分，耗时也已变为 `211.52 ms` vs `33.03 ms`），同时还叠加了约 `11.8–13.0 ms` 的线性排名写入阶段。
2. **`4.86×` 仅代表 TOPSIS 排名阶段。** 完整端到端 TOPSIS 还包含归一化、赋权与距离计算，因此整体端到端加速比会小于排名阶段加速比。

![真实 TOPSIS 排名阶段在 7 组数据集上的中位数耗时对比]({{BASE}}/assets/research/sorting-figures/04_topsis_ranking_phase.svg)

另外，在 `real_1m_desc_blocks` 数据集上，实测相邻违反数为 `32 / 999,999`（`0.003200%`），并非完全降序，因此 `S4` 走的是分支 `1`（`sort_by`，`43.16 ms`）而非跳过排序，而 `S3` 耗时 `20.09 ms`（`2.16×`）。

## 七、峰值内存实测与测量边界

内存探测在 $n = 1{,}000{,}000$ 下采用独立进程（每单元 5 进程）与完全对称的 `O(1)` 空间后置校验（零额外堆分配），实测覆盖**三类分布**：`uniform_random`、`near_descending_1pct` 与 `ties_heavy`。

在 Blood `0.0.24`（`uniform_random`，$n = 1{,}000{,}000$）下，Windows `PeakWorkingSetSize` 中位数分层非常清晰：

- `baseline`（无排序）：`19.23 MiB`
- `sort_unstable_by`（`S2`）：`19.23 MiB`（`+0.00 MiB`）
- 当前 `v0.2.0` 自适应策略（`S4`，随机分支 `2`）：`19.24 MiB`（`+0.01 MiB`）
- `sort_by`（`S1`）：`26.89 MiB`（`+7.66 MiB`，`+8.03 B/elem`，与两块 `u32` 索引平面吻合）
- `sort_by_key`（`S3`）：**`49.80 MiB`**（**`+30.57 MiB`**，`+32.06 B/elem`，与 `ps_b` + `sc_b` 两块 `16n` 字节缓冲吻合）

在 `near_descending_1pct` 上，`S4` 调度至分支 `1`（`sort_by`），峰值工作集为 `26.90 MiB`（`+7.66 MiB`），与 `S1` 一致。

![Blood 0.0.24 下百万规模排序耗时与描述性峰值内存权衡]({{BASE}}/assets/research/sorting-figures/06_runtime_vs_memory_tradeoff.svg)

需要强调两条边界：第一，跨进程工作集增量包含系统加载器、分配器与页对齐因素，属于描述性观测指标而非严格辅助空间证明；第二，**本研究未对 `descending`、`ascending` 和 `all_equal` 三类有序/常值输入执行内存实测**，因此不能把随机分布下的 `+30.57 MiB` 直接外推到有序输入。

## 八、`sort_by_key` 变慢的三类场景

在 Blood `0.0.24` 的百万合成测试中，`sort_by_key` 在单调和常值输入上全部落后：

- **完全降序（$V = 0$）：** `6.26 ms`，慢于 `sort_by` 的 `3.44 ms`（`S1 / S3 = 0.51×`），远慢于 `v0.2.0` 跳过排序快路径的 `0.36 ms`（`S4 / S3 = 0.06×`）；
- **完全升序：** `6.70 ms`，慢于 `sort_by` 的 `4.05 ms`（`0.59×`）和 `sort_unstable_by` 的 `3.57 ms`（`0.53×`）；
- **全相等（$V = 0$）：** `6.86 ms`，慢于 `sort_by` 的 `3.36 ms`（`0.49×`）与跳过排序快路径的 `0.36 ms`（`0.05×`）。

![Blood 0.0.24 下 8 种分布相对 sort_by 的加速与回退热力图]({{BASE}}/assets/research/sorting-figures/02_distribution_speedup_heatmap.svg)

对照 `v0.0.24` 的 `std/sort.blood` 可以理解原因：`sort_big_raw` 虽然在检测到已排序、常值或逆序键后会提前返回、跳过第二块暂存缓冲 `sc_b` 的分配，但在此之前仍必须先分配第一块 `16n` 字节的提取缓冲 `ps_b` 并完成一遍键提取；而 `v0.2.0` 的 `V = 0` 检测仅以 `O(1)` 空间扫描 `scores`，`0.36 ms` 即可返回。

## 九、结论边界与后续计划

为避免过度外推，这里明确四条边界：

1. 本文结论**不**代表 Blood 语言或 BloodModel 整体提速 14 倍，也不构成跨语言胜负宣称或对上游排序问题的最终定论；
2. `4.86×` 仅覆盖 TOPSIS **排名阶段**，不等价于完整端到端 TOPSIS；
3. 全部计时来自单台 Windows 11 `x86_64` 主机（`AMD Ryzen 9 8945HX`、单线程），Linux、macOS 与 ARM64 尚未实测；
4. BloodModel `v0.2.0` 生产代码未作改动，“`V = 0` 跳过排序 + 非单调有限输入走 `sort_by_key`”的混合策略目前仍属待验证候选，尚未执行正式基准测试。

后续将依次推进新版 Blood 工具链兼容性评估、混合排序策略的端到端 TOPSIS 实验（含有限值与 `-0.0` 校验及内存说明），以及独立 Linux 物理机复现。

## 十、独立复现方式

全部脱敏聚合数据、绘图脚本、完整中英文技术报告与零依赖 Blood 最小复现程序均已公开在仓库中：

- **零依赖最小复现：** [`benchmarks/cross-language/profiling/sorting/minimal/README.md`](https://github.com/snkh0111/BloodModel/blob/main/benchmarks/cross-language/profiling/sorting/minimal/README.md)
- **完整中文研究报告：** [`docs/research/sorting-performance.zh-CN.md`](https://github.com/snkh0111/BloodModel/blob/main/docs/research/sorting-performance.zh-CN.md)（[English](https://github.com/snkh0111/BloodModel/blob/main/docs/research/sorting-performance.md)）
- **公开聚合数据集：** [`docs/research/sorting-data/README.md`](https://github.com/snkh0111/BloodModel/blob/main/docs/research/sorting-data/README.md)
- **项目仓库：** [`github.com/snkh0111/BloodModel`](https://github.com/snkh0111/BloodModel)

```sh
cd benchmarks/cross-language/profiling/sorting/minimal
blood check
blood build sorting_min_repro.main --release --opt 3 -o sorting_min_repro
./sorting_min_repro --n 1000000 --warmup 1 --seed 2026122606 --strategy all
```

欢迎在 Linux、macOS、ARM64 或更新版本 Blood 上运行最小复现，并在仓库 Issue 中反馈实测结果。

---

*透明说明：BloodModel 由 [snkh0111](https://github.com/snkh0111) 发起并主导项目方向、研究目标与阶段决策。项目实现、实验分析及本文撰写过程中使用了 AI 辅助开发工具。相关源码、实验方法与聚合数据均已公开，供读者独立复核。*
