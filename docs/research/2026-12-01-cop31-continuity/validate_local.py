"""Post-run transport verification and local replays, preserving command receipts."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / 'artifacts/protection_triad_v01/local_validation_20261201'


def save(path, value):
    with path.open('x', encoding='utf-8') as f:
        json.dump(value, f, indent=2, sort_keys=True); f.write('\n')


def main():
    OUT.mkdir(exist_ok=False)
    base = ROOT / 'artifacts/protection_triad_v01/20261201_r1'
    stages = [('new_tests', [sys.executable, '-m', 'unittest', 'discover', '-s', 'experiments/protection_triad_v01', '-p', 'test_*.py', '-v']),
              ('root_verify', ['make', 'verify'])]
    for study in ('shared_setup', 'delivery_reservation', 'disagreement_continuity'):
        stages += [(study + '_replay', [sys.executable, 'experiments/protection_triad_v01/run.py', 'replay', '--out', str(base / study)]),
                   (study + '_audit', [sys.executable, 'experiments/protection_triad_v01/audit.py', '--out', str(base / study)])]
    receipts = []
    for label, command in stages:
        tick = time.monotonic(); path = OUT / (label + '.log')
        with path.open('xb') as stream:
            process = subprocess.run(command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        record = dict(stage=label, command=command, returncode=process.returncode,
                      elapsed_seconds=time.monotonic() - tick, log_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        save(OUT / (label + '.receipt.json'), record); receipts.append(record)
        print(label + ': ' + str(process.returncode), flush=True)
        if process.returncode:
            save(OUT / 'failure.json', record); return process.returncode
    save(OUT / 'completion.json', dict(status='PASS', platform=platform.platform(), python=sys.version,
                                      finished_utc=datetime.now(timezone.utc).isoformat(), stages=receipts))
    return 0


if __name__ == '__main__': sys.exit(main())
