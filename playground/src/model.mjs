const decimal = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

export function numeric(text) {
  if (typeof text !== 'string') return null;
  const token = text.trim();
  if (!decimal.test(token)) return null;
  const value = Number(token);
  return Number.isFinite(value) ? value : null;
}

function fail(kind, row = null, col = null) {
  throw Object.assign(new Error(kind), { kind, row, col });
}

function cell(text, row, col) {
  if (typeof text === 'string' && !text.trim()) fail('EMPTY', row, col);
  const value = numeric(text);
  if (value === null) fail('NUMBER', row, col);
  return value;
}

const maxRows = 10000;
const maxCols = 512;
const maxCells = 100000;

function checkSize(rows, cols) {
  if (!Number.isInteger(rows) || rows < 2 || rows > maxRows ||
      !Number.isInteger(cols) || cols < 1 || cols > maxCols || rows * cols > maxCells) fail('SIZE');
}

export function paste(m, r, c, text) {
  if (!Number.isInteger(r) || r < 0 || r >= m.rows.length ||
      !Number.isInteger(c) || c < 0 || c >= m.cols.length ||
      typeof text !== 'string' || text.length > 8 * 1024 * 1024) fail('SIZE');

  // Ignore one spreadsheet terminator, never an empty field or a second blank row.
  const lines = text.replace(/\r?\n$/, '').split(/\r?\n/, maxRows + 1);
  const rows = Math.max(m.rows.length, r + lines.length);
  const width = lines[0].split('\t', maxCols + 1).length;
  const cols = Math.max(m.cols.length, c + width);
  // Validate the full destination before allocating; only edit the private copy.
  const next = resize(m, rows, cols);
  for (const [i, line] of lines.entries()) {
    const fields = line.split('\t', width + 1);
    for (const [j, token] of fields.entries()) {
      if (token.includes('"')) fail('QUOTED', r + i, c + j);
      if (j >= width) fail('SIZE', r + i, c + j);
      cell(token, r + i, c + j);
      next.values[r + i][c + j] = token;
    }
    if (fields.length < width) fail('SIZE', r + i, c + fields.length);
  }
  return next;
}

function extend(items, length, fallback = '') {
  return Array.from({ length }, (_, i) => items[i] ?? fallback);
}

export function resize(m, nRows, nCols) {
  checkSize(nRows, nCols);
  return {
    rows: extend(m.rows, nRows),
    cols: extend(m.cols, nCols),
    directions: extend(m.directions, nCols, 0),
    weights: extend(m.weights, nCols, '1'),
    values: Array.from({ length: nRows }, (_, i) => extend(m.values[i] ?? [], nCols)),
  };
}

export function remove(m, axis, index) {
  if ((axis !== 'rows' && axis !== 'cols') || !Number.isInteger(index) ||
      index < 0 || index >= m[axis].length) fail('SIZE');
  const row = axis === 'rows';
  checkSize(m.rows.length - Number(row), m.cols.length - Number(!row));
  const next = resize(m, m.rows.length, m.cols.length);
  const arrays = row ? [next.rows, next.values] : [next.cols, next.directions, next.weights, ...next.values];
  for (const items of arrays) items.splice(index, 1);
  return next;
}

export function request(m, op) {
  const rows = m.rows.length;
  const cols = m.cols.length;
  checkSize(rows, cols);
  if (m.values.length !== rows || m.directions.length !== cols ||
      (op === 'topsis' && m.weights.length !== cols)) fail('SIZE');
  const values = [];
  for (let r = 0; r < rows; r++) {
    if (m.values[r]?.length !== cols) fail('SIZE', r);
    for (let c = 0; c < cols; c++) values.push(cell(m.values[r][c], r, c));
  }
  const directions = Array.from(m.directions, (direction, c) => {
    if (direction !== 0 && direction !== 1) fail('DIRECTION', null, c);
    return direction;
  });
  const input = { op, rows, cols, values, directions };
  if (op === 'topsis') {
    input.weights = Array.from(m.weights, (text, c) => {
      const weight = numeric(text);
      if (weight === null) fail('WEIGHT', null, c);
      return weight;
    });
  }
  return input;
}

