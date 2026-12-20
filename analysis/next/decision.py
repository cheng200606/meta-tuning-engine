"""R2 two-credit policy. Does not read files, execute plans or call providers.

A cell has four binary variables (A0, H0, A1, H1). A0 is always visible.
All policy inputs are explicit. Only 'observe' can reveal a hidden outcome.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from math import fsum, isfinite
from typing import Callable, Iterable, NamedTuple

BITS = tuple(product(range(2), repeat=4))
H0, A1, H1 = 1, 2, 3
NAMES = ("A0", "H0", "A1", "H1")
EPS = 1e-12
Distribution = tuple[float, ...]
Action = tuple[int, int]  # variable, flattened candidate-major cell index
Context = tuple[str, str, int, str]  # base, family, harder, configuration


def normalize(values: Iterable[float]) -> Distribution:
    x = tuple(values)
    if len(x) != 16 or any(v < 0 or not isfinite(v) for v in x) or not (total := fsum(x)):
        raise ValueError("Expected 16 nonnegative masses with positive sum")
    return tuple(v / total for v in x)


def independent_runs(p: Distribution) -> Distribution:
    """Ablation. Preserve both single-execution (proxy, reference) margins."""
    left = [fsum(p[4*i:4*i+4]) for i in range(4)]
    right = [fsum(p[i::4]) for i in range(4)]
    return normalize(a*b for a in left for b in right)


def fit(pairs: Iterable[tuple[Context, tuple[int, ...]]], mode="joint"):
    """Empirical shrinkage from calibration *pairs*, not twice as many iid rows."""
    if mode not in ("joint", "pooled", "independent"):
        raise ValueError("Unknown prior")
    strata = defaultdict(lambda: [0.5] * 16)
    styles = defaultdict(lambda: [0.] * 16)
    for key, bits in pairs:
        if len(key) != 4 or len(bits) != 4 or not all(b in (0, 1) for b in bits):
            raise ValueError("Nonbinary or incomplete calibration pair")
        for order in (bits, bits[2:] + bits[:2]):
            i = BITS.index(tuple(order))
            strata[key[:3]][i] += .5
            styles[key][i] += .5
    if not styles:
        raise ValueError("No calibration data")
    tables = {}
    for key, counts in styles.items():
        group = normalize(strata[key[:3]])
        pmf = normalize(c + 24*g for c, g in zip(counts, group, strict=True))
        tables[key] = (group if mode == "pooled" else
                       independent_runs(pmf) if mode == "independent" else pmf)
    return tables


class Cell(NamedTuple):
    prior: Distribution
    # -1 is hidden; no hidden verdict is stored in the planning state.
    seen: tuple[int, int, int, int]

    def reveal(self, var: int, value: int) -> Cell:
        if var not in (H0, A1, H1) or self.seen[var] >= 0 or value not in (0, 1):
            raise ValueError("Invalid observation")
        if var == H1 and self.seen[A1] < 0:
            raise ValueError("Cannot review an unavailable rerun")
        s = self.seen
        return Cell(self.prior, s[:var] + (int(value),) + s[var+1:])


def initial(prior: Distribution, a0: int) -> Cell:
    if a0 not in (0, 1):
        raise ValueError("Missing A0")
    return Cell(prior, (int(a0), -1, -1, -1))


@lru_cache(maxsize=32768)
def posterior(cell: Cell, target: str) -> tuple[float, tuple[float, ...]]:
    if target not in ("both", "first"):
        raise ValueError("Unknown target")
    mass = [(b, p) for b, p in zip(BITS, cell.prior, strict=True)
            if p and all(x < 0 or x == y for x, y in zip(cell.seen, b, strict=True))]
    den = fsum(p for b, p in mass)
    if not den:
        raise ValueError("Observed a zero-probability event")
    p1 = tuple(fsum(p for b, p in mass if b[i]) / den for i in range(4))
    mean = p1[H0] if target == "first" else (p1[H0] + p1[H1]) / 2
    return mean, p1


class Branch(NamedTuple):
    prob: float
    bit: int
    cell: Cell
    delta: float


@lru_cache(maxsize=32768)
def effects(cell: Cell, var: int, target: str) -> tuple[Branch, ...]:
    mean, probabilities = posterior(cell, target)
    p = probabilities[var]
    out = []
    for bit, prob in enumerate((1-p, p)):
        if prob > 0:
            child = cell.reveal(var, bit)
            out.append(Branch(prob, bit, child, posterior(child, target)[0] - mean))
    return tuple(out)


def gain(margin: float, p: float, contrast: float) -> float:
    """One binary observation. Contrast = E[Y|X=1] - E[Y|X=0]."""
    if not 0 <= p <= 1:
        raise ValueError("Probability outside [0,1]")
    return (p*max(0., margin + (1-p)*contrast)
            + (1-p)*max(0., margin - p*contrast) - max(0., margin))


def margins(scores: tuple[float, ...], keep: int):
    # With all other scores fixed, only the kth of the other columns matters.
    order = sorted(range(len(scores)), key=lambda j: -scores[j])
    inside = set(order[:keep])
    return tuple(v - scores[order[keep if j in inside else keep-1]]
                 for j, v in enumerate(scores))


@dataclass(frozen=True)
class Rule:
    review: int = 1
    rerun: int = 1
    mode: str = "adaptive"
    target: str = "both"

    def __post_init__(self):
        if (self.mode not in ("adaptive", "review", "rerun", "greedy", "fixed", "none")
                or self.target not in ("both", "first")
                or self.review not in (1, 2) or self.rerun not in (1, 2)):
            raise ValueError("Unsupported two-credit rule")

    def price(self, action: Action) -> int:
        return self.rerun if action[0] == A1 else self.review

    def candidates(self, cells: tuple[Cell, ...], left: int):
        if not left or self.mode == "none":
            return
        for v in (H0, A1, H1):
            if ((self.mode == "review" and v != H0) or
                    (self.mode == "rerun" and v != A1) or self.price((v, 0)) > left):
                continue
            for i, c in enumerate(cells):
                if c.seen[v] < 0 and (v != H1 or c.seen[A1] >= 0):
                    yield v, i


def replace(xs, i, x):
    return xs[:i] + (x,) + xs[i+1:]


def column_scores(cells: tuple[Cell, ...], width: int, target: str):
    if width <= 0 or len(cells) % width:
        raise ValueError("Bad panel shape")
    return tuple(fsum(posterior(c, target)[0] for c in cells[i:i+width])
                 for i in range(0, len(cells), width))


def increment(cell: Cell, var: int, target: str, margin: float):
    """Equivalent to gain(), including when an outcome has zero probability."""
    return sum(b.prob*max(margin+b.delta, 0.) for b in effects(cell, var, target)) - max(margin, 0.)


class Choice(NamedTuple):
    action: Action | None = None
    gain: float = 0.
    immediate: float = 0.
    second: Action | None = None  # only a fixed plan can prescribe this before the first read


def choose(cells: tuple[Cell, ...], width: int, keep: int, rule: Rule, left=2) -> Choice:
    """Exact 0/1/2-credit Bellman comparison, or a named ablation.

    The second search needs only one-step increments. For a fixed sequence,
    maximize *after* averaging the second action over the first outcome.
    """
    scores = column_scores(cells, width, rule.target)
    if not 0 < keep < len(scores) or left not in (0, 1, 2):
        raise ValueError("Invalid quota or budget")
    d = margins(scores, keep)
    best, value = Choice(), 0.
    for act in rule.candidates(cells, left):
        v, i = act
        j = i // width
        immediate = increment(cells[i], v, rule.target, d[j])
        total = immediate
        fixed = None
        price = rule.price(act)
        if left > price and rule.mode != "greedy":
            averages: dict[Action, float] = {}
            for prob, _, child, delta in effects(cells[i], v, rule.target):
                new = replace(cells, i, child)
                gaps = margins(replace(scores, j, scores[j]+delta), keep)
                branch_best = 0.
                for act2 in rule.candidates(new, left-price):
                    u, m = act2
                    plus = increment(new[m], u, rule.target, gaps[m // width])
                    if rule.mode == "fixed":
                        averages[act2] = averages.get(act2, 0.) + prob*plus
                    else:
                        branch_best = max(plus, branch_best)
                total += prob*branch_best
            extra = 0.
            for act2, plus in averages.items():
                if plus > extra + EPS:
                    fixed, extra = act2, plus
            total += extra
        objective = total / price if rule.mode == "greedy" else total
        if objective <= EPS:
            continue
        better = objective > value + EPS
        if abs(objective - value) <= EPS:
            if rule.mode == "fixed":
                # Iteration already follows the prescribed lexicographic order.
                better = best.second is not None and fixed is None
            else:
                better = immediate > best.immediate + EPS
        if better:
            best, value = Choice(act, total, immediate, fixed), objective
    return best


def play(cells: tuple[Cell, ...], width: int, keep: int, rule: Rule,
         observe: Callable[[int, int], int]):
    """One round. Selection can access exactly one physical outcome per charged action."""
    log, left, pending = [], 2, None
    while left:
        if log and rule.mode == "fixed":
            if pending is None:
                break
            v, i = pending
            d = margins(column_scores(cells, width, rule.target), keep)
            plus = increment(cells[i], v, rule.target, d[i // width])
            decision = Choice(pending, plus, plus)
        else:
            decision = choose(cells, width, keep, rule, left)
        if decision.action is None:
            break
        if decision.action not in rule.candidates(cells, left):
            raise AssertionError("Infeasible action")
        v, i = decision.action
        price = rule.price(decision.action)
        pending = decision.second
        p = posterior(cells[i], rule.target)[1][v]
        observed = observe(i, v)
        cells = replace(cells, i, cells[i].reveal(v, observed))
        left -= price
        log.append(dict(cell=i, action=NAMES[v], value=int(observed), price=price,
                        p1=round(p, 12), immediate=round(decision.immediate, 12),
                        planned_gain=round(decision.gain, 12)))
    scores = [round(x, 12) for x in column_scores(cells, width, rule.target)]
    kept = sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:keep]
    return sorted(kept), scores, log
