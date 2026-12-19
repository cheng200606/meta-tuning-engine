"""Placebo permutations of forecast locations in two fully labeled public panels.

Query plans use only votes and observed labels. All regimes call the same policy.
See docs/paper/count-advice-plan.md. No held-out project task is opened.
"""
from fractions import Fraction
import hashlib
import json
import math

import numpy as np

import airline_replay as air
import mobile_audit as mobile
from certificate_cost import exact_costs
from count_advice import count_plan
from forecast_audit import audit

SEED = 2026121902
DRAWS = 512
REGIMES = ('rows', 'columns', 'ties', 'rows_ties', 'columns_ties')


def need(condition, message):
    if not condition:
        raise ValueError(message)


def quotas(lower, upper, predicted, inside, columns):
    """Batched equivalent of min(separators(...), key=(cost,z,w)).

    With pivot w, write a_i=lower_i-1[i>w] for insiders, and
    a_i=upper_i+1[i<w] for outsiders. Sum of quotas is
    sum(max(z-a_i,0)) - (#outsiders)*z + sum(a_j for outsiders).
    Its leftmost unconstrained minimum is the (#outsiders)-th order statistic.
    Restrict to the interval where the pivot and all supplies are feasible.
    """
    batch, c = lower.shape
    k = columns.shape[1]
    ids = np.arange(c)
    rows = np.arange(batch)
    sentinel = np.iinfo(np.int64).max
    best = np.full(batch, sentinel)
    required = np.zeros_like(lower)
    for w in columns.T:
        above = ids > w[:, None]
        before = ids < w[:, None]
        cut = np.where(inside, lower-above, upper+before)
        hi = np.where(inside, predicted-above, sentinel).min(axis=1)
        lo = np.maximum(lower[rows, w], np.where(inside, 0, predicted+before).max(axis=1))
        z = np.clip(np.partition(cut, c-k-1, axis=1)[:, c-k-1], lo, hi)
        q = np.maximum(0, np.where(inside, z[:, None]-cut, cut-z[:, None]))
        key = (q.sum(axis=1) * (int(upper.max()) + 1) + z) * c + w
        use = (lo <= hi) & (key < best)
        required[use] = q[use]
        best[use] = key[use]
    need(np.all(best < sentinel), 'Missing feasible separator')
    return required


def permutation_panels(probs, rng, draws):
    """Integer confidence ranks preserve exact rational order; no float ties."""
    need(bool(probs) and type(draws) is int and draws >= 2, 'Expected a panel and two or more permutations')
    n, c = len(probs), len(probs[0])
    need(n and c >= 2 and all(len(r) == c and all(0 <= p <= 1 for p in r) for r in probs),
         'Invalid probability matrix')
    levels = sorted({max(p, 1-p) for r in probs for p in r})
    encoding = {v: j+1 for j, v in enumerate(levels)}
    base = np.array([[encoding[max(p, 1-p)]*(1 if p >= .5 else -1) for p in r] for r in probs])
    forecasts = np.repeat(base.T[None, :, :], 1+3*draws, axis=0)
    priority = np.broadcast_to(np.arange(n), (1+3*draws, n)).copy()
    for j in range(draws):
        forecasts[1+j] = base[rng.permutation(n)].T
        for i in range(c):
            forecasts[1+draws+j, i] = base[rng.permutation(n), i]
        # Permutation gives a fixed row ordering, common across columns for ties.
        priority[1+2*draws+j] = rng.permutation(n)
    need(np.all(np.sort(forecasts, axis=2) == np.sort(base.T, axis=1)), 'Column values changed')
    # The extension consumes no extra random numbers. The same tie order is
    # paired with unaltered predictions, common-row and separate-column shuffles.
    forecasts = np.concatenate([forecasts, forecasts[1:1+2*draws]])
    tie_order = priority[1+2*draws:]
    priority = np.concatenate([priority, tie_order, tie_order])
    return forecasts, priority, levels


