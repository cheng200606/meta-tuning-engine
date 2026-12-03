import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
os.environ["LITELLM_TELEMETRY"] = "False"

from retail_scoring import score_retail_trajectory, validate_assertions


def response(*verdicts):
    return json.dumps({"results": [
        {"expectedOutcome": name, "metExpectation": met} for name, met in verdicts
    ]})


class RetailScoringTests(unittest.TestCase):
    def test_verdicts_follow_task_order(self):
        self.assertEqual(
            validate_assertions(("A", "B"), response(("B", False), ("A", True))),
            (True, False),
        )

    def test_rejects_invalid_language_responses(self):
        for invalid in (
            "",
            "[]",
            "{}",
            response(),
            response(("A", True)),
            response(("A", True), ("A", True)),
            response(("A", True), ("C", True)),
            response(("A", "false"), ("B", True)),
            response(("A", 1), ("B", True)),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                validate_assertions(("A", "B"), invalid)

    @patch("retail_scoring.EnvironmentEvaluator.calculate_reward")
    def test_combined_score_keeps_structural_errors_separate(self, db):
        task = SimpleNamespace(evaluation_criteria=SimpleNamespace(
            reward_basis=["DB", "NL_ASSERTION"], nl_assertions=["A", "B"],
        ))
        db.return_value = SimpleNamespace(db_check=SimpleNamespace(db_reward=0))
        judge = Mock(return_value=response(("B", True), ("A", False)))
        failed = score_retail_trajectory(task, [], judge)
        self.assertIs(failed.success, False)
        self.assertEqual(failed.language_status, "skipped_db_failure")
        judge.assert_not_called()

        db.return_value.db_check.db_reward = 1
        failed = score_retail_trajectory(task, [], judge)
        self.assertIs(failed.success, False)
        self.assertEqual(failed.assertion_scores, (False, True))
        judge.return_value = response(("A", True))
        incomplete = score_retail_trajectory(task, [], judge)
        self.assertIsNone(incomplete.success)
        self.assertEqual(incomplete.language_status, "invalid_response")

        judge.return_value = '{"status":"insufficient_evidence"}'
        abstained = score_retail_trajectory(task, [], judge)
        self.assertIsNone(abstained.success)
        self.assertEqual(abstained.language_status, "insufficient_evidence")

        task.evaluation_criteria.nl_assertions = []
        judge.reset_mock()
        neutral = score_retail_trajectory(task, [], judge)
        self.assertIs(neutral.success, True)
        self.assertEqual(neutral.language_status, "not_required")
        judge.assert_not_called()
