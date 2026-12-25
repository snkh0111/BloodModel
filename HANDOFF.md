# BloodModel 开发交接

## 新对话入口

项目位于 D:\BloodModel，远端仓库为 `https://github.com/snkh0111/BloodModel`（分支 `main`），目标为 Blood 原生数学建模库，首版只做 MCDM。请先读 AGENTS.md 和 packages/mcdm/AGENTS.md，再检查 git status。

## 当前状态 · 2026-12-25 · M5 完成，Windows x64、Linux (`snkh`) 与 GitHub Actions CI 全部实测通过

- **M0**：完成 Windows x64 本地环境。Blood 0.0.23、LLVM 20.1.8 在 `.tools`，MSVC 和 Windows SDK 由系统提供。
- **M1**：`packages/mcdm/matrix.blood` 实现 `Direction`、`DecisionMatrix`、`NormalizedMatrix`、`MatrixError`、`validate`、`normalize`（`matrix_tests.blood` 10 项，`lib.blood` 4 项冒烟测试）。
- **M2**：`packages/mcdm/topsis.blood` 实现 `topsis`、`TopsisResult`、`TopsisError`（`topsis_tests.blood` 10 项）。
- **M3**：`packages/mcdm/entropy.blood` 实现 `entropy_weights(z)`、`entropy_topsis(m)`（`entropy_tests.blood` 10 项）。`validation/compare.py` 固定案例 VM 与原生各通过 22 项，未改写基准。
- **M4**：完成大批量随机矩阵验证、极端数据压力测试、算法性质测试、跨语言精度分析与数值稳定性修复（`validation/m4_suite.py` 301 用例、`packages/mcdm/stability_tests.blood` 11 项），修复近均匀列相消、近零熵 `1 - d` 相消和 TOPSIS 宽矩阵逐列 `hypot` 累加误差。
- **M5**：完成发布准备、工作区整合、可运行示例、性能基准与热路径优化：
  1. **修复精确 2 的幂次缩放常量**：修正 `packages/mcdm/entropy.blood` 中 `column_pow2_scale` 的 `2^400` / `2^800` 位模式（`6408622269748215808` / `8210062120696414208`），在 `stability_tests.blood` 新增与反复乘 2 及位精确往返比对的回归测试。
  2. **工作区与可运行示例**：新增根目录 `workspace.blood`（成员：`packages/mcdm`、`examples/equipment`、`bench/mcdm_bench`）及示例包 `examples/equipment`（`equipment.blood` + `equipment_tests.blood` 6 项测试），支持内置三设备案例及自定义 CSV（`blood run equipment.main -- FILE.csv +-`）。
  3. **性能基准与热路径优化**：新增 `bench/mcdm_bench`（8 项基准）。合并 `entropy_topsis` 中重复的 `checked_bounds` 校验，并将 `topsis` 距离计算由每行 3 遍改为单遍 Neumaier 补偿平方和 + 仅在 `peak < 2^-450` 时走冷路径缩放（新增 `tiny weighted gaps keep relative precision instead of underflowing` 回归测试，共 52 项测试）。
     - `blood bench bench/mcdm_bench`（Windows x64, `-O3`）：`topsis_1000x20` **180.4 µs → 95.8 µs (-46.9%)**，`entropy_topsis_10000x10` **4.44 ms → 3.84 ms (-13.4%)**，`entropy_topsis_1000x20` 601.5 µs → 591.5 µs (-1.7%)，`entropy_topsis_50x1000` 1.53 ms → 1.56 ms (+1.3%)，RSS 3.8–5.7 MiB。
     - 注：`blood bench --compare m5-baseline --save m5-opt1` 因两轮自动调整迭代次数导致累积 `acc` 报 `CHECKSUM_MISMATCH`（退出码 1），非计算结果错误。
  4. **双语文档、变更日志与 CI**：重写 `README.md` 为中英文双语快速入门（含平台实测状态与基准表），新增 `CHANGELOG.md`，更新 `test.cmd` 与 `.github/workflows/ci.yml` 覆盖全工作区检查、示例运行与跨语言验证。

### 最新实测结果（Windows x64，禁用判定缓存 `$env:BLOOD_NO_VERDICT_CACHE = '1'`）

