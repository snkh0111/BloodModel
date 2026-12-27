# Adaptive Ranking in Blood: Profiling and Optimizing TOPSIS on One Million Alternatives

**English** | [简体中文](adaptive-ranking.zh-CN.md)

**Project:** [BloodModel](https://github.com/snkh0111/BloodModel) · **Project lead and maintainer:** `snkh0111` · **Toolchain studied:** Blood `0.0.23`, Clang `20.1.8`, Rust `1.97.1`, Python `3.13.5`, NumPy `2.4.4`

> **Release note:** The adaptive ranking strategy described here was originally merged in commit [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627) and shipped in [`v0.2.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.2.0) (commit [`e50eb1d`](https://github.com/snkh0111/BloodModel/commit/e50eb1d342b4f04104dd5a31c28002d33af5f588)). The earlier [`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/45169009a8621cb0f5e6fd3a2489d9fc7e165047) tag used Blood's original stable `order.sort_by` and does **not** include adaptive ranking.

---

## 1. Abstract

BloodModel was initiated by `snkh0111` to explore mathematical modeling and scientific computing in [Blood](https://github.com/anomalyco/blood). This technical report documents an empirical, single-threaded Windows 11 study of dense, numerically stabilized multi-criteria decision analysis (Entropy-TOPSIS) at 10 million matrix elements across four aspect ratios (`XL 100k×100`, `XXL 1M×10`, `ISO3 10k×1k`, `W3 1k×10k`).

On wide and balanced 10M shapes (`ISO3`, `W3`), the original BloodModel implementation tracks a numerically matched Rust baseline (`Rust B`, compiled with `overflow-checks=false`) within `1.04–1.08×` end-to-end. On the tall `XXL` (`1,000,000×10`) matrix, however, `TOPSIS` ran **`4.778×`** slower than `Rust B` in controlled replication. Sorting dominated the observed runtime gap, accounting for approximately **`282 ms`** of additional execution time in the instrumented comparison (`312.4 ms` vs. `30.8 ms`), with normalized cost $T(n)/(n\log_2 n)$ rising sharply above $n = 250{,}000$.

Replacing `order.sort_by` with `order.sort_unstable_by` sped up random `XXL TOPSIS` by `2.88×` in initial evaluation, but introduced reproducible `>10%` regressions on nearly descending inputs (and `1.56–1.79×` regressions on shuffled descending blocks). We therefore implemented and validated a lightweight `O(1)`-space adjacent-violation dispatcher (`classify_sort_mode`, early exit at `1/20 = 5%`, skip-sort fast path when `V = 0`) that preserves exact IEEE-754 comparison order and non-chaining `1e-12` competition-ranking semantics. On confirmation runs (`n = 10` interleaved isolated-process rounds per cell), `XXL TOPSIS` median runtime dropped from **`295.50 ms` to `113.23 ms`** (paired geometric speedup **`2.671×`, 95% t-CI `[2.493, 2.862]`**), `XXL Entropy-TOPSIS` dropped from **`634.32 ms` to `421.04 ms`** (**`1.495×`, `[1.440, 1.553]`**), and no statistically supported `>10%` regression was observed across key confirmation scenarios (two `100k` nearly descending cells remain statistically inconclusive due to interval width crossing `1.10×`). All **301** high-precision Decimal cases (`147,964` checks), **66** automated Blood tests, and **34/34** byte-for-byte `BMOUT001` output comparisons pass with zero failures.

---

## 2. Motivation

Early-stage scientific libraries written in pre-alpha systems languages face a common question: *where do real-world performance bottlenecks actually live once numerical safeguards are enabled?* Rather than guessing about cloning, bounds checks, or floating-point compensation, we designed a strictly neutral, reproducible benchmarking campaign with clear numerical equivalence gates and separate measurement families:

1. Cross-language baseline and controlled single-threaded Windows replication across 10M-element shapes.
2. Instrumented phase profiling and minimal zero-dependency reproduction.
3. Evaluation of simple unstable sorting across uniform and adversarial score distributions.
4. Design, threshold freezing, and independent confirmation of a lightweight adaptive ranking dispatcher.

---

## 3. Mathematical and Numerical Design

BloodModel's `mcdm` package evaluates a dense finite row-major decision matrix $X \in \mathbb{R}^{n \times m}$ ($n \ge 2$ alternatives, $m \ge 1$ criteria) with column directions $\text{dir}_j \in \{\text{Benefit}, \text{Cost}\}$:

- **Min-max normalization (`normalize`):** For non-constant columns, maps benefit columns via $(x_{ij} - x_j^{\min}) / (x_j^{\max} - x_j^{\min})$ and cost columns via $(x_j^{\max} - x_{ij}) / (x_j^{\max} - x_j^{\min})$ into $[0, 1]$. Constant columns map to `0.0` with `constant[j] = true`; all-constant matrices return `MatrixError.NoVariation`.
- **Shannon entropy weighting (`entropy_weights`):** Computes column proportions and normalized entropy $e_j$ using $0\ln 0 = 0$, Neumaier compensated summation [2], exact power-of-two column scaling, and a dual-path cancellation guard (`fma` + Horner series / `log1p` for near-uniform columns; direct compensated Shannon summation for near-zero entropy). Weights satisfy $w_j \propto 1 - e_j$ (constant columns receive `weight = 0.0`).
- **TOPSIS (`topsis`):** Operates directly on a pre-normalized matrix without double normalization. Effective weights scale active weights by their maximum before compensated summation (safe up to `[1e308, 1e308]`). Distances to observed extrema $z_j^+, z_j^-$ are accumulated with Neumaier compensation and a cold `2^-450` underflow rescaling path:
  $$D_i^+ = \sqrt{\sum_{j=0}^{m-1} \left[w_j(z_j^+ - z_{ij})\right]^2}, \qquad D_i^- = \sqrt{\sum_{j=0}^{m-1} \left[w_j(z_{ij} - z_j^-)\right]^2}, \qquad C_i = \frac{D_i^-}{D_i^+ + D_i^-}.$$
- **Competition ranking with non-chaining tolerance:** Index vector `order` is sorted in **exact** descending order of unrounded `f64` scores (never introducing tolerance inside the comparator). Starting from `leader = 0`, for each $k = 0 \dots n-1$, if $C_{\text{order}[\text{leader}]} - C_{\text{order}[k]} > 10^{-12}$, `leader` is updated to $k$; then `ranks[order[k]] = leader + 1` writes back to original row order.

### Why Stable and Unstable Sorting Produce Identical Ranks

For every valid input reaching `competition_ranks`, prior validation guarantees finite `scores[i] ∈ [0, 1]` with no `NaN`. IEEE-754 `<`, `>`, and `==` (treating `+0.0 == -0.0`) therefore form a strict weak order. Stable and unstable descending sorts differ **only** in the relative ordering of strictly equal scores. Because every element of an equal-score block has identical difference relative to `scores[order[leader]]`, receives the same `leader + 1`, and writes its rank back to its own original index `order[k]`, the returned `ranks` vector is mathematically invariant to sort stability.

Full specifications appear under [`docs/algorithms/`](../algorithms/topsis.md).

---

## 4. Experimental Setup

All formal performance results in this report were measured in **separate, non-merged experiment families** on one Windows 11 (`x86_64`) host:

| Component | Configuration |
|---|---|
| OS / Hardware | Windows 11 (`x86_64`), AMD Ryzen 9 8945HX (16 physical cores / 32 logical threads), 31.8 GiB RAM |
| Blood | `0.0.23`, Clang `20.1.8`, `--release --opt 3` (integer overflow checks **enabled** by default) |
| Rust | `1.97.1`, `opt-level=3`, `lto=false`, `codegen-units=1`, `overflow-checks=false` |
| Python / NumPy | Python `3.13.5`, NumPy `2.4.4` (single-threaded OpenBLAS) |
| Thread Controls | `OMP`, `OPENBLAS`, `MKL`, `NUMEXPR`, `VECLIB_MAXIMUM`, `RAYON`, `BLIS` all set to `1` |
| Protocol | Interleaved randomized isolated-process rounds (`n = 10`), deterministic UTF-8 LF config hashing, lossless `BMDS0001` / `BMOUT001` formats, FNV-1a checksum anti-DCE verification |

Two numerical tracks are kept distinct:
- **Track A (`rust_a`, `python_numpy_a`):** Standard vectorized/floating-point formulations without Neumaier compensation or dual-path near-uniform stabilization.
- **Track B (`bloodmodel_b`, `rust_b`):** Numerically matched implementations preserving compensated summation and stabilization logic.

Primary paired estimator across rounds is the **geometric mean ratio** $\exp\!\left(\frac{1}{n}\sum_r \ln(T_{\text{num},r}/T_{\text{den},r})\right)$ with 95% paired log-ratio Student-$t$ confidence intervals ($df = 9$) and Holm-Bonferroni adjusted two-sided $p$-values within each predefined comparison family.

---

## 5. Cross-Language Baseline (10M Controlled Replication)

From `windows_controlled_replication` (source [`830d1af`](https://github.com/snkh0111/BloodModel/commit/830d1aff38fc51f69efa215140d5c8c1194dd679), baseline `sort_by`, `n = 10` rounds, uniform `[0, 1]`):

![Figure 1. 10M-element performance across four matrix shapes](figures/01_topsis_matrix_shapes.svg)

| Shape (`rows×cols`) | Workload | BloodModel B (ms) | Rust B (ms) | Rust A (ms) | NumPy A (ms) | Blood B / Rust B [95% t-CI] | NumPy A / Blood B |
|---|---|---:|---:|---:|---:|---:|---:|
| `XL (100k×100)` | `topsis` | 34.7 | 22.0 | 14.3 | 128.8 | 1.577× `[1.489, 1.670]` | 3.709× |
| `XXL (1M×10)` | `topsis` | **420.5** | **95.2** | 79.1 | 644.1 | **4.778×** `[4.288, 5.324]` | 1.353× |
| `ISO3 (10k×1k)` | `topsis` | 24.2 | 20.9 | 13.3 | 117.1 | 1.170× `[1.106, 1.237]` | 4.820× |
| `W3 (1k×10k)` | `topsis` | 24.5 | 20.0 | 12.7 | 112.2 | 1.224× `[1.179, 1.271]` | 4.515× |
| `XL (100k×100)` | `entropy_topsis` | 328.1 | 266.1 | 139.9 | 455.4 | 1.252× `[1.204, 1.302]` | 1.342× |
| `XXL (1M×10)` | `entropy_topsis` | 664.6 | 336.3 | 221.7 | 840.5 | 1.923× `[1.836, 2.014]` | 1.295× |
| `ISO3 (10k×1k)` | `entropy_topsis` | 298.1 | 286.9 | 162.6 | 435.3 | 1.040× `[1.020, 1.060]` | 1.464× |
| `W3 (1k×10k)` | `entropy_topsis` | 261.4 | 239.9 | 118.2 | 383.2 | 1.080× `[1.051, 1.111]` | 1.471× |

*(Full table including `normalize` and `entropy_weights` lives in [`data/runtime_summary.csv`](data/runtime_summary.csv) and [`data/paired_ratios.csv`](data/paired_ratios.csv). Note that on `entropy_weights` alone, single-threaded NumPy A outperformed BloodModel B across all four 10M shapes: `NumPy A / Blood B` = `0.758–0.855×`. We do not generalize any single workload ratio to whole-language claims.)*

A separate Rust `overflow-checks=yes` vs `no` sensitivity experiment showed modest impact on `entropy_weights` (`+5.5%` to `+7.3%`) and essentially zero impact on `XXL topsis` (`1.002× [0.961, 1.045]`), confirming the `~4.8×` gap was **not** caused by integer overflow checks.

*(Historical context: an earlier 2-round exploratory run showed the same `XXL` gap trend at `~4.8×`, and is not merged into the 10-round replication intervals above.)*

---

## 6. Profiling the Ranking Bottleneck

Using a separately built, instrumented profiler ([`bb453af`](https://github.com/snkh0111/BloodModel/commit/bb453af96a1d2b1bd9e48bf670bbef231b78c0e1)), we split `TOPSIS` into seven phases: `(A)` bounds check, `(B)` effective weights, `(C)` distances + scores, `(D)` index allocation, `(E)` `order.sort_by`, `(F)` rank fill, and `(G)` result struct construction.

![Figure 2. Instrumented TOPSIS phase breakdown across 10M shapes](figures/02_topsis_phase_breakdown.svg)

On `XXL (1,000,000×10)` (`n = 10` rounds, median ms):

| Phase | BloodModel B (ms) | Rust B (ms) | Difference (ms) | Share of Net Gap |
|---|---:|---:|---:|---:|
| A: bounds check | 15.291 | 15.940 | -0.649 | -0.2% |
| B: effective weights | 0.001 | 0.003 | -0.001 | 0.0% |
| C: distances + scores | 23.557 | 23.526 | +0.031 | 0.0% |
| D: index alloc | 1.694 | 1.420 | +0.274 | 0.1% |
| **E: `order.sort_by`** | **312.419** | **30.811** | **+281.608** | **100.48%** |
| F: rank fill | 7.949 | 8.949 | -1.000 | -0.36% |
| G: result struct | 0.0003 | 0.0001 | +0.0002 | 0.00% |

*Denominator note:* The table above uses the **difference of sums of phase medians** (`360.912 − 80.649 = 280.264 ms`); `order.sort_by` exceeds `100%` because BloodModel B was slightly faster than Rust B on bounds checking (`-0.649 ms`) and rank fill (`-1.000 ms`). Using the **median of per-round phase sums** (`362.550 − 82.974 = 279.576 ms` from [`data/phase_breakdown.csv`](data/phase_breakdown.csv)) gives `100.73%`. The two denominators differ slightly because the median of a sum does not necessarily equal the sum of medians.

Every non-sorting phase in BloodModel B matched Rust B closely (`distances + scores` was `1.00×`). On `XL` (`100k` rows), `sort_by` represented `24.1%`; on `ISO3` (`10k`), `2.2%`; on `W3` (`1k`), `0.2%`. Input matrix cloning in the benchmark runner occurs strictly outside the timed region.

We also isolated sorting across $n \in \{10^3, 10^4, 10^5, 2.5\times 10^5, 5\times 10^5, 10^6\}$ on uniform random `f64` arrays:

![Figure 3. Isolated sorting time versus input size](figures/03_sorting_cost_vs_size.svg)

![Figure 4. Normalized sorting cost T(n) / (n log2 n)](figures/04_normalized_sorting_cost.svg)

Blood's `index sort_by` normalized cost rose sharply from `5.89 ns/(n log₂ n)` at `n = 100k` to `7.06` (`250k`), `10.51` (`500k`), and **`14.65`** (`1M`), whereas `Rust index sort_by` stayed flat at `1.03–1.53 ns/(n log₂ n)` and Blood's `index sort_unstable_by` stayed much flatter (`~2.6–3.9 ns/(n log₂ n)`). Blood's built-in ascending float sort `std.slice.sort_f64_stable` reached `12.83 ms` at `n = 1M` (shown solely as a direct-value throughput reference without index permutation). Because measurements cover finite $n \le 10^6$, Figure 4 documents an empirical scaling rise — **not** a proof of an asymptotic complexity change.

A zero-dependency 60-line minimal reproduction ([`min_sort_repro.blood`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.blood), [`min_sort_repro.rs`](../../benchmarks/cross-language/profiling/min_repro/min_sort_repro.rs)) reproduced a **`9.03×`** (`unpinned`) / **`9.27×`** (`pinned`) gap on `n = 1,000,000`. Pre-optimization IR inspection of Blood `0.0.23` (`--emit ir`) showed `std.sort_core` routing `n > 256` to `std.sort_indexed_core` with indirect closure calls and bounds checks; however, because post-optimization LLVM assembly was not inspected, IR observations alone do not prove what LLVM O3 failed to inline.

---

## 7. Evaluating Unstable Sorting

Because exact-order tie ranking is invariant to sort stability, our first hypothesis simply replaced `order.sort_by` with `order.sort_unstable_by` (reconstructible as a 1-line diff from [`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567)).

![Figure 5. Isolated sorting trade-off of unstable sort on 1M-element distributions](figures/05_unstable_sort_tradeoff.svg)

On `random`, `real_xxl_topsis`, and `many_dups`, `sort_unstable_by` cut isolated 1M sort time by `3.7–6.0×` (`292.1 → 79.2 ms`, `314.8 → 79.3 ms`, `119.3 → 19.9 ms`). However, on `nearly_sorted` (`1%` random swaps on descending scores), isolated time **regressed** from `56.6 ms` to `78.7 ms`. In full-API testing under our pre-committed merge criteria, simple `sort_unstable_by` triggered reproducible `>10%` regressions on `nearly_sorted_desc` (and later `1.56–1.79×` regressions on `many_desc_blocks_shuffled`), failing acceptance and remaining unmerged.

---

## 8. Input Distribution Sensitivity

A separate development sweep (disjoint seed from confirmation) measured `baseline` vs `unstable` across `nearly_sorted_desc` swap rates from `0.01%` to `10%` at `n = 1,000,000`. Note that the **random swap rate is not equal to the adjacent descending violation rate** $r$: each random swap typically creates up to two adjacent violations.

- `0.01%` swap ($r \approx 0.0002$): `unstable / baseline = 2.84×`
- `0.1%` swap ($r \approx 0.0020$): `2.10×`
- `0.5%` swap ($r \approx 0.0099$): `1.59×`
- `1.0%` swap ($r \approx 0.0196$): `1.43×`
- `2.0%` swap ($r \approx 0.0384$): `0.99×` (empirical crossover)
- `5.0%` swap ($r \approx 0.0907$): `0.72×`
- `10.0%` swap ($r \approx 0.1646$): `0.64×`

We also evaluated adversarial patterns demonstrating that **adjacent violation rate is not a complete proxy for sorting difficulty**: e.g., `two_desc_blocks_swapped` ($r \approx 10^{-6}$, `base=13.1 ms` vs `unst=69.4 ms`) and `many_desc_blocks_shuffled` ($r \approx 3.5\times 10^{-5}$, `27.9` vs `70.4 ms`) strongly favor `stable`, while `variable_len_runs` ($r \approx 0.516$, only 45 monotone runs), `random_prefix_sorted_suffix` ($r \approx 0.100$), `sorted_prefix_random_suffix` ($r \approx 0.100$, scans `90%` before early exit), and `alternating_hi_lo` ($r \approx 0.500$) are known counterexamples where high $r$ does not mean `unstable` is strictly faster.

---

## 9. Adaptive Ranking Strategy

The merged strategy on `main` ([`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)) adds a single private helper `classify_sort_mode` in `packages/mcdm/topsis.blood` using exact integer arithmetic (no floating-point division, no multiplication overflow):

$$V = \sum_{i=1}^{n-1} \mathbf{1}[\text{scores}[i-1] < \text{scores}[i]], \qquad \text{limit} = \left\lfloor \frac{n - 1}{20} \right\rfloor.$$

![Figure 6. Adaptive ranking decision flow in mcdm.topsis](figures/06_adaptive_decision_flow.svg)

- If `n < 2` or `V = 0`: return `mode 0` (already non-increasing for finite scores; skip sort).
- If `0 < V ≤ floor((n - 1) / 20)`: return `mode 1` (`order.sort_by`).
- If `V > floor((n - 1) / 20)`: stop scanning immediately and return `mode 2` (`order.sort_unstable_by`).

**Threshold & complexity caveats:**
- The `1/20` (`5%`) threshold is an **empirical engineering choice** selected on a disjoint development set to cover the observed `0–2%` random-swap crossover regime with seed margin. It is **not** a universally optimal mathematical constant.
- **Detection** runs in worst-case $O(n)$ time and **$O(1)$ auxiliary space** (early-exiting after scanning `~10%` of random / real `XXL` scores, `~0.30 ms` in separate diagnostics).
- **Full ranking** still allocates `order: Vec<u64>` and `ranks: Vec<u64>`, so total ranking space complexity remains **$O(n)$** (and full `TOPSIS` remains $O(nm + n\log n)$ time, $O(n + m)$ space).

---

## 10. Production API Results

Confirmed via `1,100` isolated-process runs (`440` core/vs-Rust + `540` new-seed distribution confirmation + `120` historical `nearly_sorted_desc` reproduction; `1,100/1,100` checkpoint-reconciled).

![Figure 7. Production API speedup across all six matrix shapes](figures/07_production_before_after.svg)

| Shape | Workload | Baseline (ms) | Adaptive (ms) | `Base / Adaptive` [95% t-CI] | `p (Holm)` |
|---|---|---:|---:|---:|---:|
| `M (1k×20)` | `topsis` | 0.098 | 0.081 | **1.194×** `[1.149, 1.240]` | `2.22e-05` |
| `L (10k×50)` | `topsis` | 2.013 | 1.636 | **1.170×** `[1.092, 1.254]` | `5.69e-03` |
| `XL (100k×100)` | `topsis` | 33.933 | 29.959 | 1.129× `[1.044, 1.222]` | `5.37e-02` |
| **`XXL (1M×10)`** | **`topsis`** | **295.501** | **113.233** | **`2.671×` `[2.493, 2.862]`** | **`1.60e-09`** |
| **`XXL (1M×10)`** | **`entropy_topsis`** | **634.321** | **421.043** | **`1.495×` `[1.440, 1.553]`** | **`1.92e-08`** |
| `ISO3 (10k×1k)` | `topsis` | 24.110 | 24.912 | 0.977× `[0.936, 1.020]` | `1.00e+00` |
| `W3 (1k×10k)` | `topsis` | 24.849 | 25.402 | 1.003× `[0.960, 1.048]` | `1.00e+00` |

### Regression Recovery & Remaining Uncertainty

![Figure 8. Full-API regression recovery across key distributions](figures/08_regression_recovery.svg)

No cell triggered our pre-committed rejection rule (`adaptive / baseline > 1.10` with 95% CI lower bound `> 1.0`), whereas simple `sort_unstable_by` failed `8` cells in the same confirmation run:

- Historical `100k×10 nearly_sorted_desc topsis`: unstable `1.526×` → adaptive **`1.008× [0.976, 1.040]`**.
- Historical `1M×10 nearly_sorted_desc topsis`: unstable `1.235×` → adaptive **`1.004× [0.953, 1.057]`**.
- New-seed `1M×10 many_desc_blocks_shuffled topsis`: unstable `1.794×` → adaptive **`1.027× [0.996, 1.060]`**.
- New-seed `1M×10 grouped_ties / random / many_dups`: adaptive retained `4.93× / 2.59× / 2.52×` speedups (`adaptive / baseline = 0.203× / 0.386× / 0.397×`).
- **Two statistically inconclusive cells** (wide `n = 10` CIs crossing `1.10×`, so we **cannot** exclude `>10%` slowdown on these two inputs):
  - New-seed `100k×10 nearly_sorted_desc topsis`: **`1.025× [0.902, 1.164]`** (`p_Holm = 1.00`).
  - Historical `100k×10 nearly_sorted_desc entropy_topsis`: **`1.046× [0.976, 1.120]`** (`p_Holm = 0.704`).

### Same-Track 10M Comparison vs. Rust B

![Figure 10. Same-track 10M comparison vs. Rust B](figures/10_adaptive_vs_rust_b.svg)

In shared interleaved rounds (`Rust B`, `overflow-checks=false`), `XXL TOPSIS` improved from **`4.258×`** to **`1.594×`** (`113.23 ms` vs `71.10 ms`) and `XXL Entropy-TOPSIS` improved from **`1.919×`** to **`1.284×`** (`421.04 ms` vs `329.16 ms`).

---

## 11. Correctness and Numerical Validation

![Figure 9. Numerical validation overview across 301 cases](figures/09_numerical_validation_overview.svg)

- **301-case cross-language Decimal suite (`validation/compare.py`):** **`147,964 / 147,964`** field checks against independent 80-digit Python `Decimal`, **`0` failures**, **`276/276`** exact rank matches, `47` property pairs (max drift `7.094e-12`), `53/53` VM representative cases.
- **Automated Blood tests (`main`):** **`66/66`** passing on both VM and native engines (including exact `5%` threshold transitions, `n = 0/1/2/20/21`, `+0.0/-0.0`, non-chaining ladders, multi-wrap `mode 1` and scrambled `mode 2` closed-form buckets, and early-exit suffix checks).
- **Large-scale parity:** **`34/34`** complete `BMOUT001` outputs matched **byte-for-byte** across `baseline`, `unstable`, and `adaptive` (up to `112 MB` `XXL entropy_topsis`), plus standalone native `1,000,000`-element closed-form verification covering all three modes and illegal all-equal error contracts (`NoVariation` / `InvalidMask`).

---

## 12. Limitations

1. **Single Windows host:** All formal timing conclusions come from one Windows 11 `AMD Ryzen 9 8945HX` machine; results do not generalize across OSes or CPU microarchitectures.
2. **Linux physical-host performance pending:** Functional CI passes on `ubuntu-24.04`, but CI pass does **not** establish cross-platform performance parity. Dedicated bare-metal Linux reproduction remains deferred.
3. **Small round count (`n = 10`):** Confidence intervals can remain wide on fast `~8–22 ms` cells; two `100k` nearly descending cells cross `1.10×`.
4. **Holm `p`-values vs. 95% intervals:** Individual 95% paired $t$-CIs are unadjusted; Holm-Bonferroni `p`-values adjust strictly within each predefined comparison family and are reported separately.
5. **Measurement scope & tracks:** `validated_api_call` vs `end_to_end`, and Track A vs Track B, must not be conflated. Blood `0.0.23` enables integer overflow checks by default while `Rust B` disables them (`overflow-checks=false`).
6. **Memory metric:** Windows `PeakWorkingSetSize` reports process-total peak RSS (OS loader + dataset + all buffers); cross-process differences (`~271.45 MiB` across all three variants on `XXL`) cannot isolate per-algorithm allocation.
7. **Historical drift:** An earlier 10M replication run exhibited a synchronized ~30–40% runtime step-shift midway through `XXL topsis` across all four implementations, mitigated by interleaved pairing.
8. **Heuristic limits:** `5%` adjacent violation rate is not universally optimal and has documented counterexamples (`variable_len_runs`, `alternating_hi_lo`, prefix/suffix splits).
9. **No universal language claims:** This study evaluates one library's workloads; it does not claim Blood is universally faster or slower than Python, NumPy, or Rust.

---

## 13. Reproduction

See [reproduction.md](reproduction.md) and [`benchmarks/cross-language/reporting/README.md`](../../benchmarks/cross-language/reporting/README.md). All 10 figures regenerate identically from `docs/research/data/*.csv` in a clean clone with no private files required. Raw per-round timing logs remain private; full statistical inference requires re-running benchmarks with the public harnesses.

---

## 14. Future Work

- Dedicated bare-metal Linux performance reproduction and cross-platform consistency classification.
- Investigating whether Blood's `std.slice.sort_f64_stable` (or upstream improvements to `std.Vec.sort_by` / `std.sort_indexed_core`) can close the remaining `~1.59×` gap to `Rust B` on `XXL TOPSIS`.
- Expanding MCDM method coverage (e.g., AHP, CRITIC, VIKOR) under the same numerical validation discipline.

---

## 15. References

1. Hwang, C.-L., & Yoon, K. (1981). *Multiple Attribute Decision Making: Methods and Applications*. Lecture Notes in Economics and Mathematical Systems, Vol. 186. Springer-Verlag. DOI: [10.1007/978-3-642-48318-9](https://doi.org/10.1007/978-3-642-48318-9)
2. Neumaier, A. (1974). Rundungsfehleranalyse einiger Verfahren zur Summation endlicher Summen. *Zeitschrift für Angewandte Mathematik und Mechanik*, 54(1), 39–51. DOI: [10.1002/zamm.19740540106](https://doi.org/10.1002/zamm.19740540106)
3. Shannon, C. E. (1948). A Mathematical Theory of Communication. *Bell System Technical Journal*, 27(3), 379–423. DOI: [10.1002/j.1538-7305.1948.tb01338.x](https://doi.org/10.1002/j.1538-7305.1948.tb01338.x)
4. Holm, S. (1979). A Simple Sequentially Rejective Multiple Test Procedure. *Scandinavian Journal of Statistics*, 6(2), 65–70.
5. Blood Language (`0.0.23`). Official repository and documentation: [github.com/anomalyco/blood](https://github.com/anomalyco/blood).
6. BloodModel Source Revisions: [`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/45169009a8621cb0f5e6fd3a2489d9fc7e165047), [`c0e087e`](https://github.com/snkh0111/BloodModel/commit/c0e087ee1fb043dc7c376a61ab4cf7a95703a41f), [`830d1af`](https://github.com/snkh0111/BloodModel/commit/830d1aff38fc51f69efa215140d5c8c1194dd679), [`bb453af`](https://github.com/snkh0111/BloodModel/commit/bb453af96a1d2b1bd9e48bf670bbef231b78c0e1), [`7c5c5be`](https://github.com/snkh0111/BloodModel/commit/7c5c5be834f9aa56991b39f270c8f0031679d567), [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627).
