# BloodModel Experimental Playground

[Launch Playground](https://snkh0111.github.io/BloodModel/playground/) · [在线体验](https://snkh0111.github.io/BloodModel/playground/?lang=zh)

No installation or account is required. GitHub Pages serves static files. A Web Worker runs the Blood WebAssembly module locally without sending your matrix to a server.

The Pages build passes the standalone `BloodModel/playground` directory to both `site/build.py` and `site/audit_dist.py` with `--playground-dir`. The published HTML points to a shared content digest directory for styles, modules, the Worker and WASM. Reload to pick up a new build. Save any results first.

Edit a decision matrix, choose criterion directions and run Min-Max normalization, entropy weighting, manual TOPSIS, Entropy-TOPSIS or CRITIC-TOPSIS. The first calculation runs automatically. Edits invalidate the result; choose **Calculate** to run again. Cancel stops the Worker. A later calculation starts it again. Results are not recovered after a reload.

Switching the method keeps the matrix, names, directions and manual weights. On narrow screens a fixed bar carries the method selector, **Calculate** and the current state; it repeats the headline result only while that result is scrolled out of view, so the answer follows the thumb without ever appearing twice on one screen.

## CRITIC-TOPSIS

CRITIC-TOPSIS runs in the same Worker through `op: 'critic_topsis'`. It normalizes the raw matrix with Min-Max, weights each criterion by its contrast σ (population standard deviation of the normalized column) and its conflict with the other varying criteria (sum of `1 − r`), then ranks with TOPSIS. Information is `σ × conflict`, and a criterion's weight is its share of total information. The weights describe the data, not a preference, and no method is presented as better than another.

- The result panel lists rank, score and, per criterion, the effective weight together with σ, conflict and information. **Calculation details** adds the direction, both weight vectors and every returned quantity. **Calculation steps** explains the four formulas and substitutes the selected criterion.
- Ranking uses the returned `ranks`; display order follows the rank while every row keeps its original index. Constant criteria stay in place with weight zero. A single varying criterion takes the whole weight.
- All-constant input reports NoVariation; criteria that become perfectly parallel after the cost reversal report NoConflict. Both keep the previous result hidden and offer a concrete fix. An older module reports an unsupported operation instead of silently falling back to entropy weights.
- **Export Results** offers the input matrix, normalized matrix, the CRITIC weight detail, distances and ranking. The weight detail table is `CriterionIndex,Criterion,Direction,Constant,Sigma,Conflict,Information,CriticWeight,EffectiveWeight` in original criterion order: `Constant` is the returned 0/1 mask, `CriticWeight` is the returned `critic_weights`, and `EffectiveWeight` is the TOPSIS effective `weights`; every number is copied from the module response, never rounded for display or recomputed in JavaScript. **Generate Blood Code** writes a project that calls `mcdm.critic_topsis` and pins the public commit `e66a9698ff6374c413035d805d7ad0b71e698b60` with `rev`, because the published v0.2.0 tag has no CRITIC. Other methods keep the `v0.2.0` tag.

## Build and preview

From the repository root, use Python 3.11+ and the [WASM build prerequisites](../bindings/wasm/README.md): Blood 0.0.23 with its native build dependencies, wasm32-capable Clang and `wasm-ld` on PATH (or set `BLOOD`, `BLOOD_CC`, `BLOOD_WASM_LD`). Choose a **new** output directory, preferably outside the checkout:

```sh
python playground/build.py ../playground-preview
python playground/preview.py ../playground-preview --port 8765
```

Open the printed loopback URL including `/BloodModel/playground/`. Stop with Ctrl+C. The server takes a snapshot of the allowlisted files at startup. Rebuild into a fresh directory and restart after source changes. Opening the HTML directly from disk is not supported.

`build.py` copies the UI, the [brand icon](../docs/assets/brand/bloodmodel-icon.svg), and the [Browser SDK](../bindings/wasm/browser/README.md) with its adapter. It builds the native module from source. The page uses one SDK client; only the Worker invokes the synchronous adapter. All scores, ranks, distances, entropy, normalization and effective weights come from Blood. Rankings use original row indices; equal ranks share a position. Full precision displays the browser's round-trippable number representation.

## Editing

- The [equipment fixture](../validation/case.csv) starts with performance (benefit), cost (cost) and manual weights 3:2. Supplier, sustainability and cloud-instance scenarios are synthetic, not observations. In the cloud example vCPU and memory are exact multiples, so CRITIC sees duplicated information. Reset restores the equipment fixture and Entropy-TOPSIS. Selecting an example replaces the data; selecting a method keeps it.
- **Paste from Excel** opens a replacement preview. Optionally mark a header row and/or option-name column. Confirming creates a new matrix with benefit directions and manual weights of 1; check the directions before calculating. Invalid input and dismissal leave the current calculation intact. A multi-row, multi-column block pasted in the top-left cell offers this same choice. **Paste into selected cells** retains everything outside the block, including example rows.
- **New matrix** starts a blank 3 × 2 matrix. Clearing values, switching examples, resetting, starting over and deleting populated rows or columns require confirmation. There is no undo history.
- Paste plain rectangular tab-separated numbers into a numeric cell. LF and CRLF, a trailing line break, signs, decimal points and scientific notation are supported. No formulas, quoted cells, group separators, blank fields or file import. A failed paste changes no values. Expansion leaves uncovered new cells blank; fill them before calculating. An empty value is not zero.
- Use Tab / Shift+Tab for focus, Enter / Shift+Enter or up/down within a numeric column, and Escape to restore the value at focus. The matrix contains 2–10,000 rows, 1–512 columns, at most 100,000 cells. Paste limit: 8 Mi UTF-16 code units. The editor renders up to 10 rows by 5 criteria at a time; the entire matrix is calculated, not just the page. Result lists show up to 10 entries per page.
- Manual weights need not sum to one. Blood validates the weights and handles constant columns; see the [algorithm notes](../docs/algorithms). Input and results stay in page memory. Only the color preference may be stored. No automatic external requests, analytics, remote fonts or clipboard polling. Navigation links open GitHub.

## Inspecting results

Select an option by rank, a criterion by weight, or a cell in the normalized heatmap. The numbered selectors also distinguish repeated names.

A verified result annotates the matrix itself: each row header shows the option's current rank and a score underline, and each criterion header shows its effective weight. Any edit clears both and marks the matrix as out of date until the next successful calculation, so an unverified result is never shown next to new input. Editing a cell also marks it until that calculation succeeds. Steps use native MathML, column bounds and the current SDK output; substitutions are illustrative, not an independent implementation. Approximate values are marked with ≈ in the worked examples. Use full precision to inspect the returned numbers. The local observations describe this sample, not a recommendation.

The heatmap shows up to 10 × 5 values per page (↑ benefit, ↓ cost). Each cell's text colour is chosen from the colour actually painted for its value, in both themes, so no fixed switch point can drift away from the ramp. For TOPSIS, the distance map plots every option, with smaller positive-ideal distance to the left and larger negative-ideal distance towards the top. The selected option also draws its two distances onto the axes. Red marks rank one; a ring marks the selection. Hover for values or click repeatedly to cycle through overlapping points. The selectors and detail tables provide a keyboard alternative. Selecting, paging, changing theme or language never runs the model.

## Export and reproduce

**Export Results** and **Generate Blood Code** use the same successful run. Editing any input (including a label), changing the method or starting another calculation disables both actions until success. Paging, precision, theme and language do not change the snapshot. Default labels use the language at calculation time. A rejected paste may leave the previous view visible; calculate again if the status is an error.

- Download one table at a time as `bloodmodel-<operation>-<table>.csv`, or choose **Copy for Excel** for plain TSV. The clipboard is written only on request. If blocked, copy the selected text manually. Downloads and clipboard contents can persist outside the page; keep them private.
- All pages are included in original order, with one-based indices. Both matrices label each column `[Benefit]` or `[Cost]`. Weight tables include direction, entropy or raw manual weight as applicable, and effective weight. The CRITIC weight detail adds the constant mask, contrast σ, conflict, information, CRITIC weight and the effective weight TOPSIS uses. Both TOPSIS methods and CRITIC-TOPSIS offer distances and a combined `OriginalRow,Alternative,DPlus,DMinus,Score,Rank` table.
- CSV uses UTF-8 with BOM, CRLF records and doubled quotes inside quoted fields. Text starting with a formula operator (even after whitespace or invisible formatting) or a leading control character receives an apostrophe. TSV also replaces tabs and line breaks within labels with spaces and ASCII double quotes with full-width quotes. These transformations never affect model inputs or numeric fields. Import label columns as text to avoid spreadsheet auto-conversion.
- Numeric fields use round-trippable decimal text, not display rounding. Excel generally preserves only 15 significant digits and may change very small or large values. Keep the original files, not a spreadsheet re-save, for reproduction.

For up to **1,000 matrix cells**, save `main.blood`, `package.blood` and `README.md` together in a fresh directory outside a workspace. This conservative limit bounds compilation of inline literals; larger inputs still support complete table export up to 100,000 cells. Names are excluded from the program: match rows and criteria by index using the original CSV. The source contains the numeric inputs, directions and applicable raw weights, not precomputed results.

Generation is local. Running the downloaded project separately requires Blood 0.0.23, Clang and Git. `blood pkg lock` resolves the public dependency over HTTPS: the [v0.2.0 package](../docs/getting-started.md) for Min-Max, entropy and manual-weight programs, or the pinned commit `e66a9698ff6374c413035d805d7ad0b71e698b60` (`rev`, subdirectory `packages/mcdm`) for CRITIC-TOPSIS. Then run `blood check`, `blood lint`, `blood build` and `blood run`. Output includes exact IEEE 754 bits for floating-point values; `constant` (0 or 1) and `ranks` are integers without bits. No user code runs in the browser.

## Tests

Use recent Node.js, Python Playwright with Chromium, Firefox and WebKit, and installed Chrome for recovery tests. Run against a local preview, passing the printed URL as `URL` below. The Chromium test writes synthetic text to the system clipboard and pastes it; save any needed clipboard content first. Firefox and WebKit use test paste events. Fault tests intercept local resources in isolated browser contexts.

```sh
node --test playground/tests/*.test.mjs
python playground/tests/browser.py URL
python playground/tests/critic_browser.py URL
python playground/tests/recovery.py URL
python playground/tests/usability_browser.py URL
python -I playground/tests/exports_browser.py URL
python -I playground/tests/reproduce.py URL
```

Use the loopback directory URL ending in `/`. The export test also writes synthetic clipboard data in Chromium and accepts `--shots DIR` for local screenshots. `usability_browser.py` checks simulated 200% zoom (a 720 × 450 CSS viewport), keyboard tab order and focus rings, and clearance of the fixed mobile bar at 390 × 844; it uses simulated viewports, not physical devices. The reproduction test runs the local generator in Node, resolves the tagged or pinned-commit dependency in separate temporary packages and compares native execution with the browser Worker. It requires the native build tools and access to the public dependency. It never compiles code supplied by the page.
