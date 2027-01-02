import { setupOutput } from './output.mjs';
import { AHP_REV, CRITIC_REV } from './generate.mjs';
import { openImport } from './import.mjs';
import { renderAnalysis } from './analysis.mjs';
import { drawMap, heatCell, readPalette } from './charts.mjs';
import { createBloodModelClient } from '../wasm/browser/client.mjs';
import { AHP_MAX, clearPair, createJudgments, fillEqual, judgmentMatrix, judgmentProgress, parseRatio,
  prettyRatio, pruneJudgments, readPair, resize, remove, request, paste, numeric, writePair } from './model.mjs';
import { strings } from './strings.mjs';

const $ = id => document.getElementById(id);
const examples = [
  [['Performance', 'Cost'], [0, 1], [[60, 100], [75, 130], [90, 140]]],
  [['Quality', 'Cost', 'Delivery', 'Service'], [0, 1, 1, 0],
    [[93, 125, 6, 88], [84, 98, 8, 90], [91, 120, 4, 95], [87, 104, 5, 84], [95, 140, 7, 92]]],
  [['Energy', 'Waste', 'Recycling', 'Water'], [1, 1, 0, 1],
    [[34, 7, 82, 90], [27, 8, 75, 85], [45, 5, 89, 95], [30, 6, 78, 80]]],
  // Synthetic: vCPU and memory are exact multiples, so CRITIC sees duplicated
  // information; price and latency are not proportional to either of them.
  [['vCPU', 'Memory', 'Price', 'Latency'], [0, 0, 1, 1],
    [[8, 32, 121, 45], [16, 64, 178, 38], [4, 16, 66, 60], [32, 128, 341, 30], [12, 48, 149, 52]]],
  // Deliberately inconsistent judgments (CR far above 0.10) so the same data can
  // show a failed check, an edit and a recovered ranking. The preset is example
  // data, never applied to judgments the user has entered.
  [['Quality', 'Price', 'Delivery'], [0, 1, 1],
    [[93, 125, 6], [84, 98, 8], [91, 120, 4]], [[0, 1, 9], [0, 2, 1 / 9], [1, 2, 9]]],
];
const METHODS = ['normalize', 'entropy_weights', 'topsis', 'entropy_topsis', 'critic_topsis', 'ahp_topsis'];
const paths = {
  grid: 'M3 3h18v18H3z M3 9h18M9 3v18M3 15h18M15 9v12',
  chart: 'M3 3v18h18M8 16v-5m5 5V5m5 11V9',
  layers: 'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
  plus: 'M12 5v14M5 12h14', close: 'M6 6l12 12M18 6L6 18',
  run: 'M6 4l13 8-13 8z', reset: 'M3 4v6h6M3 10a9 9 0 1 1 2 8',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  paste: 'M9 5H5v16h14V5h-4M9 3h6v4H9zM9 12h6m-6 4h4',
  scale: 'M12 4v16M8 20h8M3 8h18M6 8l-3 6h6zM18 8l-3 6h6z',
  dark: 'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11z',
  light: 'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2',
};
function icon(key) {
  const ns = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(ns, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(ns, 'path');
  path.setAttribute('d', paths[key]);
  svg.append(path);
  return svg;
}
function el(tag, ...children) {
  const node = document.createElement(tag);
  node.append(...children);
  return node;
}
function button(id, label, click, content = label) {
  const node = el('button', content);
  node.id = id;
  node.title = label;
  node.setAttribute('aria-label', label);
  node.onclick = click;
  return node;
}
function options(node, labels, value) {
  node.replaceChildren(...labels.map(([key, name]) => new Option(name, key)));
  node.value = value;
}

let zh = new URLSearchParams(location.search).get('lang') === 'zh';
const t = key => strings[key]?.[Number(zh)] ?? key;
let theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
try { theme = localStorage.getItem('bm-color-scheme') || theme; } catch { /* Storage is optional. */ }
const updateOutput = setupOutput(t);
let snapshot, m, client, result, failure, order, defaultNames;
let revision = 0, example = 0, op = 'entropy_topsis', tab = 'normalized', full = false;
// AHP judgments follow criterion identity, never a repeatable display name.
let judgments = createJudgments();
let criterionIds = [];
let nextCriterionId = 1;
let ahpMode = 'pairs';
let ahpIndex = 0;
let ahpDraft = null;
let diagnostics = null;
let ahpTimer = null;
const mint = count => Array.from({ length: count }, () => nextCriterionId++);
const fmt = (key, values) => t(key).replace(/\{(\w+)\}/g, (_, name) => values[name] ?? '');
const ahpPairs = () => {
  const list = [];
  for (let i = 0; i < criterionIds.length; i++) {
    for (let j = i + 1; j < criterionIds.length; j++) list.push([i, j]);
  }
  return list;
};
const ahpBlocked = () => op === 'ahp_topsis' && (m.cols.length < 1 || m.cols.length > AHP_MAX);
// Duplicate criterion names stay distinguishable inside the judgment editor.
function ahpName(i) {
  const name = colName(i);
  return m.cols.filter((_, k) => colName(k) === name).length > 1 ? `${name} (${i + 1})` : name;
}
// Cells touched since the last verified run; cleared when a calculation succeeds.
const edited = new Set();
let headlineObserver;
let row = 0, col = 0, pickerModel;
const page = { heatRows: 0, heatCols: 0, rows: 0, cols: 0, ranking: 0, weights: 0, data: 0, fields: 0 };
const rowName = i => m.rows[i] || `${t('alternative')} ${i < 26 ? String.fromCharCode(65 + i) : i + 1}`;
const colName = i => m.cols[i] || `${t('criterion')} ${i + 1}`;
const state = () => document.body.dataset.state;
const active = () => ['COMPUTING', 'INITIALIZING'].includes(state());
const format = value => full || (value !== 0 && Math.abs(value) < 0.0000005) ? String(value) : value.toFixed(6);
// Dense cells only need three decimals; the exact value stays in the title.
const compact = value => full || (value !== 0 && Math.abs(value) < 0.0005) ? String(value) : value.toFixed(3);

function adoptCriteria(count, preset) {
  criterionIds = mint(count);
  judgments = createJudgments();
  ahpDraft = null;
  diagnostics = null;
  ahpIndex = 0;
  clearTimeout(ahpTimer);
  ahpTimer = null;
  for (const [i, j, value] of preset ?? []) {
    writePair(judgments, criterionIds[i], criterionIds[j], { value, text: prettyRatio(value) });
  }
}
function load(index) {
  resetSelection();
  edited.clear();
  $('notice').hidden = true;
  example = index;
  defaultNames = examples[index][0].slice();
  const [names, directions, values, preset] = examples[index];
  m = { rows: values.map(() => ''), cols: names.map(t), directions: directions.slice(),
    weights: index ? names.map(() => '1') : ['3', '2'], values: values.map(row => row.map(String)) };
  page.rows = page.cols = 0;
  adoptCriteria(names.length, preset);
}
function renderGridKeepingFocus() {
  const focus = document.activeElement?.id;
  renderGrid();
  if (focus) $(focus)?.focus({ preventScroll: true });
}
function setState(next, error) {
  if (next !== 'SUCCESS') snapshot = null;
  updateOutput(snapshot);
  failure = error;
  document.body.dataset.state = next;
  $('state').textContent = t(next);
  $('cancel').hidden = !active();
  $('calculate').disabled = active() || ahpBlocked();
  $('error').hidden = !failure;
  if (!failure) $('error').replaceChildren();
  document.querySelectorAll('[aria-invalid]:not(#ahp-exact)').forEach(node => node.removeAttribute('aria-invalid'));
  if (error) showError(error);
  // Annotations belong to a verified result only; a stale matrix shows none.
  if (next === 'SUCCESS') renderGridKeepingFocus();
  else $('grid').classList.add('stale');
  renderResults();
  renderAhpStatus();
}
function invalidate(next = 'DIRTY', error) {
  revision++;
  if (active()) client?.cancel();
  result = order = null;
  setState(next, error);
}
const AHP_CODES = { 20: 'ahpUnsupported', 40: 'AHP_SIZE', 41: 'AHP_SHAPE', 42: 'AHP_NONFINITE',
  43: 'AHP_NONPOSITIVE', 44: 'AHP_DIAGONAL', 45: 'AHP_RECIPROCAL', 49: 'AHP_CONVERGE',
  50: 'AHP_NUMERIC', 51: 'AHP_MISMATCH', 52: 'AHP_INCONSISTENT' };
// Judgment-matrix coordinates are a different space from decision-matrix ones.
const inJudgmentSpace = code => op === 'ahp_topsis' && code >= 42 && code <= 45;
function showError({ kind, code, row, col }) {
  const messages = { UNAVAILABLE: 'unsupported', LOAD_ERROR: 'load', COMPILE_ERROR: 'load',
    WORKER_ERROR: 'worker', TIMEOUT: 'timeout', 5: 'NUMBER', 21: 'DIRECTION', 22: 'SIZE' };
  const key = op === 'ahp_topsis' && AHP_CODES[code] ? AHP_CODES[code]
    : messages[code] ?? messages[kind] ?? (strings[code] ? code : strings[kind] ? kind : 'failed');
  const parts = [t(key)];
  // Native InvalidWeights may have no column. Highlight a negative entry if present.
  const column = col >= 0 && col != null ? col : code === 14 ? Math.max(0, m.weights.findIndex(v => numeric(v) < 0)) : -1;
  const judgment = inJudgmentSpace(code) && row >= 0 && column >= 0;
  if (judgment) {
    parts.push(`${t('ahpModeMatrix')} ${t('rows')} ${row + 1} · ${t('cols')} ${column + 1}`);
  } else {
    if (row != null && row >= 0) parts.push(`${t('rows')} ${row + 1}`);
    if (column >= 0) parts.push(`${t('cols')} ${column + 1}`);
  }
  if (kind) parts.push(`${kind}${code == null ? '' : ` (${code})`}`);
  $('error').textContent = parts.join(' · ');
  const target = judgment ? `ahp-cell-${Math.min(row, column)}-${Math.max(row, column)}`
    : kind === 'WEIGHT' || code === 14 ? `weight-${column}` :
    key === 'DIRECTION' ? `direction-${column}` : `cell-${Math.max(0, row ?? 0)}-${column}`;
  $(target)?.setAttribute('aria-invalid', 'true');
}
function report(error) {
  if (inJudgmentSpace(error.code)) {
    // Judgment coordinates belong to the judgment editor, never the decision grid.
    const i = Math.min(error.row, error.col), j = Math.max(error.row, error.col);
    const index = ahpPairs().findIndex(([a, b]) => a === i && b === j);
    if (index >= 0) ahpIndex = index;
    ahpMode = 'matrix';
    renderAhp();
  } else {
    if (error.row >= 0 && error.row != null && error.row < m.rows.length) page.rows = Math.floor(error.row / 10);
    let col = error.col;
    if (error.code === 14 && !(col != null && col >= 0)) col = Math.max(0, m.weights.findIndex(v => numeric(v) < 0));
    if (col != null && col >= 0 && col < m.cols.length) page.cols = Math.floor(col / 5);
  }
  renderGrid();
  invalidate(['TIMEOUT', 'UNAVAILABLE'].includes(error.kind) ? error.kind : 'ERROR', error);
  document.querySelector('[aria-invalid]')?.focus();
}
// The consistency check reads the judgments alone, so it never waits for the
// decision matrix to be complete.
async function diagnose(id) {
  diagnostics = null;
  if (ahpBlocked()) return 'blocked';
  let matrix;
  try {
    matrix = judgmentMatrix(judgments, criterionIds);
  } catch {
    return 'incomplete';
  }
  const output = await client.run({ op: 'ahp_weights', size: matrix.size, values: matrix.values });
  if (id !== revision) return 'stale';
  diagnostics = output;
  // Failed keeps every diagnostic but must never reach the ranking call.
  return output.status === 'Failed' ? 'failed' : matrix;
}
function accept(input, output) {
  // request() and judgmentMatrix() detached the arrays from editable strings.
  // Slice again and freeze structure so exports and codegen read an immutable run.
  const detachedInput = Object.freeze({
    ...input,
    values: input.values.slice(),
    directions: input.directions.slice(),
    ...(input.weights ? { weights: input.weights.slice() } : {}),
    ...(input.judgment ? {
      judgment: Object.freeze({ size: input.judgment.size, values: input.judgment.values.slice() }),
    } : {}),
  });
  const detachedResult = Object.freeze(Object.fromEntries(
    Object.entries(output).map(([k, v]) => [k, Array.isArray(v) ? v.slice() : v]),
  ));
  snapshot = Object.freeze({
    input: detachedInput,
    result: detachedResult,
    alternatives: Object.freeze(m.rows.map((_, i) => rowName(i))),
    criteria: Object.freeze(m.cols.map((_, i) => colName(i))),
    version: '0.2.0', compiler: '0.0.23', abi: 1,
  });
  result = detachedResult;
  edited.clear();
  order = output.ranks?.map((_, i) => i).sort((a, b) => output.ranks[a] - output.ranks[b]);
  page.ranking = page.weights = page.data = page.fields = 0;
  tab = 'normalized';
  page.heatRows = Math.floor(row / 10);
  page.heatCols = Math.floor(col / 5);
  setState('SUCCESS');
}
async function calculate(initial = false) {
  const id = ++revision;
  clearTimeout(ahpTimer);
  ahpTimer = null;
  try {
    client ??= createBloodModelClient({ wasmURL: new URL('../wasm/model.wasm', import.meta.url), timeoutMs: 30000 });
    // One active call per client: drop a superseded run before starting the next.
    if (client.status().pending) client.cancel();
    if (initial) await client.warmup();
    if (id !== revision) return;
    result = null;
    order = null;
    setState('COMPUTING');
    let judgment;
    if (op === 'ahp_topsis') {
      const outcome = await diagnose(id);
      if (id !== revision || outcome === 'stale') return;
      if (outcome === 'blocked' || outcome === 'incomplete') {
        setState('DIRTY');
        return;
      }
      if (outcome === 'failed') {
        setState('INCONSISTENT');
        return;
      }
      judgment = outcome;
    }
    const input = request(m, op);
    if (judgment) input.judgment = judgment;
    const output = await client.run(input);
    if (id !== revision) return;
    accept(input, output);
  } catch (error) {
    if (id === revision) report(error);
  }
}

function indices(key, length) {
  const count = ['cols', 'fields', 'heatCols'].includes(key) ? 5 : 10;
  const start = page[key] * count;
  return Array.from({ length: Math.min(count, length - start) }, (_, i) => start + i);
}
function pager(key, length, draw) {
  const cols = ['cols', 'fields', 'heatCols'].includes(key);
  const count = cols ? 5 : 10;
  if (length <= count) return '';
  const label = t(cols ? 'cols' : 'rows');
  const group = el('span');
  for (const [name, step, symbol] of [['prev', -1, '‹'], ['next', 1, '›']]) {
    const id = `${name}-${key}`;
    const control = button(id, `${t(name)} · ${label}`, () => {
      page[key] += step;
      draw();
      $(id)?.focus();
    }, symbol);
    control.disabled = page[key] + step < 0 || (page[key] + step) * count >= length;
    group.append(control);
    if (step < 0) {
      const jump = el('input');
      jump.type = 'number';
      jump.min = 1;
      jump.max = Math.ceil(length / count);
      jump.value = page[key] + 1;
      jump.setAttribute('aria-label', label);
      jump.onkeydown = e => {
        if (e.key === 'Enter') jump.blur();
      };
      jump.onchange = () => {
        if (jump.value && jump.validity.valid) page[key] = Number(jump.value) - 1;
        draw();
      };
      group.append(label, jump, `/ ${jump.max}`);
    }
  }
  return group;
}
function field(id, label, array, i) {
  const input = el('input');
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.id = id;
  input.value = array[i];
  input.setAttribute('aria-label', label);
  let original;
  input.onfocus = () => { original = input.value; };
  input.oninput = () => {
    array[i] = input.value;
    if (array === m.cols) defaultNames[i] = null;
    edited.add(id);
    input.dataset.edited = 'true';
    invalidate();
    if (array === m.cols && op === 'ahp_topsis') renderAhp();
    if (array === m.weights) showTotal();
  };
  input.onkeydown = e => {
    if (e.isComposing) return;
    if (e.key === 'Escape') {
      input.value = original;
      input.oninput();
    }
    if (!id.startsWith('cell-')) return;
    const [, r, c] = id.split('-').map(Number);
    if (['Enter', 'ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault();
      const next = r + (e.key === 'ArrowUp' || (e.key === 'Enter' && e.shiftKey) ? -1 : 1);
      if (next < 0 || next >= m.rows.length) return;
      if (!$(`cell-${next}-${c}`)) {
        page.rows = Math.floor(next / 10);
        renderGrid();
      }
      $(`cell-${next}-${c}`).select();
    }
  };
  return input;
}
function change(fn) {
  try {
    if (fn() === false) return;
    invalidate();
    renderGrid();
  } catch (error) { report(error); }
}
function nameField(axis, i) {
  const row = axis === 'rows';
  const name = row ? rowName(i) : colName(i);
  const key = `${row ? 'row' : 'col'}-${i}`;
  const input = field(key, `${t(row ? 'alternative' : 'criterion')} ${i + 1}`, m[axis], i);
  input.placeholder = name;
  const del = button(`remove-${key}`, `${t('remove')} ${name}`, () => {
    change(() => {
      const populated = row ? m.values[i].some(Boolean) : m.values.some(values => values[i]);
      const dropsDraft = !row && ahpDraft && (ahpDraft.a === criterionIds[i] || ahpDraft.b === criterionIds[i]);
      if ((populated || dropsDraft) && !confirm(`${t('deleteData')} ${name}`)) return false;
      m = remove(m, axis, i);
      if (dropsDraft) ahpDraft = null;
      resetSelection();
      if (!row) {
        // Comparisons keyed to the removed identity go with it; the rest survive.
        defaultNames.splice(i, 1);
        criterionIds.splice(i, 1);
        pruneJudgments(judgments, criterionIds);
        diagnostics = null;
      }
      page[axis] = Math.min(page[axis], Math.floor((m[axis].length - 1) / (row ? 10 : 5)));
    });
    renderAhp();
    if (op === 'ahp_topsis' && !row && judgmentProgress(judgments, criterionIds).complete) scheduleAhp();
  }, icon('close'));
  del.disabled = m[axis].length === (row ? 2 : 1);
  const head = el('div', input, del);
  head.className = row ? 'rowhead' : 'colhead';
  if (row && result?.ranks) {
    // The matrix carries its own outcome: rank in the gutter, score as an underline.
    const chip = el('span', String(result.ranks[i]));
    chip.className = 'rank-chip';
    chip.dataset.rank = result.ranks[i];
    chip.title = t('rank');
    head.prepend(chip);
  }
  return el('th', head);
}
function showTotal() {
  const weights = m.weights.map(numeric);
  const sum = weights.reduce((a, b) => a + b, 0);
  $('total').textContent = op !== 'topsis' ? '' : `${t('total')}: ${weights.includes(null) || !Number.isFinite(sum) ? '—' : sum}`;
}
function renderGrid() {
  const rows = m.rows.length, cols = m.cols.length;
  $('size').textContent = `${rows} × ${cols}`;
  const columns = indices('cols', cols);
  const table = el('table');
  const head = table.createTHead();
  head.append(el('tr', el('th', t('alternative')), ...columns.map(c => nameField('cols', c))));
  head.append(el('tr', el('th', t('direction')), ...columns.map(c => {
    const select = el('select');
    select.id = `direction-${c}`;
    select.setAttribute('aria-label', `${t('direction')} ${c + 1}`);
    options(select, [[0, t('benefit')], [1, t('cost')]], m.directions[c]);
    select.onchange = () => {
      m.directions[c] = Number(select.value);
      invalidate();
    };
    const cell = el('th', select);
    if (result?.weights) {
      // Effective weight as a hairline bar under the direction it belongs to.
      const value = result.weights[c];
      const bar = el('div', el('i'), el('b', `${(value * 100).toFixed(2)}%`));
      bar.className = 'wbar';
      bar.firstChild.style.setProperty('--w', `${value * 100}%`);
      bar.title = String(value);
      cell.append(bar);
    }
    return cell;
  })));
  if (op === 'topsis') head.append(el('tr', el('th', t('weight')), ...columns.map(c =>
    el('td', field(`weight-${c}`, `${t('weight')} ${c + 1}`, m.weights, c)))));
  const body = table.createTBody();
  for (const r of indices('rows', rows)) {
    body.append(el('tr', nameField('rows', r), ...columns.map(c => {
      const input = field(`cell-${r}-${c}`, `${rowName(r)} · ${colName(c)}`, m.values[r], c);
      input.onclick = () => {
        if (!result || (row === r && col === c)) return;
        row = r;
        col = c;
        locate();
        highlight();
        renderResults();
      };
      input.onpaste = event => {
        event.preventDefault();
        const text = event.clipboardData.getData('text/plain');
        const local = value => {
          try {
            const next = paste(m, r, c, value);
            const before = criterionIds.length;
            change(() => {
              m = next;
              while (criterionIds.length < m.cols.length) criterionIds.push(nextCriterionId++);
              if (criterionIds.length !== before) diagnostics = null;
            });
            if (criterionIds.length !== before) renderAhp();
          } catch (error) {
            // A rejected paste is not an edit. Keep the last valid snapshot.
            if (result) setState('ERROR', error);
            else report(error);
          }
          $(input.id)?.focus();
        };
        if (!r && !c && text.length <= 8 * 1024 * 1024 && text.includes('\t') && /\n[\s\S]/.test(text)) {
          openImport({ zh, text, onReplace: replaceMatrix, onPartial: local });
        } else local(text);
      };
      return el('td', input);
    })));
  }
  for (const tr of body.rows) {
    const index = page.rows * 10 + tr.sectionRowIndex;
    tr.dataset.row = index;
    if (result?.ranks) {
      tr.dataset.rank = result.ranks[index];
      tr.style.setProperty('--score', `${(result.scores?.[index] ?? 0) * 100}%`);
    }
  }
  $('grid').replaceChildren(table);
  $('grid').classList.toggle('stale', !result);
  for (const node of $('grid').querySelectorAll('input')) {
    if (edited.has(node.id)) node.dataset.edited = 'true';
  }
  highlight();
  $('pages').replaceChildren(pager('rows', rows, renderGrid), pager('cols', cols, renderGrid));
  showTotal();
  if (failure) showError(failure);
}

function dataTable(headers, rows) {
  return el('table', el('thead', el('tr', ...headers.map(v => el('th', v)))), el('tbody', ...rows));
}
function valueCell(value) {
  const cell = el('td', format(value));
  cell.dataset.value = value;
  cell.title = String(value);
  return cell;
}
function bar(value) {
  const meter = el('meter');
  meter.value = value;
  meter.setAttribute('aria-hidden', 'true');
  return meter;
}
// The thumb bar repeats the headline only while the result headline is off screen,
// so a narrow viewport never shows the best option twice at once.
function watchHeadline(node) {
  headlineObserver?.disconnect();
  document.body.dataset.headline = 'hidden';
  if (!node || !('IntersectionObserver' in window)) return;
  headlineObserver = new IntersectionObserver(entries => {
    document.body.dataset.headline = entries.at(-1).isIntersecting ? 'visible' : 'hidden';
  });
  headlineObserver.observe(node);
}

// ── AHP judgment editor ─────────────────────────────────────────────────
const ahpNumber = value => full ? String(value) : value.toFixed(4);
function formatCr(value) {
  if (value === null) return t('ahpStatusNA');
  // A rounded 0.1000 would read as the threshold itself, so show the real value.
  const rounded = value.toFixed(4);
  return Number(rounded) === 0.1 ? String(value) : rounded;
}
const nearThreshold = value => value !== null && Math.abs(value - 0.1) < 0.0005;
// Rail position -8..8: negative favours the row criterion, positive the column.
const railCandidate = position => position === 0 ? 1 : position < 0 ? -position + 1 : 1 / (position + 1);
function ratioPosition(value) {
  if (value === null) return { position: 0, exact: false };
  for (let p = -8; p <= 8; p++) {
    if (railCandidate(p) === value) return { position: p, exact: true };
  }
  let best = 0, gap = Infinity;
  for (let p = -8; p <= 8; p++) {
    const distance = Math.abs(Math.log(railCandidate(p)) - Math.log(value));
    if (distance < gap) { gap = distance; best = p; }
  }
  return { position: best, exact: false };
}

function renderAhpStatus() {
  const panel = $('ahp');
  panel.hidden = op !== 'ahp_topsis';
  if (panel.hidden) return;
  const size = m.cols.length;
  const progress = judgmentProgress(judgments, criterionIds);
  $('ahp-progress').textContent = ahpBlocked() ? '' : fmt('ahpProgress', progress);
  $('ahp-meaning').textContent = size > 1 && !ahpBlocked() ? fmt('ahpMeaning', { a: ahpName(0), b: ahpName(1) }) : '';
  const status = el('div');
  status.className = 'ahp-status';
  const badge = text => {
    const node = el('span', text);
    node.className = 'ahp-badge';
    return node;
  };
  const metric = (key, label, text, raw) => {
    const node = el('span');
    node.className = 'ahp-metric';
    node.append(label, ' ', el('b', text));
    node.dataset.metric = key;
    node.dataset.value = String(raw);
    node.title = String(raw);
    return node;
  };
  if (ahpBlocked()) {
    status.dataset.status = 'pending';
    status.append(badge(t('ahpStatusPending')), el('p', fmt('ahpSize', { n: size })));
  } else if (diagnostics) {
    const d = diagnostics;
    status.dataset.status = d.status;
    status.append(badge(d.status === 'Passed' ? t('ahpStatusPassed')
      : d.status === 'Failed' ? t('ahpStatusFailed') : t('ahpStatusNA')));
    if (d.status === 'NotApplicable') {
      status.append(el('p', t('ahpNAText')));
    } else {
      status.append(metric('cr', 'CR', formatCr(d.consistency_ratio), d.consistency_ratio),
        metric('ci', 'CI', ahpNumber(d.consistency_index), d.consistency_index),
        metric('lambda', t('ahpLambda'), ahpNumber(d.lambda_max), d.lambda_max));
      if (nearThreshold(d.consistency_ratio)) status.append(el('p', t('ahpThreshold')));
      if (d.status === 'Failed') status.append(el('p', t('ahpFailedNote')));
    }
    const details = el('details');
    details.append(el('summary', t('ahpDiagnostics')));
    const list = el('dl');
    for (const [label, value] of [[t('ahpLambda'), format(d.lambda_max)], ['CI', format(d.consistency_index)],
      ['CR', d.consistency_ratio === null ? t('ahpStatusNA') : format(d.consistency_ratio)],
      [t('ahpIterations'), String(d.iterations)], [t('ahpResidual'), format(d.residual)]]) {
      list.append(el('dt', label), el('dd', value));
    }
    details.append(list);
    // The independent diagnostic returns raw AHP weights even when the ranking is
    // blocked, so they stay visible without any ranking result.
    const raw = el('div');
    raw.className = 'ahp-rawweights';
    raw.append(el('span', t('ahpRawWeight')));
    d.weights.forEach((value, i) => {
      const item = el('span', `${ahpName(i)} `);
      item.append(el('b', `${(value * 100).toFixed(2)}%`));
      item.title = String(value);
      raw.append(item);
    });
    status.append(raw, details);
  } else if (state() === 'COMPUTING') {
    status.dataset.status = 'pending';
    status.append(badge(t('ahpStatusRunning')));
  } else if (!progress.complete) {
    status.dataset.status = 'pending';
    status.append(badge(t('ahpStatusPending')), el('p', fmt('ahpIncomplete', { n: progress.total - progress.filled })));
  } else {
    status.dataset.status = 'pending';
    status.append(badge(t('ahpStatusPending')));
  }
  const signature = JSON.stringify([zh, full, op, state(), ahpBlocked(), size, progress.filled,
    progress.total, m.cols, example, diagnostics]);
  if ($('ahp-consistency').dataset.signature !== signature) {
    $('ahp-consistency').dataset.signature = signature;
    $('ahp-consistency').replaceChildren(status);
  }
  const note = $('ahp-note');
  note.textContent = example === 4 && size > 2 ? fmt('ahpDemoNote', { a: ahpName(0), b: ahpName(1), c: ahpName(2) }) : '';
  note.hidden = !note.textContent;
}

function renderAhp(focusId) {
  const panel = $('ahp');
  panel.hidden = op !== 'ahp_topsis';
  if (panel.hidden) return;
  const keep = focusId ?? document.activeElement?.id;
  renderAhpStatus();
  renderAhpBody();
  if (keep && keep.startsWith('ahp-')) {
    const target = $(keep);
    if (target && !target.disabled) target.focus({ preventScroll: true });
    else $('ahp-rail')?.focus({ preventScroll: true });
  }
}

function renderAhpBody() {
  const list = ahpPairs();
  // The pair index can change when unrelated criteria are inserted or removed.
  if (ahpDraft) ahpIndex = list.findIndex(([i, j]) => criterionIds[i] === ahpDraft.a && criterionIds[j] === ahpDraft.b);
  if (ahpIndex >= list.length) ahpIndex = Math.max(0, list.length - 1);
  const blocked = ahpBlocked();
  $('ahp-mode-pairs').setAttribute('aria-pressed', String(ahpMode === 'pairs'));
  $('ahp-mode-matrix').setAttribute('aria-pressed', String(ahpMode === 'matrix'));
  $('ahp-nav').hidden = ahpMode !== 'pairs' || blocked || !list.length;
  $('ahp-matrix').hidden = ahpMode !== 'matrix' || blocked || !list.length;
  $('ahp-fill').disabled = $('ahp-clear').disabled = blocked || !list.length;
  $('ahp-nav').replaceChildren();
  $('ahp-matrix').replaceChildren();
  $('ahp-editor').replaceChildren();
  if (blocked) return;
  if (!list.length) {
    $('ahp-editor').append(el('p', t('ahpNoPairs')));
    return;
  }
  if (ahpMode === 'pairs') $('ahp-nav').append(...ahpNav(list));
  else $('ahp-matrix').append(ahpMatrix(list));
  $('ahp-editor').append(...ahpEditor(list[ahpIndex]));
  if (ahpDraft) showDraft();
}

function selectPair(index, focusId) {
  if (ahpDraft) {
    if ($('ahp-jump')) $('ahp-jump').value = ahpIndex;
    $('ahp-exact').focus();
    return;
  }
  ahpIndex = index;
  renderAhp(focusId);
}

function moveAhp(step, focusId) {
  const list = ahpPairs();
  const next = Math.min(list.length - 1, Math.max(0, ahpIndex + step));
  if (next === ahpIndex) return;
  selectPair(next, focusId ?? (ahpMode === 'matrix' ? `ahp-cell-${list[next][0]}-${list[next][1]}` : 'ahp-rail'));
}

function ahpNav(list) {
  const prev = button('ahp-prev', `${t('prev')} · ${t('ahpTitle')}`, () => moveAhp(-1), '‹');
  const next = button('ahp-next', `${t('next')} · ${t('ahpTitle')}`, () => moveAhp(1), '›');
  prev.disabled = ahpIndex === 0;
  next.disabled = ahpIndex === list.length - 1;
  const position = el('span', fmt('ahpPosition', { k: ahpIndex + 1, n: list.length }));
  position.id = 'ahp-position';
  const jump = el('select');
  jump.id = 'ahp-jump';
  jump.setAttribute('aria-label', t('ahpJump'));
  options(jump, list.map(([a, b], k) => [k, `${k + 1} · ${ahpName(a)} / ${ahpName(b)}` +
    (readPair(judgments, criterionIds[a], criterionIds[b]) ? '' : ` · ${t('ahpUnfilled')}`)]), ahpIndex);
  jump.onchange = () => selectPair(Number(jump.value), 'ahp-jump');
  const missing = list.map(([a, b], k) => [k, readPair(judgments, criterionIds[a], criterionIds[b]) ? -1 : k])
    .filter(([, k]) => k >= 0).map(([k]) => k);
  const nextUnfilled = button('ahp-next-unfilled', t('ahpJumpNext'), () => {
    const after = missing.find(k => k > ahpIndex) ?? missing[0];
    if (after === undefined) return;
    selectPair(after, 'ahp-rail');
  });
  nextUnfilled.disabled = !missing.length;
  return [prev, position, next, jump, nextUnfilled];
}

function ahpMatrix(list) {
  const size = criterionIds.length;
  const order = new Map(list.map(([a, b], k) => [`${a}:${b}`, k]));
  const table = el('table');
  const head = table.createTHead();
  head.append(el('tr', el('th', ''), ...criterionIds.map((_, j) => el('th', ahpName(j)))));
  const body = table.createTBody();
  for (let i = 0; i < size; i++) {
    const tr = el('tr', el('th', ahpName(i)));
    for (let j = 0; j < size; j++) {
      if (i === j) {
        const cell = el('td', el('span', '1'));
        cell.className = 'diag';
        tr.append(cell);
      } else if (i < j) {
        const pair = readPair(judgments, criterionIds[i], criterionIds[j]);
        const label = pair ? fmt('ahpCellLabel', { a: ahpName(i), b: ahpName(j), v: pair.text })
          : `${ahpName(i)} / ${ahpName(j)}: ${t('ahpUnfilled')}`;
        const cell = button(`ahp-cell-${i}-${j}`, label, () => {
          selectPair(order.get(`${i}:${j}`), 'ahp-rail');
          $('ahp-editor').scrollIntoView({ block: 'nearest' });
        }, pair ? pair.text : '—');
        cell.className = 'ahp-cell';
        if (!pair) cell.dataset.unfilled = 'true';
        cell.setAttribute('aria-pressed', String(order.get(`${i}:${j}`) === ahpIndex));
        cell.onkeydown = event => {
          const step = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] }[event.key];
          if (!step) return;
          event.preventDefault();
          const [di, dj] = step;
          const a = i + di, b = j + dj;
          if (a >= 0 && a < size && b > a && b < size) {
            selectPair(order.get(`${a}:${b}`), `ahp-cell-${a}-${b}`);
          } else moveAhp(di + dj > 0 ? 1 : -1);
        };
        tr.append(el('td', cell));
      } else {
        const pair = readPair(judgments, criterionIds[i], criterionIds[j]);
        const cell = el('td', el('span', pair ? pair.text : '—'));
        if (pair) cell.setAttribute('aria-label', fmt('ahpMirrorLabel', { a: ahpName(i), b: ahpName(j), v: pair.text }));
        tr.append(cell);
      }
    }
    body.append(tr);
  }
  return table;
}

