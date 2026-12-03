import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from blind_retail_review import collect_reviews, make_blind_review, read_jsonl, write_jsonl


def episode(seed=0, db_success=True):
    return {
        "task_id": "fixture-task", "seed": seed, "base": "hidden-model",
        "config_id": "hidden-config", "method": "targeted_review",
        "db_success": db_success, "assertions": ["Tell the user the total.", "Confirm the order number."],
        "messages": [
            {"role": "system", "content": "hidden system"},
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "hidden-provider-call", "name": "get_order", "arguments": {"id": "synthetic-1"}},
            ], "raw_data": {"model": "hidden-model"}, "usage": {"tokens": 42}, "timestamp": "2020-10-10"},
            {"role": "tool", "id": "hidden-provider-call", "content": "$10", "error": False},
            {"role": "assistant", "content": "Your total is $10."},
        ],
    }


class BlindRetailReviewTests(unittest.TestCase):
    def test_packet_excludes_metadata_and_preserves_tool_evidence(self):
        packets, index, automatic = make_blind_review([episode(), episode(1, False)])
        public = json.dumps(packets)
        for forbidden in ("hidden", "targeted_review", "timestamp", "usage", "fixture-task", "db_success"):
            self.assertNotIn(forbidden, public)
        packet = packets[0]
        self.assertEqual(packet["messages"][0]["tool_calls"][0]["id"], "call-1")
        self.assertEqual(packet["messages"][1]["id"], "call-1")
        self.assertEqual(packet["messages"][1]["content"], "$10")
        self.assertEqual(index[0]["config_id"], "hidden-config")
        self.assertEqual(len(index[0]["trace_sha256"]), 64)
        self.assertIs(automatic[0]["success"], False)

    def test_unavailable_and_unreturned_reviews_are_distinct(self):
        packets, index, automatic = make_blind_review([episode(), episode(1)])
        case_id = packets[0]["case_id"]
        row = {"case_id": case_id, "assertion_verdicts": [True, None], "review_seconds": 36}
        judged, unreturned = collect_reviews(index, [row], automatic)
        self.assertIsNone(judged[0]["success"])
        self.assertEqual(judged[0]["issue"], "insufficient_evidence")
        self.assertEqual(judged[0]["review_seconds"], 36)
        self.assertEqual(unreturned, [packets[1]["case_id"]])
        with self.assertRaisesRegex(ValueError, "Unknown or duplicate"):
            collect_reviews(index, [row, row])
        with self.assertRaisesRegex(ValueError, "one Boolean or null"):
            collect_reviews(index, [{**row, "assertion_verdicts": ["true", False]}])

    def test_rejects_missing_result_and_experimental_identifier_in_evidence(self):
        missing = episode()
        missing["messages"].pop(2)
        with self.assertRaisesRegex(ValueError, "interrupts unresolved"):
            make_blind_review([missing])
        leaked = episode()
        leaked["messages"][-1]["content"] = "I ran using hidden-config."
        with self.assertRaisesRegex(ValueError, "identifier appears"):
            make_blind_review([leaked])

    def test_cli_exports_and_collects_into_holdout_input_shape(self):
        script = Path(__file__).with_name("blind_retail_review.py")
        with TemporaryDirectory() as directory:
            root = Path(directory)
            episodes, reviewed, judged = (root / f"{stem}.jsonl" for stem in ("episodes", "reviewed", "judged"))
            packet_dir = root / "packets"
            write_jsonl(episodes, [episode(), episode(1, False)])
            subprocess.check_output([sys.executable, script, "export", episodes, packet_dir])
            packet = read_jsonl(packet_dir / "review_packets.jsonl")[0]
            write_jsonl(reviewed, [{"case_id": packet["case_id"], "assertion_verdicts": [True, True], "review_seconds": 2}])
            subprocess.check_output([sys.executable, script, "collect", packet_dir / "private", reviewed, judged])
            self.assertEqual({row["seed"]: row["success"] for row in read_jsonl(judged)}, {0: True, 1: False})
