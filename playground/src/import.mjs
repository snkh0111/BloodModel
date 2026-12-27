import { numeric, resize } from './model.mjs';
import { strings } from './strings.mjs';

const maxText = 8 * 1024 * 1024;

function fail(kind, row = null, col = null) {
  throw Object.assign(new Error(kind), { kind, row, col });
}

// Error coordinates refer to the original TSV, including any labels.
export function parseImport(text, { headers = false, names = false } = {}) {
  if (typeof text !== 'string' || text.length > maxText) fail('SIZE');
  const top = headers ? 1 : 0;
  const left = names ? 1 : 0;
  // Bound splitting even for input consisting entirely of separators. Keep one
  // extra row/field so resize can reject overflow instead of truncating it.
  const lines = text.replace(/\r?\n$/, '').split(/\r?\n/, 10001 + top);
  const width = lines[0].split('\t', 513 + left).length;
  const m = resize({ rows: [], cols: [], values: [], directions: [], weights: [] },
    lines.length - top, width - left);
  for (const [r, line] of lines.entries()) {
    const fields = line.split('\t', width + 1);
    if (fields.length !== width) fail('SIZE', r, Math.min(width, fields.length));
    for (const [c, token] of fields.entries()) {
      if (token.includes('"') || token.includes('\r')) fail('QUOTED', r, c);
      if (r < top) {
        if (c >= left) m.cols[c - left] = token;
      } else if (c < left) {
        m.rows[r - top] = token;
      } else {
        if (!token.trim()) fail('EMPTY', r, c);
        if (numeric(token) === null) fail('NUMBER', r, c);
        m.values[r - top][c - left] = token;
      }
    }
  }
  return m;
}

function element(tag, id, ...children) {
  const node = document.createElement(tag);
  if (id) node.id = id;
  node.append(...children);
  return node;
}

function preview(m, t) {
  const table = element('table');
  const short = s => s.length > 48 ? `${s.slice(0, 48)}…` : s;
  const cols = m.cols.slice(0, 4).map((name, i) =>
    element('th', '', short(name) || `${t('criterion')} ${i + 1}`));
  table.append(element('tr', '', element('th', '', t('alternative')), ...cols));
  for (const [i, name] of m.rows.slice(0, 4).entries()) {
    const cells = m.values[i].slice(0, 4).map(value => element('td', '', short(value)));
    table.append(element('tr', '', element('th', '', short(name) || String(i + 1)), ...cells));
  }
  return table;
}

export function openImport({ zh, text = '', onReplace, onPartial }) {
  const local = (en, cn) => zh ? cn : en;
  const t = key => strings[key][zh ? 1 : 0];
  const dialog = element('dialog', 'import-dialog');
  dialog.setAttribute('aria-labelledby', 'import-title');
  const title = element('h2', 'import-title', local('Import a table', '整表导入'));
  const input = element('textarea', 'import-text');
  input.rows = 6;
  input.autofocus = true;
  input.spellcheck = false;
  const label = element('label', '', local('Paste tab-separated cells from Excel', '粘贴 Excel 单元格（制表符分隔）'));
  label.htmlFor = input.id;
  const options = element('div');
  options.className = 'tools';
  function checkbox(id, caption) {
    const box = element('input', id);
    box.type = 'checkbox';
    options.append(element('label', '', box, caption));
    return box;
  }
  const headers = checkbox('headers', local('First row: criterion names', '首行为指标名'));
  const names = checkbox('names', local('First column: option names', '首列为方案名'));
  const status = element('p', 'import-status');
  status.setAttribute('role', 'status');
  input.setAttribute('aria-describedby', status.id);
  const sample = element('div', 'import-preview');
  sample.className = 'scroll';
  const warning = element('p', '', local(
    'Replacing the entire matrix resets every criterion to Benefit (maximize) and every manual weight to 1. Check the directions after import.',
    '替换整个矩阵会将所有指标重置为效益型（越大越好），手动权重均为 1。导入后请检查指标方向。'));
  const actions = element('div');
  actions.className = 'actions';
  const dismiss = element('button', 'dismiss', t('cancel'));
  const replace = element('button', 'replace', local('Replace entire matrix', '替换整个矩阵'));
  const partial = element('button', 'partial', local('Paste into selected cells', '粘贴到选中单元格'));
  actions.append(dismiss);
  if (onPartial) actions.append(partial);
  actions.append(replace);
  dialog.append(title, label, input, options, status, sample, warning, actions);

  let matrix;
  function update(oversized = false) {
    matrix = null;
    sample.replaceChildren();
    sample.hidden = true;
    replace.disabled = true;
    partial.disabled = oversized || !input.value || input.value.length > maxText || headers.checked || names.checked;
    if (!oversized && !input.value) {
      status.textContent = local('Paste at least two rows to preview.', '请粘贴至少两行数据以预览。');
      return;
    }
    try {
      if (oversized) fail('SIZE');
      matrix = parseImport(input.value, { headers: headers.checked, names: names.checked });
    } catch (error) {
      if (!error.kind) throw error;
      const position = error.row === null ? '' : `${t('rows')} ${error.row + 1}, ${t('cols')} ${error.col + 1}: `;
      status.textContent = position + t(error.kind);
      return;
    }
    const rows = matrix.rows.length;
    const cols = matrix.cols.length;
    status.textContent = `${rows} × ${cols} · ${rows * cols} ${local('cells', '格')} · ` +
      local('Preview (up to 4 × 4)', '预览（最多 4 × 4）');
    sample.append(preview(matrix, t));
    sample.hidden = false;
    replace.disabled = false;
  }
  input.onpaste = event => {
    const incoming = event.clipboardData?.getData('text/plain');
    if (incoming && incoming.length + input.value.length - (input.selectionEnd - input.selectionStart) > maxText) {
      event.preventDefault();
      update(true);
    }
  };
  input.oninput = headers.onchange = names.onchange = () => update();
  dismiss.onclick = () => dialog.close();
  replace.onclick = () => {
    if (!matrix) return;
    dialog.close();
    onReplace(matrix);
  };
  partial.onclick = () => {
    dialog.close();
    onPartial(input.value);
  };
  dialog.onclose = () => dialog.remove();
  // Do not put oversized clipboard contents into the DOM or silently truncate.
  if (text.length <= maxText) input.value = text;
  update(text.length > maxText);
  document.body.append(dialog);
  dialog.showModal();
}
