# Changelog

## v0.1.0 (2026-12-25)

First release candidate of **BloodModel · MCDM**, a native Blood library for dense finite real-valued multi-criteria decision making.

### Added

- **M0 Toolchain & Smoke Tests**: Windows x64 environment (Blood 0.0.23, LLVM/Clang 20.1.8, MSVC + Windows SDK), `packages/mcdm`, `env.ps1`, `test.cmd`, and Linux CI workflow configuration (`.github/workflows/ci.yml`).
- **M1 Matrix Validation & Normalization** (`packages/mcdm/matrix.blood`): `Direction`, `DecisionMatrix`, `NormalizedMatrix`, `MatrixError`, `validate`, `normalize` with row-major `f64` storage, zero-based error coordinates, constant-column masking, and range-overflow detection.
- **M2 Manual-Weight TOPSIS** (`packages/mcdm/topsis.blood`): `topsis`, `TopsisResult`, `TopsisError` with overflow-safe weight scaling, observed-extrema Euclidean distances, and exact descending sort followed by non-chaining `1e-12` competition ranking.
- **M3 Entropy Weighting & Combined Pipeline** (`packages/mcdm/entropy.blood`): `entropy_weights`, `EntropyWeights`, `entropy_topsis`, `EntropyTopsisResult` with single-pass normalization and independent 50-digit Python `Decimal` fixture verification (`validation/case.csv`, `reference.py`, `expected.json`).
- **M4 Numerical Stability & Cross-Language Suite** (`packages/mcdm/stability_tests.blood`, `validation/m4_suite.py`):
  - 301-case fixed-seed cross-language comparison against 80-digit Python `Decimal` using exact IEEE-754 bit patterns.
  - 11 in-package property, stress, and tie-boundary tests (row/column permutation, positive affine invariance, constant-column insertion, duplicate alternatives, long near-uniform/skewed columns, near-zero entropy, wide matrices, extreme scales/subnormals, `1e-12` boundaries, and 10-step non-chaining ladder).
- **M5 Workspace, Example, Benchmarks & Release Docs**:
  - `workspace.blood` linking `packages/mcdm`, `examples/equipment`, and `bench/mcdm_bench`.
  - Runnable CSV/built-in example `examples/equipment` comparing equal weights vs. entropy weights, with 6 tests.
  - `bench/mcdm_bench` (`blood bench`) covering small, tall, and wide matrices.
  - Bilingual English/Chinese quickstart in `README.md` and updated CI workflow covering workspace checks and example execution.

### Fixed

- **Near-uniform & long-column entropy cancellation** (M4): switched to exact power-of-two column scaling, Neumaier compensated summation, `std.f64.fma` direct deviation $u = t - 1$, and 12th-order Horner series / `log1p`.
- **Near-zero entropy `1 - d` cancellation** (M4): switched to direct compensated Shannon entropy when $d > 0.5$ (with `log1p` for $p > 0.5$).
- **Exact power-of-two scaling constants** (M5): corrected the IEEE-754 bit literals for `2^400` and `2^800` in `column_pow2_scale` (verified via bit-exact round-trip test in `stability_tests.blood`).
- **TOPSIS distance accuracy & passes** (M4/M5): replaced per-column `hypot` with Neumaier compensated squared sums; M5 reduced normal-case row evaluation from 3 passes to 1 pass with a cold `2^-450` rescaling path (`topsis_1000x20`: 180.4 µs → 95.8 µs) and removed duplicate `checked_bounds` in `entropy_topsis`.

### Platform Status

- **Windows x64**: Verified locally (`blood check`, `blood lint`, VM and native tests, example CLI, benchmarks, and Python cross-language suite).
- **Linux x86_64**: Verified on `snkh` (Ubuntu Linux `7.0.0-48-generic`, Blood 0.0.23, Clang 21.1.8, Python 3.14.4) and GitHub Actions `ubuntu-24.04` (run `51786422804`, passed in 44s) for `blood check`, `blood lint` (0 findings), VM tests (52/52), native tests (52/52), `equipment.main` (default and CSV), and full `python3 validation/compare.py` (22 fixture checks/engine, 53 M4 VM/native cases, 301 native cases / 147,964 checks with 0 failures and 276/276 exact ranks). Fixed `.github/workflows/ci.yml` to locate the root-level `blood` binary inside the Linux tarball and ensure Clang is installed.
