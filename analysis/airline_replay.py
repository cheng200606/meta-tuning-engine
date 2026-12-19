"""Airline-only analysis of Sungbin Im's Zenodo v9 archive. Does not run upstream code.

Primary labels are the source's two-call no-policy evaluator. References are the
native benchmark awards, not human truth. Repetitions and held-out tasks are
crossed in fixed folds. See docs/paper/airline-plan.md for the analysis choices.
"""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import csv
import io
from itertools import permutations, product
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from certificate_cost import exact_costs
from forecast_audit import audit, rank
import airline_human

DATA = Path(__file__).resolve().parent / 'out/airline-public/artifact_v9.zip'
CHECK = 'c325103044152e336b9171f0b0b7225ed6a0ec896cc9b436270ce89cdfa69c17'
MODELS = ('gpt-4.1-mini', 'gpt-4.1')
CANDIDATES = ('C0', 'C1', 'C2', 'C3')
TRIPLES = tuple(permutations(range(3)))
PRIORITY = tuple(range(4))
SIZE = 50
SEED = 20261219
SAMPLES = 10000


def require(ok, message):
    if not ok:
        raise ValueError(message)


def split():
    ids = sorted(range(SIZE), key=lambda t:sha256(f'airline-v9-fold:{t}'.encode()).digest())
    return [sorted(ids[f::5]) for f in range(5)]


def boolean(value):
    require(value in ('True','False'), 'Missing boolean')
    return value=='True'


def csv_members(z, member):
    with z.open(member) as src:
        yield from csv.DictReader(io.TextIOWrapper(src, encoding='utf-8-sig', newline=''))


def rows(z, name):
    return [r for r in csv_members(z, name) if r['domain']=='airline']


def votes(raw, with_policy):
    j = raw['llm_judge']
    require(j.get('policy_provided', False) is with_policy and j['temperature']==.4
            and j['judge_llm']=='gpt-4.1-mini', 'Judge provenance')
    calls = [v['success'] for v in j['calls']]
    require(len(calls)==2 and all(type(t) is bool for t in calls), 'Incomplete raw votes')
    require(j['agreement'] is (calls[0]==calls[1]) and j['majority_success'] is any(calls), 'Inconsistent votes')
    h = raw['native_success']
    require(type(h) is bool and type(raw['native_reward']) in (float,int) and
            raw['native_reward'] in (0.,1.) and h==(raw['native_reward']==1.), 'Invalid native verdict')
    return h, any(calls), all(calls)


def consistent_groups(identities, answers):
    """All permutations within a public key must yield the same A1 values."""
    require(identities.keys()==answers.keys(), 'Unmatched A1 group')
    known = {}
    for key, ids in identities.items():
        bits = answers[key]
        require(len(ids)==len(bits) and len(set(bits))==1, 'Unidentified A1 within public key')
        for identity in ids:
            require(identity not in known, 'Repeated human candidate')
            known[identity] = bits[0]
    return known


def human_labels(z, decisions, capture=None):
    """Aggregate by public fields. Never reconstruct a blind ID to trial crosswalk."""
    selected = rows(z,'data/analysis_out/annotation_candidates.csv')
    linked = rows(z,'data/analysis_out/rq3_joined.csv')
    names = {r['episode_id'] for r in linked}
    truth = [r for r in csv_members(z,'annotation/ground_truth_final.csv') if r['episode_id'] in names]
    labels = {r['episode_id']:r for r in truth}
    require(len(labels)==len(truth)==len(linked)==len(selected)==60 and
            names==labels.keys(), 'Human subset identifiers')
    identities, answers, records = {}, {}, {}
    examples = []
    source = Counter()
    for q in selected:
        identity = q['run_id']+'@'+q['model']
        require(identity in decisions and identity not in records,'Unexpected human candidate')
        signature = (q['model'],q['condition'],'airline::'+q['task_id'],q['boundary_label'],
                     float(q['sampling_weight']),*decisions[identity])
        identities.setdefault(signature,[]).append(identity)
        records[identity] = q
    for r in linked:
        ann = labels[r['episode_id']]
        ref = boolean(r['A1'])
        require(ann['A1_task_correctness']==('yes' if ref else 'no') and ann['A1_source']==r['A1_src'],
                'Adjudicated A1 mismatch')
        calls = tuple(boolean(r[k]) for k in ('native','judge','judgeP'))
        signature = (r['model'],r['condition'],r['task_key'],r['boundary_label'],float(r['weight']),*calls)
        answers.setdefault(signature,[]).append(ref)
        examples.append([ref,*calls])
        source[r['A1_src']]+=1
    known = consistent_groups(identities,answers)
    if capture is not None:
        capture.update({k:(records[k],int(v)) for k,v in known.items()})
    v = np.array(examples,dtype=np.int8)
    return dict(n=len(v), a1_positive=int(v[:,0].sum()), source=dict(sorted(source.items())),
                public_groups=dict(distinct=len(answers),multiplicities={str(n):k for n,k in sorted(Counter(map(len,answers.values())).items())},
                                   conflicting_labels=0),
                unweighted={name:confusion(v[:,i],v[:,0]) for i,name in enumerate(('H','A','P'),1)})


