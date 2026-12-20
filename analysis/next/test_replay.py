"""Small, entirely constructed panels. No benchmark file is loaded."""
from collections import Counter
from dataclasses import replace
from fractions import Fraction
import json
from pathlib import Path
import random
import tempfile
import unittest

import numpy as np

if __package__:
    from . import compare, evaluate, panel, replay
else:
    import compare
    import evaluate
    import panel
    import replay


def synthetic(split, n=2, seed=142):
    rng = random.Random(seed)
    blocks = {}
    for i in range(n):
        for base in panel.BASES:
            stages = []
            for rnd in (0, 1):
                cols = []
                for style in panel.STYLES:
                    cells = []
                    for j in range(6):
                        key = (base, panel.FAMILIES[j//2], j % 2, style)
                        bits = tuple(rng.randrange(2) for _ in range(4))
                        if split == "evaluation":
                            bits = (None, bits[1])
                        cells.append(panel.Observation(f"{i}-{rnd}-{j}", key, bits, (7, 11), (), False))
                    cols.append(tuple(cells))
                stages.append(tuple(cols))
            blocks[base, i] = tuple(stages)
    return panel.Dataset(split, panel.BASES, blocks, {}, [])


class TestReplay(unittest.TestCase):
    def test_permuted_ties_and_stage_reset(self):
        data = synthetic("comparison", 1)
        b = next(iter(data.blocks.values()))
        tied = tuple(tuple(tuple(replace(c, bits=(0, 0, 1, 1)) for c in col)
                           for col in stage) for stage in b)
        for _, v in replay.variants():
            line, local, paths = replay.primary(tied, v)
            self.assertEqual(line["full"], v.order[0])
            self.assertEqual(line["net"], 0)
            self.assertEqual(local, [])
            self.assertEqual(paths["full"][0]["kept"], v.order[:2])
            self.assertEqual(paths["single"][1]["pool"], v.order[:2])
        # First-round scores must not carry into the second round.
        altered = [list(stage) for stage in tied]
        altered[0][0] = tuple(replace(c, bits=(1, 1, 1, 1)) for c in altered[0][0])
        altered[1][1] = (replace(altered[1][1][0], bits=(1, 1, 1, 1)), *altered[1][1][1:])
        self.assertEqual(replay.primary(altered)[0]["full"], 1)

    def test_correction_only_changes_later_survivors(self):
        b = next(iter(synthetic("comparison", 1).blocks.values()))
        rows = [[list(replace(c, bits=(0, 0, 0, 0)) for c in col)
                 for col in stage] for stage in b]
        # Configuration 2 enters on its first corrected vote. A remaining
        # hidden vote for 1 would restore the full first-round set.
        for j in [0, 1, 2]:
            rows[0][j][0] = replace(rows[0][j][0], bits=(0, 1, 0, 0))
        rows[1][2][2] = replace(rows[1][2][2], bits=(1, 1, 0, 0))
        line, local, paths = replay.primary(rows)
        self.assertEqual((line["raw"], line["single"], line["full"]), (0, 2, 0))
        self.assertEqual((line["introduced"], line["introduced_one_change"]), (1, 1))
        self.assertEqual(line["reference_minus_single"], -1)
        self.assertEqual(local[0]["h_gap"], 0)
        self.assertEqual(paths["single"][1]["pool"], (0, 2))

    def test_random_marginal_against_full_cartesian(self):
        for block in synthetic("comparison").blocks.values():
            expected = Counter()
            for i in range(24):
                first = [[c.bit(0) for c in col] for col in block[0]]
                first[i//6][i%6] = block[0][i//6][i%6].bit(1)
                pool = tuple(sorted(sorted(range(4), key=lambda j: -sum(first[j]))[:2]))
                for seq in range(12):
                    second = {j: [c.bit(0) for c in block[1][j]] for j in pool}
                    j = pool[seq//6]
                    second[j][seq%6] = block[1][j][seq%6].bit(1)
                    winner = max(pool, key=lambda j: sum(second[j]))
                    expected[pool, (winner,)] += Fraction(1, 288)
            self.assertEqual(dict(expected), {p: m for p, m, _ in replay.random_paths(block)})

    def test_unopened_labels_cannot_change_decisions(self):
        tables, _ = panel.calibration(synthetic("cal", seed=432))
        block = next(iter(synthetic("comparison", 1).blocks.values()))
        for label in (*replay.DYNAMIC, "single", "twice", "incumbent", "pivots", "raw", "adverse"):
            path = replay.trace(block, label, tables=tables)
            changes = []
            for stage, log in zip(block, path):
                observed = {(r["task"], r["style"], r["action"]) for r in log["reads"]}
                cols = []
                for col in stage:
                    other = []
                    for c in col:
                        bits = tuple(x if j == 0 or (c.tid, c.context[-1], replay.d.NAMES[j]) in observed
                                     else 1-x for j, x in enumerate(c.bits))
                        other.append(replace(c, bits=bits))
                    cols.append(tuple(other))
                changes.append(tuple(cols))
            self.assertEqual(path, replay.trace(tuple(changes), label, tables=tables), label)
        self.assertRaises(ValueError, panel.calibration, synthetic("comparison"))

    def test_missing_suppresses_positive_inference(self):
        data = synthetic("comparison", 2)
        data.missing = [dict(base="qwen", block=0, trial=0), dict(base="qwen", block=0, trial=0),
                        dict(base="qwen", block=1, trial=1)]
        bound = compare.extremes(data)
        self.assertEqual(bound["affected"], 1)
        lo, hi = bound["worst_case_net_pp"]
        self.assertEqual(hi-lo, 50)
        with tempfile.TemporaryDirectory() as tmp:
            self.assertRaises(ValueError, compare.analyze, synthetic("cal"), data, Path(tmp))
            self.assertTrue((Path(tmp)/"incomplete.json").is_file())
            self.assertFalse((Path(tmp)/"comparison.json").exists())

    def test_crossed_resampling_uses_shared_axes(self):
        w = np.array([[[1, 0], [0, 1]], [[0, 1], [1, 0]]])
        v = np.array([[[0, 1], [1, 0]], [[0, 1], [1, 0]]])
        h = np.array([[[[1], [0]], [[0], [1]]], [[[1], [1]], [[0], [1]]]])
        axes = (np.array([[1, 0], [.5, .5], [0, 1]]), np.array([[1, 0], [.5, .5], [0, 1]]))
        out = evaluate.contrast(w, v, h, axes, .05)
        self.assertEqual(out["delta_pp"], 37.5)
        self.assertEqual(out["per_model_pp"], [25., 50.])
        self.assertEqual(out["model_blocks_changed"], 2)
        self.assertEqual(out["paired_blocks_changed"], 1)
        np.testing.assert_allclose(out["crossed_pp"], np.quantile([100, 37.5, 0], [.025, .975]))
        self.assertEqual(evaluate.contrast(w, w, h, axes, .05)["crossed_pp"], [0., 0.])

    def test_exact_conditional_and_paired_sampling(self):
        # Two perfectly anti-correlated bases per block; never bootstrap them as independent.
        rows = []
        for i in range(6):
            for j, base in enumerate(panel.BASES):
                rec = dict.fromkeys(compare.FIELDS, 0)
                rec.update(base=base, block=i, raw_error=j, single_error=1-j,
                           introduced=1-j, repaired=j, net=1-2*j, reference_minus_single=0, raw_minus_single=0)
                rows.append(rec)
        result = compare.paired(rows, panel.BASES, 300)
        self.assertEqual(result["equal_weight"]["paired_percentile95_pp"], [0., 0.])
        self.assertEqual(result["models"]["glm"]["p_exact"], 2/64)
        self.assertEqual(result["models"]["glm"]["p_holm"], 4/64)
        self.assertRaises(ValueError, compare.paired, rows[:-1], panel.BASES, 300)
        self.assertEqual(compare.holm({"a": .025, "b": .04}), {"a": .05, "b": .05})

    def test_full_chain_and_digest_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder)
            cal = synthetic("cal", seed=22)
            cmp = synthetic("comparison", seed=54)
            info = compare.analyze(cal, cmp, p)
            metadata, w = evaluate.locked(p)
            self.assertEqual(info["selections"], len(w)*4)
            self.assertEqual(len(w), 30)
            res = evaluate.analyze(metadata, w, synthetic("evaluation", 3, seed=50), p, reps=200)
            self.assertEqual(res["unique_evaluation_tasks"], 36)
            self.assertEqual(res["contrasts"]["adaptive__review_only"]["level"], .975)
            self.assertEqual(res["contrasts"]["single__raw"]["level"], .95)
            changed = p/"choices.jsonl"
            changed.write_bytes(changed.read_bytes()+b" ")
            self.assertRaises(ValueError, evaluate.locked, p)
            manifest = json.loads((p/"comparison.json").read_bytes())
            self.assertEqual(manifest["blocks"], 2)


if __name__ == "__main__":
    unittest.main()
