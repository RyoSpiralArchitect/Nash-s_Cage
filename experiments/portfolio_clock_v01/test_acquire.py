import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as E
from zipfile import ZipFile
sys.path.insert(0, str(Path(__file__).resolve().parent))
import acquire as a


def fixture(path, rows):
    book=E.Element(a.NS+'workbook'); sheets=E.SubElement(book,a.NS+'sheets'); E.SubElement(sheets,a.NS+'sheet',{'name':'World Bank Projects',a.REL:'rId1'})
    rs=E.Element('Relationships'); E.SubElement(rs,'Relationship',Id='rId1',Target='worksheets/sheet1.xml')
    table=E.Element(a.NS+'worksheet'); data=E.SubElement(table,a.NS+'sheetData');keys=list(a.KEYS)
    for n, vals in enumerate([['World Bank Projects mock'],list(a.KEYS.values()),keys,*rows],1):
        row=E.SubElement(data,a.NS+'row',r=str(n))
        for j,val in enumerate(vals):
            if val is None: continue
            c=E.SubElement(row,a.NS+'c',r=chr(65+j)+str(n),t='inlineStr'); E.SubElement(E.SubElement(c,a.NS+'is'),a.NS+'t').text=val
    with ZipFile(path,'x') as z:
        for name,node in [('xl/workbook.xml',book),('xl/_rels/workbook.xml.rels',rs),('xl/worksheets/sheet1.xml',table)]: z.writestr(name,E.tostring(node))


class Extract(unittest.TestCase):
    def test_fixture(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'x.xlsx'; fixture(p,[['P111111','1990-01-01T00:00:00Z','A; B','Dropped','2.3E4','1990-01-04'],['P111112','2023-12-31',None,'Active',None,None],['P111113','2024-01-01','A','Pipeline','0',None],['P111114','1990-13-99',None,None,None,None],['P111115',None,None,None,None,None]])
            rows,q=a.process(p); self.assertEqual(len(rows),2); self.assertEqual(rows[0],dict(id='P111111',date='1990-01-01',country_group=['A; B'],amount_usd=23000));self.assertEqual(rows[1]['country_group'],[]); self.assertIsNone(rows[1]['amount_usd']); self.assertEqual(q['source_counts']['invalid_date'],1);self.assertEqual(q['source_counts']['missing_date'],1);self.assertEqual(q['exploratory_loan_effectivity']['median_days'],3);self.assertEqual(q['cohort_status_counts']['Dropped'],1)

    def test_duplicate_even_outside_window(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'x.xlsx';fixture(p,[['P111111','1990-01-01'],['P111111','2025-01-01']]);
            with self.assertRaisesRegex(ValueError,'duplicate project ID'):a.process(p)

    def test_amount_null_zero_distinct(self):
        self.assertEqual(a.normalize_amount('0'),(0,'zero_amount')); self.assertEqual(a.normalize_amount('2,345.20'),('2345.20','fractional_amount'));self.assertEqual(a.normalize_amount('-1'),(None,'negative_amount'));self.assertEqual(a.normalize_amount(' '),(None,'missing_amount'));self.assertEqual(a.normalize_amount('3,21'),(None,'invalid_amount'))

    def test_private_raw_must_be_isolated(self):
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):a.run(Path(d)/'out',Path(d)/'priv',True)

if __name__=='__main__':unittest.main()
