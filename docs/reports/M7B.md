# BloodModel M7B Stage Report — Official v0.1.0 Release

## 1. Release Summary

- **Stage**: M7B — Official `v0.1.0` Release
- **Status**: `REVIEW_PENDING` (M8 **not** authorized)
- **Release Title**: `BloodModel v0.1.0`
- **Release URL**: https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0
- **Tag URL**: https://github.com/snkh0111/BloodModel/tree/v0.1.0
- **Published At**: `2026-12-25T13:43:19Z` (`2026-12-25`)
- **Flags**: `isDraft: false`, `isPrerelease: false`, `Latest Release: true`
- **License**: MIT License, `Copyright (c) 2026 snkh0111` (human-confirmed)
- **Version Relationship**: BloodModel `v0.1.0` / Blood compiler `0.0.23`

## 2. Commit & Tag Lineage

- **M7A Audited `RC_SHA`**: `6bd375987b666ab15a4337a6456afe52de149020`
- **M7A `FINAL_SHA`**: `e94657e9c7945c7b86fa948235e8b05a0bbdba09`
- **`RELEASE_SHA` (`v0.1.0` target)**: `45169009a8621cb0f5e6fd3a2489d9fc7e165047`
- **Annotated Tag Object SHA (`refs/tags/v0.1.0`)**: `032c96c8f99daabfeaffee76573053867450cd68`
- **Tag Dereferenced Commit SHA (`refs/tags/v0.1.0^{}`)**: `45169009a8621cb0f5e6fd3a2489d9fc7e165047`
- **Tag Message**: `BloodModel v0.1.0 — Initial release`
- **Core Diff Check**: `git diff 6bd375987b666ab15a4337a6456afe52de149020..45169009a8621cb0f5e6fd3a2489d9fc7e165047 -- packages/ examples/ bench/ validation/` returned **empty** (zero changes to library code, examples, benchmarks, or validation suite).
- **Post-release Docs Commit (`FINAL_MAIN_SHA`)**: Touches only `ROADMAP.md`, `HANDOFF.md`, and `docs/reports/M7B.md`. The published `v0.1.0` tag remains permanently pinned to `45169009a8621cb0f5e6fd3a2489d9fc7e165047`.

## 3. Changes Made in M7B

- Finalized `docs/releases/v0.1.0.md` into formal English release notes (removed draft label, internal stage labels, and SHA placeholders; added `Highlights`, `API Stability`, complete runnable `Quick Start`, and explicit `BloodModel v0.1.0` / `Blood compiler 0.0.23` version distinction).
- Updated `README.md` and `README.zh-CN.md` with Latest Release badge, tag-based installation commands (`blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm` and `.Git { tag: "v0.1.0", path: "packages/mcdm" }`), and early API stability notice.
- Updated `CHANGELOG.md` heading to `## [v0.1.0] - 2026-12-25`.
- Added conditional `tag-install-linux` job in `.github/workflows/ci.yml` (runs on `refs/tags/v*` pushes without checking out the repository, verifying both CLI and manifest remote tag installation on `ubuntu-24.04`).
- Created and pushed annotated tag `v0.1.0`, verified tag installation on Windows and Linux, published GitHub Release `BloodModel v0.1.0`, and updated repository Description and Topics.

## 4. Verification Distinction & Evidence

Per release audit policy, each verification layer is recorded separately:

1. **Repository self-tests (`linux` & `windows` jobs)**:
   - `RELEASE_SHA` run `51793724077`: `linux` (47s) PASS, `windows` (1m46s) PASS, `tag-install-linux` skipped (branch push). https://github.com/snkh0111/BloodModel/actions/runs/51793724077
   - `v0.1.0` tag run `51793988023`: `tag-install-linux` (17s) PASS, `linux` (43s) PASS, `windows` (1m23s) PASS. https://github.com/snkh0111/BloodModel/actions/runs/51793988023
   - Covers `blood check`, `blood lint` (0 findings), VM 58/58, native 58/58, `equipment` / `supplier` / `sustainability` examples + Decimal checks, full `validation/compare.py` (301 cases, 147,964 checks, 0 fail, 276/276 ranks, 47 property pairs), benchmark checksum stability, and Windows PowerShell error-propagation self-test.
