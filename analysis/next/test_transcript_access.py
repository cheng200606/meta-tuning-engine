"""Synthetic audits of online reads, accounting and paired inference. No study files."""
from dataclasses import replace
from math import comb
import unittest
from unittest.mock import patch

import numpy as np

if __package__:
    from . import evaluate, paired_study, panel, replay
    from .test_replay import synthetic
else:
    import evaluate
    import paired_study
    import panel
    import replay
    from test_replay import synthetic


LABELS = ("A0", "H0", "A1", "H1")


def transformed(block, transform):
    return tuple(tuple(tuple(transform(c, 24*r + 6*j + t) for t, c in enumerate(col))
                       for j, col in enumerate(stage)) for r, stage in enumerate(block))


def identity(cell):
    return cell.tid, cell.context[-1]


def watched(block, method, tables):
    """Observe actual I/O, including the relative order of planning and reading."""
    events = []
    bit, choose = panel.Observation.bit, replay.d.choose
    reading = None

    def guarded_bits(cell):
        if cell is not reading:
            raise AssertionError("Raw observation accessed outside Observation.bit")
        return vars(cell)["bits"]

    def read(cell, var):
        nonlocal reading
        reading = cell
        try:
            value = bit(cell, var)
        finally:
            reading = None
        events.append((*identity(cell), LABELS[var], value))
        return value

    def plan(*args, **kwargs):
        choice = choose(*args, **kwargs)
        for action in (choice.action, choice.second):
            if action is not None:
                var, index = action
                events.append(("planned", index, LABELS[var]))
        return choice

    with (patch.object(panel.Observation, "bits", property(guarded_bits), create=True),
          patch.object(panel.Observation, "bit", read), patch.object(replay.d, "choose", plan)):
        path = replay.trace(block, method, tables=tables)
    return path, events


