# Equipment Selection Tutorial: Entropy-TOPSIS vs. Manual Weights

This end-to-end walkthrough demonstrates how to evaluate three candidate equipment options with **BloodModel** using both **Shannon Entropy-TOPSIS** (data-driven dispersion weights) and **manual-weight TOPSIS** (explicit decision-maker preference).

> **Synthetic Teaching Example:** The numbers below are a compact synthetic benchmark (`validation/case.csv`) created for teaching and cross-language verification. They do **not** represent real enterprise procurement quotes, vendor specifications, or production performance data.

---

## 1. Decision Problem Statement

Suppose a small engineering team is comparing three candidate equipment models (**A**, **B**, and **C**) across two conflicting criteria:

- **Performance** (unitless index; higher is better)
- **Cost** (unitless index; lower is better)

No single alternative dominates both criteria:
- **A** has the lowest cost (100) but the lowest performance (60).
- **C** has the highest performance (90) but the highest cost (140).
- **B** sits between them (performance 75, cost 130).

Because performance and cost pull in opposite directions and use different scales, we normalize the matrix, compute criterion weights, and score each alternative with TOPSIS.

---

## 2. Copyable Input Data (Excel / TSV / Playground)

Copy the tab-separated block below directly into Excel, Google Sheets, or the BloodModel Playground:

```tsv
Alternative	Performance	Cost
A	60	100
B	75	130
C	90	140
```

Formatted view:

| Original Row | Alternative | Performance | Cost |
|---:|:---|---:|---:|
| 1 | A | 60 | 100 |
| 2 | B | 75 | 130 |
| 3 | C | 90 | 140 |

The repository baseline fixture (`validation/case.csv`) stores the exact same matrix with Chinese headers:

```csv
方案,性能,成本
A,60,100
B,75,130
C,90,140
```

---

## 3. Criterion Directions

Set the optimization direction for every criterion before normalizing:

| Column | Criterion | Direction | Blood Enum | Meaning |
|---:|:---|:---|:---|:---|
| 1 | Performance | Benefit | `.Benefit` | Higher values are better |
| 2 | Cost | Cost | `.Cost` | Lower values are better |

---

## 4. Min-Max Normalization

BloodModel transforms each column $x_{ij}$ into the unit interval $[0, 1]$ so that larger normalized values $z_{ij}$ are always better:

- **Benefit criterion:** $z_{ij} = \dfrac{x_{ij} - \min_i x_{ij}}{\max_i x_{ij} - \min_i x_{ij}}$
- **Cost criterion:** $z_{ij} = \dfrac{\max_i x_{ij} - x_{ij}}{\max_i x_{ij} - \min_i x_{ij}}$

For our matrix:
- Performance (`min = 60`, `max = 90`, `range = 30`):
  - A: $(60 - 60) / 30 = 0$
  - B: $(75 - 60) / 30 = 0.5$
  - C: $(90 - 60) / 30 = 1$
- Cost (`min = 100`, `max = 140`, `range = 40`):
  - A: $(140 - 100) / 40 = 1$
  - B: $(140 - 130) / 40 = 0.25$
  - C: $(140 - 140) / 40 = 0$

| Original Row | Alternative | $z_{\text{Perf}}$ | $z_{\text{Cost}}$ |
|---:|:---|---:|---:|
| 1 | A | 0.00 | 1.00 |
| 2 | B | 0.50 | 0.25 |
| 3 | C | 1.00 | 0.00 |

Column sums of the normalized matrix: $S_1 = 0 + 0.5 + 1 = 1.5$, $S_2 = 1 + 0.25 + 0 = 1.25$.

> If a single criterion has zero variation ($\max_i x_{ij} = \min_i x_{ij}$), `mcdm.normalize` marks it `constant[j] = true` with normalized values `0.0` (receiving `entropy = 1.0` and `weight = 0.0` downstream). Only when **all** criteria are constant does it return `MatrixError.NoVariation`.

---

## 5. Shannon Entropy Weighting

Entropy weighting converts each normalized column into a discrete probability distribution and measures how evenly spread the values are:

1. **Proportions:** $p_{ij} = \dfrac{z_{ij}}{\sum_{i=1}^{m} z_{ij}}$ (with $m = 3$ alternatives).
2. **Normalized entropy:** $e_j = -\dfrac{1}{\ln m} \sum_{i=1}^{m} p_{ij} \ln p_{ij}$, using the convention $0 \ln 0 = 0$.
   Here $\ln 3 \approx 1.098612288668110$ and $k = 1 / \ln 3 \approx 0.910239226626837$.
3. **Divergence (information utility):** $d_j = 1 - e_j$.
4. **Entropy weights:** $w_j = \dfrac{d_j}{\sum_{k=1}^{n} d_k}$.

| Original Row | Alternative | $p_{\text{Perf}}$ | $p_{\text{Cost}}$ |
|---:|:---|---:|---:|
| 1 | A | 0 | 0.8 |
| 2 | B | 0.333333... (1/3) | 0.2 |
| 3 | C | 0.666667... (2/3) | 0 |

Resulting entropy, divergence, and weights (computed with Python `Decimal(prec=50)` and matched by `validation/expected.json`):

