# BloodModel Roadmap

BloodModel follows a **Stage-Gate** development process. Only one explicitly approved stage may be executed at a time. Each stage ends with tests, numerical verification, documentation, CI validation, a stage report under `docs/reports/`, and a human review gate.

> **Note:** Future stages are planning outlines, not binding commitments. Scope and ordering may be adjusted based on user review, Blood language evolution, community needs, and empirical results.

## Completed Stages

- **M0:** Development environment & project initialization
- **M1:** Decision matrix validation & min-max normalization
- **M2:** TOPSIS & manual weighting
- **M3:** Entropy weighting & Entropy-TOPSIS
- **M4:** Numerical stability & cross-language verification (301 cases, 80-digit Python `Decimal`)
- **M5:** Performance benchmarks & cross-platform verification (Windows x64, Linux `snkh`, GitHub Actions)

## v0.1.0 — Foundation

- **M6 (Current — Pending Review):** Open-source engineering, MIT License, bilingual documentation, mathematical algorithm docs, standalone consumer verification, synthetic supplier & sustainability examples, benchmark checksum fix, Windows + Linux CI
- **M7 (Planned):** Formal `v0.1.0` release (final audit, RC verification, Git tag, GitHub Release, release notes, install reproduction)
- **M8 (Planned):** Ecosystem integration & community building

## Planned Future Tracks

- **v0.2.0 — Multi-Method Weighting (M9–M11):** Statistical foundations, CRITIC, AHP + CI/CR consistency check, standard deviation/equal/custom/combination weighting
- **v0.3.0 — Decision Models (M12–M15):** VIKOR, SAW, Grey Relational Analysis, MOORA, unified evaluation interface
- **v0.4.0 — Robust Decision Analysis (M16–M19):** Weight sensitivity, rank correlation/consistency, rank reversal & robustness
- **v0.5.0 — Forecasting (M20–M23):** Time-series metrics, GM(1,1), moving average & exponential smoothing
- **v0.6.0 — Optimization (M24–M28):** Unified optimization interface, deterministic RNG seeding, GA, PSO, SA, benchmark test functions
- **v0.7.0 — Multi-Objective Optimization (M29–M32):** Pareto dominance, non-dominated sorting, NSGA-II, MOO metrics, MOO + MCDM case studies
- **v0.8.0 — Scientific Workflows (M33–M36):** I/O, CSV/JSON/Markdown/LaTeX reports, external plotting interfaces, complete case studies
- **v0.9.0 — Quality and Stabilization (M37–M40):** Public API audit, cross-platform audit, large-scale regression, RC
- **v1.0.0 — Stable Release (M41–M42):** Final technical review, stable release, long-term maintenance plan
