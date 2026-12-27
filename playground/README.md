# BloodModel Experimental Playground

**Local preview only · Not yet deployed**

Edit a decision matrix, choose criterion directions and run Min-Max normalization, entropy weighting, manual TOPSIS or Entropy-TOPSIS. The first calculation runs automatically. Edits invalidate the result; choose **Calculate** to run again. Cancel stops the Worker. A later calculation starts it again. Results are not recovered after a reload.

## Build and preview

From the repository root, use Python 3.11+ and the [WASM build prerequisites](../bindings/wasm/README.md): Blood 0.0.23 with its native build dependencies, wasm32-capable Clang and `wasm-ld` on PATH (or set `BLOOD`, `BLOOD_CC`, `BLOOD_WASM_LD`). Choose a **new** output directory, preferably outside the checkout:

```sh
python playground/build.py ../playground-preview
python playground/preview.py ../playground-preview --port 8765
```

Open the printed loopback URL including `/BloodModel/playground/`. Stop with Ctrl+C. The server takes a snapshot of the allowlisted files at startup. Rebuild into a fresh directory and restart after source changes. Opening the HTML directly from disk is not supported.

`build.py` copies the UI, the [brand icon](../docs/assets/brand/bloodmodel-icon.svg), and the [Browser SDK](../bindings/wasm/browser/README.md) with its adapter. It builds the native module from source. The page uses one SDK client; only the Worker invokes the synchronous adapter. All scores, ranks, distances, entropy, normalization and effective weights come from Blood. Rankings use original row indices; equal ranks share a position. Full precision displays the browser's round-trippable number representation.

## Editing

- The [equipment fixture](../validation/case.csv) starts with performance (benefit), cost (cost) and manual weights 3:2. Supplier and sustainability scenarios are synthetic, not observations. Reset restores the equipment fixture and Entropy-TOPSIS. Selecting an example replaces the data; selecting a method keeps it.
- **Paste from Excel** opens a replacement preview. Optionally mark a header row and/or option-name column. Confirming creates a new matrix with benefit directions and manual weights of 1; check the directions before calculating. Invalid input and dismissal leave the current calculation intact. A multi-row, multi-column block pasted in the top-left cell offers this same choice. **Paste into selected cells** retains everything outside the block, including example rows.
- **New matrix** starts a blank 3 × 2 matrix. Clearing values, switching examples, resetting, starting over and deleting populated rows or columns require confirmation. There is no undo history.
- Paste plain rectangular tab-separated numbers into a numeric cell. LF and CRLF, a trailing line break, signs, decimal points and scientific notation are supported. No formulas, quoted cells, group separators, blank fields or file import. A failed paste changes no values. Expansion leaves uncovered new cells blank; fill them before calculating. An empty value is not zero.
- Use Tab / Shift+Tab for focus, Enter / Shift+Enter or up/down within a numeric column, and Escape to restore the value at focus. The matrix contains 2–10,000 rows, 1–512 columns, at most 100,000 cells. Paste limit: 8 Mi UTF-16 code units. The editor renders up to 10 rows by 5 criteria at a time; the entire matrix is calculated, not just the page. Result lists show up to 10 entries per page.
- Manual weights need not sum to one. Blood validates the weights and handles constant columns; see the [algorithm notes](../docs/algorithms). Input and results stay in page memory. Only the color preference may be stored. No automatic external requests, analytics, remote fonts or clipboard polling. Navigation links open GitHub.

## Inspecting results

Select an option by rank, a criterion by weight, or a cell in the normalized heatmap. The numbered selectors also distinguish repeated names. Steps use native MathML, column bounds and the current SDK output; substitutions are illustrative, not an independent implementation. Approximate values are marked with ≈ in the worked examples. Use full precision to inspect the returned numbers. The local observations describe this sample, not a recommendation.

The heatmap shows up to 10 × 5 values per page (↑ benefit, ↓ cost). For TOPSIS, the distance map plots every option, with smaller positive-ideal distance to the left and larger negative-ideal distance towards the top. Red marks rank one; a ring marks the selection. Hover for values or click repeatedly to cycle through overlapping points. The selectors and detail tables provide a keyboard alternative. Selecting, paging, changing theme or language never runs the model.

## Tests

Use recent Node.js, Python Playwright with Chromium, Firefox and WebKit, and installed Chrome for recovery tests. Run against a local preview, passing the printed URL as `URL` below. The Chromium test writes synthetic text to the system clipboard and pastes it; save any needed clipboard content first. Firefox and WebKit use test paste events. Fault tests intercept local resources in isolated browser contexts.

```sh
node --test playground/tests/*.test.mjs
python playground/tests/browser.py URL
python playground/tests/recovery.py URL
```
