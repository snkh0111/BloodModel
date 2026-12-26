# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8B
- **Approved Scope**: M8B only（GitHub Ecosystem Integration：仅限 `ExtraBinoss/awesome-blood`、`neiii/awesome-blood`、`Ucok23/awesome-blood`、`monikalnbo/awesome-blood` 四个授权目录的资格复核与异步投稿，以及将 `README.md` 的 `Install in 10 Seconds` 调整为 `Quick Installation`）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C（Cross-Language Scientific Benchmark：跨语言科学计算性能基准研究）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 战略调整与长期约束

- 路线已拆分为 **M8A–M8F**（见 `ROADMAP.md`）：近期聚焦自然曝光、生态目录收录、可信跨语言 Benchmark（M8C）、可视化与技术文章（M8D）、Wasm 交互演示评估（M8E）及增长复盘（M8F）。
- 近期暂缓：BloodModel Skill、MCP Server、AI Agent 专用集成及缺少需求证据的大规模算法扩张；保留 M9+ 算法路线图。
- 协作方式：The project prioritizes asynchronous, repository-first community engagement. 所有外部 PR、Issue、评论、发帖均须对应明确授权。
- 每个批准阶段完成后必须提交并推送 GitHub、确认 CI 结果、生成报告并暂停等待人工评审，不得自动进入下一阶段。
- 公共仓库禁止提交私有流量统计、个人隐私信息或内部策略文档。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（Tag 对象 `032c96c8f99daabfeaffee76573053867450cd68`，未移动）
- **M8A 终点 SHA**: `44be0211b5063a860d79981c90db0acbcd48cb4e`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23`

## Completed Work（M8B）

- **四目录最新资格复核与异步投稿**（详见 [`docs/reports/M8B.md`](docs/reports/M8B.md)）：
  - `ExtraBinoss/awesome-blood`：提交 `submit.yml` Issue [`#59`](https://github.com/ExtraBinoss/awesome-blood/issues/59)（分类 `Libraries`，状态 `OPEN` / 等待维护者处理；未附标签为首贡献者权限限制）。
  - `neiii/awesome-blood`：提交 PR [`#71`](https://github.com/neiii/awesome-blood/pull/71)（仅修改 `projects.json`，分类 `Libraries`，状态 `OPEN` / `Validate` workflow `action_required` 等待维护者批准运行）。
  - `Ucok23/awesome-blood`：提交 PR [`#31`](https://github.com/Ucok23/awesome-blood/pull/31)（仅修改 `README.md` 的 `## Community Libraries & Frameworks`，状态 `OPEN` / `Lint` workflow `action_required` 等待维护者批准运行）。
  - `monikalnbo/awesome-blood`：`ALREADY_LISTED`（已通过 `github-topic:blood-lang` 自动同步收录于 `index.yaml`、`README.md`、`README.zh-CN.md`，未重复提交 PR/Issue）。
- **正文完整性修复**：初次创建时 PowerShell 内联字符串截断了 `#59`/`#71`/`#31` 的多行正文，已在复核时用 UTF-8 `--body-file` 完整修复并回读核验。
- **M8A 评审意见处理**：`README.md` 第 13 行 `## Install in 10 Seconds` 已改为 `## Quick Installation`（`README.zh-CN.md` 原已为 `## 快速安装`）。移动端 SVG 调整留待 M8D/M8E。
- **核心代码零变更**：`packages/mcdm/`、`examples/`、`bench/`、`validation/`、`.github/`、Tag 与 Release 均未修改。

## Known Limitations & Pending Decisions

- `neiii#71` 与 `Ucok23#31` 均处于外部维护者待批准 CI / 待人工评审状态；`ExtraBinoss#59` 等待维护者录入 Blood Watch。提交完成不等于已经收录，后续复查前勿主动催促或重复开单。
- `neiii/awesome-blood` 本地 `cargo run --quiet -- sort` 在 Windows 编译超时，已用 Python 按 `src/sort.rs` 规则与 `projects.schema.json` 校验并在 PR 正文透明披露，以远端 `Validate` CI 为准。
- `Ucok23/awesome-blood` 历史合并较慢（复核时为 0 merged / 10+ open PR）。
- 下一步待人工评审 M8B 并明确是否授权进入 **M8C**（跨语言科学计算性能基准实现）。

## 常用命令

~~~sh
python3 docs/assets/generate_overview_svg.py
blood check && blood lint && blood test --engine vm && blood test
python3 validation/compare.py
~~~
