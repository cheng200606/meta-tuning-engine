"""Run one candidate development episode with caller-supplied model participants."""

from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from tau2.data_model.simulation import SimulationRun
from tau2.data_model.tasks import Task
from tau2.domains.retail.environment import get_environment, get_tasks
from tau2.domains.retail.utils import RETAIL_TASK_SET_PATH
from tau2.orchestrator.orchestrator import Orchestrator

from retail_agent import RetailAgent
from retail_scoring import LanguageJudge, RetailScore, score_retail_trajectory


SPLIT_PATH = Path(__file__).resolve().parents[1] / "configs" / "retail-calibration-split.json"


class RetailTextOrchestrator(Orchestrator):
    def get_trajectory(self):
        # The turn-based orchestrator already appends messages in execution order.
        # Timestamps can come from injected participants before dispatch.
        messages = deepcopy(self.trajectory)
        for index, message in enumerate(messages):
            message.turn_idx = index
        return messages


def load_development_task(task_id: str) -> Task:
    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    if task_id not in {entry["task_id"] for entry in split["development"]}:
        raise ValueError(f"Task {task_id} is outside the candidate development split")
    task_bytes = Path(RETAIL_TASK_SET_PATH).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(task_bytes).hexdigest() != split["tasks_sha256"]:
        raise ValueError("Retail data does not match the pinned task file")
    return next(task for task in get_tasks("train") if task.id == task_id)


@dataclass(frozen=True)
class DevelopmentEpisode:
    trace: SimulationRun
    tool_turns: tuple[tuple[int, int], ...]


def run_development_episode(
    task_id: str, *, episode_id: str, agent_model: str, agent_args: dict, user,
    prompt_style: str, tool_limit: int, seed: int, max_steps: int, max_errors: int,
    generate_agent, save_partial=None, text_first_turn=False,
) -> DevelopmentEpisode:
    task = load_development_task(task_id)
    env = get_environment()
    agent = RetailAgent(
        tools=env.get_tools(), domain_policy=env.get_policy(), llm=agent_model,
        llm_args=agent_args, prompt_style=prompt_style, tool_limit=tool_limit,
        generate_agent=generate_agent, text_first_turn=text_first_turn,
    )
    orchestrator = RetailTextOrchestrator(
        domain="retail", task=task, environment=env, agent=agent, user=user,
        simulation_id=episode_id, seed=seed, max_steps=max_steps, max_errors=max_errors,
    )
    try:
        trace = orchestrator.run()
    except Exception:
        if save_partial is not None:
            save_partial(orchestrator.get_trajectory(), tuple(agent.tool_turns))
        raise
    return DevelopmentEpisode(trace, tuple(agent.tool_turns))


def score_development_trace(trace: SimulationRun, judge: LanguageJudge) -> RetailScore:
    if not trace.messages:
        raise ValueError("Retail text trajectory is missing")
    return score_retail_trajectory(load_development_task(trace.task_id), trace.messages, judge)
