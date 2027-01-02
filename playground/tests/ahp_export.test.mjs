import test from 'node:test';
import assert from 'node:assert/strict';
import { layout } from '../../bindings/wasm/adapter.mjs';
import { request } from '../src/model.mjs';
import { csv, tableIds, tsv } from '../src/export.mjs';
import { AHP_REV, CRITIC_REV, generate, MAX_CELLS } from '../src/generate.mjs';

const AHP_FIELDS = [
  'normalized', 'constant', 'ahp_weights', 'lambda_max', 'iterations', 'residual',
  'consistency_index', 'consistency_ratio', 'status', 'weights', 'd_plus', 'd_minus',
  'scores', 'ranks',
];

function makeSnapshot({ rows = ['A', 'B', 'C'], cols = ['Performance', 'Cost'], directions = [0, 1],
  values = [['60', '100'], ['75', '130'], ['90', '140']], judgment, result }) {
  const input = { ...request({ rows, cols, directions, values, weights: cols.map(() => '1') }, 'ahp_topsis'), judgment };
  const ordered = Object.fromEntries(Object.keys(layout(input).fields).map(k => [k, result[k]]));
  return { input, result: ordered, alternatives: rows.slice(), criteria: cols.slice() };
}

function equipSnapshot(ratio) {
  const w0 = ratio / (1 + ratio);
  const w1 = 1 / (1 + ratio);
  const scores = [w1, 0.5, w0];
  const ranks = ratio > 1 ? [3, 2, 1] : [1, 2, 3];
  return makeSnapshot({
    judgment: { size: 2, values: [1, ratio, 1 / ratio, 1] },
    result: {
      normalized: [0, 1, 0.5, 0.25, 1, 0],
      constant: [0, 0],
      ahp_weights: [w0, w1],
      lambda_max: 2,
      iterations: 2,
      residual: 0,
      consistency_index: 0,
      consistency_ratio: null,
      status: 'NotApplicable',
      weights: [w0, w1],
      d_plus: [w0, Math.hypot(w0 * 0.5, w1 * 0.75), w1],
      d_minus: [w1, Math.hypot(w0 * 0.5, w1 * 0.25), w0],
      scores,
      ranks,
    },
  });
}

test('AHP exports expose all seven tables and block Failed diagnostics', () => {
  const s = equipSnapshot(3);
  assert.deepEqual(tableIds(s), ['original', 'judgment', 'normalized', 'weights', 'diagnostics', 'distances', 'ranking']);
  const failed = { ...s, result: { ...s.result, status: 'Failed', consistency_ratio: 5.889423076923077 } };
  assert.deepEqual(tableIds(failed), []);
  for (const id of ['original', 'judgment', 'normalized', 'weights', 'diagnostics', 'distances', 'ranking']) {
    assert.throws(() => csv(failed, id), RangeError, id);
    assert.throws(() => tsv(failed, id), RangeError, id);
  }
});

test('equipment regression: 3 ranks C first and 1/3 ranks A first, both scoring 0.75', () => {
  const s3 = equipSnapshot(3);
  const sThird = equipSnapshot(1 / 3);
  assert.equal(csv(s3, 'judgment'),
    '\uFEFFRowIndex,RowCriterion (row vs column),Performance [Col 1],Cost [Col 2]' +
    `\r\n1,Performance,1,3\r\n2,Cost,${1 / 3},1`);
  assert.equal(csv(sThird, 'judgment'),
    '\uFEFFRowIndex,RowCriterion (row vs column),Performance [Col 1],Cost [Col 2]' +
    `\r\n1,Performance,1,${1 / 3}\r\n2,Cost,3,1`);
  assert.equal(csv(s3, 'weights'),
    '\uFEFFCriterionIndex,Criterion,Direction,Constant,AhpWeight,EffectiveWeight' +
    '\r\n1,Performance,Benefit,0,0.75,0.75\r\n2,Cost,Cost,0,0.25,0.25');
  assert.equal(csv(sThird, 'weights'),
    '\uFEFFCriterionIndex,Criterion,Direction,Constant,AhpWeight,EffectiveWeight' +
    '\r\n1,Performance,Benefit,0,0.25,0.25\r\n2,Cost,Cost,0,0.75,0.75');
  assert.match(csv(s3, 'ranking'), /\r\n1,A,.*,0\.25,3\r\n2,B,.*,0\.5,2\r\n3,C,.*,0\.75,1$/);
  assert.match(csv(sThird, 'ranking'), /\r\n1,A,.*,0\.75,1\r\n2,B,.*,0\.5,2\r\n3,C,.*,0\.25,3$/);
});