function ahpEditor([i, j]) {
  const a = ahpName(i), b = ahpName(j);
  const pair = readPair(judgments, criterionIds[i], criterionIds[j]);
  const versus = el('div', el('div', a), el('div', 'vs'), el('div', b));
  versus.className = 'ahp-versus';
  versus.children[0].className = versus.children[2].className = 'ahp-name';
  versus.children[1].className = 'ahp-vs';
  const rail = el('input');
  rail.type = 'range';
  rail.id = 'ahp-rail';
  rail.min = -8;
  rail.max = 8;
  rail.step = 1;
  rail.setAttribute('aria-label', fmt('ahpRail', { a, b }));
  const readout = el('p');
  readout.className = 'ahp-readout';
  readout.id = 'ahp-readout';
  const paint = value => {
    readout.replaceChildren();
    if (value === null) {
      readout.append(el('span', t('ahpUnfilled')), el('small', t('ahpUnfilledNote')));
    } else {
      readout.append(el('span', value === 1 ? t('ahpEqual') : value > 1
        ? fmt('ahpMoreA', { a, b, k: prettyRatio(value) })
        : fmt('ahpMoreB', { a, b, k: prettyRatio(1 / value) })));
      readout.append(el('small', `${fmt('ahpCellLabel', { a, b, v: prettyRatio(value) })} · ` +
        fmt('ahpMirrorLabel', { a: b, b: a, v: prettyRatio(1 / value) })));
    }
    rail.setAttribute('aria-valuetext', readout.firstChild.textContent);
  };
  const placed = ratioPosition(pair ? pair.value : null);
  rail.value = placed.position;
  if (pair && !placed.exact) rail.dataset.approx = 'true';
  // An unanswered pair must never look like a centred "equally important" answer.
  if (!pair) rail.dataset.unfilled = 'true';
  paint(pair ? pair.value : null);
  if (pair && !placed.exact) readout.append(el('small', t('ahpApprox')));
  rail.oninput = () => {
    delete rail.dataset.unfilled;
    paint(railCandidate(Number(rail.value)));
  };
  rail.onchange = () => {
    const value = railCandidate(Number(rail.value));
    commitPair(i, j, { value, text: prettyRatio(value) });
  };
  const sides = el('div', el('span', fmt('ahpSideA', { a })), el('span', fmt('ahpSideB', { b })));
  sides.className = 'ahp-sides';
  const ticks = el('div', el('span', '9 ··· 2'), el('span', '1'), el('span', '2 ··· 9'));
  ticks.className = 'ahp-ticks';
  const railBox = el('div', rail, sides, ticks);
  railBox.className = 'ahp-rail';
  const exact = el('input');
  exact.type = 'text';
  exact.id = 'ahp-exact';
  exact.inputMode = 'decimal';
  exact.autocomplete = 'off';
  exact.spellcheck = false;
  exact.value = ahpDraft?.text ?? pair?.text ?? '';
  const error = el('p');
  error.className = 'ahp-error';
  error.id = 'ahp-error';
  error.setAttribute('role', 'alert');
  exact.setAttribute('aria-describedby', 'ahp-readout ahp-error');
  const edit = () => {
    // Keep the live input (including its selection and composition) in place.
    const first = !ahpDraft;
    ahpDraft = { a: criterionIds[i], b: criterionIds[j], text: exact.value };
    if (first) {
      clearTimeout(ahpTimer);
      ahpTimer = null;
      diagnostics = null;
      invalidate();
      renderGrid();
    }
    showDraft();
  };
  exact.oninput = edit;
  const apply = () => {
    if (!ahpDraft) edit();
    submitDraft(false);
  };
  exact.onkeydown = event => {
    if (event.isComposing) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      apply();
    }
    if (event.key === 'Escape' && ahpDraft) undoDraft();
  };
  const label = el('label', t('ahpExact'));
  label.htmlFor = exact.id;
  const clearButton = button('ahp-clear-pair', t('ahpClearPair'), () => {
    if (ahpDraft) return undoDraft();
    clearPair(judgments, criterionIds[i], criterionIds[j]);
    afterJudgmentChange();
  });
  clearButton.disabled = !pair;
  const exactBox = el('div', label, exact, button('ahp-apply', t('ahpApply'), apply), clearButton, error);
  exactBox.className = 'ahp-exact';
  return [versus, railBox, readout, exactBox];
}

