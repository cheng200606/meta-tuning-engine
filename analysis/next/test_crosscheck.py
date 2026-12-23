"""Only artificial tournaments and in-memory records. No real panel or results reads."""
from fractions import Fraction
from io import StringIO
from itertools import combinations, product
import json
import unittest
from unittest.mock import patch

if __package__:
    from . import crosscheck as cc
else:
    import crosscheck as cc


def brute_query(bits, entrants, width):
    # A distinct implementation: flip every eligible cell and compare whole sets.
    k = len(entrants) // 2

    def sorted_columns(labels):
        return sorted(entrants, key=lambda i: (-bin(labels[i]).count("1"), i))

    ranking = sorted_columns(bits)
    initial = set(ranking[:k])
    for column in ranking[k:] + ranking[:k][::-1]:
        for i in range(width):
            mask = 1 << i
            if bool(bits[column] & mask) != (column in initial):
                continue
            changed = list(bits)
            changed[column] ^= mask
            final = set(sorted_columns(changed)[:k])
            if final != initial:
                return column, mask, (initial - final).pop(), (final - initial).pop()
    return None


class MemoryPath:
    def __init__(self, files, name=""):
        self.files = files
        self.name = name

    def __truediv__(self, name):
        return MemoryPath(self.files, (self.name + "/" + name).lstrip("/"))

    def read_text(self, **kwargs):
        return self.files[self.name]

    def open(self, **kwargs):
        return StringIO(self.read_text())


def synthetic_archive():
    files, tasks, cases, choices = {}, [], [], []
    names = ["direct", "forward", "reverse", "verify"]
    models = ["glm", "qwen"]
    for split, blocks in (("comparison", 48), ("evaluation", 12)):
        rows = []
        for block, stage, slot in product(range(blocks), range(2), range(6)):
            task_id = f"fake-{split}-{block}-{stage}-{slot}"
            tasks.append(dict(id=task_id, split=split, block=block, stage=stage))
            for base, c in product(models, range(4)):
                if split == "comparison":
                    a = [(7, 3, 3, 0), (1, 0, 7, 0)][stage]
                    h = [(7, 15, 7, 0), (1, 0, 7, 0)][stage]
                    proxy = bool(a[c] & (1 << slot))
                else:
                    h = (63, 7, 0, 0) if base == "glm" else (0, 7, 63, 0)
                    proxy = None
                row = dict(task_id=task_id, base=base, config_id=names[c], trial=0,
                           success=bool(h[c] & (1 << slot)), proxy=proxy)
                rows.append(json.dumps(row))
                if split == "comparison":
                    rows.append(json.dumps(dict(row, trial=1, success=not row["success"], proxy=not proxy)))
        prefix = "experiments/2026-12-19-r2-" + split
        files[prefix + "/report.json"] = json.dumps(dict(state="finished", planned=len(rows), saved=len(rows)))
        # Reverse physical order. The first eligible item still follows the manifest.
        files[prefix + "/episodes.jsonl"] = "\n".join(reversed(rows))
    files["docs/next/tasks.json"] = json.dumps(dict(tasks=tasks))
    for base, block in product(models, range(48)):
        cases.append(json.dumps(dict(base=base, block=block, raw=0, single=2, full=0, actual_corrections=1,
                                     local_events=1, strict_local=1, introduced=True, repaired=False,
                                     reference_minus_single=-2, ignored="extra")))
        for method, p in (("raw", 1), ("single", 0), ("full", 1), ("blend", .25)):
            choices.append(json.dumps(dict(base=base, block=block, method=method, weights=[p, 0, 1 - p, 0])))
    result = "docs/next/results/"
    files[result + "cases.jsonl"] = "\n".join(cases)
    files[result + "choices.jsonl"] = "\n".join(choices)
    model_p = {b: {"p_exact": 2**-47, "p_holm": 2**-46} for b in models}
    files[result + "comparison.json"] = json.dumps({"estimates": {"models": model_p}})
    scores = ["base,method,all_pct,ignored"]
    for method, glm in (("raw", 100), ("single", 0), ("full", 100), ("blend", 25)):
        scores.extend([f"glm,{method},{glm},extra", f"qwen,{method},{100 - glm},extra", f"all,{method},50,extra"])
    files[result + "validation-scores.csv"] = "\r\n".join(scores)
    return files