| Column | Criterion | Entropy $e_j$ | Divergence $1 - e_j$ | Weight $w_j$ |
|---:|:---|---:|---:|---:|
| 1 | Performance | 0.579380164286 | 0.420619835714 | 0.435814995917 |
| 2 | Cost | 0.455485915004 | 0.544514084996 | 0.564185004083 |

Sum of divergence: $\sum (1 - e_j) = 0.965133920711$.

**Why Cost receives the higher weight (0.564185 vs. 0.435815):**
Normalized **Performance** values (`0, 0.5, 1`) are evenly spaced, giving higher entropy (less concentration). Normalized **Cost** values (`1, 0.25, 0`) are more concentrated on a single option (proportions `0.8, 0.2, 0`), giving lower entropy and therefore higher dispersion weight.

---

## 6. TOPSIS Evaluation (Scenario A: Entropy-TOPSIS)

BloodModel's `mcdm.topsis` forms the weighted normalized matrix $v_{ij} = w_j z_{ij}$ and measures Euclidean distances to the positive ideal solution $v^+_j = w_j$ (corresponding to $z=1$) and negative ideal solution $v^-_j = 0$ (corresponding to $z=0$):

- $D_i^+ = \sqrt{\sum_{j=1}^{n} \big((1 - z_{ij}) w_j\big)^2}$
- $D_i^- = \sqrt{\sum_{j=1}^{n} (z_{ij} w_j)^2}$
- Closeness score: $C_i = \dfrac{D_i^-}{D_i^+ + D_i^-}$
- Rank: 1 + count of alternatives with a strictly higher score (competition ranking; ties share the same rank).

### Computed Results — Scenario A (Entropy Weights)

| Original Row | Alternative | $v_{\text{Perf}}$ | $v_{\text{Cost}}$ | $D^+$ | $D^-$ | Score $C_i$ | Rank |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 1 | A | 0.000000000000 | 0.564185004083 | 0.435814995917 | 0.564185004083 | 0.564185004083 | **1** |
| 2 | B | 0.217907497959 | 0.141046251021 | 0.475951764373 | 0.259572191487 | 0.352907868492 | **3** |
| 3 | C | 0.435814995917 | 0.000000000000 | 0.564185004083 | 0.435814995917 | 0.435814995917 | **2** |

Ranks in **original row order**: **`[1, 3, 2]`**.

---

## 7. Ranking and Result Interpretation

Under Entropy-TOPSIS:
1. **A (Rank 1, score 0.564185):** Achieves the highest closeness score because Cost carries ~56.4% of the weight and A has the lowest cost (`z_Cost = 1`).
2. **C (Rank 2, score 0.435815):** Outperforms B despite having the highest cost, because its maximum normalized performance (`z_Perf = 1`) pulls it closer to the ideal point than B's middle position.
3. **B (Rank 3, score 0.352908):** Scores lowest because its cost is already close to C's (130 vs. 140, so `z_Cost = 0.25`) while its performance only reaches halfway (`z_Perf = 0.50`).

Note that BloodModel always reports `ranks` in the **original input row order** (`[1, 3, 2]`), not sorted order.

---

## 8. Ranking Sensitivity with Manual Weights

To show how sensitive rankings are to weight assumptions, compare three weighting schemes on the exact same normalized matrix:

### Scenario B — Manual Weights (Performance = 0.7, Cost = 0.3)

| Original Row | Alternative | $v_{\text{Perf}}$ | $v_{\text{Cost}}$ | $D^+$ | $D^-$ | Score $C_i$ | Rank |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 1 | A | 0.000000000000 | 0.300000000000 | 0.700000000000 | 0.300000000000 | 0.300000000000 | **3** |
| 2 | B | 0.350000000000 | 0.075000000000 | 0.416082924427 | 0.357945526582 | 0.462444921908 | **2** |
| 3 | C | 0.700000000000 | 0.000000000000 | 0.300000000000 | 0.700000000000 | 0.700000000000 | **1** |

Ranks in **original row order**: **`[3, 2, 1]`**.

### Cross-Reference — Equal Weights (Performance = 0.5, Cost = 0.5)

| Original Row | Alternative | $v_{\text{Perf}}$ | $v_{\text{Cost}}$ | $D^+$ | $D^-$ | Score $C_i$ | Rank |
|---:|:---|---:|---:|---:|---:|---:|---:|
| 1 | A | 0.000000000000 | 0.500000000000 | 0.500000000000 | 0.500000000000 | 0.500000000000 | **1** (tie) |
| 2 | B | 0.250000000000 | 0.125000000000 | 0.450693909433 | 0.279508497187 | 0.382782218537 | **3** |
| 3 | C | 0.500000000000 | 0.000000000000 | 0.500000000000 | 0.500000000000 | 0.500000000000 | **1** (tie) |

Ranks in **original row order**: **`[1, 3, 1]`** (A and C tie for Rank 1; competition ranking assigns Rank 3 to B).

### Summary Comparison

