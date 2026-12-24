"""R3 held-out evaluation. Decisions and the published comparison files are read-only inputs."""
from __future__ import annotations

import argparse
from itertools import product
import json
from math import fsum
from pathlib import Path
import numpy as np

if __package__:
    from . import evaluate, paired_audit, paired_data, paired_sparse, panel
else:
    import evaluate
    import paired_audit
    import paired_data
    import paired_sparse
    import panel

ARMS = paired_data.ARMS


def read_lock(out):
    lock = json.loads((out/"choices.lock.json").read_bytes())
    if lock["task_sha256"] != paired_audit.TASK_HASH:
        raise ValueError("Frozen manifest mismatch")
    prefix = "docs/next/paired-results/"
    expected = {prefix+arm+"/"+file for arm in ARMS for file in ("summary.json","joint-choices.jsonl")}
    if not expected <= set(lock["files"]):
        raise ValueError("Incomplete comparison lock")
    for name,digest in lock["files"].items():
        relative = name.removeprefix(prefix)
        if relative==name or ".." in Path(relative).parts or Path(relative).is_absolute():
            raise ValueError("Invalid lock path")
        if panel.digest(out/relative)!=digest:
            raise ValueError("Comparison changed after locking")
    choices = {}
    for arm in ARMS:
        meta = json.loads((out/arm/"summary.json").read_bytes())
        path = out/arm/"joint-choices.jsonl"
        if panel.digest(path)!=meta["choices_sha256_lf"] or arm!=meta["arm"] or tuple(meta["bases"])!=panel.BASES:
            raise ValueError("Choice lock mismatch")
        with path.open(encoding="utf8") as handle:
            rows = [json.loads(line) for line in handle]
        groups, methods = paired_sparse.index(rows,meta["bases"],meta["blocks"],meta["dynamic"],meta["not_enumerated"])
        if list(methods)!=meta["methods"] or len(rows)!=meta["assignment_rows"]:
            raise ValueError("Choice shape mismatch")
        choices[arm] = (meta,groups,methods)
    return choices


def evaluation_labels(ds,family=None):
    if ds.split!="evaluation" or ds.bases!=panel.BASES:
        raise ValueError("Independent evaluation only")
    n = len(ds.blocks)//len(ds.bases)
    return np.array([[[[np.nan if c.bits[1] is None else c.bits[1] for stage in ds.blocks[b,i]
                        for c in stage[j] if family is None or c.context[1]==family]
                        for j in panel.ORDER] for b in ds.bases] for i in range(n)],dtype=float)


def identified(groups,methods,contrasts,labels,bases):
    """Common choice assignment within each comparison block, common labels across blocks.

    For any one assignment vector each estimator is linear in the four style rates.
    At a joint extremum we can therefore take all missing validation labels in a
    style to the same endpoint. This is also valid for signed differences.
    """
    scores, gaps = [], []
    observed = np.nansum(labels,axis=(0,3))
    unseen = np.isnan(labels).sum(axis=(0,3))
    total = labels.shape[0]*labels.shape[3]
    stats = {}
    for ib,b in enumerate(bases):
        keys = sorted(k for k in groups if k[0]==b)
        endpoints = [sorted({x/total,(x+y)/total}) for x,y in zip(observed[ib],unseen[ib],strict=True)]
        rates = np.array(list(product(*endpoints)))
        def candidates(key,left,right):
            # Beyond the enumeration limit the whole simplex is an outer bound.
            # Linear objectives reach their extrema at one of the four vertices.
            ws = groups[key]
            def choices(m):
                if ws and m in ws[0]["methods"]:
                    return np.array([w["methods"][m]["weights"] for w in ws])
                return np.eye(4)
            if right is None:
                return choices(left)
            if ws and left in ws[0]["methods"] and right in ws[0]["methods"]:
                return choices(left)-choices(right)
            return np.array([a-b for a,b in product(choices(left),choices(right))])
        for left,right in [*((m,None) for m in methods),*contrasts]:
            options = [candidates(key,left,right) for key in keys]
            changed = [np.any(v!=0,axis=1) for v in options]
            by_block = [v @ rates.T for v in options]
            lo = np.min(np.mean([x.min(axis=0) for x in by_block],axis=0))
            hi = np.max(np.mean([x.max(axis=0) for x in by_block],axis=0))
            stats[b,left,right] = (len(keys),100*float(lo),100*float(hi),
                                    int(sum(c.all() for c in changed)),int(sum(c.any() for c in changed)))
    for name in (*bases,"all"):
        for left,right in [*((m,None) for m in methods),*contrasts]:
            rows = [stats[b,left,right] for b in bases if name in (b,"all")]
            size = sum(r[0] for r in rows)
            low,high = [fsum(r[i] for r in rows)/len(rows) for i in (1,2)]
            if not right:
                scores.append(dict(base=name,method=left,n=size,min_pct=low,max_pct=high))
            else:
                gaps.append(dict(base=name,left=left,right=right,n=size,min_pp=low,max_pp=high,
                                 min_changed=sum(r[3] for r in rows),max_changed=sum(r[4] for r in rows)))
    return scores,gaps


