"""Disclosed engineering fixtures; no new-arm catalogue enumeration here."""
import importlib.util
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import PLAN, Ledger, case, worlds
import shared_setup as s
import delivery_reservation as r
import disagreement_continuity as c

SW = dict(H=2, wealth=3, liquidity='equal', D=2, capacity=1, coordination=0)
RW = dict(B=10, w=1, D=7, L=1, q=1, assistance=0, capacity='base')
CW = dict(B=6, F=4, funding_at=4, agreement_at=9, D=3, authorized=2, capacity=1, setup=0)


def qualify():
    path = Path(__file__).resolve().parents[1] / 'access_capacity_v01/model.py'
    spec = importlib.util.spec_from_file_location('preserved_access', path)
    old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
    n = 0
    for _, w in worlds('delivery_reservation'):
        for order in PLAN['orders']:
            a = r.simulate(w, '00', order)
            b = old.simulate({k: w[k] for k in old.AXES}, f"a{w['assistance']}_{w['capacity']}", order)
            for i, x in b['cases'].items():
                actual = {k: a['cases'][i][k] for k in ('applied', 'review_start', 'review_end', 'decision')}
                actual['delivery'] = a['cases'][i]['delivered']
                assert actual == x, (w, order, i)
            assert {i: a['cases'][i]['delivered'] for i in b['regular']} == b['regular']
            am = a['metrics']; bm = b['metrics']
            assert am['target_on_time'] == bm['target_on_time'] and am['target_late'] == bm['target_late']
            assert am['other_on_time'] == bm['other_on_time']
            assert am['review_units'] + am['service_units'] + am['floor_units'] == bm['operating_spent']
            assert a['final_accounts']['free'] == b['final_cash']['operating']
            for account in ('support', 'staffing'):
                assert a['final_accounts'][account] == b['final_cash'][account]
                assert am[account + '_units'] == bm[account + '_spent']
            for worker in ('base', 'extra'):
                assert sum(e['kind'] == 'work' and e.get('worker') == worker for e in a['events']) == b['staff_used'][worker]
            aw = [(e['t'], e['worker'], e['case'], e['phase']) for e in a['events'] if e['kind'] == 'work']
            bw = [(e['t'], e['worker'], e['case'], e['phase']) for e in b['events'] if e['kind'] == 'work']
            assert aw == bw
            n += 1
    return n


