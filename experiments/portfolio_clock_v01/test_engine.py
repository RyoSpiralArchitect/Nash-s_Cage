"""Engineering checks using constructed rosters only; no empirical evaluation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from engine import authority, eligible, simulate

BASE = dict(shared=False, split=False, rebook=False, liquidity=8, slots=4, reverse=False)

def replay(rows, **change):
    return simulate(rows, **(BASE | change), trace=True)


class EngineTest(unittest.TestCase):
    def test_explicit_floor_in_empty_world(self):
        result, d = replay([])
        self.assertEqual(result, {})
        self.assertEqual((d['floor_services'], d['spent_floor'], d['used_slots']), (61, 61, 61))
        self.assertEqual((d['free_cash'], d['supplied_cash']), (427, 488))

    def test_hand_baseline_gate_and_deadline(self):
        result, d = replay([('E', 1, 'one')])
        self.assertTrue(eligible('E') and authority('E'))
        self.assertEqual(result, {'E': 6})  # synthetic deadline 5
        self.assertIn((4, 'review_book', 'E', 1, 6), d['events'])
        self.assertIn((5, 'approved', 'E'), d['events'])
        self.assertEqual(replay([('E', 1, 'one')], split=True)[0]['E'], 3)
        self.assertFalse(authority('A'))
        self.assertEqual(replay([('A', 1, 'one')], split=True)[0]['A'], 6)

    def test_setup_reused_per_group_at_review_week(self):
        rows = [(i, 0, 'one') for i in 'ABC']
        fixed = replay(rows)[1]; shared = replay(rows, shared=True)[1]
        self.assertEqual((fixed['spent_setup'], shared['spent_setup']), (3, 1))
        self.assertEqual((fixed['reviews'], shared['reviews']), (3, 3))
        self.assertEqual(shared['weekly'][0], (0, 3, 4))
        d = replay([('A', 0, 'one'), ('B', 4, 'one')], shared=True)[1]
        self.assertEqual(d['spent_setup'], 2)

    def test_denial_releases_and_move_uses_previous_hold(self):
        rows = [(i, 0, 'one') for i in 'DEFGHI']
        fixed, df = replay(rows, shared=True)
        flex, dr = replay(rows, shared=True, rebook=True)
        self.assertIsNone(fixed['F']); self.assertIsNone(flex['F'])
        self.assertIn((1, 'denied_release', 'F', 2), dr['events'])
        self.assertIn((2, 'pull_forward', 'G', 3), dr['events'])
        self.assertEqual((fixed['G'], flex['G']), (3, 2))
        self.assertEqual((df['spent_delivery'], dr['spent_delivery']), (5, 5))
        self.assertEqual(dr['supplied_cash'], dr['free_cash'] + dr['held_cash'] +
                         sum(dr[k] for k in ('spent_review', 'spent_setup', 'spent_delivery', 'spent_floor')))
        self.assertEqual(dr['used_slots'], dr['floor_services'] + dr['reviews'] + dr['delivered'])

    def test_no_future_rows_in_decisions_or_ties(self):
        first = [(i, 0, 'one') for i in 'DEFGHI']
        suffix = [('A', 8, 'one'), ('B', 8, 'other')]
        _, a = replay(first, shared=True, split=True, rebook=True)
        _, b = replay(first + suffix, shared=True, split=True, rebook=True)
        self.assertEqual(a['weekly'][:8], b['weekly'][:8])
        self.assertEqual([e for e in a['events'] if e[0] < 8], [e for e in b['events'] if e[0] < 8])

    def test_input_permutation_invariance_and_reverse_changes_ties(self):
        rows = [(i, 0, 'one') for i in 'DEFGHI']
        self.assertEqual(replay(rows), replay(list(reversed(rows))))
        _, a = replay(rows); _, b = replay(rows, reverse=True)
        self.assertEqual([e[2] for e in a['events'] if e[:2] == (0, 'review_book')], ['D', 'E'])
        self.assertEqual([e[2] for e in b['events'] if e[:2] == (0, 'review_book')], ['I', 'H'])

    def test_all_ids_preserved_at_horizon(self):
        rows = [(str(i), 52, 'one') for i in range(100)]
        result, d = replay(rows)
        self.assertEqual(set(result), {r[0] for r in rows})
        self.assertGreater(d['never_reviewed'], 0)
        self.assertEqual(d['denied'] + d['never_reviewed'] + d['delivered'], 100)
        self.assertTrue(all(t is None or 54 <= t <= 60 for t in result.values()))
        self.assertTrue(all(1 <= used <= 4 and min(cash, held) >= 0 for cash, held, used in d['weekly']))

    def test_invalid_roster_or_envelope_rejected(self):
        for rows in ([('X', 0, 'a'), ('X', 0, 'b')], [('', 1, 'x')], [('A', 53, 'x')], [('A', 0, '')]):
            with self.assertRaises(ValueError): replay(rows)
        with self.assertRaises(ValueError): replay([], liquidity=999)


if __name__ == '__main__':
    unittest.main()
