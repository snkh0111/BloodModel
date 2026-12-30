# Experimental BloodModel WebAssembly binding

This standalone package compiles the [native Blood algorithms](../../packages/mcdm/) for `wasm32-unknown-unknown`. It is not a hosted playground or a change to the released mathematical API. The adapter takes module bytes and runs synchronously, without fetching code or sending inputs anywhere. Use only a trusted build. Work on the calling thread can block interaction.

ABI version 1 exposes operations 1–6 unchanged and adds additive operation 7 `critic_topsis`, which returns the native CRITIC diagnostics and TOPSIS evaluation in one call. No CRITIC-specific dimension budget is added: the existing row, column and cell limits apply to every operation (see [ABI v1](#abi-v1) for measured shapes).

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

`prepare` uses the existing [validation suite](../../validation/m4_suite.py), including its native batch runner and 80-digit Decimal reference, checks the fixed fixture, adds small dynamic cases, and appends 49 independent CRITIC-TOPSIS cases (the original 25 CRITIC reference cases plus cost, constant, degenerate, tie, permutation and validation cases) from `critic_corpus.py`. `ids.json` indexes the input, reference and actual arrays (359 total). `compare` checks each pair using the original `1e-12 + 1e-10 * abs(reference)` limit, strict ranks (including tie boundaries), error codes and coordinates, and the additional `sigma`, `conflict`, `information` and `critic_weights` fields. Reports include ULP diagnostics and the suite's relative error convention (zero for reference magnitude at most `1e-15`). JSON test inputs encode non-finite values as strings; the adapter itself accepts numbers only.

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
} finally {
  model.dispose();
}
```

`run` accepts ordinary number arrays or `Float64Array`s. It snapshots inputs separately (shared source storage is fine), copies the applicable output fields into ordinary arrays, or throws `ModelError` with integer `code`, `row`, `col`. Do not supply weights to non-manual operations except as an empty array. No coercion, rescaling or rounding is performed by the host. `critic_topsis` calls `mcdm.critic_topsis` directly and never recomputes weights in JavaScript or falls back to entropy weighting.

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

Operations 1–6 retain their ABI v1 layout, validation and results. Operation 7 takes a raw decision matrix and benefit/cost `directions` (0 benefit, 1 cost) and returns: `normalized` (N values), `constant` (C flags: 1 constant, 0 varying), `sigma`, `conflict`, `information`, `critic_weights` (the normalized CRITIC weights), `weights` (the TOPSIS effective weights), and the `evaluation` fields `d_plus`, `d_minus`, `scores`, `ranks` (each R). All vectors preserve original row/column order and indices; `constant` is a numeric 0/1 mask. The effective `weights` equal the direct TOPSIS weights for the normalized matrix with `critic_weights` (up to the same rounding semantics as operation 5), and `normalized` is bit-identical to operation 1 for the same input. A separate `critic_weights` operation is intentionally not added because operation 7 returns both weight vectors.

One contiguous little-endian f64 frame; **all offsets and counts below are slots**, each 8 bytes. Allocate `8 * slots` bytes with alignment 16. The slice pointer must be at least 8-byte aligned. There is no separate pointer or caller-selected offset for outputs, so the input and result ranges cannot overlap within a valid frame. The required capacity is the sum `2 header + N values + C directions/flag input + outputs`. For operation 7 specifically:

```text
slots = 2 + N + C (inputs) + N + 6*C + 4*R (outputs)
      = 2 + 2*N + 7*C + 4*R
```

For example, the 3×2 equipment matrix needs `2 + 12 + 14 + 12 = 40` slots (320 bytes). Passing fewer slots returns code 23 without writing beyond the declared slice.

| Offset | Count | Meaning |
|---|---:|---|
| 0 | 2 | Error row, column (zero based; `-1` if unavailable) |
| 2 | N | Row-major values, or normalized values in [0,1] for 5/6 |
| 2 + N | C | `directions`: 0 benefit, 1 cost (ops 1–4 and 7); for 5/6 instead 0 varying, 1 constant |
| 2 + N + C | C only for 3/5 | Manual weights in original column order |

Set `k = 2 + N + C + (manual ? C : 0)`. For each applicable result below, the offset is the current `k`; increment it by that field's count. The final `k` is the required `slots` (capacity may be larger). For operation 7 the result order is `normalized` (N), `constant` (C), `sigma` (C), `conflict` (C), `information` (C), `critic_weights` (C), `weights` (C), then `d_plus`, `d_minus`, `scores`, `ranks` (each R); the example 3×2 frame therefore places `constant` at slots 16–17, `sigma` 18–19, `conflict` 20–21, `information` 22–23, `critic_weights` 24–25, `weights` 26–27, `d_plus` 28–30, `d_minus` 31–33, `scores` 34–36, `ranks` 37–39.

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

Evaluation means the last four fields in order, indexed by original row. Native ranking uses leader-based `1e-12` ties, not chained comparisons. A zero individual weight is legal if another varying column has positive weight. Raw data with no varying column fails normalization (`MatrixError.NoVariation`, code 7); operation 7 also maps `CriticError.NoVariation` to 16 and `CriticError.NoConflict` to 17. For raw `critic_topsis` input, constant-only matrices fail earlier at normalization (7); code 16 is retained for the native error contract. For operation 7 all active criteria with pairwise positive-identical profiles fail with code 17 (for example `[[0,0],[0.5,0.5],[1,1]]` with directions `[0,0]`).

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

### Version compatibility and resource limits

ABI version stays `1`: operation 7 is additive and uses the same frame, error coordinates and ownership rules. `bm_abi_version()` does not advertise individual operations; feature availability is determined by calling the operation:

- **Old adapter + new module:** the old adapter's `operations` table rejects `critic_topsis` locally with `ModelError(20, -1, -1)` before touching the module. Operations 1–6 return the same fields and values.
- **New adapter + old module:** the adapter lays out operation 7, the old module returns 20 (`Unknown operation`, coordinates `-1,-1`), and the new adapter throws `ModelError(20, -1, -1)`. It never reads output slots as a result and leaves the instance usable for operations 1–6.
- **New Browser SDK client/worker + old module:** the Worker maps code 20 to error kind `UNSUPPORTED_OPERATION`; it is recoverable, the Worker stays `ready`, and no pseudo-result or entropy fallback is produced.
- **New adapter/module:** all seven operations work; `critic_topsis` results are validated on read (`constant` must be `0`/`1`, ranks integers in `[1,R]`, all values finite).

All operations share the existing limits: `2 ≤ R ≤ 10000`, `1 ≤ C ≤ 512`, `N = R × C ≤ 100000`, checked before copying or internal allocation. No CRITIC-only budget was added after measurement: on the Windows 11 reference machine (AMD Ryzen 9 8945HX, Blood 0.0.23, local wasm build) direct WASM medians ranged from 0.04 ms (10×5) to 203 ms (195×512, 99,840 cells) and 18 ms (10000×10); repeated 195×512 calls kept linear memory at 67 pages (4.2 MiB) and 10000×10 at 76 pages (4.75 MiB) with `live` returning to 0. 2×50000, 50000×2, 10000×11 and 100×1000 are rejected with code 22 by the existing column/row/cell limits before computation. The default Worker timeout is 30,000 ms; callers can lower it with `timeoutMs`.

The adapter checks lengths before packing (3/4 for raw values/directions, 11 for normalized shape/mask length, 14 for weights). The raw ABI has only a total capacity, not individual array lengths. Shorter than two slots returns 23 without coordinates. Never read previous outputs on error. Callers of the raw ABI must provide a live, exclusive allocation with truthful capacity: arbitrary pointers, aliases with runtime storage, double frees and use after free are **not** protected by the module.

Calls are synchronous and non-reentrant. Blood borrows the frame only during the call. Recreate views after allocation or computation because `memory.grow` can detach them. Copy results before freeing the frame exactly once with the original byte count, including on mathematical errors. The adapter uses `finally`, retires a broken instance on allocation failure, invalid pointer, trap or malformed result, and requires a fresh `createModel` for recovery. `dispose()` drops the instance reference, not previously copied arrays. `live` counts outstanding host frames only; `pages` measures linear capacity in 64 KiB pages, not allocator usage. Stable pages do not prove the absence of internal leaks.
