"""Audit published MobileJudgeBench v1.0.0 metadata. No mobile tasks or APIs run."""
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path

from certificate_cost import exact_costs
from forecast_audit import audit, ORDERS, rank

REVISION = '2170e51c79ba52d8c8d1e0e224c8f7f42b004324'
BASE = Path(__file__).parent / 'out/mobile-judge-bench'
COUNTS_SHA256 = 'a77b81d922449ee24e7fb33de187db95433839910c992efe9c74f2873602c356'


def load():
    raw = (BASE / 'CHECKSUMS_files.sha256').read_bytes()
    if hashlib.sha256(raw).hexdigest() != COUNTS_SHA256:
        raise ValueError('Untrusted download manifest')
    checksums = {s.split(maxsplit=1)[1]: s.split()[0] for s in raw.decode().splitlines() if s.strip()}

    def records(name):
        data = (BASE / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != checksums[name]:
            raise ValueError('Wrong data version ' + name)
        return list(csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline='')))

    tasks, items = records('tasks.csv'), records('annotations.csv')
    cells = {(r['benchmark'], r['task_id']): {} for r in tasks}
    if len(tasks) != len(cells) or len(tasks) != 289 or len(items) != 931:
        raise ValueError('Duplicate tasks or unrecognized data version')
    for r in items:
        d, t, i = (r[k] for k in ('benchmark','task_id','agent'))
        task = cells[d,t]
        if r['trajectory_id'] != '/'.join((d,i,t)) or i in task:
            raise ValueError('Inconsistent or duplicate release coordinates')
        if r['success'] not in ('0', '1') or int(r['n_steps']) < 0:
            raise ValueError('Unrecognized label or step count')
        task[i] = r
    return cells, items, {n: checksums[n] for n in ['tasks.csv','annotations.csv']}


def normalize(goal):
    return ''.join(goal.casefold().split())


def bucket(r):
    return (r['agent'], sum(int(r['n_steps']) > bound for bound in (5,10,20)))


def calibrate(items, domain):
    goals = {normalize(r['goal']) for r in items if r['benchmark'] == domain}
    count, success = Counter(), Counter()
    skipped = 0
    for r in items:
        if r['benchmark'] == domain:
            continue
        if normalize(r['goal']) in goals:
            skipped += 1
            continue
        count[bucket(r)] += 1
        success[bucket(r)] += int(r['success'])
    rates = {g: Fraction(success[g]+1, total+2) for g, total in count.items()}
    return rates, dict(source_labels=sum(count.values()), excluded_goal_matches=skipped, bins={
        f'{model}/{b}': [success[model,b], count[model,b]] for model,b in sorted(count)})


def contest(probs, truth, k):
    c = len(truth[0])
    wins = list(map(sum, zip(*truth)))
    reference = sorted(rank(wins, k))
    bounds = exact_costs([0]*c, list(zip(*truth)), k)
    outcomes = {}
    for name, grid in [('calibrated',probs), ('no_signal',[[0]*c for _ in truth])]:
        pred = [[int(p >= .5) for p in row] for row in grid]
        scored = list(map(sum, zip(*pred)))
        outcomes[name] = dict(successes=scored, provisional=sorted(rank(scored,k)),
            wrong=sum(x != y for a,b in zip(pred, truth) for x,y in zip(a,b)), methods={})
        for method in ORDERS:
            result = audit(grid, k, method, lambda t, i: truth[t][i])
            if list(result.retained) != reference or not bounds['minimum'] <= result.calls <= bounds['available']:
                raise ValueError('Query rule inconsistency')
            ineffective = sum(y != int(i in reference) for _, i, y in result.trace)
            extra = result.calls - bounds['minimum']
            if ineffective > extra:
                raise ValueError('Insufficient supporting evidence for the reference')
            outcomes[name]['methods'][method] = {**result.report(), 'excess':extra,
                'opposite_to_reference':ineffective, 'excess_support':extra-ineffective}
    return dict(successes=wins, retained=reference, costs=bounds, **outcomes)


def run():
    cells, items, hashes = load()
    domains = sorted({k[0] for k in cells})
    agents = sorted({r['agent'] for r in items})
    if len(domains) != 6 or len(agents) != 4:
        raise ValueError('Incorrect comparison')
    output = {}
    for d in domains:
        tasks = {t: row for (b,t), row in sorted(cells.items()) if d == b}
        missing = {t: sorted(set(agents) - set(row)) for t,row in tasks.items() if len(row) != len(agents)}
        complete = {t:row for t,row in tasks.items() if t not in missing}
        varying = [t for t,row in complete.items() if len({r['goal'] for r in row.values()}) > 1]
        rates, meta = calibrate(items,d)

        def replay(keys):
            truth = [[int(complete[t][a]['success']) for a in agents] for t in keys]
            probs = [[rates.get(bucket(complete[t][a]), Fraction(1,2)) for a in agents] for t in keys]
            return {str(k): contest(probs,truth,k) for k in (1,2)}
        output[d] = dict(tasks=len(tasks), observed=sum(len(x) for x in tasks.values()), complete=len(complete),
                         missing_agents=missing, varying_goals=varying, calibration=meta,
                         cuts=replay(list(complete)),
                         exact_goal_only=replay([t for t in complete if t not in varying]) if varying else None)
    return dict(source='WesleyWzq/MobileJudgeBench', revision=REVISION, sha256=hashes, agents=agents, domains=output)


if __name__ == '__main__':
    print(json.dumps(run(), indent=2))
