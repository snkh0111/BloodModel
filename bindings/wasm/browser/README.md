# Experimental Browser SDK

This client runs the [native Blood WebAssembly binding](../README.md) in a dedicated module Worker. It is not a hosted playground. No package manager, server-side calculation, shared memory or cross-origin isolation is required.

## Static integration

Build `model.wasm` as described in the [binding instructions](../README.md#build-and-verify). Serve a trusted build and these files from the same HTTP(S) origin, preserving their relative layout:

```text
model.wasm
adapter.mjs
browser/client.mjs
browser/protocol.mjs
browser/worker.mjs
```

Use a JavaScript MIME type for `.mjs` and `application/wasm` for the module. For a page in this directory (including under a project subpath):

```js
import { createBloodModelClient } from './browser/client.mjs';

const client = createBloodModelClient({ wasmURL: './model.wasm', timeoutMs: 30000 });
try {
  await client.warmup(); // optional; run() also starts a cold worker
  const controller = new AbortController();
  const task = client.run({
    op: 'entropy_topsis', rows: 3, cols: 2,
    values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
  }, { signal: controller.signal, timeoutMs: 5000 });
  // A cancellation handler can call controller.abort() or client.cancel().
  const result = await task;
  console.log(result.ranks); // [1, 3, 2]
} catch (error) {
  console.warn(error.kind, error.code, error.row, error.col);
} finally {
  client.dispose(); // normally once, when leaving the page or replacing the client
}
```

`wasmURL` is a required string or URL resolved against `document.baseURI`; the Worker URL is relative to the client module. Invalid configuration throws synchronously. Do not put user data in URLs. Only static resources are needed on startup and rebuild. The module fetch omits credentials and rejects redirects. No telemetry, storage, cookies or network access is needed to calculate. Serve trusted static files without redirects. If using CSP, allow same-origin scripts, workers and fetches, and WebAssembly compilation (`'wasm-unsafe-eval'`). A site's own scripts, caches and service workers are outside this client's control.

CRITIC-TOPSIS uses the same entry point and request shape as the other operations:

```js
const critic = await client.run({
  op: 'critic_topsis', rows: 3, cols: 2,
  values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
});
console.log(critic.critic_weights, critic.weights, critic.ranks);
// [0.48999599679679645, 0.5100040032032036]
// [0.4899959967967964, 0.5100040032032036]
// [1, 3, 2]
```

The result contains `normalized`, `constant`, `sigma`, `conflict`, `information`, `critic_weights`, `weights`, `d_plus`, `d_minus`, `scores`, and `ranks` in that order (see [ABI v1](../README.md#abi-v1) for exact lengths and frame math). `constant` is a numeric 0/1 mask in original column order; `critic_weights` are the CRITIC weights and `weights` are the TOPSIS effective weights. Every result array is a fresh ordinary array copied out of WASM memory.

AHP operations use the same client. `ahp_weights` takes a standalone complete row-major judgment matrix and returns native diagnostics even when consistency fails; `ahp_topsis` takes a raw decision matrix, directions and a matching judgment matrix, preserves constant criteria in the judgment matrix, zeros them only in the effective `weights`, and rejects inconsistent judgments with recoverable code `52` instead of returning ranks:

```js
const weights = await client.run({
  op: 'ahp_weights', size: 3,
  values: [1, 2, 4, 0.5, 1, 2, 0.25, 0.5, 1],
});
console.log(weights.status, weights.consistency_ratio, weights.weights);
// Passed 0 [0.5714285714285714, 0.2857142857142857, 0.14285714285714285]

const ranked = await client.run({
  op: 'ahp_topsis', rows: 3, cols: 3,
  values: [1, 7, 1, 3, 7, 3, 1, 7, 1], directions: [0, 0, 1],
  judgment: { size: 3, values: [1, 0.5, 2, 2, 1, 4, 0.5, 0.25, 1] },
});
console.log(ranked.constant, ranked.ahp_weights, ranked.weights, ranked.ranks);
// [0, 1, 0] [0.2857..., 0.5714..., 0.1428...] [0.6666..., 0, 0.3333...] [2, 1, 2]
```

For orders 1 and 2, `status` is `NotApplicable` and `consistency_ratio` is `null` (never `0`). A standalone `Failed` result keeps numeric `consistency_ratio` and weights so a UI can display diagnostics before the user edits the matrix; `ahp_topsis` rejects it with code `52` and no ranking, and the healthy Worker remains reusable. All result arrays are fresh copies; scalar diagnostics are numbers, status is a string, and `consistency_ratio` is `number | null`.

## Calls and ownership

- Creation is synchronous and lazy. `warmup(options)` and `run(request, options)` return Promises. Both accept an optional `signal` and `timeoutMs` (integer 1–2147483647; default 30000). The budget includes cold initialization. Timers cannot interrupt a blocked main thread or guarantee a real-time deadline.
- One client accepts one active call, including initialization. Overlaps reject with `BUSY` without queuing or superseding the first call. Independent clients own independent Workers. Reuse a client across calls.
- `cancel()` returns whether it interrupted a pending call. `dispose()` is terminal and idempotent. Cancellation, timeout, disposal and fatal errors terminate the Worker rather than posting a message to busy synchronous Wasm. Except after disposal, the next explicit call starts a new Worker if needed. Nothing is automatically retried. A silent Worker loss is bounded by the timeout.
- `status()` returns `{state, generation, pending, pages, live}`. States: `idle` → `initializing` → `running` → `ready`; a warm call skips initialization, warmup skips execution. Retirement returns to `idle`; `disposed` cannot restart. `pending` is 0 or 1. `pages` (64 KiB each) and `live` (outstanding host frames) are last reply samples, not real-time heap or OS measurements; they reset on retirement.
- Use the [nine ABI v1 operations and field definitions](../README.md#abi-v1). Supply ordinary number arrays or `Float64Array`s, 2–10000 rows, 1–512 columns, at most 100000 row-major f64 cells for decision-matrix calls; `ahp_weights` instead accepts a standalone order 1–15 judgment matrix (`size`, `n²` values) without decision rows. `ahp_topsis` takes `judgment: { size, values }` with `size === cols`. The client checks dimensions and all lengths before copying, then transfers only its own snapshots. Do not mutate shared storage concurrently during copying. Caller buffers remain attached; results are independent ordinary arrays. Copying, message deserialization and result validation still cost main-thread time. Isolation is not a promise of higher throughput. No CRITIC- or AHP-specific decision limit is added; 195×512 CRITIC completed in roughly 0.2–0.4 s in local Chromium/Firefox/WebKit Worker runs, AHP `ahp_topsis` at 10,000×10 completed in single-digit milliseconds directly and with normal Worker messaging overhead, and 2×50000 is rejected by the existing 512-column limit before computation. See [ABI v1](../README.md#abi-v1) for field lengths, frame formulas, status/CR encoding and error codes.

## Failures and protocol

Check `error.kind`; binding errors retain `ModelError.code`, `row` and `col` (zero-based, `-1` if unavailable). `INPUT_ERROR` covers local argument checks. `MATHEMATICAL_ERROR` covers native validation and computation errors, including critical/non-finite cells, CRITIC codes 16/17, and all AHP codes 40–52 (validation coordinate codes 42–45, criteria mismatch 51, inconsistency 52, size/shape 40/41). `UNSUPPORTED_OPERATION` (code `20`, coordinates `-1,-1`) means the loaded module does not implement the requested operation, such as an old module receiving `critic_topsis`, `ahp_weights` or `ahp_topsis`; it is recoverable, leaves the Worker `ready`, and never returns a substitute result. Neither it nor `INPUT_ERROR`/`MATHEMATICAL_ERROR` retires a healthy Worker. Other kinds are `BUSY`, `DISPOSED`, `CANCELLED`, `TIMEOUT`, `UNAVAILABLE`, `LOAD_ERROR`, `COMPILE_ERROR`, `IMPORT_ERROR`, `ABI_MISMATCH`, `ALLOCATION_ERROR` (32/35), `TRAP` (including malformed output, 33), `WORKER_ERROR` and `PROTOCOL_ERROR`. There is no main-thread fallback.

Internal messages carry `version: 1`, `type`, `generation` and `requestId`. IDs increase per client. `INIT {wasmURL}` → `READY` follows the adapter's ABI check. A cold call uses the same ID for `RUN {request}` → `RESULT {result}`. `ERROR {error}` reports a failed step; replies also carry `pages` and `live`. Responses are checked against the current Worker, generation, request, phase and field shapes, including critic `constant` 0/1 masks and exact array lengths, plus AHP status values, integer iteration counts, numeric diagnostics, null CR exactly for `NotApplicable`, numeric non-negative CR when present, and rejection of a `Failed` status in an `ahp_topsis` success payload. Old replies are ignored. Termination needs no protocol round trip.

## Local verification

Follow the parent build, `parity.py prepare` and Playwright setup instructions, then from the repository root run:

```sh
python -I bindings/wasm/browser/tests/run.py "$out/model.wasm" "$out"
```

The runner binds ephemeral loopback only, under `/BloodModel/`, with an asset allowlist, request recording and a strict CSP. It checks cold and rebuilt warm calls for network activity, runs all 409 Worker cases (310 original operations, 49 CRITIC-TOPSIS cases and 50 AHP/AHP-TOPSIS cases covering orders 1–15, inconsistency, threshold, permutations, constant columns, criteria mismatch and validation errors) through the original Native/Decimal comparison, and compares the direct adapter in-page using `Object.is`. Critic results include `sigma`, `conflict`, `information` and both weight vectors; AHP results include scalar diagnostics, status strings, null-vs-numeric CR semantics, raw `ahp_weights` and effective weights. Malformed critic and AHP replies, unsupported-operation recoverability, repeated calls, alternating errors and large shapes including 195×512 and 10,000×10 are exercised. Only tests instantiate the direct comparison model on the page. Faults use independent test modules; a synchronous test Wasm loop signals entry before cancellation. Results and timing observations go to `sdk-*.json` in the prepared directory. The runner also exercises 1000 successive successes, alternating and repeated failures, changing shapes, trusted clicks, animation frames, timers and Worker churn. Playwright WebKit is not Safari. Use desktop engines with Python Playwright; installed Chrome is the fallback if bundled Chromium cannot launch. No test page or fixture belongs in a deployment.
