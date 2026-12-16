"""Run one Retail development coordinate with separate interactive Luna turns."""

import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
from subprocess import check_output
import time


def emit(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


DEEPSEEK_TARIFF_ID = "deepseek-flash-public-peak-2026-12-03"
AGENT_REQUEST_CAP = 2_101_248
MODELS = {"deepseek": "deepseek-flash", "qwen": "Qwen/Qwen3-8B"}
MAX_SIMULATOR_ATTEMPTS = 6


def verify_deepseek_cny_account(root):
    js = """
const response = await fetch('https://api.deepseek.com/user/balance', {
    headers: {Authorization: 'Bearer ' + process.env.DEEPSEEK_API_KEY},
    signal: AbortSignal.timeout(15000),
});
if (!response.ok) process.exit(1);
const account = await response.json();
const currencies = account.balance_infos.map(balance => balance.currency);
if (!account.is_available || currencies.length !== 1 || currencies[0] !== 'CNY') process.exit(1);
"""
    check_output(["node", "--use-env-proxy", f"--env-file={root / '.env'}",
                  "--input-type=module", "-e", js])


def deepseek_usage_ceiling(entry, reservation, receipt_counts):
    if reservation["kind"] != "agent" or reservation["upperBound"] != AGENT_REQUEST_CAP:
        return None
    if entry.get("tariffId") != DEEPSEEK_TARIFF_ID or entry.get("exceedsTokenCeiling") is not False:
        return None
    receipt = entry.get("providerRequestId")
    if not isinstance(receipt, str) or not receipt.strip() or receipt_counts[receipt] != 1:
        return None
    if entry.get("usageError") or entry.get("maxInputTokens") != 1_048_576 or entry.get("maxOutputTokens") != 512:
        return None
    usage = entry.get("usage")
    if not isinstance(usage, dict):
        return None
    input_tokens = usage.get("inputTokens")
    output_tokens = usage.get("outputTokens")
    if type(input_tokens) is not int or not 0 < input_tokens <= 1_048_576:
        return None
    if type(output_tokens) is not int or not 0 <= output_tokens <= 512:
        return None
    # Peak published price in micro-yuan per token. Assume every input token is uncached.
    return 2 * input_tokens + 8 * output_tokens


def calibration_exposure(out_root, *, use_deepseek_cny_usage=False):
    journals = [
        [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
        for journal in out_root.glob("retail-calibration-*/costs.jsonl")
    ]
    receipts = Counter(
        row["usage"].get("providerRequestId")
        for rows in journals for row in rows if row["type"] == "usage"
    )
    exposure = 0
    for rows in journals:
        if not rows or rows[0]["type"] != "limits":
            raise ValueError("Unexpected cost journal header")
        reserved = {}
        usage = {}
        settled = {}
        for row in rows[1:]:
            if row["type"] == "reserved" and row["kind"] != "human_review" and not row["kind"].startswith("luna_"):
                if row["id"] in reserved:
                    raise ValueError("Duplicate cost reservation")
                reserved[row["id"]] = row
            elif row["type"] == "usage":
                if row["id"] in usage:
                    raise ValueError("Duplicate usage row")
                usage[row["id"]] = row["usage"]
            elif row["type"] == "settled":
                if row["id"] in settled:
                    raise ValueError("Duplicate settlement row")
                settled[row["id"]] = row["actual"]
        for attempt_id, reservation in reserved.items():
            if attempt_id in settled:
                exposure += settled[attempt_id]
                continue
            ceiling = None
            if use_deepseek_cny_usage and attempt_id in usage:
                ceiling = deepseek_usage_ceiling(usage[attempt_id], reservation, receipts)
            exposure += reservation["upperBound"] if ceiling is None else ceiling
    return exposure


@contextmanager
def hold_budget(out_root, output, episode_cap, *, use_deepseek_cny_usage=False):
    lock_path = out_root / ".retail-calibration.lock"
    with lock_path.open("x", encoding="utf-8") as lock:
        lock.write(str(os.getpid()) + "\n")
    try:
        exposure = calibration_exposure(out_root, use_deepseek_cny_usage=use_deepseek_cny_usage)
        if exposure + episode_cap > 100_000_000:
            raise ValueError("This episode could exceed the approved global yuan cap")
        output.mkdir()
        yield exposure
    finally:
        lock_path.unlink()


def main():
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    os.environ["LITELLM_TELEMETRY"] = "False"

    from retail_agent import RETAIL_CONFIGS

    configs = {f"{style}-p{limit}": (style, limit) for style, limit in RETAIL_CONFIGS}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", required=True)
    parser.add_argument("--base", choices=MODELS, default="deepseek")
    parser.add_argument("--config", choices=configs, default="concise-p3")
    parser.add_argument("--task", default="76", help="Task ID from the fixed Retail development split")
    parser.add_argument("--seed", type=int, choices=(7, 11), default=7)
    parser.add_argument("--agent-attempts", type=int, choices=(6, 16, 32), default=6)
    parser.add_argument("--simulator-attempts", type=int, choices=(6, 12, 18), default=MAX_SIMULATOR_ATTEMPTS)
    parser.add_argument("--file-bridge", action="store_true")
    parser.add_argument("--text-first-turn", action="store_true", help="Diagnostic protocol shared by both bases")
    parser.add_argument(
        "--use-deepseek-cny-usage-bound", action="store_true",
        help="Verify a direct CNY account and use the rechecked public peak tariff to bound prior usage",
    )
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    from loguru import logger
    from retail_development import SPLIT_PATH, load_development_task

    logger.remove()
    task = load_development_task(args.task)
    instructions = task.user_scenario.instructions
    if hasattr(instructions, "model_dump"):
        instructions = instructions.model_dump(mode="json")
    root = SPLIT_PATH.parents[1]
    out_root = (root / "analysis" / "out").resolve()
    args.output = args.output.resolve()
    if args.output.parent != out_root or not args.output.name.startswith("retail-calibration-"):
        parser.error("Use a new analysis/out/retail-calibration-* directory")
    if args.use_deepseek_cny_usage_bound:
        verify_deepseek_cny_account(root)
    episode_cap = AGENT_REQUEST_CAP * args.agent_attempts if args.base == "deepseek" else 0
    with hold_budget(
        out_root, args.output, episode_cap,
        use_deepseek_cny_usage=args.use_deepseek_cny_usage_bound,
    ) as prior_exposure:
        run(args, root, task, instructions, prior_exposure, episode_cap, configs[args.config])


def run(args, root, task, instructions, prior_exposure, episode_cap, configuration):
    from tau2.data_model.message import UserMessage
    from tau2.user.user_simulator import DummyUser
    import luna_retail_protocol
    from luna_retail_protocol import language_prompt, parse_simulator_reply, simulator_prompt
    from retail_development import SPLIT_PATH, run_development_episode, score_development_trace
    from retail_metered_client import MeteredRequestStatusError, MeteredRetailClient

    model = MODELS[args.base]
    prompt_style, tool_limit = configuration
    episode_id = f"{model}-{task.id}-{args.config}-{args.seed}"
    max_steps = {6: 24, 16: 40, 32: 64}[args.agent_attempts]
    trace_path = args.output / "trace.json"
    costs = args.output / "costs.jsonl"
    snapshot = {
        "mode": "paid_development_calibration", "task_id": task.id, "config_id": args.config,
        "base": model, "seed": args.seed, "temperature": 0, "max_steps": max_steps,
        "commit": check_output(["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip(),
        "split_sha256": hashlib.sha256(SPLIT_PATH.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "global_budget_cny_micros": 100_000_000, "episode_reservation_limit_cny_micros": episode_cap,
        "prior_exposure_cny_micros": prior_exposure,
        "prior_exposure_method": (
            "deepseek_cny_peak_uncached_usage_bound" if args.use_deepseek_cny_usage_bound else "journal_reservations"
        ),
        "prompt_style": prompt_style, "tool_limit": tool_limit,
        "text_first_turn": args.text_first_turn,
        "max_agent_attempts": args.agent_attempts, "max_simulator_attempts": args.simulator_attempts,
        "luna_calls_limit": args.simulator_attempts + 1,
        "simulator": luna_retail_protocol.MODEL, "language_judge": luna_retail_protocol.MODEL,
        "luna_protocol_sha256": hashlib.sha256(
            Path(luna_retail_protocol.__file__).read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
    }

    def save(name, data):
        (args.output / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    save("config.snapshot.json", snapshot)
    luna_calls = []

    def luna(kind, prompt):
        retry_of = None
        while True:
            if kind == "user_simulator" and len(luna_calls) >= args.simulator_attempts:
                raise MeteredRequestStatusError(episode_id, "simulator_attempt_limit")
            attempt = client.reserve_luna(len(luna_calls) + 1, kind, retry_of=retry_of)
            started = time.perf_counter()
            if args.file_bridge:
                stem = f"luna-turn-{len(luna_calls) + 1:02}"
                request = args.output / f"{stem}.request.json"
                reply_path = args.output / f"{stem}.reply.json"
                temporary = request.with_suffix(".tmp")
                temporary.write_text(json.dumps({"kind": kind, "attempt_id": attempt, "prompt": prompt}, ensure_ascii=False), encoding="utf-8")
                temporary.replace(request)
                emit({"kind": kind, "attempt_id": attempt, "request": request.name, "reply": reply_path.name})
                while not reply_path.exists():
                    time.sleep(0.25)
                raw = reply_path.read_text(encoding="utf-8-sig")
            else:
                emit({"kind": kind, "attempt_id": attempt, "prompt": prompt})
                raw = input()
            reply = json.loads(raw)
            retry = reply.get("retry", False)
            if type(retry) is not bool or not isinstance(reply.get("agent_id"), str) or not reply["agent_id"].strip():
                raise ValueError("Expected Luna agent ID and Boolean retry flag")
            if not retry and not isinstance(reply.get("response"), str):
                raise ValueError("Expected Luna output and agent ID")
            client.settle_luna(attempt, reply["agent_id"])
            luna_calls.append({"role": kind, "attempt_id": attempt, "agent_id": reply["agent_id"],
                               "elapsed_seconds": time.perf_counter() - started,
                               "status": "retry_requested" if retry else "completed"})
            save("luna-calls.json", luna_calls)
            if not retry:
                return reply["response"]
            retry_of = attempt

    class LunaUser(DummyUser):
        def generate_next_message(self, message, state):
            state.messages.append(message)
            prompt = simulator_prompt(instructions, [m.model_dump(mode="json") for m in state.messages])
            reply = UserMessage.text(parse_simulator_reply(luna("user_simulator", prompt)))
            state.messages.append(reply)
            return reply, state

    def judge(assertions, history):
        return luna("language_judge", language_prompt(assertions, [m.model_dump(mode="json") for m in history]))

    worker = Path(__file__).with_name("retail-calibration-worker.ts")
    command = ["node", "--use-env-proxy", f"--env-file={root / '.env'}", "--import", "tsx/esm", str(worker),
               "--execute", str(costs), str(args.agent_attempts), args.base, "--meter-luna", str(args.simulator_attempts + 1)]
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
                task.id, episode_id=episode_id, agent_model=model, agent_args={},
                user=LunaUser(), prompt_style=prompt_style, tool_limit=tool_limit, seed=args.seed, max_steps=max_steps,
                max_errors=2, generate_agent=client.generate_agent, save_partial=save_partial,
                text_first_turn=args.text_first_turn,
            )
            trace_path.write_text(episode.trace.model_dump_json(), encoding="utf-8")
            row["trace_path"] = trace_path.name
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
    reserved = {entry["id"]: entry for entry in entries if entry["type"] == "reserved"}
    luna = {key for key, entry in reserved.items() if entry["kind"].startswith("luna_")}
    settled = [entry for entry in entries if entry["type"] == "settled" and entry["id"] not in luna]
    completed_luna = sum(entry["type"] == "settled" and entry["id"] in luna for entry in entries)
    report = {
        "seed": snapshot["seed"], "commit": snapshot["commit"], "episode": row, "luna": luna_calls,
        "reserved_cny_micros": sum(entry["upperBound"] for key, entry in reserved.items() if key not in luna),
        "luna_call_budget": {"limit": snapshot["luna_calls_limit"], "settled": completed_luna,
                             "pending": len(luna) - completed_luna},
        "settled_cny_micros": sum(entry["actual"] for entry in settled) if settled else None,
        "estimated_cny_micros": sum(entry["usage"].get("estimatedCnyMicros", 0)
                                    for entry in entries if entry["type"] == "usage"),
    }
    save("report.json", report)
    emit({"kind": "result", **report})


if __name__ == "__main__":
    main()
