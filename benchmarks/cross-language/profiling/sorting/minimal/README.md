# Minimal Standalone Reproduction: Indirect `f64` Index Sorting in Blood

Self-contained native Blood program comparing `Vec.sort_by`, `Vec.sort_unstable_by`, and `Vec.sort_by_key` when sorting a `u64` index vector `0..n` by descending finite `f64` scores generated via deterministic SplitMix64.

- **Zero dependencies:** no BloodModel, Python, NumPy, Rust, or external data files required.
- **Identical inputs:** each strategy starts from an identical `0..n` index vector over the same generated score array.
- **Separated phases:** warmup, core sort timing (`std.perf.now_ns`), permutation/order verification, and result consumption (`black_box`) are kept distinct.
- **Note on `-scores[i]`:** negating `f64` keys produces exact descending order only for **finite** scores (matching this generator). Production code must handle `NaN` explicitly.

## Build & Run (Blood `0.0.23`)

```sh
cd benchmarks/cross-language/profiling/sorting/minimal
blood check
blood build sorting_min_repro.main --release --opt 3 -o sorting_min_repro
./sorting_min_repro --n 1000000 --warmup 1 --seed 2026122606 --strategy all
```

## Build & Run (Blood `0.0.24` with external cache)

Blood `0.0.24` requires `--db` cache directories to live outside the repository checkout when running inside a git checkout (or run from a standalone directory outside any repo):

```sh
cd /path/to/isolated/minimal
blood build sorting_min_repro.main --release --opt 3 --db /path/to/external/blood-cache -o sorting_min_repro
./sorting_min_repro --n 1000000 --warmup 1 --seed 2026122606 --strategy all
```

## Options

| Flag | Default | Description |
|---|---|---|
| `--n <u64>` | `1000000` | Number of finite `f64` scores and `u64` indices |
| `--seed <u64>` | `2026122606` | Deterministic SplitMix64 seed |
| `--warmup <u64>` | `1` | Untimed warmup iterations per strategy |
| `--strategy <name>` | `all` | `sort_by`, `sort_unstable_by`, `sort_by_key`, or `all` |

## Output Format

Prints one JSON line per strategy with `strategy`, `n`, `seed`, `warmup`, `sort_ns`, `ok`, `first_idx`, `last_idx`, and `digest`.

> **Measurement disclaimer:** A single invocation is a quick smoke reproduction for debugging and compiler inspection — **not** a substitute for multi-round isolated-process statistical measurements reported in [`docs/research/sorting-performance.md`](../../../../../docs/research/sorting-performance.md).
