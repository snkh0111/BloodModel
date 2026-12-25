# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M7B
- **Approved Scope**: M7B only（正式发布 `v0.1.0`：正式发布说明、附注 Tag、真实远端 Tag 安装验证、GitHub Release、仓库元数据更新、发布记录）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8（Blood 社区生态调研、Awesome Blood 收录评估、用户反馈与案例材料）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 正式发布摘要（`v0.1.0`）

- **Release URL**: `https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0`（Latest Release，`isDraft=false`，`isPrerelease=false`）
- **Tag URL**: `https://github.com/snkh0111/BloodModel/tree/v0.1.0`
- **发布日期**: `2026-12-25`（`2026-12-25T13:43:19Z`）
- **`RELEASE_SHA`（`v0.1.0` 指向，禁止移动）**: `45169009a8621cb0f5e6fd3a2489d9fc7e165047`
- **Tag 对象 SHA**: `032c96c8f99daabfeaffee76573053867450cd68`
- **M7B 报告提交说明**: `RELEASE_SHA` 之后仅追加文档提交（`ROADMAP.md`、`HANDOFF.md`、`docs/reports/M7B.md`），不移动已发布的 `v0.1.0` Tag，发布代码零变更。
- **许可证**: MIT License，`Copyright (c) 2026 snkh0111`（已获人工确认）
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23`

## Verified Results（M7B）

- **`RELEASE_SHA` CI（run `51793724077`）**：`linux`（47s）、`windows`（1m46s）全绿。
- **`v0.1.0` Tag CI（run `51793988023`）**：`tag-install-linux`（17s）、`linux`（43s）、`windows`（1m23s）全部通过。
- **真实远端 `v0.1.0` Tag 独立安装（仓库外，零核心源码复制）**：
  - **Windows x64**：`blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm` 与显式 `.Git { tag: "v0.1.0", path: "packages/mcdm" }` 两种方式均通过（`blood pkg lock`、`--offline`、`blood check`、`blood run`）。
  - **Linux（GitHub Actions `ubuntu-24.04`）**：`tag-install-linux` 任务中两种方式均通过（无仓库 checkout）。
  - **共同锁定信息**：`ref: "refs/tags/v0.1.0"`、`commit: "45169009a8621cb0f5e6fd3a2489d9fc7e165047"`、`hash: "blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681"`。
  - **设备案例结果验证**：等权排名 `[1, 3, 1]`、熵权 `[0.43581499591742356, 0.5641850040825763]`、得分 `[0.5641850040825764, 0.3529078684920941, 0.4358149959174236]`、最终排名 `[1, 3, 2]`、定制权重 `[0.7, 0.3]` 排名 `[3, 2, 1]`、`NoVariation` / `InvalidWeights` 错误捕获全部通过。
- **GitHub 仓库元数据**：已更新 Description 与 10 个 Topics；Release 页面、Tag 页面、Source TAR.GZ、Source ZIP 均返回 HTTP `200`。
- **与 M7A 审计一致性**：`git diff 6bd3759..4516900 -- packages/ examples/ bench/ validation/` 为空（核心库、示例、基准、验证脚本零变更）。

## Known Limitations

- Blood `0.0.23` 处于 pre-alpha，Windows 官方支持仍为实验性质。
- workspace 外不支持 `.Path` 依赖（需使用 `.Git`）。
- macOS / Linux arm64 未经实测。
- `BloodModel` 处于早期开发阶段，`v1.0.0` 前公开 API 可能变更。
- `snkh` 主机直连 GitHub HTTPS 受 GnuTLS `-110` 阻断；Linux 远端 Tag 安装验证通过 GitHub Actions `ubuntu-24.04` 完成。

## Pending Decisions

- 人工评审 M7B 发布结果后，决定是否授权进入 **M8**（生态调研与社区建设）或调整后续路线图。

## 常用命令

~~~sh
blood pkg add github:snkh0111/BloodModel@v0.1.0 --path packages/mcdm
blood pkg lock
blood check && blood lint && blood test --engine vm && blood test
python3 validation/compare.py
~~~
