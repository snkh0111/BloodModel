# BloodModel Cross-Language Scientific Benchmark Infrastructure

> **Status:** Benchmark infrastructure, cross-language numerical verification, timing harnesses, integrity auditing, and round-level statistical analysis tools are implemented. Benchmark result schema version is **`2.2.0`** (independent of BloodModel library version `v0.2.0`). Public aggregate research summaries, methodology, and 10 reproducible figures are published under [`docs/research/`](../../docs/research/README.md); historical per-round raw logs and checkpoints stay private (gitignored under `results/raw/`). Dedicated bare-metal Linux performance reproduction remains pending.

## Research Question

> **How does Blood perform in dense scientific decision-making workloads compared with pure Python, NumPy, and Rust?**

This study is strictly neutral. It does not assume Blood is faster, does not selectively exclude unfavorable regimes, and does not generalize the performance of one library implementation into universal claims about an entire programming language.

## Directory Layout

```text
benchmarks/cross-language/
├── README.md
├── requirements-validation.txt # Isolated Python dependency (jsonschema>=4.20,<5) for result validation
├── protocol/
│   ├── methodology.md          # Experimental matrix and threats to validity
│   ├── dataset-spec.md         # BMDS0001 binary format, SplitMix64 RNG, shapes, distributions
│   ├── numerical-contract.md   # Exact BloodModel v0.1.0 semantics, Track A/B, error gates
│   ├── timing-contract.md      # Measurement scopes, warmup, threads, DCE, timeout policy
│   ├── output-spec.md          # BMOUT001 lossless binary output + input-read proof spec
│   └── results-schema.json     # Strict Draft 2020-12 JSON Schema (v2.2.0)
├── impl/
│   ├── blood/                  # Native Blood runner (pinned to v0.2.0 via package.lock; historical runs used prior tags)
│   ├── python/                 # Pure Python stdlib runner (Track A & Track B)
│   ├── numpy/                  # Vectorized NumPy runner (Track A)
│   └── rust/                   # Zero-dep, zero-unsafe Cargo runner (Track A & Track B)
├── verification/
│   ├── reference_decimal.py    # Independent 80-digit Decimal reference + spot checks
│   ├── verify_parity.py        # Layers 1-2 + 6x4=24 real pipeline gate integration
│   ├── verify_large.py         # Streaming 10M-element verifier (XL/XXL/ISO3/W3)
│   └── eligibility_manifest_10m.json  # Compact per-combination admission records
├── datasets/
│   ├── generate.py             # Deterministic single-source generator (pure Python stdlib)
│   ├── manifest.json           # Registered dataset specs, memory budgets, fixture hashes
│   └── fixtures/               # Small committed fixtures + synthetic schema fixture only
├── environment/
│   ├── inspect_env.py          # Safe read-only, privacy-scrubbed environment collector
│   └── README.md               # Allowed vs. excluded fields and usage
├── harness/
│   ├── common.py               # Shared constants, BMDS0001 reader, SHA-256, schema check
│   └── validate_dataset.py     # Standalone dataset & fixture validator
├── timing/
│   ├── bench_python.py         # Pure Python in-memory timing harness (reuses impl/python)
│   ├── bench_numpy.py          # NumPy in-memory timing harness (reuses impl/numpy)
│   ├── mem_probe.py            # Separate staged Peak RSS / Peak Commit probe
│   ├── pilot_runner.py         # Auto-calibrated PILOT runner + DCE 2x + RSS checks
│   ├── formal_runner.py        # Checkpointed FORMAL timing, overhead & memory driver
│   ├── win_affinity.py         # Read-only CPU topology probe & pre-start Windows pinning
│   ├── linux_platform.py       # Linux topology/affinity, wait4 RSS & consistency helpers
│   ├── replication_runner.py   # Controlled replication driver (10M, affinity, build flags)
│   └── linux_replication_runner.py # Bare-metal Linux replication driver (10M, affinity, mem)
├── analysis/
│   ├── stats.py                # Pure-stdlib descriptive & paired round-level statistics
│   ├── replication_stats.py    # Paired geometric-mean ratio, t-CI, bootstrap & LORO stats
│   ├── audit.py                # Strict fail-closed matrix, checkpoint & config-hash auditor
│   └── run_analysis.py         # Deterministic CLI emitting audit & statistical JSON reports
├── profiling/
│   ├── blood/                  # Standalone phased TOPSIS & sorting profiler (Blood)
│   ├── rust/                   # Semantic Rust mirror for phased TOPSIS & sorting profiling
│   ├── min_repro/              # Minimal zero-dep index sort_by reproduction (Blood & Rust)
│   ├── sorting/                # Controlled dual-version indirect sorting study harness & audit tools
│   │   └── minimal/            # Zero-dep standalone Blood repro (sort_by / sort_unstable_by / sort_by_key)
│   ├── gen_scores.py           # Deterministic BMSCR001 f64 input generator & extractor
│   └── run_profiling.py        # Interleaved P1/P2/P3/P5 profiling orchestrator
├── reporting/                  # Public data exporters, validators & deterministic figure generators
└── tests/
    ├── test_infrastructure.py  # 32 unit, gate, property & timing smoke tests
    ├── test_analysis.py        # 9 synthetic stats, audit, CRLF/LF & redaction tests
    ├── test_audit_hardening.py # 26 negative matrix, checkpoint & missing-evidence tests
    ├── test_replication.py     # 9 synthetic affinity, condition-audit & paired-stats tests
    ├── test_linux_platform.py  # 10 synthetic Linux topology, wait4 RSS & consistency tests
    └── test_profiling.py       # 4 synthetic score-generator & non-chaining tie tests
```

Generated large matrices (`datasets/generated/`), raw benchmark run logs (`results/raw/`), and local environment snapshots (`environment/*.local.json`) are excluded by `.gitignore` and must never be committed.

## Quick Verification

`datasets/generate.py` uses pure Python stdlib only. Result validation strictly requires `jsonschema` (Draft 2020-12) installed in an isolated environment—silent downgrade is prohibited.

```sh
python3 -m venv .venv-bench
.venv-bench/bin/pip install -r benchmarks/cross-language/requirements-validation.txt
.venv-bench/bin/python benchmarks/cross-language/datasets/generate.py --verify-fixtures
.venv-bench/bin/python benchmarks/cross-language/harness/validate_dataset.py --fixtures-only
.venv-bench/bin/python benchmarks/cross-language/environment/inspect_env.py
.venv-bench/bin/python -m unittest discover -s benchmarks/cross-language/tests -v
```

*(Note: This directory is independent of the existing single-language `bench/mcdm_bench/` package, which remains unchanged.)*
