# Cross-Language Scientific Benchmark Methodology (M8C Design)

> **Status:** Authoritative protocols and infrastructure now live in [`benchmarks/cross-language/`](../../benchmarks/cross-language/README.md) (built in M8C.1). No M8C cross-language implementations (M8C.2), performance measurements (M8C.3), or statistical conclusions (M8C.4) have been executed yet.

## M8C Sub-Stages & Links

- **M8C.1 — Benchmark Infrastructure & Dataset Specification (implemented, pending review):**
  - [Overview](../../benchmarks/cross-language/README.md)
  - [Methodology](../../benchmarks/cross-language/protocol/methodology.md)
  - [BMDS0001 Dataset Specification](../../benchmarks/cross-language/protocol/dataset-spec.md)
  - [Numerical Equivalence Contract](../../benchmarks/cross-language/protocol/numerical-contract.md)
  - [Timing & Measurement Contract](../../benchmarks/cross-language/protocol/timing-contract.md)
  - [Result Record JSON Schema](../../benchmarks/cross-language/protocol/results-schema.json)
- **M8C.2:** Cross-Language Implementations & Numerical Parity *(not authorized)*
- **M8C.3:** Performance & Memory Measurements *(not authorized)*
- **M8C.4:** Statistical Analysis & Research Findings *(not authorized)*

The original M8A design outline is retained below for historical continuity.

---

## 1. Research Question

**Candidate question:** *Can Blood compete with NumPy and Rust in dense, numerically stabilized scientific decision-matrix workloads?*

This is an open empirical question, **not** a thesis to prove. Results will be reported neutrally regardless of whether Blood is faster, slower, or comparable in each regime (small matrices, tall matrices, wide matrices, memory footprint, startup overhead, and numerical accuracy).

## 2. Implementations Under Evaluation

| Implementation | Role | Fairness Rules |
|---|---|---|
| **BloodModel (native)** | Subject under test (`packages/mcdm`) | Built with `-O3` (`blood bench` / standalone native binary); zero-unsafe pure Blood; keeps overflow checks enabled (Blood default). |
| **Pure Python** | Interpreted baseline | Idiomatic CPython `3.11+` loops using `math`; identical formulas and validation steps. Clearly labeled as interpreted baseline, **not** used to claim Blood beats "Python" as a scientific ecosystem. |
| **Python + NumPy** | Vectorized scientific baseline | Properly vectorized NumPy (`float64`, contiguous C-order arrays), avoiding Python row/column loops. Note BLAS/OpenMP thread counts and temporary array allocation behavior. |
| **Rust (optimized)** | Compiled systems baseline | `cargo build --release` (with explicit note on overflow checks vs. wrapping/unchecked builds); idiomatic slice/iterator code using identical Neumaier compensation and divergence formula. |
| **C++ (optional)** | Reference systems baseline | Evaluated in M8C if compiler parity (Clang `-O3`) adds clarity without duplicating Rust unnecessarily. |

Whenever implementations differ in input validation, bounds checking, overflow checks, sorting stability, tie handling, or compensation arithmetic, **those differences must be disclosed and measured separately** (e.g., core kernel vs. validated end-to-end).

## 3. Workloads

1. **Min-Max normalization** (`normalize`)
2. **Shannon entropy weighting** (`entropy_weights`, including the dual-path `d <= 0.5` vs `d > 0.5` branch)
3. **TOPSIS evaluation** (`topsis`, weighted Euclidean distances + competition ranking)
4. **Entropy-TOPSIS end-to-end** (`entropy_topsis`, sharing one bounds-check pass)
5. **Large-scale decision matrices** (memory-bandwidth and cache-behavior regime)

## 4. Candidate Matrix Shapes

