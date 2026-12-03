"""Run a complete offline Retail development episode through a single cost journal."""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def deny_network(event, _args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError(f"Network access during offline Retail check: {event}")


def main():
    sys.addaudithook(deny_network)
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"

    from loguru import logger
    from tau2.data_model.message import SystemMessage, UserMessage
    from tau2.user.user_simulator import DummyUser
    from tau2.user.user_simulator_base import STOP
    from retail_development import load_development_task, run_development_episode, score_development_trace
    from retail_metered_client import MeteredRetailClient

    logger.remove()
    task = load_development_task("76")
    criteria = task.evaluation_criteria
    calls = [
        {"id": f"call-{i}", "type": "function",
         "function": {"name": action.name, "arguments": json.dumps(action.arguments)}}
        for i, action in enumerate(criteria.actions)
    ]

    def chat(kind, content, **fields):
        return {"kind": kind, "message": {"role": "assistant", "content": content, **fields}}

    fixture = [
        chat("user_simulator", "Please handle my cancellation request."),
        chat("agent", None, tool_calls=calls),
        chat("agent", "The total price is $1,939.05."),
        chat("user_simulator", STOP),
        chat("initial_judge", json.dumps({"results": [
            {"expectedOutcome": assertion, "metExpectation": True} for assertion in criteria.nl_assertions
        ]})),
    ]

    class MeteredFixtureUser(DummyUser):
        def generate_next_message(self, message, state):
            state.messages.append(message)
            reply = client.complete("user_simulator", "fixture", state.flip_roles())
            result = UserMessage.text(reply.content, usage=reply.usage)
            state.messages.append(result)
            return result, state

    def judge(expected, history):
        criteria_prompt = SystemMessage(role="system", content=json.dumps({"assertions": expected}))
        return client.complete("initial_judge", "fixture", [criteria_prompt, *history]).content

    worker = Path(__file__).with_name("retail-metered-fixture.ts")
    with TemporaryDirectory() as tmp:
        plan = Path(tmp) / "fixture.json"
        journal = Path(tmp) / "costs.jsonl"
        plan.write_text(json.dumps(fixture), encoding="utf-8")
        command = ["node", "--import", "tsx/esm", str(worker), str(plan), str(journal)]
        with MeteredRetailClient(command, "offline-task-76") as client:
            episode = run_development_episode(
                task.id, episode_id="offline-task-76", agent_model="fixture", agent_args={},
                user=MeteredFixtureUser(), prompt_style="concise", tool_limit=3,
                seed=7, max_steps=12, max_errors=2, generate_agent=client.generate_agent,
            )
            score = score_development_trace(episode.trace, judge)
        entries = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
        reservations = [row for row in entries if row["type"] == "reserved"]
        usage = [row for row in entries if row["type"] == "usage"]
        if (
            score.success is not True
            or [row["kind"] for row in reservations] != [row["kind"] for row in fixture]
            or [row["id"] for row in reservations] != [row["id"] for row in usage]
            or any(row["type"] == "settled" for row in entries)
        ):
            raise ValueError("Unexpected outcome or cost journal in the offline full episode")
        print(json.dumps({
            "mode": "offline_fixture", "task": task.id, "db_success": score.db_success, "success": score.success,
            "metered_roles": [row["kind"] for row in reservations],
            "mock_usage_cny_micros": sum(row["usage"]["estimatedCnyMicros"] for row in usage),
            "reserved_cny_micros": sum(row["upperBound"] for row in reservations),
            "billed_cny_micros": 0, "external_model_calls": 0,
        }, indent=2))


if __name__ == "__main__":
    main()
