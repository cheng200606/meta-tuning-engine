"""Strict, split-specific loader and calibration. No data is loaded on import."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

if __package__:
    from . import audit_panel, decision
else:
    import audit_panel
    import decision

ROOT = Path(__file__).resolve().parents[2]
HOME = ROOT / "docs/next"
STYLES = ("direct", "forward", "reverse", "verify")
BASES = ("glm", "qwen")
FAMILIES = ("dispatch", "calendar", "stacks")
ORDER = tuple(range(4))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False)+"\n",
                    encoding="utf8", newline="\n")


def rows_file(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def lines_file(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8", newline="\n") as f:
        for row in rows:
            f.write(audit_panel.compact(row) + "\n")


def digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


@dataclass(frozen=True)
class Observation:
    tid: str
    context: decision.Context
    bits: tuple[int | None, ...]  # A0, H0, A1, H1
    tokens: tuple[int, ...]
    reason: tuple[str | None, ...]
    same_text: bool

    def bit(self, var):
        if self.bits[var] is None:
            raise ValueError(f"{self.tid}: unavailable {decision.NAMES[var]}")
        return self.bits[var]


Stage = tuple[tuple[Observation, ...], ...]
Block = tuple[Stage, Stage]


@dataclass
class Dataset:
    split: str
    bases: tuple[str, ...]
    blocks: dict[tuple[str, int], Block]
    audit: dict
    missing: list

    def cells(self, base=None):
        return (cell for (b, _), stages in self.blocks.items() if base is None or b == base
                for stage in stages for col in stage for cell in col)


def assemble(split, data, rows, report):
    bases = tuple(data["models"])
    if tuple(data["styles"]) != STYLES:
        raise ValueError("Style priority changed")
    by_stage = defaultdict(list)
    for t in data["tasks"]:
        if t["split"] == split:
            by_stage[t["block"], t["stage"]].append(t)
    grouped = {}
    missing = []
    trials = 1 if split == "evaluation" else 2
    for block, stage in by_stage:
        tasks = by_stage[block, stage]
        if len(tasks) != 6 or {(t["family"], t["harder"]) for t in tasks} != {
                (f, d) for f in FAMILIES for d in (0, 1)}:
            raise ValueError("Unbalanced stage")
        for base in bases:
            cols = []
            for style in STYLES:
                obs = []
                for task in tasks:
                    tid = task["id"]
                    matched = [rows[f"{tid}__{base}__{style}__{j}"] for j in range(trials)]
                    bits, tokens = [], []
                    for r in matched:
                        a = r["proxy"]
                        h = r["success"] if isinstance(r["success"], bool) else None
                        if h is None or trials == 2 and a is None:
                            missing.append(dict(uid=r["uid"], block=block, base=base, trial=r["trial"],
                                                missing_h=h is None, missing_a=trials == 2 and a is None))
                        bits.extend(int(x) if x is not None else None for x in (a, h))
                        tokens.append(r["prompt_tokens"] + r["completion_tokens"] + r["judge_tokens"])
                    obs.append(Observation(tid, (base, task["family"], task["harder"], style), tuple(bits),
                                           tuple(tokens), tuple(r["failure_reason"] for r in matched),
                                           trials == 2 and matched[0]["final_answer"] == matched[1]["final_answer"]))
                cols.append(tuple(obs))
            grouped[base, block, stage] = tuple(cols)
    blocks = {(base, b): (s, grouped[base, b, 1]) for (base, b, stage), s in grouped.items() if stage == 0}
    return Dataset(split, bases, blocks, report, missing)


def load(split):
    report = audit_panel.audit(split)
    directory = ROOT / "experiments" / ("2026-12-19-r2-" + split)
    data = json.loads((HOME/"tasks.json").read_bytes())
    if tuple(data["models"]) != BASES:
        raise ValueError("Frozen R2 models differ")
    rows = {r["uid"]: r for _, r in audit_panel.records(directory / "episodes.jsonl")}
    report["sha256_lf"] = {name: digest(directory/name)
                           for name in ("config.snapshot.json", "episodes.jsonl", "report.json")}
    report["committed_capture"] = json.loads((directory/"config.snapshot.json").read_bytes())["commit"]
    report["first_retained_utc"] = min(x["agent"]["time"] for x in rows.values() if x["agent"])
    report["end_utc"] = json.loads((directory/"report.json").read_bytes())["as_of"]
    report["issues"] = dict(sorted(Counter(i for r in rows.values() for i in r["issues"]).items()))
    return assemble(split, data, rows, report)


def calibration(dataset):
    if dataset.split != "cal" or dataset.missing:
        raise ValueError("Only complete calibration pairs are permitted")
    pairs = [(cell.context, cell.bits) for cell in dataset.cells()]
    tables = {mode: decision.fit(pairs, mode) for mode in ("joint", "pooled", "independent")}
    fixed = {}
    for base in dataset.bases:
        totals = [sum(c.bit(1)+c.bit(3) for c in dataset.cells(base) if c.context[-1] == style)
                  for style in STYLES]
        fixed[base] = totals.index(max(totals))
    return tables, fixed


def breakdown(dataset):
    """All observed coordinates including failures, never treating missing as zero."""
    rows = []
    for base in dataset.bases:
        cells = list(dataset.cells(base))
        groups = [(base, "*", "*", "*")]
        groups.extend((base, family, "*", "*") for family in FAMILIES)
        groups.extend((base, "*", "*", style) for style in STYLES)
        groups.extend((base, "*", hard, "*") for hard in (0, 1))
        groups.extend(sorted({c.context for c in cells}))
        for g in groups:
            obs = [c for c in cells if all(x == "*" or x == y for x, y in zip(g, c.context))]
            trials = [0] if dataset.split == "evaluation" else [0, 1]
            for tt in [[i] for i in trials] + ([trials] if len(trials) > 1 else []):
                pairs = [(c.bits[2*t], c.bits[2*t+1]) for c in obs for t in tt]
                cc = Counter(pairs)
                both = len(tt) == 2
                rows.append(dict(split=dataset.split, base=base, family=g[1], harder=g[2], style=g[3],
                                 trial="both" if both else tt[0], n=len(pairs),
                                 h_yes=sum(h == 1 for a, h in pairs), h_missing=sum(h is None for a, h in pairs),
                                 a_yes=sum(a == 1 for a, h in pairs) if dataset.split != "evaluation" else None,
                                 tp=cc[1, 1], tn=cc[0, 0], fp=cc[1, 0], fn=cc[0, 1],
                                 unpaired=sum(None in p for p in pairs),
                                 identical_output=sum(c.same_text for c in obs) if both else None,
                                 a_changed=sum(c.bits[0] != c.bits[2] for c in obs
                                               if None not in c.bits[0::2]) if both else None,
                                 h_changed=sum(c.bits[1] != c.bits[3] for c in obs
                                               if None not in c.bits[1::2]) if both else None))
    return rows
