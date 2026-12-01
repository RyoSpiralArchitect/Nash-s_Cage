"""Run the sealed, source-conditioned queue once per new output directory."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
import platform
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from itertools import product
from pathlib import Path

from engine import simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ARMS = [''.join(x) for x in product('01', repeat=3)]
EDGES = [(a, a[:i]+'0'+a[i+1:]) for a in ARMS for i in range(3) if a[i]=='1'] + [('111','000')]
FILES = [f'experiments/portfolio_clock_v01/{p}' for p in (
    'run.py','engine.py','audit.py','test_engine.py','test_audit.py','acquire.py','test_acquire.py','test_run.py','campaign.sh')] + [
    'docs/research/2026-12-01-portfolio-clock/CONTRACT.ja.md',
    'artifacts/portfolio_clock_v01/source_20261201/cohort.jsonl',
    'artifacts/portfolio_clock_v01/source_20261201/receipt.json',
    'artifacts/portfolio_clock_v01/source_20261201/quality.json']
COHORT = ROOT / FILES[-3]
def sha(p):
    with p.open('rb') as f: return hashlib.file_digest(f, 'sha256').hexdigest()
def save(p,v):
    with p.open('x',encoding='utf-8') as f:
        json.dump(v,f,ensure_ascii=False,sort_keys=True,separators=(',',':')); f.write('\n')
def keys():
    return {p:sha(ROOT/p) for p in FILES}
def load():
    years=defaultdict(list); seen=set()
    for line in COHORT.read_text(encoding='utf-8').splitlines():
        r=json.loads(line); d=date.fromisoformat(r['date']); i=r['id']; g=r['country_group']
        assert 1990<=d.year<=2023 and i not in seen and isinstance(g,list)
        seen.add(i)
        # Tagged keys ensure no collision between an unknown project and a named geography.
        group=json.dumps(['group',g] if g else ['unknown',i],ensure_ascii=False)
        years[d.year].append((i,(d-date(d.year,1,1)).days//7,group))
    for y in years: years[y].sort()
    return years,len(seen)
def options(a,liquidity,slots,reverse):
    return dict(zip(('shared','split','rebook'),map(int,a))) | dict(liquidity=liquidity,slots=slots,reverse=reverse)
def simulate_panel(seal,out):
    manifest=json.loads(seal.read_text()); assert manifest['sha256']==keys(), 'seal mismatch'
    if not __debug__: raise RuntimeError('requires Python assertions')
    out.mkdir(parents=False,exist_ok=False)
    start=datetime.now(timezone.utc).isoformat()
    years,n=load(); pairs=[]; diagnostics=[]; witnesses={}; interaction=[]
    stats={c:{'cells_loss':0,'nondecrease_with_loss':0,'unique_gained':set(),'unique_lost':set()} for c in ('111-110','111-000')}
    rows_written=0
    with (out/'panel.tsv.gz').open('xb') as raw, gzip.GzipFile(filename='',fileobj=raw,mode='wb',mtime=0,compresslevel=5) as z, io.TextIOWrapper(z,encoding='utf-8',newline='') as f:
        writer=csv.writer(f,delimiter='\t',lineterminator='\n')
        writer.writerow(['year','id','arrival','liquidity','slots','reverse','arm','delivered'])
        for y,l,s,v in product(range(1990,2024),(8,16),(4,8),(0,1)):
            rows=years[y]; by_id={i:w for i,w,g in rows}; timely={}; delivery={}
            k=dict(year=y,liquidity=l,slots=s,reverse=v)
            for a in ARMS:
                d,diag=simulate(rows,**options(a,l,s,v))
                assert d.keys()==by_id.keys() and diag['floor_services']==61
                assert diag['spent_setup']+diag['spent_review']+diag['spent_delivery']+diag['spent_floor']+diag['held_cash']+diag['free_cash']==61*l
                assert diag['used_slots']<=s*61
                delivery[a]=d; timely[a]={i for i,t in d.items() if t is not None and t<=by_id[i]+4}
                diagnostics.append(k|dict(arm=a,**diag))
                for i,w,g in rows: writer.writerow([y,i,w,l,s,v,a,d[i]])
                rows_written+=len(d)
            for a,b in EDGES:
                t,h=timely[a],timely[b]; gain=t-h; loss=h-t; c=a+'-'+b
                pairs.append(k|dict(comparison=c,n=len(rows),before=len(h),after=len(t),gained=len(gain),lost=len(loss),both=len(h&t),neither=len(rows)-len(h|t)))
                if c in stats:
                    u=stats[c]; u['cells_loss']+=bool(loss)
                    u['nondecrease_with_loss']+=int(bool(loss) and len(t)>=len(h))
                    u['unique_lost'].update(loss); u['unique_gained'].update(gain)
                    for label,members in [('loss',loss),('gain',gain)]:
                        key=c+':'+label
                        if key not in witnesses and members:
                            who=min(members); details={}
                            for arm in (b,a):
                                repeat,trace=simulate(rows,trace=True,**options(arm,l,s,v))
                                assert repeat==delivery[arm]
                                details[arm]={'week':repeat[who],'events':[e for e in trace['events'] if who in e[2:]]}
                            witnesses[key]=k|dict(id=who,arrival=by_id[who],deadline=by_id[who]+4,arms=details)
            triple=sum((1 if a.count('1')%2 else -1)*len(timely[a]) for a in ARMS)
            interaction.append(k|{'third_difference_in_timely_counts':triple})
    assert rows_written==n*64 and len(pairs)==3536 and len(diagnostics)==2176
    for u in stats.values():
        for key in ('unique_gained','unique_lost'): u[key]=len(u[key])
    save(out/'summary.json',dict(real_project_ids=n,case_arm_rows=rows_written,pairs=pairs,resource_diagnostics=diagnostics,identity=stats,witnesses=witnesses,interaction=interaction))
    save(out/'receipt.json',dict(started_utc=start,finished_utc=datetime.now(timezone.utc).isoformat(),host=platform.node(),python=sys.version,platform=platform.platform(),
                                nice=os.getpriority(os.PRIO_PROCESS,0),affinity=sorted(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else None,
                                seal_sha256=sha(seal), outputs={p.name:sha(p) for p in sorted(out.iterdir())}))
    print(f'{n} project IDs; {rows_written} case/arm rows; {len(pairs)} paired comparisons')

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('action',choices=['seal','run']); p.add_argument('--seal',type=Path,required=True); p.add_argument('--out',type=Path)
    arg=p.parse_args()
    if arg.action=='seal':
        save(arg.seal,{'utc':datetime.now(timezone.utc).isoformat(),'preacquisition_contract_commit':'758853e','main':'111-110','counterexample':'any baseline-timely ID lost','sha256':keys()})
    else: simulate_panel(arg.seal,arg.out)
