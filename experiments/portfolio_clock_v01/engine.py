"""One finite administrative queue, driven by public-record IDs, weeks and groups.

All money, workers, decisions, legal authority and deadlines are synthetic. Group
is an administrative grouping label, not a person. One call = one closed year;
weeks 0..52 admit arrivals and weeks 0..60 allow action. The common target
deadline is arrival + 4 (inclusive). Late deliveries remain observable. No
carryover between cohorts and no borrowing. Input order does not break ties.

Each week, in this exact order:
1. Add liquidity to a single carry-forward wallet. Pay 1 and use 1 worker slot
   for existing ordinary service from the SAME wallet and staff. This floor is
   guaranteed by construction. Remaining capacity is slots-1, shared between
   today's admissions and service. No synthetic people are called real people.
2. Admit this week's arrivals to the waiting list, not directly to service.
   General permission starts in the first week >= arrival divisible by four;
   split lets only previously authorized IDs bypass that administrative wait.
   SHA256('authority:' + ID), first byte even, denotes this synthetic authority.
3. Last week's reviews resolve. SHA256('eligible:' + ID), first byte modulo 4
   != 0, approves; the scheduler may NOT consult this before review completes.
   Denial returns held service cash and unbooks that future appointment.
4. Serve all approved appointments due this week with their held unit. If rebook
   is enabled, only a current vacancy created by a cancellation or pull-forward
   can move a known-approved later appointment forward. Oldest arrival first;
   ties follow lexicographic ID ascending (descending if reverse). Keep the
   moved case's original cash hold; mark its vacated future slot reusable. This
   is not a cost-free-extra-capacity assumption: service now competes with a
   review that might instead have used the same worker this week.
5. In remaining current worker slots, review presently authorized waiting cases
   in the same order, skipping unaffordable cases. A review requires 1 review
   cash, 1 setup cash, and a prepaid (held) unit for service. When shared, waive
   setup only if another review in the SAME group already paid setup this
   admission week. This abstracts fixed-cost reuse, not pooling/recipient fees.
   A review uses one current worker slot. Reserve the earliest free service
   slot at least two weeks later (<=60). Future capacity respects the ordinary
   floor; new bookings use never-reserved holes before reusing marked holes.
   No case without both cash and an available future slot may be admitted.
   Eligibility is never an input to setup, booking or tie-breaking.

Returns ({ID: actual simulated delivery week or None}, diagnostics). All input
IDs, including denials and unreviewed cases, remain on the returned roster.
Group/eligibility proxies are not observed administration, legal eligibility or
outcomes. trace=True is optional, for verification and counterexample readout.
"""
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256


@lru_cache(maxsize=65536)
def eligible(ident):
    return sha256(('eligible:' + ident).encode('utf-8')).digest()[0] % 4 != 0


@lru_cache(maxsize=65536)
def authority(ident):
    return sha256(('authority:' + ident).encode('utf-8')).digest()[0] % 2 == 0


def simulate(rows, *, shared, split, rebook, liquidity, slots, reverse, trace=False):
    if any(v not in (0, 1) for v in (shared, split, rebook, reverse)):
        raise ValueError('binary switches required')
    if liquidity not in (8, 16) or slots not in (4, 8):
        raise ValueError('unregistered endowment')
    horizon = 60
    incoming = defaultdict(list)
    delivered = {}
    for ident, arrival, group in rows:
        if not isinstance(ident, str) or not ident or ident in delivered:
            raise ValueError('missing, non-string or duplicate ID')
        if type(arrival) is not int or not 0 <= arrival <= 52:
            raise ValueError('arrival outside week 0..52')
        if not isinstance(group, str) or not group:
            raise ValueError('missing group')
        incoming[arrival].append((ident, group))
        delivered[ident] = None

    # Only active/arrived IDs may be ranked. Future rows are not controller inputs.
    waiting = set()
    seen = {}
    def rank(ids):
        return sorted(sorted(ids, reverse=bool(reverse)), key=lambda i: seen[i][0])

    due_review = defaultdict(list)
    books = [set() for _ in range(horizon + 1)]
    holes = [0] * (horizon + 1)
    appointment = {}
    approved = set()
    cash = held = review_cost = setup_cost = floor_cost = service_cost = 0
    denied = moves = 0
    weekly = []
    events = []
    def log(t, action, *fields):
        if trace:
            events.append((t, action, *fields))

    for t in range(horizon + 1):
        cash += liquidity - 1
        floor_cost += 1
        used = 1
        log(t, 'floor')
        paid_groups = set()
        for i, group in sorted(incoming[t]):
            gate = t if split and authority(i) else ((t + 3) // 4) * 4
            seen[i] = (t, group, gate)
            waiting.add(i)
            log(t, 'arrive', i, gate)
        for i in due_review[t]:
            if eligible(i):  # First and only decision-time query.
                approved.add(i)
                log(t, 'approved', i)
            else:
                denied += 1
                s = appointment.pop(i)
                books[s].remove(i)
                holes[s] += 1
                held -= 1; cash += 1
                log(t, 'denied_release', i, s)

        def serve(i):
            nonlocal held, used, service_cost
            assert i in approved and delivered[i] is None and held > 0
            approved.remove(i)
            delivered[i] = t
            held -= 1; used += 1; service_cost += 1
            log(t, 'delivered', i)

        for i in rank(books[t]):
            assert appointment.pop(i) == t
            serve(i)
        books[t].clear()
        if rebook and holes[t] > 0:
            for i in rank(approved)[:holes[t]]:
                s = appointment.pop(i)
                assert s > t
                books[s].remove(i)
                holes[s] += 1; holes[t] -= 1; moves += 1
                log(t, 'pull_forward', i, s)
                serve(i)
        assert used <= slots
        if used < slots and cash >= 2 and t + 2 <= horizon:
            for i in rank(waiting):
                if used == slots or cash < 2: break
                _, group, gate = seen[i]
                if gate > t: continue
                setup = int(not shared or group not in paid_groups)
                if cash < 2 + setup: continue
                s = next((s for s in range(t + 2, horizon + 1) if len(books[s]) < slots - 1), None)
                if s is None: break
                cash -= 2 + setup; held += 1; review_cost += 1; setup_cost += setup
                used += 1; paid_groups.add(group)
                waiting.remove(i)
                books[s].add(i); appointment[i] = s
                holes[s] = min(holes[s], slots - 1 - len(books[s]))
                due_review[t + 1].append(i)
                log(t, 'review_book', i, setup, s)
        assert cash >= 0 and held == len(appointment)
        assert (t + 1) * liquidity == cash + held + review_cost + setup_cost + floor_cost + service_cost
        assert 1 <= used <= slots
        weekly.append((cash, held, used))
    assert held == 0 and not approved and not appointment
    assert review_cost == denied + service_cost
    assert len(delivered) == denied + service_cost + len(waiting)
    diagnostics = dict(supplied_cash=liquidity * (horizon + 1), free_cash=cash, held_cash=held,
                       spent_review=review_cost, spent_setup=setup_cost, spent_delivery=service_cost,
                       floor_services=floor_cost, spent_floor=floor_cost, denied=denied, moved=moves,
                       never_reviewed=len(waiting), delivered=service_cost, reviews=review_cost,
                       supplied_slots=slots * (horizon + 1), used_slots=sum(w[2] for w in weekly))
    assert diagnostics['used_slots'] == review_cost + floor_cost + service_cost
    if trace:
        diagnostics.update(events=events, weekly=weekly)
    return delivered, diagnostics
