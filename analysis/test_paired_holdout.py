from copy import deepcopy
import unittest

from paired_holdout import analyze_holdout


TASKS = [
    {"task_id": "t1", "family": "f1"},
    {"task_id": "t2", "family": "f1"},
    {"task_id": "t3", "family": "f2"},
]


def choice(config_id, cost):
    return {"config_id": config_id, "search_cny_micros": cost, "search_cap_cny_micros": 100}


LOCK = {"seeds": [7], "bases": {
    "base-a": {
        "targeted_review": choice("winner", 80),
        "extra_rerun": choice("baseline", 90),
        "random_review": choice("baseline", 100),
    },
    "base-b": {
        "targeted_review": choice("shared", 90),
        "extra_rerun": choice("shared", 92),
        "random_review": choice("shared", 97),
    },
}}


def records():
    return [
        {"base": base, "config_id": config, "task_id": task["task_id"], "seed": 7, "success": success}
        for base, config, scores in (
            ("base-a", "winner", [True, True, False]),
            ("base-a", "baseline", [False, False, True]),
            ("base-b", "shared", [True, False, True]),
        )
        for task, success in zip(TASKS, scores, strict=True)
    ]


class PairedHoldoutTests(unittest.TestCase):
    def test_same_selection_uses_one_result_and_bootstrap_keeps_families_intact(self):
        report = analyze_holdout(TASKS, LOCK, records(), samples=800, bootstrap_seed=9)
        self.assertEqual(report["planned_unique_evaluations"], 9)
        self.assertEqual(report["valid_unique_evaluations"], 9)
        extra, random = report["comparisons"]
        self.assertAlmostEqual(extra["difference_pp"], 100 / 6)
        self.assertEqual(extra["paired_family_bootstrap_95_pp"], [-50.0, 50.0])
        self.assertEqual(extra["full_grid_missing_data_bounds_pp"], [100 / 6, 100 / 6])
        self.assertEqual(extra["paired_families"], 2)
        self.assertEqual(report["bootstrap"]["bonferroni_alpha_per_comparison"], .025)
        self.assertEqual(extra["paired_family_bootstrap_bonferroni_pp"], [-50.0, 50.0])
        self.assertEqual(extra["targeted_failed_control_succeeded"], [{"task_id": "t3", "base": "base-a", "seed": 7}])
        self.assertEqual(random["difference_pp"], extra["difference_pp"])
        self.assertEqual(report["methods"]["targeted_review"]["search_cny_micros"], 170)

    def test_reports_unavailable_and_missing_and_bounds_the_full_grid_effect(self):
        rows = [row for row in records() if not (row["base"] == "base-b" and row["task_id"] == "t1")]
        rows[1].update(success=None, issue="judge_error")
        report = analyze_holdout(TASKS, LOCK, rows, samples=100)
        self.assertEqual(report["missing"][0]["task_id"], "t1")
        self.assertEqual(report["unavailable"][0]["issue"], "judge_error")
        extra = report["comparisons"][0]
        self.assertEqual(extra["incomplete_tasks"], ["t1", "t2"])
        self.assertEqual(extra["paired_tasks"], 1)
        self.assertIsNone(extra["paired_family_bootstrap_95_pp"])
        self.assertIsNone(extra["paired_family_bootstrap_bonferroni_pp"])
        self.assertEqual(extra["full_grid_missing_data_bounds_pp"], [0.0, 100 / 6])

    def test_rejects_unselected_results_duplicates_and_unmatched_budget(self):
        rows = records()
        with self.assertRaisesRegex(ValueError, "Unexpected holdout coordinate"):
            analyze_holdout(TASKS, LOCK, rows + [{**rows[0], "config_id": "unselected"}])
        with self.assertRaisesRegex(ValueError, "Duplicate holdout coordinate"):
            analyze_holdout(TASKS, LOCK, rows + [rows[0]])
        changed = deepcopy(LOCK)
        changed["bases"]["base-a"]["extra_rerun"]["search_cap_cny_micros"] = 101
        with self.assertRaisesRegex(ValueError, "same locked search cap"):
            analyze_holdout(TASKS, changed, rows)
