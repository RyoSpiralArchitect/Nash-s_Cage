"""New-only, streaming, bounded runner for two separately frozen F0 studies."""
from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime, timezone
from fractions import Fraction
import gzip
import hashlib
import importlib.util
from itertools import product
import json
import math
from pathlib import Path
import platform
import resource
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
STUDIES = ("waiting_components_v02", "access_capacity_v01")
DATA = {"worlds.jsonl.gz","summary.json","witnesses.json"}
TRUST = "Internal consistency and replay, not authenticity, independent world simulation, or real effects."
SCOPE = "Local pre-execution freeze, not third-party preregistration."


def encode(x, compact=False):
    return (json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False,
                       **({"separators":(',',':')} if compact else {"indent":2}))+"\n").encode("utf-8")


def decode(data):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValueError("duplicate key")
            d[k]=v
        return d
    def invalid(x): raise ValueError("nonfinite JSON: "+x)
    x=json.loads(data,object_pairs_hook=pairs,parse_constant=invalid)
    def check(v):
        if isinstance(v,float) and not math.isfinite(v): raise ValueError("nonfinite value")
        if isinstance(v,dict):
            for child in v.values():check(child)
        if isinstance(v,list):
            for child in v:check(child)
    check(x)
    return x


def plain(p):
    p=Path(p).absolute()
    if any(q.is_symlink() for q in (p,*p.parents)): raise ValueError("symlink path")
    return p


def read(p):
    p=plain(p)
    if not p.is_file(): raise ValueError("missing regular file: "+str(p))
    return p.read_bytes()


def write(p,x):
    with plain(p).open('xb') as f:f.write(x)


