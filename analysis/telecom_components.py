"""Post hoc single-criterion ablations. Each nonprimary criterion is removed in turn."""
from collections import Counter
from itertools import permutations
import json

import numpy as np

from telecom_replay import (BASES, BLOBS, MODES, POLICIES, REV, ROOT, SOURCE, TASK_HASH, TRIALS,
                            checked_blob, counts, digest, evaluate, filename, intent, load, verify)

RULES = ('assert_internet_speed','assert_data_refueling_amount','assert_no_overdue_bill',
         'transfer_to_human_agents')


def requirement_names(criteria):
    items = [x['func_name'] for x in criteria['env_assertions'][1:]]
    if 'ACTION' in criteria['reward_basis']:
        items.extend(x['name'] for x in criteria['actions'])
    verify(len(items)==len(set(items)) and set(items)<=set(RULES),'Unrecognized or repeated secondary check')
    return tuple(sorted(items))


def failures(row,criteria,proxy,joint):
    # This set partitions only positive first checks that fail the joint rule.
    if not proxy:
        verify(not joint,'Joint pass with failed primary requirement')
        return ()
    r = row['reward_info']
    bad = [v['env_assertion']['func_name'] for v in r['env_assertions'][1:] if not v['met']]
    if 'ACTION' in criteria['reward_basis']:
        bad.extend(v['action']['name'] for v in r['action_checks'] if not v['action_match'])
    verify(bool(bad)==(not joint) and set(bad)<=set(requirement_names(criteria)),'Failed component mismatch')
    return tuple(sorted(bad))


def compare(tasks,proxy,reference,prefer):
    """Independent trial replay, keeping pairs ordered and validation tasks disjoint."""
    summary = {m:Counter() for m in ('full_once','ablated_once','ablated_twice','full_twice')}
    for held in sorted(set(map(intent,tasks))):
        train = [i for i,t in enumerate(tasks) if intent(t)!=held]
        test = [i for i,t in enumerate(tasks) if intent(t)==held]
        for b in range(2):
            ref,light = [z[train,b].sum(axis=0) for z in (reference,proxy)]
            panel = reference[test,b].sum(axis=0)
            for a,r in permutations(range(4),2):
                validation = panel.sum(axis=1)-panel[:,a]-panel[:,r]
                options = [ref[:,a],light[:,a],light[:,a]+light[:,r],ref[:,a]+ref[:,r]]
                picks = [int(score[1]+prefer>score[0]) for score in options]
                for bucket,w in zip(summary.values(),picks,strict=True):
                    bucket.update(workflow=w,disagree_review=int(w!=picks[0]),earned=int(validation[w]),
                                  possible=2*len(test))
    for row in summary.values():
        row['success_pct']=round(100*row['earned']/row['possible'],8)
    baseline = summary['full_once']
    diff = baseline['earned']-summary['ablated_twice']['earned']
    return dict(methods=summary,review_minus_rerun_pp=round(100*diff/baseline['possible'],8))


def report(tasks,data,requirements,omissions,bad):
    groups = {'rule_set':{},'has_action':{}}
    for axis,fields in [('rule_set',['+'.join(x) or 'none' for x in requirements]),
                        ('has_action',[str(RULES[-1] in x) for x in requirements])]:
        for key in sorted(set(fields)):
            rows = [i for i,x in enumerate(fields) if x==key]
            groups[axis][key] = dict(tasks=len(rows),**counts(data[rows]))
    distribution = Counter('+'.join(key) for failures in bad for key in failures)
    joint = data[...,1]
    variants = {}
    for rule in RULES:
        applies = [i for i,x in enumerate(requirements) if rule in x]
        candidate = omissions[rule]
        verify(np.all(joint<=candidate) and np.all(candidate<=data[...,0]),'Non-nested rule')
        affected = candidate!=joint
        breakdown = {}
        for b,base in enumerate(BASES):
            for p,policy in enumerate(POLICIES):
                breakdown[base+'/'+policy] = dict(changed=int(affected[:,b,p].sum()),eligible=4*len(applies),
                                                  records=len(tasks)*4)
        variants[rule] = dict(changed=int(affected.sum()),eligible=16*len(applies),
                              by_model_policy=breakdown,
                              selection={k:compare(tasks,candidate,joint,i)
                                         for i,k in enumerate(('original','workflow'))})
    changes = int(np.count_nonzero(data[...,0]!=joint))
    single = sum(v['changed'] for v in variants.values())
    verify(sum(distribution.values())==changes and
           changes-single==sum(v for k,v in distribution.items() if '+' in k),'Component accounting')
    return dict(**groups,failed_sets=dict(sorted(distribution.items())),all_changed=changes,
                isolated=single,multiple=changes-single,omissions=variants)


def run():
    tasks,_,grid,capped,runs = load()
    blank = np.full(grid.shape[:-1],-1,dtype=np.int16)
    omitted = {name:blank.copy() for name in RULES}
    bad = [[[] for _ in tasks] for _ in MODES]
    for (b,p,m),blob in BLOBS.items():
        name = filename(b,p,m)
        path = SOURCE/name
        if not path.is_file():
            path = ROOT/'telecom-public'/name
        raw = json.loads(checked_blob(path,blob))
        specs = {t['id']:t for t in raw['tasks']}
        verify(digest(specs)==TASK_HASH,'Task definitions changed')
        requirements = [requirement_names(specs[t]['evaluation_criteria']) for t in tasks]
        for row in raw['simulations']:
            t = tasks.index(row['task_id'])
            trial = row['trial']
            idx = (m,t,b,p,trial)
            criteria = specs[tasks[t]]['evaluation_criteria']
            a,h,_ = evaluate(row,criteria)
            verify(row['seed']==TRIALS[trial] and tuple(grid[idx])==(a,h), 'Proxy/reference mismatch')
            missing = failures(row,criteria,a,h)
            if missing:
                bad[m][t].append(missing)
            for item in RULES:
                # A failed primary check or a cap remains final under all four interventions.
                omitted[item][idx] = int(h or missing==(item,))
    panels = {}
    for i,mode in enumerate(MODES):
        panels[mode] = {}
        for case,keep in [('all',list(range(len(tasks)))),('complete',[x for x in range(len(tasks)) if x not in capped])]:
            panels[mode][case] = report([tasks[t] for t in keep],grid[i,keep],[requirements[t] for t in keep],
                                       {name:arr[i,keep] for name,arr in omitted.items()},[bad[i][t] for t in keep])
    return dict(revision=REV,source_files_sha256=digest(runs),excluded_task_count=len(capped),panels=panels)


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
