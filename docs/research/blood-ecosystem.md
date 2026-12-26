# Blood Ecosystem Snapshot (Scientific & Numerical Computing)

> **Snapshot date:** 2026-12-26 (queried via GitHub API and public documentation).  
> **Note:** Repository counts, stars, and activity change quickly in an early pre-alpha ecosystem. Descriptions below summarize observable repository metadata and README claims without treating unverified claims as benchmarks.

## Upstream Language Status

- **Canonical repository:** [anomalyco/blood](https://github.com/anomalyco/blood) (`11,913` stars, `437` forks, MIT License, default branch `dev`, active pushes on `2026-12-26`).
- **Official website:** [blood-lang.org](https://blood-lang.org)
- **Latest release observed:** `v0.0.23` (published `2026-12-25T08:48:55Z`, non-prerelease tag on a pre-alpha toolchain).
- **Official benchmark suite:** [anomalyco/blood-benchmarks](https://github.com/anomalyco/blood-benchmarks) (`23` stars, `2` forks, MIT License, pushed `2026-12-25`) — reproducible, zero-unsafe Blood benchmarks against Rust, C, C++, Go, Zig, and Rattle.
- **Built-in numeric / data first-party packages** (documented in `blood guide packages` for `0.0.23`): `blas` / `blas.cblas` (early), `kmeans`, `math` (2D/3D/quaternions), `graph`, `decimal` (early), `rational` (early), `bitmap` (early), `arrow` (early), `parquet` (early), `csv`.

## Scientific, Numeric, Data, and Benchmark Projects

| Repository | Stars | Forks | Last Push | License | Focus & Relevance to BloodModel |
|---|---:|---:|---|---|---|
| [vixhal-baraiya/microgpt-blood](https://github.com/vixhal-baraiya/microgpt-blood) | 110 | 12 | 2026-12-24 | MIT | Pure dependency-free GPT training/inference in Blood. Low overlap (LLM toy demo, not MCDM). |
| [eridervishi/blood-benchmark-crows](https://github.com/eridervishi/blood-benchmark-crows) | 4 | 0 | 2026-12-25 | MIT | Bit-identical Blood vs. Rust vs. JavaScript simulation with side-by-side WebGL2 demo (GitHub Pages). Good presentation reference for parity + interactive benchmarks. |
| [olearycrew/blood-fortran](https://github.com/olearycrew/blood-fortran) | 2 | 0 | 2026-12-24 | MIT | Fortran compiler and runtime written in Blood (x86-64 Linux via LLVM). Adjacent scientific-computing infrastructure; no overlap with MCDM. |
| [mozayed007/BML](https://github.com/mozayed007/BML) | 0 | 0 | 2026-12-24 | MIT | Broad pure-Blood ML, scientific computing, DataFrame, statsmodels, DL, vision, audio, optional CUDA PTX stack. Broad scope; BloodModel stays focused on validated MCDM/modeling primitives with zero runtime deps. |
| [Meetmendapara09/NeuroRuntime](https://github.com/Meetmendapara09/NeuroRuntime) | 0 | 0 | 2026-12-24 | MIT | Systems runtime for brain-inspired/autonomous AI architectures in Blood. Low overlap. |
| [yusakman/blood-math3d](https://github.com/yusakman/blood-math3d) | 0 | 0 | 2026-12-23 | MIT | Dependency-free 3D math (`Mat4`, `Vec3`, quaternions, camera rig). Graphics/geometry focus; no overlap with MCDM. |
| [anilozdev/quiver](https://github.com/anilozdev/quiver) | 0 | 0 | 2026-12-24 | MIT | Apache Arrow and Parquet read/write in Blood (nested columns, encodings, compression, page indexes). Complementary data-engineering layer. |

GitHub repository search queries for `"blood topsis"` and `"blood mcdm"` returned **0** matching repositories other than `BloodModel` (on `2026-12-26`).

## Curated Directories (Awesome Lists)

| Repository | Stars | Forks | Fork? | License | Last Push | Notes |
|---|---:|---:|---|---|---|---|
| [hashgraph-online/awesome-blood](https://github.com/hashgraph-online/awesome-blood) | 60 | 28 | No | Apache-2.0 | 2026-12-26 | Feeds [hol.org/blood-lang](https://hol.org/blood-lang) registry with automated nightly scans and strict single-line format. `CONTRIBUTING.md` (and PR #78) requires starring both `hashgraph-online/awesome-blood` and `hashgraph-online/blood-scanner` before merge. |
| [neiii/awesome-blood](https://github.com/neiii/awesome-blood) | 39 | 48 | No | CC0-1.0 | 2026-12-25 | Active curated list (`README.md` generated from `projects.json`); daily automated discovery scans `package.blood` files and the `blood-lang` topic. |
| [ExtraBinoss/awesome-blood](https://github.com/ExtraBinoss/awesome-blood) | 31 | 19 | No | CC0-1.0 | 2026-12-24 | Curated list backing [Blood Watch](https://extrabinoss.github.io/awesome-blood/); accepts issue forms (`submit.yml`) or PRs, no star requirement. |
| [Ucok23/awesome-blood](https://github.com/Ucok23/awesome-blood) | 14 | 19 | No | NOASSERTION | 2026-12-24 | Active list accepting libraries, ports, demos, and benchmark/field-note writeups via single-link PRs. |
| [TechDev009/awesome-blood](https://github.com/TechDev009/awesome-blood) | 11 | 0 | No | MIT | 2026-12-25 | Automated index + interactive directory site (`github.io`); accepts issue/PR additions. |
| [monikalnbo/awesome-blood](https://github.com/monikalnbo/awesome-blood) | 3 | 2 | No | NOASSERTION | 2026-12-26 | Smaller index targeting Blood libraries, tools, and resources. |
| [orhun/awesome-blood](https://github.com/orhun/awesome-blood) | 2 | 0 | **Yes** | Apache-2.0 | 2026-12-24 | Fork — avoid duplicate submission here. |

None of the surveyed directories listed `snkh0111/BloodModel` as of `2026-12-26`.

## Positioning & Differentiation

1. **Clear niche:** No other surveyed Blood repository implements validated multi-criteria decision making (MCDM), Shannon entropy weighting, or TOPSIS.
2. **Independent numerical verification:** Unlike many early-stage packages that rely solely on self-authored unit tests, BloodModel compares exact IEEE-754 `f64` outputs against independent 50-digit and 80-digit Python `Decimal` references across 301 fixed-seed cases (147,964 numerical checks, 276/276 exact ranks, 47 property invariants) alongside 58 automated Blood tests on both VM and native engines.
3. **Cross-platform CI & remote tag verification:** Verified on both `ubuntu-24.04` and `windows-2022` GitHub Actions runners with explicit PowerShell exit-code checks and real remote `v0.1.0` tag installation tests.
4. **Focused scope & zero runtime deps:** Pure Blood implementation with typed errors, documented mathematical specifications (`docs/algorithms/`), and verifiable citations rather than a broad monolithic ML framework.
5. **Presentation lessons from peers:** Clean visual proof (like `docs/assets/overview.svg`), bit-level cross-language verification, and reproducible browser/static demos (planned for later stages) communicate value faster than text-only descriptions.
