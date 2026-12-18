"""Summarize the frozen selection output and independently scored holdout records."""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
from statistics import mean


PRIMARY = "targeted_review"
COMPARATORS = ("extra_rerun", "random_review")
ISSUES = {"infra_error", "sandbox_error", "insufficient_evidence", "judge_error"}


def percentile(sorted_values, probability):
    position = probability * (len(sorted_values) - 1)
    left = int(position)
    right = min(left + 1, len(sorted_values) - 1)
    return sorted_values[left] + (sorted_values[right] - sorted_values[left]) * (position - left)


def paired_interval(scores_by_family, samples, seed, *, alpha=0.05):
    families = list(scores_by_family.values())
    if len(families) < 2:
        return None
    rng = random.Random(seed)
    # Each draw resamples whole families and retains all their paired task effects.
    sizes = [len(group) for group in families]
    totals = [sum(group) for group in families]
    boot = []
    for _ in range(samples):
        indices = rng.choices(range(len(families)), k=len(families))
        boot.append(sum(totals[i] for i in indices) / sum(sizes[i] for i in indices))
    boot.sort()
    return [percentile(boot, alpha / 2), percentile(boot, 1 - alpha / 2)]


def analyze_holdout(task_specs, lock, records, *, samples=10_000, bootstrap_seed=17):
    families = {task["task_id"]: task["family"] for task in task_specs}
    seeds = lock["seeds"]
    bases = lock["bases"]
    if not families or len(families) != len(task_specs) or not bases:
        raise ValueError("Expected a nonempty holdout with unique tasks and at least one locked base")
    if not seeds or any(type(seed) is not int for seed in seeds) or len(set(seeds)) != len(seeds):
        raise ValueError("Expected unique integer holdout seeds")
    if type(samples) is not int or samples < 1:
        raise ValueError("Expected a positive bootstrap sample count")
    methods = set(next(iter(bases.values())))
    if not {PRIMARY, *COMPARATORS} <= methods or any(set(choices) != methods for choices in bases.values()):
        raise ValueError("All bases must lock the three primary methods and the same optional references")
    for choices in bases.values():
        for choice in choices.values():
            cost = choice["search_cny_micros"]
            cap = choice["search_cap_cny_micros"]
            if not choice["config_id"] or type(cost) is not int or type(cap) is not int or not 0 <= cost <= cap:
                raise ValueError("Each locked choice needs a config ID and a settled search cost within its cap")
        if len({choices[method]["search_cap_cny_micros"] for method in (PRIMARY, *COMPARATORS)}) != 1:
            raise ValueError("Primary comparisons must share the same locked search cap within each base")

    expected = {
        (base, config, task, seed)
        for base, choices in bases.items()
        for config in {choice["config_id"] for choice in choices.values()}
        for task in families for seed in seeds
    }
    verdicts = {}
    unavailable = {}
    for row in records:
        key = (row["base"], row["config_id"], row["task_id"], row["seed"])
        if type(row["seed"]) is not int or key not in expected:
            raise ValueError(f"Unexpected holdout coordinate: {key}")
        if key in verdicts or key in unavailable:
            raise ValueError(f"Duplicate holdout coordinate: {key}")
        success = row["success"]
        if type(success) is bool and row.get("issue") is None:
            verdicts[key] = int(success)
        elif success is None and row.get("issue") in ISSUES:
            unavailable[key] = row["issue"]
        else:
            raise ValueError(f"Expected binary success or a documented evaluation issue: {key}")
    missing = expected - verdicts.keys() - unavailable.keys()

    def keys(base, method, task):
        cid = bases[base][method]["config_id"]
        return [(base, cid, task, seed) for seed in seeds]

    def method_report(method):
        by_base = {}
        for base in sorted(bases):
            observed = [verdicts[key] for task in families for key in keys(base, method, task) if key in verdicts]
            by_base[base] = {
                **bases[base][method],
                "successes": sum(observed),
                "valid": len(observed),
                "planned": len(families) * len(seeds),
            }
        return {
            "by_base": by_base,
            "success_rate": mean(row["successes"] / row["valid"] for row in by_base.values())
            if all(row["valid"] for row in by_base.values()) else None,
            "search_cny_micros": sum(row["search_cny_micros"] for row in by_base.values()),
        }

    def comparison(control):
        paired = defaultdict(list)
        dropped = []
        failures = []
        lower, upper = 0, 0
        for task, family in sorted(families.items()):
            pairs = [
                (left, right) for base in sorted(bases)
                for left, right in zip(keys(base, PRIMARY, task), keys(base, control, task), strict=True)
            ]
            if all(left in verdicts and right in verdicts for left, right in pairs):
                effect = mean(verdicts[left] - verdicts[right] for left, right in pairs)
                paired[family].append(effect * 100)
            else:
                dropped.append(task)
            for left, right in pairs:
                if left != right:
                    lower += verdicts.get(left, 0) - verdicts.get(right, 1)
                    upper += verdicts.get(left, 1) - verdicts.get(right, 0)
                if left in verdicts and right in verdicts and verdicts[left] < verdicts[right]:
                    failures.append({"task_id": task, "base": left[0], "seed": left[3]})
        effects = [effect for group in paired.values() for effect in group]
        denominator = len(families) * len(bases) * len(seeds)
        return {
            "control": control,
            "paired_tasks": len(effects),
            "paired_families": len(paired),
            "incomplete_tasks": dropped,
            "difference_pp": mean(effects) if effects else None,
            "paired_family_bootstrap_95_pp": paired_interval(paired, samples, bootstrap_seed),
            "paired_family_bootstrap_bonferroni_pp": paired_interval(
                paired, samples, bootstrap_seed, alpha=0.05 / len(COMPARATORS)
            ),
            "full_grid_missing_data_bounds_pp": [100 * lower / denominator, 100 * upper / denominator],
            "targeted_failed_control_succeeded": failures,
        }

    def coordinate(key):
        return dict(zip(("base", "config_id", "task_id", "seed"), key, strict=True))

    return {
        "holdout_tasks": len(families),
        "seeds": seeds,
        "bootstrap": {"samples": samples, "seed": bootstrap_seed, "unit": "task_family",
                      "primary_comparisons": len(COMPARATORS), "bonferroni_alpha_per_comparison": 0.05 / len(COMPARATORS)},
        "planned_unique_evaluations": len(expected),
        "valid_unique_evaluations": len(verdicts),
        "complete_grid": not missing and not unavailable,
        "missing": [coordinate(key) for key in sorted(missing)],
        "unavailable": [{**coordinate(key), "issue": unavailable[key]} for key in sorted(unavailable)],
        "methods": {method: method_report(method) for method in sorted(methods)},
        "comparisons": [comparison(control) for control in COMPARATORS],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", type=Path, help="Frozen task split JSON")
    parser.add_argument("selection", type=Path, help="Locked selections and search costs JSON")
    parser.add_argument("results", type=Path, help="Independently scored holdout results JSONL")
    parser.add_argument("--samples", type=int, default=10_000)
    parser.add_argument("--bootstrap-seed", type=int, default=17)
    args = parser.parse_args()
    sources = {name: getattr(args, name).read_bytes() for name in ("split", "selection", "results")}
    tasks = json.loads(sources["split"])["held_out"]
    lock = json.loads(sources["selection"])
    records = [json.loads(line) for line in sources["results"].splitlines() if line.strip()]
    report = analyze_holdout(tasks, lock, records, samples=args.samples, bootstrap_seed=args.bootstrap_seed)
    report["input_sha256"] = {name: hashlib.sha256(data).hexdigest() for name, data in sources.items()}
    print(json.dumps(report, indent=2, ensure_ascii=False))
