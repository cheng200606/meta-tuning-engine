"""Offline contract tests for R2 using only synthetic responses and the smoke split."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import audit_panel as panel
else:
    import audit_panel as panel


def fixture():
    time = "2026-12-19T00:00:00.000Z"
    data, coords, snapshot = panel.design("smoke", "a" * 40)
    rows, events = [], []
    for i, (key, coord) in enumerate(coords.items()):
        if i in (0, 6):
            events.append(dict(kind="start", time=time, commit=snapshot["commit"], process=1, resuming=i))
        task, base, style, trial = coord
        text = panel.compact(task["witness"])
        row = dict(uid=key, task_id=task["id"], base=base, config_id=style, trial=trial, seed=20261219,
                   success=True, steps=1, tool_calls=len(task["witness"]), tool_errors=0, prompt_tokens=3,
                   completion_tokens=1, latency_ms=0, failure_reason=None, trace_path=panel.TRACE, final_answer=text,
                   proxy=True, judge_tokens=4, agent=None, judge=None, issues=[], replacements=0, marker="fixed_panel")
        for phase in ("agent", "judge"):
            if i == 0 and phase == "judge":
                continue
            model, request_hash = panel.request(data, coord, phase, text)
            for index in range(1, 5):
                meta = dict(key=key, action=key + "/" + phase, time=time, index=index, model=model,
                            requestHash=request_hash)
                events.append(dict(kind="request", phase=phase, replacement=index == 4, **meta))
                row["replacements"] += int(index == 4)
                if i == 0 or (i == 1 and phase == "judge") or (i == 3 and phase == "agent" and index <= 2):
                    events.append(dict(kind="error", ms=0, status=0, issue="timeout", responseHash="",
                                       providerId=None, **meta))
                    continue
                valid = not (i == 2 and phase == "judge" and index <= 3)
                identifier = "private-" + str(len(events))
                content = text if phase == "agent" else "\ufeff y\n" if valid else "maybe"
                truncated = (i, phase) in ((4, "agent"), (5, "judge"))
                output = dict(model=model, text=content, ms=0, time=time, requestHash=request_hash,
                              responseHash=panel.digest("wire" + identifier), idHash=panel.digest(identifier),
                              prompt=3, completion=1, cached=1, finish="length" if truncated else "stop")
                events.append(dict(kind="response", output=output, valid=valid, providerId=identifier,
                                   responseId="reply" + identifier,
                                   usage=dict(prompt_tokens=3, completion_tokens=1, total_tokens=4,
                                              prompt_cache_hit_tokens=1, prompt_cache_miss_tokens=2), **meta))
                if valid:
                    row[phase] = output.copy()
                    if truncated:
                        row["issues"].append(phase + "_truncation")
                    break
        if i == 0:
            row.update(success="infra_error", steps=0, tool_calls=0, prompt_tokens=0, completion_tokens=0,
                       failure_reason="agent_infra", final_answer=None, proxy=None, judge_tokens=0,
                       issues=["agent_infra"])
        if i == 1:
            row.update(proxy=None, judge_tokens=0, issues=["judge_unavailable"])
        rows.append(row)
    # 191 plans, 190 usable proxy labels and 3 unparseable judge responses.
    report = dict(state="finished", commit=snapshot["commit"], seed=20261219, phase="smoke", as_of=time,
                  planned=192, saved=192, infra=1, missing_judge=1, invalid_attempts=13, launched=394,
                  responses=384, input_tokens=1152, output_tokens=384,
                  provider_versions=[*data["models"].values(), data["judge"]], actual_cny=None, stop=None)
    return snapshot, report, rows, events


def write(path, value):
    with path.open("w", encoding="utf-8", newline="\r\n") as handle:
        for obj in value if isinstance(value, list) else [value]:
            handle.write(panel.compact(obj) + "\n")


class TestAuditPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = fixture()

    def setUp(self):
        work = panel.ROOT / "analysis/out"
        work.mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=work)
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.snapshot, self.report, self.rows, self.events = deepcopy(self.fixture)

    def run_check(self, private=False, replay=False):
        write(self.folder / "config.snapshot.json", self.snapshot)
        write(self.folder / "report.json", self.report)
        # A completed coordinate's physical line offset has no design meaning.
        write(self.folder / "episodes.jsonl", self.rows[::-1])
        if private:
            (self.folder / "traces").mkdir(exist_ok=True)
            write(self.folder / panel.TRACE, self.events)
        return panel.audit("smoke", folder=self.folder, private=private, replay=replay)

    def test_public_without_meter_and_private_with_restarts(self):
        public = self.run_check()
        self.assertFalse((self.folder / panel.TRACE).exists())
        self.assertTrue(public["ok"])
        self.assertFalse(public["all_labels_available"])
        self.assertEqual((public["infra"], public["missing_judge"], public["replacements"], public["retries"]),
                         (1, 1, 3, 8))
        private = self.run_check(private=True)
        self.assertEqual(private["failure_counts"], {"timeout": 10, "unparsed_judge": 3})
        self.assertEqual(private["starts"], 2)
        self.assertFalse(private["raw_wire_rehashed"])
        self.assertNotIn("private-", panel.compact(private))

    @unittest.skipUnless(shutil.which("node"), "Node 24 required for optional TypeScript replay")
    def test_primary_replay(self):
        self.assertTrue(self.run_check(replay=True)["primary_replayed"])
        row = next(r for r in self.rows if r["agent"] and r["judge"] and "-dispatch-" in r["uid"])
        row.update(success=False, failure_reason="capacity", tool_errors=1, tool_calls=0, final_answer="[]")
        row["agent"]["text"] = "[]"
        data, coords, _ = panel.design("smoke", "a" * 40)
        row["judge"]["requestHash"] = panel.request(data, coords[row["uid"]], "judge", "[]")[1]
        with self.assertRaisesRegex(panel.AuditError, "primary replay"):
            self.run_check(replay=True)

    def test_missing_or_duplicate_coordinate(self):
        last = self.rows.pop()
        with self.assertRaisesRegex(panel.AuditError, "missing coordinates"):
            self.run_check()
        self.rows.extend([last, last])
        with self.assertRaisesRegex(panel.AuditError, "repeated coordinate"):
            self.run_check()

    def test_snapshot_hash_and_schedule(self):
        for key in ("sequence", "task_sha256", "retry_attempts"):
            with self.subTest(key=key):
                with patch.dict(self.snapshot, {key: 0}), self.assertRaisesRegex(panel.AuditError, "snapshot"):
                    self.run_check()

    def test_candidate_verdict_and_blind_input_binding(self):
        row = self.rows[10]
        for target, changes, message in (
            (row, {"success": False}, "independent verdict"),
            (row, {"success": 1}, "independent verdict"),
            (row, {"proxy": False}, "proxy"),
            (row, {"trial": not row["trial"]}, "episode fields"),
            (row["agent"], {"requestHash": "f" * 64}, "request payload"),
            (row["judge"], {"requestHash": row["agent"]["requestHash"]}, "request payload"),
            (row["agent"], {"responseHash": row["judge"]["responseHash"]}, "repeated response"),
        ):
            with self.subTest(message=message):
                with patch.dict(target, changes), self.assertRaisesRegex(panel.AuditError, message):
                    self.run_check()
        # Even a semantically equivalent, whitespace-only edit changes the blind request.
        row["agent"]["text"] = row["final_answer"] = " " + row["final_answer"]
        with self.assertRaisesRegex(panel.AuditError, "request payload"):
            self.run_check()

    def test_report_and_private_usage(self):
        for name, value in (("actual_cny", 0), ("missing_judge", 0), ("state", "paused"),
                            ("input_tokens", 1), ("launched", self.report["launched"] + 1)):
            with self.subTest(name=name):
                with patch.dict(self.report, {name: value}), self.assertRaises(panel.AuditError):
                    self.run_check()
        # A public lower bound alone cannot identify the three discarded prompts.
        self.report["input_tokens"] += 1
        with self.assertRaisesRegex(panel.AuditError, "journal totals"):
            self.run_check(private=True)

    def test_private_meter_tampering(self):
        failures = [event for event in self.events if event["kind"] == "error"]
        responses = [event for event in self.events if event["kind"] == "response"]
        invalid = next(event for event in responses if not event["valid"])
        replacement = next(event for event in self.events if event.get("replacement"))
        for target, changes in (
            (failures[0], {"index": 2}), (failures[0], {"requestHash": "0" * 64}),
            (replacement, {"replacement": False}), (responses[0], {"providerId": "bad"}),
            (responses[1], {"responseId": responses[0]["responseId"]}), (invalid, {"valid": True}),
            (responses[0]["usage"], {"total_tokens": 2}), (responses[0]["usage"], {"prompt_cache_miss_tokens": 0}),
            (responses[0]["output"], {"text": "discarded"}), (self.events[0], {"resuming": 1}),
        ):
            with self.subTest(fields=tuple(changes)):
                with patch.dict(target, changes), self.assertRaises(panel.AuditError):
                    self.run_check(private=True)
        self.events.pop()
        with self.assertRaisesRegex(panel.AuditError, "incomplete private journal"):
            self.run_check(private=True)

    def test_no_private_values_in_error_output(self):
        output = StringIO()
        with patch.object(sys, "argv", ["audit_panel.py", "smoke"]), redirect_stdout(output), \
                patch.object(panel, "audit", side_effect=KeyError("private-sentinel")):
            self.assertEqual(panel.main(), 1)
        self.assertFalse(json.loads(output.getvalue())["ok"])
        self.assertNotIn("private-sentinel", output.getvalue())
        with self.assertRaisesRegex(panel.AuditError, "duplicate JSON field"):
            panel.load('{"success":true,"success":false}')


if __name__ == "__main__":
    unittest.main()
