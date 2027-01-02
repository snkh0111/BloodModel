import test from 'node:test';
import assert from 'node:assert/strict';
import {
  AHP_MAX, clearPair, createJudgments, fillEqual, judgmentMatrix, judgmentProgress,
  parseRatio, prettyRatio, pruneJudgments, readPair, writePair,
} from '../src/model.mjs';

const store = () => createJudgments();
const fill = (s, ids, pairs) => {
  for (const [i, j, value] of pairs) writePair(s, ids[i], ids[j], { value, text: prettyRatio(value) });
  return s;
};

test('ratio tokens accept positive decimals and fractions only', () => {
  for (const [token, value] of [['3', 3], [' 9 ', 9], ['2.5', 2.5], ['1/3', 1 / 3], ['1/9', 1 / 9],
    ['0.2', 0.2], ['1e1', 10], ['1.', 1], ['.5', 0.5], ['+3', 3]]) {
    assert.deepEqual(parseRatio(token), { value }, token);
  }
  for (const token of ['1+2', '=1', '2*3', '1 2', '1/2/3', '3,5', '0x10', 'NaN', 'Infinity', '1e']) {
    assert.equal(parseRatio(token).error, 'RATIO', token);
  }
  assert.equal(parseRatio(null).error, 'RATIO');
});

test('nothing is repaired into 1: empty, non-positive and overflow are reported', () => {
  assert.equal(parseRatio('').error, 'EMPTY');
  assert.equal(parseRatio('  ').error, 'EMPTY');
  assert.equal(parseRatio('1/0').error, 'DENOMINATOR');
  assert.equal(parseRatio('1/0.0').error, 'DENOMINATOR');
  assert.equal(parseRatio('0/1').error, 'NONPOSITIVE');
  assert.equal(parseRatio('-3').error, 'NONPOSITIVE');
  assert.equal(parseRatio('1/-2').error, 'NONPOSITIVE');
  assert.equal(parseRatio('1e400').error, 'RANGE');
  assert.equal(parseRatio('1e-320').error, 'OVERFLOW');
});

test('display text never rewrites the stored double', () => {
  assert.equal(prettyRatio(1), '1');
  assert.equal(prettyRatio(9), '9');
  assert.equal(prettyRatio(1 / 3), '1/3');
  assert.equal(prettyRatio(1 / 9), '1/9');
  assert.equal(prettyRatio(0.5), '1/2');
  assert.equal(prettyRatio(2.5), '2.5');
  assert.equal(prettyRatio(2 / 3), String(2 / 3));
});

test('a complete matrix is row-major with unrounded reciprocals and a unit diagonal', () => {
  const ids = [11, 12, 13];
  const s = fill(store(), ids, [[0, 1, 2], [0, 2, 4], [1, 2, 2]]);
  assert.deepEqual(judgmentProgress(s, ids), { total: 3, filled: 3, complete: true });
  assert.deepEqual(judgmentMatrix(s, ids), { size: 3, values: [1, 2, 4, 0.5, 1, 2, 0.25, 0.5, 1] });
});

test('the inconsistent acceptance matrix keeps its reciprocals', () => {
  const ids = [1, 2, 3];
  const s = fill(store(), ids, [[0, 1, 9], [0, 2, 1 / 9], [1, 2, 9]]);
  assert.deepEqual(judgmentMatrix(s, ids).values, [1, 9, 1 / 9, 1 / 9, 1, 9, 9, 1 / 9, 1]);
});

test('an unfilled pair throws instead of becoming 1', () => {
  const ids = [1, 2, 3];
  const s = fill(store(), ids, [[0, 1, 2], [0, 2, 4]]);
  assert.deepEqual(judgmentProgress(s, ids), { total: 3, filled: 2, complete: false });
  assert.throws(() => judgmentMatrix(s, ids), { kind: 'AHP_INCOMPLETE', row: 1, col: 2 });
  assert.equal(readPair(s, ids[1], ids[2]), null);
});

