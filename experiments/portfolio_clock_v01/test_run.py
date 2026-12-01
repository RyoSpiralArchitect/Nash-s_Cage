"""Small panel-seal integration fixture; no data from the empirical cohort."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
from audit import audit


class TestPanel(unittest.TestCase):
    def test_forged_digest_stops_before_output(self):
        with tempfile.TemporaryDirectory() as base:
            base=Path(base); seal=base/'seal'; seal.write_text('{"sha256":{}}')
            with patch.object(run,'keys',return_value={'engine':'different'}):
                with self.assertRaises(AssertionError): run.simulate_panel(seal,base/'output')
            self.assertFalse((base/'output').exists())

    def test_groups_and_calendar(self):
        with tempfile.TemporaryDirectory() as base:
            p=Path(base)/'cohort'
            rows=[dict(id='A',country_group=[],date='2000-12-31'),dict(id='B',country_group=['A'],date='2000-01-01')]
            p.write_text('\n'.join(map(json.dumps,rows)))
            with patch.object(run,'COHORT',p):
                years,n=run.load()
                self.assertEqual(n,2)
                self.assertEqual([r[1] for r in years[2000]],[52,0])
                self.assertNotEqual(years[2000][0][2],years[2000][1][2])

    def test_cube(self):
        self.assertEqual(len(set(run.EDGES)),13)
        self.assertIn(('111','110'),run.EDGES)
        self.assertEqual(run.options('110',8,4,0),dict(shared=1,split=1,rebook=0,liquidity=8,slots=4,reverse=0))
