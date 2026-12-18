"""Proposed analysis for independent searches crossed with shared evaluation families.

Reads explicit files only. No benchmark loader, model endpoint or inference from a
single search as if many independent searches had occurred. See docs/paper/protocol.md.
"""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
import math
from pathlib import Path

import numpy as np

from paired_holdout import PRIMARY, COMPARATORS, ISSUES

EXTRA, RANDOM = COMPARATORS
REVIEW = (PRIMARY, RANDOM)
METHODS = (*REVIEW, EXTRA)


def require(condition, explanation):
    if not condition:
        raise ValueError(explanation)


def identifier(value):
    return isinstance(value, str) and bool(value.strip())


def interval(values):
    return np.quantile(values, [.0125, .9875], method='linear').tolist()


def binomial_interval(r, n, alpha):
    """Two-sided Clopper-Pearson limits by tail inversion, no SciPy dependency."""
    require(0 <= r <= n and n>0 and 0<alpha<1,'Invalid binomial parameters')

    def lower(hits):
        if hits==0:
            return 0.
        if hits==n:
            return (alpha/2)**(1/n)
        # P(X >= hits) is increasing. Evaluate the shorter tail in log space.
        right = hits > n//2
        support = range(hits,n+1) if right else range(hits)
        logs = [(k,math.lgamma(n+1)-math.lgamma(k+1)-math.lgamma(n-k+1)) for k in support]
        a,b = 0.,1.
        for _ in range(55):
            p = (a+b)/2
            if p==a or p==b:
                break
            lp,lq = math.log(p),math.log1p(-p)
            t = math.fsum(math.exp(c+k*lp+(n-k)*lq) for k,c in logs)
            if (t if right else 1-t) < alpha/2:
                a = p
            else:
                b = p
        return a
    return [lower(r),1-lower(n-r)]


def agreement_bound(selected, bases, family_sizes, shared_bounds, alpha=.025):
    """Conservative interval for the mean under independent search and family draws.

    A search contributes exactly zero if both policies deploy the same vector.
    Condition on informative blocks. The empirical frequency contrast controls
    the range of the family contribution even when outcomes are dependent within it.
    """
    n = len(selected)
    informative = [row for row in selected if any(row[b,PRIMARY]!=row[b,EXTRA] for b in bases)]
    r = len(informative)
    level = alpha/3
    probability = binomial_interval(r,n,level)
    conditional = [-1.,1.]
    total_variation = None
    radius = None
    if r:
        coeff = Counter()
        for row in informative:
            for b in bases:
                coeff[b,row[b,PRIMARY]] += 1
                coeff[b,row[b,EXTRA]] -= 1
        total_variation = sum(abs(x) for x in coeff.values())/(2*r*len(bases))
        tasks = int(sum(family_sizes))
        squared_weights = math.fsum((int(s)/tasks)**2 for s in family_sizes)
        radius = math.sqrt(2*math.log(2/level))*(1/math.sqrt(r)+total_variation*math.sqrt(squared_weights))
        lo,hi = [x*n/(100*r) for x in shared_bounds]
        conditional = [max(-1.,lo-radius),min(1.,hi+radius)]
    bounds = [100*q*d for q,d in product(probability,conditional)]
    return dict(informative_searches=r,any_difference_probability=probability,
                mean_conditional_frequency_tv=total_variation,conditional_radius=radius,
                conditional_gap=conditional,interval_pp=[min(bounds),max(bounds)],alpha=alpha,
                assumptions='iid search pairs, independent evaluation families with fixed weights, independent axes')


def crossed_weights(blocks, sizes, count, seed):
    """Resample rows and columns independently. Keep all tasks of a family together."""
    rng = np.random.default_rng(seed)
    n = len(sizes)
    for offset in range(0, count, 256):
        length = min(count-offset, 256)
        rows = rng.multinomial(blocks, np.full(blocks, 1/blocks), size=length)
        cols = rng.multinomial(n, np.full(n, 1/n), size=length)
        yield rows, cols, blocks*(cols @ sizes)


