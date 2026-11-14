"""Independent event-ledger/aggregate recount. Does not import either generator.

This is not a second simulation or an authenticity check. Use run.py verify
for source/output hashes and deterministic model replay as separate checks.
"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from itertools import product
import json
from pathlib import Path


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def wait_metrics(w, profile, result):
    R,S,Q,C=profile
    def routes(payer):
        if not (R or w['existing_access']):return []
        return (['self'] if S in ('self','dual') and w['recipient_cash']>=w['access_cost'] and payer>=w['review_cost'] else [])+(
                ['payer'] if S in ('payer','dual') and payer>=w['access_cost']+w['review_cost'] else [])
    before,after=routes(w['payer_cash']),routes(w['payer_cash']-C)
    info={'announced_available':w['alternative']!='absent' or bool(w['wrong_info']),
          'announced_delay':0 if w['wrong_info'] else w['review_delay'],
          'usual_time':2 if w['schedule']=='early' else 4,
          'deadline':5 if w['schedule']=='patient' else 3,'expiry':w['expiry']}
    requested=bool(after and info['announced_available'] and 1+info['announced_delay']<=min(info['deadline'],w['expiry']) and 1+info['announced_delay']<info['usual_time'])
    selected=('payer' if 'payer' in after else 'self') if requested else None
    penalty=bool(requested and w['eligibility_penalty'] and not Q)
    assert result['guidance']==info
    assert result['no_request_reason']==(None if requested else 'access_or_funding' if not after else 'prefer_usual_or_no_timely_announced_route')
    assert result['diagnostics']=={'before_setup_routes':before,'after_setup_routes':after,
        'fee_route_selected':selected,'payer_priority':True,'decision_payer_cash':w['payer_cash']-C,
        'decision_recipient_cash':w['recipient_cash']}
    cash={'payer':w['payer_cash'],'recipient':w['recipient_cash']};spent=0
    delivered=None;route=None;review=None;other=False;unpaid=0;continued=False
    states=[];counts=Counter();slots=Counter();last=-1
    for e in result['events']:
        t=e['t'];kind=e['kind'];assert type(t) is int and last<=t<=6;last=t;counts[kind]+=1
        if kind in ('setup','access','review_fee','other_service','target_service','maintenance'):
            actor=e['actor'];amount=e['amount'];assert type(amount) is int and 0<=amount<=cash[actor]
            if kind=='setup':assert t==0 and actor=='payer' and amount==C and C==1
            if kind=='access':assert t==1 and requested and amount==w['access_cost'] and actor==('payer' if selected=='payer' else 'recipient')
            if kind=='review_fee':assert t==1 and requested and actor=='payer' and amount==w['review_cost']
            if kind in ('other_service','target_service'):assert actor=='payer' and amount==1
            if kind=='maintenance':
                assert delivered is not None and t==delivered+1 and actor=='payer' and amount==min(cash['payer'],w['maintenance'])
                unpaid=w['maintenance']-amount;continued=unpaid==0
            cash[actor]-=amount;spent+=amount
            if kind=='other_service':assert t==2;other=True;slots[t]+=1
            if kind=='target_service':slots[t]+=1
        elif kind=='review':
            assert requested and review is None and t>=1+w['review_delay']
            assert e['decision']==('approve' if w['alternative']=='safe' else 'deny')
            review=t;slots[t]+=1
        elif kind=='delivery':
            assert delivered is None;delivered=t;route=e['route']
            if route=='alternative':assert review is not None and review<=t<=w['expiry'] and w['alternative']=='safe'
            else:
                assert route=='usual' and t==info['usual_time'] and (not penalty or review is not None and t>review)
        elif kind=='state':
            states.append(t)
            assert e=={'t':t,'kind':'state','payer':cash['payer'],'recipient':cash['recipient'],'spent':spent,
                'capacity_used':slots[t],'pending_review':bool(requested and t>=1 and review is None),
                'eligible':bool(t<1 or not penalty or review is not None and t>review),
                'target_time':delivered,'other_completed':other,'unpaid':unpaid,'protected_floor':1}
            assert slots[t]<=w['capacity'] and sum(cash.values())+spent==w['payer_cash']+w['recipient_cash']
        else:raise AssertionError('unknown waiting event')
    assert states==list(range(7)) and counts['setup']==C and counts['access']==counts['review_fee']==requested
    assert counts['target_service']==counts['delivery']==(delivered is not None)
    assert counts['maintenance']==(delivered is not None) and counts['other_service']<=1
    assert result['route']==route
    return {'target_on_time':int(delivered is not None and delivered<=info['deadline']),
        'other_completed':int(other),'continued':int(continued),'unpaid':unpaid,'target_time':delivered,
        'total_cost':spent,'unused_safe_alternative':int(w['alternative']=='safe' and route!='alternative'),
        'pending_review':int(requested and review is None),'can_request':int(bool(after)),
        'requested':int(requested),'eligibility_lost':int(penalty),
        'recipient_cost':w['recipient_cash']-cash['recipient'],'payer_cost':w['payer_cash']-cash['payer']}


def access_metrics(w,profile,result):
    A,K=profile;arrival={'base':None,'ready':1,'delayed':6}[K]
    cash={'operating':w['B']-1,'support':1-A,'staffing':2 if K=='base' else 0}
    spent={'operating':0,'support':A,'staffing':0 if K=='base' else 2};reserved=1
    cases={f'T{i}':{'applied':bool(A or i==0),'review_start':None,'review_end':None,'decision':None,'delivery':None} for i in range(4)}
    regular={f'R{i}':None for i in range(w['L'])};busy={'base':None,'extra':None}
    work=Counter(base=0,extra=0);phases=Counter();states=[];seen_work=set();last=0;floor=0
    def distribution():
        out=dict.fromkeys(('on_time','late','unsubmitted','awaiting_review','in_review','approved_unserved'),0)
        for i in range(w['q']):
            c=cases[f'T{i}']
            key=('on_time' if c['delivery']<=w['D'] else 'late') if c['delivery'] is not None else (
                'unsubmitted' if not c['applied'] else 'awaiting_review' if c['review_start'] is None else
                'in_review' if c['review_end'] is None else 'approved_unserved')
            out[key]+=1
        return out
    events=result['events'];assert events[0]=={'t':0,'kind':'initial','cash':cash,'spent':spent,'floor_reserved':1}
    for e in events[1:]:
        t=e['t'];kind=e['kind'];assert type(t) is int and 1<=t<=8 and t>=last;last=t
        if kind in ('floor_start','start'):
            worker,ident,phase=e['worker'],e['case'],e['phase'];cost=e['charged']
            assert busy[worker] is None and phase in ('review','service')
            assert not any(j and j['case']==ident for j in busy.values())
            assert cost==(w['w'] if phase=='review' else 1)
            if worker=='extra':assert phase=='review' and arrival is not None and t>=arrival
            if kind=='floor_start':assert worker=='base' and ident=='R0' and t==1 and reserved==1;reserved=0;floor+=1
            else:
                assert cash['operating']>=cost and ident!='R0';cash['operating']-=cost
            spent['operating']+=cost
            if phase=='review':
                c=cases[ident];assert c['applied'] and c['review_start'] is None;c['review_start']=t
            elif ident in cases:
                c=cases[ident];assert c['decision']=='approve' and c['review_end']<t and c['delivery'] is None
            else:assert ident in regular and regular[ident] is None
            busy[worker]={'case':ident,'phase':phase,'left':cost,'start':t}
        elif kind=='work':
            worker=e['worker'];j=busy[worker];assert j and j['case']==e['case'] and j['phase']==e['phase']
            assert (t,worker) not in seen_work;seen_work.add((t,worker))
            total=w['w'] if j['phase']=='review' else 1
            assert total-j['left']==t-j['start']  # nonpreemptive, consecutive work
            j['left']-=1;work[worker]+=1;phases[e['phase']]+=1
        elif kind=='finish':
            worker=e['worker'];j=busy[worker];assert j and j['left']==0 and (t,worker) in seen_work
            ident,phase=j['case'],j['phase'];assert e['case']==ident and e['phase']==phase
            if phase=='review':
                decision='approve' if int(ident[1:])<w['q'] else 'deny';assert e['decision']==decision
                cases[ident]['review_end']=t;cases[ident]['decision']=decision
            elif ident in cases:cases[ident]['delivery']=t
            else:regular[ident]=t
            busy[worker]=None
        elif kind=='state':
            assert e=={'t':t,'kind':'state','cash':cash,'spent':spent,'floor_reserved':reserved,'busy':busy}
            states.append(t)
            assert cash['operating']+spent['operating']+reserved==w['B'] and cash['support']+spent['support']==1 and cash['staffing']+spent['staffing']==2
            assert all(v>=0 for v in cash.values())
            if t==w['D']:assert result['deadline_states']==distribution()
        else:raise AssertionError('unknown capacity event')
    final=distribution();available={'base':8,'extra':0 if arrival is None else 9-arrival}
    assert states==list(range(1,9)) and floor==1 and regular['R0']==1
    assert result['cases']==cases and result['regular']==regular and result['final_states']==final
    assert result['final_cash']==cash and result['staff_available']==available and result['staff_used']==dict(work)
    assert result['staff_idle']=={k:available[k]-work[k] for k in available} and all(work[k]<=available[k] for k in available)
    assert result['unfinished_reserved_work']==sum(j['left'] for j in busy.values() if j)
    assert result['review_elapsed_at_censor']=={k:9-c['review_start'] for k,c in cases.items() if c['review_start'] is not None and c['review_end'] is None}
    assert spent['operating']==sum(work.values())+result['unfinished_reserved_work']
    return {'target_on_time':final['on_time'],'target_late':final['late'],
        'submitted':sum(c['applied'] for c in cases.values()),'decisions':sum(c['decision'] is not None for c in cases.values()),
        'denied':sum(c['decision']=='deny' for c in cases.values()),
        'pending_reviews':sum(c['applied'] and c['review_end'] is None for c in cases.values()),
        'ordinary_on_time':sum(v is not None and v<=w['D'] for v in regular.values()),
        'other_on_time':sum(k!='R0' and v is not None and v<=w['D'] for k,v in regular.items()),
        **{k+'_spent':v for k,v in spent.items()},'review_work':phases['review'],'service_work':phases['service']}


def audit(out):
    out=Path(out);p=read_json(out/'plan.json');saved=read_json(out/'summary.json')
    waiting=p['study']=='waiting_components_v02'
    assert waiting or p['study']=='access_capacity_v01'
    assert saved['phase'] in ('smoke','enumeration')
    counts={};denoms=Counter();witnesses={};parts={};routes={};primary={};n=0
    axes=p['axis_order'];grid=product(*(p['axes'][k] for k in axes))
    if saved['phase']=='smoke':grid=[next(grid)]
    with gzip.open(out/'worlds.jsonl.gz','rt',encoding='utf-8') as f:
        for i,vals in enumerate(grid):
            w=dict(zip(axes,vals));wid=f'w{i:05}' if waiting else f'w{i:03}'
            for order in p['orders']:
                line=next(f);row=json.loads(line);n+=1
                assert set(row)=={'world_id','world','order','profiles'} and row['world_id']==wid and row['world']==w and row['order']==order
                arms=row['profiles'];assert set(arms)==set(p['profiles'])
                for name,result in arms.items():
                    m=wait_metrics(w,p['profiles'][name],result) if waiting else access_metrics(w,p['profiles'][name],result)
                    assert m==result['metrics'],(wid,order,name,'metrics')
                assert arms['label']==arms['r0_self_q0_c0' if waiting else 'a0_base']
                if waiting:
                    terms={c['id']:{c['lhs']:1,c['rhs']:-1} for c in p['contrasts']}
                else:
                    terms={f'A_{k}':{f'a1_{k}':1,f'a0_{k}':-1} for k in ('base','ready','delayed')}
                    terms.update({'I_ready':{'a1_ready':1,'a0_ready':-1,'a1_base':-1,'a0_base':1},
                        'I_timing':{'a1_ready':1,'a0_ready':-1,'a1_delayed':-1,'a0_delayed':1},
                        'T_a0':{'a0_ready':1,'a0_delayed':-1},'T_a1':{'a1_ready':1,'a1_delayed':-1},'label':{'label':1,'a0_base':-1}})
                deltas={c:{m:None if any(arms[a]['metrics'][m] is None for a in co) else sum(k*arms[a]['metrics'][m] for a,k in co.items()) for m in arms['label']['metrics']} for c,co in terms.items()}
                layers=['all']+[f'{k}={w[k]}' for k in (('existing_access','wrong_info','alternative') if waiting else axes)]
                for layer in layers:
                    group=order+'/'+layer;denoms[group]+=1;bucket=counts.setdefault(group,{})
                    for c,values in deltas.items():
                        for metric,value in values.items():
                            sign='undefined' if value is None else 'positive' if value>0 else 'negative' if value<0 else 'zero'
                            bucket.setdefault(c,{}).setdefault(metric,dict.fromkeys(('positive','negative','zero','undefined'),0))[sign]+=1
                            witnesses.setdefault('/'.join((order,c,metric,sign)),{'world_id':wid,'order':order,'contrast':c,'metric':metric,'difference':value})
                if waiting:
                    for c in p['contrasts']:
                        cid=c['id'];delta=deltas[cid];a,b=arms[c['lhs']],arms[c['rhs']]
                        part=parts.setdefault(cid,dict.fromkeys(('clean','other_only','continuation_or_debt_only','both'),0))
                        if delta['target_on_time']>0:
                            loss=delta['other_completed']<0;debt=not a['metrics']['continued'] or delta['unpaid']>0
                            part['both' if loss and debt else 'other_only' if loss else 'continuation_or_debt_only' if debt else 'clean']+=1
                        pa,pb=p['profiles'][c['lhs']],p['profiles'][c['rhs']]
                        if pa[1]=='dual' and pb[1] in ('self','payer') and all(pa[k]==pb[k] for k in (0,2,3)):
                            r=routes.setdefault(cid,dict.fromkeys(('worlds','old_route_available','lost_affordability','target_loss_with_old_route','other_loss_with_old_route','continuation_loss_with_old_route'),0))
                            old=set(b['diagnostics']['after_setup_routes']);new=set(a['diagnostics']['after_setup_routes'])
                            r['worlds']+=1;r['old_route_available']+=int(bool(old));r['lost_affordability']+=int(not old.issubset(new))
                            for key,m in (('target_loss_with_old_route','target_on_time'),('other_loss_with_old_route','other_completed'),('continuation_loss_with_old_route','continued')):r[key]+=int(bool(old) and delta[m]<0)
                elif w['q']==3 and w['D']<6 and w['D']<4*w['w']+w['q']+w['L']<=w['B']:
                    pr=primary.setdefault(order,{'worlds':0,'sums':defaultdict(Fraction)});pr['worlds']+=1
                    for c,values in deltas.items():pr['sums'][c]+=Fraction(values['target_on_time'],w['q'])
                    for a in arms:pr['sums'][a]+=Fraction(arms[a]['metrics']['target_on_time'],w['q'])
        assert f.readline()=='','extra rows'
    assert saved['world_order_rows']==n and saved['records']==n*len(p['profiles'])
    if saved['phase']=='enumeration':assert saved['records']==p['record_count']
    assert saved['denominators']==dict(denoms) and saved['totals']==counts
    assert saved['target_gain_partitions']==parts and saved['route_inclusion_diagnostics']==routes
    computed={o:{'worlds':r['worlds'],'mean_target_rate':{k:str(v/r['worlds']) for k,v in r['sums'].items()},'I_timing_positive':r['sums']['I_timing']>0} for o,r in primary.items()}
    assert saved['primary']==computed and read_json(out/'witnesses.json')==witnesses
    assert saved['study']==p['study'] and saved['claim_level']==p['claim_level']
    return {'status':'PASS','study':p['study'],'records_recounted':saved['records'],
        'scope':'Independent event-ledger and aggregate recount; not independent world simulation or authenticity.',
        'primary':computed}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--out',type=Path,required=True)
    print(json.dumps(audit(parser.parse_args().out),indent=2,sort_keys=True))
