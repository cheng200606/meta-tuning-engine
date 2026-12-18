"""Small independently enumerable examples for the archived Telecom replay."""
from fractions import Fraction
from itertools import product, combinations, permutations
import unittest
import numpy as np

from telecom_replay import audit, counts, decision, evaluate, replay, split_tasks
from telecom_size import uniform_leader, selection_profile, size_effect
from telecom_components import RULES, failures, requirement_names, compare


class TelecomTests(unittest.TestCase):
    def test_omitted_requirement_and_multiple_failures(self):
        spec = dict(reward_basis=['ENV_ASSERTION','ACTION'],
                    env_assertions=[{'func_name':'primary'},{'func_name':RULES[1]}],
                    actions=[{'name': RULES[-1]}])
        self.assertEqual(requirement_names(spec),(RULES[1],RULES[-1]))
        for a,b in product((0,1),repeat=2):
            row = dict(reward_info=dict(env_assertions=[None,dict(env_assertion=spec['env_assertions'][1],met=a)],
                                        action_checks=[dict(action=spec['actions'][0],action_match=b)]))
            bad=failures(row,spec,1,a*b)
            self.assertEqual(int(a*b or bad==(RULES[1],)),b)
            self.assertEqual(int(a*b or bad==(RULES[-1],)),a)
            self.assertEqual(failures(row,spec,0,0),())
        with self.assertRaisesRegex(ValueError,'Unrecognized'):
            requirement_names({**spec,'actions':[{'name':'unexpected'}]})

    def test_component_replay_matches_original_trial_analysis(self):
        tasks = ['['+d+']'+str(i) for d in ('mms_issue','mobile_data_issue','service_issue') for i in range(5)]
        x = np.random.default_rng(41).integers(0,2,size=(15,2,2,4,2))
        x[...,1] &= x[...,0]
        for pref in (0,1):
            original = replay(tasks,np.ones(15),x,preference=pref)
            result = compare(tasks,x[...,0],x[...,1],pref)
            for key,method in zip(('full_once','ablated_once','ablated_twice','full_twice'),
                                  ('review','primary','rerun','full_pair'),strict=True):
                self.assertEqual(original['methods'][method],result['methods'][key])
            self.assertEqual(result['review_minus_rerun_pp'],original['review_minus_rerun_pp'])

    def test_complete_adjudication_or_failure(self):
        check = dict(func_name='assert_can_send_mms')
        criteria = dict(reward_basis=['ENV_ASSERTION','ACTION'], env_assertions=[check],actions=['confirm'])
        record = dict(reward_basis=criteria['reward_basis'],reward=0,
                      reward_breakdown={'ENV_ASSERTION':1,'ACTION':0},
                      env_assertions=[dict(env_assertion=check,met=True,reward=1)],
                      action_checks=[dict(action='confirm',action_match=False,action_reward=0)])
        row = dict(task_id='[mms_issue]x',termination_reason='user_stop',reward_info=record)
        self.assertEqual(evaluate(row,criteria),(1,0,1))
        for fault in (dict(reward=1),dict(reward_breakdown={'ENV_ASSERTION':1}),
                      dict(action_checks=[dict(action='ignored',action_match=False,action_reward=0)])):
            with self.assertRaises(ValueError):
                evaluate(dict(row,reward_info={**record,**fault}),criteria)
        capped=dict(row,termination_reason='max_steps',reward_info=dict(reward=0,reward_breakdown={},env_assertions=None))
        self.assertEqual(evaluate(capped,criteria),(0,0,1))
        with self.assertRaises(ValueError):
            evaluate(dict(capped,termination_reason='infra_error'),criteria)

    def test_one_sided_queries_against_all_completions(self):
        for cells in product((0,1,2), repeat=4):
            raw = np.array(cells).reshape(2,2)
            initial=(raw>0).astype(int)
            eligible=[tuple(p) for p in np.argwhere(initial)]
            truth=(raw==2).astype(int)
            for kind,prefer in product(('directed','random'),(0,1)):
                winner, trace=audit(kind,np.ones(2),initial,lambda i,j:truth[i,j],eligible,prefer)
                self.assertEqual(len(trace),len(set(trace)))
                for bits in product((0,1),repeat=len(eligible)):
                    world=np.zeros((2,2),int)
                    for pair,x in zip(eligible,bits):
                        world[pair]=x
                    if all(truth[coord]==world[coord] for coord in trace):
                        self.assertEqual(decision(world.sum(axis=0),prefer),winner)

    def test_leader_expectation_by_every_column_order(self):
        # Three columns, each with two hidden verdicts. All within-column permutations.
        for known in [(0,0,0),(2,0,1),(1,3,0)]:
            for bits in product((0,1),repeat=6):
                groups=[bits[n:n+2] for n in (0,2,4)]
                total=0
                for order in product(*(list(permutations(g)) for g in groups)):
                    low=list(known)
                    hi=[x+2 for x in known]
                    for i in range(7):
                        lead=max(range(3),key=lambda j:(hi[j],-j))
                        if all((low[lead],-lead)>(hi[j],-j) for j in range(3) if j!=lead):
                            total+=i
                            break
                        spent=2-(hi[lead]-low[lead])
                        outcome=order[lead][spent]
                        low[lead]+=outcome
                        hi[lead]-=1-outcome
                    else:
                        self.fail('No certificate')
                self.assertEqual(uniform_leader(known,groups),Fraction(total,8))

    def test_size_profile_by_subsets(self):
        for gaps in product((-2,-1,0,1,2),repeat=4):
            direct=selection_profile(gaps)
            for n in range(5):
                actual=[sum(score) for score in combinations(gaps,n)]
                for pref in range(2):
                    self.assertEqual(direct[pref][n],Fraction(sum(x+pref>0 for x in actual),len(actual)))

    def test_replay_crossfit_and_pairing(self):
        names=['['+d+']'+str(i) for d in ('mms_issue','mobile_data_issue','service_issue') for i in range(5)]
        x=np.random.default_rng(81).integers(0,2,size=(15,2,2,4,2))
        x[...,1] &= x[...,0]
        for five in (True,False):
            groups=split_tasks(names,five)
            self.assertEqual(sorted(t for _,ts in groups.values() for t in ts),list(range(15)))
            for fit,hold in groups.values():
                self.assertFalse(set(fit)&set(hold))
        cells=counts(x)
        self.assertEqual(cells['records'],240)
        self.assertEqual(cells['pairs'],360)
        for j,key in enumerate(('original','workflow')):
            r=replay(names,np.ones(15),x,j)
            full=size_effect(names,x)[key][-1]
            self.assertEqual(r['decisions'],72)
            for name in ('primary','review','rerun','full_pair'):
                self.assertEqual(r['methods'][name]['success_pct'],full[name])
