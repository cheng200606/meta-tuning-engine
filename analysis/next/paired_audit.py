"""Read-only R3 verification. Never issue requests or reveal local provider IDs."""
from __future__ import annotations

import argparse
from pathlib import Path
import subprocess

if __package__:
    from . import audit_panel as a
else:
    import audit_panel as a


SIZES = dict(smoke=288, cal=3072, comparison=27648, evaluation=4608)
MANIFEST = "docs/next/paired-tasks.json"
TASK_HASH = "bfdcc30b695057848a4a9388b9ee08c2251d1cbc9e1416b25f9d3808f70c4b11"
# Capture sources at 18e575f, canonical LF. Git history is unnecessary for verification.
FROZEN = {
    "docs/next/paired-tasks.json": "a901f55f3ca67cd009f12d52e6bef63eba5c0a37e9f46b50de602bc2d392b7f0",
    "analysis/next/paired-collect.ts": "1d8eb9a87c8a9ec96a3695fa2230c3dc3ac1d5a0ca85378612075ef10ca151ce",
    "analysis/next/paired-design.ts": "d98f496855be2aaec6f2571d7248e736c16ed510df65dce7fc6b2b12bd9697a1",
    "analysis/next/tasks.py": "b932ab2f531b4bb3ebfd0f7a1b6563c5b1f8726195931f3685b664cd027b2520",
    "analysis/next/paired_tasks.py": "f441ff56868ad5901c02500a71f77cc71767eafad23328960d9133ce42238682",
    "analysis/next/environment.ts": "c1dcec9349afbfc2692a76fc8d93f6a919ef86d80efab9c1638f690722cfe45c",
    "analysis/next/independent.py": "d92611ef177f1896ca74af779b4788dcfe2cbe20e55ce85079beaebc43e5bc90",
    "docs/next/paired-plan.md": "a71d0e924aa51fb0f53154058ff5e0c677a17b4d3d4fd1c4bb62fda3025262dd",
    "docs/next/decision-plan.md": "7936917a47a48a37c1517c0a986e244c0bc2c7f54af1928ffcdbb4d93a0dcd81",
    "docs/next/certificate-plan.md": "93b7fa26f7570a12f1e6d2b11519ca01da1485119341cdc36f318f19927a9884",
    "analysis/next/decision.py": "22413f245d680197e01e57aef2d718197fa24621f5aa27407fd404abbb7df5f2",
    "analysis/next/screen.py": "0f7350f6f88b39ae907aba9ec0cfbe64189aea688fd09080d065aec7be9ebcf3"
}
require = a.require


def directory(split):
    require(split in SIZES, "unknown split")
    return a.ROOT / "experiments" / ("2026-12-23-r3-" + split)


def design(split, commit):
    require(split in SIZES and a.COMMIT.fullmatch(commit), "unknown split or malformed commit")
    sources = {name: a.body(a.ROOT / name) for name in FROZEN}
    require({k: a.digest(v) for k, v in sources.items()} == FROZEN, "frozen R3 source mismatch")
    require(a.digest(sources[MANIFEST].strip()) == TASK_HASH, "task manifest mismatch")
    data = a.load(sources[MANIFEST])
    coords = {}
    for task in data["tasks"]:
        if task["split"] != split:
            continue
        require(a.check(task, a.compact(task["witness"])), "witness rejected")
        for base in data["models"]:
            for style in data["styles"]:
                for arm, trial in data["conditions"][split]:
                    key = "__".join((task["id"], base, arm, style, str(trial)))
                    coords[key] = (task, base, style, trial, arm)
    require(len(coords) == SIZES[split], "coordinate count mismatch")
    order = sorted(coords, key=lambda k: (coords[k][0]["block"], a.digest(str(data["seed"]) + "|" + k)))
    snapshot = {
        "version": data["version"], "phase": split, "seed": data["seed"], "commit": commit,
        "code": FROZEN, "dsh_commit": None, "model": data["models"], "judge": data["judge"],
        "styles": data["styles"], "provider": "https://api.siliconflow.cn/v1/chat/completions",
        "n_planned": len(order), "sequence": a.digest(a.compact(order)), "task_sha256": TASK_HASH,
        "max_steps": 1, "agent": a.AGENT, "judge_parameters": a.JUDGE, "enable_thinking": False,
        "conditions": data["conditions"][split],
        "pacing": {"judge_ms": 900, "agent_ms": 480, "backoff_ms": 20000, "workers": 6},
        "timeout_ms": 60000, "retry_attempts": 2, "replacements": 1,
        "seed_role": "order and task generation only, not provider RNG",
        "cost": "observed tokens and latency only; CNY unknown",
    }
    return data, {key: coords[key] for key in order}, snapshot


