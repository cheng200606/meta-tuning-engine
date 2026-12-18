"""Direction-only diagnostic for the product of two ternary means.

Exact binomial tails govern both axes. This is an analytic power calculation
for hypothetical laws, not an estimate from held-out agent observations.
"""
from fractions import Fraction as F
from functools import lru_cache
import json
from math import comb
from itertools import product

import numpy as np

from crossed_coverage import ALPHA, LAWS, SIZES, mean

LIMIT = 1024
TARGET = F(4, 5)


def tail_limit(n):
    """Maximum count of contrary signs that still rejects. -1 means never."""
    integer_limit = (2**n)*ALPHA.numerator // (2*ALPHA.denominator)
    mass = 0
    for i in range(n//2+1):
        mass += comb(n, i)
        if mass > integer_limit:
            return i-1
    raise ArithmeticError('Invalid level')


def sign_test(positive, negative):
    """Condition on the number of discordances, using the central two-sided test."""
    if not all(type(k) is int and k >= 0 for k in (positive, negative)):
        raise ValueError('Invalid signs')
    r = positive+negative
    tail = sum(comb(r, k) for k in range(min(positive, negative)+1))
    p = min(F(1), F(2*tail, 2**r))
    return p, int(positive > negative)-int(positive < negative)


def direction(search, family):
    """Each input is a pair (number positive, number negative); zeros contribute neither."""
    (ps, s), (pf, f) = sign_test(*search), sign_test(*family)
    return {'p': float(max(ps, pf)), 'direction': s*f if max(ps, pf) <= ALPHA else 0}


def count_rows(p):
    """Row n contains binomial numerators over the denominator p.denominator**n."""
    a, b = p.numerator, p.denominator
    row = [1]
    for _ in range(LIMIT):
        row = [a*x+(b-a)*y for x, y in zip([0]+row, row+[0], strict=True)]
        yield row


@lru_cache(None)
def boundaries():
    # Work with integer binomial coefficients to avoid one-count errors at a cutoff.
    result = []
    for n, row in enumerate(count_rows(F(1, 2)), 1):
        mass = 0
        for k, count in enumerate(row):
            mass += count
            if 2*mass*ALPHA.denominator > (2**n)*ALPHA.numerator:
                result.append(k-1)
                break
    return result


@lru_cache(None)
def probabilities(axis):
    """All rejection probabilities as exact fractions. Axes in LAWS have two points."""
    lo, p = axis
    if not (lo in (-1, 0) and 0 <= p <= 1):
        raise ValueError('Invalid two-point law')
    out = []
    first = next(i+1 for i, k in enumerate(boundaries()) if k >= 0)
    for n, (row, limit) in enumerate(zip(count_rows(p), boundaries(), strict=True), 1):
        den = p.denominator**n
        if lo == 0:
            # Every observed nonzero sign is positive. This rejects when r >= first.
            out.append((F(den-sum(row[:first]), den), F(0)))
        else:
            out.append((F(sum(row[n-limit:]), den), F(sum(row[:limit+1]), den)))
    return out


def joint(x, y):
    a, b = x
    c, d = y
    return a*c+b*d, a*d+b*c


def pct(v):
    return round(100*float(v), 10)


def powers(x, y, n, m):
    a, b = joint(probabilities(x)[n-1], probabilities(y)[m-1])
    gap = mean(x)*mean(y)
    if (b if gap > 0 else a if gap < 0 else a+b) > ALPHA:
        raise ArithmeticError('Wrong directional claim exceeds the allocated error rate')
    return {'searches': n, 'families': m, 'positive_pct': pct(a), 'negative_pct': pct(b)}


def plan(x, y, limit=LIMIT):
    """Exact threshold checks for every point that could meet the target.

    The floating screen uses a slack > 100 machine epsilons for products in [0,1].
    Once a design passes, only strictly better total costs can supersede it.
    """
    truth = mean(x)*mean(y)
    if not truth:
        return None
    a, b = probabilities(x)[:limit], probabilities(y)[:limit]
    pos, neg = np.array(b, dtype=float).T
    goal = 0 if truth > 0 else 1
    if goal:
        pos, neg = neg, pos
    best, first = None, None
    for n, pair in enumerate(a, 1):
        if first is None and joint(pair, b[n-1])[goal] >= TARGET:
            first = n
        bound = limit if best is None else min(limit, sum(best)-n-1)
        if bound < 1:
            continue
        screen = float(pair[0])*pos[:bound]+float(pair[1])*neg[:bound]
        for i in np.flatnonzero(screen >= float(TARGET)-1e-13):
            if joint(pair, b[i])[goal] >= TARGET:
                best = (n, int(i+1))
                break
    return {'first_equal': powers(x, y, first, first) if first else None,
            'next_equal': powers(x, y, first+1, first+1) if first and first < limit else None,
            'minimum_count_sum': powers(x, y, *best) if best else None}


def report():
    return dict(type='hypothetical_direction_test_no_agent_data', alpha=str(ALPHA),
                target=str(TARGET), max_per_axis=LIMIT,
                scenarios={k: dict(effect_pp=pct(mean(x)*mean(y)),
                                   grid=[powers(x, y, n, m) for n, m in product(SIZES, repeat=2)],
                                   planning=plan(x, y)) for k, (x, y) in LAWS.items()})


if __name__ == '__main__':
    print(json.dumps(report(), indent=2))
