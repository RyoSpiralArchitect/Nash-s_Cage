"""Registered exhaustive paired deadline-retry experiment. Python stdlib, no network.

Run freeze.py once before first acquisition, then python3 run.py. To reproduce
without replacing the original result, pass --output <new-empty-directory>.
"""
import argparse
import csv
import hashlib
import itertools
import json
import math
from collections import deque
from datetime import datetime, timezone
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def schedule(world, limit, reserved):
    fresh = deque(range(len(world)))
    waiting = deque()
    seen = set()
    retried = set()
    first_hits = set()
    retry_hits = set()
    for slot in range(limit):
        if waiting and (slot >= limit-reserved or not fresh):
            i=waiting.popleft()
            assert i in seen and i not in first_hits and i not in retried
            retried.add(i)
            if world[i] == 'R': retry_hits.add(i)
        elif fresh:
            i=fresh.popleft()
            assert i not in seen
            seen.add(i)
            if world[i] == 'F': first_hits.add(i)
            else: waiting.append(i)
        else: break
    assert len(seen)+len(retried)<=limit and first_hits.isdisjoint(retry_hits)
    return first_hits,retry_hits,len(seen),len(retried)

def measures(world,limit,reserve):
    a=schedule(world,limit,0)
    p=schedule(world,limit,reserve)
    aa=a[0]|a[1]
    pp=p[0]|p[1]
    vec=[]
    for hits1,hits2,u,r in (a,p):
        vec += [len(hits1),len(hits2),u,r,u+r,len(hits1)+len(hits2)]
    vec += [len(pp-aa),len(aa-pp),int(len(pp)==len(aa) and pp!=aa)]
    if limit==10: assert a==p
    return vec

def configurations(cfg):
    out = {k:(v['p_first_quarters'],v['q_retry_quarters']) for k,v in cfg['profiles'].items()}
    grid=cfg['homogeneous_sensitivity_quarters']
    for p,q in itertools.product(grid['p'],grid['q']):
        if p==q==2: continue  # identical to registered flat condition
        out[f'p{p}q{q}']=([p]*cfg['eligible'],q)
    return out

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,default=ROOT/'run')
    target=parser.parse_args().output
    seal=json.loads((ROOT/'freeze.json').read_text())
    assert all(sha(ROOT/file)==h for file,h in seal['sha256'].items())
    target.mkdir(parents=True,exist_ok=True)
    if any(target.iterdir()): raise SystemExit('nonempty output; original will not be overwritten')
    start=datetime.now(timezone.utc).isoformat()
    cfg=json.loads((ROOT/'plan.json').read_text())
    worlds=list(itertools.product(cfg['types'],repeat=cfg['eligible']))
    assert len(worlds)==3**8
    configurations_by_name=configurations(cfg)
    arm_keys=['first_hit','retry_hit','first_attempts','retry_attempts','used','reached']
    keys=[arm+'_'+k for arm in cfg['policies'] for k in arm_keys]+['only_reserve','only_breadth','tie_different_people']
    weights={}
    denominator=16**cfg['eligible']
    for name,(ps,q) in configurations_by_name.items():
        prob=[dict(zip(cfg['types'],[4*p,(4-p)*q,(4-p)*(4-q)])) for p in ps]
        weights[name]=[math.prod(cell[t] for cell,t in zip(prob,w)) for w in worlds]
        assert sum(weights[name])==denominator
    records=[]
    for limit in cfg['budgets']:
        vectors=[measures(w,limit,cfg['reserve_slots']) for w in worlds]
        for name,ws in weights.items():
            means={key:F(sum(wgt*x for wgt,x in zip(ws,xx)),denominator) for key,xx in zip(keys,zip(*vectors))}
            for arm in cfg['policies']:
                for ob,(s1,s2) in cfg['recording_expected_probability'].items():
                    means[arm+'_rec_'+ob]=F(s1)*means[arm+'_first_hit']+F(s2)*means[arm+'_retry_hit']
                assert means[arm+'_reached']==means[arm+'_rec_perfect']==3*means[arm+'_rec_uniform']
                assert means[arm+'_rec_stage_biased']<=means[arm+'_reached']<=8
            for metric in ['reached','rec_perfect','rec_uniform','rec_stage_biased']:
                means['delta_'+metric]=means['reserve_'+metric]-means['breadth_'+metric]
            assert means['delta_reached']==means['only_reserve']-means['only_breadth']
            means['delta_per100']=means['delta_reached']*100/cfg['eligible']
            means['pure_logging_delta_reserve']=means['reserve_rec_stage_biased']-means['reserve_rec_uniform']
            records.append((name,limit,means))
    assert len(records)==33
    with (target/'cells.csv').open('x') as f:
        writer=csv.DictWriter(f,fieldnames=['profile','slots']+list(records[0][2]),lineterminator='\n')
        writer.writeheader()
        for name,limit,means in records: writer.writerow(dict(profile=name,slots=limit,**{k:str(v) for k,v in means.items()}))
    primary={name:{k:float(v) for k,v in vals.items()} for name,lim,vals in records if lim==cfg['primary']['budget'] and name in cfg['primary']['profiles']}
    signs=[r['delta_reached'] for r in primary.values()]
    status=('uniform_positive' if min(signs)>0 else 'order_dependent' if min(signs)<0<max(signs) else 'no_uniform_improvement')
    result={'experiment':cfg['id'],'seal_sha256':sha(ROOT/'freeze.json'),'started_utc':start,'finished_utc':datetime.now(timezone.utc).isoformat(),'cells':len(records),'paired_worlds_per_cell':len(worlds),'distinct_worlds':len(worlds),'weighted_world_cell_evaluations':len(worlds)*len(records),'cells_sha256':sha(target/'cells.csv'),'decision':status,'primary':primary}
    with (target/'receipt.json').open('x') as f: json.dump(result,f,indent=2,sort_keys=True); f.write('\n')
    print(json.dumps({k:v for k,v in result.items() if k!='primary'},indent=2))

if __name__=='__main__': main()
