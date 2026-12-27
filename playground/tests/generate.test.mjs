import assert from 'node:assert/strict';
import test from 'node:test';
import { generate, MAX_CELLS } from '../src/generate.mjs';

const sample = {
  op: 'entropy_topsis', rows: 3, cols: 2,
  values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
};
const project = overrides => generate({ input: { ...sample, ...overrides } });
const source = overrides => project(overrides)['main.blood'];

test('fixed standalone package and commands; no snapshot text or result injection', () => {
  const marker = '"}\n${untrusted()}\n```\n<script>私有数据</script>';
  const files = generate({ input: sample, result: { scores: [0.123456789] }, alternatives: [marker],
    criteria: [marker], version: marker, compiler: marker, abi: marker });
  assert.deepEqual(files, project());
  assert.deepEqual(Object.keys(files).sort(), ['README.md', 'main.blood', 'package.blood']);
  assert.match(files['package.blood'], /source: \.Git \{ url: "https:\/\/github\.com\/snkh0111\/BloodModel\.git", tag: "v0\.2\.0", path: "packages\/mcdm" \}/);
  assert.match(files['README.md'], /blood pkg lock\nblood check\nblood lint\nblood build\nblood run/);
  assert.match(files['main.blood'], /directions: \[\.Benefit, \.Cost\]/);
  assert.match(files['main.blood'], /60\.0, 100\.0,\s+75\.0, 130\.0,\s+90\.0, 140\.0/);
});

const ranked = ['weights', 'd_plus', 'd_minus', 'scores', 'ranks'];
for (const [op, calls, fields] of [
  ['normalize', ['normalize'], []],
  ['entropy_weights', ['normalize', 'entropy_weights'], ['entropy', 'weights']],
  ['topsis', ['normalize', 'topsis'], ranked],
  ['entropy_topsis', ['entropy_topsis'], ['entropy', ...ranked]],
]) {
  test(`${op}: public API and exact output fields`, () => {
    const code = source({ op, weights: [3, 2] });
    assert.deepEqual([...code.matchAll(/mcdm\.(\w+)\(/g)].map(m => m[1]), calls);
    assert.deepEqual([...code.matchAll(/out\.push\("(\w+) /g)].map(m => m[1]), ['normalized', ...fields]);
    assert.match(code, /std\.f64\.to_bits\(value\)/);
    if (op === 'topsis') assert.match(code, /topsis\(normalized, \[3\.0, 2\.0\]\)/);
  });
}

test('finite binary64 literals round-trip, including both zeros and exponents', () => {
  const values = [-0, 0, -21, 1e20, 1e21, 1e-7, Number.MIN_VALUE, Number.MAX_VALUE,
    -Number.MAX_VALUE, 1 + Number.EPSILON, Number.MIN_SAFE_INTEGER, 0.12345678901234568];
  const code = source({ rows: values.length / 2, values });
  const literals = code.match(/values: \[([^\]]+)\]/)[1].trim().split(/,\s*/);
  assert.ok(literals.every(s => /[.e]/.test(s)));
  assert.deepEqual(literals.map(Number), values);
});

test('inclusive size limit; rejects invalid dimensions, values, directions, weights and operations', () => {
  assert.equal(MAX_CELLS, 1000);
  assert.match(source({ rows: 500, values: Array(MAX_CELLS).fill(1) }), /rows: 500/);
  assert.throws(() => source({ rows: 1001, cols: 1, values: Array(1001).fill(1), directions: [0] }), RangeError);
  for (const invalid of [{ rows: 1 }, { cols: 0 }, { rows: 3.5 }, { cols: '2' }, { op: 'normalize\n' },
    { directions: [0, 2] }, { directions: [0] }, { values: [] }, { values: Array(6) },
    ...[Infinity, -Infinity, NaN, '1.0]'].map(x => ({ values: Array(6).fill(x) })),
    ...[[1], [0, 0], [1, -1], [NaN, 1], [1, '2']].map(weights => ({ op: 'topsis', weights }))]) {
    assert.throws(() => source(invalid));
  }
});