function showDraft() {
  $('ahp-readout').replaceChildren(el('span', t('ahpDraft')));
  $('ahp-fill').disabled = $('ahp-rail').disabled = true;
  const undo = $('ahp-clear-pair');
  undo.disabled = false;
  undo.textContent = undo.title = t('ahpUndo');
  undo.setAttribute('aria-label', undo.title);
  $('ahp-error').textContent = ahpDraft.error ? t(`ahpErr${ahpDraft.error}`) : '';
  if (ahpDraft.error) $('ahp-exact').setAttribute('aria-invalid', 'true');
  else $('ahp-exact').removeAttribute('aria-invalid');
}
function undoDraft() {
  ahpDraft = null;
  renderAhp('ahp-exact');
  if (judgmentProgress(judgments, criterionIds).complete) calculate();
}
function submitDraft(immediate) {
  const { a, b, text } = ahpDraft;
  const parsed = parseRatio(text);
  if (parsed.error) {
    ahpDraft.error = parsed.error;
    showDraft();
    $('ahp-exact').focus();
    return;
  }
  writePair(judgments, a, b, { value: parsed.value, text: text.trim() });
  ahpDraft = null;
  afterJudgmentChange(immediate);
}
function commitPair(i, j, entry) {
  writePair(judgments, criterionIds[i], criterionIds[j], entry);
  afterJudgmentChange();
}
function afterJudgmentChange(immediate = false) {
  // A judgment edit invalidates the diagnostics and any ranking at the same time.
  diagnostics = null;
  invalidate();
  renderAhp();
  if (immediate) calculate();
  else scheduleAhp();
}
function scheduleAhp() {
  clearTimeout(ahpTimer);
  if (ahpDraft || ahpBlocked()) return;
  const id = revision;
  ahpTimer = setTimeout(() => {
    ahpTimer = null;
    if (id === revision && op === 'ahp_topsis' && !ahpDraft) calculate();
  }, 180);
}

