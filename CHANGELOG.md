# Changelog

## [Unreleased]

### Fixed

- TOPSIS preserves subnormal effective-weight and weighted-gap ratios. Effective weight normalization pre-scales positive subnormal quotients before division to avoid double rounding; the cold path normalizes raw weights and gaps as mantissas with binary exponents, computes both side norms and the closeness score on a common scale before separately restoring output distances, and keeps criteria whose returned effective weight rounds to zero from disappearing from score ratios. Regression tests cover bit patterns, one-sided zero distances, final underflow, both-sided tiny distances, lossy normalized weights and exact tie rules. Added `validation/topsis_reference.py`, `validation/test_topsis_reference.py` and `validation/compare_topsis.py` (149 extreme cases on both engines).
- Geometric weighting preserves the relative size of positive inputs when division by a row maximum rounds into the subnormal range. This prevents false TOPSIS ties for opposing extreme weight profiles.
- Linear weighting scales contributions before accumulation so individually tiny products can add up to a representable weight. Regression checks cover binary64 bit patterns and end-to-end rankings on both engines.

### Added

- Playground AHP-TOPSIS integration, export and project generation: adds pairwise and judgment-matrix editing (1–15 criteria), live exact-ratio draft synchronization, independent consistency diagnostics (`ahp_weights`) and strict ranking (`ahp_topsis`). **Export Results** offers all seven tables (`original`, `judgment`, `normalized`, `weights`, `diagnostics`, `distances`, `ranking`) as CSV/TSV in full precision with explicit row/column direction, raw AHP vs effective weights, and empty `ConsistencyRatio` (`NotApplicable`) for 1–2 criteria; failed diagnostics stay visible while disabling export and generation. **Generate Blood Code** pins the public commit `f811b64048c1ef4c9800882c3b00513b4f4d41a2` with `rev`, emits all 14 SDK fields and statuses (with `consistency_ratio` printed as `null` when not applicable), omits labels, and keeps the 1,000 decision-matrix cell limit and 1–15 judgment-matrix order limit. Existing methods remain unchanged.
- Experimental WebAssembly ABI operations 8 `ahp_weights` and 9 `ahp_topsis` with matching adapter, Browser SDK, Worker and protocol support. `ahp_weights` accepts a standalone complete 1–15 order judgment matrix and returns native weights, `lambda_max`, `iterations`, `residual`, `consistency_index`, optional `consistency_ratio` (`null` for orders 1–2), and `status` (`NotApplicable`/`Passed`/`Failed`); a failed consistency check still returns diagnostics. `ahp_topsis` accepts a raw decision matrix, directions and matching judgment matrix, preserves the constant-column mask, returns raw `ahp_weights`, diagnostics and TOPSIS effective `weights`, distances, scores and original-row ranks, and rejects inconsistent judgments with recoverable code 52 without ranking output. ABI version remains 1; old modules return code 20 (`UNSUPPORTED_OPERATION` in the Worker). Decision limits are unchanged; parity now covers 409 cases (adding 50 independent AHP/AHP-TOPSIS cases compared with Native and high-precision references).
- Playground CRITIC-TOPSIS output: **Export Results** now offers a complete CRITIC weight detail table (`CriterionIndex,Criterion,Direction,Constant,Sigma,Conflict,Information,CriticWeight,EffectiveWeight`) as CSV or Excel-ready TSV, using the exact values returned by the module in original criterion order. **Generate Blood Code** is enabled for CRITIC-TOPSIS and writes a standalone project that pins the public BloodModel commit `e66a9698ff6374c413035d805d7ad0b71e698b60` with `rev` (the v0.2.0 tag has no CRITIC); other methods keep the `v0.2.0` tag. Editing, cancelling, failing a run or switching method closes the dialog and leaves no downloadable result. Added `playground/tests/usability_browser.py` for simulated 200% zoom, keyboard focus rings and mobile bottom-bar clearance.
- Experimental WebAssembly ABI operation 7 `critic_topsis` and matching adapter/Browser SDK support: returns `normalized`, `constant`, `sigma`, `conflict`, `information`, `critic_weights`, effective `weights`, `d_plus`, `d_minus`, `scores` and `ranks` from native `mcdm.critic_topsis`. ABI version remains 1; old modules report code 20 (`UNSUPPORTED_OPERATION` in the Worker protocol) and old adapters reject the unknown operation explicitly. Existing limits apply unchanged; parity now covers 359 cases including 49 independent CRITIC-TOPSIS cases.
- Native AHP eigenvector and row geometric mean weights, consistency diagnostics, and strict AHP-TOPSIS ranking. Includes a procurement example, independent high-precision comparisons and native benchmarks.
- Native `mcdm.critic_weights` and `mcdm.critic_topsis`, including signed Pearson conflict diagnostics, explicit degenerate cases, VM/native reference checks and separate weighting and end-to-end benchmarks. The browser ABI is unchanged.
- Native multi-source combined weighting and combined TOPSIS (`combine_weights`, `combine_weights_linear`, `combine_weights_geometric`, `combine_weights_alpha`, `combined_topsis`, `ahp_checked_weights`): row-major `K x M` `WeightMatrix`, normalized coefficients, linear convex pooling, log-space weighted geometric pooling with explicit zero-support semantics, per-source constant masking, AHP consistency gate, a procurement teaching example, independent high-precision reference checks and separate weighting, prepared-source TOPSIS and full-flow benchmarks. The browser ABI is unchanged.

