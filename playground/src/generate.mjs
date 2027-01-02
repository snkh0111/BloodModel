// Bound source size and native compilation work, independently of the SDK limit.
export const MAX_CELLS = 1000;
// CRITIC-TOPSIS and AHP-TOPSIS are not part of the published v0.2.0 package.
// Projects that call them pin full commits containing their APIs instead of a
// branch, so `blood pkg lock` always resolves the same public source.
export const CRITIC_REV = 'e66a9698ff6374c413035d805d7ad0b71e698b60';
export const AHP_REV = 'f811b64048c1ef4c9800882c3b00513b4f4d41a2';

const manifest = source => `Package {
    name: "decision"
    version: "0.1.0"
    entry: "decision.main"
    deps: [Dep { name: "mcdm", source: .Git { url: "https://github.com/snkh0111/BloodModel.git", ${source}, path: "packages/mcdm" } }]
}
`;
const TAGGED = 'tag: "v0.2.0"';
const PINNED_CRITIC = `rev: "${CRITIC_REV}"`;
const PINNED_AHP = `rev: "${AHP_REV}"`;

function literal(x) {
  if (!Number.isFinite(x)) throw new TypeError('Expected a finite f64');
  if (Object.is(x, -0)) return '-0.0';
  const text = String(x);
  return /[.e]/.test(text) ? text : `${text}.0`;
}

function vector(items, size, format) {
  if (!Array.isArray(items) || items.length !== size) throw new RangeError('Invalid vector length');
  return Array.from(items, format);
}

function direction(x) {
  if (x === 0) return '.Benefit';
  if (x === 1) return '.Cost';
  throw new TypeError('Invalid direction');
}

function output(field, path, kind) {
  const line = kind === 'bits' ? `out.push("${field} \${i + 1} $value \${std.f64.to_bits(value)}\\n")`
    : `out.push("${field} \${i + 1} $value\\n")`;
  const read = kind === 'bool' ? `        let value: u64 = if ${path}[i] { 1 } else { 0 }\n` : `        let value = ${path}[i]\n`;
  return `    for i in 0..${path}.len() {
${read}        ${line}
    }`;
}

function judgmentLiteral(judgment, cols) {
  if (!judgment || typeof judgment !== 'object' || !Number.isInteger(judgment.size) ||
      judgment.size < 1 || judgment.size > 15 || judgment.size !== cols) {
    throw new RangeError('Expected a judgment matrix with size 1..15 matching criteria count');
  }
  const n = judgment.size;
  const raw = judgment.values;
  const formatted = vector(raw, n * n, x => {
    if (!Number.isFinite(x) || x <= 0) throw new RangeError('Expected positive finite judgment values');
    return literal(x);
  });
  for (let i = 0; i < n; i++) {
    if (Math.abs(raw[i * n + i] - 1) > 1e-12) throw new RangeError('Judgment diagonal must be 1');
    for (let j = i + 1; j < n; j++) {
      const x = raw[i * n + j], y = raw[j * n + i];
      if ((x > 2 && y > 1) || (y > 2 && x > 1) || Math.abs(x * y - 1) > 1e-12) {
        throw new RangeError('Judgment matrix must be reciprocal');
      }
    }
  }
  return Array.from({ length: n }, (_, i) => formatted.slice(i * n, (i + 1) * n).join(', '));
}

function ahpScalarOutput() {
  return `    let lambda_max = result.ahp.lambda_max
    out.push("lambda_max 1 $lambda_max \${std.f64.to_bits(lambda_max)}\\n")
    out.push("iterations 1 \${result.ahp.iterations}\\n")
    let residual = result.ahp.residual
    out.push("residual 1 $residual \${std.f64.to_bits(residual)}\\n")
    let consistency_index = result.ahp.consistency_index
    out.push("consistency_index 1 $consistency_index \${std.f64.to_bits(consistency_index)}\\n")
    match result.ahp.consistency_ratio {
        .Some(cr) => { out.push("consistency_ratio 1 $cr \${std.f64.to_bits(cr)}\\n") },
        .None => { out.push("consistency_ratio 1 null\\n") },
    }
    let status = match result.ahp.status {
        .Passed => "Passed",
        .Failed => "Failed",
        .NotApplicable => "NotApplicable",
    }
    out.push("status 1 $status\\n")`;
}