| Shape `(rows × cols)` | `f64` Elements | Raw Matrix Size | Purpose |
|---|---:|---:|---|
| `10 × 5` | 50 | 400 B | Function/dispatch/allocation overhead |
| `100 × 10` | 1,000 | 8 KiB | Fits cleanly in L1 cache |
| `1,000 × 20` | 20,000 | 160 KiB | Fits in L2 cache |
| `10,000 × 50` | 500,000 | 4 MiB | L3 / mid-scale workload |
| `100,000 × 100` | 10,000,000 | 80 MiB | DRAM-bandwidth regime |
| `1,000,000 × 10` | 10,000,000 | 80 MiB | Tall-matrix & sorting-heavy regime |

Final included sizes will be confirmed in M8C against available host RAM and runtime budget (allowing multiple normalized/temporary buffers without swapping).

## 5. Equivalence & Correctness Gate

Before recording timings for any implementation and shape:

1. Generate identical input matrices from a documented deterministic PRNG seed (e.g., MINSTD Lehmer `u64` / exported binary or CSV fixture verified by SHA-256).
2. Enforce exact IEEE-754 `f64` / `float64` element representations and identical mathematical definitions (min-max normalization, `0 * ln(0) = 0`, observed-extrema TOPSIS, exact descending sort before non-chaining `1e-12` competition ranks).
3. Verify every implementation against BloodModel (and for shapes up to feasible precision limits, against high-precision Python `Decimal`) using the existing tolerance contract:
   $$
   |a - b| \le 10^{-12} + 10^{-10} \cdot |b|,
   $$
   with exact integer rank equality.
4. Test extreme inputs (near-uniform columns, near-zero entropy, tiny/huge scales, constant columns, near-tied scores) separately from steady-state throughput.

## 6. Timing & Environment Controls

- **Same hardware and OS** for every compared run; record exact CPU model, core/thread count, RAM, OS/kernel version, and power/governor settings.
- **Exact toolchain versions and flags** recorded verbatim: Blood version/commit + `BLOOD_CPU` + `-O3`, Python & NumPy versions + BLAS backend, `rustc` version + `-C opt-level=3` + overflow-check mode, Clang/C++ flags if included.
- **Single-threaded first**, with explicit multi-threaded runs reported in a separate section (never mixing single-thread Blood against multi-thread BLAS/OpenMP without labeling).
- **Separated measurements:**
  - Data generation / file I/O (excluded from kernel timing)
  - Pure compute kernel (pre-allocated / validated input)
  - End-to-end call (validation + normalization + entropy + TOPSIS + ranking)
  - Process cold-start and compile times (reported separately)
- **Dead-code elimination prevention:** Every implementation must consume or digest the full computed output (e.g., FNV-1a checksum matching across runs, or language-native `black_box`).

## 7. Statistical Protocol

- **Warmup:** Fixed warmup duration or iteration count excluded from timing (e.g., ≥ 100 ms or ≥ 5 warmup runs for large shapes).
- **Samples:** Sufficient independent samples per shape (e.g., 30 samples for small/mid shapes, ≥ 10 for 80 MiB shapes).
- **Reported metrics:**
  - Median wall time per iteration (primary summary)
  - Dispersion: IQR (p25–p75), p95, min/max
  - Bootstrap 95% confidence interval for the median (or speedup ratios)
  - Peak RSS (process memory footprint) and per-iteration heap allocations where observable
  - Cold-start runtime and build/compile duration
- **Artifacts:** Publish raw JSON/CSV sample logs, exact hardware metadata, reproducible build/run scripts, and SHA-256 input checksums so third parties can audit or rerun on their own hardware.

## 8. Threats to Validity to Disclose

- Blood `0.0.23` enables integer overflow checks by default in release builds; Rust default `--release` disables them unless `-C overflow-checks=yes` is passed. Both modes should be disclosed (and tested if informative).
- NumPy allocates intermediate arrays for element-wise expressions, which can dominate memory bandwidth on large matrices; note whether an in-place or chunked variant is used.
- CPU frequency scaling, thermal throttling, and background OS activity affect small-matrix timings; interleaved runs reduce drift.
- Sorting `1,000,000` rows may dominate `entropy_topsis` at `1,000,000 × 10`; profile/report breakdown if applicable.
