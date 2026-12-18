"""Secondary analyses after seeing the primary MobileJudgeBench metadata replay."""
from collections import Counter
from fractions import Fraction
from itertools import permutations
import json

from forecast_audit import audit, rank
from mobile_audit import load, normalize, bucket, calibrate, REVISION

METHODS = ('entrant', 'leader', 'plan_no_confidence', 'plan')


def costs(rows, agents, probs, k):
    truth = [[int(row[a]['success']) for a in agents] for row in rows]
    target = sorted(rank([sum(c) for c in zip(*truth)], k))
    counts = {}
    for method in METHODS:
        result = audit(probs, k, method, lambda t, i: truth[t][i])
        if target != list(result.retained):
            raise ValueError('Early stop for ' + method)
        counts[method] = result.calls
    return counts


def from_source(source, rows, agents, goals, use_length):
    key = bucket if use_length else lambda r: r['agent']
    n, s = Counter(), Counter()
    for row in source:
        for r in row.values():
            if normalize(r['goal']) not in goals:
                n[key(r)] += 1
                s[key(r)] += int(r['success'])
    return [[Fraction(1+s[key(row[a])], 2+n[key(row[a])]) for a in agents] for row in rows]


def run():
    cells, items, hashes = load()
    agents = sorted({r['agent'] for r in items})
    domains = sorted({d for d,t in cells})
    goals = {d: {normalize(x['goal']) for x in items if x['benchmark']==d} for d in domains}
    data = {d:[v for (b,t),v in sorted(cells.items()) if d == b and set(v) == set(agents)] for d in domains}
    rates = {d:calibrate(items,d)[0] for d in domains}
    by_anchor, by_order = {}, {}
    for k in (1,2):
        by_anchor[k] = {}
        for anchor in domains:
            paid = len(data[anchor])*len(agents)
            row = dict(calibration=paid)
            for length, feature in [(False,'agent'), (True,'agent_steps')]:
                tallies = Counter({method:paid for method in METHODS})
                for d in domains:
                    if d != anchor:
                        probs = from_source(data[anchor], data[d], agents, goals[d], length)
                        tallies.update(costs(data[d],agents,probs,k))
                row[feature] = tallies
            by_anchor[k][anchor] = row
        orders = []
        for perm in permutations(range(len(agents))):
            order = [agents[i] for i in perm]
            tallies = Counter()
            for d in domains:
                probs = [[rates[d].get(bucket(row[a]),Fraction(1,2)) for a in order] for row in data[d]]
                tallies.update(costs(data[d],order,probs,k))
            orders.append(dict(order=perm,costs=tallies))
        by_order[k] = orders
    return dict(revision=REVISION, sha256=hashes, agents=agents, by_anchor=by_anchor, by_order=by_order)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
