"""Independent event/aggregate recount: imports no runner, ledger, or world model.

This checks emitted accounts, work, cases, complete catalogue and all summaries.
It is not an independently identified model of actual institutions.
"""
import argparse
import gzip
import hashlib
from itertools import product
import json
from pathlib import Path


def audit_result(study, w, profile, order, result):
    def make(group, deadline, eligible=True, applied=True):
        return dict(group=group, deadline=deadline, eligible=eligible, applied=applied,
                    delivered=None, review_start=None, review_end=None, decision=None)
    if study == 'shared_setup':
        h = w['H']; unit = h
        states = {f'T{i}': make('target', w['D']) for i in range(h)}
        states.update({f'F{i}': make('floor', 0) for i in range(h)})
        states.update({f'R{i}': make('ordinary', 8) for i in range(h)})
        free = {f'T{i}': (w['wealth'] - 1) * h for i in range(h)}
        if w['liquidity'] != 'equal':
            free = dict.fromkeys(free, 0)
            free[f"T{0 if w['liquidity'] == 'first' else h - 1}"] = h * h * (w['wealth'] - 1)
        accounts = {k: v + h for k, v in free.items()}
    elif study == 'delivery_reservation':
        unit = 1
        states = {f'T{i}': make('target', w['D'], i < w['q'], bool(w['assistance'] or i == 0)) for i in range(4)}
        states.update({f'R{i}': make('floor' if i == 0 else 'ordinary', 1 if i == 0 else w['D']) for i in range(w['L'])})
        accounts = dict(free=w['B'], support=1, staffing=2)
    elif study == 'disagreement_continuity':
        unit = 1
        states = {f'T{i}': make('target', w['D']) for i in range(4)}
        states.update(R0=make('floor', 1), R1=make('ordinary', 2), R2=make('ordinary', w['D']))
        accounts = dict(free=w['F'], unreleased=w['B'] - w['F'], floor=1)
    else:
        raise ValueError('unknown study')
    assert result['unit'] == unit and result['initial_accounts'] == accounts
    initial = sum(accounts.values()); paid = 0; last = 0
    purposes = dict.fromkeys(('setup', 'review', 'service', 'continuation', 'support', 'staffing', 'floor'), 0)
    per_case = {}; slots = {}; active = {}; used = set(); work_count = 0
    for e in result['events']:
        t, kind = e['t'], e['kind']
        assert type(t) is int and last <= t <= 8
        last = t
        if kind == 'pay':
            amount = e['amount']; account = e['account']
            assert type(amount) is int and amount > 0 and accounts[account] >= amount
            assert account != 'unreleased', 'unreceived funding is not spendable'
            if account in ('support', 'staffing', 'floor'): assert e['purpose'] == account
            if account.startswith('hold:'): assert account[5:] == e['case']
            accounts[account] -= amount; paid += amount; purposes[e['purpose']] += amount
            key = (e['case'], e['purpose']); per_case[key] = per_case.get(key, 0) + amount
        elif kind == 'transfer':
            n = e['amount']; src = e['src']; dst = e['dst']
            assert type(n) is int and n >= 0 and accounts[src] >= n and src != dst
            assert study != 'shared_setup'
            if src == 'unreleased':
                assert study == 'disagreement_continuity' and dst == 'free' and t == w['funding_at']
            else:
                assert (src == 'free' and dst.startswith('hold:')) or (src.startswith('hold:') and dst == 'free')
            accounts[src] -= n; accounts[dst] = accounts.get(dst, 0) + n
        elif kind == 'book':
            assert study == 'delivery_reservation' and e['slot'] not in slots and t < e['slot'] <= 8
            assert e['case'] not in slots.values()
            slots[e['slot']] = e['case']
        elif kind == 'unbook':
            assert slots[e['slot']] == e['case']
            del slots[e['slot']]
            if e['reason'] == 'deny': assert states[e['case']]['decision'] == 'deny'
            else: assert e['slot'] == t
        elif kind == 'start':
            assert study == 'delivery_reservation' and e['worker'] not in active
            duration = w['w'] if e['phase'] == 'review' else 1
            assert e['duration'] == duration
            active[e['worker']] = dict(case=e['case'], phase=e['phase'], left=duration)
            if e['phase'] == 'review':
                if e['worker'] == 'base': assert not any(s in slots for s in range(t, t + duration))
                st = states[e['case']]
                assert st['applied'] and st['review_start'] is None
                st['review_start'] = t
        elif kind == 'work':
            assert (t, e['worker']) not in used
            used.add((t, e['worker'])); work_count += 1
            if study == 'delivery_reservation':
                job = active[e['worker']]
                assert job['case'] == e['case'] and job['phase'] == e['phase'] and job['left'] > 0
                job['left'] -= 1
                if e['worker'] == 'extra':
                    assert w['capacity'] != 'base' and t >= (1 if w['capacity'] == 'ready' else 6) and e['phase'] == 'review'
                else: assert e['worker'] == 'base'
            else:
                assert 0 <= int(e['worker']) < w['capacity'] and e['phase'] == 'service'
        elif kind == 'decision':
            st = states[e['case']]
            assert study == 'delivery_reservation' and st['review_end'] is None
            assert st['review_start'] is not None and t == st['review_start'] + w['w'] - 1
            assert e['decision'] == ('approve' if st['eligible'] else 'deny')
            st['review_end'] = t; st['decision'] = e['decision']
        elif kind == 'finish':
            job = active.pop(e['worker'])
            assert job['left'] == 0 and job['case'] == e['case'] and job['phase'] == e['phase']
        elif kind == 'delivery':
            i = e['case']; st = states[i]
            assert st['delivered'] is None and st['eligible']
            if st['group'] == 'target' and study == 'delivery_reservation':
                assert st['decision'] == 'approve' and st['review_end'] < t
            if st['group'] == 'target' and study == 'disagreement_continuity':
                old = int(i[1:]) < w['authorized']
                split = profile in ('10', '11') and w['F'] >= w['setup']
                assert old or t >= w['agreement_at']
                assert t >= w['agreement_at'] or (split and old)
            purpose = 'floor' if st['group'] == 'floor' else 'continuation' if study == 'shared_setup' and st['group'] == 'ordinary' else 'service'
            assert per_case.get((i, purpose), 0) == unit
            st['delivered'] = t
        else:
            raise AssertionError('unknown event ' + kind)
        assert min(accounts.values()) >= 0 and sum(accounts.values()) + paid == initial
    assert accounts == result['final_accounts'] and states == result['cases']
    assert all(st['delivered'] == st['deadline'] for st in states.values() if st['group'] == 'floor')
    if study == 'delivery_reservation':
        for i, st in states.items():
            if st['review_start'] is not None: assert per_case[(i, 'review')] == w['w']
        assert {k: v for k, v in result['diagnostics']['busy'].items() if v is not None} == active
        assert {int(k): v for k, v in result['diagnostics']['bookings'].items()} == slots
    else:
        assert not active and not slots
    metrics = dict(target_on_time=0, target_late=0, target_unserved=0, target_unsubmitted=0,
                   approved_unserved=0, target_wait_ticks=0, other_on_time=0, floor_met=0,
                   review_decisions=0, spent_units=paid, remaining_units=sum(accounts.values()),
                   held_units=sum(v for k, v in accounts.items() if k.startswith('hold:')),
                   unreleased_units=accounts.get('unreleased', 0), work_ticks=work_count)
    for st in states.values():
        t = st['delivered']; timely = t is not None and t <= st['deadline']
        metrics['review_decisions'] += int(st['decision'] is not None)
        if st['group'] == 'target' and st['eligible']:
            metrics['target_on_time'] += int(timely)
            metrics['target_late'] += int(t is not None and not timely)
            metrics['target_unserved'] += int(t is None)
            metrics['target_unsubmitted'] += int(not st['applied'])
            metrics['approved_unserved'] += int(st['decision'] == 'approve' and t is None)
            metrics['target_wait_ticks'] += 8 if t is None else t
        elif st['group'] == 'ordinary': metrics['other_on_time'] += int(timely)
        elif st['group'] == 'floor': metrics['floor_met'] += int(timely)
    metrics.update({k + '_units': v for k, v in purposes.items()})
    assert metrics == result['metrics'], 'metric mismatch'
    return metrics