2. **Real remote GitHub `v0.1.0` tag installation (outside repository, zero source copying)**:
   - **Windows x64** (local host, outside repo):
     - CLI: `blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm` → `pkg: added mcdm`, `+ mcdm 0.1.0 (45169009a862)`, `blood pkg lock`, `--offline`, `blood check`, `blood run my_app.main` all exit `0`.
     - Manifest: explicit `.Git { url: "https://github.com/snkh0111/BloodModel.git", tag: "v0.1.0", path: "packages/mcdm" }` → all commands exit `0`.
   - **Linux `ubuntu-24.04`** (GitHub Actions job `tag-install-linux`, ID `160121641356`, no repository checkout):
     - CLI and manifest consumers both resolved `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`, locked, offline-locked, checked, and executed cleanly (`LINUX TAG CLI CONSUMER OK`, `LINUX TAG MANIFEST CONSUMER OK`).
   - **Verified lockfile digest on both platforms**:
     - `url: "https://github.com/snkh0111/BloodModel.git"`
     - `version: "0.1.0"`
     - `ref: "refs/tags/v0.1.0"`
     - `commit: "45169009a8621cb0f5e6fd3a2489d9fc7e165047"`
     - `hash: "blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681"`
     - `path: "packages/mcdm"`
   - **Verified equipment case output**:
     - Equal weights ranks: `[1, 3, 1]`
     - Entropy weights: `[0.43581499591742356, 0.5641850040825763]`
     - Scores: `[0.5641850040825764, 0.3529078684920941, 0.4358149959174236]`
     - Final ranks: `[1, 3, 2]`
     - Custom weights `[0.7, 0.3]` ranks: `[3, 2, 1]`
     - Errors caught: `MatrixError.NoVariation=true`, `TopsisError.InvalidWeights=true`
3. **Prior local Git snapshot verification** (M7A, `snkh` Linux host where GitHub HTTPS returns `GnuTLS recv error (-110)`): verified identical `blake3` digest via local `file://` snapshot; not used as a substitute for remote tag verification in M7B.

## 5. GitHub Release & Repository Metadata

- **Release page**: HTTP `200` (`https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0`)
- **Tag page**: HTTP `200` (`https://github.com/snkh0111/BloodModel/tree/v0.1.0`)
- **Source TAR.GZ**: HTTP `200` (`https://github.com/snkh0111/BloodModel/archive/refs/tags/v0.1.0.tar.gz`)
- **Source ZIP**: HTTP `200` (`https://github.com/snkh0111/BloodModel/archive/refs/tags/v0.1.0.zip`)
- **Uploaded binaries**: None (source-only library release).
- **Description**: `A native mathematical modeling library for Blood, featuring entropy weighting, TOPSIS, and high-precision numerical validation.`
- **Topics**: `blood`, `blood-lang`, `decision-making`, `entropy-weighting`, `mathematical-modeling`, `mcdm`, `numerical-analysis`, `operations-research`, `scientific-computing`, `topsis`.

## 6. Issues Encountered & Known Limitations

- No blocking issues occurred during M7B.
- Known limitations carried forward: Blood `0.0.23` pre-alpha status (experimental Windows support), no external `.Path` dependencies outside a workspace, macOS / Linux arm64 untested, `snkh` host TLS issue connecting directly to GitHub HTTPS, and early-development API stability notice before `v1.0.0`.

## 7. Next Proposed Stage

- **M8**: Ecosystem integration & community building (Blood ecosystem survey, Awesome Blood evaluation, feedback channels, showcase materials). **Not authorized yet** — stopped per Stage-Gate rules.
