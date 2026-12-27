# Validation, Numerical Contract & Benchmarks

## Numerical Contract Summary

- **No double normalization:** `topsis` and `entropy_topsis` operate directly on min-max normalized matrices.
- **Compensated summation:** column sums, KL divergences, direct entropies, weight totals, and squared Euclidean distances use Neumaier compensated summation.
- **Cancellation protection:** near-uniform columns evaluate $n D_{\mathrm{KL}}(p \| U)$ via `std.f64.fma` plus a 12th-order Horner polynomial / `log1p`; near-zero entropy columns ($d > 0.5$) switch to direct compensated Shannon summation.
- **Exact power-of-two scaling:** tiny entropy columns scale by `2^400` or `2^800`; TOPSIS rows whose largest weighted gap is below `2^-450` rescale by `2^600` / `2^-600`.
- **Overflow-safe weights:** active weights are divided by the largest active weight before summation (`[1e308, 1e308]` normalizes safely to `[0.5, 0.5]`).
- **Ranking (`main`, post-`v0.1.0`):** exact descending sort on unrounded `f64` scores using a lightweight `O(1)`-space adjacent-violation dispatcher (skip sort when `V = 0`, `sort_by` when `V <= floor((n - 1) / 20)`, early exit to `sort_unstable_by` otherwise), followed by non-chaining competition ranking (`1e-12` tolerance). Full ranking space remains `O(n)`.

Note: Empirical numerical validation tests the specified cases and tolerances; it is **not** a formal proof of zero error across all possible floating-point inputs.

Full specification: [docs/algorithms/numerical-stability.md](algorithms/numerical-stability.md).

## Running Verification

```sh
blood test --engine vm                       # 66 automated tests on main (VM)
blood test                                   # 66 automated tests on main (native)
python3 validation/compare.py                # fixture + 301 validation cases (147,964 checks)
python3 validation/compare.py --fixture-only # fixed case.csv fixture only
python3 validation/compare.py --vm-only      # VM representative checks only
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
python3 -m unittest discover -s benchmarks/cross-language/tests -v
```

Counts kept distinct:

- **66 automated Blood tests on `main`** (`55` in `packages/mcdm`, `5` in `examples/equipment`, `3` in `examples/supplier`, `3` in `examples/sustainability`). The `v0.1.0` release tag had `58` automated tests (`47` in `packages/mcdm`).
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
