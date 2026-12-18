"""Deterministic, exact top-k queries. Unobserved labels enter ONLY via read(t, i)."""
from dataclasses import dataclass
import hashlib
import json

from certificate_cost import separators


ORDERS = ('entrant', 'leader', 'plan', 'plan_no_confidence', 'cycle', 'rows')


@dataclass(frozen=True)
class Outcome:
    retained: tuple[int, ...]
    trace: tuple[tuple[int, int, int], ...]

    @property
    def calls(self):
        return len(self.trace)

    def report(self):
        packed = json.dumps(self.trace, separators=(',', ':')).encode()
        return dict(calls=self.calls, opened=len({t for t, _, _ in self.trace}),
                    trace_sha256=hashlib.sha256(packed).hexdigest())


def rank(scores, k):
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]


def audit(probabilities, k, method, read):
    """Certify a finite contest. Rows are tasks, columns are candidates.

    The probability matrix and row/column order must be fixed before calling.
    Each read reveals exactly one previously unseen Boolean. Rows mode buys
    all labels on the same task before checking whether to stop.
    """
    if not probabilities or method not in ORDERS:
        raise ValueError('Missing probabilities or unsupported order')
    n, c = len(probabilities), len(probabilities[0])
    if not 0 < k < c or any(len(row) != c or any(not 0 <= p <= 1 for p in row) for row in probabilities):
        raise ValueError('Invalid probability matrix or k')
    hidden = [set(range(n)) for _ in range(c)]
    positive = [{t for t in range(n) if probabilities[t][i] >= 0.5} for i in range(c)]
    known = [0]*c
    trace = []
    while True:
        sizes = list(map(len, hidden))
        current = rank([x + len(g) for x, g in zip(known, positive)], k)
        other = rank([x + int(i not in current)*sizes[i] for i, x in enumerate(known)], k)
        if set(current) == set(other):
            return Outcome(tuple(sorted(current)), tuple(trace))
        # Cells predicted to tighten the relevant lower/upper bound.
        helpful = [positive[i] if i in current else hidden[i] - positive[i] for i in range(c)]
        if method in ('rows', 'cycle'):
            if method == 'rows':
                chosen = [(min(hidden[0]), i) for i in range(c)]
            else:
                chosen = [divmod(len(trace), c)]
        elif method in ('entrant', 'leader'):
            enter = [i for i in other if i not in current]
            leave = [i for i in reversed(current) if i not in other]
            order = enter+leave if method == 'entrant' else leave+enter
            i = next(i for i in order if helpful[i])
            chosen = [(min(helpful[i]), i)]
        else:
            _, _, q = min(separators(known, sizes, list(map(len, helpful)), current),
                          key=lambda x: (sum(x[2]), x[0], x[1]))

            def order_key(pair):
                t, i = pair
                p = probabilities[t][i]
                confidence = p if i in current else 1-p
                return (-confidence if method == 'plan' else 0, i, t)
            chosen = [min(((t, i) for i in range(c) if q[i] for t in helpful[i]), key=order_key)]
        for t, i in chosen:
            hidden[i].remove(t)
            positive[i].discard(t)
            value = read(t, i)
            if value not in (0, 1):
                raise ValueError('A missing verdict cannot be certified')
            known[i] += value
            trace.append((t, i, int(value)))