def contrast_set(dynamic):
    return (*evaluate.PRIMARY,*evaluate.SECONDARY) if dynamic else evaluate.SECONDARY[:3]


def held_out(meta,groups,methods,ds,out,reps):
    if meta["arm"] not in ARMS or tuple(meta["bases"])!=ds.bases:
        raise ValueError("Unexpected validation condition")
    contrasts = contrast_set(meta["dynamic"])
    labels = evaluation_labels(ds)
    scores, gaps = identified(groups,methods,contrasts,labels,ds.bases)
    result = {}
    selected = {}
    if not ds.missing:
        if not np.array_equal(labels,evaluate.eval_array(ds)):
            raise ValueError("Inconsistent validation table")
        incomplete = {(m["base"],m["block"]) for m in meta["missing"] if m["trial"]==0}
        draws = {}
        for left,right in contrasts:
            first = {left,right} <= set(paired_sparse.FIRST)
            ids = [i for i in range(meta["blocks"]) if all(
                ((b,i) not in incomplete if first else
                 len(groups[b,i])==1 and {left,right}<=groups[b,i][0]["methods"].keys()) for b in ds.bases)]
            if not ids:
                continue

            def weights(method):
                def locked(b,i):
                    rows = {tuple(w["methods"][method]["weights"]) for w in groups[b,i]}
                    if len(rows)!=1:
                        raise ValueError("Unidentified choice on complete blocks")
                    return rows.pop()
                return np.array([[locked(b,i) for b in ds.bases] for i in ids],dtype=float)

            if len(ids) not in draws:
                draws[len(ids)] = evaluate.draws(len(ids),len(labels),reps)
            alpha = .025 if (left,right) in evaluate.PRIMARY else .05
            a,b = weights(left),weights(right)
            info = evaluate.contrast(a,b,labels,draws[len(ids)],alpha)
            # An independent marginal score identity is checked on every complete contrast.
            marginal = float(np.mean(np.sum((a-b).mean(axis=0)*labels.mean(axis=(0,3)),axis=1))*100)
            if abs(info["delta_pp"]-marginal)>1e-9:
                raise ValueError("Paired score mismatch")
            result[left+"__"+right] = dict(blocks=len(ids),block_ids=ids,**info)
            selected[left+"__"+right] = dict(left=a.sum(axis=0).tolist(),right=b.sum(axis=0).tolist())
    by_family = []
    for family in panel.FAMILIES:
        f_scores,_ = identified(groups,methods,contrasts,evaluation_labels(ds,family),ds.bases)
        by_family.extend(dict(family=family,**r) for r in f_scores)
    panel.rows_file(out/"validation-bounds.csv",scores)
    panel.rows_file(out/"contrast-bounds.csv",gaps)
    panel.rows_file(out/"validation-by-family.csv",by_family)
    return dict(arm=meta["arm"],dynamic=meta["dynamic"],locked_sha256=meta["choices_sha256_lf"],
                not_enumerated=meta["not_enumerated"],
                bound_type="outer for unenumerated decisions" if meta["not_enumerated"] else "reachable",
                validation_tasks=len(labels)*labels.shape[3],
                successes=np.nansum(labels,axis=(0,3)).astype(int).tolist(),
                unavailable=np.isnan(labels).sum(axis=(0,3)).tolist(),missing=ds.missing,
                full_panel_ranges=[row for row in gaps if row["base"]=="all"],
                complete_block_descriptive=result,selection_counts=selected)


def validate(out,choices,datasets,*,reps=evaluate.REPS):
    if set(datasets)!=set(ARMS) or datasets["plain"].audit!=datasets["sketch"].audit:
        raise ValueError("Incomplete paired validation")
    result = dict(audit=datasets["plain"].audit,resamples=reps,seed=evaluate.SEED,
                  styles=panel.STYLES,bases=panel.BASES,
                  lock_sha256=panel.digest(out/"choices.lock.json"))
    for arm in ARMS:
        result[arm] = held_out(*choices[arm],datasets[arm],out/arm,reps)
    panel.rows_file(out/"validation-verdicts.csv",
                    [r for arm in ARMS for r in paired_data.breakdown(arm,datasets[arm])])
    panel.rows_file(out/"validation-paired-cells.csv",paired_data.paired_changes(datasets))
    panel.write(out/"evaluation.json",result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=paired_data.OUT)
    args = parser.parse_args()
    locked = read_lock(args.out)
    results = validate(args.out,locked,paired_data.load("evaluation"))
    print(json.dumps({a:results[a]["full_panel_ranges"][:5] for a in ARMS},indent=2))
