"""Exact sensitivity of paired decisions to absent judgments, on synthetic data only."""
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np

if __package__:
    from . import compare, evaluate, panel, partial, replay
    from .test_replay import synthetic
else:
    import compare
    import evaluate
    import panel
    import partial
    import replay
    from test_replay import synthetic


def missing(ds, base, index, stage, col, task, var):
    rows = [[list(r) for r in q] for q in ds.blocks[base, index]]
    cell = rows[stage][col][task]
    bits = list(cell.bits)
    bits[var] = None
    rows[stage][col][task] = replace(cell, bits=tuple(bits))
    ds.blocks[base, index] = tuple(tuple(tuple(r) for r in q) for q in rows)
    ds.missing.append(dict(base=base, block=index, trial=var//2,
                           missing_h=var in (1, 3), missing_a=var in (0, 2)))


class Partial(unittest.TestCase):
    def test_worlds_and_scope(self):
        ds = synthetic("comparison")
        missing(ds, "glm", 0, 1, 2, 1, 2)
        missing(ds, "glm", 0, 0, 3, 0, 0)
        b = ds.blocks["glm", 0]
        pos = partial.unknowns(b)
        self.assertEqual(len(partial.unknowns(b, 0)), 1)
        self.assertEqual(pos, [(0, 3, 0, 0), (1, 2, 1, 2)])
        self.assertEqual([w for w, _ in partial.assignments(pos)], ["00", "01", "10", "11"])
        self.assertRaises(ValueError, partial.branch, b, [(0, 0, 0, 1)], (1,))
        self.assertRaises(ValueError, partial.branch, b, pos, (1,))
        for _, bits in partial.assignments(pos):
            new = partial.branch(b, pos, bits)
            self.assertFalse(partial.unknowns(new))
            self.assertEqual(partial.unknowns(b), pos)
            line = replay.primary(new)[0]
            partial.independent(new, line)
            with self.assertRaises(ValueError):
                partial.independent(new, dict(line, raw=(line["raw"]+1) % 4))

    def test_analytic_joint_vs_enumerated_cartesian(self):
        ds = synthetic("comparison", 2, seed=43)
        missing(ds, "glm", 0, 0, 0, 0, 0)
        missing(ds, "qwen", 1, 1, 2, 1, 0)
        groups = []
        for b in ds.blocks.values():
            pos = partial.unknowns(b, 0)
            groups.append([replay.primary(partial.branch(b, pos, bits))[0] for _, bits in partial.assignments(pos)])
        x = partial.bounds_summary(groups)
        self.assertEqual(x["unresolved"], 2)
        self.assertEqual(x["directly_observed"]["n"], 2)
        for k in partial.SUMMARY_KEYS:
            brute = [sum(partial.quantities(row)[k] for row in w) for w in product(*groups)]
            self.assertEqual(x["reachable"][k], [min(brute), max(brute)])

    def test_same_unknown_must_affect_both_methods_together(self):
        ms = sorted({m for p in (*evaluate.PRIMARY, *evaluate.SECONDARY) for m in p})
        groups = {("glm", 0): [dict(methods={m: dict(weights=compare.onehot(j)) for m in ms})
                               for j in (0, 1)]}
        rates = np.array([[1., 0., .5, .25]])
        scores, gaps = partial.identified_ranges(groups, rates, ms, ["glm"])
        self.assertEqual((scores[0]["min_pct"], scores[0]["max_pct"]), (0., 100.))
        self.assertTrue(all(g["min_pp"] == g["max_pp"] == 0 for g in gaps))

    def test_select_validate_and_reject_tampering(self):
        ds = synthetic("comparison", 3)
        missing(ds, "glm", 0, 0, 0, 0, 0)
        missing(ds, "glm", 0, 0, 0, 2, 2)
        missing(ds, "qwen", 1, 1, 2, 1, 2)
        cal = synthetic("cal", seed=47)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            out = partial.select(cal, ds, folder)
            self.assertEqual(out["model_blocks"], 6)
            self.assertEqual(out["assignment_rows"], 4+2+4)
            self.assertEqual(out["complete_two_runs"], 4)
            self.assertEqual(out["first_run_complete"], 5)
            self.assertEqual(out["first_run_checks"], 7)
            self.assertNotIn('"p_holm"', json.dumps(out))
            self.assertFalse(out["positive_inference"])
            lock = partial.read_lock(folder)
            valid = partial.validation(*lock, synthetic("evaluation", 2), folder, reps=200)
            self.assertFalse(valid["positive_inference"])
            self.assertEqual(valid["descriptive_complete_pairs"]["adaptive__review_only"]["blocks"], 1)
            self.assertEqual(valid["descriptive_complete_pairs"]["single__raw"]["blocks"], 2)
            for g in valid["full_panel_identified_ranges"]:
                self.assertLessEqual(g["min_pp"], g["max_pp"])
            self.assertRaises(ValueError, partial.validation, *lock, synthetic("comparison"), folder)
            path = folder/"joint-choices.jsonl"
            rows = [json.loads(s) for s in path.read_bytes().splitlines()]
            self.assertRaises(ValueError, partial.index_worlds, rows[1:], panel.BASES, 3)
            path.write_bytes(path.read_bytes()+b" ")
            self.assertRaises(ValueError, partial.read_lock, folder)

    def test_no_imputation_of_failed_executions(self):
        ds = synthetic("comparison")
        cal = synthetic("cal")
        self.assertRaises(ValueError, partial.select, cal, ds)
        missing(ds, "glm", 1, 0, 0, 0, 1)
        self.assertRaises(ValueError, partial.select, cal, ds)


if __name__ == "__main__":
    unittest.main()
