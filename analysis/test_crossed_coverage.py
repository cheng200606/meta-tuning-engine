"""Independent enumeration checks for the hypothetical crossed designs."""
from fractions import Fraction as F
from itertools import product
import math
import unittest

import numpy as np

import crossed_coverage as cc


def enumerated(n, m, x, y):
    """Brute-force both the original outcomes and every resampling index sequence."""
    target = cc.mean(x)*cc.mean(y)
    result = dict.fromkeys(('coverage_pct', 'positive_pct', 'negative_pct', 'zero_interval_pct'), F(0))
    for s in product((x[0], 1), repeat=n):
        ws = math.prod(x[1] if v == 1 else 1-x[1] for v in s)
        for t in product((y[0], 1), repeat=m):
            wt = math.prod(y[1] if v == 1 else 1-y[1] for v in t)
            samples = sorted(F(sum(a)*sum(b), n*m)
                             for a in product(s, repeat=n) for b in product(t, repeat=m))
            lower, upper = (samples[math.ceil(q*len(samples))-1] for q in (F(1, 80), F(79, 80)))
            for key, event in zip(result, (lower <= target <= upper, lower > 0, upper < 0, lower == upper == 0),
                                  strict=True):
                result[key] += 100*event*ws*wt
    return result


class TestCrossedCoverage(unittest.TestCase):
    def test_enumerate_observations_and_index_sequences(self):
        for n, m in [(2, 3), (3, 3)]:
            for x, y in cc.LAWS.values():
                truth = enumerated(n, m, x, y)
                model = cc.design(n, m, x, y)['percentile']
                for k in truth:
                    self.assertAlmostEqual(model[k], float(truth[k]), places=8)

    def test_exact_cdf_ties_use_closed_endpoint(self):
        event = np.zeros((3, 3), dtype=bool)
        event[:2, :] = True
        # With a single success on axis 1, P(replicate successes <= 1) = 3/4.
        self.assertTrue(cc.cdf_at_least(event, F(3, 4))[1, 1])
        self.assertFalse(cc.cdf_at_least(event, F(3, 4)+F(1, 10**13))[1, 1])

    def test_swap(self):
        for x, y in cc.LAWS.values():
            a = cc.design(12, 24, x, y)
            b = cc.design(24, 12, y, x)
            for k in ('percentile', 'known_support', 'ternary'):
                self.assertEqual(a[k], b[k])

    def test_inversion_against_direct_binomial_polynomial(self):
        for n in [1, 5, 24, 192]:
            for k in sorted(set((0, 1, n//2, n-1, n))):
                for level in [cc.ALPHA/2, cc.ALPHA/4]:
                    a, b = cc.cp(k, n, level)
                    if k:
                        left = math.fsum(math.comb(n, i)*a**i*(1-a)**(n-i) for i in range(k, n+1))
                        self.assertAlmostEqual(left, float(level/2), places=11)
                    if k < n:
                        right = math.fsum(math.comb(n, i)*b**i*(1-b)**(n-i) for i in range(k+1))
                        self.assertAlmostEqual(right, float(level/2), places=11)

    def test_zero_axis_and_negative_contrasts(self):
        for k in ('sparse', 'rare-both'):
            v = cc.design(24, 24, *cc.LAWS[k])
            bound = (1-.95**24)**(1 if k == 'sparse' else 2)
            self.assertAlmostEqual(v['coverage_ceiling_pct'], 100*bound, places=8)
            self.assertLessEqual(v['percentile']['coverage_pct'], v['coverage_ceiling_pct'])
        none = cc.ternary(0, 0, 24)
        self.assertEqual(none[0], -none[1])
        self.assertGreater(none[1], .1)
        self.assertLess(cc.ternary(0, 24, 24)[1], 0.)
        # Every zero count is a known observation, not an unrecorded outcome.
        with self.assertRaises(ValueError):
            cc.ternary(3, 4, 6)
        with self.assertRaises(ValueError):
            cc.ternary(2, -1, 6)

    def test_both_null_and_deterministic_laws(self):
        for case in ['neutral', 'double-null']:
            for key in ('percentile', 'known_support', 'ternary'):
                r = cc.design(24, 12, *cc.LAWS[case])[key]
                self.assertAlmostEqual(r['coverage_pct']+r['positive_pct']+r['negative_pct'], 100., places=8)
        for p in [F(0), F(1)]:
            for q in [F(0), F(1)]:
                r = cc.design(24, 24, (0, p), (-1, q))
                self.assertEqual(r['percentile']['coverage_pct'], 100.)
                self.assertEqual(r['percentile']['zero_interval_pct'], 100*int(p == 0))
                self.assertEqual(r['ternary']['coverage_pct'], 100.)


if __name__ == '__main__':
    unittest.main()
