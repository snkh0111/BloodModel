# Fair Timing & Measurement Contract

## 1. Separated Measurement Scopes

These eight phases must **never** be merged into a single unexplained number:

| Scope ID | What Is Included | `accuracy_metrics` Required? | `result_checksum` Required on `PASS`? |
|---|---|---|---|
| `compile` | Toolchain compilation / build time | No (`null`, `validation_status: "NOT_APPLICABLE"`) | No (`null`) |
| `process_startup` | Process launch (`exec` to `main`) | No (`null`, `validation_status: "NOT_APPLICABLE"`) | No (`null`) |
| `runtime_init` | Interpreter / VM / library import initialization (e.g. `import numpy`) | No (`null`, `validation_status: "NOT_APPLICABLE"`) | No (`null`) |
| `dataset_load` | Reading `.bmb` file from disk & SHA-256 verification | Optional (`null` allowed) | Optional (`null` allowed) |
| `validation` | Untimed parity/correctness check (never ranking-eligible) | **Yes** (`validation_status: "PASS"`) | **Yes** |
| `pure_compute_kernel` | Unvalidated internal kernel only (Blood `v0.1.0` marks `UNSUPPORTED`) | **Yes** (`validation_status: "PASS"`) | **Yes** |
| `validated_api_call` | Single API call (`normalize`, `entropy_weights`, `topsis`) on pre-loaded / pre-normalized memory | **Yes** (`validation_status: "PASS"`) | **Yes** |
| `end_to_end` | Full `entropy_topsis` (validation + normalization + entropy + TOPSIS + ranking, no disk I/O) | **Yes** (`validation_status: "PASS"`) | **Yes** |
| `serialization` | Formatting / writing results to JSON/CSV/stdout | No (`null`, `validation_status: "NOT_APPLICABLE"`) | Optional (`null` allowed) |

*(Schema `v2.2.0` replaces legacy `startup` → `process_startup` and `core_kernel` → `pure_compute_kernel` / `validated_api_call`, and adds `run_phase`: `PILOT` / `FORMAL` / `VALIDATION` / `SYNTHETIC`. Only `FORMAL` records can enter rankings.)*

## 2. Sampling, Warmup, Units & Sample Semantics

- **Clock:** Monotonic high-resolution clock only (`std::time::Instant` / `CLOCK_MONOTONIC` / `time.perf_counter_ns` / Blood monotonic bench timer). Never use wall-clock UTC time for durations.
- **Units:** Raw samples are strictly **nanoseconds** (`timing_unit: "ns"`, `raw_timing_ns`); memory values are strictly **bytes** (`memory_unit: "bytes"`).
- **Sample semantics:** `raw_timing_ns[i]` is the elapsed time for `batch_iterations_per_sample` iterations; `per_iteration_ns = raw_timing_ns[i] / batch_iterations_per_sample`. For `execution_status: "PASS"`, `len(raw_timing_ns) == repetitions` and `repetitions >= 1`.
- **Minimum timed window:** For small matrices (`XS`, `S`), batch iterations inside one sample until elapsed time `>= 10 ms`.
- **Warmup:** Excluded from recorded samples — `>= 100 ms` or `>= 5` full executions (whichever is greater; `>= 3` for `10M`-element shapes if runtime exceeds 1 s per iteration).
- **Target sample counts (formal runs):**
  - `XS`, `S`, `M`, `W1`: `>= 30` independent samples
  - `L`, `W2`: `>= 20` independent samples
  - `XL`, `XXL`, `ISO3`, `W3` (`10M` elements): `>= 10` independent samples
- **Cold vs. hot start:** Explicitly label `start_mode` as `cold` (fresh process) or `warm` (resident process loop).

## 3. Dead-Code Elimination (DCE) & Checksum Scope

Reading only the final iteration's output after a timed loop is **insufficient** to prevent optimizing compilers from hoisting or collapsing invariant loop iterations. Every implementation must satisfy all of the following:

