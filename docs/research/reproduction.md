# Reproduction Guide

This guide explains what external readers can validate and reproduce directly from a clean clone of `snkh0111/BloodModel`, without access to any private raw benchmark directory.

## 1. Validate Public Summary Data

```sh
python3 benchmarks/cross-language/reporting/validate_public_data.py
```

Uses Python 3.11+ standard library (and Draft 2020-12 `jsonschema` when installed) to check column contracts, finite positive timings, `min <= median <= max`, `ci_lower_95 <= geometric_mean_ratio <= ci_upper_95`, Holm-adjusted `p` bounds, 40-hex commit SHAs, validation check totals (`147,964`, `0` failures), and local-path/privacy hygiene.

## 2. Regenerate All 10 Publication Figures

```sh
python3 -m pip install matplotlib numpy
python3 benchmarks/cross-language/reporting/generate_figures.py --out-dir /tmp/bloodmodel-figures
```

Outputs `01_topsis_matrix_shapes.{svg,png}` through `10_adaptive_vs_rust_b.{svg,png}` using only `docs/research/data/*.csv`. SVG outputs use deterministic hashing (`svg.hashsalt`) and stripped creator/date metadata.

## 3. Run Functional & High-Precision Numerical Verification

Requires [Blood](https://github.com/anomalyco/blood) `0.0.23` and Clang `16+`:

```sh
blood check
blood lint
blood test --engine vm
blood test
python3 validation/compare.py
python3 -m unittest discover -s benchmarks/cross-language/tests -v
```

- Automated Blood tests (`v0.2.0`): **66** (`55` in `packages/mcdm`, `5` in `examples/equipment`, `3` in `examples/supplier`, `3` in `examples/sustainability`).
- Cross-language verification: **301** fixed-seed cases (`147,964` field checks against 80-digit Python `Decimal`, `276/276` exact ranks, `47` property pairs).

## 4. Source Revisions & Candidate Reconstruction

| Role | Commit Permalink | Ranking Strategy |
|---|---|---|
| Release `v0.1.0` | [`4516900`](https://github.com/snkh0111/BloodModel/commit/45169009a8621cb0f5e6fd3a2489d9fc7e165047) | `order.sort_by` (baseline stable) |
| Cross-language baseline infra | [`c0e087e`](https://github.com/snkh0111/BloodModel/commit/c0e087ee1fb043dc7c376a61ab4cf7a95703a41f) | `order.sort_by` (baseline stable) |
| Controlled replication runner | [`830d1af`](https://github.com/snkh0111/BloodModel/commit/830d1aff38fc51f69efa215140d5c8c1194dd679) | `order.sort_by` (baseline stable) |
| Profiling harness & minimal repro | [`bb453af`](https://github.com/snkh0111/BloodModel/commit/bb453af96a1d2b1bd9e48bf670bbef231b78c0e1) | `order.sort_by` (baseline stable) |
| Pre-adaptive regression baseline | [`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567) | `order.sort_by` (baseline stable) |
| Adaptive ranking production merge | [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627) | `classify_sort_mode` + adaptive `1/20` (`5%`) |
| Release `v0.2.0` | [`e50eb1d`](https://github.com/snkh0111/BloodModel/commit/e50eb1d342b4f04104dd5a31c28002d33af5f588) | `classify_sort_mode` + adaptive `1/20` (`5%`) |

### Reconstructing the Simple Unstable Candidate

The rejected simple-unstable experimental candidate has no standalone public commit. To reconstruct it from [`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567), change one line in `packages/mcdm/topsis.blood` inside `competition_ranks`:

```diff
-    order.sort_by { (a: u64, b: u64) -> Ordering =>
+    order.sort_unstable_by { (a: u64, b: u64) -> Ordering =>
```

## 5. Run Fresh Cross-Language Benchmarks

Generate datasets locally and execute the public harnesses:

```sh
python3 benchmarks/cross-language/datasets/generate.py --verify-fixtures
python3 benchmarks/cross-language/timing/replication_runner.py --help
python3 benchmarks/cross-language/profiling/run_profiling.py --help
```

For synthetic distribution stress testing (17 order/tie patterns including block-swapped and tolerance-boundary inputs):

```sh
python3 -m unittest benchmarks/cross-language/tests/test_score_distributions.py -v
```

For minimal standalone reproduction of Blood `std.Vec.sort_by` vs. Rust `slice::sort_by` (zero BloodModel dependencies):

- [`benchmarks/cross-language/profiling/min_repro/min_sort_repro.blood`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.blood)
- [`benchmarks/cross-language/profiling/min_repro/min_sort_repro.rs`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.rs)

## 6. Transparency on Limits of Reproduction

Raw per-round timing JSON files, checkpoints, and build logs are not published in this repository. Consequently:

- **Fully reproducible from a clean clone:** schema validation, figure regeneration from `docs/research/data/*.csv`, functional/Decimal verification, and fresh benchmark runs on your own hardware.
- **Not reconstructible from summaries alone:** original round-level Student-t intervals, bootstrap distributions, and Holm-adjusted `p` values cannot be recomputed from aggregate CSVs alone without re-running experiments.
