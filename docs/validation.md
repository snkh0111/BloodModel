# Validation, Numerical Contract & Benchmarks

## Numerical Contract Summary

- **No double normalization:** `topsis` and `entropy_topsis` operate directly on min-max normalized matrices.
- **Compensated summation:** column sums, KL divergences, direct entropies, weight totals, and squared Euclidean distances use Neumaier compensated summation.
- **Cancellation protection:** near-uniform columns evaluate $n D_{\mathrm{KL}}(p \| U)$ via `std.f64.fma` plus a 12th-order Horner polynomial / `log1p`; near-zero entropy columns ($d > 0.5$) switch to direct compensated Shannon summation.
- **Exact power-of-two scaling:** tiny entropy columns scale by `2^400` or `2^800`; TOPSIS normal rows keep the single-pass compensated fast path, while rows with subnormal/lossy positive weights, underflowing weighted gaps or a peak below `2^-450` use a cold mantissa/exponent path that computes scores on a common scale and restores output distances separately.
- **Overflow-safe weights:** active weights are divided by the largest active weight before summation (`[1e308, 1e308]` normalizes safely to `[0.5, 0.5]`); positive subnormal quotients are recomputed with a `2^600` pre-scale to avoid double rounding.
- **Ranking (`0.2.0`, post-`v0.1.0`):** exact descending sort on unrounded `f64` scores using a lightweight `O(1)`-space adjacent-violation dispatcher (skip sort when `V = 0`, `sort_by` when `V <= floor((n - 1) / 20)`, early exit to `sort_unstable_by` otherwise), followed by non-chaining competition ranking (`1e-12` tolerance). Full ranking space remains `O(n)`.

Note: Empirical numerical validation tests the specified cases and tolerances; it is **not** a formal proof of zero error across all possible floating-point inputs.

Full specification: [docs/algorithms/numerical-stability.md](algorithms/numerical-stability.md).

## Running Verification

```sh
blood check
blood lint
blood test --engine vm
blood test
python3 validation/compare.py                # fixture + 301 validation cases (147,964 checks)
python3 validation/compare.py --fixture-only # fixed case.csv fixture only
python3 validation/compare.py --vm-only      # VM representative checks only
python3 validation/test_topsis_reference.py -v
python3 validation/compare_topsis.py         # 149 extreme TOPSIS cases, VM + native
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
python3 -m unittest discover -s benchmarks/cross-language/tests -v
```

For the native weighting APIs on `main`, run the following in an activated Python virtual environment from the repository root. Each comparison script executes both Blood engines.

```sh
python3 -m pip install mpmath==1.3.0
python3 validation/test_critic_reference.py -v
python3 validation/compare_critic.py
python3 validation/test_ahp_reference.py -v
python3 validation/compare_ahp.py
python3 validation/test_combined_reference.py -v
python3 validation/compare_combined.py
```

## Coverage

- **Blood tests** cover the native package and examples. The test runner reports the current count for each engine.
- **CRITIC** checks dispersion, signed conflict, degenerate cases and the TOPSIS pipeline.
- **AHP** checks pairwise judgments, eigenvector and geometric weights, consistency and ranking.
- **Combined weighting** checks source scaling, coefficient splits, masking, common support, extreme ratios, recoverable underflow and exact ranks. The [numerical contract](algorithms/numerical-stability.md) explains why checking tiny weights requires more than an absolute tolerance.
- **Extreme TOPSIS** (`validation/compare_topsis.py`): 149 deterministic cases against the exact-rational/Decimal reference (`validation/topsis_reference.py`, 120/220-digit convergence max relative difference `6.99e-120`) cover subnormal/normal boundaries, huge and tiny weights, constant/zero-weight columns, one-sided zero distances, both-sided tiny distances, true ties, tolerance ladders, weight scaling and row/column permutations. Both VM and native pass `149/149` with exact rank agreement; the native report classifies `235` structural zeros, `70` legitimate final underflows and `1236` mandatory-positive checks (`296` subnormal, `940` normal), maximum relative error `2.51e-16` and maximum subnormal ULP `1`.

The original normalization, entropy and TOPSIS suite in `compare.py` reports two separate counts.

- **301 validation cases:** fixed-seed randomized matrices, extreme scales, error contracts, and property tests in `validation/m4_suite.py` (`53` representative cases also run on VM).
- **147,964 numerical checks:** individual field comparisons against an independent 80-digit Python `Decimal` reference (`0` failures, `276/276` exact rank matches, `47` property pairs with max drift `7.094e-12`).

## Single-Language Benchmark (`bench/mcdm_bench`)

Run the built-in benchmark suite (`-O3`) with iteration-independent FNV-1a output digests:

```sh
blood bench bench/mcdm_bench
blood bench bench/mcdm_bench --samples 3 --save baseline
blood bench bench/mcdm_bench --samples 5 --compare baseline
```

Reference magnitudes measured at `v0.1.0` on Windows x64 (Blood `0.0.23`, Clang `20.1.8`, `-O3`, 5 samples, original `sort_by`):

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

Timings vary by hardware, CPU frequency scaling, and sample count. For the controlled 10M-element cross-language and adaptive-ranking study, see [docs/research/adaptive-ranking.md](research/adaptive-ranking.md).
