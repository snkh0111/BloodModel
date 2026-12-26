# BloodModel 开发交接

## Stage-Gate 状态

- **Current Stage**: M8C.3A
- **Approved Scope**: M8C.3A only（Timing Infrastructure & Pilot Study：修复 `_check_properties()`、统一 `measurement_scope` 与 Schema `v2.2.0`、`PILOT` 隔离、纯内存计时 Harness、独立 Peak RSS 探针、72 组小规模真实 `PILOT` 预实验与 `M8C.3B` 冻结建议；**禁止进入 M8C.3B、禁止发布正式语言排名**）
- **Review Status**: REVIEW_PENDING
- **Next Proposed Stage**: M8C.3B（Formal Performance & Memory Measurements）
- **Next Stage Authorized**: NO

## 新对话入口

远端仓库：`https://github.com/snkh0111/BloodModel`（分支 `main`）。开始任务前先读 `AGENTS.md`、`ROADMAP.md`、`packages/mcdm/AGENTS.md` 与本文件，再检查 `git status`、当前分支、最近提交与 CI 状态。详细历史见 `docs/reports/`。

## 已发布版本基线（保持不变）

- **Release**: [`BloodModel v0.1.0`](https://github.com/snkh0111/BloodModel/releases/tag/v0.1.0)（2026-12-25，Latest Release）
- **Tag**: `refs/tags/v0.1.0` → `45169009a8621cb0f5e6fd3a2489d9fc7e165047`（未移动）
- **M8C.2R 已评审基线 SHA**: `d53798ec8c352e5ebf7c60a879e6902aff7b2f0f`
- **版本关系**: BloodModel `v0.1.0` / Blood compiler `0.0.23` / Benchmark Result Schema **`v2.2.0`** / Output Protocol **`BMOUT001`**

## Completed Work（M8C.3A）

- **修复 `_check_properties()`**（`verification/verify_large.py`）：复现并拒绝审阅反例（`d_plus=[NaN, 0.0]`、倒序排名 `[1, 2]`），补齐必填字段、长度、非负有限距离、得分公式、权重和、常量列、降序及非链式 `1e-12` 竞争并列分组检查；无数值参考对照时不再伪造 `0.0` 误差，引入 `PROPERTY_CHECKED` / `CONDITIONAL_VERIFIED` 等证据分级。
- **Schema `v2.2.0` 与 `PILOT` 隔离**：统一 `measurement_scope`（`process_startup`、`pure_compute_kernel`、`validated_api_call`、`end_to_end` 等），新增 `run_phase`（`PILOT`/`FORMAL`/`VALIDATION`/`SYNTHETIC`）；`is_eligible_for_ranking()` 严格拒绝 `PILOT`。
- **四语言纯内存计时 Harness（零重复数学代码）**：
  - `impl/blood/runner.blood` 与 `impl/rust/src/main.rs` 新增 `--mode bench`（复用原计算函数，`std.perf.now_ns()` / `std::time::Instant`，逐迭代 `.black_box()` / `std::hint::black_box`，循环外计算 FNV-1a 校验摘要）。
  - `timing/bench_python.py` 与 `timing/bench_numpy.py` 直接导入 `impl/python/runner.py` 与 `impl/numpy/runner.py`。
  - `timing/mem_probe.py` 独立测量进程峰值工作集 / `ru_maxrss`（与计时完全分离）。
  - `timing/pilot_runner.py` 在单线程环境变量控制下自动校准每批 `~120 ms`。
- **72 组 `PILOT` 预实验与诊断完成**（原始数据本地留存于 gitignored `benchmarks/cross-language/results/raw/pilot_m8c3a.json`）：
  - **72/72** 校验摘要与普通验证模式完全一致；timer overhead ratio `<= 0.0040`。
  - **6/6** `2×` 批处理防 DCE 线性度验证通过（ratio `1.80–2.10`）。
  - `M (1,000×20)` 发现 OS 调度毛刺与 NumPy 波动（`cv` 最高 `0.436`，但 `rust/b` 中位数/MAD 仅差 `0.2%`），为 M8C.3B 提出增加样本数至 `30`、轮次交错随机化与核心亲和力建议。
- **测试与 CI**：`test_infrastructure.py` 扩展至 **28/28 通过**；`.github/workflows/ci.yml` 增加 `pilot_runner.py --smoke` 双平台验证。
- **M8B 外部投稿只读复查**：四目录状态无变化（`ExtraBinoss#59` open、`neiii#71` open/`action_required`、`Ucok23#31` open/`action_required`、`monikalnbo` `d4774f6`）。
- **阶段报告**：详见 [`docs/reports/M8C.3A.md`](docs/reports/M8C.3A.md)。

## Known Limitations & Pending Decisions

- **禁止将 M8C.3A `PILOT` 数据用作正式性能排名或公开宣传结论。**
- M8C.3B 正式方案（样本数、超时上限、亲和力、交错执行、`python_pure` 在 `10M` 跳过策略）待人工评审冻结后方可启动。
- 下一步待人工评审 M8C.3A 并明确是否授权进入 **M8C.3B**。

## 常用命令

~~~sh
python3 -m unittest discover -s benchmarks/cross-language/tests -v
python3 -u benchmarks/cross-language/timing/pilot_runner.py --smoke
python3 -u benchmarks/cross-language/timing/pilot_runner.py --shapes XS S M --samples 7 --target-ms 120 --out-json benchmarks/cross-language/results/raw/pilot_m8c3a.json
~~~
