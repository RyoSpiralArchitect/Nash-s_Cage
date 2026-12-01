"""Cash and calendar reservations added to the preserved access-capacity assay."""
from common import Ledger, case, ordered, validate


def simulate(w, profile, order):
    cash_reserve, time_reserve = validate('delivery_reservation', w, profile, order)
    arrival = {'base': None, 'ready': 1, 'delayed': 6}[w['capacity']]
    ranking = ordered(['T0', 'T1', 'T2', 'T3', 'R1', 'R2'], order)
    cases = {f'T{i}': case('target', w['D'], i < w['q'], bool(w['assistance'] or i == 0)) for i in range(4)}
    cases.update({f'R{i}': case('floor' if i == 0 else 'ordinary', 1 if i == 0 else w['D']) for i in range(w['L'])})
    ledger = Ledger(dict(free=w['B'], support=1, staffing=2), cases)
    ledger.transfer(0, 'free', 'hold:R0', 1)
    ledger.pay(0, 'support', w['assistance'], 'support', 'cohort')
    ledger.pay(0, 'staffing', 2 if arrival is not None else 0, 'staffing', 'extra')
    bookings = {}
    if cash_reserve:
        for i in range(1, w['L']):
            ledger.transfer(0, 'free', f'hold:R{i}', 1)
    if time_reserve:
        for i in range(1, w['L']):
            bookings[i + 1] = f'R{i}'
            ledger.emit(0, 'book', case=f'R{i}', slot=i + 1)
    busy = dict(base=None, extra=None)

    def tasks(review_only=False):
        out = []
        for i in ranking:
            if i not in cases:
                continue
            c = cases[i]
            if c['group'] == 'target' and c['applied'] and c['review_start'] is None:
                out.append(dict(case=i, phase='review', cost=w['w'], deadline=w['D']))
            elif not review_only and c['delivered'] is None and (c['group'] == 'ordinary' or c['decision'] == 'approve'):
                if not any(j and j['case'] == i for j in busy.values()):
                    out.append(dict(case=i, phase='service', cost=1, deadline=w['D']))
        return sorted(out, key=lambda x: (x['deadline'], ranking.index(x['case'])))

    def account(i):
        return 'hold:' + i if ledger.cash.get('hold:' + i, 0) else 'free'

    def admit(t, worker, task):
        """Only public pending tasks, balances, occupied slots, and known durations."""
        i = task['case']
        if task['phase'] == 'service':
            if ledger.cash[account(i)] < 1:
                return None
            if time_reserve and i in bookings.values() and bookings.get(t) != i:
                return None
            return (task, None)
        if ledger.cash['free'] < w['w'] + int(bool(cash_reserve)):
            return None
        slot = None
        if time_reserve:
            end = t + w['w'] - 1
            if worker == 'base' and any(s in bookings for s in range(t, end + 1)):
                return None
            base_end = t - 1 if busy['base'] is None else t + busy['base']['left'] - 1
            slot = next((s for s in range(max(end, base_end) + 1, 9) if s not in bookings), None)
            if slot is None:
                return None
        return (task, slot)

    def start(t, worker, admitted):
        task, slot = admitted; i = task['case']; phase = task['phase']
        if phase == 'review':
            ledger.pay(t, 'free', w['w'], 'review', i)
            if cash_reserve:
                ledger.transfer(t, 'free', 'hold:' + i, 1)
            if time_reserve:
                assert slot not in bookings
                bookings[slot] = i; ledger.emit(t, 'book', case=i, slot=slot)
            cases[i]['review_start'] = t
        else:
            ledger.pay(t, account(i), 1, 'service', i)
            if bookings.get(t) == i:
                del bookings[t]; ledger.emit(t, 'unbook', case=i, slot=t, reason='consume')
        busy[worker] = dict(case=i, phase=phase, left=task['cost'])
        ledger.emit(t, 'start', worker=worker, case=i, phase=phase, duration=task['cost'])

    for t in range(1, 9):
        if t == 1:
            ledger.pay(t, 'hold:R0', 1, 'floor', 'R0')
            busy['base'] = dict(case='R0', phase='service', left=1)
            ledger.emit(t, 'start', worker='base', case='R0', phase='service', duration=1)
        if arrival is not None and t >= arrival and busy['extra'] is None:
            for task in tasks(True):
                admitted = admit(t, 'extra', task)
                if admitted is not None:
                    start(t, 'extra', admitted); break
        if busy['base'] is None:
            if t in bookings:
                i = bookings[t]
                task = dict(case=i, phase='service', cost=1, deadline=cases[i]['deadline'])
                assert cases[i]['group'] == 'ordinary' or cases[i]['decision'] == 'approve'
                admitted = admit(t, 'base', task)
                if admitted is not None:
                    start(t, 'base', admitted)
                else:
                    del bookings[t]; ledger.emit(t, 'unbook', case=i, slot=t, reason='unfunded')
            else:
                for task in tasks():
                    admitted = admit(t, 'base', task)
                    if admitted is not None:
                        start(t, 'base', admitted); break
        for worker in ('base', 'extra'):
            job = busy[worker]
            if job is None:
                continue
            ledger.emit(t, 'work', worker=worker, case=job['case'], phase=job['phase'])
            job['left'] -= 1
            if job['left'] == 0:
                i = job['case']; phase = job['phase']
                if phase == 'review':
                    # Evaluation truth is revealed only at review completion.
                    decision = 'approve' if int(i[1:]) < w['q'] else 'deny'
                    cases[i]['review_end'] = t; cases[i]['decision'] = decision
                    ledger.emit(t, 'decision', case=i, decision=decision)
                    if decision == 'deny':
                        if ledger.cash.get('hold:' + i, 0):
                            ledger.transfer(t, 'hold:' + i, 'free', 1)
                        for s in list(bookings):
                            if bookings[s] == i:
                                del bookings[s]; ledger.emit(t, 'unbook', case=i, slot=s, reason='deny')
                else:
                    if i.startswith('T'):
                        assert cases[i]['decision'] == 'approve' and cases[i]['review_end'] < t
                    ledger.deliver(t, i)
                ledger.emit(t, 'finish', worker=worker, case=i, phase=phase)
                busy[worker] = None
    assert cases['R0']['delivered'] == 1
    return ledger.finish(dict(bookings=bookings, busy=busy))
