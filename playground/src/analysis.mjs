// The SDK owns all model outputs. Only inspect selected inputs and summarize
// returned vectors here; never reconstruct a weight, score or rank from the UI.
function el(tag, ...content) {
  const node = document.createElement(tag);
  node.append(...content);
  return node;
}

// Ledger rows pair a label with one piece of content so formulas, substitutions
// and returned values line up in the same column instead of running together.
const tagOf = node => (node?.tagName || node?.tag || '').toLowerCase();
function ledger(label, node) {
  const tag = el('span', label);
  tag.className = 'ledger-label';
  const row = el('div', tag, node);
  row.className = 'ledger-row';
  return row;
}

// Native MathML keeps the notation selectable and accessible without a CDN.
function math(tag, ...parts) {
  const node = document.createElementNS('http://www.w3.org/1998/Math/MathML', tag);
  node.append(...parts);
  return node;
}
const sym = s => math('mi', s);
const opSign = s => math('mo', s);
const group = (...parts) => math('mrow', ...parts);
const sub = (s, i) => math('msub', sym(s), sym(i));
const ideal = sign => math('msubsup', sym('z'), sym('j'), opSign(sign));
const dist = sign => math('msubsup', sym('D'), sym('i'), opSign(sign));
const fraction = (a, b) => math('mfrac', a, b);
const sum = (i, end) => math('munderover', opSign('∑'), group(sym(i), opSign('='), math('mn', '1')), sym(end));
const sumExcept = (i, end) => math('munderover', opSign('∑'), group(sym(i), opSign('≠'), sym('j')), sym(end));
const difference = (a, b) => group(a, opSign('−'), b);
// mover needs both a base and an overscript; a lone macron keeps it valid everywhere.
const overbar = base => {
  const node = math('mover', base, opSign('¯'));
  node.setAttribute('accent', 'true');
  return node;
};
const over = (s, i) => math('msub', overbar(sym(s)), sym(i));
function equation(left, ...right) {
  const formula = math('math', left, opSign('='), ...right);
  formula.setAttribute('display', 'block');
  const box = el('div', formula);
  box.className = 'equation';
  box.tabIndex = 0;
  return box;
}
function distance(sign) {
  const delta = sign === '+' ? difference(ideal(sign), sub('z', 'ij')) : difference(sub('z', 'ij'), ideal(sign));
  const gap = group(opSign('['), sub('w', 'j'), opSign('('), delta, opSign(')'), opSign(']'));
  return equation(dist(sign), math('msqrt', sum('j', 'm'), math('msup', gap, math('mn', '2'))));
}

function display(value, full) {
  if (full || !Number.isFinite(value)) return Number.isFinite(value) ? String(value) : '—';
  const rounded = value.toFixed(6);
  // Do not turn tiny nonzero operands into a zero denominator or hide a near-unit entropy.
  return Number(rounded) !== value && [0, 1, -1].includes(Number(rounded)) ? String(value) : rounded;
}

