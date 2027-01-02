<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/bloodmodel-banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/brand/bloodmodel-banner-light.svg" />
  <img alt="BloodModel — 使用 Blood 原生编写的数学建模与多准则决策算法库" src="docs/assets/brand/bloodmodel-banner-light.svg" width="100%" />
</picture>

**使用 [Blood](https://github.com/anomalyco/blood) 原生编写的数学建模与多准则决策（MCDM）算法库。**

### 从表格数据到可独立复算的决策结论。

粘贴 Excel 数据、对比候选方案、生成可运行的 Blood 代码。  
计算通过 WebAssembly 在浏览器本地完成，无需安装环境，也无需登录账号。

**[在线体验](https://snkh0111.github.io/BloodModel/playground/?lang=zh)** · [技术文章](https://snkh0111.github.io/BloodModel/zh/articles/spreadsheet-to-blood/) · [设备选型实战教程](docs/tutorials/equipment-selection.zh-CN.md) · [项目网站](https://snkh0111.github.io/BloodModel/zh/) · [English](README.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Blood 0.0.23](https://img.shields.io/badge/Blood-0.0.23-B42336.svg)](https://github.com/anomalyco/blood)

<br />

<a href="https://snkh0111.github.io/BloodModel/playground/?lang=zh">
  <img src="docs/assets/showcase/playground-zh-desktop.png" alt="BloodModel 中文工作台在浏览器本地运行 Blood WebAssembly 计算默认 3×2 设备评价矩阵，方案 A 排名第 1（得分 0.564185），性能熵权 43.58%，成本熵权 56.42%" width="100%" />
</a>

[三步快速体验](#三步快速体验) · [可复算案例](#可复算案例设备选型) · [原生安装](#快速开始原生-blood) · [研究亮点](#研究亮点) · [文档导航](#文档导航)

</div>

---

## 三步快速体验

试用 BloodModel 无需安装编译器、注册账号或上传表格：

1. **粘贴表格数据：** 打开[中文 Playground](https://snkh0111.github.io/BloodModel/playground/?lang=zh)，点击**从 Excel 粘贴**（或直接编辑单元格），确认各指标的效益型/成本型方向。
2. **浏览器本地计算：** 独立 Web Worker 在本机运行由原生 Blood `0.0.23` 编译的 WebAssembly 模块，完成 Min-Max 归一化、Shannon 熵权与 TOPSIS 计算，矩阵数据不会上传至服务器。
3. **导出与独立复算：** 支持导出全表 CSV/TSV（最高 100,000 单元格），或生成包含 `main.blood`、`package.blood`、`README.md` 的独立 3 文件 Blood 工程（最高 1,000 单元格），供本地独立编译复算。

归一化热力图、正负理想解距离图、代码生成弹窗与移动端效果见[设备选型实战教程](docs/tutorials/equipment-selection.zh-CN.md)与 [`docs/assets/showcase/`](docs/assets/showcase/)。

---

## 可复算案例：设备选型

仓库自带一个简洁的合成教学示例（`validation/case.csv`），在**性能**（效益型，越大越好）与**成本**（成本型，越小越好）两个冲突指标下对比三套候选设备：

| 方案 | 性能（↑ 效益型） | 成本（↓ 成本型） |
|:---|---:|---:|
| A | 60 | 100 |
| B | 75 | 130 |
| C | 90 | 140 |

同一组数据在不同赋权假设下会产生显著不同的排名：

| 赋权方式 | 权重 `[性能, 成本]` | 得分 `[A, B, C]` | 排名 `[A, B, C]` |
|:---|:---|:---|:---|
| **熵权 TOPSIS**（反映样本离散度） | `[0.435815, 0.564185]` | `[0.564185, 0.352908, 0.435815]` | **`[1, 3, 2]`** |
| **主观权重**（决策者偏好） | `[0.700000, 0.300000]` | `[0.300000, 0.462445, 0.700000]` | **`[3, 2, 1]`** |
| **等权重**（交叉参考） | `[0.500000, 0.500000]` | `[0.500000, 0.382782, 0.500000]` | **`[1, 3, 1]`**（并列） |

> 熵权反映样本指标的信息离散程度，**不等同于**决策者偏好；排名依赖候选集、指标方向、归一化方法与权重选择。完整推导步骤、CSV 导出注意事项与 3 文件本地复算命令见：**[设备选型实战教程 (ZH)](docs/tutorials/equipment-selection.zh-CN.md)** · **[Equipment Selection Tutorial (EN)](docs/tutorials/equipment-selection.md)**。

---

## 快速开始（原生 Blood）

> 只是想先用自己的表格试算？直接使用上方的[在线 Playground](https://snkh0111.github.io/BloodModel/playground/?lang=zh)，无需安装任何环境。

如需本地原生编译，请安装 [Blood](https://github.com/anomalyco/blood) **`0.0.23`**（编译器版本）与 Clang `16+`。当前最新正式发布版本为 **`BloodModel v0.2.0`**（包含自适应排名）。

```sh
blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm
blood pkg lock
```

最小完整示例：使用 `entropy_topsis` 评价上述三套设备：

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
        let auto = mcdm.entropy_topsis(m)?
        let equal = mcdm.topsis(auto.normalized, [1.0, 1.0])?
        assert equal.ranks == [1, 3, 1]
        assert auto.evaluation.ranks == [1, 3, 2]
        std.sys.Stdio.write_out(std.bytes.of_str(
            "entropy ranks: ${auto.evaluation.ranks[0]}, ${auto.evaluation.ranks[1]}, ${auto.evaluation.ranks[2]}\n"
        ))?
    }
}
```

```text
Equal weights   [0.500000, 0.500000]  ->  A 0.500000 (#1), B 0.382782 (#3), C 0.500000 (#1)
Entropy weights [0.435815, 0.564185]  ->  A 0.564185 (#1), B 0.352908 (#3), C 0.435815 (#2)
```

完整 `package.blood` 依赖配置、Blood `0.0.23` `.Path` 限制、错误处理示例与本地测试命令见 [docs/getting-started.md](docs/getting-started.md)。

## AHP 设备采购示例（开发分支）

在 `main` 分支运行 `blood run ahp_procurement.main`，比较性能、成本、可靠性和能耗。[AHP 与 AHP-TOPSIS 教程](docs/algorithms/ahp.zh-CN.md)介绍如何构造互反判断矩阵、比较主特征向量法与行几何平均法的权重，并在排名前排查矛盾判断。v0.2.0 标签暂未包含 AHP。在线 [Playground](https://snkh0111.github.io/BloodModel/playground/?lang=zh) 通过 WebAssembly 在本地运行 AHP-TOPSIS（1–15 个指标），支持导出判断矩阵、AHP 原始权重与有效权重以及一致性诊断 CSV/TSV，并可生成以 `rev` 固定到公开 `main` 提交 `f811b64048c1ef4c9800882c3b00513b4f4d41a2` 的独立 Blood 工程用于复算。CRITIC-TOPSIS 同样已在 Playground 提供，见下文。

## CRITIC 赋权（开发分支）

使用 `main` 分支源码时，可调用 `mcdm.critic_weights(normalized)?` 或 `mcdm.critic_topsis(matrix)?`。设备案例的性能、成本权重分别为 0.489996 和 0.510004，A、B、C 得分为 0.510004、0.378120、0.489996，排序仍为 A、C、B。详见[接口、边界与复算命令](docs/algorithms/critic-design.zh-CN.md)。v0.2.0 标签暂不包含这些接口。在线 [Playground](https://snkh0111.github.io/BloodModel/playground/?lang=zh) 通过 WebAssembly 在本地运行 CRITIC-TOPSIS，支持导出 CRITIC 权重明细，并可生成以 `rev` 固定到公开 `main` 提交 `e66a9698ff6374c413035d805d7ad0b71e698b60` 的独立 Blood 工程用于复算。

## 组合赋权（开发分支）

使用 `main` 分支源码时，可通过 `mcdm.combine_weights_linear`、`mcdm.combine_weights_geometric`、`mcdm.combine_weights_alpha` 或 `mcdm.combined_topsis` 聚合手动、等权、熵权、CRITIC 以及通过一致性检查的 AHP 权重来源。运行 `blood run combined_procurement.main` 查看四设备 AHP + Entropy + CRITIC 组合教学案例。详见[组合赋权公式、零权重规则、错误类型与复算命令](docs/algorithms/combined-weighting.zh-CN.md)。组合赋权与 AHP 均为 `main` 分支能力；v0.2.0 标签和在线工作台暂不包含这些接口。CRITIC-TOPSIS 本身已可在在线工作台使用。

## 应用案例

| 案例 | 场景与数据说明 | 方法 | 源码与运行命令 |
|---|---|---|---|
| `equipment` | 固定验证基准（`validation/case.csv`，3 设备 × 2 指标） | 等权与 Entropy-TOPSIS | [`examples/equipment`](examples/equipment/equipment.blood) · `blood run equipment.main` |
| `supplier` | **合成教学数据**（6 供应商 × 5 指标） | 等权、偏好权重与 Entropy-TOPSIS | [`examples/supplier`](examples/supplier/README.md) · `blood run supplier.main` |
| `sustainability` | **合成教学数据**（6 城市 × 6 指标） | 等权与 Entropy-TOPSIS | [`examples/sustainability`](examples/sustainability/README.md) · `blood run sustainability.main` |
| `combined_procurement` | **合成教学数据**（4 设备 × 4 指标，复用 AHP 案例） | AHP + Entropy + CRITIC 线性与几何组合 | [`examples/combined_procurement`](examples/combined_procurement/main.blood) · `blood run combined_procurement.main` |

## 数值可靠性

| `301` 个验证用例 | `147,964` 项数值检查 | `2.67×` TOPSIS 加速\* |
| :---: | :---: | :---: |
| 固定种子随机、极端尺度、错误契约与性质测试（对照 80 位 Python `Decimal`） | `0` 失败、`276/276` 排名精确一致、`47` 组性质对照 | `1M × 10` 单线程 Windows 基准（`main` 自适应排序 vs. 原稳定排序）\* |

<sub>\* 口径说明：`2.671×` 配对几何平均加速（`295.50 → 113.23 ms`，95% t-CI `[2.493, 2.862]`，`10` 轮独立进程）是 BloodModel 自适应排序（`0.2.0`）相对自身原 `sort_by` 实现的对比——**并非**相对 Rust 或 NumPy 的加速，且**不包含**在 `v0.1.0` 发布标签中。独立 Linux 物理机性能复现尚待完成。详见[方法与局限性](docs/research/adaptive-ranking.zh-CN.md#12-局限性)。</sub>

- 独立 80 位 Python `Decimal` 参考验证（`validation/compare.py`）：**301 个用例**、**147,964 项检查**、**0 失败**、**276/276 排名精确一致**。
- TOPSIS 极端数值独立参考（`validation/test_topsis_reference.py`、`validation/compare_topsis.py`）：**149 个用例**，覆盖次正规/正规边界、极端与易丢失权重、单侧零距离与双侧极小距离、最终下溢、真实并列、容差阶梯、整体缩放与行列置换；VM 与原生引擎均 **149/149 排名精确一致**，结构零 `235` 项、合法最终下溢 `70` 项，最大相对误差 `2.51e-16`，次正规最大 ULP `1`。
- 双平台 CI（`ubuntu-24.04`、`windows-2022`）在 VM 与原生引擎上持续运行 [Blood 自动化测试](docs/validation.md)。
- 采用 Neumaier 补偿求和、精确 2 的幂次缩放、防溢出权重归一化、近均匀熵双路径抗抵消保护及 0 基类型化错误枚举。
- 数值验证覆盖既定用例与容差契约，**并非**对所有可能浮点输入的形式化零误差证明。详见 [docs/validation.md](docs/validation.md)。

## 研究亮点

### Blood 中的自适应排名：百万方案 TOPSIS 的性能剖析与优化

在单线程 Windows 11 千万元素矩阵研究中，插桩剖析显示 `order.sort_by` 主导了瘦高矩阵 `1M × 10` TOPSIS 的观测耗时差距；简单替换为 `order.sort_unstable_by` 虽加速随机输入，却在近乎降序输入上引入可复现的性能回退。自 BloodModel `0.2.0`（[`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)）起，库内采用 `O(1)` 额外空间的相邻降序违反率调度（`1/20 = 5%` 经验阈值、含 `V = 0` 跳过排序快路径），完全保留精确 `f64` 比较与 `1e-12` 非链式竞赛排名语义。

![自适应排名合入前后生产 API 加速比](docs/research/figures/07_production_before_after.svg)

[中文研究报告](docs/research/adaptive-ranking.zh-CN.md) · [English Report](docs/research/adaptive-ranking.md) · [查看汇总数据](docs/research/data/README.md) · [复现指南](docs/research/reproduction.md) · [基准方案](docs/research/benchmark-methodology.md)

### 后续研究：Blood 百万级分数排序（`0.0.23` vs `0.0.24`）

在一项受控单线程 Windows 11 实验（`1,280` 条合成计时、`560` 条 TOPSIS 排名阶段计时与 `150` 条独立进程峰值内存探测）中，针对百万随机有限 `f64` 分数的 `u64` 间接索引排序，`std.Vec.sort_by_key` 相对 `std.Vec.sort_by` 取得 **14.56×** 配对几何平均加速比（Blood `0.0.24`，95% CI `[13.39, 15.79]`），在 TOPSIS **排名阶段**相对 `v0.2.0` 当前自适应策略取得 **4.86×** 加速比（`224.55 → 45.37 ms`），代价为描述性峰值 Working Set 增量 **+30.57 MiB**（`+32.06 B/elem`）。`v0.2.0` 生产算法未作变更；在有序或常值输入上仍应保留跳过排序或 `sort_by`。

[技术文章](https://snkh0111.github.io/BloodModel/zh/articles/sorting-a-million-scores-in-blood/) · [交互性能图](https://snkh0111.github.io/BloodModel/zh/research/) · [排序性能研究报告](docs/research/sorting-performance.zh-CN.md) · [English Report](docs/research/sorting-performance.md) · [独立最小复现](benchmarks/cross-language/profiling/sorting/minimal/README.md) · [脱敏聚合数据](docs/research/sorting-data/README.md) · [研究图表](docs/research/sorting-figures/)

## 文档导航

| 文档 | 内容说明 |
|---|---|
| [项目网站](https://snkh0111.github.io/BloodModel/zh/) | 中英文文档入口、交互式排序性能图与原创技术文章 |
| [技术文章：从表格到可复算 Blood 代码](https://snkh0111.github.io/BloodModel/zh/articles/spreadsheet-to-blood/) | 介绍 43 KiB 零导入 WebAssembly 模块如何在浏览器 Web Worker 中运行熵权 TOPSIS |
| [设备选型实战教程](docs/tutorials/equipment-selection.zh-CN.md) | 熵权 TOPSIS 与主观赋权对比推导及独立复算步骤 |
| [快速开始](docs/getting-started.md) | 环境要求、独立项目 `.Git` 接入、完整示例与本地测试命令 |
| [API 参考](docs/api.md) | 核心类型、函数签名、0 基错误枚举与已知局限 |
| [验证与基准](docs/validation.md) | 数值稳定性契约、`validation/compare.py` 与 `blood bench` 单语言参考 |
| [算法规格](docs/algorithms/entropy-topsis.md) | 数学公式、复杂度、边界条件与经核实参考文献 |
| [组合赋权](docs/algorithms/combined-weighting.zh-CN.md) | 多来源线性与几何组合、零权重语义、常数列处理、AHP 一致性检查、错误与复算 |
| [研究笔记](docs/research/README.md) | 中英文研究报告、可复现图表、公开汇总数据集与生态调研 |
| [路线图](ROADMAP.md) · [变更日志](CHANGELOG.md) | 技术规划与版本变更记录（`v0.1.0`、`v0.2.0`） |

## 项目背景

BloodModel 由 [snkh0111](https://github.com/snkh0111) 发起并主导，致力于探索使用 Blood 进行数学建模与科学计算，重点聚焦多准则决策、数值可靠性以及可复现的跨语言研究。

**项目发起人与维护者：** [snkh0111](https://github.com/snkh0111) · 参与贡献与安全反馈见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。

本项目基于 [MIT License](LICENSE) 开源。
