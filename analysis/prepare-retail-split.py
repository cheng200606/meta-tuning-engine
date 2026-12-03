"""Build the zero-call pilot split from a clean tau2-bench v2.0.0 checkout."""

import argparse
import difflib
import hashlib
import json
import subprocess
from pathlib import Path


COMMIT = "989d3285ae669e49503324bdb9981bf14fccedeb"
TASKS_SHA256 = "8e03ebce7901bd6218e7a7dc3105faa9324091a68058f7fe61c65262868812e8"
DOMAIN = "data/tau2/domains/retail"
SEED = "review-vs-rerun-retail-v1"


def scenario_families(tasks):
    families = {task_id: task_id for task_id in tasks}
    reasons = {
        task_id: " ".join(task["user_scenario"]["instructions"]["reason_for_call"].lower().split())
        for task_id, task in tasks.items()
    }
    for left, left_reason in reasons.items():
        for right, right_reason in reasons.items():
            if int(right) >= int(left) or families[left] == families[right]:
                continue
            same_opening = left_reason.split(".", 1)[0] == right_reason.split(".", 1)[0]
            matcher = difflib.SequenceMatcher(None, left_reason, right_reason, autojunk=False)
            similar = not same_opening and matcher.quick_ratio() >= 0.85 and matcher.ratio() >= 0.85
            if same_opening or similar:
                old_family = families[left]
                for member in families:
                    if families[member] == old_family:
                        families[member] = families[right]
    return families


def stratum(task):
    criteria = task["evaluation_criteria"]
    if criteria["reward_basis"] == ["DB"]:
        return "db-only"
    writes = {
        action["name"].split("_", 1)[0]
        for action in criteria["actions"] or []
        if action["name"].startswith(("cancel_", "exchange_", "modify_", "return_", "transfer_"))
    }
    if len(writes) == 1:
        return next(iter(writes))
    return "mixed" if writes else "no-write"


def choose(pool, count, tasks, families, used_families):
    groups = {}
    for task_id in sorted(pool, key=lambda value: hashlib.sha256(f"{SEED}:{value}".encode()).digest()):
        groups.setdefault(stratum(tasks[task_id]), []).append(task_id)
    chosen = []
    while len(chosen) < count:
        size_before = len(chosen)
        for group in sorted(groups):
            candidates = groups[group]
            while candidates and families[candidates[0]] in used_families:
                candidates.pop(0)
            if candidates:
                task_id = candidates.pop(0)
                used_families.add(families[task_id])
                chosen.append({"task_id": task_id, "family": families[task_id], "stratum": group})
            if len(chosen) == count:
                break
        if len(chosen) == size_before:
            raise ValueError(f"Only {len(chosen)} distinct families available for {count} tasks")
    return chosen


def build_split(checkout):
    def git_show(file):
        return subprocess.check_output(["git", "-C", str(checkout), "show", f"{COMMIT}:{DOMAIN}/{file}"])

    raw = git_show("tasks.json")
    if hashlib.sha256(raw).hexdigest() != TASKS_SHA256:
        raise ValueError("Unexpected Retail task file hash")
    tasks = {task["id"]: task for task in json.loads(raw)}
    pools = json.loads(git_show("split_tasks.json"))
    if set(pools["train"]).intersection(pools["test"]) or set(pools["train"] + pools["test"]) != tasks.keys():
        raise ValueError("Official train/test pools do not partition the Retail task IDs")
    families = scenario_families(tasks)
    used_families = set()
    development = choose(pools["train"], 12, tasks, families, used_families)
    held_out = choose(pools["test"], 24, tasks, families, used_families)
    return {"tau2_commit": COMMIT, "tasks_sha256": TASKS_SHA256, "selection_seed": SEED,
            "development": development, "held_out": held_out}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Local upstream Git clone containing the pinned commit")
    print(json.dumps(build_split(parser.parse_args().checkout), indent=2))
