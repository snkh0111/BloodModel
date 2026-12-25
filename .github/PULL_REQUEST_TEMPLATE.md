## Summary

Briefly describe what this PR changes and which roadmap stage or issue it addresses.

## Changes

- [ ] Code changes (`packages/` / `examples/` / `bench/`)
- [ ] Tests added or updated (unit / property / edge cases)
- [ ] Cross-language Python `Decimal` validation updated (if algorithm behavior changed)
- [ ] Documentation updated (`README.md`, `README.zh-CN.md`, `docs/algorithms/`, `CHANGELOG.md`)

## Verification

Paste the exact commands run and outcomes (do not mark unrun checks as passed):

- `blood check`:
- `blood lint`:
- `blood test --engine vm`:
- `blood test`:
- `python3 validation/compare.py`:
- Examples (`equipment`, `supplier`, `sustainability`):
- Benchmarks (if applicable):

## Checklist

- [ ] No fixed golden fixtures (`validation/case.csv`, `validation/reference.py`, `validation/expected.json`) were overwritten to silence failures.
- [ ] No tolerances were relaxed or tests deleted without justification.
- [ ] No `.tools/`, `.blood/`, credentials, local paths, or temporary artifacts are committed.
- [ ] Any synthetic example data is explicitly labeled.
