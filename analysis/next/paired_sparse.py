"""R3 conservative handling of model-blocks beyond the 14-bit enumeration limit.

A missing joint vector has no probability distribution. For those blocks retain
all available primary decisions and include every remaining block in outer
bounds. Never manufacture an observation, a token count or a winner.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import product

if __package__:
    from . import compare, panel, partial, replay, screen
else:
    import compare
    import panel
    import partial
    import replay
    import screen

LIMIT = 14
BASIC = ("raw","single","full","adverse")
DYNAMIC = (*screen.PARTIAL,"adverse","two_a","two_h",*replay.DYNAMIC,
           "uniform_one",*("fixed_"+s for s in panel.STYLES),"fixed_calibration")
FIRST = tuple(m for m in DYNAMIC if m in (*screen.PARTIAL,"adverse","uniform_one","no_extra") or
              m.startswith(("review_only","fixed_")))


def first_methods(base,block,paths,reference,tables,fixed):
    """No access even to an unavailable second-run diagnostic."""
    chosen = {}
    target = [r["kept"] for r in paths["full"]]
    h = reference["final_h_by_style"]
    ref = reference["full"]
    for m in FIRST:
        if m=="uniform_one":
            random = replay.random_paths(block)
            mass = [sum((p for path,p,_ in random if path[1][0]==i),Fraction()) for i in panel.ORDER]
            weights = list(map(float,mass))
            log = [dict(path=path,probability=str(p)) for path,p,_ in random]
            metrics = dict(champion_error=float(1-mass[ref]),
                           path_error=float(sum(p for path,p,_ in random if list(path)!=target)),
                           final_h=float(sum(v*w for v,w in zip(h,mass))),review0=2,rerun=0,review1=0,
                           base_tokens=float(sum(t for _,_,t in random)),extra_tokens=0,
                           units=2,mixed_rounds=0,stopped_rounds=None)
        elif m.startswith("fixed_"):
            s=m.removeprefix("fixed_")
            i=fixed[base] if s=="calibration" else panel.STYLES.index(s)
            weights,log=compare.onehot(i),None
            metrics = dict(champion_error=int(i!=ref),path_error=None,final_h=h[i],review0=0,rerun=0,review1=0,
                           base_tokens=0,extra_tokens=0,units=0,mixed_rounds=0,stopped_rounds=None)
        else:
            log = paths[m] if m in paths else replay.trace(block,m,tables=tables)
            stats = replay.summarize_trace(log)
            if stats["rerun"] or stats["review1"]:
                raise ValueError("A first-run policy used its replication")
            winner = stats.pop("winner")
            weights = compare.onehot(winner)
            metrics = dict(champion_error=int(winner!=ref),path_error=int(stats.pop("path")!=target),
                           final_h=h[winner],**stats)
            if m not in replay.DYNAMIC:
                metrics["stopped_rounds"] = None
        chosen[m] = dict(weights=weights,metrics=metrics,transcript=log)
    return chosen


def blocked(ds,dynamic):
    result = []
    for (base,i),block in sorted(ds.blocks.items()):
        first = len(partial.unknowns(block,0))
        required = len(partial.unknowns(block)) if dynamic else first
        if required>LIMIT:
            result.append(dict(base=base,block=i,first_bits=first,required_bits=required,
                               retained=list(FIRST) if first<=LIMIT else []))
    return result


def selected(ds,keys):
    return panel.Dataset(ds.split,ds.bases,{k:b for k,b in ds.blocks.items() if k in keys},
                         ds.audit,[m for m in ds.missing if (m["base"],m["block"]) in keys])


def bounds(lines):
    """Retain exact ranges for enumerable groups and add valid outer bounds for the rest."""
    counted = [g for g in lines if g]
    if len(lines)==len(counted):
        return partial.bounds_summary(lines)
    omitted = len(lines)-len(counted)
    observed = compare.describe([g[0] for g in counted if len(g)==1])
    num = len(lines)
    unknown = num-observed["n"]
    coarse = [observed["net"]-unknown,observed["net"]+unknown]
    limits = partial.bounds_summary(counted)["reachable"] if counted else {
        key:[0,0] for key in partial.SUMMARY_KEYS}
    for field, interval in limits.items():
        maximum = 2 if field in ("actual_corrections","opened","local_events","strict_local") else 1
        interval[1] += maximum*omitted
        if field=="net":
            interval[0] -= omitted
    return dict(n=num,directly_observed=observed,unresolved=unknown,not_enumerated=omitted,
                preregistered_net_range=coarse,preregistered_net_pp=[100*x/num for x in coarse],
                reachable=None,reachable_net_pp=None,outer=limits,outer_net_pp=[100*x/num for x in limits["net"]])


def index(worlds,bases,n,dynamic,excluded):
    if not excluded:
        return partial.index_worlds(worlds,bases,n)
    all_keys = set(product(bases,range(n)))
    coverage = {(e["base"],e["block"]):tuple(e["retained"]) for e in excluded}
    if not coverage.keys()<=all_keys or len(coverage)!=len(excluded):
        raise ValueError("Unexpected coverage declarations")
    methods = DYNAMIC if dynamic else BASIC
    groups = defaultdict(list)
    for w in worlds:
        key = w["base"],w["block"]
        if key not in all_keys or tuple(w["methods"])!=coverage.get(key,methods):
            raise ValueError("Branch and coverage declaration disagree")
        groups[key].append(w)
    for b,i in sorted(all_keys):
        ws = groups[b,i]
        allowed = coverage.get((b,i),methods)
        if not allowed:
            if ws:
                raise ValueError("Expected no enumerated assignments")
            continue
        # Check each projected vector with the original exhaustive branch verifier.
        partial.index_worlds([dict(w,block=0) for w in ws],(b,),1)
    return dict(groups),methods


def work(groups,bases,methods):
    """Report observed resource denominators separately from all-block error limits."""
    if all(ws and len(ws[0]["methods"])==len(methods) for ws in groups.values()):
        return partial.resource_bounds(groups,bases,methods)
    rows = []
    for m in methods:
        observed = {k:ws for k,ws in groups.items() if ws and m in ws[0]["methods"]}
        for name in (*bases,"all"):
            subset = {k:ws for k,ws in observed.items() if name in ("all",k[0])}
            n = sum(name in ("all",b) for b,_ in groups)
            row = dict(base=name,method=m,n=len(subset),identified_champions=0)
            if subset:
                summary = partial.resource_bounds(subset,(),(m,))[0]
                row.update(summary,base=name)
            else:
                for metric in partial.RESOURCE_KEYS:
                    row[metric+"_min"] = row[metric+"_max"] = None
            row.update(full_denominator=n,not_enumerated=n-len(subset),
                       error_lower=row["champion_error_min"] or 0,
                       error_upper=(row["champion_error_max"] or 0)+n-len(subset))
            rows.append(row)
    return rows
