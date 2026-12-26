# BloodModel M8B Stage Report — GitHub Ecosystem Integration

## 1. Stage Name and Goal

- **Stage**: M8B — GitHub Ecosystem Integration
- **Status**: `REVIEW_PENDING` — M8C is **not** authorized.
- **Starting Baseline**: `44be0211b5063a860d79981c90db0acbcd48cb4e` (`main`, clean tree, `v0.1.0` tag pinned to `45169009a8621cb0f5e6fd3a2489d9fc7e165047`).
- **Authorized Scope**: Only the four explicitly approved directories (`ExtraBinoss/awesome-blood`, `neiii/awesome-blood`, `Ucok23/awesome-blood`, `monikalnbo/awesome-blood`), plus changing `README.md` heading `Install in 10 Seconds` to `Quick Installation`.
- **Policy**: The project prioritizes asynchronous, repository-first community engagement. No real-time communities, private outreach, auto-starring, or unauthorized repositories were touched.
- **Core Code Changes**: None (`packages/mcdm/`, `examples/`, `bench/`, `validation/`, `.github/`, tags, and releases untouched).

## 2. Directory Eligibility Re-Audit & Submission Summary

All four target repositories were freshly cloned and re-audited on `2026-12-26` before any submission (checking `README.md`, `CONTRIBUTING.md`, issue/PR templates, CI workflows, recent merged/open PRs, and existing entries for `BloodModel`/`snkh0111`).

