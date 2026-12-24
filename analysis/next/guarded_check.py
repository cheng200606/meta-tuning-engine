"""Brute-force the adaptive switch on every binary forecast and table through eight cells."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction as F
import json
from pathlib import Path

if __package__:
    from . import consistency as c, consistency_check, guarded, minimax, screen
else:
    import consistency as c
    import consistency_check
    import guarded
    import minimax
    import screen

FILE = Path(__file__).resolve().parents[2]/"docs/next/guarded-indexed.json"


def check_case(args):
    C,n,k = args
    game = minimax.Tables(C,n,k)
    tables = [consistency_check.table(x,C,n) for x in game.worlds]
    frontier = c.threshold(C,n,k)
    records = []
    for alpha in (F(1),frontier):
        guaranteed = c.frontier(C,n,k,alpha)
        worst,switched,runs = F(0),0,0
        for h,prediction in enumerate(tables):
            # A deterministic range of probabilities with the advertised threshold.
            def prob(i,t,y):
                z = (7*i+5*t+3*h+1)%5
                return .50+z*.125 if y else .49-z*.12
            prior = tuple(tuple(prob(i,t,y) for t,y in enumerate(col)) for i,col in enumerate(prediction))
            for x,truth in enumerate(tables):
                state = game.root
                access = []
                def ask(i,t):
                    nonlocal state
                    if not game.graph[state]:
                        raise AssertionError("Queried after stability")
                    y = truth[i][t]
                    allowed = game.positive[n*i+t]
                    child = state & (allowed if y else ~allowed)
                    if state==child or not (child&(1<<x)):
                        raise AssertionError("Uncharged or repeated bit")
                    access.append((i,t,prediction[i][t],y))
                    state = child
                    return y
                decision,cut = guarded.play(prior,k,ask,alpha)
                if game.graph[state] or tuple(access)!=decision.reads or sum(1<<i for i in decision.kept)!=game.winners[x]:
                    raise AssertionError("Incorrect stopping, order or membership")
                ratio = F(len(access),game.opt[x])
                if ratio>guaranteed or (h==x and ratio>alpha):
                    raise AssertionError((C,n,k,h,x,ratio,alpha,guaranteed))
                if cut is not None:
                    ruled = {i for i,t,p,y in access[:cut] if y==int(k>C-k)}
                    if guarded.lower_bound(C,n,k,ruled)>game.opt[x]:
                        raise AssertionError("Invalid minimum bound at transition")
                switched += int(cut is not None)
                worst = max(worst,ratio)
                runs += 1
        if worst!=guaranteed:
            raise AssertionError("Worst ratio is inconsistent with the minimax lower bound")
        records.append(dict(alpha=str(alpha),beta=str(worst),runs=runs,switched=switched))
    print(args,"ok",flush=True)
    return dict(C=C,n=n,k=k,results=records)


def report(workers):
    jobs = [(C,n,k) for C in range(2,9) for n in range(1,8//C+1) for k in range(1,C)]
    jobs.sort(key=lambda t:-t[0]*t[1])
    with ProcessPoolExecutor(max_workers=workers) as pool:
        rows = list(pool.map(check_case,jobs))
    rows.sort(key=lambda r:(r["C"],r["n"],r["k"]))
    return dict(max_cells=8,designs=len(rows),runs=sum(v["runs"] for r in rows for v in r["results"]),
                counts_include_equal_parameters=True,cases=rows)


if __name__=="__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workers",type=int,default=1)
    parser.add_argument("--write",action="store_true")
    options = parser.parse_args()
    info = report(options.workers)
    if options.write:
        FILE.write_text(json.dumps(info,indent=2)+"\n", encoding="utf8", newline="\n")
    if json.loads(FILE.read_bytes())!=info:
        raise ValueError("Frozen switch checks differ")
    print(info["designs"],info["runs"])