test('low-order diagnostics leave CR empty with NotApplicable instead of 0', () => {
  const s2 = equipSnapshot(3);
  assert.equal(csv(s2, 'diagnostics'),
    '\uFEFFCriteriaCount,LambdaMax,Iterations,Residual,ConsistencyIndex,ConsistencyRatio,Status' +
    '\r\n2,2,2,0,0,,NotApplicable');
  assert.equal(tsv(s2, 'diagnostics'),
    'CriteriaCount\tLambdaMax\tIterations\tResidual\tConsistencyIndex\tConsistencyRatio\tStatus' +
    '\n2\t2\t2\t0\t0\t\tNotApplicable');

  const s1 = makeSnapshot({
    cols: ['Only'], directions: [0], values: [['1'], ['2'], ['3']],
    judgment: { size: 1, values: [1] },
    result: {
      normalized: [0, 0.5, 1], constant: [0], ahp_weights: [1], lambda_max: 1, iterations: 1,
      residual: 0, consistency_index: 0, consistency_ratio: null, status: 'NotApplicable',
      weights: [1], d_plus: [1, 0.5, 0], d_minus: [0, 0.5, 1], scores: [0, 0.5, 1], ranks: [3, 2, 1],
    },
  });
  assert.equal(csv(s1, 'diagnostics').split('\r\n')[1], '1,1,1,0,0,,NotApplicable');

  // Corrupted diagnostics are rejected rather than emitting bogus CR values.
  assert.throws(() => csv({ ...s2, result: { ...s2.result, consistency_ratio: 0 } }, 'diagnostics'), RangeError);
  assert.throws(() => csv({ ...s2, result: { ...s2.result, status: 'Passed', consistency_ratio: null } }, 'diagnostics'), RangeError);
  assert.throws(() => csv({ ...s2, result: { ...s2.result, iterations: 0 } }, 'diagnostics'), RangeError);
});

test('AHP weights preserve raw and effective vectors separately with constant mask', () => {
  const s = makeSnapshot({
    cols: ['Flat', 'Varying', 'Cost'], directions: [0, 0, 1],
    values: [['5', '1', '3'], ['5', '2', '1'], ['5', '7', '2']],
    judgment: { size: 3, values: [1, 2, 4, 0.5, 1, 2, 0.25, 0.5, 1] },
    result: {
      normalized: [0, 0, 0, 0, 1 / 6, 1, 0, 1, 0.5],
      constant: [1, 0, 0],
      ahp_weights: [4 / 7, 2 / 7, 1 / 7],
      lambda_max: 3, iterations: 2, residual: 0, consistency_index: 0, consistency_ratio: 0,
      status: 'Passed',
      weights: [0, 2 / 3, 1 / 3],
      d_plus: [0.7, 0.5, 0.2], d_minus: [0.2, 0.5, 0.7], scores: [0.2, 0.5, 0.8], ranks: [3, 2, 1],
    },
  });
  const lines = csv(s, 'weights').split('\r\n');
  assert.equal(lines[1], `1,Flat,Benefit,1,${4 / 7},0`);
  assert.equal(lines[2], `2,Varying,Benefit,0,${2 / 7},${2 / 3}`);
  assert.equal(lines[3], `3,Cost,Cost,0,${1 / 7},${1 / 3}`);
  assert.equal(csv(s, 'diagnostics').split('\r\n')[1], '3,3,2,0,0,0,Passed');
  assert.throws(() => csv({ ...s, result: { ...s.result, constant: [2, 0, 0] } }, 'weights'), RangeError);
  assert.throws(() => csv({ ...s, result: { ...s.result, ahp_weights: undefined } }, 'weights'), RangeError);
});

test('AHP judgment and weight exports protect duplicate names, unicode, quotes, tabs, newlines and formulas', () => {
  const s = equipSnapshot(1 / 3);
  s.criteria = ['=1+1', '指标,"二"\t\n换行'];
  const csvLines = csv(s, 'judgment').split('\r\n');
  assert.equal(csvLines[0], '\uFEFFRowIndex,RowCriterion (row vs column),\'=1+1 [Col 1],"指标,""二""\t\n换行 [Col 2]"');
  assert.equal(csvLines[1], `1,'=1+1,1,${1 / 3}`);
  assert.equal(csvLines[2], '2,"指标,""二""\t\n换行",3,1');

  const tsvLines = tsv(s, 'judgment').split('\n');
  assert.equal(tsvLines.length, 3);
  assert.equal(tsvLines[0], "RowIndex\tRowCriterion (row vs column)\t'=1+1 [Col 1]\t指标,＂二＂  换行 [Col 2]");
  assert.equal(tsvLines[1], `1\t'=1+1\t1\t${1 / 3}`);
  assert.equal(tsvLines[2], '2\t指标,＂二＂  换行\t3\t1');

  s.criteria = ['Same', 'Same'];
  const dup = csv(s, 'judgment').split('\r\n');
  assert.equal(dup[0], '\uFEFFRowIndex,RowCriterion (row vs column),Same [Col 1],Same [Col 2]');
  assert.ok(dup[1].startsWith('1,Same,1,') && dup[2].startsWith('2,Same,3,1'));
  // Snapshot stays untouched after export.
  const before = structuredClone(s);
  csv(s, 'judgment');
  tsv(s, 'weights');
  assert.deepEqual(s, before);
});

