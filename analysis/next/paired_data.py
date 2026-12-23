"""Read the R3 fixed panels. A plain comparison cell contains exactly A0,H0."""
from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import json

if __package__:
    from . import paired_audit, panel
else:
    import paired_audit
    import panel

ARMS = ("plain", "sketch")
OUT = panel.HOME / "paired-results"


def assemble(split, data, rows, audit):
    bases = tuple(data["models"])
    if bases != panel.BASES or tuple(data["styles"]) != panel.STYLES:
        raise ValueError("Model or tie priority changed")
    by_stage = defaultdict(list)
    for t in data["tasks"]:
        if t["split"] == split:
            by_stage[t["block"], t["stage"]].append(t)
    n = len(by_stage)//2
    cells = set(product(panel.FAMILIES, (0,1)))
    if (set(by_stage) != set(product(range(n), (0,1))) or
            any(len(g)!=6 or {(t["family"],t["harder"]) for t in g}!=cells for g in by_stage.values())):
        raise ValueError("Unbalanced block")
    arms = {}
    seen = set()
    for arm in ARMS:
        trials = [j for a,j in data["conditions"][split] if a==arm]
        if not trials:
            continue
        if trials != list(range(len(trials))) or len(trials)>2:
            raise ValueError("Invalid trial order")
        missing = []

        def observation(t, base, style):
            bits, tokens, reasons, texts = [], [], [], []
            for j in trials:
                key = "__".join((t["id"], base, arm, style, str(j)))
                r = rows[key]
                if key in seen or r["arm"] != arm or r["trial"] != j:
                    raise ValueError("Coordinate mismatch")
                seen.add(key)
                a, h = r["proxy"], r["success"]
                if h == "infra_error":
                    h = None
                if a is not None and type(a) is not bool or h is not None and type(h) is not bool:
                    raise ValueError("Nonbinary observation")
                required = split != "evaluation"
                if not required and a is not None:
                    raise ValueError("Validation unexpectedly judged")
                if h is None or required and a is None:
                    missing.append(dict(uid=key, block=t["block"], base=base, arm=arm, trial=j,
                                        missing_h=h is None, missing_a=required and a is None))
                bits.extend(int(v) if v is not None else None for v in (a,h))
                tokens.append(r["prompt_tokens"]+r["completion_tokens"]+r["judge_tokens"])
                reasons.append(r["failure_reason"])
                texts.append(r["final_answer"])
            return panel.Observation(t["id"], (base,t["family"],t["harder"],style), tuple(bits),
                                     tuple(tokens), tuple(reasons),
                                     len(texts)==2 and None not in texts and texts[0]==texts[1])

        blocks = {}
        for b in range(n):
            for base in bases:
                blocks[base,b] = tuple(tuple(tuple(observation(t,base,s) for t in by_stage[b,r])
                                              for s in panel.STYLES) for r in (0,1))
        arms[arm] = panel.Dataset(split, bases, blocks, audit, missing)
    if seen != set(rows):
        raise ValueError("Extra records outside the paired task design")
    return arms


def load(split):
    summary, rows, data = paired_audit.checked(split)
    path = paired_audit.directory(split)
    summary["sha256_lf"] = {name:panel.digest(path/name) for name in
                            ("config.snapshot.json", "episodes.jsonl", "report.json")}
    summary["committed_capture"] = json.loads((path/"config.snapshot.json").read_bytes())["commit"]
    summary["first_retained_utc"] = min(r["agent"]["time"] for r in rows.values() if r["agent"])
    summary["end_utc"] = json.loads((path/"report.json").read_bytes())["as_of"]
    summary["issues"] = dict(sorted(Counter(x for r in rows.values() for x in r["issues"]).items()))
    return assemble(split, data, rows, summary)


def breakdown(arm, ds):
    """Preserve unavailable cells and aggregate by family, difficulty, template and their crossing."""
    rows = []
    for base in ds.bases:
        all_cells = list(ds.cells(base))
        groups = [(base,"*","*","*")]
        groups += [(base,f,"*","*") for f in panel.FAMILIES]
        groups += [(base,"*",h,"*") for h in (0,1)]
        groups += [(base,"*","*",s) for s in panel.STYLES]
        groups += sorted({c.context for c in all_cells})
        for g in groups:
            cells = [c for c in all_cells if all(x=="*" or x==y for x,y in zip(g,c.context))]
            trials = [[0]] if len(cells[0].bits)==2 else [[0],[1],[0,1]]
            for ids in trials:
                pairs = [(c.bits[j*2], c.bits[j*2+1]) for j in ids for c in cells]
                counts = Counter(pairs)
                both = len(ids)==2
                judge = ds.split != "evaluation"
                def disagreements(var):
                    return sum(c.bits[var]!=c.bits[var+2] for c in cells if None not in c.bits[var::2])
                rows.append(dict(arm=arm, split=ds.split, base=base, family=g[1], harder=g[2], style=g[3],
                                 trial="both" if both else ids[0], n=len(pairs),
                                 h_yes=sum(h==1 for _,h in pairs), h_missing=sum(h is None for _,h in pairs),
                                 a_yes=sum(a==1 for a,_ in pairs) if judge else None,
                                 a_missing=sum(a is None for a,h in pairs) if judge else None,
                                 tp=counts[1,1] if judge else None, tn=counts[0,0] if judge else None,
                                 fp=counts[1,0] if judge else None, fn=counts[0,1] if judge else None,
                                 unpaired=sum(None in p for p in pairs) if judge else None,
                                 same_text=sum(c.same_text for c in cells) if both else None,
                                 a_changed=disagreements(0) if both else None,
                                 h_changed=disagreements(1) if both else None,
                                 tokens=sum(c.tokens[j] for c in cells for j in ids)))
    return rows


def paired_changes(datasets):
    """Agreement and paired shifts of A and H on the same first-run coordinates."""
    left, right = (datasets[arm] for arm in ARMS)
    if left.split!=right.split or set(left.blocks)!=set(right.blocks):
        raise ValueError("Arm misalignment")
    grouped = defaultdict(Counter)
    for (base,i), plain in left.blocks.items():
        sketch = right.blocks[base,i]
        for r,s,t in product(range(2),range(4),range(6)):
            x, y = plain[r][s][t], sketch[r][s][t]
            if x.tid!=y.tid or x.context!=y.context:
                raise ValueError("Unpaired task")
            for f in ("*",x.context[1]):
                for v in ([1] if left.split=="evaluation" else [0,1]):
                    grouped[base,f,("A","H")[v]][x.bits[v],y.bits[v]] += 1
    return [dict(base=b, family=f, score=v, n=sum(c.values()),
                 both_zero=c[0,0], both_one=c[1,1], gained=c[0,1], lost=c[1,0],
                 missing=sum(n for pair,n in c.items() if None in pair))
            for (b,f,v),c in sorted(grouped.items())]