def replay(forecasts, priority, k, read):
    """Vectorize replicas but only ask for each selected cell at each step."""
    draws, c, n = forecasts.shape
    need(0 < k < c and not np.any(forecasts == 0) and priority.shape == (draws, n) and
         np.all(np.sort(priority, axis=1) == np.arange(n)), 'Invalid batch')
    ordered = np.take_along_axis(forecasts, priority[:, None, :], axis=2)
    # Two queues per column. Insiders use positive forecasts, outsiders negative ones.
    queues = np.stack([np.take_along_axis(priority[:, None, :],
                      np.argsort(sign*ordered, axis=2, kind='stable'), axis=2) for sign in (1, -1)])
    seen = np.zeros((2, draws, c), dtype=int)
    positive = (forecasts > 0).sum(axis=2)
    lower = np.zeros((draws, c), dtype=int)
    trace = np.full((draws, c*n), -1, dtype=np.int32)
    final = np.full((draws, k), -1, dtype=int)
    active = np.arange(draws)
    idx = np.arange(c)
    for step in range(c*n+1):
        rows = np.arange(len(active))
        low = lower[active]
        high = low + n - seen[:, active].sum(axis=0)
        pred = low + positive[active] - seen[1, active]
        top = np.argsort(-pred, axis=1, kind='stable')[:, :k]
        inside = np.zeros_like(low, dtype=bool)
        inside[rows[:, None], top] = True
        bottom = np.where(inside, low*c-idx, c*n+1).min(axis=1)
        outside = np.where(inside, -c-1, high*c-idx).max(axis=1)
        done = bottom > outside
        final[active[done]] = np.sort(top[done], axis=1)
        if done.all():
            return final, trace
        keep = ~done
        active = active[keep]
        inside = inside[keep]
        q = quotas(low[keep], high[keep], pred[keep], inside, top[keep])
        batch = active[:, None]
        direction = inside.astype(int)
        size = seen[direction, batch, idx]
        task = queues[direction, batch, idx, np.minimum(n-1, size)]
        strength = forecasts[batch, idx, task] * (2*direction-1)
        need(not np.any((q > 0) & ((strength <= 0) | (size >= n))), 'Queue ran out')
        strength[q == 0] = 0
        i = strength.argmax(axis=1)
        rows = np.arange(len(active))
        need(np.all(strength[rows, i] > 0), 'No query planned')
        t = task[rows, i]
        val = read(t, i)
        need(val.shape == t.shape and np.all((val == 0) | (val == 1)), 'Invalid reference')
        trace[active, step] = t*c + i
        lower[active, i] += val
        seen[direction[rows, i], active, i] += 1
    raise AssertionError('Unresolved full table')


def validate_scalar(forecasts, priority, levels, truth, k, trace, indices):
    """Compare whole query sequences to the original scalar implementation."""
    c = truth.shape[1]
    for j in indices:
        perm = priority[j].tolist()
        def decode(v):
            p = levels[abs(v)-1]
            return p if v > 0 else 1-p
        scores = [[decode(forecasts[j, i, t]) for i in range(c)] for t in perm]
        lexical = audit(scores, k, 'plan', lambda t, i: int(truth[perm[t], i]))
        target = [perm[t]*c+i for t, i, _ in lexical.trace]
        need(target == trace[j, :len(target)].tolist() and np.all(trace[j, len(target):] == -1),
             'Different policy from scalar replay')


def describe(draws, original):
    n = len(draws)
    total, square = sum(draws), sum(x*x for x in draws)
    return dict(n=n, total=total, square=square, low=min(draws), high=max(draws),
                mean=total/n, minus_original=total/n-original,
                mc_se=round(math.sqrt((n*square-total**2)/(n*n*(n-1))), 8),
                cheaper=sum(x < original for x in draws), same=draws.count(original),
                costlier=sum(x > original for x in draws))


def metrics(draws, fixed):
    stats = {name: describe(draws[name], fixed) for name in REGIMES}
    for m in ('rows', 'columns'):
        diff = [a-b for a, b in zip(draws[m+'_ties'], draws['ties'], strict=True)]
        delta = describe(diff, 0)
        del delta['minus_original']
        stats[m+'_paired'] = delta
    return stats