1. **Per-iteration observable sink:** Every timed iteration must pass its computed result (or a lightweight sink value such as a representative element/pointer) through a verified compiler barrier (`std::hint::black_box` in Rust, Blood `black_box`, or an equivalent opaque volatile/external sink) **or** vary an un-hoistable input barrier without changing the workload math.
2. **Prevent loop-invariant hoisting:** Verify during pilot/formal runs that elapsed time scales linearly with `batch_iterations_per_sample` (e.g., 10× batch takes ~10× time, not ~1×).
3. **Decouple digest from iteration count:** Compute the full **FNV-1a 64-bit checksum** once outside the hot timed loop (never inside one language's hot loop if other languages omit it, and never accumulated across auto-tuned iteration counts).
4. **Checksum scope (`checksum_scope: "same_implementation_determinism_only"`):**
   - Identical repeated runs of the **same** implementation should produce matching FNV-1a checksums to detect nondeterminism or corruption.
   - **Do NOT require identical raw binary FNV-1a checksums across different languages.** Legitimate FMA contraction, summation order, and IEEE-754 rounding differences produce different bit patterns while remaining mathematically equivalent. Cross-language correctness is governed strictly by `numerical-contract.md`.

## 4. Timeout Policy (Frozen Before Formal Runs)

Initial single-execution timeout policy (may be adjusted **uniformly** after pilot runs and frozen before formal collection—never selectively tuned per language):

| Matrix Scale Group | Single-Run Timeout |
|---|---|
| `XS`, `S`, `M` | `30 s` (`30_000_000_000 ns`) |
| `L`, `W1`, `W2` | `60 s` (`60_000_000_000 ns`) |
| `10M`-element shapes (`XL`, `XXL`, `ISO3`, `W3`) | `120 s` (`120_000_000_000 ns`) |

When a timeout occurs:
- Record `execution_status: "TIMEOUT"`, `validation_status: "NOT_APPLICABLE"` (or `"SKIPPED"`), `error_type: "TimeoutError"`, non-empty `failure_reason`, `timeout_limit_ns`, and actual `elapsed_ns`.
- Set `raw_timing_ns: null` and `result_checksum: null` — never fabricate timing samples or checksums.
- Exclude `TIMEOUT`, `FAIL`, `SKIPPED`, `OUT_OF_MEMORY`, `UNSUPPORTED`, and `SYNTHETIC` records from performance statistics and speedup ratios.

## 5. Execution Controls & Host Separation

- **Threads:** Primary matrix is strictly **single-threaded (`threads = 1`)** with `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`, `RAYON_NUM_THREADS=1`. Multi-threaded runs belong in a separate table.
- **CPU affinity:** Pin to one physical core when supported (`taskset -c` on Linux, `ProcessorAffinity` on Windows); disclose when unpinned.
- **GC handling:** For Python, record whether cyclic GC is active or disabled during `core_kernel`; do not silently disable GC for `end_to_end`.
- **Process isolation & interleaving:** Run implementations in isolated processes and interleave/randomize run order across rounds.
- **Memory (Peak RSS):** Measure Peak RSS separately (`getrusage` / `/usr/bin/time -v` on Linux, `GetProcessMemoryInfo` on Windows) so instrumentation never perturbs `core_kernel`.
- **Outliers & throttling:** Retain all raw samples; never silently drop outliers.
- **Platform roles (platform roles):**
  - **Windows local host:** Primary platform for the first complete formal study.
  - **Linux (`snkh`):** Subsequent independent reproduction platform.
  - **GitHub Actions:** Functional, numerical parity, and small smoke tests **only** (never publishable performance rankings).
  - Never merge absolute timings from different physical machines into a single ranking table.

## 6. Implementation Fairness Notes

The parity runners (`impl/{blood,python,numpy,rust}`) are intentionally structured for **end-to-end correctness parity from identical raw `.bmb` files**, NOT pure-kernel timing:
- In parity verification, **all four** runners read the raw `.bmb` from disk, run `normalize` inside `entropy_weights` and `topsis`, validate input, and write `BMOUT001`.
- Therefore parity runners must **not** be timed directly as kernel benchmarks in formal timing.
- In formal timing runs, separate timing harnesses must explicitly distinguish:
  - `pure_compute_kernel`: pre-loaded and (for `entropy_weights` and `topsis`) pre-normalized in-memory inputs; no disk I/O, no `BMOUT001` serialization, no full FNV-1a checksum inside the hot loop; per-iteration `black_box` / observable sink required.
  - `validated_api_call`: single library call including input validation (`normalize`, `entropy_weights`, `topsis`, or `entropy_topsis`) on in-memory data.
  - `end_to_end`: validation + normalization + entropy + TOPSIS + ranking on in-memory raw matrix.
  - `startup` / `runtime_init` / `dataset_load` / `serialization`: measured independently (never folding Python/NumPy import latency into `core_kernel`).
- No language may skip required mathematical work, reuse hidden precomputed intermediates, or omit bounds/finiteness checks where the scope requires them.
