"""Synthetic decision regressions; no benchmark labels."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from decision import metric
from experiment import feasibility


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.request=dict(question='Which placement should we fund?',success_event='order',secondary_metric='returns',secondary_operator='<=',
                          secondary_limit_pct='8',objective='cost_per_outcome',as_of='2026-09-01')
        self.ds=[dict(ad_id='A',scope_id='S',delivery_id=key,spend_usd=50) for key in ['X','Y']]
        self.packet=dict(request=self.request,outcome_reports=[],secondary_reports=[])
        for i,(d,n,den) in enumerate(zip(self.ds,[1,9],[2,98])):
            common=dict(delivery_id=d['delivery_id'],reported_on='2026-08-20',settles_on=None)
            self.packet['outcome_reports'].append(dict(common,stage='outcome',event='order',count=n,
                                                       report_id=f'o{i}',measurement_definition='fulfilled'))
            self.packet['secondary_reports'].append(dict(common,metric='returns',numerator=1,denominator=den,
                                                         window_days=7,report_id=f's{i}'))

    def test_pool_counts_and_spend(self):
        row=metric(self.packet,self.ds)[0]
        self.assertEqual((row['primary']['value'],row['secondary']['value']),(10,2))
        self.assertTrue(row['secondary']['meets_limit'])

    def test_revision_replaces_old_count(self):
        old=deepcopy(self.packet['outcome_reports'][0])
        old.update(report_id='previous',reported_on='2026-08-19',count=2000)
        self.packet['outcome_reports'].append(old)
        self.assertEqual(metric(self.packet,self.ds)[0]['qualifying_outcomes'],10)

    def test_pending_is_unknown(self):
        self.packet['secondary_reports'][1]['settles_on']='2026-09-03'
        s=metric(self.packet,self.ds)[0]['secondary']
        self.assertEqual(s['status'],'pending')
        self.assertIsNone(s['meets_limit'])

    def test_review_window_mismatch_blocks_pooling(self):
        self.packet['secondary_reports'][1]['window_days']=14
        self.assertIsNone(metric(self.packet,self.ds)[0]['secondary']['value'])

    def test_test_price_preserves_rollout(self):
        self.request['question']='Allow $20 of media per arm plus a one-time $5 setup fee.'
        offer=feasibility(dict(request=self.request,ad_limits=[]),44)
        self.assertEqual(offer['estimated_cost_usd'],45)
        self.assertFalse(offer['fits_budget'])


if __name__=='__main__':
    unittest.main()