class Transcript(unittest.TestCase):
    def check_path(self, block, method, tables):
        path, events = watched(block, method, tables)
        dynamic = method in replay.DYNAMIC
        review, rerun = (1, 2) if method.endswith("_r1e2") else (
            (2, 1) if method.endswith("_r2e1") else (1, 1))
        expected, opened = [], set()
        pool = (0, 1, 2, 3)
        extra = base = units = mixed = stops = 0
        counts = dict(H0=0, A1=0, H1=0)
        for stage, part, k in zip(block, path, (2, 1), strict=True):
            self.assertEqual(part["pool"], pool)
            cells = [c for j in pool for c in stage[j]]
            by_key = {identity(c): c for c in cells}
            base += sum(c.tokens[0] for c in cells)
            self.assertEqual(part["base_tokens"], sum(c.tokens[0] for c in cells))
            for c in cells:
                expected.append((*identity(c), "A0", c.bits[0]))
                opened.add((*identity(c), "A0"))
            reads = part["reads"]
            if method == "precommit":
                expected.extend(("planned", e["cell"], e["action"]) for e in reads)
            cost = 0
            kinds = set()
            for e in reads:
                key, action = (e["task"], e["style"]), e["action"]
                cell = by_key[key]
                self.assertNotIn((*key, action), opened)
                if action == "H1":
                    self.assertIn((*key, "A1"), opened)
                if dynamic:
                    self.assertEqual(identity(cells[e["cell"]]), key)
                    if method != "precommit":
                        expected.append(("planned", e["cell"], action))
                    price = rerun if action == "A1" else review
                    self.assertEqual(e["price"], price)
                    cost += price
                    self.assertLessEqual(cost, 2)
                    if method.startswith("review_only"):
                        self.assertEqual(action, "H0")
                    if method.startswith("rerun_only"):
                        self.assertEqual(action, "A1")
                else:
                    self.assertEqual(action, "H0")
                expected.append((*key, action, e["value"]))
                opened.add((*key, action))
                counts[action] += 1
                kinds.add(action)
                if action == "A1":
                    self.assertEqual(e["tokens"], cell.tokens[1])
                    extra += cell.tokens[1]
                else:
                    self.assertNotIn("tokens", e)
            units += cost
            mixed += "A1" in kinds and bool(kinds & {"H0", "H1"})
            stops += cost < 2
            self.assertEqual(len(part["kept"]), k)
            self.assertTrue(set(part["kept"]) <= set(pool))
            pool = part["kept"]
        self.assertEqual(events, expected)
        if dynamic:
            summary = replay.summarize_trace(path)
            for key, value in dict(units=units, base_tokens=base, extra_tokens=extra, mixed_rounds=mixed,
                                   stopped_rounds=stops, review0=counts["H0"], review1=counts["H1"],
                                   rerun=counts["A1"]).items():
                self.assertEqual(summary[key], value, key)
            if method == "no_extra":
                self.assertEqual(units, 0)

        # Include eliminated columns' A0 and all uncharged second-run token counts.
        def flip(c, _):
            bits = tuple(x if (*identity(c), label) in opened else 1-x
                         for label, x in zip(LABELS, c.bits, strict=True))
            tokens = tuple(v if (*identity(c), label) in opened else v+2000
                           for label, v in zip(("A0", "A1"), c.tokens, strict=True))
            return replace(c, bits=bits, tokens=tokens, same_text=not c.same_text)

        self.assertEqual(watched(transformed(block, flip), method, tables), (path, events))
        return [part["reads"] for part in path]

    def test_all_online_methods(self):
        tables, _ = panel.calibration(synthetic("cal", seed=432))
        priced = {method+suffix for method in ("adaptive", "review_only", "rerun_only")
                  for suffix in ("", "_r1e2", "_r2e1")}
        self.assertEqual(set(replay.DYNAMIC),
                         priced | {"no_extra", "greedy", "precommit", "pooled", "independent", "target_h0"})
        self.assertEqual(set(replay.s.PARTIAL), {"raw", "single", "incumbent", "twice", "pivots", "full"})
        for (base, _), data in synthetic("comparison", 1).blocks.items():
            block = transformed(data, lambda c, i: replace(c, tokens=(17+i, 103+i)))
            for method in (*replay.DYNAMIC, *replay.s.PARTIAL, "adverse"):
                with self.subTest(base=base, method=method):
                    actions = self.check_path(block, method, tables)
                    if method in priced:
                        self.assertTrue(any(actions))

    def test_full_batch_comparators_only_touch_active_columns(self):
        # These baselines operate on a batch. They reread values for the log.
        data = next(iter(synthetic("comparison", 1).blocks.values()))
        for method, labels in (("two_a", ("A0", "A1")), ("two_h", ("H0", "A1", "H1"))):
            path, events = watched(data, method, None)
            active = {(*identity(c), label, c.bits[LABELS.index(label)])
                      for stage, part in zip(data, path, strict=True)
                      for j in part["pool"] for c in stage[j] for label in labels}
            self.assertEqual(set(events), active)
            logged = [(e["task"], e["style"], e["action"], e["value"]) for part in path for e in part["reads"]]
            self.assertCountEqual(logged, [e for e in active if e[2] != "A0"])

    def test_two_distinct_kinds_of_mixed_round(self):
        data = next(iter(synthetic("comparison", 1).blocks.values()))
        # Only task 0 is uncertain. The masses include execution-swapped partners.
        for masses, bits, expected in [
            ({2: 1, 3: 1, 8: 1, 12: 1}, (0, 0, 1, 0), ["A1", "H1"]),
            ({0: 2, 1: 1, 2: 1, 4: 1, 8: 1}, (0, 0, 0, 0), ["H0", "A1"]),
        ]:
            prior = tuple(masses.get(i, 0)/sum(masses.values()) for i in range(16))
            block = transformed(data, lambda c, i: replace(c, bits=bits if i % 6 == 0 else (0,)*4))
            joint = {c.context: prior if t == 0 else (1.,)+(0.,)*15
                     for col in block[0] for t, c in enumerate(col)}
            for method in ("adaptive", "precommit"):
                with self.subTest(method=method, sequence=expected):
                    _, final = self.check_path(block, method, {"joint": joint})
                    self.assertEqual([e["action"] for e in final], expected)
                    self.assertEqual(final[0]["cell"] == final[1]["cell"], expected[-1] == "H1")


