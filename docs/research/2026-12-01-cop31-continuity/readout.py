"""Post-enumeration extraction; never imports or executes a simulator.

The six contrasts were registered. Factor-stratified counts below are explicitly
post-hoc descriptive diagnostics, not a newly selected primary population.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ART = ROOT / 'artifacts/protection_triad_v01'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1048576), b''): h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def extract():
    reg_path = ART / 'registration_20261201_r1.json'; reg = read(reg_path)
    batch = ART / reg['run_id']; completion = read(batch / 'furnace/completion.json')
    assert completion['status'] == 'PASS' and len(completion['stages']) == 11
    for step in completion['stages']:
        assert step['returncode'] == 0 and step['stop_reason'] is None
        assert step == read(batch / 'furnace' / (step['stage'] + '.receipt.json'))
        assert sha(batch / 'furnace' / (step['stage'] + '.log')) == step['log_sha256']
    assert read(batch / 'furnace/host.json')['registration_sha256'] == sha(reg_path)
    result = dict(source_commit=reg['source_commit'], registration_sha256=sha(reg_path),
                  claim=reg['plan']['claim'], studies={}, posthoc_strata=True)
    for study in reg['plan']['studies']:
        path = batch / study; receipt = read(path / 'receipt.json')
        assert read(path / 'registration.json') == reg
        for name, value in receipt['files'].items(): assert sha(path / name) == value
        summary = read(path / 'summary.json')
        chosen = set()
        for key, contrast in summary['contrasts'].items():
            for metric in ('target_on_time', 'other_on_time'):
                for direction in ('first_increase', 'first_decrease'):
                    witness = contrast['metrics'][metric][direction]
                    if witness: chosen.add((witness['world_id'], key.split(':')[0]))
            if contrast['first_gain_other_loss']:
                chosen.add((contrast['first_gain_other_loss'], key.split(':')[0]))
        witnesses = {}; strata = {}; block = {}; count = 0
        with gzip.open(path / 'records.jsonl.gz', 'rt', encoding='utf-8') as f:
            for line in f:
                row = json.loads(line); count += 1
                key = (row['world_id'], row['order'])
                if key in chosen:
                    witness = witnesses.setdefault(':'.join(key), dict(world=row['world'], profiles={}))
                    witness['profiles'][row['profile']] = row['result']
                block[row['profile']] = row['result']
                if row['profile'] != reg['profile_order'][-1]: continue
                for a, b in reg['plan']['contrasts']:
                    for axis, value in row['world'].items():
                        key = f"{row['order']}:{a}-{b}:{axis}={value}"
                        s = strata.setdefault(key, dict(increased=0, decreased=0, tied=0, pairs=0))
                        delta = block[a]['metrics']['target_on_time'] - block[b]['metrics']['target_on_time']
                        s['increased' if delta > 0 else 'decreased' if delta < 0 else 'tied'] += 1
                        s['pairs'] += 1
                block = {}
        assert count == receipt['records'] and not block
        result['studies'][study] = dict(records=count, records_sha256=sha(path / 'records.jsonl.gz'),
                                        summary=summary, witnesses=witnesses, posthoc_strata=strata)
    assert sum(s['records'] for s in result['studies'].values()) == 35280
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--out', type=Path, required=True); args = p.parse_args()
    extracted = extract()
    with args.out.open('x', encoding='utf-8') as f:
        json.dump(extracted, f, ensure_ascii=False, indent=2, sort_keys=True); f.write('\n')
    print('PASS: readout and transport hashes; 35280 existing records, no simulation')
