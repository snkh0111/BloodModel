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
