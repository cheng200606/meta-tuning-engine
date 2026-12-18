"""Replay public development votes only. No model calls or benchmark environments."""
from collections import Counter, defaultdict
from itertools import permutations
from certificate_cost import exact_costs, risk_audit
import csv
import hashlib
import json
from pathlib import Path
import re

DATA = Path(__file__).resolve().parent / 'out/arb'
REVISION = 'b6d17e646009d6cb63d5dd7be78807b680693f61'
MODELS = sorted(['GenericAgent-anthropic_claude-3.7-sonnet', 'GenericAgent-gpt-4o-2024-11-20',
                 'GenericAgent-Qwen_Qwen2.5-VL-72B-Instruct'])
HUMAN = {'Successful': 1, 'Unsuccessful': 0, 'Unsure': None}


def norm(t):
    return t.replace('.improved', '').replace('.resized', '')


def read_dev(alternate=False, impute=None, judge_id='gpt-4o-mini'):
    tree = {line.split('\t')[1]: line.split()[2] for line in (DATA / 'tree.txt').read_text().splitlines()}
    seen = {}

    def read(name):
        raw = (DATA / name.removeprefix('data/')).read_bytes()
        oid = hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest()
        if tree[name] != oid:
            raise ValueError('Blob mismatch: ' + name)
        seen[name] = oid
        return raw

    def rows(name):
        return csv.DictReader(read('data/' + name + '.csv').decode('utf-8-sig').splitlines())

    dev = {r['task_id']: r['benchmark'].split('_')[0] for r in rows('splits') if r['split'] == 'dev'}
    annotations = defaultdict(list)
    for r in rows('annotations'):
        if norm(r['task_id']) in dev and r['model_name'] in MODELS:
            annotations[norm(r['task_id']), r['model_name']].append(r)
    grids = defaultdict(dict)
    omissions = []
    secondary = Counter()
    for tid, domain in sorted(dev.items()):
        task = []
        for m in MODELS:
            records = annotations[tid, m]
            if not records or (HUMAN[records[0]['trajectory_success']] is None and impute is None):
                omissions.append([tid, m, 'absent or unsure'])
                continue
            main = records[0]
            human = HUMAN[main['trajectory_success']]
            if human is None:
                human = impute
            if alternate and HUMAN[records[-1]['trajectory_success']] is not None:
                human = HUMAN[records[-1]['trajectory_success']]
            for r in records[1:]:
                other = HUMAN[r['trajectory_success']]
                secondary['unsure' if other is None else 'match' if other == human else 'conflict'] += 1
            if main['benchmark'] != domain:
                raise ValueError(tid)
            paths = [f"judgments/{domain}/{m}/{j}/{main['task_id']}.json" for j in ('functional', judge_id)]
            if not all(p in tree for p in paths):
                omissions.append([tid, m, 'missing judge file upstream'])
                continue
            rule, judge = [json.loads(read(p)) for p in paths]
            if any(x['agent'] != m or x['benchmark'] != domain for x in (rule, judge)):
                raise ValueError(tid)
            info = rule['trajectory_info']
            if rule['judge'] != 'functional' or judge['judge'] != judge_id:
                raise ValueError('Wrong judge identifier')
            if info['summary_info']['cum_reward'] != judge['trajectory_info']['summary_info']['cum_reward']:
                raise ValueError('Different functional outcomes')
            auto = int(info['summary_info']['cum_reward'] > 0.5)
            choices = (judge.get('response') or {}).get('choices') or []
            text = choices[0]['message']['content'] if choices else ''
            vote = re.findall(r'<success>\s*(successful|unsuccessful)\s*</success>', text or '', re.I)
            if len(vote) != 1:
                omissions.append([tid, m, 'missing or ambiguous second vote'])
                continue
            task.append((auto, int(vote[0].lower() == 'successful'), human))
        if len(task) == len(MODELS):
            grids[domain][tid] = task
    return grids, dict(dev_counts=Counter(dev.values()), secondary=secondary, omissions=omissions,
                       blobs=len(seen), manifest_sha256=hashlib.sha256(json.dumps(seen, sort_keys=True).encode()).hexdigest())


def top(scores, k):
    return sorted(range(len(scores)), key=lambda i: (-scores[i], i))[:k]


