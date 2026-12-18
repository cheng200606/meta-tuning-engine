"""Review vs rerun on pinned 2025 Telecom archives. No API or retail data access."""
from collections import Counter
from hashlib import sha1, sha256
from itertools import combinations, permutations, product
import json
from math import prod
from pathlib import Path
import numpy as np

from certificate_cost import exact_costs

ROOT = Path(__file__).resolve().parent / 'out'
SOURCE = ROOT / 'tau2-bench-v2.0.0/data/tau2/results/final'
REV = '989d3285ae669e49503324bdb9981bf14fccedeb'
RUN_COMMIT = 'f125e68a2cdc6161f11a4c611413ea4a0918edac'
TASK_HASH = '6b4f3342994822c70f2b0dba3a5c06a768f552edadfefc335e2715d0964ce3ed'
USER_HASH = 'f814e3108ea8740d979bff62545759738582c8d00cdd371c1b25b89cb2110fc9'
TRIALS = (626729,373753,361454,1567)
BASES = ('gpt-4.1-2025-04-14','o4-mini-2025-04-16')
POLICIES = ('telecom','telecom-workflow')
MODES = ('default','op')
BLOBS = {
    (0,0,0):'bce33ce98057cb58d22815d328396d41bf9ef1ba',
    (0,0,1):'9f1d32c27e551cdd601950990eb8f5d828489da8',
    (0,1,0):'8d04499576a660637f15dfbaf90e90106da6c014',
    (0,1,1):'ca729ab0e575fb4a85ddbebab49762407017a801',
    (1,0,0):'17d091253fb096b00dfa62a1e8858cdbdae1e007',
    (1,0,1):'491fe17d71a2dd511071d80f8c5dce74f2ed28ee',
    (1,1,0):'502833b9fac89307a5d2d151bf4377b0cb215082',
    (1,1,1):'16bf36840afd8bd3bea253124c93991bc2513090',
}
FIRST = {'mms_issue':'assert_can_send_mms','mobile_data_issue':'assert_mobile_data_status',
         'service_issue':'assert_service_status'}
ORDERS = tuple(permutations(range(4),2))
SEED = 20261218
DRAWS = 10000


def verify(ok, why):
    if not ok:
        raise ValueError(why)


def digest(data):
    return sha256(json.dumps(data,sort_keys=True).encode()).hexdigest()


def filename(b,p,m):
    return f'{BASES[b]}_{POLICIES[p]}_{MODES[m]}_{BASES[0]}_4trials.json'


def checked_blob(path, identity):
    raw = path.read_bytes()
    for data in (raw, raw.replace(b'\r\n',b'\n')):
        if sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()==identity:
            return data
    raise ValueError('Published data changed: '+path.name)


def intent(tid):
    return tid.split(']')[0].lstrip('[')


def evaluate(row,criteria):
    """Return primary proxy, archive reference and count of remaining requirements."""
    entry = row['reward_info']
    basis = criteria['reward_basis']
    requests = criteria['env_assertions']
    verify(requests[0]['func_name']==FIRST[intent(row['task_id'])], 'Wrong primary goal')
    extra = len(requests)-1 + (len(criteria['actions']) if 'ACTION' in basis else 0)
    actual = entry['reward_breakdown']
    if row['termination_reason']=='max_steps':
        verify(not actual and entry['reward']==0 and not entry['env_assertions'], 'Unexplained cap')
        return 0,0,extra
    verify(row['termination_reason']=='user_stop' and set(actual)==set(basis)
           and entry['reward_basis']==basis, 'Unexplained termination or reward')
    env = entry['env_assertions']
    verify([v['env_assertion'] for v in env]==requests and
           all(v['met'] in (0,1) and v['met']==v['reward'] for v in env), 'Assertion mismatch')
    details = {'ENV_ASSERTION':prod(v['reward'] for v in env)}
    if 'ACTION' in basis:
        actions = entry['action_checks']
        verify([v['action'] for v in actions]==criteria['actions'] and
               all(v['action_match'] in (0,1) and v['action_match']==v['action_reward']
                   for v in actions),'Action mismatch')
        details['ACTION'] = prod(v['action_reward'] for v in actions)
    proxy = int(env[0]['met'])
    full = prod(details.values())
    verify(actual==details and full==entry['reward'] and 0<=full<=proxy, 'Conjunction mismatch')
    return proxy,int(full),extra


