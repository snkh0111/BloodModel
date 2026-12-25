# Contributing to BloodModel

Thank you for your interest in contributing to BloodModel. This project prioritizes mathematical rigor, numerical stability, reproducibility, and clear engineering over feature count.

## Development Setup

Requirements:

- [Blood](https://github.com/anomalyco/blood) `0.0.23`
- Clang `16+` (for native builds and tests)
- Python `3.11+` (only for cross-language `Decimal` validation scripts)

Clone the repository and run the full check:

```sh
git clone https://github.com/snkh0111/BloodModel.git
cd BloodModel
blood check
blood lint
blood test --engine vm
blood test
python3 validation/compare.py
```

On Windows PowerShell with a local `.tools` toolchain configured:

```powershell
. .\env.ps1
.\test.cmd
python validation/compare.py
```

## Contribution Standards

Every new algorithm or significant mathematical change must include:

1. Exact mathematical definition and citation of verifiable academic references (no fabricated DOIs or papers).
2. Native Blood implementation with zero unnecessary external dependencies.
3. Explicit input/output types, typed error enums, and zero-based error coordinates where applicable.
4. Boundary-condition handling and documented numerical stability strategy.
5. Time and space complexity notes.
6. Unit tests, property tests, and edge-case tests in `*_tests.blood`.
7. Independent high-precision reference comparison (e.g., Python `Decimal` in `validation/`).
8. Reproducible example (synthetic data must be clearly labeled).
9. Updated documentation (`docs/algorithms/`, `README.md`, `README.zh-CN.md`, and `CHANGELOG.md`).
10. Benchmarks when performance-sensitive paths change.

## Code and Pull Request Guidelines

- Do not alter fixed golden fixtures (`validation/case.csv`, `validation/reference.py`, `validation/expected.json`) to make failing tests pass.
- Do not relax existing numerical tolerances or delete failing tests without an explicit mathematical justification.
- Do not commit toolchains (`.tools/`), build caches (`.blood/`), credentials, local absolute paths, or temporary outputs.
- Keep pull requests focused on a single concern and describe verification commands and exact results (VM, native, and cross-language).
- Use clear [Conventional Commits](https://www.conventionalcommits.org/) messages (e.g., `feat:`, `fix:`, `docs:`, `test:`, `ci:`).

## Reporting Bugs

Please open an issue using the bug report template and include:

- Blood version (`blood --version`), OS, CPU architecture, and Clang version
- Minimal reproducible input matrix, directions, and weights (or failing seed)
- Expected vs. actual output or error variant
- Whether the issue reproduces under `--engine vm`, native, or both

## Scope

BloodModel follows a staged roadmap (see [ROADMAP.md](ROADMAP.md)). Before opening a large feature PR for a new algorithm family, please open an algorithm proposal issue to align on mathematical definitions, variants, and API design.