def decide(tasks, k, all_open=False, leader=False, prioritize=False):
    size = len(tasks[0])
    counts = [sum(row[i][0] for row in tasks) for i in range(size)]
    pending = [[(a, h) for row in tasks for a, j, h in [row[i]] if all_open or a != j] for i in range(size)]
    if all_open and prioritize:
        for i in range(size):
            pending[i] = [(a, h) for a, j, h in sorted((r[i] for r in tasks), key=lambda x: x[0] == x[1])]
    calls = 0
    while True:
        kept = top(counts, k)
        adverse = [v + sum(int(i not in kept) - a for a, _ in pending[i]) for i, v in enumerate(counts)]
        alternative = top(adverse, k)
        enter = [i for i in alternative if i not in kept]
        leave = [i for i in reversed(kept) if i not in alternative]
        if not enter:
            return sorted(kept), calls
        for i in (leave + enter if leader else enter + leave):
            pos = next((p for p, (a, _) in enumerate(pending[i]) if a != int(i not in kept)), None)
            if pos is not None:
                auto, truth = pending[i].pop(pos)
                counts[i] += truth - auto
                calls += 1
                break
        else:
            raise ValueError('No witness')


def summarize(tasks):
    if not tasks:
        raise ValueError('Empty cohort')
    triples = [triple for row in tasks for triple in row]
    stats = Counter()
    for a, j, h in triples:
        stats['votes'] += 1
        stats['dispute'] += a != j
        stats['rule_error'] += a != h
        stats['judge_error'] += j != h
        stats['shared_error'] += a == j != h
        stats['shared_fp'] += a == j != h and a == 1
        stats['shared_fn'] += a == j != h and a == 0
    raw, judge, human = [[sum(row[i][v] for row in tasks) for i in range(len(tasks[0]))] for v in range(3)]
    hybrid = [sum(h if a != j else a for a, j, h in column) for column in zip(*tasks)]
    methods = dict(rule=raw, judge=judge, hybrid=hybrid, human=human)
    results = {}
    for k in (1, 2):
        groups = {key: sorted(top(scores, k)) for key, scores in methods.items()}
        calls = {}
        for all_open, target in [(False, 'hybrid'), (True, 'human')]:
            for leader in [False, True]:
                chosen, n = decide(tasks, k, all_open, leader)
                if chosen != groups[target]:
                    raise ValueError('Unstable retention')
                calls[target + ('_leader' if leader else '_entrant')] = n
        agree = [[a for a, j, h in column if a == j] for column in zip(*tasks)]
        disputed = [[h for a, j, h in column if a != j] for column in zip(*tasks)]
        costs = dict(hybrid=exact_costs(list(map(sum, agree)), disputed, k),
                     human=exact_costs([0]*len(raw), [[h for a, j, h in col] for col in zip(*tasks)], k))
        for name in costs:
            if not costs[name]['minimum'] <= calls[name + '_entrant'] <= costs[name]['available']:
                raise ValueError('Query count outside bounds')
        orders = {name: sum(
            set(sorted(order, key=lambda i: -scores[i])[:k]) == set(sorted(order, key=lambda i: -human[i])[:k])
            for order in permutations(range(len(raw)))) for name, scores in methods.items()}
        results[str(k)] = dict(groups=groups, queries=calls, costs=costs, tie_order_matches=orders,
            risk_audit=risk_audit(hybrid, agree, k),
            human_loss={key: sum(human[i] for i in groups['human']) - sum(human[i] for i in idx)
                        for key, idx in groups.items()})
    return dict(tasks=len(tasks), counts=stats, successes=methods, cuts=results)


if __name__ == '__main__':
    grids, metadata = read_dev()
    sensitivity = {}
    for name, alt, bit in [('secondary', True, None), ('unsure0', False, 0), ('unsure1', False, 1)]:
        g, _ = read_dev(alt, bit)
        sensitivity[name] = {d: summarize(list(rows.values()))['successes'] for d, rows in g.items()}
    print(json.dumps(dict(sensitivity=sensitivity, revision=REVISION, models=MODELS, **metadata,
                         domains={d: summarize(list(g.values())) for d, g in grids.items()}), indent=2))
