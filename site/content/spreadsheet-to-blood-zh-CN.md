# 同一组数据，为什么换个权重第一名就变了？用 Blood 和 WebAssembly 构建在线决策分析工具

做课程设计、设备选型或数学建模评价时，很多人都会遇到一个困惑：**输入表格一个字没改，公式也是标准的 TOPSIS，但换了一种赋权方式，排第一的方案就变了。**

如果报告里只贴一张最终排名表，不摊开标准化矩阵、信息熵、权重和理想解距离，读者根本无从判断这个结论稳不稳，也没法独立复算。

[BloodModel](https://github.com/snkh0111/BloodModel) 由 [snkh0111](https://github.com/snkh0111) 发起并整体规划，最初的出发点很直接：探索新兴语言 [Blood](https://github.com/anomalyco/blood) 在数学建模与科学计算领域的实际能力边界。多准则决策分析既贴近真实选型问题，又对数值可靠性和可复现性有明确要求，因此被选作第一阶段的切入点。

这篇文章用仓库里固定的一组三设备教学数据，带你直接在浏览器里算明白“为什么换个权重第一名就变了”，再介绍它背后的本地 WebAssembly 计算机制与原生 Blood 复算流程。

- **[在线体验 Playground（免安装、无需登录）](https://snkh0111.github.io/BloodModel/playground/?lang=zh)**
- **[设备选型完整实战教程](https://github.com/snkh0111/BloodModel/blob/main/docs/tutorials/equipment-selection.zh-CN.md)**
- **[开源仓库与验证脚本](https://github.com/snkh0111/BloodModel)**

---

## 一、先看一组可直接复制的三设备数据

仓库基准文件 [`validation/case.csv`](https://github.com/snkh0111/BloodModel/blob/main/validation/case.csv) 存了一组简洁的合成教学算例：三台候选设备在**性能**（效益型，越大越好）与**成本**（成本型，越小越好）两个指标上互相牵制。

| 原始行号 | 方案 | 性能（↑ 效益型） | 成本（↓ 成本型） |
| ---: | --- | ---: | ---: |
| 1 | A | 60 | 100 |
| 2 | B | 75 | 130 |
| 3 | C | 90 | 140 |

直觉上看，A 最便宜但性能最低，C 性能最高但最贵，B 夹在中间。因为两列指标方向相反、量纲不同，必须先用 Min-Max 极差法把它们统一映射到 `[0, 1]`（数值越大越优）：

- **设备 A：** `z = (0.00, 1.00)`
- **设备 B：** `z = (0.50, 0.25)`
- **设备 C：** `z = (1.00, 0.00)`

如果某一列全部取值相同，BloodModel 会将该列标记为常数列并置归一化值为 `0.0`（后续对应熵权为 `0.0`）；只有当**所有**列都为常数时，才会返回 `MatrixError.NoVariation`。

---

## 二、为什么换个权重，第一名就变了？

在完全相同的归一化矩阵上，我们分别运行三种常见的赋权方式。注意：BloodModel 始终按**原始输入行顺序**返回 `ranks`（即 `[A, B, C]`），遇到并列时采用非链式竞赛排名（例如两个方案并列第 1，则下一个是第 3 名）：

| 赋权方式 | 权重 `[性能, 成本]` | 贴近度得分 `[A, B, C]` | 排名 `[A, B, C]` | 排序关系 |
| --- | --- | --- | --- | --- |
| **熵权 TOPSIS**（反映样本离散度） | `[0.435815, 0.564185]` | `[0.564185, 0.352908, 0.435815]` | **`[1, 3, 2]`** | `A > C > B` |
| **手动权重**（`[0.7, 0.3]`） | `[0.700000, 0.300000]` | `[0.300000, 0.462445, 0.700000]` | **`[3, 2, 1]`** | `C > B > A` |
| **等权重**（`[0.5, 0.5]`） | `[0.500000, 0.500000]` | `[0.500000, 0.382782, 0.500000]` | **`[1, 3, 1]`**（并列） | `A = C > B` |

这组结果很适合拿来澄清两个常见误区：

1. **熵权不等于“客观重要性”。** 归一化后的性能（`0, 0.5, 1`）等间距分布，占比为 `[0, 1/3, 2/3]`，信息熵为 `0.579380`；归一化后的成本（`1, 0.25, 0`）更集中于单个方案 A（占比 `[0.8, 0.2, 0]`），信息熵更低（`0.455486`），所以拿到了更高的熵权（`0.564185`）。但这只说明成本列在当前样本里区分度更高，**并不代表业务上成本比性能更重要**。
2. **第一名易主，不代表排名完全逆序。** 性能权重提高至 70% 后，**C** 取代 **A** 成为第一名，**A** 从第一名下降至第三名，**B** 从第三名上升至第二名。两种结果里 **C** 始终排在 **B** 前面，因此 `[1, 3, 2]` 与 `[3, 2, 1]` 并不构成完全逆序；等权模式下 **A** 与 **C** 则以 `0.500000` 并列第一。

此外，在重新计算熵权的情况下，TOPSIS 结果还依赖**候选集本身**和**归一化方式**——增删备选方案可能改变指标的分布、归一化边界和熵权，进而影响最终得分及排名。即使各列极值保持不变，样本分布的变化仍可能影响熵权。

---

## 三、从 Excel 粘贴到浏览器本地计算

打开 [BloodModel Playground（中文）](https://snkh0111.github.io/BloodModel/playground/?lang=zh)，页面默认加载的就是上面的三台设备，打开即可看到全部中间步骤与结果：

1. 从 Excel 或电子表格复制一块矩形数值区域（制表符分隔）。
2. 点击**从 Excel 粘贴**（或直接修改单元格），在导入预览中确认内容。
3. 检查每列的**效益型 / 成本型**方向，然后切换熵权法或手动权重重新计算。

![BloodModel 中文工作台在浏览器本地运行 Blood WebAssembly 计算默认 3×2 设备评价矩阵]({{BASE}}/assets/showcase/playground-zh-desktop.png)

页面同时展示归一化热力图、正负理想解距离散点图（`D+` 与 `D-`）及得分明细表，方便直观核对每台设备为什么排在前面或后面。

![归一化热力图、正负理想解距离散点图与得分明细表]({{BASE}}/assets/showcase/playground-results-visual.png)

### 数据边界与安全细节

- 网站静态资源由 GitHub Pages 托管，浏览器下载 HTML、CSS、JavaScript、图标和 `model.wasm` 时会产生常规 HTTP 请求。
- 你的**输入矩阵和计算结果只留在浏览器本地内存中**，不会发送到后端 API、WebSocket 或第三方统计服务。
- 当前实验性浏览器接口限制输入规模为：`2–10,000` 行、`1–512` 列、总数不超过 `100,000` 单元格（剪贴板粘贴上限为 `8 × 1024 × 1024` UTF-16 编码单元）。
- 导出 CSV 时自动附加 UTF-8 BOM 以避免 Excel 中文乱码，并对以 `=`、`+`、`@`、`-` 或控制字符开头的文本单元格前置单引号 `'`，降低电子表格公式注入风险。

---

## 四、浏览器里是怎么直接运行 Blood 算法的？

BloodModel 把所有数学逻辑集中维护在原生 Blood 库 [`packages/mcdm/`](https://github.com/snkh0111/BloodModel/tree/main/packages/mcdm) 中，再通过轻量封装（[`bindings/wasm/`](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/README.md)）将 Blood **`0.0.23`** 编译为 `wasm32-unknown-unknown` 目标模块。

对使用者来说，只需了解三个关键设计：

- **零外部导入：** 编译出的 `model.wasm` 不依赖 JS 胶水或 WASI 导入，初始化时校验 ABI 版本（`bm_abi_version() === 1`）即可调用。
- **扁平连续内存帧（ABI v1）：** 通过单块连续 `f64` 缓冲区传入数据与参数、读取结果，并在 `finally` 中释放内存。
- **Web Worker 隔离执行：** 浏览器客户端（[`bindings/wasm/browser/`](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/browser/README.md)）把计算放在独立的 module Web Worker 中执行，**不提供主线程回退**；如果取消任务、超时或触发异常，会直接终止该 Worker，避免界面卡死。

关于体积，需要把两个口径严格分开：

| 产物口径 | 未压缩大小 | 说明 |
| --- | ---: | --- |
| **核心计算模块 `model.wasm`** | `44,278` 字节（`43.24` KiB） | 线上发布的原始二进制（`SHA-256: f5d3ec0a...`） |
| **Playground 全部静态资源（18 个文件）** | `160,136` 字节（`156.38` KiB） | 含 HTML、CSS、SVG 图标、全部 JS/MJS 与 `model.wasm` |

`43.24 KiB` 指的是未压缩的 `model.wasm` 核心模块，不是整个网页体积。页面未引入第三方前端框架、远程字体或统计 SDK；实际网络传输大小随 HTTP 压缩协商而异。

---

## 五、一键生成可独立复算的 Blood 工程

当矩阵规模不超过 **1,000 个单元格**时，你可以在 Playground 里直接生成一套包含 **3 个文件** 的独立 Blood 工程：

- `main.blood`：只嵌入数值输入、指标方向和必要的手动权重（不含文本标签或预计算得分），同时打印精确 `f64` 数值与 IEEE 754 `u64` 位模式（`std.f64.to_bits`）；
- `package.blood`：将 `mcdm` 依赖锁定到 `v0.2.0` 标签；
- `README.md`：编译运行与输出索引说明。

![在 Playground 中生成独立的 3 文件 Blood 复算工程]({{BASE}}/assets/showcase/playground-code-gen.png)

把这三个文件放进同一个新建目录（不要放在现有 Blood 工作区内部），本机安装 **Blood `0.0.23`**、**Clang `16+`** 和 **Git** 后，依次运行：

```sh
blood pkg lock
blood check
blood lint
blood build
blood run
```

下面这段最小 Blood 程序与上面表格中的等权 / 熵权结果一一对应，已直接在仓库中编译验证：

```blood
namespace my_app

pub fn main() fails { std.sys.IoError, mcdm.MatrixError, mcdm.TopsisError } {
    provide { std.sys.Host } {
        let m = mcdm.DecisionMatrix {
            rows: 3,
            cols: 2,
            directions: [.Benefit, .Cost],
            values: [60.0, 100.0, 75.0, 130.0, 90.0, 140.0],
        }
        let auto = mcdm.entropy_topsis(m)?
        let equal = mcdm.topsis(auto.normalized, [1.0, 1.0])?
        assert equal.ranks == [1, 3, 1]
        assert auto.evaluation.ranks == [1, 3, 2]
        std.sys.Stdio.write_out(std.bytes.of_str(
            "entropy ranks: ${auto.evaluation.ranks[0]}, ${auto.evaluation.ranks[1]}, ${auto.evaluation.ranks[2]}\n"
        ))?
    }
}
```

对于超过 `1,000` 个单元格（最高 `100,000` 单元格）的大矩阵，浏览器计算和 CSV/TSV 导出依然可用；代码生成限制在 `1,000` 单元格以内，是为了避免内联字面量编译开销过大。

---

## 六、数值验证与已知限制

BloodModel 按不同精度分层验证计算结果：

1. **固定案例参考（`validation/reference.py`）：** 用 **50 位** Python `Decimal` 复算 `validation/case.csv`，与 `validation/expected.json` 逐项核对。
2. **完整库级验证套（`validation/compare.py`）：** 调用 `m4_suite.py`，在 **80 位** Python `Decimal` 精度与 `|a - b| <= 1e-12 + 1e-10 * |b|` 容差下完成 **301 个用例**、**147,964 项检查**（`147,952` 项数值检查 + `12` 项错误契约检查），**0 失败**、**276/276 排名精确一致**、**47 组性质对照**。
3. **生产 WASM 一致性对照（`bindings/wasm/parity.py`）：** 在上述 301 个用例基础上增加 9 个绑定专项用例（共 **310 个用例**）。对 `native_decimal`、`wasm_decimal` 和 `wasm_native` 三组配对各检查 **148,092 项数值**、**281/281 排名精确一致**、**47 组性质对照**和 **14 项错误检查**，全部 **0 失败**。

你可以在克隆仓库后自行复算：

```sh
python3 validation/reference.py
blood run equipment.main
blood test --engine vm
blood test
python3 validation/compare.py
```

### 已知限制

- **容差验证不等同于形式化零误差证明：** 在测试集和容差内通过校验，不能证明所有可能 IEEE 754 浮点输入都绝对零误差。
- **Blood 仍处早期阶段（`0.0.23`）：** 上游 Blood 编译器迭代很快，BloodModel 为保持稳定性将生产环境与 Playground 固定在 `0.0.23`，WASM 绑定和 Playground 均标注为实验性。
- **浏览器与设备覆盖：** 自动化验证覆盖桌面版 Chromium、Firefox 与 Playwright WebKit，尚未在真实物理手机和原生 Safari 上完成全面测试。
- **Excel 15 位精度上限：** Excel 解析 CSV 数字时会截断至最多 15 位有效数字；如需比特级复现，请使用生成的 Blood 独立工程输出的 IEEE 754 位整数。

![BloodModel Playground 移动端 390x844 自适应界面]({{BASE}}/assets/showcase/playground-mobile.png)

---

## 在线体验与复算入口

- **[在线体验 Playground（中文）](https://snkh0111.github.io/BloodModel/playground/?lang=zh)**
- **[设备选型完整实战教程](https://github.com/snkh0111/BloodModel/blob/main/docs/tutorials/equipment-selection.zh-CN.md)**
- **[数值验证与误差契约](https://github.com/snkh0111/BloodModel/blob/main/docs/validation.md)**
- **[WebAssembly 绑定与 ABI v1](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/README.md)**
- **[GitHub 仓库（`snkh0111/BloodModel`）](https://github.com/snkh0111/BloodModel)**

*透明说明：AI 工具辅助了本文的起草与编辑。文中所有技术主张均有公开链接的源码和验证材料作为依据。*