def recount_group(summary, plan, ident, order, arms):
    summary['records'] += len(arms)
    assert arms['00'] == arms['label']
    for a_id, b_id in plan['contrasts']:
        a, b = arms[a_id], arms[b_id]
        key = order + ':' + a_id + '-' + b_id
        if key not in summary['contrasts']:
            summary['contrasts'][key] = dict(pairs=0, metrics={}, target_gain_other_loss=0,
                                             target_gain_no_other_loss=0, first_gain_other_loss=None)
        row = summary['contrasts'][key]; row['pairs'] += 1
        for metric in a['metrics']:
            before = b['metrics'][metric]; after = a['metrics'][metric]
            if metric not in row['metrics']:
                row['metrics'][metric] = dict(increased=0, decreased=0, tied=0, first_increase=None, first_decrease=None)
            tally = row['metrics'][metric]
            if after == before: tally['tied'] += 1
            else:
                higher = after > before
                tally['increased' if higher else 'decreased'] += 1
                first = 'first_increase' if higher else 'first_decrease'
                if tally[first] is None: tally[first] = dict(world_id=ident, before=before, after=after)
        if a['metrics']['target_on_time'] > b['metrics']['target_on_time']:
            lost = []
            for i, old in b['cases'].items():
                new = a['cases'][i]
                if old['group'] == 'ordinary' and old['delivered'] is not None and old['delivered'] <= old['deadline']:
                    if new['delivered'] is None or new['delivered'] > new['deadline']: lost.append(i)
            if lost:
                row['target_gain_other_loss'] += 1
                if row['first_gain_other_loss'] is None: row['first_gain_other_loss'] = ident
            else: row['target_gain_no_other_loss'] += 1


