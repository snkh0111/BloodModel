const operations = [
  'normalize', 'entropy_weights', 'topsis', 'entropy_topsis',
  'topsis_normalized', 'entropy_weights_normalized', 'critic_topsis',
  'ahp_weights', 'ahp_topsis',
];

export class ModelError extends Error {
  constructor(code, row = -1, col = -1, cause) {
    super(`BloodModel error ${code} (row ${row}, column ${col})`, { cause });
    Object.assign(this, { code, row, col });
  }
}

function checkLength(data, count, code) {
  if (!(Array.isArray(data) || data instanceof Float64Array) || data.length !== count) {
    throw new ModelError(code);
  }
}

function snapshot(data, count) {
  const copy = new Float64Array(count);
  for (let i = 0; i < count; i++) {
    const x = data[i];
    if (typeof x !== 'number') throw new ModelError(30);
    copy[i] = x;
  }
  return copy;
}

const vec = (name, count, kind = 'numbers') => ({ name, count, kind });
const scalar = (name, kind, allowed) => ({ name, kind, ...(allowed ? { allowed } : {}) });
const AHP_STATUS = ['NotApplicable', 'Passed', 'Failed'];
const AHP_TOPSIS_STATUS = ['NotApplicable', 'Passed'];

function ahpScalars(allowed) {
  return [
    scalar('lambda_max', 'number'),
    scalar('iterations', 'integer'),
    scalar('residual', 'number'),
    scalar('consistency_index', 'number'),
    scalar('consistency_ratio', 'ratio'),
    scalar('status', 'status', allowed),
  ];
}

function finishFrame(base, inputs, schema) {
  const start = 2 + inputs.reduce((sum, input) => sum + input.length, 0);
  const length = start + schema.reduce((sum, field) => sum + (field.count ?? 1), 0);
  const fields = Object.fromEntries(schema.map(field => [field.name, field.count ?? 1]));
  return { ...base, inputs, schema, fields, start, length };
}

function layoutAhpWeights(request) {
  const { size, values } = request;
  if (!Number.isSafeInteger(size) || size < 0) throw new ModelError(30);
  if (size === 0 || size > 15) throw new ModelError(40);
  const count = size * size;
  checkLength(values, count, 41);
  const inputs = [snapshot(values, count)];
  const schema = [vec('weights', size), ...ahpScalars(AHP_STATUS)];
  return finishFrame({
    op: 'ahp_weights', id: 8, size, rows: size, cols: size,
    errorRows: size, errorCols: size,
    request: { op: 'ahp_weights', size, values: inputs[0] },
  }, inputs, schema);
}

function decisionNormalizeError(rows, cols, values, directions) {
  for (let j = 0; j < cols; j++) {
    const flag = directions[j];
    if (flag !== 0 && flag !== 1) return new ModelError(21, -1, j);
  }
  for (let k = 0; k < values.length; k++) {
    if (!Number.isFinite(values[k])) {
      return new ModelError(5, Math.floor(k / cols), k % cols);
    }
  }
  let varying = false;
  for (let j = 0; j < cols; j++) {
    let lo = values[j];
    let hi = lo;
    for (let i = 1; i < rows; i++) {
      const x = values[i * cols + j];
      if (x < lo) lo = x;
      if (x > hi) hi = x;
    }
    if (hi === lo) continue;
    varying = true;
    if (!Number.isFinite(hi - lo)) return new ModelError(6, -1, j);
  }
  return varying ? null : new ModelError(7, -1, -1);
}

