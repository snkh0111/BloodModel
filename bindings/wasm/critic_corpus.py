"""Independent CRITIC-TOPSIS case corpus and high-precision oracle for Wasm parity.

The corpus reuses the published CRITIC reference cases and adds cost columns,
constant columns, degeneracy, ties, permutations and validation errors.  The
oracle composes the existing Decimal normalization/TOPSIS references with the
independent CRITIC reference; it never calls Blood.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "validation") not in sys.path:
    sys.path.insert(0, str(ROOT / "validation"))

from critic_reference import critic
from m4_suite import f64_to_bits, ref_normalize, ref_topsis


@dataclass
class CriticCase:
    case_id: str
    category: str
    rows: int
    cols: int
    values: list[float]
    directions: list[int]


def build_cases() -> list[CriticCase]:
    from compare_critic import cases as reference_cases

    cases: list[CriticCase] = []
    for index, (rows, dirs) in enumerate(reference_cases()):
        values = [float(x) for row in rows for x in row]
        cases.append(CriticCase(f"critic_ref_{index:02d}", "critic_reference",
                                len(rows), len(dirs), values, list(dirs)))

    def add(cid, category, rows, dirs):
        values = [float(x) for row in rows for x in row]
        cases.append(CriticCase(cid, category, len(rows), len(dirs), values, list(dirs)))

    add("cost_column", "cost_direction",
        [[10, 2, 5], [20, 8, 5], [30, 4, 3], [40, 10, 9]], [0, 1, 0])
    add("constant_column", "constant_column",
        [[5, 1, 3], [5, 2, 1], [5, 7, 2]], [0, 0, 1])
    add("all_constant", "no_variation", [[4, 7], [4, 7], [4, 7]], [0, 1])
    add("same_direction", "no_conflict", [[0, 0], [0.5, 0.5], [1, 1]], [0, 0])
    add("same_direction_cost", "no_conflict", [[0, 0], [0.5, 0.5], [1, 1]], [1, 1])
    add("same_direction_three", "no_conflict", [[0, 0, 0], [1, 1, 1], [2, 2, 2]], [0, 0, 0])
    add("negative_correlation", "negative_correlation", [[0, 1], [1, 0]], [0, 0])
    add("cost_flips_to_parallel", "no_conflict", [[0, 1], [1, 0]], [0, 1])
    add("single_valid_cost", "single_valid_column", [[9, 5], [9, 2], [9, 8]], [0, 1])
    add("single_valid_three", "single_valid_column",
        [[1, 2, 3], [1, 5, 3], [1, 9, 3]], [0, 0, 0])
    add("ties_negative_pair", "ties", [[0, 1], [1, 0], [0, 1]], [0, 0])
    add("ties_duplicate_row", "ties",
        [[60, 100], [75, 130], [90, 140], [60, 100]], [0, 1])
    base = [[3, 8, 2], [5, 4, 9], [7, 1, 6], [2, 9, 4]]
    base_dirs = [0, 1, 0]
    add("perm_base", "permutation", base, base_dirs)
    order = [2, 0, 3, 1]
    add("perm_rows", "row_permutation", [base[i] for i in order], base_dirs)
    cols = [2, 0, 1]
    add("perm_cols", "col_permutation",
        [[row[j] for j in cols] for row in base], [base_dirs[j] for j in cols])
    add("affine_scaled", "affine",
        [[2 * x + 3 for x in row] for row in base], base_dirs)
    add("flipped_directions", "cost_direction",
        base, [1 - d for d in base_dirs])
    add("nonfinite_nan", "validation", [[1, 0], [float("nan"), 1]], [0, 0])
    add("nonfinite_inf", "validation", [[1, 0], [2, float("inf")]], [0, 1])
    add("range_overflow", "validation",
        [[-1e308, 0], [0, 1], [1e308, 2]], [0, 0])
    add("too_few_rows", "validation", [[1, 2]], [0, 0])
    cases.append(CriticCase("no_columns", "validation", 2, 0, [], []))
    cases.append(CriticCase("shape_mismatch", "validation", 2, 2, [1.0, 2.0, 3.0], [0, 0]))
    cases.append(CriticCase("direction_mismatch", "validation", 2, 2,
                            [1.0, 2.0, 3.0, 4.0], [0]))
    return cases


def oracle(case: CriticCase) -> dict:
    """Return Decimal reference fields or a flattened error description."""
    z = ref_normalize(case.rows, case.cols, case.values, case.directions)
    if "error" in z:
        return z
    try:
        c = critic([z["values"][i * case.cols:(i + 1) * case.cols]
                    for i in range(case.rows)])
    except ValueError as exc:
        return {"error": f"CriticError.{exc}"}
    t = ref_topsis(case.rows, case.cols, z["values"], z["constant"],
                   [float(w) for w in c["weights"]])
    if "error" in t:
        return t
    return {
        "normalized": z["values"],
        "constant": z["constant"],
        "sigma": c["sigma"],
        "conflict": c["conflict"],
        "information": c["information"],
        "critic_weights": c["weights"],
        "weights": t["weights"],
        "d_plus": t["d_plus"],
        "d_minus": t["d_minus"],
        "scores": t["scores"],
        "ranks": t["ranks"],
    }


def request(case: CriticCase) -> dict:
    # JSON has no NaN/Infinity. The JS runner converts these tokens with Number.
    values = [x if math.isfinite(x) else ("NaN" if math.isnan(x) else str(x).replace("inf", "Infinity"))
              for x in case.values]
    return dict(op="critic_topsis", rows=case.rows, cols=case.cols,
                values=values, directions=case.directions)


def bits(x: float) -> str:
    return str(f64_to_bits(x))


def code_name(name: str) -> str:
    return name


BLOOD_RUNNER_SRC = r'''namespace mcdm

priv fn push_f64_bits(mut out: std.bytes.Bytes, x: f64) {
    out.push_u64(std.f64.to_bits(x))
    out.push_str("\n")
}

priv fn push_u64_line(mut out: std.bytes.Bytes, x: u64) {
    out.push_u64(x)
    out.push_str("\n")
}

pub fn main() fails { std.sys.IoError, std.Malformed, std.Overflow } {
    provide { std.sys.Host } {
        let raw = std.sys.Fs.read_text("batch_in.txt")?
        let lines = raw.lines()
        let pos = 0u64
        let count = std.num.parse_u64(lines[pos])?
        pos = pos + 1
        let out = std.bytes.Bytes.with_capacity(1048576)
        for _ in 0..count {
            let rows = std.num.parse_u64(lines[pos])?
            let cols = std.num.parse_u64(lines[pos + 1])?
            let vlen = std.num.parse_u64(lines[pos + 2])?
            pos = pos + 3
            let vals = Vec.with_capacity<f64>(vlen)
            for _ in 0..vlen {
                let bits = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                vals.push(std.f64.from_bits(bits))
            }
            let dlen = std.num.parse_u64(lines[pos])?
            pos = pos + 1
            let dirs = Vec.with_capacity<Direction>(dlen)
            for _ in 0..dlen {
                let d = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                dirs.push(if d == 0 { .Benefit } else { .Cost })
            }
            try {
                let r = critic_topsis(DecisionMatrix {
                    rows: rows, cols: cols, values: move vals, directions: move dirs
                })?
                out.push_str("OK_CRITIC\n")
                for x in r.normalized.values { push_f64_bits(mut out, x) }
                for c in r.normalized.constant { push_u64_line(mut out, if c { 1 } else { 0 }) }
                for x in r.critic.sigma { push_f64_bits(mut out, x) }
                for x in r.critic.conflict { push_f64_bits(mut out, x) }
                for x in r.critic.information { push_f64_bits(mut out, x) }
                for x in r.critic.weights { push_f64_bits(mut out, x) }
                for x in r.evaluation.weights { push_f64_bits(mut out, x) }
                for x in r.evaluation.d_plus { push_f64_bits(mut out, x) }
                for x in r.evaluation.d_minus { push_f64_bits(mut out, x) }
                for x in r.evaluation.scores { push_f64_bits(mut out, x) }
                for rk in r.evaluation.ranks { push_u64_line(mut out, rk) }
            } catch {
                MatrixError.TooFewRows => out.push_str("ERR MatrixError.TooFewRows\n"),
                MatrixError.NoColumns => out.push_str("ERR MatrixError.NoColumns\n"),
                MatrixError.ShapeMismatch => out.push_str("ERR MatrixError.ShapeMismatch\n"),
                MatrixError.DirectionMismatch => out.push_str("ERR MatrixError.DirectionMismatch\n"),
                MatrixError.NonFinite { row, col } => {
                    out.push_str("ERR MatrixError.NonFinite ")
                    out.push_u64(row)
                    out.push_str(" ")
                    out.push_u64(col)
                    out.push_str("\n")
                },
                MatrixError.RangeOverflow { col } => {
                    out.push_str("ERR MatrixError.RangeOverflow ")
                    out.push_u64(col)
                    out.push_str("\n")
                },
                MatrixError.NoVariation => out.push_str("ERR MatrixError.NoVariation\n"),
                CriticError.NoVariation => out.push_str("ERR CriticError.NoVariation\n"),
                CriticError.NoConflict => out.push_str("ERR CriticError.NoConflict\n"),
                TopsisError.InvalidShape => out.push_str("ERR TopsisError.InvalidShape\n"),
                TopsisError.InvalidMask { col } => {
                    out.push_str("ERR TopsisError.InvalidMask ")
                    out.push_u64(col)
                    out.push_str("\n")
                },
                TopsisError.InvalidValue { row, col } => {
                    out.push_str("ERR TopsisError.InvalidValue ")
                    out.push_u64(row)
                    out.push_str(" ")
                    out.push_u64(col)
                    out.push_str("\n")
                },
                TopsisError.InvalidWeights => out.push_str("ERR TopsisError.InvalidWeights\n"),
                TopsisError.NumericFailure => out.push_str("ERR TopsisError.NumericFailure\n"),
            }
        }
        std.sys.write_text("batch_out.txt", out.to_str()?)?
    }
}
'''


def write_native_input(path: Path, cases: list[CriticCase]) -> None:
    lines = [str(len(cases))]
    for c in cases:
        lines.extend([str(c.rows), str(c.cols), str(len(c.values))])
        lines.extend(bits(x) for x in c.values)
        lines.append(str(len(c.directions)))
        lines.extend(str(d) for d in c.directions)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_native_output(path: Path, cases: list[CriticCase]) -> list[dict]:
    from m4_suite import bits_to_f64 as to_f64
    lines = path.read_text(encoding="utf-8").splitlines()
    pos = 0
    results: list[dict] = []
    for c in cases:
        tag = lines[pos]
        pos += 1
        if tag.startswith("ERR "):
            results.append({"error": tag[4:]})
            continue
        if tag != "OK_CRITIC":
            raise RuntimeError(f"Unexpected tag {tag!r} for {c.case_id}")
        n, r, m = c.rows * c.cols, c.rows, c.cols
        norm = [to_f64(int(lines[pos + k])) for k in range(n)]
        pos += n
        const = [int(lines[pos + k]) for k in range(m)]
        pos += m
        fields = {}
        for name in ("sigma", "conflict", "information", "critic_weights", "weights"):
            fields[name] = [to_f64(int(lines[pos + k])) for k in range(m)]
            pos += m
        for name in ("d_plus", "d_minus", "scores"):
            fields[name] = [to_f64(int(lines[pos + k])) for k in range(r)]
            pos += r
        ranks = [int(lines[pos + k]) for k in range(r)]
        pos += r
        results.append({"normalized": norm, "constant": const, **fields, "ranks": ranks})
    if pos != len(lines):
        raise RuntimeError(f"Unparsed native output lines: {len(lines) - pos}")
    return results


def native_batch(directory: Path, cases: list[CriticCase]) -> list[dict]:
    import shutil
    import subprocess
    import tempfile

    root = Path(__file__).resolve().parents[2]
    package = root / "packages" / "mcdm"
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        work = Path(tmp)
        (work / "workspace.blood").write_text('Workspace { members: ["mcdm"] }\n', encoding="utf-8")
        target = work / "mcdm"
        target.mkdir()
        for source in sorted(package.glob("*.blood")):
            if not source.name.endswith("_tests.blood"):
                shutil.copyfile(source, target / source.name)
        (target / "runner.blood").write_text(BLOOD_RUNNER_SRC, encoding="utf-8")
        write_native_input(work / "batch_in.txt", cases)
        exe = work / ("runner.exe" if __import__("sys").platform == "win32" else "runner")
        subprocess.run(["blood", "build", "mcdm.main", "-o", str(exe), "--release"], cwd=work, check=True)
        subprocess.run([str(exe)], cwd=work, check=True)
        return parse_native_output(work / "batch_out.txt", cases)


def prepare_critic(directory: Path) -> tuple[list[str], list[dict], list[dict], list[dict]]:
    """Return (ids, requests, native_results, oracle_results) in corpus order."""
    cases = build_cases()
    native = native_batch(directory, cases)
    decimal = [oracle(c) for c in cases]
    return [c.case_id for c in cases], [request(c) for c in cases], native, decimal