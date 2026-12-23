"""Independent R2 replay and validation cross-check. No calls, training or file writes.

Run from the repository with python analysis/next/crosscheck.py. Each round
is represented by four integer bitsets, least significant bit first in task
order. Only the final comparisons use the analysis outputs under results/.
"""
from collections import Counter
import csv
from fractions import Fraction
import json
from math import comb
from pathlib import Path

if __package__:
    from .audit_panel import audit, AuditError
else:
    from audit_panel import audit, AuditError


ROOT = Path(__file__).resolve().parents[2]
STYLES = ("direct", "forward", "reverse", "verify")
MODELS = ("glm", "qwen")
PATHS = ("raw", "single", "full")
TOL = Fraction(1, 10**10)


class Mismatch(ValueError):
    pass


def require(condition, explanation):
    if not condition:
        raise Mismatch(explanation)


def rank(bits, entrants):
    # A one-vote lead always dominates a tie advantage of at most three.
    return sorted(entrants, key=lambda i: i - 4 * bits[i].bit_count())


def advance(bits, entrants):
    return frozenset(rank(bits, entrants)[:len(entrants) // 2])


def query(bits, entrants, width=6):
    """Return queried column, task bit, displaced column, incoming column.

    In one column every eligible bit moves the score by exactly four. It
    suffices to test against the worst winner or the strongest outsider.
    This function has no access to the execution labels.
    """
    ordered = rank(bits, entrants)
    k = len(ordered) // 2
    last, first = ordered[k - 1:k + 1]
    scores = [4 * x.bit_count() - i for i, x in enumerate(bits)]
    for i in ordered[k:]:
        zeros = ((1 << width) - 1) ^ bits[i]
        if zeros and scores[i] + 4 > scores[last]:
            return i, zeros & -zeros, last, i
    for i in reversed(ordered[:k]):
        ones = bits[i]
        if ones and scores[i] - 4 < scores[first]:
            return i, ones & -ones, i, first
    return None


def replay(proxy, execution):
    """Three separate tournaments, including local events on single's own entrants."""
    raw = single = full = frozenset(range(4))
    corrections = local = strict = 0
    for a, h in zip(proxy, execution, strict=True):
        raw, full = advance(a, raw), advance(h, full)
        initial = advance(a, single)
        selected = query(a, single)
        final = initial
        if selected is not None:
            col, bit, old, new = selected
            if (a[col] ^ h[col]) & bit:
                corrections += 1
                final = (initial - {old}) | {new}
                if advance(h, single) == initial:
                    local += 1
                    strict += h[old].bit_count() > h[new].bit_count()
        single = final
    (r,), (s,), (f,) = raw, single, full
    last = execution[-1]
    return dict(raw=r, single=s, full=f, actual_corrections=corrections, local_events=local,
                strict_local=strict, introduced=r == f and s != f, repaired=r != f and s == f,
                reference_minus_single=last[f].bit_count() - last[s].bit_count())


def exact(added, fixed):
    """Two-sided conditional McNemar test via integer binomial masses."""
    n = added + fixed
    tail = sum(comb(n, i) for i in range(min(added, fixed) + 1))
    return min(Fraction(1), Fraction(2 * tail, 1 << n))


def estimate(cases):
    out = {}
    for base in MODELS:
        rows = [r for (b, _), r in cases.items() if b == base]
        added = sum(r["introduced"] for r in rows)
        fixed = sum(r["repaired"] for r in rows)
        out[base] = dict(blocks=len(rows), introduced=added, repaired=fixed,
                         raw_misses=sum(r["raw"] != r["full"] for r in rows),
                         single_misses=sum(r["single"] != r["full"] for r in rows),
                         actual_corrections=sum(r["actual_corrections"] for r in rows),
                         local_events=sum(r["local_events"] for r in rows),
                         strict_local=sum(r["strict_local"] for r in rows),
                         p_exact=exact(added, fixed))
    previous = Fraction(0)
    for i, result in enumerate(sorted(out.values(), key=lambda m: m["p_exact"])):
        previous = min(Fraction(1), max(previous, (len(out) - i) * result["p_exact"]))
        result["p_holm"] = previous
    return out


def records(path):
    with path.open(encoding="utf-8-sig") as handle:
        for line in handle:
            yield json.loads(line, parse_float=Fraction)


def read_panel(split, tasks):
    # Authenticate the complete artifacts and transcript scoring first. No
    # dependency on the main analysis, fitted tables or decisions.
    checked = audit(split)
    require(checked["all_labels_available"], "missing labels require separate bounds")
    path = ROOT / "experiments" / ("2026-12-19-r2-" + split)
    report = json.loads((path / "report.json").read_text(encoding="utf-8"))
    require(report["state"] == "finished" and report["saved"] == report["planned"], "incomplete source")
    selected = [t for t in tasks if t["split"] == split]
    blocks = 48 if split == "comparison" else 12
    positions = {}
    for block in range(blocks):
        for stage in range(2):
            group = [t for t in selected if t["block"] == block and t["stage"] == stage]
            require(len(group) == 6, "task group size mismatch")
            for i, task in enumerate(group):
                positions[task["id"]] = block, stage, 1 << i
    require(len(positions) == len(selected) == blocks * 12, "manifest coverage mismatch")
    per_base = {(b, j): ([[0] * 4 for _ in range(2)], [[0] * 4 for _ in range(2)])
                for b in MODELS for j in range(blocks)}
    seen = set()
    for row in records(path / "episodes.jsonl"):
        if row["trial"] != 0:
            continue
        task, base, col = row["task_id"], row["base"], STYLES.index(row["config_id"])
        key = task, base, col
        require(key not in seen, "duplicate first execution")
        seen.add(key)
        block, stage, bit = positions[task]
        a, h = per_base[base, block]
        require(type(row["success"]) is bool, "missing execution label")
        if row["success"]:
            h[stage][col] |= bit
        if split == "comparison":
            require(type(row["proxy"]) is bool, "missing blind judgment")
            if row["proxy"]:
                a[stage][col] |= bit
    require(len(seen) == len(positions) * len(MODELS) * len(STYLES), "first execution matrix incomplete")
    return per_base


def validation_rates(panel):
    """Independent accuracy of each fixed configuration before reading any choices."""
    rates = {}
    for base in MODELS:
        rounds = [row for (b, _), (_, h) in panel.items() if b == base for row in h]
        rates[base] = [Fraction(sum(row[col].bit_count() for row in rounds), 6 * len(rounds))
                       for col in range(4)]
    return rates


def check_cases(cases, estimates, rows, summaries):
    seen = set()
    for row in rows:
        key = row["base"], row["block"]
        require(key in cases and key not in seen, "unknown or duplicated published case")
        seen.add(key)
        for field, expected in cases[key].items():
            value = row[field]
            require(type(value) in ((int, bool) if type(expected) is bool else (int,)) and value == expected,
                    f"{key[0]} block {key[1]} differs in {field}")
    require(seen == set(cases), "published cases incomplete")
    for base in MODELS:
        for field in ("p_exact", "p_holm"):
            require(abs(estimates[base][field] - Fraction(summaries[base][field])) <= TOL,
                    f"{base} differs in {field}")


def score_choices(cases, rates, choices):
    """Use locked weights as supplied, independently checking the three reference paths."""
    seen, methods = set(), set()
    totals = Counter()
    for row in choices:
        base, block, method = row["base"], row["block"], row["method"]
        key = base, block, method
        require((base, block) in cases and key not in seen and isinstance(method, str) and method,
                "unknown or duplicated choice")
        seen.add(key)
        methods.add(method)
        weights = row["weights"]
        require(len(weights) == 4 and all(type(w) in (int, Fraction, float) and 0 <= w <= 1 for w in weights),
                "invalid choice weights")
        w = tuple(map(Fraction, weights))
        require(abs(sum(w) - 1) <= TOL, "choice probability mass differs from one")
        if method in PATHS:
            selected = cases[base, block][method]
            require(all(abs(v - int(c == selected)) <= TOL for c, v in enumerate(w)),
                    f"{base} block {block} differs in locked {method} choice")
        totals[base, method] += sum(x * y for x, y in zip(w, rates[base], strict=True))
    require(set(PATHS) <= methods and len(seen) == len(cases) * len(methods), "incomplete choice grid")
    n = Counter(b for b, _ in cases)
    scores = {(b, m): 100 * total / n[b] for (b, m), total in totals.items()}
    for method in methods:
        scores["all", method] = sum(scores[b, method] for b in MODELS) / len(MODELS)
    return scores


def check_scores(expected, rows):
    seen = set()
    maximum = Fraction(0)
    for line, row in enumerate(rows, start=2):
        key = row["base"], row["method"]
        require(key in expected and key not in seen, f"unexpected validation entry at line {line}")
        seen.add(key)
        error = abs(Fraction(row["all_pct"]) - expected[key])
        require(error <= TOL, f"validation accuracy mismatch at line {line}")
        maximum = max(error, maximum)
    require(seen == set(expected), "incomplete validation table")
    return maximum


def crosscheck():
    tasks = json.loads((ROOT / "docs/next/tasks.json").read_text(encoding="utf-8"))["tasks"]
    candidates = read_panel("comparison", tasks)
    cases = {key: replay(a, h) for key, (a, h) in candidates.items()}
    estimates = estimate(cases)
    rates = validation_rates(read_panel("evaluation", tasks))

    # Open the main analysis outputs only after recomputing all panel statistics.
    folder = ROOT / "docs/next/results"
    comparison = json.loads((folder / "comparison.json").read_text(encoding="utf-8-sig"), parse_float=Fraction)
    check_cases(cases, estimates, records(folder / "cases.jsonl"), comparison["estimates"]["models"])
    scores = score_choices(cases, rates, records(folder / "choices.jsonl"))
    with (folder / "validation-scores.csv").open(encoding="utf-8-sig", newline="") as handle:
        error = check_scores(scores, csv.DictReader(handle))
    methods = len(scores) // (len(MODELS) + 1)
    return {"ok": True, "cases_checked": len(cases), "models": estimates,
            "validation_tasks": 144, "choice_rows_checked": methods * len(cases),
            "methods_checked": methods, "validation_rows_checked": len(scores),
            "max_abs_error_pct": float(error), "dynamic_choices_reoptimized": False}


if __name__ == "__main__":
    try:
        result = crosscheck()
    except (Mismatch, AuditError) as exc:
        result = {"ok": False, "error": str(exc)}
    except (OSError, KeyError, TypeError, ValueError, AttributeError, ArithmeticError):
        result = {"ok": False, "error": "missing or malformed source or analysis table"}
    print(json.dumps(result, sort_keys=True, default=str))
    raise SystemExit(0 if result["ok"] else 1)