def load():
    tasks = []
    runs = {}
    ids, env_signatures = set(), {}
    capped = set()
    # axes: mode, task, model, configuration, trial, score (primary vs joint)
    grid = np.full((2,114,2,2,4,2),-1,dtype=np.int16)
    extra = np.full(114,-1,dtype=int)
    for (b,p,m),blob in BLOBS.items():
        name = filename(b,p,m)
        path = SOURCE / name
        if not path.is_file():
            path = ROOT / 'telecom-public' / name
        raw = checked_blob(path,blob)
        d = json.loads(raw)
        info = d['info']
        agent = info['agent_info']
        env = info['environment_info']
        verify(info['git_commit']==RUN_COMMIT and (info['num_trials'],info['max_steps'],
               info['max_errors'],info['seed'])==(4,200,10,300), 'Run version or cap')
        verify(agent==dict(implementation=('llm_agent','llm_agent_gt')[m],llm=BASES[b],
               llm_args=({'temperature':0.0},{'reasoning_effort':'high'})[b]), 'Agent spec')
        verify(digest(info['user_info'])==USER_HASH and env['domain_name']==POLICIES[p]
               and digest(env)==env_signatures.setdefault(p,digest(env)), 'User or task environment')
        specs={x['id']:x for x in d['tasks']}
        verify(len(specs)==len(d['tasks'])==114 and digest(specs)==TASK_HASH, 'Task version')
        if not tasks:
            tasks=sorted(specs)
        records = []
        for s in d['simulations']:
            t,trial = tasks.index(s['task_id']),s['trial']
            verify(0<=trial<4 and s['seed']==TRIALS[trial] and s['id'] not in ids and
                   grid[m,t,b,p,trial,0]==-1,'Repeated coordinate or unknown trial')
            ids.add(s['id'])
            a,h,e = evaluate(s,specs[tasks[t]]['evaluation_criteria'])
            if s['termination_reason']=='max_steps':
                capped.add(t)
            verify(extra[t] in (-1,e),'Inconsistent task requirements')
            extra[t]=e
            grid[m,t,b,p,trial]=a,h
            records.append([s['id'],s['task_id'],trial,s['seed'],s['termination_reason'],a,h])
        runs[name] = dict(blob=blob, sha256=sha256(raw).hexdigest(), coordinates_sha256=digest(sorted(records)),
                          count=len(records), terminations=dict(Counter(x[4] for x in records)))
    verify(len(ids)==3648 and np.all(grid>=0) and len(set(env_signatures.values()))==2, 'Incomplete table')
    return tasks,extra,grid,sorted(capped),runs


