"""Exogenous agreement and cash clocks; no bargaining or equilibrium model."""
from common import Ledger, case, ordered, validate


def simulate(w, profile, order):
    split, reserve = validate('disagreement_continuity', w, profile, order)
    targets = [f'T{i}' for i in range(4)]
    ranking = ordered(targets + ['R1', 'R2'], order)
    cases = {i: case('target', w['D']) for i in targets}
    cases.update(R0=case('floor', 1), R1=case('ordinary', 2), R2=case('ordinary', w['D']))
    ledger = Ledger(dict(free=w['F'], unreleased=w['B'] - w['F'], floor=1), cases)
    effective = bool(split and ledger.cash['free'] >= w['setup'])
    if effective:
        ledger.pay(0, 'free', w['setup'], 'setup', 'protocol')
    old = set(targets[:w['authorized']])
    if reserve:
        for i in ranking:
            if i in old and ledger.cash['free']:
                ledger.transfer(0, 'free', 'hold:' + i, 1)
    for t in range(1, 9):
        if t == w['funding_at']:
            ledger.transfer(t, 'unreleased', 'free', ledger.cash['unreleased'])
        if t == 1:
            ledger.pay(t, 'floor', 1, 'floor', 'R0'); ledger.deliver(t, 'R0')
        ready = []
        for i in ranking:
            if cases[i]['delivered'] is not None:
                continue
            authorized = i not in targets or i in old or t >= w['agreement_at']
            gate = i not in targets or t >= w['agreement_at'] or (effective and i in old)
            if authorized and gate:
                ready.append(i)
        ready.sort(key=lambda i: (cases[i]['deadline'], ranking.index(i)))
        worker = 0
        for i in ready:
            account = 'hold:' + i if ledger.cash.get('hold:' + i, 0) else 'free'
            if worker == w['capacity'] or ledger.cash[account] < 1:
                continue
            ledger.pay(t, account, 1, 'service', i)
            ledger.emit(t, 'work', worker=str(worker), case=i, phase='service')
            ledger.deliver(t, i); worker += 1
    return ledger.finish(dict(split_implemented=effective, authorized_before_agreement=sorted(old)))
