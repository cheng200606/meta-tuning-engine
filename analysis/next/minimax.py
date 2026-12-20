"""Finite, label-level checks of the deterministic and randomized top-k bounds.

Run from the repository root with Python 3.11 and SciPy. The default verifies the
checked-in JSON. Pass --write to regenerate it. No episodes are used.

A state is a bitset of *all* truth tables consistent with replies so far. Even
if advice is accurate on the measured inputs, it never restricts this state.
This implementation does not use column quotas or count-state recurrences.
"""
from argparse import ArgumentParser
from collections import defaultdict
from fractions import Fraction as F
from functools import cache
import json
from math import lcm
from pathlib import Path
from typing import Iterator


REPORT = Path(__file__).resolve().parents[2] / "docs/next/minimax-check.json"


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def members(mask: int) -> Iterator[int]:
    if mask < 0:
        raise ValueError("Negative bitset")
    while mask:
        bit = mask & -mask
        yield bit.bit_length() - 1
        mask ^= bit


def formulas(c: int, n: int, k: int) -> tuple[F, F, F]:
    """Return predictions for no advice, accurate totals, accurate totals + coins."""
    if not (0 < k < c and n >= 1):
        raise ValueError("Require 0 < k < c and n >= 1")
    m = min(k, c - k)
    deterministic = F(c * n, m * n + c - 2 * m)
    random = max(
        (n + 1) * (k * F(t, t + 1) + (c - k) * F(n - t, n - t + 1))
        / (k * t + (c - k) * (n - t))
        for t in range(n + 1)
    )
    return deterministic, deterministic if n > 1 else F(1), random


