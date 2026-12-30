import { tableIds, csv, tsv } from './export.mjs';
import { generate, MAX_CELLS } from './generate.mjs';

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
    if (!current) return;
    const { input, version, compiler, abi } = current;
    // v0.2.0 has no mcdm.critic_topsis, so a generated project could not
    // reproduce a CRITIC run. Refuse instead of emitting entropy-shaped code.
    const critic = input.op === 'critic_topsis';
    if (code && critic) return;
    const limited = code && input.rows * input.cols > MAX_CELLS;
    $('output-title').textContent = t(code ? 'generateCode' : 'exportResults');
    $('scope').textContent = `${t(input.op)} · ${input.rows} ${t('rows')} × ${input.cols} ${t('cols')} · BloodModel v${version} / Blood ${compiler} / ABI ${abi}`;
    $('table-panel').hidden = code;
    $('critic-note').hidden = code || !critic;
    if (!code && critic) $('critic-note').textContent = t('criticExportNote');
    $('code-panel').hidden = !code || limited;
    $('code-limit').hidden = !limited;
    if (limited) {
      $('code-limit').textContent = t('limitNote').replace('{n}', MAX_CELLS);
    } else if (code) {
      program = generate(current);
      selectFile('show-main');
    } else {
      const ids = tableIds(current);
      table.replaceChildren(...ids.map(id => new Option(
        t(id === 'weights' && current.result.entropy ? 'entropyTable' : `${id}Table`), id)));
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
    $('filename').textContent = filename();
  };
  for (const key of Object.keys(files)) $(key).onclick = () => selectFile(key);
  $('download-csv').onclick = () => download(filename(), csv(current, table.value), 'text/csv');
  $('copy-table').onclick = () => copy(tsv(current, table.value));
  $('download-code').onclick = () => download(file, program[file]);
  $('copy-code').onclick = () => copy(program[file]);
  return snapshot => {
    if (snapshot !== current && dialog.open) dialog.close();
    current = snapshot;
    const critic = current?.input.op === 'critic_topsis';
    $('export-results').disabled = !current;
    $('generate-code').disabled = !current || critic;
  };
}
