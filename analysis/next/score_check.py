"""Independent exact audit of locked selection scores, including common missing labels.

No fitting, ranking, numerical array library or access to the original selector.
Uses each joint choice once, and treats a shared validation label as the same
variable in both methods and across all comparison blocks.
"""
from collections import Counter, defaultdict
import csv
from fractions import Fraction as F
from itertools import product
import json
from pathlib import Path

if __package__:
    from . import crosscheck as c
else:
    import crosscheck as c

ROOT = Path(__file__).resolve().parents[2]
require = c.require
MODEL_GROUPS = (*c.MODELS, "all")
BASE_CONTRASTS = (("single", "raw"), ("single", "full"), ("full", "raw"))
DYNAMIC = (("adaptive", "review_only"), ("adaptive", "rerun_only"))
TOL = F(1, 10**9)


def distribution(method, record):
    weights = record["weights"]
    require(len(weights) == len(c.STYLES) and all(type(x) in (int, F) and 0 <= x <= 1 for x in weights),
            "invalid published probabilities")
    if method == "uniform_one":
        exact = [F(0)]*4
        for trajectory in record["transcript"]:
            prob = F(trajectory["probability"])
            require(prob > 0, "invalid reference path probability")
            exact[trajectory["path"][1][0]] += prob
        require(all(abs(p-q) <= c.TOL for p,q in zip(weights, exact)), "path mass mismatch")
    else:
        require(all(x in (0, 1) for x in weights), "unexpected stochastic decision")
        exact = list(map(F, weights))
    require(sum(exact) == 1, "distribution does not sum to one")
    return tuple(exact)


def read_branches(path, blocks, expected_methods, meta=None):
    entries = defaultdict(dict)
    names = set(meta["methods"]) if meta else None
    restricted = {(r["base"],r["block"]):set(r["retained"]) for r in
                  (meta or {}).get("not_enumerated",[])}
    for row in c.records(path):
        key = row["base"], row["block"]
        word = row["assignment"]
        require(type(word) is str and set(word) <= {"0", "1"} and word not in entries[key]
                and row["hypothetical"] is bool(word), "duplicate or invalid assignment")
        if names is None:
            names = set(row["methods"])
        require(set(row["methods"]) == restricted.get(key,names), "method coverage differs across assignments")
        options = {name: distribution(name, value) for name, value in row["methods"].items()}
        require(options["adverse"] == options["full"], "exact method changed winner")
        entries[key][word] = options
    for key, available in restricted.items():
        require(available<=names,"unexpected method")
        if not available:
            require(key not in entries,"invented choices on unenumerated block")
            entries[key] = {"":{}}
    require(set(entries) == set(product(c.MODELS, range(blocks))), "wrong comparison block indices")
    require(len(names) == expected_methods, "unexpected method count")
    for words in entries.values():
        n = len(next(iter(words)))
        require(all(len(w) == n for w in words) and len(words) == 1 << n, "incomplete assignment set")
    return {k:list(opts.values()) for k, opts in entries.items()}, names


def rate_vertices(raw_rows, expected_tasks):
    good, unknown, count = Counter(), Counter(), Counter()
    seen = set()
    for row in raw_rows:
        key = row["base"], row["config_id"]
        address = key, row["task_id"]
        require(row["trial"] == 0 and address not in seen, "nonunique validation cell")
        seen.add(address)
        count[key] += 1
        if row["success"] == "infra_error":
            unknown[key] += 1
        else:
            require(type(row["success"]) is bool, "nonbinary validation cell")
            good[key] += int(row["success"])
    require(set(count) == set(product(c.MODELS, c.STYLES)) and set(count.values()) == {expected_tasks},
            "unequal validation denominators")
    def ends(key):
        return sorted({F(good[key], expected_tasks), F(good[key]+unknown[key], expected_tasks)})
    return {b:list(product(*(ends((b, style)) for style in c.STYLES))) for b in c.MODELS}


