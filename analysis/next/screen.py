"""R2 halving rules on one round. Column order is the public strict priority."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

if __package__:
    from ..certificate_cost import exact_costs, separators
else:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from certificate_cost import exact_costs, separators

Coord = tuple[int, int]
Matrix = tuple[tuple[int, ...], ...]
Read = Callable[[int, int], int]
CERTS = ("adverse", "scan", "cas", "cas_history", "cas_transcript", "replan", "replan_shared")
PARTIAL = ("raw", "single", "incumbent", "twice", "pivots", "full")


@dataclass(frozen=True)
class Outcome:
    kept: tuple[int, ...]
    scores: tuple[int, ...]
    reads: tuple[tuple[int, int, int, int], ...]  # candidate, task, A, H


def rank(scores):
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))


def top(scores, k):
    return tuple(sorted(rank(scores)[:k]))


def outcome(values, k, reads=()):
    score = tuple(map(sum, values))
    return Outcome(top(score, k), score, tuple(reads))


def pivotal(values, opened, k, incumbent_first=False):
    """Return all individually pivotal positions without accessing their hidden bits."""
    scores = list(map(sum, values))
    order = rank(scores)
    retained = tuple(sorted(order[:k]))
    entrant = order[k:]
    incumbent = order[:k][::-1]
    for i in (incumbent+entrant if incumbent_first else entrant+incumbent):
        # All eligible flips in a column change its score by the same amount.
        expected = int(i in retained)
        alternative = scores.copy()
        alternative[i] += 1 - 2*expected
        if top(alternative, k) != retained:
            for t, x in enumerate(values[i]):
                if x == expected and (i, t) not in opened:
                    yield i, t


def read_once(values, log, position, read):
    i, t = position
    y = read(i, t)
    if y not in (0, 1):
        raise ValueError("Missing reference verdict")
    log.append((i, t, int(values[i][t]), int(y)))
    values[i][t] = int(y)


def partial(proxy: Matrix, k: int, rule: str, read: Read):
    if rule not in PARTIAL or not 0 < k < len(proxy):
        raise ValueError("Unknown partial rule or invalid quota")
    values = [list(row) for row in proxy]
    log = []
    if rule in ("pivots", "full"):
        batch = (list(pivotal(values, set(), k)) if rule == "pivots" else
                 [(i, t) for i, row in enumerate(proxy) for t in range(len(row))])
        for pos in batch:
            read_once(values, log, pos, read)
    elif rule != "raw":
        opened = set()
        for _ in range(2 if rule == "twice" else 1):
            pos = next(pivotal(values, opened, k, rule == "incumbent"), None)
            if pos is None:
                break
            read_once(values, log, pos, read)
            opened.add(pos)
    return outcome(values, k, log)


def bounds(values, opened):
    fixed = [sum(int(y) for t, y in enumerate(col) if (i, t) in opened)
             for i, col in enumerate(values)]
    left = [sum((i, t) not in opened for t in range(len(col))) for i, col in enumerate(values)]
    return fixed, left, [f+u for f, u in zip(fixed, left)]


def certified_set(low, high, k):
    inside = top(low, k)
    worst = [v if i in inside else high[i] for i, v in enumerate(low)]
    return inside if top(worst, k) == inside else None


def adverse(values, opened, k, low, high):
    order = rank(tuple(map(sum, values)))
    current = order[:k]
    worst = [v if i in current else high[i] for i, v in enumerate(low)]
    entrants = rank(worst)[:k]
    for preferred, threshold in (([i for i in entrants if i not in current], 0),
                                 ([i for i in reversed(current) if i not in entrants], 1)):
        for i in preferred:
            for t, v in enumerate(values[i]):
                if (i, t) not in opened and v == threshold:
                    return i, t
    raise AssertionError("No adverse crossing")


def forecasts(values, opened, prior, adjust):
    # Equivalent to correcting the expected loss, expressed on success scale.
    if not adjust:
        return prior
    updates = []
    for t in range(len(values[0])):
        seen = [i for i in range(len(values)) if (i, t) in opened]
        updates.append(sum(values[i][t]-prior[i][t] for i in seen) / (1+len(seen)))
    return [[min(1., max(0., x+updates[t])) for t, x in enumerate(col)] for col in prior]


def cas_position(low, high, left, k, predictions, opened):
    """Sui & Tang, Algorithm 1, loss=1-success and ES tail size n."""
    optimistic = rank(high)
    weak = max(optimistic[:k], key=lambda i: (-low[i], i))
    col = weak if left[weak] else optimistic[k]
    return col, min((t for t in range(len(predictions[col])) if (col, t) not in opened),
                    key=lambda t: (predictions[col][t], t))


def replan(low, left, k, predictions, opened):
    unknown = [[(t, p) for t, p in enumerate(col) if (i, t) not in opened]
               for i, col in enumerate(predictions)]
    scores = [low[i]+sum(p >= .5 for _, p in col) for i, col in enumerate(unknown)]
    retained = top(scores, k)
    useful = [sum((p >= .5) == (i in retained) for _, p in col)
              for i, col in enumerate(unknown)]
    _, _, quota = min(separators(low, left, useful, retained),
                      key=lambda w: (sum(w[2]), w[0], w[1]))
    _, i, t = min((-(p if i in retained else 1-p), i, t) for i, col in enumerate(unknown)
                  for t, p in col if quota[i] and (p >= .5) == (i in retained))
    return i, t


def certify(proxy: Matrix, k: int, rule: str, read: Read, prior=None):
    """Every read is gated by the current transcript. No access to the terminal table."""
    if rule not in CERTS or not 0 < k < len(proxy) or len(set(map(len, proxy))) != 1:
        raise ValueError("Invalid rule or panel")
    values = [list(row) for row in proxy]
    if rule == "cas_transcript":
        prior = [[.5]*len(row) for row in values]
    if rule not in ("scan", "adverse") and (prior is None or len(prior) != len(values)
            or any(len(p) != len(v) or any(not 0 <= x <= 1 for x in p)
                   for p, v in zip(prior, values))):
        raise ValueError("Missing or invalid prior")
    log, opened = [], set()
    while True:
        low, left, high = bounds(values, opened)
        winners = certified_set(low, high, k)
        if winners is not None:
            decision = outcome(values, k, log)
            if decision.kept != winners:
                raise AssertionError("Certificate contradicts current completion")
            return decision
        if rule == "adverse":
            pos = adverse(values, opened, k, low, high)
        elif rule == "scan":
            pos = next((i, t) for i, row in enumerate(values)
                       for t in range(len(row)) if (i, t) not in opened)
        else:
            pred = forecasts(values, opened, prior, rule in ("cas", "cas_transcript", "replan_shared"))
            pos = (cas_position(low, high, left, k, pred, opened) if rule.startswith("cas")
                   else replan(low, left, k, pred, opened))
        if pos in opened:
            raise AssertionError("Repeated read")
        read_once(values, log, pos, read)
        opened.add(pos)


def verify_prefix(truth: Matrix, k: int, decision: Outcome):
    """Independently verify all prefixes via the weakest-insider comparison."""
    exact = top(tuple(map(sum, truth)), k)
    if decision.kept != exact:
        raise ValueError("Winner mismatch")
    known = [0]*len(truth)
    upper = list(map(len, truth))
    seen = set()
    for prefix in range(len(decision.reads)+1):
        # If any set is stable, it has to be the actual set.
        stable = all((known[i], -i) > (upper[j], -j) for i in exact
                     for j in range(len(truth)) if j not in exact)
        if stable != (prefix == len(decision.reads)):
            raise ValueError("Incorrect stopping prefix")
        if stable:
            break
        i, t, _, y = decision.reads[prefix]
        if (i, t) in seen or y != truth[i][t]:
            raise ValueError("Repeated or inconsistent verification")
        seen.add((i, t))
        known[i] += y
        upper[i] -= 1-y


def hindsight(truth: Matrix, k: int):
    return exact_costs([0]*len(truth), truth, k)
