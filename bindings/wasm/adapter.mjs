const operations = [
  'normalize', 'entropy_weights', 'topsis', 'entropy_topsis',
  'topsis_normalized', 'entropy_weights_normalized', 'critic_topsis',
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

export function layout({ op, rows, cols, values, directions, weights = [] }) {
  const id = operations.indexOf(op) + 1;
  if (!id) throw new ModelError(20);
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
  const fields = {};
  if (id <= 4) fields.normalized = n;
  if (id === 7) {
    fields.normalized = n;
    fields.constant = cols;
    fields.sigma = cols;
    fields.conflict = cols;
    fields.information = cols;
    fields.critic_weights = cols;
    fields.weights = cols;
    fields.d_plus = rows;
    fields.d_minus = rows;
    fields.scores = rows;
    fields.ranks = rows;
  }
  if ([2, 4, 6].includes(id)) fields.entropy = cols;
  if (id !== 1 && id !== 7) fields.weights = cols;
  if ([3, 4, 5, 7].includes(id)) {
    for (const key of ['d_plus', 'd_minus', 'scores', 'ranks']) fields[key] = rows;
  }
  const start = inputs.reduce((k, a) => k + a.length, 2);
  const length = Object.values(fields).reduce((a, b) => a + b, start);
  return { op, id, rows, cols, inputs, fields, start, length };
}

function compute(e, { id, rows, cols, inputs, fields, start, length }, ptr) {
  const input = new Float64Array(e.memory.buffer, ptr, length);
  input.fill(NaN);
  let offset = 2;
  for (const a of inputs) {
    input.set(a, offset);
    offset += a.length;
  }
  const code = e.bm_run(id, rows, cols, ptr, length);
  // Internal Vec allocations may have detached the input view.
  const output = new Float64Array(e.memory.buffer, ptr, length);
  if (code) throw new ModelError(code, output[0], output[1]);
  const result = {};
  offset = start;
  for (const [key, count] of Object.entries(fields)) {
    const a = Array.from(output.subarray(offset, offset + count));
    if (!a.every(Number.isFinite) ||
        (key === 'constant' && !a.every(x => x === 0 || x === 1)) ||
        (key === 'ranks' && !a.every(x => Number.isInteger(x) && x >= 1 && x <= rows))) {
      throw new ModelError(33);
    }
    result[key] = a;
    offset += count;
  }
  return result;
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
          return compute(e, frame, ptr);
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
