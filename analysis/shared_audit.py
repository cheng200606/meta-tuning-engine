"""One human verdict scores every judge on a trajectory. Development data only."""
from collections import Counter
from fractions import Fraction
from functools import lru_cache
import hashlib
import json
from math import comb
import numpy as np
from arb_audit import read_dev, REVISION, MODELS
from arb_variants import JUDGES
from forecast_audit import rank

RANDOM_SEED = 428315
DRAWS = 20000


def checks(votes, k):
    if not votes or not 0 < k < len(votes[0]):
        raise ValueError('Invalid shared contest')
    c = len(votes[0])
    if any(len(row)!=c or any(x not in (0,1) for x in row) for row in votes):
        raise ValueError('Missing or invalid vote')
    return c


def quotas(votes, c):
    return {(i,j): (sum(row[i]!=row[j] for row in votes) + int(i>j)+1)//2
            for i in range(c) for j in range(c) if i!=j}


def shared_order(votes, k, method, read):
    """Never attempt to infer truth at omitted rows; they have equal payoffs."""
    c = checks(votes,k)
    if method not in ('id','split','boundary'):
        raise ValueError('Unknown order')
    pending = {t for t,row in enumerate(votes) if len(set(row))>1}
    needs = quotas(votes, c)
    scores = [0]*c
    trace = []
    while True:
        kept = rank(scores,k)
        open_pairs = [(i,j) for i in kept for j in range(c) if j not in kept and needs[i,j]>0]
        if not open_pairs:
            return tuple(sorted(kept)), trace

        def priority(t):
            if method=='split':
                return abs(2*sum(votes[t])-c), t
            if method=='boundary':
                return -sum(votes[t][i]!=votes[t][j] for i,j in open_pairs), t
            return 0,t
        t = min(pending,key=priority)
        pending.remove(t)
        y = read(t)
        if y not in (0,1):
            raise ValueError('Missing verdict')
        trace.append(t)
        for i,x in enumerate(votes[t]):
            if x == y:
                scores[i] += 1
                for j,a in enumerate(votes[t]):
                    if y != a:
                        needs[i,j] -= 1


def full_problem(votes, truth, k):
    """Construct a hindsight multicover. Used for costing only."""
    c = checks(votes,k)
    if len(votes)!=len(truth) or any(x not in (0,1) for x in truth):
        raise ValueError('Invalid reference')
    scores = [sum(y==row[i] for row,y in zip(votes,truth)) for i in range(c)]
    target = sorted(rank(scores,k))
    informative = [t for t,row in enumerate(votes) if len(set(row))>1]
    pairs = [(i,j) for i in target for j in range(c) if j not in target]
    need = quotas(votes,c)
    support = np.asarray([[int(votes[t][i]==truth[t]!=votes[t][j]) for t in informative] for i,j in pairs])
    q = np.array([need[p] for p in pairs])
    if np.any(q>support.sum(axis=1)):
        raise ValueError('Reference ranking cannot be certified')
    # Marginal baseline demands that fixed score gap dominates all remaining cells.
    marginal = np.asarray([[1 + int(votes[t][i]==truth[t])-int(votes[t][j]==truth[t])
                            for t in informative] for i,j in pairs])
    independent = np.array([len(informative)+int(i>j) for i,j in pairs])
    return scores, target, informative, support, q, marginal, independent


def minimum_cover(support,q):
    from scipy.optimize import milp, Bounds, LinearConstraint
    if not q.any():
        return 0
    n = support.shape[1]
    solver = milp(c=np.ones(n), integrality=np.ones(n), bounds=Bounds(0,1),
                  constraints=LinearConstraint(support,q,np.inf), options={'mip_rel_gap':0.0})
    if solver.status!=0 or not solver.success:
        raise ValueError('Uncertified cover')
    chosen = np.rint(solver.x).astype(int)
    if (np.any((chosen!=0)&(chosen!=1)) or np.any(support@chosen<q) or
            abs(chosen.sum()-solver.fun)>1e-7 or abs(chosen.sum()-solver.mip_dual_bound)>1e-7):
        raise ValueError('Invalid primal or dual bound')
    return int(chosen.sum())