def inputs(data, coord):
    task, _, style, _, arm = coord
    require(arm in ("plain", "sketch"), "unknown information condition")
    extra = (data["sketch_lead"] + a.compact(task["sketch"])) if arm == "sketch" else ""
    return dict(data, styles={style: data["styles"][style]+extra}), coord[:4]


def row_check(row, data, coord, split, seen, actions):
    value = dict(row)
    require(value.pop("arm") == coord[-1], "arm mismatch")
    source, params = inputs(data, coord)
    a.verify_row(value, source, params, split, seen, actions)


def verify_wire(event):
    """Rehash the decoded, pre-parse UTF-8 response, including rejected judge labels."""
    raw, output = event["wire"], event["output"]
    require(200 <= event["status"] < 300 and a.digest(raw) == output["responseHash"],
            "response digest mismatch")
    response = a.load(raw)
    choice = response["choices"][0]
    require(a.equal([choice["message"]["content"], response["model"], response["usage"],
                     choice["finish_reason"], response.get("id")],
                    [output["text"], output["model"], event["usage"],
                     output["finish"], event.get("responseId")]), "response extraction mismatch")


def wire_audit(path, report):
    verified = interrupted = 0
    for _, entry in a.records(path):
        if entry["kind"] == "response":
            verify_wire(entry)
            verified += 1
        if entry.get("interrupted"):
            require(entry["issue"] == "transport" and entry["intervalOnly"] and entry["status"] == 0 and
                    entry["responseHash"] == "", "unresolved send recorded as response")
            interrupted += 1
    require(verified == report["responses"], "response count mismatch")
    return {"wire_responses_checked": verified, "interrupted_unresolved_sends": interrupted}


def replay_primary(rows):
    program = """
    import {readFileSync} from 'node:fs'
    import {execute} from './analysis/next/environment.ts'
    const tasks = new Map(JSON.parse(readFileSync('docs/next/paired-tasks.json','utf8')).tasks.map(t => [t.id,t]))
    for (const [id,text,success,reason,calls] of JSON.parse(readFileSync(0,'utf8'))) {
      const out = execute(tasks.get(id), text)
      if (out.success !== success || out.reason !== reason || out.actions !== calls) process.exit(3)
    }
    """
    inputs = [[r["task_id"], r["final_answer"], r["success"], r["failure_reason"], r["tool_calls"]]
              for r in rows.values() if r["agent"] is not None]
    run = subprocess.run(["node", "--input-type=module", "--eval", program], cwd=a.ROOT, capture_output=True,
                         input=a.compact(inputs).encode("utf-8", "backslashreplace"), timeout=120)
    require(run.returncode != 3, "primary replay mismatch")
    require(run.returncode == 0, "primary replay unavailable (Node 24 required)")


def checked(split, *, private=False, folder=None, replay=False):
    path = directory(split) if folder is None else Path(folder)
    snapshot = a.load(a.body(path / "config.snapshot.json"))
    data, coords, expected = design(split, snapshot["commit"])
    require(a.equal(snapshot, expected), "snapshot, task or scheduling mismatch")
    report = a.load(a.body(path / "report.json"))
    require(report["state"] == "finished", "acquisition not finished")
    rows, actions, seen = {}, {}, set()
    for number, row in a.records(path / "episodes.jsonl"):
        key = row["uid"]
        require(key in coords and key not in rows, f"unknown or repeated coordinate at line {number}")
        try:
            row_check(row, data, coords[key], split, seen, actions)
        except a.AuditError as error:
            raise a.AuditError(f"episode line {number} rejected, {error}") from None
        rows[key] = row
    require(len(rows) == len(coords), "missing coordinates")
    summary = a.reconcile_report(report, snapshot, rows, actions)
    if private:
        summary.update(a.verify_journal(path / a.TRACE, rows, coords, actions, report))
        summary.update(wire_audit(path / a.TRACE, report))
    if replay:
        replay_primary(rows)
    status = {"ok": True, "split": split, "private_journal": private, "primary_replayed": replay,
              "raw_wire_rehashed": private, **summary}
    return status, rows, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SIZES)
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    try:
        result = checked(args.split, private=args.private, replay=args.replay)[0]
    except a.AuditError as error:
        result = {"ok": False, "error": str(error)}
    except (OSError, KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError,
            subprocess.SubprocessError):
        result = {"ok": False, "error": "missing or malformed input or unavailable replay runtime"}
    print(a.compact(result, sort=True))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
