// Exercise host failure paths without exhausting real browser memory or
// passing invalid pointers to Blood. All non-overridden calls use the build.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { createModel } from './adapter.mjs';

const bytes = await readFile(process.argv[2]);
const request = { op: 'normalize', rows: 2, cols: 1, values: [1, 2], directions: [0] };

async function instrument(t, overrides) {
  const instantiate = WebAssembly.instantiate;
  t.mock.method(WebAssembly, 'instantiate', async module => {
    const { exports: e } = await instantiate(module);
    return { exports: { ...e, ...overrides(e) } };
  });
  return createModel(bytes);
}

test('bad binary or ABI is rejected before use', async t => {
  await assert.rejects(createModel(new Uint8Array()), { code: 34 });
  await assert.rejects(instrument(t, () => ({ bm_abi_version: () => 2 })), { code: 34 });
});

for (const [ptr, code] of [[0, 32], [3, 35], [-8, 35]]) {
  test(`invalid allocation result ${ptr} retires the instance`, async t => {
    const m = await instrument(t, () => ({ blood_alloc: () => ptr }));
    assert.throws(() => m.run(request), { code });
    assert.throws(() => m.run(request), { code: 31 });
  });
}

test('an older module rejects op 7 explicitly and stays usable', async t => {
  const m = await instrument(t, e => ({
    bm_run(op, rows, cols, ptr, slots) {
      if (op === 7) {
        new Float64Array(e.memory.buffer, ptr, 2).fill(-1);
        return 20;
      }
      return e.bm_run(op, rows, cols, ptr, slots);
    },
  }));
  const critic = { op: 'critic_topsis', rows: 3, cols: 2,
    values: [60, 100, 75, 130, 90, 140], directions: [0, 1] };
  assert.throws(() => m.run(critic), err =>
    err.code === 20 && err.row === -1 && err.col === -1);
  assert.deepEqual(m.run(request).normalized, [0, 1]);
  assert.throws(() => m.run(critic), { code: 20 });
  m.dispose();
});

test('growth, overlapping source views, copied results and trap cleanup', async t => {
  let constructors = 0, frees = 0, calls = 0;
  const m = await instrument(t, e => ({
    __wasm_call_ctors() { constructors++; e.__wasm_call_ctors(); },
    blood_free(...args) { e.blood_free(...args); frees++; },
    bm_run(...args) {
      if (++calls === 3) throw new WebAssembly.RuntimeError('injected trap');
      const code = e.bm_run(...args);
      e.memory.grow(1);
      return code;
    },
  }));
  const values = new Float64Array([0, 2]);
  const first = m.run({ ...request, values, directions: values.subarray(0, 1) });
  assert.deepEqual(m.run({ ...request, directions: [1] }).normalized, [1, 0]);
  assert.deepEqual(first.normalized, [0, 1]);
  assert.throws(() => m.run(request), { code: 33 });
  assert.throws(() => m.run(request), { code: 31 });
  assert.deepEqual([constructors, frees, m.live], [1, 3, 0]);
});
