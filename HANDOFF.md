# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8C.2R
- **Approved Scope**: M8C.2R only（Numerical Parity Gate Integration：修复 `entropy_weights` 常量列准入冲突、修复 `entropy_topsis` 重复统计 `weights`、拆分 `is_numerically_eligible` 与 `is_eligible_for_ranking`、打通 `6×4=24` 真实集成链路、补齐流式 `XL`/`XXL`/`ISO3`/`W3` 验证与准入清单、公平性审计与回归测试；**无正式跑分、禁止进入 M8C.3**）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C.3（Performance & Memory Measurements）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（未移动）
- **M8C.2 主体评审基线 SHA**: `60e8ba2920f05dfb2bb779528c19ec060e7dc42a`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23` / Benchmark Result Schema **`v2.1.0`** / Output Protocol **`BMOUT001`**

## Completed Work（M8C.2R）

- **复现并修复两项审阅问题**（详见 `docs/reports/M8C.2R.md` 与 `docs/reports/M8C.2.md` 勘误）：
  1. `entropy_weights` 常量列准入冲突：从独立参考掩码验证所有常量列满足精确 `entropy[j] == 1.0 && weights[j] == 0.0`（缺失掩码返回 `None` 并拒绝准入，禁止硬编码 `True`）。
  2. `entropy_topsis` 重复统计 `weights`：修复前 `10×5` 统计 `95`（多算 `5`），修复后严格单次比较并断言 `expected_float_count(workload, rows, cols)`（`90/90`）。
- **拆分门禁与 24 组真实集成验证**：
  - `common.is_numerically_eligible(record)` 与 `common.is_eligible_for_ranking(record)` 分离（无正式计时的 `validation` 记录 `numerically_eligible=True` 且 `ranking_eligible=False`）。
  - `verify_parity.py --integration-24` 在 `xs_10x5_uniform.bmb` 与 `xs_10x5_partial_constant_cols.bmb` 共跑通 **48/48** 真实端到端链路（含 6 轨道 × 4 工作负载）。
- **流式 `10M` 元素验证与准入清单**：
  - 新增 `verification/verify_large.py` 并实测生成 `verification/eligibility_manifest_10m.json`（16 条记录），覆盖 **`XL`、`XXL`、`ISO3`、`W3`** × `bloodmodel_b` / `python_numpy_a` / `rust_a` / `rust_b`：**0 违例、0 排名差异**。
  - `XXL (1M×10)` 上 `rust_b` 达 `0 ULP`，`python_numpy_a` `81 ULP`，朴素 `rust_a` `42,094 ULP`（`max_ratio=0.0532`）。误差随行数递减（`XL: 10,010` → `ISO3: 3,705` → `W3: 1,006`）。
- **公平性审计与回归测试**：`protocol/timing-contract.md` 明确 M8C.2 验证器含磁盘 I/O 与前置 `normalize`，不可直接作 M8C.3 纯计算核计时；`test_infrastructure.py` 扩展至 **25/25 通过**。
- **M8B 外部投稿只读复查**：四目录状态无变化（`ExtraBinoss#59` open、`neiii#71` open/`action_required`、`Ucok23#31` open/`action_required`、`monikalnbo` `d4774f6`）。

## Known Limitations & Pending Decisions

- 未验证组合：`python_pure` 未在 `10M` 元素（`XL`/`XXL`/`ISO3`/`W3`）运行；`10M` 形状的独立全列 Decimal 熵抽查未在 `XXL`（`1,000,000` 行）执行（仅 `XL`/`ISO3`/`W3` 执行）。
- `has_formal_timing` 在全部 16 条准入记录中均为 `false`；尚未执行任何正式性能研究。
- 下一步待人工评审 M8C.2R 并明确是否授权进入 **M8C.3**。

## 常用命令

~~~sh
python3 -m unittest discover -s benchmarks/cross-language/tests -v
python3 -u benchmarks/cross-language/verification/verify_parity.py --integration-24
python3 -u benchmarks/cross-language/verification/verify_parity.py --smoke
python3 -u benchmarks/cross-language/verification/verify_large.py --shapes XL XXL ISO3 W3 --implementations bloodmodel python_numpy rust --spot-check-cols
~~~
