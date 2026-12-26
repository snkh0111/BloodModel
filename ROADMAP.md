# BloodModel Roadmap

BloodModel follows a **Stage-Gate** development process. Only one explicitly approved stage may be executed at a time. Each stage ends with tests, verification, documentation, CI validation, a stage report under `docs/reports/`, and a human review gate.

> **Note:** Future stages are planning outlines, not binding commitments. Scope and ordering may be adjusted based on user review, Blood language evolution, evidence of demand, and empirical results.

## Long-Term Positioning & Current Priorities

BloodModel aims to become a reliable, reproducible, scientifically validated mathematical modeling and decision-science toolbox written in native Blood.

**Current near-term priorities (M8A–M8F):**
1. Natural GitHub discoverability and clear README onboarding.
2. Credible presence in Blood ecosystem directories.
3. Reproducible cross-language scientific benchmarking (Blood vs. pure Python, NumPy, Rust, and optionally C++).
4. Transparent technical writing, visualization, and interactive static demos.
5. Long-term maintainability guided by verifiable user demand.

**Deferred until demand warrants:** BloodModel Skills, MCP servers, AI-agent-specific integrations, and broad expansion of algorithms without supporting evidence.

## Completed Stages

- **M0:** Development environment & project initialization
- **M1:** Decision matrix validation & min-max normalization
- **M2:** TOPSIS & manual weighting
- **M3:** Entropy weighting & Entropy-TOPSIS
- **M4:** Numerical stability & cross-language verification (301 cases, 80-digit Python `Decimal`)
- **M5:** Performance benchmarks & cross-platform verification (Windows x64, Linux `snkh`, GitHub Actions)
- **M6 (Conditionally Passed):** Open-source engineering, MIT License, bilingual documentation, mathematical algorithm docs, standalone consumer verification, synthetic supplier & sustainability examples, benchmark checksum fix, Windows + Linux CI
- **M7A (Passed):** Release Candidate Audit (Windows CI exit-code reliability fix & self-test, version/link/hygiene audit, RC standalone GitHub integration re-verification, Release Notes draft)
- **M7B (Passed — Released 2026-12-25):** Official `v0.1.0` Release — tag [`v0.1.0`](https://github.com/snkh0111/BloodModel/tree/v0.1.0) at `45169009a8621cb0f5e6fd3a2489d9fc7e165047`, [GitHub Release](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0), verified remote tag installation on Windows and Ubuntu, repository metadata updated.

## Visibility, Ecosystem & Scientific Benchmarking (M8A–M8F)

- **M8A (Passed):** Project Visibility & Ecosystem Preparation — README above-the-fold optimization, reproducible SVG overview graphic, Blood ecosystem & directory research, M8C cross-language benchmark methodology, and public baseline documentation.
- **M8B (Passed):** GitHub Ecosystem Integration — re-audited the four authorized `awesome-blood` directories; submitted [`ExtraBinoss/awesome-blood#59`](https://github.com/ExtraBinoss/awesome-blood/issues/59) (Issue), [`neiii/awesome-blood#71`](https://github.com/neiii/awesome-blood/pull/71) (PR), and [`Ucok23/awesome-blood#31`](https://github.com/Ucok23/awesome-blood/pull/31) (PR); verified [`monikalnbo/awesome-blood`](https://github.com/monikalnbo/awesome-blood) already auto-listed `BloodModel` via `github-topic:blood-lang` (skipped). Updated `README.md` install heading to `Quick Installation`. *(External PRs/Issue remain open awaiting upstream maintainer review.)*
- **M8C.1 (Conditionally Passed):** Benchmark Infrastructure & Dataset Specification — created `benchmarks/cross-language/` with protocol specs (`methodology`, `dataset-spec`, `numerical-contract`, `timing-contract`, `results-schema.json` v1.0.0), pure-stdlib `SplitMix64` / `BMDS0001` single-source generator, validator, privacy-scrubbed environment inspector, small committed fixtures + synthetic schema fixture, and 11 automated cross-platform unit tests.
- **M8C.1R (Passed):** Benchmark Infrastructure Audit Fixes — eliminated silent `jsonschema` downgrade (fail-closed `MissingValidationDependencyError` + isolated `requirements-validation.txt`), upgraded benchmark protocol `results-schema.json` to strict Draft 2020-12 `v2.0.0`, added coverage/status/timeout/DCE contracts, and expanded infrastructure tests to 20.
- **M8C.2 (Passed Subject to M8C.2R):** Cross-Language Implementations & Numerical Parity — implemented `bloodmodel`, `python_pure` (Track A & B), `python_numpy` (Track A), and `rust` (Track A & B) with `BMOUT001` binary outputs and Schema `v2.1.0`.
- **M8C.2R (Current — Pending Review):** Numerical Parity Gate Integration — fixed `entropy_weights` constant-column admission conflict (verifying exact `entropy==1, weight==0` from independent reference mask), eliminated `weights` double-counting in `entropy_topsis`, split `is_numerically_eligible` from `is_eligible_for_ranking`, validated all 6×4=24 real runner integrations (48 runs across `uniform` + `partial_constant_cols`), added streaming `verify_large.py` + `eligibility_manifest_10m.json` across `XL`, `XXL`, `ISO3`, and `W3` (`0` violations, `0` rank mismatches), documented implementation fairness boundaries, and expanded tests to 25. *(No performance rankings reported.)*
- **M8C.2 (Planned — Not Authorized):** Cross-Language Implementations & Numerical Parity — **Blood, pure Python, vectorized NumPy, and Rust** (C++ deferred as optional future extension), plus independent accuracy verification.
- **M8C.3 (Planned — Not Authorized):** Performance & Memory Measurements — controlled single-threaded (and separate multi-threaded) runtime, startup, and Peak RSS measurements (Windows local host primary; Linux `snkh` subsequent independent reproduction; GitHub Actions smoke tests only).
- **M8C.4 (Planned — Not Authorized):** Statistical Analysis & Research Findings — bootstrap confidence intervals, threats-to-validity audit, and neutral research findings report.
- **M8D (Planned — Not Authorized):** Benchmark Visualization & Technical Publishing — publication-grade charts, English and Chinese technical articles, performance analysis report, README integration.
- **M8E (Planned — Not Authorized):** Interactive Playground & Project Website — Blood WebAssembly feasibility study, browser-based CSV import, dynamic weight sliders, live ranking visualization, static deployment (e.g., GitHub Pages).
- **M8F (Planned — Not Authorized):** Growth Review & Product Strategy — organic traffic/star/clone review, directory results, user feedback synthesis, evidence-based reprioritization of M9+.

## Planned Algorithm Tracks (M9+)

Algorithm numbering and scope below may be adjusted after the M8F review:

- **v0.2.0 — Multi-Method Weighting (M9–M11):** Statistical foundations, CRITIC, AHP + CI/CR consistency check, standard deviation/equal/custom/combination weighting
- **v0.3.0 — Decision Models (M12–M15):** VIKOR, SAW, Grey Relational Analysis, MOORA, unified evaluation interface
- **v0.4.0 — Robust Decision Analysis (M16–M19):** Weight sensitivity, rank correlation/consistency, rank reversal & robustness
- **v0.5.0 — Forecasting (M20–M23):** Time-series metrics, GM(1,1), moving average & exponential smoothing
- **v0.6.0 — Optimization (M24–M28):** Unified optimization interface, deterministic RNG seeding, GA, PSO, SA, benchmark test functions
- **v0.7.0 — Multi-Objective Optimization (M29–M32):** Pareto dominance, non-dominated sorting, NSGA-II, MOO metrics, MOO + MCDM case studies
- **v0.8.0 — Scientific Workflows (M33–M36):** I/O, CSV/JSON/Markdown/LaTeX reports, external plotting interfaces, complete case studies
- **v0.9.0 — Quality and Stabilization (M37–M40):** Public API audit, cross-platform audit, large-scale regression, RC
- **v1.0.0 — Stable Release (M41–M42):** Final technical review, stable release, long-term maintenance plan
