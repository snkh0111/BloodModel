import test from 'node:test';
import assert from 'node:assert/strict';
import { project, nearest } from '../src/charts.mjs';

test('axis bounds and row indices are independent of rank', () => {
  const { points } = project({ d_plus: [.4, 0, .2], d_minus: [0, .8, .2] }, 478, 266);
  assert.deepEqual(points.map(pair => pair.map(Math.round)), [[424, 224], [54, 39], [239, 178]]);
  assert.deepEqual(nearest(points, 239, 178), [2]);
  assert.deepEqual(nearest(points, 0, 0), []);
});

test('zero axis and coincident points preserve all options, without jitter', () => {
  const { points } = project({ d_plus: [0, 0, 0], d_minus: [.7, .7, .7] }, 320, 200);
  assert.deepEqual(nearest(points, 54, 34), [0, 1, 2]);
  const flat = project({ d_plus: [0, 1e-300], d_minus: [0, 0] }, 320, 200);
  assert.deepEqual(flat.points, [[54, 158], [54 + 242 / 1.08, 158]]);
});
