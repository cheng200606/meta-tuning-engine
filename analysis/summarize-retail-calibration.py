"""Summarize Retail calibration archives without contacting a model or updating the inputs."""

import argparse
from collections import Counter, defaultdict
from functools import lru_cache
import hashlib
from itertools import combinations
import json
from pathlib import Path
from subprocess import check_output


ROOT = Path(__file__).resolve().parents[1]
COORDINATE = ("base", "config_id", "task_id", "seed")
CONTROLS = ("split_sha256", "temperature", "max_steps", "max_agent_attempts", "simulator", "language_judge")


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache
def protocol_at(commit):
    paths = ("analysis/luna_retail_protocol.py", "analysis/retail_agent.py")
    return tuple(hashlib.sha256(check_output(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT
    ).replace(b"\r\n", b"\n")).hexdigest() for path in paths)


def comparable_key(snapshot):
    if any(snapshot.get(key) is None for key in CONTROLS):
        return None
    protocol = protocol_at(snapshot["commit"])
    if snapshot.get("luna_protocol_sha256", protocol[0]) != protocol[0]:
        raise ValueError("Simulator snapshot does not match its committed protocol")
    return (
        *(snapshot[key] for key in CONTROLS), *protocol,
        snapshot.get("text_first_turn", False), snapshot.get("max_simulator_attempts", 6),
    )


def read_run(folder):
    report = load_json(folder / "report.json")
    snapshot = load_json(folder / "config.snapshot.json")
    episode = report["episode"]
    if any(snapshot[key] != episode[key] for key in COORDINATE) or snapshot["commit"] != report["commit"]:
        raise ValueError(f"Coordinate mismatch in {folder.name}")
    entry = {key: episode[key] for key in COORDINATE}
    entry.update(run=folder.name, success=episode["success"],
                 termination=episode.get("termination_reason", episode.get("failure_reason")))
    trace_name = episode.get("trace_path")
    if trace_name:
        if trace_name not in {"trace.json", "trace.partial.json"}:
            raise ValueError(f"Unexpected trace path in {folder.name}")
        entry["trace_sha256"] = hashlib.sha256((folder / trace_name).read_bytes()).hexdigest()
    if episode.get("status") == "truncated":
        entry["status"] = "truncated"
    elif type(entry["success"]) is bool:
        entry["status"] = "scored"
    elif entry["success"] == "infra_error":
        entry["status"] = "infrastructure_error"
    else:
        entry["status"] = "unscored"
    score = episode.get("score", {})
    entry.update(db_success=score.get("db_success"), language_status=score.get("language_status"),
                 estimated_cny_micros=report.get("estimated_cny_micros"),
                 settled_cny_micros=report.get("settled_cny_micros"),
                 luna_calls=len(report["luna"]))
    key = comparable_key(snapshot) if entry["status"] == "scored" else None
    return entry, key


def summarize(out_root, annotations):
    runs, repeat_groups, diagnostics, unfinalized = [], defaultdict(list), [], []
    for folder in sorted(out_root.glob("retail-calibration-*")):
        if not folder.is_dir():
            continue
        if not (folder / "report.json").is_file():
            if (folder / "config.snapshot.json").is_file():
                unfinalized.append(folder.name)
            else:
                diagnostics.append(folder.name)
            continue
        entry, key = read_run(folder)
        annotation = annotations.get(folder.name, {})
        entry["protocol_deviation"] = annotation.get("protocol_deviation")
        if key and not entry["protocol_deviation"]:
            coordinate = tuple(entry[field] for field in COORDINATE[:-1])
            repeat_groups[coordinate, key].append(entry)
        review = annotation.get("review")
        if review:
            if review["trace_sha256"] != entry.get("trace_sha256"):
                raise ValueError(f"Review evidence hash mismatch in {folder.name}")
            if entry["language_status"] != "scored" or entry["db_success"] is not True:
                raise ValueError(f"Review requires a scored language assertion in {folder.name}")
            reviewed = review["success"]
            if reviewed is not None and type(reviewed) is not bool:
                raise ValueError(f"Invalid review verdict in {folder.name}")
            entry["language_review"] = {
                **review, "disagrees": None if reviewed is None else reviewed != entry["success"],
            }
        runs.append(entry)
    if unknown := annotations.keys() - {run["run"] for run in runs}:
        raise ValueError(f"Annotations refer to missing runs: {sorted(unknown)}")
    pairs = []
    for group in repeat_groups.values():
        observed = Counter(run["seed"] for run in group)
        for first, second in combinations(group, 2):
            # Repeated coordinates need a declared replicate identity before pairing.
            if first["seed"] == second["seed"] or any(observed[run["seed"]] > 1 for run in (first, second)):
                continue
            pairs.append({"runs": [first["run"], second["run"]],
                          "success_disagrees": first["success"] != second["success"]})
    return {
        "run_statuses": dict(Counter(run["status"] for run in runs)),
        "unpaired_diagnostic_directories": diagnostics,
        "unfinalized_calibration_directories": unfinalized,
        "same_condition_outcome_pairs": pairs,
        "review_pairs": [run["run"] for run in runs if run.get("language_review")],
        "runs": runs,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal_root", type=Path)
    parser.add_argument("--annotations", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.journal_root, load_json(args.annotations) if args.annotations else {}),
                     ensure_ascii=False, indent=2))
