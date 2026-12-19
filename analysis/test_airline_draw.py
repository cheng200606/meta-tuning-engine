"""Synthetic end-to-end checks. No real draw or labels are persisted."""
import csv
from pathlib import Path
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest.mock import patch
import random
from tempfile import TemporaryDirectory
import unittest

import airline_draw as d
from airline_followup import design


def toy():
    weights = dict(zip('abcdefghij',[2,-2,2,-2,1,1,-1,-1,-1,1]))
    plan = design(dict(unknown_by_magnitude={1:6,2:4},range_numerators=[-7,7],unknown_nonzero=10),100)
    return weights,plan,'fixture'


def fill(path, labels):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        wr = csv.writer(f)
        wr.writerow(['case','A1'])
        wr.writerows(labels)


class TestDraw(unittest.TestCase):
    def setUp(self):
        self.scratch = TemporaryDirectory(dir=d.HERE)
        self.addCleanup(self.scratch.cleanup)
        self.root = Path(self.scratch.name)/'batch'
        self.info = toy()

    def fake(self, scheme='positions', width='5'):
        r = d.draw(self.root,self.info,scheme,width,random.Random(11))
        self.assertEqual(r['status'],'unscored')
        return d.receipt(self.root,self.info,r['receipt'])

    def test_all_branches_and_single_census(self):
        for scheme in ['positions','census_first']:
            for width in ['0','1','5','10']:
                f = self.root/(scheme+width)
                r = d.draw(f,self.info,scheme,width,random.Random(22))
                m = d.receipt(f,self.info,r['receipt'])
                assigned = m['records'].values()
                for flag in [0,1]:
                    labels = {k:(int(v>0)^flag) for k,v in self.info[0].items() if k in assigned}
                    result = d.score(self.info,m,labels)
                    actual = 7 if flag==0 else -7
                    self.assertLessEqual(result['interval95_numerators'][0],actual)
                    self.assertGreaterEqual(result['interval95_numerators'][1],actual)
                    if width=='0':
                        self.assertEqual(result['interval95_pp'],[actual]*2)
                        self.assertEqual(result['assigned'],10)

    def test_two_readers_and_arbitration(self):
        saved = self.fake('positions','0')
        ids = list(saved['records'])
        fill(self.root/'one.csv',[(k,'na' if i==0 else 'no') for i,k in enumerate(ids)])
        fill(self.root/'two.csv',[(k,'yes' if i<2 else 'no') for i,k in enumerate(ids)])
        first = d.adjudicate(self.root,ids,True)
        self.assertEqual(first['disputed_or_na'],2)
        with self.assertRaises(ValueError):
            d.adjudicate(self.root,ids,True)
        fill(self.root/'third.csv',[(ids[0],'yes'),(ids[1],'na')])
        labels,n,hashes = d.adjudicate(self.root,saved['records'])
        status = d.score(self.info,saved,labels)
        self.assertEqual((len(hashes),n,status['unavailable']),(3,2,1))
        self.assertIsNone(status['interval95_pp'])
        self.assertEqual(status['status'],'incomplete_no_design_interval')
        fill(self.root/'third.csv',[(ids[0],'yes'),(ids[1],'no')])
        labels,_,_ = d.adjudicate(self.root,saved['records'])
        record=saved['records'][ids[0]]
        final = d.score(self.info,saved,labels)
        self.assertEqual(final['interval95_numerators'],[self.info[0][record]]*2)
        fill(self.root/'one.csv',[(k,'yes') for k in ids])
        with self.assertRaises(ValueError):
            d.adjudicate(self.root,saved['records'])

    def test_cli_on_toy_inputs(self):
        def invoke(*args):
            output = StringIO()
            with patch('sys.argv',['airline_draw.py',*args]), patch.object(d,'inputs',return_value=self.info), \
                    patch.object(d,'FOLDER',self.root.parent),redirect_stdout(output):
                d.main()
            return json.loads(output.getvalue())
        self.assertEqual(invoke('audit')['status'],'no_draw')
        self.assertFalse(self.root.exists())
        result = invoke('draw','batch','--scheme','census_first','--width','5')
        receipt = ['--receipt',result['receipt']]
        for sheet in ('one.csv','two.csv'):
            path = self.root/sheet
            with path.open(encoding='utf8') as src:
                ids = [r['case'] for r in csv.DictReader(src)]
            fill(path,[(k,'no') for k in ids])
        self.assertEqual(invoke('arbitrate','batch',*receipt)['disputed_or_na'],0)
        self.assertEqual(invoke('score','batch',*receipt)['status'],'complete_fixed_sample')
        with self.assertRaises(ValueError):
            invoke('score','../bad',*receipt)

    def test_fail_closed(self):
        m = self.fake()
        with self.assertRaises(FileExistsError):
            self.fake()
        with self.assertRaises(ValueError):
            d.receipt(self.root,self.info,'wrong')
        with self.assertRaises(ValueError):
            d.validate({**m,'positions':[0]*len(m['positions'])},self.info)
        with self.assertRaises(ValueError):
            d.validate({**m,'records':{}},self.info)
        with self.assertRaises(ValueError):
            d.score(self.info,m,{'uninvited':1})
        ids = list(m['records'])
        for vals in [[],[(ids[0],'yes')]*2,[(ids[0],'')],[('X','yes')],[(ids[0],'1')]]:
            fill(self.root/'one.csv',vals)
            with self.assertRaises(ValueError):
                d.sheet(self.root/'one.csv',ids)

    @unittest.skipUnless(d.ar.DATA.exists(),'Needs public data')
    def test_read_only_production_frame(self):
        w,r,_ = d.inputs()
        self.assertEqual(len(w),628)
        for scheme in ('positions','census_first'):
            must,rest = d.population(w,scheme)
            self.assertEqual(set(must+rest),set(w))
            self.assertFalse(set(must).intersection(rest))
            self.assertEqual(len(rest),r[scheme]['population'])


if __name__=='__main__':
    unittest.main()
