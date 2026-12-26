# Roadmap

This roadmap outlines the current status and planned technical directions for BloodModel. Scope and priorities may evolve alongside the Blood language ecosystem, empirical findings, and community feedback.

## Project Vision

BloodModel is created and maintained by **snkh0111** to provide a reliable, reproducible, numerically validated mathematical modeling and multi-criteria decision analysis (MCDA/MCDM) toolkit written in native Blood.

The project focuses on numerical reliability, reproducibility, and practical decision analysis rather than premature breadth.

## Released

### v0.1.0 (2026-12-25)

- `DecisionMatrix` and `NormalizedMatrix` validation with row-major `f64` storage and typed zero-based errors
- Min-max normalization (`normalize`) with benefit/cost directions and constant-column handling
- Shannon entropy weighting (`entropy_weights`) with compensated summation and near-uniform / near-zero stabilization
- TOPSIS (`topsis`) and combined `entropy_topsis` with exact descending sort and non-chaining competition ranking
- Independent high-precision Python `Decimal` verification (301 cases, 147,964 numerical checks)
- Reproducible examples (`equipment`, synthetic `supplier`, synthetic `sustainability`)
- Windows and Linux CI with remote Git tag installation verification

## In Development

- **Cross-language numerical verification:** Comparing native Blood against pure Python, vectorized NumPy, and Rust across uniform, stress, and large `10M`-element matrix shapes using lossless `BMDS0001` / `BMOUT001` formats and strict Draft 2020-12 result validation.
- **Reproducible performance benchmarking:** Separate in-memory timing harnesses, automatic batch calibration, dead-code elimination verification, and standalone Peak RSS measurement across matrix scales and shapes.
- **Accuracy and memory analysis:** Documenting precision-vs-cost trade-offs between compensated and uncompensated summation and single-threaded scaling characteristics.

## Planned

Future areas are exploratory and not binding delivery commitments:

- **Multi-method weighting:** Statistical foundations, CRITIC, AHP with consistency ratio (`CI`/`CR`) checks, standard deviation, equal, custom, and combination weighting
- **Additional decision models:** VIKOR, SAW, Grey Relational Analysis, and MOORA behind a consistent evaluation interface
- **Robustness & sensitivity analysis:** Weight perturbation sensitivity, rank correlation, and rank-reversal diagnostics
- **Forecasting & optimization:** Time-series metrics, GM(1,1), smoothing methods, deterministic-seed metaheuristics, and multi-objective optimization
- **Interactive examples & visualization:** Static reproducible visualizations and feasibility studies for browser-based interactive demos

## Research Directions

- Evaluating whether native Blood can stay competitive with vectorized NumPy and Rust on dense, numerically stabilized scientific workloads
- Understanding cache-locality and sorting costs across tall, square, and wide decision matrices
- Exploring compiler-assisted numerical safety guarantees (e.g., overflow checks) in scientific libraries

## Contributing

Bug reports, algorithm proposals with verifiable references, and documentation improvements are welcome via GitHub Issues and Pull Requests. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for guidelines.
