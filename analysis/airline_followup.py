"""Plan one future round of A1 adjudication. No human outcomes are generated.

Inputs are absolute validation coefficients after merging repeated coordinates.
Each position has a fixed binary value, flipped for negative coefficients.
Identical values in different positions do not invalidate a hypergeometric draw.
"""
from fractions import Fraction
from math import ceil


def pascal(N):
    rows = [[1]]
    for _ in range(N):
        old = rows[-1]
        rows.append([1] + [a+b for a, b in zip(old, old[1:])] + [1])
    return rows


def limits(N, n, binom):
    """Equal-tailed 95% finite-population interval for each possible count x.

    Keep K if BOTH inclusive tail counts exceed C(N,n)/40. Maintain the
    integer number of subsets with >= x successes. Turning a failure into
    a success adds only subsets containing it and exactly x-1 other successes.
    Both pointers x and K only move forward. No monotonicity in n is assumed.
    """
    if not (0 <= n <= N < len(binom)):
        raise ValueError('Invalid draw size or coefficient table')
    D = binom[N][n]
    K, tail = 0, D
    lower = [0]
    for x in range(1, n+1):
        tail -= binom[K][x-1] * (binom[N-K][n-x+1] if n-x+1 <= N-K else 0)
        while 40*tail <= D:
            tail += binom[K][x-1] * (binom[N-K-1][n-x] if n-x <= N-K-1 else 0)
            K += 1
        if K < x or K > N - n + x or tail > D:
            raise ArithmeticError('Hypergeometric inversion')
        lower.append(K)
    return [(lo, N-dual) for lo, dual in zip(lower, reversed(lower))]


def min_coverage(N, n, intervals, binom):
    """Exact coverage at all possible true success counts."""
    mass = [0]*(N+1)
    for x, (lo, hi) in enumerate(intervals):
        if not (x <= lo <= hi <= N - n + x):
            raise ArithmeticError('Invalid interval')
        for K in range(lo, hi+1):
            mass[K] += binom[K][x]*binom[N-K][n-x]
    D = binom[N][n]
    if min(mass)*20 < 19*D or max(mass) > D or mass != mass[::-1]:
        raise ArithmeticError('Coverage check')
    worst = min(mass)
    return dict(minimum_fraction=str(Fraction(worst,D)), first_at=mass.index(worst),
                minimum_pct=round(100*worst/D, 8))


def workload(singles, doubles, n):
    N = singles + 2*doubles
    if min(singles,doubles,n) < 0 or n > N:
        raise ValueError('Invalid number of positions')
    # A duplicate pair produces one fewer unique review if both positions were drawn.
    duplicate = Fraction(doubles*n*(n-1), N*(N-1)) if N >= 2 else Fraction()
    return dict(minimum=max(n-doubles, ceil(n/2)), maximum=min(n, singles+doubles),
                mean_fraction=str(n-duplicate), mean=round(float(n-duplicate), 8))


def plan(singles, doubles, prepaid, den, binom, targets=(10, 5, 1, 0)):
    N = singles + 2*doubles
    selected, widths = {}, []
    for n in range(N+1):
        intervals = limits(N, n, binom)
        width = max(hi-lo for lo,hi in intervals)
        widths.append(width)
        for target in targets:
            if str(target) in selected or 100*width > target*den:
                continue
            witness = next(x for x,(lo,hi) in enumerate(intervals) if hi-lo == width)
            num = workload(singles, doubles, n)
            avg = prepaid+Fraction(num['mean_fraction'])
            selected[str(target)] = dict(draw=n, width=width, width_pp=round(100*width/den, 8),
                witness=witness, limits=list(intervals[witness]),
                unique_including_census=dict(minimum=prepaid+num['minimum'],maximum=prepaid+num['maximum'],
                                              mean_fraction=str(avg),mean=round(float(avg), 8)),
                coverage=min_coverage(N, n, intervals, binom))
    return dict(census=prepaid, population=N, max_width=widths, targets=selected)


def design(bounds, den):
    if den <= 0:
        raise ValueError('No paired judgments')
    magnitude = {int(k):v for k,v in bounds['unknown_by_magnitude'].items()}
    if set(magnitude) - {1,2}:
        raise ValueError('Unexpected multiplicity')
    a, b = magnitude.get(1,0), magnitude.get(2,0)
    lo, hi = bounds['range_numerators']
    if a+2*b != hi-lo or a+b != bounds['unknown_nonzero']:
        raise ValueError('Inconsistent unidentified set')
    coefficient = pascal(a+2*b)
    return dict(offset=lo,denominator=den,tail='1/40',
                positions=plan(a,b,0,den,coefficient),
                census_first=plan(a,0,b,den,coefficient))
