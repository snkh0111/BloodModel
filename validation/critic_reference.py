"""Small-case CRITIC reference for oriented [0, 1] columns. Standard library only."""
import csv
import json
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations
from pathlib import Path


def decimal(x):
    return Decimal(x.numerator) / Decimal(x.denominator)


def critic(rows):
    """Return population deviations, conflicts, information and weights in column order."""
    n = len(rows)
    if n < 2 or not rows[0] or any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("InvalidShape")
    columns = []
    for col in zip(*rows):
        try:
            values = list(map(Fraction, col))
        except (ValueError, OverflowError, TypeError, ZeroDivisionError) as exc:
            raise ValueError("InvalidValue") from exc
        if not all(0 <= x <= 1 for x in values):
            raise ValueError("InvalidValue")
        mean = sum(values) / n
        columns.append([x - mean for x in values])
    squares = [sum(x * x for x in col) for col in columns]
    active = [j for j, s in enumerate(squares) if s]
    if not active:
        raise ValueError("NoVariation")
    with localcontext() as ctx:
        ctx.prec = 80
        sigma = [decimal(s / n).sqrt() for s in squares]
        conflict = [Decimal(0)] * len(columns)
        for j, k in combinations(active, 2):
            dot = sum(x * y for x, y in zip(columns[j], columns[k]))
            product = squares[j] * squares[k]
            # Keep the Gram determinant exact even when r rounds to +1.
            root = decimal(product).sqrt()
            if dot > 0:
                gap = decimal(product - dot * dot) / (root * (root + decimal(dot)))
            elif dot * dot == product:
                gap = Decimal(2)
            else:
                gap = 1 - decimal(dot) / root
            conflict[j] += gap
            conflict[k] += gap
        information = [s * c for s, c in zip(sigma, conflict)]
        total = sum(information)
        if len(active) == 1:
            weights = [Decimal(bool(s)) for s in squares]
        elif total == 0:
            raise ValueError("NoConflict")
        else:
            weights = [x / total for x in information]
        return dict(sigma=sigma, conflict=conflict, information=information, weights=weights)


def equipment():
    """Independently orient the fixed performance (+) and cost (-) example."""
    with Path(__file__).with_name("case.csv").open(encoding="utf-8-sig", newline="") as f:
        table = csv.reader(f)
        next(table)
        data = [(Fraction(p), Fraction(c)) for _, p, c in table]
    p, c = zip(*data)
    return [[(x - min(p)) / (max(p) - min(p)), (max(c) - y) / (max(c) - min(c))]
            for x, y in data]


if __name__ == "__main__":
    print(json.dumps(critic(equipment()), default=str, indent=2))
