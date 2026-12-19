"""Independent small-instance checks. Requires the paper environment with SciPy."""
from itertools import product
import math
import unittest

import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.stats import beta

from active_order import METHODS, compare, engine
from active_selection import (acquisition, best_probability, binary_table,
                              class_weights, consensus_prior, selector_cost)

VOTES = [[0, 0, 0], [1, 0, 1], [0, 1, 0], [1, 1, 0], [1, 1, 1]]


def independent_coda(votes, observed, code):
    """Explicit, intentionally slow scalar implementation of the conditional probabilities."""
    h = len(votes[0])
    counts = np.zeros((h, 2, 2))
    for r in votes:
        y = int(sum(r) > h/2)
        for j, pred in enumerate(r):
            counts[j, y, pred] += 1
    if code:
        for row in counts:
            for predicted in row:
                predicted /= max(1., sum(predicted))
    theta = 2. + .2 * counts
    for t, y in observed:
        for j, pred in enumerate(votes[t]):
            theta[j, y, pred] += .01
    weights = []
    for r in votes:
        q = [sum(theta[j, y, p] if code else theta[j, p, y]/sum(theta[j, p])
                 for j, p in enumerate(r)) for y in [0, 1]]
        weights.append([v/sum(q) for v in q])
    marginal = np.mean(weights, axis=0)
    x = np.linspace(1e-6, 1-1e-6, 256 if code else 512)

    def integrate(pairs):
        prob = []
        for k, (pdf, _) in enumerate(pairs):
            competitors = math.prod(f for j, (_, f) in enumerate(pairs) if j != k)
            prob.append(np.trapezoid(pdf*competitors, x))
        return np.array(prob)/sum(prob)

    result = []
    for t, r in enumerate(votes):
        exp_entropy = 0.
        for y in [0, 1]:
            after = theta.copy()
            for j, pred in enumerate(r):
                after[j, y, pred] += 1. if code else .01
            dist = []
            for c in [0, 1]:
                sub = []
                for j in range(h):
                    law = beta(after[j, c, c], after[j, c, 1-c])
                    pdf = law.pdf(x)
                    cdf = cumulative_trapezoid(pdf, x, initial=0) if code else law.cdf(x)
                    sub.append((pdf, cdf))
                dist.append(sub)
            if code:
                p = sum(marginal[c]*integrate(dist[c]) for c in [0, 1])
            else:
                p = integrate(sum(marginal[c]*np.array(dist[c]) for c in [0, 1]))
            exp_entropy -= weights[t][y] * sum(v * math.log2(v) for v in p)
        result.append(exp_entropy)
    return result


class ActiveOrderTests(unittest.TestCase):
    def test_selector_full_bayes_update(self):
        table = np.array(VOTES)
        hits = np.array([1, 3, 2])
        for e in (.35, .46, .49):
            reference = []
            for r in VOTES:
                value = 0.
                for y in (0, 1):
                    posterior = [(1-e)**(s+(pred == y)) * e**(4-s-(pred == y)) for s, pred in zip(hits, r)]
                    for w in posterior:
                        p = w/sum(posterior)
                        value -= .5*p*math.log2(p)
                reference.append(value)
            np.testing.assert_allclose(selector_cost(table, hits, e), reference, rtol=0, atol=1e-13)

    def test_coda_against_independent_scalar_implementation(self):
        seen = [(1, 0), (3, 1)]
        counts = np.zeros((3, 2, 2), int)
        for t, y in seen:
            for j, v in enumerate(VOTES[t]):
                counts[j, y, v] += 1
        for method in ('coda_code', 'coda_eq'):
            expected = independent_coda(VOTES, seen, method == 'coda_code')
            actual = acquisition(VOTES, method)(tuple(counts.flatten()))
            np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-13)

    def test_no_positive_consensus_and_vote_ties(self):
        votes = np.array([[0, 1], [1, 0], [0, 0]])
        for code in (True, False):
            prior = consensus_prior(votes, code)
            np.testing.assert_array_equal(prior[:, 1, :], 2.)
            np.testing.assert_allclose(class_weights(prior, votes, code).sum(axis=-1), 1.)
            np.testing.assert_allclose(prior[:, 0, :].sum(axis=-1), 4.2 if code else 4.6)

    def test_beta_probability_matches_closed_form(self):
        # X_i ~ Beta(a_i, 1) => P(i largest) = a_i/sum_j a_j.
        x = np.linspace(0., 1., 4097)
        a = np.arange(1, 5)[:, None]
        p = best_probability(a*x**(a-1), x**a, x, False)
        np.testing.assert_allclose(p, [.1, .2, .3, .4], rtol=0, atol=1e-12)

    def test_exhaustive_first_certifying_prefix(self):
        # Every binary 3 x 3 panel and all eight reference vectors.
        truths = list(product([0, 1], repeat=3))
        for rows in product(truths, repeat=3):
            winner = {ys: max(range(3), key=lambda j: sum(r[j] == y for r, y in zip(rows, ys)))
                      for ys in truths}
            useful = [i for i, r in enumerate(rows) if len(set(r)) > 1][::-1]
            for method in ('boundary', 'ms_46'):
                ask = engine(rows, method)
                for ys in truths:
                    w, prefix = ask(useful, ys.__getitem__)
                    self.assertEqual(w, winner[ys])
                    for m in {max(0, len(prefix)-1), len(prefix)}:
                        possible = {w_ for ref, w_ in winner.items()
                                    if all(ys[t] == ref[t] for t in prefix[:m])}
                        self.assertEqual(len(possible) == 1, m == len(prefix))

    def test_query_callbacks_and_unanimity(self):
        for method in METHODS:
            firsts = set()
            replay = engine(VOTES, method)
            for y in (0, 1):
                seen = []

                def read(t):
                    self.assertIn(t, (1, 2, 3))
                    self.assertNotIn(t, seen)
                    seen.append(t)
                    return y
                _, prefix = replay([3, 2, 1], read)
                self.assertEqual(seen, prefix)
                firsts.add(prefix[0])
            self.assertEqual(len(firsts), 1)
            self.assertEqual(engine([[1, 1]], method)([], self.fail), (0, []))

    def test_bad_inputs(self):
        for votes in ([], [[0]], [[0, 1], [1]], [[1, 2]], [[0, None]]):
            with self.assertRaises(ValueError):
                binary_table(votes)
        with self.assertRaises(ValueError):
            engine(VOTES, 'oracle')
        with self.assertRaises(ValueError):
            engine(VOTES, 'ms_46')([1, 1, 1], lambda t: 1)
        with self.assertRaises(ValueError):
            engine(VOTES, 'boundary')([1, 2, 3], lambda t: None)

    def test_matched_priorities(self):
        rows = list(zip(VOTES, [1, 0, 0, 1, 1]))
        a, b = [compare(rows, np.random.default_rng(2), 8) for _ in range(2)]
        self.assertEqual(a, b)
        for m, d in a['boundary_minus'].items():
            self.assertEqual(d['fewer']+d['equal']+d['more'], 8)
            self.assertEqual(a['methods'][m]['randomized']['mean'] + d['mean'],
                             a['methods']['boundary']['randomized']['mean'])


if __name__ == '__main__':
    unittest.main()
