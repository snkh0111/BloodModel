"""Independent fixture generator. Run with Python 3.11+."""
import csv, json
from decimal import Decimal as D, getcontext
from pathlib import Path

getcontext().prec = 50
root = Path(__file__).parent
with (root / "case.csv").open(encoding="utf-8-sig") as f:
    header, *rows = csv.reader(f)
names = [row[0] for row in rows]
cols = list(zip(*[[D(x) for x in row[1:]] for row in rows]))
assert len(cols) == 2 and len(set(names)) == len(rows)
z = []
for col, benefit in zip(cols, [True, False]):
    lo, hi = min(col), max(col)
    z.append([(x-lo if benefit else hi-x)/(hi-lo) for x in col])
p = [[x/sum(c) for x in c] for c in z]
h = [-sum(x*x.ln() for x in c if x)/D(len(rows)).ln() for c in p]
weights = [(1-e)/sum(1-v for v in h) for e in h]
results = []
for name, row in zip(names, zip(*z)):
    plus = sum(((1-x)*w)**2 for x,w in zip(row, weights)).sqrt()
    minus = sum((x*w)**2 for x,w in zip(row, weights)).sqrt()
    results.append(dict(id=name, normalized=row, d_plus=plus, d_minus=minus,
                        score=minus/(plus+minus)))
for r in results:
    r["rank"] = 1 + sum(v["score"] > r["score"] for v in results)
assert [r["rank"] for r in results] == [1,3,2]
print(json.dumps(dict(entropy=h, weights=weights, results=results), default=str, indent=2))