class TestCrosscheck(unittest.TestCase):
    def test_boundary_query_against_literal_cell_flips(self):
        for bits in product(range(8), repeat=4):
            for entrants in [(0, 1, 2, 3), *combinations(range(4), 2)]:
                self.assertEqual(cc.query(bits, entrants, width=3), brute_query(bits, entrants, 3),
                                 (bits, entrants))

    def test_local_damage_tie_strict_and_negative_global_gap(self):
        stable = (63, 63, 0, 0)
        for winner, strict in ((3, 0), (7, 1)):
            case = cc.replay([stable, (1, 1, 0, 0)], [stable, (winner, 3, 0, 0)])
            self.assertEqual((case["raw"], case["single"], case["full"]), (0, 1, 0))
            self.assertTrue(case["introduced"])
            self.assertEqual((case["local_events"], case["strict_local"], case["reference_minus_single"]),
                             (1, strict, strict))
        case = cc.replay([(7, 3, 3, 0), (1, 0, 7, 0)], [(7, 15, 7, 0), (1, 0, 7, 0)])
        self.assertEqual((case["raw"], case["single"], case["full"]), (0, 2, 0))
        self.assertEqual((case["strict_local"], case["reference_minus_single"]), (1, -2))

    def test_stop_after_one_query_even_if_no_correction_and_repair(self):
        stable = (63, 63, 0, 0)
        case = cc.replay([stable, (0, 0, 0, 0)], [stable, (0, 2, 0, 0)])
        self.assertEqual((case["actual_corrections"], case["raw"], case["single"], case["full"]), (0, 0, 0, 1))
        case = cc.replay([stable, (63, 63, 0, 0)], [stable, (62, 63, 0, 0)])
        self.assertTrue(case["repaired"])
        self.assertEqual((case["actual_corrections"], case["local_events"]), (1, 0))
        # Second round is local to the revised entrants, here {0, 2}.
        case = cc.replay([(7, 3, 3, 0), (1, 0, 1, 0)], [(7, 15, 7, 0), (7, 0, 3, 0)])
        self.assertEqual((case["actual_corrections"], case["local_events"], case["strict_local"]), (2, 2, 2))

    def test_exact_test_and_holm(self):
        for n in range(11):
            for a in range(n + 1):
                count = sum(abs(2 * sum(bits) - n) >= abs(2 * a - n) for bits in product((0, 1), repeat=n))
                self.assertEqual(cc.exact(a, n - a), Fraction(count, 2**n))
        cases = {}
        for model, n in (("glm", 6), ("qwen", 3)):
            for i in range(6):
                cases[model, i] = dict(raw=0, full=0, single=int(i < n), introduced=i < n, repaired=False,
                                       actual_corrections=int(i < n), local_events=0, strict_local=0)
        model_p = cc.estimate(cases)
        self.assertEqual(model_p["glm"]["p_holm"], Fraction(1, 16))
        self.assertEqual(model_p["qwen"]["p_holm"], Fraction(1, 4))
        rows = [dict(base=b, block=i, **row) for (b, i), row in cases.items()]
        with self.assertRaisesRegex(cc.Mismatch, "p_holm"):
            cc.check_cases(cases, model_p, rows, {**model_p, "glm": dict(model_p["glm"], p_holm=0)})

    def test_entire_contract_uses_only_fake_files(self):
        files = synthetic_archive()
        with patch.object(cc, "ROOT", MemoryPath(files)), \
                patch.object(cc, "audit", return_value={"all_labels_available": True}):
            summary = cc.crosscheck()
            self.assertEqual(summary["models"]["glm"]["p_exact"], Fraction(1, 2**47))
            self.assertEqual(summary["models"]["qwen"]["p_holm"], Fraction(1, 2**46))
            self.assertEqual(summary["models"]["glm"]["introduced"], 48)
            self.assertEqual((summary["choice_rows_checked"], summary["validation_rows_checked"]), (384, 12))
            self.assertEqual(summary["max_abs_error_pct"], 0)
            for file, old, new, error in (
                ("cases.jsonl", '"strict_local": 1', '"strict_local": 0', "strict_local"),
                ("choices.jsonl", "[1, 0, 0, 0]", "[0, 1, 0, 0]", "locked raw"),
                ("choices.jsonl", "[0.25, 0, 0.75, 0]", "[0.2, 0, 0.75, 0]", "probability mass"),
                ("validation-scores.csv", "all,blend,50", "all,blend,50.000000001", "accuracy mismatch"),
            ):
                name = "docs/next/results/" + file
                with self.subTest(field=old), patch.dict(files, {name: files[name].replace(old, new, 1)}):
                    with self.assertRaisesRegex(cc.Mismatch, error):
                        cc.crosscheck()
            for file, error in (("cases.jsonl", "duplicated published case"),
                                ("choices.jsonl", "duplicated choice"),
                                ("validation-scores.csv", "unexpected validation entry")):
                name = "docs/next/results/" + file
                with patch.dict(files, {name: files[name] + "\n" + files[name].splitlines()[-1]}):
                    with self.assertRaisesRegex(cc.Mismatch, error):
                        cc.crosscheck()


if __name__ == "__main__":
    unittest.main()