function renderNotes() {
  const critic = op === 'critic_topsis';
  const ahp = op === 'ahp_topsis';
  $('method-note').textContent = t(`${op}Note`);
  // Show the pinned-commit note once a CRITIC or AHP result is ready to export.
  $('output-note').hidden = !((ahp || critic) && result);
  if (ahp && result) $('output-note').textContent = t('ahpCodeNote').replace('{rev}', AHP_REV);
  else if (critic && result) $('output-note').textContent = t('criticCodeNote').replace('{rev}', CRITIC_REV);
  // The thumb bar repeats the headline only when the result is off screen; the
  // state pill already reports every other condition.
  const quick = $('quick-result');
  quick.replaceChildren();
  const leaders = result && order && state() === 'SUCCESS' ? order.filter(i => result.ranks[i] === 1) : [];
  quick.hidden = !leaders.length;
  if (leaders.length) {
    quick.append(el('span', t(leaders.length > 1 ? 'tied' : 'best')),
      el('strong', leaders.slice(0, 2).map(rowName).join(' / ') + (leaders.length > 2 ? '…' : '')));
    if (leaders.length === 1) quick.append(el('b', format(result.scores[order[0]])));
  }
}
function renderResults() {
  renderSummary();
  watchHeadline($('summary').firstElementChild);
}
function ahpEmptyText() {
  if (op !== 'ahp_topsis') return null;
  if (ahpBlocked()) return fmt('ahpSize', { n: m.cols.length });
  if (diagnostics?.status === 'Failed') return t('ahpRankBlocked');
  const progress = judgmentProgress(judgments, criterionIds);
  return progress.complete ? null : fmt('ahpIncomplete', { n: progress.total - progress.filled });
}
function renderSummary() {
  const summary = $('summary');
  summary.replaceChildren();
  renderNotes();
  $('research').hidden = $('reading').hidden = !result;
  $('operation').textContent = t(op);
  $('inspector').hidden = !result || op === 'normalize';
  if (!result) {
    pickerModel = null;
    for (const key of ['steps', 'interpretation', 'heatmap', 'heat-pages', 'heat-value', 'point-info', 'pick-row', 'pick-col']) $(key).replaceChildren();
    previewPoint(null);
    canvas.width = 0;
    canvas.onclick = canvas.onpointermove = canvas.onpointerleave = null;
    // Nothing to recalculate while the judgments are blocked, unanswered or inconsistent.
    const waiting = op === 'ahp_topsis' && (ahpBlocked() || diagnostics?.status === 'Failed' ||
      !judgmentProgress(judgments, criterionIds).complete);
    summary.append(el('p', ahpEmptyText() ?? t(state())), active() || waiting ? '' : t('retry'));
    $('details').replaceChildren();
    $('tabs').replaceChildren();
    $('detail-pages').replaceChildren();
    return;
  }
  research();
  if (order) {
    const leaders = order.filter(i => result.ranks[i] === 1);
    const names = leaders.slice(0, 3).map(rowName).join(' / ');
    summary.append(el('div', el('span', t(leaders.length > 1 ? 'tied' : 'best')),
      el('strong', names + (leaders.length > 3 ? ` +${leaders.length - 3}` : '')), leaders.length === 1 ? el('b', format(result.scores[order[0]])) : ''));
    const table = dataTable([t('rank'), t('alternative'), t('score')], indices('ranking', order.length).map(k => {
      const i = order[k], score = result.scores[i], rank = result.ranks[i];
      const pick = button(`rank-${i}`, rowName(i), () => select(i));
      const tr = el('tr', el('td', el('b', String(rank))), el('td', pick), el('td', el('div', bar(score), format(score))));
      tr.setAttribute('aria-pressed', i === row);
      pick.setAttribute('aria-pressed', i === row);
      tr.onclick = e => { if (!e.target.closest('button')) select(i); };
      Object.assign(tr.dataset, { row: i, rank, score });
      tr.style.setProperty('--score', `${score * 100}%`);
      return tr;
    }));
    table.id = 'ranking';
    summary.append(table, pager('ranking', order.length, renderResults));
  }
  if (result.weights) {
    const critic = op === 'critic_topsis';
    const ahp = op === 'ahp_topsis';
    summary.append(el('h3', ahp ? t('ahpWeightsTitle') : critic ? t('criticWeights') : t('weights')));
    if (critic || ahp) {
      const note = el('p', ahp ? t('ahpWeightsNote') : t('criticExplain'));
      note.className = 'note';
      summary.append(note);
    }
    for (const i of indices('weights', m.cols.length)) {
      const value = result.weights[i];
      const head = el('div', el('span', colName(i)), bar(value), el('b', `${(value * 100).toFixed(2)}%`));
      head.className = 'weight-head';
      const item = el('div', head);
      item.id = `weight-result-${i}`;
      item.dataset.weight = value;
      item.setAttribute('role', 'button');
      item.tabIndex = 0;
      item.setAttribute('aria-pressed', i === col);
      item.onclick = () => select(row, i);
      item.onkeydown = e => {
        if (['Enter', ' '].includes(e.key)) { e.preventDefault(); select(row, i); }
      };
      item.title = String(value);
      if (critic) {
        if (result.constant[i] === 1) item.classList.add('constant');
        item.append(el('small', `${t('sigma')} ${format(result.sigma[i])} · ${t('conflict')} ${format(result.conflict[i])} · ${t('information')} ${format(result.information[i])}`));
      }
      if (ahp) {
        // Raw AHP weight and TOPSIS effective weight are different quantities.
        if (result.constant[i] === 1) item.classList.add('constant');
        item.dataset.ahpWeight = result.ahp_weights[i];
        item.append(el('small', `${t('ahpRawWeight')} ${format(result.ahp_weights[i])}`));
        if (result.constant[i] === 1) item.append(el('small', t('ahpConstantNote')));
      }
      summary.append(item);
      if (!order) summary.append(el('small', `${t('entropy')}: ${format(result.entropy[i])}`));
    }
    if (critic && result.critic_weights.filter(w => w > 0).length === 1) {
      summary.append(el('small', t('singleActive')));
    }
    summary.append(pager('weights', m.cols.length, renderResults));
  } else {
    const preview = el('div');
    preview.className = 'scroll';
    const fields = indices('fields', m.cols.length);
    preview.append(dataTable([t('alternative'), ...fields.map(colName)], indices('data', m.rows.length).map(i =>
      el('tr', el('th', rowName(i)), ...fields.map(c => valueCell(result.normalized[i * m.cols.length + c]))))));
    summary.append(el('h3', t('normalized')), preview, pager('data', m.rows.length, renderResults),
      pager('fields', m.cols.length, renderResults), button('exact', t(full ? 'short' : 'full'), () => {
        full = !full;
        render();
      }));
    return;
  }
  renderDetails();
}
function renderDetails() {
  const critic = op === 'critic_topsis';
  const ahp = op === 'ahp_topsis';
  const tabs = ['normalized'];
  if (result.weights) tabs.push('weights');
  if (result.scores) tabs.push('distances', 'scores');
  $('tabs').replaceChildren(...tabs.map(key => {
    const label = key === 'weights' && critic ? t('criticDetail')
      : key === 'weights' && ahp ? t('ahpTabWeights')
      : key === 'weights' && result.entropy ? `${t('entropy')} / ${t(key)}` : t(key);
    const node = button(`tab-${key}`, label, () => {
      tab = key;
      page.data = page.fields = 0;
      renderDetails();
      $(`tab-${key}`).focus();
    });
    node.setAttribute('aria-pressed', key === tab);
    return node;
  }));
  const cols = m.cols.length, count = tab === 'weights' ? cols : m.rows.length;
  const fields = indices('fields', cols);
  const headers = {
    normalized: [t('alternative'), ...fields.map(colName)],
    weights: ahp
      ? [t('criterion'), t('direction'), t('constantColumn'), t('ahpRawWeight'), t('effectiveWeight')]
      : critic
      ? [t('criterion'), t('direction'), t('sigma'), t('conflict'), t('information'), t('criticWeight'), t('effectiveWeight')]
      : [t('criterion'), ...(result.entropy ? [t('entropy')] : []), t('weight')],
    distances: [t('alternative'), 'D+', 'D−'], scores: [t('alternative'), t('score'), t('rank')],
  };
  const rows = indices('data', count).map(i => {
    let values;
    if (tab === 'normalized') values = fields.map(c => result.normalized[i * cols + c]);
    if (tab === 'weights') values = ahp
      ? [result.ahp_weights[i], result.weights[i]]
      : critic
      ? [result.sigma[i], result.conflict[i], result.information[i], result.critic_weights[i], result.weights[i]]
      : [...(result.entropy ? [result.entropy[i]] : []), result.weights[i]];
    if (tab === 'distances') values = [result.d_plus[i], result.d_minus[i]];
    if (tab === 'scores') values = [result.scores[i]];
    const tr = el('tr', el('th', tab === 'weights' ? colName(i) : rowName(i)));
    if (tab === 'weights' && (critic || ahp)) tr.append(el('td', m.directions[i] ? t('cost') : t('benefit')));
    if (tab === 'weights' && ahp) tr.append(el('td', result.constant[i] ? t('ahpConstantYes') : t('ahpConstantNo')));
    tr.append(...values.map(valueCell));
    if (tab === 'scores') tr.append(el('td', String(result.ranks[i])));
    return tr;
  });
  $('details').replaceChildren(dataTable(headers[tab], rows));
  $('detail-pages').replaceChildren(pager('data', count, renderDetails), tab === 'normalized' ? pager('fields', cols, renderDetails) : '');
}
const canvas = $('distance').querySelector('canvas');
function previewPoint(index) {
  for (const tr of document.querySelectorAll('tr[data-row]')) {
    tr.classList.toggle('preview', Number(tr.dataset.row) === index);
  }
}
function paintMap() {
  if (result?.scores) drawMap(canvas, $('point-info'), { result, row, rowName, t, select, previewPoint, format });
}
new ResizeObserver(paintMap).observe(canvas);

