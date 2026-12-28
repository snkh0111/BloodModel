# From a Spreadsheet to Reproducible Blood Code in the Browser

*How a 43 KiB WebAssembly module powers multi-criteria decision analysis.*

When a spreadsheet ranking picks one option and someone asks *how* you got that number, a single column of final scores is rarely enough. Criterion directions, normalization bounds, weighting assumptions, and rounding details all affect the outcome—and hidden formulas are hard for another person to audit or re-run independently.

I started [BloodModel](https://github.com/snkh0111/BloodModel) to explore how far [Blood](https://github.com/anomalyco/blood) could go in mathematical modeling and scientific computing. I chose multi-criteria decision analysis as the starting point because it combines practical decision problems with numerical reliability and reproducibility.

This article explains how BloodModel takes a decision matrix straight from a spreadsheet, evaluates it locally inside a browser Web Worker using a **44,278-byte (`43.24 KiB`, uncompressed)** zero-import WebAssembly module compiled from native Blood `0.0.23`, and generates standalone Blood source code that anyone can compile and verify locally.

- **[Try the Playground](https://snkh0111.github.io/BloodModel/playground/)** (runs locally in your browser; no installation or sign-in)
- **[Equipment Selection Tutorial](https://github.com/snkh0111/BloodModel/blob/main/docs/tutorials/equipment-selection.md)** (full step-by-step math walkthrough)
- **[Source & Validation Suite](https://github.com/snkh0111/BloodModel)**

---

## 1. Why Reproducibility Matters in Decision Modeling

Multi-criteria decision analysis (MCDA/MCDM) methods such as **TOPSIS** (*Technique for Order of Preference by Similarity to Ideal Solution*) are widely used in engineering trade-offs, procurement evaluations, and mathematical modeling courses. Yet spreadsheet workflows often hide critical steps:

- A cost column gets oriented as a benefit column by mistake.
- When entropy weights are recomputed, changing the candidate set may shift min–max bounds, alter the sample distribution, and change the resulting entropy weights.
- Excel parses CSV numbers to at most 15 significant decimal digits, dropping the 16th–17th digits of IEEE 754 `f64` values.
- Only the final ranking is pasted into a report, without intermediate normalized values, entropies, weights, or ideal distances.

To make every number inspectable and reproducible, BloodModel keeps one native Blood mathematical core (`packages/mcdm/`) and uses it in two places: directly as a native Blood library (`v0.2.0`) and compiled to WebAssembly for the browser Playground.

---

## 2. A Three-Device Case You Can Recompute by Hand

Consider the compact synthetic teaching example stored in [`validation/case.csv`](https://github.com/snkh0111/BloodModel/blob/main/validation/case.csv). Three hypothetical devices are evaluated across **Performance** (benefit, higher is better) and **Cost** (cost, lower is better):

| Original Row | Device | Performance (↑ Benefit) | Cost (↓ Cost) |
| ---: | --- | ---: | ---: |
| 1 | A | 60 | 100 |
| 2 | B | 75 | 130 |
| 3 | C | 90 | 140 |

First, Min-Max normalization maps every column onto `[0, 1]` so larger normalized values are always better:

- **A:** `z = (0.00, 1.00)`
- **B:** `z = (0.50, 0.25)`
- **C:** `z = (1.00, 0.00)`

If a single criterion is constant across all alternatives, `mcdm.normalize` marks it constant with normalized values `0.0` (yielding zero entropy weight downstream); only when **all** criteria are constant does it return `MatrixError.NoVariation`.

---

## 3. From Spreadsheet Paste to Local Browser Calculation

In the [BloodModel Playground](https://snkh0111.github.io/BloodModel/playground/), this three-device matrix is loaded by default so you can inspect the full output immediately. To test your own data:

1. Copy a rectangular numeric range from Excel or Google Sheets (tab-separated values).
2. Click **Paste from Excel** (or edit cells directly) and confirm the preview.
3. Verify each column's optimization direction (**Benefit** or **Cost**).

![BloodModel Playground running Entropy-TOPSIS locally on the default 3-device matrix]({{BASE}}/assets/showcase/playground-en-desktop.png)

Results show the normalized matrix heatmap, positive and negative ideal distance scatter plot (`D+` vs. `D-`), closeness scores, and ranks side by side so you can trace *why* a device moved up or down rather than reading a black-box score.

![Normalized heatmap, TOPSIS ideal distance scatter plot, and score table in the Playground]({{BASE}}/assets/showcase/playground-results-visual.png)

### Data boundary and input limits

- Static hosting (GitHub Pages) serves the HTML, CSS, JavaScript, SVG icon, and `model.wasm` files and observes standard HTTP requests.
- Matrix inputs and calculation results stay in browser memory. They are **not** sent to a backend API, WebSocket, or third-party analytics endpoint.
- The WebAssembly ABI and Playground enforce bounded inputs: `2–10,000` rows, `1–512` columns, and at most `100,000` cells (with a `8 × 1024 × 1024` UTF-16 code-unit paste limit).
- CSV exports include a UTF-8 BOM for Excel compatibility and prefix cells that could trigger spreadsheet formula execution (`=`, `+`, `@`, `-`, or control characters) with a leading single quote (`'`).

---

## 4. How Weighting Changes the Preferred Option

Running TOPSIS on the exact same normalized matrix produces very different results depending on the weights you choose. Notice that BloodModel always reports `ranks` in **original input row order** (`[A, B, C]`), using non-chaining competition ranking (`1, 3, 1` when two options tie for first):

| Weighting Scheme | Weights `[Performance, Cost]` | Scores `[A, B, C]` | Ranks `[A, B, C]` | Ordering |
| --- | --- | --- | --- | --- |
| **Entropy-TOPSIS** (data dispersion) | `[0.435815, 0.564185]` | `[0.564185, 0.352908, 0.435815]` | **`[1, 3, 2]`** | `A > C > B` |
| **Manual weights** (`[0.7, 0.3]`) | `[0.700000, 0.300000]` | `[0.300000, 0.462445, 0.700000]` | **`[3, 2, 1]`** | `C > B > A` |
| **Equal weights** (`[0.5, 0.5]`) | `[0.500000, 0.500000]` | `[0.500000, 0.382782, 0.500000]` | **`[1, 3, 1]`** (tie) | `A = C > B` |

Two takeaways matter in practice:

1. **Entropy weights reflect dispersion, not importance.** Normalized Performance (`0, 0.5, 1`) is evenly spaced, with proportions `[0, 1/3, 2/3]` and entropy `0.579380`. Normalized Cost (`1, 0.25, 0`) is more concentrated on a single option (`[0.8, 0.2, 0]`), giving lower entropy (`0.455486`) and therefore a higher weight (`0.564185`). That does not mean cost is more important to your business.
2. **Changing weights can shift the top choice without being a full reversal.** With a 70% weight on performance, **C** becomes the preferred option, while **A** falls from first to third place and **B** rises from third to second place. Because **C** remains ahead of **B** in both `[1, 3, 2]` and `[3, 2, 1]`, the two rankings are not exact inverses of one another. Under equal weights, **A** and **C** tie at `0.500000`.

Rankings also depend on the candidate set itself: when entropy weights are recomputed, adding or removing an alternative may alter criterion distributions, normalization bounds, and entropy weights, which can change final scores and rankings. Even if column minima and maxima stay the same, changes in the sample distribution can still affect entropy weights.

---

## 5. Compiling Native Blood to a 43 KiB Zero-Import WASM Module

BloodModel keeps the mathematical implementation in [`packages/mcdm/`](https://github.com/snkh0111/BloodModel/tree/main/packages/mcdm) and wraps it with a thin experimental binding in [`bindings/wasm/`](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/README.md).

The build pipeline compiles native Blood **`0.0.23`** to `wasm32-unknown-unknown` via Clang and `wasm-ld`:

- **Zero host imports:** Fresh module instantiation requires no JS glue or WASI imports. Initialization rejects any module with non-empty `WebAssembly.Module.imports(module)`, calls `__wasm_call_ctors()` once, and verifies `bm_abi_version() === 1`.
- **Single flat `f64` ABI frame (ABI v1):** Instead of nested struct marshaling, the caller allocates one contiguous little-endian `f64` buffer with `blood_alloc(8 * slots, 16)`, writes inputs, directions (or constant masks), and optional weights, calls `bm_run(op, rows, cols, ptr, slots)`, reads the outputs on status `0`, and frees the frame in a `finally` block with `blood_free`.
- **Six explicit operations:** `normalize`, `entropy_weights`, `topsis`, `entropy_topsis`, `topsis_normalized`, and `entropy_weights_normalized`.

### Module size vs. total page assets

Published byte sizes should distinguish the raw WebAssembly binary from the full Playground static bundle:

| Artifact | Uncompressed Size | Basis |
| --- | ---: | --- |
| **`model.wasm` (core Blood module)** | `44,278` bytes (`43.24` KiB) | Exact published binary (`SHA-256: f5d3ec0a...`) |
| **All Playground static assets (18 files)** | `160,136` bytes (`156.38` KiB) | Sum of HTML, CSS, SVG icon, JS/MJS modules, and `model.wasm` |

The WebAssembly core itself is `43.24 KiB` uncompressed—not the entire web page. No third-party JavaScript frameworks, remote fonts, or tracking SDKs are bundled. Actual network transfer bytes vary with HTTP compression (`gzip`/`br`) and client negotiation.

---

## 6. Web Worker Isolation in the Browser

The Playground uses the experimental [Browser SDK](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/browser/README.md) (`client.mjs` + `worker.mjs`) to keep the UI responsive:

```text
Playground UI (HTML/CSS/ES modules)
    |
    v
Browser SDK (client.mjs) --[postMessage + timeout / AbortSignal]--> Module Web Worker (worker.mjs)
                                                                            |
                                                                            v
                                                                     adapter.mjs (ABI v1 f64 frame)
                                                                            |
                                                                            v
                                                                     model.wasm (Blood 0.0.23, zero imports)
```

There is **no main-thread fallback**: if `Worker` or `WebAssembly.compile` is unavailable, the client fails explicitly with `UNAVAILABLE`. When a user cancels a run, hits a timeout, or encounters a fatal WebAssembly trap, the client terminates the Worker cleanly instead of queuing messages behind a blocked synchronous call.

---

## 7. Generating Runnable Native Blood Code

For any matrix up to **1,000 cells** (`rows * cols <= 1000`), the Playground can generate a standalone 3-file Blood project locally in your browser:

- `main.blood` — embeds only numeric inputs, directions, and manual weights (no text labels, no precomputed scores) and prints exact `f64` values alongside IEEE 754 `u64` bit patterns (`std.f64.to_bits`).
- `package.blood` — pins `mcdm` to the Git tag `v0.2.0` (`packages/mcdm`).
- `README.md` — build and run instructions.

![Standalone 3-file Blood project code generation panel in the Playground]({{BASE}}/assets/showcase/playground-code-gen.png)

Save all three files together in a fresh directory outside any existing Blood workspace. With **Blood `0.0.23`**, **Clang `16+`**, and **Git** installed (the first `blood pkg lock` requires network access to fetch `v0.2.0`), run:

```sh
blood pkg lock
blood check
blood lint
blood build
blood run
```

Inside a Blood program, calling `mcdm` directly takes only a few lines (this exact example is verified in the repository):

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

Matrices larger than `1,000` cells (up to `100,000` cells) still support full browser computation and CSV/TSV export; code generation is capped at `1,000` cells to keep inline literal compilation bounded.

---

## 8. Numerical Validation, Reproduction, and Known Limitations

BloodModel verifies its math across three distinct reference layers:

1. **Fixed fixture (`validation/reference.py`):** Evaluates `validation/case.csv` with **50-digit** Python `Decimal` precision and checks against `validation/expected.json`.
2. **Full library validation suite (`validation/compare.py`):** Runs `m4_suite.py` with **80-digit** Python `Decimal` precision using tolerance `|a - b| <= 1e-12 + 1e-10 * |b|`: **301 cases**, **147,964 checks** (`147,952` numerical + `12` error-contract checks), **0 failures**, **276/276 exact rank matches**, and **47 property pairs**.
3. **Production WASM parity suite (`bindings/wasm/parity.py`):** Adds 9 parity-specific cases to the 301-case suite (**310 cases total**). Comparing `native_decimal`, `wasm_decimal`, and `wasm_native` checks **148,092 numeric values**, **281/281 exact rank matches**, **47 property pairs**, and **14 error checks** per pair with **0 failures**.

You can reproduce the checks locally from a clone of the repository:

```sh
python3 validation/reference.py
blood run equipment.main
blood test --engine vm
blood test
python3 validation/compare.py
```

### Known limitations

- **Empirical parity is not a formal proof:** Passing specified test suites within `1e-12 + 1e-10 * |b|` does not prove exact equality or zero floating-point error across every possible IEEE 754 input.
- **Blood is pre-alpha (`0.0.23`):** BloodModel pins production builds and the Playground to Blood `0.0.23` for stability while upstream Blood continues evolving rapidly. Both the WASM binding and the Playground are labeled experimental.
- **Browser and device coverage:** Automated browser tests cover desktop Chromium, Firefox, and Playwright WebKit. Physical mobile devices and native Safari have not been exhaustively verified.
- **Benchmark scope:** Any speedup figures published in the repository (such as `v0.2.0`'s adaptive ranking improvement on `1M × 10` TOPSIS) compare BloodModel against its own prior sort on single-threaded Windows 11—not against Rust or NumPy. Dedicated bare-metal Linux performance reproduction remains pending.

![BloodModel Playground mobile layout on a 390x844 viewport]({{BASE}}/assets/showcase/playground-mobile.png)

---

## Try It and Verify

- **[Try the Playground](https://snkh0111.github.io/BloodModel/playground/)**
- **[Equipment Selection Tutorial](https://github.com/snkh0111/BloodModel/blob/main/docs/tutorials/equipment-selection.md)**
- **[Validation & Numerical Contract](https://github.com/snkh0111/BloodModel/blob/main/docs/validation.md)**
- **[WebAssembly Binding & ABI v1](https://github.com/snkh0111/BloodModel/blob/main/bindings/wasm/README.md)**
- **[GitHub Repository (`snkh0111/BloodModel`)](https://github.com/snkh0111/BloodModel)**

*Disclosure: AI tools assisted with drafting and editing this article. Technical claims are supported by the linked source code and validation material.*
