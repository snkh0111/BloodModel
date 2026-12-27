import test from 'node:test';
import assert from 'node:assert/strict';
import { layout } from '../../bindings/wasm/adapter.mjs';
import { request } from '../src/model.mjs';
import { csv, tableIds, tsv } from '../src/export.mjs';

function snapshot(op = 'entropy_topsis') {
  const m = {
    rows: ['甲', '乙', '乙'], cols: ['Output', 'Price'], directions: [0, 1], weights: ['3', '2'],
    values: [['-0', '20'], ['1.2345678901234567', '-1e-25'], ['1.2345678901234567', '-1e-25']],
  };
  const input = request(m, op);
  const data = {
    normalized: [0, 0, 1, 1, 1, 1], entropy: [0.6309297535714574, 0.6309297535714574],
    weights: op === 'topsis' ? [0.6, 0.4] : [0.5, 0.5],
    d_plus: [Math.SQRT1_2, 0, 0], d_minus: [0, Math.SQRT1_2, Math.SQRT1_2],
    scores: [0, 1, 1], ranks: [3, 1, 1],
  };
  const result = Object.fromEntries(Object.keys(layout(input).fields).map(key => [key, data[key]]));
  return { input, result, alternatives: m.rows, criteria: m.cols };
}

test('table availability follows the SDK layout and rejects unsupported IDs', () => {
  const matrices = ['original', 'normalized'];
  const all = [...matrices, 'weights', 'distances', 'ranking'];
  assert.deepEqual(tableIds(snapshot('normalize')), matrices);
  assert.deepEqual(tableIds(snapshot('entropy_weights')), [...matrices, 'weights']);
  assert.deepEqual(tableIds(snapshot('topsis')), all);
  assert.deepEqual(tableIds(snapshot()), all);
  assert.throws(() => csv(snapshot('normalize'), 'ranking'), RangeError);
  assert.throws(() => tsv(snapshot(), 'missing'), RangeError);
});

test('matrix exports preserve input directions, signed zero and round-trip precision', () => {
  const s = snapshot();
  const header = '\uFEFFOriginalRow,Alternative,Output [Benefit],Price [Cost]';
  assert.equal(csv(s, 'original'), header + '\r\n1,甲,-0,20\r\n2,乙,1.2345678901234567,-1e-25\r\n3,乙,1.2345678901234567,-1e-25');
  assert.equal(csv(s, 'normalized'), header + '\r\n1,甲,0,0\r\n2,乙,1,1\r\n3,乙,1,1');
  assert.equal(tsv(s, 'original').split('\n')[2], '2\t乙\t1.2345678901234567\t-1e-25');
});

test('weights distinguish entropy and raw manual weights from effective weights', () => {
  assert.equal(csv(snapshot('entropy_weights'), 'weights'),
    '\uFEFFCriterionIndex,Criterion,Direction,Entropy,EffectiveWeight\r\n1,Output,Benefit,0.6309297535714574,0.5\r\n2,Price,Cost,0.6309297535714574,0.5');
  assert.equal(csv(snapshot('topsis'), 'weights'),
    '\uFEFFCriterionIndex,Criterion,Direction,ManualWeight,EffectiveWeight\r\n1,Output,Benefit,3,0.6\r\n2,Price,Cost,2,0.4');
});

test('ranking retains distances, original order, ties and duplicate labels without mutations', () => {
  const s = snapshot();
  const before = structuredClone(s);
  assert.equal(csv(s, 'ranking'), '\uFEFFOriginalRow,Alternative,DPlus,DMinus,Score,Rank' +
    '\r\n1,甲,0.7071067811865476,0,0,3\r\n2,乙,0,0.7071067811865476,1,1\r\n3,乙,0,0.7071067811865476,1,1');
  assert.equal(tsv(s, 'distances'), 'OriginalRow\tAlternative\tDPlus\tDMinus' +
    '\n1\t甲\t0.7071067811865476\t0\n2\t乙\t0\t0.7071067811865476\n3\t乙\t0\t0.7071067811865476');
  assert.deepEqual(s, before);
});

test('CSV escapes multiline text and quotes; clipboard labels cannot split cells or rows', () => {
  const s = snapshot();
  s.criteria[0] = 'A,"B"';
  s.alternatives[0] = '"数据"\r\n下一行\t值';
  assert.ok(csv(s, 'original').startsWith('\uFEFFOriginalRow,Alternative,"A,""B"" [Benefit]",Price [Cost]\r\n1,"""数据""\r\n下一行\t值",-0,20\r\n'));
  const lines = tsv(s, 'original').split('\n');
  assert.equal(lines.length, 4);
  assert.equal(lines[1], '1\t＂数据＂  下一行 值\t-0\t20');
  assert.ok(lines.every(line => line.split('\t').length === 4 && !/["\r]/.test(line)));
});

test('formula-like text in row labels, column headers and weights is guarded in both formats', () => {
  const s = snapshot();
  for (const name of ['=1+1', '+1+2', '-1+2', '@SUM(1,2)', '  =1', '\t+1', '\r\n-1', '\u0001@x', '\uFEFF\u200B=1', '＝1']) {
    s.alternatives[0] = s.criteria[0] = name;
    for (const id of tableIds(s)) {
      const clipboard = tsv(s, id).split('\n');
      assert.ok(clipboard[1].startsWith("1\t'"));
      assert.match(csv(s, id), /\r\n1,"?'/);
      if (id === 'original' || id === 'normalized') {
        assert.ok(clipboard[0].startsWith("OriginalRow\tAlternative\t'"));
        assert.match(csv(s, id), /^\uFEFFOriginalRow,Alternative,"?'/);
      }
    }
  }
});

test('all 100,000 cells are exported independently of viewport and pagination', () => {
  const rows = 10000, cols = 10;
  const s = {
    input: { rows, cols, values: Array.from({ length: rows * cols }, (_, i) => i), directions: Array(cols).fill(0) },
    result: {}, criteria: Array(cols).fill('C'), alternatives: Array(rows).fill('A'),
  };
  for (const [text, line, separator] of [[csv(s, 'original'), '\r\n', ','], [tsv(s, 'original'), '\n', '\t']]) {
    const lines = text.split(line);
    assert.equal(lines.length, rows + 1);
    assert.ok(lines.every(row => row.split(separator).length === cols + 2));
    assert.equal(lines.at(-1).split(separator).at(-1), '99999');
  }
});
