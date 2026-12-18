"""Exhaustive independent controls for fixed-cap calculations. No data files."""
from collections import Counter
from fractions import Fraction as F
from itertools import combinations, permutations, product
from unittest import TestCase

from certificate_cost import uniform_stopping_cdf
from telecom_budget import capped,leader_cdf,required_position
from telecom_size import selection_profile


def cdf(times,maximum):
    freq=Counter(times)
    return [F(sum(freq[k] for k in freq if k<=j),sum(freq.values())) for j in range(maximum+1)]


def stop(fixed,hidden,order=None):
    lower=list(fixed)
    upper=[x+len(y) for x,y in zip(fixed,hidden)]
    for step in range(sum(map(len,hidden))+1):
        lead = max(range(len(fixed)),key=lambda i:(upper[i],-i))
        if all(i==lead or (lower[lead],-lead)>(u,-i) for i,u in enumerate(upper)):
            return step
        if order is None:
            i=lead
            k=len(hidden[i])-upper[i]+lower[i]
        else:
            i,k=order[step]
        bit=hidden[i][k]
        lower[i] += bit
        upper[i] -= 1-bit
    raise AssertionError('unresolved enumeration')


class BudgetTests(TestCase):
    def test_hit_distribution_by_enumeration(self):
        for n in range(8):
            for h in range(n+1):
                for q in range(h+1):
                    freq = Counter(positions[q-1] if q else 0 for positions in combinations(range(1,n+1),h))
                    self.assertEqual(required_position(n,h,q),[F(freq[i],sum(freq.values())) for i in range(max(freq)+1)])

    def test_full_pool_cdf_and_truncated_cost(self):
        for bits in product((0,1),repeat=4):
            columns=(bits[:2],bits[2:])
            for fixed in [(0,0),(1,0),(0,1),(0,3)]:
                times=[stop(fixed,columns,order) for order in permutations(product(range(2),range(2)))]
                result=uniform_stopping_cdf(fixed,columns,1)
                self.assertEqual(result,cdf(times,4))
                for cap in range(6):
                    self.assertEqual(capped(result,cap),(F(sum(x<=cap for x in times),len(times)),
                                                       F(sum(min(x,cap) for x in times),len(times))))

    def test_leader_cdf_with_uneven_or_empty_columns(self):
        for lengths in ((2,2,2),(0,1,2),(2,3,1),(0,0,0)):
            for bits in product((0,1),repeat=sum(lengths)):
                columns = [bits[sum(lengths[:j]):sum(lengths[:j+1])] for j in range(len(lengths))]
                for fixed in [(0,0,0),(2,0,1),(1,3,0)]:
                    times=[stop(fixed,order) for order in product(*(list(permutations(g)) for g in columns))]
                    self.assertEqual(leader_cdf(fixed,columns),cdf(times,sum(lengths)))

    def test_all_pairwise_rerun_subsets_with_initial_margin(self):
        for sequence in product((-1,0,1),repeat=6):
            first,second=sequence[:3],sequence[3:]
            curves=selection_profile([b-a for a,b in zip(first,second)],2*sum(first))
            for n in range(4):
                actual = [sum((first[i]+second[i] if i in repeated else 2*first[i]) for i in range(3))
                          for repeated in combinations(range(3),n)]
                for priority in (0,1):
                    self.assertEqual(curves[priority][n],F(sum(v+priority>0 for v in actual),len(actual)))
