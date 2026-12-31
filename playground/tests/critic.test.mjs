import test from 'node:test';
import assert from 'node:assert/strict';
import { layout } from '../../bindings/wasm/adapter.mjs';
import { request } from '../src/model.mjs';
import { csv, tableIds, tsv } from '../src/export.mjs';
import { generate } from '../src/generate.mjs';
import { renderAnalysis } from '../src/analysis.mjs';

// Expected Worker output for the 3x2 equipment matrix with directions [0, 1].
const m = {
  rows: ['A', 'B', 'C'], cols: ['Performance', 'Cost'], directions: [0, 1], weights: ['3', '2'],
  values: [['60', '100'], ['75', '130'], ['90', '140']],
};
const CRITIC = {
  normalized: [0, 1, 0.5, 0.25, 1, 0],
  constant: [0, 0],
  sigma: [0.4082482904638631, 0.42491829279939874],
  conflict: [1.9607689228305225, 1.9607689228305225],
  information: [0.8004805607402311, 0.8331665832632617],
  critic_weights: [0.48999599679679645, 0.5100040032032036],
  weights: [0.4899959967967964, 0.5100040032032036],
  d_plus: [0.4899959967967964, 0.45423844626591664, 0.5100040032032036],
  d_minus: [0.5100040032032036, 0.27618929093002026, 0.4899959967967964],
  scores: [0.5100040032032036, 0.37811993831216273, 0.4899959967967964],
  ranks: [1, 3, 2],
};

function snapshot(op = 'critic_topsis') {
  const input = request(m, op);
  const result = Object.fromEntries(Object.keys(layout(input).fields).map(key => [key, CRITIC[key]]));
  return { input, result, alternatives: m.rows.slice(), criteria: m.cols.slice() };
}

test('CRITIC requests never carry manual weights, even when the editor holds them', () => {
  assert.deepEqual(request(m, 'critic_topsis'), {
    op: 'critic_topsis', rows: 3, cols: 2, values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
  });
  assert.deepEqual(request(m, 'topsis').weights, [3, 2]);
});

test('CRITIC exports its complete weight table in original criterion order', () => {
  const s = snapshot();
  assert.deepEqual(tableIds(s), ['original', 'normalized', 'weights', 'distances', 'ranking']);
  assert.equal(csv(s, 'weights'),
    '\uFEFFCriterionIndex,Criterion,Direction,Constant,Sigma,Conflict,Information,CriticWeight,EffectiveWeight' +
    '\r\n1,Performance,Benefit,0,0.4082482904638631,1.9607689228305225,0.8004805607402311,0.48999599679679645,0.4899959967967964' +
    '\r\n2,Cost,Cost,0,0.42491829279939874,1.9607689228305225,0.8331665832632617,0.5100040032032036,0.5100040032032036');
  assert.match(csv(s, 'ranking'), /OriginalRow,Alternative,DPlus,DMinus,Score,Rank/);
  // Every other operation keeps its complete table set and headers.
  assert.deepEqual(tableIds(snapshot('entropy_topsis')),
    ['original', 'normalized', 'weights', 'distances', 'ranking']);
  assert.match(csv(snapshot('entropy_topsis'), 'weights'), /^\uFEFFCriterionIndex,Criterion,Direction,(Entropy,)?EffectiveWeight/);
  assert.match(csv(snapshot('topsis'), 'weights'), /^\uFEFFCriterionIndex,Criterion,Direction,ManualWeight,EffectiveWeight/);
});

