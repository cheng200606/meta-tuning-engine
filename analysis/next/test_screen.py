"""Enumerate small completion sets and check the operational R2 decision rules."""
import itertools as it
import unittest

if __package__:
    from . import screen as s
else:
    import screen as s


def tables(n, c):
    return it.product(tuple(it.product(range(2), repeat=n)), repeat=c)


def selection(rows, k):
    return tuple(sorted(sorted(range(len(rows)), key=lambda i: -sum(rows[i]))[:k]))


class Screening(unittest.TestCase):
    def test_pivotal_exhaustive_by_literal_flips(self):
        for c, n in [(2, 3), (3, 2), (4, 2)]:
            for m in tables(n, c):
                for k in range(1, c):
                    target = selection(m, k)
                    for flag in (False, True):
                        scores = list(map(sum, m))
                        order = sorted(range(c), key=lambda i: -scores[i])
                        a, b = order[k:], order[k-1::-1]
                        coords = []
                        for i in (b+a if flag else a+b):
                            for t in range(n):
                                changed = list(map(list, m))
                                changed[i][t] ^= 1
                                if selection(changed, k) != target:
                                    coords.append((i, t))
                        self.assertEqual(list(s.pivotal(m, set(), k, flag)), coords)
                        self.assertEqual(list(s.pivotal(m, set(coords[:1]), k, flag)), coords[1:])

    def test_single_harm_can_be_strict(self):
        # A and H both choose column 0. Column 1 has a pivotal 1, but is outside.
        # Too few corrections to distinguish the correct leader from a tie.
        a, h = ((1, 1), (1, 0)), ((1, 0), (0, 0))
        # A two-point drop would be necessary for column 0 to lose.
        self.assertEqual(s.partial(a, 1, "single", lambda *_: self.fail()).reads, ())
        a, h = ((1, 0), (1, 0)), ((1, 1), (1, 1))
        r = s.partial(a, 1, "single", lambda i, t: h[i][t])
        self.assertEqual(r.reads, ((1, 1, 0, 1),))
        self.assertEqual(r.kept, (1,))
        self.assertEqual(selection(h, 1), (0,))
        # With three positions there can be a strict underlying difference.
        a, h = ((1, 0, 0), (1, 0, 0)), ((1, 1, 1), (1, 1, 0))
        self.assertEqual(s.partial(a, 1, "single", lambda i, t: h[i][t]).kept, (1,))
        self.assertEqual(s.partial(a, 1, "twice", lambda i, t: h[i][t]).kept, (0,))
        self.assertGreater(sum(h[0]), sum(h[1]))

    def test_no_peek_and_batch(self):
        p = ((0, 0), (0, 0))
        def ask(i, t):
            self.assertEqual((i, t), (1, 0))
            return 0
        self.assertEqual(s.partial(p, 1, "raw", lambda *_: self.fail()).reads, ())
        self.assertEqual(s.partial(p, 1, "single", ask).reads, ((1, 0, 0, 0),))
        self.assertEqual(len(s.partial(p, 1, "pivots", lambda *_: 1).reads), 2)
        self.assertEqual(len(s.partial(p, 1, "full", lambda *_: 1).reads), 4)
        self.assertRaises(ValueError, s.partial, p, 1, "single", lambda *_: None)

    def test_stopping_condition_against_all_completions(self):
        for state in it.product([-1, 0, 1], repeat=6):
            parts = [state[i:i+2] for i in range(0, 6, 2)]
            low = [row.count(1) for row in parts]
            high = [2-row.count(0) for row in parts]
            completions = [m for m in tables(2, 3)
                           if all(x < 0 or x == y for x, y in zip(state, it.chain(*m)))]
            for k in (1, 2):
                outcomes = {selection(x, k) for x in completions}
                expected = next(iter(outcomes)) if len(outcomes) == 1 else None
                self.assertEqual(s.certified_set(low, high, k), expected)

    def test_all_certificate_paths_and_forecasts(self):
        for truth in tables(2, 3):
            for k in [1, 2]:
                lower = s.hindsight(truth, k)["minimum"]
                inverse = tuple(tuple(1-x for x in col) for col in truth)
                for p in (truth, inverse):
                    for rule in s.CERTS:
                        log = []
                        def read(i, t):
                            self.assertNotIn((i, t), log)
                            log.append((i, t))
                            return truth[i][t]
                        result = s.certify(p, k, rule, read, p)
                        s.verify_prefix(truth, k, result)
                        self.assertEqual(result.kept, selection(truth, k))
                        self.assertLessEqual(lower, len(log))
                        if p == truth and rule.startswith("replan"):
                            self.assertEqual(len(log), lower)

    def test_cas_distinguishing_example(self):
        for n in range(2, 14):
            truth = ((0,)*n, (1,)+(0,)*(n-1))
            for method, expected in [("cas", 2*n), ("cas_history", 2*n), ("replan", n+1)]:
                r = s.certify(truth, 1, method, lambda i, t: truth[i][t], truth)
                self.assertEqual(len(r.reads), expected)
                s.verify_prefix(truth, 1, r)
                self.assertRaises(ValueError, s.verify_prefix, truth, 1,
                                  s.Outcome(r.kept, r.scores, r.reads[:-1]))


if __name__ == "__main__":
    unittest.main()