test('code generation writes an AHP project pinned to commit f811b64 with all 14 fields', () => {
  const s = equipSnapshot(1 / 3);
  const marker = '"}\n${evil()}\n<script>private</script>';
  const files = generate({ ...s, alternatives: [marker, marker, marker], criteria: [marker, marker],
    version: marker, compiler: marker, abi: marker });
  assert.deepEqual(Object.keys(files).sort(), ['README.md', 'main.blood', 'package.blood']);
  assert.equal(AHP_REV, 'f811b64048c1ef4c9800882c3b00513b4f4d41a2');
  assert.match(files['package.blood'],
    new RegExp(`rev: "${AHP_REV}", path: "packages/mcdm"`));
  assert.doesNotMatch(files['package.blood'], /tag:|branch:/);
  const main = files['main.blood'];
  assert.match(main, /mcdm\.JudgmentMatrix \{/);
  assert.match(main, /mcdm\.ahp_topsis\(matrix, judgment\)\?/);
  assert.match(main, /fails \{ std\.sys\.IoError, mcdm\.MatrixError, mcdm\.AhpError, mcdm\.TopsisError \}/);
  const emitted = [...main.matchAll(/out\.push\("(\w+) /g)].map(m => m[1]);
  assert.deepEqual(emitted.filter((name, i) => name !== emitted[i - 1]), AHP_FIELDS);
  assert.equal(emitted.filter(name => name === 'consistency_ratio').length, 2);
  assert.match(main, /consistency_ratio 1 null/);
  assert.match(main, /"Passed"/);
  assert.match(main, /"Failed"/);
  assert.match(main, /"NotApplicable"/);
  assert.doesNotMatch(main, /evil|private|<script>/);
  assert.match(files['README.md'], /blood pkg lock\nblood check\nblood lint\nblood build\nblood run/);
  assert.match(files['README.md'], new RegExp(AHP_REV));
  assert.match(files['README.md'], /v0\.2\.0 tag does not/);
  // Existing methods stay unchanged.
  assert.equal(CRITIC_REV, 'e66a9698ff6374c413035d805d7ad0b71e698b60');
  const critic = generate({ input: { ...s.input, op: 'critic_topsis' } });
  assert.match(critic['package.blood'], new RegExp(`rev: "${CRITIC_REV}"`));
  for (const op of ['normalize', 'entropy_weights', 'topsis', 'entropy_topsis']) {
    const other = generate({ input: { ...s.input, op, weights: [1, 1] } });
    assert.match(other['package.blood'], /tag: "v0\.2\.0"/);
    assert.doesNotMatch(other['package.blood'], /rev:/);
    assert.doesNotMatch(other['main.blood'], /AhpError|JudgmentMatrix/);
  }
});

test('code generation enforces 1..15 judgment bounds, reciprocity and 1000 decision-cell limit', () => {
  const make = (rows, cols, values) => ({
    input: {
      op: 'ahp_topsis', rows, cols, directions: Array(cols).fill(0),
      values: Array(rows * cols).fill(1),
      judgment: { size: cols, values },
    },
  });
  const consistent = n => Array.from({ length: n * n }, (_, k) => (Math.floor(k / n) + 1) / ((k % n) + 1));
  assert.match(generate(make(2, 1, [1]))['main.blood'], /size: 1/);
  assert.match(generate(make(66, 15, consistent(15)))['main.blood'], /rows: 66, cols: 15/);
  assert.equal(MAX_CELLS, 1000);
  assert.throws(() => generate(make(67, 15, consistent(15))), RangeError);
  assert.throws(() => generate(make(2, 16, consistent(16))), RangeError);
  assert.throws(() => generate({ input: { op: 'ahp_topsis', rows: 2, cols: 2, directions: [0, 1],
    values: [1, 2, 3, 4] } }), RangeError);
  assert.throws(() => generate({ input: { op: 'ahp_topsis', rows: 2, cols: 2, directions: [0, 1],
    values: [1, 2, 3, 4], judgment: { size: 3, values: consistent(3) } } }), RangeError);
  assert.throws(() => generate(make(2, 2, [1, 2, 2, 1])), RangeError);
  assert.throws(() => generate(make(2, 2, [2, 2, 0.5, 1])), RangeError);
  assert.throws(() => generate(make(2, 2, [1, 0, Infinity, 1])), RangeError);
  assert.throws(() => generate(make(2, 2, [1, -1, -1, 1])), RangeError);
});
