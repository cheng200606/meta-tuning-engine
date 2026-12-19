"""Independent scalar checks of the public Airline replay.

Use the upstream episode summary for baseline labels rather than the main
implementation's per-run vote files. Tests without the release use tiny inputs.
"""
import csv
from hashlib import sha256
from itertools import permutations, product
import io
import json
from pathlib import Path
import unittest
import zipfile

import numpy as np
import airline_replay as ar
import airline_sensitivity as stress


class TestAirline(unittest.TestCase):
    def test_equal_final_scores_use_prior_priority(self):
        one, two = np.array([5,2,1,8]), np.array([3,9,9,3])
        for order in permutations(range(4)):
            mask, winner = ar.choose(one,two,order)
            self.assertEqual(int(mask),9)
            self.assertEqual(int(winner), next(i for i in order if i in (0,3)))
            self.assertEqual(int(ar.choose(one,two,order,True)[1]),next(i for i in order if i in (1,3)))

    def test_extreme_laws_and_vote_gate(self):
        item = dict(native_success=False,native_reward=0.,llm_judge=dict(
            judge_llm='gpt-4.1-mini',temperature=.4,agreement=False,majority_success=True,
            calls=[dict(success=True),dict(success=False)]))
        self.assertEqual(ar.votes(item,False),(False,True,False))
        with self.assertRaises(ValueError):
            ar.votes(item,True)
        item['llm_judge']['majority_success']=False
        with self.assertRaises(ValueError):
            ar.votes(item,False)
        item['llm_judge']['calls'][1]['success']=None
        with self.assertRaises(ValueError):
            ar.votes(item,False)

    def test_each_task_enters_one_validation_fold(self):
        for folds in [ar.split(),stress.partition(0),stress.partition(255)]:
            for f in range(5):
                one,two,valid = ar.folds_for(folds,f)
                self.assertEqual([len(one),len(two),len(valid)],[20,20,10])
                self.assertEqual(sorted(one+two+valid),list(range(50)))
        self.assertEqual(len(ar.TRIPLES),6)
        for a,b,c in ar.TRIPLES:
            self.assertEqual(len({a,b,c}),3)

    def test_adversarial_coordinates_and_distinct_test_scores(self):
        v = np.zeros((2,4,3,50),dtype=np.int8)
        v[:,0,0,:] = 1
        v[:,1,1,:] = 1
        v[:,2,2,:] = 1
        x, held = ar.scores(dict(H=v,A=v,P=v,A_strict=v,P_strict=v))
        for k, (a,b,c) in enumerate(ar.TRIPLES):
            self.assertEqual(x['review'][0,k,:,0].argmax(),a)
            self.assertEqual(x['rerun'][0,k,c,0],0)
            self.assertEqual(held[0,k,:,0].argmax(),c)
        bad = [ar.split()]
        bad[0][0][0]=bad[0][1][0]
        with self.assertRaises(ValueError):
            stress.count_grid(x,held,bad)


def summary_rows():
    with zipfile.ZipFile(ar.DATA) as archive:
        with archive.open('data/analysis_out/episodes.csv') as f:
            scores = {(r['model'],int(r['condition'][1]),int(r['trial']),int(r['task_id'])):
                      (int(r['native_success']=='True'),int(r['judge_success']=='True'))
                      for r in csv.DictReader(io.TextIOWrapper(f,encoding='utf8')) if r['domain']=='airline'}
    if len(scores)!=1200:
        raise ValueError('Expected all 1200 unique summary rows')
    return scores


def scalar(scores, tag, priority, omit=None):
    tasks=sorted(range(50),key=lambda t:sha256((tag+str(t)).encode()).hexdigest())
    result={mode:dict.fromkeys(stress.FIELDS,0) for mode in ('staged','direct')}
    different=nonzero=0
    for f in range(5):
        def fold(i):
            return [t for t in tasks[(f+i)%5::5] if t!=omit]
        one,two,valid=fold(1)+fold(2),fold(3)+fold(4),fold(0)
        for model,(a,b,c) in product(('gpt-4.1','gpt-4.1-mini'),permutations((1,2,3))):
            choices,earnings={},{}
            for name in stress.FIELDS:
                axis = 0 if name in ('review','full_pair') else 1
                trials = [a,b] if name in ('rerun','full_pair') else [a]
                def best(candidates, ids):
                    def value(j):
                        return sum(scores[model,j,q,t][axis] for q in trials for t in ids)
                    return sorted(candidates,key=lambda j:(-value(j),priority.index(j)))
                pair=best(priority,one)[:2]
                for mode,j in [('staged',best(pair,two)[0]),('direct',best(priority,one+two)[0])]:
                    earned=sum(scores[model,j,c,t][0] for t in valid)
                    result[mode][name]+=earned
                    if mode=='staged':
                        choices[name],earnings[name]=j,earned
            different += choices['review']!=choices['rerun']
            nonzero += earnings['review']!=earnings['rerun']
    return result,different,nonzero


@unittest.skipUnless(ar.DATA.exists(),'Requires the pinned v9 release')
class TestObservedAirline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scores = summary_rows()
        cls.path = Path(__file__).resolve().parents[1]/'docs/paper'
        cls.primary = json.loads((cls.path/'airline.json').read_bytes())
        cls.grid = json.loads((cls.path/'airline-sensitivity.json').read_bytes())

    def test_summary_vs_per_record_votes(self):
        panel,meta = ar.load()
        self.assertEqual(self.primary['source'],meta)
        for (m,j,q,t),(h,a) in self.scores.items():
            i=ar.MODELS.index(m)
            self.assertEqual((panel['H'][i,j,q-1,t],panel['A'][i,j,q-1,t]),(h,a))

    def test_independent_all_main_orders(self):
        for order in permutations(range(4)):
            result,_,_=scalar(self.scores,'airline-v9-fold:',order)
            saved=self.primary['tie_orders'][''.join(map(str,order))]
            for mode in result:
                for key,expected in result[mode].items():
                    self.assertEqual(saved[mode]['successes'][key],expected)

    def test_scalar_grid_spots_and_deletion(self):
        for j,u in [(0,0),(17,6),(47,11),(128,14),(255,23)]:
            order=tuple(map(int,self.grid['priorities'][u]))
            result,d,n=scalar(self.scores,f'airline-v9-stress:{j}:',order)
            self.assertEqual(self.grid['values'][j][u],[*result['staged'].values(),d,n])
        for t in (0,21,49):
            result,_,_=scalar(self.scores,'airline-v9-fold:',(0,1,2,3),t)
            v=result['staged']
            self.assertAlmostEqual(100*(v['review']-v['rerun'])/588,
                    self.primary['sensitivity']['comparisons']['pooled']['leave_one_pp'][t])


if __name__=='__main__':
    unittest.main()
