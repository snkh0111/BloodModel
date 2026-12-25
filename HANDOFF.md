# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M6
- **Approved Scope**: M6 only（开源工程规范、中英文文档、数学算法文档、独立项目接入验证、新增应用案例、Benchmark 校验和修复、CI 升级与 Windows CI、发布前质量验证）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M7（`v0.1.0` 正式发布准备、最终审计、Git Tag 与 GitHub Release）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## Completed Work（截至 M6）

- **M0–M5**：工具链初始化、`mcdm` 核心库（`matrix.blood` / `topsis.blood` / `entropy.blood` / `stability_tests.blood`）、工作区、`examples/equipment`、`bench/mcdm_bench`、301 用例 80 位 Decimal 跨语言验证、Linux (`snkh`) 与 GitHub Actions Linux CI 全部通过（见 `CHANGELOG.md`）。
- **M6.1 开源工程规范**：新增 `LICENSE`（MIT，`Copyright (c) 2026 snkh0111` — 待人工确认版权署名）、`CONTRIBUTING.md`、`SECURITY.md`、`ROADMAP.md`、完善 `.gitignore`、新增 `.github/ISSUE_TEMPLATE/`（bug / algorithm proposal / config）与 `.github/PULL_REQUEST_TEMPLATE.md`；核对并修正 `CHANGELOG.md`（`equipment_tests` 实际为 5 项，此前误记为 6 项）。
- **M6.2 中英文文档**：保持 `README.md` 简洁英文工程风格并补齐全部必需章节（含独立项目接入、Error Handling、Examples、Limitations、License、Contributing），新增 `README.zh-CN.md` 并建立中英文双向跳转。
- **M6.3 数学算法文档**：新增 `docs/algorithms/` 下 5 份完整规格文档（`normalization.md`、`entropy-weighting.md`、`topsis.md`、`entropy-topsis.md`、`numerical-stability.md`），均含公式、符号、流程、复杂度、边界、数值稳定性、示例、局限与经核实的学术参考文献及 DOI。
- **M6.4 独立项目接入验证**：在仓库外分别于 Windows（`https://github.com/snkh0111/BloodModel.git` 固定 40 位 SHA）和 Linux `snkh`（`file://` 本地 Git 仓库固定 SHA）验证通过 `blood pkg lock`、`blood check` 与 `blood run`，并准确记录 Blood `0.0.23` `.Path` 限制。
- **M6.5 应用案例**：保留 `examples/equipment`，新增两个标注**合成数据**的独立可运行案例及 50 位 Decimal 核对脚本：`examples/supplier`（6 供应商 × 5 指标，3 项测试）与 `examples/sustainability`（6 城市 × 6 指标，3 项测试），加入 `workspace.blood`。
- **M6.6 Benchmark 与 CI**：定位并修复 `bench/mcdm_bench/bench.blood` 校验和随 `b.step()` 自动调参迭代次数变化的根因（改为循环结束后对单次完整输出计算 FNV-1a 摘要，循环内保留 `.black_box()`）；CI 升级 `actions/checkout@v4` → `@v6`（Node.js 24），新增 `windows-2022` CI 任务、两个合成案例校验与 benchmark 校验和稳定性检查。
- **M6.7 发布前质量验证与治理**：更新 `AGENTS.md` 与 `test.cmd`，创建独立阶段报告 `docs/reports/M6.md`。

## Architecture Decisions

- 核心 `packages/mcdm` 公开 API 与数值算法在 M6 保持不变。
- `bench/mcdm_bench` 保留单次迭代完整结果 `last` 并在循环外计算 FNV-1a 摘要，避免在热循环内引入哈希开销，同时保证跨 `--samples` / `ips` 校验和完全一致。
- 独立外部项目在 Blood `0.0.23` 下必须使用 `.Git` 依赖（`.Path` 仅支持同一 workspace 内成员）。
- M6 未创建任何 Git Tag 或 GitHub Release。

