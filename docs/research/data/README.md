# Public Research Summary Data

All files in this directory contain **whitelisted, desensitized aggregate statistics** exported from controlled single-threaded Windows 11 experiments and cross-language Decimal verification.

## Files

| File | Rows | Description |
|---|---:|---|
| `metadata.json` | — | Generic environment info, compiler flags, source-revision mapping, adaptive policy, and validation totals |
| `schema.json` | — | Strict JSON Schema (Draft 2020-12) for `metadata.json` |
| `runtime_summary.csv` | 108 | Median, IQR, CV%, min, and max wall times (`ms`) across experiment families |
| `paired_ratios.csv` | 92 | Paired geometric mean ratios, 95% paired log-ratio Student-t intervals, and Holm-adjusted `p` values (where applicable) |
| `phase_breakdown.csv` | 8 | Instrumented TOPSIS phase breakdown medians (`bounds`, `weights`, `dist+scores`, `index_alloc`, `sort`, `rank_fill`, `result`) on 10M shapes |
| `sorting_scaling.csv` | 102 | Isolated sorting timings (`T(n)` and `T(n) / (n log2 n)`) for `random` scaling (`n = 1k..1M`) and `n = 1M` distributions |
| `distribution_regression.csv` | 22 | Full-API `baseline`, `simple_unstable`, and `adaptive_5pct` comparisons across new-seed confirmation and historical `nearly_sorted_desc` reproduction matrices |
| `validation_summary.csv` | 7 | Field-level 80-digit Python `Decimal` verification summary across 301 cases (`147,964` checks, `0` failures) |

## Whitelist & Privacy Guarantee

Included fields are limited strictly to experiment family, matrix dimensions, distribution label, workload, measurement scope, implementation/variant key, round count, aggregate timing/ratio/CI statistics, `p_holm`, verification scope, 40-hex Git commit SHA, generic platform category, and generic commercial hardware/compiler metadata (`Windows 11`, `AMD Ryzen 9 8945HX`, 16 cores / 32 threads, compiler versions, single-thread flags).

Excluded unconditionally: hostnames, OS usernames, IP/MAC addresses, SSH configuration, device serial numbers, local filesystem paths, PIDs, raw environment dumps, raw build logs, and raw per-round timing files.

## What Readers Can and Cannot Reconstruct

- **Can reproduce directly:** Validate every summary file against `schema.json` and numeric invariants, and regenerate all 10 SVG/PNG figures identically from a clean clone via `benchmarks/cross-language/reporting/`.
- **Can re-run independently:** Execute new cross-language parity and timing benchmarks using the public harnesses under `benchmarks/cross-language/` and `validation/`.
- **Cannot reconstruct from aggregates alone:** Original raw per-round observations are not committed; therefore, original Student-t/bootstrap confidence intervals cannot be re-derived from these CSV aggregates alone.