test('CRITIC weight table copies returned vectors verbatim, including constant masks and both weight vectors', () => {
  const input = {
    op: 'critic_topsis', rows: 3, cols: 3,
    values: [5, 1, 3, 5, 2, 1, 5, 7, 2], directions: [0, 0, 1],
  };
  // Deliberately distinct values per field so a JS recomputation would show up.
  const result = {
    normalized: Array(9).fill(0.5), constant: [1, 0, 0],
    sigma: [0, 0.43744488188954517, 0.4082482904638631],
    conflict: [0, 0.8444572457904361, 0.8444572457904361],
    information: [0, 0.36940350014556794, 0.3447482269637678],
    critic_weights: [0, 0.5172619292552838, 0.4827380707447162],
    weights: [0, 0.517261929255284, 0.48273807074471625],
    d_plus: [0, 0, 0], d_minus: [0, 0, 0], scores: [0.5, 0.25, 0.75], ranks: [2, 3, 1],
  };
  const s = { input, result, alternatives: ['A', 'B', 'C'], criteria: ['Flat', 'Varying', 'Cost'] };
  const lines = tsv(s, 'weights').split('\n');
  assert.equal(lines[0], 'CriterionIndex\tCriterion\tDirection\tConstant\tSigma\tConflict\tInformation\tCriticWeight\tEffectiveWeight');
  assert.equal(lines[1], '1\tFlat\tBenefit\t1\t0\t0\t0\t0\t0');
  assert.equal(lines[2], '2\tVarying\tBenefit\t0\t0.43744488188954517\t0.8444572457904361\t0.36940350014556794\t0.5172619292552838\t0.517261929255284');
  assert.equal(lines[3], '3\tCost\tCost\t0\t0.4082482904638631\t0.8444572457904361\t0.3447482269637678\t0.4827380707447162\t0.48273807074471625');
  // An incomplete CRITIC result is rejected instead of exporting an empty column.
  for (const key of ['constant', 'sigma', 'conflict', 'information', 'critic_weights', 'weights']) {
    const broken = { ...s, result: { ...result, [key]: undefined } };
    assert.throws(() => csv(broken, 'weights'), RangeError, key);
    assert.throws(() => tsv(broken, 'weights'), RangeError, key);
  }
});

