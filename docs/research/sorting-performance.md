# Sorting a Million Scores in Blood: Performance and Memory Trade-offs in TOPSIS Ranking

**Author & Maintainer:** [snkh0111](https://github.com/snkh0111) · **Project:** [BloodModel](https://github.com/snkh0111/BloodModel) (`v0.2.0`)  
**Compilers Evaluated:** Blood `0.0.23` (`#5451f8f8`) and Blood `0.0.24` (`#2f887fb2`) · **Platform:** Single-threaded Windows 11 (`x86_64`, `AMD Ryzen 9 8945HX`)  
**Supporting Artifacts:** [Summary data](sorting-data/README.md) · [Figures](sorting-figures/) · [Standalone minimal reproduction](../../benchmarks/cross-language/profiling/sorting/minimal/README.md) · [Previous adaptive-ranking study](adaptive-ranking.md)

---

## 1. Executive Summary

This report presents a controlled empirical study of **indirect index sorting** in native [Blood](https://github.com/anomalyco/blood): sorting a `u64` permutation vector `order` (`0..n`) in descending order of indirectly accessed finite `f64` scores (`scores[i]`), the core sorting pattern inside BloodModel's TOPSIS ranking stage.

Across **1,280** synthetic indirect-sorting timings, **560** TOPSIS ranking-phase timings on real TOPSIS score arrays, and **150** isolated-process peak-memory probes comparing Blood `0.0.23` and `0.0.24`:

- **Key result (synthetic random 1M scores, Blood `0.0.24`):** `std.Vec.sort_by_key` (`S3`, key `-scores[i]`) achieved a **14.56×** paired geometric-mean speedup over `std.Vec.sort_by` (`S1`, 95% bootstrap CI `[13.39, 15.79]`), a **5.16×** speedup over `std.Vec.sort_unstable_by` (`S2`, `[4.50, 5.85]`), and a **5.43×** speedup over BloodModel's current `v0.2.0` adaptive strategy (`S4`, `[4.74, 6.08]`) — at a descriptive peak Working Set increase of **+30.57 MiB** (**+32.06 B/elem**) relative to the no-sort baseline (`19.23 → 49.80 MiB`).
- **Key result (real TOPSIS ranking phase only, 1M random scores, Blood `0.0.24`):** Including both sorting and non-chaining competition-rank assignment, `S3` reduced median ranking-phase latency from **224.55 ms** (`S4`) to **45.37 ms** (paired geometric-mean ratio `S4 / S3 = 4.86×` `[4.29, 5.46]`; `S1 / S3 = 11.76×` `[11.15, 12.48]`). This covers the **ranking phase only**, not end-to-end TOPSIS execution.
- **Unfavorable regimes (regressions):** On already ordered (`descending`, `all_equal`, `V = 0`) and strictly `ascending` `1M` inputs, `S3` was **slower** than `S1` (`0.49×–0.59×`) and dramatically slower than `S4`'s `V = 0` skip-sort fast path (`S4 / S3 = 0.05×–0.06×`, ~`0.36 ms` vs. `6.26–6.86 ms`).
- **Compiler comparison (`0.0.23` vs. `0.0.24`):** Across all eight `1M` synthetic distributions, paired `T(0.0.23) / T(0.0.24)` ratios clustered near `1.0×` with most 95% CIs crossing `1.0`. No systematic speedup appeared for this `1M × u64` indirect workload.
- **Production code status:** BloodModel `v0.2.0`'s production ranking algorithm and `1/20 = 5%` threshold were **not changed** in this study. A combined candidate (`V = 0` skip-sort plus `sort_by_key`) has **not** yet been formally benchmarked.

---

## 2. Motivation

In a prior [Windows 11 adaptive-ranking study](adaptive-ranking.md) on `1M × 10` TOPSIS matrices, profiling showed that indirect `order.sort_by` dominated the ranking phase. Introducing an `O(1)`-space adjacent-violation dispatcher (`S4`) in BloodModel `v0.2.0` yielded a `2.67×` end-to-end TOPSIS speedup over BloodModel's own prior `sort_by` implementation while avoiding `sort_unstable_by` regressions on nearly descending scores.

Shortly after `v0.2.0`, Blood `v0.0.24` landed two changes in `std/sort.blood` (PR [#4247](https://github.com/anomalyco/blood/pull/4247) and PR [#6359](https://github.com/anomalyco/blood/pull/6359)), while upstream discussions ([#2543](https://github.com/anomalyco/blood/issues/2543) and [#2542](https://github.com/anomalyco/blood/issues/2542)) highlighted closure-call overhead and random-access index merging in `std.slice.sort_by`. This follow-up study answers three practical questions:

1. Did Blood `0.0.24` materially change `1M × u64` indirect `f64` sorting performance relative to `0.0.23`?
2. How does `std.Vec.sort_by_key` compare against `sort_by`, `sort_unstable_by`, and BloodModel's adaptive `S4` across both favorable and unfavorable score distributions — including real TOPSIS score arrays?
3. What is the process-level peak memory cost of each strategy on `n = 1,000,000`?

---

## 3. Workload and Ranking Semantics

The exact workload studied is **indirect `u64` index sorting over `f64` scores**:

- Input: a read-only slice `scores: [f64]` of length `n` containing **finite** IEEE-754 closeness coefficients (for TOPSIS, values in `[0, 1]`).
- Mutable target: an index vector `order: Vec<u64>` initialized to `[0, 1, ..., n - 1]`.
- Desired order: exact descending order of `scores[order[k]]` — no tolerance is placed inside the sort comparator.

### Exact Descending Order vs. `1e-12` Non-Chaining Competition Ranking

BloodModel separates ordering from tie grouping:

1. **Sorting step:** Orders indices strictly by IEEE-754 comparison (`scores[a] > scores[b] → Less`, `scores[a] < scores[b] → Greater`, else `Equal`). Placing a tolerance test (`|x - y| <= 1e-12`) inside a comparator would violate strict weak ordering (transitivity), causing undefined or non-deterministic sort behavior.
2. **Competition-rank step:** Walks the sorted `order` once with an anchor score `anchor = scores[order[0]]` and current rank `rank = 1`. For index `k > 0`, if `anchor - scores[order[k]] <= 1e-12`, the alternative shares `rank` (**non-chaining**: compared against the group's anchor, never the previous element); otherwise `anchor = scores[order[k]]` and `rank = k + 1` (standard competition ranking: `1, 1, 3`).

Because ties are resolved strictly by the non-chaining rule against exact order, sort **stability** does not alter output ranks when all scores are distinct outside `1e-12`, though stable sorts remain deterministic for exact ties.

---

## 4. Sorting Strategies

Four strategies were measured across identical initial index vectors and score distributions (plus a no-sort `baseline` for memory probes):

| ID | Strategy | Implementation | Stability | Key / Comparator Semantics |
|---|---|---|---|---|
| `S1` | `std.Vec.sort_by` | `std/slice.blood` (`sort_indexed_core` for `n > 256`) | Stable | Exact descending `f64` closure comparator |
| `S2` | `std.Vec.sort_unstable_by` | `std/slice.blood` (pdqsort) | Unstable | Exact descending `f64` closure comparator |
| `S3` | `std.Vec.sort_by_key` | `std/sort.blood` (radix/LSD/MSD path) | Stable | Finite negated key `\|i: u64\| -> f64 => -scores[i]` |
| `S4` | Adaptive (`v0.2.0` production) | `classify_sort_mode` dispatcher | Branch-dependent | `V = 0` → skip sort; `0 < V ≤ ⌊(n − 1) / 20⌋` → `sort_by`; else → `sort_unstable_by` |
| `baseline` | No-sort control | Initializes `scores` and `order` only | N/A | Memory-probe control |

Where `V` is the exact count of adjacent descending violations: `V = |{ i ∈ [1, n − 1] : scores[i − 1] < scores[i] }|`. Scanning `V` uses `O(1)` extra space and exits early once `V > ⌊(n − 1) / 20⌋`.

> **Important distinction:** Negating `f64` keys (`-scores[i]`) is valid only for **finite** scores; `NaN` handling requires explicit validation before sorting (TOPSIS enforces finiteness upstream). Moreover, a hypothetical **`V = 0` skip-sort + `sort_by_key`** hybrid strategy is **not** evaluated in this dataset and remains an untested candidate for future work.

---

## 5. Experimental Environment

All measurements were collected on a single Windows 11 workstation under single-threaded isolated OS processes:

| Component | Configuration |
|---|---|
| Operating System | Windows 11 (`x86_64`) |
| CPU | `AMD Ryzen 9 8945HX` (16 physical cores / 32 logical threads) |
| System Memory | `31.8 GiB` |
| Blood Compilers | `0.0.23` (`#5451f8f8`) and `0.0.24` (`#2f887fb2`, isolated cache directory) |
| C/LLVM Backend | Clang `20.1.8` |
| Build Flags | `--release --opt 3` |
| Orchestration / Analysis | Python `3.13.5` (stdlib bootstrap, `matplotlib` / `numpy` plotting) |

Each compiler version was compiled into its own binary with isolated compiler caches and run sequentially under randomized per-round execution order.

---

## 6. Methodology

### Experiment Families

1. **Synthetic indirect sorting (`T1`, `1,280` records):** `2` compilers (`0.0.23`, `0.0.24`) × `2` sizes (`100,000`, `1,000,000`) × `8` deterministic distributions × `4` strategies (`S1`–`S4`) × `10` independent OS processes per cell (`warmup = 2`, `repeats = 1` per process).
2. **Real TOPSIS ranking phase (`T2`, `560` records):** `2` compilers × `7` `BMSCR001` score arrays generated by BloodModel's TOPSIS pipeline × `4` strategies × `10` independent processes per cell. Measures **sort time + competition-rank assignment** (`total_rank`), excluding matrix normalization, weighting, and distance calculation.
3. **Isolated-process peak memory (`150` records):** `2` compilers × `3` distributions (`uniform_random`, `near_descending_1pct`, `ties_heavy`) at `n = 1,000,000` × `5` strategies (`baseline`, `S1`–`S4`) × `5` independent processes per cell. Measured via Windows `GetProcessMemoryInfo` (`PeakWorkingSetSize` and `PeakPagefileUsage`, `5 ms` polling plus final read). Both `baseline` and `S1`–`S4` perform an **identical symmetric `O(1)`-space post-sort bounds + XOR scan** with zero extra heap allocation.

### Statistical Reporting Conventions

- **Central tendency & spread:** Median, `P25`, `P75`, `IQR`, min, and max (`ms` for timings; `MiB = 1024² bytes` for memory).
- **Primary speedup metric:** **Paired geometric mean** of per-round ratios `T(A)_r / T(B)_r` across the `10` matched rounds, with **95% paired percentile bootstrap confidence intervals** (`10,000` resamples, fixed seed `2026122755`).
- **Ratio direction:** Every table specifies `numerator / denominator`; values `> 1.0×` mean the denominator strategy (or newer compiler) is faster.
- **Note on statistical estimators:** The paired geometric mean of round ratios and the direct **ratio of medians** (`median(A) / median(B)`) are distinct estimators and generally differ slightly (e.g., for `uniform_random` `1M` `0.0.24`, `S1 / S3` is `14.56×` paired geomean vs. `14.87×` ratio of medians). Both are exported in [`sorting-data/`](sorting-data/README.md).

### Correctness Verification

Full permutation and exact-order validation ran in a dedicated correctness gate prior to memory probing (154 checks, all passed). In addition, representative `Round-0` synthetic inputs (`16` inputs: `8` distributions × `2` sizes) and all `7` `BMSCR001` TOPSIS inputs were cross-verified against an independent Python reference implementation of exact descending sort and `1e-12` non-chaining competition ranking. Every `T2` run retained a 64-bit FNV ranking digest; all strategies and compilers agreed on `100%` of digests for every dataset.

---

## 7. Synthetic Sorting Results

### 7.1 `n = 1,000,000` Median Sort Times (`ms`, `10` rounds)

| Distribution | Median `V` (adj. %) | `S4` Branch | `0.0.23` `S1` | `0.0.23` `S2` | `0.0.23` `S3` | `0.0.23` `S4` | `0.0.24` `S1` | `0.0.24` `S2` | `0.0.24` `S3` | `0.0.24` `S4` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `uniform_random` | `499,963` (`50.00%`) | `2` | 424.78 | 175.10 | **28.21** | 175.91 | 431.35 | 166.80 | **29.00** | 176.85 |
| `descending` | `0` (`0.00%`) | `0` | 3.36 | 3.68 | 6.01 | **0.36** | 3.44 | 3.41 | 6.26 | **0.36** |
| `ascending` | `999,999` (`100.00%`) | `2` | 3.67 | **3.35** | 7.06 | 3.50 | 4.05 | **3.57** | 6.70 | 3.97 |
| `near_descending_1pct` | `19,601` (`1.96%`) | `1` | 88.04 | 128.92 | **20.89** | 85.36 | 82.86 | 117.45 | **20.55** | 83.75 |
| `near_descending_5pct` | `90,676` (`9.07%`) | `2` | 135.82 | 95.55 | **23.35** | 115.53 | 158.47 | 106.37 | **23.36** | 123.20 |
| `near_descending_10pct` | `164,782` (`16.48%`) | `2` | 195.69 | 111.83 | **25.44** | 117.45 | 197.41 | 114.44 | **24.21** | 122.61 |
| `ties_heavy` | `468,876` (`46.89%`) | `2` | 154.77 | 43.04 | **17.79** | 40.00 | 177.78 | 43.08 | **17.14** | 46.31 |
| `all_equal` | `0` (`0.00%`) | `0` | 3.38 | 3.50 | 6.15 | **0.39** | 3.36 | 3.43 | 6.86 | **0.36** |

![1M uniform random indirect f64 index sort comparing Blood 0.0.23 and 0.0.24](sorting-figures/01_random_1m_sorting.svg)

### 7.2 Paired Geometric-Mean Speedups (Blood `0.0.24`, `n = 1,000,000`, `10` paired rounds)

Every ratio below is `numerator / denominator` with 95% paired bootstrap CI (`10,000` resamples):

| Distribution | `S1 / S2` | `S1 / S3` (`sort_by_key`) | `S1 / S4` (`adaptive`) | `S2 / S3` | `S4 / S3` |
|---|---|---|---|---|---|
| `uniform_random` | 2.82× `[2.59, 3.11]` | **14.56× `[13.39, 15.79]`** | 2.68× `[2.35, 3.05]` | **5.16× `[4.50, 5.85]`** | **5.43× `[4.74, 6.08]`** |
| `descending` | 0.99× `[0.89, 1.07]` | **0.51× `[0.47, 0.56]`** | **9.22× `[8.73, 9.82]`** | 0.52× `[0.46, 0.57]` | **0.06× `[0.05, 0.06]`** |
| `ascending` | 1.11× `[0.96, 1.27]` | **0.59× `[0.52, 0.67]`** | 1.03× `[0.88, 1.21]` | 0.53× `[0.46, 0.62]` | **0.57× `[0.49, 0.68]`** |
| `near_descending_1pct` | **0.69× `[0.64, 0.74]`** | **3.99× `[3.60, 4.34]`** | 0.98× `[0.92, 1.04]` | **5.79× `[5.48, 6.14]`** | **4.07× `[3.60, 4.52]`** |
| `near_descending_5pct` | 1.36× `[1.22, 1.53]` | **6.39× `[5.71, 7.06]`** | 1.29× `[1.23, 1.37]` | **4.69× `[4.15, 5.30]`** | **4.95× `[4.41, 5.53]`** |
| `near_descending_10pct` | 1.65× `[1.52, 1.81]` | **7.96× `[7.24, 8.67]`** | 1.60× `[1.50, 1.70]` | **4.82× `[4.40, 5.27]`** | **4.98× `[4.60, 5.36]`** |
| `ties_heavy` | 4.93× `[3.90, 6.38]` | **10.52× `[9.35, 11.91]`** | 4.21× `[3.61, 4.96]` | **2.13× `[1.62, 2.73]`** | **2.50× `[2.06, 2.93]`** |
| `all_equal` | 0.93× `[0.86, 1.02]` | **0.49× `[0.43, 0.56]`** | **9.29× `[8.54, 10.14]`** | 0.52× `[0.46, 0.58]` | **0.05× `[0.05, 0.06]`** |

![Speedup and regression heatmap vs S1 sort_by across all 8 distributions on Blood 0.0.24](sorting-figures/02_distribution_speedup_heatmap.svg)

Two clear behavioral patterns emerge:

- **Non-monotone inputs (`uniform_random`, `ties_heavy`, `near_descending_*`):** `S3` (`sort_by_key`) dominates every alternative by **`2.13×–5.79×`** over `S2`/`S4` and **`3.99×–14.56×`** over `S1`.
- **Monotone / constant inputs (`descending`, `ascending`, `all_equal`):** `S3` is consistently **slower** than `S1` (`0.49×–0.59×`, ~`6.26–6.86 ms` vs. `3.36–4.05 ms`), because extracting keys and running radix/buffer logic carries fixed overhead compared with already-ordered run detection. On `V = 0` inputs, `S4`'s skip-sort fast path finishes in **0.36 ms** (`S4 / S3 = 0.055×` on `descending` and `0.052×` on `all_equal`).

![Near-descending sensitivity at n=100,000 and n=1,000,000 on Blood 0.0.24](sorting-figures/03_near_descending_sensitivity.svg)

Notice also the `near_descending_1pct` (`~1.96%` adjacent violations) regime: `S2` (`sort_unstable_by`) regresses below `S1` (`S1 / S2 = 0.69×`, `117.45 ms` vs. `82.86 ms`), confirming why blind replacement with `sort_unstable_by` hurts nearly sorted data. Meanwhile `S3` runs in `20.55 ms` regardless of the swap rate (`20.55 → 23.36 → 24.21 ms` across `1%`, `5%`, `10%` swaps).

---

## 8. TOPSIS Ranking Results

To verify whether the synthetic pattern transfers to realistic score distributions, `T2` timed BloodModel's **ranking phase only** (sort + `1e-12` non-chaining competition rank assignment) on seven `BMSCR001` score arrays produced by TOPSIS pipelines (Blood `0.0.24`, `10` paired rounds):

| Dataset | `n` | Exact `V` (adj. %) | `S4` Br. | `S1` (ms) | `S2` (ms) | `S3` (ms) | `S4` (ms) | `S1 / S3` [95% CI] | `S4 / S3` [95% CI] |
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
| `real_100k_near_desc` | `100,000` | `1,960` (`1.960020%`) | `1` | 5.35 | 10.94 | **2.35** | 5.42 | 2.39× `[2.02, 2.83]` | 2.46× `[2.12, 2.94]` |
| `real_100k_random` | `100,000` | `50,081` (`50.081501%`) | `2` | 11.76 | 8.56 | **2.88** | 8.25 | 4.23× `[3.77, 4.79]` | 2.75× `[2.46, 3.08]` |
| `real_1m_desc_blocks` | `1,000,000` | **`32` (`0.003200%`)** | **`1`** | 44.72 | 124.60 | **20.09** | 43.16 | 2.27× `[2.05, 2.54]` | 2.16× `[1.99, 2.35]` |
| `real_1m_near_desc` | `1,000,000` | `19,622` (`1.962202%`) | `1` | 97.74 | 141.89 | **27.85** | 97.30 | 3.42× `[3.22, 3.66]` | 3.41× `[3.20, 3.65]` |
| `real_1m_grouped_ties` | `1,000,000` | `495,383` (`49.538350%`) | `2` | 634.66 | 130.08 | **33.35** | 131.79 | **18.21× `[16.91, 19.80]`** | **3.49× `[2.98, 4.03]`** |
| `real_1m_m8c6a_xxl` | `1,000,000` | `499,947` (`49.994750%`) | `2` | 554.70 | 194.39 | **43.72** | 211.50 | **12.04× `[10.98, 13.19]`** | **4.53× `[4.03, 5.05]`** |
| `real_1m_random` | `1,000,000` | `500,238` (`50.023850%`) | `2` | 546.46 | 218.90 | **45.37** | 224.55 | **11.76× `[11.15, 12.48]`** | **4.86× `[4.29, 5.46]`** |

![Real TOPSIS ranking-phase median times across all seven score arrays on Blood 0.0.24](sorting-figures/04_topsis_ranking_phase.svg)

Key observations:

- **`real_1m_desc_blocks` is not fully descending:** It contains exactly **`32` adjacent violations out of `999,999` pairs (`0.003200%`, `3.20e-5`)**, so `S4` dispatched to branch `1` (`sort_by`), **not** branch `0` (skip-sort). Rounded to two decimals, `0.003200%` would be misleadingly displayed as `0.00%`; exact counts and six-decimal formatting prevent this confusion.
- **Fixed rank-write floor:** On `real_1m_random` (`0.0.24`), the linear competition-rank write pass took a median of **`11.79–13.03 ms`** across strategies (`S3`: `33.03 ms` sort + `13.03 ms` rank fill → `45.37 ms` total-phase median). By Amdahl's law, that fixed pass explains why `S1 / S3` compresses from `14.56×` (sort only) to `11.76×` (ranking phase), and why **end-to-end TOPSIS speedup** (which also computes normalization, weights, and distances) will be smaller still.

---

## 9. Peak Memory Measurements

Each strategy ran in `5` fresh isolated OS processes at `n = 1,000,000` with **identical symmetric `O(1)` post-sort bounds + XOR verification** (no post-sort `seen: Vec<bool>` allocation):

| Compiler | Distribution | Strategy | Peak RSS Median (MiB) | RSS Min–Max (MiB) | Descriptive ΔRSS vs. baseline | ΔRSS (B/elem) | Peak Commit Median (MiB) |
|---|---|---|---:|---:|---:|---:|---:|
| `0.0.24` | `uniform_random` | `baseline` | **19.23** | `19.23–19.23` | `+0.00 MiB` | `+0.00` | 17.54 |
| `0.0.24` | `uniform_random` | `S1` (`sort_by`) | **26.89** | `26.88–26.89` | `+7.66 MiB` | `+8.03` | 25.15 |
| `0.0.24` | `uniform_random` | `S2` (`sort_unstable_by`) | **19.23** | `19.23–19.25` | **`+0.00 MiB`** | **`+0.00`** | 17.52 |
| `0.0.24` | `uniform_random` | `S3` (`sort_by_key`) | **49.80** | `49.80–49.82` | **`+30.57 MiB`** | **`+32.06`** | 48.12 |
| `0.0.24` | `uniform_random` | `S4` (br. `2`) | **19.24** | `19.24–19.25` | **`+0.01 MiB`** | **`+0.01`** | 17.51 |
| `0.0.24` | `near_descending_1pct` | `S4` (br. `1`) | 26.90 | `26.89–26.91` | `+7.66 MiB` | `+8.04` | 25.18 |
| `0.0.24` | `ties_heavy` | `S4` (br. `2`) | 19.24 | `19.24–19.25` | `+0.01 MiB` | `+0.01` | 17.52 |
| `0.0.23` | `uniform_random` | `baseline` / `S1` / `S2` / `S3` / `S4` | 19.23 / 26.89 / 19.24 / 49.80 / 19.25 | — | `0.00 / +7.66 / +0.01 / +30.57 / +0.02` | `0.00 / +8.03 / +0.01 / +32.06 / +0.02` | 17.54 / 25.18 / 17.52 / 48.13 / 17.55 |

All 30 rows (`2` compilers × `3` distributions × `5` strategies) are published in [`sorting-data/memory_summary.csv`](sorting-data/memory_summary.csv).

![Isolated-process Peak Working Set comparison on Blood 0.0.23 and 0.0.24](sorting-figures/05_peak_memory_working_set.svg)

These cross-process Working Set deltas reflect a very clean empirical separation:
- `S2` (`sort_unstable_by`) and `S4` (branch `2`) sit within **`+0.00–0.02 MiB`** of `baseline`, consistent with in-place sorting.
- `S1` (`sort_by`) and `S4` (branch `1`) add **`+7.65–7.66 MiB`** (`~8.03 B/elem`), matching two `u32` index planes for `n = 1,000,000`.
- `S3` (`sort_by_key`) adds **`+30.57–30.58 MiB`** (`~32.06 B/elem`).

> **Probe note:** Cross-process `PeakWorkingSetSize` deltas include OS loader overhead, allocator arenas, and page rounding. They are descriptive process metrics, **not** exact algorithmic auxiliary space proofs.

![Runtime vs descriptive Peak RSS delta trade-off on Blood 0.0.24 at n=1,000,000](sorting-figures/06_runtime_vs_memory_tradeoff.svg)

---

## 10. Version Comparison (`0.0.23` vs. `0.0.24`)

Paired version ratios `T(0.0.23) / T(0.0.24)` at `n = 1,000,000` (`> 1.0×` means `0.0.24` is faster; `10` matched rounds):

| Distribution | `S1` (`sort_by`) | `S2` (`sort_unstable_by`) | `S3` (`sort_by_key`) | `S4` (`adaptive`) |
|---|---|---|---|---|
| `uniform_random` | 0.963× `[0.907, 1.030]` | 1.078× `[0.941, 1.255]` | 0.977× `[0.936, 1.024]` | 1.017× `[0.867, 1.184]` |
| `descending` | 0.999× `[0.907, 1.108]` | 0.996× `[0.941, 1.058]` | 0.946× `[0.887, 1.011]` | 0.981× `[0.894, 1.067]` |
| `ascending` | 0.955× `[0.804, 1.132]` | 0.993× `[0.831, 1.208]` | 1.078× `[1.013, 1.159]` | 0.950× `[0.832, 1.097]` |
| `near_descending_1pct` | 1.017× `[0.942, 1.087]` | 1.038× `[0.967, 1.116]` | 0.989× `[0.898, 1.091]` | 0.978× `[0.915, 1.060]` |
| `near_descending_5pct` | 0.948× `[0.863, 1.047]` | 0.925× `[0.838, 1.029]` | 0.985× `[0.930, 1.042]` | 1.002× `[0.927, 1.090]` |
| `near_descending_10pct` | 1.044× `[0.981, 1.114]` | 0.980× `[0.939, 1.021]` | 1.044× `[0.974, 1.121]` | 0.981× `[0.878, 1.093]` |
| `ties_heavy` | 0.930× `[0.839, 1.024]` | 1.088× `[0.871, 1.347]` | 1.054× `[0.997, 1.120]` | 0.831× `[0.678, 0.990]` |
| `all_equal` | 1.015× `[0.951, 1.083]` | 0.954× `[0.886, 1.025]` | 0.944× `[0.904, 0.986]` | 1.084× `[0.980, 1.207]` |

![Paired version comparison T(0.0.23)/T(0.0.24) with 95% bootstrap CIs at n=1,000,000](sorting-figures/07_version_comparison_23_to_24.svg)

Across 32 `(distribution, strategy)` cells at `1M`, **29** 95% CIs span `1.0×`. The three marginal exceptions (`ascending S3` `1.078×`, `all_equal S3` `0.944×`, `ties_heavy S4` `0.831×`) correspond to small absolute differences without a consistent directional trend across compilers.

---

## 11. Implementation Observations

Inspecting the upstream Blood standard library source explains the observed version stability without making unproven causal claims:

- **`std/slice.blood`** (`sort_by`, `sort_unstable_by`): byte-for-byte identical between `v0.0.23`, `v0.0.24`, and `v0.0.25` (Git blob SHA `67fa760f19`). Above `n = 256`, `sort_by` runs `sort_indexed_core`, merging indices with indirect closure comparisons.
- **`std/sort.blood`** (`sort_by_key`): updated in `v0.0.24` by PR [#4247](https://github.com/anomalyco/blood/pull/4247) (correctness fix avoiding raw `i64` loads for 8/16-byte elements) and PR [#6359](https://github.com/anomalyco/blood/pull/6359) (overlapping 8-way in-place cycle moves for large items or buffers exceeding `64 MiB`). Because `1M × u64` occupies `8 MiB` with `8`-byte elements, it remains on the sequential gather-buffer path; PR [#6359](https://github.com/anomalyco/blood/pull/6359) was **not** isolated via commit bisect and is **not** claimed as the cause of `S3`'s advantage over `S1`.
- **Unchanged in `v0.0.25` (source check only):** At the time of publication, `std/slice.blood` (`67fa760f19`) and `std/sort.blood` (`88174944d7`) remain identical in `v0.0.25`; `v0.0.25` itself was **not** benchmarked in this study.
- **Hypothesis (unverified by ablation):** `S3` likely benefits from extracting each `f64` key exactly once, converting it into sortable key bits, and sorting without per-comparison closure dispatch ([#2542](https://github.com/anomalyco/blood/issues/2542)) or repeated random-access indirect lookups ([#2543](https://github.com/anomalyco/blood/issues/2543)). The observed **`+32.06 B/elem`** working-set delta is consistent with auxiliary key/index/scratch buffers at `n = 1,000,000`.

---

## 12. Practical Implications

- **For Blood library authors sorting large arrays of finite `f64` keys indirectly:** `Vec.sort_by_key` is a strong, stable alternative to `sort_by` and `sort_unstable_by` when `~32 B/elem` of extra peak working set is acceptable and `NaN` values are excluded or handled explicitly.
- **For memory-constrained or monotone-heavy workloads:** `sort_unstable_by` (plus an `O(1)`-space sortedness check) avoids the `+30.57 MiB` `sort_by_key` buffer at `1M` elements and finishes already-ordered inputs in `< 0.4 ms`.
- **For BloodModel:** Replacing `S4` with a **`V = 0` skip-sort + `sort_by_key`** dispatcher is a promising candidate worth evaluating in a dedicated end-to-end study — complete with `NaN`/`-0.0` verification, end-to-end TOPSIS timing, and explicit memory documentation — before modifying any production code.

---

## 13. Limitations

To keep all claims strictly bounded by empirical evidence:

1. **Overwritten initial `T2` manifest snapshot:** During the original study execution, a subsequent memory phase overwrote `t2_inputs` in the initial `manifest.json`. All seven `T2` input files (`BMSCR001`) were subsequently recovered and cross-verified via retained execution logs, existing files, and post-hoc Python reference ranking digests.
2. **Post-hoc vs. runtime hashes:** Post-hoc SHA-256 digests computed after the initial run are never presented as original runtime manifest hashes.
3. **Partial independent Python check for `T1`:** Independent Python exact-order verification covered **16 representative Round-0 synthetic inputs** (`8` distributions × `2` sizes), not independent element-wise Python checking of every single one of the `1,280` timed OS processes.
4. **Digest-level historical `T2` outputs:** Historical `T2` runs stored 64-bit FNV ranking digests rather than full element-wise rank arrays.
5. **Single-machine Windows scope:** Results come from one Windows 11 `x86_64` workstation (`AMD Ryzen 9 8945HX`) and cannot be generalized automatically to Linux, macOS, ARM64, other CPUs, or future Blood compiler releases.
6. **Descriptive memory metric:** Cross-process `PeakWorkingSetSize` deltas include OS loader, runtime, allocator arenas, and page-granularity rounding; they are not exact algorithmic auxiliary space bounds.
7. **Phase scope & untested hybrid:** `T2` measures the ranking phase only (not end-to-end TOPSIS). The combined `V = 0` skip + `sort_by_key` strategy has not yet been benchmarked.

---

## 14. Reproduction

### Quick Standalone Reproduction (Zero External Dependencies)

A minimal native Blood program comparing `sort_by`, `sort_unstable_by`, and `sort_by_key` on identical `u64` index vectors over deterministic `f64` scores is provided under [`benchmarks/cross-language/profiling/sorting/minimal/`](../../benchmarks/cross-language/profiling/sorting/minimal/README.md):

```sh
cd benchmarks/cross-language/profiling/sorting/minimal
blood check
blood build sorting_min_repro.main --release --opt 3 -o sorting_min_repro
./sorting_min_repro --n 1000000 --warmup 1 --seed 2026122606 --strategy all
```

*(Note: Blood `0.0.24` requires `--db <external-dir>` outside the git checkout. A single smoke run verifies behavior and relative ordering — it does not replace multi-round isolated-process statistical measurements.)*

### Validate Summary Data & Regenerate All 7 Figures

```sh
python3 benchmarks/cross-language/reporting/validate_sorting_data.py
python3 benchmarks/cross-language/reporting/generate_sorting_figures.py --out-dir /tmp/bloodmodel-sorting-figs
```

### Re-run Full Multi-Round Study From Scratch

Raw per-round JSONL logs are not published in this repository; therefore, original bootstrap confidence intervals **cannot** be re-derived from summary CSVs alone. To collect fresh multi-round data on your own hardware, follow [`benchmarks/cross-language/profiling/sorting/README.md`](../../benchmarks/cross-language/profiling/sorting/README.md).

---

## 15. References

1. Blood Language Repository: [anomalyco/blood](https://github.com/anomalyco/blood) (`v0.0.23`, `v0.0.24`, `v0.0.25`)
2. Blood Issue `#2543`: [`[std] sort_by on small records is 3-4x slower than a plain merge sort from a million items, because it merges indices`](https://github.com/anomalyco/blood/issues/2543)
3. Blood Issue `#2542`: [`[compiler] Closures passed to a function that is not @inline are called through a pointer, so sort_unstable_by takes 2x as long as sort_unstable`](https://github.com/anomalyco/blood/issues/2542)
4. Blood Issue `#6202` / PR `#6359`: [`perf(std): overlap in-place cycle moves in sort_by_key`](https://github.com/anomalyco/blood/pull/6359)
5. Blood PR `#4247`: [`fix(std): copy 8- and 16-byte sort_by_key elements without raw i64 loads`](https://github.com/anomalyco/blood/pull/4247)
6. BloodModel Adaptive Ranking Study: [`docs/research/adaptive-ranking.md`](adaptive-ranking.md) · [`adaptive-ranking.zh-CN.md`](adaptive-ranking.zh-CN.md)
7. Study Harness & Audit Tools: [`benchmarks/cross-language/profiling/sorting/`](../../benchmarks/cross-language/profiling/sorting/README.md) (harness commit `2717fc7`, integrity/memory-check repair commit `d2a0ad2`)
