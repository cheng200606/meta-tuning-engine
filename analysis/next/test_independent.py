"""Run with python -m unittest discover -s analysis/next -p test_independent.py."""
from collections import Counter
from itertools import permutations, product
import json
from pathlib import Path
import unittest

if __package__:
    from .independent import check
else:
    from independent import check


MANIFEST = Path(__file__).resolve().parents[2] / "docs/next/tasks.json"


class TestIndependent(unittest.TestCase):
    def test_all_manifest_plans_and_corruptions(self):
        tasks = json.loads(MANIFEST.read_bytes())["tasks"]
        self.assertEqual(Counter(t["family"] for t in tasks),
                         {"dispatch": 292, "calendar": 292, "stacks": 292})
        for t in tasks:
            with self.subTest(task=t["id"]):
                task = {"family": t["family"], "spec": t["spec"]}
                plan = t["witness"]
                self.assertTrue(check(task, json.dumps(plan)))
                self.assertFalse(check(task, json.dumps(plan[:-1])))
                self.assertFalse(check(task, json.dumps([[9999] + plan[0][1:]] + plan[1:])))
                if t["family"] != "stacks":
                    self.assertTrue(check(task, json.dumps(plan[::-1])))
                    self.assertFalse(check(task, json.dumps(plan + [plan[0]])))
                else:
                    self.assertFalse(check(task, json.dumps([[0, 0]] + plan)))
                    # A legal immediate undo and redo exactly use the two spare steps.
                    at_limit = plan[:1] + [plan[0][::-1]] + plan
                    self.assertEqual(len(at_limit), task["spec"]["limit"])
                    self.assertTrue(check(task, json.dumps(at_limit)))
                    self.assertFalse(check(task, json.dumps(plan[:1] + [plan[0][::-1]] + at_limit)))

    def test_lexical_and_shape_boundaries(self):
        task = {"family": "dispatch", "spec": {"orders": [[2, [0]]], "capacity": [2]}}
        self.assertTrue(check(task, "\t [\r\n  [ 0 , 0 ] ] \t"))
        for text in ("", "[]", "0", "{}", "[[]]", "[0]", "[[0]]", "[[0,0,0]]", "[[[0],0]]",
                     "[[00,0]]", "[[0,0,]]", "[[0,0],]", "[[0,0]][]", "[[-0,0]]", "[[0,-1]]",
                     "[[+0,0]]", "[[0e0,0]]", "[[0.0,0]]", "[[false,0]]", "[[null,0]]",
                     "[[NaN,0]]", '[["0",0]]', "[[０,0]]", "[[٠,0]]", "\u00a0[[0,0]]",
                     "[[0,0]]\v", "\ufeff[[0,0]]", "```json\n[[0,0]]\n```", "[[0,0]] OK",
                     "[" * 2000 + "0" + "]" * 2000, "[[" + "9" * 5000 + ",0]]", None):
            with self.subTest(submission=str(text)[:35]):
                self.assertFalse(check(task, text))

    def test_complete_dispatch_decisions(self):
        # Exact capacities leave a unique load split. The two light orders can
        # only reach that split if the restricted order is allocated to truck 1.
        task = {"family": "dispatch",
                "spec": {"orders": [[2, [0, 1]], [1, [0, 1]], [1, [1]]], "capacity": [2, 2]}}
        for destinations in product(range(3), repeat=3):
            for order in permutations(range(3)):
                actions = [[i, destinations[i]] for i in order]
                self.assertEqual(check(task, json.dumps(actions)), destinations == (0, 1, 1))
        task["spec"]["capacity"] = [4, 4]
        self.assertFalse(check(task, "[[0,0],[1,0],[2,0]]"))
        self.assertTrue(check(task, "[[1,0],[0,1],[2,1]]"))
        self.assertFalse(check(task, "[[1,0],[1,0],[2,1]]"))

    def test_calendar_boundaries_and_precedence(self):
        task = {"family": "calendar", "spec": {"jobs": [
            [2, 1, 4, [0], []], [2, 0, 6, [0, 1], [0]], [3, 0, 7, [0, 1], []]]}}
        for t0, t1, t2, m1, m2 in product(range(5), range(7), range(6), range(3), range(2)):
            plan = [[2, m2, t2], [1, m1, t1], [0, 0, t0]]
            valid = (1 <= t0 <= 2 and t0 + 2 <= t1 <= 4 and t2 <= 4 and m1 < 2 and
                     (m2 != 0 or t2 + 3 <= t0 or t0 + 2 <= t2) and
                     (m1 != m2 or t2 + 3 <= t1 or t1 + 2 <= t2))
            self.assertEqual(check(task, json.dumps(plan)), valid, plan)
        self.assertTrue(check(task, "[[2,1,0],[1,1,3],[0,0,1]]"))
        self.assertFalse(check(task, "[[2,1,0],[1,1,3],[0,1,1]]"))
        self.assertFalse(check(task, "[[2,1,0],[1,1,3],[0,0,1],[0,0,1]]"))

    def test_inverse_against_exhaustive_forward_stack_paths(self):
        # Every ordered allocation of two distinct items to three stacks.
        states = [[list(p[:a]), list(p[a:b]), list(p[b:])]
                  for p in permutations([0, 1]) for a in range(3) for b in range(a, 3)]
        moves = list(permutations(range(3), 2))
        for depth in range(4):
            for path in product(moves, repeat=depth):
                text = json.dumps(path)
                for initial in states:
                    expected = [row[:] for row in initial]
                    for src, dst in path:
                        if not expected[src]:
                            expected = None
                            break
                        expected[dst].append(expected[src].pop())
                    for goal in states:
                        task = {"family": "stacks", "spec": {"from": initial, "to": goal, "limit": 3}}
                        self.assertEqual(check(task, text), goal == expected, (initial, goal, path))


if __name__ == "__main__":
    unittest.main()
