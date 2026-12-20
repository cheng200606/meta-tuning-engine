"""Read-only integrity checks for one finished R2 split, with redacted diagnostics.

Run "python analysis/next/audit_panel.py smoke [--private] [--replay]".
Public records allow exact reconstruction of each retained request. The private
journal additionally covers retries, invalid answers and per-attempt accounting.
Neither archive contains the original HTTP response wire bytes.
"""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess

if __package__:
    from .independent import check
else:
    from independent import check


ROOT = Path(__file__).resolve().parents[2]
SIZES = {"smoke": 192, "cal": 2304, "comparison": 9216, "evaluation": 1152}
MANIFEST = "docs/next/tasks.json"
TASK_HASH = "49cf5aabbbce687784d1b1afb98aca72673b20a881639379d3554dec0cb7edd9"
# LF-normalized blobs at 3e0c83a. Auditing does not require a Git history.
FROZEN = {
    MANIFEST: "37366c5870036088a206089e939ea5b334ed67430acf303334c5ffabf7a4ffbb",
    "analysis/next/collect.ts": "75306a39c1f2d8dc12bbef7599044a3cf1d01751162319d10b1474649e8cb9c1",
    "analysis/next/tasks.py": "b932ab2f531b4bb3ebfd0f7a1b6563c5b1f8726195931f3685b664cd027b2520",
    "analysis/next/environment.ts": "c1dcec9349afbfc2692a76fc8d93f6a919ef86d80efab9c1638f690722cfe45c",
    "docs/next/replication-plan.md": "df5b7db6c61906ec6d5f3431a677804e6438830b4f7fb98b3a3bac27b640c5ef",
}
INDEPENDENT_HASH = "d92611ef177f1896ca74af779b4788dcfe2cbe20e55ce85079beaebc43e5bc90"
AGENT = {"temperature": 0.7, "max_tokens": 256}
JUDGE = {"temperature": 0, "max_tokens": 8}
TRACE = "traces/meter.jsonl"
FAILURES = {
    "dispatch": {"order", "vehicle", "capacity", "missing_order"},
    "calendar": {"job", "window", "machine", "overlap", "missing_job", "precedence"},
    "stacks": {"move_limit", "move", "target"},
}
HEX = re.compile("[0-9a-f]{64}")
COMMIT = re.compile("[0-9a-f]{40}")
# ECMAScript String.trim includes the byte-order mark and excludes U+0085.
JS_SPACE = "\t\n\v\f\r \xa0\u1680" + "".join(map(chr, range(0x2000, 0x200b))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"


class AuditError(ValueError):
    """Only static messages and local line numbers are safe to return."""


def require(condition, message):
    if not condition:
        raise AuditError(message)


def digest(text):
    return sha256(text.encode("utf-8", "backslashreplace")).hexdigest()


def compact(obj, *, sort=False):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False, sort_keys=sort, allow_nan=False)


def equal(left, right):
    # Also distinguish 0/1 from false/true, including inside nested objects.
    return compact(left, sort=True) == compact(right, sort=True)


def body(path):
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs), "duplicate JSON field")
    return data


def load(text):
    return json.loads(text, object_pairs_hook=unique)


def records(path):
    with path.open(encoding="utf-8") as handle:
        for number, line in enumerate(handle, start=1):
            try:
                row = load(line)
                require(isinstance(row, dict), "object required")
            except ValueError:
                raise AuditError(f"invalid JSONL record at line {number}") from None
            yield number, row


def count(x):
    return type(x) is int and 0 <= x < 2**53


