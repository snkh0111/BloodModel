import { tableIds, csv, tsv } from './export.mjs';
import { AHP_REV, CRITIC_REV, generate, MAX_CELLS } from './generate.mjs';

const $ = id => document.getElementById(id);

function download(name, text, type = 'text/plain') {
  const link = document.createElement('a');
  const url = URL.createObjectURL(new Blob([text], { type: `${type};charset=utf-8` }));
  link.href = url;
  link.download = name;
  try { link.click(); } finally {
    // Let the browser consume the URL before releasing the backing data.
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
}

export function setupOutput(t) {
  const dialog = $('output'), table = $('table-kind'), fallback = $('copy-fallback');
  const files = { 'show-main': 'main.blood', 'show-package': 'package.blood', 'show-readme': 'README.md' };
  let current, program, file, revision = 0;
  // A stale snapshot, a closed dialog or a failed run never leaves a download
  // target behind: both handlers require the live dialog and its own payload.
  const live = () => Boolean(current) && dialog.open;
  const filename = () => `bloodmodel-${current.input.op}-${table.value}.csv`;

  function resetCopy() {
    revision++;
    fallback.hidden = true;
    fallback.value = $('copy-status').textContent = '';
  }
  async function copy(text) {
    resetCopy();
    const id = revision;
    try {
      await navigator.clipboard.writeText(text);
      if (id === revision) $('copy-status').textContent = t('copied');
    } catch {
      if (id !== revision) return;
      $('copy-status').textContent = t('copyManually');
      fallback.value = text;
      fallback.hidden = false;
      fallback.focus();
      fallback.select();
    }
  }
  function selectFile(key) {
    resetCopy();
    file = files[key];
    for (const id of Object.keys(files)) $(id).setAttribute('aria-pressed', String(id === key));
    $('source').textContent = program[file];
    $('source').scrollTo(0, 0);
    $('download-code').textContent = `${t('saveFile')} ${file}`;
  }
  function open(code) {
    if (!current || (current.input.op === 'ahp_topsis' && current.result.status === 'Failed')) return;
    const { input, version, compiler, abi } = current;
    const critic = input.op === 'critic_topsis';
    const ahp = input.op === 'ahp_topsis';
    const limited = code && input.rows * input.cols > MAX_CELLS;
    $('output-title').textContent = t(code ? 'generateCode' : 'exportResults');
    const model = ahp ? `commit ${AHP_REV.slice(0, 12)}` : critic ? `commit ${CRITIC_REV.slice(0, 12)}` : `v${version}`;
    $('scope').textContent = `${t(input.op)} · ${input.rows} ${t('rows')} × ${input.cols} ${t('cols')} · BloodModel ${model} / Blood ${compiler} / ABI ${abi}`;
    $('table-panel').hidden = code;
    $('code-panel').hidden = !code || limited;
    $('code-limit').hidden = !limited;
    if (limited) {
      $('code-limit').textContent = t('limitNote').replace('{n}', MAX_CELLS);
    } else if (code) {
      program = generate(current);
      selectFile('show-main');
    } else {
      const ids = tableIds(current);
      const label = id => {
        if (id !== 'weights') return `${id}Table`;
        if (ahp) return 'ahpTable';
        if (current.result.entropy) return 'entropyTable';
        return critic ? 'criticTable' : 'weightsTable';
      };
      table.replaceChildren(...ids.map(id => new Option(t(label(id)), id)));
      table.value = ids.at(-1);
      table.onchange();
    }
    dialog.showModal();
    dialog.scrollTop = 0;
  }
  $('export-results').onclick = () => open(false);
  $('generate-code').onclick = () => open(true);
  $('close-output').onclick = () => dialog.close();
  dialog.onclose = () => {
    if (dialog.open) return;
    resetCopy();
    program = null;
    $('source').textContent = '';
  };
  table.onchange = () => {
    resetCopy();
    $('filename').textContent = current && table.value ? filename() : '';
  };
  for (const key of Object.keys(files)) $(key).onclick = () => selectFile(key);
  $('download-csv').onclick = () => {
    if (!live() || !table.value) return;
    download(filename(), csv(current, table.value), 'text/csv');
  };
  $('copy-table').onclick = () => {
    if (!live() || !table.value) return;
    copy(tsv(current, table.value));
  };
  $('download-code').onclick = () => {
    if (!live() || !program || !file) return;
    download(file, program[file]);
  };
  $('copy-code').onclick = () => {
    if (!live() || !program || !file) return;
    copy(program[file]);
  };
  return snapshot => {
    if (snapshot !== current && dialog.open) dialog.close();
    current = snapshot;
    const blocked = !current || (current.input.op === 'ahp_topsis' && current.result.status === 'Failed');
    $('export-results').disabled = $('generate-code').disabled = blocked;
  };
}
