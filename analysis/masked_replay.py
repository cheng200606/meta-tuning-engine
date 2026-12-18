"""Controlled missing-label experiment. Never treats a second seed as an adjudication."""
from collections import Counter
from itertools import product
import json

from g0_crossfit import folds, load


def best(scores):
    return max(range(len(scores)), key=scores.__getitem__)


def policy(known, answers, budget, incumbent_first=False):
    # One unresolved bit per configuration, pessimistic initial score and lexical tie break.
    scores = list(known)
    open_ids = set(range(len(scores)))
    used = []
    while len(used) < budget:
        incumbent = best(scores)
        challenger = best([s + int(i in open_ids and i != incumbent) for i, s in enumerate(scores)])
        if challenger == incumbent:
            break
        query = incumbent if incumbent_first and incumbent in open_ids else challenger
        scores[query] += answers[query]
        open_ids.remove(query)
        used.append(query)
    return best(scores), used


def evaluate(bases, configs, tasks, grid):
    summary = {}
    for b in bases:
        counts = Counter()
        totals = {}
        for train, val in folds(tasks):
            test = [sum(grid[b, c, t, s] for t in val for s in (0, 1)) for c in configs]
            for s in (0, 1):
                full = [sum(grid[b, c, t, s] for t in train) for c in configs]
                reference = best(full)
                for t in train:
                    counts['cases'] += 1
                    original, repeat = ([grid[b, c, t, seed] for c in configs] for seed in (s, 1-s))
                    known = [y - a for y, a in zip(full, original)]
                    counts['different_bits'] += sum(x != y for x, y in zip(original, repeat))
                    selections = {'none': (best(known), []), 'full': (reference, list(range(len(configs))))}
                    for label, values in [('reveal', original), ('rerun', repeat)]:
                        for cap in (1, 2, 3, 9):
                            selections[f'{label}_{cap}'] = policy(known, values, cap)
                            selections[f'leader_{label}_{cap}'] = policy(known, values, cap, True)
                    if any(selections[k][0] != reference for k in ('reveal_9', 'leader_reveal_9')):
                        raise ValueError('Certification failed')
                    for key, (chosen, used) in selections.items():
                        row = totals.setdefault(key, Counter(mismatch=0, queries=0, successes=0, better=0, worse=0))
                        row['mismatch'] += int(chosen != reference)
                        row['queries'] += len(used)
                        row['successes'] += test[chosen]
                        row['better'] += int(test[chosen] > test[reference])
                        row['worse'] += int(test[chosen] < test[reference])
        summary[b] = {**counts, 'policies': totals}
    return summary


if __name__ == '__main__':
    bases, configs, tasks, grid = load()
    missing = sorted(k for k, value in grid.items() if value == 'infra_error')
    if len(missing) != 2:
        raise ValueError('Unexpected missingness')
    results = {''.join(map(str, bits)): evaluate(bases, configs, tasks, grid | dict(zip(missing, bits)))
               for bits in product((0, 1), repeat=2)}
    print(json.dumps({'missing': missing, 'scenarios': results}, indent=2))
