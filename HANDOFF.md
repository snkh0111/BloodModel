# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8A
- **Approved Scope**: M8A only（Project Visibility & Ecosystem Preparation：路线调整、README 首屏优化、静态展示 SVG、Blood 生态与目录调研、M8C 跨语言基准研究设计、公开数据基线记录）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8B（GitHub Ecosystem Integration：经明确授权后向 Awesome Blood / 目录提交条目）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 战略调整与长期约束

- 已将原 M8 拆分为 **M8A–M8F**（见 `ROADMAP.md`）：近期聚焦自然曝光、README 转化、生态目录收录、可信跨语言 Benchmark（M8C）、可视化与文章（M8D）、Wasm 交互演示评估（M8E）及增长复盘（M8F）。
- 近期暂缓：BloodModel Skill、MCP Server、AI Agent 专用集成及缺少需求证据的大规模算法扩张；保留 M9+ 算法路线图。
- 协作方式：The project prioritizes asynchronous, repository-first community engagement. 所有外部 PR、Issue、评论、发帖均须对应明确授权。
- 公共仓库禁止提交私有流量统计、个人隐私信息或内部策略文档。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（Tag 对象 `032c96c8f99daabfeaffee76573053867450cd68`，未移动）
- **M7B 文档终点 SHA**: `7f0a04051a550419503e839c69a5d3dcf366ca8e`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23`

## Completed Work（M8A）

- **路线与约定同步**：更新 `ROADMAP.md` 与 `AGENTS.md`（写入 M8A–M8F 路线、暂缓项、Stage-Gate 规则与公共仓库卫生约束）。
- **README 首屏与可视化**：
  - 新增可复现 SVG 生成脚本 `docs/assets/generate_overview_svg.py` 与静态概览图 `docs/assets/overview.svg`（基于 `validation/case.csv` 与 `validation/expected.json` 真实 50 位 Decimal 数据，8.4 KB，零外部脚本/字体依赖）。
  - 优化 `README.md` 与 `README.zh-CN.md` 首屏信息层次（标题、徽章、概览图、10 秒安装、真实输入输出示例、快速导航），严格区分 **147,964 numerical checks** / **301 validation cases** / **58 automated tests**，保留全部 API/契约/限制说明。
- **生态与基准研究文档**：
  - 新增 `docs/research/blood-ecosystem.md`（2026-12-26 GitHub API 实测快照：上游 `anomalyco/blood` `11,913` stars、`anomalyco/blood-benchmarks`、7 个相关项目与 7 个 Awesome Blood 目录）。
  - 新增 `docs/research/benchmark-methodology.md`（M8C 跨语言科学计算基准设计方案，未提前编写基准代码或虚构数据）。
- **阶段报告**：新增公开安全的 `docs/reports/M8A.md`（不含私有流量数据、个人偏好或内部投稿草稿）。

## Known Limitations & Pending Decisions

- 核心 `packages/mcdm`、示例、基准、固定验证集、Tag 与 Release 在 M8A 零修改。
- 所有外部社区收录 PR/Issue/申请均**未提交**（将在用户审阅 M8A 报告中的草稿并明确授权后，于 M8B 执行）。
- 下一步待人工评审 M8A 并明确是否授权进入 **M8B**（以及确认拟提交的目标目录与是否同意 `hashgraph-online/awesome-blood` 的双仓库 Star 要求）。

## 常用命令

~~~sh
python3 docs/assets/generate_overview_svg.py
blood check && blood lint && blood test --engine vm && blood test
python3 validation/compare.py
~~~
