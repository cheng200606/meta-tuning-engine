"""Exercise the official Retail DB checker on the candidate development tasks."""

import hashlib
import json
import os
import sys
from pathlib import Path
from time import perf_counter


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError(f"Network access during offline Retail check: {event}")


def check_db():
    sys.addaudithook(deny_network)
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"
    from loguru import logger
    from tau2.data_model.message import AssistantMessage, ToolCall
    from tau2.domains.retail.environment import get_environment, get_tasks
    from tau2.domains.retail.utils import RETAIL_TASK_SET_PATH
    from retail_scoring import score_retail_trajectory

    logger.remove()
    split_path = Path(__file__).resolve().parents[1] / "configs" / "retail-calibration-split.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))
    task_bytes = Path(RETAIL_TASK_SET_PATH).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(task_bytes).hexdigest() != split["tasks_sha256"]:
        raise ValueError("Retail data does not match the pinned task file")
    task_rows = json.loads(task_bytes)
    assertion_ids = {row["id"] for row in task_rows if row["evaluation_criteria"].get("nl_assertions")}
    dev_ids = [entry["task_id"] for entry in split["development"]]
    held_out_ids = {entry["task_id"] for entry in split["held_out"]}
    print(f"populated_language_assertions={len(assertion_ids)}/{len(task_rows)} "
          f"development={len(assertion_ids.intersection(dev_ids))}/{len(dev_ids)} "
          f"held_out={len(assertion_ids & held_out_ids)}/{len(held_out_ids)}")
    train = {task.id: task for task in get_tasks("train")}
    noop_matches = 0
    judge_calls = 0

    def fixture_judge(expected, _trajectory):
        nonlocal judge_calls
        judge_calls += 1
        return json.dumps({"results": [
            {"expectedOutcome": assertion, "metExpectation": True} for assertion in expected
        ]})

    for task_id in dev_ids:
        task = train[task_id]
        initial = task.initial_state
        history = list(initial.message_history or []) if initial else []
        start = perf_counter()
        no_action = score_retail_trajectory(task, history, fixture_judge)
        env = get_environment()
        env.set_state(
            initialization_data=initial.initialization_data if initial else None,
            initialization_actions=initial.initialization_actions if initial else None,
            message_history=history,
        )
        for index, action in enumerate(task.evaluation_criteria.actions or []):
            if action.requestor != "assistant":
                raise ValueError(f"Unexpected requestor for Retail task {task_id}: {action.requestor}")
            call = ToolCall(id=f"gold-{index}", name=action.name,
                            arguments=action.arguments, requestor=action.requestor)
            response = env.get_response(call)
            if response.error:
                raise ValueError(f"Task {task_id}: reference action {index} failed")
            history.extend([AssistantMessage(role="assistant", tool_calls=[call]), response])
        positive = score_retail_trajectory(task, history, fixture_judge)
        if positive.success is not True or (task_id in {"34", "76"} and no_action.db_success):
            raise ValueError(f"Unexpected DB score for development fixture {task_id}")
        noop_matches += int(no_action.db_success)
        basis = ",".join(task.evaluation_criteria.reward_basis)
        print(f"task={task_id} basis={basis} no_action={int(no_action.db_success)} "
              f"reference_actions={int(positive.db_success)} language={positive.language_status} "
              f"pair_seconds={perf_counter() - start:.3f}")
    print(f"development_tasks={len(dev_ids)} reference_matches={len(dev_ids)} "
          f"no_action_matches={noop_matches} fixture_judge_calls={judge_calls}")


if __name__ == "__main__":
    check_db()
