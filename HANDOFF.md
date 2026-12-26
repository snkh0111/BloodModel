# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8C.1R
- **Approved Scope**: M8C.1R only（Benchmark Infrastructure Audit Fixes：修复 `jsonschema` 静默降级、升级 Benchmark Result Schema 至 `v2.0.0`、补充覆盖度与执行/验证状态模型、跨字段一致性检查、同步人工评审实验决策与 DCE/校验和说明、扩展回归测试与 CI 隔离依赖；禁止进入 M8C.2）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C.2（Cross-Language Implementations & Numerical Parity）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 已通过评审的关键实验决策（M8C.1R 同步）

- **M8C.2 实现范围**：Blood、Pure Python、NumPy、Rust（**暂不纳入 C++**，保留为后续可选扩展）。
- **测试平台角色**：Windows 本机为 M8C.3 首轮完整研究平台；Linux `snkh` 为后续独立复现平台；GitHub Actions 仅作功能/精度/小规模 smoke 验证，严禁跨物理主机拼接绝对耗时排名。
- **超时策略（初始值，预实验后可统一调整并在正式实验前冻结）**：`XS`/`S`/`M` `30 s`；`L`/`W1`/`W2` `60 s`；`10M` 元素矩阵 `120 s`。超时须记录 `execution_status: "TIMEOUT"`、`timeout_limit_ns` 与 `elapsed_ns`，且 `raw_timing_ns: null`、`result_checksum: null`。
- **校验和语义**：FNV-1a 仅用于同一实现重复执行确定性检查（`same_implementation_determinism_only`），禁止要求不同语言浮点结果二进制校验和相同。
- 协作方式：The project prioritizes asynchronous, repository-first community engagement. 所有外部 PR、Issue、评论、发帖均须对应明确授权。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（未移动）
- **M8C.1 已评审终点 SHA**: `d95b17171021344430011e4145b20c82e254705b`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23` / Benchmark Result Schema **`v2.0.0`**

## Completed Work（M8C.1R）

- **修复静默降级**：移除 `common.validate_result_record` 的缺失依赖降级路径；新增 `MissingValidationDependencyError` 与隔离依赖清单 `benchmarks/cross-language/requirements-validation.txt`（`jsonschema>=4.20,<5`）；保留 BloodModel 核心库与 `datasets/generate.py` 零外部依赖。
- **Schema `v2.0.0`（Draft 2020-12）**：
  - `accuracy_metrics` 新增 `reference_method`、`reference_precision`、`coverage`（含 `target`、`checked_count`、`total_count`、`checked_indices`、`checked_rows`、`checked_columns`、`by_object`）。
  - 拆分 `execution_status`（`PASS`/`FAIL`/`SKIPPED`/`TIMEOUT`/`OUT_OF_MEMORY`/`UNSUPPORTED`/`SYNTHETIC`）与 `validation_status`（`PASS`/`FAIL`/`NOT_APPLICABLE`/`SKIPPED`/`SYNTHETIC`），增加 `allOf` + `if/then/else` 条件约束。
  - 增加 `parse_constant` 拒绝 `NaN`/`Infinity`/`-Infinity`、递归非有限值检查、严格 `bool`-as-`int` 守卫、跨字段工作负载/测量范围/抽查覆盖检查与 `is_eligible_for_ranking`。
- **更新协议与夹具**：同步 `benchmarks/cross-language/protocol/{results-schema.json, numerical-contract.md, timing-contract.md, methodology.md}`、`README.md` 及 `synthetic_result.fixture.json`（`v2.0.0`）。
- **回归测试与 CI**：保留原 11 项并新增 9 项回归测试（共 **20/20** 通过）；`.github/workflows/ci.yml` 在 Linux 与 Windows 创建隔离 `venv` 安装 `requirements-validation.txt` 后执行全部验证。
- **阶段报告**：详见 [`docs/reports/M8C.1R.md`](docs/reports/M8C.1R.md)。

## Known Limitations & Pending Decisions

- `results-schema.json` 从 `1.0.0` 升级至不兼容的 `2.0.0`（仅属 Benchmark 协议，无真实历史结果需要迁移）。
- Linux `snkh` 默认 `PATH` 尚无 `blood` / `rustc` / `cargo`，留待后续在获批阶段按隔离方式配置。
- 尚未编写任何跨语言实现，未开展正式性能测量。
- 下一步待人工评审 M8C.1R 并明确是否授权进入 **M8C.2**。

## 常用命令

~~~sh
python3 -m venv .venv-bench
.venv-bench/bin/pip install -r benchmarks/cross-language/requirements-validation.txt
.venv-bench/bin/python benchmarks/cross-language/datasets/generate.py --verify-fixtures
.venv-bench/bin/python benchmarks/cross-language/harness/validate_dataset.py --fixtures-only
.venv-bench/bin/python -m unittest discover -s benchmarks/cross-language/tests -v
~~~