## [0.2.0] - 2026-12-27

### Changed

- **Adaptive exact-order TOPSIS ranking (`packages/mcdm/topsis.blood`)**: added a lightweight `O(1)`-space adjacent descending violation scan (`classify_sort_mode`, integer threshold `1/20 = 5%`, early exit) that:
  - skips sorting when scores are already non-increasing (`V = 0`),
  - retains `order.sort_by` for nearly descending inputs (`0 < V <= floor((n - 1) / 20)`), and
  - exits early and selects `order.sort_unstable_by` otherwise (`V > floor((n - 1) / 20)`).
  Public APIs, exact `f64` comparisons, and non-chaining `1e-12` competition ranking semantics remain unchanged.
- **Library package version (`packages/mcdm/package.blood`)**: bumped version from `0.1.0` to `0.2.0`.
- **Cross-language runner version reporting (`benchmarks/cross-language/impl/blood/runner.blood`, `timing/formal_runner.py`)**: added optional backward-compatible `--impl-version` override (defaulting to `mcdm-0.1.0` to match the pinned `v0.1.0` `package.lock`) and dynamic `package.lock` version lookup in `formal_runner.py`.

### Performance

- On a controlled single-threaded Windows 11 benchmark (`1M × 10` uniform matrix, 10 interleaved isolated-process rounds, compared against BloodModel's own previous `sort_by` implementation — **not** against Rust or NumPy):
  - `topsis`: `295.501 → 113.233 ms` (**`2.671×`** paired geometric speedup, 95% t-CI `[2.493, 2.862]`).
  - `entropy_topsis`: `634.321 → 421.043 ms` (**`1.495×`** paired geometric speedup, 95% t-CI `[1.440, 1.553]`).
- Dedicated bare-metal Linux performance reproduction remains pending. Two `100k × 10` nearly descending inputs remain statistically inconclusive around the 10% regression threshold.

### Added

- **Expanded ranking & adaptive branch regression tests (`packages/mcdm/ranking_regression_tests.blood`)**: coverage for small-`n` boundaries (`0, 1, 2, 20, 21`), exact `5%` threshold transitions, early-exit suffix violations, block-swapped and multi-block ordered scores, near-equal tie boundaries, and both multi-wrap (`stable`) and scrambled (`unstable`) bucket rankings.
- **Cross-language benchmark & verification infrastructure (`benchmarks/cross-language/`)**: lossless `BMDS0001` / `BMOUT001` formats, Draft 2020-12 result schema (`2.2.0`), parity and large-matrix verifiers, isolated timing harnesses, integrity auditor, round-level statistical analysis tools, phased profiling suite, minimal sorting reproducers, and Linux platform topology/affinity helpers.
- **Deterministic distribution generator (`benchmarks/cross-language/datasets/score_distributions.py`)**: reusable generator and unit tests covering 17 synthetic order/tie distributions and exact order-statistic diagnostics.
- **Public reporting & plotting tools (`benchmarks/cross-language/reporting/`)**: field-whitelisted public data validator (`validate_public_data.py`), deterministic figure generator (`generate_figures.py`), and schema/privacy unit tests.

### Documentation & Research

- **Public bilingual research report (`docs/research/`)**: *Adaptive Ranking in Blood: Profiling and Optimizing TOPSIS on One Million Alternatives* (English & Simplified Chinese), 10 SVG+PNG figures, 6 whitelisted summary CSVs, JSON schema, methodology, and reproduction guide.
- **Redesigned bilingual READMEs & split guides**: streamlined `README.md` and `README.zh-CN.md` (113 lines) with migrated `docs/getting-started.md`, `docs/api.md`, and `docs/validation.md`.
- **Original SVG brand identity (`docs/assets/brand/`)**: icon, wordmark logo, light/dark banners, social preview candidate, and reproducible generator script.
- Clarified instrumented phase-sum denominator wording in `docs/research/adaptive-ranking.{md,zh-CN.md}` and `02_topsis_phase_breakdown.{svg,png}`.

### Testing

- Automated Blood test count is **66 tests** (`55` in `packages/mcdm`, `5` in `examples/equipment`, `3` in `examples/supplier`, `3` in `examples/sustainability`), up from `58` in `v0.1.0`.
- High-precision validation (`validation/compare.py`): `301` cases, `147,964` numerical checks, `0` failures, `276/276` exact rank matches.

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
