# BloodModel M7A Stage Report — Release Candidate Audit

## 1. Stage Name and Goal

- **Stage**: M7A — Release Candidate Audit (`v0.1.0`)
- **Stage Split**: Per M6 human technical review, original M7 was split into **M7A** (Release Candidate Audit) and **M7B** (Official `v0.1.0` Release).
- **Stage-Gate Status**: `REVIEW_PENDING` — M7B is **not** authorized. No Git tags or GitHub Releases were created.
- **Release Candidate Commit SHA**: `6bd375987b666ab15a4337a6456afe52de149020`
- **RC GitHub Actions Run**: `51791936957` (`linux` 40s PASS, `windows` 1m43s PASS) — https://github.com/snkh0111/BloodModel/actions/runs/51791936957
- **Post-RC Delta**: Only `HANDOFF.md` and `docs/reports/M7A.md` change after `6bd375987b666ab15a4337a6456afe52de149020`. Zero code, manifest, workflow, example, benchmark, or validation changes occur after RC verification.

## 2. M6 Review Finding Fix: Windows CI Exit-Code Reliability

### Root Cause
In `.github/workflows/ci.yml`, Windows `shell: pwsh` steps invoked multiple native commands sequentially without checking `$LASTEXITCODE`. Under PowerShell, an intermediate native command returning a non-zero exit code does not terminate the script if a later command succeeds and resets `$LASTEXITCODE` to `0`.

### Fix Implemented
- Added `$ErrorActionPreference = 'Stop'` and conditional `$PSNativeCommandUseErrorActionPreference = $true` to every Windows `pwsh` step.
- Wrapped every native executable call in `Invoke-Checked` (resets `$global:LASTEXITCODE = 0`, executes the command, and calls `exit $code` immediately if `$code -ne 0`), covering:
  - `choco install llvm`, `clang --version`
  - `curl.exe` download of Blood `0.0.23`, `blood --version` (install check)
  - `blood --version`, `blood check`, `blood lint`, `blood test --engine vm`, `blood test`
  - `equipment.main` (built-in & CSV), `examples/supplier/verify.py --check-blood`, `examples/sustainability/verify.py --check-blood`
  - `python validation/compare.py`
  - `blood bench ... --save ci-check`, `blood bench ... --compare ci-check`
- Added `set -euo pipefail` to all multi-command steps in the `linux` job.
- Added a dedicated `Verify PowerShell error propagation` step to the `windows` job that runs a child `pwsh` probe where an intermediate command exits `42` followed by a trailing `SHOULD_NOT_RUN` command.

### Evidence of Error Propagation
1. **Local reproduction (Windows PowerShell 5.1)**:
   - Old pattern (`cmd /c "exit 42"; cmd /c "exit 0"`): exited **`0`** (silent false-pass).
   - New `Invoke-Checked` pattern (`cmd /c "exit 42"` then `SHOULD_NOT_RUN`): exited **`42`**, printed `first command failed with exit code 42`, and did **not** run the trailing command.
   - New `Invoke-Checked` pattern with stderr warning + exit `0`: continued cleanly and exited **`0`**.
2. **Real GitHub Actions `windows-2022` `pwsh` 7.x verification**:
   - In intermediate run `51791490479`, `PSNativeCommandUseErrorActionPreference = $true` even threw `NativeCommandExitException: Program "pwsh.exe" ended with non-zero exit code: 42 (0x0000002A)` on the outer probe call itself (double defense).
   - In intermediate run `51791708515`, the probe passed and printed `Verified: Invoke-Checked stopped on exit 42 without running trailing command.`, proving `LASTEXITCODE` remained `42` until explicitly reset after the assertion.
   - After resetting `$global:LASTEXITCODE = 0` inside the probe assertion (`6bd3759`), run `51791936957` completed **all 9 Windows steps green** in `1m43s`.

## 3. Version, Link, Formula, and Hygiene Audit

