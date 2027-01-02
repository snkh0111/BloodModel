// CRITIC and AHP have their own complete tables rather than borrowing the generic
// weights table. Other methods keep their original tables.
export function tableIds({ input, result }) {
  if (input.op === 'ahp_topsis' && result.status === 'Failed') return [];
  const ids = ['original'];
  if (input.op === 'ahp_topsis' && input.judgment) ids.push('judgment');
  if (result.normalized) ids.push('normalized');
  if (input.op === 'critic_topsis') {
    if (result.critic_weights) ids.push('weights');
  } else if (input.op === 'ahp_topsis') {
    if (result.ahp_weights && result.weights) ids.push('weights');
  } else if (result.weights) ids.push('weights');
  if (input.op === 'ahp_topsis' && result.status !== undefined) ids.push('diagnostics');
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
  if (id === 'judgment') {
    const judgment = input.judgment;
    if (!judgment || !Number.isInteger(judgment.size) || judgment.size !== input.cols ||
        judgment.size < 1 || judgment.size > 15 ||
        !Array.isArray(judgment.values) || judgment.values.length !== judgment.size * judgment.size) {
      throw new RangeError('Incomplete AHP judgment matrix');
    }
    const size = judgment.size;
    yield ['RowIndex', 'RowCriterion (row vs column)', ...criteria.map((name, j) => `${name} [Col ${j + 1}]`)];
    for (let i = 0; i < size; i++) {
      yield [i + 1, criteria[i], ...judgment.values.slice(i * size, (i + 1) * size)];
    }
    return;
  }
  if (id === 'diagnostics') {
    const { status, lambda_max: lambdaMax, iterations, residual,
      consistency_index: consistencyIndex, consistency_ratio: consistencyRatio } = result;
    if (status !== 'Passed' && status !== 'NotApplicable') {
      throw new RangeError('Unavailable AHP diagnostics status');
    }
    if (!Number.isSafeInteger(iterations) || iterations < 1) {
      throw new RangeError('Invalid AHP iteration count');
    }
    if (status === 'NotApplicable') {
      if (consistencyRatio !== null) throw new RangeError('Low-order AHP consistency ratio must be null');
    } else if (typeof consistencyRatio !== 'number' || !Number.isFinite(consistencyRatio)) {
      throw new RangeError('Missing AHP consistency ratio');
    }
    yield ['CriteriaCount', 'LambdaMax', 'Iterations', 'Residual', 'ConsistencyIndex', 'ConsistencyRatio', 'Status'];
    yield [input.cols, lambdaMax, iterations, residual, consistencyIndex,
      consistencyRatio === null ? '' : consistencyRatio, status];
    return;
  }
  if (id === 'weights' && input.op === 'ahp_topsis') {
    const { constant, ahp_weights: ahpWeights, weights: effective } = result;
    for (const list of [constant, ahpWeights, effective]) {
      if (!Array.isArray(list) || list.length !== input.cols) throw new RangeError('Incomplete AHP weight table');
    }
    yield ['CriterionIndex', 'Criterion', 'Direction', 'Constant', 'AhpWeight', 'EffectiveWeight'];
    for (let j = 0; j < input.cols; j++) {
      if (constant[j] !== 0 && constant[j] !== 1) throw new RangeError('Invalid constant column mask');
      yield [j + 1, criteria[j], direction(j), constant[j], ahpWeights[j], effective[j]];
    }
    return;
  }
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
