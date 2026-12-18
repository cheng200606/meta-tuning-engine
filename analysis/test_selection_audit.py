from itertools import permutations, product
from math import comb
import unittest

from arb_audit import decide, top
from certificate_cost import exact_costs, risk_audit
from g0_crossfit import folds, load
from masked_replay import best, policy


class SelectionAudit(unittest.TestCase):
    def test_folds(self):
        _, _, tasks, _ = load()
        pairs = list(folds(tasks))
        self.assertEqual(len(set(val for _, val in pairs)), 64)
        for train, val in pairs:
            self.assertFalse(set(train) & set(val))
            self.assertEqual(set(train) | set(val), set(tasks))
        for task in tasks:
            self.assertEqual(sum(task in val for _, val in pairs), 16)

    def test_exact_random_order_and_minimum(self):
        # Compare the count formula against all 24 orders and all hidden completions.
        for hidden in product((0, 1), repeat=4):
            for k in (1, 2):
                fixed = [0, 1, 0]
                def outcome(bits):
                    return set(top([bits[0]+bits[1], bits[2]+1, bits[3]], k))
                target = outcome(hidden)
                def stable(known):
                    return all(outcome(other) == target for other in product((0, 1), repeat=4)
                               if all(other[i] == hidden[i] for i in known))
                times = [next(j for j in range(5) if stable(order[:j])) for order in permutations(range(4))]
                result = exact_costs(fixed, [hidden[:2], hidden[2:3], hidden[3:]], k)
                self.assertEqual(min(times), result['minimum'])
                self.assertAlmostEqual(sum(times)/24, result['uniform'])

    def test_disagreement_and_full_review(self):
        for bits in product((0, 1), repeat=9):
            tasks = [[bits[:3], bits[3:6], bits[6:]]]
            for all_open, leader, priority, k in product((False, True), (False, True), (False, True), (1, 2)):
                target = [h if all_open or a != j else a for a, j, h in tasks[0]]
                chosen, used = decide(tasks, k, all_open, leader, priority)
                self.assertEqual(chosen, sorted(top(target, k)))
                self.assertLessEqual(used, 3)

    def test_single_mask(self):
        for counts in product(range(3), repeat=3):
            for answers in product((0, 1), repeat=3):
                for leader in (False, True):
                    choice, queries = policy(counts, answers, 3, leader)
                    self.assertEqual(choice, best([x+y for x, y in zip(counts, answers)]))
                    self.assertEqual(len(set(queries)), len(queries))

    def test_audit_distance_and_risk(self):
        for votes in product((0, 1), repeat=6):
            def rank(v):
                return [sum(v[i:i+2]) for i in (0, 2, 4)]
            for k in (1, 2):
                target = set(top(rank(votes), k))
                audit = risk_audit(rank(votes), [list(votes[i:i+2]) for i in (0, 2, 4)], k)
                distance = min(sum(x != y for x, y in zip(votes, other))
                               for other in product((0, 1), repeat=6) if set(top(rank(other), k)) != target)
                self.assertEqual(distance, audit['distance'])
                m = audit['sample']
                self.assertLessEqual(comb(6-distance, m)*20, comb(6, m))
                self.assertGreater(comb(6-distance, m-1)*20, comb(6, m-1))
        self.assertIsNone(risk_audit([4, 0], [[1], [0]], 1)['distance'])
        with self.assertRaises(ValueError):
            exact_costs([1, 2], [[None], []], 1)


    def test_grouped_dp_matches_all_label_subsets(self):
        from arb_grouped import hindsight, replay
        for truth in product((0, 1), repeat=6):
            matrix = [truth[:3], truth[3:]]
            tasks = [[(0, 1, y) for y in row] for row in matrix]
            for k in (1, 2):
                target = set(top([sum(col) for col in zip(*matrix)], k))
                valid = []
                for mask in range(64):
                    # Independently enumerate every possible hidden completion.
                    def agrees(outcome):
                        return all(not (mask & (1 << j)) or truth[j] == y for j, y in enumerate(outcome))
                    if all(set(top([x+y for x,y in zip(bits[:3], bits[3:])], k)) == target
                           for bits in product((0, 1), repeat=6) if agrees(bits)):
                        valid.append(mask)
                result = hindsight(matrix, k)
                def paid(mask, price):
                    return mask.bit_count() + price * (int(bool(mask & 7)) + int(bool(mask & 56)))
                for price, optimum in result['mixed_optimum'].items():
                    self.assertEqual(optimum, min(paid(mask, int(price)) for mask in valid))
                stops = [next(i for i, mask in enumerate(order) if mask in valid)
                         for order in ([0, 7, 63], [0, 56, 63])]
                self.assertEqual(result['uniform_tasks'], sum(stops)/2)
                for method in ('by_id','individual','reuse_dispute','boundary','disagreement','reuse'):
                    actual = replay(tasks, k, method)
                    self.assertGreaterEqual(actual['tasks'], result['min_tasks'])