def counts(data):
    a,h = data[...,0],data[...,1]
    def different(x):
        return int(sum(np.count_nonzero(x[...,i]!=x[...,j]) for i,j in combinations(range(4),2)))
    return dict(records=a.size, primary=int(a.sum()), joint=int(h.sum()), changed=int((a!=h).sum()),
                pairs=a.size//4*6, primary_discordant=different(a), joint_discordant=different(h))


def summary(tasks,extra,data):
    return dict(total=counts(data), by_model_policy={f'{base}/{policy}':counts(data[:,i,j])
        for i,base in enumerate(BASES) for j,policy in enumerate(POLICIES)},
        by_intent={key:counts(data[[intent(t)==key for t in tasks]]) for key in FIRST},
        by_extra_checks={str(n):counts(data[extra==n]) for n in sorted(set(extra))})

def split_tasks(tasks, use_five=False):
    groups = {}
    for key in FIRST:
        indices = [i for i,t in enumerate(tasks) if intent(t)==key]
        indices.sort(key=lambda j: digest(['fold',SEED,tasks[j]]))
        for pos,t in enumerate(indices):
            groups.setdefault(str(pos%5) if use_five else key,[]).append(t)
    return {key:(sorted(set(range(len(tasks)))-set(test)),sorted(test)) for key,test in sorted(groups.items())}


def decision(scores, preference=0):
    return preference if scores[0]==scores[1] else int(scores[1]>scores[0])


def audit(method,extra,primary,read,order,preference=0):
    """Primary failure is final. Unread provisional successes can only fall."""
    eligible = {(t,i) for t,i in np.argwhere((primary==1)&(extra[:,None]>0))}
    remaining = [sum(j==i for t,j in eligible) for i in range(2)]
    rank = {pair:j for j,pair in enumerate(order)}
    verify(set(order)==eligible and len(order)==len(eligible), 'Invalid order')
    scores = list(map(int,primary.sum(axis=0)))
    queried = []
    while True:
        first = decision(scores,preference)
        low = scores.copy()
        low[first] -= remaining[first]
        if decision(low,preference)==first:
            return first,queried
        candidates = [p for p in eligible if p[1]==first] if method=='directed' else eligible
        t,i = min(candidates,key=rank.__getitem__)
        verdict = read(t,i)
        verify(verdict in (0,1),'Missing verdict')
        scores[i] += int(verdict)-1
        remaining[i] -= 1
        eligible.remove((t,i))
        queried.append((t,i))


def replay(tasks,extra,data,preference=0,use_five=False):
    groups = split_tasks(tasks,use_five)
    stats,workload,per_group = {}, Counter(), {}
    decisions = 0
    for key,(train,test) in groups.items():
        per_group[key] = dict(tasks=len(test), test_hash=digest([tasks[i] for i in test]), methods={})
        for b in range(2):
            for a in range(4):
                primary = data[train,b,:,a,0]
                full = data[train,b,:,a,1]
                e = extra[train]
                target = decision(full.sum(axis=0),preference)
                eligible = (primary==1)&(e[:,None]>0)
                pending = list(map(tuple,np.argwhere(eligible)))
                direct_order = sorted(pending,key=lambda x:(-e[x[0]],tasks[train[x[0]]],x[1]))
                random_order = sorted(pending,key=lambda x:digest(['random',SEED,b,a,tasks[train[x[0]]],int(x[1])]))
                order = [preference,1-preference]
                fixed = [int(primary[~eligible[:,i],i].sum()) for i in order]
                hidden = [full[eligible[:,i],i].tolist() for i in order]
                oracle = exact_costs(fixed,hidden,1)
                limited = {}
                budget = 2*(len(train)//8)
                workload.update(dict(distinct_initial_searches=1, initial_cells=2*len(train), eligible=len(pending),
                                     limit=budget, hindsight=oracle['minimum'], uniform_expected=oracle['uniform']))
                for mode,sequence in [('directed',direct_order),('random',random_order)]:
                    chosen,trace = audit(mode,e,primary,lambda t,i:full[t,i],sequence,preference)
                    verify(chosen==target and oracle['minimum']<=len(trace)<=len(pending),'Incomplete verification')
                    limited[mode] = target if len(trace)<=budget else 0
                    workload.update({mode+'_reads':len(trace),mode+'_capped_reads':min(len(trace),budget),
                                     mode+'_uncertified':int(len(trace)>budget)})
                subset = sorted(range(len(train)),key=lambda x:digest(['repeat',SEED,b,a,tasks[train[x]]]))[:budget//2]
                for bb in range(4):
                    if bb==a:
                        continue
                    primary2 = data[train,b,:,bb,0]
                    full2 = data[train,b,:,bb,1]
                    mixed = 2*primary.copy()
                    mixed[subset] = primary[subset]+primary2[subset]
                    results = dict(fixed_original=0, fixed_workflow=1, primary=decision(primary.sum(axis=0),preference),
                        review=target, alternate=decision(full2.sum(axis=0),preference),
                        rerun=decision((primary+primary2).sum(axis=0),preference),
                        mixed=decision((primary+full2).sum(axis=0),preference),
                        full_pair=decision((full+full2).sum(axis=0),preference),
                        capped_directed=limited['directed'], capped_random=limited['random'],
                        capped_rerun=decision(mixed.sum(axis=0),preference))
                    trials = [t for t in range(4) if t not in (a,bb)]
                    validation = data[test,b,:,:,1][:,:,trials].sum(axis=(0,2))
                    for name,choice in results.items():
                        count = dict(workflow=choice, disagree_review=int(target!=choice),
                                     earned=int(validation[choice]), possible=len(test)*2)
                        stats.setdefault(name,Counter()).update(count)
                        per_group[key]['methods'].setdefault(name,Counter()).update(count)
                    decisions+=1
    verify(stats['review']['earned']==stats['alternate']['earned'],'Trial swap must preserve total')
    for row in stats.values():
        row['success_pct']=round(100*row['earned']/row['possible'],8)
    return dict(decisions=decisions,methods=stats,groups=per_group,workload=workload,
                review_minus_rerun_pp=round(100*(stats['review']['earned']-stats['rerun']['earned'])/
                                            stats['review']['possible'],8))


def bootstrap(tasks,data):
    """Resample whole tasks in each intent and repeat the complete policy choice."""
    rng = np.random.default_rng(SEED)
    w = np.zeros((DRAWS,len(tasks)),dtype=np.int16)
    groups = split_tasks(tasks)
    for _,test in groups.values():
        w[:,test]=rng.multinomial(len(test),np.ones(len(test))/len(test),size=DRAWS)
    def percentiles(vals):
        return [round(float(x),8) for x in np.quantile(vals,[.025,.975])]
    def cells(key):
        return np.array([counts(d)[key] for d in data])
    primary_changed = 100*(w@cells('changed'))/(len(tasks)*16)
    repeat_changes = 100*(w@cells('joint_discordant'))/(len(tasks)*24)
    diff = np.zeros(DRAWS,dtype=np.int64)
    for train,test in groups.values():
        def totals(idx):
            matrix=data[idx].reshape(len(idx),-1)
            return (w[:,idx]@matrix).reshape((-1,2,2,4,2))
        fit,hold = totals(train),totals(test)
        for a,b in ORDERS:
            review = fit[:,:,1,a,1]>fit[:,:,0,a,1]
            rerun = (fit[:,:,1,a,0]+fit[:,:,1,b,0])>(fit[:,:,0,a,0]+fit[:,:,0,b,0])
            delta = sum(hold[:,:,1,t,1]-hold[:,:,0,t,1] for t in range(4) if t not in (a,b))
            diff += ((review.astype(int)-rerun.astype(int))*delta).sum(axis=1)
    return dict(seed=SEED,draws=DRAWS,primary_changed_pct=percentiles(primary_changed),
                joint_discordant_pct=percentiles(repeat_changes),
                review_minus_rerun_pp=percentiles(100*diff/(len(tasks)*2*len(ORDERS)*2)))


def run():
    tasks,extra,grid,capped,runs = load()
    masks=[i for i in range(len(tasks)) if i not in capped]
    panels={}
    for mode,data in zip(MODES,grid):
        kept = [tasks[i] for i in masks]
        panels[mode] = dict(counts=summary(tasks,extra,data), primary=replay(tasks,extra,data),
            workflow_priority=replay(tasks,extra,data,preference=1),within_intent=replay(tasks,extra,data,use_five=True),
            complete_tasks=dict(counts=summary(kept,extra[masks],data[masks]),
                                primary=replay(kept,extra[masks],data[masks])),
            bootstrap=bootstrap(tasks,data))
    return dict(revision=REV,source_commit=RUN_COMMIT,tasks_sha256=TASK_HASH,user_sha256=USER_HASH,
                models=BASES,policies=POLICIES,seeds=TRIALS,files=runs,
                capped_task_ids=[tasks[i] for i in capped],panels=panels)


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