// Only validated numeric input enters the project. Never interpolate labels,
// external metadata, or computed results into source or Markdown.
export function generate({ input }) {
  const { rows, cols, values, directions, weights, judgment, op } = input;
  if (!Number.isInteger(rows) || !Number.isInteger(cols) || rows < 2 || cols < 1 || rows * cols > MAX_CELLS) {
    throw new RangeError(`Expected at least 2 rows and 1 column, at most ${MAX_CELLS} cells`);
  }
  const cells = vector(values, rows * cols, literal);
  const dirs = vector(directions, cols, direction);
  const lines = Array.from({ length: rows }, (_, i) => cells.slice(i * cols, (i + 1) * cols).join(', '));
  const calls = [];
  const fields = [];
  const extras = [];
  const add = (field, path, kind = 'bits') => fields.push([field, path, kind]);
  const ranked = ['entropy_topsis', 'topsis'];
  const critic = op === 'critic_topsis';
  const ahp = op === 'ahp_topsis';
  if (op === 'entropy_topsis') {
    calls.push('let result = mcdm.entropy_topsis(matrix)?');
    add('normalized', 'result.normalized.values');
    add('entropy', 'result.entropy');
  } else if (critic) {
    calls.push('let result = mcdm.critic_topsis(matrix)?');
    add('normalized', 'result.normalized.values');
    add('constant', 'result.normalized.constant', 'bool');
    add('sigma', 'result.critic.sigma');
    add('conflict', 'result.critic.conflict');
    add('information', 'result.critic.information');
    add('critic_weights', 'result.critic.weights');
    add('weights', 'result.evaluation.weights');
    add('d_plus', 'result.evaluation.d_plus');
    add('d_minus', 'result.evaluation.d_minus');
    add('scores', 'result.evaluation.scores');
    add('ranks', 'result.evaluation.ranks', 'integer');
  } else if (ahp) {
    const jLines = judgmentLiteral(judgment, cols);
    extras.push(`    let judgment = mcdm.JudgmentMatrix {
        size: ${cols},
        values: [
            ${jLines.join(',\n            ')}
        ]
    }`);
    calls.push('let result = mcdm.ahp_topsis(matrix, judgment)?');
    add('normalized', 'result.normalized.values');
    add('constant', 'result.normalized.constant', 'bool');
    add('ahp_weights', 'result.ahp.weights');
    add('__ahp_scalars__', '', 'ahp_scalars');
    add('weights', 'result.evaluation.weights');
    add('d_plus', 'result.evaluation.d_plus');
    add('d_minus', 'result.evaluation.d_minus');
    add('scores', 'result.evaluation.scores');
    add('ranks', 'result.evaluation.ranks', 'integer');
  } else {
    calls.push('let normalized = mcdm.normalize(matrix)?');
    add('normalized', 'normalized.values');
    if (op === 'entropy_weights') {
      calls.push('let result = mcdm.entropy_weights(normalized)?');
      add('entropy', 'result.entropy');
      add('weights', 'result.weights');
    } else if (op === 'topsis') {
      const raw = vector(weights, cols, literal);
      if (weights.some(w => w < 0) || !weights.some(w => w > 0)) throw new RangeError('Invalid weights');
      calls.push(`let result = mcdm.topsis(normalized, [${raw.join(', ')}])?`);
    } else if (op !== 'normalize') {
      throw new TypeError('Unknown operation');
    }
  }
  if (ranked.includes(op)) {
    const evaluation = op === 'topsis' ? 'result' : 'result.evaluation';
    add('weights', `${evaluation}.weights`);
    add('d_plus', `${evaluation}.d_plus`);
    add('d_minus', `${evaluation}.d_minus`);
    add('scores', `${evaluation}.scores`);
    add('ranks', `${evaluation}.ranks`, 'integer');
  }
  const fails = ['std.sys.IoError', 'mcdm.MatrixError',
    ...(op === 'normalize' ? [] : [critic ? 'mcdm.CriticError' : ahp ? 'mcdm.AhpError' : null, 'mcdm.TopsisError'].filter(Boolean))];
  const origin = ahp ? `commit ${AHP_REV}` : critic ? `commit ${CRITIC_REV}` : 'v0.2.0';
  const body = fields.map(([key, path, kind]) => kind === 'ahp_scalars' ? ahpScalarOutput() : output(key, path, kind));
  const fieldNames = fields.flatMap(([key, , kind]) => kind === 'ahp_scalars'
    ? ['lambda_max', 'iterations', 'residual', 'consistency_index', 'consistency_ratio', 'status'] : [key]);
  const main = `namespace decision

// BloodModel ${origin} | ${op} | original row and column order (1-based output)
pub fn main() fails { ${fails.join(', ')} } {
    let matrix = mcdm.DecisionMatrix {
        rows: ${rows}, cols: ${cols},
        directions: [${dirs.join(', ')}],
        values: [
            ${lines.join(',\n            ')}
        ]
    }
${extras.length ? extras.join('\n') + '\n' : ''}    ${calls.join('\n    ')}
    let out = ""
${body.join('\n')}
    provide { std.sys.Host } {
        std.sys.Stdio.write_out(std.bytes.of_str(out))?
    }
}
`;
  const resolution = ahp
    ? `This project pins the public BloodModel commit ${AHP_REV}
(subdirectory \`packages/mcdm\`) with \`rev\`; the published v0.2.0 tag does not
contain AHP.`
    : critic
    ? `This project pins the public BloodModel commit ${CRITIC_REV}
(subdirectory \`packages/mcdm\`) with \`rev\`; the published v0.2.0 tag does not
contain CRITIC.`
    : 'This project resolves the BloodModel v0.2.0 Git tag (subdirectory `packages/mcdm`).';
  const notes = critic ? `
\`critic_weights\` are the CRITIC weights; \`weights\` are the effective weights
TOPSIS uses. A constant criterion keeps its column with zero weight.`
    : ahp ? `
\`ahp_weights\` are the raw AHP weights from the judgment matrix (summing to 1
over all criteria, including constant ones); \`weights\` are the effective
weights TOPSIS uses (constant criteria are zeroed and the rest redistributed).
\`consistency_ratio\` is \`null\` for 1–2 criteria (\`status\` = \`NotApplicable\`).
An inconsistent judgment matrix fails with \`AhpError.Inconsistent\` without ranking.
Judgment matrices support orders 1–15.` : '';
  const readme = `# BloodModel decision analysis

Operation: \`${op}\`. Matrix: ${rows} alternatives × ${cols} criteria, row-major.
Use Blood 0.0.23, Clang 16+ and Git. Save all three files together in a new
directory outside any Blood workspace. Run there (first resolution requires
access to the BloodModel Git repository over HTTPS):

\`\`\`sh
blood pkg lock
blood check
blood lint
blood build
blood run
\`\`\`

${resolution}

The program recomputes ${fieldNames.join(', ')} using mcdm.
Output: field, 1-based index, value, then exact IEEE 754 bits as an unsigned
decimal integer for f64 values only. \`constant\` (0 or 1), ${ahp ? '`iterations`, ' : ''}\`ranks\`${ahp ? ' and `status`' : ''}
are emitted without bit patterns${ahp ? '; `consistency_ratio` emits `null` when not applicable' : ''}. Normalized index = (row − 1) × ${cols} + column.
${ahp ? 'Raw AHP weights and effective weights' : 'Diagnostics, CRITIC weights and effective weights'} use column numbers;
distances, scores and ranks use row numbers, not sorted positions. Rows 1–${rows}
and columns 1–${cols} follow the original input order. Benefit means higher is
better; Cost means lower is better.${notes}
${op === 'topsis' ? 'The supplied raw weights are normalized by mcdm.topsis.\n' : ''}
Labels are omitted. The source still contains your numeric inputs${ahp ? ' (including the judgment matrix)' : ''}; review it
before sharing. The generator supports up to ${MAX_CELLS} matrix cells.
`;
  return { 'main.blood': main, 'package.blood': manifest(ahp ? PINNED_AHP : critic ? PINNED_CRITIC : TAGGED), 'README.md': readme };
}
