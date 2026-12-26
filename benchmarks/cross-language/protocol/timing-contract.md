# Fair Timing & Measurement Contract

## 1. Separated Measurement Scopes

These eight phases must **never** be merged into a single unexplained number:

| Scope ID | What Is Included | Notes |
|---|---|---|
| `compile` | Toolchain compilation / build time | Cold build, reported separately |
| `startup` | Process launch (`exec` to `main`) | Empty or no-op benchmark harness |
| `runtime_init` | Interpreter / VM / library import initialization | e.g., `import numpy` |
| `dataset_load` | Reading `.bin` file from disk & SHA-256 verification | Excluded from compute kernel timing |
| `validation` | Input bounds/shape/finiteness checking alone | Reported separately when separable |
| `core_kernel` | Pure computation on already-loaded, in-memory data | Primary algorithmic compute metric |
| `end_to_end` | Validation + normalization + entropy + TOPSIS + ranking (no disk I/O) | Primary library API call metric |
| `serialization` | Formatting / writing results to JSON/CSV/stdout | Excluded from compute kernel timing |

## 2. Sampling, Warmup & Timer Rules

- **Clock:** Monotonic high-resolution clock only (`std::time::Instant` / `CLOCK_MONOTONIC` / `time.perf_counter_ns` / Blood monotonic bench timer). Never use wall-clock UTC time for durations.
- **Units:** Raw samples in `results-schema.json` are strictly **nanoseconds (`ns`, integer or float)** inside `raw_timing_ns`. Conversions to µs/ms/s happen only at presentation time.
- **Minimum timed window:** For small matrices (`XS`, `S`), batch iterations inside one sample until elapsed time `>= 10 ms` (or use the harness loop dividing by `batch_iters`, recorded explicitly).
- **Warmup:** Excluded from recorded samples — `>= 100 ms` or `>= 5` full executions (whichever is greater for large shapes; `>= 3` for `10M`-element shapes if runtime exceeds 1 s per iteration).
- **Sample counts (target minimums for M8C.3):**
  - `XS`, `S`, `M`, `W1`: `>= 30` independent samples
  - `L`, `W2`: `>= 20` independent samples
  - `XL`, `XXL`, `ISO3`, `W3` (`10M` elements): `>= 10` independent samples
- **Cold vs. hot start:** Clearly label `cold` (fresh process per measurement) vs. `warm` (repeated inside one resident process).

## 3. Execution Controls

- **Threads:** Primary matrix is strictly **single-threaded (`threads = 1`)**. Explicitly set `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, and Blood/Rust single-thread modes. Multi-threaded runs belong in a separate table.
- **CPU affinity:** Pin to one physical core when supported (`taskset -c` on Linux, `ProcessorAffinity` on Windows); disclose when unpinned (e.g., cloud CI).
- **GC handling:** For Python, record whether cyclic GC is active or disabled during `core_kernel`; do not silently disable GC for `end_to_end`.
- **Dead-code elimination (DCE) prevention:** Every run must consume the full output via a deterministic **FNV-1a 64-bit checksum** over the returned arrays (`weights`, `entropy`, `scores`, `ranks`, etc.) computed **once after** the timed loop or stored into a language `black_box` sink—never accumulated across auto-tuned iteration counts.
- **Process isolation & interleaving:** Run implementations in isolated processes and **interleave/randomize** execution order across rounds to reduce thermal drift and background OS bias.
- **Memory (Peak RSS):** Measure process Peak RSS separately (e.g., `/usr/bin/time -v` / `getrusage` on Linux, `GetProcessMemoryInfo` / `PeakWorkingSetSize` on Windows) so allocator instrumentation never perturbs `core_kernel` timing.
- **Outliers & throttling:** Never silently drop outliers. Retain **all** raw samples in `raw_timing_ns`, report median, IQR (p25–p75), p95, min/max, bootstrap 95% CI, and note any detected thermal throttling or unusual system load.

## 4. Host Comparison Rules

- Never combine absolute timings from different physical machines (e.g., Windows host vs. Linux host) into a single cross-language speed ranking.
- GitHub Actions runners are shared, noisy virtualized machines suitable **only** for functional smoke tests and CI checks—not publishable performance rankings.