def analyze(tasks, design, observations, *, samples=10000, seed=20261218):
    require(type(samples) is int and samples > 0, 'Invalid number of resamples')
    task_map = {v['task_id']: v['family'] for v in tasks}
    require(bool(task_map) and len(tasks)==len(task_map) and all(map(identifier, task_map)) and
            all(map(identifier, task_map.values())), 'Unique task and family labels required')
    families = sorted(set(task_map.values()))
    indexes = {f:i for i,f in enumerate(families)}
    sizes = np.array([sum(v==f for v in task_map.values()) for f in families], dtype=np.int64)
    seeds = design['seeds']
    require(seeds and all(type(s) is int for s in seeds) and len(set(seeds))==len(seeds), 'Duplicate or missing seeds')
    blocks = design['blocks']
    ids = [b['block_id'] for b in blocks]
    require(ids and all(map(identifier, ids)) and len(set(ids))==len(ids), 'Unique search block IDs required')
    bases = sorted(design['fallback_by_base'])
    require(bases and all(map(identifier, bases)) and all(map(identifier, design['fallback_by_base'].values())),
            'Predeclared fallback required per base')
    require(identifier(design['budget_unit']), 'Resource unit required')
    # One record per independent search input and base. Inspection order may differ within a pair.
    schedules, selected, by_method = set(), [], {m:Counter() for m in METHODS}
    complete = np.zeros(len(blocks),dtype=np.int64)
    used = set()
    for j, block in enumerate(blocks):
        require(set(block['bases'])==set(bases), 'Inconsistent base set')
        current = {}
        for base in bases:
            b = block['bases'][base]
            digest = b['input_sha256']
            require(isinstance(digest,str) and len(digest)==64 and all(c in '0123456789abcdef' for c in digest)
                    and digest not in schedules, 'Duplicate or invalid search input digest')
            schedules.add(digest)
            cap = b['cap']
            require(type(cap) is int and cap>=0, 'Nonnegative integer cap required')
            choices = b['methods']
            require(set(choices)==set(METHODS), 'Incomplete comparison')
            for m,c in choices.items():
                require(type(c['spent']) is int and 0<=c['spent']<=cap, 'Resource cap mismatch')
                status = c['status']
                allowed = {'certified'} if m in REVIEW else {'selected'}
                allowed |= {'exhausted','unavailable'}
                require(status in allowed,'Invalid decision status')
                fallback = status in ('exhausted','unavailable')
                if fallback:
                    require(c['config_id'] is None,'Unresolved search must not nominate a winner')
                    winner = design['fallback_by_base'][base]
                else:
                    winner = c['config_id']
                    require(identifier(winner), 'Missing configuration')
                by_method[m][status] += 1
                by_method[m]['spent'] += c['spent']
                current[base,m] = winner
                used.add((base,winner))
            if all(choices[m]['status']=='certified' for m in REVIEW):
                require(current[base,PRIMARY]==current[base,RANDOM], 'Conflicting certificates on a shared input')
            complete[j] += int(choices[PRIMARY]['status']=='certified') - int(choices[RANDOM]['status']=='certified')
        selected.append(current)

    expected = {(b,c,t,s) for (b,c),t,s in product(used,task_map,seeds)}
    seen, binary, issues = set(), {}, {}
    for row in observations:
        key = (row['base'],row['config_id'],row['task_id'],row['seed'])
        require(type(row['seed']) is int and key in expected and key not in seen, 'Duplicate or unexpected evaluation')
        seen.add(key)
        if type(row['success']) is bool and row.get('issue') is None:
            binary[key] = int(row['success'])
        else:
            require(row['success'] is None and row.get('issue') in ISSUES, 'Document every failed evaluation')
            issues[key] = row['issue']
    missing = expected - seen
    # A shared unseen result is a SINGLE bit, even across different blocks and methods.
    # Sum its coefficients before minimizing/maximizing. No complete-case deletions.
    comparisons = {}
    numerator = None
    for control in (EXTRA,RANDOM):
        totals = np.zeros((len(blocks),len(families)),dtype=np.int64)
        unresolved = Counter()
        uncertain_terms = 0
        for j, choices in enumerate(selected):
            for base,task,s in product(bases,sorted(task_map),seeds):
                left = choices[base,PRIMARY]
                right = choices[base,control]
                if left==right:
                    continue
                for cfg,sign in ((left,1),(right,-1)):
                    key = (base,cfg,task,s)
                    if key in binary:
                        totals[j,indexes[task_map[task]]] += sign * binary[key]
                    else:
                        unresolved[key] += sign
                        uncertain_terms += 1
        factor = 100/(len(blocks)*len(bases)*len(seeds)*len(tasks))
        lower,upper = [factor*(int(totals.sum())+sum(extreme(c,0) for c in unresolved.values()))
                       for extreme in (min,max)]
        comparisons[control] = dict(difference_pp=lower if lower==upper else None,
                                    full_grid_bounds_pp=[lower,upper],
                                    unidentified_terms_before_cancellation=uncertain_terms,
                                    remaining_unknown_coordinates=sum(c!=0 for c in unresolved.values()))
        if control==EXTRA and not uncertain_terms:
            numerator = totals

    coverage = 100*float(complete.mean())/len(bases)
    coverage_width = 100*math.sqrt(2*math.log(2/.025)/len(blocks))
    bounds = agreement_bound(selected,bases,sizes,comparisons[EXTRA]['full_grid_bounds_pp'])
    certification_interval = None
    success_interval = None
    if len(blocks)>=2:
        cover,success = [],[]
        for w,v,den in crossed_weights(len(blocks),sizes,samples,seed):
            cover.extend(100*(w @ complete)/(len(bases)*len(blocks)))
            if numerator is not None and len(families)>=2:
                joint = ((w @ numerator)*v).sum(axis=1)
                success.extend(100*joint/(den*len(bases)*len(seeds)))
        certification_interval = interval(cover)
        if success:
            success_interval = interval(success)
    return dict(analysis='proposed_crossed_sensitivity',search_blocks=len(blocks),families=len(families),
                tasks=len(task_map),bases=bases,replicates=seeds,resource_unit=design['budget_unit'],
                searches_per_method=len(blocks)*len(bases),methods=by_method,
                planned_unique_evaluations=len(expected),valid_unique_evaluations=len(binary),
                missing=sorted(missing),unavailable=[[*k,issues[k]] for k in sorted(issues)],
                bootstrap=dict(samples=samples,seed=seed,per_comparison_alpha=.025,
                               axes=['search block','evaluation family'],coverage_validated=False),
                primary_certification=dict(control=RANDOM,difference_pp=coverage,
                                            independent_block_bound_pp=[max(-100.,coverage-coverage_width),
                                                                        min(100.,coverage+coverage_width)],
                                            block_percentile_97_5_pp=certification_interval),
                primary_success=dict(control=EXTRA,**comparisons[EXTRA],
                                     agreement_bound=bounds,
                                     crossed_percentile_97_5_pp=success_interval),
                secondary_success=dict(control=RANDOM,**comparisons[RANDOM]))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('tasks','design','observations'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--samples',type=int,default=10000)
    parser.add_argument('--seed',type=int,default=20261218)
    args = parser.parse_args()
    sources = {k:getattr(args,k).read_bytes() for k in ('tasks','design','observations')}
    report = analyze(json.loads(sources['tasks']),json.loads(sources['design']),
                     [json.loads(s) for s in sources['observations'].splitlines() if s.strip()],
                     samples=args.samples,seed=args.seed)
    report['input_sha256'] = {k:sha256(v).hexdigest() for k,v in sources.items()}
    print(json.dumps(report,ensure_ascii=False,indent=2))