// ── AHP pairwise judgments ────────────────────────────────────────────────
// Comparisons are stored per unordered criterion pair and keyed by stable
// criterion identity, never by display name, so renaming, adding and removing
// criteria keep every comparison that still holds. An entry always means
// "first relative to second"; reading the opposite direction returns the
// unrounded reciprocal, so swapping direction never creates a second entry.
export const AHP_MAX = 15;

const decimalToken = /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/;

// One importance ratio: a positive decimal or a two-term fraction such as 1/3.
// Expressions are never evaluated, and nothing is repaired into 1.
export function parseRatio(text) {
  if (typeof text !== 'string') return { error: 'RATIO' };
  const token = text.trim();
  if (!token) return { error: 'EMPTY' };
  const parts = token.split('/');
  if (parts.length > 2) return { error: 'RATIO' };
  const tokens = parts.map(part => part.trim());
  if (tokens.some(part => !decimalToken.test(part))) return { error: 'RATIO' };
  const numbers = tokens.map(Number);
  if (numbers.some(value => !Number.isFinite(value))) return { error: 'RANGE' };
  if (numbers.length === 2 && numbers[1] === 0) return { error: 'DENOMINATOR' };
  const value = numbers.length === 2 ? numbers[0] / numbers[1] : numbers[0];
  if (!Number.isFinite(value)) return { error: 'RANGE' };
  if (value <= 0) return { error: 'NONPOSITIVE' };
  if (!Number.isFinite(1 / value) || 1 / value <= 0) return { error: 'OVERFLOW' };
  return { value };
}

// Display only: the stored double is never rewritten from this text.
export function prettyRatio(value) {
  if (Number.isInteger(value) && value >= 1 && value <= 99) return String(value);
  const inverse = 1 / value;
  if (Number.isInteger(inverse) && inverse >= 2 && inverse <= 99 &&
      Math.abs(value * inverse - 1) <= 1e-9) return `1/${inverse}`;
  return String(value);
}

export function createJudgments() {
  return new Map();
}

const pairKey = (a, b) => `${a}:${b}`;

export function writePair(store, a, b, entry) {
  store.delete(pairKey(b, a));
  store.set(pairKey(a, b), entry);
  return store;
}

export function readPair(store, a, b) {
  const direct = store.get(pairKey(a, b));
  if (direct) return { value: direct.value, text: direct.text };
  const mirrored = store.get(pairKey(b, a));
  if (!mirrored) return null;
  const value = 1 / mirrored.value;
  return { value, text: prettyRatio(value) };
}

export function clearPair(store, a, b) {
  store.delete(pairKey(a, b));
  store.delete(pairKey(b, a));
  return store;
}

export function pruneJudgments(store, ids) {
  const live = new Set(ids);
  for (const key of [...store.keys()]) {
    const [a, b] = key.split(':').map(Number);
    if (!live.has(a) || !live.has(b)) store.delete(key);
  }
  return store;
}

export function judgmentProgress(store, ids) {
  const size = ids.length;
  const total = size * (size - 1) / 2;
  let filled = 0;
  for (let i = 0; i < size; i++) {
    for (let j = i + 1; j < size; j++) {
      if (readPair(store, ids[i], ids[j])) filled++;
    }
  }
  return { total, filled, complete: filled === total };
}

// Explicit equal-weight fill: only comparisons the user has not answered.
export function fillEqual(store, ids) {
  for (let i = 0; i < ids.length; i++) {
    for (let j = i + 1; j < ids.length; j++) {
      if (!readPair(store, ids[i], ids[j])) writePair(store, ids[i], ids[j], { value: 1, text: '1' });
    }
  }
  return store;
}

// Complete row-major judgment matrix: diagonal 1, upper triangle as entered,
// lower triangle from the unrounded reciprocal. Throws instead of repairing.
export function judgmentMatrix(store, ids) {
  const size = ids.length;
  if (!Number.isInteger(size) || size < 1 || size > AHP_MAX) fail('AHP_SIZE');
  const values = new Array(size * size).fill(1);
  for (let i = 0; i < size; i++) {
    for (let j = i + 1; j < size; j++) {
      const pair = readPair(store, ids[i], ids[j]);
      if (!pair) fail('AHP_INCOMPLETE', i, j);
      values[i * size + j] = pair.value;
      values[j * size + i] = 1 / pair.value;
    }
  }
  return { size, values };
}
