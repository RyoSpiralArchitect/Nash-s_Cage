import importlib.util
from pathlib import Path
import unittest
s=importlib.util.spec_from_file_location('access_model',Path(__file__).with_name('model.py'))
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
W={'B':10,'w':1,'D':7,'L':1,'q':1}

class AccessTests(unittest.TestCase):
    def test_hand_base_trace(self):
        r=m.simulate(W,'a0_base','primary')
        self.assertEqual(r['regular'],{'R0':1})
        self.assertEqual(r['cases']['T0'],dict(applied=True,review_start=2,review_end=2,decision='approve',delivery=3))
        self.assertEqual(r['metrics']['operating_spent'],3)
        self.assertEqual(r['staff_used'],{'base':3,'extra':0})
    def test_hand_ready_trace(self):
        r=m.simulate(W,'a0_ready','primary')
        self.assertEqual(r['cases']['T0']['review_end'],1)
        self.assertEqual(r['cases']['T0']['delivery'],2)
        self.assertEqual(r['metrics']['staffing_spent'],2)
    def test_nonpreemptive_full_reservation(self):
        r=m.simulate(W|{'w':2},'a0_base','primary')
        self.assertEqual(r['cases']['T0']['review_start'],2);self.assertEqual(r['cases']['T0']['review_end'],3)
        self.assertEqual(r['cases']['T0']['delivery'],4)
        state=next(e for e in r['events'] if e['kind']=='state' and e['t']==2)
        self.assertEqual(state['spent']['operating'],3)
    def test_delayed_capacity_never_early(self):
        r=m.simulate(W,'a1_delayed','primary')
        self.assertTrue(all(e['t']>=6 for e in r['events'] if e.get('worker')=='extra'))
        self.assertEqual(r['staff_available']['extra'],3)
        self.assertEqual(r['metrics']['staffing_spent'],2)
    def test_ringfenced_accounts_and_floor(self):
        for a in m.PROFILES:
            r=m.simulate(W|{'B':6,'w':2,'L':3},a,'primary')
            self.assertEqual(r['regular']['R0'],1)
            self.assertLessEqual(r['metrics']['operating_spent'],6)
            self.assertEqual(r['final_cash']['support']+r['metrics']['support_spent'],1)
            self.assertEqual(r['final_cash']['staffing']+r['metrics']['staffing_spent'],2)
    def test_no_truth_in_predecision_assignment(self):
        a=m.simulate(W|{'w':2},'a1_ready','primary');b=m.simulate(W|{'w':2,'q':3},'a1_ready','primary')
        self.assertEqual([e for e in a['events'] if e['t']<2],[e for e in b['events'] if e['t']<2])
        self.assertEqual(m.select_job([{'case':'T0','cost':1,'deadline':3},{'case':'T1','cost':1,'deadline':3}],1,'primary')['case'],'T0')
    def test_correct_denial_not_missingness(self):
        r=m.simulate(W,'a1_ready','primary')
        self.assertEqual(r['metrics']['denied'],3)
        self.assertTrue(all(r['cases'][f'T{i}']['delivery'] is None for i in (1,2,3)))
    def test_deadline_separate_from_censor(self):
        r=m.simulate(W|{'w':2,'D':3},'a0_base','primary')
        self.assertEqual(r['deadline_states']['approved_unserved'],1)
        self.assertEqual(r['final_states']['late'],1)
    def test_reverse_order_is_not_optimized(self):
        r=m.simulate(W|{'L':3},'a0_base','reverse')
        starts=[e['case'] for e in r['events'] if e['kind']=='start']
        self.assertEqual(starts[:3],['R2','R1','T0'])
    def test_matrix_negative_control(self):
        self.assertEqual(len(list(m.worlds())),48)
        for order in m.ORDERS:
            self.assertEqual(m.simulate(W,'label',order),m.simulate(W,m.BASE,order))
    def test_invalid_world(self):
        for w in (W|{'B':True},W|{'x':1},W|{'D':9}):
            with self.assertRaises(ValueError):m.simulate(w,m.BASE,'primary')

if __name__=='__main__':unittest.main()
