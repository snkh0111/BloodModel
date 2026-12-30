import test from 'node:test';
import assert from 'node:assert/strict';
import { layout } from '../../bindings/wasm/adapter.mjs';
import { request } from '../src/model.mjs';
import { csv, tableIds } from '../src/export.mjs';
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
  return { input, result, alternatives: m.rows, criteria: m.cols };
}

test('CRITIC requests never carry manual weights, even when the editor holds them', () => {
  assert.deepEqual(request(m, 'critic_topsis'), {
    op: 'critic_topsis', rows: 3, cols: 2, values: [60, 100, 75, 130, 90, 140], directions: [0, 1],
  });
  assert.deepEqual(request(m, 'topsis').weights, [3, 2]);
});

test('CRITIC exports omit the weight table instead of mislabelling a partial one', () => {
  const s = snapshot();
  assert.deepEqual(tableIds(s), ['original', 'normalized', 'distances', 'ranking']);
  assert.throws(() => csv(s, 'weights'), RangeError);
  assert.match(csv(s, 'ranking'), /OriginalRow,Alternative,DPlus,DMinus,Score,Rank/);
  // Every other operation keeps its complete table set.
  assert.deepEqual(tableIds(snapshot('entropy_topsis')),
    ['original', 'normalized', 'weights', 'distances', 'ranking']);
});

test('code generation refuses CRITIC because v0.2.0 has no critic_topsis', () => {
  assert.throws(() => generate({ input: request(m, 'critic_topsis') }), TypeError);
  assert.match(generate({ input: request(m, 'entropy_topsis') })['main.blood'], /mcdm\.entropy_topsis\(/);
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
