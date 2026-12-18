"""Post-hoc internal task splits on v1.1. No access to M3 or Retail evaluation tasks."""
import json
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'experiments/2026-11-19-m1-g0-full'


def load():
    config = json.loads((DATA / 'config.snapshot.json').read_bytes())
    bases = [b['id'] for b in config['bases']]
    configs, tasks = config['configs'], config['tasks']
    grid = {}
    for line in (DATA / 'episodes.jsonl').read_bytes().splitlines():
        row = json.loads(line)
        key = tuple(row[k] for k in ('base', 'config_id', 'task_id', 'seed'))
        if key in grid or (type(row['success']) is not bool and row['success'] != 'infra_error'):
            raise ValueError(key)
        grid[key] = row['success']
    if set(grid) != set(product(bases, configs, tasks, (0, 1))) or len(grid) != 648:
        raise ValueError('Incomplete task grid')
    return bases, sorted(configs), tasks, grid


def folds(tasks):
    groups = [[t for t in tasks if t.split('-')[1] == k] for k in ('tool', 'reas', 'code')]
    if list(map(len, groups)) != [4, 4, 4]:
        raise ValueError('Unexpected strata')
    for val in product(*groups):
        yield [t for t in tasks if t not in val], val


def evaluate(bases, configs, tasks, grid):
    results = defaultdict(lambda: defaultdict(list))
    wins = defaultdict(Counter)
    for train, val in folds(tasks):
        for seed in (0, 1):
            first, second = ({(b, c): sum(grid[b, c, t, s] for t in train)
                              for b in bases for c in configs} for s in (seed, 1-seed))
            pooled = min(configs, key=lambda c: -sum(first[b, c] for b in bases))
            for b in bases:
                score = {c: sum(grid[b, c, t, s] for t in val for s in (0, 1)) / 6 for c in configs}
                ranked = sorted(configs, key=lambda c: -first[b, c])

                def select(extra=(), pool=configs):
                    # Doubled counts preserve exact ties. Each training task has equal weight.
                    return min(pool, key=lambda c: -(first[b, c] + (second if c in extra else first)[b, c]))

                choices = {
                    'fixed': 'concise-p3-roff', 'per_base': ranked[0], 'shared': pooled,
                    'repeat_top2': select(ranked[:2]), 'repeat_all': select(configs),
                    'prompt_only': select(pool=[c for c in configs if '-p3-' in c]),
                    'cap_only': select(pool=[c for c in configs if c.startswith('concise-')]),
                }
                for method, c in choices.items():
                    results[method][b].append(score[c])
                results['uniform'][b].append(mean(score.values()))
                results['random_pair'][b].append(mean(score[select(pair)] for pair in combinations(configs, 2)))
                results['diagnostic_oracle'][b].append(max(score.values()))
                wins[b][ranked[0]] += 1
    out = {}
    for method, by_base in results.items():
        out[method] = {b: mean(values) for b, values in by_base.items()}
        out[method]['macro'] = mean(out[method].values())
    return {'scores': out, 'first_choices': dict(wins)}


def main():
    bases, configs, tasks, grid = load()
    missing = sorted(k for k, value in grid.items() if value == 'infra_error')
    if len(missing) != 2:
        raise ValueError('Unexpected missingness')
    scenarios = {}
    for bits in product((0, 1), repeat=len(missing)):
        scenarios[''.join(map(str, bits))] = evaluate(bases, configs, tasks, grid | dict(zip(missing, bits)))
    print(json.dumps({'missing': missing, 'scenarios': scenarios}, indent=2))


if __name__ == '__main__':
    main()
