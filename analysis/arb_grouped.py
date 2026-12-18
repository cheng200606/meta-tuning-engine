"""Compare shared task openings and independent label charges on the same public development cohort."""
from collections import Counter
from fractions import Fraction
from math import comb
import json
from arb_audit import decide, read_dev, top, REVISION
from certificate_cost import exact_costs

PRICES = (0, 1, 3, 10)


def quotas(n, wins, k):
    """All feasible minimal useful label counts for an integer separator."""
    high = top(wins, k)
    for w in high:
        for z in range(wins[w] + 1):
            need = tuple(z + int(i > w) if i in high else n - z + int(i < w) for i in range(len(wins)))
            if all(x <= (wins[i] if i in high else n-wins[i]) for i, x in enumerate(need)):
                yield need


def hindsight(truth, k):
    n, c = len(truth), len(truth[0])
    if not 0 < k < c or any(len(row) != c or any(x not in (0, 1) for x in row) for row in truth):
        raise ValueError('Bad task label array')
    wins = list(map(sum, zip(*truth)))
    target = set(top(wins, k))
    # Counts of subsets by number of task openings and revealed useful labels for each candidate.
    states = Counter({(0, (0,)*c): 1})
    for row in truth:
        gain = tuple(int(y == int(i in target)) for i, y in enumerate(row))
        expanded = states.copy()
        for (r, vector), multiplicity in states.items():
            expanded[r+1, tuple(x+y for x, y in zip(vector, gain))] += multiplicity
        states = expanded
    count = [0]*(n+1)
    minimum_rows = {}
    for (r, v), mass in states.items():
        low = min((v[i], -i) for i in target)
        high = max((n-v[i], -i) for i in range(c) if i not in target)
        if low > high:
            count[r] += mass
        minimum_rows[v] = min(r, minimum_rows.get(v, n+1))
    first = next(i for i, mass in enumerate(count) if mass)
    mean = sum(1 - Fraction(count[i], comb(n, i)) for i in range(n))
    points = set()
    for need in quotas(n, wins, k):
        openings = min(cost for v, cost in minimum_rows.items() if all(x >= y for x, y in zip(v, need)))
        points.add((openings, sum(need)))
    if min(r for r, _ in points) != first:
        raise ValueError('Task bounds differ')
    minimum_labels = min(labels for _, labels in points)
    if minimum_labels != exact_costs([0]*c, list(zip(*truth)), k)['minimum']:
        raise ValueError('Label bounds differ')
    frontier = sorted([v for v in points if not any(x != v and x[0] <= v[0] and x[1] <= v[1] for x in points)])
    return dict(min_tasks=first, uniform_tasks=float(mean), uniform_tasks_fraction=str(mean),
                frontier_tasks_labels=frontier,
                mixed_optimum={str(p): min(p*r + l for r, l in points) for p in PRICES})


def replay(rows, k, method):
    n, c = len(rows), len(rows[0])
    unresolved = {(t, i) for t in range(n) for i in range(c)}
    scores = [sum(row[i][0] for row in rows) for i in range(c)]
    opened = set()
    while True:
        current = top(scores, k)
        worst = scores.copy()
        for t, i in unresolved:
            worst[i] += int(i not in current) - rows[t][i][0]
        other = top(worst, k)
        border = [i for i in other if i not in current] + [i for i in reversed(current) if i not in other]
        if not border:
            break
        if method in ('individual', 'reuse', 'reuse_dispute'):
            pairs = [(t, i) for i in border for t in range(n)
                     if (t, i) in unresolved and rows[t][i][0] == int(i in current)]
            if method != 'individual':
                def reuse_key(pair):
                    t, i = pair
                    auto, judge, _ = rows[t][i]
                    return (t not in opened, method == 'reuse_dispute' and auto == judge)
                pairs.sort(key=reuse_key)
            queries = [pairs[0]]
        else:
            def priority(t):
                if method == 'by_id':
                    return 0
                if method == 'disagreement':
                    return sum(a != j for a, j, _ in rows[t])
                if method == 'boundary':
                    return sum(rows[t][i][0] == int(i in current) for i in border)
                raise ValueError('Unknown method')
            task = max((t for t in range(n) if t not in opened), key=priority)
            queries = [(task, i) for i in range(c)]
        for t, i in queries:
            opened.add(t)
            unresolved.remove((t, i))
            a, _, h = rows[t][i]
            scores[i] += h - a
    reference = top([sum(row[i][2] for row in rows) for i in range(c)], k)
    if set(current) != set(reference):
        raise ValueError('Premature certification')
    reads = n*c-len(unresolved)
    if method == 'individual' and reads != decide(rows, k, True)[1]:
        raise ValueError('Inconsistent single-label replay')
    return dict(tasks=len(opened), labels=reads, costs={str(p): p*len(opened)+reads for p in PRICES})


def main():
    dev, meta = read_dev()
    domains = {}
    for name, tasks in dev.items():
        rows = list(tasks.values())
        truth = [[h for a, j, h in row] for row in rows]
        domains[name] = {k: dict(oracle=hindsight(truth,k), policies={
            method: replay(rows,k,method) for method in ('individual','by_id','disagreement','boundary','reuse','reuse_dispute')
        }) for k in (1, 2)}
    print(json.dumps(dict(revision=REVISION, manifest_sha256=meta['manifest_sha256'], domains=domains), indent=2))


if __name__ == '__main__':
    main()
