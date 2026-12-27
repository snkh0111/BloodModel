# Public Research Reporting Tools

Self-contained scripts for validating the whitelisted public summary data under [`docs/research/data/`](../../../docs/research/data/) and deterministically regenerating all research figures under [`docs/research/figures/`](../../../docs/research/figures/).

No private directories, raw benchmark logs, or machine-specific paths are required.

## Usage

```sh
# 1. Validate schema, numeric invariants, CI bounds, and privacy hygiene
python3 benchmarks/cross-language/reporting/validate_public_data.py

# 2. Regenerate all 10 publication figures (SVG + PNG)
python3 benchmarks/cross-language/reporting/generate_figures.py

# 3. Reproduce into an isolated output directory (does not modify repo files)
python3 benchmarks/cross-language/reporting/generate_figures.py --out-dir /tmp/bloodmodel-figs
```

## Dependencies

- `validate_public_data.py`: Python 3.11+ standard library (`jsonschema` is used automatically when installed for Draft 2020-12 schema validation).
- `generate_figures.py`: Python 3.11+ with `matplotlib` and `numpy`.

All SVG files are generated with deterministic timestamps/salt (`svg.hashsalt`) and stripped of creator/local-path metadata.
