"""One registered CPU-only campaign; stop on failure, never retry or overwrite."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import resource
import shutil
import signal
import subprocess
import sys
import time

from common import PLAN
from run import ROOT, check_registration, digest, save


def stamp():
    return datetime.now(timezone.utc).isoformat()


def execute(registration):
    if platform.system() != 'Linux' or platform.node() != 'spiralreality':
        raise ValueError('registered Furnace host only')
    reg = check_registration(registration)
    if reg['run_id'] != '20261201_r1': raise ValueError('wrong registration')
    out = ROOT / 'artifacts/protection_triad_v01' / reg['run_id']
    out.mkdir(parents=True, exist_ok=False)
    logs = out / 'furnace'; logs.mkdir()
    bounds = PLAN['bounds']; affinity = sorted(os.sched_getaffinity(0))
    save(logs / 'host.json', dict(host=platform.node(), platform=platform.platform(), python=sys.version,
                                 source_commit=reg['source_commit'], registration_sha256=digest(registration),
                                 started_utc=stamp(), available_affinity=affinity, selected_cpu=affinity[0],
                                 disk_free_bytes=shutil.disk_usage(ROOT).free, bounds=bounds,
                                 inherited_limits={str(k): resource.getrlimit(k) for k in (resource.RLIMIT_AS, resource.RLIMIT_CPU, resource.RLIMIT_FSIZE)}))
    runner = 'experiments/protection_triad_v01/run.py'; auditor = 'experiments/protection_triad_v01/audit.py'
    stages = [('models_and_576_baselines', ['experiments/protection_triad_v01/test_models.py', '-v']),
              ('audit_negative_tests', ['experiments/protection_triad_v01/test_audit.py', '-v'])]
    for study in PLAN['studies']:
        path = str(out / study)
        stages.extend([(study + '_enumerate', [runner, 'run', '--study', study, '--registration', str(registration), '--out', path]),
                       (study + '_replay', [runner, 'replay', '--out', path]),
                       (study + '_audit', [auditor, '--out', path])])
    receipts = []

    def total_size():
        return sum(p.stat().st_size for p in out.rglob('*') if p.is_file())

    def restrict():
        os.sched_setaffinity(0, {affinity[0]})
        os.nice(max(0, bounds['nice'] - os.getpriority(os.PRIO_PROCESS, 0)))
        for which, requested in ((resource.RLIMIT_AS, bounds['memory_mib'] * 1024**2),
                                 (resource.RLIMIT_CPU, bounds['cpu_seconds']),
                                 (resource.RLIMIT_FSIZE, bounds['file_mib'] * 1024**2)):
            inherited = [v for v in resource.getrlimit(which) if v != resource.RLIM_INFINITY]
            limit = min([requested, *inherited])
            resource.setrlimit(which, (limit, limit))

    for stage, args in stages:
        if shutil.disk_usage(ROOT).free < bounds['min_free_gib'] * 1024**3:
            save(logs / 'failure.json', dict(stage=stage, reason='disk gate', retry=False)); return 1
        log = logs / (stage + '.log'); started = stamp(); tick = time.monotonic(); reason = None
        command = [sys.executable, *args]
        print('START ' + stage, flush=True)
        with log.open('xb') as stream:
            process = subprocess.Popen(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT,
                                       start_new_session=True, preexec_fn=restrict,
                                       env=os.environ | dict(PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1', CUDA_VISIBLE_DEVICES=''))
            while process.poll() is None:
                if time.monotonic() - tick > bounds['wall_seconds']: reason = 'wall ceiling'
                elif total_size() > bounds['total_output_mib'] * 1024**2: reason = 'campaign output ceiling'
                if reason:
                    os.killpg(process.pid, signal.SIGTERM)
                    try: process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        os.killpg(process.pid, signal.SIGKILL); process.wait()
                    break
                time.sleep(0.2)
        rc = process.returncode
        receipt = dict(stage=stage, command=command, started_utc=started, finished_utc=stamp(),
                       seconds=round(time.monotonic() - tick, 6), returncode=rc, stop_reason=reason,
                       log_sha256=digest(log), bytes=total_size(), bounds=bounds)
        save(logs / (stage + '.receipt.json'), receipt); receipts.append(receipt)
        print('END ' + stage + ' rc=' + str(rc), flush=True)
        if rc or reason:
            save(logs / 'failure.json', dict(stage=stage, returncode=rc, reason=reason, retry=False)); return 1
    save(logs / 'completion.json', dict(status='PASS', finished_utc=stamp(), stages=receipts,
                                       scope='Three F0 catalogues, exact replay, independent event and aggregate recount.'))
    return 0


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--registration', required=True, type=Path)
    sys.exit(execute(p.parse_args().registration))
