# Experimental BloodModel WebAssembly binding

This standalone package compiles the [native Blood algorithms](../../packages/mcdm/) for `wasm32-unknown-unknown`. It is not a hosted playground or a change to the released mathematical API. The adapter takes module bytes and runs synchronously, without fetching code or sending inputs anywhere. Use only a trusted build. Work on the calling thread can block interaction.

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

`prepare` uses the existing [validation suite](../../validation/m4_suite.py), including its native batch runner and 80-digit Decimal reference, checks the fixed fixture, and adds small dynamic cases. The three extra raw operation expectations reuse fields from the corresponding combined result and an exactly representable normalized manual case. `ids.json` indexes the input, reference and actual arrays. `compare` checks each pair using the original `1e-12 + 1e-10 * abs(reference)` limit, strict ranks (including tie boundaries), error codes and coordinates. Reports include ULP diagnostics and the suite's relative error convention (zero for reference magnitude at most `1e-15`). JSON test inputs encode non-finite values as strings; the adapter itself accepts numbers only.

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
} finally {
  model.dispose();
}
```

`run` accepts ordinary number arrays or `Float64Array`s. It snapshots inputs separately (shared source storage is fine), copies the applicable output fields into ordinary arrays, or throws `ModelError` with integer `code`, `row`, `col`. Do not supply weights to non-manual operations except as an empty array. No coercion, rescaling or rounding is performed by the host.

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

One contiguous little-endian f64 frame; **all offsets and counts below are slots**, each 8 bytes. Allocate `8 * slots` bytes with alignment 16. The slice pointer must be at least 8-byte aligned. There is no separate pointer or caller-selected offset for outputs, so the input and result ranges cannot overlap within a valid frame.

| Offset | Count | Meaning |
|---|---:|---|
| 0 | 2 | Error row, column (zero based; `-1` if unavailable) |
| 2 | N | Row-major values, or normalized values in [0,1] for 5/6 |
| 2 + N | C | `directions`: 0 benefit, 1 cost; for 5/6 instead 0 varying, 1 constant |
| 2 + N + C | C only for 3/5 | Manual weights in original column order |

Set `k = 2 + N + C + (manual ? C : 0)`. For each applicable result below, the offset is the current `k`; increment it by that field's count. The final `k` is the required `slots` (capacity may be larger).

| Field | Count | Meaning |
|---|---:|---|
| normalized | N | Row-major min-max values, constant columns zero |
| entropy | C | Shannon entropy by criterion |
| weights | C | Effective criterion weights; constant columns receive zero |
| d_plus | R | Distance to positive ideal |
| d_minus | R | Distance to negative ideal |
| scores | R | Relative closeness |
| ranks | R | One-based competition ranks, exact f64 integers in `[1,R]`, checked on read |

Evaluation means the last four fields in order, indexed by original row. Native ranking uses leader-based `1e-12` ties, not chained comparisons. A zero individual weight is legal if another varying column has positive weight. Raw data with no varying column fails normalization.

### Status codes and ownership

| Code | Meaning |
|---|---|
| 0 | Success; only then read results |
| 1–4 | `MatrixError`: TooFewRows, NoColumns, ShapeMismatch, DirectionMismatch |
| 5–7 | `MatrixError`: NonFinite(row,col), RangeOverflow(col), NoVariation |
| 11–15 | `TopsisError`: InvalidShape, InvalidMask(col), InvalidValue(row,col), InvalidWeights, NumericFailure |
| 20–23 | Unknown operation, invalid direction/mask code(col), unsupported dimensions, insufficient frame capacity |
| 30–31 | Host: invalid argument/type or reentry, disposed instance |
| 32–35 | Host: null allocation, trap or malformed output, initialization/version failure, invalid allocation range/alignment |

The adapter checks lengths before packing (3/4 for raw values/directions, 11 for normalized shape/mask length, 14 for weights). The raw ABI has only a total capacity, not individual array lengths. Shorter than two slots returns 23 without coordinates. Never read previous outputs on error. Callers of the raw ABI must provide a live, exclusive allocation with truthful capacity: arbitrary pointers, aliases with runtime storage, double frees and use after free are **not** protected by the module.

Calls are synchronous and non-reentrant. Blood borrows the frame only during the call. Recreate views after allocation or computation because `memory.grow` can detach them. Copy results before freeing the frame exactly once with the original byte count, including on mathematical errors. The adapter uses `finally`, retires a broken instance on allocation failure, invalid pointer, trap or malformed result, and requires a fresh `createModel` for recovery. `dispose()` drops the instance reference, not previously copied arrays. `live` counts outstanding host frames only; `pages` measures linear capacity in 64 KiB pages, not allocator usage. Stable pages do not prove the absence of internal leaks.