function highlight() {
  for (const tr of $('grid').querySelectorAll('tr')) {
    tr.classList.toggle('selected', Number(tr.dataset.row) === row);
    for (const cell of tr.cells) {
      cell.classList.toggle('column', cell.cellIndex > 0 && page.cols * 5 + cell.cellIndex - 1 === col);
    }
  }
}
function locate() {
  page.heatRows = page.rows = Math.floor(row / 10);
  page.heatCols = page.cols = page.fields = Math.floor(col / 5);
  page.ranking = order ? Math.floor(order.indexOf(row) / 10) : 0;
  page.data = Math.floor((tab === 'weights' ? col : row) / 10);
  page.weights = Math.floor(col / 10);
}
function select(i, j = col) {
  const focus = document.activeElement.id;
  row = i;
  col = j;
  locate();
  renderGrid();
  renderResults();
  if (focus) $(focus)?.focus({ preventScroll: true });
  for (const cell of [$(`cell-${row}-${col}`), $(`heat-${row}-${col}`)]) {
    const box = cell.closest('.scroll');
    const left = cell.getBoundingClientRect().left - box.getBoundingClientRect().left;
    if (left < box.querySelector('th').offsetWidth || left + cell.offsetWidth > box.clientWidth) {
      box.scrollLeft += left + cell.offsetWidth - box.clientWidth + 10;
    }
  }
}
function heatmap() {
  const rows = indices('heatRows', m.rows.length), cols = indices('heatCols', m.cols.length);
  const palette = readPalette($('heatmap'));
  const range = list => `${list[0] + 1}–${list.at(-1) + 1}`;
  $('range').textContent = `${t('rows')} ${range(rows)} / ${m.rows.length} · ${t('cols')} ${range(cols)} / ${m.cols.length}`;
  const headers = cols.map(j => `${colName(j)} ${m.directions[j] ? '↓' : '↑'}`);
  const table = dataTable([t('alternative'), ...headers], rows.map(i => {
    const tr = el('tr', el('th', rowName(i)));
    tr.dataset.row = i;
    tr.classList.toggle('selected', row === i);
    for (const j of cols) {
      const value = result.normalized[i * m.cols.length + j];
      const cell = button(`heat-${i}-${j}`, `${rowName(i)} · ${colName(j)}: ${value}`, () => select(i, j), compact(value));
      Object.assign(cell.dataset, { row: i, col: j, value });
      cell.title = String(value);
      cell.setAttribute('aria-pressed', i === row && j === col);
      // Foreground follows the colour actually rendered for this value.
      const heat = heatCell(value, palette);
      cell.style.backgroundColor = heat.background;
      cell.style.color = heat.color;
      tr.append(el('td', cell));
    }
    return tr;
  }));
  if (cols.includes(col)) for (const tr of table.rows) tr.cells[cols.indexOf(col) + 1].classList.add('column');
  $('heatmap').replaceChildren(table);
  $('heat-pages').replaceChildren(pager('heatRows', m.rows.length, heatmap), pager('heatCols', m.cols.length, heatmap));
  $('heat-value').textContent = `${rowName(row)} · ${colName(col)}: ${result.normalized[row * m.cols.length + col]}`;
}
function research() {
  if (pickerModel !== m) {
    for (const [id, items, name] of [['pick-row', m.rows, rowName], ['pick-col', m.cols, colName]]) {
      options($(id), items.map((_, i) => [i, `${i + 1} · ${name(i)}`]), 0);
    }
    pickerModel = m;
  }
  $('pick-row').value = row;
  $('pick-col').value = col;
  $('distance').hidden = !result.scores;
  $('visual').classList.toggle('single', !result.scores);
  document.querySelector('.shortcuts a:last-child').hidden = !result.weights;
  canvas.setAttribute('aria-label', t('map'));
  renderAnalysis({ m, result, op, row, col, rowName, colName, zh, full });
  heatmap();
  paintMap();
}
$('pick-row').onchange = e => select(Number(e.target.value));
$('pick-col').onchange = e => select(row, Number(e.target.value));

