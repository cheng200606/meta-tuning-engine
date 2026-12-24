from fractions import Fraction as F
from itertools import product
from random import Random
import unittest

if __package__:
    from . import consistency as c, consistency_check, guarded, minimax, screen
else:
    import consistency as c
    import consistency_check
    import guarded
    import minimax
    import screen


class GuardedTest(unittest.TestCase):
    def test_lower_bound_all_matching_worlds(self):
        for C,n,k in [(4,2,1),(4,2,3),(3,2,2),(3,1,1)]:
            game = minimax.Tables(C,n,k)
            for h in game.worlds:
                data = consistency_check.table(h,C,n)
                seen = [i for i,col in enumerate(data) if int(k>C-k) in col]
                for include in product((0,1),repeat=len(seen)):
                    ruled = {i for i,x in zip(seen,include) if x}
                    self.assertLessEqual(guarded.lower_bound(C,n,k,ruled),game.opt[h])

    def test_handoff_never_uses_an_unqueried_bit(self):
        rng = Random(20261224)
        for it in range(150):
            C,n = rng.randrange(2,8),rng.randrange(1,9)
            k = rng.randrange(1,C)
            probs = tuple(tuple(rng.choice([0,.35,.49,.5,.65,1.]) for _ in range(n)) for _ in range(C))
            initial = tuple(tuple(int(v>=.5) for v in col) for col in probs)
            x = initial if it%3==0 else consistency_check.table(rng.getrandbits(C*n),C,n)
            opt = c.allocations(x,k)[0].size
            alpha = rng.choice([F(1),c.threshold(C,n,k),F(101,100),F(2)])
            obtained = []
            def read(i,t):
                obtained.append((i,t))
                return x[i][t]
            action = guarded.play(probs,k,read,alpha)
            self.assertEqual(obtained,[(i,t) for i,t,a,h in action.decision.reads])
            screen.verify_prefix(x,k,action.decision)
            def invert(i,t):
                return x[i][t] if (i,t) in obtained else 1-x[i][t]
            self.assertEqual(guarded.play(probs,k,invert,alpha),action)
            self.assertLessEqual(len(obtained),c.frontier(C,n,k,alpha)*opt)
            if x==initial:
                self.assertLessEqual(len(obtained),min(alpha*opt,opt+1))
            result = guarded.sequential(initial,k,lambda i,t:x[i][t])
            screen.verify_prefix(x,k,result)
            self.assertLessEqual(len(result.reads),c.steps(C,n,k)[0]*opt)

    def test_perfect_advice_and_immediate_release(self):
        p = ((.5,.49),(.1,1.),(.4,.2),(1.,.5))
        truth = tuple(tuple(int(x>=.5) for x in col) for col in p)
        r = guarded.play(p,2,lambda i,t:truth[i][t])
        self.assertEqual(r.switch_after,0)
        self.assertEqual(len(r.decision.reads),c.allocations(truth,2)[0].size)
        with self.assertRaises(ValueError):
            guarded.play(((.1,),(1.5,)),1,lambda i,t:1)
        with self.assertRaises(ValueError):
            guarded.play(p,2,lambda i,t:None)


if __name__=="__main__":
    unittest.main()
