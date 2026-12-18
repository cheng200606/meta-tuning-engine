"""No API, no task contents. Verify the development ordering and split metadata."""
from collections import Counter
from itertools import permutations, product
from unittest import TestCase
import json

from plan_retail_panel import SPLIT, build, canonical, checksum


class RetailPanelTests(TestCase):
    def setUp(self):
        self.split = json.loads(SPLIT.read_bytes())
        self.design = build(self.split)

    def test_coverage_and_separation(self):
        p = self.design
        self.assertEqual(p['status'], 'planned_only')
        self.assertFalse(p['live_execution'])
        self.assertEqual(p['observed_trajectories'], 0)
        ids = [t['task_id'] for t in self.split['development']]
        coordinates = list(product(ids, p['replicates'], p['configurations'], p['models']))
        slots = [(w['task_id'], w['replicate_id'], c, b) for w in p['windows']
                 for c in w['configuration_order'] for b in w['base_order']]
        self.assertCountEqual(slots, coordinates)
        self.assertEqual(len(slots), 576)
        self.assertEqual(checksum(canonical(slots)), p['order_sha256'])
        self.assertEqual([w['window'] for w in p['windows']], list(range(1, 49)))
        a,b = p['selection_task_halves']
        self.assertEqual([len(a), len(b)], [6,6])
        self.assertCountEqual(a+b, ids)
        for half in (a,b):
            self.assertEqual(len({t['stratum'] for t in self.split['development'] if t['task_id'] in half}), 6)

    def test_balance_within_each_six_tasks_and_by_task(self):
        p = self.design
        for i in range(0,48,6):
            batch = p['windows'][i:i+6]
            self.assertEqual(len({w['replicate_id'] for w in batch}),1)
            self.assertEqual(Counter(w['base_order'][0] for w in batch), {b:3 for b in p['models']})
            orders = [w['configuration_order'] for w in batch]
            for col in zip(*orders, strict=True):
                self.assertCountEqual(col, p['configurations'])
            neighbors = [pair for row in orders for pair in zip(row,row[1:])]
            self.assertCountEqual(neighbors, permutations(p['configurations'],2))
        for t in self.split['development']:
            self.assertEqual(Counter(w['base_order'][0] for w in p['windows'] if w['task_id']==t['task_id']),
                             {b:2 for b in p['models']})

    def test_reject_metadata_overlap_and_duplicate_tasks(self):
        for key in ('family','task_id'):
            split = json.loads(SPLIT.read_bytes())
            split['development'][0][key] = split['held_out'][0][key]
            with self.assertRaisesRegex(ValueError, 'leaking'):
                build(split)
        self.split['development'][0] = self.split['development'][1]
        with self.assertRaises(ValueError):
            build(self.split)
