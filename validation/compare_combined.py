"""Generate isolated VM/native assertions from the independent combined oracle.

Seed 20261229 retains the original 180 cases: 90 combine_weights/alpha cases,
64 combined_topsis cases and 26 error-state cases. A separate deterministic
extreme-range suite follows, checked at two precisions. Each engine runs in an
isolated temporary copy of packages/mcdm (non-test sources plus generated
oracle_tests.blood).  VM tests assert the standard tolerances and exact ranks;
native tests additionally serialize actual binary64 bit patterns so Python can
compute maximum absolute/relative errors and re-verify every threshold.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
import math
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from mpmath import mp

from combined_reference import (
    DIGITS, MIN_SUBNORMAL, combine_weights, combine_weights_alpha,
    combine_weights_geometric, combine_weights_linear, combined_topsis,
    is_error, to_f64,
)
from m4_suite import bits_to_f64, f64_to_bits

SEED = 20261229
NL = chr(10)
TINY = bits_to_f64(1)
MIN_NORMAL = bits_to_f64(1 << 52)
TARGET_CASES = 180
TARGET_WEIGHT_CASES = 90
TARGET_TOPSIS_CASES = 64
TARGET_ERROR_CASES = 26


@dataclass
class Case:
    label: str
    api: str
    tags: set = field(default_factory=set)
    method: str = ""
    sources: list = field(default_factory=list)
    decl: tuple = None
    coefficients: list = None
    alpha: float = None
    rows: int = 0
    cols: int = 0
    values: list = field(default_factory=list)
    directions: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# literals and Blood source generation
# ---------------------------------------------------------------------------

def lit(x):
    return f"std.f64.from_bits({f64_to_bits(float(x))}u64)"


def bits_vec(xs):
    return "[" + ", ".join(lit(x) for x in xs) + "]"


def flags_vec(flags):
    return "[" + ", ".join(f"{f}u64" for f in flags) + "]"


def wm_literal(decl):
    k, m, flat = decl
    return f"oracle_wm({k}, {m}, {bits_vec(flat)})"


def decision_literal(case):
    dirs = ", ".join(".Cost" if d else ".Benefit" for d in case.directions)
    return (f"DecisionMatrix {{ rows: {case.rows}, cols: {case.cols}, "
            f"directions: [{dirs}], values: {bits_vec(case.values)} }}")


def call_expression(case):
    s = "s"
    if case.api == "combine_linear":
        return f"combine_weights_linear({s}, {bits_vec(case.coefficients or [])})"
    if case.api == "combine_geometric":
        return f"combine_weights_geometric({s}, {bits_vec(case.coefficients or [])})"
    if case.api == "combine":
        tok = ".Linear" if case.method == "linear" else ".Geometric"
        return f"combine_weights({s}, {tok}, {bits_vec(case.coefficients or [])})"
    if case.api == "alpha":
        return f"combine_weights_alpha({s}, {lit(case.alpha)})"
    if case.api == "topsis":
        tok = ".Linear" if case.method == "linear" else ".Geometric"
        return f"combined_topsis(d, {s}, {tok}, {bits_vec(case.coefficients or [])})"
    raise ValueError(case.api)


PARAM_ORDER = {
    "NonFiniteWeight": ("source", "col"),
    "NegativeWeight": ("source", "col"),
    "NonFiniteCoefficient": ("index",),
    "NegativeCoefficient": ("index",),
    "UnrepresentableCoefficient": ("index",),
    "ZeroSourceSum": ("source",),
    "NonFinite": ("row", "col"),
    "RangeOverflow": ("col",),
}


def error_arm(result):
    family, variant = result["error"].split(".")
    keys = [k for k in result if k != "error"]
    if not keys:
        return f"{family}.{variant} => true"
    order = PARAM_ORDER.get(variant, tuple(keys))
    keys = [k for k in order if k in result]
    pattern = ", ".join(keys)
    condition = " && ".join(f"{k} == {result[k]}" for k in keys)
    return f"{family}.{variant} {{ {pattern} }} => {condition}"


PRELUDE = """namespace mcdm
priv fn oracle_wm(sources: u64, criteria: u64, values: Vec<f64>) -> WeightMatrix {
    WeightMatrix { sources: sources, criteria: criteria, values: values.clone() }
}
priv fn oracle_verify(actual: Vec<f64>, expected: Vec<f64>, flags: Vec<u64>) {
    assert actual.len() == expected.len()
    for i in 0..actual.len() {
        let e = expected[i]
        let x = actual[i]
        let delta = std.f64.abs(x - e)
        assert delta <= 1e-12 + 1e-10 * std.f64.abs(e)
        if e == 0.0 { assert x == 0.0 }
        if flags[i] == 2u64 { assert std.f64.to_bits(x) == std.f64.to_bits(e) }
        if e > 0.0 && e < 1e-12 {
            assert x > 0.0
            if e < std.f64.from_bits(4503599627370496u64) {
                // In the subnormal range the ulp is constant. Allow for
                // log/exp error toward the upper end of this range.
                assert delta <= std.f64.from_bits(1u64) + 5e-13 * e
            } else {
                assert delta <= 1e-8 * e
            }
        }
    }
}
priv fn oracle_close(actual: Vec<f64>, expected: Vec<f64>, flags: Vec<u64>, mut out: std.bytes.Bytes) {
    oracle_verify(actual, expected, flags)
    for i in 0..actual.len() {
        let x = actual[i]
        out.push_u64(std.f64.to_bits(x))
        out.push_str("__NL__")
    }
}
""".replace("__NL__", chr(92) + "n")


def make_checks(case, result):
    checks = []

    def add(name, expr, values):
        hp = list(values)
        f64 = to_f64(hp)
        flags = [1 if x == 0 else
                 2 if "exact-small" in case.tags and e < MIN_NORMAL else 0
                 for x, e in zip(hp, f64)]
        checks.append({"name": name, "expr": expr, "hp": hp, "f64": f64,
                       "flags": flags})

    if case.api == "topsis":
        normalized = result["normalized"]
        combined = result["combined"]
        evaluation = result["evaluation"]
        add("normalized.values", "r.normalized.values", normalized["values"])
        add("combined.coefficients", "r.combined.coefficients",
            combined["coefficients"])
        add("combined.normalized", "r.combined.normalized",
            combined["normalized"])
        add("combined.weights", "r.combined.weights", combined["weights"])
        add("evaluation.weights", "r.evaluation.weights", evaluation["weights"])
        add("evaluation.d_plus", "r.evaluation.d_plus", evaluation["d_plus"])
        add("evaluation.d_minus", "r.evaluation.d_minus", evaluation["d_minus"])
        add("evaluation.scores", "r.evaluation.scores", evaluation["scores"])
    else:
        add("coefficients", "r.coefficients", result["coefficients"])
        add("normalized", "r.normalized", result["normalized"])
        add("weights", "r.weights", result["weights"])
    return checks


def build_test(index, case, result):
    setup = [
        "    let out = std.bytes.Bytes.with_capacity(16384)",
        f"    let s = {wm_literal(case.decl)}",
    ]
    if case.api == "topsis":
        setup.append(f"    let d = {decision_literal(case)}")
    expression = call_expression(case)
    if is_error(result):
        body = setup + [
            "    let caught = try {",
            f"        let _ = {expression}?",
            "        false",
            "    } catch {",
            f"        {error_arm(result)},",
            "        _ => false",
            "    }",
            "    assert caught",
        ]
        return body, [], True
    lines = setup + [f"    let r = {expression}?"]
    if case.api == "topsis":
        tok = ".Linear" if case.method == "linear" else ".Geometric"
        lines.append(f"    assert r.combined.method == {tok}")
        lines.append(f"    assert r.normalized.rows == {case.rows} && r.normalized.cols == {case.cols}")
        const_lit = "[" + ", ".join(
            "true" if c else "false"
            for c in result["normalized"]["constant"]) + "]"
        lines.append(f"    assert r.normalized.constant == {const_lit}")
        ranks = result["evaluation"]["ranks"]
        lines.append("    assert r.evaluation.ranks == ["
                     + ", ".join(str(r) for r in ranks) + "]")
    else:
        tok = ".Linear" if result["method"] == "Linear" else ".Geometric"
        lines.append(f"    assert r.method == {tok}")
    checks = make_checks(case, result)
    for check in checks:
        lines.append(
            f"    oracle_close({check['expr']}.clone(), "
            f"{bits_vec(check['f64'])}, {flags_vec(check['flags'])}, mut out)")
    return lines, checks, False


def render_tests(tests, engine):
    blocks = [PRELUDE]
    for index, test in enumerate(tests):
        lines = [f'test "Combined oracle {index}" {{']
        if engine == "vm":
            for line in test["body"]:
                if "let out = std.bytes.Bytes.with_capacity" in line:
                    continue
                line = line.replace("oracle_close(", "oracle_verify(")
                line = line.replace(", mut out)", ")")
                lines.append(line)
        else:
            lines.extend(test["body"])
            lines.append(
                f'    provide {{ std.sys.Host }} '
                f'{{ std.sys.write_text("{index}.txt", out.to_str()?)? }}')
        lines.append("}")
        blocks.append(NL.join(lines))
    return NL.join(blocks) + NL


def native_report(tmp, expected_entries):
    max_abs = mp.mpf(0)
    max_rel_all = mp.mpf(0)
    max_rel_normal = mp.mpf(0)
    max_rel_tiny = mp.mpf(0)
    tiny_checks = 0
    zero_checks = 0
    subnormal_checks = exact_checks = max_subnormal_ulp = 0
    with mp.workdps(DIGITS + 30):
        tol_abs = mp.mpf("1e-12")
        tol_rel = mp.mpf("1e-10")
        tiny_low = mp.mpf("1e-250")
        tiny_high = mp.mpf("1e-12")
        tiny_tol = mp.mpf("1e-8")
        for index, entries in enumerate(expected_entries):
            path = tmp / f"{index}.txt"
            if not path.exists():
                raise AssertionError((index, "missing native output file"))
            lines = path.read_text(encoding="utf8").splitlines()
            if len(lines) != len(entries):
                raise AssertionError((index, "line count", len(lines), len(entries)))
            for text, (name, hp, f64_expected, zero_flag) in zip(lines, entries):
                actual_f = bits_to_f64(int(text))
                if not math.isfinite(actual_f):
                    raise AssertionError((index, name, "non-finite", actual_f))
                actual = mp.mpf(actual_f)
                error = abs(actual - hp)
                limit = tol_abs + tol_rel * abs(hp)
                if error > limit:
                    raise AssertionError(
                        (index, name, actual_f, float(hp), float(error), float(limit)))
                if zero_flag == 1:
                    zero_checks += 1
                    if actual_f != 0.0:
                        raise AssertionError((index, name, "structural zero", actual_f))
                if zero_flag == 2:
                    exact_checks += 1
                    if int(text) != f64_to_bits(f64_expected):
                        raise AssertionError((index, name, "bits", actual_f, f64_expected))
                if f64_expected == 0 and actual_f != 0:
                    raise AssertionError((index, name, "rounded zero", actual_f))
                if 0 < f64_expected < MIN_NORMAL:
                    subnormal_checks += 1
                    ulps = abs(int(text) - f64_to_bits(f64_expected))
                    max_subnormal_ulp = max(max_subnormal_ulp, ulps)
                    if actual_f <= 0 or abs(actual_f - f64_expected) > TINY + 5e-13 * f64_expected:
                        raise AssertionError((index, name, "subnormal", actual_f, f64_expected))
                if MIN_NORMAL <= f64_expected <= 1e-250 and error > tiny_tol * hp:
                    raise AssertionError((index, name, "tiny relative", actual_f, f64_expected))
                if error > max_abs:
                    max_abs = error
                if hp != 0:
                    relative = error / abs(hp)
                    if hp >= tiny_low and actual_f != 0.0 and relative > max_rel_all:
                        max_rel_all = relative
                    if hp >= tiny_high:
                        if relative > max_rel_normal:
                            max_rel_normal = relative
                    elif hp > tiny_low:
                        tiny_checks += 1
                        if not (actual_f > 0.0):
                            raise AssertionError(
                                (index, name, "tiny positivity", actual_f, float(hp)))
                        if error > tiny_tol * hp:
                            raise AssertionError(
                                (index, name, "tiny relative", actual_f, float(hp),
                                 float(relative)))
                        if relative > max_rel_tiny:
                            max_rel_tiny = relative
    return {
        "max_abs": max_abs,
        "max_rel_all": max_rel_all,
        "max_rel_normal": max_rel_normal,
        "max_rel_tiny": max_rel_tiny,
        "tiny_checks": tiny_checks,
        "zero_checks": zero_checks,
        "subnormal_checks": subnormal_checks,
        "max_subnormal_ulp": max_subnormal_ulp,
        "exact_checks": exact_checks,
    }


def run_suite(engine, tests, expected_entries):
    package = Path(__file__).resolve().parents[1] / "packages/mcdm"
    with tempfile.TemporaryDirectory(prefix="bm-combined-") as directory:
        tmp = Path(directory)
        for source in package.glob("*.blood"):
            if not source.name.endswith("_tests.blood"):
                shutil.copyfile(source, tmp / source.name)
        (tmp / "oracle_tests.blood").write_text(
            render_tests(tests, engine), encoding="utf8")
        flags = ["--engine", "vm"] if engine == "vm" else []
        proc = subprocess.run(
            ["blood", "test", *flags, "-k", "Combined oracle"],
            cwd=tmp, capture_output=True, text=True, timeout=1800)
        if proc.returncode != 0:
            tail = (proc.stdout or "")[-7000:] + NL + (proc.stderr or "")[-4000:]
            raise RuntimeError(
                f"blood test ({engine}) failed with exit {proc.returncode}:{NL}{tail}")
        summary = (proc.stdout.strip().splitlines() or [""])[-1]
        print(f"[{engine}] {summary}")
        if engine == "native":
            return native_report(tmp, expected_entries)
    return None


# ---------------------------------------------------------------------------
# data generators
# ---------------------------------------------------------------------------

def make_sources(rng, k, m, spec, guard_col=None, zero_rows=()):
    rows = []
    zero_rows = set(zero_rows)
    for i in range(k):
        if i in zero_rows:
            rows.append([0.0] * m)
            continue
        row = []
        for j in range(m):
            if spec in ("partialzero", "wide") and j != 0 and rng.random() < 0.35:
                row.append(0.0)
                continue
            if spec == "plain":
                value = rng.uniform(0.1, 2.0)
            elif spec == "log":
                value = 10.0 ** rng.uniform(-6.0, 6.0)
            elif spec == "integer":
                value = float(rng.randint(1, 9))
            elif spec == "extreme":
                value = rng.choice([1e300, 1e-300, 1e100, 1e-100, 1.0, 3.0])
            elif spec == "subnormal":
                value = rng.choice([TINY, bits_to_f64(3), bits_to_f64(7),
                                    bits_to_f64(1 << 51), 1e-300, 1.0, 1e300])
            elif spec in ("partialzero", "wide"):
                value = rng.choice([rng.uniform(0.1, 3.0),
                                    10.0 ** rng.uniform(-8.0, 8.0),
                                    1e-300, 1e300])
            else:
                value = rng.uniform(0.1, 2.0)
            row.append(value)
        if spec in ("partialzero", "wide") and m > 0:
            row[0] = rng.uniform(0.1, 2.0)
        if guard_col is not None:
            row[guard_col] = rng.uniform(0.2, 2.0)
        if all(x == 0.0 for x in row) and m > 0:
            row[guard_col if guard_col is not None else 0] = rng.uniform(0.2, 2.0)
        rows.append(row)
    return rows


def make_coefficients(rng, k, kind):
    if kind == "uniform":
        return [1.0] * k
    if kind == "random":
        return [rng.uniform(0.2, 3.0) for _ in range(k)]
    if kind == "integer":
        return [float(rng.randint(1, 9)) for _ in range(k)]
    if kind == "huge":
        return [1e200 * rng.choice([1.0, 1.5, 2.0, 3.0, 5.0]) for _ in range(k)]
    if kind == "max":
        return [rng.uniform(1e307, 1.7e308) for _ in range(k)]
    if kind == "tiny":
        return [1e-200 * rng.choice([1.0, 1.5, 2.0, 3.0, 5.0]) for _ in range(k)]
    if kind == "extreme_ratio":
        values = []
        for i in range(k):
            if i == 0:
                values.append(1e150 * rng.choice([1.0, 2.0]))
            elif i == 1:
                values.append(1e-50 * rng.choice([1.0, 2.0]))
            else:
                values.append(rng.choice([1.0, 1e100, 1e-30]))
        return values
    if kind in ("zero", "zero_allzero"):
        if k == 1:
            return [1.0]
        zeros = rng.randint(1, k - 1)
        indices = list(range(k))
        rng.shuffle(indices)
        zero_set = set(indices[:zeros])
        return [0.0 if i in zero_set else float(rng.randint(1, 9))
                for i in range(k)]
    if kind == "endpoint_first":
        return [1.0] + [0.0] * (k - 1)
    if kind == "endpoint_last":
        return [0.0] * (k - 1) + [1.0]
    raise ValueError(kind)


def build_weight_rows(rng, k, m, spec, coeff_kind, guard_col=None):
    if coeff_kind == "zero_allzero":
        coeffs = make_coefficients(rng, k, "zero")
        zero_idx = next(i for i, c in enumerate(coeffs) if c == 0.0)
        sources = make_sources(rng, k, m, spec, guard_col=guard_col,
                               zero_rows={zero_idx})
        return sources, coeffs
    coeffs = make_coefficients(rng, k, coeff_kind)
    sources = make_sources(rng, k, m, spec, guard_col=guard_col)
    return sources, coeffs


def make_decision(rng, n, m, constant_cols=(), value_kind="int", dup_last=False):
    constant_cols = set(constant_cols)
    values = [0.0] * (n * m)
    for j in range(m):
        if j in constant_cols:
            if value_kind == "extreme":
                c = rng.choice([1e300, 2e300, 5e300])
            elif value_kind == "tiny":
                c = rng.choice([1e-300, 2e-300, 5e-300])
            elif value_kind == "subnormal":
                c = bits_to_f64(rng.choice([3, 5, 9]))
            else:
                c = float(rng.randint(-50, 50))
            for i in range(n):
                values[i * m + j] = c
        else:
            if value_kind == "int":
                column = [float(rng.randint(-100, 100)) for _ in range(n)]
            elif value_kind == "extreme":
                column = [rng.choice([1e300, 2e300, 3e300, 4e300, 5e300])
                          for _ in range(n)]
            elif value_kind == "tiny":
                column = [rng.choice([1e-300, 2e-300, 3e-300, 4e-300, 5e-300])
                          for _ in range(n)]
            elif value_kind == "subnormal":
                bits = list(range(1, n + 3))
                rng.shuffle(bits)
                column = [bits_to_f64(b) for b in bits[:n]]
            else:
                column = [rng.uniform(-1e4, 1e4) for _ in range(n)]
            if max(column) == min(column):
                step = (1e300 if value_kind == "extreme" else
                        1e-300 if value_kind == "tiny" else
                        bits_to_f64(1) if value_kind == "subnormal" else 1.0)
                column[0] = column[0] + step
            for i in range(n):
                values[i * m + j] = column[i]
    if dup_last and n >= 4:
        for j in range(m):
            values[(n - 1) * m + j] = values[(n - 2) * m + j]
        # Copying a row must not collapse any varying column to a constant.
        for j in range(m):
            if j in constant_cols:
                continue
            column = [values[i * m + j] for i in range(n)]
            if max(column) == min(column):
                step = (1e300 if value_kind == "extreme" else
                        1e-300 if value_kind == "tiny" else
                        bits_to_f64(1) if value_kind == "subnormal" else 1.0)
                values[j] = values[j] - step
    return values


def make_directions(rng, m):
    dirs = [rng.randint(0, 1) for _ in range(m)]
    if m >= 2 and all(d == dirs[0] for d in dirs):
        dirs[1] = 1 - dirs[0]
    return dirs


def const_position_tag(rows, cols, values):
    if rows < 2 or cols <= 0 or len(values) != rows * cols:
        return None
    if any(not math.isfinite(v) for v in values):
        return None
    const_cols = []
    for j in range(cols):
        column = [values[i * cols + j] for i in range(rows)]
        if min(column) == max(column):
            const_cols.append(j)
    if not const_cols:
        return "const:none"
    if len(const_cols) == cols:
        return "const:all"
    if len(const_cols) >= 2:
        return "const:multiple"
    if const_cols[0] == 0:
        return "const:first"
    if const_cols[0] == cols - 1:
        return "const:last"
    return "const:middle"


def enrich_tags(case, result):
    tags = set(case.tags)
    tags.add(f"api:{case.api}")
    if case.method in ("linear", "geometric"):
        tags.add(case.method)
    if case.decl is not None:
        k, m, flat = case.decl
        tags.add(f"K={k}")
        tags.add(f"M={m}")
        if m >= 8:
            tags.add("pattern:wide")
        if k > 0 and m > 0 and k * m == len(flat):
            rows = [flat[i * m:(i + 1) * m] for i in range(k)]
            positive = [x for x in flat if math.isfinite(x) and x > 0]
            if any(x == 0.0 for x in flat):
                tags.add("weights:has_zero")
            if any(all(x == 0.0 for x in row) for row in rows):
                tags.add("weights:allzero_row")
            if any(any(x == 0.0 for x in row) and any(x > 0.0 for x in row)
                   for row in rows):
                tags.add("weights:partial_zero")
            if any(x < MIN_NORMAL for x in positive):
                tags.add("weights:subnormal")
            if any(x >= 1e100 for x in positive):
                tags.add("weights:extreme_large")
            if any(x <= 1e-100 for x in positive):
                tags.add("weights:extreme_small")
    if case.api == "topsis":
        tags.add(f"N={case.rows}")
        if case.rows >= 2 and case.cols > 0 and len(case.values) == case.rows * case.cols:
            finite = [v for v in case.values if math.isfinite(v)]
            if len(finite) == len(case.values):
                pos = [abs(v) for v in finite if v != 0.0]
                if any(x < MIN_NORMAL for x in pos):
                    tags.add("decision:subnormal")
                if any(x >= 1e100 for x in pos):
                    tags.add("decision:extreme_large")
                if any(x <= 1e-100 for x in pos):
                    tags.add("decision:extreme_small")
            position = const_position_tag(case.rows, case.cols, case.values)
            if position:
                tags.add(position)
    coeffs = case.coefficients
    if coeffs:
        finite = [c for c in coeffs if math.isfinite(c)]
        positive = [c for c in finite if c > 0]
        if any(c < 0 for c in finite):
            tags.add("coeff:negative")
        if any(not math.isfinite(c) for c in coeffs):
            tags.add("coeff:nonfinite")
        if any(c == 0.0 for c in finite):
            tags.add("coeff:zero")
        if len(coeffs) > 1 and len(positive) == 1:
            tags.add("coeff:endpoint")
        if positive:
            if max(positive) >= 1e100:
                tags.add("coeff:large")
            if min(positive) <= 1e-100:
                tags.add("coeff:small")
            if max(positive) >= 1e300:
                tags.add("coeff:max_range")
            if min(positive) <= 1e-300:
                tags.add("coeff:min_range")
            if len(positive) >= 2 and max(positive) / min(positive) >= 1e100:
                tags.add("coeff:wide_ratio")
    if is_error(result):
        tags.add("kind:error")
        family, variant = result["error"].split(".")
        tags.add(f"error_family:{family}")
        tags.add(f"error:{variant}")
    else:
        if case.api == "topsis":
            tags.add("kind:combined_topsis")
        elif case.api == "alpha":
            tags.add("kind:alpha_shortcut")
        else:
            tags.add("kind:combine_weights")
    case.tags = tags


# ---------------------------------------------------------------------------
# case construction
# ---------------------------------------------------------------------------

def build_cases():
    rng = random.Random(SEED)
    weight_cases = []
    topsis_cases = []
    error_cases = []

    def add_weight(label, sources, method, coefficients, tags=(), api=None,
                   alpha=None, decl=None):
        if decl is None:
            k = len(sources)
            m = len(sources[0]) if k else 0
            flat = [x for row in sources for x in row]
            decl = (k, m, flat)
        if api is None:
            api = "combine_linear" if method == "linear" else "combine_geometric"
        weight_cases.append(Case(label=label, api=api, tags=set(tags),
                                 method=method, sources=[list(r) for r in sources],
                                 decl=decl,
                                 coefficients=(list(coefficients)
                                               if coefficients is not None else None),
                                 alpha=alpha))

    def add_alpha(label, sources, alpha, tags=()):
        add_weight(label, sources, "linear", [alpha, 1.0 - alpha],
                   tags=("pattern:alpha",) + tuple(tags), api="alpha", alpha=alpha)

    def add_topsis(label, rows, cols, values, dirs, sources, method,
                   coefficients, tags=(), decl=None):
        if decl is None:
            k = len(sources)
            m = len(sources[0]) if k else 0
            decl = (k, m, [x for row in sources for x in row])
        topsis_cases.append(Case(label=label, api="topsis", tags=set(tags),
                                 method=method, sources=[list(r) for r in sources],
                                 decl=decl, coefficients=list(coefficients),
                                 rows=rows, cols=cols, values=list(values),
                                 directions=list(dirs)))

    def add_error(case, bucket):
        bucket.append(case)

    fixture = [[0.5, 0.3, 0.2], [0.1, 0.6, 0.3]]

    # ---------------- W1: single source (10) ----------------
    single_specs = [
        ("single-linear-hand", [4.0, 2.0, 6.0], "linear", [5.0], ()),
        ("single-geometric-hand", [4.0, 2.0, 6.0], "geometric", [7.0], ()),
        ("single-linear-large-coeff", [0.5, 0.25, 0.125, 1.0], "linear", [1e200], ()),
        ("single-geometric-small-coeff", [1.0, 2.0, 3.0, 4.0, 5.0], "geometric",
         [1e-200], ()),
        ("single-linear-extreme", [1e300, 1e-300, 1e100, 1e-100, 3.0, 1.0],
         "linear", [3.0], ()),
        ("single-geometric-sparse-wide",
         [0.5, 0.0, 0.25, 0.0, 0.125, 0.0, 0.0, 0.0625], "geometric", [0.25], ()),
        ("single-linear-wide10", [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0],
         "linear", [1e308], ()),
        ("single-geometric-subnormal-underflow", [TINY, 1e300], "geometric",
         [1.0], ()),
        ("single-linear-subnormal-underflow", [TINY, 1e300], "linear", [1.0], ()),
        ("single-geometric-log", [1e-6, 1e6, 1.0, 42.0], "geometric", [2.0], ()),
    ]
    for label, row, method, coeffs, tags in single_specs:
        add_weight(label, [row], method, coeffs, tags=("pattern:single",) + tags)

    # ---------------- W2: alpha shortcut (8) ----------------
    for alpha in (0.0, 0.25, 0.5, 1.0):
        add_alpha(f"alpha-fixture-{alpha}", fixture, alpha)
    log_two_four = [
        [1e-3, 1.0, 1e4, 0.25],
        [7.5, 1e-2, 2.0, 1e3],
    ]
    add_alpha("alpha-0.001-log", log_two_four, 0.001)
    add_alpha("alpha-0.999-log", log_two_four, 0.999)
    add_alpha("alpha-tiny-positive-weight",
              [[1.0, 1e-19], [1.0, 0.0]], 1e-5)
    add_alpha("alpha-rounding-third", [[1.0, 4.0], [2.0, 3.0]], 0.3)

    # ---------------- W3: targeted combine cases (17) ----------------
    add_weight("hand-linear-mixture",
               [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]], "linear", [2.0, 3.0, 5.0],
               tags=("pattern:hand",))
    sqrt3_sources = [[0.5, 0.5], [0.25, 0.75]]
    add_weight("geometric-sqrt3", sqrt3_sources, "geometric", [0.5, 0.5],
               tags=("pattern:hand",))
    add_weight("geometric-endpoint-low", sqrt3_sources, "geometric", [0.0, 1.0],
               tags=("pattern:endpoint",))
    add_weight("geometric-endpoint-high", sqrt3_sources, "geometric", [1.0, 0.0],
               tags=("pattern:endpoint",))
    add_weight("linear-endpoint-low", sqrt3_sources, "linear", [0.0, 1.0],
               tags=("pattern:endpoint",))
    add_weight("linear-endpoint-high", sqrt3_sources, "linear", [1.0, 0.0],
               tags=("pattern:endpoint",))
    add_weight("linear-max-coefficients",
               [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]], "linear",
               [6e307, 9e307, 1.5e308], tags=("pattern:scale",))
    add_weight("linear-min-coefficients",
               [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]], "linear",
               [6e-307, 9e-307, 1.5e-306], tags=("pattern:scale",))
    add_weight("geometric-zero-coeff-allzero-row",
               [[0.4, 0.0, 0.6], [0.0, 0.0, 0.0]], "geometric", [1.0, 0.0])
    add_weight("linear-zero-coeff-allzero-row",
               [[1.0, 2.0], [0.0, 0.0], [2.0, 1.0]], "linear", [1.0, 0.0, 2.0])
    add_weight("geometric-partial-zeros",
               [[0.4, 0.0, 0.6], [0.5, 0.25, 0.0]], "geometric", [0.5, 0.5])
    add_weight("linear-partial-zeros",
               [[0.4, 0.0, 0.6], [0.5, 0.25, 0.0]], "linear", [0.5, 0.5])
    add_weight("geometric-subnormal-huge-symmetric",
               [[TINY, 1e300], [1e300, TINY]], "geometric", [0.5, 0.5])
    add_weight("geometric-supported-tiny-single",
               [[1.0, 1.0, 1.0, TINY]], "geometric", [1.0])
    add_weight("geometric-analytic-ratio",
               [[1e-300, 1.0], [1.0, 1.0]], "geometric", [0.5, 0.5])
    add_weight("linear-idempotent-scaled",
               [[0.2, 0.5, 0.3], [0.4, 1.0, 0.6], [3.2, 8.0, 4.8]], "linear",
               [1.0, 2.0, 3.0], tags=("pattern:idempotent",))
    add_weight("linear-tiny-positive-weight",
               [[1.0, 1e-19], [1.0, 0.0]], "linear", [1e-5, 1.0])

    # ---------------- W4: permutation pairs (16) ----------------
    perm_bases = [
        (3, 3, "plain", "integer"),
        (4, 5, "log", "random"),
        (2, 9, "partialzero", "huge"),
        (5, 4, "extreme", "integer"),
    ]
    for base_index, (k, m, spec, coeff_kind) in enumerate(perm_bases):
        for method in ("linear", "geometric"):
            guard = 0 if spec == "partialzero" else None
            sources, coeffs = build_weight_rows(rng, k, m, spec, coeff_kind,
                                                guard_col=guard)
            add_weight(f"perm-base-{base_index}-{method}", sources, method, coeffs,
                       tags=("pattern:permutation",))
            order = list(reversed(range(k))) if base_index % 2 == 0 else [i for i in range(1, k)] + [0]
            ps = [list(sources[i]) for i in order]
            pc = [coeffs[i] for i in order]
            add_weight(f"perm-shuffled-{base_index}-{method}", ps, method, pc,
                       tags=("pattern:permutation",))

    # ---------------- W4: split pairs (8) ----------------
    split_bases = [
        (2, 3, "plain", "random"),
        (3, 4, "log", "integer"),
    ]
    for base_index, (k, m, spec, coeff_kind) in enumerate(split_bases):
        for method in ("linear", "geometric"):
            sources, coeffs = build_weight_rows(rng, k, m, spec, coeff_kind)
            add_weight(f"split-base-{base_index}-{method}", sources, method, coeffs,
                       tags=("pattern:split",))
            half = coeffs[0] / 2.0
            split_sources = [list(sources[0]), list(sources[0])] + [list(r) for r in sources[1:]]
            split_coeffs = [half, half] + coeffs[1:]
            add_weight(f"split-branch-{base_index}-{method}", split_sources, method,
                       split_coeffs, tags=("pattern:split",))

    # ---------------- W4: scale cases (8) ----------------
    scale_bases = [
        (2, 3, "log", "random"),
        (3, 4, "plain", "integer"),
        (4, 3, "partialzero", "uniform"),
        (5, 5, "log", "random"),
    ]
    scale_factors = [8.0, 1.0 / 16.0, 4.0, 0.5, 16.0, 1.0 / 8.0]
    for base_index, (k, m, spec, coeff_kind) in enumerate(scale_bases):
        for method in ("linear", "geometric"):
            guard = 0 if spec == "partialzero" else None
            sources, coeffs = build_weight_rows(rng, k, m, spec, coeff_kind,
                                                guard_col=guard)
            factors = [scale_factors[(base_index + i) % len(scale_factors)]
                       for i in range(k)]
            scaled = [[x * f for x in row] for row, f in zip(sources, factors)]
            add_weight(f"scale-{base_index}-{method}", scaled, method, coeffs,
                       tags=("pattern:scale",))

    # ---------------- W4: idempotence (6) ----------------
    idem_specs = [
        (3, 3, "plain", [1.0, 8.0, 64.0]),
        (4, 6, "log", [1.0, 0.25, 16.0, 1.0 / 64.0]),
        (5, 10, "partialzero", [1.0, 2.0, 4.0, 8.0, 16.0]),
    ]
    for base_index, (k, m, spec, factors) in enumerate(idem_specs):
        for method in ("linear", "geometric"):
            guard = 0 if spec == "partialzero" else None
            base_sources, _ = build_weight_rows(rng, k, m, spec, "uniform",
                                                guard_col=guard)
            row = base_sources[0]
            sources = [[x * f for x in row] for f in factors]
            coeffs = [float(i + 1) for i in range(k)]
            add_weight(f"idempotent-{base_index}-{method}", sources, method, coeffs,
                       tags=("pattern:idempotent",))

    # ---------------- W4: general random plan (17) ----------------
    general_plan = [
        (2, 2, "plain", "random", "linear"),
        (2, 3, "log", "integer", "geometric"),
        (2, 5, "extreme", "huge", "linear"),
        (2, 7, "subnormal", "random", "geometric"),
        (2, 10, "partialzero", "zero", "linear"),
        (3, 2, "plain", "tiny", "geometric"),
        (3, 4, "partialzero", "extreme_ratio", "linear"),
        (3, 6, "partialzero", "max", "geometric"),
        (3, 8, "partialzero", "zero_allzero", "linear"),
        (3, 10, "partialzero", "random", "geometric"),
        (4, 2, "subnormal", "extreme_ratio", "geometric"),
        (4, 3, "extreme", "random", "linear"),
        (4, 5, "plain", "extreme_ratio", "geometric"),
        (4, 7, "partialzero", "zero_allzero", "geometric"),
        (5, 2, "log", "random", "linear"),
        (5, 6, "extreme", "huge", "geometric"),
        (5, 8, "partialzero", "zero", "geometric"),
    ]
    for index, (k, m, spec, coeff_kind, method) in enumerate(general_plan):
        guard = 0 if spec == "partialzero" else None
        sources, coeffs = build_weight_rows(rng, k, m, spec, coeff_kind,
                                            guard_col=guard)
        add_weight(f"general-{index}-{k}x{m}", sources, method, coeffs,
                   tags=("pattern:random",))

    # ================= TOPSIS CASES (64) =================

    # ---------------- T-A: constant position matrix (12) ----------------
    ta_plan = [
        ("none", 5, 4, (), "int", 2, "plain", "random", "linear"),
        ("none", 5, 4, (), "int", 2, "log", "random", "geometric"),
        ("first", 4, 4, (0,), "int", 2, "partialzero", "integer", "linear"),
        ("first", 4, 4, (0,), "int", 2, "partialzero", "integer", "geometric"),
        ("middle", 5, 5, (2,), "int", 3, "log", "random", "linear"),
        ("middle", 5, 5, (2,), "int", 3, "log", "random", "geometric"),
        ("last", 4, 4, (3,), "int", 2, "partialzero", "uniform", "linear"),
        ("last", 4, 4, (3,), "int", 2, "partialzero", "uniform", "geometric"),
        ("multiple", 5, 5, (0, 4), "int", 3, "partialzero", "zero", "linear"),
        ("multiple", 5, 5, (0, 4), "int", 3, "partialzero", "zero", "geometric"),
        ("multiple", 4, 6, (1, 2), "int", 2, "extreme", "huge", "linear"),
        ("multiple", 4, 6, (1, 2), "int", 2, "extreme", "huge", "geometric"),
    ]
    for index, (pos, n, m, consts, vkind, k, spec, ckind, method) in enumerate(ta_plan):
        values = make_decision(rng, n, m, consts, vkind)
        dirs = make_directions(rng, m)
        active = [j for j in range(m) if j not in consts]
        sources, coeffs = build_weight_rows(rng, k, m, spec, ckind,
                                            guard_col=active[0])
        add_topsis(f"ta-{index}-{pos}", n, m, values, dirs, sources, method,
                   coeffs, tags=("pattern:constant_position",))

    # ---------------- T-B: hand and ties (12) ----------------
    hand_values = [1.0, 7.0, 3.0, 2.0, 7.0, 1.0, 4.0, 7.0, 2.0]
    hand_sources = [[0.7, 0.2, 0.1], [0.2, 0.5, 0.3]]
    add_topsis("tb-hand-mask-linear", 3, 3, hand_values, [0, 1, 0],
               hand_sources, "linear", [0.5, 0.5], tags=("pattern:hand",))
    add_topsis("tb-hand-mask-geometric", 3, 3, hand_values, [0, 1, 0],
               hand_sources, "geometric", [0.5, 0.5], tags=("pattern:hand",))
    add_topsis("tb-tie-2x2", 2, 2, [0.0, 1.0, 1.0, 0.0], [0, 0],
               [[1.0, 1.0]], "linear", [1.0], tags=("pattern:tie",))
    add_topsis("tb-constant-2x2", 2, 2, [0.0, 1.0, 1.0, 1.0], [0, 1],
               [[1.0, 1.0]], "linear", [1.0], tags=("pattern:hand",))
    tie_values = [1.0, 5.0, 2.0, 5.0, 4.0, 5.0, 2.0, 5.0]
    tie_sources = [[0.7, 0.3], [0.2, 0.8]]
    for method in ("linear", "geometric"):
        add_topsis(f"tb-tie-duplicate-{method}", 4, 2, tie_values, [0, 1],
                   tie_sources, method, [0.4, 0.6], tags=("pattern:tie",))
    three_tie_values = [1.0, 10.0, 5.0, 2.0, 10.0, 3.0, 2.0, 10.0, 3.0,
                        2.0, 10.0, 3.0, 4.0, 10.0, 6.0]
    three_tie_sources = [[0.6, 0.2, 0.2], [0.3, 0.4, 0.3]]
    for method in ("linear", "geometric"):
        add_topsis(f"tb-three-way-tie-{method}", 5, 3, three_tie_values, [0, 1, 1],
                   three_tie_sources, method, [1.0, 2.0], tags=("pattern:tie",))
    zero_row_values = [1.0, 9.0, 5.0, 2.0, 9.0, 4.0, 3.0, 9.0, 3.0, 4.0, 9.0, 2.0]
    zero_row_sources = [[0.0, 0.0, 0.0], [0.5, 0.2, 0.3], [0.2, 0.5, 0.3]]
    for method in ("linear", "geometric"):
        add_topsis(f"tb-zero-coeff-allzero-row-{method}", 4, 3, zero_row_values,
                   [0, 1, 1], zero_row_sources, method, [0.0, 0.4, 0.6])
    mask_values = [1.0, 5.0, 2.0, 5.0, 4.0, 5.0]
    mask_sources = [[0.0, 1.0], [0.5, 0.5]]
    for method in ("linear", "geometric"):
        add_topsis(f"tb-zero-coeff-constant-only-{method}", 3, 2, mask_values,
                   [0, 1], mask_sources, method, [0.0, 1.0],
                   tags=("pattern:constant_position",))

    # ---------------- T-C: endpoints and single source (8) ----------------
    endpoint_values = [87.0, 36.0, 99.4, 94.0, 47.0, 99.7,
                       81.0, 32.0, 98.9, 90.0, 43.0, 99.9]
    endpoint_dirs = [0, 1, 0]
    endpoint_sources = [[0.5, 0.2, 0.3], [0.1, 0.6, 0.3]]
    for method in ("linear", "geometric"):
        add_topsis(f"tc-endpoint-low-{method}", 4, 3, endpoint_values,
                   endpoint_dirs, endpoint_sources, method, [0.0, 1.0],
                   tags=("pattern:endpoint",))
        add_topsis(f"tc-endpoint-high-{method}", 4, 3, endpoint_values,
                   endpoint_dirs, endpoint_sources, method, [1.0, 0.0],
                   tags=("pattern:endpoint",))
    single_values = [3.0, 8.0, 5.0, 1.2,
                     6.0, 4.0, 5.0, 2.4,
                     9.0, 2.0, 5.0, 3.6,
                     4.0, 6.0, 5.0, 4.8]
    single_dirs = [0, 1, 0, 1]
    single_sources = [[0.4, 0.2, 0.0, 0.4]]
    for method in ("linear", "geometric"):
        add_topsis(f"tc-single-source-{method}", 4, 4, single_values,
                   single_dirs, single_sources, method, [1.0],
                   tags=("pattern:single",))
    add_topsis("tc-single-max-coeff", 3, 3,
               [1.0, 4.0, 9.0, 2.0, 1.0, 4.0, 3.0, 2.0, 1.0], [0, 1, 0],
               [[0.5, 0.3, 0.2]], "linear", [1e308],
               tags=("pattern:single",))
    add_topsis("tc-single-min-coeff", 3, 3,
               [1.0, 4.0, 9.0, 2.0, 1.0, 4.0, 3.0, 2.0, 1.0], [0, 1, 0],
               [[0.5, 0.3, 0.2]], "geometric", [1e-200],
               tags=("pattern:single",))

    # ---------------- T-D: wide/tall/extreme matrix (12) ----------------
    td_plan = [
        ("wide10-two-const", 3, 10, (0, 9), "int", 2, "partialzero", "integer", "linear"),
        ("wide10-const", 4, 10, (1, 5), "int", 3, "partialzero", "zero", "geometric"),
        ("wide8-large-coeff", 5, 8, (), "int", 4, "log", "huge", "linear"),
        ("middle-const-zero-row", 6, 6, (2, 3), "int", 5, "plain", "zero_allzero", "geometric"),
        ("last-const-subnormal", 7, 5, (4,), "int", 2, "subnormal", "random", "linear"),
        ("subnormal-decision", 8, 3, (), "subnormal", 1, "plain", "uniform", "geometric"),
        ("extreme-decision-first", 9, 4, (0,), "extreme", 3, "log", "random", "linear"),
        ("extreme-sources", 10, 5, (0, 4), "int", 2, "extreme", "extreme_ratio", "geometric"),
        ("tiny-ratio-linear", 11, 2, (), "int", 4, "partialzero", "extreme_ratio", "linear"),
        ("tall12-subnormal", 12, 4, (2,), "int", 5, "subnormal", "zero", "geometric"),
        ("multi-const-one-active", 3, 3, (0, 1), "int", 2, "partialzero", "random", "linear"),
        ("tall-wide-12x10", 12, 10, (4, 7), "int", 3, "partialzero", "integer", "geometric"),
    ]
    for index, (label, n, m, consts, vkind, k, spec, ckind, method) in enumerate(td_plan):
        values = make_decision(rng, n, m, consts, vkind)
        dirs = make_directions(rng, m)
        active = [j for j in range(m) if j not in consts]
        sources, coeffs = build_weight_rows(rng, k, m, spec, ckind,
                                            guard_col=active[0])
        add_topsis(f"td-{index}-{label}", n, m, values, dirs, sources, method,
                   coeffs, tags=("pattern:random",))

    # ---------------- T-E: random combined topsis (20) ----------------
    value_kinds = ["int", "int", "int", "extreme", "int", "subnormal", "tiny", "int"]
    coeff_kinds = ["random", "integer", "zero", "huge", "uniform", "tiny", "extreme_ratio"]
    source_specs = ["plain", "log", "partialzero", "subnormal", "extreme"]
    const_kinds = ["none", "first", "middle", "last", "multiple"]
    for index in range(20):
        n = 3 + (index % 10)
        m = 2 + ((index * 3 + 1) % 9)
        k = 1 + (index % 5)
        method = "linear" if index % 2 == 0 else "geometric"
        kind = const_kinds[index % 5]
        if kind == "none":
            consts = ()
        elif kind == "first":
            consts = (0,)
        elif kind == "middle":
            consts = (m // 2,)
        elif kind == "last":
            consts = (m - 1,)
        else:
            if m >= 4:
                consts = (0, m - 1)
            elif m == 3:
                consts = (0, 2)
            else:
                consts = (0,)
        if len(consts) >= m:
            consts = consts[:m - 1]
        active = [j for j in range(m) if j not in consts]
        vkind = value_kinds[index % len(value_kinds)]
        ckind = coeff_kinds[index % len(coeff_kinds)]
        spec = source_specs[index % len(source_specs)]
        dup = (index % 4 == 2) and n >= 4
        values = make_decision(rng, n, m, consts, vkind, dup_last=dup)
        dirs = make_directions(rng, m)
        sources, coeffs = build_weight_rows(rng, k, m, spec, ckind,
                                            guard_col=active[0])
        tags = ("pattern:random",)
        if dup:
            tags = tags + ("pattern:tie",)
        add_topsis(f"te-random-{index}", n, m, values, dirs, sources, method,
                   coeffs, tags=tags)

    # ================= ERROR CASES (26) =================
    def err_weight(label, sources, method, coefficients, tags=(), api=None,
                   alpha=None, decl=None):
        if decl is None:
            k = len(sources)
            m = len(sources[0]) if k else 0
            flat = [x for row in sources for x in row]
            decl = (k, m, flat)
        if api is None:
            api = "combine_linear" if method == "linear" else "combine_geometric"
        add_error(Case(label=label, api=api, tags=set(tags), method=method,
                       sources=[list(r) for r in sources], decl=decl,
                       coefficients=(list(coefficients)
                                     if coefficients is not None else None),
                       alpha=alpha), error_cases)

    def err_topsis(label, rows, cols, values, dirs, sources, method,
                   coefficients, tags=(), decl=None):
        if decl is None:
            k = len(sources)
            m = len(sources[0]) if k else 0
            if k and len(sources[0]) == 0:
                m = 0
            decl = (k, m, [x for row in sources for x in row])
        add_error(Case(label=label, api="topsis", tags=set(tags), method=method,
                       sources=[list(r) for r in sources], decl=decl,
                       coefficients=list(coefficients), rows=rows, cols=cols,
                       values=list(values), directions=list(dirs)), error_cases)

    nan = float("nan")
    inf = float("inf")
    err_weight("err-no-sources", [], "linear", [1.0], api="combine_linear",
               decl=(0, 2, []))
    err_weight("err-no-criteria", [[], []], "linear", [1.0, 1.0],
               api="combine_linear", decl=(2, 0, []))
    err_weight("err-shape-mismatch", [[1.0, 2.0], [3.0]], "linear", [1.0, 1.0],
               api="combine_linear", decl=(2, 2, [1.0, 2.0, 3.0]))
    err_weight("err-coefficient-count", [[1.0, 2.0], [3.0, 4.0]], "linear", [1.0])
    err_weight("err-nonfinite-weight-zero-coeff",
               [[1.0, 2.0], [3.0, nan]], "linear", [1.0, 0.0])
    err_weight("err-negative-weight-zero-coeff",
               [[1.0, 2.0], [3.0, -1.0]], "geometric", [1.0, 0.0])
    err_weight("err-nonfinite-coefficient",
               [[1.0, 2.0], [3.0, 4.0]], "linear", [1.0, inf])
    err_weight("err-negative-coefficient",
               [[1.0, 2.0], [3.0, 4.0]], "geometric", [1.0, -0.5])
    err_weight("err-zero-coefficient-sum",
               [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], "linear", [0.0, 0.0, 0.0])
    err_weight("err-unrepresentable-coefficient",
               [[1.0, 2.0], [3.0, 4.0], [5.0, 6.0]], "linear",
               [1e308, 1e-308, 1.0])
    err_weight("err-invalid-alpha-high", fixture, "linear", None, api="alpha",
               alpha=1.001)
    err_weight("err-invalid-alpha-nan", fixture, "linear", None, api="alpha",
               alpha=nan)
    err_weight("err-source-count-alpha",
               [[0.5, 0.3, 0.2], [0.1, 0.6, 0.3], [0.2, 0.2, 0.6]],
               "linear", None, api="alpha", alpha=0.5)
    err_weight("err-zero-source-sum-linear",
               [[0.0, 0.0], [1.0, 2.0]], "linear", [0.25, 0.75])
    err_weight("err-zero-source-sum-geometric",
               [[0.0, 0.0], [1.0, 2.0]], "geometric", [0.5, 0.5])
    err_weight("err-no-common-support", [[1.0, 0.0], [0.0, 1.0]],
               "geometric", [1.0, 1.0])
    err_topsis("err-topsis-zero-source-sum-masked", 3, 2,
               [1.0, 5.0, 2.0, 5.0, 4.0, 5.0], [0, 1],
               [[0.0, 1.0], [0.5, 0.5]], "linear", [0.5, 0.5])
    err_topsis("err-topsis-criteria-mismatch-priority", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0, 0],
               [[0.2, 0.3, 0.5]], "linear", [1.0, 2.0])
    err_topsis("err-topsis-no-common-support", 3, 2,
               [1.0, 10.0, 2.0, 20.0, 3.0, 30.0], [0, 1],
               [[1.0, 0.0], [0.0, 1.0]], "geometric", [1.0, 1.0])
    err_topsis("err-matrix-no-variation-priority", 2, 2,
               [5.0, 7.0, 5.0, 7.0], [0, 1],
               [[1.0, -1.0], [1.0, 1.0]], "linear", [1.0, 1.0])
    err_topsis("err-matrix-too-few-rows", 1, 2, [1.0, 2.0], [0, 1],
               [[0.5, 0.5]], "linear", [1.0])
    err_topsis("err-matrix-no-columns", 2, 0, [], [],
               [[]], "linear", [1.0], decl=(1, 0, []))
    err_topsis("err-matrix-shape-mismatch", 2, 2, [1.0, 2.0, 3.0], [0, 1],
               [[0.5, 0.5]], "linear", [1.0])
    err_topsis("err-matrix-direction-mismatch", 2, 2,
               [1.0, 2.0, 3.0, 4.0], [0], [[0.5, 0.5]], "linear", [1.0])
    err_topsis("err-matrix-nonfinite", 2, 2,
               [1.0, 2.0, 3.0, nan], [0, 1], [[0.5, 0.5]], "linear", [1.0])
    err_topsis("err-matrix-range-overflow", 2, 2,
               [1.0, 1e308, 2.0, -1e308], [0, 1], [[0.5, 0.5]], "linear", [1.0])

    assert len(weight_cases) == TARGET_WEIGHT_CASES, len(weight_cases)
    assert len(topsis_cases) == TARGET_TOPSIS_CASES, len(topsis_cases)
    assert len(error_cases) == TARGET_ERROR_CASES, len(error_cases)
    historical = weight_cases + topsis_cases + error_cases
    assert len(historical) == TARGET_CASES
    weight_cases, topsis_cases = [], []
    rng = random.Random(SEED)
    exact = ("exact-small",)
    add_weight("cross-min", [[TINY, 1.5], [1., TINY]], "geometric", [1., 1.])
    add_weight("cross-normal", [[1e-300, 1.5e23], [1e23, 1e-300]],
               "geometric", [1., 1.])
    add_topsis("cross-ranking", 2, 2, [1., 0., 0., 1.], [0, 0],
               [[1e-300, 1.5e23], [1.5e23, 1.01e-300]], "geometric", [1., 1.])
    for k in (2, 3, 4, 8, 16):
        for units in (1, 2, 3, 7, 31):
            add_weight(f"identical-{k}-{units}", [[units * TINY, 1.]] * k,
                       "linear", [1.] * k, exact)
            # Arithmetic progression with an integral mean in subnormal ulps.
            rows = [[(units + 2 * i) * TINY, 1.] for i in range(k)]
            add_weight(f"mixed-{k}-{units}", rows, "linear", [1.] * k, exact)
    for units in (1, 3, 7, 11, 37):
        a, b = [TINY * units, 1.], [TINY * (units + 3), 1.]
        add_weight(f"before-split-{units}", [a, b], "linear", [2., 1.], exact)
        add_weight(f"after-split-{units}", [a, a, b], "linear", [1.] * 3, exact)
    add_weight("final-underflow", [[TINY, 1.], [0., 1.]], "linear", [1., 3.], exact)
    add_weight("tiny-share", [[1., 0.], [0., 1.], [0., 1.]],
               "linear", [TINY, .75, .75], exact)
    for method in ("linear", "geometric"):
        add_weight(f"tiny-row-{method}", [[TINY, .75, .75]], method, [1.], exact)
        add_weight(f"mixed-range-{method}", [[MIN_NORMAL, 1.], [TINY, 1.]],
                   method, [1e-300, 1.], exact)
    for i in range(24):
        # Both raw rows are normal. Their ratios to the peak lie near
        # the subnormal floor. Scaling a row must not change the result.
        a = rng.uniform(1., 8.) * 1e-300
        b = rng.uniform(1., 8.) * 1e-300
        x = rng.uniform(1., 5.) * 1e23
        y = rng.uniform(1., 5.) * 1e23
        for shift in (0, 400):
            rows = [[math.ldexp(a, shift), math.ldexp(x, shift)], [y, b]]
            add_weight(f"cross-{i}-{shift}", rows, "geometric", [1., 1.])
    for i in range(8):
        rows = [[1e308, math.nextafter(1e308, 0.)], [TINY, TINY], [0., 0.]]
        add_weight(f"close-{i}", rows, "geometric", [i + 1., 1., 0.])
    extreme = weight_cases + topsis_cases
    assert len(extreme) >= 100
    for case in extreme:
        case.tags.add("pattern:extreme-range")
    return historical + extreme


# ---------------------------------------------------------------------------
# reference evaluation
# ---------------------------------------------------------------------------

def evaluate_ref(case, digits=DIGITS):
    if case.api == "combine_linear":
        return combine_weights_linear(case.sources, case.coefficients, digits)
    if case.api == "combine_geometric":
        return combine_weights_geometric(case.sources, case.coefficients, digits)
    if case.api == "combine":
        return combine_weights(case.sources, case.method, case.coefficients, digits)
    if case.api == "alpha":
        return combine_weights_alpha(case.sources, case.alpha, digits)
    if case.api == "topsis":
        return combined_topsis(case.rows, case.cols, case.values,
                               case.directions, case.sources, case.method,
                               case.coefficients, digits)
    raise ValueError(case.api)


def count_prefix(cases, prefix):
    counter = Counter()
    for case in cases:
        for tag in case.tags:
            if tag.startswith(prefix) and len(tag) > len(prefix):
                counter[tag[len(prefix):]] += 1

    def key(item):
        try:
            return (0, int(item[0]), "")
        except ValueError:
            return (1, 0, item[0])

    return dict(sorted(counter.items(), key=key))


def main():
    cases = build_cases()
    print(f"Historical: {TARGET_CASES}, extreme: {len(cases) - TARGET_CASES}")
    tests = []
    expected_entries = []
    numeric_checks = 0
    rank_vectors = 0
    rank_entries = 0
    error_tests = 0
    for index, case in enumerate(cases):
        if index < TARGET_CASES:
            result = evaluate_ref(case)
        else:
            low = evaluate_ref(case, 720)
            result = evaluate_ref(case, 900)
            assert not is_error(result), (case.label, result)
            for a, b in zip(make_checks(case, low), make_checks(case, result)):
                assert a["f64"] == b["f64"], (case.label, a["name"])
            if case.api == "topsis":
                assert low["evaluation"]["ranks"] == result["evaluation"]["ranks"]
        enrich_tags(case, result)
        body, checks, failed = build_test(index, case, result)
        tests.append({"body": body, "error": failed})
        entries = []
        if not failed:
            for check in checks:
                for hp, f64_value, flag in zip(check["hp"], check["f64"],
                                               check["flags"]):
                    entries.append((check["name"], hp, f64_value, flag))
        expected_entries.append(entries)
        numeric_checks += len(entries)
        if failed:
            error_tests += 1
        elif case.api == "topsis":
            rank_vectors += 1
            rank_entries += len(result["evaluation"]["ranks"])

    normal_tests = len(tests) - error_tests
    print(f"Seed {SEED}: {len(tests)} cases ({normal_tests} numeric, "
          f"{error_tests} error)")
    for engine in ("vm", "native"):
        stats = run_suite(engine, tests, expected_entries)
        if engine == "native":
            print(f"Native maximum absolute error: {float(stats['max_abs']):.3e}")
            print(f"Native maximum relative error (|ref| >= 1e-250): "
                  f"{float(stats['max_rel_all']):.3e}")
            print(f"Native maximum relative error (|ref| >= 1e-12): "
                  f"{float(stats['max_rel_normal']):.3e}")
            print(f"Native maximum relative error (1e-250 < ref < 1e-12): "
                  f"{float(stats['max_rel_tiny']):.3e}")
            print(f"Native tiny-positive checks (actual > 0, rel <= 1e-8): "
                  f"{stats['tiny_checks']}")
            print(f"Native structural-zero exact checks: {stats['zero_checks']}")
            print(f"Native subnormals: {stats['subnormal_checks']}, "
                  f"max ulp error: {stats['max_subnormal_ulp']}, "
                  f"exact bit checks: {stats['exact_checks']}")
    print(f"Per engine: {numeric_checks} numerical checks, "
          f"{rank_vectors} ranking assertions ({rank_entries} rank entries)")
    print("Coverage:")
    print("  kinds:", count_prefix(cases, "kind:"))
    method_counts = Counter(tag for case in cases for tag in case.tags
                            if tag in ("linear", "geometric"))
    print("  methods:", dict(sorted(method_counts.items())))
    print("  sources K:", count_prefix(cases, "K="))
    print("  criteria M:", count_prefix(cases, "M="))
    print("  alternatives N:", count_prefix(cases, "N="))
    print("  APIs:", count_prefix(cases, "api:"))
    print("  error families:", count_prefix(cases, "error_family:"))
    print("  error variants:", count_prefix(cases, "error:"))
    print("  coefficient patterns:", count_prefix(cases, "coeff:"))
    print("  weight matrix patterns:", count_prefix(cases, "weights:"))
    print("  decision patterns:", count_prefix(cases, "decision:"))
    print("  constant positions:", count_prefix(cases, "const:"))
    print("  scenario patterns:", count_prefix(cases, "pattern:"))


if __name__ == "__main__":
    main()
