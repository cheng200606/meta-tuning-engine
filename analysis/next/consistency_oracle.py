"""Count-state check independent of consistency_check.py. No experiment inputs.

Before a prediction error, column i with predicted total p has p-a available
predicted ones and n-p-b available predicted zeros if (a,b) replies agreed.
Within each type the positions are exchangeable for the deterministic game.
After the first error, neither prediction nor its accurate-path constraint
affects correctness or the worst branch. Feasible totals completely specify
the remaining terminal possibilities. The indexed audit does not use this
reduction. This script checks all feasible optimal separator choices.
"""
from fractions import Fraction as F
from functools import cache
from itertools import product


def verify(c, n, k):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled for this independent check")
    I = range(c)
    m, q = min(k, c-k), max(k, c-k)
    states = list(product([(a, b) for a in range(n+1) for b in range(n+1-a)], repeat=c))
    totals = list(product(range(n+1), repeat=c))
    empty = ((0, 0),) * c
    cost = {r: sum(a+b for a, b in r) for r in states}

    def top(x, cutoff):
        return frozenset(sorted(I, key=lambda i: (-x[i], i))[:cutoff])

    def completions(r):
        return product(*(range(a, n-b+1) for a, b in r))

    def step(r, i, answer):
        a, b = r[i]
        return r[:i] + ((a+answer, b+1-answer),) + r[i+1:]

    # Direct enumeration uses the original k for both halves.
    winners = {x: top(x, k) for x in totals}
    opt = {x: n*c for x in totals}
    safe = {}
    for r in states:
        if len({winners[x] for x in completions(r)}) == 1:
            safe[r] = None
            for x in completions(r):
                opt[x] = min(opt[x], cost[r])
    for r in safe:
        safe[r] = F(cost[r], min(opt[x] for x in completions(r)))

    @cache
    def after(r):
        if r in safe:
            return safe[r]
        return min(max(after(step(r, i, y)) for y in (0, 1))
                   for i in I if sum(r[i]) < n)

    ordinary = F(c*n, m*n+c-2*m)
    assert after(empty) == ordinary
    trials = 0
    curves = []
    levels = [m*t+q*(n-t) for t in range(n)]
    jumps = {F(1)} | {F(a+1, a) for a in levels}
    inf = F(c*n+1)
    # Only the proposed strategy uses complementation.
    ends = safe if k == m else {tuple((b, a) for a, b in r[::-1]): v for r, v in safe.items()}

    @cache
    def scan(r):
        if r in ends:
            return ends[r]
        i = next((i for i, (a, b) in enumerate(r) if not b and a < n), None)
        if i is None:
            i = next(i for i in I if sum(r[i]) < n)
        return max(scan(step(r, i, y)) for y in (0, 1))

    for forecast in totals:
        @cache
        def before(r):
            # Entry t allows t more probes when every answer agrees.
            size = n*c-cost[r]
            if r in safe:
                return (safe[r],) * (size+1)
            options = [(before(step(r, i, y)), after(step(r, i, 1-y)))
                       for i in I for y in (0, 1)
                       if r[i][1-y] < (forecast[i] if y else n-forecast[i])]
            return (inf,) + tuple(min(max(a[t], b) for a, b in options) for t in range(size))

        curve = before(empty)
        trials += before.cache_info().currsize
        budget = opt[forecast]
        assert curve[budget-1] == inf and curve[budget] < inf
        jumps.update(F(b, budget) for b in range(budget+1, n*c+1) if curve[b] < curve[b-1])
        x = forecast if k == m else tuple(n-a for a in forecast[::-1])
        W = top(x, m)

        @cache
        def rescue(r, limit):
            if r in ends:
                return ends[r]
            i = next((i for i in I if i in W and sum(r[i]) < limit), None)
            if i is None:
                return scan(r)
            return max(scan(step(r, i, 0)), rescue(step(r, i, 1), limit))

        policies = [F(0), F(0)]
        for z in range(n+1):
            for w in W:
                quota = [z+(i>w) if i in W else n-z+(i<w) for i in I]
                if sum(quota) != budget:
                    continue
                if any(quota[i] > (x[i] if i in W else n-x[i]) for i in I):
                    continue
                guard = next((i for i in I if i in W and x[i] < n), None)
                for extra in (0, 1):
                    probe = guard if extra and z < n else None
                    seq = [(i, 0, s) for s in range(n) for i in I
                           if (i not in W and s < quota[i]) or (i == probe and s == 0)]
                    seq += [(i, 1, s) for i in I if i in W for s in range(quota[i])]
                    r, worst = empty, F(0)
                    for i, y, s in seq:
                        assert r not in ends
                        wrong = step(r, i, 1-y)
                        value = scan(wrong) if y or not s else rescue(wrong, n-s+(i < max(W)))
                        worst = max(worst, value)
                        r = step(r, i, y)
                    assert r in ends and cost[r] == budget+int(probe is not None)
                    worst = max(worst, ends[r])
                    bound = ordinary if extra or z == n else max(ordinary, F(levels[z]+m, m*n))
                    assert curve[min(budget+extra, c*n)] <= worst <= bound, (c,n,k,forecast,z,w)
                    policies[extra] = max(policies[extra], worst)
        assert min(policies) > 0
        curves.append((budget, curve, policies))

    for alpha in sorted(jumps):
        optimum = max(y[min(c*n, int(alpha*b))] for b, y, _ in curves)
        constructed = max(p[int(alpha*b >= b+1)] for b, _, p in curves)
        target = max([ordinary]+[F(a+m, m*n) for a in levels if (alpha-1)*a < 1])
        assert optimum == target == constructed, (c,n,k,alpha,optimum,target,constructed)
    print(c,n,k,len(jumps),flush=True)
    return 1, len(states), len(totals), trials, len(jumps)


def report():
    counts = [0]*5
    for c, last in [(2, 8), (3, 5), (4, 3), (5, 2), (6, 2), (7, 1), (8, 1)]:
        for n in range(1, last+1):
            for k in range(1, c):
                counts = [u+v for u, v in zip(counts, verify(c, n, k), strict=True)]
    return dict(zip(("dimensions","states","forecast_totals","matched_states","alpha_levels"),
                    counts,strict=True))


if __name__=="__main__":
    result = report()
    if tuple(result.values()) != (58,394855,9848,6971838,166):
        raise AssertionError("Count-state audit totals changed")
    print(result)
