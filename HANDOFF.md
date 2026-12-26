# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8C.2
- **Approved Scope**: M8C.2 only（Cross-Language Implementations & Numerical Parity：Blood / Pure Python / NumPy / Rust 四种实现、语义门禁修复与 Schema `v2.1.0`、`BMOUT001` 无损输出协议、四层独立数值等价验证；**无正式性能排名、无 C++、禁止进入 M8C.3**）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C.3（Performance & Memory Measurements）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（未移动）
- **M8C.1R 已评审终点 SHA**: `74630dd88ea706e0ac45fea7cf3a55b303d5307f`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23` / Benchmark Result Schema **`v2.1.0`** / Output Protocol **`BMOUT001`**

## Completed Work（M8C.2）

- **修复语义门禁与 Schema `v2.1.0`**：
  - `results-schema.json` 升级至 `2.1.0`，新增 `tolerance_violation_count` 与 `max_tolerance_ratio`。
  - `common.is_eligible_for_ranking()` 不再信任自报 `PASS`，强制校验 `non_finite_count == 0`、`constant_column_match == True`、`weight_sum_abs_error <= 1e-12`、`rank_exact_match == True`（适用工作负载）、`tolerance_violation_count == 0`、`max_tolerance_ratio <= 1.0`、`full_decimal`/`full_cross_language` 下 `checked_count == total_count` 及 `by_object` 一致性。
- **四种实现 + 统一 `BMOUT001` 无损输出协议**（详见 `protocol/output-spec.md` 与 `docs/reports/M8C.2.md`）：
  - `impl/blood/`：原生 Blood Runner，直接通过 `package.lock` 锁定 `v0.1.0` 提交 `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（零复制、零改动核心库与 `workspace.blood`）。
  - `impl/python/`：纯 Python 标准库（Track A + Track B）。
  - `impl/numpy/`：向量化 `float64` C 序 NumPy（Track A；仅在 `argsort` 后保留非链式并列分组线性扫描）。
  - `impl/rust/`：零外部依赖、零 `unsafe`、无 fast-math 的 Cargo 项目（Track A + Track B，已提交 `Cargo.lock`）。
- **四层数值等价验证（`verification/`）**：
  - 全部 6 条轨道（`bloodmodel_b`、`python_pure_a/b`、`python_numpy_a`、`rust_a/b`）通过 `normalize`、`entropy_weights`、`topsis`、`entropy_topsis` 四个工作负载：Layer 1 (`288` 项)、Layer 2 80 位 Decimal (`312` 项)、Layer 3 `M`/`W1` (`40` 项)、Layer 4 `L`/`W2` (`22` 项)、错误分类 (`30/30` 匹配)、截断文件 (`6/6` 拒绝)，全部 `0` 容差违例、`0` 排名差异。
  - `XXL (1,000,000×10)` 与 `XL (100,000×100)` 交叉核验：`rust_b` 与 `bloodmodel_b` 达到 **`0 ULP`** 比特级一致；`python_numpy_a` `<= 83 ULP`；朴素 `rust_a` 在 `XXL` 出现 `1.178e-12` / `42,094 ULP`（`max_ratio=0.0532`，仍在契约内但清晰展示补偿求和必要性）。
- **测试与 CI**：`test_infrastructure.py` 扩展至 **22/22 通过**；`.github/workflows/ci.yml` 在 Linux 与 Windows 增加四实现构建与 `verify_parity.py --smoke` 验证。
- **M8B 外部投稿只读复查**：四目录状态无变化（`ExtraBinoss#59` open、`neiii#71` open/`action_required`、`Ucok23#31` open/`action_required`、`monikalnbo` `d4774f6`）。

## Known Limitations & Pending Decisions

- 本阶段**未**进行正式性能研究，不发布任何语言速度排名。
- `python_pure` 未在 `10M` 元素（`XXL`/`XL`）运行交叉核验（仅出于耗时考量，已披露）；`ISO3` 与 `W3` 留待 M8C.3 预实验一并确认。
- Linux `snkh` 默认 `PATH` 仍无 `blood` / `rustc` / `cargo`；M8C.3 主平台为已批准的 Windows 本机。
- 下一步待人工评审 M8C.2 并明确是否授权进入 **M8C.3**。

## 常用命令

~~~sh
python3 -m unittest discover -s benchmarks/cross-language/tests -v
python3 -u benchmarks/cross-language/verification/verify_parity.py --smoke
python3 -u benchmarks/cross-language/verification/verify_parity.py
~~~
