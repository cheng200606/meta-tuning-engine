"""Supplementary full-cohort top-1 and top-2 verification. No search or paid calls.

Each table is scored before any totals are combined. Rejected tables retain a
coordinate and an outer interval. The online procedures receive one callable.
"""
from __future__ import annotations

from collections import defaultdict
from fractions import Fraction as F
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import consistency as c, decision, guarded, paired_data, panel, screen
else:
    import consistency as c
    import decision
    import guarded
    import paired_data
    import panel
    import screen

OUT = panel.HOME/"frontier"
PLANS = ("layer_exact","layer_threshold","switch_exact","switch_threshold")
ALL = (*PLANS,"sequential",*screen.CERTS,"uniform","minimum","available")


def one(prior,truth,k):
    """Replay public priors with logged single-cell reveals and separate post-hoc checks."""
    forecast = tuple(tuple(int(x>=.5) for x in col) for col in prior)
    C,n = c.validate(forecast,k)
    if (C,n)!=c.validate(truth,k):
        raise ValueError("Score matrix shape mismatch")
    d = c.steps(C,n,k)[0]
    alpha = c.threshold(C,n,k)
    opt = screen.hindsight(truth,k)
    if opt["minimum"]!=c.allocations(truth,k)[0].size:
        raise AssertionError("Minimum disagrees with threshold count")
    reference = screen.top(tuple(map(sum,truth)),k)
    common = dict(C=C,n=n,k=k,reference=" ".join(map(str,reference)),
                  prediction_wrong=sum(x!=y for a,b in zip(forecast,truth) for x,y in zip(a,b)),
                  exact_set=int(c.top(tuple(map(sum,forecast)),k)==reference),
                  alpha_star=str(alpha),beta_exact=str(c.frontier(C,n,k)),ordinary=str(d),**opt)
    output = {}
    for method in ALL[:-3]:
        queries = []
        switch = None
        limit = None
        def ask(i,t):
            queries.append((i,t))
            return truth[i][t]
        if method in PLANS:
            a = alpha if method.endswith("threshold") else F(1)
            limit = c.frontier(C,n,k,a)
            result,switch = guarded.play(prior,k,ask,a,release=method.startswith("switch"))
            if common["prediction_wrong"]==0 and len(queries)>a*opt["minimum"]:
                raise AssertionError("Consistency bound violated")
        elif method=="sequential":
            result = guarded.sequential(forecast,k,ask)
            limit = d
        else:
            result = screen.certify(forecast,k,method,ask,prior)
        screen.verify_prefix(truth,k,result)
        if queries!=[(i,t) for i,t,x,y in result.reads]:
            raise AssertionError("Uncharged access")
        if result.kept!=reference or not opt["minimum"]<=len(queries)<=C*n:
            raise AssertionError("Certificate error")
        if limit is not None and F(len(queries),opt["minimum"])>limit:
            raise AssertionError("Theoretical worst-case bound exceeded")
        output[method]=len(queries)
        output[method+"_order"]=" ".join(f"{i}.{t}" for i,t in queries)
        if method.startswith("switch"):
            output[method+"_after"]=switch
    return {**common,**output}


def summary(rows,missing):
    groups = defaultdict(list)
    absent = defaultdict(list)
    for items,target in ((rows,groups),(missing,absent)):
        for row in items:
            key = row["source"],row["signal"],row["k"]
            target[key].append(row)
    totals,pairs = [],[]
    for source,signal,k in sorted(groups.keys()|absent.keys()):
        key = source,signal,k
        tables,omitted = groups[key],absent[key]
        head = dict(source=source,signal=signal,k=k,tables=len(tables),omitted=len(omitted))
        for method in ALL:
            reads = [F(r["uniform_fraction"]) if method=="uniform" else F(r[method]) for r in tables]
            total = sum(reads,F(0))
            best = sum(t["minimum"] for t in tables)
            ratio = max((x/t["minimum"] for t,x in zip(tables,reads)),default=None)
            totals.append(dict(**head,method=method,reads=float(total),fraction=str(total),
                               excess=float(total-best),worst_observed_ratio=float(ratio) if ratio else None,
                               min_all=float(total+sum(t["lower"] for t in omitted)),
                               max_all=float(total+sum(t["upper"] for t in omitted)),
                               switches=sum(r[method+"_after"] is not None for r in tables)
                               if method.startswith("switch") else None))
        for variant in ("exact","threshold"):
            left="switch_"+variant
            for right in ("layer_"+variant,"cas","replan","replan_shared"):
                differences=[t[left]-t[right] for t in tables]
                pairs.append(dict(**head,left=left,right=right,fewer=sum(x<0 for x in differences),
                                  equal=differences.count(0),more=sum(x>0 for x in differences),
                                  total_difference=sum(differences)))
    return totals,pairs


