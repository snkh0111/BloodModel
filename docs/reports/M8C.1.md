# BloodModel M8C.1 Stage Report — Reproducible Benchmark Infrastructure

## 1. Stage Name and Goal

- **Stage**: M8C.1 — Benchmark Infrastructure & Dataset Specification
- **Status**: `REVIEW_PENDING` — M8C.2, M8C.3, and M8C.4 are **not** authorized.
- **Starting Baseline**: `a13a514cb45527eac33dd7fc1f8d3b1a6b9312a4` (`main`, clean tree, `v0.1.0` tag pinned to `45169009a8621cb0f5e6fd3a2489d9fc7e165047`).
- **Research Question**: *How does Blood perform in dense scientific decision-making workloads compared with pure Python, NumPy, and Rust?*
- **Scope Integrity**: No core `packages/mcdm/` algorithm changes, no threshold changes, no changes to `validation/{case.csv,reference.py,expected.json}` or `bench/mcdm_bench/`, no Rust/NumPy benchmark implementations, no formal performance runs, no tags, and no releases.

## 2. Directory Structure Created

```text
benchmarks/cross-language/
├── README.md
├── protocol/
│   ├── methodology.md
│   ├── dataset-spec.md
│   ├── numerical-contract.md
│   ├── timing-contract.md
│   └── results-schema.json
├── datasets/
│   ├── generate.py
│   ├── manifest.json
│   └── fixtures/
│       ├── xs_10x5_uniform.bmb
│       ├── xs_10x5_uniform.csv
│       ├── xs_10x5_near_uniform.bmb
│       ├── xs_10x5_partial_constant_cols.bmb
│       ├── xs_10x5_repeated_rows.bmb
│       ├── invalid_nan_value.bmb
│       ├── invalid_inf_value.bmb
│       ├── invalid_all_constant.bmb
│       ├── invalid_zero_weights.bmb
│       ├── invalid_too_few_rows.bmb
│       └── synthetic_result.fixture.json
├── environment/
│   ├── inspect_env.py
│   └── README.md
├── harness/
│   ├── common.py
│   └── validate_dataset.py
└── tests/
    └── test_infrastructure.py
```

`.gitignore` was updated to exclude `benchmarks/cross-language/datasets/generated/`, `benchmarks/cross-language/results/raw/`, and `benchmarks/cross-language/environment/*.local.json`.

## 3. Protocol & Contract Highlights

- **Unified Dataset Format (`BMDS0001`):** 48-byte little-endian header (`<8sIIQQQQ`) followed by 8-byte-aligned contiguous row-major `values` (`f64` LE), `weights` (`f64` LE), and `directions` (`u8`: `0` = Benefit, `1` = Cost). Full-file and values-payload SHA-256 hashes recorded in `manifest.json`.
- **Single-Source Deterministic PRNG:** Pure-Python stdlib `SplitMix64` (`splitmix64-v1`) with base seed `20261226` and exact dyadic uniform conversion `(u64 >> 11) * 2^-53`. Transcendental distributions (`normal`, `log_normal`, `correlated_criteria`) note potential 1-ULP `libm` differences across OSes, mitigated by reading the same physical `.bmb` file pinned by SHA-256.
- **Matrix Shapes:** Size sweep `XS (10×5)`, `S (100×10)`, `M (1,000×20)`, `L (10,000×50)`, `XL (100,000×100)`, `XXL (1,000,000×10)`; wide sweep `W1 (100×1,000)`, `W2 (1,000×1,000)`, `W3 (1,000×10,000)`; and an iso-element `10M`-entry (`76.29 MiB` raw `values`) paired set `XXL`, `XL`, `ISO3 (10,000×1,000)`, `W3`.
- **Distributions (10 + invalid boundary):** `uniform`, `normal`, `log_normal`, `mixed_benefit_cost`, `correlated_criteria` (`performance`); `near_uniform`, `sparse_zero`, `repeated_rows`, `high_dynamic_range`, `partial_constant_cols` (`numerical_stress`); plus 5 separate `invalid_boundary` fixtures never mixed into throughput rankings.
- **Numerical Equivalence Contract (`numerical-contract.md`):** Pinned verbatim to BloodModel `v0.1.0` (`packages/mcdm/{matrix,entropy,topsis}.blood`), distinguishing **Track A** (mathematically equivalent, idiomatic) and **Track B** (numerically matched stabilization strategies). Reuses the existing `|a - b| <= 1e-12 + 1e-10 * |b|` gate plus absolute/relative error, ULP distance, weight sum error, non-finite count, constant-column mask match, exact rank match, and stratified full-column/full-row `Decimal` spot checks for large scales.
- **Timing Contract (`timing-contract.md`):** Strictly separates `compile`, `startup`, `runtime_init`, `dataset_load`, `validation`, `core_kernel`, `end_to_end`, and `serialization`. Raw units are nanoseconds (`raw_timing_ns`); single-threaded primary matrix (`threads = 1`); post-loop FNV-1a checksum DCE prevention; warmup/repetition minimums; Peak RSS measured separately; no cross-host absolute timing rankings; GitHub Actions treated as smoke-test only.
- **Results Schema (`results-schema.json`):** JSON Schema Draft 2020-12 with strict `additionalProperties: false`, mandatory `is_synthetic_fixture` flag, and a clearly marked `synthetic_result.fixture.json` (contains zero real benchmark numbers).

