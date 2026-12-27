import test from 'node:test';
import assert from 'node:assert/strict';
import { parseImport } from '../src/import.mjs';
import { request } from '../src/model.mjs';

const both = { headers: true, names: true };

test('whole table preserves TSV labels and tokens but resets directions and manual weights', () => {
  const model = parseImport('\t性能\t成本\r\n甲\t+1.25\t-.5e-2\r\n乙\t0\t2E+3\r\n', both);
  assert.deepEqual(model, {
    rows: ['甲', '乙'], cols: ['性能', '成本'], values: [['+1.25', '-.5e-2'], ['0', '2E+3']],
    directions: [0, 0], weights: ['1', '1'],
  });
  assert.deepEqual(request(model, 'topsis').values, [1.25, -0.005, 0, 2000]);
});

test('labels are opt-in, independent and treated as inert text', () => {
  const plain = parseImport('1\n2\n');
  assert.deepEqual(plain.rows, ['', '']);
  assert.deepEqual(plain.cols, ['']);
  const headers = parseImport('<script>0</script>\n1\n2', { headers: true });
  assert.deepEqual(headers.cols, ['<script>0</script>']);
  const names = parseImport('=1+1\t1\n甲\t2', { names: true });
  assert.deepEqual(names.rows, ['=1+1', '甲']);
  assert.deepEqual(names.values, plain.values);
  assert.deepEqual(headers.values, plain.values);
});

test('bad cells report original coordinates, even after a header and name column', () => {
  for (const token of ['=1+1', 'NaN', 'Infinity', '1e309', '1,5', '0x10', '<b>1</b>', 'alert(1)', '', ' ', '"1"']) {
    const kind = !token.trim() ? 'EMPTY' : token.includes('"') ? 'QUOTED' : 'NUMBER';
    assert.throws(() => parseImport('ID\tX\tY\nA\t1\t2\nB\t3\t' + token, both), { kind, row: 2, col: 2 });
  }
});

test('never drops ragged rows, blank lines, or excess separators', () => {
  for (const text of ['', '1', '1\t2\n3', '1\n2\t3', '\t'.repeat(10000) + '\n2', '\n'.repeat(20000)]) {
    assert.throws(() => parseImport(text), { kind: 'SIZE' });
  }
  assert.throws(() => parseImport('1\n2\n\n'), { kind: 'EMPTY', row: 2, col: 0 });
  assert.throws(() => parseImport('A\nB\nC', { names: true }), { kind: 'SIZE' });
  assert.throws(() => parseImport('X\n1', { headers: true }), { kind: 'SIZE' });
});

test('size limits apply to the data rectangle, not label cells; reject oversized text', () => {
  const table = (rows, cols) => 'ID' + '\tX'.repeat(cols) + '\n' + ('A' + '\t1'.repeat(cols) + '\n').repeat(rows);
  assert.equal(parseImport(table(10000, 10), both).rows.length, 10000);
  assert.equal(parseImport(table(2, 512), both).cols.length, 512);
  for (const [rows, cols] of [[10001, 1], [2, 513], [10000, 11]]) {
    assert.throws(() => parseImport(table(rows, cols), both), { kind: 'SIZE' });
  }
  assert.throws(() => parseImport('1\n2' + ' '.repeat(8 * 1024 * 1024)), { kind: 'SIZE' });
});
