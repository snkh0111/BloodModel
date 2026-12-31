// CRITIC has its own complete weight table, so it replaces the generic weights
// table rather than borrowing it. Other methods keep their original tables.
export function tableIds({ input, result }) {
  const ids = ['original'];
  if (result.normalized) ids.push('normalized');
  if (input.op === 'critic_topsis') {
    if (result.critic_weights) ids.push('weights');
  } else if (result.weights) ids.push('weights');
  if (result.d_plus && result.d_minus) {
    ids.push('distances');
    if (result.scores && result.ranks) ids.push('ranking');
  }
  return ids;
}

// Keep the original 1-based indices even for ties and duplicate labels.
function* rows(snapshot, id) {
  if (!tableIds(snapshot).includes(id)) throw new RangeError('Unavailable export table');
  const { input, result, alternatives, criteria } = snapshot;
  const direction = j => input.directions[j] === 0 ? 'Benefit' : 'Cost';
  if (id === 'weights' && input.op === 'critic_topsis') {
    const { constant, sigma, conflict, information, critic_weights: critic, weights: effective } = result;
    for (const list of [constant, sigma, conflict, information, critic, effective]) {
      if (!Array.isArray(list) || list.length !== input.cols) throw new RangeError('Incomplete CRITIC weight table');
    }
    yield ['CriterionIndex', 'Criterion', 'Direction', 'Constant', 'Sigma', 'Conflict', 'Information',
      'CriticWeight', 'EffectiveWeight'];
    for (let j = 0; j < input.cols; j++) {
      yield [j + 1, criteria[j], direction(j), constant[j], sigma[j], conflict[j], information[j],
        critic[j], effective[j]];
    }
    return;
  }
  if (id === 'weights') {
    const { entropy, weights } = result;
    yield ['CriterionIndex', 'Criterion', 'Direction', ...(entropy ? ['Entropy'] : []),
      ...(input.weights ? ['ManualWeight'] : []), 'EffectiveWeight'];
    for (let j = 0; j < input.cols; j++) {
      yield [j + 1, criteria[j], direction(j), ...(entropy ? [entropy[j]] : []),
        ...(input.weights ? [input.weights[j]] : []), weights[j]];
    }
    return;
  }
  const header = ['OriginalRow', 'Alternative'];
  if (id === 'original' || id === 'normalized') {
    const values = id === 'original' ? input.values : result.normalized;
    yield [...header, ...criteria.map((name, j) => `${name} [${direction(j)}]`)];
    for (let i = 0; i < input.rows; i++) {
      yield [i + 1, alternatives[i], ...values.slice(i * input.cols, (i + 1) * input.cols)];
    }
  } else {
    const ranking = id === 'ranking';
    yield [...header, 'DPlus', 'DMinus', ...(ranking ? ['Score', 'Rank'] : [])];
    for (let i = 0; i < input.rows; i++) {
      yield [i + 1, alternatives[i], result.d_plus[i], result.d_minus[i],
        ...(ranking ? [result.scores[i], result.ranks[i]] : [])];
    }
  }
}

// CSV quoting alone does not prevent spreadsheet formulas. Guard text only,
// including operators hidden behind whitespace or invisible format characters.
const unsafe = /^[\s\p{Cf}]*[=+@\-＝＋＠－\p{Cc}]/u;

function field(value, clipboard) {
  if (typeof value !== 'string') {
    if (!Number.isFinite(value)) throw new TypeError('Expected a finite number');
    return Object.is(value, -0) ? '-0' : String(value);
  }
  const text = unsafe.test(value) ? "'" + value : value;
  if (clipboard) {
    // Plain-text paste has no universal quoting rules: keep one cell per label.
    return text.replace(/[\t\r\n\u2028\u2029]/g, ' ').replaceAll('"', '＂');
  }
  return /[",\r\n\t]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}

export function csv(snapshot, id) {
  return '\uFEFF' + Array.from(rows(snapshot, id), row => row.map(v => field(v, false)).join(',')).join('\r\n');
}

export function tsv(snapshot, id) {
  return Array.from(rows(snapshot, id), row => row.map(v => field(v, true)).join('\t')).join('\n');
}
