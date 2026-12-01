"""Positive and negative hand fixtures; no simulator imported or run."""
import csv
import gzip
import importlib.util
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('portfolio_clock_standalone_audit', Path(__file__).with_name('audit.py'))
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


class AuditContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.cohort, self.panel, self.summary = root / 'cohort.jsonl', root / 'panel.tsv.gz', root / 'summary.json'
        # Jan 8 = week 1. At week 5 it is timely, 6 late, '' still in denominator.
        self.cohort.write_text(''.join(json.dumps(dict(id=i, date='1990-01-08', country_group=['X'], amount_usd=1)) + '\n'
                                      for i in ('a', 'b', 'c', 'd')), encoding='utf-8')
        self.rows = []; self.pairs = []
        arms = [f'{i:03b}' for i in range(8)]
        for year, liquidity, slots, reverse in product(range(1990, 2024), (8, 16), (4, 8), (0, 1)):
            # IDs first, arms interleaved to disallow dependence on case/arm sort order.
            if year == 1990:
                for i in ('d', 'a', 'c', 'b'):
                    for arm in reversed(arms):
                        timely = i == 'c' or i == ('a' if arm == '111' else 'b')
                        t = '5' if timely else '' if i == 'd' else '6'
                        self.rows.append([year, i, 1, liquidity, slots, reverse, arm, t])
            for a, b in product(arms, arms):
                if not (int(a, 2) > int(b, 2) and sum(x != y for x, y in zip(a, b)) == 1) and (a, b) != ('111', '000'):
                    continue
                changed = int(a == '111')
                n, before, after, gained, lost, both, neither = (4, 2, 2, changed, changed, 2 - changed, 2 - changed) if year == 1990 else (0,) * 7
                self.pairs.append(dict(year=year, liquidity=liquidity, slots=slots, reverse=reverse,
                                       comparison=a + '-' + b, n=n, before=before, after=after,
                                       gained=gained, lost=lost, both=both, neither=neither))

    def run_audit(self):
        self.summary.write_text(json.dumps({'pairs': list(reversed(self.pairs))}), encoding='utf-8')
        with gzip.open(self.panel, 'wt', encoding='utf-8', newline='') as stream:
            writer = csv.writer(stream, delimiter='\t'); writer.writerow(module.HEADER); writer.writerows(self.rows)
        return module.audit(self.cohort, self.panel, self.summary)

    def test_all_edges_identity_and_boundaries(self):
        result = self.run_audit()
        self.assertEqual((result['unique_cases'], result['panel_rows'], result['comparisons']), (4, 256, 3536))
        primary = result['sums_over_repeated_settings_not_independent_cases']['111-110']
        self.assertEqual((primary['gained'], primary['lost'], primary['both'], primary['neither']), (8, 8, 8, 8))

    def test_duplicated_panel_row(self):
        self.rows.insert(1, self.rows[0][:]); self.assertRaises(ValueError, self.run_audit)

    def test_missing_case(self):
        self.rows.pop(1); self.assertRaises(ValueError, self.run_audit)

    def test_unseen_project(self):
        self.rows[0][1] = 'missing'; self.assertRaises(ValueError, self.run_audit)

    def test_wrong_arrival(self):
        self.rows[0][2] = 2; self.assertRaises(ValueError, self.run_audit)

    def test_before_arrival(self):
        self.rows[0][-1] = '0'; self.assertRaises(ValueError, self.run_audit)

    def test_beyond_censor(self):
        self.rows[0][-1] = '61'; self.assertRaises(ValueError, self.run_audit)

    def test_corrupted_sets_with_equal_headlines(self):
        pair = next(p for p in self.pairs if p['comparison'] == '111-110')
        pair.update(gained=0, lost=0, both=2, neither=2); self.assertRaises(ValueError, self.run_audit)

    def test_missing_comparison(self):
        self.pairs.pop(); self.assertRaises(ValueError, self.run_audit)

    def test_duplicate_summary_key(self):
        self.pairs.append(dict(self.pairs[0])); self.assertRaises(ValueError, self.run_audit)

    def test_empty_year_nonzero_count(self):
        self.pairs[-1]['n'] = 1; self.assertRaises(ValueError, self.run_audit)

    def test_duplicate_cohort_id(self):
        with self.cohort.open('a', encoding='utf-8') as f:
            f.write(json.dumps(dict(id='a', date='2000-02-29')) + '\n')
        self.assertRaises(ValueError, self.run_audit)


if __name__ == '__main__':
    unittest.main()
