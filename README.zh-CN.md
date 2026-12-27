<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/bloodmodel-banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/brand/bloodmodel-banner-light.svg" />
  <img alt="BloodModel — 使用 Blood 原生编写的数学建模与多准则决策算法库" src="docs/assets/brand/bloodmodel-banner-light.svg" width="100%" />
</picture>

**使用 [Blood](https://github.com/anomalyco/blood) 原生编写的数学建模与多准则决策（MCDM）算法库。**  

**[在线体验](https://snkh0111.github.io/BloodModel/playground/?lang=zh)** · 无需安装或登录

输入成本与效益指标，用 TOPSIS 比较方案并查看排名。Blood 通过 WebAssembly 在浏览器本地计算。你可以导出结果，也可以生成 Blood 项目并独立复算。

[项目网站](https://snkh0111.github.io/BloodModel/zh/) · [English](README.md) · [简体中文](README.zh-CN.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Blood 0.0.23](https://img.shields.io/badge/Blood-0.0.23-B42336.svg)](https://github.com/anomalyco/blood)

[快速开始](#快速开始) · [研究亮点](#研究亮点) · [应用案例](#应用案例) · [文档导航](#文档导航) · [复现指南](docs/research/reproduction.md)

</div>

---

| `301` 个验证用例 | `147,964` 项数值检查 | `2.67×` TOPSIS 加速\* |
| :---: | :---: | :---: |
| 固定种子随机、极端尺度、错误契约与性质测试（对照 80 位 Python `Decimal`） | `0` 失败、`276/276` 排名精确一致、`47` 组性质对照 | `1M × 10` 单线程 Windows 基准（`main` 自适应排序 vs. 原稳定排序）\* |

<sub>\* 口径说明：`2.671×` 配对几何平均加速（`295.50 → 113.23 ms`，95% t-CI `[2.493, 2.862]`，`10` 轮独立进程）是 BloodModel 自适应排序（`0.2.0`）相对自身原 `sort_by` 实现的对比——**并非**相对 Rust 或 NumPy 的加速，且**不包含**在 `v0.1.0` 发布标签中。独立 Linux 物理机性能复现尚待完成。详见[方法与局限性](docs/research/adaptive-ranking.zh-CN.md#12-局限性)。</sub>

## 研究亮点

### Blood 中的自适应排名：百万方案 TOPSIS 的性能剖析与优化

在单线程 Windows 11 千万元素矩阵研究中，插桩剖析显示 `order.sort_by` 主导了瘦高矩阵 `1M × 10` TOPSIS 的观测耗时差距；简单替换为 `order.sort_unstable_by` 虽加速随机输入，却在近乎降序输入上引入可复现的性能回退。自 BloodModel `0.2.0`（[`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)）起，库内采用 `O(1)` 额外空间的相邻降序违反率调度（`1/20 = 5%` 经验阈值、含 `V = 0` 跳过排序快路径），完全保留精确 `f64` 比较与 `1e-12` 非链式竞赛排名语义。

![自适应排名合入前后生产 API 加速比](docs/research/figures/07_production_before_after.svg)

[中文研究报告](docs/research/adaptive-ranking.zh-CN.md) · [English Report](docs/research/adaptive-ranking.md) · [查看汇总数据](docs/research/data/README.md) · [复现指南](docs/research/reproduction.md) · [基准方案](docs/research/benchmark-methodology.md)

### 后续研究：Blood 百万级分数排序（`0.0.23` vs `0.0.24`）

在一项受控单线程 Windows 11 实验（`1,280` 条合成计时、`560` 条 TOPSIS 排名阶段计时与 `150` 条独立进程峰值内存探测）中，针对百万随机有限 `f64` 分数的 `u64` 间接索引排序，`std.Vec.sort_by_key` 相对 `std.Vec.sort_by` 取得 **14.56×** 配对几何平均加速比（Blood `0.0.24`，95% CI `[13.39, 15.79]`），在 TOPSIS **排名阶段**相对 `v0.2.0` 当前自适应策略取得 **4.86×** 加速比（`224.55 → 45.37 ms`），代价为描述性峰值 Working Set 增量 **+30.57 MiB**（`+32.06 B/elem`）。`v0.2.0` 生产算法未作变更；在有序或常值输入上仍应保留跳过排序或 `sort_by`。

[技术文章](https://snkh0111.github.io/BloodModel/zh/articles/sorting-a-million-scores-in-blood/) · [交互性能图](https://snkh0111.github.io/BloodModel/zh/research/) · [排序性能研究报告](docs/research/sorting-performance.zh-CN.md) · [English Report](docs/research/sorting-performance.md) · [独立最小复现](benchmarks/cross-language/profiling/sorting/minimal/README.md) · [脱敏聚合数据](docs/research/sorting-data/README.md) · [研究图表](docs/research/sorting-figures/)

## 快速开始

环境要求：[Blood](https://github.com/anomalyco/blood) **`0.0.23`**（编译器版本）与 Clang `16+`。当前最新正式发布版本为 **`BloodModel v0.2.0`**（包含自适应排名）。

```sh
blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm
blood pkg lock
```

最小完整示例：使用 `entropy_topsis` 按性能（`+`，效益型）与成本（`-`，成本型）评价三套设备（`validation/case.csv`）：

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

## 应用案例

| 案例 | 场景与数据说明 | 方法 | 源码与运行命令 |
|---|---|---|---|
| `equipment` | 固定验证基准（`validation/case.csv`，3 设备 × 2 指标） | 等权与 Entropy-TOPSIS | [`examples/equipment`](examples/equipment/equipment.blood) · `blood run equipment.main` |
| `supplier` | **合成教学数据**（6 供应商 × 5 指标） | 等权、偏好权重与 Entropy-TOPSIS | [`examples/supplier`](examples/supplier/README.md) · `blood run supplier.main` |
| `sustainability` | **合成教学数据**（6 城市 × 6 指标） | 等权与 Entropy-TOPSIS | [`examples/sustainability`](examples/sustainability/README.md) · `blood run sustainability.main` |

## 数值可靠性

- 独立 80 位 Python `Decimal` 参考验证（`validation/compare.py`）：**301 个用例**、**147,964 项检查**、**0 失败**、**276/276 排名精确一致**。
- **66 项自动化 Blood 测试**（`v0.1.0` 为 `58` 项）通过 VM 与原生双引擎，双平台 CI（`ubuntu-24.04`、`windows-2022`）持续验证。
- 采用 Neumaier 补偿求和、精确 2 的幂次缩放、防溢出权重归一化、近均匀熵双路径抗抵消保护及 0 基类型化错误枚举。
- 数值验证覆盖既定用例与容差契约，**并非**对所有可能浮点输入的形式化零误差证明。详见 [docs/validation.md](docs/validation.md)。

## 文档导航

| 文档 | 内容说明 |
|---|---|
| [项目网站](https://snkh0111.github.io/BloodModel/zh/) | 中英文文档入口、交互式排序性能图与原创技术文章 |
| [快速开始](docs/getting-started.md) | 环境要求、独立项目 `.Git` 接入、完整示例与本地测试命令 |
| [API 参考](docs/api.md) | 核心类型、函数签名、0 基错误枚举与已知局限 |
| [验证与基准](docs/validation.md) | 数值稳定性契约、`validation/compare.py` 与 `blood bench` 单语言参考 |
| [算法规格](docs/algorithms/entropy-topsis.md) | 数学公式、复杂度、边界条件与经核实参考文献 |
| [研究笔记](docs/research/README.md) | 中英文研究报告、可复现图表、公开汇总数据集与生态调研 |
| [路线图](ROADMAP.md) · [变更日志](CHANGELOG.md) | 技术规划与版本变更记录（`v0.1.0`、`v0.2.0`） |

## 项目背景

BloodModel 由 [snkh0111](https://github.com/snkh0111) 发起并主导，致力于探索使用 Blood 进行数学建模与科学计算，重点聚焦多准则决策、数值可靠性以及可复现的跨语言研究。

**项目发起人与维护者：** [snkh0111](https://github.com/snkh0111) · 参与贡献与安全反馈见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 [SECURITY.md](SECURITY.md)。

本项目基于 [MIT License](LICENSE) 开源。
