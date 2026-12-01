"""Shared technology costs and cash pooling are different factors."""
from common import Ledger, case, ordered, validate


def simulate(w, profile, order):
    shared, pooled = validate('shared_setup', w, profile, order)
    h = w['H']; ids = [f'T{i}' for i in range(h)]; ranking = ordered(ids, order)
    free = {i: (w['wealth'] - 1) * h for i in ids}
    if w['liquidity'] != 'equal':
        free = dict.fromkeys(ids, 0)
        free[ids[0 if w['liquidity'] == 'first' else -1]] = h * h * (w['wealth'] - 1)
    cases = {i: case('target', w['D']) for i in ids}
    cases.update({f'F{i}': case('floor', 0) for i in range(h)})
    cases.update({f'R{i}': case('ordinary', 8) for i in range(h)})
    ledger = Ledger({i: free[i] + h for i in ids}, cases, unit=h)
    for i in range(h):
        ledger.pay(0, ids[i], h, 'floor', f'F{i}'); ledger.deliver(0, f'F{i}')

    def pay(t, who, amount, purpose, beneficiary):
        payers = ranking if pooled else [who]
        if sum(ledger.cash[i] for i in payers) < amount:
            return False
        for i in payers:
            debit = min(amount, ledger.cash[i])
            ledger.pay(t, i, debit, purpose, beneficiary); amount -= debit
        assert amount == 0
        return True

    installed = dict.fromkeys(ids, False)
    if shared:
        total = (1 + w['coordination']) * h
        feasible = sum(ledger.cash.values()) >= total if pooled else all(ledger.cash[i] >= 1 + w['coordination'] for i in ids)
        if feasible:
            if pooled:
                assert pay(0, ids[0], total, 'setup', 'cohort')
            else:
                for i in ids:
                    assert pay(0, i, 1 + w['coordination'], 'setup', 'cohort')
            installed = dict.fromkeys(ids, True)
    else:
        for i in ranking:
            installed[i] = pay(0, i, h, 'setup', i)
    start = 1 + (w['coordination'] if shared else 0)
    for t in range(1, 9):
        capacity = w['capacity'] if t >= start else 0
        for i in ranking:
            if capacity and installed[i] and cases[i]['delivered'] is None and pay(t, i, h, 'service', i):
                ledger.emit(t, 'work', worker=str(w['capacity'] - capacity), case=i, phase='service')
                ledger.deliver(t, i); capacity -= 1
    for i in ranking:
        r = 'R' + i[1:]
        if pay(8, i, h, 'continuation', r):
            ledger.deliver(8, r)
    return ledger.finish(dict(installed=installed, continuation_external_capacity=True))
