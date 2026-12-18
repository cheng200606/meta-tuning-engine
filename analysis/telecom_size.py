"""Exact subset-size curves and a stronger randomized baseline for telecom."""
from collections import Counter
from fractions import Fraction
from math import comb
import json
import numpy as np

from telecom_replay import (ORDERS, MODES, REV, audit, exact_costs, load,
                            split_tasks, verify)

METHODS = ('primary','review','rerun','full_pair')


def uniform_leader(fixed, hidden):
    """Expected cost if we always sample the current highest upper bound.

    All columns predict success at every unresolved location. Each column
    uses a uniform random permutation. Indices determine deterministic ties.
    """
    n = len(fixed)
    verify(n>=2 and len(hidden)==n and all(y in (0,1) for g in hidden for y in g),'Invalid label list')
    sizes = list(map(len,hidden))
    success = list(map(sum,hidden))
    scores = [a+b for a,b in zip(fixed,success)]
    winner = max(range(n),key=lambda i:(scores[i],-i))
    spend = Fraction()
    high = [a+b for a,b in zip(fixed,sizes)]
    for i in range(n):
        if i!=winner:
            need = max(0,high[i]-scores[winner]+int(i<winner))
            spend += Fraction(need*(sizes[i]+1),sizes[i]-success[i]+1)
    if spend:
        # One challenger reached the final boundary from above, so every
        # winner failure and every winner success had to be revealed.
        return spend+sizes[winner]
    need = max(0,max(high[i]+int(i<winner) for i in range(n) if i!=winner)-fixed[winner])
    return Fraction(need*(sizes[winner]+1),success[winner]+1)


def selection_profile(margins, offset=0):
    """Exactly count subsets by size and score gap, optionally starting at a fixed margin."""
    grouped = Counter(map(int,margins))
    n = sum(grouped.values())
    counts = {(0,int(offset)):1}
    for gap,reps in sorted(grouped.items(),key=lambda pair:pair[1]):
        after = Counter()
        coeffs = [comb(reps,r) for r in range(reps+1)]
        for (size,score),ways in counts.items():
            for r,mass in enumerate(coeffs):
                after[size+r,score+r*gap] += mass*ways
        counts = after
    total,positive,tied = [[0]*(n+1) for _ in range(3)]
    for (k,s),ways in counts.items():
        total[k]+=ways
        if s>0:
            positive[k]+=ways
        if not s:
            tied[k]+=ways
    verify(total==[comb(n,i) for i in range(n+1)], 'Subset multiplicity changed')
    return [[Fraction(w+priority*t,x) for w,t,x in zip(positive,tied,total)] for priority in (0,1)]


def size_effect(tasks,data):
    groups = split_tasks(tasks)
    cutoff = min(len(train) for train,test in groups.values())
    cache = {}
    curves = {policy:{method:[Fraction(0)]*(cutoff+2) for method in METHODS} for policy in ('original','workflow')}
    total = 0
    for train,test in groups.values():
        for b in range(2):
            gap = data[train,b,1]-data[train,b,0]
            for a,bb in ORDERS:
                hold = [t for t in range(4) if t not in (a,bb)]
                earned = data[test,b,:,:,1][:,:,hold].sum(axis=(0,2))
                gain = int(earned[1]-earned[0])
                total+=len(test)*2
                for name,margins in zip(METHODS,(gap[:,a,0],gap[:,a,1],gap[:,a,0]+gap[:,bb,0],
                                                 gap[:,a,1]+gap[:,bb,1])):
                    key = tuple(sorted(map(int,margins)))
                    if key not in cache:
                        cache[key] = selection_profile(key)
                    for policy,probs in zip(curves,cache[key]):
                        vals = curves[policy][name]
                        for i,size in enumerate([*range(cutoff+1),len(train)]):
                            vals[i]+=int(earned[0])+probs[size]*gain
    result = {}
    for policy,stats in curves.items():
        metrics=[]
        for idx in range(1,cutoff+2):
            row={k: round(float(100*v[idx]/total),8) for k,v in stats.items()}
            row['review_minus_rerun_pp'] = round(float(100*(stats['review'][idx]-stats['rerun'][idx])/total),8)
            row['size']=idx if idx<=cutoff else 'all_available'
            metrics.append(row)
        result[policy]=metrics
    return result


def compare_orders(tasks,extra,data):
    rows=[]
    for group,(train,_) in split_tasks(tasks).items():
        for b in range(2):
            for trial in range(4):
                a,h = [data[train,b,:,trial,i] for i in (0,1)]
                eligible = (a==1)&(extra[train,None]>0)
                fixed = [int(a[~eligible[:,i],i].sum()) for i in range(2)]
                hidden = [h[eligible[:,i],i].tolist() for i in range(2)]
                costs = exact_costs(fixed,hidden,1)
                within = uniform_leader(fixed,hidden)
                by_id = sorted(map(tuple,np.argwhere(eligible)))
                ordered = sorted(by_id,key=lambda x:-extra[train[x[0]]])
                first,trace = audit('directed',extra[train],a,lambda t,i:h[t,i],by_id)
                second,other = audit('directed',extra[train],a,lambda t,i:h[t,i],ordered)
                verify(first==second==int(h[:,1].sum()>h[:,0].sum()), 'Disagreeing audits')
                verify(costs['minimum']<=within<=len(by_id), 'Uniform leader outside cost bounds')
                rows.append(dict(held=group,model=b,trial=trial,id=len(trace),directed=len(other),
                                  within_leader=str(within),over_pool=costs['uniform_fraction'],
                                  hindsight=costs['minimum'],available=costs['available']))
    total = {key:float(sum(Fraction(r[key]) for r in rows)) for key in
             ('id','directed','within_leader','over_pool','hindsight','available')}
    return dict(total=total,rows=rows)


def run():
    tasks,extra,grid,_,_ = load()
    return dict(revision=REV,panels={mode:dict(curves=size_effect(tasks,data),orders=compare_orders(tasks,extra,data))
                                   for mode,data in zip(MODES,grid)})


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
