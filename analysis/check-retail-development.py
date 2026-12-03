"""Rehearse the two paired comparisons locally, using task 76 and fake model calls."""

from dataclasses import asdict
import hashlib
import json
import os
import sys


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError(f"Network access during offline Retail check: {event}")


def main():
    sys.addaudithook(deny_network)
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"

    from loguru import logger
    from tau2.data_model.message import AssistantMessage, ToolCall, UserMessage
    from tau2.data_model.simulation import SimulationRun
    from tau2.user.user_simulator import DummyUser
    from tau2.user.user_simulator_base import STOP

    from retail_development import load_development_task, run_development_episode, score_development_trace

    logger.remove()
    task = load_development_task("76")
    actions = task.evaluation_criteria.actions
    if actions is None or len(actions) != 2:
        raise ValueError("Unexpected development fixture action count")
    calls = [
        ToolCall(id=f"fixture-{index}", name=action.name, arguments=action.arguments, requestor="assistant")
        for index, action in enumerate(actions)
    ]

    class ScriptedUser(DummyUser):
        def generate_next_message(self, message, state):
            content = "Please handle my cancellation request." if not state.messages else STOP
            response = UserMessage.text(content)
            state.messages.extend([message, response])
            return response, state

    def run(attempt: int, attempted_calls):
        responses = iter([
            AssistantMessage(role="assistant", tool_calls=attempted_calls),
            AssistantMessage.text("The total price is $1,939.05."),
        ])
        return run_development_episode(
            task.id, episode_id=f"fixture-{attempt}", agent_model="fixture",
            agent_args={"temperature": 0}, user=ScriptedUser(), prompt_style="concise",
            tool_limit=3, seed=7, max_steps=12, max_errors=2,
            generate_agent=lambda **_: next(responses),
        )

    def fixture_judge(verdict):
        def judge(expected, _history):
            return json.dumps({"results": [
                {"expectedOutcome": assertion, "metExpectation": verdict} for assertion in expected
            ]})
        return judge

    def from_saved_episode(episode):
        serialized = episode.trace.model_dump_json()
        return SimulationRun.model_validate_json(serialized), hashlib.sha256(serialized.encode()).hexdigest()

    initial, initial_hash = from_saved_episode(run(0, calls))
    repeat, repeat_hash = from_saved_episode(run(1, calls[:1]))
    reference = fixture_judge(True)
    original_score = score_development_trace(initial, fixture_judge(False))
    reference_score = score_development_trace(initial, reference)
    repeat_score = score_development_trace(repeat, reference)
    if not (original_score.db_success and original_score.success is False
            and reference_score.success is True and repeat_score.success is False
            and repeat_score.language_status == "skipped_db_failure"):
        raise ValueError("Unexpected scripted paired outcomes")
    print(json.dumps({
        "mode": "offline_fixture",
        "task_id": task.id,
        "configuration": {"prompt_style": "concise", "tool_limit": 3},
        "same_trace_different_judges": {
            "trace_sha256": initial_hash, "original": asdict(original_score),
            "reference": asdict(reference_score),
        },
        "independent_traces_same_judge": {
            "initial_trace_sha256": initial_hash, "repeat_trace_sha256": repeat_hash,
            "initial": asdict(reference_score), "repeat": asdict(repeat_score),
        },
        "external_model_calls": 0,
    }, indent=2))


if __name__ == "__main__":
    main()