def sha(p):
    h=hashlib.sha256()
    with plain(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def module(study):
    if study not in STUDIES: raise ValueError("unknown study")
    spec=importlib.util.spec_from_file_location(study,ROOT/'experiments'/study/'model.py')
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod


def source_paths(study):
    if study not in STUDIES: raise ValueError("unknown study")
    names=[f"experiments/institutional_followups_v01/{x}" for x in
           ("run.py","audit.py","test_harness.py","execute_furnace.py","CONTRACT.ja.md")]
    names += [f"experiments/{study}/{x}" for x in ("model.py","plan.json","test_model.py")]
    if study=="waiting_components_v02":
        names += ["docs/research/2026-11-10-waiting-components-v02/DESIGN.ja.md",
                  "experiments/waiting_contestability_twins_v01/model.py",
                  "artifacts/waiting_contestability_twins_v01/enumeration_20261110/worlds.jsonl.gz",
                  "artifacts/waiting_contestability_twins_v01/enumeration_20261110/receipt.json"]
    else:names += ["docs/research/2026-11-13-access-capacity-study/DESIGN.ja.md"]
    return sorted(names)


def inputs(study):return {p:sha(ROOT/p) for p in source_paths(study)}


def plan(study):
    p=decode(read(ROOT/'experiments'/study/'plan.json'))
    if encode(p)!=encode(module(study).spec()):raise ValueError("unreviewed plan change")
    return p


def freeze(study,out):
    p=plan(study);before=inputs(study)
    revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    dirty=subprocess.check_output(['git','status','--porcelain','--',*source_paths(study)],cwd=ROOT,text=True)
    if dirty:raise ValueError("commit the complete source closure before freeze")
    record={"format":"institutional-followup-freeze/v1","study":study,"source_commit":revision,
            "created_utc":datetime.now(timezone.utc).isoformat(),"inputs":before,
            "claim_level":p['claim_level'],"scope":SCOPE,"trust":TRUST}
    out=plain(out);out.mkdir(parents=True,exist_ok=False)
    write(out/'registration.json',encode(record))
    assert inputs(study)==before
    return record


def registration(path,study):
    r=decode(read(path))
    if set(r)!={"format","study","source_commit","created_utc","inputs","claim_level","scope","trust"}:
        raise ValueError("registration schema")
    if r['format']!="institutional-followup-freeze/v1" or r['study']!=study or r['trust']!=TRUST or r['scope']!=SCOPE:
        raise ValueError("registration boundary")
    if r['claim_level']!=plan(study)['claim_level'] or r['inputs']!=inputs(study):raise ValueError("source drift")
    stamp=datetime.fromisoformat(r['created_utc'])
    if stamp.utcoffset()!=timezone.utc.utcoffset(None):raise ValueError("non-UTC freeze")
    if len(r['source_commit'])!=40 or any(c not in '0123456789abcdef' for c in r['source_commit']):raise ValueError("invalid source commit")
    return r


def sign(x):return 'undefined' if x is None else 'positive' if x>0 else 'negative' if x<0 else 'zero'


def strata(w,study):
    keys=('existing_access','wrong_info','alternative') if study==STUDIES[0] else tuple(w)
    return ['all']+[f'{k}={w[k]}' for k in keys]


def differences(row,p):
    arms=row['profiles'];m={k:v['metrics'] for k,v in arms.items()}
    if p['study']==STUDIES[0]:
        return {c['id']:{k:None if m[c['lhs']][k] is None or m[c['rhs']][k] is None
                           else m[c['lhs']][k]-m[c['rhs']][k] for k in m[c['lhs']]}
                for c in p['contrasts']}
    coeffs={"A_base":{"a1_base":1,"a0_base":-1},"A_ready":{"a1_ready":1,"a0_ready":-1},
            "A_delayed":{"a1_delayed":1,"a0_delayed":-1},
            "I_ready":{"a1_ready":1,"a0_ready":-1,"a1_base":-1,"a0_base":1},
            "I_timing":{"a1_ready":1,"a0_ready":-1,"a1_delayed":-1,"a0_delayed":1},
            "T_a0":{"a0_ready":1,"a0_delayed":-1},"T_a1":{"a1_ready":1,"a1_delayed":-1},
            "label":{"label":1,"a0_base":-1}}
    return {name:{metric:sum(coef*m[arm][metric] for arm,coef in terms.items())
                  for metric in m['a0_base']} for name,terms in coeffs.items()}


class Tally:
    def __init__(self,p):
        self.p=p;self.count=0;self.totals={};self.denominators={};self.witnesses={}
        self.partitions={};self.route_checks={};self.primary={}

    def add(self,row):
        self.count+=1;w=row['world'];order=row['order'];delta=differences(row,self.p)
        for layer in strata(w,self.p['study']):
            group=order+'/'+layer
            self.denominators[group]=self.denominators.get(group,0)+1
            bucket=self.totals.setdefault(group,{})
            for c,metrics in delta.items():
                for metric,d in metrics.items():
                    counts=bucket.setdefault(c,{}).setdefault(metric,dict.fromkeys(('positive','negative','zero','undefined'),0))
                    counts[sign(d)]+=1
        for c,metrics in delta.items():
            for metric,d in metrics.items():
                key=order+'/'+c+'/'+metric+'/'+sign(d)
                self.witnesses.setdefault(key,{'world_id':row['world_id'],'order':order,'contrast':c,'metric':metric,'difference':d})
        if self.p['study']==STUDIES[0]:
            for c in self.p['contrasts']:
                ident=c['id'];d=delta[ident];a=row['profiles'][c['lhs']];b=row['profiles'][c['rhs']]
                part=self.partitions.setdefault(ident,dict.fromkeys(('clean','other_only','continuation_or_debt_only','both'),0))
                if d['target_on_time']>0:
                    lost=d['other_completed']<0;follow=not a['metrics']['continued'] or d['unpaid']>0
                    part['both' if lost and follow else 'other_only' if lost else 'continuation_or_debt_only' if follow else 'clean']+=1
                pa,pb=self.p['profiles'][c['lhs']],self.p['profiles'][c['rhs']]
                if pa[1]=='dual' and pb[1] in ('self','payer') and pa[0::2]==pb[0::2] and pa[3]==pb[3]:
                    stats=self.route_checks.setdefault(ident,dict.fromkeys(('worlds','old_route_available','lost_affordability','target_loss_with_old_route','other_loss_with_old_route','continuation_loss_with_old_route'),0))
                    old=set(b['diagnostics']['after_setup_routes']);new=set(a['diagnostics']['after_setup_routes'])
                    stats['worlds']+=1;stats['lost_affordability']+=int(not old<=new)
                    stats['old_route_available']+=bool(old)
                    for key,m in (('target_loss_with_old_route','target_on_time'),('other_loss_with_old_route','other_completed'),('continuation_loss_with_old_route','continued')):
                        stats[key]+=int(bool(old) and d[m]<0)
        else:
            primary=w['q']==3 and w['D']<6 and 4*w['w']+w['q']+w['L']<=w['B'] and 4*w['w']+w['q']+w['L']>w['D']
            if primary:
                entry=self.primary.setdefault(order,{'worlds':0,'sums':defaultdict(Fraction)})
                entry['worlds']+=1
                for c,d in delta.items():entry['sums'][c]+=Fraction(d['target_on_time'],w['q'])
                for arm in self.p['profiles']:entry['sums'][arm]+=Fraction(row['profiles'][arm]['metrics']['target_on_time'],w['q'])

    def report(self,phase):
        return {'study':self.p['study'],'phase':phase,'claim_level':self.p['claim_level'],
                'world_order_rows':self.count,'records':self.count*len(self.p['profiles']),
                'counts_are':'Designed catalogue counts; not independent observations or population frequencies.',
                'denominators':self.denominators,'totals':self.totals,'target_gain_partitions':self.partitions,
                'route_inclusion_diagnostics':self.route_checks,
                'primary':{o:{'worlds':x['worlds'],'mean_target_rate':{k:str(v/x['worlds']) for k,v in x['sums'].items()},
                              'I_timing_positive':x['sums']['I_timing']>0} for o,x in self.primary.items()}}


def generate(study,phase,out,p):
    mod=module(study);tally=Tally(p);start=time.monotonic();limit=p['max_output_mib']*1024**2
    items=mod.worlds()
    if phase=='smoke':items=[next(iter(items))]
    elif phase!='enumeration':raise ValueError('invalid phase')
    with plain(out/'worlds.jsonl.gz').open('xb') as raw:
        with gzip.GzipFile(fileobj=raw,filename='',mode='wb',mtime=0,compresslevel=6) as gz:
            for ident,w in items:
                for order in p['orders']:
                    row=mod.evaluate(ident,w,order);gz.write(encode(row,True));tally.add(row)
                if time.monotonic()-start>p['max_seconds']:raise TimeoutError('wall limit')
                if raw.tell()>limit:raise RuntimeError('output limit')
    report=tally.report(phase)
    if phase=='enumeration' and report['records']!=p['record_count']:raise ValueError('incomplete matrix')
    write(out/'summary.json',encode(report))
    write(out/'witnesses.json',encode(tally.witnesses))
    if sum(f.stat().st_size for f in out.iterdir())>limit:raise RuntimeError('output limit')
    return report


def qualify(reg,out):
    study=STUDIES[0];r=registration(reg,study);p=plan(study);mod=module(study)
    receipt=decode(read(ROOT/'artifacts/waiting_contestability_twins_v01/enumeration_20261110/receipt.json'))
    reference=ROOT/'artifacts/waiting_contestability_twins_v01/enumeration_20261110/worlds.jsonl.gz'
    assert sha(reference)==receipt['outputs']['worlds.jsonl.gz']
    count=0;embedding=0;begin=time.monotonic()
    with gzip.open(reference,'rt',encoding='utf-8') as f:
        for (ident,w),line in zip(mod.worlds(),f,strict=True):
            old=decode(line);assert old['world_id']==ident and old['world']==w
            for new,prior in ((mod.BASE,'B'),(mod.PACKAGE,'E'),('label','N')):
                assert mod.legacy_projection(mod.simulate(w,new))==old['arms'][prior], (ident,new)
            for R,Q,C in product((0,1),repeat=3):
                a=mod.simulate(w,mod.profile_id(R,'self',Q,C),'legacy_self')
                b=mod.simulate(w,mod.profile_id(R,'dual',Q,C),'legacy_self')
                assert mod.embedding_projection(a)==mod.embedding_projection(b),(ident,R,Q,C)
                embedding+=1
            count+=1
            if time.monotonic()-begin>p['max_seconds']:raise TimeoutError('qualification wall limit')
    assert count==18432
    result={'format':'components-qualification/v1','status':'PASS','inputs':r['inputs'],
            'registration_sha256':sha(reg),'legacy_worlds':count,'legacy_profiles_per_world':3,
            'legacy_self_embedding_pairs':embedding,'elapsed_seconds':time.monotonic()-begin,
            'scope':'Known-world engineering qualification, not an independent hypothesis test.'}
    if inputs(study)!=r['inputs']:raise ValueError('source drift during qualification')
    write(out,encode(result));return result


def check_qualification(q,r,reg):
    if (q.get('format')!='components-qualification/v1' or q.get('status')!='PASS'
        or q.get('inputs')!=r['inputs'] or q.get('registration_sha256')!=sha(reg)
        or q.get('legacy_worlds')!=18432 or q.get('legacy_profiles_per_world')!=3
        or q.get('legacy_self_embedding_pairs')!=147456):
        raise ValueError('qualification mismatch')


def limits(p):
    if platform.system()=='Linux':
        for kind,desired in ((resource.RLIMIT_AS,(p['max_memory_mib']*1024**2,)*2),
                             (resource.RLIMIT_CPU,(p['max_seconds'],p['max_seconds']+5)),
                             (resource.RLIMIT_FSIZE,(p['max_output_mib']*1024**2,)*2)):
            inherited=resource.getrlimit(kind)
            capped=tuple(wanted if prior==resource.RLIM_INFINITY else min(wanted,prior)
                         for wanted,prior in zip(desired,inherited))
            resource.setrlimit(kind,(min(capped),capped[1]))


def run(study,reg,phase,out,qualification=None):
    r=registration(reg,study);p=plan(study);q=None
    if study==STUDIES[0] and phase=='enumeration':
        if qualification is None:raise ValueError('qualification required')
        q=decode(read(qualification))
        check_qualification(q,r,reg)
    out=plain(out);out.mkdir(parents=True,exist_ok=False)
    write(out/'registration.json',read(reg));write(out/'plan.json',encode(p))
    if q is not None:write(out/'qualification.json',read(qualification))
    limits(p);begin=time.monotonic();started=datetime.now(timezone.utc).isoformat()
    try:
        report=generate(study,phase,out,p)
        if inputs(study)!=r['inputs']:raise ValueError('source drift during run')
        receipt={'format':'institutional-followup-receipt/v1','study':study,'phase':phase,'trust':TRUST,
                 'started_utc':started, 'inputs':r['inputs'],
                 'runtime':{'python':platform.python_version(),'system':platform.system(),'machine':platform.machine(),
                            'processes':1,'elapsed_seconds':round(time.monotonic()-begin,6),
                            'maxrss_platform_units':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss},
                 'outputs':{f.name:sha(f) for f in sorted(out.iterdir())}}
        write(out/'receipt.json',encode(receipt));return report
    except Exception as exc:
        write(out/'failure.json',encode({'status':'FAILED','error':repr(exc),'inputs':r['inputs']}));raise


def verify(out,replay=False):
    out=plain(out);r=decode(read(out/'receipt.json'));study=r['study'];p=plan(study)
    if set(r)!={'format','study','phase','trust','started_utc','inputs','runtime','outputs'} or r['phase'] not in ('smoke','enumeration'):
        raise ValueError('receipt schema')
    if r['runtime']['processes']!=1:raise ValueError('process limit')
    expected=DATA|{'plan.json','registration.json'}
    if study==STUDIES[0] and r['phase']=='enumeration':expected.add('qualification.json')
    if set(r['outputs'])!=expected or {f.name for f in out.iterdir()}!=expected|{'receipt.json'}:raise ValueError('output closure')
    if r['format']!='institutional-followup-receipt/v1' or r['trust']!=TRUST or r['inputs']!=inputs(study):raise ValueError('receipt mismatch')
    reg=registration(out/'registration.json',study)
    if 'qualification.json' in expected:
        check_qualification(decode(read(out/'qualification.json')),reg,out/'registration.json')
    if read(out/'plan.json')!=encode(p):raise ValueError('plan mismatch')
    for name,digest in r['outputs'].items():
        if sha(out/name)!=digest:raise ValueError('output hash mismatch: '+name)
    if replay:
        limits(p)
        with tempfile.TemporaryDirectory(prefix='nash-followup-replay-') as tmp:
            dest=Path(tmp).resolve();generate(study,r['phase'],dest,p)
            for name in DATA:
                if sha(dest/name)!=sha(out/name):raise ValueError('replay mismatch: '+name)
    return {'status':'PASS','study':study,'replay':replay,'outputs':len(expected),'trust':TRUST}


def main():
    parser=argparse.ArgumentParser();sub=parser.add_subparsers(dest='cmd',required=True)
    f=sub.add_parser('freeze');f.add_argument('--study',choices=STUDIES,required=True);f.add_argument('--out',type=Path,required=True)
    q=sub.add_parser('qualify');q.add_argument('--registration',type=Path,required=True);q.add_argument('--out',type=Path,required=True)
    r=sub.add_parser('run');r.add_argument('--study',choices=STUDIES,required=True);r.add_argument('--registration',type=Path,required=True);r.add_argument('--phase',choices=('smoke','enumeration'),required=True);r.add_argument('--out',type=Path,required=True);r.add_argument('--qualification',type=Path)
    v=sub.add_parser('verify');v.add_argument('--out',type=Path,required=True);v.add_argument('--replay',action='store_true')
    a=parser.parse_args()
    if a.cmd=='freeze':result=freeze(a.study,a.out)
    elif a.cmd=='qualify':
        limits(plan(STUDIES[0]));result=qualify(a.registration,a.out)
    elif a.cmd=='run':result=run(a.study,a.registration,a.phase,a.out,a.qualification)
    else:result=verify(a.out,a.replay)
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))


if __name__=='__main__':main()
