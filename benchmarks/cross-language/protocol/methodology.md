# Cross-Language Benchmark Methodology (M8C)

## 1. Research Question

**How does Blood perform in dense scientific decision-making workloads compared with pure Python, NumPy, and Rust?**

Objectives:
1. Measure runtime efficiency across matrix scales (`XS` to `XXL`).
2. Characterize memory access patterns across matrix shapes (iso-element `10M`-entry paired tests and wide matrices).
3. Quantify numerical accuracy against the cost of stabilization branches.
4. Measure peak process memory footprint (Peak RSS).
5. Separate compilation, cold-start, I/O, validation, and kernel compute costs.
6. Analyze runtime, compiler, and algorithmic implementation effects without over-generalizing to entire languages.

## 2. Stage Breakdown

- **M8C.1 (conditionally passed):** Infrastructure, protocol documents, unified binary dataset format & generator, result schema v1.0.0, privacy-safe environment inspector, and 11 automated self-tests.
- **M8C.1R (current — pending review):** Audit fixes — strict non-degrading Draft 2020-12 JSON Schema validation (`results-schema.json` v2.0.0), coverage metadata, execution vs. validation status model, cross-field semantic checks, DCE/checksum clarifications, and frozen timeout/platform/language decisions.
- **M8C.2 (not yet authorized):** Implementations in **Blood, pure Python, vectorized NumPy, and Rust** (C++ deferred as optional future extension), plus independent numerical parity verification.
- **M8C.3 (not yet authorized):** Controlled performance and Peak RSS measurements (Windows local host primary; Linux `snkh` subsequent independent reproduction; GitHub Actions smoke tests only).
- **M8C.4 (not yet authorized):** Statistical analysis, bootstrap confidence intervals, threats-to-validity audit, and neutral research findings.

## 3. Experimental Matrix

### 3.1 Core Performance Matrix (Standard Steady-State)

| Dataset Class | Shapes | Distributions |
|---|---|---|
| Core scale sweep | `XS (10×5)`, `S (100×10)`, `M (1,000×20)`, `L (10,000×50)`, `XL (100,000×100)`, `XXL (1,000,000×10)` | `uniform` |
| Wide matrix sweep | `W1 (100×1,000)`, `W2 (1,000×1,000)`, `W3 (1,000×10,000)` | `uniform` |
| Iso-element (`10M` `f64`, `80 MiB`) | `XXL (1,000,000×10)`, `XL (100,000×100)`, `ISO3 (10,000×1,000)`, `W3 (1,000×10,000)` | `uniform` |

### 3.2 Extended Matrix (Distribution & Branch Coverage)

To avoid a wasteful Cartesian product of all shapes × all distributions, extended distributions run on representative sizes (`S 100×10`, `M 1,000×20`, `L 10,000×50`, and selectively `XL` for cache/branch effects):

- **Performance distributions:** `normal`, `log_normal`, `mixed_benefit_cost`, `correlated_criteria`
- **Numerical-stress distributions (reported separately):** `near_uniform`, `sparse_zero`, `repeated_rows`, `high_dynamic_range`, `partial_constant_cols`
- **Invalid/boundary inputs (never in throughput tables):** `NaN`, `±Inf`, all-constant matrix, zero weights, negative weights, shape mismatch, `rows < 2`, `cols == 0`.

## 4. Implementations & Fairness Rules

| Implementation | Role | Fairness Requirements |
|---|---|---|
| **BloodModel (native)** | Subject under test (`packages/mcdm` v0.1.0) | `-O3`, default Blood overflow checks preserved and disclosed. |
| **Pure Python** | Interpreted baseline | Idiomatic CPython loops using `math`; labeled strictly as interpreted baseline. |
| **Python + NumPy** | Vectorized scientific baseline | Contiguous C-order `float64` arrays; **no** artificial Python row/column loops. Disclose intermediate allocations and BLAS/OpenMP thread settings. |
| **Rust (optimized)** | Compiled systems baseline | `cargo build --release` (disclose overflow-check mode; optionally include `-C overflow-checks=yes` under Track B). |
| **C++ (deferred)** | Optional future extension | Excluded from M8C.2 by M8C.1R review decision; may be added later if compiler parity adds distinct insight. |

## 5. Threats to Validity

- **Overflow checks:** Blood `0.0.23` keeps integer overflow checks enabled in release builds by default; Rust `--release` disables them unless configured.
- **Temporary allocations:** Vectorized NumPy creates full-matrix temporaries; bandwidth-bound `80 MiB` shapes can be dominated by allocation/free overhead rather than FLOPs.
- **Single-threaded vs. multi-threaded:** Primary comparisons are strictly single-threaded (`threads = 1`). Any multi-threaded BLAS/OpenMP/rayon runs must be reported separately.
- **Host separation:** Absolute timings from different physical machines (e.g., Windows desktop vs. Linux workstation vs. GitHub Actions runners) must never be merged into one ranking table.
- **Sorting cost:** At `XXL (1,000,000×10)`, `competition_ranks` sorting `1,000,000` elements may dominate total runtime independently of matrix arithmetic.
- **Library vs. language:** Findings apply to these specific implementations, toolchains, and hardware configurations—not to languages in the abstract.
