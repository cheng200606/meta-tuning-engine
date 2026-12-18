"""Finite binary top-k contests. Candidate index breaks ties, smaller first."""
from fractions import Fraction
from math import comb


def separators(fixed, unknown, useful, target):
    """Yield separator score, pivot index and per-candidate useful-label quotas.

    unknown is the COUNT of uncertain cells per candidate. useful is the
    number of successes left in winning columns and failures in losing ones.
    The caller chooses whether to plan with forecasts or to cost known truth.
    """
    for pivot in target:
        for z in range(fixed[pivot], fixed[pivot] + useful[pivot] + 1):
            q = tuple(max(0, z + int(i > pivot) - x) if i in target else
                      max(0, x + unknown[i] - z + int(i < pivot)) for i, x in enumerate(fixed))
            if all(a <= b for a, b in zip(q, useful)):
                yield z, pivot, q


def _multiply(a, b):
    out = [0] * (len(a) + len(b) - 1)
    for i, x in enumerate(a):
        if x:
            for j, y in enumerate(b):
                out[i+j] += x*y
    return out


def _supporting_subsets(fixed, unknown, k):
    """Hindsight minimum and exact uniform-without-replacement stopping time.

    Each entry of unknown is a list of hidden outcomes for one candidate.
    This function is NOT an online rule. Counting by the unique weakest
    selected candidate avoids enumerating all tuples of revealed counts.
    """
    n = len(fixed)
    if not 0 < k < n or len(unknown) != n or any(y not in (0, 1) for g in unknown for y in g):
        raise ValueError('Invalid contest')
    if any(type(x) is not int or x < 0 for x in fixed):
        raise ValueError('Expected nonnegative integer counts')
    target = sorted(range(n), key=lambda i: (-fixed[i] - sum(unknown[i]), i))[:k]
    sizes = list(map(len, unknown))
    m = sum(sizes)
    useful = [sum(int(v == int(i in target)) for v in column) for i, column in enumerate(unknown)]
    total = sum(useful)
    minimum = m+1
    stable = [0] * (total+1)
    for _, pivot, q in separators(fixed, sizes, useful, target):
        minimum = min(minimum, sum(q))
        # The actual weakest lower bound is attained by the pivot exactly.
        # Other columns may provide more than their minimum. No double count.
        poly = [1]
        for i, b in enumerate(useful):
            upper = q[i] if i == pivot else b
            poly = _multiply(poly, [0]*q[i] + [comb(b, j) for j in range(q[i], upper+1)])
        for i, count in enumerate(poly):
            stable[i] += count
    if stable[-1] != 1 or minimum != next(i for i, mass in enumerate(stable) if mass):
        raise ValueError('Threshold and subset enumeration disagree')
    return m, total, minimum, stable


def uniform_stopping_cdf(fixed, unknown, k):
    """P(stable by j), for j=0..m in a uniform random order of all unknowns."""
    m, total, _, stable = _supporting_subsets(fixed, unknown, k)
    # A prefix is a uniform subset. Non-supporting labels never change certification.
    neutral = m-total
    favorable = _multiply(stable, [comb(neutral,r) for r in range(neutral+1)])
    return [Fraction(count,comb(m,j)) for j,count in enumerate(favorable)]


def exact_costs(fixed, unknown, k):
    """Retrospective minimum and mean cost under uniform sampling."""
    m, total, minimum, stable = _supporting_subsets(fixed, unknown, k)
    expectation = sum((1 - Fraction(stable[i], comb(total, i)) for i in range(total)), Fraction())
    expectation *= Fraction(m + 1, total + 1)
    return dict(minimum=minimum, uniform=float(expectation), uniform_fraction=str(expectation), available=m)


def risk_audit(counts, agreements, k, alpha=Fraction(1, 20)):
    """One-shot audit after all disputed labels are resolved. On any error escalate to full review."""
    n = len(counts)
    if not 0 < alpha < 1 or len(agreements) != n or not 0 < k < n:
        raise ValueError('Invalid audit')
    winners = sorted(range(n), key=lambda i: (-counts[i], i))[:k]
    size = sum(map(len, agreements))
    distances = []
    for w in winners:
        for j in range(n):
            if j in winners:
                continue
            d = counts[w] - counts[j] + int(w < j)
            if sum(agreements[w]) + agreements[j].count(0) >= d:
                distances.append(d)
    if not distances:
        return dict(pool=size, distance=None, sample=0, risk=0)
    d = min(distances)
    for m in range(size + 1):
        risk = Fraction(comb(size - d, m), comb(size, m))
        if risk <= alpha:
            return dict(pool=size, distance=d, sample=m, risk=float(risk))
    raise AssertionError('Census must suffice')
