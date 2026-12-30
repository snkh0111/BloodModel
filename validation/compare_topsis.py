"""Independent high-precision parity suite for extreme TOPSIS values.

Generates a deterministic case set with exact binary64 inputs (subnormal and
normal boundaries, extreme weights, constant/zero-weight columns, one-sided and
both-sided tiny distances, true ties and tolerance boundaries, weight scaling
and row/column permutations).  The Python oracle uses exact Fractions plus
Decimal square roots at two precisions to verify precision convergence.

Both VM and native Blood tests are compiled in an isolated copy of packages/mcdm.
The VM run verifies tolerances and exact ranks; the native run serializes actual
binary64 bits so this script can report zero-value classifications, bit
patterns, absolute/relative errors, ULP distances and rank agreement.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, localcontext
import math
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import tempfile

from topsis_reference import (
    DELTA,
    HALF_DELTA,
    distance_above_half_delta,
    max_relative_difference,
    reference_topsis,
    score_above_half_delta,
    weight_above_half_delta,
)

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent / "packages" / "mcdm"
SEED = 20261230
DIGITS_LOW = 120
DIGITS_HIGH = 220
NL = chr(10)
TOL_REL = Decimal("5e-13")
TOL_ABS = 2 * Decimal(DELTA.numerator) / Decimal(DELTA.denominator)
MIN_NORMAL = math.ldexp(1.0, -1022)
MAX_F64 = sys.float_info.max


def bits_to_f64(bits: int) -> float:
    return struct.unpack(">d", int(bits).to_bytes(8, "big"))[0]


def f64_to_bits(value: float) -> int:
    return int.from_bytes(struct.pack(">d", float(value)), "big")


def delta(k: int) -> float:
    return math.ldexp(float(k), -1074)


def lit(x: float) -> str:
    return f"std.f64.from_bits({f64_to_bits(x)}u64)"


def vec_lit(xs: list[float]) -> str:
    return "[" + ", ".join(lit(x) for x in xs) + "]"


@dataclass
class Case:
    label: str
    category: str
    rows: int
    cols: int
    values: list[float]
    weights: list[float]
    tags: set[str] = field(default_factory=set)
    group: str = ""

    @property
    def constant(self) -> list[bool]:
        return [all(self.values[i * self.cols + j] == self.values[j]
                    for i in range(self.rows)) for j in range(self.cols)]


def make_case(label, category, rows, cols, values, weights, **kw):
    assert len(values) == rows * cols, label
    assert len(weights) == cols, label
    for x in values:
        assert math.isfinite(x) and 0.0 <= x <= 1.0, (label, x)
    for w in weights:
        assert math.isfinite(w) and w >= 0.0, (label, w)
    constant = [all(values[i * cols + j] == values[j] for i in range(rows))
                for j in range(cols)]
    if not any(not constant[j] and weights[j] > 0.0 for j in range(cols)):
        raise AssertionError(f"inactive weights: {label}")
    return Case(label, category, rows, cols, values, weights, **kw)


def build_cases() -> list[Case]:
    cases: list[Case] = []

    def add(label, category, rows, cols, values, weights, **kw):
        cases.append(make_case(label, category, rows, cols, values, weights, **kw))

    # --- analytic and hand cases -------------------------------------------------
    t1_vals = [1.0, 0.0, 0.0, 0.0, 1.0, 1.0]
    add("T1", "analytic", 2, 3, t1_vals, [delta(2), 1.5, 1.5], tags={"t1"})
    add("T1_k1", "analytic", 2, 3, t1_vals, [delta(1), 1.5, 1.5])
    add("T1_k3", "analytic", 2, 3, t1_vals, [delta(3), 1.5, 1.5])
    add("T1_k4", "analytic", 2, 3, t1_vals, [delta(4), 1.5, 1.5])
    add("T1_k5", "analytic", 2, 3, t1_vals, [delta(5), 1.5, 1.5])
    add("T1_huge", "analytic", 2, 3, t1_vals, [1e308, 1e308, 1e308])
    add("T1_tiny_huge", "analytic", 2, 3, t1_vals, [delta(2), 1e308, 1e308])
    add("T2", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)], [1.0, 1.0], tags={"t2"})
    add("T3", "analytic", 2, 2, [0.75, 0.0, 0.0, 1.0], [1.0, 1.0], tags={"t3"})
    add("T2_huge_w", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)],
        [1e308, 1e308])
    add("T2_tiny_w", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)],
        [1e-300, 1e-300])
    add("T2_ratio_1_3", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)], [1.0, 3.0])
    add("T2_ratio_3_1", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)], [3.0, 1.0])
    add("T2_ratio_2_3", "analytic", 2, 2, [delta(3), 0.0, 0.0, delta(4)], [2.0, 3.0])

    for k in (1, 2, 5, 10, 25, 60, 100, 200, 400, 600, 800, 1000, 1060, 1070, 1072):
        add(f"T2_pow2_{k}", "analytic", 2, 2,
            [math.ldexp(3.0, k - 1074), 0.0, 0.0, math.ldexp(4.0, k - 1074)],
            [1.0, 1.0])

    # Single criterion with different weights (score equals normalized position).
    for i, w in enumerate((1.0, 1e308, delta(3), 1e-300)):
        add(f"single_col_{i}", "analytic", 5, 1, [0.0, 0.25, 0.5, 0.75, 1.0], [w])

    # Constant columns and zero weights combined with tiny values.
    add("const_zero_tiny", "zero_semantics", 3, 3,
        [0.0, 0.5, 3.0e-5, delta(3), 0.25, 0.5, 1.0, 0.5, delta(7)],
        [0.0, 1.0, delta(2)])
    add("const_positive_weight", "zero_semantics", 3, 3,
        [0.5, 0.0, delta(2), 0.5, delta(3), delta(4), 0.5, 1.0, 0.5],
        [5.0, 2.0, 1.0])
    add("zero_active_weight", "zero_semantics", 3, 2,
        [0.0, 0.0, 0.0, 0.5, 1.0, 1.0], [0.0, 7.0])
    add("one_side_zero_exact", "zero_semantics", 4, 2,
        [0.0, 0.0, 1.0, 1.0, 0.0, 1.0, 1.0, 0.0], [1.0, 1.0])
    add("one_side_zero_subnormal", "zero_semantics", 3, 2,
        [0.0, 0.0, delta(5), delta(5), 0.0, delta(5)], [1.0, 1.0])
    # Weighted gap exactly delta/2 (rounds to zero by nearest-even) on one side.
    add("final_underflow_half_delta", "final_underflow", 2, 1,
        [0.0, delta(1)], [0.5])
    # Weighted gap delta*delta*3: far below the rounding boundary; score = 1.
    add("final_underflow_product", "final_underflow", 2, 2,
        [0.0, 0.0, delta(3), 1.0], [delta(2), 1.5])
    # Very small nonzero distance on one side, normal distance on the other.
    add("tiny_one_side_normal_other", "final_underflow", 2, 2,
        [1.0, 0.0, 0.0, 1.0], [delta(2), 1.5])
    # Both sides tiny, one below output rounding while the other is normal.
    add("single_subnormal_distance", "final_underflow", 2, 2,
        [0.0, 0.0, delta(3), 0.0], [1.0, 1.0])

    # --- subnormal / normal boundary --------------------------------------------
    min_norm_bits = 1 << 52
    boundary_pool = [
        0.0, delta(1), delta(2), delta(3), delta(4), delta(5), delta(17),
        delta(1023), delta(1024), bits_to_f64(min_norm_bits - 1),
        bits_to_f64(min_norm_bits), bits_to_f64(min_norm_bits + 1),
        bits_to_f64(min_norm_bits + 17), math.ldexp(1.0, -600),
        0.25, 0.5, 0.75, bits_to_f64((1 << 52) - 1), 1.0,
    ]
    # Exhaustive adjacent pairs from the boundary pool as 2-row single columns.
    for idx in range(len(boundary_pool) - 1):
        pair = [boundary_pool[idx], boundary_pool[idx + 1]]
        add(f"boundary_pair_{idx}", "boundary", 2, 1, pair, [1.0])
    # 3-row single columns with min normal in the middle.
    for idx in range(0, len(boundary_pool) - 2, 2):
        tri = [boundary_pool[idx], boundary_pool[idx + 1], boundary_pool[idx + 2]]
        add(f"boundary_triple_{idx}", "boundary", 3, 1, tri, [3.0])

    rng = random.Random(SEED)
    sub_k = [1, 2, 3, 4, 5, 7, 11, 17, 31, 63, 127, 255, 511, 1023]
    normal_vals = [0.0, 0.25, 0.5, 0.75, 1.0, 1.0 - math.ldexp(1.0, -52)]
    weight_pool = [0.0, delta(1), delta(2), delta(3), delta(5), 1e-300,
                   1e-100, 1e-16, 0.5, 1.0, 3.0, 1e100, 1e308]

    # --- random extreme-weight cases --------------------------------------------
    for idx in range(24):
        rows = rng.randint(2, 4)
        cols = rng.randint(2, 4)
        values = []
        for i in range(rows):
            for j in range(cols):
                if rng.random() < 0.35:
                    values.append(0.0)
                elif rng.random() < 0.5:
                    values.append(rng.choice(normal_vals))
                else:
                    values.append(delta(rng.choice(sub_k)))
        # Force one varied normal-scale column and, on some cases, a constant column.
        for i in range(rows):
            values[i * cols] = float(i) / float(rows - 1)
        if idx % 4 == 0:
            const_val = 0.5 if idx % 8 == 0 else delta(3)
            for i in range(rows):
                values[i * cols + cols - 1] = const_val
        weights = [rng.choice(weight_pool) for _ in range(cols)]
        if not any(not all(values[i * cols + j] == values[j] for i in range(rows))
                   and weights[j] > 0.0 for j in range(cols)):
            weights[0] = 1.0
        add(f"extreme_w_{idx}", "extreme_weights", rows, cols, values, weights)

    # --- both-sided tiny subnormal matrices -------------------------------------
    for idx in range(24):
        rows = rng.randint(2, 3)
        cols = rng.randint(2, 3)
        values = []
        for i in range(rows):
            for j in range(cols):
                if rng.random() < 0.3:
                    values.append(0.0)
                else:
                    values.append(delta(rng.choice(sub_k)))
        # Ensure each column is nonconstant for at least one column.
        values[0] = 0.0
        if rows > 1:
            values[(rows - 1) * cols] = delta(rng.choice([1, 2, 3, 4, 5, 9]))
        weights = rng.choice([[1.0] * cols, [1.0] + [3.0] * (cols - 1),
                              [delta(2), 1.5, 1.5][:cols],
                              [2.0, 3.0, 1.0][:cols]])
        if not any(not all(values[i * cols + j] == values[j] for i in range(rows))
                   and weights[j] > 0.0 for j in range(cols)):
            weights[0] = 1.0
        add(f"tiny_both_{idx}", "tiny_both", rows, cols, values, weights)

    # --- random boundary mixes ---------------------------------------------------
    for idx in range(16):
        rows = rng.randint(2, 4)
        cols = rng.randint(2, 3)
        values = [rng.choice(boundary_pool) for _ in range(rows * cols)]
        for i in range(rows):
            values[i * cols] = boundary_pool[(idx + i) % len(boundary_pool)]
        weights = [rng.choice(weight_pool) for _ in range(cols)]
        if not any(not all(values[i * cols + j] == values[j] for i in range(rows))
                   and weights[j] > 0.0 for j in range(cols)):
            weights[0] = 1.0
        add(f"boundary_mix_{idx}", "boundary", rows, cols, values, weights)

    # --- true ties and tie-tolerance boundaries ---------------------------------
    tie_vals = [0.0, 0.5, 0.5 + 0.8e-12, 0.5 + 1.6e-12, 0.5 + 3.2e-12, 1.0]
    add("tie_tolerance_ladder", "ties_tolerance", 6, 1, tie_vals, [1.0])
    add("tie_tolerance_wide", "ties_tolerance", 6, 1, tie_vals, [1e308])
    add("duplicate_rows_tie", "ties_tolerance", 4, 2,
        [0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 0.25, 0.75], [1.0, 2.0])
    near_vals = [0.0, 1.0, 0.5, bits_to_f64(f64_to_bits(0.5) + 1),
                 bits_to_f64(f64_to_bits(0.5) + 2)]
    add("tie_adjacent_bits", "ties_tolerance", 5, 1, near_vals, [1.0])

    # --- weight scaling and row/column permutation groups -----------------------
    bases = [
        ("perm_base_a", 3, 3, [0.0, 0.25, 0.75, 0.5, 1.0, 0.25, 1.0, 0.0, 0.5],
         [1.0, 3.0, 2.0]),
        ("perm_base_b", 3, 2, [0.0, delta(3), delta(4), delta(2), 0.75, 0.25],
         [1.0, 1.0, 2.0][:2]),
        ("perm_base_c", 4, 3,
         [0.0, 0.5, 1.0, 0.25, 0.75, 0.5, 1.0, 0.0, 0.25, 0.5, 1.0, 0.0],
         [1e-300, 1.0, 1e100]),
    ]
    for name, rows, cols, vals, ws in bases:
        base = add(name, "scaling_perm", rows, cols, vals, ws, group=name)
        # Weight scaling by a power of two while staying finite.
        k = 1
        while max(ws) * math.ldexp(1.0, k) <= MAX_F64 and k < 900:
            k += 1
        k -= 1
        if k > 0:
            add(name + "_wscale", "scaling_perm", rows, cols, vals,
                [w * math.ldexp(1.0, k) for w in ws], group=name)
        # Row reversal.
        rev = []
        for i in range(rows - 1, -1, -1):
            rev.extend(vals[i * cols:(i + 1) * cols])
        add(name + "_rowrev", "scaling_perm", rows, cols, rev, ws, group=name)
        # Column reversal with matching weight reversal.
        colrev = []
        for i in range(rows):
            for j in range(cols - 1, -1, -1):
                colrev.append(vals[i * cols + j])
        add(name + "_colrev", "scaling_perm", rows, cols, colrev, list(reversed(ws)),
            group=name)
    return cases


# ---------------------------------------------------------------------------
# Blood test generation and execution
# ---------------------------------------------------------------------------

PRELUDE = """namespace mcdm
priv fn oracle_check(actual: Vec<f64>, expected: Vec<f64>, flags: Vec<u64>) {
    assert actual.len() == expected.len()
    let tiny2 = std.f64.from_bits(2u64)
    for i in 0..actual.len() {
        let x = actual[i]
        let e = expected[i]
        assert std.f64.is_finite(x)
        let limit = tiny2 + 5e-13 * std.f64.abs(e)
        if flags[i] == 1u64 {
            assert std.f64.to_bits(x) == 0u64
        }
        if flags[i] == 2u64 {
            assert std.f64.abs(x - e) <= limit
        }
        if flags[i] == 3u64 {
            assert x > 0.0 && std.f64.abs(x - e) <= limit
        }
    }
}
"""


def classify_value(case: Case, field: str, index: int, ref: dict) -> tuple[bool, bool]:
    """Return (is_exact_zero, requires_nonzero) from exact reference fractions."""
    if field == "weights":
        w = ref["weights_exact"][index]
        return w == 0, weight_above_half_delta(w)
    row = ref["rows_exact"][index]
    if field == "d_plus":
        return row["d_plus_sq"] == 0, distance_above_half_delta(row["d_plus_sq"])
    if field == "d_minus":
        return row["d_minus_sq"] == 0, distance_above_half_delta(row["d_minus_sq"])
    if field == "scores":
        return row["d_minus_sq"] == 0, score_above_half_delta(
            row["d_plus_sq"], row["d_minus_sq"])
    raise ValueError(field)


def reference_fields(case: Case, ref: dict):
    return {
        "weights": ref["weights"],
        "d_plus": ref["d_plus"],
        "d_minus": ref["d_minus"],
        "scores": ref["scores"],
    }


def build_test(index: int, case: Case, ref: dict, engine: str) -> str:
    const = "[" + ", ".join("true" if c else "false" for c in case.constant) + "]"
    lines = [
        f'test "Topsis extreme oracle {index}" {{',
        f"    let m = NormalizedMatrix {{ rows: {case.rows}, cols: {case.cols}, "
        f"values: {vec_lit(case.values)}, constant: {const} }}",
        f"    let w: Vec<f64> = {vec_lit(case.weights)}",
        "    let r = topsis(m, w)?",
    ]
    field_data = reference_fields(case, ref)
    for field in ("weights", "d_plus", "d_minus", "scores"):
        expected = []
        flags = []
        for idx, value in enumerate(field_data[field]):
            is_zero, must_nonzero = classify_value(case, field, idx, ref)
            expected.append(float(value))
            if is_zero:
                flags.append(1)
            elif must_nonzero:
                flags.append(3)
            else:
                flags.append(2)
        lines.append(
            f"    oracle_check(r.{field}.clone(), {vec_lit(expected)}, "
            f"[{', '.join(f'{f}u64' for f in flags)}])")
    lines.append("    assert r.ranks == [" + ", ".join(str(x) for x in ref["ranks"]) + "]")
    if engine == "native":
        lines.append("    let out = std.bytes.Bytes.with_capacity(4096)")
        for field in ("weights", "d_plus", "d_minus", "scores"):
            length = {"weights": case.cols, "d_plus": case.rows,
                      "d_minus": case.rows, "scores": case.rows}[field]
            for i in range(length):
                lines.append(f"    out.push_u64(std.f64.to_bits(r.{field}[{i}]))")
                lines.append('    out.push_str("' + chr(92) + 'n")')
        for i in range(case.rows):
            lines.append(f"    out.push_u64(r.ranks[{i}])")
            lines.append('    out.push_str("' + chr(92) + 'n")')
        lines.append(
            f'    provide {{ std.sys.Host }} '
            f'{{ std.sys.write_text("{index}.txt", out.to_str()?)? }}')
    lines.append("}")
    return NL.join(lines)


def run_engine(engine: str, cases: list[Case], refs: list[dict]) -> dict | None:
    source = PRELUDE + NL + NL.join(build_test(i, c, r, engine)
                                    for i, (c, r) in enumerate(zip(cases, refs))) + NL
    with tempfile.TemporaryDirectory(prefix="bm-topsis-") as directory:
        tmp = Path(directory)
        for source_file in PACKAGE.glob("*.blood"):
            if not source_file.name.endswith("_tests.blood"):
                shutil.copyfile(source_file, tmp / source_file.name)
        (tmp / "oracle_tests.blood").write_text(source, encoding="utf8")
        flags = ["--engine", "vm"] if engine == "vm" else []
        proc = subprocess.run(
            ["blood", "test", *flags, "-k", "Topsis extreme oracle"],
            cwd=tmp, capture_output=True, text=True, timeout=1800)
        if proc.returncode != 0:
            tail = (proc.stdout or "")[-60000:] + NL + (proc.stderr or "")[-4000:]
            raise RuntimeError(f"blood test ({engine}) failed with {proc.returncode}:{NL}{tail}")
        summary = (proc.stdout.strip().splitlines() or [""])[-1]
        print(f"[{engine}] {summary}")
        if engine == "native":
            actual = []
            for i, case in enumerate(cases):
                path = tmp / f"{i}.txt"
                if not path.exists():
                    raise AssertionError((i, case.label, "missing native output"))
                actual.append([int(line) for line in path.read_text(encoding="utf8").splitlines()])
            return {"summary": summary, "outputs": actual}
    return None


def analyze(cases: list[Case], refs: list[dict], outputs: list[list[int]]) -> tuple[dict, list[str]]:
    field_stats = {}
    cat_stats = {}
    failures: list[str] = []
    zero_counts = Counter()
    subnormal_checks = 0
    max_subnormal_ulp = 0
    normal_positive = 0
    rank_matches = 0
    reference_points = 0

    def touch(bucket, key):
        if key not in bucket:
            bucket[key] = {
                "count": 0, "max_abs": Decimal(0), "max_abs_case": "",
                "max_rel": Decimal(0), "max_rel_case": "",
                "max_ulp": 0, "max_ulp_case": "",
            }
        return bucket[key]

    for idx, (case, ref, bits_rows) in enumerate(zip(cases, refs, outputs)):
        expected_lines = case.cols + 4 * case.rows
        if len(bits_rows) != expected_lines:
            failures.append(f"{case.label}: line count {len(bits_rows)} != {expected_lines}")
            continue
        pos = 0
        field_bits = {}
        for field, length in (("weights", case.cols), ("d_plus", case.rows),
                              ("d_minus", case.rows), ("scores", case.rows)):
            field_bits[field] = bits_rows[pos:pos + length]
            pos += length
        ranks_actual = bits_rows[pos:pos + case.rows]
        reference_points += case.cols + 3 * case.rows
        if ranks_actual == ref["ranks"]:
            rank_matches += 1
        else:
            failures.append(f"{case.label}: ranks {ranks_actual} != {ref['ranks']}")
        field_refs = reference_fields(case, ref)
        for field in ("weights", "d_plus", "d_minus", "scores"):
            fs = touch(field_stats, field)
            cs = touch(cat_stats, case.category)
            for i, bit in enumerate(field_bits[field]):
                fs["count"] += 1
                cs["count"] += 1
                actual = bits_to_f64(bit)
                if not math.isfinite(actual):
                    failures.append(f"{case.label}.{field}[{i}] non-finite {actual}")
                    continue
                is_zero, must_nonzero = classify_value(case, field, i, ref)
                ref_dec = field_refs[field][i]
                ref_f64 = float(ref_dec)
                if is_zero:
                    zero_counts["exact_zero"] += 1
                    if bit != 0:
                        failures.append(
                            f"{case.label}.{field}[{i}] structural zero expected, got {actual!r}")
                    continue
                if not must_nonzero:
                    zero_counts["final_underflow_allowed"] += 1
                    if bit == 0:
                        zero_counts["final_underflow_zero"] += 1
                    if abs(actual) > 2 * float(DELTA):
                        failures.append(
                            f"{case.label}.{field}[{i}] final underflow too large {actual!r}")
                    continue
                if bit == 0:
                    failures.append(
                        f"{case.label}.{field}[{i}] hidden zero; reference {ref_dec}")
                    continue
                if actual < 0:
                    failures.append(f"{case.label}.{field}[{i}] negative {actual!r}")
                    continue
                with localcontext() as ctx:
                    ctx.prec = DIGITS_HIGH
                    diff = abs(Decimal(actual) - ref_dec)
                    limit = TOL_ABS + TOL_REL * abs(ref_dec)
                    relative = diff / abs(ref_dec)
                ulp = abs(bit - f64_to_bits(ref_f64)) if f64_to_bits(ref_f64) != 0 else bit
                if diff > limit:
                    failures.append(
                        f"{case.label}.{field}[{i}] error {float(diff):.3e} > "
                        f"{float(limit):.3e} actual={actual!r} ref={ref_dec}")
                for st in (fs, cs):
                    if diff > st["max_abs"]:
                        st["max_abs"] = diff
                        st["max_abs_case"] = f"{case.label}[{i}]"
                    if ref_dec >= Decimal(MIN_NORMAL) and relative > st["max_rel"]:
                        st["max_rel"] = relative
                        st["max_rel_case"] = f"{case.label}[{i}]"
                    if ulp > st["max_ulp"]:
                        st["max_ulp"] = ulp
                        st["max_ulp_case"] = f"{case.label}[{i}]"
                if abs(ref_dec) < Decimal(MIN_NORMAL):
                    subnormal_checks += 1
                    max_subnormal_ulp = max(max_subnormal_ulp, ulp)
                else:
                    normal_positive += 1
    summary = {
        "cases": len(cases),
        "reference_points": reference_points,
        "rank_matches": rank_matches,
        "field_stats": field_stats,
        "category_stats": cat_stats,
        "zero_counts": zero_counts,
        "subnormal_checks": subnormal_checks,
        "max_subnormal_ulp": max_subnormal_ulp,
        "normal_positive": normal_positive,
    }
    return summary, failures


def main() -> None:
    parser = argparse.ArgumentParser(description="Extreme TOPSIS high-precision parity suite.")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--skip-vm", action="store_true")
    args = parser.parse_args()
    cases = build_cases()
    refs = []
    max_conv = Decimal(0)
    for case in cases:
        low = reference_topsis(case.rows, case.cols, case.values, case.constant,
                               case.weights, digits=DIGITS_LOW)
        high = reference_topsis(case.rows, case.cols, case.values, case.constant,
                                case.weights, digits=DIGITS_HIGH)
        diff = max_relative_difference(low, high)
        if diff > max_conv:
            max_conv = diff
        if diff > Decimal("1e-80"):
            raise SystemExit(f"precision convergence failed for {case.label}: {diff}")
        refs.append(high)
    print(f"Cases: {len(cases)} | precision convergence max rel diff: {max_conv:.3e}")

    if not args.skip_vm:
        run_engine("vm", cases, refs)
    native = run_engine("native", cases, refs)
    summary, failures = analyze(cases, refs, native["outputs"])
    print(f"Rank matches: {summary['rank_matches']}/{summary['cases']} cases")
    print(f"Exact structural zeros: {summary['zero_counts']['exact_zero']}")
    print(f"Final underflow allowed: {summary['zero_counts']['final_underflow_allowed']} "
          f"(rounded zero: {summary['zero_counts']['final_underflow_zero']})")
    print(f"Mandatory-positive checks: {summary['normal_positive'] + summary['subnormal_checks']} "
          f"(subnormal: {summary['subnormal_checks']}, normal: {summary['normal_positive']})")
    print(f"Subnormal max ULP: {summary['max_subnormal_ulp']}")
    print("\nBy field:")
    print(f"  {'Field':<10} {'Count':>7} {'MaxAbs':>11} {'MaxRel(>=minN)':>16} "
          f"{'MaxULP':>9} {'WorstULP':<28} WorstRel")
    for field in ("weights", "d_plus", "d_minus", "scores"):
        st = summary["field_stats"][field]
        print(f"  {field:<10} {st['count']:>7} {float(st['max_abs']):>11.3e} "
              f"{float(st['max_rel']):>16.3e} {st['max_ulp']:>9} "
              f"{st['max_ulp_case']:<28} {float(st['max_rel']):.3e} {st['max_rel_case']}")
    print("\nBy category:")
    print(f"  {'Category':<20} {'Count':>7} {'MaxAbs':>11} {'MaxRel':>11} {'MaxULP':>8}")
    for cat, st in summary["category_stats"].items():
        print(f"  {cat:<20} {st['count']:>7} {float(st['max_abs']):>11.3e} "
              f"{float(st['max_rel']):>11.3e} {st['max_ulp']:>8}")
    if failures:
        print(f"\nFAILED: {len(failures)} issue(s)")
        for failure in failures[:30]:
            print("  -", failure)
        raise SystemExit(1)
    print("\nPASS: extreme TOPSIS high-precision parity suite passed.")


if __name__ == "__main__":
    main()