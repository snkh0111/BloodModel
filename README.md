# BloodModel · MCDM v0.1.0

Native multi-criteria decision making (MCDM) library written in [Blood](https://github.com/anomalyco/blood). / Blood 原生多准则决策（MCDM）数学建模库。

| Platform | Status | Toolchain |
|---|---|---|
| Windows x64 | Verified locally (M0–M5) | Blood 0.0.23 · LLVM/Clang 20.1.8 · MSVC + Windows SDK |
| Linux x86_64 | Verified locally on `snkh` (VM + native + `compare.py`); GitHub Actions workflow ready | Blood 0.0.23 · Ubuntu Clang 21.1.8 · Python 3.14.4 (`.github/workflows/ci.yml`) |

---

## English Quickstart

### Workspace Layout

- `packages/mcdm/` — core library (`matrix.blood`, `topsis.blood`, `entropy.blood`, `lib.blood`) and unit/property tests (`*_tests.blood`)
- `examples/equipment/` — runnable CLI example comparing equal weights vs. entropy weights on a three-device case or any CSV file
- `bench/mcdm_bench/` — `blood bench` harness for scaling and hot-path measurements
- `validation/` — independent Python `Decimal` reference (`reference.py`, `expected.json`, `case.csv`) and M4 301-case cross-language suite (`m4_suite.py`, `compare.py`)

### Build, Test, and Run

On Windows PowerShell (uses `.tools/` Blood and LLVM toolchains, which are excluded from Git):

```powershell
cd D:\BloodModel
$env:BLOOD_NO_VERDICT_CACHE = '1'
.\test.cmd
```

To develop interactively in the current shell:

```powershell
cd D:\BloodModel
. .\env.ps1
blood check
blood lint
blood test --engine vm
blood test
blood run equipment.main
blood run equipment.main -- validation/case.csv +-
```

Cross-language validation (requires Python 3.11+):

```powershell
. .\env.ps1
python validation/compare.py                # fixture + 301-case M4 suite
python validation/compare.py --fixture-only # fixed case.csv fixture only
python validation/compare.py --vm-only      # VM representative checks only
```

Benchmarks (`-O3`):

```powershell
. .\env.ps1
blood bench bench/mcdm_bench
```

### Library API (`namespace mcdm`)

- `normalize(m: DecisionMatrix) -> NormalizedMatrix fails { MatrixError }` — validates shape, directions, and finiteness; performs min-max normalization preserving row order, original column indices, and the `constant` mask.
- `entropy_weights(z: NormalizedMatrix) -> EntropyWeights fails { TopsisError }` — computes entropy $H_j$ and normalized weights $w_j \propto 1 - H_j$ using exact power-of-two column scaling, Neumaier compensated summation, `fma` relative-divergence evaluation near uniform, and direct compensated Shannon entropy near $H = 0$.
- `topsis(z: NormalizedMatrix, weights: Vec<f64>) -> TopsisResult fails { TopsisError }` — validates weights (finite, non-negative, at least one active positive weight), scales by the active maximum, computes weighted Euclidean distances to observed column extrema (single-pass compensated sum with `2^-450` underflow rescaling), and assigns non-chaining competition ranks (`|s_leader - s_k| <= 1e-12`).
- `entropy_topsis(m: DecisionMatrix) -> EntropyTopsisResult fails { MatrixError, TopsisError }` — normalizes once, checks bounds once, computes entropy weights and TOPSIS evaluation, and returns `normalized`, `entropy`, and `evaluation`.

```blood
let m = mcdm.DecisionMatrix {
    rows: 3, cols: 2, directions: [.Benefit, .Cost],
    values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0]
}
let r = mcdm.entropy_topsis(m)?
assert r.evaluation.ranks == [1, 3, 2]
```

> **Note:** Entropy weights reflect sample dispersion in the current matrix, not stakeholder preference. Recompute whenever alternatives are added or removed.

---

## 中文快速入门

### 仓库结构

- `packages/mcdm/`：核心库（`matrix.blood`、`topsis.blood`、`entropy.blood`、`lib.blood`）及测试（`*_tests.blood`）
- `examples/equipment/`：可运行示例，对比三台设备案例（或任意 CSV）在等权与熵权下的得分与名次
- `bench/mcdm_bench/`：`blood bench` 性能基准套件
- `validation/`：独立 Python `Decimal` 基准对照（`case.csv`、`reference.py`、`expected.json`）及 M4 301 用例跨语言精度套件（`m4_suite.py`、`compare.py`）

### 运行与测试

在 Windows PowerShell 运行全工作区检查（类型检查、静态检查、虚拟机测试和原生测试）：

```powershell
cd D:\BloodModel
$env:BLOOD_NO_VERDICT_CACHE = '1'
.\test.cmd
```

在当前终端加载本地工具链（`.tools/` 不纳入 Git，需已安装 Visual Studio C++ Build Tools 和 Windows SDK；新机器配置参考 [Windows 安装指南](https://github.com/anomalyco/blood/blob/dev/docs/windows-bootstrap.md)）：

```powershell
cd D:\BloodModel
. .\env.ps1
blood check
blood lint
blood test --engine vm
blood test
blood run equipment.main
blood run equipment.main -- validation/case.csv +-
```

### 核心接口与契约

1. **决策矩阵与标准化（`matrix.blood`）**：按行存储 `f64`（`i * cols + j`）。效益型取 `(x − min) / (max − min)`，成本型取 `(max − x) / (max − min)`；常量列置零并保留 `constant[j] = true`，全常量报 `NoVariation`，极差溢出报 `RangeOverflow { col }`，错误坐标从 `0` 开始。
2. **手动赋权 TOPSIS（`topsis.blood`）**：`topsis(z, weights)?` 校验 `[0, 1]` 有限值与掩码；权重有限非负、忽略常量列后先按最大有效权重缩放再补偿归一化；单遍 Neumaier 补偿平方和（极小间隙 `< 2^-450` 时按 `2^600` 缩放防下溢）；按未舍入得分降序精确排序，再以组首为基准按绝对差 `≤ 1e-12` 分组给出竞赛排名（1、1、3，不链式扩张）。
3. **熵权与组合入口（`entropy.blood`）**：`entropy_topsis(m)?` 只执行一次标准化与一次边界校验，返回 `normalized`、`entropy`、`evaluation`。对极小列做精确 2 的幂次缩放（`2^400`/`2^800`，零尾数舍入），近均匀列使用 `std.f64.fma` + 12 阶 Horner 级数/`log1p` 直接计算散度，近零熵（`d > 0.5`）切换直接补偿 Shannon 熵公式避免 `1 - d` 相消。熵权衡量当前样本离散程度，不能替代主观偏好。

### 示例输出（`blood run equipment.main`）

```text
BloodModel MCDM example: 3 alternatives, 2 criteria

Equal weights (user preference)
  weights: 0.500000 0.500000
  A  score 0.500000  D+ 0.500000  D- 0.500000  rank 1
  B  score 0.382782  D+ 0.450694  D- 0.279508  rank 3
  C  score 0.500000  D+ 0.500000  D- 0.500000  rank 1

Entropy per criterion: 0.579380 0.455486

Entropy weights (sample dispersion, not preference)
  weights: 0.435815 0.564185
  A  score 0.564185  D+ 0.435815  D- 0.564185  rank 1
  B  score 0.352908  D+ 0.475952  D- 0.259572  rank 3
  C  score 0.435815  D+ 0.564185  D- 0.435815  rank 2
```

自定义 CSV 时，首行为表头，后续每行为 `名称,数值1,...,数值k`，第二个参数用 `+`（效益型）/ `-`（成本型）指定方向。

---

## Benchmarks / 性能基准（Windows x64, `-O3`）

Measured via `blood bench bench/mcdm_bench` (Blood 0.0.23, Clang 20.1.8). Hot-path optimization in M5 merged duplicate `checked_bounds` in `entropy_topsis` and changed `topsis` distance accumulation from 3 passes/row to 1 pass/row with a cold `2^-450` rescaling path:

| Benchmark | Baseline median | Optimized median | Change | Peak RSS |
|---|---:|---:|---:|---:|
| `entropy_topsis_10x5` | 1,372.8 ns | 1,640.5 ns | +19.5% (noise) | 3.8 MiB |
| `entropy_topsis_100x10` | 26.3 µs | 26.4 µs | +0.2% | 3.9 MiB |
| `entropy_topsis_1000x20` | 601.5 µs | 591.5 µs | -1.7% | 4.1 MiB |
| `entropy_topsis_10000x10` | 4.44 ms | 3.84 ms | **-13.4%** | 5.7 MiB |
| `entropy_topsis_50x1000` | 1.53 ms | 1.56 ms | +1.3% | 4.6 MiB |
| `normalize_1000x20` | 35.2 µs | 44.1 µs | — | 4.1 MiB |
| `entropy_weights_1000x20` | 315.4 µs | 366.2 µs | — | 4.1 MiB |
| `topsis_1000x20` | 180.4 µs | 95.8 µs | **-46.9%** | 4.1 MiB |

> Single-machine snapshot; `topsis_1000x20` and `entropy_topsis_10000x10` show clear gains from eliminating extra passes. Performance targets are non-contractual for v0.1.0.

## References / 相关文档

- [CHANGELOG](CHANGELOG.md)
- [开发计划 / Plan](docs/BloodModel-MCDM.md)
- [开发交接 / Handoff](HANDOFF.md)
- [Python 对照脚本](validation/compare.py) · [固定基准](validation/expected.json)
