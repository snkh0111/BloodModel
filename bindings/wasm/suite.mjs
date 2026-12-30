import { createModel } from './adapter.mjs';

const example = {
  op: 'entropy_topsis', rows: 3, cols: 2,
  values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
};
const manual = { ...example, op: 'topsis', weights: [3, 2] };
const critic = { ...example, op: 'critic_topsis' };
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
  let shortHeader, shortOutput, overflow;
  try {
    const frame = new Float64Array(e.memory.buffer, ptr, length);
    frame.fill(-99);
    frame.set([...example.values, ...example.directions], 2);
    shortHeader = e.bm_run(4, 3, 2, ptr, 1);
    shortOutput = e.bm_run(4, 3, 2, ptr, length - 1);
    check(shortHeader === 23 && shortOutput === 23 &&
      new Float64Array(e.memory.buffer, ptr, length).at(-1) === -99, 'Short frame');
    overflow = e.bm_run(4, 65536, 65536, ptr, length);
    check(overflow === 22, 'Unchecked dimension product');
    check(e.bm_run(4, 3, 2, ptr, length) === 0, 'Frame recovery');
    check(new Float64Array(e.memory.buffer, ptr, length).slice(-3).join() === '1,3,2', 'Raw ranks');
  } finally {
    e.blood_free(ptr, size);
  }

  // One owned 3x2 critic frame: 2 header + N values + C directions
  // + N normalized + 6C columns + 4R evaluation.
  const criticLength = 2 + 2 * 6 + 7 * 2 + 4 * 3;
  const criticSize = criticLength * Float64Array.BYTES_PER_ELEMENT;
  const cptr = e.blood_alloc(criticSize, 16) >>> 0;
  check(cptr && cptr % 8 === 0 && cptr + criticSize <= e.memory.buffer.byteLength, 'Bad critic allocation');
  let criticRaw;
  try {
    const frame = new Float64Array(e.memory.buffer, cptr, criticLength);
    frame.fill(-99);
    frame.set([...critic.values, ...critic.directions], 2);
    const short = e.bm_run(7, 3, 2, cptr, criticLength - 1);
    check(short === 23 && new Float64Array(e.memory.buffer, cptr, criticLength).at(-1) === -99,
      'Short critic frame');
    const ok = e.bm_run(7, 3, 2, cptr, criticLength);
    const out = new Float64Array(e.memory.buffer, cptr, criticLength);
    check(ok === 0 && out[0] === -1 && out[1] === -1 && out[16] === 0 && out[17] === 0 &&
      out[37] === 1 && out[38] === 3 && out[39] === 2, 'Raw critic frame');
    check(Math.abs(out[24] - 0.4899959967967964) < 1e-12 &&
      Math.abs(out[26] - 0.4899959967967964) < 1e-12, 'Raw critic weights');
    frame.fill(-99);
    frame.set([4, 7, 4, 7, 4, 7, 0, 1], 2);
    const invalid = e.bm_run(7, 3, 2, cptr, criticLength);
    check(invalid === 7 && new Float64Array(e.memory.buffer, cptr, criticLength)[0] === -1,
      'Raw critic no-variation');
    const unknownOp = e.bm_run(8, 3, 2, cptr, criticLength);
    check(unknownOp === 20, 'Unknown operation');
    frame.fill(-99);
    frame.set([...critic.values, ...critic.directions], 2);
    check(e.bm_run(7, 3, 2, cptr, criticLength) === 0, 'Raw critic recovery');
    const big = e.bm_run(7, 1, 2, cptr, criticLength);
    const noCols = e.bm_run(7, 3, 0, cptr, criticLength);
    check(big === 1 && noCols === 2, 'Raw critic shape errors');
    criticRaw = { ok, short, invalid, unknownOp, big, noCols };
  } finally {
    e.blood_free(cptr, criticSize);
  }
  return { valid, bytes: bytes.byteLength, imports, exports, abi, shortHeader, shortOutput,
    overflow, criticRaw };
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

