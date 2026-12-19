"""Compare active query orders for the same exact first-place certificate on ARB dev."""
from collections import Counter
from functools import lru_cache
import hashlib
import json
import math

import numpy as np

from active_selection import EPSILONS, TOL_BITS, acquisition, binary_table
from shared_audit import (JUDGES, REVISION, exact_distribution, full_problem,
                          minimum_cover, read_panels, shared_order)

SEED = 2026121901
DRAWS = 512
SIMPLE = ('id', 'split', 'boundary')
METHODS = SIMPLE + tuple(f'ms_{e}' for e in EPSILONS) + ('coda_code', 'coda_eq')


def digest(rows):
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def engine(votes, method, grid_multiplier=1):
    """Return a replay oracle. It knows all votes, no references before read()."""
    votes = binary_table(votes)
    h = votes.shape[1]
    rows = votes.tolist()
    useful = tuple(t for t, row in enumerate(rows) if len(set(row)) > 1)
    initial = sum(1 << t for t in useful)
    different = [[sum(1 << t for t in useful if rows[t][i] != rows[t][j])
                  for j in range(h)] for i in range(h)]
    split = [abs(2*sum(row)-h) for row in rows]
    entropy = None if method in SIMPLE else acquisition(votes, method, grid_multiplier=grid_multiplier)

    @lru_cache(maxsize=16384)
    def choices(pending, counts):
        points = [counts[4*i] + counts[4*i+3] for i in range(h)]
        first = max(range(h), key=points.__getitem__)
        # Each unqueried disagreement can lower first's lead against j by one.
        open_pairs = [j for j in range(h) if j != first and points[first] - points[j]
                      < (different[first][j] & pending).bit_count() + int(first > j)]
        if not open_pairs:
            return first, 0
        if method == 'id':
            return first, pending
        eligible = [t for t in useful if (pending >> t) & 1]
        if method == 'split':
            cost = split
        elif method == 'boundary':
            cost = {t: -sum(rows[t][first] != rows[t][j] for j in open_pairs) for t in eligible}
        else:
            cost = entropy(counts)
            if not np.isfinite(cost).all():
                raise ValueError('Nonfinite acquisition costs')
        best = min(cost[t] for t in eligible)
        return first, sum(1 << t for t in eligible if cost[t] <= best + TOL_BITS)

    def replay(order, read):
        if len(order) != len(useful) or set(order) != set(useful):
            raise ValueError('Priority must permute all nonunanimous items')
        observations = [0] * (4*h)
        pending = initial
        trace = []
        while True:
            first, options = choices(pending, tuple(observations))
            if not options:
                return first, trace
            t = next(t for t in order if (options >> t) & 1)
            y = read(t)
            if y not in (0, 1):
                raise ValueError('Missing human reference')
            trace.append(t)
            pending ^= 1 << t
            for i, vote in enumerate(rows[t]):
                observations[4*i + 2*int(y) + vote] += 1

    return replay


def describe(xs):
    n = len(xs)
    mean = sum(xs)/n
    mc_se = math.sqrt(sum((x-mean)**2 for x in xs)/(n*(n-1)))
    return dict(mean=mean, mc_se=round(mc_se, 8), low=min(xs), high=max(xs),
                histogram={str(i): v for i, v in sorted(Counter(xs).items())})


def paired(a, b):
    delta = [x-y for x, y in zip(a, b, strict=True)]
    return dict(**describe(delta), fewer=sum(x < 0 for x in delta), equal=delta.count(0),
                more=sum(x > 0 for x in delta))


def compare(units, rng, draws=DRAWS):
    votes, truth = zip(*units)
    scores, target, useful, support, quota, _, _ = full_problem(votes, truth, 1)
    optimum = minimum_cover(support, quota)
    random = exact_distribution(support, quota)
    if random['minimum'] != optimum:
        raise ValueError('Inconsistent hindsight and counting results')
    evidence = {t: col for t, col in zip(useful, support.T, strict=True)}
    orders = [rng.permutation(useful).tolist() for _ in range(draws)]

    def validated(policy, order):
        winner, trace = policy(order, truth.__getitem__)
        if ([winner] != target or len(set(trace)) != len(trace) or
                not set(trace) <= set(useful) or len(trace) < optimum):
            raise ValueError('Wrong champion or invalid read set')
        # Independent, retrospective quota test. Check both ends of the last step.
        before = sum((evidence[t] for t in trace[:-1]), start=np.zeros_like(quota))
        if trace:
            if np.all(before >= quota) or np.any(before + evidence[trace[-1]] < quota):
                raise ValueError('Not the first certifying prefix')
        elif quota.any():
            raise ValueError('Uncertified empty prefix')
        return trace

    out, n = {}, {}
    for method in METHODS:
        policy = engine(votes, method)
        trace = validated(policy, useful)
        if method in SIMPLE and shared_order(votes, 1, method, truth.__getitem__)[1] != trace:
            raise ValueError('Different prefix from previous study')
        all_traces = [validated(policy, order) for order in orders]
        n[method] = [len(ts) for ts in all_traces]
        result = dict(fixed=len(trace), trace_sha256=digest(trace),
                      randomized=describe(n[method]), traces_sha256=digest(all_traces))
        if method.startswith('coda_'):
            twice = validated(engine(votes, method, grid_multiplier=2), useful)
            result['double_grid'] = dict(fixed=len(twice), matches=twice == trace, trace_sha256=digest(twice))
        out[method] = result
    return dict(trajectories=len(units), disagreements=len(useful), scores=scores, winner=target[0],
                minimum=optimum, uniform=random['fraction'], order_sha256=digest(orders),
                methods=out, boundary_minus={m: paired(n['boundary'], n[m]) for m in METHODS if m != 'boundary'})


def run():
    blocks, meta = read_panels()
    rows = [r for units in blocks.values() for r in units]
    if len(rows) != 147 or len(JUDGES) != 10 or len(blocks) != 4:
        raise ValueError('Unexpected public development panels')
    rng = np.random.Generator(np.random.PCG64(SEED))
    return dict(revision=REVISION, manifests=[m['manifest_sha256'] for m in meta], judges=JUDGES,
                seed=SEED, draws=DRAWS, tie_tolerance_bits=TOL_BITS, pooled=compare(rows, rng),
                domains={d: compare(blocks[d], rng) for d in sorted(blocks)})


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, allow_nan=False))