def timestamp(x):
    return (isinstance(x, str) and len(x) == 24 and x.endswith("Z") and
            datetime.fromisoformat(x).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z" == x)


def parse(text):
    return {"N": False, "Y": True}.get(text.strip(JS_SPACE).upper())


def design(split, commit):
    require(split in SIZES and COMMIT.fullmatch(commit), "unknown split or malformed commit")
    sources = {name: body(ROOT / name) for name in FROZEN}
    require({name: digest(text) for name, text in sources.items()} == FROZEN and
            digest(body(ROOT / "analysis/next/independent.py")) == INDEPENDENT_HASH,
            "frozen source mismatch")
    require(digest(sources[MANIFEST].strip()) == TASK_HASH, "manifest hash mismatch")
    data = load(sources[MANIFEST])
    coords = {}
    for task in data["tasks"]:
        if task["split"] != split:
            continue
        require(check(task, compact(task["witness"])), "witness rejected")
        for base in data["models"]:
            for style in data["styles"]:
                for trial in range(1 if split == "evaluation" else 2):
                    key = "__".join((task["id"], base, style, str(trial)))
                    coords[key] = (task, base, style, trial)
    require(len(coords) == SIZES[split], "coordinate count mismatch")
    order = sorted(coords, key=lambda k: (coords[k][0]["block"], digest(str(data["seed"]) + "|" + k)))
    snapshot = {
        "version": data["version"], "phase": split, "seed": data["seed"], "commit": commit,
        "code": FROZEN, "dsh_commit": None, "model": data["models"], "judge": data["judge"],
        "styles": data["styles"], "provider": "https://api.siliconflow.cn/v1/chat/completions",
        "n_planned": len(order), "sequence": digest(compact(order)), "task_sha256": TASK_HASH,
        "max_steps": 1, "agent": AGENT, "judge_parameters": JUDGE, "enable_thinking": False,
        "timeout_ms": 60000, "retry_attempts": 2, "replacements": 1,
        "seed_role": "order and task generation only, not provider RNG",
        "cost": "observed tokens and latency only; CNY unknown",
    }
    return data, {key: coords[key] for key in order}, snapshot


def request(data, coord, phase, plan):
    task, base, style, _ = coord
    if phase == "agent":
        model, system, user = data["models"][base], data["prefix"] + data["styles"][style], task["instruction"]
    else:
        model, system = data["judge"], data["rubric"]
        user = compact({"task": task["instruction"], "submission": plan})
    payload = {"model": model, "messages": [{"role": "system", "content": system},
                                           {"role": "user", "content": user}],
               "stream": False, "enable_thinking": False, **(AGENT if phase == "agent" else JUDGE)}
    return model, digest(compact(payload))


def verify_output(output, model, request_hash, limit, seen):
    require(set(output) == {"model", "text", "ms", "time", "requestHash", "responseHash",
                            "prompt", "completion", "cached", "finish", "idHash"}, "unexpected output fields")
    require(output["model"] == model and output["requestHash"] == request_hash, "request payload or model mismatch")
    require(isinstance(output["text"], str) and timestamp(output["time"]) and
            all(count(output[k]) for k in ("ms", "prompt", "completion")) and output["completion"] <= limit and
            (output["cached"] is None or count(output["cached"]) and output["cached"] <= output["prompt"]),
            "invalid response metadata")
    for field in ("responseHash", "idHash"):
        value = output[field]
        if field == "idHash" and value == "":
            continue
        require(HEX.fullmatch(value) and (field, value) not in seen, "malformed or repeated response digest")
        seen.add((field, value))


def verify_row(row, data, coord, split, seen, actions):
    task, base, style, trial = coord
    agent, judge = row["agent"], row["judge"]
    judged = agent is not None and split != "evaluation"
    require(judged or judge is None, "unexpected judge record")
    issues = []
    if agent is None:
        issues.append("agent_infra")
    elif judged and judge is None:
        issues.append("judge_unavailable")
    for phase in ("agent", "judge") if judged else ("agent",):
        model, request_hash = request(data, coord, phase, row["final_answer"])
        actions[row["uid"] + "/" + phase] = (model, request_hash)
        output = row[phase]
        if output is not None:
            verify_output(output, model, request_hash, (AGENT if phase == "agent" else JUDGE)["max_tokens"], seen)
            if output["finish"] == "length":
                issues.append(phase + "_truncation")
    if judge is not None:
        require(parse(judge["text"]) is not None and agent["time"] <= judge["time"], "invalid judge response")
    missing = agent is None or (judged and judge is None)
    require(count(row["replacements"]) and int(missing) <= row["replacements"] <= 1 + int(judged),
            "invalid replacement count")
    success = check(task, agent["text"]) if agent is not None else "infra_error"
    require(equal(row["success"], success), "independent verdict mismatch")
    reason = row["failure_reason"]
    reasons = {"agent_infra"} if agent is None else {None}
    if success is False:
        reasons = FAILURES[task["family"]] | {"syntax", "schema"}
    require(reason in reasons, "inconsistent failure reason")
    calls = 0 if agent is None or reason in ("syntax", "schema") else len(json.loads(agent["text"]))
    expected = {
        "uid": row["uid"], "task_id": task["id"], "base": base, "config_id": style, "trial": trial,
        "seed": data["seed"], "success": success, "steps": int(agent is not None), "tool_calls": calls,
        "tool_errors": int(success is False and reason != "target"), "prompt_tokens": agent["prompt"] if agent else 0,
        "completion_tokens": agent["completion"] if agent else 0, "latency_ms": agent["ms"] if agent else 0,
        "failure_reason": reason, "trace_path": TRACE, "final_answer": agent["text"] if agent else None,
        "proxy": parse(judge["text"]) if judge else None,
        "judge_tokens": judge["prompt"] + judge["completion"] if judge else 0, "agent": agent, "judge": judge,
        "issues": issues, "replacements": row["replacements"], "marker": "fixed_panel",
    }
    require(equal(row, expected), "episode fields, tokens or proxy inconsistent")


def replay_primary(rows):
    """Node 24 reads the frozen TypeScript directly. Never import the live collector."""
    program = """
    import {readFileSync} from 'node:fs'
    import {execute} from './analysis/next/environment.ts'
    const tasks = new Map(JSON.parse(readFileSync('docs/next/tasks.json','utf8')).tasks.map(t => [t.id,t]))
    for (const [id,text,success,reason,calls] of JSON.parse(readFileSync(0,'utf8'))) {
      const out = execute(tasks.get(id), text)
      if (out.success !== success || out.reason !== reason || out.actions !== calls) process.exit(3)
    }
    """
    inputs = [[r["task_id"], r["final_answer"], r["success"], r["failure_reason"], r["tool_calls"]]
              for r in rows.values() if r["agent"] is not None]
    run = subprocess.run(["node", "--input-type=module", "--eval", program], cwd=ROOT, capture_output=True,
                         input=compact(inputs).encode("utf-8", "backslashreplace"), timeout=120)
    require(run.returncode != 3, "primary replay mismatch")
    require(run.returncode == 0, "primary replay unavailable (Node 24 required)")


def reconcile_report(report, snapshot, rows, actions):
    outputs = [r[phase] for r in rows.values() for phase in ("agent", "judge") if r[phase] is not None]
    expected = {
        "state": "finished", "commit": snapshot["commit"], "seed": snapshot["seed"], "phase": snapshot["phase"],
        "planned": snapshot["n_planned"], "saved": len(rows),
        "infra": sum(r["agent"] is None for r in rows.values()),
        "missing_judge": sum("judge_unavailable" in r["issues"] for r in rows.values()),
        "actual_cny": None, "stop": None,
    }
    require(equal({k: report[k] for k in expected}, expected), "unfinished or inconsistent report")
    require(timestamp(report["as_of"]) and all(o["time"] <= report["as_of"] for o in outputs),
            "invalid report time")
    require(sorted(report["provider_versions"]) == sorted({o["model"] for o in outputs}), "model list mismatch")
    counters = ("launched", "responses", "invalid_attempts", "input_tokens", "output_tokens")
    require(all(count(report[k]) for k in counters), "invalid report counts")
    require(set(report) == set(expected) | set(counters) | {"as_of", "provider_versions"}, "unexpected report fields")
    invalid = report["responses"] - len(outputs)
    replacements = sum(r["replacements"] for r in rows.values())
    retries = report["launched"] - len(actions) - replacements
    require(0 <= invalid <= report["invalid_attempts"] and
            report["launched"] == len(outputs) + report["invalid_attempts"] and
            2 * replacements <= retries <= 2 * len(actions), "attempt accounting mismatch")
    extra_in = report["input_tokens"] - sum(o["prompt"] for o in outputs)
    extra_out = report["output_tokens"] - sum(o["completion"] for o in outputs)
    require(extra_in >= 0 and (invalid or not extra_in) and 0 <= extra_out <= invalid * JUDGE["max_tokens"],
            "token accounting mismatch")
    return {
        "planned": snapshot["n_planned"],
        "saved": len(rows), "infra": expected["infra"], "missing_judge": expected["missing_judge"],
        "all_labels_available": not (expected["infra"] or expected["missing_judge"]),
        "independent_checks": len(rows) - expected["infra"], "retained_request_checks": len(outputs),
        "unidentified_responses": sum(not o["idHash"] for o in outputs), "retries": retries,
        "replacements": replacements, "unparsed_judge_responses": invalid,
        "request_errors": report["invalid_attempts"] - invalid,
        **{k: report[k] for k in counters},
    }


def verify_usage(event, output):
    usage = event["usage"]
    cached = usage.get("prompt_cache_hit_tokens")
    details = usage.get("prompt_tokens_details") or {}
    if cached is None:
        cached = details.get("cached_tokens")
    require(equal([usage["prompt_tokens"], usage["completion_tokens"], cached],
                  [output["prompt"], output["completion"], output["cached"]]), "private usage mismatch")
    if "total_tokens" in usage:
        require(usage["total_tokens"] == output["prompt"] + output["completion"], "total tokens mismatch")
    if "cached_tokens" in details:
        require(details["cached_tokens"] == cached, "cache accounting mismatch")
    if cached is not None and "prompt_cache_miss_tokens" in usage:
        require(usage["prompt_cache_miss_tokens"] + cached == output["prompt"], "cache split mismatch")


def verify_journal(path, rows, coords, actions, report):
    ranks = {key: i for i, key in enumerate(coords)}
    starts = completed = 0
    attempts, totals, failures = Counter(), Counter(), Counter()
    pending, valid, seen, reply_ids = {}, set(), set(), set()
    for number, event in records(path):
        kind = event["kind"]
        require(timestamp(event["time"]) and event["time"] <= report["as_of"], "invalid journal time")
        if kind == "start":
            require(not pending and COMMIT.fullmatch(event["commit"]) and count(event["resuming"]) and
                    event["resuming"] <= completed and (starts or event["commit"] == report["commit"]),
                    "unresolved attempt or inconsistent restart")
            starts += 1
            continue
        action, key, index = event["action"], event["key"], event["index"]
        require(starts and action in actions and count(index) and 1 <= index <= 4 and
                (event["model"], event["requestHash"]) == actions[action], f"journal metadata at line {number}")
        phase = action.rsplit("/", 1)[1]
        require(action == key + "/" + phase and key in rows, "journal coordinate mismatch")
        if kind == "request":
            require(action not in pending and action not in valid and index == attempts[action] + 1 and
                    event["phase"] == phase and event["replacement"] is (index == 4), "invalid attempt sequence")
            if phase == "judge":
                require(key + "/agent" in valid, "judge before candidate")
            else:
                # Six workers reserve coordinates in order but model throttles may reorder sends.
                require(ranks[key] < completed + 6, "request outside scheduled worker window")
            attempts[action] = index
            pending[action] = event["time"]
            totals["launched"] += 1
            continue
        require(action in pending and index == attempts[action] and event["time"] >= pending[action],
                "unmatched response or error")
        sent = pending.pop(action)
        if kind == "error":
            issue = event["issue"]
            require(count(event["ms"]) and count(event["status"]) and
                    (issue in ("transport", "timeout", "missing_envelope") or
                     (400 <= event["status"] < 600 and issue == "HTTP_" + str(event["status"]))) and
                    (event["responseHash"] == "" or HEX.fullmatch(event["responseHash"])),
                    "malformed transport error")
            failures[issue] += 1
        elif kind == "response":
            output = event["output"]
            verify_output(output, *actions[action], (AGENT if phase == "agent" else JUDGE)["max_tokens"], seen)
            verify_usage(event, output)
            ref = event["providerId"]
            require(output["time"] == sent and output["idHash"] == (digest(ref) if ref else ""),
                    "response origin mismatch")
            if event.get("responseId"):
                require(event["responseId"] not in reply_ids, "reused response identifier")
                reply_ids.add(event["responseId"])
            accepted = phase == "agent" or parse(output["text"]) is not None
            require(event["valid"] is accepted, "response acceptance mismatch")
            if accepted:
                require(equal(rows[key][phase], output), "journal and episode response mismatch")
                valid.add(action)
            else:
                failures["unparsed_judge"] += 1
            totals["responses"] += 1
            totals["input_tokens"] += output["prompt"]
            totals["output_tokens"] += output["completion"]
        else:
            raise AuditError("unknown journal event")
        if (action in valid or index == 4) and (phase == "judge" or key + "/judge" not in actions):
            completed += 1
    require(starts and not pending and completed == len(rows), "incomplete private journal")
    for action in actions:
        key, phase = action.rsplit("/", 1)
        require((action in valid) == (rows[key][phase] is not None) and (action in valid or attempts[action] == 4),
                "missing action without exhausted retries")
    for key, row in rows.items():
        require(row["replacements"] == sum(attempts[key + "/" + phase] == 4 for phase in ("agent", "judge")),
                "replacement mismatch")
    totals["invalid_attempts"] = sum(failures.values())
    require(all(totals[field] == report[field] for field in
                ("launched", "responses", "input_tokens", "output_tokens", "invalid_attempts")), "journal totals mismatch")
    return {"starts": starts, "failure_counts": dict(sorted(failures.items()))}


def audit(split, *, private=False, folder=None, replay=False):
    """Audit a finished panel. Explicit infra/missing labels are counted, never imputed."""
    require(split in SIZES, "unknown split")
    path = Path(folder) if folder is not None else ROOT / "experiments" / ("2026-12-19-r2-" + split)
    snapshot = load(body(path / "config.snapshot.json"))
    data, coords, expected = design(split, snapshot["commit"])
    require(equal(snapshot, expected), "snapshot, task or scheduling mismatch")
    report = load(body(path / "report.json"))
    require(report["state"] == "finished", "acquisition not finished")
    rows, actions, seen = {}, {}, set()
    for number, row in records(path / "episodes.jsonl"):
        key = row["uid"]
        require(key in coords and key not in rows, f"unknown or repeated coordinate at line {number}")
        try:
            verify_row(row, data, coords[key], split, seen, actions)
        except AuditError as error:
            raise AuditError(f"episode line {number}: {error}") from None
        rows[key] = row
    require(len(rows) == len(coords), "missing coordinates")
    summary = reconcile_report(report, snapshot, rows, actions)
    if private:
        summary.update(verify_journal(path / TRACE, rows, coords, actions, report))
    if replay:
        replay_primary(rows)
    return {"ok": True, "split": split, "private_journal": private, "primary_replayed": replay,
            "raw_wire_rehashed": False, **summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SIZES)
    parser.add_argument("--private", action="store_true", help="verify local traces/meter.jsonl")
    parser.add_argument("--replay", action="store_true", help="also rerun the frozen TypeScript executor using Node 24")
    args = parser.parse_args()
    try:
        result = audit(args.split, private=args.private, replay=args.replay)
    except AuditError as error:
        result = {"ok": False, "error": str(error)}
    except (OSError, KeyError, TypeError, ValueError, AttributeError, RecursionError, subprocess.SubprocessError):
        # A parser exception could include a private identifier or free-form provider reply.
        result = {"ok": False, "error": "missing or malformed input or unavailable replay runtime"}
    print(compact(result, sort=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
