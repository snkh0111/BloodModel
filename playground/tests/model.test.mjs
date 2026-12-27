import test from 'node:test';
import assert from 'node:assert/strict';
import { numeric, paste, remove, request, resize } from '../src/model.mjs';

function sample() {
  return {
    rows: ['A', 'B', 'C'], cols: ['Speed', 'Cost'],
    directions: [0, 1], weights: ['2', '3'],
    values: [['60', '100'], ['75', '130'], ['90', '140']],
  };
}

function rejects(fn, kind, row = null, col = null) {
  assert.throws(fn, { name: 'Error', kind, row, col });
}

test('finite decimal tokens only; no implicit zero or expression evaluation', () => {
  for (const token of ['-0', '  +1.25 ', '-.5E-3', '1.', '2e+4', '5e-324']) {
    assert.equal(numeric(token), Number(token));
  }
  for (const token of ['', ' ', null, false, 42, '1e', '1e999', 'NaN', '-Infinity', '0x10',
    '0b01', '1,2', '1_000', '.', '+', '=2', '1+2', '1 2', '2px']) assert.equal(numeric(token), null);
});

test('resize preserves the intersection, creates independent blank cells and defaults', () => {
  const m = sample();
  const next = resize(m, 5, 3);
  assert.deepEqual(next, {
    rows: ['A', 'B', 'C', '', ''], cols: ['Speed', 'Cost', ''],
    directions: [0, 1, 0], weights: ['2', '3', '1'],
    values: [['60', '100', ''], ['75', '130', ''], ['90', '140', ''], ['', '', ''], ['', '', '']],
  });
  next.values[3][0] = '4';
  assert.equal(next.values[4][0], '');
  assert.deepEqual(resize(next, 3, 2), m);
  assert.deepEqual(m, sample());
});

test('SDK row, column and product bounds apply simultaneously', () => {
  const m = sample();
  for (const [r, c] of [[1, 2], [2, 0], [10001, 1], [2, 513], [196, 512], [2.5, 1], [3, NaN]]) {
    rejects(() => resize(m, r, c), 'SIZE');
  }
  assert.equal(resize(m, 10000, 10).values[9999].length, 10);
  assert.equal(resize(m, 2, 512).cols.length, 512);
});

test('removal aligns names, data, directions and weights without mutating inputs', () => {
  const m = sample();
  const next = remove(remove(m, 'rows', 1), 'cols', 0);
  assert.deepEqual(next, {
    rows: ['A', 'C'], cols: ['Cost'], directions: [1], weights: ['3'], values: [['100'], ['140']],
  });
  for (const axis of ['rows', 'cols', 'values']) rejects(() => remove(next, axis, 0), 'SIZE');
  for (const index of [-1, 2, 0.5]) rejects(() => remove(m, 'cols', index), 'SIZE');
  assert.deepEqual(m, sample());
});

test('TSV overlays a rectangle and grows only at the right and bottom edges', () => {
  for (const newline of ['\n', '\r\n']) {
    const m = sample();
    const text = [' 01\t-.5', '+3E2\t4.', ''].join(newline);
    const next = paste(m, 2, 1, text);
    const expected = resize(m, 4, 3);
    expected.values[2] = ['90', ' 01', '-.5'];
    expected.values[3] = ['', '+3E2', '4.'];
    assert.deepEqual(next, expected);
    const updated = paste(next, 0, 0, '9');
    expected.values[0][0] = '9';
    assert.deepEqual(updated, expected);
    assert.equal(next.values[0][0], '60');
    assert.deepEqual(m, sample());
  }
});

test('paste failures report destination coordinates and discard all changes', () => {
  const m = sample();
  for (const [text, kind, row, col] of [
    ['', 'EMPTY', 2, 1], [' \t2', 'EMPTY', 2, 1], ['1\t', 'EMPTY', 2, 2],
    ['1\n\n', 'EMPTY', 3, 1], ['1\t2\n3', 'SIZE', 3, 2], ['1\n2\t3', 'SIZE', 3, 2],
    ['1\t2\n3\t"4"', 'QUOTED', 3, 2], ['1\t"2\n3"', 'QUOTED', 2, 2],
    ...['=1+1', '1e309', 'NaN', 'Infinity', '3,14', '0xf'].map(x => [`1\n${x}`, 'NUMBER', 3, 1]),
  ]) {
    rejects(() => paste(m, 2, 1, text), kind, row, col);
    assert.deepEqual(m, sample());
  }
});

test('paste rejects invalid anchors, excessive text and oversized destinations', () => {
  const m = sample();
  for (const [r, c] of [[3, 0], [0, 2], [-1, 0], [0, 0.5]]) rejects(() => paste(m, r, c, '1'), 'SIZE');
  for (const text of ['1'.repeat(8 * 1024 * 1024 + 1), '1\n'.repeat(10000), '1\t'.repeat(511) + '1']) {
    rejects(() => paste(m, 1, 1, text), 'SIZE');
  }
  const full = resize(m, 10000, 10);
  rejects(() => paste(full, 0, 9, '1\t2'), 'SIZE');
  assert.equal(full.values[0][9], '');
});

test('SDK requests contain independent row-major numbers without names or inactive weights', () => {
  const m = sample();
  m.weights = ['', 'bad'];
  for (const op of ['normalize', 'entropy_weights', 'entropy_topsis']) {
    const input = request(m, op);
    assert.deepEqual(input, { op, rows: 3, cols: 2, values: [60, 100, 75, 130, 90, 140], directions: [0, 1] });
    input.directions[0] = 1;
    assert.equal(m.directions[0], 0);
  }
  for (const weights of [['-1', '2'], ['0', '0'], ['1e-2', '+.3']]) {
    m.weights = weights;
    assert.deepEqual(request(m, 'topsis').weights, weights.map(Number));
  }
});

test('request validates shape, cells, directions and active weight syntax', () => {
  const m = sample();
  const run = () => request(m, 'topsis');
  for (const text of ['', 'NaN', '1e309']) {
    m.weights[1] = text;
    rejects(run, 'WEIGHT', null, 1);
  }
  m.weights[1] = '1';
  for (const direction of ['0', 2, -1, NaN]) {
    m.directions[0] = direction;
    rejects(run, 'DIRECTION', null, 0);
  }
  m.directions[0] = 0;
  m.values[2][1] = ' ';
  rejects(run, 'EMPTY', 2, 1);
  m.values[2][1] = 'Infinity';
  rejects(run, 'NUMBER', 2, 1);
  m.values[2].pop();
  rejects(run, 'SIZE', 2);
});
