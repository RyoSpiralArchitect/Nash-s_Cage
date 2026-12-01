"""Small fixtures and negative tests of the independent auditor."""
import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import run
from common import PLAN
from test_models import SW, RW, CW
import shared_setup as s
import delivery_reservation as r
import disagreement_continuity as c


class AuditTests(unittest.TestCase):
    def test_small_fixture_ledger_and_summary(self):
        for name, model, world in (('shared_setup', s, SW), ('delivery_reservation', r, RW | {'assistance': 1, 'capacity': 'ready'}), ('disagreement_continuity', c, CW)):
            summary = run.fresh_summary(name); other = copy.deepcopy(summary)
            for order in PLAN['orders']:
                arms = {p: model.simulate(world, p, order) for p in PLAN['profiles']}
                for p, result in arms.items(): audit.audit_result(name, world, p, order, result)
                run.aggregate(summary, 'fixture', order, arms)
                audit.recount_group(other, PLAN, 'fixture', order, arms)
            self.assertEqual(summary, other)

    def test_corrupted_metrics_rejected(self):
        x = c.simulate(CW, '11', 'primary'); x['metrics']['target_on_time'] += 1
        with self.assertRaises(AssertionError): audit.audit_result('disagreement_continuity', CW, '11', 'primary', x)

    def test_deleted_payment_rejected(self):
        x = c.simulate(CW, '11', 'primary')
        x['events'] = [e for e in x['events'] if not (e['kind'] == 'pay' and e['purpose'] == 'service')]
        with self.assertRaises(AssertionError): audit.audit_result('disagreement_continuity', CW, '11', 'primary', x)

    def test_double_work_rejected(self):
        x = r.simulate(RW, '11', 'primary')
        i = next(i for i, e in enumerate(x['events']) if e['kind'] == 'work')
        x['events'].insert(i, dict(x['events'][i]))
        with self.assertRaises(AssertionError): audit.audit_result('delivery_reservation', RW, '11', 'primary', x)

    def test_ledger_conservation_tamper_rejected(self):
        x = s.simulate(SW, '11', 'primary'); x['final_accounts']['T0'] += 1
        with self.assertRaises(AssertionError): audit.audit_result('shared_setup', SW, '11', 'primary', x)


if __name__ == '__main__':
    unittest.main()
