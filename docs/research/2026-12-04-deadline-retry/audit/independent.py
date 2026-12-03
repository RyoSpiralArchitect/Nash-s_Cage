"""Independent exhaustive checker: schedule on first-response masks before
introducing retry outcomes. No imports from the experiment implementation.
Execute only after the registration is frozen.
"""
from pathlib import Path
import csv
import hashlib
import json
from fractions import Fraction as Q
from itertools import product

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
N = 8
ALL = (1 << N) - 1


def count(mask):
    return mask.bit_count()


def least(mask):
    return mask & -mask


def itinerary(answers, budget, earmark, reserve_slots):
    """Two 8-bit sets: who was first attempted, who was retried. Retry
    succeeds or fails without another attempt, hence choice never needs
    the second-response mask. Least eligible ID is FIFO because all first
    attempts occur in increasing ID order.
    """
    first = second = 0
    for remaining in range(budget, 0, -1):
        unseen = ALL ^ first
        waiting = first & ~answers & ~second
        retry_first = earmark and remaining <= reserve_slots
        if waiting and (retry_first or not unseen):
            new = least(waiting)
            assert first & new and not (answers | second) & new
            second |= new
        elif unseen:
            first |= least(unseen)
        else:
            assert not waiting
    assert second & ~first == 0 and second & answers == 0
    assert count(first) + count(second) <= budget
    return first, second


def masks(allowed):
    m = allowed
    while True:
        yield m
        if not m:
            return
        m = (m-1) & allowed


def type_weight_joint(first, second, probs, q, mask_cache):
    qnumer, notqnumer = q, 4-q
    n1, n2 = count(first), count(second)
    return mask_cache[first] * 4**n1 * qnumer**n2 * notqnumer**(N-n1-n2)


def solve(ps, q, budget, slots):
    base = 16**N
    byf = {}
    for f in range(ALL+1):
        w = 1
        for i,p in enumerate(ps):
            w *= p if f & (1 << i) else 4-p
        byf[f] = w
    out = {}
    def add(k, n):
        out[k] = out.get(k, 0) + n
    nworlds = mass = 0
    for f in range(ALL+1):
        b1,b2 = itinerary(f,budget,False,slots)
        p1,p2 = itinerary(f,budget,True,slots)
        # Compare independent representations of the accounting constraint.
        if budget >= N+slots:
            assert (b1,b2)==(p1,p2)
        for r in masks(ALL ^ f):
            nworlds += 1
            weight = type_weight_joint(f,r,ps,q,byf)
            mass += weight
            bs,pset = (b1&f)|(b2&r), (p1&f)|(p2&r)
            assert bs & ~ALL == 0 and pset & ~ALL == 0
            gained, lost = count(pset & ~bs), count(bs & ~pset)
            db = count(pset)-count(bs)
            assert db == gained-lost
            add('gain',weight*gained)
            add('loss',weight*lost)
            add('equal_with_swap', weight*int(not db and bs != pset))
            add('delta_actual',weight*db)
            for tag,one,two,response in [('b',b1,b2,bs),('p',p1,p2,pset)]:
                for sub,n in [('first_tries',count(one)),('second_tries',count(two)),
                              ('used',count(one)+count(two)),('first_actual',count(one&f)),
                              ('second_actual',count(two&r)),('actual',count(response))]:
                    add(tag+'_'+sub,weight*n)
    assert nworlds == 3**N and base == mass
    out = {name:Q(v,mass) for name,v in out.items()}
    assert out['delta_actual'] == out['p_actual']-out['b_actual'] == out['gain']-out['loss']
    assert out['p_second_tries']-out['b_second_tries'] == out['b_first_tries'] - out['p_first_tries']
    for tag in ('p','b'):
        assert out[tag+'_actual']==out[tag+'_first_actual']+out[tag+'_second_actual']
        for method,pa,pb in [('perfect',1,1),('uniform',Q(1,3),Q(1,3)),('stage_biased',Q(1,3),1)]:
            out[tag+'_recorded_'+method] = pa*out[tag+'_first_actual']+pb*out[tag+'_second_actual']
    if len(set(ps)) == 1:
        # Independence identity: a new first attempt succeeds with p, a
        # retry selected before its own outcome is known succeeds with q.
        # Extra retries replace first attempts, never creating more time.
        assert out['delta_actual']==Q(q-ps[0],4)*(out['p_second_tries']-out['b_second_tries'])
    return {'budget':budget,'p_quarters':''.join(map(str,ps)),'q_quarters':q,
            'worlds':nworlds,'sum_weights':mass,**{k:str(v) for k,v in out.items()}}


def main():
    config = json.loads((ROOT/'plan.json').read_text())
    assert N == config['eligible'] and config['id']=='NC-DEADLINE-RETRY-01'
    assert config['reserve_slots']==2 and config['budgets']==[6,8,10]
    assert config['recording_expected_probability']=={'perfect':['1','1'],'uniform':['1/3','1/3'],'stage_biased':['1/3','1']}
    profiles = {(tuple(v['p_first_quarters']),v['q_retry_quarters']) for v in config['profiles'].values()}
    profiles.update(((p,)*N,q) for p,q in product(
        config['homogeneous_sensitivity_quarters']['p'], config['homogeneous_sensitivity_quarters']['q']))
    cells = [solve(s,q,t,config['reserve_slots']) for s,q in sorted(profiles) for t in config['budgets']]
    assert len(cells)==33
    dst = HERE/'mask-recount.csv'
    with dst.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=cells[0].keys());w.writeheader();w.writerows(cells)
    print('Independent mask recount saved', dst.name, hashlib.sha256(dst.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
