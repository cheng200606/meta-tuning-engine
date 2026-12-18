"""Exploratory fixed-domain bootstrap of public dev tasks, preserving all paired agents and labels."""
from random import Random
import json

from arb_audit import read_dev, REVISION
from paired_holdout import percentile

SEED = 1217
DRAWS = 20_000


def per_task(row):
    rule = sum(a != h for a, j, h in row)
    judge = sum(j != h for a, j, h in row)
    missed = sum(a == j != h for a, j, h in row)
    return rule, judge, missed, len(row)


def measures(counts):
    a, j, both, n = counts
    return {'rule_error_pct': 100*a/n, 'judge_error_pct': 100*j/n, 'hybrid_error_pct': 100*both/n,
            'rule_minus_hybrid_error_pp': 100*(a-both)/n, 'rule_minus_judge_error_pp': 100*(a-j)/n,
            'screen_recall_pct': None if not a else 100*(a-both)/a}


def analyze(dev, seed=SEED, draws=DRAWS):
    strata = [[per_task(row) for row in domain.values()] for domain in dev.values()]
    rows = [task for stratum in strata for task in stratum]
    raw = measures(list(map(sum, zip(*rows))))
    samples = {k: [] for k in raw}
    rng = Random(seed)
    for _ in range(draws):
        sample = [r for stratum in strata for r in rng.choices(stratum, k=len(stratum))]
        for metric, value in measures(list(map(sum, zip(*sample)))).items():
            if value is not None:
                samples[metric].append(value)
    for values in samples.values():
        values.sort()
    metrics = {k: {'estimate': v, 'percentile_95': [percentile(samples[k], p) for p in (.025,.975)]
                   if samples[k] else None, 'undefined': draws-len(samples[k])} for k,v in raw.items()}
    return {'draws': draws, 'seed': seed, 'unit': 'task within fixed domain',
            'tasks': len(rows), 'metrics': metrics}


if __name__ == '__main__':
    dev, meta = read_dev()
    print(json.dumps(dict(revision=REVISION, source=meta['manifest_sha256'], **analyze(dev)),indent=2))