def local(source,ds,tables,calibration):
    for (base,b),block in sorted(ds.blocks.items()):
        for r,stage in enumerate(block):
            missing = [(x.tid,x.context[-1]) for col in stage for x in col if None in x.bits[:2]]
            for signal in (("A0","calibrated") if tables is not None else ("A0",)):
                head = dict(source=source,signal=signal,base=base,block=b,round=r,
                            calibration_labels=calibration if signal=="calibrated" else 0)
                if missing:
                    yield head,None,None,missing
                    continue
                def p(cell):
                    if signal=="A0":
                        return cell.bit(0)
                    forecast = decision.initial(tables["joint"][cell.context],cell.bit(0))
                    return decision.posterior(forecast,"first")[0]
                prior = tuple(tuple(p(x) for x in col) for col in stage)
                truth = tuple(tuple(x.bit(1) for x in col) for col in stage)
                yield head,prior,truth,[]


def externally_scored():
    """Read only the checksummed public sources with the original immutable loaders."""
    sys.path.insert(0,str(panel.ROOT/"analysis"))
    import airline_replay as air
    import mobile_audit as mob
    flights,_ = air.load()
    for i,b in enumerate(air.MODELS):
        for j in range(3):
            def vals(name):
                return tuple(tuple(map(int,col)) for col in flights[name][i,:,j,:])
            yield (dict(source="airline",signal="A",base=b,block=j,round=0,calibration_labels=0),
                   vals("A"),vals("H"),[])
    cells,items,_ = mob.load()
    agents = sorted({r["agent"] for r in items})
    for domain in sorted({d for d,t in cells}):
        rates,meta = mob.calibrate(items,domain)
        subset = [(t,r) for (d,t),r in sorted(cells.items()) if d==domain]
        selected = [r for t,r in subset if len(r)==len(agents)]
        prior = tuple(tuple(float(rates.get(mob.bucket(r[b]),F(1,2))) for r in selected) for b in agents)
        truth = tuple(tuple(int(r[b]["success"]) for r in selected) for b in agents)
        yield (dict(source="mobile",signal="domain_out",base=domain,block=0,round=0,
                    calibration_labels=meta["source_labels"]),prior,truth,[])


def sources(name):
    if name=="archive":
        yield from externally_scored()
    elif name=="r2":
        cal = panel.load("cal")
        yield from local("r2",panel.load("comparison"),panel.calibration(cal)[0],cal.audit["saved"])
    elif name=="r3":
        cal = paired_data.load("cal")["sketch"]
        cohort = paired_data.load("comparison")
        yield from local("r3_plain",cohort["plain"],None,0)
        fitted = None if cal.missing else panel.calibration(cal)[0]
        yield from local("r3_sketch",cohort["sketch"],fitted,cal.audit["saved"])
    else:
        raise ValueError("Unknown table source")


def run(name,out):
    rows,missing = [],[]
    for head,prior,truth,holes in sources(name):
        for k in (1,2):
            if holes:
                missing.append(dict(**head,k=k,coordinates=holes,lower=6*k,upper=24))
            else:
                rows.append(dict(**head,**one(prior,truth,k)))
    totals,pairs = summary(rows,missing)
    out.mkdir(exist_ok=True,parents=True)
    if rows:
        panel.rows_file(out/"paths.csv",rows)
    panel.write(out/"excluded.json",missing)
    panel.rows_file(out/"counts.csv",totals)
    panel.rows_file(out/"paired.csv",pairs)
    result = dict(cohort=name,table_cuts_with_signals=len(rows),excluded=len(missing),
                  forecast_exact=sum(t["prediction_wrong"]==0 for t in rows),
                  original_problem_repeated_with_different_k_and_signals=True,
                  checked_paths=len(rows)*(len(ALL)-3),
                  sha256_lf={f:panel.digest(out/f) for f in
                             ("paths.csv","excluded.json","counts.csv","paired.csv") if (out/f).exists()})
    panel.write(out/"checks.json",result)
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source",choices=("r2","r3","archive"))
    parser.add_argument("--out",type=Path,default=OUT)
    args=parser.parse_args()
    print(json.dumps(run(args.source,args.out/args.source),indent=2))
