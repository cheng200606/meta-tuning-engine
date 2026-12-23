"""Exact consistency check on indexed bitsets. No scores, comparison results, or API access.

Constructs the optimal decision tree independently of predicted quotas. Compares
the optimum with the formula at every integral budget transition. Also runs
the actual callback policy on every ordered (prediction, truth) pair, checks
its first stable prefix on the bitset graph, and records a worst input pair.
"""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as F
from functools import cache
import json
from pathlib import Path
from time import perf_counter

if __package__:
    from . import consistency as policy, minimax
else:
    import consistency as policy
    import minimax

REPORT = Path(__file__).resolve().parents[2]/"docs/next/consistency-indexed.json"
check = minimax.check


def table(word, c, n):
    return tuple(tuple((word>>(i*n+t))&1 for t in range(n)) for i in range(c))


def exact_curves(g):
    """Budgets are integer limits on the one truthful-prediction path only."""
    size = g.size
    inf = size*g.unit+1

    @cache
    def unconstrained(state):
        if not g.graph[state]:
            return g.depth(state)*max(g.weight[x] for x in minimax.members(state))
        return min(max(unconstrained(lo),unconstrained(hi)) for lo,hi in g.graph[state])

    ordinary = unconstrained(g.root)
    curves = []
    visits = 0
    for hint in g.worlds:
        bit = 1<<hint

        @cache
        def aligned(state):
            if not state & bit:
                raise AssertionError("An off-path state entered the consistency recurrence")
            if not g.graph[state]:
                d = g.depth(state)
                return (inf,)*d+(unconstrained(state),)*(size+1-d)
            costs = [inf]*(size+1)
            for lo,hi in g.graph[state]:
                same,other = (lo,hi) if lo&bit else (hi,lo)
                off = unconstrained(other)
                for limit,value in enumerate(aligned(same)):
                    if max(off,value)<costs[limit]:
                        costs[limit] = max(off,value)
            return tuple(costs)

        values = aligned(g.root)
        opt = g.opt[hint]
        check(values[opt-1]==inf and values[opt]<inf, "incorrect minimum feasible cap")
        check(values[-1]==ordinary, "unrestricted optimum depends on advice")
        visits += aligned.cache_info().currsize
        curves.append(values)
        aligned.cache_clear()
    unconstrained.cache_clear()
    return ordinary,curves,visits


def simulate(g, forecasts, truth, alpha, allocation=0):
    """The oracle releases values only for the policy's chosen cell."""
    state = g.root
    transcript = []
    def ask(i,t):
        nonlocal state
        check(bool(g.graph[state]),"continued after certainty")
        j = i*g.n+t
        y = (truth>>j)&1
        pos = g.positive[j]
        child = state & (pos if y else ~pos)
        check(child!=state and child&(1<<truth),"repeated or inconsistent read")
        transcript.append((i,t,forecasts[i][t],y))
        state = child
        return y
    result = policy.verify(forecasts,g.k,ask,alpha,allocation=allocation)
    check(transcript==[tuple(x[:4]) for x in result.reads],"mismatched policy transcript")
    check(not g.graph[state],"stopped before stability")
    check(sum(1<<i for i in result.kept)==g.winners[truth],"incorrect set")
    return len(result.reads),result.prediction_opt


def exhaustive(c,n,k):
    g = minimax.Tables(c,n,k)
    ordinary,curves,visits = exact_curves(g)
    memo = []
    policy_runs = 0
    # All supported integer thresholds, including those not apparent in the formula.
    thresholds = {F(b,p) for p in set(g.opt) for b in range(p,g.size+1)}
    for h in g.worlds:
        pred = table(h,c,n)
        outcomes = []
        for alpha in (1,2):
            worst = (0,0)
            for x in g.worlds:
                cost,opt = simulate(g,pred,x,alpha)
                check(opt==g.opt[h],"quota size disagrees with exhaustive certificate search")
                if h==x:
                    check(opt<=cost<=opt+(alpha==2),"excess on exact prediction")
                worst = max(worst,(cost*g.weight[x],x))
                policy_runs += 1
            outcomes.append(worst)
        memo.append(outcomes)
    transitions = []
    for alpha in sorted(thresholds):
        best = max(curves[h][min(g.size,int(alpha*g.opt[h]))] for h in g.worlds)
        used,hint,truth = max((memo[h][int(alpha*g.opt[h]>=g.opt[h]+1)][0],h,
                               memo[h][int(alpha*g.opt[h]>=g.opt[h]+1)][1]) for h in g.worlds)
        ratio = policy.frontier(c,n,k,alpha)
        check(F(best,g.unit)==ratio==F(used,g.unit),"exact tree, formula or executable policy disagrees")
        if not transitions or transitions[-1]["beta"]!=str(ratio):
            transitions.append(dict(alpha=str(alpha),beta=str(ratio),forecast=hint,truth=truth,
                                    reads=int(ratio*g.opt[truth]),minimum=g.opt[truth]))
    check([(r["alpha"],r["beta"]) for r in transitions]==[
        (str(a),str(b)) for a,b in policy.staircase(c,n,k)], "unmatched jump")
    return dict(C=c,n=n,k=k,truth_tables=len(g.worlds),states=len(g.graph),matched_states=visits,
                policy_runs=policy_runs,distinct_budget_breakpoints=len(thresholds),
                ordinary=str(F(ordinary,g.unit)),staircase=transitions)


def one(args):
    row = exhaustive(*args)
    print(args,row["policy_runs"],row["matched_states"],flush=True)
    return row


def report(workers):
    jobs = [(c,n,k) for c in range(2,10) for n in range(1,9//c+1) for k in range(1,c)]
    jobs.sort(key=lambda t:-t[0]*t[1])
    if workers==1:
        rows = list(map(one,jobs))
    else:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            rows = list(pool.map(one,jobs))
    rows.sort(key=lambda r:(r["C"],r["n"],r["k"]))
    totals = {key:sum(r[key] for r in rows) for key in
              ("truth_tables","states","matched_states","policy_runs","distinct_budget_breakpoints")}
    return dict(check="indexed zero-error trees and first certifying prefixes",max_cells=9,
                encoding="cell (i,t) is bit i*n+t, zero-based",
                dimensions=len(rows),totals=totals,results=rows)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--workers",type=int,default=1)
    opts = parser.parse_args()
    start = perf_counter()
    result = report(opts.workers)
    if opts.write:
        REPORT.write_text(json.dumps(result,indent=2)+"\n",encoding="utf8",newline="\n")
    check(result==json.loads(REPORT.read_bytes()),"stored consistency report differs")
    print(result["totals"],"seconds",round(perf_counter()-start,1))
