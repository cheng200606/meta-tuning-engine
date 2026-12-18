"""Cross-check the sign-only planning calculations against separate enumeration."""
from fractions import Fraction as F
from itertools import product
from math import comb
import unittest

import crossed_direction as cd


def enumerate_axis(n, axis):
    low, p = axis
    result = {i: F(0) for i in (-1, 0, 1)}
    for i in range(n+1):
        neg = n-i if low == -1 else 0
        pv, sign = cd.sign_test(i, neg)
        result[sign if pv <= cd.ALPHA else 0] += comb(n, i)*p**i*(1-p)**(n-i)
    return result


class TestCrossedDirection(unittest.TestCase):
    def test_cutoffs(self):
        self.assertEqual(cd.direction((6, 0), (30, 0))['direction'], 0)
        self.assertEqual(cd.direction((7, 0), (30, 0))['direction'], 1)
        self.assertEqual(cd.direction((0, 7), (30, 0))['direction'], -1)
        self.assertEqual(cd.direction((0, 0), (30, 0))['p'], 1.)
        self.assertEqual(cd.sign_test(0, 0), (1, 0))
        with self.assertRaises(ValueError):
            cd.direction((3, -1), (2, 2))
        for n in [1, 5, 7, 11, 18, 24, 48, 128, 216, 512, 1024]:
            self.assertEqual(cd.boundaries()[n-1], cd.tail_limit(n))

    def test_exact_rejection_masses(self):
        for x, y in cd.LAWS.values():
            for n, m in [(8, 12), (21, 24), (24, 32)]:
                a, b = enumerate_axis(n, x), enumerate_axis(m, y)
                x1, y1 = cd.probabilities(x)[n-1], cd.probabilities(y)[m-1]
                self.assertEqual((a[1], a[-1]), x1)
                self.assertEqual((b[1], b[-1]), y1)
                self.assertEqual(cd.joint(x1, y1), cd.joint(y1, x1))
                self.assertEqual(cd.joint(x1, y1), cd.joint(x1[::-1], y1)[::-1])
                for h, expected in zip((1, -1), cd.joint(x1, y1), strict=True):
                    self.assertEqual(expected, sum(a[i]*b[j] for i, j in product(a, b) if i*j == h))

    def test_null_and_opposite_sign(self):
        for x, y in [(cd.LAWS['neutral']), cd.LAWS['double-null'], ((0, F(1, 5)), (-1, F(1, 4)))]:
            for n in [12, 24, 96, 192]:
                pct = cd.powers(x, y, n, n)
                error = pct['positive_pct']
                if not cd.mean(x)*cd.mean(y):
                    error += pct['negative_pct']
                self.assertLessEqual(error, 2.5+1e-9)

    def test_unpruned_design_search_and_tie_break(self):
        for x, y in [cd.LAWS['regular'], cd.LAWS['sparse'], ((0, F(1, 5)), (-1, F(1, 4)))]:
            sign = 0 if cd.mean(x)*cd.mean(y) > 0 else 1
            grid = [(n+m, n, m) for n, m in product(range(1, 61), repeat=2)
                    if cd.joint(cd.probabilities(x)[n-1], cd.probabilities(y)[m-1])[sign] >= cd.TARGET]
            plan = cd.plan(x, y, limit=60)
            best = plan['minimum_count_sum']
            if grid:
                self.assertEqual((best['searches'], best['families']), min(grid)[1:])
                self.assertEqual(plan['first_equal']['searches'], min(n for _, n, m in grid if n == m))
            else:
                self.assertIsNone(best)
                self.assertIsNone(plan['first_equal'])


if __name__ == '__main__':
    unittest.main()
