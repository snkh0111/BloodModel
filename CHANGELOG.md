# Changelog

## [v0.1.0] - 2026-12-25

Initial official release of **BloodModel · MCDM**, a native Blood library for dense finite real-valued multi-criteria decision making. Built and verified with **Blood compiler `0.0.23`**.

> BloodModel is in early development. Public APIs may change before `v1.0.0`.

### Added

- **M7B Official Release Preparation**:
  - Finalized `docs/releases/v0.1.0.md` release notes and added Latest Release badges and tag-based install docs in `README.md` and `README.zh-CN.md`.
  - Added tag-triggered standalone consumer installation verification jobs in `.github/workflows/ci.yml` (runs on Ubuntu and Windows outside the repository checkout when `refs/tags/v*` is pushed).
- **M7A Release Candidate Audit**:
  - Prepared Release Notes draft and added `Verify PowerShell error propagation` negative self-test step in the Windows CI job.
  - Added `docs/reports/M7A.md` and split M7 into M7A / M7B in `ROADMAP.md`.

- **M0 Toolchain & Smoke Tests**: Windows x64 environment (Blood `0.0.23`, LLVM/Clang `20.1.8`, MSVC + Windows SDK), `packages/mcdm`, `env.ps1`, `test.cmd`, and Linux CI workflow configuration (`.github/workflows/ci.yml`).
- **M1 Matrix Validation & Normalization** (`packages/mcdm/matrix.blood`): `Direction`, `DecisionMatrix`, `NormalizedMatrix`, `MatrixError`, `validate`, `normalize` with row-major `f64` storage, zero-based error coordinates, constant-column masking, and range-overflow detection (10 tests).
- **M2 Manual-Weight TOPSIS** (`packages/mcdm/topsis.blood`): `topsis`, `TopsisResult`, `TopsisError` with overflow-safe weight scaling, observed-extrema Euclidean distances, and exact descending sort followed by non-chaining `1e-12` competition ranking (10 tests).
- **M3 Entropy Weighting & Combined Pipeline** (`packages/mcdm/entropy.blood`): `entropy_weights`, `EntropyWeights`, `entropy_topsis`, `EntropyTopsisResult` with single-pass normalization and independent 50-digit Python `Decimal` fixture verification (`validation/case.csv`, `reference.py`, `expected.json`) (10 tests).
- **M4 Numerical Stability & Cross-Language Suite** (`packages/mcdm/stability_tests.blood`, `validation/m4_suite.py`):
  - 301-case fixed-seed cross-language comparison against 80-digit Python `Decimal` using exact IEEE-754 bit patterns.
  - 11 initial property, stress, and tie-boundary tests (row/column permutation, positive affine invariance, constant-column insertion, duplicate alternatives, long near-uniform/skewed columns, near-zero entropy, wide matrices, extreme scales/subnormals, `1e-12` boundaries, and 10-step non-chaining ladder); expanded to 13 tests in M5.
- **M5 Workspace, Example & Benchmarks**:
  - `workspace.blood` linking `packages/mcdm`, `examples/equipment`, and `bench/mcdm_bench`.
  - Runnable CSV/built-in example `examples/equipment` comparing equal weights vs. entropy weights, with 5 tests (corrected from an earlier note stating 6).
  - `bench/mcdm_bench` (`blood bench`) covering small, tall, and wide matrices (8 benchmarks).
  - Concise English `README.md`, `CHANGELOG.md`, and CI workflow covering workspace checks and example execution.
- **M6 Open-Source Engineering, Docs, Examples & Release Prep**:
  - Open-source governance files: `LICENSE` (MIT), `CONTRIBUTING.md`, `SECURITY.md`, `ROADMAP.md`, expanded `.gitignore`, GitHub Issue Templates (`.github/ISSUE_TEMPLATE/`), and Pull Request Template (`.github/PULL_REQUEST_TEMPLATE.md`).
  - Bilingual documentation: expanded `README.md` with standalone dependency instructions and created `README.zh-CN.md` with bidirectional language links.
  - Mathematical algorithm specifications under `docs/algorithms/`: `normalization.md`, `entropy-weighting.md`, `topsis.md`, `entropy-topsis.md`, and `numerical-stability.md`, each with verified peer-reviewed citations.
  - Verified standalone external project integration on Blood `0.0.23` using `.Git` with a pinned 40-hex commit SHA and `path: "packages/mcdm"` (documented `.Path` restriction outside workspaces).
  - Added two synthetic, runnable application examples with 50-digit Python `Decimal` checkers and tests: `examples/supplier` (6 suppliers × 5 criteria, 3 tests) and `examples/sustainability` (6 cities × 6 criteria, 3 tests).
  - Upgraded CI `actions/checkout` from `@v4` to `@v6` (Node.js 24), added Windows CI (`windows-2022`), added synthetic example verification, and added a benchmark checksum stability check.
  - Created stage report `docs/reports/M6.md`.

### Fixed

- **Near-uniform & long-column entropy cancellation** (M4): switched to exact power-of-two column scaling, Neumaier compensated summation, `std.f64.fma` direct deviation `u = t - 1`, and 12th-order Horner series / `log1p`.
- **Near-zero entropy `1 - d` cancellation** (M4): switched to direct compensated Shannon entropy when `d > 0.5` (with `log1p` for `p > 0.5`).
- **Exact power-of-two scaling constants** (M5): corrected the IEEE-754 bit literals for `2^400` and `2^800` in `column_pow2_scale` (verified via bit-exact round-trip test in `stability_tests.blood`).
- **TOPSIS distance accuracy & passes** (M4/M5): replaced per-column `hypot` with Neumaier compensated squared sums; M5 reduced normal-case row evaluation from 3 passes to 1 pass with a cold `2^-450` rescaling path and removed duplicate `checked_bounds` in `entropy_topsis`.
- **CI Linux binary discovery** (M5): updated `.github/workflows/ci.yml` to locate the root-level `blood` binary inside the Linux release tarball and ensure Clang is installed.
- **Benchmark checksum stability** (M6): replaced loop-accumulated checksums in `bench/mcdm_bench/bench.blood` with a deterministic FNV-1a digest computed over a single iteration's full output after `while b.step()` (with `.black_box()` inside the loop), decoupling checksums from auto-tuned `ips` and sample counts.
- **CI Node.js 20 deprecation** (M6): upgraded `actions/checkout@v4` to `actions/checkout@v6`.
- **Windows CI exit-code propagation** (M7A): wrapped all native commands in `.github/workflows/ci.yml` Windows `pwsh` steps with `Invoke-Checked` (explicit `$LASTEXITCODE` check + `$ErrorActionPreference = 'Stop'` + `$PSNativeCommandUseErrorActionPreference = $true` when available), added `set -euo pipefail` to Linux steps, and verified intermediate failure stops execution without false-pass.
- **Version clarity & docs consistency** (M7A): clarified BloodModel `v0.1.0` vs. Blood compiler `0.0.23` and updated `windows-2022` CI verification status and M7B tag status across `README.md` and `README.zh-CN.md`.

### Known Notes

- Test count increased from **52** (M5) to **58** (M6) due to 3 new tests in `examples/supplier` and 3 new tests in `examples/sustainability`.
- Core `packages/mcdm` public API and numerical behavior remain unchanged from M5.
