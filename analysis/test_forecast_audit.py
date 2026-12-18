import math
from fractions import Fraction
from functools import lru_cache
from itertools import combinations, product
import random
import unittest

from certificate_cost import exact_costs
from forecast_audit import audit, ORDERS, rank
from mobile_audit import calibrate


def decision(bits, c, k):
    # Independent of the ranking implementation and quota formula.
    return frozenset(sorted(range(c), key=lambda i: (-sum(bits[i::c]), i))[:k])


def possible(bits, c, k):
    return {decision(b, c, k) for b in product(*[(0, 1) if x == -1 else (x,) for x in bits])}


def direct_minimax(c, n, k):
    """Exhaustively optimize a deterministic policy over ternary partial observations."""
    length = n*c
    instances = list(product((0, 1), repeat=length))
    references = {b:decision(b,c,k) for b in instances}
    best = {b:length for b in instances}

    @lru_cache(None)
    def outcomes(pattern):
        if -1 not in pattern:
            return (pattern,)
        i = pattern.index(-1)
        a = pattern[:i]
        b = pattern[i+1:]
        return outcomes(a+(0,)+b) + outcomes(a+(1,)+b)

    for mask in product((-1,0,1),repeat=length):
        worlds = outcomes(mask)
        if len({references[w] for w in worlds}) == 1:
            for w in worlds:
                best[w] = min(best[w], length - mask.count(-1))

    @lru_cache(None)
    def game(mask):
        worlds = outcomes(mask)
        if len({references[w] for w in worlds}) == 1:
            return Fraction(length-mask.count(-1),min(best[w] for w in worlds))
        return min(max(game(mask[:j]+(x,)+mask[j+1:]) for x in (0,1))
                   for j, y in enumerate(mask) if y == -1)
    return game((-1,)*length)


class ForecastTests(unittest.TestCase):
    def test_policy_independence_and_consistency(self):
        # All predicted and true 2 x 3 matrices. Every incomplete decision
        # is verified against all assignments of the unread coordinates.
        worlds = list(product((0,1), repeat=6))
        for k in (1,2):
            cert = {y:exact_costs([0]*3,[y[j::3] for j in range(3)],k)['minimum'] for y in worlds}
            for p,y in product(worlds,repeat=2):
                for method in ('plan','plan_no_confidence'):
                    observed = [-1]*6

                    def read(t,i):
                        pos = 3*t+i
                        self.assertEqual(observed[pos], -1)
                        observed[pos] = y[pos]
                        return y[pos]
                    result = audit([p[:3],p[3:]],k,method,read)
                    self.assertEqual(possible(observed,3,k),{frozenset(result.retained)})
                    self.assertLessEqual(result.calls,3*cert[y])
                    self.assertGreaterEqual(result.calls,cert[y])
                    if p == y:
                        self.assertEqual(result.calls,cert[y])

    def test_random_cost_polynomial_against_all_subsets(self):
        rng = random.Random(18804)
        for _ in range(90):
            c = rng.randint(2,6)
            k = rng.randrange(1,c)
            known = [rng.randrange(5) for _ in range(c)]
            pending = [(rng.randrange(c),rng.randrange(2)) for _ in range(rng.randrange(9))]
            q = exact_costs(known, [[y for i,y in pending if i == j] for j in range(c)], k)
            expectation = Fraction(0)
            minimum = len(pending)
            for size in range(len(pending)+1):
                fails = 0
                for idx in combinations(range(len(pending)),size):
                    low, high = known.copy(), known.copy()
                    for j,(i,y) in enumerate(pending):
                        low[i] += y if j in idx else 0
                        high[i] += y if j in idx else 1
                    winners = rank(low,k)
                    if any((low[i],-i) < (high[j],-j) for i in winners for j in range(c) if j not in winners):
                        fails += 1
                    else:
                        minimum = min(minimum,size)
                expectation += Fraction(fails,math.comb(len(pending), size))
            self.assertEqual(Fraction(q['uniform_fraction']), expectation)
            self.assertEqual(q['minimum'], minimum)

    def test_minimax_bounds_without_score_formula(self):
        for n,c in [(1,3),(2,2),(2,3),(2,4),(3,3)]:
            for k in range(1,c):
                m = min(k,c-k)
                value = direct_minimax(c,n,k)
                self.assertLessEqual(value,Fraction(c,m))
                self.assertGreaterEqual(value,Fraction(c*n-m,m*n+c-m))

    def test_one_bad_forecast(self):
        for n in (2,5,20):
            probs = [[1,1]] * n
            for method in ORDERS:
                easy = audit(probs,1,method,lambda t,i: 1)
                last = [t for t,i,y in easy.trace if i == 0][-1]
                hard = audit(probs,1,method,lambda t,i: int((t,i)!=(last,0)))
                self.assertEqual(hard.calls,2*n)
                self.assertEqual(exact_costs([0,0],[[1]*(n-1)+[0],[1]*n],1)['minimum'], n+1)

    def test_calibration_has_no_target_labels_or_matching_goals(self):
        items = [dict(benchmark='a',agent='agent',n_steps='4',goal='m y target'),
                 dict(benchmark='b',agent='agent',n_steps='4',goal='MY TARGET'),
                 dict(benchmark='b',agent='agent',n_steps='4',goal='another',success='1')]
        rates, meta = calibrate(items,'a')
        self.assertEqual(rates,{('agent',0):Fraction(2,3)})
        self.assertEqual(meta['source_labels'],1)
        self.assertEqual(meta['excluded_goal_matches'],1)

    def test_invalid_arguments(self):
        for p,k,method in [([],1,'plan'), ([[1,0],[1]],1,'plan'), ([[1,0]],2,'plan'),
                           ([[1,0]],1,'unknown'), ([[1,float('nan')]],1,'plan')]:
            with self.assertRaises(ValueError):
                audit(p,k,method,lambda *_:1)
        with self.assertRaises(ValueError):
            audit([[1,0]],1,'plan',lambda *_:None)
