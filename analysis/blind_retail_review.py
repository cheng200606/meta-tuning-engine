"""Prepare local blind review cases and map finalized reviews back to scored episodes."""

import argparse
import hashlib
import json
from pathlib import Path
import secrets


def read_jsonl(filename):
    return [json.loads(line) for line in filename.read_bytes().splitlines() if line.strip()]


def write_jsonl(filename, rows):
    with filename.open("x", encoding="utf-8", newline="\n") as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False) + "\n")


def review_messages(messages):
    public = []
    call_ids = {}
    pending = []
    for message in messages:
        role = message["role"]
        if role == "system":
            continue
        if role in ("assistant", "user"):
            if pending:
                raise ValueError("A participant message interrupts unresolved tool calls")
            row = {"role": role, "content": message.get("content")}
            calls = []
            for call in message.get("tool_calls") or ():
                original = call["id"]
                if original in call_ids:
                    raise ValueError("Duplicate tool call ID in review trajectory")
                anonymous = f"call-{len(call_ids) + 1}"
                call_ids[original] = anonymous
                pending.append(original)
                calls.append({"id": anonymous, "name": call["name"], "arguments": call["arguments"]})
            if calls:
                row["tool_calls"] = calls
            public.append(row)
        elif role == "tool":
            original = message["id"]
            if not pending or pending[0] != original:
                raise ValueError("Review trajectory has an unmatched or out-of-order tool result")
            pending.pop(0)
            public.append({
                "role": "tool", "id": call_ids[original], "content": message.get("content"),
                "error": message.get("error", False), "execution_status": message.get("execution_status"),
            })
        else:
            raise ValueError(f"Unsupported role in a turn-based review trajectory: {role}")
    if pending:
        raise ValueError("Review trajectory ends before a tool result")
    if not public:
        raise ValueError("Review trajectory contains no inspectable evidence")
    return public


def make_blind_review(rows):
    packets, index, automatic = [], [], []
    coordinates = set()
    for row in rows:
        coordinate = {field: row[field] for field in ("base", "config_id", "task_id", "seed")}
        key = tuple(coordinate.values())
        if key in coordinates:
            raise ValueError("Duplicate base/configuration/task/seed in review input")
        coordinates.add(key)
        db = row["db_success"]
        assertions = row["assertions"]
        if type(db) is not bool or not isinstance(assertions, list) or any(
            not isinstance(assertion, str) or not assertion.strip() for assertion in assertions
        ):
            raise ValueError("Expected a verified DB verdict and a list of language assertions")
        if not db or not assertions:
            automatic.append({**coordinate, "success": db})
            continue
        case_id = secrets.token_hex(16)
        evidence = review_messages(row["messages"])
        # Reject structured identifiers that reappear verbatim in the readable evidence.
        public_text = json.dumps([assertions, evidence], ensure_ascii=False)
        for identifier in (coordinate["base"], coordinate["config_id"], row.get("method")):
            if isinstance(identifier, str) and len(identifier) >= 4 and identifier.casefold() in public_text.casefold():
                raise ValueError("An experimental identifier appears in review evidence")
        source_bytes = json.dumps(row["messages"], ensure_ascii=False, sort_keys=True).encode("utf-8")
        packets.append({"case_id": case_id, "assertions": assertions, "messages": evidence})
        index.append({
            "case_id": case_id, **coordinate, "assertion_count": len(assertions),
            "trace_sha256": hashlib.sha256(source_bytes).hexdigest(),
        })
    secrets.SystemRandom().shuffle(packets)
    return packets, index, automatic


def collect_reviews(index, reviews, automatic=()):
    cases = {row["case_id"]: row for row in index}
    if len(cases) != len(index):
        raise ValueError("Duplicate case ID in the private index")
    judged = list(automatic)
    seen = set()
    for review in reviews:
        case_id = review["case_id"]
        if case_id not in cases or case_id in seen:
            raise ValueError("Unknown or duplicate case ID in the review results")
        seen.add(case_id)
        case = cases[case_id]
        verdicts = review["assertion_verdicts"]
        seconds = review["review_seconds"]
        if type(seconds) is not int or seconds < 0:
            raise ValueError("Expected nonnegative integer review time in seconds")
        if not isinstance(verdicts, list) or len(verdicts) != case["assertion_count"] or any(
            value is not None and type(value) is not bool for value in verdicts
        ):
            raise ValueError("Expected one Boolean or null verdict per assertion")
        result = {field: case[field] for field in ("base", "config_id", "task_id", "seed", "trace_sha256")}
        for field in ("archive", "archive_trace_sha256"):
            if field in case:
                result[field] = case[field]
        result["review_seconds"] = seconds
        if False in verdicts:
            result["success"] = False
        elif None in verdicts:
            result.update(success=None, issue="insufficient_evidence")
        else:
            result["success"] = True
        judged.append(result)
    return judged, sorted(cases.keys() - seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    export = commands.add_parser("export")
    export.add_argument("episodes", type=Path)
    export.add_argument("new_output_directory", type=Path)
    collect = commands.add_parser("collect")
    collect.add_argument("private_directory", type=Path)
    collect.add_argument("reviewed", type=Path)
    collect.add_argument("new_results", type=Path)
    args = parser.parse_args()
    if args.mode == "export":
        packets, index, automatic = make_blind_review(read_jsonl(args.episodes))
        root = args.new_output_directory
        root.mkdir()
        private = root / "private"
        private.mkdir()
        write_jsonl(root / "review_packets.jsonl", packets)
        write_jsonl(private / "case_index.jsonl", index)
        write_jsonl(private / "automatic_scores.jsonl", automatic)
        print(json.dumps({"review_cases": len(packets), "automatic_scores": len(automatic)}))
    else:
        root = args.private_directory
        judged, unreturned = collect_reviews(
            read_jsonl(root / "case_index.jsonl"), read_jsonl(args.reviewed),
            read_jsonl(root / "automatic_scores.jsonl"),
        )
        write_jsonl(args.new_results, judged)
        print(json.dumps({"scored": len(judged), "unreturned_case_ids": unreturned}))
