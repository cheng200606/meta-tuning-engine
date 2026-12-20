"""Validate policy values by exhaustive full-completion conditioning, without margins."""
import itertools
import math
import random
import unittest

if __package__:
    from . import decision as d
else:
    import decision as d


def sparse(pairs):
    return d.normalize([pairs.get("".join(map(str, b)), 0) for b in d.BITS])


def exhaustive(cells, width, keep, rule):
    # Hidden complete tables and weights. This code is a test oracle only.
    feasible = [[(b, p) for b, p in zip(d.BITS, c.prior)
                 if p and b[0] == c.seen[0]] for c in cells]
    worlds = [(tuple(b for b, p in w), math.prod(p for b, p in w))
              for w in itertools.product(*feasible)]

    def objective(pool):
        # Unnormalized conditional utility. Thus branch values add directly.
        values = [0.] * (len(cells) // width)
        for table, mass in pool:
            for i, b in enumerate(table):
                values[i // width] += mass * (b[1] if rule.target == "first" else (b[1]+b[3])/2)
        return sum(sorted(values, reverse=True)[:keep])

    def options(used, credit):
        for i in range(len(cells)):
            for v in [1, 2, 3]:
                if (i, v) in used or v == 3 and (i, 2) not in used:
                    continue
                if rule.mode == "review" and v != 1 or rule.mode == "rerun" and v != 2:
                    continue
                cost = rule.rerun if v == 2 else rule.review
                if cost <= credit:
                    yield (i, v), cost

    def split(pool, action):
        i, v = action
        return [[(t, p) for t, p in pool if t[i][v] == x] for x in [0, 1]]

    def search(pool, used, credit):
        best = objective(pool)
        for act, cost in options(used, credit):
            children = split(pool, act)
            if rule.mode == "fixed":
                best = max(best, sum(map(objective, children)))
                for second, _ in options(used | {act}, credit-cost):
                    best = max(best, sum(objective(r) for c in children for r in split(c, second)))
            else:
                best = max(best, sum(search(c, used | {act}, credit-cost) for c in children))
        return best

    return (search(worlds, set(), 2) - objective(worlds))/sum(p for _, p in worlds)


class Decisions(unittest.TestCase):
    def test_one_bit_threshold_formula(self):
        for prob, margin, contrast in itertools.product([.2, .5, .9], [-2, -.2, 0, .2, 1], [-.8, 0, .7]):
            value = d.gain(margin, prob, contrast)
            self.assertGreaterEqual(value, -1e-15)
            if abs(margin) >= abs(contrast):
                self.assertAlmostEqual(value, 0)
            self.assertAlmostEqual(value, d.gain(margin, 1-prob, -contrast))
        self.assertAlmostEqual(d.gain(0, .2, -1), .16)
        with self.assertRaises(ValueError):
            d.gain(.1, 1.01, -1)

    def test_complementarity(self):
        # Candidate 0 scores 0, 1 or 2; candidate 1 is known to score 1.5.
        # One bit can at best tie. Revealing both helps exactly when both are 1.
        p = sparse({"0000": 1, "0101": 1})
        sure = sparse({"0101": 1})
        half = sparse({"0001": 1, "0100": 1})
        cs = tuple(d.initial(x, 0) for x in (p, p, sure, half))
        self.assertIsNone(d.choose(cs, 2, 1, d.Rule(mode="greedy")).action)
        best = d.choose(cs, 2, 1, d.Rule())
        self.assertAlmostEqual(best.immediate, 0)
        self.assertAlmostEqual(best.gain, .125)
        # After a negative first reply it stops. It never sees H1 before A1.
        for first, count, winners in [(0, 1, [1]), (1, 2, [0])]:
            queries = []
            kept, _, log = d.play(cs, 2, 1, d.Rule(),
                                  lambda i, v: queries.append((i, v)) or first)
            self.assertEqual((kept, len(log), len(queries)), (winners, count, count))
            self.assertEqual(queries, [(i, d.H0) for i in range(count)])

    def test_price_switch_when_both_actions_affordable(self):
        p = d.normalize([2, 7, 4, 9, 7, 0, 7, 1, 4, 7, 0, 5, 9, 1, 5, 8])
        cs = tuple(d.initial(p, a) for a in (0, 1, 1, 1, 1, 0))
        cheap_review = d.choose(cs, 2, 1, d.Rule(1, 2))
        cheap_rerun = d.choose(cs, 2, 1, d.Rule(2, 1))
        self.assertEqual(cheap_review.action[0], d.H0)
        self.assertEqual(cheap_rerun.action[0], d.A1)
        self.assertAlmostEqual(cheap_review.gain, .05538993704674182)
        self.assertAlmostEqual(cheap_rerun.gain, .046828804225253914)

    def test_single_observation_can_favor_either_source(self):
        # Exchangeable pairs. A1 gives new information when H0 is already known.
        for spec, best in [({"0000": 2, "0011": 1, "1100": 1}, d.A1),
                           ({"0000": 2, "0101": 1}, d.H0)]:
            p = sparse(spec)
            cs = (d.initial(p, 0),)*2
            self.assertEqual(d.choose(cs, 1, 1, d.Rule(), left=1).action[0], best)
        self.assertEqual(d.choose(cs, 1, 1, d.Rule(), left=0), d.Choice())

    def test_exact_against_joint_world_enumeration(self):
        rng = random.Random(20261220)
        for _ in range(4):
            cs = tuple(d.initial(d.normalize([rng.randint(1, 9) for _ in d.BITS]),
                                 rng.randrange(2)) for _ in range(3))
            for keep in [1, 2]:
                unrestricted = d.choose(cs, 1, keep, d.Rule()).gain
                for rule in (d.Rule(), d.Rule(1, 2), d.Rule(2, 1), d.Rule(mode="review"),
                             d.Rule(mode="rerun"), d.Rule(mode="fixed"), d.Rule(target="first")):
                    p = d.choose(cs, 1, keep, rule)
                    self.assertAlmostEqual(p.gain, exhaustive(cs, 1, keep, rule), places=11)
                    if rule.target == "both":
                        self.assertLessEqual(p.gain, unrestricted + d.EPS)

    def test_exchangeable_shrinkage_and_ablation(self):
        k = ("glm", "stacks", 0, "direct")
        l = (*k[:3], "verify")
        data = [(k, (0, 0, 1, 1)), (l, (1, 1, 1, 1))]
        for mode in ["joint", "pooled", "independent"]:
            t = d.fit(data, mode)
            self.assertEqual(t, d.fit([(key, b[2:]+b[:2]) for key, b in data], mode))
            self.assertEqual(t[k] == t[l], mode == "pooled")
            self.assertAlmostEqual(sum(t[k]), 1)
            for b, mass in zip(d.BITS, t[k]):
                self.assertGreater(mass, 0)
                self.assertAlmostEqual(t[k][d.BITS.index(b[2:]+b[:2])], mass)
        self.assertRaises(ValueError, d.fit, [(k, (1, 1, None, 0))])
        self.assertRaises(ValueError, d.fit, [])

    def test_hidden_or_repeated_read_rejected(self):
        c = d.initial(d.normalize([1]*16), 0)
        self.assertRaises(ValueError, c.reveal, d.H1, 1)
        self.assertRaises(ValueError, c.reveal(d.A1, 0).reveal, d.A1, 0)
        self.assertRaises(ValueError, d.initial, c.prior, None)
        self.assertRaises(ValueError, d.choose, (c, c), 1, 1, d.Rule(), 3)
        k, _, log = d.play((c, c), 1, 1, d.Rule(mode="none"), lambda *_: self.fail())
        self.assertEqual((k, log), ([0], []))


if __name__ == "__main__":
    unittest.main()
