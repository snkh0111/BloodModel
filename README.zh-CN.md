# BloodModel

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

使用 [Blood](https://github.com/anomalyco/blood) 原生编写的数学建模与多准则决策（MCDM）算法库，核心库零外部运行时依赖，并通过独立高精度 Python `Decimal` 参考实现校验。

BloodModel 由 **snkh0111** 发起并维护，致力于在 Blood 生态中构建可靠、可复现的数学建模工具。

![BloodModel v0.1.0 概览：Entropy-TOPSIS 计算流程与 validation/case.csv 实测结果](docs/assets/overview.svg)

## 快速安装

环境要求：[Blood](https://github.com/anomalyco/blood) `0.0.23` 与 Clang `16+`。（**BloodModel `v0.1.0`** 为本项目版本，**Blood `0.0.23`** 为编译器版本。）

```sh
blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm
blood pkg lock
```

## 示例输出（`validation/case.csv`）

三套设备按性能（`+`，越大越好）与成本（`-`，越小越好）综合评价：

```blood
let m = mcdm.DecisionMatrix {
    rows: 3,
    cols: 2,
    directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
}
let auto = mcdm.entropy_topsis(m)?
let equal = mcdm.topsis(auto.normalized, [1.0, 1.0])?
assert equal.ranks == [1, 3, 1]
assert auto.evaluation.ranks == [1, 3, 2]
```

```text
Equal weights   [0.500000, 0.500000]  ->  A 0.500000 (#1), B 0.382782 (#3), C 0.500000 (#1)
Entropy weights [0.435815, 0.564185]  ->  A 0.564185 (#1), B 0.352908 (#3), C 0.435815 (#2)
```

## 核心特点

- **原生 Blood、零外部运行时依赖**：纯 Blood `mcdm` 核心包，处理稠密、有限、行优先 `f64` 矩阵。
- **独立数值验证**：与独立 80 位 Python `Decimal` 参考实现完成 **147,964 项数值检查**（覆盖 **301 个验证用例**，0 失败、276/276 名次一致、47 组性质对照），以及 VM 与原生双引擎 **66 项自动化测试**。
- **双平台 CI**：在 `ubuntu-24.04` 与 `windows-2022` GitHub Actions 上实测通过，并完成仓库外真实远端 `v0.1.0` Tag 安装验证。
- **完整数学文档**：`docs/algorithms/` 提供 5 份算法规格文档，含公式、复杂度、边界条件及核实参考文献。

BloodModel 仍处于早期开发阶段，`v1.0.0` 之前公开 API 可能发生变更。

**快速导航：** [研究报告](docs/research/adaptive-ranking.zh-CN.md) · [算法规格](docs/algorithms/entropy-topsis.md) · [应用案例](#应用案例) · [数值稳定性契约](#数值稳定性契约) · [性能基准](#性能基准) · [复现指南](docs/research/reproduction.md) · [生态调研](docs/research/blood-ecosystem.md) · [路线图](ROADMAP.md) · [变更日志](CHANGELOG.md)

## 定位与适用场景

适用场景：

- 在冲突的定量效益/成本指标下对离散候选方案排序（如设备选型、供应商综合评价、城市可持续发展评价）。
- 需要明确错误类型、IEEE-754 数值稳定保护以及独立高精度参考对照的可复现科研与工程计算。

`v0.1.0` 暂不包含：缺失值填补、区间/模糊指标、主观赋权（AHP）、相关性赋权（CRITIC）、绘图接口或优化求解器。后续规划见 [ROADMAP.md](ROADMAP.md)。

## 环境要求

- [Blood](https://github.com/anomalyco/blood) `0.0.23`
- Clang `16+`（用于原生编译与测试）
- Python `3.11+`（可选，仅用于跨语言 `Decimal` 验证脚本）

| 平台 | 工具链 | 状态 |
|---|---|---|
| Linux x86_64 | Blood `0.0.23`, Clang `16+` | 已在 `snkh`（Clang `21.1.8`）及 GitHub Actions（`ubuntu-24.04`）实测通过 |
| Windows x64 | Blood `0.0.23`, LLVM/Clang `20.1.8`, MSVC + Windows SDK | 已在本地及 GitHub Actions（`windows-2022`）实测通过 |

## 独立项目依赖接入

Blood 目前没有中心包注册表。可使用上方的 CLI 命令添加依赖，或在 `package.blood` 中显式声明：

```blood
Package {
    name: "my_app"
    version: "0.1.0"
    entry: "my_app.main"
    deps: [
        Dep {
            name: "mcdm"
            source: .Git {
                url: "https://github.com/snkh0111/BloodModel.git"
                tag: "v0.1.0"
                path: "packages/mcdm"
            }
        }
    ]
}
```

如需锁定到特定提交而非版本标签，可将 `tag: "v0.1.0"` 替换为 `rev: "<40-hex-commit-sha>"`。

锁定依赖并运行：

```sh
blood pkg lock
blood check
blood run my_app.main
```

最小独立调用示例：

```blood
namespace my_app

pub fn main() fails { std.sys.IoError, mcdm.MatrixError, mcdm.TopsisError } {
    provide { std.sys.Host } {
        let m = mcdm.DecisionMatrix {
            rows: 3,
            cols: 2,
            directions: [.Benefit, .Cost],
            values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
        }
        let r = mcdm.entropy_topsis(m)?
        assert r.evaluation.ranks == [1, 3, 2]
        let caught = try {
            let bad = mcdm.DecisionMatrix {
                rows: 2, cols: 1, directions: [.Benefit], values: [5.0, 5.0]
            }
            let _ = mcdm.entropy_topsis(bad)?
            false
        } catch {
            mcdm.MatrixError.NoVariation => true,
            _ => false,
        }
        assert caught
        std.sys.Stdio.write_out(std.bytes.of_str(
            "ranks: ${r.evaluation.ranks[0]}, ${r.evaluation.ranks[1]}, ${r.evaluation.ranks[2]}\n"
        ))?
    }
}
```

**Blood `0.0.23` 已知限制：** `.Path { path: "..." }` 仅允许引用同一 `workspace.blood` 内的成员包；在工作区外指向外部目录会报错 `does not resolve to a workspace member`。独立项目请使用 `.Git`（本地离线测试可使用 `file://` Git URL）。

## 运行本仓库测试

```sh
git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood lint
blood test --engine vm
blood test
```

Windows PowerShell（已配置本地 `.tools` 工具链时）：

```powershell
. .\env.ps1
.\test.cmd
```

## 核心概念与 API（`namespace mcdm`）

### DecisionMatrix

`DecisionMatrix` 采用稠密行优先存储（`i * cols + j`）：行表示方案（`rows >= 2`），列表示指标（`cols >= 1`）。`directions` 指定每列为 `.Benefit`（效益型，越大越好）或 `.Cost`（成本型，越小越好）。原始列索引始终保留，不重编号。

### 极差标准化（Min-Max Normalization）

`mcdm.normalize(m)` 先校验矩阵，再将非常量列映射到 `[0, 1]`：效益型 `(x - min) / (max - min)`，成本型 `(max - x) / (max - min)`。常量列置为 `0.0` 并标记 `constant[j] = true`；全常量矩阵返回 `MatrixError.NoVariation`。详见 [docs/algorithms/normalization.md](docs/algorithms/normalization.md)。

### 熵权法（Entropy Weighting）

`mcdm.entropy_weights(z)` 在 `NormalizedMatrix` 上按 `0 * ln(0) = 0` 计算规范化香农熵 $e_j$ 与信息效用权重 $w_j \propto 1 - e_j$。常量列记 `entropy = 1.0`、`weight = 0.0`。熵权反映**样本离散程度**，不等同于决策者主观偏好；增删方案后必须重算。详见 [docs/algorithms/entropy-weighting.md](docs/algorithms/entropy-weighting.md)。

### TOPSIS

`mcdm.topsis(z, weights)` 直接基于已标准化矩阵与非负有限权重计算（不重复标准化），自动忽略常量列权重。得分定义为相对贴近度 `d_minus / (d_plus + d_minus)`，按原始行序返回非链式竞赛排名（容差 `1e-12`）。详见 [docs/algorithms/topsis.md](docs/algorithms/topsis.md)。

### Entropy-TOPSIS

`mcdm.entropy_topsis(m)` 串联标准化、单次边界检查、熵权计算与 TOPSIS 评价，同时返回 `normalized`、`entropy` 与 `evaluation`。详见 [docs/algorithms/entropy-topsis.md](docs/algorithms/entropy-topsis.md)。

### 函数一览

| 函数 | 签名 | 说明 |
|---|---|---|
| `validate` | `(DecisionMatrix) fails { MatrixError }` | 校验维度、方向长度与有限性 |
| `normalize` | `(DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` | 校验并执行极差标准化，保留列序与 `constant` 掩码 |
| `entropy_weights` | `(NormalizedMatrix) -> EntropyWeights fails { TopsisError }` | 返回每列 `entropy` 与归一化 `weights` |
| `topsis` | `(NormalizedMatrix, Vec<f64>) -> TopsisResult fails { TopsisError }` | 返回有效 `weights`、`d_plus`、`d_minus`、`scores`、`ranks` |
| `entropy_topsis` | `(DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` | 仅做一次标准化与边界校验，返回 `normalized`、`entropy`、`evaluation` |

### 错误处理

所有错误坐标（`row`、`col`）均从 0 开始：

- `MatrixError`：`TooFewRows`、`NoColumns`、`ShapeMismatch`、`DirectionMismatch`、`NonFinite { row, col }`、`RangeOverflow { col }`、`NoVariation`。
- `TopsisError`：`InvalidShape`、`InvalidMask { col }`、`InvalidValue { row, col }`、`InvalidWeights`、`NumericFailure`。

## 数值稳定性契约

- **不重复标准化**：`topsis` 与 `entropy_topsis` 直接使用极差标准化结果。
- **补偿求和**：列和、KL 散度、直接熵、权重和及欧氏平方和均使用 Neumaier 补偿求和。
- **抗抵消计算**：近均匀列通过 `std.f64.fma` 与 12 阶 Horner 多项式 / `log1p` 直接计算 $n D_{\mathrm{KL}}(p \| U)$；近零熵列（$d > 0.5$）切换至直接补偿香农熵求和。
- **精确 2 的幂次缩放**：极小熵列使用 `2^400` / `2^800` 缩放；TOPSIS 单行最大加权间隙小于 `2^-450` 时启用 `2^600` / `2^-600` 冷路径。
- **防溢出权重归一化**：先除以最大有效权重再求和（`[1e308, 1e308]` 可安全归一化为 `[0.5, 0.5]`）。
- **排名规则**：先按未舍入 `f64` 精确降序排序（采用 `O(1)` 额外空间的轻量相邻降序违反率调度：已非递增时跳过排序，相邻违反率 `≤ 5%` 时使用 `sort_by`，否则提前终止并切换 `sort_unstable_by`），再相对组内最高分以 `1e-12` 阈值做非链式竞赛分组。

详细数学推导与误差界见 [docs/algorithms/numerical-stability.md](docs/algorithms/numerical-stability.md)。

## 应用案例

| 案例 | 数据说明 | 运行命令 |
|---|---|---|
| `equipment` | 固定 3 设备案例（`validation/case.csv`） | `blood run equipment.main` 或 `blood run equipment.main -- validation/case.csv +-` |
| `supplier` | **合成数据** 6 供应商 × 5 指标 | `blood run supplier.main`（[说明](examples/supplier/README.md)） |
| `sustainability` | **合成数据** 6 城市 × 6 指标 | `blood run sustainability.main`（[说明](examples/sustainability/README.md)） |

使用 50 位 Python `Decimal` 核对合成案例输出：

```sh
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
```

## 测试与跨语言验证

```sh
blood test --engine vm                       # 66 项自动化测试（VM）
blood test                                   # 66 项自动化测试（原生）
python3 validation/compare.py                # 固定案例 + 301 个验证用例（147,964 项数值检查）
python3 validation/compare.py --fixture-only # 仅固定 case.csv 基准
python3 validation/compare.py --vm-only      # 仅 VM 代表性用例
```

三类验证指标分别统计：
- **66 项自动化测试**：`packages/mcdm` 55 项、`examples/equipment` 5 项、`examples/supplier` 3 项、`examples/sustainability` 3 项。
- **301 个验证用例**：`validation/m4_suite.py` 中固定种子的随机矩阵、极端尺度、错误契约与性质验证用例（其中 53 个代表用例同时在 VM 运行）。
- **147,964 项数值检查**：与独立 80 位 Python `Decimal` 参考实现逐项比对的结果计数（0 失败，276/276 名次一致，47 组性质对照最大漂移 `7.094e-12`）。

## 性能基准

运行基准套件（`-O3`）：

```sh
blood bench bench/mcdm_bench
```

基准校验和已改为对单次迭代完整结果计算确定性 FNV-1a 摘要（不再在 `b.step()` 循环内累加），因此不同 `--samples` 与自动调参迭代次数下 `--save` / `--compare` 均可稳定对比：

```sh
blood bench bench/mcdm_bench --samples 3 --save baseline
blood bench bench/mcdm_bench --samples 5 --compare baseline
```

Windows x64 实测参考（Blood `0.0.23`，Clang `20.1.8`，`-O3`，5 样本）：

| 基准 | 中位数 | 峰值 RSS |
|---|---|---|
| `entropy_topsis_10x5` | `~1.13 µs` | `3.8 MiB` |
| `entropy_topsis_100x10` | `~19.1 µs` | `3.9 MiB` |
| `entropy_topsis_1000x20` | `~527 µs` | `4.4 MiB` |
| `entropy_topsis_10000x10` | `~3.48 ms` | `6.8 MiB` |
| `entropy_topsis_50x1000` | `~1.27 ms` | `5.0 MiB` |
| `normalize_1000x20` | `~49.7 µs` | `4.3 MiB` |
| `entropy_weights_1000x20` | `~334 µs` | `4.1 MiB` |
| `topsis_1000x20` | `~109 µs` | `4.1 MiB` |

耗时受硬件、主频与采样数影响，仅作量级参考，不代表跨语言性能结论。

### 跨语言基准与自适应排名研究（`main`，`v0.1.0` 之后）

我们在单台 Windows 11 主机上完成了千万元素 TOPSIS 单线程基准与分段剖析，将瘦高矩阵 `1M×10` 的主要瓶颈定位至 `order.sort_by`，并验证合入了 `O(1)` 额外空间的自适应精确排序调度（当前位于 `main` 分支 [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)，**不包含**在 `v0.1.0` 发布标签中）。独立 Linux 物理机性能复现尚待完成。

![自适应排名合入前后生产 API 加速比](docs/research/figures/07_production_before_after.svg)

详见完整研究报告（[简体中文](docs/research/adaptive-ranking.zh-CN.md) · [English](docs/research/adaptive-ranking.md)）、[复现指南](docs/research/reproduction.md) 与 [基准方案](docs/research/benchmark-methodology.md)。

## 局限性

- Blood 语言本身仍处于 pre-alpha（`0.0.23`），上游编译器接口与 Windows 支持可能继续变化。
- 极差标准化与熵权依赖当前样本极值与分布，增删方案可能导致排名逆转。
- 当归一化值极度接近 `1.0` 时，`d_plus` 中的 `1.0 - z` 减法会放大固有舍入误差（实测最大相对误差 `7.017e-13`，仍远低于 `1e-10` 契约）。
- `1e-12` 并列阈值严格作用于 IEEE-754 `f64` 结果（例如 `0.5 - (0.5 - 1e-12) ≈ 1.0000889e-12 > 1e-12`）。
- `supplier` 与 `sustainability` 示例数据集为合成数据，仅用于演示。

## 目录结构

```text
workspace.blood
packages/mcdm/         核心库及单元/性质测试
examples/equipment/    内置与 CSV 设备选型 CLI 示例
examples/supplier/     合成供应商评价示例与 Decimal 核对脚本
examples/sustainability/ 合成城市可持续发展示例与 Decimal 核对脚本
bench/mcdm_bench/      blood bench 套件（迭代无关 FNV-1a 摘要）
benchmarks/cross-language/ 跨语言数据协议、四语言运行器、数值对照与计时框架
validation/            固定 Python Decimal 基准与 301 用例跨语言对照
docs/algorithms/       数学规格、复杂度与参考文献
docs/assets/           概览 SVG 与可复现生成脚本
docs/research/         生态快照与跨语言基准研究方案
docs/releases/         正式发布说明
```

## 参与贡献与许可证

本项目优先采用异步、基于仓库的社区协作方式。详见 [CONTRIBUTING.md](CONTRIBUTING.md)、[SECURITY.md](SECURITY.md)、[CHANGELOG.md](CHANGELOG.md) 与 [ROADMAP.md](ROADMAP.md)。

本项目基于 [MIT License](LICENSE) 开源。
