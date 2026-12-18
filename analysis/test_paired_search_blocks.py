"""Synthetic coordinates only. No dataset access."""
from copy import deepcopy
from itertools import product
import math
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from paired_search_blocks import PRIMARY, RANDOM, EXTRA, analyze, agreement_bound, binomial_interval


TASKS = [dict(task_id='t'+str(i),family='f'+str(i//2)) for i in range(3)]


def arm(status, config):
    return dict(status=status,config_id=config,spent=10)


def design():
    cells = []
    for j in range(2):
        methods = {PRIMARY:arm('certified','a'), RANDOM:arm('certified','a') if j else arm('exhausted',None),
                   EXTRA:arm('selected','a' if j else 'b')}
        cells.append(dict(block_id=f'run{j}',bases={'base':dict(input_sha256=str(j)*64,cap=10,methods=methods)}))
    return dict(blocks=cells,seeds=[7],budget_unit='test_units',fallback_by_base={'base':'b'})


def rows():
    return [dict(base='base',seed=7,config_id=c,task_id=t['task_id'],success=bool(bit))
            for c,bits in [('a',[1,1,0]),('b',[0,0,1])] for t,bit in zip(TASKS,bits,strict=True)]


class CrossedTests(TestCase):
    def test_zero_observed_disagreement_does_not_prove_equivalence(self):
        d = design()
        d['blocks'][0]['bases']['base']['methods'][EXTRA] = arm('selected','a')
        row = analyze(TASKS,d,rows(),samples=32)['primary_success']
        self.assertEqual(row['crossed_percentile_97_5_pp'],[0.,0.])
        self.assertGreater(row['agreement_bound']['interval_pp'][1],90)
        choices = {('b',PRIMARY):'a',('b',EXTRA):'a'}
        for n in (24,106,107):
            bound = agreement_bound([choices]*n,['b'],[1,2],[0,0])
            self.assertAlmostEqual(bound['interval_pp'][1],100*(1-(.025/6)**(1/n)))
            self.assertEqual(bound['interval_pp'][1]<5,n>=107)

    def test_frequency_cancellation_tightens_the_evaluation_component(self):
        selected = [{('b',PRIMARY):x,('b',EXTRA):y} for x,y in [('a','b'),('b','a')]]*100
        bound = agreement_bound(selected, ['b'], [2,1], [0,0])
        self.assertEqual(bound['mean_conditional_frequency_tv'],0)
        self.assertAlmostEqual(bound['conditional_radius'],math.sqrt(2*math.log(240)/200))
        self.assertTrue(bound['interval_pp'][0]<0<bound['interval_pp'][1])

    def test_binomial_inversion_by_direct_enumeration(self):
        for n in (1,2,7,14,25):
            for r in range(n+1):
                a,b = binomial_interval(r,n,.025/3)
                self.assertTrue(0<=a<=r/n<=b<=1)
                if r:
                    self.assertAlmostEqual(sum(math.comb(n,k)*a**k*(1-a)**(n-k) for k in range(r,n+1)),.025/6)
                if r<n:
                    self.assertAlmostEqual(sum(math.comb(n,k)*b**k*(1-b)**(n-k) for k in range(r+1)),.025/6)

    def test_shared_evaluations_and_paired_reuse(self):
        report = analyze(TASKS,design(),rows())
        self.assertEqual(report['planned_unique_evaluations'],6)
        self.assertEqual(report['primary_certification']['difference_pp'],50)
        self.assertEqual(report['primary_certification']['block_percentile_97_5_pp'],[0,100])
        self.assertAlmostEqual(report['primary_success']['difference_pp'],100/6)
        self.assertEqual(report['secondary_success']['control'],RANDOM)
        self.assertEqual(report, analyze(TASKS,design(),rows()[::-1]))

    def test_crossed_draws_keep_unequal_family_sizes(self):
        # Exhaust all 16 draws, with an independent direct expansion denominator.
        w,v,expected = [],[],[]
        for i,j,f,g in product((0,1),repeat=4):
            pair = [i,j]
            family = [f,g]
            w.append([pair.count(0),pair.count(1)])
            v.append([family.count(0),family.count(1)])
            expanded = [d if b==0 else 0 for b in pair for t in family for d in ([1,1] if t==0 else [-1])]
            expected.append(100*sum(expanded)/len(expanded))
        with patch('paired_search_blocks.crossed_weights',return_value=[
                (np.array(w),np.array(v),2*(np.array(v)@np.array([2,1]))) ]):
            report = analyze(TASKS,design(),rows(),samples=16)
        self.assertEqual(report['primary_success']['crossed_percentile_97_5_pp'],
                         np.quantile(expected,[.0125,.9875]).tolist())

    def test_missing_shared_bits_cancel_before_bounds(self):
        d = design()
        m = d['blocks'][1]['bases']['base']['methods']
        m[PRIMARY]=m[RANDOM]=arm('certified','b')
        m[EXTRA]=arm('selected','a')
        result = analyze(TASKS,d,[])
        self.assertEqual(len(result['missing']),6)
        self.assertEqual(result['primary_success']['full_grid_bounds_pp'],[0.,0.])
        # Bootstrap weights change the cancellation, so we cannot resample this contrast.
        self.assertIsNone(result['primary_success']['crossed_percentile_97_5_pp'])
        self.assertEqual(result['primary_success']['unidentified_terms_before_cancellation'],12)

    def test_extreme_missing_values_attain_reported_bounds(self):
        data = rows()
        data[1].update(success=None,issue='judge_error')
        data[4].update(success=None,issue='infra_error')
        report = analyze(TASKS,design(),data,samples=2)
        self.assertEqual(len(report['unavailable']),2)
        self.assertIsNone(report['primary_success']['difference_pp'])
        values = []
        for a,b in product((True,False),repeat=2):
            complete = deepcopy(data)
            complete[1].update(success=a,issue=None)
            complete[4].update(success=b,issue=None)
            values.append(analyze(TASKS,design(),complete,samples=2)['primary_success']['difference_pp'])
        self.assertEqual(report['primary_success']['full_grid_bounds_pp'],[min(values),max(values)])

    def test_two_bases_and_replicates_are_averaged_not_counted_as_tasks(self):
        d = design()
        d['seeds'].append(8)
        d['fallback_by_base']['other']='b'
        for i,b in enumerate(d['blocks']):
            other = deepcopy(b['bases']['base'])
            other['input_sha256']=str(i+2)*64
            b['bases']['other']=other
        data = [dict(r,base=base,seed=s,success=r['success'] if base=='base' and s==7 else False)
                for r,base,s in product(rows(),d['fallback_by_base'],d['seeds'])]
        report = analyze(TASKS,d,data,samples=4)
        self.assertEqual(report['planned_unique_evaluations'],24)
        self.assertAlmostEqual(report['primary_success']['difference_pp'],100/24)
        self.assertEqual(report['families'],2)
        self.assertEqual(report['primary_certification']['difference_pp'],50)

    def test_invalid_and_unreplicated_designs(self):
        d = design()
        d['blocks'].pop()
        result = analyze(TASKS,d,rows(),samples=4)
        self.assertIsNone(result['primary_certification']['block_percentile_97_5_pp'])
        self.assertIsNone(result['primary_success']['crossed_percentile_97_5_pp'])
        with self.assertRaisesRegex(ValueError,'Duplicate or unexpected'):
            analyze(TASKS,d,rows()+rows())
        d = design()
        d['blocks'][1]['bases']['base']['methods'][RANDOM]['config_id']='b'
        with self.assertRaisesRegex(ValueError,'Conflicting'):
            analyze(TASKS,d,rows())
        d = design()
        d['blocks'][1]['bases']['base']['input_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'search input'):
            analyze(TASKS,d,rows())
        d = design()
        d['blocks'][0]['bases']['base']['methods'][RANDOM]['config_id']='b'
        with self.assertRaisesRegex(ValueError,'Unresolved'):
            analyze(TASKS,d,rows())
