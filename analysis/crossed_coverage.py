"""Exact finite-grid diagnostics. All laws below are hypothetical, not agent outcomes.

Each axis has a prespecified two-point distribution. The third confidence
procedure is blind to the support, allowing any ternary observation. We
enumerate counts, never draw pseudo-random observations or read benchmark data.
"""
from fractions import Fraction as F
from functools import lru_cache
from itertools import product
import json
from math import comb, fsum

import numpy as np
from paired_search_blocks import binomial_interval

ALPHA = F(1, 40)
SIZES = (12, 24, 48, 96, 192)
LAWS = {
    'sparse': ((0, F(1, 20)), (-1, F(3, 4))),
    'regular': ((0, F(1, 5)), (-1, F(3, 4))),
    'weak': ((0, F(1, 5)), (-1, F(3, 5))),
    'neutral': ((0, F(1, 5)), (-1, F(1, 2))),
    'reversed': ((-1, F(3, 5)), (-1, F(3, 4))),
    'double-null': ((-1, F(1, 2)), (-1, F(1, 2))),
    'rare-both': ((0, F(1, 20)), (0, F(1, 20))),
}


def mean(axis):
    lo, p = axis
    return lo + (1-lo)*p


def binomial_weights(n, a, b):
    """P(count=k) has denominator b**n. 0**0 means 1."""
    return [comb(n, k)*a**k*(b-a)**(n-k) for k in range(n+1)]


@lru_cache(None)
def binomial(n, p):
    numerator = binomial_weights(n, p.numerator, p.denominator)
    den = p.denominator**n
    return np.array([x/den for x in numerator])


@lru_cache(None)
def conditional_law(n):
    return np.stack([binomial(n, F(i, n)) for i in range(n+1)])


def cdf_at_least(event, threshold):
    """For every possible observed count pair, is the resampling mass >= threshold?"""
    n, m = (v-1 for v in event.shape)
    probability = conditional_law(n) @ event.astype(float) @ conditional_law(m).T
    answer = probability >= float(threshold)
    # The tolerance dominates roundoff from two dot products of nonnegative vectors.
    # At a potential equality, compare integers with a common denominator instead.
    for a, b in np.argwhere(np.abs(probability-float(threshold)) < 1e-11):
        x = binomial_weights(n, int(a), n)
        y = binomial_weights(m, int(b), m)
        mass = sum(x[i]*y[j] for i, j in np.argwhere(event))
        answer[a, b] = mass*threshold.denominator >= threshold.numerator*n**n*m**m
    return answer


@lru_cache(None)
def tails(n, m, lo, low, truth):
    x = lo*n + (1-lo)*np.arange(n+1)
    y = low*m + (1-low)*np.arange(m+1)
    lhs, rhs = np.outer(x, y)*truth.denominator, n*m*truth.numerator
    # Quantile q(u) = inf{s: F(s)>=u}. Include endpoints at atoms.
    below = cdf_at_least(lhs < rhs, 1-ALPHA/2)
    above = ~cdf_at_least(lhs <= rhs, ALPHA/2)
    return below, above


@lru_cache(None)
def all_zero_interval(n, m, lo, low):
    x = lo*n + (1-lo)*np.arange(n+1)
    y = low*m + (1-low)*np.arange(m+1)
    matrix = np.outer(x, y)
    return ~cdf_at_least(matrix < 0, ALPHA/2) & cdf_at_least(matrix <= 0, 1-ALPHA/2)


@lru_cache(None)
def cp(k, n, error):
    """A central Clopper-Pearson interval. No data leave both endpoints possible."""
    if type(k) is not int or type(n) is not int or not (0 <= k <= n and 0 < error < 1):
        raise ValueError('Invalid count or error probability')
    return tuple(binomial_interval(k, n, float(error))) if n else (0., 1.)


def extrema(x, y):
    values = [s*t for s, t in product(x, y)]
    return min(values), max(values)


def ternary(plus, minus, n):
    """Estimate E[X] = P(X != 0)*(2*P(X=1 | X != 0)-1) without assuming direction."""
    r = plus+minus
    rate = cp(r, n, ALPHA/4)
    sign = tuple(2*p-1 for p in cp(plus, r, ALPHA/4))
    return extrema(rate, sign)


@lru_cache(None)
def endpoints(n, low, blind):
    result = []
    for k in range(n+1):
        if blind:
            result.append(ternary(k, n-k if low == -1 else 0, n))
        else:
            result.append([low+(1-low)*p for p in cp(k, n, ALPHA/2)])
    return np.array(result).T


def exact_intervals(n, m, x, y, blind):
    a, b = endpoints(n, x, blind), endpoints(m, y, blind)
    corners = [np.outer(u, v) for u, v in product(a, b)]
    return np.min(corners, axis=0), np.max(corners, axis=0)

def design(n, m, x, y):
    s, p = x
    t, q = y
    if not (s in (-1, 0) and t in (-1, 0) and 0 <= p <= 1 and 0 <= q <= 1
            and 0 < n <= 192 and 0 < m <= 192 and p.denominator*q.denominator <= 1000000):
        raise ValueError('Outside the verified design range')
    truth = mean(x)*mean(y)
    weights = np.outer(binomial(n, p), binomial(m, q))
    if abs(weights.sum()-1) > 1e-12:
        raise ArithmeticError('Probability mass mismatch')

    def pct(z):
        return round(100*float(z), 10)

    def summary(cover, positive, negative, zero):
        return {name: pct(fsum(weights[mask])) for name, mask in zip(
            ('coverage_pct', 'positive_pct', 'negative_pct', 'zero_interval_pct'),
            (cover, positive, negative, zero), strict=True)}

    below, above = tails(n, m, s, t, truth)
    neg, pos = tails(n, m, s, t, F(0))
    zero = all_zero_interval(n, m, s, t)
    percentile = summary(~(below | above), pos, neg, zero)
    z1 = (1-p)**n if s == 0 else 0
    z2 = (1-q)**m if t == 0 else 0
    collapse = z1+z2-z1*z2
    result = dict(searches=n, families=m, effect_pp=pct(truth),
                  all_zero_axis_pct=pct(collapse),
                  coverage_ceiling_pct=pct(1-collapse) if truth else 100.,
                  percentile=percentile)
    for key, blind in [('known_support', False), ('ternary', True)]:
        low, high = exact_intervals(n, m, s, t, blind)
        # CP is evaluated in double precision. Treat values within 1e-13 as equal.
        result[key] = summary((low <= float(truth)+1e-13) & (high >= float(truth)-1e-13),
                              low > 1e-13, high < -1e-13, (low == 0) & (high == 0))
        if result[key]['coverage_pct'] < 97.5-1e-9:
            raise ArithmeticError('Conservative interval below its nominal guarantee')
    if (percentile['coverage_pct'] > result['coverage_ceiling_pct']+1e-9 or
            percentile['zero_interval_pct']+1e-9 < result['all_zero_axis_pct']):
        raise ArithmeticError('Zero-axis inequality')
    return result


def report():
    def metadata(axis):
        return {'support': [axis[0], 1], 'positive_probability': str(axis[1])}
    return dict(type='hypothetical_exact_coverage_diagnostic_no_agent_data',
                alpha=str(ALPHA), axes='independent iid searches and independent iid single-task families',
                quantile='left generalized inverse of the complete conditional resampling law',
                scenarios={k:dict(search=metadata(x), family=metadata(y),
                                  grid=[design(n, m, x, y) for n, m in product(SIZES, repeat=2)])
                           for k, (x, y) in LAWS.items()})


if __name__ == '__main__':
    print(json.dumps(report(), indent=2))
