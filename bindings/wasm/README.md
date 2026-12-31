# Experimental BloodModel WebAssembly binding

This standalone package compiles the [native Blood algorithms](../../packages/mcdm/) for `wasm32-unknown-unknown`. It is not a hosted playground or a change to the released mathematical API. The adapter takes module bytes and runs synchronously, without fetching code or sending inputs anywhere. Use only a trusted build. Work on the calling thread can block interaction.

ABI version 1 exposes operations 1–6 unchanged, additive operation 7 `critic_topsis`, and additive operations 8–9 `ahp_weights` and `ahp_topsis`. Operation 8 evaluates a standalone 1–15 order judgment matrix; operation 9 combines a raw decision matrix with directions and a matching judgment matrix. Both call the native AHP implementation directly and never recompute diagnostics in JavaScript. No new decision-matrix dimension budget is added: the existing row, column and cell limits apply to every decision-matrix operation, while the standalone judgment matrix uses its 1–15 order contract (see [ABI v1](#abi-v1) for measured shapes).

## Build and verify

From the repository root, use Python 3.11+, Blood 0.0.23 on PATH (including its native build prerequisites), Clang with wasm32 support and `wasm-ld`. The build also accepts explicit executable paths in `BLOOD`, `BLOOD_CC`, `BLOOD_WASM_LD`. The native reference runner needs `blood` on PATH. Tested with Clang 20.1.8, LLD 22.1.6, Node 24.18 and Python Playwright 1.66. Use Node 24.2+ for `import.meta.main`. Use a fresh output directory outside the repository; the following shell example uses `mktemp`.

```sh
out=$(mktemp -d)
b=bindings/wasm
python "$b/build.py" "$out/model.wasm"
python "$b/parity.py" prepare "$out"
node "$b/faults.mjs" "$out/model.wasm"
node "$b/suite.mjs" "$out/model.wasm" "$out"
python "$b/parity.py" compare "$out" "$out/node.json"

# In a test environment with the Python playwright package installed:
python -m playwright install chromium firefox webkit
python "$b/browsers.py" "$out/model.wasm" "$out"
for engine in chromium firefox webkit; do
  python "$b/parity.py" compare "$out" "$out/$engine.json" || exit 1
done
```

`build.py` constructs a temporary workspace, prints tool versions, verifies copied source SHA-256 after CRLF-to-LF conversion, checks and lints the workspace, then builds a cdylib. No generated source, binary or test server is required in the checkout. Compare hashes under identical tools; cross-toolchain byte identity is not guaranteed.

`prepare` uses the existing [validation suite](../../validation/m4_suite.py), including its native batch runner and 80-digit Decimal reference, checks the fixed fixture, adds small dynamic cases, appends 49 independent CRITIC-TOPSIS cases from `critic_corpus.py`, and appends 50 independent AHP/AHP-TOPSIS cases from `ahp_corpus.py` (orders 1–15, consistent and inconsistent judgments, CR threshold straddle, permutations, constant columns, criteria mismatch and validation coordinates). `ids.json` indexes the input, reference and actual arrays (409 total). `compare` checks each pair using the original `1e-12 + 1e-10 * abs(reference)` limit, strict ranks (including tie boundaries), error codes and coordinates, the additional `sigma`, `conflict`, `information` and `critic_weights` fields, and the AHP scalar diagnostics, status, optional null CR and extra `ahp_weights` field. Reports include ULP diagnostics and the suite's relative error convention (zero for reference magnitude at most `1e-15`). JSON test inputs encode non-finite values as strings; the adapter itself accepts numbers only. The AHP oracle uses `validation/ahp_reference.py` (`mpmath==1.3.0`).

The browser runner serves only test assets on ephemeral loopback, blocks other requests and WebSockets, and fails on requests during computation. It tries installed Chrome if Playwright Chromium cannot launch; check `channel` in `chromium-metrics.json`. Playwright WebKit is not Safari. `suite.mjs` also exercises capacity, repeated success/failure, changing dimensions and instance isolation. Timings include JS copies and are engineering observations, not benchmarks. `faults.mjs` injects host failures, not real out-of-memory conditions.

## Usage

```js
import { createModel } from './adapter.mjs';

const model = await createModel(bytes); // Uint8Array or ArrayBuffer
try {
  const matrix = { rows: 3, cols: 2, directions: [0, 1],
    values: [60, 100, 75, 130, 90, 140] };
  const automatic = model.run({ ...matrix, op: 'entropy_topsis' });
  const manual = model.run({ ...matrix, op: 'topsis', weights: [3, 2] });
  console.log(automatic.ranks, manual.ranks); // [1, 3, 2], [3, 2, 1]

  const critic = model.run({ ...matrix, op: 'critic_topsis' });
  console.log(critic.critic_weights); // [0.48999599679679645, 0.5100040032032036]
  console.log(critic.weights);        // [0.4899959967967964, 0.5100040032032036]
  console.log(critic.ranks);          // [1, 3, 2]

  const weights = model.run({
    op: 'ahp_weights', size: 3,
    values: [1, 2, 4, 0.5, 1, 2, 0.25, 0.5, 1],
  });
  console.log(weights.weights, weights.lambda_max, weights.status);
  // [0.5714285714285714, 0.2857142857142857, 0.14285714285714285] 3 Passed

  const ranked = model.run({
    op: 'ahp_topsis', rows: 3, cols: 3,
    values: [1, 7, 1, 3, 7, 3, 1, 7, 1], directions: [0, 0, 1],
    judgment: { size: 3, values: [1, 0.5, 2, 2, 1, 4, 0.5, 0.25, 1] },
  });
  console.log(ranked.constant, ranked.weights, ranked.ranks);
  // [0, 1, 0] [0.6666666666666666, 0, 0.3333333333333333] [2, 1, 2]
} finally {
  model.dispose();
}
```

`run` accepts ordinary number arrays or `Float64Array`s. It snapshots inputs separately (shared source storage is fine), copies the applicable output fields into ordinary arrays, or throws `ModelError` with integer `code`, `row`, `col`. Do not supply weights to non-manual operations except as an empty array. No coercion, rescaling or rounding is performed by the host. `critic_topsis` calls `mcdm.critic_topsis` directly and never recomputes weights in JavaScript or falls back to entropy weighting. `ahp_weights` takes `{ op: 'ahp_weights', size, values }` with a complete row-major `size × size` reciprocal matrix (order 1–15); `ahp_topsis` takes `{ op: 'ahp_topsis', rows, cols, values, directions, judgment: { size, values } }` and calls native `mcdm.ahp_topsis` directly. A failed consistency check still returns all AHP diagnostics for `ahp_weights` (`status: 'Failed'`, numeric `consistency_ratio`), while `ahp_topsis` rejects inconsistent judgments with code `52` and never returns ranks. Orders 1 and 2 return `status: 'NotApplicable'` and `consistency_ratio: null`, never zero.

## ABI v1

A fresh instance needs no imports. Call `__wasm_call_ctors()` exactly once, then require `bm_abi_version() -> i32` to return `1` before allocation. Other exports are `memory`, `blood_alloc`, `blood_free`, `bm_run`, and the runtime diagnostic `__blood_last_trap_ptr` (not part of the binding contract).

```text
blood_alloc(bytes: i32, alignment: i32) -> i32
bm_run(op: i32, rows: i32, cols: i32, ptr: i32, slots: i32) -> i32
blood_free(ptr: i32, bytes: i32)
```

All arguments fit nonnegative i32 except the pointer, which is an unsigned wasm32 byte offset transported as i32 (`>>> 0` in JS). Reject zero, misalignment or a range past `memory.buffer.byteLength`. Validate dimensions as safe integers **before** conversion: 2 ≤ R ≤ 10,000, 1 ≤ C ≤ 512, N = R × C ≤ 100,000. These experimental limits bound sorting, column work and a frame to at most `2 + 2*100000 + 3*512 + 4*10000` slots (under 2 MiB), excluding internal allocations. They are not mathematical limits.

| ID / `op` | Input after values | Outputs in order |
|---|---|---|
| 1 `normalize` | directions | normalized |
| 2 `entropy_weights` | directions | normalized, entropy, weights |
| 3 `topsis` | directions, weights | normalized, weights, evaluation |
| 4 `entropy_topsis` | directions | normalized, entropy, weights, evaluation |
| 5 `topsis_normalized` | constant mask, weights | weights, evaluation |
| 6 `entropy_weights_normalized` | constant mask | entropy, weights |
| 7 `critic_topsis` | directions | normalized, constant, sigma, conflict, information, critic_weights, weights, evaluation |
| 8 `ahp_weights` | (none) | weights, lambda_max, iterations, residual, consistency_index, consistency_ratio, status |
| 9 `ahp_topsis` | directions, judgment | normalized, constant, ahp_weights, lambda_max, iterations, residual, consistency_index, consistency_ratio, status, weights, evaluation |

Operations 1–6 retain their ABI v1 layout, validation and results. Operation 7 takes a raw decision matrix and benefit/cost `directions` (0 benefit, 1 cost) and returns: `normalized` (N values), `constant` (C flags: 1 constant, 0 varying), `sigma`, `conflict`, `information`, `critic_weights` (the normalized CRITIC weights), `weights` (the TOPSIS effective weights), and the `evaluation` fields `d_plus`, `d_minus`, `scores`, `ranks` (each R). All vectors preserve original row/column order and indices; `constant` is a numeric 0/1 mask. The effective `weights` equal the direct TOPSIS weights for the normalized matrix with `critic_weights` (up to the same rounding semantics as operation 5), and `normalized` is bit-identical to operation 1 for the same input. A separate `critic_weights` operation is intentionally not added because operation 7 returns both weight vectors.

Operation 8 takes `rows = cols = n` (order 1–15) and `n*n` row-major judgment values. It returns `weights` (n), `lambda_max`, `iterations`, `residual`, `consistency_index`, `consistency_ratio` and `status`; the six diagnostics are scalars in that order. `consistency_ratio` is a quiet NaN slot when `status` is `NotApplicable` (orders 1–2), never zero. Raw status codes are 0 `NotApplicable`, 1 `Passed`, 2 `Failed`; the adapter converts the NaN CR slot to `null` and status codes to strings, and rejects malformed combinations.

Operation 9 takes `rows = R`, `cols = C`, `N = R*C` raw decision values, C directions (0 benefit, 1 cost) and a C-order judgment matrix of `C*C` row-major values. The judgment order is implicitly `C` in the raw ABI; the adapter raises code 51 when the request's `judgment.size` does not equal `cols`. It returns `normalized` (N), `constant` (C, 0/1 mask), `ahp_weights` (C, raw AHP weights), the six AHP diagnostics above, `weights` (C, TOPSIS effective weights with constant columns zeroed), and `d_plus`, `d_minus`, `scores`, `ranks` (each R). Constant criteria remain in the judgment matrix; only the TOPSIS effective weights mask them. Inconsistent AHP results fail with code 52 and no ranks are returned. A successful operation 9 result can only have status `Passed` or `NotApplicable`; the adapter rejects `Failed` combined with ranking data.

One contiguous little-endian f64 frame; **all offsets and counts below are slots**, each 8 bytes. Allocate `8 * slots` bytes with alignment 16. The slice pointer must be at least 8-byte aligned. There is no separate pointer or caller-selected offset for outputs, so the input and result ranges cannot overlap within a valid frame. The required capacity is the sum `2 header + input slots + output slots`. For operation 7 specifically:

```text
slots = 2 + N + C (inputs) + N + 6*C + 4*R (outputs)
      = 2 + 2*N + 7*C + 4*R
```

For operation 8 (`n` order, `n²` judgment inputs, `n` weight outputs and six scalars):

```text
slots = 2 + n² + n + 6
```

For example a 3×3 consistent judgment matrix needs `2 + 9 + 3 + 6 = 20` slots (160 bytes).

For operation 9:

```text
slots = 2 + N values + C directions + C*C judgments
          + N normalized + C constant + C ahp_weights + 6 diagnostics
          + C weights + 4*R evaluation
      = 2 + 2*N + C² + 4*C + 6 + 4*R
```

For example the 3×3 constant-column case needs `2 + 18 + 9 + 12 + 6 + 12 = 59` slots (472 bytes). Passing fewer slots returns code 23 without writing beyond the declared slice.

| Offset | Count | Meaning |
|---|---:|---|
| 0 | 2 | Error row, column (zero based; `-1` if unavailable) |
| 2 | N | Row-major values, or normalized values in [0,1] for 5/6 |
| 2 + N | C | `directions`: 0 benefit, 1 cost (ops 1–4 and 7); for 5/6 instead 0 varying, 1 constant |
| 2 + N + C | C only for 3/5 | Manual weights in original column order |

Set `k = 2 + N + C + (manual ? C : 0)`. For each applicable result below, the offset is the current `k`; increment it by that field's count. The final `k` is the required `slots` (capacity may be larger). For operation 7 the result order is `normalized` (N), `constant` (C), `sigma` (C), `conflict` (C), `information` (C), `critic_weights` (C), `weights` (C), then `d_plus`, `d_minus`, `scores`, `ranks` (each R); the example 3×2 frame therefore places `constant` at slots 16–17, `sigma` 18–19, `conflict` 20–21, `information` 22–23, `critic_weights` 24–25, `weights` 26–27, `d_plus` 28–30, `d_minus` 31–33, `scores` 34–36, `ranks` 37–39.

For operation 8 the input is `n²` judgment values starting at slot 2 and the output starts at `2 + n²`: `weights` (n) then the six scalar diagnostics. For operation 9 the input is `N` decision values at slot 2, `C` direction flags at `2 + N`, and `C²` judgment values at `2 + N + C`; the output starts at `2 + N + C + C²` and follows the operation 9 field order above. Operation 8 permits order 1–15; operation 9 uses the existing decision limits (`2 ≤ R ≤ 10000`, `1 ≤ C ≤ 512`, `N ≤ 100000`) and its judgment order must equal `C` (successful ranking requires `1 ≤ C ≤ 15`; larger matching orders return `AhpError.InvalidSize`, code 40, after decision validation).

| Field | Count | Meaning |
|---|---:|---|
| normalized | N | Row-major min-max values, constant columns zero |
| entropy | C | Shannon entropy by criterion |
| constant | C | Operation 7 only: 0 varying, 1 constant column |
| sigma | C | Operation 7 only: population standard deviation by criterion |
| conflict | C | Operation 7 only: signed Pearson conflict sum, zero for constant or single active column |
| information | C | Operation 7 only: conflict information by criterion |
| critic_weights | C | Operation 7 only: normalized CRITIC weights (constant columns zero; single active column 1) |
| weights | C | Effective TOPSIS criterion weights; constant columns receive zero |
| d_plus | R | Distance to positive ideal |
| d_minus | R | Distance to negative ideal |
| scores | R | Relative closeness |
| ranks | R | One-based competition ranks, exact f64 integers in `[1,R]`, checked on read |
| lambda_max | 1 | AHP principal eigenvalue (operation 8/9 scalar) |
| iterations | 1 | AHP power-iteration count, exact f64 integer ≥ 1 (operation 8/9 scalar) |
| residual | 1 | AHP relative eigen-equation residual (operation 8/9 scalar) |
| consistency_index | 1 | AHP CI (operation 8/9 scalar) |
| consistency_ratio | 1 | AHP CR, or quiet NaN when NotApplicable (operation 8/9 scalar) |
| status | 1 | 0 NotApplicable, 1 Passed, 2 Failed (operation 8/9 scalar) |

Evaluation means the last four fields in order, indexed by original row. Native ranking uses leader-based `1e-12` ties, not chained comparisons. A zero individual weight is legal if another varying column has positive weight. Raw data with no varying column fails normalization (`MatrixError.NoVariation`, code 7); operation 7 also maps `CriticError.NoVariation` to 16 and `CriticError.NoConflict` to 17. For raw `critic_topsis` input, constant-only matrices fail earlier at normalization (7); code 16 is retained for the native error contract. For operation 7 all active criteria with pairwise positive-identical profiles fail with code 17 (for example `[[0,0],[0.5,0.5],[1,1]]` with directions `[0,0]`).

For operation 9, decision-matrix errors keep MatrixError codes 1–7 and decision coordinates; judgment-matrix errors use AhpError codes 40–45 and judgment coordinates (zero-based row/column within the judgment matrix). Native priority is preserved: criteria mismatch (51) is checked before decision validation; decision validation/normalization precedes judgment validation; judgment validation checks order (40), complete length (41), finite (42), positive (43), diagonal (44), reciprocity (45) in native order; inconsistency (52) blocks TOPSIS ranking. `ahp_weights` errors use the same 40–45 codes with judgment coordinates. Codes 46–50 (`InvalidTolerance`, `InvalidIterationLimit`, `InvalidThreshold`, `NonConvergence`, `NumericFailure`) are retained for the native AhpError contract though the browser operations use fixed native defaults. Codes 40–45 carry judgment coordinates when applicable; 46–52 use `-1,-1`. `ahp_weights` also returns a `Failed` status with diagnostics (code 0), not an error; `ahp_topsis` returns code 52 for `Failed`.

### Status codes and ownership

| Code | Meaning |
|---|---|
| 0 | Success; only then read results |
| 1–4 | `MatrixError`: TooFewRows, NoColumns, ShapeMismatch, DirectionMismatch |
| 5–7 | `MatrixError`: NonFinite(row,col), RangeOverflow(col), NoVariation |
| 11–15 | `TopsisError`: InvalidShape, InvalidMask(col), InvalidValue(row,col), InvalidWeights, NumericFailure |
| 16–17 | `CriticError`: NoVariation (reserved mapping), NoConflict |
| 20–23 | Unknown operation, invalid direction/mask code(col), unsupported dimensions, insufficient frame capacity |
| 30–31 | Host: invalid argument/type or reentry, disposed instance |
| 32–35 | Host: null allocation, trap or malformed output, initialization/version failure, invalid allocation range/alignment |
| 40–45 | `AhpError`: InvalidSize, InvalidShape, NonFinite(row,col), NonPositive(row,col), InvalidDiagonal(row,col), NonReciprocal(row,col) |
| 46–52 | `AhpError`: InvalidTolerance, InvalidIterationLimit, InvalidThreshold, NonConvergence, NumericFailure, CriteriaMismatch, Inconsistent |

### Version compatibility and resource limits

ABI version stays `1`: operations 7–9 are additive and use the same frame, error coordinates and ownership rules. `bm_abi_version()` does not advertise individual operations; feature availability is determined by calling the operation:

- **Old adapter + new module:** the old adapter's `operations` table rejects `critic_topsis`, `ahp_weights` and `ahp_topsis` locally with `ModelError(20, -1, -1)` before touching the module. Operations 1–6 return the same fields and values.
- **New adapter + old module:** the adapter lays out operation 7–9, the old module returns 20 (`Unknown operation`, coordinates `-1,-1`), and the new adapter throws `ModelError(20, -1, -1)`. It never reads output slots as a result and leaves the instance usable for operations 1–6.
- **New Browser SDK client/worker + old module:** the Worker maps code 20 to error kind `UNSUPPORTED_OPERATION`; it is recoverable, the Worker stays `ready`, and no pseudo-result or entropy fallback is produced for any unsupported operation.
- **New adapter/module:** all nine operations work; results are validated on read (masks are `0`/`1`, ranks integers in `[1,R]`, AHP status strings, null CR only for NotApplicable, numeric CR only when present, and failed AHP-TOPSIS status is rejected as malformed).

All decision-matrix operations share the existing limits: `2 ≤ R ≤ 10000`, `1 ≤ C ≤ 512`, `N = R × C ≤ 100000`, checked before copying or internal allocation. Standalone `ahp_weights` instead enforces its native `1 ≤ n ≤ 15` order before packing its `n²` matrix. No CRITIC-specific or AHP-specific decision budget was added after measurement: on the Windows 11 reference machine (AMD Ryzen 9 8945HX, Blood 0.0.23, local wasm build) direct WASM medians ranged from 0.04 ms (10×5) to 203 ms (195×512, 99,840 cells) for CRITIC and from 0.0125 ms (`ahp_weights` order 15) to 7.2 ms (`ahp_topsis` 10,000×10, 100,000 cells) for AHP; repeated calls kept linear memory stable (17–76 pages) with `live` returning to 0. 2×50000, 50000×2, 10000×11 and 100×1000 are rejected with code 22 by the existing column/row/cell limits before computation. The default Worker timeout is 30,000 ms; callers can lower it with `timeoutMs`.

The adapter checks lengths before packing (3/4 for raw values/directions, 11 for normalized shape/mask length, 14 for weights). The raw ABI has only a total capacity, not individual array lengths. Shorter than two slots returns 23 without coordinates. Never read previous outputs on error. Callers of the raw ABI must provide a live, exclusive allocation with truthful capacity: arbitrary pointers, aliases with runtime storage, double frees and use after free are **not** protected by the module.

Calls are synchronous and non-reentrant. Blood borrows the frame only during the call. Recreate views after allocation or computation because `memory.grow` can detach them. Copy results before freeing the frame exactly once with the original byte count, including on mathematical errors. The adapter uses `finally`, retires a broken instance on allocation failure, invalid pointer, trap or malformed result, and requires a fresh `createModel` for recovery. `dispose()` drops the instance reference, not previously copied arrays. `live` counts outstanding host frames only; `pages` measures linear capacity in 64 KiB pages, not allocator usage. Stable pages do not prove the absence of internal leaks.
