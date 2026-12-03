"""Compare all emitted columns as fractions after the independent recount."""
from pathlib import Path
from fractions import Fraction as Q
import csv
import hashlib
import json
import re

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(p):
    with p.open(newline='') as f: return list(csv.DictReader(f))
conf=json.loads((BASE/'plan.json').read_text())
seal=json.loads((BASE/'freeze.json').read_text())
assert all(digest(BASE/k)==v for k,v in seal['sha256'].items())
receipt=json.loads((BASE/'run/receipt.json').read_text())
assert receipt['seal_sha256']==digest(BASE/'freeze.json') and receipt['cells_sha256']==digest(BASE/'run/cells.csv')
assert seal['registered_at_utc'] < receipt['started_utc'] <= receipt['finished_utc']
primary=rows(BASE/'run/cells.csv')
audit=rows(HERE/'mask-recount.csv')
by_key={(row['budget'],row['p_quarters'],int(row['q_quarters'])):row for row in audit}
assert len(by_key)==len(audit)==len(primary)==33
seen=set()
cmp=0
reversals=0
key_out={}
for row in primary:
    t,name=row['slots'],row['profile']
    if name in conf['profiles']:
        ps=''.join(map(str,conf['profiles'][name]['p_first_quarters']))
        q=conf['profiles'][name]['q_retry_quarters']
    else:
        p,q=map(int,re.fullmatch(r'p([123])q([123])',name).groups())
        ps=str(p)*8
    key=(t,ps,q)
    assert key not in seen
    seen.add(key)
    z=by_key[key]
    expected={k:Q(z[j]) for k,j in [('only_reserve','gain'),('only_breadth','loss'),
              ('tie_different_people','equal_with_swap'),('delta_reached','delta_actual')]}
    for arm,short in [('breadth','b'),('reserve','p')]:
        for k,j in [('first_hit','first_actual'),('retry_hit','second_actual'),
                    ('first_attempts','first_tries'),('retry_attempts','second_tries'),
                    ('used','used'),('reached','actual')]:
            expected[arm+'_'+k]=Q(z[short+'_'+j])
        for mode in conf['recording_expected_probability']:
            expected[arm+'_rec_'+mode]=Q(z[short+'_recorded_'+mode])
    for mode in conf['recording_expected_probability']:
        expected['delta_rec_'+mode]=expected['reserve_rec_'+mode]-expected['breadth_rec_'+mode]
    expected['delta_per100']=expected['delta_reached']*Q(100,8)
    expected['pure_logging_delta_reserve']=expected['reserve_rec_stage_biased']-expected['reserve_rec_uniform']
    assert set(row)-{'slots','profile'} == set(expected)
    for k,v in expected.items():
        assert v==Q(row[k]),(key,k,v,row[k])
        cmp+=1
    # For this finite study the two possible displaced first attempts, if
    # any, always lie beyond household 4, where all have the same p.
    # At 10 slots no first attempt is displaced. This extension of the
    # homogeneous identity explains the order comparison, not new scenarios.
    extra=expected['reserve_retry_attempts']-expected['breadth_retry_attempts']
    assert expected['delta_reached']==Q(q-int(ps[-1]),4)*extra
    reversals+=int(expected['delta_reached']<0<expected['delta_rec_stage_biased'])
    if int(t)==conf['primary']['budget'] and name in conf['primary']['profiles']:
        key_out[name]={k:float(v) for k,v in expected.items()}
assert seen==set(by_key)
assert key_out==receipt['primary']
deltas=[result['delta_reached'] for result in key_out.values()]
decision='order_dependent' if min(deltas)<0<max(deltas) else ('uniform_positive' if min(deltas)>0 else 'no_uniform_improvement')
assert receipt['decision']==decision
meta={'status':'PASS','exact_fraction_values_compared':cmp,'cells':len(primary),
      'distinct_worlds_per_cell':3**8, 'probability_mass_per_cell':str(16**8)+'/'+str(16**8),
      'decision':decision, 'negative_actual_but_positive_stage_biased_recording_cells':reversals,
      'effect_identity_all_33':'delta_actual = (q - p_of_displaced_late_firsts) * expected_extra_retries',
      'sha256':{str(p.relative_to(BASE)):digest(p) for p in [
              BASE/'plan.json',BASE/'freeze.json',BASE/'run/cells.csv',BASE/'run/receipt.json',
              HERE/'independent.py',HERE/'compare.py',HERE/'mask-recount.csv']}}
(HERE/'verified.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False)+'\n')
print(json.dumps(meta,ensure_ascii=False))