- `.\test.cmd`：退出码 **0**；`blood check` 通过、`blood lint` 0 项、VM **52/52** 通过、原生 **52/52** 通过、`equipment.main` 输出与预期一致。
- `blood run equipment.main -- validation/case.csv +-`：退出码 **0**，输出等权 `[1, 3, 1]`、熵权 `[0.435815, 0.564185]`、名次 `[1, 3, 2]`；非法方向 `+x` 退出码 **1** 并报 `equipment.CsvError`。
- `python validation/compare.py`：退出码 **0**；固定设备案例 VM 与原生各通过 22 项；M4 53 项代表用例 VM 与原生全部通过；原生 301 用例全量对照（147,964 项检查）**0 失败**，名次 **276/276** 一致，47 组性质对照全部通过（最大漂移 `7.094e-12`）：
  - `normalized`：`2.553e-16` / rel `2.746e-16` (2 ULP)
  - `entropy`：`2.008e-16` / rel `3.460e-16` (3 ULP)
  - `weights`：`1.708e-16` / rel `6.333e-16` (4 ULP)
  - `d_plus`：`1.960e-16` / rel `7.017e-13` (3491 ULP，源于 `f64` 中 `1 - z` 条件数放大，远低于 `1e-10` 契约)
  - `d_minus`：`1.500e-16` / rel `5.823e-16` (4 ULP)
  - `scores`：`2.305e-16` / rel `4.869e-16` (4 ULP)
  - 极端压力分类（54,810 项）：最大绝对误差 `1.960e-16`，最大相对误差 `4.573e-16`（≤3 ULP）。

## 本地命令

~~~powershell
cd D:\BloodModel
$env:BLOOD_NO_VERDICT_CACHE = '1'
.\test.cmd
. .\env.ps1
python validation/compare.py
blood run equipment.main
blood run equipment.main -- validation/case.csv +-
blood bench bench/mcdm_bench
~~~

## 关键文件

- `workspace.blood`：工作区清单（`packages/mcdm`、`examples/equipment`、`bench/mcdm_bench`）
- `packages/mcdm/matrix.blood` / `matrix_tests.blood`：M1 矩阵校验与极差标准化（10 测试）
- `packages/mcdm/topsis.blood` / `topsis_tests.blood`：M2 手动赋权 TOPSIS、共享 `CompSum`/`checked_bounds`、单遍补偿范数 + 冷路径缩放与竞赛排名（10 测试）
- `packages/mcdm/entropy.blood` / `entropy_tests.blood`：M3 熵权与 `entropy_topsis` 组合入口、精确 2 的幂次缩放与双路径高精度熵（10 测试）
- `packages/mcdm/stability_tests.blood`：M4/M5 性质测试、极端压力、2 的幂次缩放与极小间隙防下溢测试（13 测试）
- `packages/mcdm/lib.blood`：基础距离与冒烟测试（4 测试）
- `examples/equipment/`：可运行设备选型与 CSV CLI 示例（6 测试）
- `bench/mcdm_bench/`：`blood bench` 基准套件（8 项）
- `validation/case.csv`、`reference.py`、`expected.json`：固定 50 位 Decimal 基准对照（禁止自动覆写）
- `validation/m4_suite.py`、`compare.py`：M4 80 位 Decimal 独立参考、301 用例批量对照与跨语言精度报告
- `README.md`、`CHANGELOG.md`、`.github/workflows/ci.yml`：双语快速入门、变更日志与 CI 配置

## 决策与测试基准

按行存储 `f64`，行代表方案，列代表指标。`normalize` 自动校验，保留输入顺序、原始列号及 `constant` 掩码。常量列置零，后续赋权忽略，全常量报 `NoVariation`，极差溢出报 `RangeOverflow`。错误坐标从 0 开始。

`validation/case.csv`、`reference.py`、`expected.json` 为固定对照，禁止自动刷新基准。`topsis` 与 `entropy_topsis` 均不重复归一化；`entropy_topsis` 只执行一次 `checked_bounds`。`1e-12` 并列边界不链式扩张，且已知 `0.5 - (0.5 - 1e-12)` 在二进制浮点中约为 `1.0000889e-12 > 1e-12`。

