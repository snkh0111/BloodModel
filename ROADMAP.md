# Roadmap

This roadmap outlines the current status and planned technical directions for BloodModel. Scope and priorities may evolve alongside the Blood language ecosystem, empirical findings, and community feedback.

## Project Vision

BloodModel is created and maintained by **snkh0111** to provide a reliable, reproducible, numerically validated mathematical modeling and multi-criteria decision analysis (MCDA/MCDM) toolkit written in native Blood.

The project focuses on numerical reliability, reproducibility, and practical decision analysis rather than premature breadth.

## Released

### v0.2.0 (2026-12-27)

- `O(1)`-space adaptive exact-order TOPSIS ranking dispatcher (`classify_sort_mode`, empirical `1/20 = 5%` adjacent violation threshold, `V = 0` skip-sort path)
- Expanded ranking & branch regression tests (66 automated Blood tests total, up from 58 in `v0.1.0`)
- Cross-language verification and benchmarking infrastructure (`BMDS0001` / `BMOUT001`, Draft 2020-12 schema `2.2.0`, parity/large verifiers, isolated timing harnesses, reporting tools)
- Bilingual research reports, 10 reproducible figures, and whitelisted summary datasets under [`docs/research/`](docs/research/README.md)
- Redesigned bilingual READMEs, split documentation guides, and original SVG brand identity under `docs/assets/brand/`

### v0.1.0 (2026-12-25)

- `DecisionMatrix` and `NormalizedMatrix` validation with row-major `f64` storage and typed zero-based errors
- Min-max normalization (`normalize`) with benefit/cost directions and constant-column handling
- Shannon entropy weighting (`entropy_weights`) with compensated summation and near-uniform / near-zero stabilization
- TOPSIS (`topsis`) and combined `entropy_topsis` with exact descending sort and non-chaining competition ranking
- Independent high-precision Python `Decimal` verification (301 cases, 147,964 numerical checks)
- Reproducible examples (`equipment`, synthetic `supplier`, synthetic `sustainability`)
- Windows and Linux CI with remote Git tag installation verification

## Browser tools

The [BloodModel Playground](https://snkh0111.github.io/BloodModel/playground/) runs Min-Max normalization, entropy weighting, manual TOPSIS, Entropy-TOPSIS, CRITIC-TOPSIS and AHP-TOPSIS locally with Blood WebAssembly. It supports decision matrices of up to 100,000 cells (1–15 criteria for AHP judgment matrices), CSV and TSV export of every table (including the CRITIC weight detail, AHP judgment matrix, AHP raw vs effective weights and consistency diagnostics), and reproducible standalone Blood project generation for up to 1,000 decision-matrix cells. Generated projects pin the public commit `e66a9698ff6374c413035d805d7ad0b71e698b60` for CRITIC-TOPSIS and `f811b64048c1ef4c9800882c3b00513b4f4d41a2` for AHP-TOPSIS with `rev`, because the v0.2.0 tag does not contain either method.

## In Development

- **Browser computation:** [Experimental WebAssembly bindings](bindings/wasm/README.md) for dynamic decision matrices and an [Experimental Browser SDK](bindings/wasm/browser/README.md) with isolated Worker execution, bounded inputs and cancellation. ABI operations 7–9 expose CRITIC-TOPSIS, AHP consistency diagnostics and AHP-TOPSIS. The browser tests compare Worker results with the direct adapter, native Blood and Decimal/high-precision references.

- **Cross-language numerical verification:** Comparing native Blood against pure Python, vectorized NumPy, and Rust across uniform, stress, and large `10M`-element matrix shapes using lossless `BMDS0001` / `BMOUT001` formats and strict Draft 2020-12 result validation.
- **Reproducible benchmarking & integrity auditing:** Separate in-memory timing harnesses, deterministic UTF-8 LF configuration hashing, standalone staged Peak RSS probing, read-only integrity auditing, and round-level statistical analysis tools.
- **Follow-up cross-platform replication:** Planned bare-metal Linux performance reproduction and continued evaluation of sorting throughput versus Rust baselines.

## On main (unreleased)

[AHP and AHP-TOPSIS](docs/algorithms/ahp.md) support 1–15 criteria, eigenvector and geometric weights, consistency diagnostics and a procurement example.

Native [CRITIC and CRITIC-TOPSIS](docs/algorithms/critic-design.md) include an independent reference, parity tests and benchmarks. The experimental WebAssembly binding and Browser SDK expose `critic_topsis` as additive ABI operation 7; the Playground runs CRITIC-TOPSIS, exports its CRITIC weight detail and generates standalone projects pinned to commit `e66a9698ff6374c413035d805d7ad0b71e698b60`.

The experimental WebAssembly binding and Browser SDK also expose `ahp_weights` and `ahp_topsis` as additive ABI operations 8 and 9. `ahp_weights` returns native consistency diagnostics even when a judgment fails the consistency gate; `ahp_topsis` preserves constant-column masks and rejects inconsistent judgments with a recoverable error instead of ranking. The Playground runs AHP-TOPSIS with pairwise and judgment-matrix editing, consistency diagnostics, CSV/TSV export (including the judgment matrix, raw vs effective weights and diagnostics) and standalone Blood project generation pinned to commit `f811b64048c1ef4c9800882c3b00513b4f4d41a2`.

Multi-source [combined weighting and combined TOPSIS](docs/algorithms/combined-weighting.md) aggregate manual, equal, entropy, CRITIC and consistency-checked AHP sources through linear convex pooling or weighted geometric pooling, with a procurement teaching example, independent high-precision comparison and benchmarks. Browser integration is pending.

## Planned

Future areas are exploratory and not binding delivery commitments:

- **Multi-method weighting:** Standard deviation, equal, custom templates and further combination-coefficient strategies
- **Additional decision models:** VIKOR, SAW, Grey Relational Analysis, and MOORA behind a consistent evaluation interface
- **Robustness & sensitivity analysis:** Weight perturbation sensitivity, rank correlation, and rank-reversal diagnostics
- **Forecasting & optimization:** Time-series metrics, GM(1,1), smoothing methods, deterministic-seed metaheuristics, and multi-objective optimization

## Research Directions

- Evaluating whether native Blood can stay competitive with vectorized NumPy and Rust on dense, numerically stabilized scientific workloads
- Understanding cache-locality and sorting costs across tall, square, and wide decision matrices
- Exploring compiler-assisted numerical safety guarantees (e.g., overflow checks) in scientific libraries

## Contributing

Bug reports, algorithm proposals with verifiable references, and documentation improvements are welcome via GitHub Issues and Pull Requests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for guidelines.