- **Package versions**: All 5 `package.blood` files (`packages/mcdm`, `examples/equipment`, `examples/supplier`, `examples/sustainability`, `bench/mcdm_bench`) specify `version: "0.1.0"`. `workspace.blood` has no `version` field (standard Blood manifest).
- **Library vs. compiler version clarity**: Updated `README.md`, `README.zh-CN.md`, and `docs/releases/v0.1.0.md` to explicitly distinguish **BloodModel `v0.1.0`** from **Blood compiler `0.0.23`**.
- **CI status & Tag status wording**: Updated `README.md` / `README.zh-CN.md` to reflect `windows-2022` verified in GitHub Actions and clarify that the `v0.1.0` tag will be created and verified in M7B (removed stale M6 wording).
- **Markdown link audit**: Checked **36** relative markdown links across all `.md` files — **`0` broken links**.
- **Mathematical constant audit**: Verified all 5 IEEE-754 power-of-two literals in `packages/mcdm/entropy.blood` and `packages/mcdm/topsis.blood` match `(1023 + k) << 52` and `docs/algorithms/numerical-stability.md` (`2^800`, `2^400`, `2^-450`, `2^600`, `2^-600`). Verified 12th-order Horner polynomial coefficients match `∑ (-u)^k / ((k+2)(k+1))` for `k = 0..10`.
- **Repository hygiene audit**:
  - `TODO`/`FIXME`/`TBD`/`WIP`: **0** matches (only legitimate GitHub Issue Template `placeholder:` form attributes).
  - Secrets / tokens / private host paths: **0** matches (only standard runner path `C:\Program Files\LLVM\bin` in `ci.yml`).
  - Large files (`> 100 KB`): **0** tracked files.
  - Stray caches/temp files: **0** tracked (`.tools/`, `.blood/`, `__pycache__/`, `*.pyc`, `validation/m4_failures.json` gitignored).
  - License: `LICENSE` retains MIT License, `Copyright (c) 2026 snkh0111`.

## 4. Standalone External Project Integration (RC Commit)

Re-verified outside the main repository without copying any core source files:

- **Windows x64 (`https://github.com/snkh0111/BloodModel.git` @ `6bd375987b666ab15a4337a6456afe52de149020`, `path: "packages/mcdm"`)**:
  - `blood pkg lock`: exit `0`, `pkg: 1 verified dependencies`, pinned `blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681`
  - `blood pkg lock --offline`: exit `0`, `pkg: 1 verified dependencies`
  - `blood check`: exit `0`
  - `blood run rc_consumer.main`: exit `0`
    - `entropy_topsis`: weights `[0.43581499591742356, 0.5641850040825763]`, scores `[0.5641850040825764, 0.3529078684920941, 0.4358149959174236]`, ranks `[1, 3, 2]`
    - `topsis` equal weights `[1.0, 1.0]`: ranks `[1, 3, 1]`
    - `topsis` custom weights `[0.7, 0.3]`: scores `[0.3, 0.462444921908479, 0.7]`, ranks `[3, 2, 1]`
    - Exceptions caught: `MatrixError.NoVariation=true`, `TopsisError.InvalidWeights=true`, `MatrixError.NonFinite { row: 0, col: 0 }=true`
- **Linux `snkh`**:
  - Direct HTTPS attempt against `https://github.com/snkh0111/BloodModel.git` failed due to host network TLS termination: `GnuTLS recv error (-110): The TLS connection was non-properly terminated`.
  - Fallback local `file://` Git snapshot verification passed all 10 checks (`blood pkg lock`, `--offline`, `blood check`, `blood run`, `entropy_topsis`, custom/equal `topsis`, and all 3 exception variants), with the **exact same content hash** `blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681`.

## 5. Final Quality Audit Results (Windows x64 & Linux `snkh`)

Both local audits ran with `BLOOD_NO_VERDICT_CACHE=1`.

