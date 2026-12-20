"""Cross locked comparison choices with evaluation blocks. No tuning or new decisions."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

if __package__:
    from . import panel
else:
    import panel

OUT = panel.HOME / "results"
PRIMARY = (("adaptive", "review_only"), ("adaptive", "rerun_only"))
SECONDARY = (("single", "raw"), ("single", "full"), ("full", "raw"),
             ("review_only", "rerun_only"), ("two_h", "two_a"), ("two_a", "raw"),
             ("adaptive", "no_extra"), ("adaptive", "precommit"), ("adaptive", "greedy"),
             ("adaptive", "pooled"), ("adaptive", "independent"), ("adaptive", "target_h0"),
             ("adaptive", "raw"), ("adaptive", "full"), ("adaptive", "two_a"),
             ("adaptive", "two_h"), ("adaptive", "fixed_calibration"),
             ("adaptive_r1e2", "review_only_r1e2"), ("adaptive_r1e2", "rerun_only_r1e2"),
             ("adaptive_r2e1", "review_only_r2e1"), ("adaptive_r2e1", "rerun_only_r2e1"))
SEED = 20261220
REPS = 20_000


def locked(folder):
    metadata = json.loads((folder/"comparison.json").read_bytes())
    file = folder/"choices.jsonl"
    if metadata["status"] != "complete" or panel.digest(file) != metadata["choices_sha256_lf"]:
        raise ValueError("Comparison incomplete or choices file changed")
    data = [json.loads(line) for line in file.read_text(encoding="utf8").splitlines()]
    bases = metadata["bases"]
    if tuple(metadata["styles"]) != panel.STYLES or len(bases) != len(set(bases)):
        raise ValueError("Inconsistent labels")
    shape = (metadata["blocks"], len(bases), len(panel.STYLES))
    if len(data) != metadata["selections"] or len(data) != metadata["methods"] * shape[0]*shape[1]:
        raise ValueError("Unexpected number of selections")
    choices = {}
    for rec in data:
        m, b, i = rec["method"], rec["base"], rec["block"]
        if m not in choices:
            choices[m] = np.full(shape, np.nan)
        if type(i) is not int or not 0 <= i < shape[0] or b not in bases:
            raise ValueError("Unknown index")
        weights = np.asarray(rec["weights"], dtype=float)
        slot = choices[m][i, bases.index(b)]
        if (not np.all(np.isnan(slot)) or weights.shape != slot.shape or not np.isfinite(weights).all()
                or min(weights) < 0 or abs(sum(weights)-1) > 1e-12
                or (m != "uniform_one" and not np.isin(weights, [0, 1]).all())):
            raise ValueError("Duplicate or invalid choice")
        slot[:] = weights
    if len(choices) != metadata["methods"] or any(np.isnan(x).any() for x in choices.values()):
        raise ValueError("Missing choice")
    if not np.array_equal(choices["adverse"], choices["full"]):
        raise ValueError("Certificate winner differs from full review")
    return metadata, choices


def eval_array(data, family=None):
    if data.split != "evaluation" or data.missing:
        raise ValueError("Complete, separate evaluation required")
    n = len(data.blocks) // len(data.bases)
    return np.array([[[[c.bit(1) for stage in data.blocks[b, i] for c in stage[j]
                        if family is None or c.context[1] == family]
                       for j in panel.ORDER] for b in data.bases] for i in range(n)], dtype=float)


def draws(n, m, reps=REPS, seed=SEED):
    """Do not resample model replicas, configurations or individual outcomes."""
    rng = np.random.default_rng(seed)
    def counts(k):
        idx = rng.integers(0, k, (reps, k))
        out = np.zeros((reps, k), dtype=float)
        np.add.at(out, (np.arange(reps)[:, None], idx), 1.)
        return out/k
    return counts(n), counts(m)


def contrast(left, right, reference, weights, alpha):
    """left, right: [block, base, style]. reference: [new block, base, style, task]."""
    n, nb, nc = left.shape
    m = len(reference)
    row, col = weights
    if (right.shape != left.shape or reference.shape[1:3] != (nb, nc)
            or row.shape[1] != n or col.shape != (len(row), m)):
        raise ValueError("Invalid paired dimensions")
    diff = left-right
    successes = reference.mean(axis=3)
    # Per-comparison, per-validation-block paired differences. Keep models together.
    surface = np.einsum("ibc,jbc->ij", diff, successes)*100/nb
    model_pp = np.einsum("bc,bc->b", diff.mean(axis=0), successes.mean(axis=0))*100
    across = np.einsum("ri,ij,rj->r", row, surface, col, optimize=False)
    def limits(x):
        return np.quantile(x, [alpha/2, 1-alpha/2], method="linear").tolist()
    selected = np.any(diff != 0, axis=2)
    return dict(delta_pp=float(surface.mean()), per_model_pp=model_pp.tolist(),
                model_blocks_changed=int(selected.sum()), paired_blocks_changed=int(selected.any(axis=1).sum()),
                level=1-alpha, crossed_pp=limits(across), comparison_only_pp=limits(row @ surface.mean(axis=1)),
                evaluation_only_pp=limits(col @ surface.mean(axis=0)))


def analyze(metadata, choices, data, folder=OUT, *, reps=REPS):
    if tuple(metadata["bases"]) != data.bases or data.split != "evaluation":
        raise ValueError("Different planners or wrong split")
    if data.missing:
        panel.write(folder/"incomplete-evaluation.json", dict(missing=data.missing,
                    status="incomplete_evaluation_no_point_estimate"))
        raise ValueError("No validation result for incomplete outcomes")
    tables = {key: eval_array(data, None if key == "all" else key) for key in ("all", *panel.FAMILIES)}
    values = tables["all"]
    resampling = draws(metadata["blocks"], len(values), reps)
    gaps, results = {}, []
    for label, w in choices.items():
        avg = w.mean(axis=0)
        for j, base in enumerate((*data.bases, "all")):
            row = dict(method=label, base=base)
            for f, x in tables.items():
                score = (avg*x.mean(axis=(0, 3))).sum(axis=1)
                row[f+"_pct"] = float(100*(score[j] if base != "all" else score.mean()))
            results.append(row)
    for left, right in (*PRIMARY, *SECONDARY):
        a, b = choices[left], choices[right]
        mark = (left, right) in PRIMARY
        item = contrast(a, b, values, resampling, .025 if mark else .05)
        item["primary_dynamic"] = mark
        item["by_family_pp"] = {
            family: float(100*((a-b).mean(axis=0)*tables[family].mean(axis=(0, 3))).sum(axis=1).mean())
            for family in panel.FAMILIES}
        gaps[left+"__"+right] = item
    # Never use validation results to generate or change choices.
    out = dict(status="complete", audit=data.audit, choices_sha256_lf=metadata["choices_sha256_lf"],
               comparison_blocks=metadata["blocks"], evaluation_blocks=len(values),
               unique_evaluation_tasks=int(len(values)*values.shape[-1]), bases=data.bases,
               style_order=panel.STYLES, evaluation_success_counts=values.sum(axis=(0, 3)).astype(int).tolist(),
               resamples=reps, seed=SEED, contrasts=gaps)
    panel.write(folder/"evaluation.json", out)
    panel.rows_file(folder/"validation-scores.csv", results)
    panel.rows_file(folder/"validation-verdicts.csv", panel.breakdown(data))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=OUT)
    folder = ap.parse_args().out
    info, choices = locked(folder)
    result = analyze(info, choices, panel.load("evaluation"), folder)
    print(json.dumps({k: v for k, v in result["contrasts"].items()
                      if v["primary_dynamic"] or k == "single__raw"}, indent=2))


if __name__ == "__main__":
    main()