function layoutAhpTopsis(request) {
  const { rows, cols, values, directions, judgment } = request;
  if (![rows, cols].every(Number.isSafeInteger) || rows < 0 || cols < 0) throw new ModelError(30);
  if (!judgment || typeof judgment !== 'object') throw new ModelError(30);
  const { size, values: comparisons } = judgment;
  if (!Number.isSafeInteger(size) || size < 0) throw new ModelError(30);
  // Native ahp_topsis checks the judgment order against the decision columns first.
  if (size !== cols) throw new ModelError(51);
  if (rows < 2) throw new ModelError(1);
  if (!cols) throw new ModelError(2);
  if (rows > 10000 || cols > 512 || rows * cols > 100000) throw new ModelError(22);
  const n = rows * cols;
  checkLength(values, n, 3);
  checkLength(directions, cols, 4);
  const valueSnap = snapshot(values, n);
  const directionSnap = snapshot(directions, cols);
  const jcount = size * size;
  const comparisonArray = Array.isArray(comparisons) || comparisons instanceof Float64Array;
  if (!comparisonArray || comparisons.length !== jcount) {
    // Native ahp_topsis validates and normalizes the decision matrix before
    // checking the judgment length and order. Preserve that error priority.
    const decisionError = decisionNormalizeError(rows, cols, valueSnap, directionSnap);
    if (decisionError) throw decisionError;
    throw new ModelError(size > 15 ? 40 : 41);
  }
  const comparisonSnap = snapshot(comparisons, jcount);
  const inputs = [valueSnap, directionSnap, comparisonSnap];
  const schema = [
    vec('normalized', n),
    vec('constant', cols, 'mask'),
    vec('ahp_weights', cols),
    ...ahpScalars(AHP_TOPSIS_STATUS),
    vec('weights', cols),
    vec('d_plus', rows),
    vec('d_minus', rows),
    vec('scores', rows),
    vec('ranks', rows, 'ranks'),
  ];
  return finishFrame({
    op: 'ahp_topsis', id: 9, rows, cols,
    errorRows: Math.max(rows, cols), errorCols: cols,
    request: {
      op: 'ahp_topsis', rows, cols, values: inputs[0], directions: inputs[1],
      judgment: { size, values: inputs[2] },
    },
  }, inputs, schema);
}

export function layout(request) {
  if (!request || typeof request !== 'object') throw new ModelError(30);
  const id = operations.indexOf(request.op) + 1;
  if (!id) throw new ModelError(20);
  if (id === 8) return layoutAhpWeights(request);
  if (id === 9) return layoutAhpTopsis(request);
  const { op, rows, cols, values, directions, weights = [] } = request;
  if (![rows, cols].every(Number.isSafeInteger) || rows < 0 || cols < 0) throw new ModelError(30);
  const normalized = id >= 5 && id <= 6;
  if (normalized && (rows < 2 || !cols)) throw new ModelError(11);
  if (rows < 2) throw new ModelError(1);
  if (!cols) throw new ModelError(2);
  if (rows > 10000 || cols > 512 || rows * cols > 100000) throw new ModelError(22);

  const n = rows * cols;
  const weightCount = id === 3 || id === 5 ? cols : 0;
  checkLength(values, n, normalized ? 11 : 3);
  checkLength(directions, cols, normalized ? 11 : 4);
  checkLength(weights, weightCount, 14);
  const inputs = [snapshot(values, n), snapshot(directions, cols), snapshot(weights, weightCount)];
  const schema = [];
  if (id === 7) {
    schema.push(vec('normalized', n), vec('constant', cols, 'mask'), vec('sigma', cols),
      vec('conflict', cols), vec('information', cols), vec('critic_weights', cols), vec('weights', cols));
  } else {
    if (id <= 4) schema.push(vec('normalized', n));
    if ([2, 4, 6].includes(id)) schema.push(vec('entropy', cols));
    if ([2, 3, 4, 5, 6].includes(id)) schema.push(vec('weights', cols));
  }
  if ([3, 4, 5, 7].includes(id)) {
    schema.push(vec('d_plus', rows), vec('d_minus', rows), vec('scores', rows), vec('ranks', rows, 'ranks'));
  }
  return finishFrame({
    op, id, rows, cols,
    errorRows: rows, errorCols: cols,
    request: { op, rows, cols, values: inputs[0], directions: inputs[1], weights: inputs[2] },
  }, inputs, schema);
}