| Check | Windows x64 (`Blood 0.0.23`, `Clang 20.1.8`) | Linux `snkh` (`Blood 0.0.23`, `Clang 21.1.8`, `Python 3.14.4`) |
|---|---|---|
| `blood check` | PASS | PASS |
| `blood lint` | PASS (`0 lint findings`) | PASS (`0 lint findings`) |
| `blood test --engine vm` | PASS (`58/58`) | PASS (`58/58`) |
| `blood test` (native) | PASS (`58/58`) | PASS (`58/58`) |
| `test.cmd` | PASS (exit `0`) | N/A |
| `equipment.main -- validation/case.csv +-` | PASS | PASS |
| `examples/supplier/verify.py --check-blood` | PASS (`18/18` rows) | PASS (`18/18` rows) |
| `examples/sustainability/verify.py --check-blood` | PASS (`12/12` rows) | PASS (`12/12` rows) |
| `validation/compare.py` fixture | PASS (`22` checks/engine) | PASS (`22` checks/engine) |
| `validation/compare.py` M4 VM/native | PASS (`53` cases) | PASS (`53` cases) |
| `validation/compare.py` full native | PASS (`301` cases, `147,964` checks, `0` fail, `276/276` ranks, `47` property pairs, max drift `7.094e-12`) | PASS (`301` cases, `147,964` checks, `0` fail, `276/276` ranks, `47` property pairs, max drift `7.094e-12`) |
| `blood bench --compare` stability | PASS (`1167.5 ns` vs `1240.6 ns`, `3.8 MiB`) | PASS (`1380.3 ns` vs `1425.7 ns`, `2.1 MiB`) |

No performance regression was observed (`entropy_topsis_10x5` stayed at `~1.17–1.24 µs` on Windows and `~1.38–1.43 µs` on Linux).

### Precision Summary (301 cases, Blood `f64` vs. Python 80-digit `Decimal`)

- `normalized`: `78,401` checks, max abs `2.553e-16` (Win) / `2.485e-16` (Linux), max rel `2.746e-16` (2 ULP), 0 fail
- `entropy`: `2,445` checks, max abs `2.008e-16`, max rel `3.460e-16` (3 ULP), 0 fail
- `weights`: `4,643` checks, max abs `1.708e-16`, max rel `6.333e-16` (4 ULP), 0 fail
- `d_plus`: `20,821` checks, max abs `1.960e-16`, max rel `7.017e-13` (3,491 ULP, `1 - z` conditioning), 0 fail
- `d_minus`: `20,821` checks, max abs `1.500e-16`, max rel `5.823e-16` (4 ULP), 0 fail
- `scores`: `20,821` checks, max abs `2.305e-16`, max rel `4.869e-16` (4 ULP), 0 fail
- `extreme_stress`: `54,810` checks, max abs `1.960e-16`, max rel `4.573e-16` (3 ULP), 0 fail
- `error_contract`: `12` checks, 0 fail
- `property_test`: `4,604` checks, max rel `1.828e-15` (15 ULP), 0 fail

## 6. Release Notes Draft

Created `docs/releases/v0.1.0.md` covering Overview, Features, Installation (explicitly marking tag-based installation as pending M7B verification), Quick Start, Mathematical Methods, Numerical Validation, Platform Support, Known Limitations, and License (`MIT`, `Copyright (c) 2026 snkh0111`).

## 7. Open Risks and Release Recommendation

- **Known external limits**:
  - `snkh` host cannot reach GitHub over HTTPS (`GnuTLS recv error (-110)`); GitHub Actions `ubuntu-24.04` and Windows local HTTPS are unaffected.
  - Blood `0.0.23` is pre-alpha with experimental Windows support and no external `.Path` dependencies outside a workspace.
  - Untested platforms (macOS, Linux arm64) are explicitly listed as untested.
- **Recommendation**: **Ready for M7B (`v0.1.0` Official Release)** pending human review and explicit authorization to create the `v0.1.0` Git tag, publish the GitHub Release, and verify tag-based consumer installation.
