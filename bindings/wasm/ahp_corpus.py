"""Independent AHP / AHP-TOPSIS corpus and high-precision oracle for Wasm parity.

Reuses the published mpmath reference and validation contract.  The corpus
covers orders 1-15, consistent and inconsistent judgments, the CR threshold,
permutations, constant columns, criteria mismatch, and validation coordinates.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "validation") not in sys.path:
    sys.path.insert(0, str(ROOT / "validation"))

from ahp_reference import evaluate, mp, reference
from m4_suite import bits_to_f64, f64_to_bits, ref_normalize

RI = (None, 0, 0, 52, 89, 111, 125, 135, 140, 145, 149, 152, 154, 156, 158, 159)


@dataclass
class AhpCase:
    case_id: str
    category: str
    op: str
    size: int = 0
    values: list[float] | None = None
    rows: int = 0
    cols: int = 0
    directions: list[int] | None = None
    judgment_size: int | None = None
    judgment: list[float] | None = None
    digits: int = 95


def _flat(matrix: list[list[float]]) -> list[float]:
    return [float(x) for row in matrix for x in row]


def _consistent(n: int) -> list[float]:
    return [float((i + 1) / (j + 1)) for i in range(n) for j in range(n)]


def build_cases() -> list[AhpCase]:
    cases: list[AhpCase] = []
    rng = random.Random(20261228)

    def add_weights(cid: str, category: str, size: int, values: list[float],
                    digits: int = 95) -> None:
        cases.append(AhpCase(cid, category, "ahp_weights", size=size,
                             values=values, digits=digits))

    def add_topsis(cid: str, category: str, rows: int, cols: int,
                   values: list[float], directions: list[int],
                   judgment_size: int, judgment: list[float],
                   digits: int = 95) -> None:
        cases.append(AhpCase(cid, category, "ahp_topsis", rows=rows, cols=cols,
                             values=values, directions=list(directions),
                             judgment_size=judgment_size, judgment=judgment,
                             digits=digits))

    # Standalone weights: low orders, consistency, orders through 15, permutations.
    add_weights("ahp_n1", "order_low", 1, [1.0])
    add_weights("ahp_n2", "order_low", 2, [1.0, 3.0, 1.0 / 3.0, 1.0])
    add_weights("ahp_consistent_3", "consistent",
                3, [1.0, 2.0, 4.0, 0.5, 1.0, 2.0, 0.25, 0.5, 1.0])
    add_weights("ahp_inconsistent_3", "inconsistent",
                3, [1.0, 8.0, 0.125, 0.125, 1.0, 8.0, 8.0, 0.125, 1.0])
    for n in range(4, 16):
        add_weights(f"ahp_consistent_{n}", "consistent", n, _consistent(n))

    # Saaty CR threshold straddle: cyclic triad lambda = 1 + t + 1/t.
    for label, delta in (("pass", -1e-8), ("fail", 1e-8)):
        s = 2.0 + 2.0 * 0.52 * (0.10 + delta)
        t = (s + math.sqrt(s * s - 4.0)) / 2.0
        add_weights(f"ahp_threshold_{label}", "threshold", 3,
                    [1.0, t, 1.0 / t, 1.0 / t, 1.0, t, t, 1.0 / t, 1.0], digits=180)

    add_weights("ahp_extreme_n2", "extreme", 2,
                [1.0, 1e280, 1e-280, 1.0], digits=180)

    procurement_a = [
        [1.0, 2.0, 0.5, 5.0],
        [0.5, 1.0, 1.0 / 3.0, 2.0],
        [2.0, 3.0, 1.0, 7.0],
        [0.2, 0.5, 1.0 / 7.0, 1.0],
    ]
    add_weights("ahp_permuted_4", "permutation", 4,
                _flat([row[::-1] for row in procurement_a[::-1]]))

    # Perturbed order 15 (benchmark-style single pair) and noisy order 4/15.
    perturbed15 = [[(i + 1) / (j + 1) for j in range(15)] for i in range(15)]
    perturbed15[0][1] = perturbed15[1][0] = 1.0
    add_weights("ahp_perturbed_15", "order_high", 15, _flat(perturbed15))
    noisy = [[1.0] * 4 for _ in range(4)]
    p = [rng.uniform(1, 5) for _ in range(4)]
    for i in range(4):
        for j in range(i):
            x = p[i] / p[j] * 2 ** rng.uniform(-0.3, 0.3)
            noisy[i][j], noisy[j][i] = x, 1 / x
    add_weights("ahp_noisy_4", "inconsistent", 4, _flat(noisy))

    # Validation errors for standalone judgment matrices.
    add_weights("ahp_nonfinite", "validation", 2, [1.0, float("nan"), 0.5, 1.0])
    add_weights("ahp_infinity", "validation", 2, [1.0, float("inf"), 0.5, 1.0])
    add_weights("ahp_nonpositive", "validation", 2, [1.0, 2.0, 0.0, 1.0])
    add_weights("ahp_negative", "validation", 2, [1.0, 2.0, -0.5, 1.0])
    add_weights("ahp_diagonal", "validation", 2, [1.1, 2.0, 0.5, 1.0])
    add_weights("ahp_nonreciprocal", "validation", 2, [1.0, 2.0, 0.6, 1.0])
    add_weights("ahp_size_zero", "validation", 0, [])
    add_weights("ahp_shape", "validation", 2, [1.0, 2.0, 0.5])

    # AHP-TOPSIS: constant column, procurement example, orders 1-2, order 15.
    add_topsis("at_constant", "constant_column", 3, 3,
               [1.0, 7.0, 1.0, 3.0, 7.0, 3.0, 1.0, 7.0, 1.0], [0, 0, 1],
               3, [1.0, 0.5, 2.0, 2.0, 1.0, 4.0, 0.5, 0.25, 1.0])

    decisions = [
        [87.0, 36.0, 99.4, 9.0],
        [94.0, 47.0, 99.7, 11.0],
        [81.0, 32.0, 98.9, 7.0],
        [90.0, 43.0, 99.9, 10.0],
    ]
    dirs4 = [0, 1, 0, 1]
    add_topsis("at_procurement", "full_example", 4, 4, _flat(decisions), dirs4,
               4, _flat(procurement_a))
    add_topsis("at_procurement_rows", "row_permutation", 4, 4,
               _flat([decisions[i] for i in (2, 0, 3, 1)]), dirs4,
               4, _flat(procurement_a))
    cols_order = [2, 0, 3, 1]
    add_topsis("at_procurement_cols", "col_permutation", 4, 4,
               _flat([[row[j] for j in cols_order] for row in decisions]),
               [dirs4[j] for j in cols_order], 4,
               [procurement_a[i][j] for i in cols_order for j in cols_order])
    add_topsis("at_procurement_reverse", "permutation", 4, 4,
               _flat(decisions[::-1]), dirs4, 4,
               _flat([row[::-1] for row in procurement_a[::-1]]))

    add_topsis("at_n1", "order_low", 2, 1, [1.0, 2.0], [0], 1, [1.0])
    add_topsis("at_n2", "order_low", 2, 2, [2.0, 5.0, 4.0, 1.0], [0, 1],
               2, [1.0, 2.5, 0.4, 1.0])

    add_topsis("at_inconsistent", "inconsistent", 3, 3,
               [1.0, 7.0, 1.0, 3.0, 7.0, 3.0, 1.0, 7.0, 1.0], [0, 0, 1],
               3, [1.0, 8.0, 0.125, 0.125, 1.0, 8.0, 8.0, 0.125, 1.0])
    add_topsis("at_criteria_mismatch", "criteria_mismatch", 3, 3,
               [1.0, 7.0, 1.0, 3.0, 7.0, 3.0, 1.0, 7.0, 1.0], [0, 0, 1],
               2, [1.0, 2.0, 0.5, 1.0])
    add_topsis("at_single_constant", "constant_column", 3, 2,
               [9.0, 5.0, 9.0, 2.0, 9.0, 8.0], [0, 1],
               2, [1.0, 3.0, 1.0 / 3.0, 1.0])
    add_topsis("at_all_constant", "no_variation", 3, 2,
               [4.0, 7.0, 4.0, 7.0, 4.0, 7.0], [0, 1],
               2, [1.0, 2.0, 0.5, 1.0])

    decisions15 = [[float((i + 1) * 3 + (j % 5)) for j in range(15)] for i in range(5)]
    add_topsis("at_order15", "order_high", 5, 15, _flat(decisions15),
               [j % 2 for j in range(15)], 15, _consistent(15))

    # Validation and error-coordinate cases.
    add_topsis("at_decision_nonfinite", "validation", 2, 2,
               [1.0, float("nan"), 2.0, 3.0], [0, 0], 2, [1.0, 2.0, 0.5, 1.0])
    add_topsis("at_judgment_nonfinite", "validation", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0], 2, [1.0, float("inf"), 0.5, 1.0])
    add_topsis("at_judgment_nonpositive", "validation", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0], 2, [1.0, 2.0, 0.0, 1.0])
    add_topsis("at_judgment_diagonal", "validation", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0], 2, [1.2, 2.0, 0.5, 1.0])
    add_topsis("at_judgment_nonreciprocal", "validation", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0], 2, [1.0, 2.0, 0.6, 1.0])
    add_topsis("at_judgment_shape", "validation", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0], 2, [1.0, 2.0, 0.5])
    add_topsis("at_order16_invalid", "validation", 2, 16,
               [float((i // 16) * 5 + i % 7) for i in range(32)],
               [i % 2 for i in range(16)], 16,
               [1.0 if i // 16 == i % 16 else 0.5 for i in range(256)])
    add_topsis("at_order16_no_variation", "validation", 2, 16,
               [7.0] * 32, [0] * 16, 16,
               [1.0 if i // 16 == i % 16 else 0.5 for i in range(256)])
    return cases


def _validate_judgment(size: int, values: list[float]) -> str | None:
    if size == 0 or size > 15:
        return "AhpError.InvalidSize"
    if len(values) != size * size:
        return "AhpError.InvalidShape"
    for k, x in enumerate(values):
        if not math.isfinite(x):
            return f"AhpError.NonFinite {k // size} {k % size}"
        if x <= 0.0:
            return f"AhpError.NonPositive {k // size} {k % size}"
    for i in range(size):
        if abs(values[i * size + i] - 1.0) > 1e-12:
            return f"AhpError.InvalidDiagonal {i} {i}"
        for j in range(i + 1, size):
            x = values[i * size + j]
            y = values[j * size + i]
            if (x > 2.0 and y > 1.0) or (y > 2.0 and x > 1.0):
                return f"AhpError.NonReciprocal {i} {j}"
            if abs(x * y - 1.0) > 1e-12:
                return f"AhpError.NonReciprocal {i} {j}"
    return None


def _ahp_fields(result: dict) -> dict:
    return {
        "lambda_max": result["lambda_max"],
        "iterations": None,
        "residual": result["residual"],
        "consistency_index": result["consistency_index"],
        "consistency_ratio": result["consistency_ratio"],
        "status": result["status"],
    }


def oracle(case: AhpCase) -> dict:
    if case.op == "ahp_weights":
        err = _validate_judgment(case.size, case.values or [])
        if err:
            return {"error": err}
        n = case.size
        rows = [[(case.values or [])[i * n + j] for j in range(n)] for i in range(n)]
        r = reference(rows, case.digits)
        return {"weights": r["weights"], **_ahp_fields(r)}

    jsize = case.judgment_size if case.judgment_size is not None else case.cols
    if jsize != case.cols:
        return {"error": "AhpError.CriteriaMismatch"}
    z = ref_normalize(case.rows, case.cols, case.values or [], case.directions or [])
    if "error" in z:
        return z
    err = _validate_judgment(jsize, case.judgment or [])
    if err:
        return {"error": err}
    n = jsize
    jrows = [[(case.judgment or [])[i * n + j] for j in range(n)] for i in range(n)]
    ahp = reference(jrows, case.digits)
    if ahp["status"] == "Failed":
        return {"error": "AhpError.Inconsistent"}
    decision_rows = [[(case.values or [])[i * case.cols + j] for j in range(case.cols)]
                     for i in range(case.rows)]
    evaluation = evaluate(decision_rows, case.directions or [], ahp["weights"])
    return {
        "normalized": z["values"],
        "constant": [1 if x else 0 for x in z["constant"]],
        "ahp_weights": ahp["weights"],
        **_ahp_fields(ahp),
        "weights": evaluation["weights"],
        "d_plus": evaluation["d_plus"],
        "d_minus": evaluation["d_minus"],
        "scores": evaluation["scores"],
        "ranks": evaluation["ranks"],
    }


def _num(x: float) -> float | str:
    if math.isfinite(x):
        return x
    return "NaN" if math.isnan(x) else str(x).replace("inf", "Infinity")


def request(case: AhpCase) -> dict:
    if case.op == "ahp_weights":
        return {"op": "ahp_weights", "size": case.size,
                "values": [_num(x) for x in (case.values or [])]}
    jsize = case.judgment_size if case.judgment_size is not None else case.cols
    return {
        "op": "ahp_topsis", "rows": case.rows, "cols": case.cols,
        "values": [_num(x) for x in (case.values or [])],
        "directions": list(case.directions or []),
        "judgment": {"size": jsize, "values": [_num(x) for x in (case.judgment or [])]},
    }


def bits(x: float) -> str:
    return str(f64_to_bits(x))


BLOOD_RUNNER_SRC = r'''namespace mcdm

priv fn push_bits(mut out: std.bytes.Bytes, x: f64) {
    out.push_u64(std.f64.to_bits(x))
    out.push_str("\n")
}

priv fn push_int(mut out: std.bytes.Bytes, x: u64) {
    out.push_u64(x)
    out.push_str("\n")
}

priv fn push_ratio(mut out: std.bytes.Bytes, r: Option<f64>) {
    if r.is_none() {
        out.push_str("NONE\n")
    } else {
        push_bits(mut out, r.unwrap_or(0.0))
    }
}

priv fn push_status(mut out: std.bytes.Bytes, s: ConsistencyStatus) {
    if s == .NotApplicable { out.push_str("NotApplicable\n") }
    else if s == .Passed { out.push_str("Passed\n") }
    else { out.push_str("Failed\n") }
}

priv fn push_ahp(mut out: std.bytes.Bytes, r: AhpResult) {
    push_bits(mut out, r.lambda_max)
    push_int(mut out, r.iterations)
    push_bits(mut out, r.residual)
    push_bits(mut out, r.consistency_index)
    push_ratio(mut out, r.consistency_ratio)
    push_status(mut out, r.status)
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
            let op = lines[pos]
            pos = pos + 1
            if op == "W" {
                let size = std.num.parse_u64(lines[pos])?
                let vlen = std.num.parse_u64(lines[pos + 1])?
                pos = pos + 2
                let vals = Vec.with_capacity<f64>(vlen)
                for _ in 0..vlen {
                    let b = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    vals.push(std.f64.from_bits(b))
                }
                try {
                    let r = ahp_weights(JudgmentMatrix { size: size, values: move vals })?
                    out.push_str("OK_AHP\n")
                    for x in r.weights { push_bits(mut out, x) }
                    push_ahp(mut out, r)
                } catch {
                    AhpError.InvalidSize => out.push_str("ERR AhpError.InvalidSize\n"),
                    AhpError.InvalidShape => out.push_str("ERR AhpError.InvalidShape\n"),
                    AhpError.NonFinite { row, col } => {
                        out.push_str("ERR AhpError.NonFinite ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.NonPositive { row, col } => {
                        out.push_str("ERR AhpError.NonPositive ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.InvalidDiagonal { row, col } => {
                        out.push_str("ERR AhpError.InvalidDiagonal ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.NonReciprocal { row, col } => {
                        out.push_str("ERR AhpError.NonReciprocal ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.InvalidTolerance => out.push_str("ERR AhpError.InvalidTolerance\n"),
                    AhpError.InvalidIterationLimit => out.push_str("ERR AhpError.InvalidIterationLimit\n"),
                    AhpError.InvalidThreshold => out.push_str("ERR AhpError.InvalidThreshold\n"),
                    AhpError.NonConvergence => out.push_str("ERR AhpError.NonConvergence\n"),
                    AhpError.NumericFailure => out.push_str("ERR AhpError.NumericFailure\n"),
                    AhpError.CriteriaMismatch => out.push_str("ERR AhpError.CriteriaMismatch\n"),
                    AhpError.Inconsistent => out.push_str("ERR AhpError.Inconsistent\n"),
                }
            } else {
                let rows = std.num.parse_u64(lines[pos])?
                let cols = std.num.parse_u64(lines[pos + 1])?
                let vlen = std.num.parse_u64(lines[pos + 2])?
                pos = pos + 3
                let vals = Vec.with_capacity<f64>(vlen)
                for _ in 0..vlen {
                    let b = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    vals.push(std.f64.from_bits(b))
                }
                let dlen = std.num.parse_u64(lines[pos])?
                pos = pos + 1
                let dirs = Vec.with_capacity<Direction>(dlen)
                for _ in 0..dlen {
                    let d = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    dirs.push(if d == 0 { .Benefit } else { .Cost })
                }
                let jsize = std.num.parse_u64(lines[pos])?
                let jlen = std.num.parse_u64(lines[pos + 1])?
                pos = pos + 2
                let cmp = Vec.with_capacity<f64>(jlen)
                for _ in 0..jlen {
                    let b = std.num.parse_u64(lines[pos])?
                    pos = pos + 1
                    cmp.push(std.f64.from_bits(b))
                }
                try {
                    let r = ahp_topsis(
                        DecisionMatrix { rows: rows, cols: cols, values: move vals, directions: move dirs },
                        JudgmentMatrix { size: jsize, values: move cmp }
                    )?
                    out.push_str("OK_AT\n")
                    for x in r.normalized.values { push_bits(mut out, x) }
                    for c in r.normalized.constant { push_int(mut out, if c { 1 } else { 0 }) }
                    for x in r.ahp.weights { push_bits(mut out, x) }
                    push_ahp(mut out, r.ahp)
                    for x in r.evaluation.weights { push_bits(mut out, x) }
                    for x in r.evaluation.d_plus { push_bits(mut out, x) }
                    for x in r.evaluation.d_minus { push_bits(mut out, x) }
                    for x in r.evaluation.scores { push_bits(mut out, x) }
                    for rk in r.evaluation.ranks { push_int(mut out, rk) }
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
                    AhpError.InvalidSize => out.push_str("ERR AhpError.InvalidSize\n"),
                    AhpError.InvalidShape => out.push_str("ERR AhpError.InvalidShape\n"),
                    AhpError.NonFinite { row, col } => {
                        out.push_str("ERR AhpError.NonFinite ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.NonPositive { row, col } => {
                        out.push_str("ERR AhpError.NonPositive ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.InvalidDiagonal { row, col } => {
                        out.push_str("ERR AhpError.InvalidDiagonal ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.NonReciprocal { row, col } => {
                        out.push_str("ERR AhpError.NonReciprocal ")
                        out.push_u64(row)
                        out.push_str(" ")
                        out.push_u64(col)
                        out.push_str("\n")
                    },
                    AhpError.InvalidTolerance => out.push_str("ERR AhpError.InvalidTolerance\n"),
                    AhpError.InvalidIterationLimit => out.push_str("ERR AhpError.InvalidIterationLimit\n"),
                    AhpError.InvalidThreshold => out.push_str("ERR AhpError.InvalidThreshold\n"),
                    AhpError.NonConvergence => out.push_str("ERR AhpError.NonConvergence\n"),
                    AhpError.NumericFailure => out.push_str("ERR AhpError.NumericFailure\n"),
                    AhpError.CriteriaMismatch => out.push_str("ERR AhpError.CriteriaMismatch\n"),
                    AhpError.Inconsistent => out.push_str("ERR AhpError.Inconsistent\n"),
                }
            }
        }
        std.sys.write_text("batch_out.txt", out.to_str()?)?
    }
}
'''


def write_native_input(path: Path, cases: list[AhpCase]) -> None:
    lines = [str(len(cases))]
    for c in cases:
        if c.op == "ahp_weights":
            vals = c.values or []
            lines.extend(["W", str(c.size), str(len(vals))])
            lines.extend(bits(float(x)) for x in vals)
        else:
            vals = c.values or []
            dirs = c.directions or []
            cmp = c.judgment or []
            jsize = c.judgment_size if c.judgment_size is not None else c.cols
            lines.extend(["T", str(c.rows), str(c.cols), str(len(vals))])
            lines.extend(bits(float(x)) for x in vals)
            lines.append(str(len(dirs)))
            lines.extend(str(d) for d in dirs)
            lines.extend([str(jsize), str(len(cmp))])
            lines.extend(bits(float(x)) for x in cmp)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_native_output(path: Path, cases: list[AhpCase]) -> list[dict]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pos = 0
    results: list[dict] = []
    for c in cases:
        tag = lines[pos]
        pos += 1
        if tag.startswith("ERR "):
            results.append({"error": tag[4:]})
            continue
        if c.op == "ahp_weights":
            if tag != "OK_AHP":
                raise RuntimeError(f"Unexpected tag {tag!r} for {c.case_id}")
            n = c.size
            weights = [bits_to_f64(int(lines[pos + k])) for k in range(n)]
            pos += n
            scalars = _parse_ahp(lines, pos)
            pos = scalars[1]
            results.append({"weights": weights, **scalars[0]})
        else:
            if tag != "OK_AT":
                raise RuntimeError(f"Unexpected tag {tag!r} for {c.case_id}")
            n, r, m = c.rows * c.cols, c.rows, c.cols
            norm = [bits_to_f64(int(lines[pos + k])) for k in range(n)]
            pos += n
            const = [int(lines[pos + k]) for k in range(m)]
            pos += m
            ahpw = [bits_to_f64(int(lines[pos + k])) for k in range(m)]
            pos += m
            scalars = _parse_ahp(lines, pos)
            pos = scalars[1]
            fields = {"normalized": norm, "constant": const, "ahp_weights": ahpw, **scalars[0]}
            for name in ("weights",):
                fields[name] = [bits_to_f64(int(lines[pos + k])) for k in range(m)]
                pos += m
            for name in ("d_plus", "d_minus", "scores"):
                fields[name] = [bits_to_f64(int(lines[pos + k])) for k in range(r)]
                pos += r
            fields["ranks"] = [int(lines[pos + k]) for k in range(r)]
            pos += r
            results.append(fields)
    if pos != len(lines):
        raise RuntimeError(f"Unparsed native output lines: {len(lines) - pos}")
    return results


def _parse_ahp(lines: list[str], pos: int) -> tuple[dict, int]:
    lam = bits_to_f64(int(lines[pos]))
    iterations = int(lines[pos + 1])
    residual = bits_to_f64(int(lines[pos + 2]))
    ci = bits_to_f64(int(lines[pos + 3]))
    cr_token = lines[pos + 4]
    cr = None if cr_token == "NONE" else bits_to_f64(int(cr_token))
    status = lines[pos + 5]
    pos += 6
    return ({"lambda_max": lam, "iterations": iterations, "residual": residual,
             "consistency_index": ci, "consistency_ratio": cr, "status": status}, pos)


def native_batch(directory: Path, cases: list[AhpCase]) -> list[dict]:
    package = ROOT / "packages" / "mcdm"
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
        exe = work / ("runner.exe" if sys.platform == "win32" else "runner")
        subprocess.run(["blood", "build", "mcdm.main", "-o", str(exe), "--release"],
                       cwd=work, check=True)
        subprocess.run([str(exe)], cwd=work, check=True)
        return parse_native_output(work / "batch_out.txt", cases)


def prepare_ahp(directory: Path) -> tuple[list[str], list[dict], list[dict], list[dict]]:
    """Return (ids, requests, native_results, oracle_results) in corpus order."""
    cases = build_cases()
    native = native_batch(directory, cases)
    decimal = [oracle(c) for c in cases]
    return [c.case_id for c in cases], [request(c) for c in cases], native, decimal
