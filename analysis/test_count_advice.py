from fractions import Fraction
from itertools import permutations, product
from math import comb
import unittest

from count_advice import (case, count_audit, count_plan, independent_minimum,
                          worst_accurate_totals)


def winner(bits, c, n, k):
    return tuple(sorted(sorted(range(c), key=lambda i: (-sum(bits[i*n:(i+1)*n]), i))[:k]))


class CountAdviceTests(unittest.TestCase):
    def test_all_inputs_hints_orders_and_completions(self):
        for c, n, k in [(2, 2, 1), (3, 2, 1), (3, 2, 2), (2, 3, 1)]:
            outcomes = {ys: winner(ys, c, n, k) for ys in product([0, 1], repeat=c*n)}
            optimal = {ys: tuple(sum(ys[i*n:(i+1)*n]) for i in range(c)) for ys in outcomes}
            orders = list(product(permutations(range(n)), repeat=c))
            for ys, goal in outcomes.items():
                for hints in product(range(n+1), repeat=c):
                    queries = 0
                    for order in orders:
                        read = {}

                        def oracle(t, i):
                            j = i*n+t
                            self.assertNotIn(j, read)
                            read[j] = ys[j]
                            return ys[j]
                        result = count_audit(hints, k, n, order, oracle)
                        self.assertEqual(result.retained, goal)
                        self.assertEqual(result.calls, len(read))
                        self.assertEqual(tuple(read), tuple(i*n+t for t, i, _ in result.trace))
                        queries += result.calls
                        for end in (result.calls-1, result.calls):
                            mask = list(read)[:end]
                            possible = {w for ref, w in outcomes.items()
                                        if all(ref[j] == ys[j] for j in mask)}
                            self.assertEqual(len(possible) == 1, end == result.calls)
                    if hints == optimal[ys]:
                        self.assertEqual(Fraction(queries, len(orders)),
                                         count_plan(hints, k, n).expected_if_correct(n))

    def test_analytic_ties_and_strict_boundary(self):
        for c in range(2, 7):
            for k in range(1, c):
                for n in range(1, 9):
                    sup, args = worst_accurate_totals(c, k, n)
                    self.assertEqual(sup, worst_accurate_totals(c, c-k, n)[0])
                    for t in args:
                        p = count_plan([t]*c, k, n)
                        self.assertEqual(p.quota, (t,)*k + (n-t,)*(c-k))
                        self.assertEqual(p.expected_if_correct(n)/sum(p.quota), sup)
                    m = min(k, c-k)
                    row = case(c, k, n)
                    d = row['d']
                    scores = [n-d]*(c-m)+[n-d+1]*m
                    p = count_plan(scores, m, n)
                    self.assertEqual(p.quota, (d,)*(c-m)+(n-d+1,)*m)
                    self.assertEqual(p.expected_if_correct(n)/sum(p.quota), Fraction(row['strict']))

    def test_no_hint_two_columns_threshold(self):
        # Random cell order is optimal against a uniform subset of exactly n successes
        # of the 2n transformed bits (winner successes and rival failures).
        for n in range(1, 8):
            worst = Fraction(0)
            for s in range(2*n+1):
                q = n if s >= n else n+1
                b = s if s >= n else 2*n-s
                stop = sum(Fraction(t*comb(t-1, q-1)*comb(2*n-t, b-q), comb(2*n, b))
                           for t in range(q, 2*n+1))
                worst = max(worst, stop/q)
            self.assertEqual(worst, Fraction(case(2, 1, n)['no_hint_two_columns']))

    def test_wrong_advice_never_authorizes_release(self):
        wrong = count_audit([4, 0], 1, 4, [list(range(4))]*2, lambda t, i: i)
        self.assertEqual(wrong.retained, (1,))
        self.assertEqual(len(wrong.trace), 5)
        self.assertEqual(independent_minimum([0, 4], 1, 4), 5)

    def test_refuse_invalid_inputs(self):
        for hints in ([None, 1], [True, 0], [0, 4], [-1, 1]):
            with self.assertRaises(ValueError):
                count_plan(hints, 1, 3)
        with self.assertRaises(ValueError):
            count_audit([1, 2], 1, 2, [[0, 1], [1, 1]], self.fail)
        with self.assertRaises(ValueError):
            count_audit([1, 2], 1, 2, [[0, 1], [1, 0]], lambda *args: None)


if __name__ == '__main__':
    unittest.main()