def confusion(value, reference):
    return dict(n=int(value.size), both_pass=int(((value==1)&(reference==1)).sum()),
                both_fail=int(((value==0)&(reference==0)).sum()),
                pass_only=int(((value==1)&(reference==0)).sum()),
                reference_only=int(((value==0)&(reference==1)).sum()),
                discordant=int((value!=reference).sum()))


def load(path=DATA, *, capture=None):
    raw = path.read_bytes()
    require(len(raw)==6832165 and sha256(raw).hexdigest()==CHECK, 'Zenodo v9 archive mismatch')
    panel = {k:np.zeros((2,4,3,SIZE),dtype=np.int8) for k in ('H','A','P','A_strict','P_strict')}
    status, checkpoint, decisions, seen = Counter(), Counter(), {}, set()
    with ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        require(len(names)==len(set(names)), 'Duplicate ZIP member')
        materials = dict(full_simulations=sum(name.endswith('.sim.json') for name in names),
                         airline_annotation_packets=sum('annotation/episodes/'+r['episode_id']+'.md' in names
                         for r in rows(z,'data/analysis_out/rq3_joined.csv')))
        require(materials == dict(full_simulations=0,airline_annotation_packets=60)
                and b'Not included: full simulation transcripts' in z.read('README.md'), 'Unexpected v9 scope')
        manifest = rows(z,'manifest.csv')
        summaries = rows(z,'data/analysis_out/episodes.csv')
        by_id = {r['run_id']+'@'+r['model']:r for r in summaries}
        require(len(manifest)==len(summaries)==len(by_id)==1200, 'Incomplete airline manifest')
        for row in manifest:
            m, c, t, b = row['model'],row['condition'],row['task_id'],row['trial']
            coord = (MODELS.index(m),CANDIDATES.index(c),int(b)-1,int(t))
            run = f'TB-airline-{t}-{c}-R{b}'
            identity = run+'@'+m
            require(row['run_id']==run and row['public_id']==identity and identity in by_id and
                    identity not in decisions and coord not in seen and 0<=coord[2]<3 and 0<=coord[3]<SIZE,
                    'Duplicate or invalid airline coordinate')
            seen.add(coord)
            obs = by_id[identity]
            require(row['source_root']==obs['root'] and all(row[k]==obs[k] for k in
                    ['task_id','trial','condition','model']), 'Summary coordinates')
            content = []
            for kind in ('gate_trace','judge','judge_P'):
                group = 'traces' if kind=='gate_trace' else 'judge'
                file = z.read(f'data/{group}/{identity}.{kind}.json')
                require(sha256(file).hexdigest()==row['sha256_'+kind], 'Bad record digest '+identity)
                obj = json.loads(file)
                require(obj['run_id']==run and obj['domain']=='airline' and obj['condition_id']==c,
                        'Misidentified '+kind)
                content.append(obj)
            trace, judge, policy = content
            val = trace['trace_validation']
            require(trace['case_id']=='TB-airline-'+t and val['is_complete'] is True and
                    not val['missing_expected_gates'] and not val['unexpected_policy_execution'], 'Trace validation')
            require(judge['task_id']==policy['task_id']==t and trace['checkpoint_status']==obs['checkpoint_status']
                    and trace['final_terminal_state']==obs['final_terminal_state'], 'Trace summary')
            status[trace['final_terminal_state']]+=1
            checkpoint[trace['checkpoint_status']]+=1
            h, a, strict = votes(judge,False)
            h2, p, hard = votes(policy,True)
            require(h==h2==boolean(obs['native_success']) and a==boolean(obs['judge_success'])
                    and (a==strict)==boolean(obs['judge_agreement']), 'Archived scores')
            decisions[identity] = (h,a,p)
            for key,x in zip(panel,(h,a,p,strict,hard),strict=True):
                panel[key][coord] = x
        annotations = {} if capture is not None else None
        human = human_labels(z, decisions, annotations)
        if capture is not None:
            capture['frame'] = airline_human.frame(summaries, annotations)
    require(len(seen)==1200, 'Unexpected number of cells')
    return panel,dict(episodes=len(seen),files_checked=3*len(seen),terminal=dict(sorted(status.items())),
                      checkpoint=dict(sorted(checkpoint.items())),human=human,materials=materials)


