"""Post-run extraction of paired transitions, plus descriptive calendar stratification."""
import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter,defaultdict
from itertools import groupby
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
ART=ROOT/'artifacts/portfolio_clock_v01'
def read(p): return json.loads(p.read_text())
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def extract():
    run=ART/'returned-run'; receipt=read(run/'receipt.json')
    for name,h in receipt['outputs'].items(): assert sha(run/name)==h
    data=read(run/'summary.json'); result={}
    for comparison in ('111-110','111-000'):
        rows=[x for x in data['pairs'] if x['comparison']==comparison]
        totals={k:sum(x[k] for x in rows) for k in ('n','before','after','both','neither','gained','lost')}
        assert totals==read(ART/'completed/recount.json')['sums_over_repeated_settings_not_independent_cases'][comparison]
        result[comparison]=dict(totals=totals,**data['identity'][comparison],
            net_gain_tie_loss=[sum((x['after']>x['before'])-(x['after']<x['before'])==q for x in rows) for q in (1,0,-1)],
            by_resources={f'{l}/{s}':dict(gained=sum(x['gained'] for x in rows if x['liquidity']==l and x['slots']==s),
                                          lost=sum(x['lost'] for x in rows if x['liquidity']==l and x['slots']==s)) for l in (8,16) for s in (4,8)})
    amt=defaultdict(Counter)
    for r in data['resource_diagnostics']:
        for k in ('never_reviewed','denied','delivered','reviews','spent_setup','moved','spent_floor','used_slots','supplied_slots','free_cash'):
            amt[r['arm']][k]+=r[k]
    dates={r['id']:r['date'] for r in map(json.loads,(ART/'source_20261201/cohort.jsonl').read_text().splitlines())}
    cal=defaultdict(Counter)
    with gzip.open(run/'panel.tsv.gz','rt') as f:
        for key,g in groupby(csv.DictReader(f,delimiter='\t'),key=lambda x:tuple(x[k] for k in ('year','liquidity','slots','reverse'))):
            timely=defaultdict(set); ids=set()
            for x in g:
                ids.add(x['id'])
                if x['arm'] in ('110','111') and x['delivered'] and int(x['delivered'])<=int(x['arrival'])+4: timely[x['arm']].add(x['id'])
            for i in ids:
                d=cal['june30' if dates[i].endswith('-06-30') else 'other_dates']
                a=i in timely['111']; b=i in timely['110']; d['n']+=1
                d['both' if a and b else 'gained' if a else 'lost' if b else 'neither']+=1
    assert sum(x['lost'] for x in cal.values())==result['111-110']['totals']['lost']
    third=[r['third_difference_in_timely_counts'] for r in data['interaction']]
    return dict(registered_comparisons=result,diagnostics=amt,posthoc_111_minus_110_by_recorded_date=cal,
                descriptive_third_difference_positive_zero_negative=[sum((v>0)-(v<0)==s for v in third) for s in (1,0,-1)],
                first_registered_witnesses=data['witnesses'])

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',required=True,type=Path); args=ap.parse_args()
    res=extract()
    with args.out.open('x',encoding='utf-8') as f: json.dump(res,f,indent=2,sort_keys=True);f.write('\n')
