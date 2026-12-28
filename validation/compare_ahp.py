"""Generate independent QR oracle tests in isolated copies of the Blood package."""

from collections import Counter, defaultdict
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from ahp_reference import evaluate, mp, reference
from m4_suite import bits_to_f64, f64_to_bits


def cases():
    rng = random.Random(20261228)
    for n in range(1, 16):
        for k, noise in enumerate((0, 1e-8, .1, .3, .7, 1.5, 2.2)):
            priorities = [rng.uniform(1, 5) for _ in range(n)]
            a = [[1.] * n for _ in range(n)]
            for i in range(n):
                for j in range(i):
                    x = priorities[i] / priorities[j] * 2**rng.uniform(-noise, noise)
                    a[i][j], a[j][i] = x, 1 / x
            rows = [[rng.randint(-100, 100) for _ in range(n)] for _ in range(5)]
            if n >= 3 and k % 2:
                for row in rows:
                    row[1] = 7
            costs = [j % 2 for j in range(n)]
            yield a, rows + [rows[0]], costs, 180 if k == 1 else 95
            if k == 3 and n >= 3:
                yield [r[::-1] for r in a[::-1]], [r[::-1] for r in rows + [rows[0]]], costs[::-1], 95

    yield [[1, 1e280], [1e-280, 1]], [[0, 1], [1, 0]], [0, 1], 180
    # A cyclic triad has lambda = 1 + t + 1/t. Straddle CR = .10.
    for delta in (-1e-8, 1e-8):
        s = 2 + 2 * .52 * (.10 + delta)
        t = (s + (s*s - 4)**.5) / 2
        yield [[1, t, 1/t], [1/t, 1, t], [t, 1/t, 1]], [[1, 2, 3], [3, 2, 1]], [0, 1, 0], 180


PRELUDE = """namespace mcdm
priv fn oracle_close(actual: Vec<f64>, expected: Vec<f64>, mut out: std.bytes.Bytes) {
    assert actual.len() == expected.len()
    for i in 0..actual.len() {
        assert std.f64.abs(actual[i] - expected[i]) <= 1e-12 + 1e-10 * std.f64.abs(expected[i])
        out.push_u64(std.f64.to_bits(actual[i]))
        out.push_str("\\n")
    }
}
priv fn oracle_distribution(w: Vec<f64>) {
    let total = 0.0
    for i in 0..w.len() {
        assert w[i] > 0.0 && std.f64.is_finite(w[i])
        total = total + w[i]
    }
    assert std.f64.abs(total - 1.0) < 1e-14
}
"""


def vec(xs):
    return "[" + ", ".join(f"std.f64.from_bits({f64_to_bits(float(x))}u64)" for x in xs) + "]"


def build(index, a, rows, costs, digits):
    n = len(a)
    r = reference(a, digits)
    expected = []
    lines = [f'''test "AHP oracle {index}" {{
    let out = std.bytes.Bytes.with_capacity(4096)
    let j = JudgmentMatrix {{ size: {n}, values: {vec(sum(a, []))} }}
    let p = ahp_weights(j)?
    let g = ahp_geometric_weights(j)?
    oracle_distribution(p.weights)
    oracle_distribution(g)
    assert p.iterations >= 1 && p.iterations <= 10000
    assert p.status == .{r["status"]}
    assert p.residual >= 0.0 && p.residual <= 1e-14''']

    def check(name, expr, values):
        lines.append(f"    oracle_close({expr}, {vec(values)}, mut out)")
        expected.extend((name, x) for x in values)

    check("weights", "p.weights", r["weights"])
    check("geometric", "g", r["geometric"])
    for key in ("lambda_max", "consistency_index", "residual"):
        check(key, f"[p.{key}]", [r[key]])
    if n < 3:
        lines.append("    assert p.consistency_ratio is .None")
    else:
        check("consistency_ratio", "[p.consistency_ratio ?? -1.0]", [r["consistency_ratio"]])
    ranks = []
    if r["status"] != "Failed":
        t = evaluate(rows, costs, r["weights"])
        dirs = ", ".join(".Cost" if x else ".Benefit" for x in costs)
        lines.append(f'''    let z = ahp_topsis(DecisionMatrix {{ rows: {len(rows)}, cols: {n},
        directions: [{dirs}], values: {vec(sum(rows, []))} }}, j)?''')
        for key in ("weights", "d_plus", "d_minus", "scores"):
            check("evaluation." + key, "z.evaluation." + key, t[key])
        ranks = t["ranks"]
        lines.append(f"    assert z.evaluation.ranks == {ranks}")
    return "\n".join(lines), expected, r["status"], len(ranks)


@mp.workdps(95)
def report(tmp, inputs, tests):
    maxima = defaultdict(float)
    for i, (_, expected, _, _) in enumerate(tests):
        bits = (tmp / f"{i}.txt").read_text().splitlines()
        actual = [mp.mpf(bits_to_f64(int(x))) for x in bits]
        for x, (name, y) in zip(actual, expected, strict=True):
            error = abs(x - y)
            maxima[name] = max(maxima[name], float(error))
            if error > mp.mpf("1e-12") + mp.mpf("1e-10") * abs(y):
                raise AssertionError((i, name, x, y))
        a = mp.matrix(inputs[i][0])
        n = a.rows
        w = mp.matrix(actual[:n])
        lam, _, reported = actual[2*n:2*n+3]
        aw = a * w
        residual = max(abs(aw[j] / w[j] / lam - 1) for j in range(n))
        if abs(reported - residual) > mp.mpf("1e-15"):
            raise AssertionError((i, reported, residual))
        maxima["recomputed residual"] = max(maxima["recomputed residual"], float(residual))
    print("Native maxima (absolute):", {k: f"{v:.4e}" for k, v in maxima.items()})


def main():
    inputs = list(cases())
    tests = [build(i, *case) for i, case in enumerate(inputs)]
    for engine in ("vm", "native"):
        with tempfile.TemporaryDirectory(prefix="bm-ahp-") as directory:
            tmp = Path(directory)
            package = Path(__file__).resolve().parents[1] / "packages/mcdm"
            for source in package.glob("*.blood"):
                if not source.name.endswith("_tests.blood"):
                    shutil.copyfile(source, tmp / source.name)
            blocks = [PRELUDE]
            for i, (code, *_) in enumerate(tests):
                blocks.append(code)
                if engine == "native":  # VM tests cannot access the host filesystem.
                    blocks.append(f'    provide {{ std.sys.Host }} {{ std.sys.write_text("{i}.txt", out.to_str()?)? }}')
                blocks.append("}")
            (tmp / "oracle_tests.blood").write_text("\n".join(blocks) + "\n", encoding="utf8")
            flags = ["--engine", "vm"] if engine == "vm" else []
            subprocess.run(["blood", "test", *flags, "-k", "AHP oracle"], cwd=tmp, check=True)
            if engine == "native":
                report(tmp, inputs, tests)
    print(f"{len(tests)} cases: {Counter(t[2] for t in tests)}")
    print(f"Per engine: {sum(len(t[1]) for t in tests)} numerical checks, {sum(t[3] for t in tests)} ranks")


if __name__ == "__main__":
    main()
