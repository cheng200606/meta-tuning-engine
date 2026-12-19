"""Independent finite checks for the human-validation supplement."""
from collections import Counter
import csv
from fractions import Fraction as F
import io
from itertools import combinations, product
import json
from pathlib import Path
import unittest
from zipfile import ZipFile

import airline_human as ah
from airline_replay import consistent_groups


ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / 'analysis/out/airline-public/artifact_v9.zip'


class FiniteLabels(unittest.TestCase):
    def test_shared_and_cancelled_members(self):
        left, right = Counter('aabccde'), Counter('abbcfde')
        h = {k: int(k in 'abe') for k in 'abcdef'}
        a1 = {'b': 0, 'd': 1}
        r = ah.audit(left, right, h, a1, {'group': list(h)})
        self.assertEqual((r['union'], r['cancelled'], r['nonzero']), (6, 2, 4))
        self.assertEqual((r['sampled_union'], r['sampled_nonzero']), (2, 1))
        self.assertEqual(r['bounds']['range_numerators'], [-1, 2])
        tie = ah.audit(left, left, h, a1, {'group': list(h)})
        self.assertEqual(tie['bounds']['range_pp'], [0, 0])
        self.assertIsNone(tie['bounds']['first_feasible']['positive'])
        self.assertIsNone(tie['bounds']['first_feasible']['negative'])

    def test_budget_and_width_by_enumeration(self):
        # Each 'letter' has one unknown bit regardless of multiplicity.
        arms = ('aaabbcddef', 'bcceefgggg')
        pool = sorted(set(''.join(arms)))
        known = {'b': 1, 'c': 0}
        unknown = sorted(set(pool) - known.keys())
        den = len(arms[0])
        worlds = []
        for bits in product((0, 1), repeat=len(unknown)):
            assignment = {**known, **dict(zip(unknown, bits))}
            x, y = (sum(assignment[k] for k in arm) for arm in arms)
            worlds.append((assignment, x - y))
        for h, centre in worlds:
            r = ah.audit(*map(Counter, arms), h, known, {'all':pool})['bounds']
            dist = [(sum(h[k] != v[k] for k in unknown), gap) for v, gap in worlds]
            self.assertEqual(r['mixed_numerator'], centre)
            for row in r['error_limits']:
                scores = [x for e, x in dist if e <= row['at_most']]
                self.assertEqual([row['low'], row['high']], [min(scores), max(scores)])
            for name, op in [('positive',lambda x:x>0), ('negative',lambda x:x<0),
                             ('plus_5pp',lambda x:100*x>=5*den), ('minus_5pp',lambda x:100*x<=-5*den)]:
                self.assertEqual(r['first_feasible'][name], min((i for i,x in dist if op(x)),default=None))
        for p, minimum in r['minimum_new_for_width_pp'].items():
            def worst_case(subset):
                bucket = {}
                for assignment, gap in worlds:
                    bucket.setdefault(tuple(assignment[k] for k in subset), []).append(gap)
                return max(max(row) - min(row) for row in bucket.values())
            brute = min(size for size in range(len(unknown)+1) for sub in combinations(unknown, size)
                        if 100*worst_case(sub) <= int(p)*den)
            self.assertEqual(minimum, brute)

    def test_all_stratified_draws(self):
        # A singleton sample, a census and a stratum with zero-weight units.
        groups = {'one':'abc', 'two':'defg', 'all':'h'}
        w = {'a':2, 'b':-2, 'c':1, 'd':-1, 'e':-2, 'h':2}
        h = {k:int(k in 'acdh') for k in 'abcdefgh'}
        for bits in product((0,1), repeat=6):
            labels = dict(zip(w, bits), f=1, g=0)
            target = sum(v*labels[k] for k,v in w.items())
            results = [ah.design(w, h, {k:labels[k] for k in x+y+('h',)}, groups, 5, [-5,5])
                       for x in combinations('abc',1) for y in combinations('defg',2)]
            for name in ('direct','difference'):
                scores = [F(v[name]['estimated_total']) for v in results]
                self.assertEqual(sum(scores)/len(scores), target)
                variance = sum((x-target)**2 for x in scores)/len(scores)
                self.assertLessEqual(variance, F(results[0]['upper_variance_total']))

    def test_grouped_public_match_with_ambiguous_labels(self):
        ids = {'x':['a','b']}
        self.assertEqual(consistent_groups(ids,{'x':[0,0]}),{'a':0,'b':0})
        for obs in ({'x':[0,1]},{'x':[1]},{'y':[1,1]}):
            with self.assertRaises(ValueError):
                consistent_groups(ids,obs)

    def test_invalid_inputs_and_census(self):
        a, b, h = Counter('a'), Counter('b'), {'a': 0, 'b': 1}
        for lhs, vals, design in [(Counter('aa'), h, {'s':'ab'}),
                                   (a, {'a':2}, {'s':'ab'}), (a, {'a':1}, {'s':'a','t':'b'}),
                                   (a, h, {'s':'ab','t':'a'})]:
            with self.assertRaises(ValueError):
                ah.audit(lhs,b,h,vals,design)
        r = ah.audit(a,b,h,{'a':1,'b':0},{'s':'a','t':'b'})
        self.assertEqual(r['design']['direct']['intersected_95_pp'],[100,100])
        self.assertEqual(r['design']['conservative_radius_pp'],0)