| Directory | Method | Link | Automated Checks | Status | Pending Action |
| --- | --- | --- | --- | --- | --- |
| `ExtraBinoss/awesome-blood` | Issue (`submit.yml`) | [`#59`](https://github.com/ExtraBinoss/awesome-blood/issues/59) | N/A (Issue) | `OPEN` (`SUBMITTED`) | Wait for maintainer review and Blood Watch ingestion |
| `neiii/awesome-blood` | PR (`projects.json`) | [`#71`](https://github.com/neiii/awesome-blood/pull/71) | `Validate` run [`51893110095`](https://github.com/neiii/awesome-blood/actions/runs/51893110095) (`action_required`) | `OPEN` (`CI_PENDING`) | Wait for maintainer to approve CI run and review PR |
| `Ucok23/awesome-blood` | PR (`README.md`) | [`#31`](https://github.com/Ucok23/awesome-blood/pull/31) | `Lint` run [`51893121171`](https://github.com/Ucok23/awesome-blood/actions/runs/51893121171) (`action_required`) | `OPEN` (`CI_PENDING`) | Wait for maintainer to approve CI run and review PR |
| `monikalnbo/awesome-blood` | None (already listed) | [`index.yaml` (`d4774f6`)](https://github.com/monikalnbo/awesome-blood/blob/d4774f65d0ae98d50e01734f385a0d732ba2676f/index.yaml) | N/A | `ALREADY_LISTED` (`SKIPPED`) | Auto-synced via `github-topic:blood-lang`; no action needed |

> **Important distinction**: Only `monikalnbo/awesome-blood` is currently listed (`ALREADY_LISTED`). The other three directories are `OPEN` submissions awaiting maintainer action; none are reported as merged or listed.

## 3. Submission Details

### 3.1 `ExtraBinoss/awesome-blood` — Issue `#59`

- **URL**: `https://github.com/ExtraBinoss/awesome-blood/issues/59`
- **Created**: `2026-12-26T03:53:26Z`
- **Title**: `[Submission] BloodModel`
- **Category**: `Libraries`
- **Rationale for Issue over PR**: `CONTRIBUTING.md` accepts either the `submit.yml` issue form or a PR. `site/tools/catalog.py` validates every `README.md` project line against a strict LOC format paired with `BLOOD_LOC.md`; using the maintainer-recommended issue form lets Blood Watch ingest and count LOC cleanly without violating generated catalog checks.
- **Note on labels**: First-time contributors cannot attach the `submission` label directly on issue creation (`labels: []`); maintainers triage labels on review.

### 3.2 `neiii/awesome-blood` — PR `#71`

- **URL**: `https://github.com/neiii/awesome-blood/pull/71`
- **Head**: `snkh0111:add-bloodmodel` (`1c10a81afe22dfe0593457833cf077533bacdb3f`) → `main`
- **Created**: `2026-12-26T03:53:32Z`
- **Files changed**: `projects.json` (`+6 / -0`), generated `README.md` untouched as required
- **Category & sort position**: `Libraries`, inserted alphabetically between `bloodgraph` and `BloodRDP` following the 4-tuple sort order in `src/sort.rs`
- **Entry**:
  ```json
  {
    "name": "BloodModel",
    "category": "Libraries",
    "url": "https://github.com/snkh0111/BloodModel",
    "description": "Native Blood library for multi-criteria decision making with min-max normalization, Shannon entropy weighting, and TOPSIS, verified against high-precision Python Decimal references."
  }
  ```
- **Validation disclosure**: Local `cargo run --quiet -- sort` timed out compiling on Windows; JSON schema compliance and exact 4-tuple sort order were checked via Python against `projects.schema.json` and `src/sort.rs`, and this is transparently disclosed in the PR checklist. The upstream `Validate` workflow (`51893110095`) awaits maintainer approval (`conclusion: action_required`, standard GitHub first-time contributor gate).

### 3.3 `Ucok23/awesome-blood` — PR `#31`

- **URL**: `https://github.com/Ucok23/awesome-blood/pull/31`
- **Head**: `snkh0111:add-bloodmodel` (`373d8f21c498d26887560b010cb7b50abbda35c9`) → `main`
- **Created**: `2026-12-26T03:53:38Z`
- **Files changed**: `README.md` (`+1 / -0`)
- **Section & sort position**: `## Community Libraries & Frameworks`, inserted alphabetically between `blood-woff` and `bloodrdp`
- **Entry**:
  ```markdown
  - [BloodModel](https://github.com/snkh0111/BloodModel) - Native Blood library for entropy weighting, TOPSIS, and multi-criteria decision making, verified against Python Decimal.
  ```
- **CI status**: Upstream `Lint` workflow (`51893121171`) awaits maintainer approval (`conclusion: action_required`). Note that this repository had `0` merged PRs and 10+ open PRs at audit time, so review latency may be slow.

### 3.4 `monikalnbo/awesome-blood` — `ALREADY_LISTED`

- **Latest commit checked**: `d4774f65d0ae98d50e01734f385a0d732ba2676f` (`2026-12-26T02:11:50Z`)
- **Existing entry**: Automatically indexed via `github-topic:blood-lang` in `index.yaml` (category `standard-library-extensions`), `README.md`, and `README.zh-CN.md` (with `stars: 0` at snapshot time).
- **Action taken**: Skipped — no PR or Issue opened to avoid duplicates.

## 4. M8A Review Item & Submission Hygiene Fixes

- **README heading update**: Changed `## Install in 10 Seconds` to `## Quick Installation` in `README.md` (line 13). Verified `README.zh-CN.md` already uses `## 快速安装`. Mobile SVG layout refinement remains deferred to M8D/M8E.
- **Submission body truncation fix**: During post-submission verification, all three newly created bodies (`#59`, `#71`, `#31`) were found to have been truncated at the first newline by inline PowerShell quoting. All three were updated via UTF-8 `--body-file` and re-read from the GitHub API to confirm full, template-compliant bodies.
- **Fork clone safety**: `gh repo fork --clone` collided on the shared basename `awesome-blood`; work clones were wiped and re-cloned by explicit fork URLs (`awesome-blood.git`, `awesome-blood-1.git`, `awesome-blood-2.git`) with sentinel file checks before committing.

## 5. Verification Performed on `BloodModel`

- `git diff --stat -- packages/ examples/ bench/ validation/ .github/`: empty (zero core, example, benchmark, validation, or workflow modifications).
- `v0.1.0` tag verified unchanged (`45169009a8621cb0f5e6fd3a2489d9fc7e165047`).
- Relative Markdown link check and public-repository hygiene scan performed before commit (results reported in the stage handoff summary).
- GitHub Actions CI (`linux` + `windows`) verified green on the final pushed `main` commit.

## 6. Files Modified and Added in `BloodModel`

- Modified: `README.md`, `ROADMAP.md`, `HANDOFF.md`
- Added: `docs/reports/M8B.md`

## 7. Known Limitations & Next Steps

- External PRs and issues remain outside our merge control; we do not nudge maintainers or submit duplicate entries. Re-check statuses passively during later stage reviews (e.g., M8F).
- `neiii#71` and `Ucok23#31` cannot show green CI until upstream maintainers approve the first-time contributor workflow runs.
- Directories outside the four approved targets (including `hashgraph-online/awesome-blood`, which has a double-star requirement) were intentionally not contacted.
- **Next proposed stage (not authorized)**: M8C — Cross-Language Scientific Benchmark implementation following `docs/research/benchmark-methodology.md`.
