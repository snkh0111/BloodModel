import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { renderAnalysis } from '../src/analysis.mjs';

const expected = JSON.parse(readFileSync(new URL('../../validation/expected.json', import.meta.url), 'utf8'));
const result = {
  normalized: expected.results.flatMap(r => r.normalized.map(Number)),
  weights: expected.weights.map(Number), entropy: expected.entropy.map(Number),
  d_plus: expected.results.map(r => Number(r.d_plus)), d_minus: expected.results.map(r => Number(r.d_minus)),
  scores: expected.results.map(r => Number(r.score)), ranks: expected.results.map(r => r.rank),
};
const m = {
  rows: ['A', 'B', 'C'], cols: ['Power', 'Price'], directions: [0, 1], weights: ['3', '2'],
  values: [['60', '100'], ['75', '130'], ['90', '140']],
};

// Just the DOM operations used by the renderer. Browser tests cover actual layout.
class Element {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  setAttribute(name, value) { this[name] = value; }
  get textContent() { return this.children.map(child => child.textContent ?? child).join(''); }
  find(tag) { return [this, ...this.children.flatMap(child => child instanceof Element ? child.find() : [])].filter(node => !tag || node.tag === tag); }
}
function setup(t) {
  const steps = new Element('div'), interpretation = new Element('div');
  const original = globalThis.document;
  t.after(() => { globalThis.document = original; });
  globalThis.document = {
    getElementById: id => ({ steps, interpretation })[id],
    createElement: tag => new Element(tag),
    createElementNS(ns, tag) {
      assert.equal(ns, 'http://www.w3.org/1998/Math/MathML');
      return new Element(tag);
    },
  };
  const render = overrides => renderAnalysis({ m, result, op: 'entropy_topsis', row: 1, col: 1,
    rowName: i => m.rows[i], colName: j => m.cols[j], zh: false, full: false, ...overrides });
  const buttons = () => steps.find('button');
  const click = key => buttons().find(b => b.dataset.step === key).onclick();
  return { steps, interpretation, render, click, keys: () => buttons().map(b => b.dataset.step),
    current: () => buttons().filter(b => b['aria-pressed'] === 'true').map(b => b.dataset.step) };
}

test('fixture substitutions use row-major SDK values; navigation survives precision and language changes', t => {
  const { steps, interpretation, render, keys, click, current } = setup(t);
  render();
  assert.deepEqual(keys(), ['standardization', 'entropy', 'topsis', 'ranking']);
  assert.deepEqual(current(), ['standardization']);
  assert.match(steps.textContent, /140.000000 − 130.000000.*140.000000 − 100.000000.*0.250000/);
  assert.equal(steps.find('mfrac').length, 2);
  assert.match(interpretation.textContent, /First place goes to A.*Price.*56.42%.*For B,.*Price.*B ranks 3/);
  click('entropy');
  assert.match(steps.textContent, /0.250000 \/ \(1.000000 \+ 0.250000 \+ 0.000000\).*0.455486.*0.564185/);
  assert.ok(steps.find('munderover').length);
  render({ full: true, zh: true, col: 0 });
  assert.deepEqual(current(), ['entropy']);
  assert.ok(steps.textContent.includes(`熵权法`));
  assert.ok(steps.textContent.includes(String(result.weights[0])));
  click('topsis');
  assert.equal(steps.find('msqrt').length, 2);
  assert.match(steps.textContent, /0.4759517.*0.259572/);
  click('ranking');
  // The ledger splits method notes from this case, so assert the content, not the order.
  for (const fragment of [/0.3529078/, /排名 3/, /NumericFailure/, /1e-12/, /链式/]) {
    assert.match(steps.textContent, fragment);
  }
});

test('each operation exposes only its own steps; stale state clears', t => {
  const { steps, interpretation, render, keys, click, current } = setup(t);
  const { normalized, weights, entropy } = result;
  render({ op: 'entropy_weights', result: { normalized, weights, entropy } });
  assert.deepEqual(keys(), ['standardization', 'entropy']);
  assert.match(interpretation.textContent, /not scores or ranks/);
  click('entropy');
  render({ op: 'normalize', result: { normalized }, col: 0 });
  assert.deepEqual(keys(), ['standardization']);
  assert.deepEqual(current(), keys());
  assert.match(steps.textContent, /75.000000 − 60.000000.*0.500000/);
  assert.equal(interpretation.find('li').length, 2);
  render({ result: null });
  assert.equal(steps.textContent + interpretation.textContent, '');
});

test('ties use returned ranks, not score equality; effective manual weights and literal names', t => {
  const { steps, interpretation, render, keys, click } = setup(t);
  const { entropy, ...manual } = result;
  render({ op: 'topsis', rowName: i => `<b>${i}</b>`, result: { ...manual, weights: [.5, .5], ranks: [1, 1, 3], scores: [.6, .5999999999995, .2] } });
  assert.deepEqual(keys(), ['standardization', 'topsis', 'ranking']);
  assert.match(interpretation.textContent, /<b>0<\/b> \/ <b>1<\/b> are tied for first.*same weight.*manual inputs/);
  assert.equal(interpretation.find('b').length, 0);
  click('topsis');
  assert.match(steps.textContent, /u ≈ 2.000000 → w ≈ 0.500000/);
  assert.doesNotMatch(steps.textContent, /entropy/i);
});

test('constant columns avoid zero division and near-unit entropy is not rounded to one', t => {
  const { render, click, steps, interpretation } = setup(t);
  render({ m: { ...m, values: m.values.map(([v]) => [v, '8']) }, result: { ...result,
    normalized: [0, 0, .5, 0, 1, 0], entropy: [.5, 1], weights: [1, 0] }, zh: true });
  assert.match(steps.textContent, /常量列.*不做除法/);
  assert.match(interpretation.textContent, /不能区分/);
  click('entropy');
  assert.match(steps.textContent, /跳过占比/);
  assert.doesNotMatch(steps.textContent, /p ≈/);
  render({ result: { ...result, entropy: [.5, .9999999999999999], weights: [1, 1e-16] } });
  assert.match(steps.textContent, /0.9999999999999999.*1e-16/);
  click('standardization');
  render({ m: { ...m, values: m.values.map(([v], i) => [v, String(2 + i * 1e-10)]) } });
  assert.match(steps.textContent, /Rounded inputs coincide/);
  assert.doesNotMatch(steps.textContent, /NaN|Infinity|undefined/);
});
