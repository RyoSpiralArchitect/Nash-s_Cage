"""One bounded, sequential Furnace campaign. No retry or mutation of old runs."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[2]
def stamp():return datetime.now(timezone.utc).isoformat()
def save(path,data):
    with path.open('x',encoding='utf-8') as f:json.dump(data,f,indent=2,sort_keys=True);f.write('\n')
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run-id',required=True);args=parser.parse_args()
    if args.run_id!='20261114_r2':raise ValueError('unregistered campaign id')
    if platform.system()!='Linux':raise ValueError('Furnace Linux only')
    batch=ROOT/'artifacts/institutional_followups_v01'/('furnace_'+args.run_id)
    batch.mkdir(parents=True,exist_ok=False)
    host={'host':platform.node(),'platform':platform.platform(),'python':sys.version,
          'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
          'affinity':sorted(os.sched_getaffinity(0)),'started_utc':stamp(),
          'disk_free_bytes':shutil.disk_usage(ROOT).free,'worker_processes':1,'nice':19,'gpu':False}
    save(batch/'host.json',host)
    runner='experiments/institutional_followups_v01/run.py';auditor='experiments/institutional_followups_v01/audit.py'
    w='waiting_components_v02';a='access_capacity_v01'
    def reg(s):return str(ROOT/'artifacts'/s/('registration_'+args.run_id)/'registration.json')
    def out(s):return str(ROOT/'artifacts'/s/('enumeration_'+args.run_id))
    q=str(batch/'qualification.json')
    stages=[('test_components',['experiments/'+w+'/test_model.py'],2048,256),
            ('test_capacity',['experiments/'+a+'/test_model.py'],1024,256),
            ('test_harness',['experiments/institutional_followups_v01/test_harness.py'],2048,256),
            ('qualify',[runner,'qualify','--registration',reg(w),'--out',q],2048,256)]
    for name in (a,w):
        ram,space=(1024,256) if name==a else (2048,2048)
        command=[runner,'run','--study',name,'--registration',reg(name),'--phase','enumeration','--out',out(name)]
        if name==w:command+=['--qualification',q]
        stages.extend([(name+'_run',command,ram,space),
                       (name+'_replay',[runner,'verify','--out',out(name),'--replay'],ram,space),
                       (name+'_audit',[auditor,'--out',out(name)],ram,space)])
    receipts=[]
    for name,args,ram,space in stages:
        started=stamp();before=time.monotonic();log=batch/(name+'.log')
        command=['timeout','-k','10s','1800s',sys.executable,*args]
        def bound():
            os.nice(19)
            resource.setrlimit(resource.RLIMIT_AS,(ram*1024**2,)*2)
            resource.setrlimit(resource.RLIMIT_CPU,(1800,1805))
            resource.setrlimit(resource.RLIMIT_FSIZE,(space*1024**2,)*2)
        if shutil.disk_usage(ROOT).free<3*1024**3:
            save(batch/'failure.json',{'stage':name,'reason':'less than 3 GiB free; stopped without retry'})
            return 1
        print('START '+name,flush=True)
        with log.open('xb') as f:
            result=subprocess.run(command,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,preexec_fn=bound,
                                  env=os.environ|{'PYTHONUTF8':'1','PYTHONDONTWRITEBYTECODE':'1','CUDA_VISIBLE_DEVICES':''})
        record={'stage':name,'command':command,'started_utc':started,'finished_utc':stamp(),
                'elapsed_seconds':round(time.monotonic()-before,6),'returncode':result.returncode,
                'max_seconds':1800,'max_memory_mib':ram,'max_file_mib':space,
                'log_sha256':digest(log),'disk_free_bytes':shutil.disk_usage(ROOT).free}
        save(batch/(name+'.receipt.json'),record);receipts.append(record)
        print('END '+name+' rc='+str(result.returncode)+' seconds='+str(record['elapsed_seconds']),flush=True)
        if result.returncode:
            save(batch/'failure.json',{'stage':name,'returncode':result.returncode,'no_automatic_retry':True})
            return result.returncode
    save(batch/'completion.json',{'status':'PASS','finished_utc':stamp(),'stages':receipts,
         'scope':'Two separate F0 catalogues plus engineering qualification, replay, and event recount.'})
    return 0

if __name__=='__main__':sys.exit(main())
