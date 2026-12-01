"""Post-hoc diagnostic of individual losses masked by aggregate service counts."""
import argparse
import gzip
import json
from pathlib import Path
from readout import ART, read, sha


def extract():
    result = dict(status='POSTHOC_DESCRIPTIVE', definition='11 versus 00; target_on_time increases, at least one previously timely ordinary case loses timely service, ordinary total does not fall.', studies={})
    for study in ('shared_setup', 'delivery_reservation', 'disagreement_continuity'):
        path = ART / '20261201_r1' / study
        receipt = read(path / 'receipt.json')
        assert sha(path / 'records.jsonl.gz') == receipt['files']['records.jsonl.gz']
        counts = {o: dict(pairs=0, masked_loss=0, first=None) for o in ('primary', 'reverse')}
        block = {}
        with gzip.open(path / 'records.jsonl.gz', 'rt', encoding='utf-8') as f:
            for line in f:
                row = json.loads(line); block[row['profile']] = row['result']
                if row['profile'] != 'label': continue
                a, b = block['11'], block['00']; tally = counts[row['order']]; tally['pairs'] += 1
                lost = []
                for i, old in b['cases'].items():
                    new = a['cases'][i]
                    if old['group'] == 'ordinary' and old['delivered'] is not None and old['delivered'] <= old['deadline']:
                        if new['delivered'] is None or new['delivered'] > new['deadline']: lost.append(i)
                if a['metrics']['target_on_time'] > b['metrics']['target_on_time'] and lost and a['metrics']['other_on_time'] >= b['metrics']['other_on_time']:
                    tally['masked_loss'] += 1
                    if tally['first'] is None:
                        tally['first'] = dict(world_id=row['world_id'], world=row['world'], lost=lost,
                                              baseline=b['cases'], combined=a['cases'])
                block = {}
        result['studies'][study] = dict(records_sha256=sha(path / 'records.jsonl.gz'), orders=counts)
    return result


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('--out', type=Path, required=True); a = p.parse_args()
    with a.out.open('x', encoding='utf-8') as f:
        json.dump(extract(), f, ensure_ascii=False, sort_keys=True, indent=2); f.write('\n')
