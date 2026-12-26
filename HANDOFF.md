# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8C.1
- **Approved Scope**: M8C.1 only（Reproducible Benchmark Infrastructure：目录、协议规范、统一 `BMDS0001` 数据集生成器与校验器、结果 Schema、脱敏环境采集器、基础设施自动化测试；禁止执行 M8C.2/M8C.3/M8C.4）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C.2（Cross-Language Implementations & Numerical Parity）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 战略与长期约束

- 原 M8C 已细化为 **M8C.1–M8C.4**（见 `ROADMAP.md`）：M8C.1 基础设施 → M8C.2 跨语言实现与数值等价 → M8C.3 性能与内存实测 → M8C.4 统计分析与研究发现。
- 保留后续：M8D 可视化与文章、M8E 在线演示、M8F 增长复盘、M9+ 算法路线图。
- 近期暂缓：BloodModel Skill、MCP Server、AI Agent 专用集成。
- 协作方式：The project prioritizes asynchronous, repository-first community engagement. 所有外部 PR、Issue、评论、发帖均须对应明确授权。
- 每个批准阶段完成后必须提交并推送 GitHub、确认 CI 结果、生成报告并暂停等待人工评审，不得自动进入下一阶段。
- 公共仓库禁止提交大型生成矩阵、原始跑分日志、脱敏前硬件信息、私有流量统计、个人隐私信息或内部策略文档。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（Tag 对象 `032c96c8f99daabfeaffee76573053867450cd68`，未移动）
- **M8B 终点 SHA**: `a13a514cb45527eac33dd7fc1f8d3b1a6b9312a4`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23`

## Completed Work（M8C.1）

- **独立基准目录**：新增 `benchmarks/cross-language/`（不改动现有 `bench/mcdm_bench/`、`packages/mcdm/`、`validation/` 固定基准）。
- **协议文档**：`protocol/{methodology.md, dataset-spec.md, numerical-contract.md, timing-contract.md, results-schema.json}`，明确研究问题、Track A / Track B 等价契约、8 类计时边界、单线程主对比、10 种数据分布、规模/宽矩阵/10M 等元素配对组及分层精度验证策略。
- **数据生成与校验**：纯标准库 `SplitMix64`（`splitmix64-v1`）生成器 `datasets/generate.py`、8 字节对齐小端 `BMDS0001` 格式、`harness/{common.py, validate_dataset.py}`、小型已提交夹具（4 合法 + 5 非法 + 1 个 `synthetic_result.fixture.json`）及 `datasets/manifest.json`。
- **脱敏环境采集**：`environment/inspect_env.py`（重命名避免遮蔽标准库 `inspect`）与 `environment/README.md`，严格排除用户名、主目录、主机名、IP/MAC、序列号、硬件 UUID、SSH 配置、令牌和私有路径。
- **防泄漏 `.gitignore`**：屏蔽 `datasets/generated/`、`results/raw/` 与 `environment/*.local.json`。
- **跨平台验证**：11 项 `unittest` 在 Windows 与 Linux 均全部通过；`L (10,000 × 50)` `uniform` 临时生成两平台字节级 SHA-256 完全一致（`82bc49e8cbeca42b552e33b3c8b0321555526e649ceb3ae809039a28f56ec838`）。并在 `.github/workflows/ci.yml` 增加对应 3 步快速验证。
- **M8B 外部投稿只读复查**：四项目状态与 M8B 结束时完全一致（`ExtraBinoss#59` open、`neiii#71` open / `action_required`、`Ucok23#31` open / `action_required`、`monikalnbo` 仍为 `d4774f6`）。
- **阶段报告**：详见 [`docs/reports/M8C.1.md`](docs/reports/M8C.1.md)。

## Known Limitations & Pending Decisions

- Windows 下纯标准库未获取 `physical_cores`（记录为 `null`，避免猜测值）。
- Linux 测试主机默认 PATH 下未检测到 `blood`、`rustc`、`cargo`（后续 M8C.2/M8C.3 如在 Linux 执行跨语言实测需先配置隔离工具链）。
- 尚未编写任何跨语言性能实现，未运行任何正式大规模 Benchmark，未产生任何性能对比结论。
- 下一步待人工评审 M8C.1 并明确是否授权进入 **M8C.2**（确认是否纳入可选 C++ 实现及跨平台工具链安排）。

## 常用命令

~~~sh
python3 benchmarks/cross-language/datasets/generate.py --verify-fixtures
python3 benchmarks/cross-language/harness/validate_dataset.py --fixtures-only
python3 benchmarks/cross-language/environment/inspect_env.py
python3 -m unittest discover -s benchmarks/cross-language/tests -v
~~~
