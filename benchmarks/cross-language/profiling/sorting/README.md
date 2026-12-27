# Controlled Indirect Sorting Study Harness

Standalone, zero-dependency Blood benchmark harness (`sorting_study.blood`) and Python orchestration, statistics, and plotting tools for evaluating index-based descending `f64` sorting over `u64` index vectors across compiler versions and distributions.

This directory is intentionally isolated from `packages/mcdm/` and does not modify production ranking behavior.

## Strategies

| ID | Strategy | Semantics |
|---|---|---|
| `s1` | `std.Vec.sort_by` | Exact descending `f64` comparator (stable) |
| `s2` | `std.Vec.sort_unstable_by` | Exact descending `f64` comparator (unstable) |
| `s3` | `std.Vec.sort_by_key` | Descending finite key `-scores[i]` (stable, extracts key once per item) |
| `s4` | Adaptive (`classify_sort_mode`) | `O(1)`-space adjacent descending violation scan (`1/20 = 5%` threshold): skip if `V == 0`, `sort_by` if `V <= (n - 1) / 20`, early-exit `sort_unstable_by` otherwise |
| `baseline` | No sort | Memory-probe control initializing identical `scores` and `order` vectors |

## Build

```sh
cd benchmarks/cross-language/profiling/sorting
blood check
blood build sorting_study.main --release --opt 3 -o target/sorting_study
```

## Usage

- Correctness verification (edges including `n=0,1,2`, `+0.0/-0.0`, tiny floats, `1e-12` tie boundary, non-chaining ladder):
  `sorting_study --mode verify-edges`
- Distribution verification:
  `sorting_study --mode verify --n 10000 --dist near_descending_1pct --seed 2026122711`
- Timed run (synthetic or `BMSCR001` file via `--input`):
  `sorting_study --mode bench --strategy s1 --n 100000 --dist uniform_random --warmup 2 --repeats 1 --with-ranks`
- Memory probe run (one execution, no warmup, symmetric `O(1)`-space bounds + XOR consumption for both `baseline` and `s1..s4`; full permutation verification runs separately via `--mode verify`):
  `sorting_study --mode mem --strategy s3 --n 1000000 --dist uniform_random`

Orchestration, integrity auditing, paired bootstrap analysis, and figure generation scripts (`run_study.py`, `audit_study.py`, `analyze_study.py`, `plot_study.py`) accept explicit `--bin-023`, `--bin-024`, and `--out-dir` paths so compiler versions and build caches remain strictly isolated. Each invocation writes an immutable manifest under `runs/<run_id>.json` and atomically merges into `manifest.json` without discarding prior phase provenance. `run_study.py` refuses mismatched source, binary, or input hashes on resume, and `analyze_study.py` enforces strict completeness checks by default (`--allow-incomplete` enables diagnostic inspection with explicit status markers).

```sh
python3 -m unittest discover -s benchmarks/cross-language/tests -p test_sorting_study.py -v
```
