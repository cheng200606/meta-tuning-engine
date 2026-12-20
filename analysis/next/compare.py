"""Generate and lock all R2 selections. This module never loads evaluation tasks' outcomes."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from math import fsum
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

if __package__:
    from . import panel, replay, screen
else:
    import panel
    import replay
    import screen

OUT = panel.HOME / "results"
SEED = 20261219
NBOOT = 20_000
FIELDS = ("raw_error", "single_error", "both_correct", "both_wrong", "introduced", "repaired", "net",
          "actual_corrections", "opened", "introduced_one_change", "introduced_one_read",
          "local_events", "strict_local", "all_zero_final")


def describe(rows):
    out = dict(n=len(rows), **{k: sum(r[k] for r in rows) for k in FIELDS})
    for name, field in (("introduced", "reference_minus_single"), ("single_error", "reference_minus_single"),
                        ("raw_error", "reference_minus_single")):
        def diff(r):
            return r[field] - (r["raw_minus_single"] if name == "raw_error" else 0)
        changes = [diff(r) for r in rows if r[name]]
        out[name+"_h_score"] = dict(lower=sum(x > 0 for x in changes), tied=changes.count(0),
                                     higher=sum(x < 0 for x in changes))
    out["introduced_all_zero_final"] = sum(r["all_zero_final"]*r["introduced"] for r in rows)
    if out["introduced"] - out["repaired"] != out["single_error"] - out["raw_error"]:
        raise AssertionError("Discordance decomposition failed")
    return out


def holm(pvals):
    result = {}
    maximum = 0.
    for rank, name in enumerate(sorted(pvals, key=pvals.get)):
        maximum = max(maximum, min(1., (len(pvals)-rank)*pvals[name]))
        result[name] = maximum
    return result


def paired(rows, bases, nboot=NBOOT):
    by_block = sorted({r["block"] for r in rows})
    index = {(r["base"], r["block"]): r for r in rows}
    if len(index) != len(rows) or len(rows) != len(bases)*len(by_block) or not by_block:
        raise ValueError("Expected complete crossed blocks")
    n = len(by_block)
    vals = np.asarray([[index[b, i]["net"] for b in bases] for i in by_block])
    draws = np.random.default_rng(SEED).integers(0, n, (nboot, n))
    boot = vals[draws].mean(axis=1)
    stats = {}
    pvals = {}
    for j, base in enumerate(bases):
        summary = describe([index[base, i] for i in by_block])
        discordant = summary["introduced"]+summary["repaired"]
        pvals[base] = float(binomtest(summary["introduced"], discordant).pvalue) if discordant else 1.
        for k in ("introduced", "repaired"):
            ci = binomtest(summary[k], n).proportion_ci(.95, method="exact")
            summary[k+"_binomial95_pp"] = [100*float(ci.low), 100*float(ci.high)]
        summary.update(net_pp=float(vals[:, j].mean()*100),
                       paired_percentile95_pp=np.quantile(100*boot[:, j], [.025, .975]).tolist(),
                       p_exact=pvals[base])
        stats[base] = summary
    for name, p in holm(pvals).items():
        stats[name]["p_holm"] = p
    both = describe(rows)
    both.update(blocks=n, net_pp=float(100*vals.mean()),
                paired_percentile95_pp=np.quantile(100*boot.mean(axis=1), [.025, .975]).tolist(),
                bootstrap_draws=nboot, seed=SEED)
    return dict(models=stats, equal_weight=both)


def extremes(dataset):
    # No unobserved sign is silently coded as zero. Only trial 0 is used here.
    affected = {(e["base"], e["block"]) for e in dataset.missing if e["trial"] == 0}
    observed = [replay.primary(block)[0] for key, block in dataset.blocks.items() if key not in affected]
    net = sum(r["net"] for r in observed)
    n = len(dataset.blocks)
    return dict(complete=n-len(affected), affected=len(affected), observed_net=net,
                worst_case_net_pp=[100*(net-len(affected))/n, 100*(net+len(affected))/n])


def calibration_report(cal, tables, fixed):
    return dict(audit=cal.audit, fixed_index=fixed, style_order=panel.STYLES,
                total_h_by_style={b: [sum(c.bit(1)+c.bit(3) for c in cal.cells(b)
                                            if c.context[3] == s) for s in panel.STYLES] for b in cal.bases},
                rows=[dict(context=key, counts=Counter("".join(map(str, c.bits))
                                                       for c in cal.cells() if c.context == key),
                           joint_pmf=tables["joint"][key]) for key in sorted(tables["joint"])],
                order="binary A0 H0 A1 H1, 0000 through 1111")


def onehot(i):
    return [int(i == a) for a in panel.ORDER]


def selection_records(base, block_id, block, paths, tables, fixed):
    """Attach outcome diagnostics only after a method commits its choice."""
    head = dict(base=base, block=block_id)
    oracle = [r["kept"] for r in paths["full"]]
    ref = oracle[-1][0]
    final_h = list(map(sum, replay.matrix(block[1], 1)))
    both_h = [sum(c.bit(1)+c.bit(3) for c in col)/2 for col in block[1]]
    for name in (*screen.PARTIAL, "adverse", "two_a", "two_h", *replay.DYNAMIC):
        path = paths[name] if name in paths else replay.trace(block, name, tables=tables)
        summary = replay.summarize_trace(path)
        winner = summary["winner"]
        if name == "adverse" and summary["path"] != oracle:
            raise ValueError("Adverse certification changed the path")
        if name in replay.DYNAMIC and summary["units"] > 4:
            raise ValueError("Budget overrun")
        metrics = dict(champion_error=int(winner != ref), path_error=int(summary["path"] != oracle),
                       final_h=final_h[winner], final_both_h=both_h[winner],
                       **{k: v for k, v in summary.items() if k not in ("winner", "path")})
        if name not in replay.DYNAMIC:
            metrics["stopped_rounds"] = None
        yield dict(**head, method=name, weights=onehot(winner), metrics=metrics, transcript=path)

    paths_random = replay.random_paths(block)
    weights = [sum((p for hist, p, _ in paths_random if hist[1][0] == i), Fraction()) for i in panel.ORDER]
    metrics = dict(champion_error=float(1-weights[ref]),
                   path_error=float(sum(p for hist, p, _ in paths_random if list(hist) != oracle)),
                   final_h=float(sum(v*w for v, w in zip(final_h, weights))),
                   final_both_h=float(sum(v*w for v, w in zip(both_h, weights))),
                   review0=2, rerun=0, review1=0, base_tokens=float(sum(t for _, _, t in paths_random)),
                   extra_tokens=0, units=2, mixed_rounds=0, stopped_rounds=None)
    yield dict(**head, method="uniform_one", weights=list(map(float, weights)), metrics=metrics,
               transcript=[dict(path=hist, probability=str(p)) for hist, p, _ in paths_random])
    for index, label in [*enumerate(panel.STYLES), (fixed[base], "calibration")]:
        metrics = dict(champion_error=int(index != ref), path_error=None, final_h=final_h[index],
                       final_both_h=both_h[index], review0=0, rerun=0, review1=0,
                       base_tokens=0, extra_tokens=0, units=0, mixed_rounds=0, stopped_rounds=None)
        yield dict(**head, method="fixed_"+label, weights=onehot(index), metrics=metrics, transcript=None)


def summary_methods(records, bases):
    aggregate = []
    for b in (*bases, "all"):
        by_method = defaultdict(list)
        for r in records:
            if b == "all" or r["base"] == b:
                by_method[r["method"]].append(r)
        for m, group in by_method.items():
            n = len(group)
            metrics = {name: (None if group[0]["metrics"][name] is None else
                              fsum(r["metrics"][name] for r in group)) for name in group[0]["metrics"]}
            counts = {name: fsum(r["weights"][i] for r in group) for i, name in enumerate(panel.STYLES)}
            if abs(fsum(counts.values()) - n) > 1e-9:
                raise ValueError("Not a probability distribution")
            aggregate.append(dict(base=b, method=m, n=n, **counts, **metrics))
    return aggregate


def summaries_certificates(rows, bases):
    aggregate = []
    for b in (*bases, "all"):
        group = [r for r in rows if b == "all" or r["base"] == b]
        exact = sum(Fraction(r["uniform_fraction"]) for r in group)
        totals = {k: sum(r[k] for r in group) for k in ("available", "minimum", *screen.CERTS)}
        for method in (*screen.CERTS, "uniform", "minimum", "available"):
            total = float(exact) if method == "uniform" else totals[method]
            aggregate.append(dict(base=b, method=method, rounds=len(group), reads=total,
                                  fraction=str(exact) if method == "uniform" else str(total),
                                  excess_vs_minimum=total-totals["minimum"],
                                  fewer_than_cas=sum(r[method] < r["cas"] for r in group),
                                  same_as_cas=sum(r[method] == r["cas"] for r in group),
                                  more_than_cas=sum(r[method] > r["cas"] for r in group)))
    return aggregate


def analyze(cal, comparison, folder=OUT):
    if comparison.split != "comparison" or comparison.bases != cal.bases:
        raise ValueError("Invalid comparison split")
    if cal.missing or comparison.missing:
        result = dict(status="missing_data_no_positive_inference", calibration_missing=cal.missing,
                      comparison_missing=comparison.missing, trial0=extremes(comparison))
        panel.write(folder/"incomplete.json", result)
        raise ValueError("Missing observations. See incomplete.json. No confirmatory p values generated.")
    tables, fixed = panel.calibration(cal)
    panel.write(folder/"calibration.json", calibration_report(cal, tables, fixed))
    panel.rows_file(folder/"verdicts.csv", panel.breakdown(cal)+panel.breakdown(comparison))
    grid, certs, selections, cases = [], [], [], []
    for (base, b), block in sorted(comparison.blocks.items()):
        for version, change in replay.variants():
            line, local, paths = replay.primary(block, change)
            grid.append(dict(variant=version, base=base, block=b, **line))
            if version != "main":
                continue
            cases.append(dict(base=base, block=b, **line, local=local, rounds=replay.evidence(block, paths)))
            selections.extend(selection_records(base, b, block, paths, tables, fixed))
            certs.extend(dict(base=base, block=b, **r)
                         for r in replay.certificate_rows(block, paths["full"], tables))
    bases = comparison.bases
    main = paired(cases, bases)
    sensitive = []
    for version, _ in replay.variants():
        for base in (*bases, "all"):
            rs = [r for r in grid if r["variant"] == version and (base == "all" or r["base"] == base)]
            stats = describe(rs)
            sensitive.append(dict(variant=version, base=base, n=stats["n"], **{k: stats[k] for k in FIELDS},
                                  net_pp=100*stats["net"]/stats["n"], **stats["introduced_h_score"]))
    panel.rows_file(folder/"sensitivity.csv", sensitive)
    panel.rows_file(folder/"all-paths.csv", grid)
    panel.lines_file(folder/"cases.jsonl", cases)
    panel.lines_file(folder/"choices.jsonl", selections)
    panel.rows_file(folder/"methods.csv", summary_methods(selections, bases))
    panel.rows_file(folder/"certificate-paths.csv", certs)
    panel.rows_file(folder/"certificates.csv", summaries_certificates(certs, bases))
    out = dict(status="complete", comparison=comparison.audit, calibration=cal.audit,
               bases=bases, styles=panel.STYLES, blocks=len(cases)//len(bases),
               methods=len({r["method"] for r in selections}), selections=len(selections),
               choices_sha256_lf=panel.digest(folder/"choices.jsonl"), estimates=main)
    panel.write(folder/"comparison.json", out)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    result = analyze(panel.load("cal"), panel.load("comparison"), args.out)
    print(json.dumps(result["estimates"], indent=2))


if __name__ == "__main__":
    main()