class Tables:
    """Explicit truth tables and the graph of all nonredundant single-cell queries."""

    def __init__(self, c: int, n: int, k: int, priority: tuple[int, ...] | None = None):
        if not (0 < k < c and n >= 1 and c * n <= 9):
            raise ValueError("Only 0 < k < c, n >= 1, c*n <= 9 are enumerated")
        priority = tuple(range(c)) if priority is None else priority
        if sorted(priority) != list(range(c)):
            raise ValueError("Priority must permute the columns")
        self.c, self.n, self.k = c, n, k
        self.size = c * n
        self.worlds = range(1 << self.size)
        self.root = (1 << len(self.worlds)) - 1
        self.orbits: dict[tuple[int, ...], int] = defaultdict(int)
        self.classes: dict[int, int] = defaultdict(int)
        self.winners: list[int] = []
        # World x has bit (i*n + j) for cell j of column i. Bit x in a state
        # indicates whether that complete world is consistent with the transcript.
        self.positive = [0] * self.size
        for x in self.worlds:
            counts = tuple(((x >> (i * n)) & ((1 << n) - 1)).bit_count() for i in range(c))
            ranking = sorted(priority, key=lambda i: -counts[i])
            winner = sum(1 << i for i in ranking[:k])
            self.winners.append(winner)
            self.orbits[counts] |= 1 << x
            self.classes[winner] |= 1 << x
            for j in members(x):
                self.positive[j] |= 1 << x

        self.graph: dict[int, tuple[tuple[int, int], ...]] = {}
        self.opt = [self.size + 1] * len(self.worlds)
        self._visit(self.root)
        check(all(0 < d <= self.size for d in self.opt), "Some worlds lack certificates")
        self.unit = lcm(*set(self.opt))
        self.weight = [self.unit // d for d in self.opt]

    def depth(self, state: int) -> int:
        # Each fixed cell halves the number of possible worlds.
        return self.size + 1 - state.bit_count().bit_length()

    def _visit(self, state: int) -> None:
        if state in self.graph:
            return
        first = (state & -state).bit_length() - 1
        if state & self.classes[self.winners[first]] == state:
            # Any minimum certificate is reached on some path. A strictly
            # shorter terminal prefix would contradict its minimality.
            self.graph[state] = ()
            d = self.depth(state)
            for x in members(state):
                self.opt[x] = min(self.opt[x], d)
            return
        choices = []
        for mask in self.positive:
            yes = state & mask
            if yes and yes != state:
                choices.append((state ^ yes, yes))
        check(bool(choices), "Ambiguous full input")
        self.graph[state] = tuple(choices)
        for lo, hi in choices:
            self._visit(lo)
            self._visit(hi)

    def tree(self, measured: int) -> tuple[F, F]:
        """Optimal worst and optimal uniform-mean ratios over deterministic trees.

        These are separate optimizations. Unmeasured branches can always be
        completed by reading all remaining cells, without changing either cost.
        """
        if not 0 < measured <= self.root:
            raise ValueError("Need a nonempty subset of inputs")

        @cache
        def costs(state: int) -> tuple[int, int]:
            active = state & measured
            if not active:
                return 0, 0
            if not self.graph[state]:
                values = [self.weight[x] for x in members(active)]
                d = self.depth(state)
                return d * max(values), d * sum(values)
            worst = total = self.size * self.unit * len(self.worlds) + 1
            for lo, hi in self.graph[state]:
                wl, tl = costs(lo)
                wh, th = costs(hi)
                worst = min(worst, max(wl, wh))
                total = min(total, tl + th)
            return worst, total

        worst, total = costs(self.root)
        costs.cache_clear()
        return F(worst, self.unit), F(total, self.unit * measured.bit_count())

    def randomized_lp(self, measured: int) -> F:
        """Solve a zero-error randomized decision tree game, then certify it exactly.

        x[s,j] is the mass of random tapes reaching state s and querying j,
        conditional on any compatible input. The same mass reaches *each*
        child on inputs giving that reply. Conversely, normalizing outgoing
        mass gives a valid randomized query rule. A transcript fixes exactly
        the same possible next answers for all paths merged at a state.

        SciPy only finds a candidate. Exact rational primal and dual checks
        below reject rounding errors, infeasibility and nonoptimal answers.
        """
        from scipy.optimize import linprog
        from scipy.sparse import coo_matrix

        if not 0 < measured <= self.root:
            raise ValueError("Need a nonempty subset of inputs")
        states = {s: i for i, s in enumerate(
            s for s, edges in self.graph.items() if edges and s & measured
        )}
        rows = {x: i for i, x in enumerate(members(measured))}
        # Each action contributes one column to the flow and cost matrices.
        flow: list[tuple[int, int, int]] = []
        cost: list[tuple[int, int, int]] = []
        action = 0
        for s, parent in states.items():
            active = list(members(s & measured))
            for children in self.graph[s]:
                flow.append((parent, action, 1))
                for child in children:
                    if child in states:
                        flow.append((states[child], action, -1))
                cost.extend((rows[x], action, 1) for x in active)
                action += 1
        cost.extend((row, action, -self.opt[x]) for x, row in rows.items())

        def matrix(entries: list[tuple[int, int, int]], height: int):
            ii, jj, values = zip(*entries)
            return coo_matrix((values, (ii, jj)), shape=(height, action + 1)).tocsr()

        obj = [0] * action + [1]
        rhs = [0] * len(states)
        rhs[states[self.root]] = 1
        fit = linprog(obj, A_ub=matrix(cost, len(rows)), b_ub=[0] * len(rows),
                      A_eq=matrix(flow, len(states)), b_eq=rhs, method="highs")
        check(fit.success, f"LP failed: {fit.message}")

        def recover(vector) -> list[F]:
            return [F(float(x)).limit_denominator(10**6) if x else F(0) for x in vector]

        primal = recover(fit.x)
        y = recover(fit.eqlin.marginals)
        z = recover(fit.ineqlin.marginals)
        check(min(primal) >= 0 and max(z) <= 0, "Invalid LP signs")
        lhs = [F(0)] * len(states)
        risk = [F(0)] * len(rows)
        dual = [F(0)] * (action + 1)
        for i, j, a in flow:
            lhs[i] += a * primal[j]
            dual[j] += a * y[i]
        for i, j, a in cost:
            risk[i] += a * primal[j]
            dual[j] += a * z[i]
        check(lhs == rhs and max(risk) <= 0, "Inexact primal reconstruction")
        check(all(d <= bound for d, bound in zip(dual, obj, strict=True)),
              "Inexact dual reconstruction")
        check(primal[-1] == y[states[self.root]], "Nonzero rational duality gap")
        return primal[-1]


def audit(c: int, n: int, k: int, lp: bool) -> dict:
    game = Tables(c, n, k)
    det, _ = game.tree(game.root)
    accurate = {}
    for hint, orbit in game.orbits.items():
        # Within-column permutations transitively permute all inputs with these
        # totals. The uniform average lower-bounds any worst-case expectation.
        # Randomly permuting positions before using a mean-optimal deterministic
        # tree achieves that mean on *each* honest input, preserving zero error.
        worst, mean = game.tree(orbit)
        if lp:
            check(game.randomized_lp(orbit) == mean, f"Orbit LP mismatch at {hint}")
        accurate[hint] = (worst, mean)
    det_advice = max(pair[0] for pair in accurate.values())
    rand_advice = max(pair[1] for pair in accurate.values())
    check((det, det_advice, rand_advice) == formulas(c, n, k),
          f"Formula mismatch for C={c}, n={n}, k={k}")
    result = dict(C=c, n=n, k=k, tables=len(game.worlds), states=len(game.graph),
                  hints=len(accurate), deterministic=str(det),
                  deterministic_accurate=str(det_advice), randomized_accurate=str(rand_advice))
    if lp:
        baseline = game.randomized_lp(game.root)
        check(rand_advice <= baseline <= det, "Inconsistent value of information")
        if c == 2:
            check(baseline == F(2 * n + 1, n + 1), "Two-column baseline mismatch")
        result.update(randomized_no_advice_lp=str(baseline), verified_lps=1 + len(accurate))
    return result


def small_game_witness() -> dict:
    """An exact policy and adversarial prior, independently checkable without SciPy.

    The 3-column, 2-cell, 1-winner game separates randomization from knowing
    totals. These witnesses were found after inspecting the finite game.
    """
    game = Tables(3, 2, 1)
    orders = {"ABC": 21, "BCA": 8, "CBA": 8}
    prior = {(1, 1, 1): 33, (2, 1, 2): 2, (2, 2, 1): 2}

    @cache
    def pivotal(state: int) -> tuple[int, ...]:
        # At a nonconstant Boolean-input function some edge of its cube must
        # have different outputs. Both endpoints must match every past reply.
        return tuple(j for j in range(6) if any(
            (state >> (x ^ (1 << j))) & 1 and game.winners[x] != game.winners[x ^ (1 << j)]
            for x in members(state)))

    def reads(x: int, order: str) -> int:
        state = game.root
        wins = [0] * 3
        first_success = False
        # Each column uses positions 0 then 1, equivalent to a uniform
        # permutation for each fixed input when averaged over its orbit below.
        for d in range(7):
            if not game.graph[state]:
                return d
            priority = order if first_success and max(wins[1:]) < 2 else "ABC"
            j = min(pivotal(state), key=lambda j: (priority.index("ABC"[j // 2]), j))
            if x & (1 << j):
                if d == 0:
                    first_success = True
                wins[j // 2] += 1
                state &= game.positive[j]
            else:
                state &= ~game.positive[j]
        raise AssertionError("Policy did not terminate")

    # Upper bound at every ordered triple of scores. Within-column permutations
    # make the expected ratio identical at all tables sharing those scores.
    costs = {}
    for scores, orbit in game.orbits.items():
        total = sum(mass * F(reads(x, order), game.opt[x])
                    for order, mass in orders.items() for x in members(orbit))
        costs[scores] = total / (orbit.bit_count() * sum(orders.values()))
    upper = max(costs.values())
    tight = {s for s, v in costs.items() if v == upper}
    check(tight == set(prior), "Unexpected support of the worst case")

    # Lower bound: a query at state s incurs the *unconditional* mass of its
    # compatible tables, weighted by 1/OPT. Both child costs then add. This
    # minimizes average normalized reads over all deterministic trees, hence
    # lower-bounds the worst-case expectation of any mixture of those trees.
    weights = {}
    for scores, mass in prior.items():
        orbit = game.orbits[scores]
        for x in members(orbit):
            weights[x] = F(mass, sum(prior.values()) * orbit.bit_count() * game.opt[x])

    @cache
    def value(state: int) -> F:
        if not game.graph[state]:
            return F(0)
        charge = sum((w for x, w in weights.items() if (state >> x) & 1), F(0))
        if not charge:
            return F(0)
        return charge + min(value(lo) + value(hi) for lo, hi in game.graph[state])

    lower = value(game.root)
    check(lower == upper == F(59, 37), "Small-game witness mismatch")
    return {
        "design": {"C": 3, "n": 2, "k": 1, "priority": "ABC"},
        "scope": "No advice. Witnesses identified after solving the finite game.",
        "policy": "Shuffle positions independently within each column. First read A. "
                  "If its first bit is zero use ABC, otherwise use the sampled order. "
                  "Revert to ABC if B or C reaches two successes. Stop at unanimity. "
                  "Read the first cell in that order whose flip changes the winner "
                  "between two completions consistent with the observations.",
        "order_weights_after_first_success": orders,
        "adversary": "Draw a score triple by weight, then shuffle each column uniformly.",
        "tight_triples": [{"scores": list(s), "adversary_weight": w, "policy_ratio": str(costs[s])}
                          for s, w in prior.items()],
        "other_triples": len(costs) - len(prior),
        "maximum_over_other_triples": str(max(v for s, v in costs.items() if s not in prior)),
        "best_response_to_adversary": str(lower),
        "worst_for_policy": str(upper),
    }


def report() -> dict:
    cases = [audit(c, n, k, lp=c * n <= 6)
             for c in range(2, 10) for n in range(1, 9 // c + 1) for k in range(1, c)]
    return {
        "scope": "Finite checks only. Independent binary cells, unit costs, fixed tie priority. "
                 "Correctness for all inputs and hints. Accurate totals restrict cost only.",
        "method": "Explicit truth tables and single-cell decision trees through 9 cells. "
                  "Randomized minimax by symmetrization separately for each count vector. "
                  "Through 6 cells, flow LP per vector and without advice, with exact rational "
                  "primal and dual checks. No simulation, calibration or recorded episodes.",
        "formulas_matched": ["deterministic", "deterministic_accurate", "randomized_accurate"],
        "counts_across_designs": {key: sum(row.get(key, 0) for row in cases)
                                  for key in ("tables", "states", "hints", "verified_lps")},
        "designs": len(cases),
        "no_advice_witness": small_game_witness(),
        "cases": cases,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Regenerate the checked-in report")
    args = parser.parse_args()
    data = report()
    if args.write:
        REPORT.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    check(data == json.loads(REPORT.read_bytes()), "The checked-in report differs")
    print(data["designs"], "designs", data["counts_across_designs"])
