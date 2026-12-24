"""R3 comparison only. Freeze all joint decisions before evaluating any validation outcome."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import numpy as np
from scipy.stats import binomtest

if __package__:
    from . import compare, crosscheck, paired_audit, paired_data, paired_sparse, panel, partial, replay, screen
else:
    import compare
    import crosscheck
    import paired_audit
    import paired_data
    import paired_sparse
    import panel
    import partial
    import replay
    import screen

ARMS = paired_data.ARMS
SEED = 20261223
BASIC = paired_sparse.BASIC


def calibration(cal, out):
    if cal.split != "cal" or cal.bases != panel.BASES:
        raise ValueError("Expected R3 calibration")
    if (out.parent/"choices.lock.json").exists():
        raise ValueError("Use a separate --out directory to replay a locked study")
    if cal.missing:
        panel.write(out/"calibration-incomplete.json",dict(missing=cal.missing, audit=cal.audit))
        return None, None
    tables, fixed = panel.calibration(cal)
    result = compare.calibration_report(cal,tables,fixed)
    path = out/"calibration.json"
    if path.exists() and json.loads(path.read_bytes())!=json.loads(json.dumps(result)):
        raise ValueError("Calibration changed after initial fit")
    panel.write(path,result)
    return tables, fixed


def certified_path(block, target):
    path = replay.trace(block, "adverse")
    for r, entry in enumerate(path):
        if entry["kept"] != target[r]["kept"]:
            raise ValueError("Certificate and full paths differ")
        pool = entry["pool"]
        cols = tuple(block[r][i] for i in pool)
        truth = replay.matrix(cols, 1)
        by_name = {(c.tid,c.context[-1]):(i,t) for i,col in enumerate(cols) for t,c in enumerate(col)}
        log = tuple((*by_name[e["task"],e["style"]],e["old"],e["value"]) for e in entry["reads"])
        kept = tuple(pool.index(i) for i in entry["kept"])
        screen.verify_prefix(truth, len(kept), screen.Outcome(kept, tuple(entry["scores"]),log))
    return path


def basic_scenarios(ds,tables=None,fixed=None):
    """Only actions defined on the first physical execution, including exact stopping."""
    for (base,i), block in sorted(ds.blocks.items()):
        positions = partial.unknowns(block,0)
        for word, bits in partial.assignments(positions):
            possible = partial.branch(block,positions,bits)
            row, _, paths = replay.primary(possible)
            paths["adverse"] = certified_path(possible,paths["full"])
            if tables is not None:
                methods = paired_sparse.first_methods(base,possible,paths,row,tables,fixed)
                yield dict(base=base,block=i,hypothetical=bool(positions),assignment=word,methods=methods)
                continue
            methods = {}
            for name in BASIC:
                path = paths[name]
                s = replay.summarize_trace(path)
                winner = s.pop("winner")
                hist = s.pop("path")
                metrics = dict(champion_error=int(winner!=row["full"]),
                               path_error=int(hist!=[e["kept"] for e in paths["full"]]),
                               final_h=row["final_h_by_style"][winner], **s)
                metrics["stopped_rounds"] = None
                methods[name] = dict(weights=compare.onehot(winner),metrics=metrics,transcript=path)
            yield dict(base=base,block=i,hypothetical=bool(positions),assignment=word,methods=methods)


def first_run_paths(ds, with_second=False, tables=None):
    """Sensitivity without calibration or an imputed second execution."""
    grid, summary, cases, certs = [], [], [], []
    main = None
    for tag, variant in replay.variants():
        if variant.second and not with_second:
            continue
        groups = {}
        for (base,i), block in sorted(ds.blocks.items()):
            pos = [(s,j,t,v) for s,j,t,v in partial.unknowns(block,int(variant.second))
                   if block[s][j][t].context[1]!=variant.omit]
            lines = []
            if len(pos)>paired_sparse.LIMIT:
                groups[base,i] = []
                continue
            for word, bits in partial.assignments(pos):
                possible = partial.branch(block,pos,bits)
                line, local, path = replay.primary(possible,variant)
                head = dict(base=base,block=i,hypothetical=bool(pos),assignment=word)
                grid.append(dict(variant=tag,**head,**line))
                lines.append(line)
                if tag == "main":
                    partial.independent(possible,line)
                    cases.append(dict(**head,**line,local=local,rounds=replay.evidence(possible,path)))
                    if tables is not None:
                        certs.extend(dict(**head,**r) for r in replay.certificate_rows(possible,path["full"],tables))
            groups[base,i] = lines
        stats = {name:paired_sparse.bounds([r for (base,_),r in groups.items() if name in (base,"all")])
                 for name in (*ds.bases,"all")}
        if tag=="main":
            main = stats
        for name, info in stats.items():
            row = dict(variant=tag,base=name,n=info["n"],unresolved=info["unresolved"],
                       complete=info["directly_observed"]["n"],not_enumerated=info.get("not_enumerated",0))
            for field in ("raw_error","single_error","introduced","repaired","net","lower",
                          "tied","higher","local_events","strict_local"):
                row[field+"_min"], row[field+"_max"] = (info["reachable"] or info["outer"])[field]
            row["min_pp"], row["max_pp"] = info["reachable_net_pp"] or info["outer_net_pp"]
            summary.append(row)
    return main, grid, summary, cases, certs


def one_arm(arm, ds, tables, fixed, out):
    if arm not in ARMS or ds.split!="comparison" or ds.bases!=panel.BASES:
        raise ValueError("Invalid selection cohort")
    dynamic = arm=="sketch" and tables is not None
    n = len(ds.blocks)//len(ds.bases)
    excluded = paired_sparse.blocked(ds,dynamic)
    if excluded:
        main,grid,summary,cases,certs = first_run_paths(ds,arm=="sketch",tables if dynamic else None)
        short = {(e["base"],e["block"]) for e in excluded if e["retained"]}
        omitted = {(e["base"],e["block"]) for e in excluded}
        intact = paired_sparse.selected(ds,set(ds.blocks)-omitted)
        worlds = list(partial.decision_scenarios(intact,tables,fixed) if dynamic else basic_scenarios(intact))
        worlds.extend(basic_scenarios(paired_sparse.selected(ds,short),tables,fixed))
    elif dynamic:
        main,grid,summary,cases,certs = partial.sensitivity(ds,tables)
        worlds = list(partial.decision_scenarios(ds,tables,fixed))
    else:
        main,grid,summary,cases,certs = first_run_paths(ds,arm=="sketch")
        worlds = list(basic_scenarios(ds))
    if compare.extremes(ds)["worst_case_net_pp"] != main["all"]["preregistered_net_pp"]:
        raise ValueError("Net bounds inconsistent")
    direct = [r for r in cases if not r["hypothetical"]]
    panel.rows_file(out/"sensitivity.csv",summary)
    if grid:
        panel.rows_file(out/"all-paths.csv",grid)
    panel.lines_file(out/"cases.jsonl",direct)
    panel.lines_file(out/"possible-cases.jsonl",[r for r in cases if r["hypothetical"]])
    if certs:
        panel.rows_file(out/"certificate-paths.csv",certs)
        actual = [r for r in certs if not r["hypothetical"]]
        if actual:
            panel.rows_file(out/"certificates.csv",compare.summaries_certificates(actual,ds.bases))
    groups, methods = paired_sparse.index(worlds,ds.bases,n,dynamic,excluded)
    if len(methods) != (30 if dynamic else 4):
        raise ValueError("Method count mismatch")
    coords = [dict(base=base,block=i,variables=[
        dict(round=r,style=panel.STYLES[j],task=block[r][j][t].tid,var=("A0","H0","A1","H1")[v])
        for r,j,t,v in partial.unknowns(block,None if dynamic else 0)])
        for (base,i),block in sorted(ds.blocks.items()) if partial.unknowns(block,None if dynamic else 0)]
    panel.write(out/"missing.json",dict(rows=ds.missing,ordered_assignment_keys=coords,not_enumerated=excluded,
            note="Assignments use round, style, task order, then A0,H0,A1,H1. For first-run cases retain trial 0."))
    panel.lines_file(out/"joint-choices.jsonl",worlds)
    panel.rows_file(out/"method-bounds.csv",paired_sparse.work(groups,ds.bases,methods))
    observed = [dict(base=w["base"],block=w["block"],method=name,**info)
                for w in worlds if not w["hypothetical"] and len(w["methods"])==len(methods)
                for name,info in w["methods"].items()]
    if observed:
        panel.rows_file(out/"methods-complete.csv",compare.summary_methods(observed,ds.bases))
    if excluded and dynamic:
        fully_first = paired_sparse.selected(ds,{key for key,block in ds.blocks.items()
                                                if not partial.unknowns(block,0)})
        initial = [dict(base=w["base"],block=w["block"],method=m,**detail)
                   for w in basic_scenarios(fully_first,tables,fixed) for m,detail in w["methods"].items()]
        if initial:
            panel.rows_file(out/"methods-first-only.csv",compare.summary_methods(initial,ds.bases))
    info = dict(arm=arm,blocks=n,bases=ds.bases,methods=list(methods),assignment_rows=len(worlds),
                model_blocks=len(groups),first_run_complete=len(direct),dynamic=dynamic,
                complete_for_methods=sum(len(ws)==1 and len(ws[0]["methods"])==len(methods)
                                         for ws in groups.values()),primary=main,not_enumerated=excluded,
                missing=ds.missing,ordered_assignment_keys=coords,
                choices_sha256_lf=panel.digest(out/"joint-choices.jsonl"))
    panel.write(out/"summary.json",info)
    return info,direct


def paired_inference(results, direct, *, draws=compare.NBOOT):
    """One family with four tests. Per-block bootstrap indices are common to all four groups."""
    if set(results)!=set(ARMS) or len({results[a]["blocks"] for a in ARMS})!=1:
        raise ValueError("Unmatched information conditions")
    n = results["plain"]["blocks"]
    arrays, tests, p = {}, {}, {}
    for arm in ARMS:
        cells = {(r["block"],r["base"]):r for r in direct[arm]}
        if len(cells)!=len(direct[arm]):
            raise ValueError("Repeated direct case")
        for b in panel.BASES:
            if sum(model==b for i,model in cells)!=results[arm]["primary"][b]["directly_observed"]["n"]:
                raise ValueError("Wrong number of observed cases")
        arrays[arm] = cells
    ids = [i for i in range(n) if all((i,b) in arrays[a] for a in ARMS for b in panel.BASES)]
    complete = len(ids)==n
    intervals = {}
    if ids:
        rng = np.random.Generator(np.random.PCG64(SEED))
        index = rng.integers(0,len(ids),size=(draws,len(ids)))
        values = {}
        for arm in ARMS:
            acc = []
            for b in panel.BASES:
                name = arm+"_"+b
                v = np.array([arrays[arm][i,b]["net"] for i in ids],dtype=float)
                values[name] = v
                acc.append(v)
                if complete:
                    stats = results[arm]["primary"][b]["directly_observed"]
                    x,y = stats["introduced"],stats["repaired"]
                    p[name] = float(binomtest(x,x+y).pvalue) if x+y else 1.
                    if abs(p[name]-float(crosscheck.exact(x,y)))>1e-12:
                        raise ValueError("Exact conditional test mismatch")
                    tests[name] = dict(introduced=x,repaired=y,discordant=x+y,p_exact=p[name])
                    for field in ("introduced","repaired"):
                        limits = binomtest(stats[field],n).proportion_ci(.95,method="exact")
                        tests[name][field+"_binomial95_pp"] = [100*float(limits.low),100*float(limits.high)]
            values[arm] = np.mean(acc,axis=0)
        values["sketch_minus_plain"] = values["sketch"]-values["plain"]
        for name,x in values.items():
            intervals[name] = dict(net_pp=float(100*x.mean()),
                                   percentile95_pp=np.quantile(100*x[index].mean(1),[.025,.975]).tolist())
    if complete:
        for name,val in compare.holm(p).items():
            tests[name].update(p_holm_four=val,reject_005=bool(val<=.05))
    gap = {}
    for kind in ("preregistered_net_pp","reachable_net_pp"):
        left,right = (results[a]["primary"]["all"][kind] for a in ARMS)
        if left is None or right is None:
            gap[kind] = None
            left,right = (results[a]["primary"]["all"][kind] or results[a]["primary"]["all"]["outer_net_pp"]
                          for a in ARMS)
            gap["outer_net_pp"] = [right[0]-left[1],right[1]-left[0]]
        else:
            gap[kind] = [right[0]-left[1],right[1]-left[0]]
    return dict(first_run_complete=complete, tests_enabled=complete, tests=tests,
                condition_difference_sketch_minus_plain=gap,draws=draws,seed=SEED,
                complete_four_way_blocks=ids,paired_descriptive=intervals)


def lock_files(out, files):
    return {str(p.relative_to(out)).replace("\\","/"):panel.digest(p) for p in files}


def select(cal, datasets, out=paired_data.OUT, *, draws=compare.NBOOT):
    if set(datasets)!=set(ARMS):
        raise ValueError("Both arms required")
    if datasets["plain"].audit!=datasets["sketch"].audit:
        raise ValueError("Arm captures differ")
    out.mkdir(parents=True, exist_ok=True)
    tables,fixed = calibration(cal,out/"sketch")
    summary, direct = {}, {}
    for arm in ARMS:
        summary[arm],direct[arm] = one_arm(arm,datasets[arm],tables,fixed,out/arm)
    paired = paired_inference(summary,direct,draws=draws)
    paired.update(calibration=cal.audit,comparison=datasets["plain"].audit,
                  styles=panel.STYLES,bases=panel.BASES,blocks=summary["plain"]["blocks"],
                  primary={arm:summary[arm]["primary"] for arm in ARMS})
    panel.write(out/"comparison.json",paired)
    panel.rows_file(out/"verdicts.csv",paired_data.breakdown("sketch",cal)+
                    [r for arm in ARMS for r in paired_data.breakdown(arm,datasets[arm])])
    panel.rows_file(out/"paired-cells.csv",paired_data.paired_changes(datasets))
    files = [out/n for n in ("comparison.json","verdicts.csv","paired-cells.csv")]
    for arm in ARMS:
        for name in ("summary.json","joint-choices.jsonl","cases.jsonl","possible-cases.jsonl",
                     "sensitivity.csv","missing.json","all-paths.csv","method-bounds.csv",
                     "methods-complete.csv","methods-first-only.csv","certificate-paths.csv","certificates.csv",
                     "calibration.json","calibration-incomplete.json"):
            if (out/arm/name).is_file():
                files.append(out/arm/name)
    signatures = lock_files(out,files)
    prefix = "docs/next/paired-results/"
    lock = dict(task_sha256=paired_audit.TASK_HASH,files={prefix+name:h for name,h in signatures.items()})
    target = out/"choices.lock.json"
    panel.write(target,lock)
    return paired


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("calibrate","select"))
    parser.add_argument("--out",type=Path,default=paired_data.OUT)
    args = parser.parse_args()
    cal = paired_data.load("cal")["sketch"]
    if args.stage=="calibrate":
        tables,_ = calibration(cal,args.out/"sketch")
        print(json.dumps(dict(calibration=cal.audit,dynamic_enabled=tables is not None),indent=2))
    else:
        result = select(cal,paired_data.load("comparison"),args.out)
        print(json.dumps({k:result[k] for k in ("tests_enabled","tests","paired_descriptive")},indent=2))


if __name__ == "__main__":
    main()
