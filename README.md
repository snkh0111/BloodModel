<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/bloodmodel-banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/brand/bloodmodel-banner-light.svg" />
  <img alt="BloodModel — Mathematical modeling and multi-criteria decision making library in Blood" src="docs/assets/brand/bloodmodel-banner-light.svg" width="100%" />
</picture>

**Native mathematical modeling and multi-criteria decision making in [Blood](https://github.com/anomalyco/blood).**  

**[Launch Playground](https://snkh0111.github.io/BloodModel/playground/)** · No installation or sign-in required.

Compare alternatives across cost and benefit criteria with TOPSIS. Blood runs locally in your browser via WebAssembly. Export the results or generate a Blood project to reproduce the calculation.

[Project Website](https://snkh0111.github.io/BloodModel/) · [English](README.md) · [简体中文](README.zh-CN.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Blood 0.0.23](https://img.shields.io/badge/Blood-0.0.23-B42336.svg)](https://github.com/anomalyco/blood)

[Quick Start](#quick-start) · [Research](#research-highlight) · [Examples](#examples) · [Documentation](#documentation) · [Reproduction](docs/research/reproduction.md)

</div>

---

| `301` validation cases | `147,964` numerical checks | `2.67×` faster TOPSIS\* |
| :---: | :---: | :---: |
| Fixed-seed random, extreme, error & property tests vs. 80-digit Python `Decimal` | `0` failures, `276/276` exact rank matches, `47` property pairs | `1M × 10` single-threaded Windows benchmark (`main` adaptive vs. previous stable sort)\* |

<sub>\* Scope: `2.671×` paired geometric speedup (`295.50 → 113.23 ms`, 95% t-CI `[2.493, 2.862]`, `10` isolated rounds) compares BloodModel's adaptive ranking (`0.2.0`) against its own previous `sort_by` implementation — **not** against Rust or NumPy, and **not** included in the `v0.1.0` release tag. Dedicated Linux performance reproduction remains pending. See [methodology and limitations](docs/research/adaptive-ranking.md#12-limitations).</sub>

## Research Highlight

### Adaptive Ranking in Blood: Profiling and Optimizing TOPSIS on One Million Alternatives

In a single-threaded Windows 11 study across 10M-element matrices, instrumented profiling showed that `order.sort_by` dominated the observed runtime gap on tall `1M × 10` TOPSIS workloads. Replacing it blindly with `order.sort_unstable_by` accelerated random inputs but introduced reproducible regressions on nearly descending scores. Starting in BloodModel `0.2.0` (commit [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)), the library uses a lightweight `O(1)`-space adjacent-violation dispatcher (`1/20 = 5%` empirical threshold, `V = 0` skip-sort path) while preserving exact IEEE-754 order and `1e-12` non-chaining competition ranks.

![Production API speedup comparing adaptive ranking against original stable sort](docs/research/figures/07_production_before_after.svg)

[Read the research report](docs/research/adaptive-ranking.md) · [中文研究报告](docs/research/adaptive-ranking.zh-CN.md) · [Explore the data](docs/research/data/README.md) · [Reproduce the study](docs/research/reproduction.md) · [Benchmark methodology](docs/research/benchmark-methodology.md)

### Follow-up Study: Sorting a Million Scores in Blood (`0.0.23` vs `0.0.24`)

In a controlled Windows 11 study (`1,280` synthetic timings, `560` TOPSIS ranking-phase timings, and `150` isolated peak-memory probes), `std.Vec.sort_by_key` achieved a **14.56×** paired geometric-mean speedup over `std.Vec.sort_by` on `1M` random finite `f64` scores sorted via `u64` indices (Blood `0.0.24`, 95% CI `[13.39, 15.79]`), and **4.86×** over `v0.2.0`'s adaptive ranking strategy on the TOPSIS **ranking phase only** (`224.55 → 45.37 ms`), at a descriptive peak Working Set delta of **+30.57 MiB** (`+32.06 B/elem`). Production code in `v0.2.0` remains unchanged; monotone/constant inputs still favor skipping sort or `sort_by`.

[Project article](https://snkh0111.github.io/BloodModel/articles/sorting-a-million-scores-in-blood/) · [Interactive explorer](https://snkh0111.github.io/BloodModel/research/) · [Sorting performance report](docs/research/sorting-performance.md) · [中文报告](docs/research/sorting-performance.zh-CN.md) · [Minimal Blood repro](benchmarks/cross-language/profiling/sorting/minimal/README.md) · [Summary data](docs/research/sorting-data/README.md) · [Figures](docs/research/sorting-figures/)

## Quick Start

Requires [Blood](https://github.com/anomalyco/blood) **`0.0.23`** (compiler version) and Clang `16+`. The latest released library version is **`BloodModel v0.2.0`** (includes adaptive ranking).

```sh
blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm
blood pkg lock
```

Minimal complete example evaluating three devices (`validation/case.csv`) on performance (`+`, benefit) and cost (`-`, cost) with `entropy_topsis`:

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

For full `package.blood` setup, Blood `0.0.23` `.Path` limitations, error handling, and repository test commands, see [docs/getting-started.md](docs/getting-started.md).

## Examples

| Example | Use case | Methods | Source |
|---|---|---|---|
| `equipment` | Fixed validation case (`validation/case.csv`, 3 devices × 2 criteria) | Equal-weight & Entropy-TOPSIS | [`examples/equipment`](examples/equipment/equipment.blood) · `blood run equipment.main` |
| `supplier` | **Synthetic** demo (6 suppliers × 5 criteria) | Equal, preference & Entropy-TOPSIS | [`examples/supplier`](examples/supplier/README.md) · `blood run supplier.main` |
| `sustainability` | **Synthetic** demo (6 cities × 6 criteria) | Equal & Entropy-TOPSIS | [`examples/sustainability`](examples/sustainability/README.md) · `blood run sustainability.main` |

## Numerical Reliability

- Independent 80-digit Python `Decimal` reference (`validation/compare.py`): **301 cases**, **147,964 checks**, **0 failures**, **276/276 exact rank matches**.
- **66 automated Blood tests** (`58` in `v0.1.0`) passing on both VM and native engines, plus cross-platform CI (`ubuntu-24.04`, `windows-2022`).
- Neumaier compensated summation, exact power-of-two scaling, overflow-safe weights, dual-path near-uniform entropy stabilization, and typed zero-based error enums.
- Empirical validation checks specified cases and tolerances — it is **not** a formal proof of zero error across all floating-point inputs. See [docs/validation.md](docs/validation.md).

## Documentation

| Guide | Contents |
|---|---|
| [Project Website](https://snkh0111.github.io/BloodModel/) | Bilingual documentation portal, interactive sorting explorer, and technical articles |
| [Getting Started](docs/getting-started.md) | Requirements, standalone `.Git` installation, full consumer example, local test commands |
| [API Reference](docs/api.md) | Types, functions, zero-based error enums, and known limitations |
| [Validation & Benchmarks](docs/validation.md) | Numerical contract, `validation/compare.py`, and single-language `blood bench` reference |
| [Algorithm Specs](docs/algorithms/entropy-topsis.md) | Formulas, complexity, boundary rules, and verified academic citations |
| [Research Notes](docs/research/README.md) | Bilingual research reports, reproducible figures, public summary datasets, and ecosystem snapshot |
| [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) | Planned directions and release history (`v0.1.0`, `v0.2.0`) |

## Project Background

BloodModel was initiated by [snkh0111](https://github.com/snkh0111) to explore mathematical modeling and scientific computing in Blood. The project focuses on multi-criteria decision making, numerical reliability, and reproducible cross-language research.

**Project Lead & Maintainer:** [snkh0111](https://github.com/snkh0111) · See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for guidelines.

Released under the [MIT License](LICENSE).
