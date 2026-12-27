# Sorting a Million Scores in Blood: From 431 ms to 29 ms

When scaling a multi-criteria decision analysis (MCDM) matrix to one million alternatives in native [Blood](https://github.com/anomalyco/blood), I expected normalization, Shannon entropy logs, or Euclidean distance loops to dominate runtime. Instead, profiling pointed squarely at the final step: indirectly sorting `1,000,000` `u64` row indices by their `f64` TOPSIS scores.

In a controlled single-threaded Windows 11 study (`AMD Ryzen 9 8945HX`, Blood `0.0.24`, Clang `20.1.8`, `--release --opt 3`), switching that synthetic `1,000,000`-element random indirect sort from `std.Vec.sort_by` to `std.Vec.sort_by_key` reduced median latency from **431.35 ms** to **29.00 ms** — a **14.56×** paired geometric-mean speedup (95% paired bootstrap CI `[13.39, 15.79]`).

That gain is real and reproducible, and it comes with clear boundaries: on the three measured distributions it adds **+30.57 MiB** of descriptive peak Working Set (`+32.06 B/elem`), on monotone or constant inputs `sort_by_key` is slower than both `sort_by` and a zero-violation skip-sort path, and **BloodModel `v0.2.0` has not changed its production ranking algorithm**. Here is the technical breakdown of the workload, the standard-library mechanics behind the gap, and the trade-offs.

---

## 1. The TOPSIS Ranking Problem

TOPSIS (*Technique for Order of Preference by Similarity to Ideal Solution*) evaluates $n$ alternatives across $m$ criteria in a decision matrix $X \in \mathbb{R}^{n \times m}$:

1. Normalize and orient benefit and cost columns into $Z \in [0, 1]^{n \times m}$.
2. Apply either user-supplied weights or objective Shannon entropy weights $w \in \mathbb{R}^m$.
3. Compute each alternative's weighted Euclidean distances $d_i^+$ and $d_i^-$ to the positive and negative ideal solutions ($i \in \{0, \dots, n - 1\}$).
4. Compute closeness scores $C_i = d_i^- / (d_i^+ + d_i^-) \in [0, 1]$ and assign competition ranks.

Callers associate row $i$ with a concrete alternative, so the library cannot sort `scores` in place and lose row identity. Instead, ranking allocates an index vector `order = [0, 1, ..., n - 1]` (`Vec<u64>`) and sorts `order` by descending `scores[i]`.

One numerical trap matters before performance work begins: **never put a floating-point tie tolerance (`1e-12`) inside a sort comparator.** Approximate equality is not transitive ($a \approx b$ and $b \approx c$ does not imply $a \approx c$), which breaks the strict weak ordering assumed by sorting algorithms. BloodModel therefore separates exact IEEE-754 descending sort from non-chaining competition ranking (`1, 1, 3`):

```blood
// packages/mcdm/topsis.blood (BloodModel v0.2.0)
let ranks = Vec.filled<u64>(n, 0)
let leader = 0u64
for k in 0..order.len() {
    if scores[order[leader]] - scores[order[k]] > 1e-12 { leader = k }
    ranks[order[k]] = leader + 1
}
```

Comparing each sorted item against the current group `leader` rather than its immediate neighbor prevents closely spaced scores from chaining distinct alternatives into a single rank.

## 2. Numerical Guardrails Before Optimization

Any ranking optimization has to preserve exact behavior across edge cases. BloodModel validates its algorithms against an independent 80-digit Python `Decimal` reference (`validation/compare.py`) covering **301 validation cases** and **147,964 numerical checks** — including fixed-seed random matrices, extreme magnitudes handled with Neumaier compensated summation and exact power-of-two scaling, error contracts, and mathematical invariances — with **0 failures** and **276/276 exact rank matches**. Alongside that suite, **66 automated Blood tests** run on both VM and native engines in Linux and Windows CI.

Empirical validation does not constitute a formal proof across every IEEE-754 input, but it gives a strict regression guardrail for sorting experiments.

## 3. Why `v0.2.0` Uses an Adaptive Dispatcher

In an earlier single-threaded Windows 11 profiling study on tall $n \times m = 1{,}000{,}000 \times 10$ TOPSIS matrices, indirect `order.sort_by` accounted for the majority of the ranking bottleneck.

Replacing `sort_by` unconditionally with `order.sort_unstable_by` sped up random inputs, but caused reproducible regressions on nearly descending score arrays (~1%–2% adjacent violations). To avoid that regression without adding auxiliary memory, BloodModel `v0.2.0` introduced an `O(1)`-space adjacent-violation scanner (`classify_sort_mode`), counting adjacent inversions $V = |\{i \in [1, n - 1] : \text{scores}[i - 1] < \text{scores}[i]\}|$:

- $V = 0$: skip sorting altogether;
- $0 < V \le \lfloor (n - 1) / 20 \rfloor$ (`5%` empirical threshold): use `std.Vec.sort_by`;
- $V > \lfloor (n - 1) / 20 \rfloor$ (early exit): use `std.Vec.sort_unstable_by`.

On random `1M × 10` TOPSIS matrices, that change delivered a `2.67×` end-to-end speedup over BloodModel's own prior `sort_by` implementation (`295.50 → 113.23 ms`). The next natural question was how Blood's key-extraction sort API, `std.Vec.sort_by_key`, performs on the same indirect `u64` index workload.

## 4. How the Three Standard-Library Sorts Work in Blood `0.0.24`

Inspecting the official Blood `v0.0.24` standard library explains why these three APIs behave so differently on `n = 1,000,000` `u64` indices over `f64` scores:

- **`std.Vec.sort_by` (`std/slice.blood`, identical in `v0.0.23` and `v0.0.24`):** Above `SORT_STACK_MAX = 256`, `sort_by` dispatches to `sort_indexed_by_with` (`sort_indexed_core`). It checks for already-sorted or strictly-descending slices first (allocating nothing in those cases), and otherwise allocates a pair of `n`-element `u32` index planes (`2n` `u32`s, ~`8 B/elem`) and merges indices while invoking the comparator closure indirectly (`UseClosure`). Upstream issues [#2543](https://github.com/anomalyco/blood/issues/2543) and [#2542](https://github.com/anomalyco/blood/issues/2542) document this index-merge and non-inlined closure overhead.
- **`std.Vec.sort_unstable_by` (`std/slice.blood`, identical in `v0.0.23` and `v0.0.24`):** Runs an $O(n)$ `run_of` check for ascending or descending inputs, then sorts in place with pattern-defeating quicksort (`sort_unstable_core_by`), allocating no heap buffers while still paying per-comparison closure and indirect-lookup costs.
- **`std.Vec.sort_by_key` (`std/sort.blood`, updated in `v0.0.24` by PRs [#4247](https://github.com/anomalyco/blood/pull/4247) and [#6359](https://github.com/anomalyco/blood/pull/6359)):** For $n > 32$ and built-in primitive scalar keys (`sort_radix_key_kind<f64>() != 0`), `sort_by_key` enters `sort_big_raw`. For `T = u64` (`vbytes = 8`) and `K = f64`, each `(radix_key: u64, val: u64)` pair occupies 16 bytes (`n << 4`). It allocates a primary buffer `ps_b` (`16n` bytes), calls `key(xs[i])` once per element (`O(n)` calls), converts each `f64` key into sortable radix bits (`sort_read_radix_key`), and returns early if the extracted keys are already sorted, constant, or reversed. Only for non-monotone inputs does it allocate a second `16n`-byte scratch buffer `sc_b` (`32n` bytes total, ~`30.52 MiB` at $n = 10^6$), run adaptive radix sort (`sort_dispatch_raw`), and linearly write the sorted `u64` scalars back via `sort_permute_done` (taking the direct scalar writeback path rather than PR `#6359`'s multi-lane cycle-move path for larger non-scalar structs).

Here is the exact dispatch used in BloodModel's standalone zero-dependency reproduction (`benchmarks/cross-language/profiling/sorting/minimal/main.blood`):

```blood
priv fn sort_with_strategy(mut order: Vec<u64>, scores: [f64], strat: u64) {
    if strat == 0u64 {
        order.sort_by { (a: u64, b: u64) -> Ordering =>
            if scores[a] > scores[b] { .Less }
            else if scores[a] < scores[b] { .Greater }
            else { .Equal }
        }
    } else if strat == 1u64 {
        order.sort_unstable_by { (a: u64, b: u64) -> Ordering =>
            if scores[a] > scores[b] { .Less }
            else if scores[a] < scores[b] { .Greater }
            else { .Equal }
        }
    } else {
        order.sort_by_key { (i: u64) -> f64 => -scores[i] }
    }
}
```

Negating keys (`-scores[i]`) to obtain descending order requires **finite** `f64` scores (`std.f64.is_finite`: neither `NaN` nor `±∞`). Checking `!NaN` alone is not sufficient because `+∞` and `-∞` are also non-finite values; TOPSIS enforces full finiteness upstream before ranking begins.

## 5. Synthetic Indirect Sorting Results (`T1`)

I benchmarked Blood `0.0.23` (`#5451f8f8`) and `0.0.24` (`#2f887fb2`) on a single Windows 11 `x86_64` host (`AMD Ryzen 9 8945HX`, Clang `20.1.8`, `--release --opt 3`, single-threaded isolated OS processes): **1,280** synthetic indirect-sorting timings across 8 deterministic distributions and two sizes ($n = 100{,}000$ and $n = 1{,}000{,}000$, 10 paired rounds per cell), plus **150** isolated peak-memory probes at $n = 1{,}000{,}000$.

On `1,000,000` synthetic uniform-random finite `f64` scores in Blood `0.0.24`:

| Strategy (Blood `0.0.24`, synthetic `uniform_random`, $n = 10^6$) | Median Sort Time | Paired Geomean vs. `sort_by_key` [95% CI] | Peak RSS Median (`Δ` vs. baseline) |
|---|---:|---|---:|
| `baseline` (no sort) | — | — | `19.23 MiB` (`+0.00 MiB`) |
| `sort_by` (`S1`) | `431.35 ms` | **`14.56×`** `[13.39, 15.79]` | `26.89 MiB` (`+7.66 MiB`) |
| `sort_unstable_by` (`S2`) | `166.80 ms` | **`5.16×`** `[4.50, 5.85]` | `19.23 MiB` (`+0.00 MiB`) |
| Current `v0.2.0` adaptive (`S4`) | `176.85 ms` | **`5.43×`** `[4.74, 6.08]` | `19.24 MiB` (`+0.01 MiB`) |
| **`sort_by_key` (`S3`)** | **`29.00 ms`** | `1.00×` (reference) | **`49.80 MiB` (`+30.57 MiB`)** |

![1M uniform random indirect f64 index sort comparing Blood 0.0.23 and 0.0.24]({{BASE}}/assets/research/sorting-figures/01_random_1m_sorting.svg)

A note on statistical estimators: dividing the two medians directly yields `431.35 / 29.00 = 14.87×`, while the primary headline ratio is **`14.56×`**. Those are distinct estimators. The study's primary speedup computes the per-round ratio $T_r(A) / T_r(B)$ across the 10 matched rounds and takes the **paired geometric mean** with 10,000-resample paired bootstrap confidence intervals, preserving round-level pairing.

Comparing Blood `0.0.23` against `0.0.24` across all 32 `(distribution, strategy)` cells at $n = 1{,}000{,}000$, paired `T(0.0.23) / T(0.0.24)` ratios clustered near `1.0×` (29 of 32 CIs crossed `1.0`). That matches the source inspection above: `std/slice.blood` was byte-identical, and `u64` scalar keys in `std/sort.blood` bypass the cycle-move path added in PR `#6359`.

## 6. Real TOPSIS Ranking-Phase Results (`T2`)

Synthetic uniform-random arrays are only half the picture. To test realistic score distributions produced by BloodModel itself, a separate experiment family (`T2`, **560** timings) evaluated **the TOPSIS ranking phase only** (sort + `1e-12` non-chaining competition-rank write) on seven `BMSCR001` score arrays generated by TOPSIS pipelines.

On `real_1m_random` ($n = 1{,}000{,}000$, Blood `0.0.24`), ranking-phase median latency dropped from **224.55 ms** under `v0.2.0`'s adaptive strategy (`S4`: `211.52 ms` sort + `11.79 ms` rank write) to **45.37 ms** under `sort_by_key` (`S3`: `33.03 ms` sort + `13.03 ms` rank write), a paired geometric-mean speedup of **4.86×** (`[4.29, 5.46]`; `S1 / S3 = 11.76×` `[11.15, 12.48]`).

Two distinctions are critical when reading `5.43×` alongside `4.86×`:

1. **They come from different workloads and different scopes.** `5.43×` comes from the synthetic `uniform_random` sort-only benchmark (`176.85 ms` vs `29.00 ms`), whereas `4.86×` comes from real TOPSIS-computed closeness scores (`real_1m_random`, where even the pure sort median shifts to `211.52 ms` vs `33.03 ms`) *and* adds the `~11.8–13.0 ms` linear rank-write pass. The difference between `5.43×` and `4.86×` is therefore not caused solely by rank-write overhead.
2. **`4.86×` covers the TOPSIS ranking phase only.** End-to-end TOPSIS also computes normalization, weighting, and Euclidean distances, so full-pipeline speedups will be smaller than ranking-phase speedups.

![Real TOPSIS ranking-phase median times across seven datasets on Blood 0.0.24]({{BASE}}/assets/research/sorting-figures/04_topsis_ranking_phase.svg)

Across the other real TOPSIS datasets, `real_1m_desc_blocks` also provided an instructive check: it contains exactly `32` adjacent violations out of `999,999` pairs (`0.003200%`), so `S4` dispatched to `sort_by` (branch `1`, `43.16 ms`) rather than skipping sort, while `S3` finished in `20.09 ms` (`2.16×`).

## 7. Peak Memory Measurements and Measured Scope

Peak memory was measured in isolated OS processes (`5` fresh processes per cell, $n = 1{,}000{,}000$, symmetric `O(1)` post-sort bounds + XOR check so verification allocates zero heap memory) across **three distributions**: `uniform_random`, `near_descending_1pct`, and `ties_heavy`.

On Blood `0.0.24` (`uniform_random`, $n = 1{,}000{,}000$), Windows `PeakWorkingSetSize` medians separated cleanly:

- `baseline` (no sort): **19.23 MiB**
- `sort_unstable_by` (`S2`): **19.23 MiB** (`+0.00 MiB`)
- Current `v0.2.0` adaptive (`S4`, random branch `2`): **19.24 MiB** (`+0.01 MiB`)
- `sort_by` (`S1`): **26.89 MiB** (`+7.66 MiB`, `+8.03 B/elem` — matching two `u32` index planes)
- `sort_by_key` (`S3`): **49.80 MiB** (**`+30.57 MiB`**, `+32.06 B/elem` — matching two `16n`-byte key/value buffers `ps_b` and `sc_b`)

On `near_descending_1pct`, where `S4` selects branch `1` (`sort_by`), `S4`'s median peak Working Set matches `S1` at `26.90 MiB` (`+7.66 MiB`).

![Runtime vs descriptive Peak RSS delta trade-off on Blood 0.0.24 at n=1,000,000]({{BASE}}/assets/research/sorting-figures/06_runtime_vs_memory_tradeoff.svg)

Cross-process Working Set deltas are descriptive OS metrics (including allocator arenas and page rounding), not formal auxiliary-space proofs. Equally important, **peak memory was not measured on `descending`, `ascending`, or `all_equal` inputs**, so the `+30.57 MiB` figure must not be extrapolated to ordered inputs.

## 8. Where `sort_by_key` Loses

On monotone and constant `1M` synthetic inputs in Blood `0.0.24`, `sort_by_key` consistently lost:

- **Fully descending ($V = 0$):** `6.26 ms` vs `3.44 ms` for `sort_by` (`S1 / S3 = 0.51×`) and `0.36 ms` for `v0.2.0`'s skip-sort path (`S4 / S3 = 0.06×`).
- **Fully ascending:** `6.70 ms` vs `4.05 ms` for `sort_by` (`0.59×`) and `3.57 ms` for `sort_unstable_by` (`0.53×`).
- **All-equal ($V = 0$):** `6.86 ms` vs `3.36 ms` for `sort_by` (`0.49×`) and `0.36 ms` for skip-sort (`0.05×`).

![Speedup and regression heatmap across all 8 distributions on Blood 0.0.24]({{BASE}}/assets/research/sorting-figures/02_distribution_speedup_heatmap.svg)

Source inspection of `std/sort.blood` (`v0.0.24`) explains why: even though `sort_big_raw` detects already-sorted, constant, and reversed keys and exits before allocating the second scratch buffer `sc_b`, it still allocates the first `16n`-byte extraction buffer `ps_b` and runs the full key-extraction pass first. By contrast, `v0.2.0`'s `V = 0` check scans `scores` in `O(1)` extra space and finishes in `0.36 ms`.

## 9. Scope Limits and Next Technical Steps

To keep the conclusions strictly bounded:

- These numbers do **not** represent a 14× speedup for Blood or BloodModel overall, do **not** make cross-language claims against Rust, and do **not** claim upstream Blood sorting issues are resolved.
- `4.86×` measures the **TOPSIS ranking phase only**, not full end-to-end TOPSIS.
- All timings come from **one Windows 11 `x86_64` machine** (`AMD Ryzen 9 8945HX`, single-threaded); Linux, macOS, and ARM64 remain unmeasured.
- BloodModel `v0.2.0` production code has **not** switched to `sort_by_key`, and a hybrid candidate (`V = 0` skip-sort plus `sort_by_key` for non-monotone finite inputs) has not yet been formally benchmarked.

The next technical steps are evaluating newer Blood toolchain compatibility, running an end-to-end TOPSIS study of that hybrid candidate with explicit finite/`-0.0` verification and memory documentation, and collecting bare-metal Linux replication data.

## 10. Reproducing the Benchmark

All summary CSV/JSON datasets, figure generators, full bilingual research reports, and the zero-dependency Blood minimal reproduction live in the public repository:

- **Minimal reproduction:** [`benchmarks/cross-language/profiling/sorting/minimal/README.md`](https://github.com/snkh0111/BloodModel/blob/main/benchmarks/cross-language/profiling/sorting/minimal/README.md)
- **Full research report:** [`docs/research/sorting-performance.md`](https://github.com/snkh0111/BloodModel/blob/main/docs/research/sorting-performance.md)
- **Public summary datasets:** [`docs/research/sorting-data/README.md`](https://github.com/snkh0111/BloodModel/blob/main/docs/research/sorting-data/README.md)
- **Repository:** [`github.com/snkh0111/BloodModel`](https://github.com/snkh0111/BloodModel)

```sh
cd benchmarks/cross-language/profiling/sorting/minimal
blood check
blood build sorting_min_repro.main --release --opt 3 -o sorting_min_repro
./sorting_min_repro --n 1000000 --warmup 1 --seed 2026122606 --strategy all
```

Replication measurements from Linux, macOS, ARM64, or newer Blood builds are welcome in the repository issue tracker.

---

*Disclosure: BloodModel is initiated and led by [snkh0111](https://github.com/snkh0111), who sets the project direction, research goals, and milestone decisions. AI-assisted development tools were used during implementation, experimental analysis, and drafting of this article. All source code, experimental methodology, and public summary datasets are openly published for independent verification.*