### Linux (`snkh`) 实测结果（2026-12-25）

- 环境：`snkh`（Ubuntu x86_64，Linux `7.0.0-48-generic`，Ubuntu Clang `21.1.8`，Python `3.14.4`）。因 `snkh` 直连 `release-assets.githubusercontent.com` 失败，已从 Windows 下载并校验 SHA256（`22bc7b4896607dfc0d69dab91db54416b94367b81646e77d12054f682866ec9a`）后上传至 `~/blood-sdk/`，工作区快照解压至 `~/BloodModel/`。
- **发现并修复 CI 真实缺陷**：`blood-0.0.23-linux-x86_64.tar.gz` 解压后 `blood` 二进制位于根目录（`blood-sdk/blood`），而非 `*/bin/blood`。已修复 `.github/workflows/ci.yml` 的查找表达式（`find ... -type f -name blood -executable -print -quit`）并补充 `clang` / `lld` 安装守卫。
- **全部通过**（`BLOOD_NO_VERDICT_CACHE=1`）：
  - `blood --version`：`blood 0.0.23 (#304e45c1, store vintage #ce5d0f30)`
  - `blood check`：通过
  - `blood lint`：`0 lint findings`
  - `blood test --engine vm`：**52/52 通过**（0 失败 / 0 拒绝）
  - `blood test`（native）：**52/52 通过**（0 失败 / 0 拒绝）
  - `blood run equipment.main` 与 `blood run equipment.main -- validation/case.csv +-`：输出与 Windows 完全一致
  - `python3 validation/compare.py`：退出码 **0**；固定案例 VM 与原生各通过 22 项；M4 53 项代表用例 VM 与原生全部通过；原生 301 用例全量对照（147,964 项检查）**0 失败**，名次 **276/276** 一致，47 组性质对照全部通过（最大漂移 `7.094e-12`）：
    - `normalized`：`2.485e-16` / rel `2.746e-16` (2 ULP)
    - `entropy`：`2.008e-16` / rel `3.460e-16` (3 ULP)
    - `weights`：`1.708e-16` / rel `6.333e-16` (4 ULP)
    - `d_plus`：`1.960e-16` / rel `7.017e-13` (3491 ULP，源于 `f64` 中 `1 - z` 条件数放大)
    - `d_minus`：`1.500e-16` / rel `5.823e-16` (4 ULP)
    - `scores`：`2.305e-16` / rel `4.869e-16` (4 ULP)
    - 极端压力分类（54,810 项）：最大绝对误差 `1.960e-16`，最大相对误差 `4.573e-16`（≤3 ULP）

### GitHub 仓库与 CI 实测结果（2026-12-25）

- 已创建公开仓库：`https://github.com/snkh0111/BloodModel`（`origin` → `https://github.com/snkh0111/BloodModel.git`），已推送 `main`（初始提交 `f55263a`，Linux 实测文档提交 `fc88232`）。
- 已按用户要求将 `README.md` 重写为纯英文、克制直观的工程化风格（含 CI badge、Requirements、Quickstart、Usage、API、Numerical Contract、Example CLI、Verification and Benchmarks、Layout），已同步推送至 GitHub。
- GitHub Actions `Blood MCDM`（`ubuntu-24.04`，run `51786422804`）：**全部通过（44s）** — `Ensure Clang is available`、`Install Blood 0.0.23`、`Check, lint, and test workspace`、`Run equipment example`、`Cross-language Python comparison` 均为绿色。
  - 注：仅有 `actions/checkout@v4` 的 Node.js 20 弃用提示（非失败）。

## 未验证项

- `blood bench --compare` 尚未改写为与迭代次数无关的稳定校验和。
- `v0.1.0` Git tag / GitHub Release 尚未创建（待用户确认是否正式打 tag 发布）。

## 下一步

1. 如需正式发布 `v0.1.0`，打 tag `v0.1.0` 并推送 / 创建 GitHub Release。
2. 如后续继续迭代 `v0.2.0`，按开发计划评估 CRITIC 或 AHP 赋权模块，并顺带将 CI 的 `actions/checkout@v4` 升级为较新主版本。