@unittest.skipUnless(ZIP.exists(), 'Needs the pinned public airline archive')
class IndependentArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=json.loads((ROOT / 'docs/paper/airline.json').read_bytes())
        with ZipFile(ZIP) as z:
            def read(file):
                return list(csv.DictReader(io.StringIO(z.read(file+'.csv').decode('utf-8-sig'))))
            frame = read('data/analysis_out/episodes')
            candidates = read('data/analysis_out/annotation_candidates')
            truth = {q['episode_id']:q['A1_task_correctness'] for q in read('annotation/ground_truth_final')}
            public = [r for r in read('data/analysis_out/rq3_joined') if r['domain']=='airline']
        cls.rows = [r for r in frame if r['domain']=='airline']
        cls.labels = {}
        # Even without any judge flags, the weaker groups below identify A1.
        for q in candidates:
            if q['domain']!='airline':
                continue
            matches = [truth[r['episode_id']] for r in public
                       if r['task_key']=='airline::'+q['task_id'] and
                       all(q[k]==r[k] for k in ('model','condition','boundary_label'))]
            if len(set(matches)) != 1:
                raise ValueError('Task group does not determine A1')
            key = (q['model'],q['condition'],int(q['trial']),int(q['task_id']))
            cls.labels[key] = (int(matches[0]=='yes'),F(int(q['stratum_population']),int(q['stratum_sampled'])),q)

    def test_scalar_from_source_records(self):
        self.assertEqual(len(self.labels),60)
        data = self.source
        s = data['staged']['selections']
        held = {task:f for f, tasks in enumerate(data['folds']) for task in tasks}
        for name, expected in [('all', data['human_validation']['pooled']),
                               *data['human_validation']['by_model'].items()]:
            a = b = lo = hi = mixed = direct = correction = seen = disagreements = 0
            signs = Counter()
            for r in self.rows:
                if name != 'all' and name != r['model']:
                    continue
                i = data['models'].index(r['model'])
                c, t = int(r['trial']), int(r['task_id'])
                key = (r['model'], r['condition'], c, t)
                native = int(r['native_success']=='True')
                j = int(r['condition'][-1])
                def count(method):
                    return sum(1 for pos, (_, _, test) in enumerate(data['trials_abc'])
                               if test == c and s[method][held[t]][i][pos] == j)
                left, right = count('review'), count('rerun')
                a += left*native
                b += right*native
                w = left-right
                if not w:
                    continue
                signs[str(w)] += 1
                if key in self.labels:
                    val, scale, _ = self.labels[key]
                    seen += 1
                    disagreements += int(val != native)
                    direct += scale * val*w
                    correction += scale * (val-native)*w
                    lo += val*w
                    hi += val*w
                    mixed += val*w
                else:
                    lo += min(0, w)
                    hi += max(0, w)
                    mixed += native*w
            self.assertEqual([a,b],expected['native_counts'])
            self.assertEqual(signs,expected['coefficients'])
            self.assertEqual([seen,disagreements],[expected['sampled_nonzero'],expected['discordant_nonzero']])
            self.assertEqual([lo,hi],expected['bounds']['range_numerators'])
            self.assertEqual(mixed,expected['bounds']['mixed_numerator'])
            self.assertEqual(direct,F(expected['design']['direct']['estimated_total']))
            self.assertEqual(a-b+correction,F(expected['design']['difference']['estimated_total']))

    def test_inconsistent_stratum_rejected(self):
        ann = {q['run_id']+'@'+q['model']:(q,val) for val,_,q in self.labels.values()}
        ah.frame(self.rows,ann)
        key = next(iter(ann))
        for k, value in [('stratum','bad'), ('sampling_weight','1.0'), ('stratum_sampled','0'),
                         ('stratum_population','0')]:
            bad = {**ann, key:({**ann[key][0], k:value},ann[key][1])}
            with self.assertRaises(ValueError):
                ah.frame(self.rows,bad)


if __name__ == '__main__':
    unittest.main()
