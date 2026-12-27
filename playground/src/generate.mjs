// Bound source size and native compilation work, independently of the SDK limit.
export const MAX_CELLS = 1000;

const manifest = `Package {
    name: "decision"
    version: "0.1.0"
    entry: "decision.main"
    deps: [Dep { name: "mcdm", source: .Git { url: "https://github.com/snkh0111/BloodModel.git", tag: "v0.2.0", path: "packages/mcdm" } }]
}
`;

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

function output(field, path) {
  const bits = field === 'ranks' ? '' : ' ${std.f64.to_bits(value)}';
  return `    for i in 0..${path}.len() {
        let value = ${path}[i]
        out.push("${field} \${i + 1} $value${bits}\\n")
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
  const fields = {};
  const ranked = op === 'entropy_topsis' || op === 'topsis';
  if (op === 'entropy_topsis') {
    calls.push('let result = mcdm.entropy_topsis(matrix)?');
    fields.normalized = 'result.normalized.values';
    fields.entropy = 'result.entropy';
  } else {
    calls.push('let normalized = mcdm.normalize(matrix)?');
    fields.normalized = 'normalized.values';
    if (op === 'entropy_weights') {
      calls.push('let result = mcdm.entropy_weights(normalized)?');
      fields.entropy = 'result.entropy';
      fields.weights = 'result.weights';
    } else if (op === 'topsis') {
      const raw = vector(weights, cols, literal);
      if (weights.some(w => w < 0) || !weights.some(w => w > 0)) throw new RangeError('Invalid weights');
      calls.push(`let result = mcdm.topsis(normalized, [${raw.join(', ')}])?`);
    } else if (op !== 'normalize') {
      throw new TypeError('Unknown operation');
    }
  }
  if (ranked) {
    const evaluation = op === 'topsis' ? 'result' : 'result.evaluation';
    for (const field of ['weights', 'd_plus', 'd_minus', 'scores', 'ranks']) fields[field] = `${evaluation}.${field}`;
  }
  const main = `namespace decision

// BloodModel v0.2.0 | ${op} | original row and column order (1-based output)
pub fn main() fails { std.sys.IoError, mcdm.MatrixError${op === 'normalize' ? '' : ', mcdm.TopsisError'} } {
    let matrix = mcdm.DecisionMatrix {
        rows: ${rows}, cols: ${cols},
        directions: [${dirs.join(', ')}],
        values: [
            ${lines.join(',\n            ')}
        ]
    }
    ${calls.join('\n    ')}
    let out = ""
${Object.entries(fields).map(([key, path]) => output(key, path)).join('\n')}
    provide { std.sys.Host } {
        std.sys.Stdio.write_out(std.bytes.of_str(out))?
    }
}
`;
  const readme = `# BloodModel decision analysis

Operation: \`${op}\`. Matrix: ${rows} alternatives × ${cols} criteria, row-major.
Use Blood 0.0.23, Clang 16+ and Git. Save all three files together in a new
directory outside any Blood workspace. Run there (first resolution requires
access to the BloodModel v0.2.0 Git tag, subdirectory \`packages/mcdm\`):

\`\`\`sh
blood pkg lock
blood check
blood lint
blood build
blood run
\`\`\`

The program recomputes ${Object.keys(fields).join(', ')} using mcdm.
Output: field, 1-based index, value, then exact IEEE 754 bits as an unsigned
decimal integer for f64 only. Normalized index = (row − 1) × ${cols} + column.
Entropy and weights use column numbers; distances, scores and ranks use row
numbers, not sorted positions. Rows 1–${rows} and columns 1–${cols} follow the
original input order. Benefit means higher is better; Cost means lower is better.
${op === 'topsis' ? 'The supplied raw weights are normalized by mcdm.topsis.\n' : ''}
Labels are omitted. The source still contains your numeric inputs; review it
before sharing. The generator supports up to ${MAX_CELLS} matrix cells.
`;
  return { 'main.blood': main, 'package.blood': manifest, 'README.md': readme };
}
