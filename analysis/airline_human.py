"""Human validation of fixed selections in Im's airline archive, never retraining.

The fixed finite contrast is a weighted sum of binary labels, one per public
record. Repeated validation and both policies can refer to the *same* record.
All arithmetic up to the displayed percentages and square roots is exact.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import accumulate
from math import sqrt

import airline_followup


def check(ok, message):
    if not ok:
        raise ValueError(message)


def pct(num, den):
    return round(float(Fraction(100 * num, den)), 8)


def pattern(h, a, b):
    # Independent transcription of analysis_pipeline.py's three-verdict groups.
    if h == a == b:
        return 'unanimous_success' if h else 'unanimous_failure'
    return 'judge_solo_differs' if h == b else 'other_mixed'


def frame(summaries, annotations):
    """Reconstruct the airline sampling frame without any model-specific subsampling."""
    strata = defaultdict(list)
    native, human, model = {}, {}, {}
    for row in summaries:
        key = row['run_id'] + '@' + row['model']
        flags = [row[name + '_success'] for name in ('native', 'judge', 'boundary')]
        check(row['domain'] == 'airline' and key not in native and
              all(x in ('True', 'False') for x in flags), 'Malformed sampling frame')
        h, a, b = (int(x == 'True') for x in flags)
        group = 'airline|' + row['condition'] + '|' + pattern(h, a, b)
        strata[group].append(key)
        native[key], model[key] = h, row['model']
    check(len(strata) == 16 and len(native) == 1200 and len(annotations) == 60, 'Airline counts')
    metadata = {}
    for group, keys in sorted(strata.items()):
        drawn = set(keys).intersection(annotations)
        N, n = len(keys), len(drawn)
        check(n > 0, 'Empty sampled stratum')
        for key in drawn:
            row, truth = annotations[key]
            check(row['stratum'] == group and int(row['stratum_population']) == N and
                  int(row['stratum_sampled']) == n and float(row['sampling_weight']) == round(N / n, 4)
                  and row['run_id'] + '@' + row['model'] == key and truth in (0, 1),
                  'Inconsistent inclusion weight or stratum')
            human[key] = int(truth)
        metadata[group] = dict(population=N, sampled=n, weight=str(Fraction(N, n)))
    check(human.keys() == annotations.keys(), 'Unmapped A1')
    return native, human, model, strata, metadata


def extrema(weights, native, human, den):
    """Sharp ranges for at most E more discordant records and optimal width reduction."""
    known = sum(w * human[k] for k, w in weights.items() if k in human)
    missing = {k: w for k, w in weights.items() if w and k not in human}
    mixed = known + sum(w * native[k] for k, w in missing.items())
    changes = [w * (1 - 2 * native[k]) for k, w in missing.items()]
    lows = list(accumulate((min(x, 0) for x in sorted(changes)), initial=mixed))
    highs = list(accumulate((max(x, 0) for x in sorted(changes, reverse=True)), initial=mixed))
    least = known + sum(min(w, 0) for w in missing.values())
    most = known + sum(max(w, 0) for w in missing.values())
    check((lows[-1], highs[-1]) == (least, most), 'Unrestricted range')
    costs = sorted(map(abs, missing.values()), reverse=True)
    widths = list(accumulate((-x for x in costs), initial=most - least))
    check(widths[-1] == 0, 'Width identity')
    need = lambda vec, cond: next((i for i, v in enumerate(vec) if cond(v)), None)
    limits = sorted({0, 1, 2, 5, 10, 20, 50, 100, 200, len(missing)})
    return dict(known_numerator=known, mixed_numerator=mixed, mixed_pp=pct(mixed, den),
                range_numerators=[least, most], range_pp=[pct(x, den) for x in (least, most)],
                unknown_nonzero=len(missing), unknown_by_magnitude=dict(sorted(Counter(costs).items())),
                error_limits=[dict(at_most=i, low=lows[i], high=highs[i]) for i in limits if i <= len(missing)],
                first_feasible=dict(positive=need(highs, lambda x: x > 0),
                                    negative=need(lows, lambda x: x < 0),
                                    plus_5pp=need(highs, lambda x: 20*x >= den),
                                    minus_5pp=need(lows, lambda x: 20*x <= -den)),
                minimum_new_for_width_pp={str(p):need(widths, lambda x: 100*x <= p*den)
                                          for p in (10, 5, 1, 0)})

def design(weights, native, human, strata, den, bounds):
    """Two conditional design estimators. Keep n and N at full-stratum sizes."""
    total_h = sum(w * native[k] for k, w in weights.items())
    direct, residual, vmax = Fraction(), Fraction(total_h), Fraction()
    visited = set()
    for keys in strata.values():
        drawn = [k for k in keys if k in human]
        N, n = len(keys), len(drawn)
        check(0 < n <= N and not visited.intersection(keys) and len(set(keys)) == N, 'Sampling frame')
        visited.update(keys)
        scale = Fraction(N, n)
        direct += scale * sum(weights.get(k, 0) * human[k] for k in drawn)
        residual += scale * sum(weights.get(k, 0) * (human[k] - native[k]) for k in drawn)
        if N > n:
            vmax += Fraction(N * (N - n), n * (N - 1)) * sum(weights.get(k, 0)**2 for k in keys)
    check(visited >= weights.keys() and visited >= human.keys(), 'Sample and estimand must be in frame')
    radius = sqrt(20 * float(vmax))

    def describe(x):
        a, b = max(bounds[0], float(x) - radius), min(bounds[1], float(x) + radius)
        return dict(estimated_total=str(x), pp=pct(x, den),
                    intersected_95_pp=None if a > b else [round(100 * t / den, 8) for t in (a, b)])

    return dict(upper_variance_total=str(vmax), conservative_radius_pp=round(100 * radius / den, 8),
                direct=describe(direct), difference=describe(residual))


def audit(left, right, native, human, strata):
    """Each arm is a Counter of validation coordinates, not a set of tasks."""
    den = sum(left.values())
    check(den == sum(right.values()) > 0 and all(type(v) is int and v > 0 for v in
          [*left.values(), *right.values()]), 'Unbalanced or invalid occurrences')
    keys = left.keys() | right.keys()
    check(native.keys() >= keys and native.keys() >= human.keys() and
          all(v in (0, 1) for v in [*native.values(), *human.values()]), 'Incomplete or nonbinary labels')
    w = {key:left[key] - right[key] for key in keys if left[key] != right[key]}
    seen = w.keys() & human.keys()
    bounds = extrema(w, native, human, den)
    for flag, expected in zip((False, True), bounds['range_numerators'], strict=True):
        fill = {k:human.get(k, int((w.get(k, 0) > 0) == flag)) for k in keys}
        scores = [sum(fill[k] * n for k, n in arm.items()) for arm in (left, right)]
        check(scores[0] - scores[1] == expected, 'Extremum not attained')
    counts = [sum(native[k] * n for k, n in arm.items()) for arm in (left, right)]
    check(sum(w.values()) == 0 and counts[0] - counts[1] == sum(v*native[k] for k, v in w.items()),
          'Aggregation or cancellation failed')
    return dict(pairs=den, native_counts=counts, native_pp=pct(counts[0] - counts[1], den),
                distinct_arms=[len(left), len(right)], union=len(keys), cancelled=len(keys)-len(w),
                nonzero=len(w), mass=sum(map(abs, w.values())), coefficients=dict(sorted(Counter(w.values()).items())),
                sampled_union=len(keys & human.keys()), sampled_nonzero=len(seen),
                sampled_mass=sum(abs(w[k]) for k in seen),
                discordant_nonzero=sum(human[k] != native[k] for k in seen),
                bounds=bounds, design=design(w, native, human, strata, den, bounds['range_numerators']))


def validate(primary, folds, triples, models, candidates, human_frame):
    native, human, by_model, strata, info = human_frame
    steps = ('review', 'rerun')
    occurrences = {s:Counter() for s in steps}
    report = {}
    for i, name in enumerate(models):
        arms = []
        for step in steps:
            wins = primary['selections'][step]
            arm = Counter()
            for f, ids in enumerate(folds):
                for j, (_, _, c) in enumerate(triples):
                    gate = candidates[wins[f][i][j]]
                    for task in ids:
                        key = f'TB-airline-{task}-{gate}-R{c+1}@{name}'
                        check(by_model[key] == name, 'Mixed model')
                        arm[key] += 1
            occurrences[step].update(arm)
            arms.append(arm)
        result = audit(*arms, native, human, strata)
        check(result['pairs'] == 300 and result['native_counts'] ==
              [primary['methods'][s]['by_model'][name] for s in steps], 'Per-model score mismatch')
        result['sampled_in_model'] = sum(by_model[k] == name for k in human)
        report[name] = result
    all_rows = audit(*(occurrences[s] for s in steps), native, human, strata)
    check(all_rows['pairs'] == 600 and all_rows['native_counts'] ==
          [primary['methods'][s]['successes'] for s in steps], 'Overall score mismatch')
    return dict(strata=info, pooled=all_rows, by_model=report,
                followup=airline_followup.design(all_rows['bounds'], all_rows['pairs']))