def label_metrics(panel):
    def record(sub):
        h,a,p = (sub[name] for name in ['H','A','P'])
        require(h.shape[-2:]==(3,SIZE), 'Trial axis must be second last')
        index = np.triu_indices(3,1)
        result = dict(
            n=int(h.size), scores={k:int(v.sum()) for k,v in sub.items()},
            versus_native={k:confusion(v,h) for k,v in sub.items() if k!='H'},
            flagged=int((a!=p).sum()), covered=int(((a!=p)&(a!=h)).sum()),
            missed=int(((a==p)&(a!=h)).sum()), majority_ties=int((a!=sub['A_strict']).sum()),
            policy_ties=int((p!=sub['P_strict']).sum()),
            repeated_pairs=int(h.size),
            repeated_disagreements={k:int((np.take(v,index[0],axis=-2)!=np.take(v,index[1],axis=-2)).sum())
                                    for k,v in sub.items()})
        require(result['covered']+result['missed']==result['versus_native']['A']['discordant'],
                'Partition of disagreements')
        return result
    return dict(all=record(panel),by_model={m:dict(
        total=record({k:v[i] for k,v in panel.items()}),
        by_gate={c:record({k:v[i,j] for k,v in panel.items()}) for j,c in enumerate(CANDIDATES)})
        for i,m in enumerate(MODELS)})


def scores(panel):
    """Return integer scores per model, permutation, candidate and task."""
    def trial(name, t):
        return np.take(panel[name], [abc[t] for abc in TRIPLES], axis=2).transpose(0,2,1,3).astype(np.int16)
    a, b, h, g, p, q = [trial(name, i) for name, i in
                        [('A',0), ('A',1), ('H',0), ('H',1), ('P',0), ('P',1)]]
    return {'initial':a,'policy':p,'hybrid':np.where(a==p,a,h),'review':h,'other':g,
            'rerun':a+b,'full_pair':h+g,'cross':a+g,'reverse':h+b,'policy_pair':p+q,
            'strict':trial('A_strict',0)},trial('H',2)


def folds_for(folds, f):
    valid = folds[f]
    train = [folds[(f+i)%5] for i in (1,2,3,4)]
    return sorted(train[0]+train[1]), sorted(train[2]+train[3]), valid


def weighted(data, weights, tasks):
    # Output B x models x permutations x gates. Keep the model, permutation and
    # all execution-specific verdicts for each resampled task linked together.
    return (weights[:,tasks] @ data[...,tasks].reshape(-1, len(tasks)).T).reshape(len(weights),*data.shape[:-1])


def choose(first, second, order=PRIORITY, direct=False):
    """Stable tie order is the same at every round, regardless of the previous scores."""
    idx = np.asarray(order)
    if direct:
        win = idx[np.argmax((first+second)[...,idx],axis=-1)]
        return np.full_like(win,15), win
    pair = np.argsort(-first[...,idx], axis=-1, kind='stable')[...,:2]
    pair = idx[np.sort(pair,axis=-1)]
    finalist_scores = np.take_along_axis(second,pair,axis=-1)
    win = np.where(finalist_scores[...,0]>=finalist_scores[...,1], pair[...,0], pair[...,1])
    return (1<<pair[...,0]) | (1<<pair[...,1]), win


