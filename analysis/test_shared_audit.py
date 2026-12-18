import itertools
import math
import unittest
from fractions import Fraction

import numpy as np

from shared_audit import full_problem, shared_order, exact_distribution, stopping_times


class SharedAuditTests(unittest.TestCase):
    def test_pairwise_proof_on_every_two_by_three_matrix(self):
        for x in itertools.product((0,1), repeat=6):
            votes = [x[:3],x[3:]]
            for k in (1,2):
                def pick(truth):
                    score = [sum(row[i]==y for row,y in zip(votes,truth)) for i in range(3)]
                    return tuple(sorted(sorted(range(3), key=lambda i:(-score[i],i))[:k]))

                worlds = list(itertools.product((0,1),repeat=2))
                for truth in worlds:
                    target = pick(truth)
                    _, _, useful, a, q, marginal, ind = full_problem(votes,truth,k)
                    hist = [0]*(len(useful)+1)
                    for bits in itertools.product((0,1),repeat=len(useful)):
                        known = [j for j,b in zip(useful,bits) if b]
                        stable = all(pick(w)==target for w in worlds if all(w[j]==truth[j] for j in known))
                        enough = bool(np.all(a@np.asarray(bits)>=q))
                        self.assertEqual(stable,enough)
                        if np.all(marginal@np.asarray(bits)>=ind):
                            self.assertTrue(stable)
                        if stable:
                            hist[len(useful)-len(known)] += 1
                    while not hist[-1]:
                        hist.pop()
                    exact = exact_distribution(a,q)
                    self.assertEqual(tuple(hist),exact['certified_by_omitted_size'])
                    orders = np.asarray(list(itertools.permutations(range(len(useful)))),dtype=int)
                    lengths = stopping_times(a,q,orders)
                    self.assertEqual(min(lengths),exact['minimum'])
                    self.assertEqual(Fraction(int(sum(lengths)),math.factorial(len(useful))),
                                     Fraction(exact['fraction']))
                    for method in ('id','split','boundary'):
                        result,records = shared_order(votes,k,method,truth.__getitem__)
                        self.assertEqual(result, target)
                        self.assertEqual(len(records),len(set(records)))
                        self.assertTrue(set(records).issubset(useful))
                        self.assertGreaterEqual(len(records),exact['minimum'])

    def test_no_shared_evidence_or_unreadable_vote(self):
        def fail(_):
            raise AssertionError('Consensus cannot change the ranking')
        self.assertEqual(shared_order([[0,0,0],[1,1,1]],2,'boundary',fail), ((0,1),[]))
        with self.assertRaises(ValueError):
            shared_order([[0,1]],1,'id',lambda _:None)
        with self.assertRaises(ValueError):
            shared_order([[0,1,None]],1,'id',fail)
