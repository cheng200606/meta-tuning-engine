"""Exploratory leave-one-task-out and exact tie/ordering sensitivity on public dev votes."""
from collections import Counter
from itertools import permutations
import json
from random import Random
from statistics import mean
from arb_audit import read_dev, top, decide, REVISION


def choices(rows):
    columns = list(zip(*rows))
    labels = [[sum(x[i] for x in column) for column in columns] for i in range(3)]
    methods = dict(zip(('rule', 'judge', 'human'), labels))
    methods['hybrid'] = [sum(h if j != a else a for a, j, h in column) for column in columns]
    return {key: top(value, 1)[0] for key, value in methods.items()}


def leave_one(rows):
    results = {}
    for i, held in enumerate(rows):
        train = rows[:i] + rows[i+1:]
        winners = choices(train)
        for method, selected in winners.items():
            summary = results.setdefault(method, dict(winners=Counter(), matches=0, successes=0, wins_vs_rule=0, losses_vs_rule=0))
            summary['winners'][selected] += 1
            summary['matches'] += selected == winners['human']
            score = held[selected][2]
            summary['successes'] += score
            baseline = held[winners['rule']][2]
            summary['wins_vs_rule'] += score > baseline
            summary['losses_vs_rule'] += score < baseline
    return results


def sensitivity(rows, rng, repetitions):
    queries = {name: [] for name in ['entrant','incumbent','dispute_entrant','dispute_incumbent']}
    for order in permutations(range(3)):
        data = [[row[i] for i in order] for row in rows]
        winner = choices(data)['human']
        for _ in range(repetitions):
            rng.shuffle(data)
            for name, values in queries.items():
                selected, n = decide(data, 1, True, name.endswith('incumbent'), name.startswith('dispute'))
                if selected != [winner]:
                    raise ValueError('Wrong winner')
                values.append(n)
    return {key: dict(mean=mean(ns), low=min(ns), high=max(ns), permutations=len(ns)) for key, ns in queries.items()}


if __name__ == '__main__':
    rng = Random(1729)
    dev, metadata = read_dev()
    report = {}
    for name, grid in dev.items():
        rows = list(grid.values())
        report[name] = dict(tasks=len(rows), folds=leave_one(rows), order=sensitivity(rows, rng, 200))
    print(json.dumps(dict(revision=REVISION, seed=1729, source=metadata['manifest_sha256'], domains=report), indent=2))
