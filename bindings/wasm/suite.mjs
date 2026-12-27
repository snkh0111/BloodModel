import { createModel } from './adapter.mjs';

const example = {
  op: 'entropy_topsis', rows: 3, cols: 2,
  values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
};
const manual = { ...example, op: 'topsis', weights: [3, 2] };
const normalized = {
  ...example, op: 'entropy_weights_normalized',
  values: [0, 1, 0.5, 0.25, 1, 0], directions: [0, 0],
};

function check(ok, message) {
  if (!ok) throw new Error(message);
}

function same(actual, expected) {
  check(Object.keys(actual).length === Object.keys(expected).length, 'Result fields changed');
  for (const [key, a] of Object.entries(expected)) {
    const b = actual[key];
    check(Array.isArray(b) && a.length === b.length && a.every((v, i) => Object.is(v, b[i])),
      `Non-deterministic ${key}`);
  }
}

function call(model, request) {
  try {
    return model.run(request);
  } catch (e) {
    if (![e.code, e.row, e.col].every(Number.isInteger)) throw e;
    return { error: e.code, row: e.row, col: e.col };
  } finally {
    check(model.live === 0, 'Unreleased host frame');
  }
}

async function inspect(bytes) {
  const valid = WebAssembly.validate(bytes);
  check(valid, 'Invalid Wasm');
  const module = await WebAssembly.compile(bytes);
  const imports = WebAssembly.Module.imports(module);
  const exports = WebAssembly.Module.exports(module);
  check(imports.length === 0, 'Unexpected imports');
  const e = (await WebAssembly.instantiate(module)).exports;
  e.__wasm_call_ctors();
  const abi = e.bm_abi_version();
  check(abi === 1, 'Wrong ABI version');

  // One owned 3x2 entropy-TOPSIS frame. Only shorten the declared slice,
  // never forge an address or claim more than the allocation contains.
  const length = 2 + 6 + 2 + 6 + 2 + 2 + 4 * 3;
  const size = length * Float64Array.BYTES_PER_ELEMENT;
  const ptr = e.blood_alloc(size, 16) >>> 0;
  check(ptr && ptr % 8 === 0 && ptr + size <= e.memory.buffer.byteLength, 'Bad allocation');
  try {
    const frame = new Float64Array(e.memory.buffer, ptr, length);
    frame.fill(-99);
    frame.set([...example.values, ...example.directions], 2);
    const shortHeader = e.bm_run(4, 3, 2, ptr, 1);
    const shortOutput = e.bm_run(4, 3, 2, ptr, length - 1);
    check(shortHeader === 23 && shortOutput === 23 &&
      new Float64Array(e.memory.buffer, ptr, length).at(-1) === -99, 'Short frame');
    const overflow = e.bm_run(4, 65536, 65536, ptr, length);
    check(overflow === 22, 'Unchecked dimension product');
    check(e.bm_run(4, 3, 2, ptr, length) === 0, 'Frame recovery');
    check(new Float64Array(e.memory.buffer, ptr, length).slice(-3).join() === '1,3,2', 'Raw ranks');
    return { valid, bytes: bytes.byteLength, imports, exports, abi, shortHeader, shortOutput, overflow };
  } finally {
    e.blood_free(ptr, size);
  }
}

export function exceptionCases() {
  const tests = [
    ['zeroRows', { rows: 0 }, 1], ['oneRow', { rows: 1 }, 1], ['zeroCols', { cols: 0 }, 2],
    ['shortValues', { values: [1] }, 3], ['longValues', { values: [...example.values, 0] }, 3],
    ['directionLength', { directions: [1] }, 4], ['directionCode', { directions: [0, 2] }, 21, -1, 1],
    ['weightLength', { ...manual, weights: [1] }, 14], ['missingWeights', { op: 'topsis' }, 14],
    ['negativeWeight', { ...manual, weights: [-1, 1] }, 14], ['zeroWeights', { ...manual, weights: [0, 0] }, 14],
    ['rangeOverflow', { values: [-Number.MAX_VALUE, 1, Number.MAX_VALUE, 2, 3, 4] }, 6, -1, 0],
    ['allEqual', { values: Array(6).fill(1) }, 7],
    ['normalizedShape', { ...normalized, rows: 1 }, 11],
    ['shortMask', { ...normalized, directions: [0] }, 11],
    ['shortNormalized', { ...normalized, values: [] }, 11],
    ['maskMismatch', { ...normalized, directions: [1, 0] }, 12, -1, 0],
    ['maskCode', { ...normalized, directions: [-1, 0] }, 21, -1, 0],
    ['outsideUnit', { ...normalized, values: [0, 1, 0, 2, 1, 0] }, 13, 1, 1],
    ['operation', { op: 'unknown' }, 20], ['fractional', { rows: 2.5 }, 30],
    ['unsafe', { rows: 2 ** 53 }, 30], ['productOverflow', { rows: 2 ** 32, cols: 2 ** 32 }, 22],
    ['rowLimit', { rows: 10001 }, 22], ['colLimit', { cols: 513 }, 22],
    ['cellLimit', { rows: 10000, cols: 11 }, 22],
  ];
  for (const x of [NaN, Infinity, -Infinity]) {
    tests.push([`value${x}`, { values: [60, 100, 75, x, 90, 140] }, 5, 1, 1],
      [`weight${x}`, { ...manual, weights: [1, x] }, 14]);
  }
  return tests;
}

