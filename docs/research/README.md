# BloodModel Research Notes

Technical reports, reproducible visualizations, and desensitized summary datasets produced during the engineering and empirical evaluation of **BloodModel** (`mcdm`).

> **Scope note:** Performance measurements reported here were collected on a single Windows 11 machine (`AMD Ryzen 9 8945HX`, single-threaded). Functional CI passes on both Linux (`ubuntu-24.04`) and Windows (`windows-2022`), while dedicated physical-host Linux performance reproduction remains pending.

## Index

| Document | Description |
|---|---|
| [adaptive-ranking.md](adaptive-ranking.md) | **Main research report (English):** *Adaptive Ranking in Blood: Profiling and Optimizing TOPSIS on One Million Alternatives* |
| [adaptive-ranking.zh-CN.md](adaptive-ranking.zh-CN.md) | **研究报告（简体中文）：** 《Blood 中的自适应排名：百万方案 TOPSIS 的性能剖析与优化》 |
| [reproduction.md](reproduction.md) | Step-by-step guide to validating summary data, regenerating figures, and running fresh benchmarks |
| [benchmark-methodology.md](benchmark-methodology.md) | Cross-language benchmarking design and protocol index |
| [blood-ecosystem.md](blood-ecosystem.md) | Snapshot of the Blood scientific/numerical ecosystem |
| [data/README.md](data/README.md) | Field whitelist, schema (`data/schema.json`), and provenance for public aggregate CSV/JSON files |
| [../../benchmarks/cross-language/reporting/README.md](../../benchmarks/cross-language/reporting/README.md) | Public validator and deterministic figure-generation tools |

## Version Mapping

- **Latest released version:** [`v0.2.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.2.0) (commit [`e50eb1d`](https://github.com/snkh0111/BloodModel/commit/e50eb1d342b4f04104dd5a31c28002d33af5f588)) — includes the validated `O(1)`-space adaptive exact-order ranking dispatcher (`classify_sort_mode`, originally merged in [`5f88bf9`](https://github.com/snkh0111/BloodModel/commit/5f88bf9df28b0a29daaca09e4400ca0bddfde627)).
- **Historical study baseline:** [`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/45169009a8621cb0f5e6fd3a2489d9fc7e165047) — used `order.sort_by` (stable descending index sort); adaptive ranking is **not** part of `v0.1.0`.
