"""Post-run descriptive extraction only. No model import, new run, or tuning."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[3]
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',type=Path,default=Path(__file__).with_name('READOUT.json'))
    args=parser.parse_args()
    report={'status':'DESCRIPTIVE_POST_RUN_EXTRACTION','new_simulations':0,'studies':{}}
    for study in ('waiting_components_v02','access_capacity_v01'):
        directory=ROOT/'artifacts'/study/'enumeration_20261114_r2'
        p,s=read(directory/'plan.json'),read(directory/'summary.json')
        waiting=study.startswith('waiting')
        witnesses=read(directory/'witnesses.json')
        if waiting:
            pairs={tuple((c['lhs'],c['rhs'])):c['id'] for c in p['contrasts']}
            ids=[pairs[tuple(x)] for x in p['primary_pairs']]
            ids.append(pairs[('r1_dual_q1_c0','r1_self_q1_c0')])
            entry={'records':s['records'],'primary_pairs':[c for c in p['contrasts'] if c['id'] in ids],
                'all_world_metrics':{c:s['totals']['fixed/all'][c] for c in ids},
                'gains':{c:s['target_gain_partitions'][c] for c in ids},
                'route_diagnostics':{c:s['route_inclusion_diagnostics'].get(c) for c in ids}}
            wanted={('fixed','c58','other_completed'),('fixed','c61','target_on_time'),('fixed','c56','target_on_time')}
        else:
            entry={'records':s['records'],'primary_class':s['primary'],
                   'all_world_metrics':{o:s['totals'][o+'/all'] for o in p['orders']},'primary_worlds':[]}
            wanted={('primary','T_a1','target_on_time'),('primary','A_ready','target_on_time'),('reverse','A_base','target_on_time')}
        selections={}
        for order,c,metric in sorted(wanted):
            key='/'.join((order,c,metric,'negative'))
            selections[key]=witnesses[key]['world_id']
        entry['first_negative_traces']={}
        with gzip.open(directory/'worlds.jsonl.gz','rt',encoding='utf-8') as f:
            for line in f:
                row=json.loads(line);w=row['world'];o=row['order']
                if not waiting and w['q']==3 and w['D']<6 and w['D']<4*w['w']+w['q']+w['L']<=w['B']:
                    entry['primary_worlds'].append({'world_id':row['world_id'],'order':o,'world':w,
                        'metrics':{k:v['metrics'] for k,v in row['profiles'].items()}})
                for key,wid in selections.items():
                    order,c,metric,_=key.split('/')
                    if row['world_id']!=wid or order!=o:continue
                    if waiting:
                        contrast=next(x for x in p['contrasts'] if x['id']==c);arms=[contrast['lhs'],contrast['rhs']]
                    else:arms={'T_a1':['a1_ready','a1_delayed'],'A_ready':['a1_ready','a0_ready'],'A_base':['a1_base','a0_base']}[c]
                    entry['first_negative_traces'][key]={'world_id':wid,'world':w,'order':o,
                        'profiles':{k:row['profiles'][k] for k in arms}}
                if waiting and len(entry['first_negative_traces'])==len(selections):break
        assert len(entry['first_negative_traces'])==len(selections)
        entry['artifact_sha256']={name:sha(directory/name) for name in ('worlds.jsonl.gz','summary.json','receipt.json','registration.json')}
        entry['runtime']=read(directory/'receipt.json')['runtime']
        report['studies'][study]=entry
    campaigns={}
    for run_id in ('20261114','20261114_r2'):
        batch=ROOT/'artifacts/institutional_followups_v01'/('furnace_'+run_id)
        stages=[]
        for path in sorted(batch.glob('*.receipt.json')):
            r=read(path);assert sha(batch/(r['stage']+'.log'))==r['log_sha256'];stages.append(r)
        campaigns[run_id]={'host':read(batch/'host.json'),'stages':stages,
            'disposition':read(batch/('failure.json' if run_id=='20261114' else 'completion.json'))}
        for study in ('waiting_components_v02','access_capacity_v01'):
            reg=read(ROOT/'artifacts'/study/('registration_'+run_id)/'registration.json')
            for path,digest in reg['inputs'].items():
                content=subprocess.check_output(['git','show',reg['source_commit']+':'+path],cwd=ROOT)
                assert hashlib.sha256(content).hexdigest()==digest
    report['campaigns']=campaigns
    report['qualification']=read(ROOT/'artifacts/institutional_followups_v01/furnace_20261114_r2/qualification.json')
    destination=args.out
    with destination.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,sort_keys=True,indent=2);f.write('\n')
    print(str(destination))

if __name__=='__main__':main()