function exceptions(model, reference) {
  const tests = exceptionCases();
  const errors = {};
  for (const [name, patch, code, row = -1, col = -1] of tests) {
    const got = call(model, { ...example, ...patch });
    check(got.error === code && got.row === row && got.col === col, `${name}: ${JSON.stringify(got)}`);
    errors[name] = got;
    same(call(model, example), reference);
  }
  const constant = call(model, { ...example, values: [1, 0, 1, 2, 1, 4] });
  check(constant.weights.join() === '0,1', 'Constant column was weighted');
  return { errors, recovered: tests.length, constant };
}

function matrix(rows, cols) {
  return {
    op: 'entropy_topsis', rows, cols,
    values: Array.from({ length: rows * cols }, (_, i) => (i * 7919 + 17) % 10007),
    directions: Array.from({ length: cols }, (_, i) => i % 2),
  };
}

function batch(model, requests, rounds, expectedFailureIndex = -1) {
  const initialPages = model.pages;
  const expected = requests.map((request, i) => {
    const result = call(model, request);
    check(i === expectedFailureIndex ? result.error === 7 : result.ranks?.length === request.rows,
      `Unexpected warmup for ${request.rows}x${request.cols}: ${result.error}`);
    return result;
  });
  const warmPages = model.pages;
  let peakPages = warmPages, errors = 0, elapsedMs = 0;
  for (let i = 0; i < rounds; i++) {
    for (const [j, request] of requests.entries()) {
      const start = performance.now();
      const result = call(model, request);
      elapsedMs += performance.now() - start;
      peakPages = Math.max(peakPages, model.pages);
      if (expected[j].error) {
        check(result.error === 7 && result.row === -1 && result.col === -1, 'Alternating error');
        errors++;
      } else {
        same(result, expected[j]);
      }
    }
  }
  const calls = rounds * requests.length;
  return { calls, errors, elapsedMs, meanMs: elapsedMs / calls, initialPages, warmPages,
    peakPages, endPages: model.pages, live: model.live };
}

export { call, check, example, manual, matrix, same };

export async function run(bytes, cases) {
  const metrics = { module: await inspect(bytes) };
  const start = performance.now();
  const model = await createModel(bytes);
  metrics.initMs = performance.now() - start;
  let reference;
  try {
    reference = call(model, example);
    check(reference.ranks.join() === '1,3,2', 'Equipment ranking');
    const weighted = call(model, manual);
    check(weighted.ranks.join() === '3,2,1', 'Manual ranking');
    metrics.example = { automatic: reference, manual: weighted };
    metrics.exceptions = exceptions(model, reference);
    metrics.success = batch(model, [example], 1000);
    metrics.alternating = batch(model, [{ ...example, values: Array(6).fill(1) }, example], 1000, 0);
    metrics.switching = batch(model, [manual, matrix(10, 5), example, matrix(100, 10)], 250);
    const other = await createModel(bytes);
    try {
      const before = other.pages;
      metrics.performance = [];
      for (const [rows, cols] of [[10, 5], [100, 10], [1000, 10], [10000, 10]]) {
        await new Promise(resolve => setTimeout(resolve, 0));
        metrics.performance.push({ rows, cols, ...batch(model, [matrix(rows, cols)], 10) });
      }
      check(other.pages === before && other.live === 0, 'Instances share memory');
      same(call(other, example), reference);
      other.dispose();
      check(call(other, example).error === 31, 'Disposed model accepted a call');
      same(call(model, manual), weighted);
      same(call(model, example), reference);
      metrics.isolation = { idlePages: before, disposedError: 31, survivor: true };
    } finally {
      other.dispose();
    }
  } finally {
    model.dispose();
  }

  const rebuilt = await createModel(bytes);
  try {
    same(call(rebuilt, example), reference);
    metrics.isolation.rebuiltPages = rebuilt.pages;
    // The JSON corpus spells non-finite numbers as strings.
    const results = cases.map(c => call(rebuilt, { ...c, values: c.values.map(Number),
      weights: c.weights?.map(Number) }));
    same(call(rebuilt, example), reference);
    metrics.corpus = { count: results.length, errors: results.filter(r => r.error).length,
      endPages: rebuilt.pages, live: rebuilt.live };
    return { results, metrics };
  } finally {
    rebuilt.dispose();
  }
}

if (import.meta.main && typeof process !== 'undefined' && process.versions?.node) {
  const { readFile, writeFile } = await import('node:fs/promises');
  const { join } = await import('node:path');
  const [file, dir] = process.argv.slice(2);
  if (!file || !dir) throw new Error('Usage: node suite.mjs MODULE.wasm DIR');
  const { results, metrics } = await run(await readFile(file),
    JSON.parse(await readFile(join(dir, 'cases.json'), 'utf8')));
  await writeFile(join(dir, 'node.json'), JSON.stringify(results));
  await writeFile(join(dir, 'node-metrics.json'), JSON.stringify(metrics, null, 2));
}
