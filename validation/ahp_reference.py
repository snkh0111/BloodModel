"""Independent positive-matrix oracle. Install mpmath==1.3.0 in a venv."""

from math import prod

from mpmath import mp

# Saaty (2013), Notices of the AMS, p. 200, Table 4, in hundredths.
RI = (None, 0, 0, 52, 89, 111, 125, 135, 140, 145, 149, 152, 154, 156, 158, 159)


def unit_sum(values):
    total = mp.fsum(values)
    return [x / total for x in values]


def reference(rows, digits=95):
    """For valid inputs, solve a diagonally similar problem via general QR."""
    n = len(rows)
    if not 1 <= n <= 15 or any(len(row) != n for row in rows):
        raise ValueError("Invalid shape")
    with mp.workdps(digits):
        a = mp.matrix(rows)
        if not all(mp.isfinite(x) and x > 0 for x in a):
            raise ValueError("Expected finite positive entries")
        # D = diag(first column). In the consistent case D^-1 A D is all ones,
        # even for priorities separated by hundreds of orders of magnitude.
        scale = [a[i, 0] for i in range(n)]
        b = mp.matrix([[a[i, j] * scale[j] / scale[i] for j in range(n)]
                       for i in range(n)])
        roots, vectors = mp.eig(b)
        k = max(range(n), key=lambda j: mp.re(roots[j]))
        lam = mp.re(roots[k])
        weights = unit_sum([abs(vectors[i, k]) * scale[i] for i in range(n)])
        y = a * mp.matrix(weights)
        residual = max(abs(y[i] / weights[i] / lam - 1) for i in range(n))
        if residual >= mp.mpf("1e-80"):
            raise ArithmeticError("Unresolved Perron pair")
        geometric = unit_sum([mp.root(prod(a[i, j] for j in range(n)), n)
                              for i in range(n)])
        ci = (lam - n) / (n - 1) if n > 1 else mp.zero
        cr = ci * 100 / RI[n] if n > 2 else None
        status = "NotApplicable" if cr is None else "Passed" if cr < mp.mpf(".10") else "Failed"
        return dict(weights=weights, geometric=geometric, lambda_max=lam,
                    consistency_index=ci, consistency_ratio=cr, status=status,
                    residual=residual)


@mp.workdps(95)
def evaluate(rows, costs, weights):
    """Orient integer data, remove constants and rank by weighted ideal distances."""
    columns = list(zip(*rows))
    span = [max(c) - min(c) for c in columns]
    active = unit_sum([w if s else mp.zero for w, s in zip(weights, span)])
    points = []
    for row in rows:
        point = []
        for j, x in enumerate(row):
            num = max(columns[j]) - x if costs[j] else x - min(columns[j])
            point.append(mp.mpf(num) / span[j] if span[j] else mp.zero)
        points.append(point)
    plus = [mp.norm([w * (1 - x) for w, x in zip(active, p)]) for p in points]
    minus = [mp.norm([w * x for w, x in zip(active, p)]) for p in points]
    scores = [m / (p + m) for p, m in zip(plus, minus)]
    ranks = [0] * len(rows)
    leader = None
    for rank, i in enumerate(sorted(range(len(rows)), key=scores.__getitem__, reverse=True), 1):
        if leader is None or scores[leader] - scores[i] > mp.mpf("1e-12"):
            leader, place = i, rank
        ranks[i] = place
    return dict(weights=active, d_plus=plus, d_minus=minus, scores=scores, ranks=ranks)
