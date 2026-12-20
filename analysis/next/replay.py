"""R2 prospective comparison. Select on A0 and charged observations only.

Identifiers in logs always use original style indices 0..3. When a sensitivity
ordering is supplied, the tuples keep that public order through both rounds.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from itertools import permutations

if __package__:
    from . import decision as d, screen as s
    from .panel import Block, Stage, ORDER, FAMILIES, STYLES
else:
    import decision as d
    import screen as s
    from panel import Block, Stage, ORDER, FAMILIES, STYLES

DYNAMIC = {
    "adaptive": (d.Rule(), "joint"),
    "review_only": (d.Rule(mode="review"), "joint"),
    "rerun_only": (d.Rule(mode="rerun"), "joint"),
    "no_extra": (d.Rule(mode="none"), "joint"),
    "greedy": (d.Rule(mode="greedy"), "joint"),
    "precommit": (d.Rule(mode="fixed"), "joint"),
    "pooled": (d.Rule(), "pooled"),
    "independent": (d.Rule(), "independent"),
    "target_h0": (d.Rule(target="first"), "joint"),
}
for r, e in [(1, 2), (2, 1)]:
    for label, mode in [("adaptive", "adaptive"), ("review_only", "review"), ("rerun_only", "rerun")]:
        DYNAMIC[f"{label}_r{r}e{e}"] = (d.Rule(r, e, mode), "joint")


@dataclass(frozen=True)
class Variant:
    order: tuple[int, ...] = ORDER
    second: bool = False
    swap: bool = False
    omit: str = ""


def variants():
    yield "main", Variant()
    yield "trial1", Variant(second=True)
    yield "stages10", Variant(swap=True)
    for f in FAMILIES:
        yield "drop_"+f, Variant(omit=f)
    for perm in permutations(ORDER):
        yield "priority_"+"".join(map(str, perm)), Variant(order=perm)


def view(block: Block, rnd: int, pool, variant: Variant):
    stage = block[rnd ^ int(variant.swap)]
    return tuple(tuple(c for c in stage[i] if c.context[1] != variant.omit) for i in pool)


def matrix(cols: Stage, var: int):
    return tuple(tuple(c.bit(var) for c in col) for col in cols)


def calibrated_round(cols, k, tables, name):
    rule, ablation = DYNAMIC[name]
    cells = [c for col in cols for c in col]
    public = tuple(d.initial(tables[ablation][c.context], c.bit(0)) for c in cells)
    kept, scores, logs = d.play(public, len(cols[0]), k, rule, lambda i, var: cells[i].bit(var))
    reads = []
    for entry in logs:
        cell = cells[entry["cell"]]
        event = dict(task=cell.tid, style=cell.context[-1], **entry)
        if entry["action"] == "A1":
            event["tokens"] = cell.tokens[1]
        reads.append(event)
    if sum(row["price"] for row in reads) > 2:
        raise ValueError("Budget exceeded")
    return tuple(kept), scores, reads


def handle_round(cols: Stage, k, method, *, trial=0, tables=None):
    if method in DYNAMIC:
        return calibrated_round(cols, k, tables, method)
    if method in ("two_a", "two_h"):
        offset = int(method == "two_h")
        values = tuple(tuple(c.bit(offset)+c.bit(offset+2) for c in col) for col in cols)
        result = s.outcome(values, k)
        reads = []
        for col in cols:
            for c in col:
                reads.append(dict(task=c.tid, style=c.context[-1], action="A1", tokens=c.tokens[1],
                                  value=c.bit(2)))
                if offset:
                    for v in [d.H0, d.H1]:
                        reads.append(dict(task=c.tid, style=c.context[-1], action=d.NAMES[v], value=c.bit(v)))
        return result.kept, [x/2 for x in result.scores], reads
    proxy = matrix(cols, trial*2)
    def reveal(i, t):
        return cols[i][t].bit(trial*2+1)
    if method == "adverse":
        result = s.certify(proxy, k, method, reveal)
    else:
        result = s.partial(proxy, k, method, reveal)
    return result.kept, list(result.scores), [
        dict(task=cols[i][t].tid, style=cols[i][t].context[-1], action=f"H{trial}", old=x, value=y)
        for i, t, x, y in result.reads]


def trace(block: Block, method, variant=Variant(), tables=None):
    pool = variant.order
    path = []
    for rnd, k in enumerate((2, 1)):
        cols = view(block, rnd, pool, variant)
        local, scores, reads = handle_round(cols, k, method, trial=int(variant.second), tables=tables)
        retained = tuple(pool[i] for i in local)
        base_tokens = sum(c.tokens[int(variant.second)] for col in cols for c in col)
        path.append(dict(pool=pool, scores=scores, kept=retained, reads=reads, base_tokens=base_tokens))
        pool = retained
    return path


def random_paths(block: Block):
    """Exact distribution over paths for a uniform read per active round."""
    states = {(ORDER,): (Fraction(1), Fraction())}
    for rnd, k in enumerate((2, 1)):
        dest = defaultdict(lambda: [Fraction(), Fraction()])
        for history, (mass, exp_tokens) in states.items():
            pool = history[-1]
            cols = view(block, rnd, pool, Variant())
            base = tuple(map(sum, matrix(cols, 0)))
            tokens = sum(c.tokens[0] for col in cols for c in col)
            splits = Counter()
            for i, col in enumerate(cols):
                for c in col:
                    scores = list(base)
                    scores[i] += c.bit(1) - c.bit(0)
                    splits[tuple(pool[j] for j in s.top(scores, k))] += 1
            for next_pool, ways in splits.items():
                cond = Fraction(ways, sum(splits.values()))
                out = dest[history+(next_pool,)]
                out[0] += mass*cond
                out[1] += (exp_tokens+tokens*mass)*cond
        states = dest
    if sum(p for p, t in states.values()) != 1:
        raise AssertionError("Lost probability mass")
    return [(hist[1:], p, t) for hist, (p, t) in states.items()]


def summarize_trace(path):
    reads = [r for part in path for r in part["reads"]]
    kinds = Counter(r["action"] for r in reads)
    return dict(winner=path[1]["kept"][0], path=[r["kept"] for r in path],
                review0=kinds["H0"], rerun=kinds["A1"], review1=kinds["H1"],
                base_tokens=sum(r["base_tokens"] for r in path),
                extra_tokens=sum(r.get("tokens", 0) for r in reads),
                units=sum(r.get("price", 1) for r in reads),
                mixed_rounds=sum({"A1", "H0"} <= {r["action"] for r in p["reads"]} or
                                 any(r["action"] == "H1" for r in p["reads"]) for p in path),
                stopped_rounds=sum(sum(r.get("price", 1) for r in p["reads"]) < 2 for p in path))


def primary(block: Block, variant=Variant()):
    paths = {method: trace(block, method, variant) for method in ("raw", "single", "full")}
    start, update, target = (paths[m] for m in ("raw", "single", "full"))
    a, b, h = (p[1]["kept"][0] for p in (start, update, target))
    y = 1 + 2*int(variant.second)
    stage = block[1 ^ int(variant.swap)]
    scores = [sum(c.bit(y) for c in col if c.context[1] != variant.omit) for col in stage]
    changes = [r for part in update for r in part["reads"] if r["old"] != r["value"]]
    add = int(a == h and b != h)
    fix = int(a != h and b == h)
    if a != b and not changes:
        raise AssertionError("Changed selection without observing a correction")
    local = []
    for rnd, r in enumerate(update):
        # Compare A and H on the *same* entrants even after earlier divergence.
        cols = view(block, rnd, r["pool"], variant)
        k = len(r["kept"])
        original = s.outcome(matrix(cols, y-1), k)
        exact = s.outcome(matrix(cols, y), k)
        orig = tuple(r["pool"][i] for i in original.kept)
        ref = tuple(r["pool"][i] for i in exact.kept)
        if orig == ref and orig != r["kept"]:
            if len(r["reads"]) != 1 or r["reads"][0]["value"] == r["reads"][0]["old"]:
                raise AssertionError("Local harm requires a changed label")
            lost, = set(orig) - set(r["kept"])
            gained, = set(r["kept"]) - set(orig)
            gap = exact.scores[r["pool"].index(lost)] - exact.scores[r["pool"].index(gained)]
            if gap < 0:
                raise AssertionError("Negative loss on an identical cohort")
            local.append(dict(round=rnd, h_gap=gap, dropped=lost, entered=gained, read=r["reads"][0]))
    line = dict(raw=a, single=b, full=h, raw_error=int(a != h), single_error=int(b != h),
                both_correct=int(a == b == h), both_wrong=int(a != h and b != h),
                introduced=add, repaired=fix, net=add-fix,
                actual_corrections=len(changes), opened=sum(len(r["reads"]) for r in update),
                introduced_one_change=int(add and len(changes) == 1),
                introduced_one_read=int(add and sum(len(r["reads"]) for r in update) == 1),
                reference_minus_single=scores[h]-scores[b], raw_minus_single=scores[a]-scores[b],
                local_events=len(local), strict_local=sum(v["h_gap"] > 0 for v in local),
                all_zero_final=int(max(scores) == 0), final_h_by_style=scores)
    if add+fix+line["both_wrong"]+line["both_correct"] != 1:
        raise AssertionError("Nonexhaustive outcomes")
    return line, local, paths


def evidence(block: Block, paths):
    """Retrospective diagnostics, never passed to any decision rule."""
    full = paths["full"]
    raw = paths["raw"]
    one = paths["single"]
    rows = []
    for rnd, stage in enumerate(block):
        scores_a = list(map(sum, matrix(stage, 0)))
        scores_h = list(map(sum, matrix(stage, 1)))
        rows.append(dict(round=rnd, a=scores_a, h=scores_h,
                         raw_kept=raw[rnd]["kept"], full_kept=full[rnd]["kept"], single=one[rnd],
                         all_changes=[dict(task=c.tid, style=c.context[-1], a=c.bit(0), h=c.bit(1),
                                           on_single_path=i in one[rnd]["pool"])
                                      for i, col in enumerate(stage) for c in col if c.bit(0) != c.bit(1)]))
    return rows


def certificate_rows(block: Block, full, tables):
    rows = []
    for rnd, part in enumerate(full):
        pool = part["pool"]
        k = len(part["kept"])
        cols = view(block, rnd, pool, Variant())
        a, h = matrix(cols, 0), matrix(cols, 1)
        prior = [[d.posterior(d.initial(tables["joint"][c.context], c.bit(0)), "first")[0]
                  for c in col] for col in cols]
        row = dict(round=rnd, pool=pool, **s.hindsight(h, k))
        for method in s.CERTS:
            dec = s.certify(a, k, method, lambda i, t: h[i][t], prior)
            s.verify_prefix(h, k, dec)
            if tuple(pool[i] for i in dec.kept) != part["kept"] or len(dec.reads) < row["minimum"]:
                raise AssertionError("Invalid certificate benchmark")
            row[method] = len(dec.reads)
            row[method+"_order"] = " ".join(f"{pool[i]}.{t}" for i, t, _, _ in dec.reads)
        rows.append(row)
    return rows
