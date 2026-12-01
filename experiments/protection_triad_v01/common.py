"""Explicit integer cash and event ledger. No real-world calibration."""
from itertools import product
import json
from pathlib import Path

PLAN = json.loads(Path(__file__).with_name('plan.json').read_text(encoding='utf-8'))


def worlds(study):
    axes = PLAN['studies'][study]['axes']
    for i, values in enumerate(product(*axes.values())):
        yield f'w{i:04d}', dict(zip(axes, values))


def validate(study, w, profile, order):
    axes = PLAN['studies'][study]['axes']
    if set(w) != set(axes) or any(type(v) is not type(axes[k][0]) or v not in axes[k] for k, v in w.items()):
        raise ValueError('invalid world')
    if profile not in PLAN['profiles'] or order not in PLAN['orders']:
        raise ValueError('invalid profile/order')
    return PLAN['profiles'][profile]


def ordered(ids, order):
    return list(ids) if order == 'primary' else list(reversed(ids))


def case(group, deadline, eligible=True, applied=True):
    return dict(group=group, deadline=deadline, eligible=eligible, applied=applied,
                delivered=None, review_start=None, review_end=None, decision=None)


class Ledger:
    def __init__(self, accounts, cases, unit=1):
        self.initial = dict(accounts)
        self.cash = dict(accounts)
        self.cases = cases
        self.unit = unit
        self.events = []

    def emit(self, t, kind, **details):
        self.events.append(dict(t=t, kind=kind, **details))

    def pay(self, t, account, amount, purpose, beneficiary):
        assert type(amount) is int and amount >= 0 and self.cash.get(account, 0) >= amount
        self.cash[account] -= amount
        if amount:
            self.emit(t, 'pay', account=account, amount=amount, purpose=purpose, case=beneficiary)

    def transfer(self, t, src, dst, amount):
        assert type(amount) is int and amount >= 0 and self.cash.get(src, 0) >= amount
        self.cash[src] -= amount
        self.cash[dst] = self.cash.get(dst, 0) + amount
        self.emit(t, 'transfer', src=src, dst=dst, amount=amount)

    def deliver(self, t, ident):
        c = self.cases[ident]
        assert c['delivered'] is None and c['eligible']
        c['delivered'] = t
        self.emit(t, 'delivery', case=ident)

    def finish(self, diagnostics=None):
        assert all(v >= 0 for v in self.cash.values())
        paid = sum(e['amount'] for e in self.events if e['kind'] == 'pay')
        assert paid + sum(self.cash.values()) == sum(self.initial.values())
        targets = [c for c in self.cases.values() if c['group'] == 'target' and c['eligible']]
        ordinary = [c for c in self.cases.values() if c['group'] == 'ordinary']
        floors = [c for c in self.cases.values() if c['group'] == 'floor']
        on_time = lambda c: c['delivered'] is not None and c['delivered'] <= c['deadline']
        metrics = dict(target_on_time=sum(map(on_time, targets)),
                       target_late=sum(c['delivered'] is not None and not on_time(c) for c in targets),
                       target_unserved=sum(c['delivered'] is None for c in targets),
                       target_unsubmitted=sum(not c['applied'] for c in targets),
                       approved_unserved=sum(c['decision'] == 'approve' and c['delivered'] is None for c in targets),
                       target_wait_ticks=sum(c['delivered'] if c['delivered'] is not None else 8 for c in targets),
                       other_on_time=sum(map(on_time, ordinary)), floor_met=sum(map(on_time, floors)),
                       review_decisions=sum(c['decision'] is not None for c in self.cases.values()),
                       spent_units=paid, remaining_units=sum(self.cash.values()),
                       held_units=sum(v for k, v in self.cash.items() if k.startswith('hold:')),
                       unreleased_units=self.cash.get('unreleased', 0),
                       work_ticks=sum(e['kind'] == 'work' for e in self.events))
        for purpose in ('setup', 'review', 'service', 'continuation', 'support', 'staffing', 'floor'):
            metrics[purpose + '_units'] = sum(e['amount'] for e in self.events if e['kind'] == 'pay' and e['purpose'] == purpose)
        return dict(unit=self.unit, initial_accounts=self.initial, final_accounts=self.cash,
                    cases=self.cases, metrics=metrics, events=self.events, diagnostics=diagnostics or {})
