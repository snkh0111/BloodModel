import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { contrast, heatCell, parseColor } from '../src/charts.mjs';

// The heatmap foreground follows the rendered cell colour. Read the ramp and
// both candidate inks straight from the stylesheet so the test cannot drift
// away from what the page paints.
const css = readFileSync(new URL('../styles.css', import.meta.url), 'utf8');

function block(selector) {
  const start = css.indexOf(selector);
  assert.ok(start >= 0, `missing block: ${selector}`);
  return css.slice(start, css.indexOf('}', start));
}

function palette(text) {
  const read = key => {
    const found = new RegExp(`${key}:\\s*([^;]+);`).exec(text);
    assert.ok(found, `missing ${key}`);
    return parseColor(found[1]);
  };
  return { from: read('--heat-from'), to: read('--heat-to'), inks: [read('--heat-ink-a'), read('--heat-ink-b')] };
}

const themes = { light: palette(block(':root {')), dark: palette(block(':root[data-theme=dark] {')) };

function sweep(palette) {
  let min = Infinity, at = 0;
  for (let i = 0; i <= 1000; i++) {
    const value = i / 1000;
    const cell = heatCell(value, palette);
    const ratio = contrast(parseColor(cell.background), parseColor(cell.color));
    assert.equal(ratio, cell.ratio);
    if (ratio < min) { min = ratio; at = value; }
  }
  return { min, at };
}

test('heatmap text keeps at least 4.5:1 against every rendered cell colour', t => {
  for (const [name, colours] of Object.entries(themes)) {
    const { min, at } = sweep(colours);
    t.diagnostic(`${name}: minimum contrast ${min.toFixed(3)}:1 at value ${at}`);
    assert.ok(min >= 4.5, `${name} minimum contrast ${min} at ${at}`);
  }
});

test('the previously hard-coded 0.71 switch point is covered in both themes', () => {
  for (const [name, colours] of Object.entries(themes)) {
    for (const value of [0, 0.5, 0.7, 0.71, 1]) {
      const cell = heatCell(value, colours);
      const ratio = contrast(parseColor(cell.background), parseColor(cell.color));
      assert.ok(ratio >= 4.5, `${name} ${value}: ${ratio}`);
    }
  }
});

test('selection never repaints a heat cell, so the same contrast holds when selected', () => {
  const rule = /#heatmap button\[aria-pressed=true\][^}]*\{([^}]*)\}/.exec(css);
  assert.ok(rule, 'missing selected heat cell rule');
  assert.doesNotMatch(rule[1], /background/);
  assert.match(rule[1], /outline/);
});
