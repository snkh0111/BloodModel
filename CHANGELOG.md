# Changelog

## [v0.1.0] - 2026-12-25

Initial official release of **BloodModel · MCDM**, a native Blood library for dense finite real-valued multi-criteria decision making. Built and verified with **Blood compiler `0.0.23`**.

> BloodModel is in early development. Public APIs may change before `v1.0.0`.

### Added

- **Core Library (`packages/mcdm`)**:
  - Matrix validation and min-max normalization (`matrix.blood`): `Direction`, `DecisionMatrix`, `NormalizedMatrix`, `MatrixError`, `validate`, `normalize` with row-major `f64` storage, zero-based error coordinates, constant-column masking, and range-overflow detection.
  - Manual-weight TOPSIS (`topsis.blood`): `topsis`, `TopsisResult`, `TopsisError` with overflow-safe weight scaling, observed-extrema Euclidean distances, and exact descending sort followed by non-chaining `1e-12` competition ranking.
  - Entropy weighting and combined pipeline (`entropy.blood`): `entropy_weights`, `EntropyWeights`, `entropy_topsis`, `EntropyTopsisResult` with single-pass normalization.
  - Numerical stability and property test suite (`stability_tests.blood`): row/column permutation, positive affine invariance, constant-column insertion, duplicate alternatives, long near-uniform/skewed columns, near-zero entropy, wide matrices, extreme scales/subnormals, `1e-12` tie boundaries, and a 10-step non-chaining ladder.
- **Validation (`validation/`)**:
  - Fixed 50-digit Python `Decimal` fixture (`case.csv`, `reference.py`, `expected.json`).
  - 301-case fixed-seed cross-language comparison against 80-digit Python `Decimal` (`m4_suite.py`, `compare.py`, 147,964 numerical checks).
- **Workspace, Examples & Benchmarks**:
  - `workspace.blood` linking `packages/mcdm`, `examples/equipment`, `examples/supplier`, `examples/sustainability`, and `bench/mcdm_bench`.
  - Runnable CSV/built-in example `examples/equipment` comparing equal weights vs. entropy weights (5 tests).
  - Synthetic runnable examples with 50-digit Python `Decimal` checkers: `examples/supplier` (6 suppliers × 5 criteria, 3 tests) and `examples/sustainability` (6 cities × 6 criteria, 3 tests).
  - `bench/mcdm_bench` (`blood bench`) covering 8 small, tall, and wide matrix benchmarks.
- **Documentation & Governance**:
  - `LICENSE` (MIT), `CONTRIBUTING.md`, `SECURITY.md`, `ROADMAP.md`, `docs/releases/v0.1.0.md`, `.github/ISSUE_TEMPLATE/`, and `.github/PULL_REQUEST_TEMPLATE.md`.
  - Bilingual `README.md` and `README.zh-CN.md` with standalone dependency instructions and overview SVG (`docs/assets/overview.svg`).
  - Algorithm specifications under `docs/algorithms/`: `normalization.md`, `entropy-weighting.md`, `topsis.md`, `entropy-topsis.md`, and `numerical-stability.md`, each with verifiable citations.
- **CI & Release Verification**:
  - Cross-platform GitHub Actions workflow (`.github/workflows/ci.yml`) on `ubuntu-24.04` and `windows-2022` with `actions/checkout@v6`, explicit PowerShell exit-code checks, negative error-propagation self-test, and tag-triggered standalone consumer installation verification.

### Fixed

- **Near-uniform & long-column entropy cancellation**: exact power-of-two column scaling, Neumaier compensated summation, `std.f64.fma` direct deviation `u = t - 1`, and 12th-order Horner series / `log1p`.
- **Near-zero entropy `1 - d` cancellation**: direct compensated Shannon entropy path when `d > 0.5` (with `log1p` for `p > 0.5`).
- **Exact power-of-two scaling constants**: verified bit-exact IEEE-754 literals for `2^400` and `2^800` in `column_pow2_scale`.
- **TOPSIS distance accuracy & passes**: Neumaier compensated squared sums with a single-pass normal path and a cold `2^-450` rescaling path; removed duplicate `checked_bounds` in `entropy_topsis`.
- **CI Linux binary discovery & Windows exit-code propagation**: located the root-level `blood` binary inside the Linux release tarball and wrapped Windows native commands with explicit `$LASTEXITCODE` checking.
- **Benchmark checksum stability**: replaced loop-accumulated checksums in `bench/mcdm_bench/bench.blood` with a deterministic single-iteration FNV-1a digest outside `while b.step()` (with `.black_box()` inside the loop).
- **CI Node.js 20 deprecation**: upgraded `actions/checkout@v4` to `actions/checkout@v6`.

### Notes

- Automated Blood test count: **58 tests** (`47` in `packages/mcdm`, `5` in `examples/equipment`, `3` in `examples/supplier`, `3` in `examples/sustainability`).
