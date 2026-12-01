"""Post-hoc audit of a retained administrative-date concentration, not a new policy run.

Read the exact *private*, hash-sealed workbook and cross-check each included ID,
calendar date, row count, and status margin against the public acquisition. Only
aggregate counts leave the source. No model import, policy execution or refetch.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from xml.etree import ElementTree as E
from zipfile import ZipFile
from datetime import date

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'artifacts/portfolio_clock_v01/source_20261201'
RAW = ROOT / '.tmp/portfolio_clock_20261201/all.xlsx'
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def checked(condition, reason):
    if not condition: raise ValueError(reason)


def digest(path):
    h=sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1<<20), b''): h.update(b)
    return h.hexdigest()


def extract(raw_path):
    receipt=read(SOURCE/'receipt.json'); quality=read(SOURCE/'quality.json')
    checked(receipt['status']=='COMPLETE' and digest(raw_path)==receipt['source']['sha256'],'wrong workbook bytes')
    for p, expected in receipt['public_files'].items(): checked(digest(SOURCE/p)==expected,'public file changed: '+p)
    ids={}
    with (SOURCE/'cohort.jsonl').open(encoding='utf-8') as f:
        for line in f:
            row=json.loads(line); checked(row['id'] not in ids,'duplicate cohort ID'); ids[row['id']]=row['date']
    seen=set(); hist=Counter(); cross=Counter(); years=defaultdict(Counter); weeks=Counter(); dates=Counter()
    with ZipFile(raw_path) as z:
        with z.open('xl/sharedStrings.xml') as f:
            ss=[]
            for _,e in E.iterparse(f,events=('end',)):
                if e.tag==NS+'si': ss.append(''.join(t.text or '' for t in e.iter(NS+'t'))); e.clear()
        with z.open('xl/worksheets/sheet1.xml') as f:
            for _,r in E.iterparse(f,events=('end',)):
                if r.tag!=NS+'row': continue
                n=int(r.attrib['r']); vals={}
                for c in r.findall(NS+'c'):
                    col=c.attrib['r'].rstrip('0123456789')
                    if col not in ('A','D','J'):continue
                    v=c.findtext(NS+'v',default=''); vals[col]=ss[int(v)] if v and c.get('t')=='s' else v
                r.clear()
                if n==3:
                    checked(vals=={'A':'id','D':'status','J':'boardapprovaldate'},'unexpected columns'); continue
                if n<4:continue
                i=vals.get('A','').strip()
                if i not in ids:continue
                checked(i not in seen,'duplicate source ID');seen.add(i)
                d=ids[i];checked(vals.get('J','').split('T')[0]==d,'raw and cohort dates differ')
                st=vals.get('D','').strip() or 'UNKNOWN'; hist[st]+=1
                jun=d.endswith('-06-30'); cross[st,jun]+=1; years[d[:4]][st,jun]+=1; dates[d]+=1
                day=date.fromisoformat(d);week=(day-date(day.year,1,1)).days//7;weeks[day.year,week]+=1
    checked(seen==set(ids) and len(seen)==receipt['rows'],'partial cohort')
    checked(hist==Counter(quality['cohort_status_counts']),'status totals disagree')
    def format_cells(c):
        return {st:{'june_30':c[st,True],'other_date':c[st,False],'all':c[st,True]+c[st,False]} for st in sorted(hist)}
    yes=sum(n for (st,j),n in cross.items() if j); dropped=cross['Dropped',True]; notd=hist['Dropped']-dropped
    return dict(status='POSTHOC_OBSERVED_DATE_AUDIT', policy_reruns=0, workbook_sha256=receipt['source']['sha256'],
        projected_cohort_sha256=receipt['public_files']['cohort.jsonl'], dataset=receipt['catalog'],n_projects=len(seen),
        june_30_ids=yes, distinct_recorded_dates=len(dates),unique_board_years=len(years), status_by_date=format_cells(cross),
        dropped_by_date={'june_30':dict(dropped=dropped,other_status=yes-dropped,total=yes),
                         'other_date':dict(dropped=notd,other_status=len(seen)-yes-notd,total=len(seen)-yes)},
        status_by_date_by_year={y:format_cells(c) for y,c in sorted(years.items())},
        highest_date_counts=[dict(date=k,n=v) for k,v in sorted(dates.items(),key=lambda p:(-p[1],p[0]))[:10]],
        highest_registered_week_counts=[dict(year=y,week=w,n=v) for (y,w),v in sorted(weeks.items(),key=lambda p:(-p[1],p[0]))[:10]],
        labels='Current workbook status, not status at reported board date. Dates are administrative, not dates of demand, service, or harm.',
        scope='The pre-registered 1990–2023 board-date cohort with no status exclusions. June 30 was selected after inspecting the stored dates. This is not a held-out hypothesis; reporting conventions, scheduled dates and status mix are possible explanations, not identified causes.')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--raw',type=Path,default=RAW);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    result=extract(args.raw)
    with args.out.open('x',encoding='utf-8') as f:json.dump(result,f,sort_keys=True,indent=2,ensure_ascii=False);f.write('\n')
    print('PASS calendar audit:',result['n_projects'],'project IDs,',result['june_30_ids'],'dated June 30')