def exact_distribution(matrix, quota):
    """Count certified subsets by omissions. Exponential worst case; small panels only."""
    n = matrix.shape[1]
    groups = sorted(Counter(tuple(map(int,col)) for col in matrix.T).items(),
                    key=lambda pair: -sum(pair[0]))
    slack = tuple(map(int,matrix.sum(axis=1)-quota))
    if min(slack)<0:
        raise ValueError('Infeasible coverage')

    @lru_cache(None)
    def count(pos, remaining):
        if pos==len(groups):
            return (1,)
        vector,size = groups[pos]
        limit = min([size]+[x//v for x,v in zip(remaining,vector) if v])
        hist = Counter()
        for skipped in range(limit+1):
            residual = tuple(x-v*skipped for x,v in zip(remaining,vector))
            for more,ways in enumerate(count(pos+1,residual)):
                hist[skipped+more] += ways*comb(size,skipped)
        return tuple(hist[i] for i in range(max(hist)+1))

    totals = count(0,slack)
    count.cache_clear()
    # The suffix of a uniform order is a uniform subset of the same size.
    saved = sum((Fraction(mass,comb(n,i)) for i,mass in enumerate(totals) if i),Fraction())
    return dict(minimum=n+1-len(totals), uniform=float(n-saved), fraction=str(n-saved),
                certified_by_omitted_size=totals)


def stopping_times(matrix, quota, orders):
    # For a fixed truth the reference top k is certified exactly when
    # every pair has accumulated its quota. Prefix sums are monotone.
    if not quota.any():
        return np.zeros(len(orders),dtype=int)
    if orders.shape[1] != matrix.shape[1] or np.any(quota>matrix.sum(axis=1)):
        raise ValueError('Uncertifiable order')
    depth = np.zeros(len(orders),dtype=int)
    for row,q in zip(matrix,quota):
        if q:
            depth = np.maximum(depth,1+np.argmax(np.cumsum(row[orders],axis=1)>=q,axis=1))
    return depth


def replay(votes, truth, k, rng, draws=DRAWS):
    scores, target, useful, matrix, q, marginal, ind = full_problem(votes,truth,k)
    n = len(useful)
    optimum = minimum_cover(matrix,q)
    exact = dict(shared=exact_distribution(matrix,q), independent=exact_distribution(marginal,ind))
    if exact['shared']['minimum']!=optimum:
        raise ValueError('Set counting and integer optimization disagree')
    counts = {}
    for method in ('id','split','boundary'):
        group, trace = shared_order(votes,k,method,truth.__getitem__)
        # For the weaker stopping rule only, finish after the common
        # prefix in ID order (split continues using its static priority).
        rest = sorted(set(useful)-set(trace))
        if method == 'split':
            rest.sort(key=lambda t:abs(2*sum(votes[t])-len(votes[0])))
        order = np.array([[useful.index(t) for t in trace+rest]],dtype=int)
        weaker = int(stopping_times(marginal,ind,order)[0])
        if list(group)!=target or int(stopping_times(matrix,q,order)[0]) != len(trace):
            raise ValueError('Inconsistent observed ranking')
        if not optimum<=len(trace)<=weaker:
            raise ValueError('Inconsistent query bounds')
        counts[method] = dict(shared=len(trace),independent=weaker,
                              trace_sha256=hashlib.sha256(json.dumps(trace).encode()).hexdigest())
    random = {'shared':[], 'independent':[]}
    for start in range(0,draws,1000):
        order = np.array([rng.permutation(n) for _ in range(min(draws-start,1000))])
        a,b = stopping_times(matrix,q,order), stopping_times(marginal,ind,order)
        if np.any(a>b) or np.any(a<optimum):
            raise ValueError('Invalid random-order bounds')
        random['shared'].extend(a.tolist())
        random['independent'].extend(b.tolist())
    for name, seq in random.items():
        counts.setdefault('uniform',{})[name] = dict(total=sum(seq), sum_of_squares=sum(x*x for x in seq),
                                                    mean=sum(seq)/draws, mc_se=round(float(np.std(seq,ddof=1)/draws**0.5),8))
    return dict(trajectories=len(votes), disagreements=n, correct=scores, selected=target,
                minimum=optimum, exact=exact, orders=counts)


def read_panels():
    """Align public dev rows once, keeping the fixed judge order for both studies."""
    raw, meta = zip(*(read_dev(judge_id=key) for key in JUDGES))
    blocks = {}
    for d in sorted(raw[0]):
        cases = sorted(set.intersection(*(set(g[d]) for g in raw)))
        units = []
        for tid in cases:
            for i in range(len(MODELS)):
                triple = [g[d][tid][i] for g in raw]
                if len({(a,h) for a,j,h in triple})!=1:
                    raise ValueError('Nonidentical references')
                units.append(([j for a,j,h in triple],triple[0][2]))
        blocks[d] = units
    return blocks, meta


def run():
    rng = np.random.default_rng(RANDOM_SEED)
    blocks, meta = read_panels()
    rows = [item for units in blocks.values() for item in units]
    if len(rows)!=147:
        raise ValueError('Changed intersection')

    def run_case(units, indices, k=1):
        return replay([[row[i] for i in indices] for row,y in units],[y for row,y in units],k,rng)
    all_ids = list(range(len(JUDGES)))
    main = {k:run_case(rows,all_ids,k) for k in (1,2)}
    by_domain = {d:run_case(units,all_ids) for d,units in blocks.items()}
    views = {}
    for stem in ('gpt-4o-mini','gpt-4o','claude-3.7-sonnet','qwen-2.5-vl'):
        ids = [i for i,j in enumerate(JUDGES) if j in (stem,stem+'-noscreen',stem+'-noaxtree')]
        views[stem]=dict(indices=ids,result=run_case(rows,ids))
    return dict(revision=REVISION, manifests=[x['manifest_sha256'] for x in meta],
                judges=JUDGES, seed=RANDOM_SEED, draws=DRAWS, pooled=main, domains=by_domain, views=views)


if __name__ == '__main__':
    print(json.dumps(run(),indent=2))
