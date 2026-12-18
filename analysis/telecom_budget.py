"""Exact equal-cap comparisons on the public Telecom panels. Price ratios are assumptions."""
from fractions import Fraction as F
from itertools import accumulate
import json
from math import comb

import numpy as np

from certificate_cost import exact_costs, uniform_stopping_cdf
from telecom_replay import MODES, REV, audit, decision, load, split_tasks, verify
from telecom_size import selection_profile, uniform_leader

LEVELS = tuple(map(F, ('0','1/16','1/8','1/4','1/2','3/4','1')))
PRICES = tuple(map(F, ('1/4','1','4','16')))
METHODS = ('directed','uniform','within_leader')


def required_position(units, hits, quota):
    """Mass at the position of the quota-th hit under a uniform within-column permutation."""
    verify(0<=quota<=hits<=units,'Impossible order statistic')
    if not quota:
        return [F(1)]
    denominator = comb(units,hits)
    return [F(0)]*quota + [F(comb(j-1,quota-1)*comb(units-j,hits-quota),denominator)
                            for j in range(quota,units-hits+quota+1)]


def leader_cdf(fixed,hidden):
    """Each unresolved cell starts at one. Ties favor lower column indices."""
    n = len(fixed)
    lengths = list(map(len,hidden))
    hits = list(map(sum,hidden))
    upper = [a+b for a,b in zip(fixed,lengths)]
    scores = [a+b for a,b in zip(fixed,hits)]
    w = max(range(n),key=lambda i:(scores[i],-i))
    masses = [F(1)]
    for i in range(n):
        if i==w:
            continue
        quota = max(0,upper[i]-scores[w]+int(i<w))
        if quota:
            other = required_position(lengths[i],lengths[i]-hits[i],quota)
            product = [F(0)]*(len(masses)+len(other)-1)
            for j,p in enumerate(masses):
                for k,q in enumerate(other):
                    product[j+k] += p*q
            masses = product
    if len(masses)>1:
        masses = [F(0)]*lengths[w] + masses
    else:
        quota = max(0,max(upper[i]+int(i<w) for i in range(n) if i!=w)-fixed[w])
        masses = required_position(lengths[w],hits[w],quota)
    verify(sum(masses)==1,'Stopping distribution lost mass')
    return list(accumulate(masses+[F(0)]*(1+sum(lengths)-len(masses))))


def capped(cdf,cap):
    """Completion probability and expected truncated cost, including zero-query decisions."""
    verify(type(cap) is int and cap>=0 and cdf[-1]==1,'Invalid cap or distribution')
    return cdf[min(cap,len(cdf)-1)], sum((1-p for p in cdf[:cap]),F(0))


def distributions(tasks,train,extra,primary,reference,priority):
    e = extra[train]
    mask = (primary==1)&(e[:,None]>0)
    order = sorted(map(tuple,np.argwhere(mask)),key=lambda x:(-e[x[0]],tasks[train[x[0]]],x[1]))
    target,trace = audit('directed',e,primary,lambda t,i:reference[t,i],order,priority)
    columns = [priority,1-priority]
    fixed = [int(primary[~mask[:,i],i].sum()) for i in columns]
    hidden = [reference[mask[:,i],i].tolist() for i in columns]
    global_cdf,local_cdf = uniform_stopping_cdf(fixed,hidden,1),leader_cdf(fixed,hidden)
    verify(capped(global_cdf,len(order))[1]==F(exact_costs(fixed,hidden,1)['uniform_fraction']),'Pool CDF')
    verify(capped(local_cdf,len(order))[1]==uniform_leader(fixed,hidden),'Leader CDF')
    verify(target==decision(reference.sum(axis=0),priority),'Wrong fully reviewed selection')
    return target,dict(directed=[F(i>=len(trace)) for i in range(len(order)+1)],
                       uniform=global_cdf,within_leader=local_cdf)


def score_stats(rows):
    # Each comparison uses both unused trials on the disjoint evaluation tasks.
    total = sum(x[2] for x in rows)
    earned = sum((v[0]+p*(v[1]-v[0]) for p,v,_,_ in rows),F(0))
    different = sum((1-p if target else p for p,_,_,target in rows),F(0))
    return dict(choices=len(rows),weighted_trials=total,earned_fraction=str(earned),
                workflow_expected=round(float(sum(r[0] for r in rows)),8),
                disagree_with_review_expected=round(float(different),8),
                success_pct=round(float(100*earned/total),8))