def audit(out):
    reg = json.loads((out / 'registration.json').read_text(encoding='utf-8')); plan = reg['plan']
    receipt = json.loads((out / 'receipt.json').read_text(encoding='utf-8')); study = receipt['study']
    for name, expected in receipt['files'].items():
        h = hashlib.sha256()
        with (out / name).open('rb') as f:
            for block in iter(lambda: f.read(1048576), b''): h.update(block)
        assert h.hexdigest() == expected
    axes = plan['studies'][study]['axes']
    # plan.json's axis order is insertion order, retained separately below because
    # registration serialization sorts dictionaries.
    keys = reg['axis_orders'][study]
    summary = dict(study=study, claim=plan['claim'], worlds=plan['studies'][study]['worlds'], records=0, contrasts={})
    with gzip.open(out / 'records.jsonl.gz', 'rt', encoding='utf-8') as f:
        for index, values in enumerate(product(*(axes[k] for k in keys))):
            ident = f'w{index:04d}'; w = dict(zip(keys, values))
            for order in plan['orders']:
                arms = {}
                for p in reg['profile_order']:
                    row = json.loads(next(f))
                    assert {k: row[k] for k in ('study', 'world_id', 'world', 'order', 'profile')} == dict(study=study, world_id=ident, world=w, order=order, profile=p)
                    audit_result(study, w, p, order, row['result']); arms[p] = row['result']
                recount_group(summary, plan, ident, order, arms)
        assert not f.read(1)
    assert summary == json.loads((out / 'summary.json').read_text(encoding='utf-8'))
    assert summary['records'] == plan['studies'][study]['records'] == receipt['records']
    print(json.dumps(dict(status='INDEPENDENT_EVENT_RECOUNT_PASS', study=study, records=summary['records']), sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('--out', required=True, type=Path)
    audit(parser.parse_args().out)
