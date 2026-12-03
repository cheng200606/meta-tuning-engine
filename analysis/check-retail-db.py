"""Exercise the official Retail DB checker against positive and negative development fixtures."""

import json
import os
from pathlib import Path
from time import perf_counter


def check_db():
    os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
    from loguru import logger
    from tau2.data_model.message import AssistantMessage, ToolCall
    from tau2.domains.retail.environment import get_environment, get_tasks
    from tau2.evaluator.evaluator_env import EnvironmentEvaluator

    logger.remove()
    split_path = Path(__file__).resolve().parents[1] / "configs" / "retail-calibration-split.json"
    split = json.loads(split_path.read_text(encoding="utf-8"))
    dev_ids = {entry["task_id"] for entry in split["development"]}
    train = {task.id: task for task in get_tasks("train")}
    for task_id in ("76", "34"):
        if task_id not in dev_ids:
            raise ValueError(f"Task {task_id} is outside the development split")
        task = train[task_id]
        initial = task.initial_state
        history = list(initial.message_history or []) if initial else []
        start = perf_counter()
        negative = EnvironmentEvaluator.calculate_reward(get_environment, task, history).db_check.db_reward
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
            history.extend([AssistantMessage(role="assistant", tool_calls=[call]), env.get_response(call)])
        positive = EnvironmentEvaluator.calculate_reward(get_environment, task, history).db_check.db_reward
        if (negative, positive) != (0, 1):
            raise ValueError(f"DB checker did not distinguish fixtures for task {task_id}")
        print(f"task={task_id} missing_actions={negative:g} reference_actions={positive:g} pair_seconds={perf_counter() - start:.3f}")


if __name__ == "__main__":
    check_db()
