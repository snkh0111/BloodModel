# BloodModel

[English](README.md) | [简体中文](README.zh-CN.md)

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)
[![Latest Release](https://img.shields.io/github/v/release/snkh0111/BloodModel)](https://github.com/snkh0111/BloodModel/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Native mathematical modeling and multi-criteria decision making (MCDM) library written in [Blood](https://github.com/anomalyco/blood).

The current **BloodModel `v0.1.0`** release (built with **Blood compiler `0.0.23`**) delivers the `mcdm` package for dense, finite, row-major `f64` decision matrices with benefit and cost criteria. It implements min-max normalization, Shannon entropy weighting, and TOPSIS scoring with non-chaining competition ranks, with zero runtime external dependencies.

BloodModel is in early development. Public APIs may change before `v1.0.0`.

## Scope and Use Cases

Suitable for:

- Comparing discrete alternatives across conflicting quantitative benefit/cost criteria (e.g., equipment selection, supplier shortlisting, sustainability indexing).
- Reproducible research and engineering scripts that need typed errors, IEEE-754 numerical safeguards, and independent high-precision verification.

Not included in `v0.1.0`: missing-value imputation, interval/fuzzy criteria, subjective weighting (AHP), correlation weighting (CRITIC), plotting, or optimization solvers. See [ROADMAP.md](ROADMAP.md) for planned stages.

## Requirements

- [Blood](https://github.com/anomalyco/blood) `0.0.23`
- Clang `16+` (for native builds and tests)
- Python `3.11+` (optional; used only for cross-language `Decimal` validation scripts)

Note on versions: **BloodModel `v0.1.0`** is the version of this library; **Blood `0.0.23`** is the compiler/toolchain version used to build and verify it.

| Platform | Toolchain | Status |
|---|---|---|
| Linux x86_64 | Blood `0.0.23`, Clang `16+` | Verified locally (`snkh`, Clang `21.1.8`) and on GitHub Actions (`ubuntu-24.04`) |
| Windows x64 | Blood `0.0.23`, LLVM/Clang `20.1.8`, MSVC + Windows SDK | Verified locally and on GitHub Actions (`windows-2022`) |

## Using `mcdm` in a Standalone Project

Blood has no central package registry yet. Add `packages/mcdm` from GitHub in your project:

```sh
blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm
blood pkg lock
```

Or declare the dependency in `package.blood`:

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

To pin a specific commit instead of a release tag, replace `tag: "v0.1.0"` with `rev: "<40-hex-commit-sha>"`.

Lock and run:

```sh
blood pkg lock
blood check
blood run my_app.main
```

Minimal standalone consumer:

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

**Blood `0.0.23` limitation:** `.Path { path: "..." }` is only accepted for packages inside the same `workspace.blood`. Pointing `.Path` at an external checkout fails with `does not resolve to a workspace member`. Use `.Git` (including `file://` URLs for local offline testing) for standalone projects.

## Quick Start (Repository)

```sh
git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood lint
blood test --engine vm
blood test
```

On Windows PowerShell with a local `.tools` toolchain configured:

```powershell
. .\env.ps1
.\test.cmd
```

## Core Concepts and API (`namespace mcdm`)

### DecisionMatrix

`DecisionMatrix` stores `values` in dense row-major order (`i * cols + j`): rows are alternatives (`rows >= 2`) and columns are criteria (`cols >= 1`). `directions` marks each column as `.Benefit` (higher is better) or `.Cost` (lower is better). Column indices are never renumbered.

### Min-Max Normalization

`mcdm.normalize(m)` validates `m` and maps varying columns to `[0, 1]` using `(x - min) / (max - min)` (benefit) or `(max - x) / (max - min)` (cost). Constant columns are set to `0.0` with `constant[j] = true`. All-constant input fails with `MatrixError.NoVariation`. See [docs/algorithms/normalization.md](docs/algorithms/normalization.md).

### Entropy Weighting

`mcdm.entropy_weights(z)` computes Shannon entropy $e_j$ and dispersion weights $w_j \propto 1 - e_j$ on a `NormalizedMatrix` using `0 * ln(0) = 0`. Constant columns receive `entropy = 1.0` and `weight = 0.0`. Entropy weights measure **sample dispersion**, not stakeholder preference; recompute when alternatives change. See [docs/algorithms/entropy-weighting.md](docs/algorithms/entropy-weighting.md).

### TOPSIS

`mcdm.topsis(z, weights)` accepts an already normalized matrix and non-negative finite user weights without re-normalizing. Constant columns are ignored during weight normalization. Scores are `d_minus / (d_plus + d_minus)` against observed column extrema, ranked in original row order with non-chaining competition ranks (`1e-12` tolerance). See [docs/algorithms/topsis.md](docs/algorithms/topsis.md).

```blood
let z = mcdm.normalize(m)?
let equal = mcdm.topsis(z, [1.0, 1.0])?
assert equal.ranks == [1, 3, 1]
```

### Entropy-TOPSIS

`mcdm.entropy_topsis(m)` runs normalization, bounds checking (once), entropy weighting, and TOPSIS in one pipeline, returning `normalized`, `entropy`, and `evaluation`. See [docs/algorithms/entropy-topsis.md](docs/algorithms/entropy-topsis.md).

```blood
let r = mcdm.entropy_topsis(m)?
assert r.evaluation.ranks == [1, 3, 2]
```

### Function Summary

| Function | Signature | Notes |
|---|---|---|
| `validate` | `(DecisionMatrix) fails { MatrixError }` | Checks shape, direction count, and finiteness |
| `normalize` | `(DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` | Validates and applies min-max normalization; preserves column order and `constant` mask |
| `entropy_weights` | `(NormalizedMatrix) -> EntropyWeights fails { TopsisError }` | Returns per-column `entropy` and normalized `weights` |
| `topsis` | `(NormalizedMatrix, Vec<f64>) -> TopsisResult fails { TopsisError }` | Returns effective `weights`, `d_plus`, `d_minus`, `scores`, and `ranks` |
| `entropy_topsis` | `(DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` | Runs normalization and bounds checking once; returns `normalized`, `entropy`, and `evaluation` |

### Error Handling

All error coordinates (`row`, `col`) are zero-based:

- `MatrixError`: `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`.
- `TopsisError`: `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.

## Numerical Contract

- **No double normalization:** `topsis` and `entropy_topsis` operate directly on min-max normalized matrices.
- **Compensated summation:** column sums, KL divergences, direct entropies, weight totals, and squared Euclidean distances use Neumaier compensated summation.
- **Cancellation protection:** near-uniform columns evaluate $n D_{\mathrm{KL}}(p \| U)$ via `std.f64.fma` plus a 12th-order Horner polynomial / `log1p`; near-zero entropy columns ($d > 0.5$) switch to direct compensated Shannon summation.
- **Exact power-of-two scaling:** tiny entropy columns scale by `2^400` or `2^800`; TOPSIS rows whose largest weighted gap is below `2^-450` rescale by `2^600` / `2^-600`.
- **Overflow-safe weights:** active weights are divided by the largest active weight before summation (`[1e308, 1e308]` normalizes safely to `[0.5, 0.5]`).
- **Ranking:** exact descending sort on unrounded `f64` scores, then competition ranking grouping scores within `1e-12` of the group leader (no transitive chaining).

Full details and verified tolerances: [docs/algorithms/numerical-stability.md](docs/algorithms/numerical-stability.md).

## Examples

| Example | Data | Command |
|---|---|---|
| `equipment` | Fixed 3-device case (`validation/case.csv`) | `blood run equipment.main` or `blood run equipment.main -- validation/case.csv +-` |
| `supplier` | **Synthetic** 6 suppliers × 5 criteria | `blood run supplier.main` ([README](examples/supplier/README.md)) |
| `sustainability` | **Synthetic** 6 cities × 6 criteria | `blood run sustainability.main` ([README](examples/sustainability/README.md)) |

Verify the synthetic examples against 50-digit Python `Decimal`:

```sh
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
```

## Testing

```sh
blood test --engine vm                       # workspace unit, property, and example tests (VM)
blood test                                   # same suite compiled natively
python3 validation/compare.py                # fixture + 301-case 80-digit Decimal suite (VM + native)
python3 validation/compare.py --fixture-only # fixed case.csv fixture only
python3 validation/compare.py --vm-only      # VM representative checks only
```

Workspace test count is **58** (47 in `packages/mcdm`, 5 in `examples/equipment`, 3 in `examples/supplier`, 3 in `examples/sustainability`). The Python validation suite runs 22 fixture checks per engine, 53 VM/native representative cases, and 301 native cases (147,964 checks, 276/276 exact rank matches, 47 property invariants) against an independent 80-digit `Decimal` reference.

## Benchmarks

Run the benchmark suite (`-O3`):

```sh
blood bench bench/mcdm_bench
```

Checksums are computed as a deterministic FNV-1a digest of a single iteration's full output (not summed across `b.step()` iterations), so `--save` / `--compare` stays invariant across different `--samples` and auto-tuned iteration counts:

```sh
blood bench bench/mcdm_bench --samples 3 --save baseline
blood bench bench/mcdm_bench --samples 5 --compare baseline
```

Measured on Windows x64 (Blood `0.0.23`, Clang `20.1.8`, `-O3`, 5 samples after M6 digest update):

| Benchmark | Median | Peak RSS |
|---|---|---|
| `entropy_topsis_10x5` | `~1.13 µs` | `3.8 MiB` |
| `entropy_topsis_100x10` | `~19.1 µs` | `3.9 MiB` |
| `entropy_topsis_1000x20` | `~527 µs` | `4.4 MiB` |
| `entropy_topsis_10000x10` | `~3.48 ms` | `6.8 MiB` |
| `entropy_topsis_50x1000` | `~1.27 ms` | `5.0 MiB` |
| `normalize_1000x20` | `~49.7 µs` | `4.3 MiB` |
| `entropy_weights_1000x20` | `~334 µs` | `4.1 MiB` |
| `topsis_1000x20` | `~109 µs` | `4.1 MiB` |

Timings vary by hardware, CPU frequency scaling, and sample count; treat these as reference magnitudes rather than guarantees.

## Limitations

- Blood itself is pre-alpha (`0.0.23`); compiler APIs, tooling, and Windows support may change across upstream releases.
- Min-max normalization and entropy weighting depend on observed sample extrema and distributions; adding or removing alternatives can cause rank reversal.
- `1.0 - z` subtraction in `d_plus` amplifies rounding error when `z` is very close to `1.0` (observed max relative error `7.017e-13`, well inside the `1e-10` contract).
- Binary floating-point representation at the exact `1e-12` tie boundary follows IEEE-754 `f64` arithmetic (e.g., `0.5 - (0.5 - 1e-12) ≈ 1.0000889e-12 > 1e-12`).
- Example datasets for `supplier` and `sustainability` are synthetic and intended solely for demonstration.

## Layout

```text
workspace.blood
packages/mcdm/         core library and unit/property tests
examples/equipment/    built-in and CSV device-selection CLI example
examples/supplier/     synthetic supplier evaluation example + Decimal checker
examples/sustainability/ synthetic urban sustainability example + Decimal checker
bench/mcdm_bench/      blood bench suite with iteration-independent FNV-1a digests
validation/            fixed Python Decimal fixture and 301-case cross-language suite
docs/algorithms/       mathematical specifications, complexity, and references
docs/reports/          per-stage review reports
```

## Contributing and License

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md), and [ROADMAP.md](ROADMAP.md).

Released under the [MIT License](LICENSE).
