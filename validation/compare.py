"""Run independent Decimal-to-Blood comparisons without editing the package or fixture."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent / "packages" / "mcdm"


def run_fixture(run_native: bool = True) -> None:
    reference = json.loads(subprocess.check_output([sys.executable, str(HERE / "reference.py")]))
    if reference != json.loads((HERE / "expected.json").read_text(encoding="utf-8")):
        raise SystemExit("Python reference differs from expected.json. Inspect the fixture.")
    with (HERE / "case.csv").open(encoding="utf-8-sig") as f:
        _, *rows = csv.reader(f)
    values = ", ".join(repr(float(v)) for row in rows for v in row[1:])
    checks = []

    def compare(field, value):
        expected = repr(float(value))
        checks.append(f"assert std.f64.abs(r.{field} - {expected}) <= 1e-12 + 1e-10 * std.f64.abs({expected})")

    for j, value in enumerate(reference["entropy"]):
        compare(f"entropy[{j}]", value)
        compare(f"evaluation.weights[{j}]", reference["weights"][j])
    for i, row in enumerate(reference["results"]):
        for j, value in enumerate(row["normalized"]):
            compare(f"normalized.values[{2*i+j}]", value)
        for name in ("d_plus", "d_minus", "score"):
            field = "scores" if name == "score" else name
            compare(f"evaluation.{field}[{i}]", row[name])
        checks.append(f'assert r.evaluation.ranks[{i}] == {row["rank"]}')

    source = f"""namespace mcdm
test "Python Decimal comparison" {{
    let r = entropy_topsis(DecisionMatrix {{
        rows: {len(rows)}, cols: 2, directions: [.Benefit, .Cost], values: [{values}]
    }})?
""" + "\n".join("    " + line for line in checks) + "\n}\n"
    engines = [["--engine", "vm"]] + ([[]] if run_native else [])
    with tempfile.TemporaryDirectory(prefix="bloodmodel-") as tmp:
        for path in PACKAGE.glob("*.blood"):
            if not path.name.endswith("_tests.blood"):
                shutil.copyfile(path, Path(tmp) / path.name)
        (Path(tmp) / "reference_tests.blood").write_text(source, encoding="utf-8")
        for flags in engines:
            subprocess.run(["blood", "test", *flags], cwd=tmp, check=True)
    print(f"Python fixture matches. {len(checks)} checks passed per engine.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare Blood MCDM against Python Decimal.")
    parser.add_argument("--fixture-only", action="store_true", help="Only run the fixed case.csv fixture.")
    parser.add_argument("--vm-only", action="store_true", help="Only run VM checks (skip native builds).")
    parser.add_argument("--seed", type=int, default=20260401, help="Fixed RNG seed for M4 suite.")
    args = parser.parse_args()

    run_fixture(run_native=not args.vm_only)
    if args.fixture_only:
        return

    sys.path.insert(0, str(HERE))
    import m4_suite

    rc = m4_suite.run_suite(seed=args.seed, vm_only=args.vm_only)
    if rc != 0:
        raise SystemExit(rc)


if __name__ == "__main__":
    main()
