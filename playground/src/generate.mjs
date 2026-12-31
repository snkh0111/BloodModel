// Bound source size and native compilation work, independently of the SDK limit.
export const MAX_CELLS = 1000;
// CRITIC-TOPSIS is not part of the published v0.2.0 package. Projects that call
// it pin the full commit that contains mcdm.critic_topsis instead of a branch,
// so `blood pkg lock` always resolves the same public source.
export const CRITIC_REV = 'e66a9698ff6374c413035d805d7ad0b71e698b60';

const manifest = source => `Package {
    name: "decision"
    version: "0.1.0"
    entry: "decision.main"
    deps: [Dep { name: "mcdm", source: .Git { url: "https://github.com/snkh0111/BloodModel.git", ${source}, path: "packages/mcdm" } }]
}
`;
const TAGGED = 'tag: "v0.2.0"';
const PINNED = `rev: "${CRITIC_REV}"`;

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

// Only validated numeric input enters the project. Never interpolate labels,
// external metadata, or computed results into source or Markdown.
export function generate({ input }) {
  const { rows, cols, values, directions, weights, op } = input;
  if (!Number.isInteger(rows) || !Number.isInteger(cols) || rows < 2 || cols < 1 || rows * cols > MAX_CELLS) {
    throw new RangeError(`Expected at least 2 rows and 1 column, at most ${MAX_CELLS} cells`);
  }
  const cells = vector(values, rows * cols, literal);
  const dirs = vector(directions, cols, direction);
  const lines = Array.from({ length: rows }, (_, i) => cells.slice(i * cols, (i + 1) * cols).join(', '));
  const calls = [];
  const fields = [];
  const add = (field, path, kind = 'bits') => fields.push([field, path, kind]);
  const ranked = ['entropy_topsis', 'topsis'];
  if (op === 'entropy_topsis') {
    calls.push('let result = mcdm.entropy_topsis(matrix)?');
    add('normalized', 'result.normalized.values');
    add('entropy', 'result.entropy');
  } else if (op === 'critic_topsis') {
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
  const critic = op === 'critic_topsis';
  const fails = ['std.sys.IoError', 'mcdm.MatrixError',
    ...(op === 'normalize' ? [] : [critic ? 'mcdm.CriticError' : null, 'mcdm.TopsisError'].filter(Boolean))];
  const origin = critic ? `commit ${CRITIC_REV}` : 'v0.2.0';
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
    ${calls.join('\n    ')}
    let out = ""
${fields.map(([key, path, kind]) => output(key, path, kind)).join('\n')}
    provide { std.sys.Host } {
        std.sys.Stdio.write_out(std.bytes.of_str(out))?
    }
}
`;
  const resolution = critic
    ? `This project pins the public BloodModel commit ${CRITIC_REV}
(subdirectory \`packages/mcdm\`) with \`rev\`; the published v0.2.0 tag does not
contain CRITIC.`
    : 'This project resolves the BloodModel v0.2.0 Git tag (subdirectory `packages/mcdm`).';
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

The program recomputes ${fields.map(([key]) => key).join(', ')} using mcdm.
Output: field, 1-based index, value, then exact IEEE 754 bits as an unsigned
decimal integer for f64 values only. \`constant\` (0 or 1) and \`ranks\` are integers
without bit patterns. Normalized index = (row − 1) × ${cols} + column.
Diagnostics, CRITIC weights and effective weights use column numbers;
distances, scores and ranks use row numbers, not sorted positions. Rows 1–${rows}
and columns 1–${cols} follow the original input order. Benefit means higher is
better; Cost means lower is better.${critic ? `
\`critic_weights\` are the CRITIC weights; \`weights\` are the effective weights
TOPSIS uses. A constant criterion keeps its column with zero weight.` : ''}
${op === 'topsis' ? 'The supplied raw weights are normalized by mcdm.topsis.\n' : ''}
Labels are omitted. The source still contains your numeric inputs; review it
before sharing. The generator supports up to ${MAX_CELLS} matrix cells.
`;
  return { 'main.blood': main, 'package.blood': manifest(critic ? PINNED : TAGGED), 'README.md': readme };
}