def path_summary(methods, held, folds, order=PRIORITY, direct=False):
    """Retain all winners and validation totals. No later-stage task enters the first round."""
    histories = {key:[] for key in [*methods, *CANDIDATES]}
    reference = []
    for f in range(5):
        first, second, valid = folds_for(folds,f)
        evaluation = held[...,valid].sum(axis=-1)
        reference.append(evaluation)
        for key, values in methods.items():
            first_mask, win = choose(values[...,first].sum(-1), values[...,second].sum(-1), order, direct)
            histories[key].append((first_mask,win))
        for i,key in enumerate(CANDIDATES):
            histories[key].append((np.zeros((2,6),dtype=int),np.full((2,6),i,dtype=int)))
    ref = np.stack(reference)  # fold x model x triple x candidate
    paths = {key:np.stack([v[0] for v in values]) for key,values in histories.items()}
    winners = {key:np.stack([v[1] for v in values]) for key,values in histories.items()}
    scores_held = {key:np.take_along_axis(ref, win[...,None],axis=-1)[...,0] for key,win in winners.items()}
    result = {}
    for k, win in winners.items():
        different = win!=winners['review']
        available = 10*win.size
        numerator = int(scores_held[k].sum())
        result[k] = dict(winners=[int((win==i).sum()) for i in range(4)],
                         winner_disagreements=int(different.sum()),
                         first_stage_disagreements=None if direct or k in CANDIDATES else
                         int((paths[k]!=paths['review']).sum()),
                         successes=numerator,denominator=available,success_pct=round(100*numerator/available,8),
                         by_model={m:int(scores_held[k][:,i].sum()) for i,m in enumerate(MODELS)},
                         by_fold=[int(t.sum()) for t in scores_held[k]])
    result['uniform'] = dict(expected_successes=float(ref.sum())/4,denominator=int(ref.size*10/4),
                             success_pct=round(float(ref.mean())*10,8))
    diff = scores_held['review']-scores_held['rerun']
    require(result['review']['successes']==result['other']['successes'] and
            result['cross']['successes']==result['reverse']['successes'], 'Permutation symmetry')
    return dict(methods=result, review_minus_rerun_pp=round(float(diff.mean())*10,8),
                comparison=dict(higher=int((diff>0).sum()),same=int((diff==0).sum()),lower=int((diff<0).sum())),
                first_round_masks={k:v.tolist() for k,v in paths.items() if k not in CANDIDATES and not direct},
                selections={k:v.tolist() for k,v in winners.items() if k not in CANDIDATES})


def sensitivity(methods, held, folds, weights):
    """Reselect per replicate. Normalize by all held task occurrences after deletions."""
    n = len(weights)
    total = np.zeros((n,len(MODELS)),dtype=np.int64)
    for f in range(5):
        first, second, valid = folds_for(folds,f)
        v = weighted(held, weights, valid)
        for key,sign in [('review',1),('rerun',-1)]:
            x = methods[key]
            _, winner = choose(weighted(x, weights, first),weighted(x, weights, second))
            total += sign*np.take_along_axis(v,winner[...,None],axis=-1)[...,0].sum(axis=2)
    model = 100*total/(weights.sum(axis=1,keepdims=True)*len(TRIPLES))
    return np.column_stack([model.mean(axis=1),model])


def resample(methods, held, folds):
    weights = np.zeros((SAMPLES,SIZE),dtype=np.int16)
    rng = np.random.default_rng(SEED)
    for tasks in folds:
        weights[:,tasks] = rng.multinomial(10,[.1]*10,size=SAMPLES)
    point = sensitivity(methods,held,folds,np.ones((1,SIZE),dtype=np.int16))[0]
    delete = sensitivity(methods,held,folds,1-np.eye(SIZE,dtype=np.int16))
    boot = np.vstack([sensitivity(methods,held,folds,weights[i:i+500]) for i in range(0,SAMPLES,500)])
    return dict(seed=SEED,draws=SAMPLES,
                comparisons={key:dict(observed_pp=round(float(point[i]),8),
                    task_percentiles_pp=np.quantile(boot[:,i],[.025,.975],method='linear').round(8).tolist(),
                    leave_one_pp=delete[:,i].round(8).tolist(),
                    leave_one_range_pp=[round(float(op(delete[:,i])),8) for op in (min,max)])
                    for i,key in enumerate(('pooled',*MODELS))})