function paintTheme() {
  document.documentElement.dataset.theme = theme;
  const next = theme === 'dark' ? 'light' : 'dark';
  $('theme').replaceChildren(icon(next));
  $('theme').setAttribute('aria-label', t(next));
  $('theme').title = t(next);
}
function render() {
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  $('home').href = 'https://snkh0111.github.io/BloodModel/' + (zh ? 'zh/' : '');
  document.querySelectorAll('[data-t]').forEach(node => {
    node.textContent = t(node.dataset.t);
    if (node.dataset.icon) node.prepend(icon(node.dataset.icon));
  });
  $('lang').textContent = zh ? 'English' : '简体中文';
  $('step-precision').textContent = $('precision').textContent = t(full ? 'short' : 'full');
  paintTheme();
  options($('method'), METHODS.map(key => [key, t(key)]), op);
  const choices = examples.map((_, i) => [i, t(i)]);
  if (example < 0) choices.unshift([-1, t('custom')]);
  options($('example'), choices, example);
  if (example < 0) $('example').options[0].disabled = true;
  $('ahp-fill').title = t('ahpFillTitle');
  renderGrid();
  renderAhp();
  setState(state(), failure);
}
$('method').onchange = e => {
  change(() => {
    op = e.target.value;
    clearTimeout(ahpTimer);
    ahpTimer = null;
  });
  renderAhp();
  if (op === 'ahp_topsis') scheduleAhp();
};
function resetSelection() {
  row = col = 0;
  delete $('steps').dataset.current;
}
function replaceMatrix(matrix, imported = true) {
  m = matrix;
  defaultNames = [];
  example = -1;
  edited.clear();
  page.rows = page.cols = 0;
  resetSelection();
  // Wholesale replacement never reuses old judgments: identities are minted again.
  adoptCriteria(matrix.cols.length);
  $('notice').hidden = !imported;
  invalidate();
  render();
}
$('excel').onclick = () => openImport({ zh, onReplace: replaceMatrix });
$('new').onclick = () => {
  if (confirm(t('replaceData'))) replaceMatrix(resize({ rows: [], cols: [], directions: [], weights: [], values: [] }, 3, 2), false);
};
$('example').onchange = e => {
  if (!confirm(t('replaceData'))) { e.target.value = example; return; }
  load(Number(e.target.value));
  invalidate();
  render();
};
$('reset').onclick = () => {
  if (!confirm(t('replaceData'))) return;
  op = 'entropy_topsis';
  load(0);
  invalidate();
  render();
};
$('clear').onclick = () => {
  if (confirm(t('clearData'))) change(() => m.values.forEach(values => values.fill('')));
};
$('add-row').onclick = () => change(() => {
  m = resize(m, m.rows.length + 1, m.cols.length);
  page.rows = Math.floor((m.rows.length - 1) / 10);
});
$('add-col').onclick = () => {
  change(() => {
    m = resize(m, m.rows.length, m.cols.length + 1);
    criterionIds.push(nextCriterionId++);
    diagnostics = null;
    page.cols = Math.floor((m.cols.length - 1) / 5);
  });
  renderAhp();
  if (op === 'ahp_topsis' && judgmentProgress(judgments, criterionIds).complete) scheduleAhp();
};
$('ahp-mode-pairs').onclick = () => { ahpMode = 'pairs'; renderAhp('ahp-mode-pairs'); };
$('ahp-mode-matrix').onclick = () => { ahpMode = 'matrix'; renderAhp('ahp-mode-matrix'); };
$('ahp-fill').onclick = () => { fillEqual(judgments, criterionIds); afterJudgmentChange(); };
$('ahp-clear').onclick = () => {
  if (!confirm(t('ahpClearConfirm'))) return;
  judgments = createJudgments();
  ahpDraft = null;
  afterJudgmentChange();
};
$('calculate').onclick = () => op === 'ahp_topsis' && ahpDraft ? submitDraft(true) : calculate();
$('cancel').onclick = () => invalidate('CANCELLED');
$('step-precision').onclick = $('precision').onclick = () => { full = !full; render(); };
$('lang').onclick = () => {
  zh = !zh;
  pickerModel = null;
  m.cols = m.cols.map((name, i) => defaultNames[i] ? t(defaultNames[i]) : name);
  render();
};
$('theme').onclick = () => {
  theme = theme === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('bm-color-scheme', theme); } catch { /* Session-only theme. */ }
  paintTheme();
  // Heat cells carry computed colours, so the palette has to be rebuilt.
  if (result) research(); else paintMap();
};
window.addEventListener('pagehide', () => {
  if (active()) invalidate('CANCELLED');
  client?.dispose();
  client = null;
});
load(0);
render();
calculate(true);
