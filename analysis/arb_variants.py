"""Exploratory judge substitution and full-review query ordering, public dev only."""
import json
from arb_audit import read_dev, decide, summarize, REVISION

JUDGES = ['gpt-4o-mini'] + [
    model + '-' + mode for model in ('claude-3.7-sonnet', 'gpt-4o', 'gpt-4o-mini', 'qwen-2.5-vl')
    for mode in ('noscreen', 'noaxtree')
] + ['llama-3.3-70b-noscreen']


def experiment(grid):
    rows = list(grid.values())
    result = summarize(rows)
    for key, cut in result['cuts'].items():
        for leader in [False, True]:
            chosen, n = decide(rows, int(key), True, leader, True)
            if chosen != cut['groups']['human']:
                raise ValueError('Inconsistent expert replay')
            cut['queries']['prioritized_' + ('leader' if leader else 'entrant')] = n
    return result


def main():
    data = {}
    for j in JUDGES:
        grids, metadata = read_dev(judge_id=j)
        data[j] = dict(grids=grids, metadata=metadata)
    domains = sorted(data[JUDGES[0]]['grids'])
    common = {d: set.intersection(*(set(r['grids'][d]) for r in data.values())) for d in domains}
    for r in data.values():
        grids = r.pop('grids')
        r['domains'] = {d: experiment({t: grids[d][t] for t in sorted(common[d])}) for d in domains}
        r['not_shared'] = {d: sorted(set(grids[d]) - common[d]) for d in domains}
    print(json.dumps(dict(revision=REVISION, common={k: len(v) for k, v in common.items()}, judges=data), indent=2))


if __name__ == '__main__':
    main()