def dataset(tasks,extra,data,priority):
    cases=[]
    for held,(train,test) in split_tasks(tasks).items():
        for b in range(2):
            A,H = [data[train,b,:,:,q] for q in (0,1)]
            gaps = A[:,1,:]-A[:,0,:]
            valid = data[test,b,:,:,1].sum(axis=0)
            for a in range(4):
                target,cdfs = distributions(tasks,train,extra,A[:,:,a],H[:,:,a],priority)
                first = decision(A[:,:,a].sum(axis=0),priority)
                trials = []
                for r in range(4):
                    if r==a:
                        continue
                    y = [int(v) for v in valid[:,[i for i in range(4) if i not in (a,r)]].sum(axis=1)]
                    # Each original vote has weight 2, replaced by one vote per execution on sampled tasks.
                    curve = selection_profile(gaps[:,r]-gaps[:,a],2*int(gaps[:,a].sum()))[priority]
                    verify(curve[0]==first and curve[-1]==decision((A[:,:,a]+A[:,:,r]).sum(axis=0),priority),
                           'Rerun endpoints')
                    trials.append((curve,y,2*len(test)))
                cases.append((len(train),first,target,cdfs,trials))
    return cases


def evaluate(cases,level):
    caps = [2*int(n*level) for n,*_ in cases]
    cap = sum(caps)
    review,rerun={},{}
    baseline = score_stats([(F(first),y,num,target) for _,first,target,_,trials in cases for _,y,num in trials])
    for method in METHODS:
        verified,reads=F(0),F(0)
        fixed,automatic=[],[]
        for budget,(_,first,target,cdfs,trials) in zip(caps,cases,strict=True):
            release,spent = capped(cdfs[method],budget)
            verified += release
            reads += spent
            for _,y,num in trials:
                fixed.append((release*target,y,num,target))
                automatic.append((release*target+(1-release)*first,y,num,target))
        review[method] = dict(certified_expected=round(float(verified),8),certified_fraction=str(verified),
                              certified_pct=round(float(100*verified/len(cases)),8),
                              read_expected=round(float(reads),8),unused=round(float(cap-reads),8),
                              fallback_original=score_stats(fixed),fallback_primary=score_stats(automatic))
    for price in PRICES:
        rows = []
        reads = 0
        for budget,(n,_,target,_,trials) in zip(caps,cases,strict=True):
            count = min(n,int(budget/(2*price)))
            reads += 2*count
            for curve,y,num in trials:
                rows.append((curve[count],y,num,target))
        rerun[str(price)] = dict(extra_executions=reads,spent=float(price*reads),unused=float(cap-price*reads),
                                 **score_stats(rows))
    # On each choice subtract the initial-policy score as the same common reference.
    def diff(one,two):
        verify(one['weighted_trials']==two['weighted_trials'],'Denominator changed across arms')
        return 100*(F(one['earned_fraction'])-F(two['earned_fraction']))/one['weighted_trials']
    for x in review.values():
        x['certified_selection_pp'] = round(float(diff(x['fallback_primary'],baseline)),8)
        x['fallback_effect_pp'] = round(float(diff(x['fallback_original'],x['fallback_primary'])),8)
    for x in rerun.values():
        x['rerun_effect_pp'] = round(float(diff(x,baseline)),8)
    return dict(searches=len(cases),total_cap=cap,initial=baseline,review=review,rerun=rerun)


def run():
    tasks,extra,grid,_,_ = load()
    panels={}
    for mode,data in zip(MODES,grid):
        panel={}
        for priority,name in enumerate(('original','workflow')):
            cases = dataset(tasks,extra,data,priority)
            series = {str(t):evaluate(cases,t) for t in LEVELS}
            for method in METHODS:
                probs=[row['review'][method]['certified_pct'] for row in series.values()]
                verify(probs==sorted(probs) and probs[-1]==100,'Nonmonotone or incomplete coverage')
            panel[name] = series
        panels[mode]=panel
    return dict(revision=REV,price_unit='one hypothetical complete review',levels=list(map(str,LEVELS)),
                prices=list(map(str,PRICES)),panels=panels)


if __name__=='__main__':
    print(json.dumps(run(),indent=2))
