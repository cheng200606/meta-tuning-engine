"""Randomized exact top-k verification with untrusted column totals.

The exact minimax formula is conditional on accurate totals. The stopping
condition and the algorithm's correctness NEVER depend on their accuracy.
"""
from fractions import Fraction
from itertools import product
import json
from math import isqrt
from typing import NamedTuple

from certificate_cost import separators
from forecast_audit import Outcome, rank

DESIGNS = ((2, 1), (4, 1), (4, 2), (6, 1), (6, 2), (6, 3), (9, 1), (9, 3), (9, 6))
SIZES = (1, 2, 4, 8, 12, 20, 40, 64, 256, 1024, 4096)


def design(c, k, n):
    if not all(type(v) is int for v in (c, k, n)) or not 0 < k < c or n < 1:
        raise ValueError('Expected integer C, k, n with 0 < k < C and n >= 1')


class Plan(NamedTuple):
    winners: tuple
    available: tuple
    quota: tuple

    @property
    def minimum_if_correct(self):
        return sum(self.quota)

    def expected_if_correct(self, n):
        return sum(Fraction((n+1)*q, b+1) for b, q in zip(self.available, self.quota, strict=True))


def count_plan(hints, k, n):
    """The number and identities of actual supporting cells are still unknown."""
    c = len(hints)
    design(c, k, n)
    if any(type(v) is not int or not 0 <= v <= n for v in hints):
        raise ValueError('Expected one predicted integer count per column')
    winners = tuple(sorted(rank(hints, k)))
    available = tuple(x if i in winners else n-x for i, x in enumerate(hints))
    _, _, q = min(separators([0]*c, [n]*c, available, winners),
                  key=lambda x: (sum(x[2]), x[0], x[1]))
    return Plan(winners, available, q)


def count_audit(hints, k, n, orders, read):
    """Use an independent uniform permutation of tasks per column for the bound.

    Returns the same reference set even with bad hints or adversarial permutations.
    The final scan is a fallback only. We verify stability after every read.
    """
    planned = count_plan(hints, k, n)
    c = len(hints)
    if (len(orders) != c or any(len(order) != n or set(order) != set(range(n)) or
            any(type(t) is not int for t in order) for order in orders)):
        raise ValueError('Missing or invalid task permutation')
    used, known, trace = [0]*c, [0]*c, []

    def observe(i):
        t = orders[i][used[i]]
        value = read(t, i)
        if value not in (0, 1):
            raise ValueError('Missing verdict')
        used[i] += 1
        known[i] += int(value)
        trace.append((t, i, int(value)))
        current = tuple(sorted(rank(known, k)))
        worst = [v if j in current else v+n-used[j] for j, v in enumerate(known)]
        if tuple(sorted(rank(worst, k))) == current:
            return Outcome(current, tuple(trace))
        return None

    for i, q in enumerate(planned.quota):
        while (known[i] if i in planned.winners else used[i]-known[i]) < q and used[i] < n:
            result = observe(i)
            if result is not None:
                return result
    # Advice has failed. Use only the observed evidence, with no repeated reads.
    for i in range(c):
        while used[i] < n:
            result = observe(i)
            if result is not None:
                return result
    raise AssertionError('A complete table must be certified')


def ratio(c, k, n, a, b):
    """k copies of a mandatory supports, C-k copies of b."""
    design(c, k, n)
    if not (0 <= a <= n and 0 <= b <= n and a+b >= n):
        raise ValueError('Infeasible pair of quotas')
    return (n+1)*(Fraction(k*a, a+1)+Fraction((c-k)*b, b+1))/(k*a+(c-k)*b)


def worst_accurate_totals(c, k, n):
    design(c, k, n)
    values = [ratio(c, k, n, t, n-t) for t in range(n+1)]
    best = max(values)
    return best, [t for t, r in enumerate(values) if r == best]


def case(c, k, n):
    worst, args = worst_accurate_totals(c, k, n)
    m, d = min(k, c-k), isqrt(n)
    strict = ratio(c, m, n, n-d+1, d)
    # All winners are perfect, losers miss exactly one EXCLUDING its predicted position.
    displaced = Fraction(2*m*n + (c-m)*n, 2*(m*n+c-m)) if n > 1 else None
    if not 1 <= strict <= worst <= Fraction(c, m) or displaced is not None and displaced > worst:
        raise AssertionError('Invalid bounds')
    return dict(C=c, k=k, n=n, extremal_totals=args, worst=str(worst), d=d, strict=str(strict),
                displaced=None if displaced is None else str(displaced), upper=str(Fraction(c, m)),
                no_hint_two_columns=str(Fraction(2*n+1, n+1)) if c == 2 else None)


def independent_minimum(scores, k, n):
    """Brute-force all supporting count vectors, no separator or planner calls."""
    c = len(scores)
    selected = sorted(range(c), key=lambda i: (scores[i], -i), reverse=True)[:k]
    outside = [j for j in range(c) if j not in selected]
    limits = [x if i in selected else n-x for i, x in enumerate(scores)]
    best = c*n+1
    for q in product(*(range(b+1) for b in limits)):
        cost = sum(q)
        if cost < best and all((q[i], -i) > (n-q[j], -j) for i in selected for j in outside):
            best = cost
    return best


def verify_small():
    results = []
    for c in range(2, 5):
        for k in range(1, c):
            for n in range(1, 6):
                best, args = worst_accurate_totals(c, k, n)
                empirical = Fraction(0)
                checked = 0
                for v in product(range(n+1), repeat=c):
                    p = count_plan(v, k, n)
                    opt = independent_minimum(v, k, n)
                    if opt != p.minimum_if_correct:
                        raise AssertionError('Brute-force cost differs from planner')
                    value = p.expected_if_correct(n) / opt
                    if len(set(v)) == 1 and v[0] in args and value != best:
                        raise AssertionError('Tie construction not tight')
                    empirical = max(empirical, value)
                    checked += 1
                if best != empirical:
                    raise AssertionError('Incorrect conditional ratio')
                results.append(dict(C=c, k=k, n=n, checked=checked, max_ratio=str(empirical)))
    return results


def run():
    return dict(scope='analytic, all initially unobserved binary cells, exact release',
                grid=[case(c, k, n) for c, k in DESIGNS for n in SIZES], small=verify_small())


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