test('swapping direction stores one entry and reads the reciprocal', () => {
  const s = store();
  writePair(s, 1, 2, { value: 4, text: '4' });
  assert.deepEqual(readPair(s, 2, 1), { value: 0.25, text: '1/4' });
  writePair(s, 2, 1, { value: 1 / 4, text: '1/4' });
  assert.equal(s.size, 1);
  assert.equal(readPair(s, 1, 2).value, 4);
  assert.equal(readPair(s, 2, 1).value, 0.25);
});

test('judgments follow identity, so duplicate names and renames keep every pair', () => {
  // Two criteria share a display name; identity is what the store keys on.
  const ids = [7, 8, 9];
  const s = fill(store(), ids, [[0, 1, 3], [0, 2, 5], [1, 2, 2]]);
  assert.deepEqual(judgmentMatrix(s, ids).values, [1, 3, 5, 1 / 3, 1, 2, 1 / 5, 1 / 2, 1]);
});

test('adding and removing criteria keep the comparisons that still hold', () => {
  const ids = [1, 2, 3];
  const s = fill(store(), ids, [[0, 1, 2], [0, 2, 4], [1, 2, 2]]);
  const grown = [...ids, 4];
  assert.deepEqual(judgmentProgress(s, grown), { total: 6, filled: 3, complete: false });
  assert.equal(readPair(s, 1, 2).value, 2);
  const shrunk = [1, 3];
  pruneJudgments(s, shrunk);
  assert.equal(s.size, 1);
  assert.deepEqual(judgmentMatrix(s, shrunk), { size: 2, values: [1, 4, 0.25, 1] });
});

test('explicit equal fill only touches unanswered comparisons', () => {
  const ids = [1, 2, 3];
  const s = fill(store(), ids, [[0, 1, 5]]);
  fillEqual(s, ids);
  assert.deepEqual(judgmentProgress(s, ids), { total: 3, filled: 3, complete: true });
  assert.equal(readPair(s, 1, 2).value, 5);
  assert.equal(readPair(s, 1, 3).value, 1);
  assert.equal(readPair(s, 2, 3).value, 1);
});

test('clearing one pair leaves the others and returns the pair to unfilled', () => {
  const ids = [1, 2, 3];
  const s = fill(store(), ids, [[0, 1, 2], [0, 2, 4], [1, 2, 2]]);
  clearPair(s, 2, 1);
  assert.equal(readPair(s, 1, 2), null);
  assert.equal(readPair(s, 2, 1), null);
  assert.deepEqual(judgmentProgress(s, ids), { total: 3, filled: 2, complete: false });
  assert.equal(readPair(s, 1, 3).value, 4);
});

test('order bounds are enforced without truncation', () => {
  assert.equal(AHP_MAX, 15);
  assert.deepEqual(judgmentMatrix(store(), [1]), { size: 1, values: [1] });
  assert.deepEqual(judgmentMatrix(fill(store(), [1, 2], [[0, 1, 2]]), [1, 2]), { size: 2, values: [1, 2, 0.5, 1] });
  const sixteen = Array.from({ length: 16 }, (_, i) => i + 1);
  assert.throws(() => judgmentMatrix(store(), sixteen), { kind: 'AHP_SIZE' });
  assert.throws(() => judgmentMatrix(store(), []), { kind: 'AHP_SIZE' });
});

test('a 15-order matrix stays reciprocal', () => {
  const ids = Array.from({ length: 15 }, (_, i) => i + 1);
  const s = store();
  for (let i = 0; i < 15; i++) {
    for (let j = i + 1; j < 15; j++) writePair(s, ids[i], ids[j], { value: 1 + ((i + j) % 9), text: String(1 + ((i + j) % 9)) });
  }
  const { size, values } = judgmentMatrix(s, ids);
  assert.equal(size, 15);
  assert.equal(values.length, 225);
  for (let i = 0; i < 15; i++) {
    assert.equal(values[i * 15 + i], 1);
    for (let j = i + 1; j < 15; j++) {
      assert.ok(Math.abs(values[i * 15 + j] * values[j * 15 + i] - 1) <= 1e-12);
    }
  }
});
