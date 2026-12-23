"""Independent finite and boundary checks of the cell forecast tradeoff."""
from fractions import Fraction as F
from random import Random
import unittest

if __package__:
    from . import consistency as p, consistency_check as check
else:
    import consistency as p
    import consistency_check as check


def columns(*words):
    return tuple(tuple(map(int,col)) for col in words)


def actual(h,x,k,alpha=1,allocation=0):
    observed = {}
    def cell(i,t):
        if (i,t) in observed:
            raise AssertionError("Repeated query")
        observed[i,t]=x[i][t]
        return observed[i,t]
    result = p.verify(h,k,cell,alpha,allocation=allocation)
    if len(observed)!=len(result.reads):
        raise AssertionError("Not all queries reported")
    return result


class ForecastTest(unittest.TestCase):
    def test_step_equality_and_redundancy(self):
        self.assertEqual(p.staircase(6,12,1),[(1,F(61,12)),(F(61,60),F(57,12)),(F(57,56),F(9,2))])
        self.assertEqual(p.frontier(6,12,5,F(57,56)),F(9,2))
        self.assertEqual(p.frontier(6,12,1,F(57,56)-F(1,10**20)),F(57,12))
        self.assertEqual(p.threshold(3,4,1),1)
        self.assertEqual(p.staircase(3,4,1),[(1,F(12,5))])
        self.assertEqual(p.staircase(4,6,2),[(1,F(2))])
        self.assertEqual(p.staircase(5,1,1),[(1,F(5)),(F(5,4),F(5,4))])

    def test_guard_is_first_when_high_priority(self):
        h,x = columns("0","0","0","0","0"),columns("1","0","0","0","0")
        self.assertEqual(len(actual(h,x,1).reads),4)
        self.assertEqual(actual(h,x,1,F(5,4)).reads,(p.Read(0,0,0,1,"guard"),))
        self.assertEqual(len(actual(h,h,1,F(5,4)).reads),5)
        self.assertEqual(len(actual(h,h,1).reads),4)

    def test_tied_shortest_allocations(self):
        h=columns("10","00","11","10","10","10","10")
        x=columns("11","01","11","10","10","10","10")
        self.assertEqual([a.quota for a in p.allocations(h,2)],[(1,1,2,1,1,1,1),(1,2,1,1,1,1,1)])
        self.assertEqual(p.allocations(x,2)[0].size,5)
        first,second = [actual(h,x,2,allocation=i) for i in (0,1)]
        self.assertEqual((first.kept,second.kept),((0,2),(0,2)))
        self.assertEqual((len(first.reads),len(second.reads)),(8,10))
        self.assertIn("rescue",[y.phase for y in second.reads])
        self.assertEqual(p.allocations(columns("11","00","00","00","11"),2)[0].size,6)

    def test_complement_and_random_large(self):
        rng=Random(20261223)
        for _ in range(160):
            c,n = rng.randrange(2,10),rng.randrange(1,13)
            k = rng.randrange(1,c)
            h,x = [check.table(rng.getrandbits(c*n),c,n) for _ in range(2)]
            if rng.random()<.25:
                x=h
            alpha = rng.choice([1,2,p.threshold(c,n,k),F(21,20)])
            result = actual(h,x,k,alpha)
            self.assertEqual(result.kept,p.top(tuple(map(sum,x)),k))
            opt = p.allocations(x,k)[0].size
            self.assertLessEqual(F(len(result.reads),opt),p.frontier(c,n,k,alpha))
            if h==x:
                self.assertLessEqual(len(result.reads),min(opt+1,alpha*opt))
            if k!=c-k:
                def flipped(z):
                    return tuple(tuple(1-v for v in col) for col in reversed(z))
                alt = actual(flipped(h),flipped(x),c-k,alpha)
                self.assertEqual(len(alt.reads),len(result.reads))
                self.assertEqual(result.kept,tuple(i for i in range(c) if c-1-i not in alt.kept))

    def test_indexed_decision_tree(self):
        for c,n,k in [(2,1,1),(3,1,2),(3,2,1),(4,1,1)]:
            row = check.exhaustive(c,n,k)
            self.assertEqual(row["policy_runs"],2*4**(c*n))

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            p.frontier(4,2,1,1.1)
        with self.assertRaises(ValueError):
            p.verify(columns("1","00"),1,lambda i,t:0)
        with self.assertRaises(ValueError):
            p.verify(columns("1","0","0"),2,lambda i,t:None)
        with self.assertRaises(ValueError):
            p.verify(columns("1","0"),1,lambda i,t:2)
        with self.assertRaises(ValueError):
            p.frontier(4,1,4,1)


if __name__=="__main__":
    unittest.main()
