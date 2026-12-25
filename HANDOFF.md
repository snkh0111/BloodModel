# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M7A
- **Approved Scope**: M7A only（Release Candidate Audit：Windows CI 退出码可靠性修复与自检、版本/链接/卫生审计、RC 独立项目接入复验、全量质量审计、Release Notes 草稿）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M7B（正式 `v0.1.0` 发布：打 Tag、创建 GitHub Release、Tag 安装复现验证）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 路线调整（M7 拆分）

根据 M6 人工技术评审结果，原 M7 拆分为：

- **M7A（当前，待人工评审）**：Release Candidate Audit（不打 Tag、不创建 Release）
- **M7B（规划中，未授权）**：Official `v0.1.0` Release

## Completed Work（M7A）

- **Windows CI 退出码可靠性修复**：`.github/workflows/ci.yml` 全部 Windows `pwsh` 步骤增加 `$ErrorActionPreference = 'Stop'`、`PSNativeCommandUseErrorActionPreference = $true`（可用时）与 `Invoke-Checked` 显式 `$LASTEXITCODE` 检查；Linux 步骤补充 `set -euo pipefail`；新增 `Verify PowerShell error propagation` 负向自检步骤，并在真实 GitHub Actions `windows-2022` `pwsh` 7.x 上验证通过（前序退出 `42` 时立即中止、不执行后续命令，且不误放行）。
- **版本、链接、公式与仓库卫生审计**：核对 5 个 `package.blood` 均为 `version: "0.1.0"`；在 `README.md`、`README.zh-CN.md`、`docs/releases/v0.1.0.md` 中明确区分 **BloodModel `v0.1.0`** 与 **Blood 编译器 `0.0.23`**；全部 36 条相对 Markdown 链接 `broken=0`；5 个 IEEE-754 2 的幂次位模式常量与文档公式完全一致；无凭据、临时文件、大文件（>100KB）、私人本机路径或未完成 TODO。
- **发布说明草稿**：新增英文草稿 `docs/releases/v0.1.0.md`（含 9 个必需章节，Tag 安装方式明确标注待 M7B 实测；`LICENSE` 保留 `Copyright (c) 2026 snkh0111`）。
- **发布候选提交（RC）**：`6bd375987b666ab15a4337a6456afe52de149020`（GitHub Actions run `51791936957` 双平台全绿：`linux` 40s、`windows` 1m43s）。
- **独立项目接入复验（针对 RC 提交）**：
  - **Windows x64**：在仓库外临时目录通过 `https://github.com/snkh0111/BloodModel.git` + `rev: "6bd375987b666ab15a4337a6456afe52de149020"` + `path: "packages/mcdm"` 验证 `blood pkg lock`、`--offline`、`blood check`、`blood run`（`entropy_topsis`、自定义权重 `topsis` `[0.7, 0.3]` / `[1.0, 1.0]`、以及 `NoVariation` / `InvalidWeights` / `NonFinite` 异常捕获）全部通过。锁定摘要：`blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681`。
  - **Linux `snkh`**：直连 GitHub HTTPS 时报告 `GnuTLS recv error (-110): The TLS connection was non-properly terminated`（该主机网络环境限制，非代码问题）；改用本地 `file://` Git 快照复验全部 10 项通过，锁定摘要同样为 `blake3:bdff217b260453932b1897ad55b796454ed685a732acfdfa37f9ebf266503681`。
- **全量最终审计**：Windows x64 与 Linux `snkh` 均完成 `blood check`、`blood lint`（0 项）、VM/原生 **58/58**、三个示例及 50 位 Decimal 校验（`supplier` 18/18、`sustainability` 12/12）、`validation/compare.py`（301 用例 / 147,964 项检查 0 失败 / 276/276 名次一致 / 47 组性质对照）与 `blood bench --compare` 稳定性验证。

## Verified Results Summary

| 检查项 | Windows x64 | Linux `snkh` |
|---|---|---|
| `blood check` / `blood lint` | PASS / `0 lint findings` | PASS / `0 lint findings` |
| VM / 原生测试 | `58/58` / `58/58` | `58/58` / `58/58` |
| `validation/compare.py` | PASS（301 用例 / 147,964 项 / 0 失败） | PASS（301 用例 / 147,964 项 / 0 失败） |
| `supplier` / `sustainability` 校验 | PASS（18/18, 12/12） | PASS（18/18, 12/12） |
| Benchmark 校验和稳定性 | PASS（`1167.5 ns` vs `1240.6 ns`, `3.8 MiB`） | PASS（`1380.3 ns` vs `1425.7 ns`, `2.1 MiB`） |
| 独立项目接入（RC） | PASS（GitHub HTTPS `6bd3759`） | HTTPS 受 GnuTLS 阻断；`file://` 快照 PASS |

## Known Issues / Pending Decisions

1. **未创建任何版本 Tag 或 GitHub Release**（需 M7B 明确授权）。
2. **`snkh` 网络限制**：无法直接通过 HTTPS 访问 GitHub（GnuTLS `-110`），但不影响 GitHub Actions `ubuntu-24.04` 及 Windows 本地 HTTPS 验证。
3. **M7A 报告提交差异**：在 RC 提交 `6bd375987b666ab15a4337a6456afe52de149020` 之后仅提交 `HANDOFF.md` 与 `docs/reports/M7A.md`，发布代码零变更。
4. **待人工决策**：评审 M7A 结果并确认 `LICENSE`（`Copyright (c) 2026 snkh0111`）无误后，决定是否授权进入 **M7B**（创建 `v0.1.0` Tag、发布 GitHub Release、验证基于 Tag 的外部接入）。

## 常用命令

~~~sh
blood check && blood lint && blood test --engine vm && blood test
python3 validation/compare.py
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
blood bench bench/mcdm_bench --samples 3 --save baseline
blood bench bench/mcdm_bench --samples 5 --compare baseline
~~~
