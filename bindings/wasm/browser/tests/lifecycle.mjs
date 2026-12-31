import { createBloodModelClient } from '../client.mjs';
import {
  ahpInconsistentWeightsExample, ahpTopsisExample, ahpTopsisExceptionCases,
  ahpTopsisInconsistentExample, ahpWeightsExample, ahpWeightsExceptionCases,
  criticExample, criticExceptionCases, same,
} from '../../suite.mjs';

const sample = { op: 'normalize', rows: 2, cols: 1, values: [1, 2], directions: [0] };
const now = () => performance.now();

// Run serially: the instrumentation is scoped to this page and restored even
// on assertion failure. All computations except blocking-worker use the SDK's
// real module worker. Injection never requires a production test hook.
export async function lifecycle(wasmURL) {
  const start = now();
  const NativeWorker = globalThis.Worker;
  const workers = [], clients = new Set();
  const stats = { assertions: 0, errors: {}, inputs: 0, recoveries: 0, stale: 0, blocking: {} };
  let next = null;
  function check(ok, label) {
    stats.assertions++;
    if (!ok) throw new Error(`Lifecycle: ${label}`);
  }
  class Probe extends NativeWorker {
    constructor(url, options) {
      const mode = next;
      next = null;
      if (mode === 'throw') throw new DOMException('Injected constructor failure', 'SecurityError');
      if (mode === 'block') url = new URL('./blocking-worker.mjs', import.meta.url);
      super(url, options);
      workers.push(this);
      this.sent = [];
      this.terminated = 0;
      this.mode = mode;
      if (mode === 'block') {
        this.entered = new Promise(resolve => this.addEventListener('message', event => {
          if (event.data?.test !== 'inside-loop') return;
          event.stopImmediatePropagation();
          resolve(event.data.requestId);
        }, true));
      }
    }
    postMessage(message, ...args) {
      this.sent.push(message);
      if (message.type === 'INIT' && this.mode?.fixture) {
        message = { ...message, wasmURL: new URL(`fixtures/${this.mode.fixture}.wasm`, document.baseURI).href };
      }
      if (message.type === 'INIT' && this.mode === 'hold') return;
      super.postMessage(message, ...args);
    }
    terminate() {
      this.terminated++;
      this.terminatedAt = now();
      super.terminate();
    }
  }
  const latest = () => workers.at(-1);
  function client(options = {}) {
    const c = createBloodModelClient({ wasmURL, ...options });
    clients.add(c);
    return c;
  }
  function status(c, state, pending = 0) {
    const s = c.status();
    check(s.state === state && s.pending === pending && Number.isSafeInteger(s.generation),
      `expected ${state}/${pending}, got ${JSON.stringify(s)}`);
    if (!pending) check(s.live === 0 && (state === 'ready' ? s.pages > 0 : s.pages === 0),
      `resources ${JSON.stringify(s)}`);
    return s.generation;
  }
  async function rejects(promise, kind, code, row = -1, col = -1) {
    check(promise instanceof Promise, `${kind}: expected Promise`);
    try { await promise; } catch (e) {
      check(e.kind === kind, `expected ${kind}, got ${e.kind}: ${e.message}`);
      if (code !== undefined) check(e.code === code && e.row === row && e.col === col,
        `${kind}: expected ${code}/${row}/${col}, got ${e.code}/${e.row}/${e.col}`);
      stats.errors[kind] = (stats.errors[kind] || 0) + 1;
      return;
    }
    throw new Error(`Lifecycle: expected rejection ${kind}`);
  }
  function result(r, expected = '0,1') {
    check(Array.isArray(r.normalized) && r.normalized.join() === expected, `wrong result: ${r.normalized}`);
  }
  async function recover(c, old) {
    status(c, 'idle');
    check(old.terminated === 1 && old === latest(), 'expected termination without eager restart');
    const before = workers.length;
    result(await c.run(sample));
    check(status(c, 'ready') > old.sent[0].generation && workers.length === before + 1, 'fresh generation');
    stats.recoveries++;
  }
  async function inputs(c) {
    const tests = [
      [{ op: 'unknown' }, 20], [{ rows: -1 }, 30], [{ cols: 1.5 }, 30], [{ rows: '2' }, 30],
      [{ rows: 2 ** 53 }, 30], [{ rows: 0 }, 1], [{ rows: 1 }, 1], [{ cols: 0 }, 2],
      [{ rows: 10001 }, 22], [{ cols: 513 }, 22], [{ rows: 10000, cols: 11 }, 22],
      [{ rows: 2 ** 32, cols: 2 ** 32 }, 22], [{ values: [1] }, 3], [{ values: [1, 2, 3] }, 3],
      [{ values: new Float32Array(2) }, 3], [{ values: [1, '2'] }, 30], [{ values: Array(2) }, 30],
      [{ directions: [] }, 4], [{ directions: [false] }, 30], [{ weights: [1] }, 14],
      [{ op: 'topsis' }, 14], [{ op: 'topsis', weights: ['1'] }, 30],
      [{ op: 'entropy_weights_normalized', directions: [] }, 11],
    ];
    const guarded = [1, 2];
    let reads = 0;
    Object.defineProperty(guarded, 0, { get() { reads++; return 1; } });
    tests.push([{ values: guarded, directions: [] }, 4], [{ values: guarded, weights: [1] }, 14]);
    for (const [patch, code] of tests) await rejects(c.run({ ...sample, ...patch }), 'INPUT_ERROR', code);
    for (const [name, patch, code, row = -1, col = -1] of criticExceptionCases()) {
      if ([5, 6, 7, 17, 21].includes(code)) continue;
      await rejects(c.run({ ...criticExample, ...patch }), 'INPUT_ERROR', code, row, col);
    }
    for (const [name, patch, code, row = -1, col = -1] of ahpWeightsExceptionCases()) {
      if (![30, 40, 41].includes(code)) continue;
      const kind = code >= 40 && code <= 52 ? 'MATHEMATICAL_ERROR' : 'INPUT_ERROR';
      await rejects(c.run({ ...ahpWeightsExample, ...patch }), kind, code, row, col);
    }
    for (const [name, patch, code, row = -1, col = -1] of ahpTopsisExceptionCases()) {
      if (![30, 41, 51].includes(code)) continue;
      const kind = code >= 40 && code <= 52 ? 'MATHEMATICAL_ERROR' : 'INPUT_ERROR';
      await rejects(c.run({ ...ahpTopsisExample, ...patch }), kind, code, row, col);
    }
    for (const wasmURL of [undefined, '', 'data:,x', 'file:///bad.wasm', 'https://invalid.example/bad.wasm']) {
      let error;
      try { client({ wasmURL }); } catch (e) { error = e; }
      check(error?.kind === 'INPUT_ERROR', 'unsupported WASM location');
    }
    for (const timeoutMs of [0, -1, 1.5, Infinity, NaN, '5', 2 ** 31]) {
      let error;
      try { client({ timeoutMs }); } catch (e) { error = e; }
      check(error?.kind === 'INPUT_ERROR', 'invalid default timeout');
      await rejects(c.warmup({ timeoutMs }), 'INPUT_ERROR');
      await rejects(c.run(sample, { timeoutMs }), 'INPUT_ERROR');
    }
    await rejects(c.run(sample, { signal: {} }), 'INPUT_ERROR');
    await rejects(c.run(null), 'INPUT_ERROR', 30);
    await rejects(c.run({ ...sample, get values() { throw new Error('getter'); } }), 'INPUT_ERROR', 30);
    let nested;
    await rejects(c.run({ ...sample, get values() {
      nested = rejects(c.run(sample), 'BUSY');
      return [];
    } }), 'INPUT_ERROR', 3);
    await nested;
    check(reads === 0 && workers.length === 0, 'shape errors must precede copying and initialization');
    status(c, 'idle');
    stats.inputs = tests.length;
  }
  async function mathematics(c) {
    const generation = status(c, 'ready');
    const cases = [
      [{ directions: [2] }, 21, -1, 0], [{ values: [-Number.MAX_VALUE, Number.MAX_VALUE] }, 6, -1, 0],
      [{ op: 'entropy_topsis', values: [2, 2] }, 7], [{ op: 'topsis', weights: [-1] }, 14],
      [{ op: 'topsis', weights: [0] }, 14], [{ op: 'entropy_weights_normalized', values: [0, 2] }, 13, 1, 0],
      [{ op: 'entropy_weights_normalized', values: [0, 1], directions: [1] }, 12, -1, 0],
    ];
    for (const x of [NaN, Infinity, -Infinity]) {
      cases.push([{ values: [1, x] }, 5, 1, 0], [{ op: 'topsis', weights: [x] }, 14]);
    }
    for (const [patch, ...error] of cases) {
      await rejects(c.run({ ...sample, ...patch }), 'MATHEMATICAL_ERROR', ...error);
      check(status(c, 'ready') === generation, 'math error retired a healthy worker');
      result(await c.run(sample));
    }
    const criticRef = await c.run(criticExample);
    check(criticRef.ranks.join() === '1,3,2' && Object.keys(criticRef).length === 11 &&
      criticRef.constant.join() === '0,0', 'critic worker result');
    for (const [name, patch, code, row = -1, col = -1] of criticExceptionCases()) {
      if (![5, 6, 7, 17, 21].includes(code)) continue;
      await rejects(c.run({ ...criticExample, ...patch }), 'MATHEMATICAL_ERROR', code, row, col);
      check(status(c, 'ready') === generation, `critic ${name} retired a healthy worker`);
      result(await c.run(sample));
      same(await c.run(criticExample), criticRef);
    }
    const ahpWeightsRef = await c.run(ahpWeightsExample);
    check(ahpWeightsRef.status === 'Passed' && ahpWeightsRef.consistency_ratio === 0 &&
      ahpWeightsRef.iterations === 2 &&
      Object.keys(ahpWeightsRef).join() ===
      'weights,lambda_max,iterations,residual,consistency_index,consistency_ratio,status',
    'ahp weights worker result');
    const ahpFailed = await c.run(ahpInconsistentWeightsExample);
    check(ahpFailed.status === 'Failed' && typeof ahpFailed.consistency_ratio === 'number' &&
      ahpFailed.consistency_ratio > 0.1, 'ahp failed diagnostics');
    const ahpLow = await c.run({ op: 'ahp_weights', size: 2, values: [1, 2, 0.5, 1] });
    check(ahpLow.status === 'NotApplicable' && ahpLow.consistency_ratio === null,
      'ahp low-order missing CR');
    for (const [name, patch, code, row = -1, col = -1] of ahpWeightsExceptionCases()) {
      const kind = (code >= 40 && code <= 52) || [5, 6, 7, 21].includes(code)
        ? 'MATHEMATICAL_ERROR' : 'INPUT_ERROR';
      await rejects(c.run({ ...ahpWeightsExample, ...patch }), kind, code, row, col);
      check(status(c, 'ready') === generation, `ahp weights ${name} retired a healthy worker`);
      same(await c.run(ahpWeightsExample), ahpWeightsRef);
    }
    const ahpTopsisRef = await c.run(ahpTopsisExample);
    check(ahpTopsisRef.ranks.join() === '2,1,2' && ahpTopsisRef.constant.join() === '0,1,0' &&
      ahpTopsisRef.status === 'Passed' &&
      Object.keys(ahpTopsisRef).join() ===
      'normalized,constant,ahp_weights,lambda_max,iterations,residual,consistency_index,consistency_ratio,status,weights,d_plus,d_minus,scores,ranks',
    'ahp topsis worker result');
    await rejects(c.run(ahpTopsisInconsistentExample), 'MATHEMATICAL_ERROR', 52, -1, -1);
    check(status(c, 'ready') === generation, 'ahp topsis inconsistency retired a healthy worker');
    same(await c.run(ahpTopsisExample), ahpTopsisRef);
    for (const [name, patch, code, row = -1, col = -1] of ahpTopsisExceptionCases()) {
      const kind = (code >= 40 && code <= 52) || [5, 6, 7, 21].includes(code)
        ? 'MATHEMATICAL_ERROR' : 'INPUT_ERROR';
      await rejects(c.run({ ...ahpTopsisExample, ...patch }), kind, code, row, col);
      check(status(c, 'ready') === generation, `ahp topsis ${name} retired a healthy worker`);
      same(await c.run(ahpTopsisExample), ahpTopsisRef);
    }
  }
  async function blocking(kind, abort = false, request = sample, key = abort ? 'abort' : kind.toLowerCase()) {
    const c = client();
    next = 'block';
    await c.warmup();
    const worker = latest(), controller = new AbortController();
    const begin = now(), timeoutMs = kind === 'TIMEOUT' ? 500 : 5000;
    const done = rejects(c.run(request, { signal: controller.signal, timeoutMs }), kind);
    const id = await Promise.race([worker.entered, done.then(() => null)]);
    const entered = now();
    check(id != null && id === worker.sent.at(-1).requestId, `${kind}: loop entry not witnessed`);
    status(c, 'running', 1);
    await rejects(c.run(request), 'BUSY');
    const action = now();
    if (abort) controller.abort();
    else if (kind === 'CANCELLED') check(c.cancel() === true, 'cancel active loop');
    await done;
    const end = now();
    check(!c.cancel() && worker.terminatedAt >= action && worker.terminatedAt <= end,
      `${kind}: termination did not precede settlement`);
    if (kind === 'TIMEOUT') check(end - begin >= timeoutMs - 5, 'early timeout');
    await recover(c, worker);
    stats.blocking[key] = {
      enteredMs: entered - begin, actionMs: action - begin, terminateMs: worker.terminatedAt - action,
      settledMs: end - action, totalMs: end - begin, recoveryMs: now() - end, timeoutMs,
    };
    c.dispose();
  }
  try {
    globalThis.Worker = Probe;
    const c = client();
    status(c, 'idle');
    check(c.cancel() === false, 'cancel before initialization');
    const aborted = AbortSignal.abort();
    await rejects(c.warmup({ signal: aborted }), 'CANCELLED');
    await rejects(c.run(sample, { signal: aborted }), 'CANCELLED');
    await inputs(c);

    const init = c.warmup();
    status(c, 'initializing', 1);
    await rejects(c.run(sample), 'BUSY');
    await rejects(c.warmup(), 'BUSY');
    await init;
    const generation = status(c, 'ready');
    await c.warmup();
    check(workers.length === 1 && latest().sent.length === 1 && latest().sent[0].type === 'INIT' &&
      latest().sent[0].wasmURL === new URL(wasmURL, document.baseURI).href, 'lazy, document-relative INIT');
    const values = new Float64Array([0, 2]);
    const first = c.run({ ...sample, values, directions: values.subarray(0, 1) });
    status(c, 'running', 1);
    values.set([1, 0]);
    const busy = Array.from({ length: 16 }, () => rejects(c.run(sample), 'BUSY'));
    await Promise.all([...busy, rejects(c.warmup(), 'BUSY')]);
    const copied = await first;
    result(copied);
    check(latest().sent.length === 2 && status(c, 'ready') === generation, 'busy requests queued');
    check(!c.cancel(), 'cancel completed request');
    result(await c.run({ ...sample, directions: [1] }), '1,0');
    result(copied);
    await mathematics(c);

    const lateReference = await c.run(ahpWeightsExample);
    const lateWorker = latest();
    const latePending = c.run(ahpTopsisExample);
    const lateRun = lateWorker.sent.at(-1);
    lateWorker.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'RESULT',
      generation: lateRun.generation, requestId: lateRun.requestId - 1,
      pages: c.status().pages, live: 0, result: lateReference } }));
    status(c, 'running', 1);
    stats.stale++;
    const lateResult = await latePending;
    check(lateResult.ranks.join() === '2,1,2' && lateResult.ahp_weights.length === 3,
      'stale AHP response leaked');

    const previous = latest();
    const cancelled = rejects(c.run(sample), 'CANCELLED');
    const oldRun = previous.sent.at(-1);
    check(c.cancel() && !c.cancel(), 'repeated cancellation');
    await cancelled;
    await recover(c, previous);
    const worker = latest(), prior = worker.sent.at(-1);
    const current = c.run(sample);
    const run = worker.sent.at(-1);
    check(run.type === 'RUN' && run.version === 1 && run.requestId !== prior.requestId, 'RUN identity');
    const fake = { version: 1, type: 'RESULT', generation: run.generation, requestId: run.requestId,
      pages: c.status().pages, live: 0, result: { normalized: [1, 0] } };
    for (const [target, data] of [[previous, fake], [worker, { ...fake, generation: oldRun.generation }],
      [worker, { ...fake, requestId: prior.requestId }], [worker, { ...fake, type: 'ERROR',
        requestId: prior.requestId, error: { kind: 'TRAP', message: 'stale' } }]]) {
      target.dispatchEvent(new MessageEvent('message', { data }));
      status(c, 'running', 1);
      stats.stale++;
    }
    result(await current);
    c.dispose();
    c.dispose();
    status(c, 'disposed');
    result(copied);
    await rejects(c.run(sample), 'DISPOSED');
    await rejects(c.warmup(), 'DISPOSED');
    check(!c.cancel(), 'cancel disposed client');

    const cold = client();
    const source = { ...sample, op: 'topsis', values: [1, 2], directions: [0], weights: [1] };
    const coldRun = cold.run(source);
    status(cold, 'initializing', 1);
    source.values.fill(0);
    source.directions[0] = 1;
    source.weights[0] = -1;
    source.rows = 0;
    const snapshot = await coldRun;
    result(snapshot);
    check(snapshot.ranks.join() === '2,1', 'cold input changed before dispatch');
    cold.dispose();

    for (const action of ['cancel', 'abort', 'timeout', 'dispose']) {
      const other = client(), controller = new AbortController();
      next = 'hold';
      const pending = other.warmup({ signal: controller.signal, timeoutMs: action === 'timeout' ? 40 : 30000 });
      status(other, 'initializing', 1);
      const old = latest();
      if (action === 'cancel') check(other.cancel() && !other.cancel(), 'cancel INIT');
      if (action === 'abort') controller.abort();
      if (action === 'dispose') other.dispose();
      await rejects(pending, action === 'dispose' ? 'DISPOSED' : action === 'timeout' ? 'TIMEOUT' : 'CANCELLED');
      if (action === 'dispose') status(other, 'disposed');
      else await recover(other, old);
      other.dispose();
    }
    const a = client(), b = client();
    await Promise.all([a.warmup(), b.warmup()]);
    const pending = a.run(sample), independent = b.run({ ...sample, directions: [1] });
    a.dispose();
    await rejects(pending, 'DISPOSED');
    result(await independent, '1,0');
    status(a, 'disposed');
    status(b, 'ready');
    b.dispose();

    for (const [fixture, kind, code] of [['missing', 'LOAD_ERROR'], ['bad', 'COMPILE_ERROR', 34],
      ['abi', 'ABI_MISMATCH', 34], ['imports', 'IMPORT_ERROR', 34], ['trap', 'TRAP', 33],
      ['alloc', 'ALLOCATION_ERROR', 32], ['pointer', 'ALLOCATION_ERROR', 35]]) {
      const other = client();
      next = { fixture };
      await rejects(other.run(sample), kind, code);
      await recover(other, latest());
      other.dispose();
    }
    const faults = client();
    globalThis.Worker = undefined;
    try { await rejects(faults.warmup(), 'UNAVAILABLE'); }
    finally { globalThis.Worker = Probe; }
    const wasm = globalThis.WebAssembly;
    globalThis.WebAssembly = undefined;
    try { await rejects(faults.warmup(), 'UNAVAILABLE'); }
    finally { globalThis.WebAssembly = wasm; }
    next = 'throw';
    await rejects(faults.warmup(), 'WORKER_ERROR');
    result(await faults.run(sample));
    for (const type of ['error', 'messageerror', 'message']) {
      const old = latest();
      const pending = faults.run(sample);
      const { generation, requestId } = old.sent.at(-1);
      old.dispatchEvent(type === 'error' ? new ErrorEvent(type, { message: 'injected', cancelable: true }) :
        new MessageEvent(type, { data: { version: 99, generation, requestId, type: 'RESULT' } }));
      await rejects(pending, type === 'error' ? 'WORKER_ERROR' : 'PROTOCOL_ERROR');
      await recover(faults, old);
    }
    for (const patch of [{ type: 'READY' }, { type: 'UNKNOWN' }, { result: { normalized: [NaN, 1] } },
      { result: { normalized: [0] } }, { live: 1 }, { type: 'ERROR', error: { kind: 'BUSY', message: 'invalid' } }]) {
      const old = latest(), pending = faults.run(sample);
      const { generation, requestId } = old.sent.at(-1);
      old.dispatchEvent(new MessageEvent('message', { data: { ...fake, generation, requestId, ...patch } }));
      await rejects(pending, 'PROTOCOL_ERROR');
      await recover(faults, old);
    }
    faults.dispose();
    const criticFaults = client();
    try {
      await criticFaults.warmup();
      const fresh = await criticFaults.run(criticExample);
      for (const bad of [
        { ...fresh, constant: [0] },
        { ...fresh, constant: [0, 2] },
        { ...fresh, weights: [...fresh.weights, 1] },
        { ...fresh, ranks: [1, 3, 7] },
        { ...fresh, sigma: [NaN, 0.4] },
      ]) {
        const old = latest(), pending = criticFaults.run(criticExample);
        const { generation, requestId } = old.sent.at(-1);
        old.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'RESULT',
          generation, requestId, pages: criticFaults.status().pages, live: 0, result: bad } }));
        await rejects(pending, 'PROTOCOL_ERROR');
        await recover(criticFaults, old);
      }
      const worker = latest(), pending = criticFaults.run(criticExample);
      const { generation, requestId } = worker.sent.at(-1);
      worker.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'ERROR',
        generation, requestId, pages: criticFaults.status().pages, live: 0,
        error: { kind: 'UNSUPPORTED_OPERATION', message: 'Unsupported', code: 20, row: -1, col: -1 } } }));
      await rejects(pending, 'UNSUPPORTED_OPERATION', 20, -1, -1);
      check(criticFaults.status().state === 'ready' && latest() === worker,
        'unsupported operation retired a healthy worker');
      same(await criticFaults.run(criticExample), fresh);
      const malformed = criticFaults.run(criticExample);
      const ids = worker.sent.at(-1);
      worker.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'ERROR',
        generation: ids.generation, requestId: ids.requestId, pages: criticFaults.status().pages,
        live: 0, error: { kind: 'UNSUPPORTED_OPERATION', message: 'Bad', code: 21, row: -1, col: -1 } } }));
      await rejects(malformed, 'PROTOCOL_ERROR');
      await recover(criticFaults, worker);
    } finally {
      criticFaults.dispose();
    }
    const ahpFaults = client();
    try {
      await ahpFaults.warmup();
      const freshW = await ahpFaults.run(ahpWeightsExample);
      const freshT = await ahpFaults.run(ahpTopsisExample);
      const badWeights = [
        { ...freshW, status: 'Bogus' },
        { ...freshW, status: 'NotApplicable', consistency_ratio: 0 },
        { ...freshW, status: 'Passed', consistency_ratio: null },
        { ...freshW, consistency_ratio: -1 },
        { ...freshW, iterations: 2.5 },
        { ...freshW, iterations: 0 },
        { ...freshW, weights: [...freshW.weights, 1] },
        { ...freshW, lambda_max: NaN },
        { ...freshW, weights: [1] },
      ];
      for (const bad of badWeights) {
        const old = latest(), pending = ahpFaults.run(ahpWeightsExample);
        const { generation, requestId } = old.sent.at(-1);
        old.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'RESULT',
          generation, requestId, pages: ahpFaults.status().pages, live: 0, result: bad } }));
        await rejects(pending, 'PROTOCOL_ERROR');
        await recover(ahpFaults, old);
      }
      const badTopsis = [
        { ...freshT, status: 'Failed' },
        { ...freshT, constant: [0, 2, 0] },
        { ...freshT, ranks: [1, 2, 7] },
        { ...freshT, ahp_weights: NaN },
        { ...freshT, weights: [2 / 3, 0] },
      ];
      for (const bad of badTopsis) {
        const old = latest(), pending = ahpFaults.run(ahpTopsisExample);
        const { generation, requestId } = old.sent.at(-1);
        old.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'RESULT',
          generation, requestId, pages: ahpFaults.status().pages, live: 0, result: bad } }));
        await rejects(pending, 'PROTOCOL_ERROR');
        await recover(ahpFaults, old);
      }
      const worker = latest(), pending = ahpFaults.run(ahpTopsisExample);
      const { generation, requestId } = worker.sent.at(-1);
      worker.dispatchEvent(new MessageEvent('message', { data: { version: 1, type: 'ERROR',
        generation, requestId, pages: ahpFaults.status().pages, live: 0,
        error: { kind: 'UNSUPPORTED_OPERATION', message: 'Unsupported', code: 20, row: -1, col: -1 } } }));
      await rejects(pending, 'UNSUPPORTED_OPERATION', 20, -1, -1);
      check(ahpFaults.status().state === 'ready' && latest() === worker,
        'unsupported AHP operation retired a healthy worker');
      same(await ahpFaults.run(ahpTopsisExample), freshT);
      same(await ahpFaults.run(ahpWeightsExample), freshW);
    } finally {
      ahpFaults.dispose();
    }
    await blocking('CANCELLED');
    await blocking('CANCELLED', true);
    await blocking('TIMEOUT');
    await blocking('CANCELLED', false, criticExample, 'critic-cancelled');
    await blocking('TIMEOUT', false, criticExample, 'critic-timeout');
    await blocking('CANCELLED', false, ahpTopsisExample, 'ahp-cancelled');
    await blocking('TIMEOUT', false, ahpWeightsExample, 'ahp-timeout');
    check(workers.every(w => w.terminated === 1), 'worker leak or duplicate termination');
    return { ...stats, workers: workers.length, elapsedMs: now() - start };
  } finally {
    globalThis.Worker = NativeWorker;
    for (const c of clients) c.dispose();
    for (const worker of workers) if (!worker.terminated) worker.terminate();
  }
}
