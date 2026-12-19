"""Post hoc stability grid. Each point reuses the same 1,200 public Airline episodes."""
from hashlib import sha256
from itertools import permutations, product
import json

import numpy as np
import airline_replay as ar

ORDERS = list(permutations(ar.PRIORITY))
PARTITIONS = 256
FIELDS = ['initial','review','rerun','full_pair']
CONTRASTS = {
    'review_minus_rerun': (0,1,-1,0),
    'change_criterion_single': (-1,1,0,0),
    'change_criterion_pair': (0,0,-1,1),
    'extra_execution_A': (-1,0,1,0),
    'extra_execution_H': (0,-1,0,1),
    'interaction': (1,-1,-1,1),
}


def partition(j):
    order = sorted(range(ar.SIZE),key=lambda t:sha256(f'airline-v9-stress:{j}:{t}'.encode()).digest())
    return [sorted(order[f::5]) for f in range(5)]


def count_grid(methods, held, parts):
    """Apply the same partition and tie order to all four cells of the factorial."""
    # Stages 1 and 2 consist of two distinct folds. Each task is assigned to one fold.
    masks = np.zeros((len(parts),5,ar.SIZE),dtype=np.int16)
    for i, folds in enumerate(parts):
        for k, ids in enumerate(folds):
            masks[i,k,ids] = 1
    ar.require(np.all(masks.sum(axis=1)==1) and np.all(masks.sum(axis=2)==10), 'Incomplete folds')
    data = np.stack([methods[k] for k in FIELDS]+[held])
    # Partition, fold, method, base, trial order, configuration.
    totals = (masks @ data.reshape(-1,ar.SIZE).T).reshape(len(parts),5,*data.shape[:-1])
    votes, valid = totals[:,:,:4],totals[:,:,4:5]
    first = np.roll(votes,-1,axis=1)+np.roll(votes,-2,axis=1)
    second = np.roll(votes,-3,axis=1)+np.roll(votes,-4,axis=1)
    records = []
    for order in ORDERS:
        _,win = ar.choose(first,second,order)
        earned = np.take_along_axis(np.broadcast_to(valid,first.shape),win[...,None],axis=-1)[...,0]
        correct = earned.sum(axis=(1,3,4))
        different = (win[:,:,1]!=win[:,:,2]).sum(axis=(1,2,3))
        nonzero = (earned[:,:,1]!=earned[:,:,2]).sum(axis=(1,2,3))
        ar.require(np.all(different>=nonzero), 'Equal deployment produced different outcomes')
        records.append(np.column_stack([correct,different,nonzero]))
    return np.stack(records,axis=1)


def contrasts(cells):
    stats = {key:cells[...,:4]@np.array(vec) for key,vec in CONTRASTS.items()}
    ar.require(np.array_equal(stats['review_minus_rerun'],
               stats['change_criterion_single']-stats['extra_execution_A']), 'Invalid decomposition')
    ar.require(np.array_equal(stats['interaction'],stats['extra_execution_H']-stats['extra_execution_A']),
               'Invalid interaction')
    return stats


def describe(v, scale):
    return dict(n=int(v.size),negative=int((v<0).sum()),zero=int((v==0).sum()),
                positive=int((v>0).sum()),mean=round(float(v.mean()*scale),8),
                five_numbers=(np.quantile(v,[0,.25,.5,.75,1],method='linear')*scale).round(8).tolist())


def screening(panel):
    result = []
    h = panel['H']
    for ka,kp in product(('A','A_strict'),('P','P_strict')):
        a, p = panel[ka],panel[kp]
        for include_ties in (False,True):
            flag = a!=p
            if include_ties:
                flag |= (panel['A']!=panel['A_strict']) | (panel['P']!=panel['P_strict'])
            error = a!=h
            result.append(dict(initial=ka,other=kp,also_check_ties=include_ties,
                               flagged=int(flag.sum()),disagreements=int(error.sum()),
                               covered=int((flag&error).sum()),missed=int((~flag&error).sum()),
                               recall_pct=round(100*float(np.sum(flag&error))/int(error.sum()),8)
                               if error.any() else None))
    return result


def report():
    panel, _ = ar.load()
    methods, held = ar.scores(panel)
    folds = [partition(i) for i in range(PARTITIONS)]
    ar.require(len({tuple(map(tuple,f)) for f in folds})==len(folds), 'Duplicate partition')
    raw = count_grid(methods,held,[ar.split(),*folds])
    base = ar.path_summary(methods,held,ar.split())
    ar.require(raw[0,0,:4].tolist()==[base['methods'][k]['successes'] for k in FIELDS], 'Primary check')
    cells = raw[1:]
    stats = contrasts(cells)
    diff = stats['review_minus_rerun']
    switch = lambda axis:int(((diff.min(axis=axis)<0)&(diff.max(axis=axis)>0)).sum())
    return dict(scope='post hoc diagnostic, shared public airline episodes',
                source=ar.CHECK, task_folds=folds, priorities=[''.join(map(str,v)) for v in ORDERS],
                columns=FIELDS+['different_decisions','different_validation_counts'],
                comparisons=60, denominator=600,
                observed_main=raw[0,0].tolist(),
                sensitivity_pp={k:describe(v,1/6) for k,v in stats.items()},
                decision_counts=describe(cells[...,4],1),score_counts=describe(cells[...,5],1),
                partition_sign_changes_with_priority=switch(1),
                priority_sign_changes_with_partition=switch(0),
                thresholds=screening(panel),
                values=cells.tolist())


if __name__=='__main__':
    print(json.dumps(report(),separators=(',',':')))
