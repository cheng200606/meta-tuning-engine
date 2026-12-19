import unittest
from fractions import Fraction
from itertools import product

import numpy as np

from certificate_cost import separators
from forecast_audit import rank
from placement_replay import (REGIMES, metrics, one_case, permutation_panels,
                              quotas, replay, validate_scalar)


class PlacementTests(unittest.TestCase):
    def test_all_small_separators_with_fixed_outcomes(self):
        # Supply up to two cells per column (known positives, unknown, forecast positives).
        for n in [1, 2]:
            possibilities = [(a, u, p) for u in range(n+1) for a in range(n-u+1) for p in range(u+1)]
            for c in range(2, 5):
                states = np.asarray(list(product(possibilities, repeat=c)))
                lo, u, p = [states[:, :, i] for i in range(3)]
                pred = lo+p
                for k in range(1, c):
                    top = np.argsort(-pred, kind='stable')[:, :k]
                    inside = np.zeros_like(lo, dtype=bool)
                    inside[np.arange(len(top))[:, None], top] = True
                    q = quotas(lo, lo+u, pred, inside, top)
                    for a, b, s, row in zip(lo.tolist(), u.tolist(), pred.tolist(), q.tolist()):
                        current = rank(s, k)
                        useful = [v-x if i in current else x+y-v
                                  for i, (v, x, y) in enumerate(zip(s, a, b))]
                        expected = min(separators(a, b, useful, current),
                                       key=lambda x: (sum(x[2]), x[0], x[1]))
                        self.assertEqual(tuple(row), expected[2])

    def test_complete_traces_match_scalar(self):
        rng = np.random.default_rng(32)
        for n, c in [(1, 3), (2, 2), (5, 4), (7, 5), (4, 6)]:
            truth = rng.integers(0, 2, size=(n, c))
            probs = [[Fraction(x, 6) for x in r] for r in rng.integers(0, 7, size=(n, c)).tolist()]
            f, priority, levels = permutation_panels(probs, rng, 9)
            for k in range(1, c):
                winners, history = replay(f, priority, k, lambda t, i: truth[t, i])
                validate_scalar(f, priority, levels, truth, k, history, range(len(history)))
                goal = sorted(rank(truth.sum(axis=0).tolist(), k))
                self.assertTrue((winners == goal).all())

    def test_every_binary_two_by_two_table(self):
        rng = np.random.default_rng(42)
        for p, y in product(product([0, 1], repeat=4), repeat=2):
            prob = [p[:2], p[2:]]
            truth = [y[:2], y[2:]]
            panels = permutation_panels(prob, rng, 2)
            out, draws = one_case(truth, panels, 1, draws=2)
            self.assertEqual(set(draws), set(REGIMES))
            self.assertEqual(out['permutations'], metrics(draws, out['original']))

    def test_shuffle_preserves_rows_and_reuses_tie_order(self):
        n, draws = 7, 18
        probs = [[Fraction(i, n), Fraction(i+1, n)] for i in range(n)]
        f, prio, _ = permutation_panels(probs, np.random.default_rng(6), draws)
        for r in range(draws):
            self.assertEqual(sorted(f[1+r].T.tolist()), sorted(f[0].T.tolist()))
            np.testing.assert_array_equal(f[1+draws*2+r], f[0])
            for j in [0, 1]:
                slot = 1+(j+3)*draws+r
                np.testing.assert_array_equal(f[1+j*draws+r], f[slot])
                np.testing.assert_array_equal(prio[1+2*draws+r], prio[slot])

    def test_no_location_effect_for_constant_predictions(self):
        rng = np.random.default_rng(4)
        truth = rng.integers(0, 2, (10, 4)).tolist()
        out, _ = one_case(truth, permutation_panels([[1, 0, 1, 0]]*10, rng, 16), 1, 16)
        for key in ('rows_paired', 'columns_paired'):
            self.assertEqual(out['permutations'][key]['same'], 16)

    def test_reject_invalid_or_unreadable(self):
        rng = np.random.default_rng(2)
        for rows in ([], [[1]], [[0, 1], [0, 1.1]]):
            with self.assertRaises(ValueError):
                permutation_panels(rows, rng, 2)
        f, priority, _ = permutation_panels([[0, 1], [0, 0]], rng, 2)
        with self.assertRaises(ValueError):
            replay(f, priority, 1, lambda t, i: np.full_like(t, -1))
        with self.assertRaises(ValueError):
            replay(f, priority*0, 1, self.fail)


if __name__ == '__main__':
    unittest.main()