def audit_searches(panel, folds, primary):
    reports = []
    for i,m in enumerate(MODELS):
        for f,a in product(range(5),range(3)):
            first, second, _ = folds_for(folds,f)
            col = list(range(4))
            path = []
            j = next(j for j,t in enumerate(TRIPLES) if t[0]==a)
            for tasks,k in [(first,2),(second,1)]:
                data = {key:panel[key][i,col,a][:,tasks].T.tolist() for key in ('H','A','P')}
                columns = list(map(list,zip(*data['H'])))
                exact = exact_costs([0]*len(col), columns, k)
                target = tuple(sorted(rank(list(map(sum,columns)),k)))
                methods = {}
                for base,method in [('A','entrant'),('A','leader'),('A','cycle'),('A','rows'),
                                    ('A','plan'),('P','plan')]:
                    out = audit(data[base],k,method,lambda t,c:data['H'][t][c])
                    require(out.retained==target and exact['minimum']<=out.calls<=exact['available']
                            and len({(t,c) for t,c,_ in out.trace})==out.calls, 'Invalid certificate')
                    methods[base+'_'+method] = out.calls
                col = [col[t] for t in target]
                path.append(dict(retained=col, lower=exact['minimum'], pool=exact['available'],
                                 uniform=exact['uniform_fraction'], reads=methods))
            require(sum(1<<i for i in path[0]['retained'])==primary['first_round_masks']['review'][f][i][j]
                    and col[0]==primary['selections']['review'][f][i][j], 'Separate audit path')
            reports.append(dict(model=m,fold=f,trial=a+1,rounds=path))
    def totals(items):
        baseline = sum(Fraction(r['uniform']) for r in items)
        return dict(stages=len(items),pool=sum(r['pool'] for r in items),lower=sum(r['lower'] for r in items),
                    uniform=round(float(baseline),8),
                    reads={key:sum(r['reads'][key] for r in items) for key in items[0]['reads']})
    return dict(total=totals([r for row in reports for r in row['rounds']]),
                by_model={name:totals([r for row in reports if row['model']==name for r in row['rounds']])
                          for name in MODELS},
                by_stage=[totals([row['rounds'][s] for row in reports]) for s in (0,1)],paths=reports)


def report():
    capture = {}
    panel,source = load(capture=capture)
    folds = split()
    methods, held = scores(panel)
    primary = path_summary(methods,held,folds)
    direct = path_summary(methods,held,folds,direct=True)
    ties = {}
    for order in permutations(PRIORITY):
        record = {}
        for mode in ('staged','direct'):
            part = path_summary(methods,held,folds,order,direct=(mode=='direct'))
            record[mode] = dict(successes={k:v['successes'] for k,v in part['methods'].items()
                                           if k in methods}, gap_pp=part['review_minus_rerun_pp'],
                                disagreements=part['methods']['rerun']['winner_disagreements'])
        ties[''.join(map(str,order))] = record
    sensitivity_results = resample(methods,held,folds)
    require(sensitivity_results['comparisons']['pooled']['observed_pp']==primary['review_minus_rerun_pp'],
            'Point estimate disagrees with separate bootstrap implementation')
    return dict(dataset='Im, airline only',doi='10.5281/zenodo.23683806',version='v9',sha256=CHECK,
                models=MODELS,candidates=CANDIDATES,folds=folds,
                trials_abc=[[i+1 for i in row] for row in TRIPLES],source=source,
                observations=label_metrics(panel),staged=primary,direct=direct,
                tie_orders=ties,sensitivity=sensitivity_results,certificates=audit_searches(panel,folds,primary),
                human_validation=airline_human.validate(primary,folds,TRIPLES,MODELS,CANDIDATES,capture['frame']))


if __name__=='__main__':
    print(json.dumps(report(),indent=2))
