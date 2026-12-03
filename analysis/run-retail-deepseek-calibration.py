"""Run the first paid development coordinate with separate interactive Luna turns."""

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
from subprocess import check_output
import time


def emit(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"

    from loguru import logger
    from tau2.data_model.message import UserMessage
    from tau2.user.user_simulator import DummyUser
    from luna_retail_protocol import language_prompt, parse_simulator_reply, simulator_prompt
    from retail_development import SPLIT_PATH, load_development_task, run_development_episode, score_development_trace
    from retail_metered_client import MeteredRequestStatusError, MeteredRetailClient

    logger.remove()
    task = load_development_task("76")
    instructions = task.user_scenario.instructions
    if hasattr(instructions, "model_dump"):
        instructions = instructions.model_dump(mode="json")
    root = SPLIT_PATH.parents[1]
    episode_id = "deepseek-flash-76-concise-p3-7"
    args.output.mkdir()
    trace_path = args.output / "trace.json"
    costs = args.output / "costs.jsonl"
    snapshot = {
        "mode": "paid_development_calibration", "task_id": task.id, "config_id": "concise-p3",
        "base": "deepseek-flash", "seed": 7, "temperature": 0, "max_steps": 24,
        "commit": check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
        "split_sha256": hashlib.sha256(SPLIT_PATH.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "global_budget_cny_micros": 100_000_000, "episode_reservation_limit_cny_micros": 12_607_488,
        "max_agent_attempts": 6, "simulator": "gpt-6-luna", "language_judge": "gpt-6-luna",
    }

    def save(name, data):
        (args.output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    save("config.snapshot.json", snapshot)
    luna_calls = []

    def luna(kind, prompt):
        emit({"kind": kind, "prompt": prompt})
        started = time.perf_counter()
        raw = input()
        reply = json.loads(raw)
        if not isinstance(reply["response"], str) or not reply["agent_id"]:
            raise ValueError("Expected Luna output and agent ID")
        luna_calls.append({"role": kind, "agent_id": reply["agent_id"],
                           "elapsed_seconds": time.perf_counter() - started})
        save("luna-calls.json", luna_calls)
        return reply["response"]

    class LunaUser(DummyUser):
        def generate_next_message(self, message, state):
            if len(luna_calls) >= 6:
                raise MeteredRequestStatusError(episode_id, "simulator_attempt_limit")
            state.messages.append(message)
            prompt = simulator_prompt(instructions, [m.model_dump(mode="json") for m in state.messages])
            reply = UserMessage.text(parse_simulator_reply(luna("user_simulator", prompt)))
            state.messages.append(reply)
            return reply, state

    def judge(assertions, history):
        return luna("language_judge", language_prompt(assertions, [m.model_dump(mode="json") for m in history]))

    worker = Path(__file__).with_name("retail-deepseek-calibration-worker.ts")
    command = ["node", f"--env-file={root / '.env'}", "--import", "tsx/esm", str(worker), "--execute", str(costs)]
    row = {key: snapshot[key] for key in ("task_id", "config_id", "base", "seed")}

    def save_partial(messages, tool_turns):
        save("trace.partial.json", {
            "messages": [message.model_dump(mode="json") for message in messages],
            "tool_turns": tool_turns,
        })
        row["trace_path"] = "trace.partial.json"

    try:
        with MeteredRetailClient(command, episode_id) as client:
            episode = run_development_episode(
                task.id, episode_id=episode_id, agent_model="deepseek-flash", agent_args={},
                user=LunaUser(), prompt_style="concise", tool_limit=3, seed=7, max_steps=24,
                max_errors=2, generate_agent=client.generate_agent, save_partial=save_partial,
            )
        trace_path.write_text(episode.trace.model_dump_json(), encoding="utf-8")
        score = score_development_trace(episode.trace, judge)
        row.update(success=score.success, score=asdict(score), tool_turns=episode.tool_turns,
                   termination_reason=episode.trace.termination_reason.value, trace_path=trace_path.name)
    except MeteredRequestStatusError as error:
        if error.status in {"agent_attempt_limit", "simulator_attempt_limit", "budget_exhausted"}:
            row.update(success=None, status="truncated", failure_reason=error.status)
        else:
            row.update(success="infra_error", failure_reason=error.status)
    except Exception as error:
        row.update(success="infra_error", failure_reason=type(error).__name__)
    (args.output / "episodes.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    entries = [json.loads(line) for line in costs.read_text(encoding="utf-8").splitlines()] if costs.exists() else []
    settled = [entry for entry in entries if entry["type"] == "settled"]
    report = {
        "seed": snapshot["seed"], "commit": snapshot["commit"], "episode": row, "luna": luna_calls,
        "reserved_cny_micros": sum(entry["upperBound"] for entry in entries if entry["type"] == "reserved"),
        "settled_cny_micros": sum(entry["actual"] for entry in settled) if settled else None,
        "estimated_cny_micros": sum(entry["usage"].get("estimatedCnyMicros", 0)
                                    for entry in entries if entry["type"] == "usage"),
    }
    save("report.json", report)
    emit({"kind": "result", **report})


if __name__ == "__main__":
    main()
