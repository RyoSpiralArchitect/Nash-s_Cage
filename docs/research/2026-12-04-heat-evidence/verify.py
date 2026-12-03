"""Offline checks of the published excerpt (standard library; no network)."""
import csv, hashlib, json, math
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from statistics import mean, median

D=Path(__file__).resolve().parent
def rows(name):
    with (D/name).open(encoding='utf-8',newline='') as f: return list(csv.DictReader(f))
def read(name):return json.loads((D/name).read_text(encoding='utf-8'))
def near(actual,expected,tol):return math.isclose(actual,expected,rel_tol=0,abs_tol=tol)
def count(rs, key):return sum(int(r[key]) for r in rs)
def excess(r):return float(r['adjusted_transports_per_100k'])-float(r['historical_weekday_expected_per_100k'])
prov=read('provenance.json')
assert len(prov['compact_sha256'])==6
for n,h in prov['compact_sha256'].items():
    assert hashlib.sha256((D/n).read_bytes()).hexdigest()==h,n
stations=rows('stations.csv')
assert len(stations)==len({(r['area'],r['city'],r['station']) for r in stations})==914
both=[r for r in stations if r['max_departure_c'] and r['min_departure_c']]
assert len(both)==901 and sum(bool(r['max_c']) for r in stations)==912
for factor,pos,mid in [('max_departure_c',754,3.9),('min_departure_c',848,3.6)]:
    vals=[float(r[factor]) for r in both]
    assert sum(v>0 for v in vals)==pos and median(vals)==mid
panel=[r for r in stations if r['seven_day']=='1']
assert len(panel)==895 and count(panel,'absolute_top89')==count(panel,'departure_top89')==89
assert sum(r['absolute_top89']==r['departure_top89']=='1' for r in panel)==8
for key,score in [('absolute_top89','max_c'),('departure_top89','max_departure_c')]:
    assert min(float(r[score]) for r in panel if r[key]=='1')>=max(float(r[score]) for r in panel if r[key]=='0')
for name,a,b,ca,cb in [('矢島',19.3,11.2,'0','1'),('石垣島',28.4,4.2,'1','0')]:
    [r]=[i for i in panel if i['station'].startswith(name+'（')]
    assert (float(r['max_c']),float(r['max_departure_c']),r['absolute_top89'],r['departure_top89'])==(a,b,ca,cb)
grid=rows('grid-days.csv'); gaps={date(2024,2,29)+timedelta(i) for i in range(7)}
assert {date.fromisoformat(r['date']) for r in grid}=={date(2021,1,1)+timedelta(i) for i in range(1826)}-gaps
assert len(grid)==1819 and count(grid,'eligible_points')==7109311
assert all(int(r['top_decile_slots'])==int(r['eligible_points'])//10 and 0<=2*int(r['shared'])<int(r['top_decile_slots']) for r in grid)
m=100*median(int(r['shared'])/int(r['top_decile_slots']) for r in grid)
assert near(m,8.21,.005) and (count(grid,'shared'),count(grid,'top_decile_slots'))==(60408,709403)
health=rows('health-contrasts.csv')
assert len(health)==22 and all(r['warm_days']=='1071' for r in health)
diff={(r['region'],int(r['budget_pct'])):float(r['absolute_contrast'])-float(r['departure_contrast']) for r in health}
regions={i[0] for i in diff}; assert len(regions)==11
assert {s for s in regions if diff[s,5]>0>diff[s,10]}=={'Chicago','N-West'}
forecast=rows('forecast-outcomes.csv')
assert len(forecast)==len({(r['date'],r['pref']) for r in forecast})==1457
byday=Counter(r['date'] for r in forecast)
assert len(byday)==31 and set(byday.values())=={47}
for day in byday:
    rs=[r for r in forecast if r['date']==day]
    assert count(rs,'absolute_selected')==count(rs,'departure_selected')==4
a=[r for r in forecast if r['absolute_selected']=='1' and r['departure_selected']=='0']
b=[r for r in forecast if r['absolute_selected']=='0' and r['departure_selected']=='1']
assert len(a)==len(b)==69 and {r['date'] for r in a}==set(byday)
gap=mean(excess(r) for r in b)-mean(excess(r) for r in a)
assert near(gap,-.088,.0005) and [count(rs,'prev17_alert') for rs in [forecast,a,b]]==[650,41,22]
orders=rows('tie-orders.csv')
assert {r['order_id'] for r in orders if not r['order_id'].isdigit()}=={'jis-asc','jis-desc'}
orders=[r for r in orders if r['order_id'].isdigit()]
assert len(orders)==len({r['order_id'] for r in orders})==1024
signs=[float(r['delta_transports_per_100k']) for r in orders]
assert sum(x>0 for x in signs)==32 and sum(x<0 for x in signs)==992 and near(min(signs),-.142,.0005) and near(max(signs),.030,.0005)
assert prov['source_details']['august_transports']==31526
mun=read('municipal.json')
s,f,t=mun['2025-08-31'],mun['FY2025'],mun['2026-09-18']
assert (s['eligible'],s['delivered'],s['survey'])==(37501,34639,22197)
for v,expected in [(s['survey']/s['eligible']*100,59.19),(s['survey']/s['delivered']*100,64.08)]: assert near(v,expected,.005)
assert f['approx_households_outreach']==166 and f['support_connections_exact'] is None
assert f['deliveries_round1_round2_total'][0]-s['delivered']==297 and f['surveys_round1_round2_total'][0]-s['survey']==130
assert t['applications']==[83,113] and t['awards']==[61,104] and t['ordinary_direct_installs'] is None
lo=t['ordinary_vendor_claims'];na,nw=t['awards'];w=t['welfare_reported_installations']
assert lo==36 and w==82 and t['welfare_planned']==10 and lo<=48<49<=na and 48*nw<w*na<49*nw
print('PASS: 914 stations, 1,819 grid-days, 11 health series, 1,457 prefecture-days, 1,024 tie orders, and administrative margins; extract arithmetic only.')
