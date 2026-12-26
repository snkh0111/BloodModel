# BloodModel M8A Stage Report — Project Visibility & Ecosystem Preparation

## 1. Stage Name and Goal

- **Stage**: M8A — Project Visibility & Ecosystem Preparation
- **Status**: `REVIEW_PENDING` — M8B is **not** authorized. No external PRs, issues, comments, messages, tags, or releases were created.
- **Starting Baseline**: `7f0a04051a550419503e839c69a5d3dcf366ca8e` (`main`, clean tree, `v0.1.0` tag pinned to `45169009a8621cb0f5e6fd3a2489d9fc7e165047`).
- **Core Code Changes**: None (`packages/mcdm/`, `examples/`, `bench/`, and `validation/` untouched).

## 2. Roadmap & Governance Updates

- Updated `ROADMAP.md` to record long-term positioning, near-term priorities, deferred items (BloodModel Skill, MCP server, AI-agent-specific integrations, broad algorithm expansion without evidence), and the M8A–M8F breakdown while preserving M0–M7B history and M9+ algorithm tracks.
- Updated `AGENTS.md` to codify Stage-Gate rules, asynchronous repository-first community collaboration, and public-repository hygiene (no private traffic stats, personal info, or internal strategy docs).

## 3. Public GitHub Baseline (2026-12-26)

Public metadata queried from `https://api.github.com/repos/snkh0111/BloodModel`:

- **Stars:** `0`
- **Forks:** `0`
- **Watchers:** `0`
- **Open issues:** `0`
- **Releases:** `1` (latest: `v0.1.0`, published `2026-12-25T13:43:19Z`)
- **License:** MIT License
- **Description:** `A native mathematical modeling library for Blood, featuring entropy weighting, TOPSIS, and high-precision numerical validation.`
- **Topics (10):** `blood`, `blood-lang`, `decision-making`, `entropy-weighting`, `mathematical-modeling`, `mcdm`, `numerical-analysis`, `operations-research`, `scientific-computing`, `topsis`
- **Search visibility:** `snkh0111/BloodModel` appears in GitHub repository search for `"BloodModel"` and is the only repository returned for `"blood topsis"` / `"blood mcdm"`.
- **External directory listings:** Not yet listed in any of the 7 surveyed `awesome-blood` directories.

*(Private GitHub Traffic statistics are intentionally excluded from the public repository.)*

## 4. README & Visual Showcase Improvements

- Created `docs/assets/generate_overview_svg.py` (zero third-party dependencies, reads `validation/case.csv` and `validation/expected.json` read-only) and generated `docs/assets/overview.svg` (8,447 bytes, pure static SVG, dark card with crimson/blue data palette compatible with light and dark GitHub themes, XML-validated).
- Reorganized `README.md` and `README.zh-CN.md` above the fold:
  1. Title, language toggle, and three concise badges (CI, Latest Release, MIT License)
  2. One-sentence positioning statement
  3. Embedded `docs/assets/overview.svg` showing the 4-stage pipeline and real computed equipment-case weights/scores/ranks
  4. Verified 10-second CLI install command (`blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm`)
  5. Compact input/output example (`validation/case.csv`)
  6. Concise "Why BloodModel" summary keeping **147,964 numerical checks**, **301 validation cases**, and **58 automated tests** explicitly distinct
  7. Quick-link navigation bar while retaining all API, error handling, numerical contract, example, benchmark, and limitation details below.

## 5. Research Deliverables

- **`docs/research/blood-ecosystem.md`**: Factual snapshot (`2026-12-26`) of `anomalyco/blood` (`11,913` stars, `v0.0.23`), `anomalyco/blood-benchmarks` (`23` stars), built-in numeric packages, 7 adjacent third-party repos, and 7 `awesome-blood` directories (including fork status, licenses, submission rules, and the `hashgraph-online/awesome-blood` PR #78 double-star requirement).
- **`docs/research/benchmark-methodology.md`**: Neutral, reproducible cross-language benchmark design for M8C (`Blood` vs. pure Python, vectorized NumPy, Rust, and optional C++), covering workloads, shapes (`10×5` through `1,000,000×10`), exact IEEE-754 parity gate, warmup/sampling/bootstrap CI protocol, peak RSS, startup/compile separation, DCE prevention, and threats to validity. No M8C code implemented and no comparative numbers reported.

## 6. Files Added and Modified

**Added:**
- `docs/assets/generate_overview_svg.py`
- `docs/assets/overview.svg`
- `docs/research/blood-ecosystem.md`
- `docs/research/benchmark-methodology.md`
- `docs/reports/M8A.md`

**Modified:**
- `AGENTS.md`
- `HANDOFF.md`
- `README.md`
- `README.zh-CN.md`
- `ROADMAP.md`

## 7. Verification & Hygiene

- `python docs/assets/generate_overview_svg.py`: succeeded (`8,447` bytes).
- SVG XML well-formedness check (`xml.etree.ElementTree.parse`): passed.
- Relative Markdown link check across all `.md` files: verified prior to push.
- Public hygiene scan (secrets, private traffic data, local paths, personal preferences): verified prior to push.
- `packages/mcdm/*`, `examples/*`, `bench/*`, `validation/*`, `v0.1.0` tag, and GitHub Release: **unchanged**.
- GitHub Actions (`linux` + `windows` jobs): verified on the pushed M8A commit.

## 8. Risks & Next Proposed Stage

- **Early ecosystem churn:** Blood `0.0.23` is pre-alpha and third-party directory rules change frequently (e.g., PR #78 in `hashgraph-online/awesome-blood`). Re-verify submission guidelines immediately before any authorized M8B PR.
- **No core API changes:** All API stability and Blood `0.0.23` limitations from `v0.1.0` continue to apply.
- **Next Proposed Stage:** **M8B** (GitHub Ecosystem Integration) — awaiting explicit human review and authorization of target directories and submission texts.