class PairedInference(unittest.TestCase):
    def test_crossed_means_by_direct_indexing(self):
        # Unequal axis lengths. Every drawn pair contributes both models and all tasks.
        left = np.array([[0, 1], [3, 2], [0, 2], [2, 1], [2, 3], [1, 1]])
        right = np.array([[1, 0], [3, 2], [0, 3], [1, 1], [0, 2], [3, 1]])
        n, m = len(left), 4
        ref = np.random.default_rng(56).integers(2, size=(m, 2, 4, 12))
        out = evaluate.contrast(np.eye(4)[left], np.eye(4)[right], ref, evaluate.draws(n, m), .025)
        diff = np.array([[[100*(ref[j, b, left[i, b]]-ref[j, b, right[i, b]]).mean()
                           for b in range(2)] for j in range(m)] for i in range(n)])
        self.assertAlmostEqual(out["delta_pp"], diff.mean())
        np.testing.assert_allclose(out["per_model_pp"], diff.mean((0, 1)))
        self.assertEqual(out["model_blocks_changed"], (left != right).sum())
        self.assertEqual(out["paired_blocks_changed"], (left != right).any(axis=1).sum())
        self.assertEqual(out["level"], .975)
        rng = np.random.Generator(np.random.PCG64(20261220))
        rows = rng.integers(n, size=(20_000, n))
        cols = rng.integers(m, size=(20_000, m))
        for field, sample in [
            ("crossed_pp", diff[rows[:, :, None], cols[:, None, :]]),
            ("comparison_only_pp", diff[rows]),
            ("evaluation_only_pp", diff[:, cols].swapaxes(0, 1)),
        ]:
            limits = np.percentile(sample.mean((1, 2, 3)), [1.25, 98.75])
            np.testing.assert_allclose(out[field], limits, atol=1e-12)

    @staticmethod
    def four_groups(missing=None):
        # The two middle raw p-values reverse order after scaling by 3 and 2.
        net = {
            "plain_glm": [1]*9 + [-1] + [0]*6,
            "plain_qwen": [0]*5 + [-1]*7 + [0]*4,
            "sketch_glm": [0]*16,
            "sketch_qwen": [0]*4 + [1]*11 + [0],
        }
        results, direct = {}, {}
        for arm in ("plain", "sketch"):
            primary, rows = {}, []
            for base in ("glm", "qwen"):
                name = arm+"_"+base
                values = [x for i, x in enumerate(net[name]) if (name, i) != missing]
                primary[base] = dict(directly_observed=dict(n=len(values), introduced=values.count(1),
                                                           repaired=values.count(-1)))
                rows.extend(dict(base=base, block=i, net=x) for i, x in reversed(list(enumerate(net[name])))
                            if (name, i) != missing)
            total, unknown = sum(r["net"] for r in rows), 32-len(rows)
            bounds = [100*(total+s*unknown)/32 for s in (-1, 1)]
            primary["all"] = dict(preregistered_net_pp=bounds, reachable_net_pp=bounds)
            results[arm], direct[arm] = dict(blocks=16, primary=primary), rows
        return net, paired_study.paired_inference(results, direct)

    def check_paired(self, net, output, ids):
        self.assertEqual(output["complete_four_way_blocks"], ids)
        rng = np.random.Generator(np.random.PCG64(20261223))
        index = rng.choice(ids, size=(20_000, len(ids)))
        profiles = {key: np.asarray(v)*100 for key, v in net.items()}
        for arm in ("plain", "sketch"):
            profiles[arm] = (profiles[arm+"_glm"]+profiles[arm+"_qwen"])/2
        profiles["sketch_minus_plain"] = profiles["sketch"] - profiles["plain"]
        for key, values in profiles.items():
            result = output["paired_descriptive"][key]
            self.assertAlmostEqual(result["net_pp"], values[ids].mean())
            limits = np.percentile(values[index].mean(1), [2.5, 97.5])
            np.testing.assert_allclose(result["percentile95_pp"], limits, atol=1e-12)

    def test_four_way_pairing_exact_tails_and_holm(self):
        net, output = self.four_groups()
        self.check_paired(net, output, list(range(16)))
        self.assertTrue(output["tests_enabled"])
        self.assertEqual(set(output["tests"]), set(net))
        # The third step inherits the second step's larger adjusted p-value.
        adjusted = dict(sketch_qwen=4*2/2**11, plain_qwen=3*2/2**7, plain_glm=3*2/2**7, sketch_glm=1.)
        for name, values in net.items():
            x, y = values.count(1), values.count(-1)
            p = min(1., 2*sum(comb(x+y, i) for i in range(min(x, y)+1))/2**(x+y))
            result = output["tests"][name]
            self.assertAlmostEqual(result["p_exact"], p)
            self.assertAlmostEqual(result["p_holm_four"], adjusted[name])
            self.assertEqual(result["reject_005"], adjusted[name] <= .05)

    def test_each_missing_group_disables_whole_family(self):
        for name in ("plain_glm", "plain_qwen", "sketch_glm", "sketch_qwen"):
            with self.subTest(missing=name):
                net, output = self.four_groups((name, 6))
                self.assertFalse(output["tests_enabled"])
                self.assertFalse(output["first_run_complete"])
                self.assertEqual(output["tests"], {})
                self.check_paired(net, output, [i for i in range(16) if i != 6])


if __name__ == "__main__":
    unittest.main()
