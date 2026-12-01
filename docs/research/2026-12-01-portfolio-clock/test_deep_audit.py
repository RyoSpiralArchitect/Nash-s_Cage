"""Hand cases for inclusion, deadline and calendar grouping."""
from collections import Counter
from datetime import date
import unittest

from deep_audit import compare, fiscal_bin, period, summarize


class DeepAuditTests(unittest.TestCase):
    def test_equal_headlines_with_identity_losses(self):
        case = {'old': 10, 'new': 11, 'both': 12, 'neither': 13}
        row, gain, loss = compare(
            case, {'old': 14, 'new': None, 'both': 16, 'neither': None},
            {'old': 15, 'new': 15, 'both': 13, 'neither': None}, 4)
        self.assertEqual(row, dict(n=4, before=2, after=2, gained=1, lost=1, both=1, neither=1))
        self.assertEqual((gain, loss), ({'new'}, {'old'}))
        tally = Counter()
        summarize(tally, row)
        self.assertEqual((tally['net_zero'], tally['net_nondecrease_with_loss']), (1, 1))

    def test_fixed_windows_are_inclusive_and_end_is_not_eight_weeks(self):
        case = {'A': 52, 'B': 50}
        old, new = {'A': 56, 'B': 60}, {'A': 60, 'B': None}
        self.assertEqual(compare(case, old, new, 4)[2], {'A'})
        self.assertEqual(compare(case, old, new, 8)[2], set())
        self.assertEqual(compare(case, old, new, 'end')[2], {'B'})

    def test_period_and_day_boundaries(self):
        self.assertEqual([period(y) for y in (1990, 1999, 2000, 2019, 2020, 2023)],
                         ['1990-99', '1990-99', '2000-09', '2010-19', '2020-23', '2020-23'])
        self.assertEqual([fiscal_bin(date.fromisoformat('2023-'+d)) for d in
                          ('06-22', '06-23', '06-29', '06-30', '07-01', '07-07', '07-08')],
                         ['other', 'Jun23-29', 'Jun23-29', 'Jun30', 'Jul01-07', 'Jul01-07', 'other'])