def one_case(truth, panels, k, draws=DRAWS):
    matrix = np.asarray(truth)
    n, c = matrix.shape
    need(np.all((matrix == 0) | (matrix == 1)), 'Non-binary table')
    forecasts, priority, levels = panels
    winners, trace = replay(forecasts, priority, k, lambda t, i: matrix[t, i])
    need(len(trace) == 1+len(REGIMES)*draws, 'Draw count')
    check_ids = [0]+[i*draws+j for i in range(len(REGIMES)) for j in (1, draws)]
    validate_scalar(forecasts, priority, levels, matrix, k, trace, check_ids)
    true_counts = matrix.sum(axis=0).tolist()
    reference = count_plan(true_counts, k, n)
    expected = reference.expected_if_correct(n)
    bounds = exact_costs([0]*c, list(zip(*truth)), k)
    need(np.all(winners == reference.winners) and bounds['minimum'] == reference.minimum_if_correct
         and bounds['minimum'] <= expected <= c*n, 'Wrong reference or cost')
    lengths = (trace >= 0).sum(axis=1)
    ordered = np.sort(trace, axis=1)
    need(np.all(lengths >= bounds['minimum']) and np.all((np.diff(ordered, axis=1) > 0)
         | (ordered[:, 1:] == -1)), 'Invalid or duplicate query')
    # Verify every terminal prefix and its predecessor independently via the
    # known actual winners and sign-support counts. No truth enters acquisition.
    evaluations = matrix.ravel()[trace]
    supporting = (evaluations == np.isin(trace % c, reference.winners)) & (trace >= 0)
    counts = np.stack([(supporting & (trace % c == i)).sum(axis=1) for i in range(c)], axis=1)
    def stable(hits):
        left = [hits[:, i]*c-i for i in reference.winners]
        right = [(n-hits[:, i])*c-i for i in range(c) if i not in reference.winners]
        return np.min(left, axis=0) > np.max(right, axis=0)
    need(stable(counts).all(), 'Uncertified set')
    last = trace[np.arange(len(lengths)), lengths-1]
    need(supporting[np.arange(len(lengths)), lengths-1].all(), 'Unnecessary last cell')
    counts[np.arange(len(lengths)), last % c] -= 1
    need(not stable(counts).any(), 'Late stopping')
    fixed = int(lengths[0])
    observed = {name: lengths[1+i*draws:1+(i+1)*draws].tolist() for i, name in enumerate(REGIMES)}
    return dict(n=n, c=c, k=k, available=c*n, true_counts=true_counts, retained=list(reference.winners),
                predicted_counts=(forecasts[0] > 0).sum(axis=1).tolist(),
                minimum=bounds['minimum'], uniform=bounds['uniform_fraction'],
                ideal_count_only=str(expected), quota=list(reference.quota), original=fixed,
                trace_sha256=hashlib.sha256(trace[:1+3*draws].astype('<i4').tobytes()).hexdigest(),
                crossed_trace_sha256=hashlib.sha256(trace[1+3*draws:].astype('<i4').tobytes()).hexdigest(),
                permutations=metrics(observed, fixed)), observed


def summarize(items):
    reports, draws = zip(*items)
    total = {key: sum(r[key] for r in reports) for key in ('available', 'minimum', 'original')}
    exact = {key: str(sum(Fraction(r[key]) for r in reports)) for key in ('uniform', 'ideal_count_only')}
    sums = {m: [sum(x) for x in zip(*(r[m] for r in draws), strict=True)] for m in REGIMES}
    return dict(panels=len(items), **total, **exact, permutations=metrics(sums, total['original']))


def mobile_cases(rng):
    cells, items, hashes = mobile.load()
    agents = sorted({r['agent'] for r in items})
    groups = {1: [], 2: []}
    for domain in sorted({b for b, t in cells}):
        full = [row for (b, t), row in sorted(cells.items()) if b == domain and len(row) == len(agents)]
        rates, _ = mobile.calibrate(items, domain)
        probs = [[rates.get(mobile.bucket(row[a]), Fraction(1, 2)) for a in agents] for row in full]
        truth = [[int(row[a]['success']) for a in agents] for row in full]
        panels = permutation_panels(probs, rng, DRAWS)
        for k in groups:
            report, draws = one_case(truth, panels, k)
            groups[k].append((dict(domain=domain, **report), draws))
    return dict(revision=mobile.REVISION, sha256=hashes, agents=agents, cuts={
        str(k): dict(total=summarize(g), panels=[s for s, _ in g]) for k, g in groups.items()})


def airline_cases(rng):
    panel, _ = air.load()
    folds = air.split()
    groups = []
    for i, name in enumerate(air.MODELS):
        for f in range(5):
            first, second, _ = air.folds_for(folds, f)
            for a in range(3):
                col = list(range(4))
                for stage, (tasks, k) in enumerate([(first, 2), (second, 1)], 1):
                    p, y = [panel[m][i, col, a][:, tasks].T.tolist() for m in ('A', 'H')]
                    report, draws = one_case(y, permutation_panels(p, rng, DRAWS), k)
                    record = dict(model=name, fold=f, trial=a+1, stage=stage, columns=col, **report)
                    col = [col[j] for j in report['retained']]
                    groups.append((record, draws))
    return dict(sha256=air.CHECK, total=summarize(groups),
                by_stage={str(j): summarize([g for g in groups if g[0]['stage'] == j]) for j in [1, 2]},
                by_model={m: summarize([g for g in groups if g[0]['model'] == m]) for m in air.MODELS},
                panels=[s for s, _ in groups])


def run():
    rng = np.random.Generator(np.random.PCG64(SEED))
    return dict(seed=SEED, draws=DRAWS, mobile=mobile_cases(rng), airline=airline_cases(rng))


if __name__ == '__main__':
    print(json.dumps(run(), indent=2, allow_nan=False))