| Weighting Scheme | Weights `[Perf, Cost]` | Ranks `[A, B, C]` | Top-Ranked |
|:---|:---|:---|:---|
| Scenario A: Entropy weights | `[0.435815, 0.564185]` | `[1, 3, 2]` | A |
| Scenario B: Manual weights | `[0.700000, 0.300000]` | `[3, 2, 1]` | C |
| Cross-ref: Equal weights | `[0.500000, 0.500000]` | `[1, 3, 1]` | A & C (tie) |

With a 70% weight on performance (`[0.7, 0.3]`), **C** becomes the preferred option, while **A** falls from first to third place and **B** rises from third to second place (`[1, 3, 2]` with order `A > C > B` shifts to `[3, 2, 1]` with order `C > B > A`). Note that this is not a complete reversal of the entropy ranking, because **C** remains ahead of **B** in both results. Neither ranking is mathematically "wrong"—they answer different questions.

---

## 9. Exporting CSV Safely

When exporting results from the BloodModel Playground as CSV or TSV:

- **UTF-8 BOM (`\uFEFF`):** Included in CSV downloads so Microsoft Excel opens Unicode alternative and criterion names without garbled encoding.
- **Formula injection guard:** Text fields beginning with `=`, `+`, `@`, `-` (including full-width equivalents or characters preceded by whitespace/invisible formatting characters) or control characters are prefixed with a leading single quote (`'`) so spreadsheets treat them as literal text rather than executable formulas.
- **Excel 15-digit precision limit:** Excel truncates parsed CSV numbers to 15 significant decimal digits (losing the 16th–17th digits of IEEE 754 doubles). If you need bit-exact reproducibility, do not round-trip numbers through Excel; use the generated Blood project (which prints exact IEEE 754 `u64` bit patterns via `std.f64.to_bits`).

---

## 10. Generating the 3-File Standalone Blood Project

From the Playground (or directly via `playground/src/generate.mjs`), generate the standalone runnable Blood project. It produces **three files**:

1. `main.blood` — Decision matrix literal, `mcdm` API call, and output loop printing field, 1-based index, value, and exact IEEE 754 bits.
2. `package.blood` — Standalone manifest pinning `mcdm` to Git tag `v0.2.0` (`packages/mcdm`).
3. `README.md` — Exact build/run instructions and output format notes.

> **Important:** Save **all three files together in the same new directory** outside any existing Blood workspace. Only numeric inputs are embedded in `main.blood`; text labels are intentionally omitted to prevent injection or unintended disclosure.

---

## 11. Local Compilation and Verification Commands

Requirements: **Blood `0.0.23`**, **Clang `16+`**, and **Git** (first `blood pkg lock` requires network access to fetch the `BloodModel v0.2.0` Git tag).

### A. Verify inside the standalone 3-file project directory

```sh
blood pkg lock
blood check
blood lint
blood build
blood run
```

Example Scenario A (`entropy_topsis`) output (exact `f64` value and IEEE 754 bit integer):

```text
normalized 1 0.0 0
normalized 2 1.0 4607182418800017408
normalized 3 0.5 4602678819172646912
normalized 4 0.25 4598175219545276416
normalized 5 1.0 4607182418800017408
normalized 6 0.0 0
entropy 1 0.579380164285695 4603393812129242242
entropy 2 0.4554859150035952 4601876924706236723
weights 1 0.43581499591742356 4601522564930770652
weights 2 0.5641850040825763 4603256946293585041
d_plus 1 0.43581499591742356 4601522564930770652
d_plus 2 0.475951764372644 4602245604672605799
d_plus 3 0.5641850040825763 4603256946293585041
d_minus 1 0.5641850040825763 4603256946293585041
d_minus 2 0.2595721914874637 4598347656817340658
d_minus 3 0.43581499591742356 4601522564930770652
scores 1 0.5641850040825764 4603256946293585042
scores 2 0.3529078684920941 4600029042898054364
scores 3 0.4358149959174236 4601522564930770653
ranks 1 1
ranks 2 3
ranks 3 2
```

### B. Verify inside the cloned BloodModel repository

```powershell
# Windows PowerShell (with local .tools configured)
. .\env.ps1
blood run equipment.main
```

```sh
# Linux / macOS
blood run equipment.main
```

### C. Cross-check with Python `Decimal`

```sh
python validation/reference.py
```

`validation/reference.py` computes 50-digit `Decimal` values directly from `validation/case.csv` and asserts the `[1, 3, 2]` rank order.

---

## 12. Method Limitations and Responsible Interpretation

- **Entropy weights measure dispersion, not importance:** Shannon entropy assigns higher weight to whichever criterion shows greater relative spread in the current sample. It does **not** capture organizational priorities, risk tolerance, or budget policy.
- **Rankings are conditional:** Results depend on the candidate set (adding or removing an alternative changes `min`/`max` normalization and entropy), criterion directions, normalization method, and weighting choice.
- **Avoid absolute claims:** Never describe the Rank #1 option as "objectively the best choice." Treat Entropy-TOPSIS and manual-weight TOPSIS as structured sensitivity tools to make trade-offs transparent before human review.
- **Independent verification:** Validate critical decisions with domain experts, constraint checks (hard budget or performance thresholds), and sensitivity analysis across plausible weight ranges.
