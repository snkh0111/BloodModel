# BloodModel

[![CI](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml/badge.svg)](https://github.com/snkh0111/BloodModel/actions/workflows/ci.yml)

Native multi-criteria decision making (MCDM) library written in [Blood](https://github.com/anomalyco/blood).

The `mcdm` package operates on dense, finite, row-major `f64` decision matrices with benefit and cost criteria. It implements min-max normalization, Shannon entropy weighting, and TOPSIS scoring with non-chaining competition ranks.

## Requirements

Requires Blood `0.0.23` and Clang `16+` (for native builds and tests). Python `3.11+` is only needed for the optional cross-language validation script.

| Platform | Toolchain | Verified |
|---|---|---|
| Linux x86_64 | Blood `0.0.23`, Clang `16+` | `snkh` (Clang `21.1.8`) and GitHub Actions (`ubuntu-24.04`) |
| Windows x64 | Blood `0.0.23`, LLVM/Clang `20.1.8`, MSVC + Windows SDK | Local development host |

## Quickstart

```sh
git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood test --engine vm
blood test
```

On Windows PowerShell with the local `.tools` toolchain configured:

```powershell
. .\env.ps1
.\test.cmd
```

## Usage

```blood
let m = mcdm.DecisionMatrix {
    rows: 3,
    cols: 2,
    directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
}
let r = mcdm.entropy_topsis(m)?
assert r.evaluation.ranks == [1, 3, 2]
```

To supply custom weights without re-normalizing:

```blood
let z = mcdm.normalize(m)?
let equal = mcdm.topsis(z, [1.0, 1.0])?
assert equal.ranks == [1, 3, 1]
```

`values` are stored in row-major order (`i * cols + j`): rows are alternatives and columns are criteria. Entropy weights measure sample dispersion in the current matrix rather than stakeholder preference; recompute whenever alternatives change.

## API (`namespace mcdm`)

| Function | Signature | Notes |
|---|---|---|
| `validate` | `(DecisionMatrix) fails { MatrixError }` | Checks shape, direction count, and finiteness |
| `normalize` | `(DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` | Validates and applies min-max normalization; preserves column order and `constant` mask |
| `entropy_weights` | `(NormalizedMatrix) -> EntropyWeights fails { TopsisError }` | Returns per-column `entropy` and normalized `weights` |
| `topsis` | `(NormalizedMatrix, Vec<f64>) -> TopsisResult fails { TopsisError }` | Returns effective `weights`, `d_plus`, `d_minus`, `scores`, and `ranks` |
| `entropy_topsis` | `(DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` | Runs normalization and bounds checking once; returns `normalized`, `entropy`, and `evaluation` |

- `MatrixError`: `TooFewRows`, `NoColumns`, `ShapeMismatch`, `DirectionMismatch`, `NonFinite { row, col }`, `RangeOverflow { col }`, `NoVariation`.
- `TopsisError`: `InvalidShape`, `InvalidMask { col }`, `InvalidValue { row, col }`, `InvalidWeights`, `NumericFailure`.
- All error coordinates (`row`, `col`) are zero-based.

## Numerical Contract

- **Normalization**: benefit `(x - min) / (max - min)`, cost `(max - x) / (max - min)`. Constant columns are filled with `0.0` and marked `constant[j] = true`. All-constant input fails with `NoVariation`.
- **Entropy weighting**: zero-probability terms contribute `0`. Tiny columns use exact power-of-two scaling (`2^400`, `2^800`). Sums use Neumaier compensation. Relative divergence `1 - H` is evaluated via `std.f64.fma` and a 12th-order Horner series / `log1p` near uniform; when `d > 0.5`, entropy switches to direct compensated Shannon summation to avoid `1 - d` cancellation. Constant columns have `entropy = 1.0` and `weight = 0.0`.
- **TOPSIS weights**: finite and non-negative; constant columns are ignored, active weights are divided by the largest active weight before normalization to avoid sum overflow. All-zero active weights fail with `InvalidWeights`.
- **Distances and scores**: Euclidean distances to observed column extrema are accumulated in a single compensated pass per row, rescaling by `2^600` only if a row's largest weighted gap falls below `2^-450`. Score is `d_minus / (d_plus + d_minus)`.
- **Ranking**: exact descending sort on unrounded scores, then competition ranking (e.g. `1, 1, 3`) grouping entries within `1e-12` of the group leader (no transitive chaining). Original row order is preserved.

## Example CLI

Run the bundled three-device comparison (equal weights vs. entropy weights):

```sh
blood run equipment.main
```

Pass a CSV file with a header row (`name,v1,...,vk`) and one direction flag per criterion (`+` benefit, `-` cost):

```sh
blood run equipment.main -- validation/case.csv +-
```

Output:

```text
BloodModel MCDM example: 3 alternatives, 2 criteria

Equal weights (user preference)
  weights: 0.500000 0.500000
  A  score 0.500000  D+ 0.500000  D- 0.500000  rank 1
  B  score 0.382782  D+ 0.450694  D- 0.279508  rank 3
  C  score 0.500000  D+ 0.500000  D- 0.500000  rank 1

Entropy per criterion: 0.579380 0.455486

Entropy weights (sample dispersion, not preference)
  weights: 0.435815 0.564185
  A  score 0.564185  D+ 0.435815  D- 0.564185  rank 1
  B  score 0.352908  D+ 0.475952  D- 0.259572  rank 3
  C  score 0.435815  D+ 0.564185  D- 0.435815  rank 2
```

## Verification and Benchmarks

Cross-language verification compares Blood `f64` output (via exact IEEE-754 bit patterns) against an independent 80-digit Python `Decimal` reference across the fixed `case.csv` fixture and 301 fixed-seed cases (random shapes/distributions, extreme scales, property invariants, and error contracts).

```sh
python3 validation/compare.py                # fixture + 301-case suite (VM + native)
python3 validation/compare.py --fixture-only # fixed case.csv fixture only
python3 validation/compare.py --vm-only      # VM representative checks only
```

Run benchmarks (`-O3`):

```sh
blood bench bench/mcdm_bench
```

Measured on Windows x64 (Blood `0.0.23`, Clang `20.1.8`, `-O3`): `entropy_topsis` completes in `~26 µs` for `100x10`, `~592 µs` for `1000x20`, `~3.84 ms` for `10000x10`, and `~1.56 ms` for `50x1000` (peak RSS `3.8–5.7 MiB`). `topsis` alone on `1000x20` takes `~96 µs`.

## Layout

```text
workspace.blood
packages/mcdm/         core library and unit/property tests
examples/equipment/    CSV and built-in device-selection CLI example
bench/mcdm_bench/      blood bench suite
validation/            Python Decimal reference, fixture, and 301-case comparison
```

See [CHANGELOG.md](CHANGELOG.md) for release notes and [docs/BloodModel-MCDM.md](docs/BloodModel-MCDM.md) for the design specification.
