import importlib.util
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
def load(path,name):
    s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load(Path(__file__).with_name('model.py'),'components')
old=load(ROOT/'experiments/waiting_contestability_twins_v01/model.py','old_waiting')
W=dict(schedule='late',alternative='safe',expiry=4,review_delay=0,access_cost=1,
       recipient_cash=1,eligibility_penalty=1,capacity=2,payer_cash=3,
       review_cost=0,maintenance=0,existing_access=0,wrong_info=0)

class ComponentTests(unittest.TestCase):
    def test_no_authority(self):
        self.assertEqual(m.simulate(W,m.BASE)['metrics']['can_request'],0)
    def test_existing_authority(self):
        r=m.simulate(W|{'existing_access':1},m.BASE)
        self.assertEqual(r['metrics']['target_time'],1)
    def test_self_fallback_when_payer_cannot_fund_both_fees(self):
        w=W|{'payer_cash':2,'review_cost':1}
        r=m.simulate(w,m.LEGACY)
        self.assertEqual(r['diagnostics']['after_setup_routes'],['self'])
        self.assertEqual(r['diagnostics']['fee_route_selected'],'self')
    def test_both_routes_payer_first(self):
        r=m.simulate(W,m.LEGACY)
        self.assertEqual(r['diagnostics']['after_setup_routes'],['self','payer'])
        self.assertEqual(r['diagnostics']['fee_route_selected'],'payer')
    def test_neither_route(self):
        r=m.simulate(W|{'recipient_cash':0,'payer_cash':2,'review_cost':1},m.LEGACY)
        self.assertEqual(r['diagnostics']['after_setup_routes'],[])
        self.assertEqual(r['metrics']['requested'],0)
    def test_setup_alone_removes_affordability(self):
        r=m.simulate(W|{'recipient_cash':0,'payer_cash':2,'review_cost':1},m.PACKAGE)
        self.assertEqual(r['diagnostics']['before_setup_routes'],['payer'])
        self.assertEqual(r['diagnostics']['after_setup_routes'],[])
    def test_simultaneous_fees(self):
        r=m.simulate(W|{'review_cost':1},m.PACKAGE)
        fees=[e['amount'] for e in r['events'] if e['kind'] in ('access','review_fee')]
        self.assertEqual(fees,[1,1]);self.assertIsNone(r['metrics']['target_time'])
    def test_eligibility_next_tick(self):
        r=m.simulate(W|{'existing_access':1,'schedule':'early','alternative':'unsafe','review_delay':2,'wrong_info':1},m.BASE)
        states={e['t']:e for e in r['events'] if e['kind']=='state'}
        self.assertFalse(states[3]['eligible']);self.assertTrue(states[4]['eligible'])
        self.assertIsNone(r['metrics']['target_time'])
    def test_expired_alternative(self):
        r=m.simulate(W|{'expiry':2,'review_delay':2,'wrong_info':1},m.PACKAGE)
        self.assertNotEqual(r['route'],'alternative')
    def test_wrong_guidance_not_truth(self):
        w=W|{'wrong_info':1,'review_delay':2}
        a=m.simulate(w,m.PACKAGE);b=m.simulate(w|{'alternative':'unsafe'},m.PACKAGE)
        self.assertEqual([e for e in a['events'] if e['t']<3],[e for e in b['events'] if e['t']<3])
    def test_shared_slot(self):
        r=m.simulate(W|{'capacity':1,'access_cost':0},m.PACKAGE)
        self.assertEqual(r['metrics']['target_time'],3)
    def test_unpaid_maintenance(self):
        r=m.simulate(W|{'payer_cash':2,'access_cost':0,'maintenance':1},m.PACKAGE)
        self.assertEqual(r['metrics']['target_time'],1)
        self.assertEqual(r['metrics']['unpaid'],1)
    def test_legacy_matches_on_engineering_cases(self):
        for w in (W,W|{'payer_cash':2},W|{'existing_access':1,'review_cost':1},W|{'wrong_info':1,'review_delay':2}):
            for new,prior in ((m.BASE,'B'),(m.PACKAGE,'E'),('label','N')):
                self.assertEqual(m.legacy_projection(m.simulate(w,new)),old.simulate(w,prior))
    def test_embedding_and_menu_not_conflated(self):
        w=W|{'recipient_cash':0}
        a=m.simulate(w,'r1_self_q0_c0','legacy_self');b=m.simulate(w,'r1_dual_q0_c0','legacy_self')
        self.assertNotEqual(a['metrics']['can_request'],b['metrics']['can_request'])
        self.assertEqual(m.embedding_projection(a),m.embedding_projection(b))
    def test_matrix_and_negative_control(self):
        self.assertEqual(len(list(m.worlds())),18432)
        self.assertEqual(len(m.contrasts()),63);self.assertEqual(len(m.PROFILES),25)
        self.assertEqual(m.simulate(W,m.BASE),m.simulate(W,'label'))
        m.evaluate('engineering',W)
    def test_strict_world(self):
        for w in (W|{'capacity':True},W|{'unknown':1},W|{'payer_cash':4}):
            with self.assertRaises(ValueError):m.simulate(w,m.BASE)

if __name__=='__main__':unittest.main()
