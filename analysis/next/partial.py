"""R2 missing-label protocol: retain the full grid, never impute an observed label.

This secondary entry point leaves the original complete-panel rejection in
compare.py intact. The selection phase has no dependency on evaluation labels.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import replace
from itertools import product
import json
from math import fsum
from pathlib import Path

import numpy as np

if __package__:
    from . import compare, crosscheck, evaluate, panel, replay, screen
else:
    import compare
    import crosscheck
    import evaluate
    import panel
    import replay
    import screen

OUT = panel.HOME / "results"
SUMMARY_KEYS = (*compare.FIELDS, "lower", "tied", "higher", "introduced_all_zero_final")
RESOURCE_KEYS = ("champion_error", "review0", "rerun", "review1", "units", "extra_tokens", "base_tokens")


def unknowns(block, trial=None):
    return [(s, i, t, v) for s, stage in enumerate(block) for i, col in enumerate(stage)
            for t, c in enumerate(col) for v, x in enumerate(c.bits)
            if x is None and (trial is None or trial == v//2)]


def branch(block, positions, bits):
    """A hypothetical table in memory only, with all other variables unchanged."""
    if len(set(positions)) != len(positions):
        raise ValueError("Duplicate unresolved position")
    if not positions:
        if bits:
            raise ValueError("Unexpected assignment")
        return block
    rows = [[list(col) for col in stage] for stage in block]
    for (s, i, t, v), x in zip(positions, bits, strict=True):
        cell = rows[s][i][t]
        if cell.bits[v] is not None or x not in (0, 1):
            raise ValueError("Can branch only on unavailable binary outcomes")
        rows[s][i][t] = replace(cell, bits=cell.bits[:v] + (x,) + cell.bits[v+1:])
    return tuple(tuple(tuple(c) for c in stage) for stage in rows)


def assignments(positions):
    if len(positions) > 14:
        raise ValueError("Too many missing bits for exhaustive replay. Use the unconditional extrema only.")
    for bits in product((0, 1), repeat=len(positions)):
        yield "".join(map(str, bits)), bits


def independent(block, row):
    def bitsets(var):
        return [[sum(c.bit(var) << t for t, c in enumerate(col)) for col in stage] for stage in block]
    reference = crosscheck.replay(bitsets(0), bitsets(1))
    if any(row[key] != x for key, x in reference.items()):
        raise ValueError("Integer boundary replay disagrees with the literal flip implementation")


def quantities(r):
    gap = r["reference_minus_single"]
    return {**{k: r[k] for k in compare.FIELDS},
            "lower": int(r["introduced"] and gap > 0), "tied": int(r["introduced"] and gap == 0),
            "higher": int(r["introduced"] and gap < 0),
            "introduced_all_zero_final": r["introduced"]*r["all_zero_final"]}


def add_ranges(groups, keys):
    """Each list gives jointly realizable alternatives for ONE model-block."""
    if not groups or any(not options for options in groups):
        raise ValueError("Each model-block needs at least one realization")
    return {key: [sum(f(row[key] for row in g) for g in groups) for f in (min, max)] for key in keys}


def bounds_summary(groups):
    n = len(groups)
    obs = [v[0] for v in groups if len(v) == 1]
    d = n-len(obs)
    observed = compare.describe(obs)
    net = observed["net"]
    ranges = add_ranges([[quantities(x) for x in g] for g in groups], SUMMARY_KEYS)
    coarse = [net-d, net+d]
    exact = ranges["net"]
    if not coarse[0] <= exact[0] <= exact[1] <= coarse[1]:
        raise AssertionError("Impossible net extrema")
    return dict(n=n, directly_observed=observed, unresolved=d,
                preregistered_net_range=coarse, preregistered_net_pp=[100*x/n for x in coarse],
                reachable=ranges, reachable_net_pp=[100*x/n for x in exact])


def complete_block_range(cases, bases, nboot=compare.NBOOT):
    """Descriptive paired resampling on full blocks only. No significance tests."""
    slots = {(c["base"], c["block"]): c["net"] for c in cases}
    ids = sorted(set.intersection(*({i for b, i in slots if b == base} for base in bases)))
    if not ids:
        return None
    values = np.asarray([[slots[b, i] for b in bases] for i in ids], dtype=float)
    idx = np.random.default_rng(compare.SEED).integers(0, len(ids), size=(nboot, len(ids)))
    levels = np.quantile(100*values[idx].mean(axis=(1, 2)), [.025, .975])
    return dict(block_ids=ids, n=len(ids), net_pp=float(100*values.mean()),
                descriptive_paired95_pp=levels.tolist(), draws=nboot, seed=compare.SEED)


def sensitivity(comparison, tables):
    """Retain a main case for every observed first run and each attainable missing branch."""
    grid, summary, groups_main, cases, certs = [], [], {}, [], []
    for version, variant in replay.variants():
        groups = {}
        for (base, b), block in sorted(comparison.blocks.items()):
            pos = unknowns(block, int(variant.second))
            if variant.omit:
                pos = [(s, i, t, v) for s, i, t, v in pos
                       if block[s][i][t].context[1] != variant.omit]
            group = []
            for word, bits in assignments(pos):
                possible = branch(block, pos, bits)
                line, local, paths = replay.primary(possible, variant)
                group.append(line)
                head = dict(base=base, block=b, hypothetical=bool(pos), assignment=word)
                grid.append(dict(variant=version, **head, **line))
                if version == "main":
                    independent(possible, line)
                    cases.append(dict(**head, **line, local=local, rounds=replay.evidence(possible, paths)))
                    certs.extend(dict(**head, **r)
                                 for r in replay.certificate_rows(possible, paths["full"], tables))
            groups[base, b] = group
        if version == "main":
            groups_main = groups
        for name in (*comparison.bases, "all"):
            selected = [g for (base, b), g in groups.items() if name in (base, "all")]
            stats = bounds_summary(selected)
            row = dict(variant=version, base=name, n=stats["n"], unresolved=stats["unresolved"],
                       complete=stats["directly_observed"]["n"])
            for field in ("raw_error", "single_error", "introduced", "repaired", "net", "lower",
                          "tied", "higher", "local_events", "strict_local"):
                row[field+"_min"], row[field+"_max"] = stats["reachable"][field]
            row["min_pp"], row["max_pp"] = stats["reachable_net_pp"]
            summary.append(row)
    main = {name: bounds_summary([g for (base, b), g in groups_main.items() if name in (base, "all")])
            for name in (*comparison.bases, "all")}
    return main, grid, summary, cases, certs


def decision_scenarios(comparison, tables, fixed):
    """One joint method vector per realization. No averaging over unobserved judgments."""
    for (base, b), block in sorted(comparison.blocks.items()):
        positions = unknowns(block)
        for word, bits in assignments(positions):
            possible = branch(block, positions, bits)
            _, _, paths = replay.primary(possible)
            records = list(compare.selection_records(base, b, possible, paths, tables, fixed))
            methods = {r["method"]: {k: r[k] for k in ("weights", "metrics", "transcript")} for r in records}
            if len(methods) != len(records):
                raise ValueError("Duplicate selection method")
            yield dict(base=base, block=b, hypothetical=bool(positions), assignment=word, methods=methods)


def index_worlds(worlds, bases, n):
    idx = defaultdict(list)
    methods = None
    for w in worlds:
        key = w["base"], w["block"]
        if methods is None:
            methods = tuple(w["methods"])
        if set(methods) != set(w["methods"]):
            raise ValueError("Methods differ across model-blocks")
        for m, r in w["methods"].items():
            weights = r["weights"]
            if (len(weights) != 4 or any(not 0 <= x <= 1 for x in weights)
                    or abs(fsum(weights)-1) > 1e-12 or
                    (m != "uniform_one" and any(x not in (0, 1) for x in weights))):
                raise ValueError("Invalid winner weights")
        if w["methods"]["full"]["weights"] != w["methods"]["adverse"]["weights"]:
            raise ValueError("Invalid certified champion")
        idx[key].append(w)
    if set(idx) != set(product(bases, range(n))):
        raise ValueError("Missing model-block")
    for ws in idx.values():
        size = len(ws[0]["assignment"])
        if (len(ws) != 2**size or {w["assignment"] for w in ws} !=
                {"".join(v) for v in product("01", repeat=size)}
                or any(w["hypothetical"] != bool(size) for w in ws)):
            raise ValueError("Missing or duplicate joint branch")
    return idx, methods


def resource_bounds(groups, bases, methods):
    rows = []
    for name in (*bases, "all"):
        subset = [ws for (b, _), ws in groups.items() if name in ("all", b)]
        for method in methods:
            r = dict(base=name, method=method, n=len(subset))
            options = [[w["methods"][method] for w in ws] for ws in subset]
            r["identified_champions"] = sum(len({tuple(v["weights"]) for v in ws}) == 1 for ws in options)
            ranges = add_ranges([[x["metrics"] for x in ws] for ws in options], RESOURCE_KEYS)
            for k, (lo, hi) in ranges.items():
                r[k+"_min"], r[k+"_max"] = lo, hi
            rows.append(r)
    return rows


def select(cal, comparison, out=OUT):
    if comparison.split != "comparison" or cal.bases != comparison.bases or cal.split != "cal":
        raise ValueError("Wrong analysis cohort")
    if not comparison.missing:
        raise ValueError("Use the frozen complete-panel entry point")
    if any(m["missing_h"] for m in comparison.missing):
        raise ValueError("This extension requires complete execution scores")
    out.mkdir(parents=True, exist_ok=True)
    tables, fixed = panel.calibration(cal)
    panel.write(out/"calibration.json", compare.calibration_report(cal, tables, fixed))
    panel.rows_file(out/"verdicts.csv", panel.breakdown(cal)+panel.breakdown(comparison))
    main, grid, summary, cases, certs = sensitivity(comparison, tables)
    direct = [r for r in cases if not r["hypothetical"]]
    panel.rows_file(out/"sensitivity.csv", summary)
    panel.rows_file(out/"all-paths.csv", grid)
    panel.lines_file(out/"cases.jsonl", direct)
    panel.lines_file(out/"possible-cases.jsonl", [r for r in cases if r["hypothetical"]])
    panel.rows_file(out/"certificate-paths.csv", certs)
    observed = [r for r in certs if not r["hypothetical"]]
    if observed:
        panel.rows_file(out/"certificates.csv", compare.summaries_certificates(observed, comparison.bases))
    n = len(comparison.blocks)//len(comparison.bases)
    missing = [dict(base=b, block=i, coordinates=[
        dict(stage=s, column=j, task=block[s][j][t].tid, var=("A0","H0","A1","H1")[v])
        for s,j,t,v in unknowns(block)]) for (b,i), block in sorted(comparison.blocks.items()) if unknowns(block)]
    panel.write(out/"missing.json", dict(rows=comparison.missing, ordered_assignment_keys=missing,
                note="Bit strings in joint choices follow this order. For a single trial keep that trial only."))
    worlds = list(decision_scenarios(comparison, tables, fixed))
    groups, methods = index_worlds(worlds, comparison.bases, n)
    panel.lines_file(out/"joint-choices.jsonl", worlds)
    panel.rows_file(out/"method-bounds.csv", resource_bounds(groups, comparison.bases, methods))
    observed_choices = [dict(base=r["base"], block=r["block"], method=name, **value)
                        for r in worlds if not r["hypothetical"] for name, value in r["methods"].items()]
    if observed_choices:
        panel.rows_file(out/"methods-complete-pairs.csv",
                        compare.summary_methods(observed_choices, comparison.bases))
    result = dict(status="incomplete_blind_judgments", positive_inference=False,
                  interpretation="All admissible binary decisions, no imputation and no tests of superiority.",
                  bases=comparison.bases, blocks=n, model_blocks=len(groups), methods=len(methods),
                  complete_two_runs=sum(len(ws)==1 for ws in groups.values()),
                  assignment_rows=len(worlds), first_run_checks=len(cases),
                  first_run_complete=len(direct), primary=main,
                  descriptive_paired=complete_block_range(direct, comparison.bases),
                  calibration=cal.audit, comparison=comparison.audit, missing=comparison.missing,
                  sha256_lf={name: panel.digest(out/name) for name in
                             ["joint-choices.jsonl","missing.json","cases.jsonl","possible-cases.jsonl",
                              "calibration.json","sensitivity.csv","certificate-paths.csv"]})
    coarse = compare.extremes(comparison)["worst_case_net_pp"]
    if coarse != main["all"]["preregistered_net_pp"]:
        raise ValueError("Coarse bounds disagree with original code")
    panel.write(out/"partial-comparison.json", result)
    return result


def read_lock(folder):
    meta = json.loads((folder/"partial-comparison.json").read_bytes())
    if meta["positive_inference"] or meta["status"] != "incomplete_blind_judgments":
        raise ValueError("Expected a locked incomplete panel")
    for name, expected in meta["sha256_lf"].items():
        if panel.digest(folder/name) != expected:
            raise ValueError("Selection lock mismatch")
    rows = [json.loads(line) for line in (folder/"joint-choices.jsonl").read_bytes().splitlines()]
    idx, methods = index_worlds(rows, meta["bases"], meta["blocks"])
    if len(methods) != meta["methods"] or len(rows) != meta["assignment_rows"]:
        raise ValueError("Different selection method or branch count")
    return meta, idx, methods


def identified_ranges(groups, rates, methods, bases):
    """Tight validation bounds, preserving the joint outcomes of both policies."""
    score_rows, contrasts = [], []
    for name in (*bases, "all"):
        keys = sorted((b, i) for b, i in groups if name in ("all", b))
        vals = {m: [] for m in methods}
        for key in keys:
            stats = rates[bases.index(key[0])]
            for m in methods:
                vals[m].append([float(100*np.dot(stats, realization["methods"][m]["weights"]))
                                for realization in groups[key]])

        def limits(options):
            return [fsum(f(group) for group in options)/len(keys) for f in (min, max)]

        for m in methods:
            low, high = limits(vals[m])
            score_rows.append(dict(base=name, method=m, n=len(keys), min_pct=low, max_pct=high))
        for left, right in (*evaluate.PRIMARY, *evaluate.SECONDARY):
            options = [[a-b for a, b in zip(x, y, strict=True)]
                       for x, y in zip(vals[left], vals[right], strict=True)]
            low, high = limits(options)
            counts = [[int(w["methods"][left]["weights"] != w["methods"][right]["weights"])
                       for w in groups[key]] for key in keys]
            contrasts.append(dict(base=name, left=left, right=right, n=len(keys), min_pp=low, max_pp=high,
                                  min_changed=sum(map(min, counts)), max_changed=sum(map(max, counts))))
    return score_rows, contrasts


def validation(meta, groups, methods, data, out=OUT, reps=evaluate.REPS):
    bases = tuple(meta["bases"])
    if data.split != "evaluation" or data.bases != bases or data.missing:
        raise ValueError("Expected complete, independently collected validation outcomes")
    reference = evaluate.eval_array(data)
    rates = reference.mean(axis=(0, 3))
    score_rows, gaps = identified_ranges(groups, rates, methods, bases)
    paired = {}
    absent_first = {(m["base"], m["block"]) for m in meta["missing"] if m["trial"] == 0}
    for left, right in (*evaluate.PRIMARY, *evaluate.SECONDARY):
        first_only = {left, right} <= {"single", "raw", "full"}
        ids = [i for i in range(meta["blocks"]) if all(
            (len(groups[b, i]) == 1 or (first_only and (b, i) not in absent_first))
            for b in bases)]
        if not ids:
            continue
        def weights(method):
            # A1 can be unknown for first-run-only rules. Verify invariance before indexing.
            def fixed(b, i):
                available = {tuple(w["methods"][method]["weights"]) for w in groups[b, i]}
                if len(available) != 1:
                    raise ValueError("Unresolved winner on complete contrast")
                return available.pop()
            return np.array([[fixed(b, i) for b in bases] for i in ids], dtype=float)
        intervals = evaluate.contrast(weights(left), weights(right), reference,
                                      evaluate.draws(len(ids), len(reference), reps),
                                      .025 if (left, right) in evaluate.PRIMARY else .05)
        paired[left+"__"+right] = dict(blocks=len(ids), block_ids=ids, **intervals)
    result = dict(status="descriptive_incomplete_comparison", positive_inference=False, audit=data.audit,
                  unique_tasks=reference.shape[0]*reference.shape[-1], bases=bases,
                  validation_success_counts=reference.sum(axis=(0, 3)).astype(int).tolist(),
                  locked_sha256=meta["sha256_lf"]["joint-choices.jsonl"],
                  full_panel_identified_ranges=[g for g in gaps if g["base"] == "all"],
                  descriptive_complete_pairs=paired, resamples=reps, seed=evaluate.SEED)
    panel.rows_file(out/"validation-bounds.csv", score_rows)
    panel.rows_file(out/"contrast-bounds.csv", gaps)
    panel.rows_file(out/"validation-verdicts.csv", panel.breakdown(data))
    panel.write(out/"partial-evaluation.json", result)
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=["select", "validate"])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    if args.stage == "select":
        info = select(panel.load("cal"), panel.load("comparison"), args.out)
        print(json.dumps(info["primary"]["all"], indent=2))
    else:
        meta, groups, methods = read_lock(args.out)
        answer = validation(meta, groups, methods, panel.load("evaluation"), args.out)
        print(json.dumps(answer["full_panel_identified_ranges"][:3], indent=2))


if __name__ == "__main__":
    main()