## Verified Results（2026-12-25，禁用判定缓存 `BLOOD_NO_VERDICT_CACHE=1`）

### Windows x64（Blood `0.0.23`, Clang `20.1.8`, MSVC + Windows SDK）

- `.\test.cmd`：退出码 `0`；`blood check` 通过、`blood lint` `0 lint findings`、VM **58/58**、原生 **58/58**、`equipment.main` / `supplier.main` / `sustainability.main` 全部正常。
- `blood run equipment.main -- validation/case.csv +-`：输出与预期一致。
- `python examples/supplier/verify.py --check-blood`：18 行对照全部通过（`1e-6` 舍入容差）。
- `python examples/sustainability/verify.py --check-blood`：12 行对照全部通过（`1e-6` 舍入容差）。
- `python validation/compare.py`：退出码 `0`；固定案例每引擎 22 项；M4 53 项 VM/原生代表用例通过；原生 301 用例 / 147,964 项检查 **0 失败**，名次 **276/276**，47 组性质对照（最大漂移 `7.094e-12`）。
- `blood bench bench/mcdm_bench`：`--samples 3 --save m6-check` 与 `--samples 5 --compare m6-check` 退出码 `0`（8 项基准校验和全部一致，含 `ips` 从 8→4 及 256→128 的变化用例）。
- 独立项目接入（仓库外临时目录，GitHub `rev=bf415b76a1819ebe6f29400b46d02f5aa0f655c3`）：`blood pkg lock`、`blood pkg lock --offline`、`blood check`、`blood run` 全部通过（退出码 `0`）；`.Path` 外部路径按预期被 Blood `0.0.23` 拒绝。

### Linux x86_64（`snkh`, Ubuntu Linux `7.0.0-48-generic`, Blood `0.0.23`, Clang `21.1.8`, Python `3.14.4`）

- `blood check`、`blood lint`（0 项）、VM **58/58**、原生 **58/58** 全部通过。
- `equipment.main -- validation/case.csv +-`、`supplier/verify.py --check-blood`（18 行）、`sustainability/verify.py --check-blood`（12 行）全部通过。
- `python3 validation/compare.py`：退出码 `0`；固定案例每引擎 22 项；53 项 VM/原生代表用例通过；原生 301 用例 / 147,964 项检查 **0 失败**，名次 **276/276**，47 组性质对照（最大漂移 `7.094e-12`）。
- `blood bench bench/mcdm_bench -k entropy_topsis_10x5`：`--samples 2 --save linux-m6` 与 `--samples 3 --compare linux-m6` 退出码 `0`。
- 独立项目接入（`/tmp/bm-consumer-linux`，`file://` 本地 Git 仓库固定 SHA）：`blood pkg lock`、`blood check`、`blood run` 全部通过（退出码 `0`）。

## Known Issues

- Blood `0.0.23` 不支持在 workspace 外使用 `.Path` 依赖。
- Blood `0.0.23` 为 pre-alpha，Windows 官方支持仍属实验性质。
- `d_plus` 在 `z ≈ 1` 时受 `1 - z` 固有条件数影响（实测最大相对误差 `7.017e-13`，3491 ULP，远低于 `1e-10` 契约）。
- `1e-12` 并列阈值严格作用于二进制 `f64` 得分。

## Pending Decisions

1. 确认 `LICENSE` 中的版权署名（当前写入 `Copyright (c) 2026 snkh0111`）是否满足正式发布要求。
2. 人工评审 M6 并确认 GitHub Actions（Linux + Windows）结果后，是否明确授权进入 **M7**（`v0.1.0` 正式打 Tag 与发布 GitHub Release）。

## 常用命令

~~~sh
blood check && blood lint && blood test --engine vm && blood test
python3 validation/compare.py
python3 examples/supplier/verify.py --check-blood
python3 examples/sustainability/verify.py --check-blood
blood bench bench/mcdm_bench --samples 3 --save baseline
blood bench bench/mcdm_bench --samples 5 --compare baseline
~~~
