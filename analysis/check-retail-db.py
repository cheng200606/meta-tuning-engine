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
    from tau2.evaluator.evaluator_env import EnvironmentEvaluator

    logger.remove()
    split_path = Path(__file__).resolve().parents[1] / "configs" / "retail-calibration-split.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))
    task_bytes = Path(RETAIL_TASK_SET_PATH).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(task_bytes).hexdigest() != split["tasks_sha256"]:
        raise ValueError("Retail data does not match the pinned task file")
    dev_ids = [entry["task_id"] for entry in split["development"]]
    train = {task.id: task for task in get_tasks("train")}
    noop_matches = 0
    for task_id in dev_ids:
        task = train[task_id]
        initial = task.initial_state
        history = list(initial.message_history or []) if initial else []
        start = perf_counter()
        no_action = EnvironmentEvaluator.calculate_reward(get_environment, task, history).db_check.db_reward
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
        positive = EnvironmentEvaluator.calculate_reward(get_environment, task, history).db_check.db_reward
        if positive != 1 or (task_id in {"34", "76"} and no_action != 0):
            raise ValueError(f"Unexpected DB score for development fixture {task_id}")
        noop_matches += int(no_action == 1)
        basis = ",".join(task.evaluation_criteria.reward_basis)
        print(f"task={task_id} basis={basis} no_action={no_action:g} "
              f"reference_actions={positive:g} pair_seconds={perf_counter() - start:.3f}")
    print(f"development_tasks={len(dev_ids)} reference_matches={len(dev_ids)} no_action_matches={noop_matches}")


if __name__ == "__main__":
    check_db()