export function renderAnalysis({ m, result, op, row, col, rowName, colName, zh, full }) {
  const steps = document.getElementById('steps');
  const interpretation = document.getElementById('interpretation');
  if (!result) {
    steps.replaceChildren();
    interpretation.replaceChildren();
    return;
  }
  const t = (en, cn) => zh ? cn : en;
  const f = x => display(x, full);
  const n = m.rows.length, width = m.cols.length;
  const name = rowName(row), criterion = colName(col);
  const cost = m.directions[col] === 1;
  const direction = cost ? t('Cost · lower is better', '成本型 · 越小越好') : t('Benefit · higher is better', '效益型 · 越大越好');
  const { normalized, entropy, weights, d_plus, d_minus, scores, ranks } = result;
  const { sigma, conflict, information, critic_weights: criticWeights, constant: constantMask } = result;
  const { ahp_weights: ahpWeights, lambda_max: lambdaMax, iterations, residual,
    consistency_index: consistencyIndex, consistency_ratio: consistencyRatio, status } = result;
  const z = normalized[row * width + col];
  const x = Number(m.values[row][col]);
  let lo = x, hi = x;
  for (const values of m.values) {
    const value = Number(values[col]);
    if (value < lo) lo = value;
    if (value > hi) hi = value;
  }
  const constant = lo === hi;
  const manual = op === 'topsis';
  const selected = `${name} · ${criterion}`;
  const p = text => el('p', text);
  // Formulas and prose explain the method; examples and SDK values describe the
  // selected cell. The two read side by side instead of interleaving.
  const kindOf = node => node.className === 'equation' ? 'formula'
    : tagOf(node.children?.[0]) === 'strong' ? 'case'
    : tagOf(node.children?.[0]) === 'b' ? 'returned' : 'prose';
  const title = text => {
    const node = el('p', text);
    node.className = 'pane-title';
    return node;
  };
  const example = text => el('div', el('strong', text));
  const output = text => el('p', el('b', `Blood WASM · ${text}`));
  const rowStats = () => `D⁺ ≈ ${f(d_plus[row])} · D⁻ ≈ ${f(d_minus[row])} · C ≈ ${f(scores[row])} · ${t('Rank', '排名')} ${ranks[row]}`;

  function standardization() {
    const bounds = `x = ${f(x)} · min = ${f(lo)} · max = ${f(hi)}`;
    const body = [p(t('Min–max normalization puts all criteria on a 0–1 scale. A larger z is better in either direction.',
      '极差标准化把各指标统一到 0–1 范围，两种方向都以 z 越大越好。'))];
    for (const isCost of [false, true]) {
      const min = () => sub('a', 'j'), max = () => sub('b', 'j');
      body.push(equation(group(math('mtext', isCost ? t('Cost: ', '成本型：') : t('Benefit: ', '效益型：')), sub('z', 'ij')),
        fraction(isCost ? difference(max(), sub('x', 'ij')) : difference(sub('x', 'ij'), min()), difference(max(), min()))));
    }
    body.push(p(t('x is the raw value; a and b are the column minimum and maximum. The fractions apply only if b > a.',
      'x 为原始值，a、b 是该列最小值和最大值。分式仅适用于 b > a。')),
    example(`${selected} · ${direction}`), p(bounds));
    if (constant) {
      body.push(p(t('Constant column: a = b. Blood assigns z = 0 without division. It cannot distinguish alternatives.',
        '常量列：a = b，不做除法，直接置 z = 0，不能区分方案。')));
    } else {
      const operand = v => v < 0 ? `(${f(v)})` : f(v);
      const raw = operand(x), a = operand(lo), b = operand(hi);
      const extreme = [lo, hi, x].some(v => Math.abs(v) > 1e150 || (v !== 0 && Math.abs(v) < 1e-150));
      if (extreme) {
        body.push(p(t('Extreme scale: use the symbolic fraction above and the returned value below.',
          '数值量级极端，请对照上方符号公式与下方实际返回值。')));
      } else if (a !== b && (x === lo || raw !== a) && (x === hi || raw !== b)) {
        body.push(example(`z ≈ (${cost ? `${b} − ${raw}` : `${raw} − ${a}`}) / (${b} − ${a}) ≈ ${f(z)}`));
      } else {
        body.push(p(t('Rounded inputs coincide. Use full precision to inspect the range.', '舍入后输入重合，请切换完整精度查看极差。')));
      }
    }
    body.push(output(`z ≈ ${f(z)}`), p(t('If every column is constant, there is no variation to evaluate (NoVariation).',
      '若所有列均为常量，则没有差异可供评价（NoVariation）。')));
    return body;
  }

  function entropyStep() {
    const body = [p(t('For a varying criterion, p is each alternative’s share of the normalized column. More uniform shares mean higher entropy e and less information utility d.',
      '对非常量指标，p 是各方案在标准化列中的占比。占比越均匀，信息熵 e 越高，差异系数 d 越小。')),
    equation(sub('p', 'ij'), fraction(sub('z', 'ij'), group(sum('k', 'n'), sub('z', 'kj')))),
    equation(sub('e', 'j'), opSign('−'), fraction(group(sum('i', 'n'), sub('p', 'ij'), sym('ln'), sub('p', 'ij')), group(sym('ln'), sym('n')))),
    equation(sub('d', 'j'), difference(math('mn', '1'), sub('e', 'j'))),
    equation(sub('w', 'j'), fraction(sub('d', 'j'), group(sum('k', 'm'), sub('d', 'k')))),
    p(t('Zero shares contribute 0 (0 ln 0 = 0). Blood computes divergence directly to avoid cancellation near e = 1. For d > 0.5 it sums entropy directly. Rounded entropy cannot recover the weight.',
      '零占比的贡献按 0 ln 0 = 0 处理。Blood 直接计算散度，避免熵接近 1 时相消；d > 0.5 时直接求和计算熵。不能从舍入后的熵倒推权重。')),
    example(selected)];
    if (constant) {
      body.push(p(t('Constant column: skip proportions; e = 1, d = 0, w = 0.', '常量列跳过占比计算，e = 1，d = 0，w = 0。')));
    } else {
      // Show the operands, not a second JS reduction of the normalized column.
      const terms = Array.from({ length: Math.min(n, 5) }, (_, i) => f(normalized[i * width + col]));
      if (n > 5) terms.splice(4, 1, '…', f(normalized[(n - 1) * width + col]));
      body.push(example(`p ≈ ${f(z)} / (${terms.join(' + ')})`),
        p(t('Only a substitution: p and d are not returned by the SDK.', '这里只展示公式代入；SDK 不返回 p 和 d。')));
    }
    body.push(output(`e ≈ ${f(entropy[col])} · w ≈ ${f(weights[col])}`));
    return body;
  }

  function criticStep() {
    const flat = constantMask?.[col] === 1;
    const body = [p(t('CRITIC reads two quantities from the normalized matrix: contrast σ, the population standard deviation of a criterion column, and conflict, the sum of (1 − r) against every other varying criterion. Information is their product, and a criterion’s weight is its share of total information.',
      'CRITIC 从标准化矩阵读取两个量：对比强度 σ（该指标列的总体标准差），以及冲突度（它与其它非常量指标的 1 − r 之和）。信息量是两者之积，权重就是该指标信息量占总量的比例。')),
    equation(sub('σ', 'j'), math('msqrt', fraction(group(sum('i', 'n'), math('msup', difference(sub('z', 'ij'), over('z', 'j')), math('mn', '2'))), math('mn', 'n')))),
    equation(sub('c', 'j'), group(sumExcept('k', 'm'), group(math('mn', '1'), opSign('−'), sub('r', 'jk')))),
    equation(sub('C', 'j'), group(sub('σ', 'j'), opSign('×'), sub('c', 'j'))),
    equation(sub('w', 'j'), fraction(sub('C', 'j'), group(sum('k', 'm'), sub('C', 'k')))),
    p(t('σ is taken after normalization, so it is unitless and is not the standard deviation of the raw column. A criterion that repeats another one exactly has r = 1 and adds no conflict; a criterion that moves opposite to another has r = −1 and adds 2. The correlation itself is not returned by the SDK.',
      'σ 取自标准化之后，因此无量纲，不是原始列的标准差。与另一指标完全同向的指标 r = 1，不增加冲突；完全反向的指标 r = −1，贡献 2。SDK 不返回相关系数本身。')),
    example(`${criterion} · ${direction}`)];
    if (flat) {
      body.push(p(t('Constant column: σ = 0, conflict = 0, information = 0 and weight 0. It cannot distinguish alternatives.',
        '常量列：σ = 0，冲突度 = 0，信息量 = 0，权重为 0，不能区分方案。')));
    } else {
      body.push(example(`σ ≈ ${f(sigma[col])} · ${t('Conflict', '冲突度')} ≈ ${f(conflict[col])} · ${t('Information', '信息量')} ≈ ${f(information[col])}`));
    }
    body.push(output(`${t('CRITIC weight', 'CRITIC 权重')} ≈ ${f(criticWeights[col])} · ${t('Effective weight', '有效权重')} ≈ ${f(weights[col])}`),
      p(t('TOPSIS uses the effective weight. It equals the CRITIC weight up to rounding.',
        'TOPSIS 使用有效权重，它与 CRITIC 权重只相差舍入。')));
    return body;
  }

  function ahpStep() {
    const body = [p(t('AHP turns your pairwise judgments into weights. The principal eigenvector of the judgment matrix is the weight vector, and its largest eigenvalue λmax measures how consistent those judgments are.',
      'AHP 把你的两两判断转化为权重：判断矩阵的主特征向量就是权重向量，最大特征值 λmax 衡量这些判断的一致程度。')),
    equation(group(sym('A'), sym('w')), sub('λ', 'max'), sym('w')),
    p(t('A perfectly consistent matrix has λmax = n. Blood iterates the principal eigenvector and reports the residual it reached.',
      '完全一致的判断矩阵满足 λmax = n。Blood 迭代求解主特征向量，并返回达到的残差。')),
    equation(sym('CI'), fraction(group(sub('λ', 'max'), opSign('−'), math('mn', String(width))), group(math('mn', String(width)), opSign('−'), math('mn', '1')))),
    equation(sym('CR'), fraction(sym('CI'), sub('RI', 'n'))),
    p(t('CR is CI divided by the random index RI(n). With fewer than three criteria there is no RI and no CR. The module compares CR with 0.10 and returns the status; nothing is recomputed here.',
      'CR = CI / RI(n)。少于三个指标时不存在 RI，也就没有 CR。是否通过由计算模块比较 CR 与 0.10 后返回状态，此处不重算。')),
    example(`${criterion} · ${direction}`),
    example(`${t('AHP weight', 'AHP 原始权重')} ≈ ${f(ahpWeights[col])} · ${t('Effective weight', '有效权重')} ≈ ${f(weights[col])}`)];
    if (constantMask?.[col] === 1) {
      body.push(p(t('Constant criterion: the AHP weight is kept, but TOPSIS gives it zero effective weight and redistributes the remaining weights.',
        '常量指标：保留 AHP 原始权重，TOPSIS 将其有效权重置零并重新分配其余权重。')));
    }
    body.push(output(`${t('λmax', 'λmax')} ≈ ${f(lambdaMax)} · CI ≈ ${f(consistencyIndex)} · CR ≈ ${consistencyRatio === null ? t('not applicable', '不适用') : f(consistencyRatio)} · ${t('Iterations', '迭代次数')} ${iterations} · ${t('Residual', '残差')} ≈ ${f(residual)} · ${status}`),
      p(t('The status comes from the module: Passed, Failed or NotApplicable. A failed check blocks the ranking in AHP-TOPSIS.',
        '状态由计算模块给出：Passed、Failed 或 NotApplicable。一致性失败时 AHP-TOPSIS 不给出排名。')));
    return body;
  }

  function topsis() {
    const body = [p(manual ? t('Manual inputs u are normalized over varying columns V. Constant columns have zero effective weight. At least one active weight must be positive.',
      '手动输入权重 u 仅在非常量列集合 V 内归一化。常量列有效权重为零，至少一个非常量指标的权重必须为正。') :
      ahpWeights ? t('TOPSIS uses the effective weights derived from your AHP weights: a constant criterion is set to zero and the remaining weights are renormalized. There is no second vector normalization.', 'TOPSIS 使用由 AHP 原始权重导出的有效权重：常量列置零，其余权重重新归一化，不再进行向量标准化。') :
      t('TOPSIS uses the effective weights from entropy weighting. There is no second vector normalization.', 'TOPSIS 使用熵权法得到的有效权重，不再进行向量标准化。'))];
    if (manual) {
      body.push(p(t('Blood first scales by the largest active weight to prevent overflow.',
        'Blood 先按最大有效输入权重缩放，避免直接求和溢出。')));
      body.push(equation(sub('w', 'j'), fraction(sub('u', 'j'), group(math('munder', opSign('∑'), group(sym('k'), opSign('∈'), sym('V'))), sub('u', 'k'))), math('mtext', '  (j ∈ V)')),
        example(`${criterion} · u ≈ ${f(Number(m.weights[col]))} → w ≈ ${f(weights[col])}`));
    }
    body.push(p(t('The positive ideal z⁺ is the observed column maximum and the negative ideal z⁻ the minimum after normalization. D⁺ and D⁻ are Euclidean distances with weights inside the square.',
      '正理想解 z⁺、负理想解 z⁻ 分别取标准化后的列最大值和最小值。D⁺、D⁻ 为相应的欧氏距离，权重在平方项内。')),
    equation(ideal('+'), math('munder', sym('max'), sym('i')), sub('z', 'ij')),
    equation(ideal('−'), math('munder', sym('min'), sym('i')), sub('z', 'ij')),
    distance('+'), distance('−'), example(`${selected} · z ≈ ${f(z)} · w ≈ ${f(weights[col])}`),
    p(t('From the min–max bounds, not additional SDK outputs:', '根据极差标准化边界推知，非 SDK 额外返回值：') + ` z⁺ = ${constant ? 0 : 1}, z⁻ = 0`),
    example(`${t('Selected terms only', '仅所选列的项')} · [${f(weights[col])} × (${constant ? 0 : 1} − ${f(z)})]² · [${f(weights[col])} × (${f(z)} − 0)]²`),
    p(t('Blood rescales tiny nonzero gaps before squaring when the largest gap is below 2⁻⁴⁵⁰.',
      '若某侧最大加权差非零且小于 2⁻⁴⁵⁰，Blood 先缩放再平方，避免下溢。')),
    output(`${name} · D⁺ ≈ ${f(d_plus[row])} · D⁻ ≈ ${f(d_minus[row])}`),
    p(t('A zero weight removes that criterion from both distances. With just one positive weight, only that criterion contributes.',
      '零权重指标不影响两种距离。若只有一个正权重，则仅该指标参与距离计算。')));
    return body;
  }

  function ranking() {
    const plus = f(d_plus[row]), minus = f(d_minus[row]);
    return [p(t('Relative closeness C ranges from 0 to 1. Smaller D⁺ and larger D⁻ favor a higher score.',
      '相对贴近度 C 在 0 到 1 之间。越接近正理想解、越远离负理想解，得分越高。')),
    equation(sub('C', 'i'), fraction(dist('−'), group(dist('+'), opSign('+'), dist('−')))),
    example(`${name} · C ≈ ${minus} / (${plus} + ${minus}) ≈ ${f(scores[row])}`), output(rowStats()),
    p(t('A nonpositive or nonfinite distance sum fails with NumericFailure; there is no fallback score.',
      '距离之和非正或非有限时返回 NumericFailure，不设默认得分。')),
    p(t('Competition ranking: sort unrounded scores in exact descending order. A gap ≤ 1e-12 from the group leader ties; compare with the leader, not the previous row. Ties skip positions (1, 1, 3).',
      '竞争排名：按未舍入得分精确降序排列。与本组首位的差 ≤ 1e-12 时并列；不与相邻项链式比较。并列后跳号（1, 1, 3）。'))];
  }

  const pages = [['standardization', t('Normalization', '标准化'), standardization]];
  if (ahpWeights) pages.push(['ahp', t('AHP weights', 'AHP 权重'), ahpStep]);
  if (entropy) pages.push(['entropy', t('Entropy weights', '熵权法'), entropyStep]);
  if (criticWeights) pages.push(['critic', t('CRITIC weights', 'CRITIC 权重'), criticStep]);
  if (scores) pages.push(['topsis', t('TOPSIS distances', 'TOPSIS 距离'), topsis], ['ranking', t('Score & rank', '得分与排名'), ranking]);
  const detail = el('div');
  detail.id = 'step-detail';
  const buttons = pages.map(([key, label], index) => {
    const button = el('button', `${index + 1} · ${label}`);
    button.type = 'button';
    button.dataset.step = key;
    button.setAttribute('aria-controls', detail.id);
    button.onclick = () => show(index);
    return button;
  });
  function show(index) {
    steps.dataset.current = pages[index][0];
    buttons.forEach((button, i) => button.setAttribute('aria-pressed', String(index === i)));
    const how = el('div'), cases = el('div');
    how.className = 'ledger-how';
    cases.className = 'ledger-case';
    how.append(title(t('Formulas and notes', '公式与说明')));
    cases.append(title(t('Substitution and returned values', '代入与返回值')));
    for (const node of pages[index][2]()) {
      const kind = kindOf(node);
      if (kind === 'prose' || kind === 'formula') how.append(node);
      else cases.append(ledger(kind === 'case' ? t('This case', '本例') : t('Returned', '返回值'), node));
    }
    detail.replaceChildren(how, cases);
  }
  const controls = el('div', ...buttons);
  controls.className = 'step-controls';
  steps.replaceChildren(controls, p(t(`n = ${n} alternatives · m = ${width} criteria · row i = ${row + 1} · column j = ${col + 1}`,
    `n = ${n} 个方案 · m = ${width} 个指标 · 行 i = ${row + 1} · 列 j = ${col + 1}`)), detail);
  show(Math.max(0, pages.findIndex(([key]) => key === steps.dataset.current)));

  // Limit only the displayed names, not the count of tied alternatives or criteria.
  function matches(values, target, label) {
    const names = [];
    let count = 0;
    values.forEach((value, i) => {
      if (value !== target) return;
      if (++count <= 3) names.push(label(i));
    });
    return { count, text: names.join(' / ') + (count > 3 ? ` +${count - 3}` : '') };
  }
  const insights = [];
  if (ranks) {
    const leaders = matches(ranks, 1, rowName);
    // The verdict already carries the score; the reading only names the leader.
    insights.push(leaders.count > 1 ?
      t(`${leaders.text} are tied for first place.`, `${leaders.text} 并列第一名。`) :
      t(`First place goes to ${leaders.text}.`, `${leaders.text} 综合排名第一名。`));
  } else {
    insights.push(entropy ? t('This method returns weights, not scores or ranks.', '本方法仅赋权，不计算得分或排名。') :
      t('Normalization compares individual criteria, not overall scores or ranks.', '标准化只便于逐项比较，不计算综合得分或排名。'));
  }
  if (weights) {
    const max = weights.reduce((a, b) => Math.max(a, b));
    const top = matches(weights, max, colName);
    const share = full || max < 0.00005 ? f(max) : `${(max * 100).toFixed(2)}%`;
    const summary = top.count === width && width > 1 ?
      t(`All criteria have the same weight (${share} each).`, `各指标权重相同，均为 ${share}。`) :
      top.count > 1 ? t(`${top.text} share the highest weight at ${share} each.`, `${top.text} 的权重并列最高，均为 ${share}。`) :
        t(`${top.text} has the highest weight at ${share}.`, `${top.text} 的权重最高，为 ${share}。`);
    insights.push(summary + (manual ?
      t(' Effective weights reflect the normalized manual inputs.', '这里显示的是手动赋权归一化后的有效权重。') :
      criticWeights ? t(' CRITIC weights reflect contrast and conflict in the data, not preference.', 'CRITIC 权重反映数据中的对比强度与冲突程度，不代表主观偏好。') :
      ahpWeights ? t(' These are the effective weights TOPSIS uses; the AHP weights come from your own judgments.', '这是 TOPSIS 使用的有效权重；AHP 原始权重来自你自己的判断。') :
        t(' Entropy weights reflect sample dispersion, not preference.', '熵权反映样本离散程度，不代表主观偏好。')));
  }
  if (ahpWeights) {
    const flat = constantMask.filter(Boolean).length;
    if (flat) {
      insights.push(t(`${flat} constant ${flat > 1 ? 'criteria keep' : 'criterion keeps'} an AHP weight but ${flat > 1 ? 'receive' : 'receives'} zero effective weight.`,
        `有 ${flat} 个常量指标保留 AHP 原始权重，但有效权重为零。`));
    }
  }
  if (criticWeights) {
    const peak = information.reduce((a, b) => Math.max(a, b), 0);
    const top = matches(information, peak, colName);
    if (peak > 0) {
      insights.push(top.count > 1 ?
        t(`${top.text} share the highest information at ${f(peak)} each.`, `${top.text} 的信息量并列最高，均为 ${f(peak)}。`) :
        t(`${top.text} carries the most information at ${f(peak)}.`, `${top.text} 的信息量最高，为 ${f(peak)}。`));
    }
    const flat = constantMask.filter(Boolean).length;
    if (flat) {
      insights.push(t(`${flat} constant ${flat > 1 ? 'criteria carry' : 'criterion carries'} no weight.`, `有 ${flat} 个常量指标不参与赋权。`));
    }
  }
  const position = constant ? t('This criterion is constant and cannot distinguish alternatives.', '这是常量列，不能区分方案。') :
    cost ? t('Lower values are better.', '该指标越小越好。') : t('Higher values are better.', '该指标越大越好。');
  const scope = weights?.[col] === 0 ? t(' Its weight is zero, so it does not contribute.', '该指标有效权重为零，不参与加权。') : '';
  insights.push(t(`For ${name}, the normalized value of ${criterion} is ${f(z)}. ${position}`, `${name} 在“${criterion}”上的标准化值为 ${f(z)}。${position}`) + scope);
  if (scores) insights.push(t(`${name} ranks ${ranks[row]}. Its distances are D+ = ${f(d_plus[row])} and D− = ${f(d_minus[row])}.`,
    `${name} 排名第 ${ranks[row]}。到正、负理想解的距离分别为 ${f(d_plus[row])} 和 ${f(d_minus[row])}。`));
  interpretation.replaceChildren(el('ul', ...insights.map(text => el('li', text))));
}