export function criticExceptionCases() {
  const tests = [
    ['allConstant', { values: [4, 7, 4, 7, 4, 7], directions: [0, 1] }, 7],
    ['noConflict', { values: [0, 0, 50, 50, 100, 100], directions: [0, 0] }, 17],
    ['directionCode', { directions: [0, 2] }, 21, -1, 1],
    ['directionLength', { directions: [0] }, 4],
    ['shortValues', { values: [1] }, 3],
    ['longValues', { values: [...critic.values, 0] }, 3],
    ['weightsGiven', { weights: [1, 1] }, 14],
    ['zeroRows', { rows: 0 }, 1], ['oneRow', { rows: 1 }, 1], ['zeroCols', { cols: 0 }, 2],
    ['rowLimit', { rows: 10001 }, 22], ['colLimit', { cols: 513 }, 22],
    ['wideLimit', { rows: 2, cols: 50000 }, 22],
    ['tallLimit', { rows: 50000, cols: 2 }, 22],
    ['cellLimit', { rows: 10000, cols: 11 }, 22],
    ['fractional', { rows: 2.5 }, 30],
    ['rangeOverflow', { values: [-Number.MAX_VALUE, 1, Number.MAX_VALUE, 2, 3, 4] }, 6, -1, 0],
  ];
  for (const x of [NaN, Infinity, -Infinity]) {
    tests.push([`value${x}`, { values: [60, 100, 75, x, 90, 140] }, 5, 1, 1]);
  }
  return tests;
}

function criticSuite(model, reference) {
  const exceptions = {};
  const tests = criticExceptionCases();
  for (const [name, patch, code, row = -1, col = -1] of tests) {
    const got = call(model, { ...critic, ...patch });
    check(got.error === code && got.row === row && got.col === col,
      `critic ${name}: ${JSON.stringify(got)}`);
    exceptions[name] = got;
    same(call(model, critic), reference);
  }
  const fresh = call(model, critic);
  check(Object.keys(fresh).join() ===
    'normalized,constant,sigma,conflict,information,critic_weights,weights,d_plus,d_minus,scores,ranks',
  'Critic field order');
  check(Object.values(fresh).every(Array.isArray) && fresh.weights !== fresh.critic_weights,
    'Critic result arrays');
  check(fresh.constant.join() === '0,0' && fresh.ranks.join() === '1,3,2', 'Critic basics');
  check(Math.abs(fresh.critic_weights[0] - 0.4899959967967964) < 1e-12, 'Critic weight value');
  const normalized = call(model, { ...example, op: 'normalize' });
  check(normalized.normalized.every((v, i) => Object.is(v, reference.normalized[i])),
    'Critic normalized equivalence');
  const evaluation = call(model, { op: 'topsis_normalized', rows: 3, cols: 2,
    values: reference.normalized, directions: reference.constant, weights: reference.critic_weights });
  for (const key of ['weights', 'd_plus', 'd_minus', 'scores', 'ranks']) {
    check(evaluation[key].every((v, i) => Object.is(v, reference[key][i])),
      `Critic TOPSIS equivalence ${key}`);
  }
  fresh.normalized[0] = 99;
  fresh.critic_weights[0] = -1;
  fresh.ranks[0] = 7;
  same(call(model, critic), reference);
  return { exceptions, recovered: tests.length };
}

export { call, check, example, manual, matrix, same, critic as criticExample };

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
    const criticReference = call(model, critic);
    check(criticReference.ranks.join() === '1,3,2', 'Critic equipment ranking');
    metrics.critic = { example: criticReference, ...criticSuite(model, criticReference) };
    metrics.critic.success = batch(model, [critic], 1000);
    metrics.critic.alternating = batch(model,
      [{ ...critic, values: [4, 7, 4, 7, 4, 7], directions: [0, 1] }, critic], 1000, 0);
    check(metrics.critic.success.endPages === metrics.critic.success.warmPages,
      'Critic repeated call memory growth');
    metrics.exceptions = exceptions(model, reference);
    metrics.success = batch(model, [example], 1000);
    metrics.alternating = batch(model, [{ ...example, values: Array(6).fill(1) }, example], 1000, 0);
    metrics.switching = batch(model, [manual, matrix(10, 5), example, matrix(100, 10), critic], 100);
    const other = await createModel(bytes);
    try {
      const before = other.pages;
      metrics.performance = [];
      for (const [rows, cols] of [[10, 5], [100, 10], [1000, 10], [10000, 10]]) {
        await new Promise(resolve => setTimeout(resolve, 0));
        metrics.performance.push({ rows, cols, ...batch(model, [matrix(rows, cols)], 10) });
      }
      metrics.critic.performance = [];
      for (const [rows, cols] of [[10, 5], [100, 10], [1000, 10], [10000, 10]]) {
        await new Promise(resolve => setTimeout(resolve, 0));
        const request = { ...matrix(rows, cols), op: 'critic_topsis' };
        metrics.critic.performance.push({ rows, cols, ...batch(model, [request], 3) });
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