## 4. Privacy-Safe Environment Inspection & Tooling Fix

- `environment/inspect_env.py` (renamed from `inspect.py` during testing so direct CLI execution never shadows Python's stdlib `inspect` module) collects only CPU model, core/thread counts, total RAM bytes, OS family/release/arch, toolchain versions, and thread-limit env vars. Usernames, home directories, hostnames, IP/MAC addresses, serial numbers, hardware UUIDs, SSH configs, tokens, and private paths are strictly excluded.
- **Observed platforms (sanitized summary):**
  - **Windows 11 AMD64 (32 logical threads, ~31.8 GiB RAM, `physical_cores: null` unavailable via stdlib):** Blood `0.0.23 (#5451f8f8, store vintage #ce5d0f30)`, Clang `20.1.8`, Python `3.13.5`, NumPy `2.4.4`, `jsonschema` `4.26.0`, Rust/Cargo `1.97.1`.
  - **Linux x86_64 (`7.0.0-48-generic`, 4 physical / 8 logical cores, Intel i5-1155G7, ~14.9 GiB RAM):** Clang `21.1.8`, Python `3.14.4`, NumPy `2.3.5`, `jsonschema` `4.19.2`; `blood`, `rustc`, and `cargo` not present on default PATH.

## 5. Self-Test & Cross-Platform Verification

- **Windows:**
  - `generate.py --verify-fixtures`: passed (`4` valid + `5` invalid exact SHA-256 match).
  - `validate_dataset.py --fixtures-only`: passed (manifest, fixtures, synthetic result schema).
  - `unittest discover -s benchmarks/cross-language/tests -v`: `11/11` passed (`1.074 s`).
  - Temp `L (10,000 × 50)` `uniform` smoke: `4,000,498` bytes, `0.247 s`, SHA-256 `82bc49e8cbeca42b552e33b3c8b0321555526e649ceb3ae809039a28f56ec838`.
- **Linux:**
  - `generate.py --verify-fixtures`: passed (`4` valid + `5` invalid exact SHA-256 match).
  - `validate_dataset.py --fixtures-only`: passed.
  - `unittest discover -s benchmarks/cross-language/tests -v`: `11/11` passed (`0.145 s`).
  - Temp `L (10,000 × 50)` `uniform` smoke: `4,000,498` bytes, `0.251 s`, exact matching SHA-256 `82bc49e8cbeca42b552e33b3c8b0321555526e649ceb3ae809039a28f56ec838`.
- **GitHub Actions CI:** Added non-destructive verification steps (`--verify-fixtures`, `--fixtures-only`, `unittest`) to both `linux` and `windows` jobs in `.github/workflows/ci.yml`.

## 6. Read-Only M8B External Submission Status Check (`2026-12-26`)

No changes since M8B completion:
- `ExtraBinoss/awesome-blood#59`: `OPEN`, 0 comments, 0 labels
- `neiii/awesome-blood#71`: `OPEN`, `merged: false`, `Validate` run `51893110095` (`action_required`)
- `Ucok23/awesome-blood#31`: `OPEN`, `merged: false`, `Lint` run `51893121171` (`action_required`)
- `monikalnbo/awesome-blood`: still at `d4774f65d0ae98d50e01734f385a0d732ba2676f` (`ALREADY_LISTED`)

No comments, nudges, or new external submissions were made.

## 7. Files Modified and Added

- Modified: `.gitignore`, `.github/workflows/ci.yml`, `ROADMAP.md`, `HANDOFF.md`, `docs/research/benchmark-methodology.md`
- Added: `benchmarks/cross-language/**` (README, 5 protocol files, `generate.py`, `manifest.json`, 11 tiny fixtures, `inspect_env.py` + README, `common.py`, `validate_dataset.py`, `test_infrastructure.py`), `docs/reports/M8C.1.md`

## 8. Risks & Next Proposed Stage

- `10M`-element shapes (`76.29 MiB` raw) may push Peak RSS toward ~1 GiB in vectorized NumPy and run slowly in pure Python; M8C.3 should define a hard per-workload timeout and skip pure Python on `10M`-element shapes if runtime becomes impractical (disclosing the skip explicitly).
- `physical_cores` is `null` on Windows stdlib inspection; M8C.3 can optionally document it manually when publishing host specs.
- **Next proposed stage (not authorized):** M8C.2 — Cross-Language Implementations & Numerical Parity.
