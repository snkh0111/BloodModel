"""Generate isolated VM/native assertions from independent CRITIC and TOPSIS oracles."""
from pathlib import Path
import random
import shutil
import subprocess
import tempfile

from critic_reference import critic
from m4_suite import f64_to_bits, ref_normalize, ref_topsis


def cases():
    yield [[60, 100], [75, 130], [90, 140]], [0, 1]
    yield [[0, 0, 1], [1, 1, 0]], [0, 0, 0]
    yield [[1, 1], [2, 2]], [1, 0]
    yield [[7, 3], [7, 1], [7, 3]], [0, 1]
    yield [[0, 0, 0], [0.5, 0.5 + 2**-50, 0.5 - 2**-49], [1, 1, 1]], [0]*3
    rng = random.Random(901)
    for n, m in [(4, 3), (5, 8), (12, 4), (8, 6)]:
        rows = [[rng.randint(-200, 200) for _ in range(m)] for _ in range(n)]
        dirs = [j % 2 for j in range(m)]
        yield rows, dirs
        yield rows[::-1], dirs
        yield [row[::-1] for row in rows], dirs[::-1]
        yield rows * 2, dirs
        yield [[x * 2 + 3 for x in row] for row in rows], dirs


def literal(x):
    return f"std.f64.from_bits({f64_to_bits(float(x))}u64)"


def main():
    tests = ['''namespace mcdm
priv fn verify_vector(actual: Vec<f64>, expected: Vec<f64>) {
    assert actual.len() == expected.len()
    for i in 0..actual.len() {
        assert std.f64.abs(actual[i] - expected[i]) <= 1e-12 + 1e-10 * std.f64.abs(expected[i])
    }
}
''']
    checks = ranks = 0
    for index, (rows, dirs) in enumerate(cases()):
        n, m = len(rows), len(dirs)
        values = [float(x) for row in rows for x in row]
        z = ref_normalize(n, m, values, dirs)
        data = z["values"]
        c = critic([data[i:i+m] for i in range(0, n*m, m)])
        t = ref_topsis(n, m, data, z["constant"], list(map(float, c["weights"])))
        directions = ", ".join(".Cost" if d else ".Benefit" for d in dirs)
        tests.append(f'''test "CRITIC Decimal case {index}" {{
    let r = critic_topsis(DecisionMatrix {{ rows: {n}, cols: {m},
        directions: [{directions}], values: [{", ".join(map(literal, values))}] }})?''')
        for prefix, result in [("normalized", {"values": data}), ("critic", c), ("evaluation", t)]:
            for field, vector in result.items():
                if field == "ranks":
                    ranks += n
                    tests.append(f"    assert r.evaluation.ranks == {vector}")
                else:
                    checks += len(vector)
                    expected = ", ".join(map(literal, vector))
                    tests.append(f"    verify_vector(r.{prefix}.{field}, [{expected}])")
        tests.append("}")
    with tempfile.TemporaryDirectory(prefix="bm-critic-") as tmp:
        package = Path(__file__).resolve().parents[1] / "packages/mcdm"
        for source in package.glob("*.blood"):
            if not source.name.endswith("_tests.blood"):
                shutil.copyfile(source, Path(tmp) / source.name)
        (Path(tmp) / "oracle_tests.blood").write_text("\n".join(tests) + "\n", encoding="utf8")
        for flags in (["--engine", "vm"], []):
            subprocess.run(["blood", "test", *flags, "-k", "CRITIC Decimal"], cwd=tmp, check=True)
    print(f"CRITIC: {index + 1} cases, {checks} numerical checks, {ranks} ranks per engine")


if __name__ == "__main__":
    main()
