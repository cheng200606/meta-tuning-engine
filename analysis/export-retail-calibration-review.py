"""Replay completed Retail development archives and export anonymous judge evidence."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from blind_retail_review import make_blind_review, write_jsonl


COORDINATE = ("base", "config_id", "task_id", "seed")


def reject_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError(f"Network access during offline archive replay: {event}")


def replay_archive(folder):
    from tau2.data_model.simulation import SimulationRun
    from tau2.data_model.tasks import RewardType
    from tau2.domains.retail.environment import get_environment
    from tau2.evaluator.evaluator_env import EnvironmentEvaluator
    from retail_development import load_development_task

    snapshot = json.loads((folder / "config.snapshot.json").read_bytes())
    report = json.loads((folder / "report.json").read_bytes())
    episode = report["episode"]
    if episode.get("trace_path") != "trace.json" or type(episode.get("score", {}).get("db_success")) is not bool:
        raise ValueError(f"Expected a complete DB-scored trajectory in {folder.name}")
    coordinate = {field: episode[field] for field in COORDINATE}
    if any(snapshot[field] != value for field, value in coordinate.items()) or snapshot["commit"] != report["commit"]:
        raise ValueError(f"Snapshot coordinates disagree with report in {folder.name}")

    raw = (folder / "trace.json").read_bytes()
    trajectory = SimulationRun.model_validate_json(raw)
    if trajectory.task_id != coordinate["task_id"] or trajectory.seed != coordinate["seed"]:
        raise ValueError(f"Trajectory coordinates disagree with report in {folder.name}")
    task = load_development_task(trajectory.task_id)
    criteria = task.evaluation_criteria
    if criteria is None or set(criteria.reward_basis) not in (
        {RewardType.DB}, {RewardType.DB, RewardType.NL_ASSERTION}
    ):
        raise ValueError(f"Unsupported official reward basis in {folder.name}")
    db = EnvironmentEvaluator.calculate_reward(get_environment, task, trajectory.messages).db_check
    if db is None or db.db_reward not in (0, 1) or bool(db.db_reward) != episode["score"]["db_success"]:
        raise ValueError(f"Database replay disagrees with saved report in {folder.name}")
    assertions = list(criteria.nl_assertions or ()) if RewardType.NL_ASSERTION in criteria.reward_basis else []
    row = {**coordinate, "db_success": bool(db.db_reward), "assertions": assertions,
           "messages": [message.model_dump(mode="json") for message in trajectory.messages]}
    provenance = {**coordinate, "archive": folder.name, "archive_trace_sha256": hashlib.sha256(raw).hexdigest()}
    return row, provenance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("new_output_directory", type=Path)
    parser.add_argument("runs", type=Path, nargs="+")
    args = parser.parse_args()
    sys.addaudithook(reject_network)
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"

    from loguru import logger

    logger.remove()
    rows, source = zip(*(replay_archive(folder) for folder in args.runs))
    packets, index, automatic = make_blind_review(rows)
    provenance = {tuple(row[field] for field in COORDINATE): row for row in source}
    for case in [*index, *automatic]:
        case.update(provenance[tuple(case[field] for field in COORDINATE)])
    root = args.new_output_directory
    root.mkdir()
    private = root / "private"
    private.mkdir()
    write_jsonl(root / "review_packets.jsonl", packets)
    write_jsonl(private / "case_index.jsonl", index)
    write_jsonl(private / "automatic_scores.jsonl", automatic)
    print(json.dumps({"reference_replays": len(rows), "review_cases": len(packets), "automatic_scores": len(automatic)}))


if __name__ == "__main__":
    main()
