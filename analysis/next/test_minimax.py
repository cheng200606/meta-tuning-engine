"""Run with python -m unittest discover -s analysis/next -p test_minimax.py."""
from fractions import Fraction as F
from itertools import product
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from .minimax import REPORT, Tables, audit, formulas, members, small_game_witness
else:
    from minimax import REPORT, Tables, audit, formulas, members, small_game_witness


def all_trees(worlds, unused, outcomes):
    """Enumerate literal pure trees without state merging or minimax pruning."""
    if len({outcomes[x] for x in worlds}) == 1:
        yield {x: 0 for x in worlds}
        return
    for cell in unused:
        remainder = unused - {cell}
        left = [x for x in worlds if not (x >> cell) & 1]
        right = [x for x in worlds if (x >> cell) & 1]
        for a, b in product(all_trees(left, remainder, outcomes),
                            all_trees(right, remainder, outcomes)):
            yield {x: depth + 1 for x, depth in (a | b).items()}


class TestMinimax(unittest.TestCase):
    def test_literal_decision_trees(self):
        game = Tables(2, 2, 1)
        # With ties won by the first column, the Boolean top-1 function is
        # threshold 2 after complementing the second column's two bits.
        outcome = [((x ^ 0b1100).bit_count() >= 2) for x in game.worlds]
        trees = list(all_trees(game.worlds, set(range(4)), outcome))
        opt = [min(tree[x] for tree in trees) for x in game.worlds]
        self.assertEqual(opt, game.opt)
        for active in [game.root, *game.orbits.values()]:
            risks = [[F(tree[x], opt[x]) for x in members(active)] for tree in trees]
            self.assertEqual(game.tree(active),
                             (min(map(max, risks)), min(map(sum, risks)) / active.bit_count()))

    def test_minimum_certificates_by_hitting_opposite_tables(self):
        game = Tables(3, 2, 2, priority=(2, 0, 1))
        for x in game.worlds:
            # A subset must hit the symmetric difference with every table
            # having a different output. No partial-state search is used.
            rivals = [x ^ y for y in game.worlds if game.winners[x] != game.winners[y]]
            best = min(subset.bit_count() for subset in game.worlds
                       if all(subset & diff for diff in rivals))
            self.assertEqual(best, game.opt[x])

    def test_complement_requires_reversed_priority(self):
        priority = (2, 1, 3, 0)
        top = Tables(4, 2, 1, priority)
        bottom = Tables(4, 2, 3, priority[::-1])
        for x in top.worlds:
            inverse = x ^ 255
            self.assertEqual(top.winners[x], 15 ^ bottom.winners[inverse])
            self.assertEqual(top.opt[x], bottom.opt[inverse])
        self.assertEqual(top.winners[0], 1 << 2)
        self.assertEqual(top.winners[255], 1 << 2)
        self.assertNotEqual(top.winners[0], 15 ^ Tables(4, 2, 3, priority).winners[255])

    def test_n_one_advice_does_not_make_a_free_certificate(self):
        game = Tables(2, 1, 1)
        self.assertEqual(game.opt, [1, 1, 2, 1])
        self.assertEqual(game.tree(game.root)[0], 2)
        for hint, orbit in game.orbits.items():
            with self.subTest(hint=hint):
                self.assertEqual(orbit.bit_count(), 1)
                self.assertEqual(game.tree(orbit), (1, 1))
                self.assertEqual(game.randomized_lp(orbit), 1)
        self.assertEqual(game.randomized_lp(game.root), F(3, 2))

    def test_minimax_is_not_an_upper_bound_for_all_policies(self):
        game = Tables(3, 2, 1)
        # On all ones a policy reading the last-priority column first, then
        # the middle and finally the top, remains unsure until its sixth read.
        state = game.root
        for j in reversed(range(6)):
            self.assertTrue(game.graph[state])
            state &= game.positive[j]
        self.assertFalse(game.graph[state])
        self.assertEqual(F(6, game.opt[63]), 3)
        self.assertEqual(game.tree(game.root)[0], 2)

    def test_three_columns_with_and_without_totals(self):
        for k in (1, 2):
            row = audit(3, 2, k, lp=True)
            self.assertEqual(row["deterministic"], "2")
            self.assertEqual(row["deterministic_accurate"], "2")
            self.assertEqual(row["randomized_no_advice_lp"], "59/37")
            self.assertEqual(row["randomized_accurate"], "3/2")
            self.assertEqual(row["verified_lps"], 28)

    def test_reject_invalid_lp_witness(self):
        game = Tables(2, 1, 1)

        def bogus(obj, A_ub, A_eq, **_):
            return SimpleNamespace(success=True, message="fake optimum", x=[0] * len(obj),
                                   eqlin=SimpleNamespace(marginals=[0] * A_eq.shape[0]),
                                   ineqlin=SimpleNamespace(marginals=[0] * A_ub.shape[0]))

        with patch("scipy.optimize.linprog", bogus):
            with self.assertRaisesRegex(AssertionError, "primal"):
                game.randomized_lp(game.root)

    def test_solver_free_witness(self):
        with patch("scipy.optimize.linprog", side_effect=AssertionError("Unexpected LP")):
            witness = small_game_witness()
        self.assertEqual(witness["best_response_to_adversary"], "59/37")
        self.assertEqual(witness["worst_for_policy"], "59/37")
        self.assertEqual(witness["maximum_over_other_triples"], "57/37")
        self.assertEqual(witness, json.loads(REPORT.read_bytes())["no_advice_witness"])

    def test_formula_values_and_input_limits(self):
        self.assertEqual(formulas(6, 12, 1), (F(9, 2), F(9, 2), F(533, 192)))
        self.assertEqual(formulas(8, 1, 4), (2, 1, 1))
        with self.assertRaises(ValueError):
            Tables(3, 1, 1, (0, 2, 2))
        with self.assertRaises(ValueError):
            Tables(10, 1, 2)
        with self.assertRaises(ValueError):
            formulas(2, 1, 2)
        with self.assertRaises(ValueError):
            Tables(2, 1, 1).tree(0)
        with self.assertRaises(ValueError):
            list(members(-1))

    def test_report_coverage(self):
        data = json.loads(REPORT.read_bytes())
        expected = {(c, n, k) for c in range(2, 10)
                    for n in range(1, 9 // c + 1) for k in range(1, c)}
        self.assertEqual(len(expected), data["designs"])
        self.assertEqual(len(expected), len(data["cases"]))
        for row in data["cases"]:
            c, n, k = row["C"], row["n"], row["k"]
            expected.remove((c, n, k))
            self.assertEqual(row["tables"], 2 ** (c * n))
            self.assertEqual(row["hints"], (n + 1) ** c)
            self.assertEqual(row.get("verified_lps", 0), (row["hints"] + 1 if c * n <= 6 else 0))
            self.assertEqual(tuple(F(row[field]) for field in data["formulas_matched"]),
                             formulas(c, n, k))
        for key, value in data["counts_across_designs"].items():
            self.assertEqual(value, sum(row.get(key, 0) for row in data["cases"]))


if __name__ == "__main__":
    unittest.main()
