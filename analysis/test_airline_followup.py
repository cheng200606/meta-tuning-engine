"""Reconstruct tail probabilities by direct counting, independently of the scan."""
from fractions import Fraction as F
from itertools import combinations
from math import comb
from pathlib import Path
import json
import unittest
import airline_followup as af


class TestFollowup(unittest.TestCase):
    def test_enumerate_all_subsets(self):
        for N in range(11):
            C = af.pascal(N)
            for n in range(N+1):
                odds = [set() for _ in range(n+1)]
                mass = []
                for K in range(N+1):
                    vals = [sum(i < K for i in subset) for subset in combinations(range(N), n)]
                    for x in set(vals):
                        left = sum(v <= x for v in vals)
                        right = sum(v >= x for v in vals)
                        if 40*min(left,right) > len(vals):
                            odds[x].add(K)
                    mass.append(F(sum(K in odds[v] for v in vals),len(vals)))
                actual = af.limits(N,n,C)
                self.assertEqual(odds,[set(range(a,b+1)) for a,b in actual])
                self.assertEqual(F(af.min_coverage(N,n,actual,C)['minimum_fraction']),min(mass))

    def test_duplicates(self):
        for a in range(4):
            for b in range(4):
                pool = list(range(a+b))+list(range(a,a+b))
                for n in range(len(pool)+1):
                    observed = [len(set(draw)) for draw in combinations(pool,n)]
                    dist = af.workload(a,b,n)
                    self.assertEqual(dist['minimum'],min(observed))
                    self.assertEqual(dist['maximum'],max(observed))
                    self.assertEqual(F(dist['mean_fraction']),F(sum(observed),len(observed)))

    def test_actual_designs_by_direct_tail_sums(self):
        root = Path(__file__).resolve().parents[1]/'docs/paper'
        j = json.loads((root/'airline.json').read_bytes())['human_validation']
        data = j['followup']
        self.assertEqual(data,af.design(j['pooled']['bounds'],600))
        for scheme in ('positions','census_first'):
            p = data[scheme]
            N = p['population']
            # Recompute every selected interval using the PMF itself, with a
            # success count as outer loop. This does not scan lower endpoints.
            for t,r in p['targets'].items():
                n = r['draw']
                self.assertTrue(all(w*100>int(t)*600 for w in p['max_width'][:n]))
                D = comb(N,n)
                starts, ends = [N+1]*(n+1), [-1]*(n+1)
                observed = []
                for K in range(N+1):
                    s, cov = 0, 0
                    a, b = max(n-N+K,0), min(n,K)
                    g = comb(K,a)*comb(N-K,n-a)
                    for x in range(a,b+1):
                        if min(D-s,s+g)*40 > D:
                            starts[x] = min(starts[x],K)
                            ends[x] = max(ends[x],K)
                            cov += g
                        s += g
                        if x < b:
                            g = g*(K-x)*(n-x)//((x+1)*(N-K-n+x+1))
                    self.assertEqual(s,D)
                    observed.append(cov)
                self.assertEqual(list(zip(starts,ends)),af.limits(N,n,af.pascal(N)))
                self.assertEqual(F(min(observed),D), F(r['coverage']['minimum_fraction']))
                self.assertGreaterEqual(F(min(observed),D), F(19,20))
                self.assertLessEqual(100*max(y-x for x,y in zip(starts,ends)),int(t)*600)

    def test_recode_and_census_identity(self):
        w = [1,-2,2,1,-1,-1]
        m = sum(min(0,weight) for weight in w)
        for y in range(1 << len(w)):
            v = [(y>>i)&1 for i in range(len(w))]
            pool = [val if weight>0 else 1-val for weight,val in zip(w,v) for _ in range(abs(weight))]
            self.assertEqual(m+sum(pool),sum(a*b for a,b in zip(w,v)))
        with self.assertRaises(ValueError):
            af.design({'unknown_by_magnitude':{'3':1}},100)
        with self.assertRaises(ValueError):
            af.limits(6,7,af.pascal(6))


if __name__=='__main__':
    unittest.main()
