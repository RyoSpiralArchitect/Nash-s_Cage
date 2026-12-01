"""New-only registration, streaming enumeration, and exact replay."""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import importlib
import json
from pathlib import Path
import subprocess
import sys
import time

from common import PLAN, worlds

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent


def canonical(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def digest(p):
    h = hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def save(p, obj):
    with Path(p).open('x', encoding='utf-8') as f:
        f.write(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n')


def closure():
    files = list(HERE.glob('*.py')) + [HERE / 'plan.json']
    files += list((ROOT / 'docs/research/2026-12-01-cop31-continuity').glob('*.ja.md'))
    files += [ROOT / 'experiments/access_capacity_v01/model.py']
    # Post-run readouts must not silently join or change the registered closure.
    files = [p for p in files if p.name not in ('RESULTS.ja.md',)]
    return {str(p.relative_to(ROOT)): digest(p) for p in sorted(files)}


def check_registration(path):
    reg = json.loads(Path(path).read_text(encoding='utf-8'))
    assert reg['plan'] == PLAN
    assert reg['axis_orders'] == {s: list(v['axes']) for s, v in PLAN['studies'].items()}
    assert reg['profile_order'] == list(PLAN['profiles'])
    assert reg['closure'] == closure(), 'registered source closure changed'
    subprocess.run(['git', 'merge-base', '--is-ancestor', reg['source_commit'], 'HEAD'], cwd=ROOT, check=True)
    for name, expected in reg['closure'].items():
        original = subprocess.check_output(['git', 'show', reg['source_commit'] + ':' + name], cwd=ROOT)
        assert hashlib.sha256(original).hexdigest() == expected, 'registration disagrees with source commit'
    return reg


def fresh_summary(study):
    return dict(study=study, claim=PLAN['claim'], worlds=PLAN['studies'][study]['worlds'], records=0, contrasts={})


def aggregate(summary, ident, order, arms):
    summary['records'] += len(arms)
    for treatment, baseline in PLAN['contrasts']:
        key = f'{order}:{treatment}-{baseline}'
        d = summary['contrasts'].setdefault(key, dict(pairs=0, metrics={}, target_gain_other_loss=0,
                                                     target_gain_no_other_loss=0, first_gain_other_loss=None))
        d['pairs'] += 1
        a, b = arms[treatment], arms[baseline]
        for m, value in a['metrics'].items():
            v = d['metrics'].setdefault(m, dict(increased=0, decreased=0, tied=0, first_increase=None, first_decrease=None))
            direction = 'increased' if value > b['metrics'][m] else 'decreased' if value < b['metrics'][m] else 'tied'
            v[direction] += 1
            if direction != 'tied':
                witness = 'first_increase' if direction == 'increased' else 'first_decrease'
                if v[witness] is None:
                    v[witness] = dict(world_id=ident, before=b['metrics'][m], after=value)
        other_loss = any(c['group'] == 'ordinary' and c['delivered'] is not None and c['delivered'] <= c['deadline']
                         and (a['cases'][i]['delivered'] is None or a['cases'][i]['delivered'] > c['deadline'])
                         for i, c in b['cases'].items())
        if a['metrics']['target_on_time'] > b['metrics']['target_on_time']:
            d['target_gain_other_loss' if other_loss else 'target_gain_no_other_loss'] += 1
            if other_loss and d['first_gain_other_loss'] is None:
                d['first_gain_other_loss'] = ident


def batches(study):
    model = importlib.import_module(study)
    for ident, w in worlds(study):
        for order in PLAN['orders']:
            arms = {p: model.simulate(w, p, order) for p in PLAN['profiles']}
            assert arms['00'] == arms['label']
            yield ident, w, order, arms


def freeze(out):
    source = closure()
    subprocess.run(['git', 'diff', '--exit-code', 'HEAD', '--', *source], cwd=ROOT, check=True)
    tracked = set(subprocess.check_output(['git', 'ls-files'], cwd=ROOT, text=True).splitlines())
    assert set(source) <= tracked, 'commit all closure files before registration'
    for study, specification in PLAN['studies'].items():
        n = sum(1 for _ in worlds(study))
        assert n == specification['worlds'] and n * 10 == specification['records']
    save(out, dict(run_id='20261201_r1', registered_utc=datetime.now(timezone.utc).isoformat(),
                   source_commit=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
                   plan=PLAN, closure=source,
                   axis_orders={s: list(v['axes']) for s, v in PLAN['studies'].items()},
                   profile_order=list(PLAN['profiles']), no_new_arm_enumeration_before_registration=True,
                   development_exposure='Hand fixtures and legacy-baseline qualification; no confirmatory real-world claims.'))


def enumerate_study(study, reg_path, out):
    reg = check_registration(reg_path)
    actual = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    assert actual == reg['source_commit'], 'enumeration requires exact registered commit'
    out.mkdir(parents=True, exist_ok=False)
    save(out / 'registration.json', reg)
    summary = fresh_summary(study); started = time.monotonic()
    with (out / 'records.jsonl.gz').open('xb') as raw:
        with gzip.GzipFile(filename='', mode='wb', fileobj=raw, mtime=0) as f:
            for ident, w, order, arms in batches(study):
                aggregate(summary, ident, order, arms)
                for p, result in arms.items():
                    row = dict(study=study, world_id=ident, world=w, order=order, profile=p, result=result)
                    f.write((canonical(row) + '\n').encode('utf-8'))
                assert raw.tell() <= PLAN['bounds']['file_mib'] * 1024**2
    assert summary['records'] == PLAN['studies'][study]['records']
    save(out / 'summary.json', summary)
    save(out / 'receipt.json', dict(status='COMPLETE', study=study, records=summary['records'],
                                  elapsed_seconds=round(time.monotonic() - started, 6),
                                  files={p.name: digest(p) for p in sorted(out.iterdir())}))
    print(canonical(dict(study=study, records=summary['records'], status='COMPLETE')))


def replay(out):
    reg = check_registration(out / 'registration.json')
    receipt = json.loads((out / 'receipt.json').read_text(encoding='utf-8'))
    for name, expected in receipt['files'].items():
        assert digest(out / name) == expected, name
    study = receipt['study']; summary = fresh_summary(study)
    with gzip.open(out / 'records.jsonl.gz', 'rt', encoding='utf-8') as f:
        for ident, w, order, arms in batches(study):
            aggregate(summary, ident, order, arms)
            for p, result in arms.items():
                expected = dict(study=study, world_id=ident, world=w, order=order, profile=p, result=result)
                assert f.readline() == canonical(expected) + '\n', (ident, order, p)
        assert not f.read(1), 'extra rows'
    assert summary == json.loads((out / 'summary.json').read_text(encoding='utf-8'))
    assert summary['records'] == reg['plan']['studies'][study]['records']
    print(canonical(dict(status='EXACT_REPLAY_PASS', study=study, records=summary['records'])))


def main():
    p = argparse.ArgumentParser(); sub = p.add_subparsers(dest='command', required=True)
    f = sub.add_parser('freeze'); f.add_argument('--out', type=Path, required=True)
    r = sub.add_parser('run'); r.add_argument('--study', choices=PLAN['studies'], required=True)
    r.add_argument('--registration', type=Path, required=True); r.add_argument('--out', type=Path, required=True)
    v = sub.add_parser('replay'); v.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    if a.command == 'freeze': freeze(a.out)
    elif a.command == 'run': enumerate_study(a.study, a.registration, a.out)
    else: replay(a.out)


if __name__ == '__main__':
    main()