def bounds(entries, vertices, methods, contrasts):
    """Extrema are attained at vertices, since every fixed choice yields a linear function."""
    per_model = {}
    for base in c.MODELS:
        selected = [opts for (b,i),opts in entries.items() if b == base]
        n = len(selected)
        require(n > 0, "no model-blocks")
        all_pairs = [(m,None) for m in sorted(methods)] + list(contrasts)
        require(len(set(all_pairs)) == len(all_pairs), "duplicate comparison")
        by_pair = defaultdict(list)
        for rates in vertices[base]:
            def score(w):
                return sum(p*s for p,s in zip(w,rates,strict=True))
            scores = [[{m:score(ws) for m,ws in world.items()} for world in opts] for opts in selected]
            for left,right in all_pairs:
                def extrema(r,m):
                    if m is None:
                        return [0]
                    return [r[m]] if m in r else [min(rates),max(rates)]
                values = [[u-v for r in group for u,v in product(extrema(r,left),extrema(r,right))]
                          for group in scores]
                by_pair[left,right].append([100*sum(map(fn,values))/n for fn in (min,max)])
        for left, right in all_pairs:
            runs = by_pair[left,right]
            low, high = min(x[0] for x in runs), max(x[1] for x in runs)
            changes = [([int(opt[left]!=opt[right]) for opt in group] if
                        {left,right}<=group[0].keys() else [0,1]) for group in selected] if right else []
            per_model[base,left,right] = (n,low,high,sum(map(min,changes)),sum(map(max,changes)))
    for left,right in all_pairs:
        a,b = (per_model[name,left,right] for name in c.MODELS)
        require(a[0] == b[0], "model-block counts differ")
        per_model["all",left,right] = (a[0]+b[0], (a[1]+b[1])/2, (a[2]+b[2])/2, a[3]+b[3], a[4]+b[4])
    return per_model


def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def verify_files(folder, vertices, blocks, expected_methods, expected_contrasts):
    meta = json.loads((folder/"summary.json").read_bytes()) if (folder/"summary.json").is_file() else None
    entries, methods = read_branches(folder/"joint-choices.jsonl", blocks, expected_methods, meta)
    scores = load_csv(folder/"validation-bounds.csv")
    gaps = load_csv(folder/"contrast-bounds.csv")
    contrasts = {(r["left"],r["right"]) for r in gaps}
    require(len(contrasts)==expected_contrasts and set(BASE_CONTRASTS)<=contrasts and
            (expected_methods<30 or set(DYNAMIC)<=contrasts), "missing prespecified contrasts")
    computed = bounds(entries, vertices, methods, sorted(contrasts))
    seen = set()
    for row in scores + gaps:
        key = row["base"], row.get("method",row.get("left")), row.get("right")
        require(key in computed and key not in seen, "unknown or duplicate validation statistic")
        seen.add(key)
        n, low, high, a, b = computed[key]
        unit = "pp" if key[2] else "pct"
        require(n == int(row["n"]) and abs(low-F(row["min_"+unit])) < TOL and
                abs(high-F(row["max_"+unit])) < TOL, "rational validation bounds disagree")
        if key[2]:
            require((a,b)==(int(row["min_changed"]),int(row["max_changed"])), "changed counts disagree")
    require(seen == set(computed), "missing validation statistic")
    return dict(blocks=blocks, model_blocks=len(entries), assignments=sum(len(rows) for rows in entries.values()
                                                                        if rows[0]),
                methods=len(methods), scores=len(scores), contrasts=len(gaps),
                validation_vertices={b:len(v) for b,v in vertices.items()})


def verify(study):
    if study == "r2":
        home = ROOT/"docs/next"
        source = json.loads((home/"tasks.json").read_bytes())
        raw = ROOT/"experiments/2026-12-19-r2-evaluation/episodes.jsonl"
        rates = rate_vertices(c.records(raw), 144)
        if all(len(options) == 1 for options in rates.values()):
            check = c.validation_rates(c.read_panel("evaluation",source["tasks"]))
            require(all(list(rates[b][0]) == check[b] for b in c.MODELS), "bitset rates disagree")
        return dict(r2=verify_files(home/"results", rates, 48, 30, 23))
    if study != "r3":
        raise ValueError("unknown study")
    if __package__:
        from . import paired_audit
    else:
        import paired_audit
    _, rows, _ = paired_audit.checked("evaluation")
    out = {}
    for arm in ("plain","sketch"):
        folder = ROOT/"docs/next/paired-results"/arm
        rates = rate_vertices((r for r in rows.values() if r["arm"]==arm),288)
        n = 4 if arm == "plain" or not (folder/"calibration.json").is_file() else 30
        out[arm] = verify_files(folder, rates, 96, n, 3 if n == 4 else 23)
    return out


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study",choices=("r2","r3"))
    print(json.dumps(verify(parser.parse_args().study),indent=2))
