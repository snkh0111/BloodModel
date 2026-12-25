"""Independent 50-digit Decimal verification for examples/supplier.

NOTE: data.csv is a SYNTHETIC illustrative dataset created for BloodModel.
"""
from __future__ import annotations

import csv
from decimal import Decimal as D, getcontext
from pathlib import Path
import re
import subprocess
import sys

getcontext().prec = 50
HERE = Path(__file__).resolve().parent
DIRECTIONS = ["-", "-", "+", "+", "+"]  # cost, cost, benefit, benefit, benefit
PREF_WEIGHTS = [D("0.30"), D("0.20"), D("0.20"), D("0.20"), D("0.10")]


def solve_topsis(z_cols: list[list[D]], weights: list[D], names: list[str]) -> dict:
    w_sum = sum(weights)
    w = [x / w_sum for x in weights]
    rows = []
    for name, row in zip(names, zip(*z_cols)):
        dp = sum(((D(1) - x) * wi) ** 2 for x, wi in zip(row, w)).sqrt()
        dm = sum((x * wi) ** 2 for x, wi in zip(row, w)).sqrt()
        rows.append((name, dp, dm, dm / (dp + dm)))
    scores = [r[3] for r in rows]
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    ranks = [0] * len(scores)
    leader = 0
    for k, idx in enumerate(order):
        if scores[order[leader]] - scores[idx] > D("1e-12"):
            leader = k
        ranks[idx] = leader + 1
    return {
        "weights": w,
        "rows": [
            {"name": r[0], "d_plus": r[1], "d_minus": r[2], "score": r[3], "rank": rk}
            for r, rk in zip(rows, ranks)
        ],
    }


def compute_reference() -> tuple[list[str], list[D], dict, dict, dict]:
    with (HERE / "data.csv").open(encoding="utf-8") as f:
        header, *rows = csv.reader(f)
    names = [r[0] for r in rows]
    cols = list(zip(*[[D(v) for v in r[1:]] for r in rows]))
    z_cols = []
    for col, d in zip(cols, DIRECTIONS):
        lo, hi = min(col), max(col)
        z_cols.append([(x - lo if d == "+" else hi - x) / (hi - lo) for x in col])
    n = D(len(names))
    ln_n = n.ln()
    entropy = []
    for col in z_cols:
        s = sum(col)
        p = [x / s for x in col]
        entropy.append(-sum(x * x.ln() for x in p if x > 0) / ln_n)
    div = [D(1) - h for h in entropy]
    ent_w = [v / sum(div) for v in div]
    return (
        names,
        entropy,
        solve_topsis(z_cols, [D(1)] * len(DIRECTIONS), names),
        solve_topsis(z_cols, PREF_WEIGHTS, names),
        solve_topsis(z_cols, ent_w, names),
    )


def print_table(title: str, res: dict) -> None:
    print(f"\n{title}")
    print("  weights: " + " ".join(f"{float(w):.6f}" for w in res["weights"]))
    for r in res["rows"]:
        print(
            f"  {r['name']:10s}  score {float(r['score']):.6f}  "
            f"D+ {float(r['d_plus']):.6f}  D- {float(r['d_minus']):.6f}  rank {r['rank']}"
        )


def verify_blood_output(names: list[str], ent: list[D], eq: dict, pref: dict, auto: dict) -> None:
    cmd = ["blood", "run", "supplier.main", "--", str(HERE / "data.csv")]
    proc = subprocess.run(cmd, cwd=HERE.parent.parent, capture_output=True, text=True, check=True)
    out = proc.stdout
    print(out)
    pattern = re.compile(
        r"^\s*(\S+)\s+score\s+([0-9.]+)\s+D\+\s+([0-9.]+)\s+D-\s+([0-9.]+)\s+rank\s+(\d+)\s*$",
        re.MULTILINE,
    )
    matches = pattern.findall(out)
    expected_all = eq["rows"] + pref["rows"] + auto["rows"]
    assert len(matches) == len(expected_all), f"expected {len(expected_all)} rows, got {len(matches)}"
    for (m_name, m_sc, m_dp, m_dm, m_rk), exp in zip(matches, expected_all):
        assert m_name == exp["name"], f"{m_name} != {exp['name']}"
        assert int(m_rk) == exp["rank"], f"{m_name}: rank {m_rk} != {exp['rank']}"
        assert abs(D(m_sc) - exp["score"]) <= D("1e-6"), f"{m_name}: score {m_sc} vs {exp['score']}"
        assert abs(D(m_dp) - exp["d_plus"]) <= D("1e-6"), f"{m_name}: D+ {m_dp} vs {exp['d_plus']}"
        assert abs(D(m_dm) - exp["d_minus"]) <= D("1e-6"), f"{m_name}: D- {m_dm} vs {exp['d_minus']}"
    print(f"VERIFIED: supplier ({len(expected_all)} row comparisons passed within 1e-6 rounding).")


if __name__ == "__main__":
    names, ent, eq, pref, auto = compute_reference()
    if "--check-blood" in sys.argv:
        verify_blood_output(names, ent, eq, pref, auto)
    else:
        print("Entropy: " + " ".join(f"{float(h):.6f}" for h in ent))
        print_table("Equal weights", eq)
        print_table("Procurement preference weights", pref)
        print_table("Entropy weights", auto)