test('CRITIC names keep CSV quoting, TSV flattening and formula guards', () => {
  const s = snapshot();
  s.criteria[0] = '=1+1';
  s.criteria[1] = '价格,"元"\t\n下一行';
  const csvText = csv(s, 'weights');
  const rows = csvText.split('\r\n');
  assert.equal(rows[0], '\uFEFFCriterionIndex,Criterion,Direction,Constant,Sigma,Conflict,Information,CriticWeight,EffectiveWeight');
  assert.ok(rows[1].startsWith("1,'=1+1,Benefit,0,"), rows[1]);
  assert.ok(rows[2].startsWith('2,"价格,""元""\t\n下一行",Cost,0,'), rows[2].slice(0, 60));
  const tsvLines = tsv(s, 'weights').split('\n');
  assert.equal(tsvLines.length, 3);
  assert.equal(tsvLines[1].split('\t')[1], "'=1+1");
  assert.equal(tsvLines[2].split('\t')[1], '价格,＂元＂  下一行');
  assert.ok(tsvLines.every(line => line.split('\t').length === 9 && !/["\r]/.test(line)));
  // Duplicate names keep every row and their original one-based indices.
  s.criteria = ['Same', 'Same'];
  const dup = csv(s, 'weights').split('\r\n');
  assert.ok(dup[1].startsWith('1,Same,Benefit,0,') && dup[2].startsWith('2,Same,Cost,0,'));
});

test('code generation writes a CRITIC project pinned to the published commit', () => {
  const files = generate({ input: request(m, 'critic_topsis') });
  assert.deepEqual(Object.keys(files).sort(), ['README.md', 'main.blood', 'package.blood']);
  assert.match(files['package.blood'],
    /source: \.Git \{ url: "https:\/\/github\.com\/snkh0111\/BloodModel\.git", rev: "e66a9698ff6374c413035d805d7ad0b71e698b60", path: "packages\/mcdm" \}/);
  assert.doesNotMatch(files['package.blood'], /tag:|branch:/);
  const main = files['main.blood'];
  assert.match(main, /mcdm\.critic_topsis\(matrix\)\?/);
  assert.match(main, /fails \{ std\.sys\.IoError, mcdm\.MatrixError, mcdm\.CriticError, mcdm\.TopsisError \}/);
  assert.deepEqual([...main.matchAll(/out\.push\("(\w+) /g)].map(x => x[1]),
    ['normalized', 'constant', 'sigma', 'conflict', 'information', 'critic_weights', 'weights',
      'd_plus', 'd_minus', 'scores', 'ranks']);
  assert.match(main, /result\.normalized\.constant/);
  assert.match(main, /result\.critic\.weights/);
  assert.match(main, /result\.evaluation\.weights/);
  assert.doesNotMatch(main, /entropy/);
  assert.match(files['README.md'], /blood pkg lock\nblood check\nblood lint\nblood build\nblood run/);
  assert.match(files['README.md'], /rev/);
  assert.match(files['README.md'], /v0\.2\.0 tag does not/);
  // Other methods keep the v0.2.0 tag and never mention the CRITIC commit.
  for (const op of ['normalize', 'entropy_weights', 'topsis', 'entropy_topsis']) {
    const other = generate({ input: { ...request(m, op), weights: [3, 2] } });
    assert.match(other['package.blood'], /tag: "v0\.2\.0"/);
    assert.doesNotMatch(other['package.blood'], /rev:/);
    assert.doesNotMatch(other['main.blood'], /CriticError/);
  }
  assert.throws(() => generate({ input: { ...request(m, 'critic_topsis'), rows: 501, cols: 2,
    values: Array(1002).fill(1), directions: [0, 1] } }), RangeError);
});

// Minimal DOM surface used by the renderer; browser tests cover real layout.
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this[name] = value; }
  get textContent() { return this.children.map(child => child.textContent ?? child).join(''); }
  find(tag) { return [this, ...this.children.flatMap(child => child instanceof Element ? child.find() : [])].filter(node => !tag || node.tag === tag); }
}

test('CRITIC exposes its own step and never reuses entropy wording', t => {
  const steps = new Element('div'), interpretation = new Element('div');
  const original = globalThis.document;
  t.after(() => { globalThis.document = original; });
  globalThis.document = {
    getElementById: id => ({ steps, interpretation })[id],
    createElement: tag => new Element(tag),
    createElementNS: (ns, tag) => {
      assert.equal(ns, 'http://www.w3.org/1998/Math/MathML');
      return new Element(tag);
    },
  };
  const result = Object.fromEntries(Object.keys(layout(request(m, 'critic_topsis')).fields).map(key => [key, CRITIC[key]]));
  renderAnalysis({ m, result, op: 'critic_topsis', row: 0, col: 0, rowName: i => m.rows[i],
    colName: j => m.cols[j], zh: false, full: false });
  const buttons = steps.find('button');
  assert.deepEqual(buttons.map(b => b.dataset.step), ['standardization', 'critic', 'topsis', 'ranking']);
  buttons.find(b => b.dataset.step === 'critic').onclick();
  assert.match(steps.textContent, /contrast σ/);
  assert.match(steps.textContent, /0\.408248.*1\.960769.*0\.800481/);
  assert.match(steps.textContent, /CRITIC weight ≈ 0\.489996 · Effective weight ≈ 0\.489996/);
  assert.doesNotMatch(steps.textContent, /entropy/i);
  assert.match(interpretation.textContent, /Cost has the highest weight at 51\.00%/);
  assert.match(interpretation.textContent, /Cost carries the most information at 0\.833167/);
  assert.match(interpretation.textContent, /not preference/);
  assert.doesNotMatch(interpretation.textContent, /entropy/i);
});

test('a constant column keeps its place with zero CRITIC weight and a note', t => {
  const steps = new Element('div'), interpretation = new Element('div');
  const original = globalThis.document;
  t.after(() => { globalThis.document = original; });
  globalThis.document = {
    getElementById: id => ({ steps, interpretation })[id],
    createElement: tag => new Element(tag),
    createElementNS: (ns, tag) => new Element(tag),
  };
  const flat = { ...m, cols: ['Flat', 'Varying'], values: [['5', '1'], ['5', '2'], ['5', '3']] };
  const result = {
    normalized: [0, 0, 0, 0.5, 0, 1], constant: [1, 0], sigma: [0, 0.4082482904638631],
    conflict: [0, 0], information: [0, 0], critic_weights: [0, 1], weights: [0, 1],
    d_plus: [0, 0.5, 1], d_minus: [1, 0.5, 0], scores: [1, 0.5, 0], ranks: [1, 2, 3],
  };
  renderAnalysis({ m: flat, result, op: 'critic_topsis', row: 0, col: 0, rowName: i => flat.rows[i],
    colName: j => flat.cols[j], zh: true, full: false });
  const buttons = steps.find('button');
  buttons.find(b => b.dataset.step === 'critic').onclick();
  assert.match(steps.textContent, /常量列：σ = 0，冲突度 = 0，信息量 = 0，权重为 0/);
  assert.match(interpretation.textContent, /1 个常量指标不参与赋权/);
});
