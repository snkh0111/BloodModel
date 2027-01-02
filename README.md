<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/brand/bloodmodel-banner-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/brand/bloodmodel-banner-light.svg" />
  <img alt="BloodModel — Native Blood library for mathematical modeling and multi-criteria decision analysis" src="docs/assets/brand/bloodmodel-banner-light.svg" width="100%" />
</picture>

**Native [Blood](https://github.com/anomalyco/blood) library for mathematical modeling and multi-criteria decision analysis.**

### From spreadsheets to reproducible decisions.

Paste your data, compare alternatives, and generate runnable Blood code.  
Calculations run locally in your browser through WebAssembly — no installation or sign-in required.

**[Launch Playground](https://snkh0111.github.io/BloodModel/playground/)** · [Engineering Article](https://snkh0111.github.io/BloodModel/articles/spreadsheet-to-blood/) · [Equipment Selection Tutorial](docs/tutorials/equipment-selection.md) · [Project Website](https://snkh0111.github.io/BloodModel/) · [简体中文](README.zh-CN.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Blood 0.0.23](https://img.shields.io/badge/Blood-0.0.23-B42336.svg)](https://github.com/anomalyco/blood)

<br />

<a href="https://snkh0111.github.io/BloodModel/playground/">
  <img src="docs/assets/showcase/playground-en-desktop.png" alt="BloodModel Playground running Entropy-TOPSIS locally in the browser on the default 3×2 equipment evaluation matrix, showing Option A ranked #1 with score 0.564185 and criterion weights of 43.58% for Performance and 56.42% for Cost" width="100%" />
</a>

[How It Works](#try-it-in-three-steps) · [Case Study](#reproducible-case-study-equipment-selection) · [Native Install](#quick-start-native-blood) · [Research](#research-highlight) · [Documentation](#documentation)

</div>

---

## Try It in Three Steps

No compiler, account, or backend upload is required to try BloodModel:

1. **Paste your spreadsheet data:** Open the [Playground](https://snkh0111.github.io/BloodModel/playground/) and click **Paste from Excel** (or edit the matrix directly) to import rows, criterion names, and benefit/cost directions.
2. **Compute locally via WebAssembly:** A Web Worker runs the native Blood `0.0.23` WASM module inside your browser, computing Min-Max normalization, Shannon entropy weights, and TOPSIS distances/scores without sending your matrix to a server.
3. **Export and reproduce independently:** Download CSV/TSV tables (up to 100,000 cells) or generate a standalone 3-file Blood project (`main.blood`, `package.blood`, `README.md` for up to 1,000 cells) to re-run locally with Blood `0.0.23`.

For visual inspection of the normalized heatmap, ideal distance map, generated code panel, and mobile layout, see the [case study tutorial](docs/tutorials/equipment-selection.md) and [`docs/assets/showcase/`](docs/assets/showcase/).

---

## Reproducible Case Study: Equipment Selection

A compact synthetic teaching example (`validation/case.csv`) evaluates three devices across **Performance** (benefit, higher is better) and **Cost** (cost, lower is better):

| Alternative | Performance (↑ Benefit) | Cost (↓ Cost) |
|:---|---:|---:|
| A | 60 | 100 |
| B | 75 | 130 |
| C | 90 | 140 |

Different weighting assumptions produce very different rankings on the exact same data:

| Weighting Scheme | Weights `[Performance, Cost]` | Scores `[A, B, C]` | Ranks `[A, B, C]` |
|:---|:---|:---|:---|
| **Entropy-TOPSIS** (data dispersion) | `[0.435815, 0.564185]` | `[0.564185, 0.352908, 0.435815]` | **`[1, 3, 2]`** |
| **Manual weights** (user preference) | `[0.700000, 0.300000]` | `[0.300000, 0.462445, 0.700000]` | **`[3, 2, 1]`** |
| **Equal weights** (reference) | `[0.500000, 0.500000]` | `[0.500000, 0.382782, 0.500000]` | **`[1, 3, 1]`** (tie) |

> Entropy weights reflect sample dispersion, **not** decision-maker preference. Rankings depend on the candidate set, directions, normalization, and weights. Read the full step-by-step walkthrough with formulas, CSV export guidance, and standalone Blood reproduction commands: **[Equipment Selection Tutorial (EN)](docs/tutorials/equipment-selection.md)** · **[设备选型实战教程 (ZH)](docs/tutorials/equipment-selection.zh-CN.md)**.

---

## Quick Start (Native Blood)

> Just want to test a dataset? Use the [browser Playground](https://snkh0111.github.io/BloodModel/playground/) above — no installation needed.

For native compilation, install [Blood](https://github.com/anomalyco/blood) **`0.0.23`** (compiler version) and Clang `16+`. The latest released library version is **`BloodModel v0.2.0`** (includes adaptive ranking).

```sh
blood pkg add github:snkh0111/BloodModel@v0.2.0 --path packages/mcdm
blood pkg lock
```

Minimal complete example evaluating the three devices above with `entropy_topsis`:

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

## AHP procurement example (development branch)

Run `blood run ahp_procurement.main` on `main` to compare performance, cost, reliability and energy use. [AHP and AHP-TOPSIS](docs/algorithms/ahp.md) show how to construct reciprocal judgments, compare eigenvector and geometric weights, and review inconsistent preferences before ranking. AHP is not in the v0.2.0 tag. The [Playground](https://snkh0111.github.io/BloodModel/playground/) runs AHP-TOPSIS locally through WebAssembly (1–15 criteria), exports the judgment matrix, raw vs effective weights and consistency diagnostics as CSV/TSV, and generates a standalone Blood project pinned to the public `main` commit `f811b64048c1ef4c9800882c3b00513b4f4d41a2` with `rev` for reproduction. CRITIC-TOPSIS is also in the Playground, as described below.

## CRITIC weighting (development branch)

With a checkout of `main`, call `mcdm.critic_weights(normalized)?` or `mcdm.critic_topsis(matrix)?`. For the equipment case, CRITIC gives performance and cost weights of 0.489996 and 0.510004. Scores in A/B/C order are 0.510004, 0.378120 and 0.489996. The order remains A, C, B. See the [API, edge cases and verification commands](docs/algorithms/critic-design.md). The v0.2.0 tag does not include these functions. The [Playground](https://snkh0111.github.io/BloodModel/playground/) runs CRITIC-TOPSIS locally through WebAssembly, exports its CRITIC weight detail, and generates a standalone Blood project pinned to the public `main` commit `e66a9698ff6374c413035d805d7ad0b71e698b60` with `rev` for reproduction.

## Combined weighting (development branch)

With a checkout of `main`, aggregate manual, equal, entropy, CRITIC and consistency-checked AHP weight sources with `mcdm.combine_weights_linear`, `mcdm.combine_weights_geometric`, `mcdm.combine_weights_alpha` or `mcdm.combined_topsis`. Run `blood run combined_procurement.main` for the four-device AHP + Entropy + CRITIC teaching case. See [combined weighting formulas, zero-weight rules, error types and verification commands](docs/algorithms/combined-weighting.md). Combined weighting and AHP are `main` capabilities; the v0.2.0 tag and Playground do not include them. CRITIC-TOPSIS itself is available in the Playground.

## Examples

| Example | Use case | Methods | Source |
|---|---|---|---|
| `equipment` | Fixed validation case (`validation/case.csv`, 3 devices × 2 criteria) | Equal-weight & Entropy-TOPSIS | [`examples/equipment`](examples/equipment/equipment.blood) · `blood run equipment.main` |
| `supplier` | **Synthetic** demo (6 suppliers × 5 criteria) | Equal, preference & Entropy-TOPSIS | [`examples/supplier`](examples/supplier/README.md) · `blood run supplier.main` |
| `sustainability` | **Synthetic** demo (6 cities × 6 criteria) | Equal & Entropy-TOPSIS | [`examples/sustainability`](examples/sustainability/README.md) · `blood run sustainability.main` |
| `combined_procurement` | **Synthetic** teaching case (4 devices × 4 criteria, reuses AHP data) | AHP + Entropy + CRITIC linear & geometric combination | [`examples/combined_procurement`](examples/combined_procurement/main.blood) · `blood run combined_procurement.main` |

## Numerical Reliability

| `301` validation cases | `147,964` numerical checks | `2.67×` faster TOPSIS\* |
| :---: | :---: | :---: |
| Fixed-seed random, extreme, error & property tests vs. 80-digit Python `Decimal` | `0` failures, `276/276` exact rank matches, `47` property pairs | `1M × 10` single-threaded Windows benchmark (`main` adaptive vs. previous stable sort)\* |

<sub>\* Scope: `2.671×` paired geometric speedup (`295.50 → 113.23 ms`, 95% t-CI `[2.493, 2.862]`, `10` isolated rounds) compares BloodModel's adaptive ranking (`0.2.0`) against its own previous `sort_by` implementation — **not** against Rust or NumPy, and **not** included in the `v0.1.0` release tag. Dedicated Linux performance reproduction remains pending. See [methodology and limitations](docs/research/adaptive-ranking.md#12-limitations).</sub>

- Independent 80-digit Python `Decimal` reference (`validation/compare.py`): **301 cases**, **147,964 checks**, **0 failures**, **276/276 exact rank matches**.
- Extreme TOPSIS reference (`validation/test_topsis_reference.py`, `validation/compare_topsis.py`): **149 cases** covering subnormal/normal boundaries, extreme and lossy weights, one-sided zero and both-sided tiny distances, final underflow, true ties, tolerance ladders, scaling and permutations; **149/149 exact rank matches** on VM and native engines, `235` structural zeros, `70` legitimate final underflows, maximum relative error `2.51e-16`, maximum subnormal ULP `1`.
- [Automated Blood tests](docs/validation.md) run on both VM and native engines in cross-platform CI (`ubuntu-24.04`, `windows-2022`).
- Neumaier compensated summation, exact power-of-two scaling, overflow-safe weights, dual-path near-uniform entropy stabilization, and typed zero-based error enums.
- Empirical validation checks specified cases and tolerances — it is **not** a formal proof of zero error across all floating-point inputs. See [docs/validation.md](docs/validation.md).

## Research Highlight

### Adaptive Ranking in Blood: Profiling and Optimizing TOPSIS on One Million Alternatives

In a single-threaded Windows 11 study across 10M-element matrices, instrumented profiling showed that `order.sort_by` dominated the observed runtime gap on tall `1M × 10` TOPSIS workloads. Replacing it blindly with `order.sort_unstable_by` accelerated random inputs but introduced reproducible regressions on nearly descending scores. Starting in BloodModel `0.2.0` (commit [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)), the library uses a lightweight `O(1)`-space adjacent-violation dispatcher (`1/20 = 5%` empirical threshold, `V = 0` skip-sort path) while preserving exact IEEE-754 order and `1e-12` non-chaining competition ranks.

![Production API speedup comparing adaptive ranking against original stable sort](docs/research/figures/07_production_before_after.svg)

[Read the research report](docs/research/adaptive-ranking.md) · [中文研究报告](docs/research/adaptive-ranking.zh-CN.md) · [Explore the data](docs/research/data/README.md) · [Reproduce the study](docs/research/reproduction.md) · [Benchmark methodology](docs/research/benchmark-methodology.md)

### Follow-up Study: Sorting a Million Scores in Blood (`0.0.23` vs `0.0.24`)

In a controlled Windows 11 study (`1,280` synthetic timings, `560` TOPSIS ranking-phase timings, and `150` isolated peak-memory probes), `std.Vec.sort_by_key` achieved a **14.56×** paired geometric-mean speedup over `std.Vec.sort_by` on `1M` random finite `f64` scores sorted via `u64` indices (Blood `0.0.24`, 95% CI `[13.39, 15.79]`), and **4.86×** over `v0.2.0`'s adaptive ranking strategy on the TOPSIS **ranking phase only** (`224.55 → 45.37 ms`), at a descriptive peak Working Set delta of **+30.57 MiB** (`+32.06 B/elem`). Production code in `v0.2.0` remains unchanged; monotone/constant inputs still favor skipping sort or `sort_by`.

[Project article](https://snkh0111.github.io/BloodModel/articles/sorting-a-million-scores-in-blood/) · [Interactive explorer](https://snkh0111.github.io/BloodModel/research/) · [Sorting performance report](docs/research/sorting-performance.md) · [中文报告](docs/research/sorting-performance.zh-CN.md) · [Minimal Blood repro](benchmarks/cross-language/profiling/sorting/minimal/README.md) · [Summary data](docs/research/sorting-data/README.md) · [Figures](docs/research/sorting-figures/)

## Documentation

| Guide | Contents |
|---|---|
| [Project Website](https://snkh0111.github.io/BloodModel/) | Bilingual documentation portal, interactive sorting explorer, and technical articles |
| [Engineering Article: Spreadsheet to Blood](https://snkh0111.github.io/BloodModel/articles/spreadsheet-to-blood/) | How the 43 KiB zero-import WebAssembly module runs Entropy-TOPSIS in a browser Web Worker |
| [Equipment Selection Tutorial](docs/tutorials/equipment-selection.md) | Step-by-step Entropy-TOPSIS vs. manual weights walkthrough and Blood code reproduction |
| [Getting Started](docs/getting-started.md) | Requirements, standalone `.Git` installation, full consumer example, local test commands |
| [API Reference](docs/api.md) | Types, functions, zero-based error enums, and known limitations |
| [Validation & Benchmarks](docs/validation.md) | Numerical contract, `validation/compare.py`, and single-language `blood bench` reference |
| [Algorithm Specs](docs/algorithms/entropy-topsis.md) | Formulas, complexity, boundary rules, and verified academic citations |
| [Combined Weighting](docs/algorithms/combined-weighting.md) | Linear and geometric multi-source weighting, zero-weight rules, constant masking, AHP gate, errors and verification |
| [Research Notes](docs/research/README.md) | Bilingual research reports, reproducible figures, public summary datasets, and ecosystem snapshot |
| [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) | Planned directions and release history (`v0.1.0`, `v0.2.0`) |

## Project Background

BloodModel was initiated by [snkh0111](https://github.com/snkh0111) to explore mathematical modeling and scientific computing in Blood. The project focuses on multi-criteria decision making, numerical reliability, and reproducible cross-language research.

**Project Lead & Maintainer:** [snkh0111](https://github.com/snkh0111) · See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for guidelines.

Released under the [MIT License](LICENSE).