function readFrame(e, frame, ptr) {
  const { rows, schema, start, length, inputs } = frame;
  const memory = new Float64Array(e.memory.buffer, ptr, length);
  memory.fill(NaN);
  let offset = 2;
  for (const input of inputs) {
    memory.set(input, offset);
    offset += input.length;
  }
  const code = e.bm_run(frame.id, frame.rows, frame.cols, ptr, length);
  // Internal Vec allocations may have detached the input view.
  const output = new Float64Array(e.memory.buffer, ptr, length);
  if (code) throw new ModelError(code, output[0], output[1]);

  const entries = [];
  let status;
  offset = start;
  for (const field of schema) {
    if (field.kind === 'numbers' || field.kind === 'mask' || field.kind === 'ranks') {
      const a = Array.from(output.subarray(offset, offset + field.count));
      const ok = a.every(Number.isFinite) &&
        (field.kind !== 'mask' || a.every(x => x === 0 || x === 1)) &&
        (field.kind !== 'ranks' || a.every(x => Number.isInteger(x) && x >= 1 && x <= rows));
      if (!ok) throw new ModelError(33);
      entries.push([field, a]);
      offset += field.count;
      continue;
    }
    const raw = output[offset++];
    if (field.kind === 'status') {
      if (raw !== 0 && raw !== 1 && raw !== 2) throw new ModelError(33);
      const value = ['NotApplicable', 'Passed', 'Failed'][raw];
      if (!field.allowed.includes(value)) throw new ModelError(33);
      status = value;
      entries.push([field, value]);
    } else if (field.kind === 'ratio') {
      entries.push([field, raw, true]);
    } else if (field.kind === 'integer') {
      if (!Number.isSafeInteger(raw) || raw < 1) throw new ModelError(33);
      entries.push([field, raw]);
    } else {
      if (!Number.isFinite(raw)) throw new ModelError(33);
      entries.push([field, raw]);
    }
  }
  const result = {};
  for (const [field, value, deferred] of entries) {
    if (deferred) {
      if (Number.isNaN(value)) {
        if (status !== 'NotApplicable') throw new ModelError(33);
        result[field.name] = null;
      } else {
        if (!Number.isFinite(value) || value < 0 || status === 'NotApplicable') throw new ModelError(33);
        result[field.name] = value;
      }
    } else {
      result[field.name] = value;
    }
  }
  return result;
}

function computeResult(e, frame, ptr) {
  return readFrame(e, frame, ptr);
}

export async function createModel(bytes) {
  let e, stage = 'abi';
  try {
    if (new Uint8Array(new Uint16Array([1]).buffer)[0] !== 1) throw new Error('Requires little endian');
    stage = 'compile';
    const module = await WebAssembly.compile(bytes);
    stage = 'imports';
    if (WebAssembly.Module.imports(module).length) throw new Error('Unexpected imports');
    stage = 'abi';
    e = (await WebAssembly.instantiate(module)).exports;
    e.__wasm_call_ctors();
    if (e.bm_abi_version() !== 1 || !(e.memory instanceof WebAssembly.Memory) ||
        ['blood_alloc', 'blood_free', 'bm_run'].some(k => typeof e[k] !== 'function')) {
      throw new Error('Incompatible ABI');
    }
  } catch (cause) {
    throw Object.assign(new ModelError(34, -1, -1, cause), { stage });
  }

  let busy = false;
  let live = 0;
  return Object.freeze({
    get pages() { return e ? e.memory.buffer.byteLength / 65536 : 0; },
    get live() { return live; },
    dispose() {
      if (busy) throw new ModelError(30);
      e = null;
    },
    run(request) {
      if (!e) throw new ModelError(31);
      if (busy || !request) throw new ModelError(30);
      busy = true;
      try {
        let frame;
        try { frame = layout(request); }
        catch (err) { throw err instanceof ModelError ? err : new ModelError(30, -1, -1, err); }
        const bytes = frame.length * 8;
        const ptr = e.blood_alloc(bytes, 16) >>> 0;
        if (!ptr) throw new ModelError(32);
        if (ptr % 8 || ptr + bytes > e.memory.buffer.byteLength) throw new ModelError(35);
        live++;
        try {
          return computeResult(e, frame, ptr);
        } finally {
          e.blood_free(ptr, bytes);
          live--;
        }
      } catch (err) {
        const failure = err instanceof ModelError ? err : new ModelError(33, -1, -1, err);
        if ([32, 33, 35].includes(failure.code)) e = null;
        throw failure;
      } finally {
        busy = false;
      }
    },
  });
}