class Models(unittest.TestCase):
    def test_catalogue_arithmetic(self):
        self.assertEqual(sum(x['records'] for x in PLAN['studies'].values()), 35280)
        for name, spec in PLAN['studies'].items():
            self.assertEqual(sum(1 for _ in worlds(name)), spec['worlds'])

    def test_invalid_inputs(self):
        for model, w in ((s, SW), (r, RW), (c, CW)):
            for bad in (w | {'extra': 1}, w | {'D': True}):
                with self.assertRaises(ValueError): model.simulate(bad, '00', 'primary')
            with self.assertRaises(ValueError): model.simulate(w, 'BAD', 'primary')

    def test_label_control(self):
        for model, w in ((s, SW), (r, RW), (c, CW)):
            for order in PLAN['orders']:
                self.assertEqual(model.simulate(w, '00', order), model.simulate(w, 'label', order))

    def test_cash_rejects_overdraft(self):
        ledger = Ledger({'free': 1}, {'T0': case('target', 1)})
        with self.assertRaises(AssertionError): ledger.pay(0, 'free', 2, 'service', 'T0')
        with self.assertRaises(AssertionError): ledger.transfer(0, 'free', 'held', 2)

    def test_shared_fractional_cost_no_rounding(self):
        x = s.simulate(SW, '10', 'primary')
        self.assertEqual(x['unit'], 2)
        self.assertEqual(x['metrics']['setup_units'], 2)
        self.assertEqual(x['metrics']['target_on_time'], 2)
        self.assertEqual(x['metrics']['floor_met'], 2)

    def test_shared_all_payers_gate(self):
        w = SW | {'liquidity': 'first'}
        self.assertFalse(any(s.simulate(w, '10', 'primary')['diagnostics']['installed'].values()))
        self.assertTrue(all(s.simulate(w, '11', 'primary')['diagnostics']['installed'].values()))

    def test_shared_singleton_control(self):
        for profile, baseline in (('10', '00'), ('11', '01')):
            a = s.simulate(SW | {'H': 1}, profile, 'primary')
            b = s.simulate(SW | {'H': 1}, baseline, 'primary')
            self.assertEqual(a['metrics'], b['metrics']); self.assertEqual(a['cases'], b['cases'])

    def test_shared_pool_cost_incidence_visible(self):
        x = s.simulate(SW | {'liquidity': 'first'}, '11', 'primary')
        self.assertTrue(all(e['account'] == 'T0' for e in x['events'] if e['kind'] == 'pay' and e['purpose'] != 'floor'))

    def test_shared_coordination_paid_and_delayed(self):
        x = s.simulate(SW | {'coordination': 1}, '10', 'primary')
        self.assertEqual(x['metrics']['setup_units'], 4)
        self.assertEqual(x['cases']['T0']['delivered'], 2)
        self.assertEqual(x['cases']['T1']['delivered'], 3)

    def test_legacy_baseline_qualification(self):
        self.assertEqual(qualify(), 576)

    def test_reservation_hand_trace(self):
        x = r.simulate(RW, '11', 'primary')
        self.assertEqual(x['cases']['T0']['review_start'], 2)
        self.assertEqual(x['cases']['T0']['delivered'], 3)

    def test_reservation_deny_releases(self):
        x = r.simulate(RW | {'assistance': 1, 'capacity': 'ready'}, '11', 'primary')
        self.assertTrue(any(e['kind'] == 'unbook' and e['reason'] == 'deny' for e in x['events']))
        self.assertEqual(x['final_accounts'].get('hold:T1'), 0)
        self.assertIsNone(x['cases']['T1']['delivered'])

    def test_reservation_nonanticipation_prefix(self):
        w = RW | {'w': 2, 'assistance': 1, 'capacity': 'ready'}
        for p in PLAN['profiles']:
            a = r.simulate(w, p, 'primary'); b = r.simulate(w | {'q': 3}, p, 'primary')
            self.assertEqual([e for e in a['events'] if e['t'] < 2], [e for e in b['events'] if e['t'] < 2])

    def test_reservation_ordinary_slots(self):
        x = r.simulate(RW | {'L': 3, 'w': 2, 'assistance': 1, 'capacity': 'ready'}, '11', 'primary')
        self.assertEqual(x['cases']['R1']['delivered'], 2)
        self.assertEqual(x['cases']['R2']['delivered'], 3)

    def test_reservation_unsubmitted_in_denominator(self):
        x = r.simulate(RW | {'q': 3}, '11', 'primary')
        self.assertEqual(x['metrics']['target_unsubmitted'], 2)
        self.assertEqual(x['metrics']['target_on_time'] + x['metrics']['target_late'] + x['metrics']['target_unserved'], 3)

    def test_continuity_no_unauthorized_action(self):
        x = c.simulate(CW, '11', 'primary')
        self.assertIsNone(x['cases']['T2']['delivered']); self.assertIsNone(x['cases']['T3']['delivered'])
        self.assertEqual(x['metrics']['floor_met'], 1)

    def test_continuity_zero_authority_control(self):
        w = CW | {'authorized': 0}
        self.assertEqual(c.simulate(w, '10', 'primary')['metrics'], c.simulate(w, '00', 'primary')['metrics'])

    def test_continuity_immediate_agreement_control(self):
        w = CW | {'agreement_at': 1}
        self.assertEqual(c.simulate(w, '10', 'primary')['cases'], c.simulate(w, '00', 'primary')['cases'])

    def test_continuity_future_money_not_spendable(self):
        x = c.simulate(CW | {'F': 0, 'funding_at': 9}, '11', 'primary')
        self.assertEqual(x['metrics']['target_on_time'], 0)
        self.assertEqual(x['metrics']['unreleased_units'], 6)

    def test_continuity_unaffordable_split_preserves_old_route(self):
        w = CW | {'F': 0, 'setup': 1, 'agreement_at': 4}
        a = c.simulate(w, '10', 'primary'); b = c.simulate(w, '00', 'primary')
        self.assertFalse(a['diagnostics']['split_implemented'])
        self.assertEqual(a['events'], b['events'])

    def test_continuity_idle_reserve_retained(self):
        x = c.simulate(CW | {'funding_at': 9}, '01', 'primary')
        self.assertEqual(x['metrics']['held_units'], 2)
        self.assertEqual(x['metrics']['target_on_time'], 0)


if __name__ == '__main__':
    unittest.main()
