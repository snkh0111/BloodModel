# Public Sorting Performance Summary Data

Whitelisted, desensitized aggregate statistics supporting [*Sorting a Million Scores in Blood: Performance and Memory Trade-offs in TOPSIS Ranking*](../sorting-performance.md) ([简体中文](../sorting-performance.zh-CN.md)).

All data were exported from audited single-threaded Windows 11 measurements comparing Blood `0.0.23` and `0.0.24` across indirect `u64` index sorting over `f64` scores (`S1`–`S4`) and isolated-process peak memory probes.

## Files

| File | Rows | Description |
|---|---:|---|
| `metadata.json` | — | Generic environment, compiler versions, source revisions, strategy definitions, sample counts, and limitations |
| `schema.json` | — | Strict JSON Schema (Draft 2020-12) for `metadata.json` |
| `t1_summary.csv` | 128 | Synthetic indirect `u64`-index sorting medians, P25/P75/IQR, min/max (`ms`), actual adjacent-violation counts/rates, and `S4` branch (`2` compilers × `2` sizes × `8` distributions × `4` strategies) |
| `t1_strategy_ratios.csv` | 160 | Paired geometric-mean strategy speedup ratios, ratio of medians, and 95% paired bootstrap CIs (`10,000` resamples, seed `2026122755`) |
| `t1_version_ratios.csv` | 64 | Paired `T(0.0.23) / T(0.0.24)` version ratios and 95% paired bootstrap CIs across all synthetic cells |
| `t2_ranking_summary.csv` | 56 | Real TOPSIS score **ranking-phase only** timings (sort + competition rank fill), actual adjacent-violation counts/rates, `S4` branch, and rank-hash consistency (`7` inputs × `2` compilers × `4` strategies) |
| `t2_strategy_ratios.csv` | 70 | Paired geometric-mean strategy ratios and 95% paired bootstrap CIs for the TOPSIS ranking phase |
| `memory_summary.csv` | 30 | Isolated-process peak Working Set (`MiB`), peak Commit (`MiB`), and descriptive deltas vs. `baseline` (`n = 1,000,000`, symmetric `O(1)` post-sort check, `5` processes per cell) |

## Whitelist & Privacy Guarantee

Exported strictly via [`benchmarks/cross-language/reporting/export_sorting_data.py`](../../../benchmarks/cross-language/reporting/export_sorting_data.py) and validated via [`validate_sorting_data.py`](../../../benchmarks/cross-language/reporting/validate_sorting_data.py).

Excluded unconditionally: raw per-round JSONL logs, superseded/unbalanced memory probe runs, overwritten manifest snapshots, usernames, hostnames, IP/MAC addresses, local filesystem paths, build logs, and internal tracking references.

## What Readers Can and Cannot Reconstruct

- **Can reproduce directly:** Validate all summary CSV/JSON files against `schema.json` and invariants, and regenerate all 7 SVG/PNG figures identically from a clean clone via `generate_sorting_figures.py`.
- **Can re-run independently:** Run the standalone minimal Blood reproduction under [`benchmarks/cross-language/profiling/sorting/minimal/`](../../../benchmarks/cross-language/profiling/sorting/minimal/) or the full study harness under [`benchmarks/cross-language/profiling/sorting/`](../../../benchmarks/cross-language/profiling/sorting/).
- **Cannot reconstruct from aggregates alone:** Original per-round JSONL observations are not committed; therefore, original paired bootstrap confidence intervals cannot be re-derived solely from these summary CSVs.
