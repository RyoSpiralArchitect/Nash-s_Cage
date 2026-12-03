"""Project the retained 2026-12-03/04 research workspace into small offline tables.

python extract.py PATH_TO_WORK --output EMPTY_DIR  (beautifulsoup4 required only here)
The committed extracts and verify.py do not need these private paths or a network.
"""
import argparse, csv, hashlib, json, re
from pathlib import Path
from bs4 import BeautifulSoup

p=argparse.ArgumentParser()
p.add_argument('work',type=Path)
p.add_argument('--output',required=True,type=Path)
args=p.parse_args()
out=args.output; out.mkdir(parents=True,exist_ok=True)
names=['stations.csv','grid-days.csv','health-contrasts.csv','forecast-outcomes.csv','tie-orders.csv','municipal.json','provenance.json']
if any((out/n).exists() for n in names): raise SystemExit('refusing to replace any existing extract')
def one(pattern):
    rs=list(args.work.glob(pattern))
    if len(rs)!=1: raise ValueError((pattern,len(rs)))
    return rs[0]
roots={k:one(pattern) for k,pattern in {'jma':'jma-temperature-*','global':'global-heat-selection-*','forecast':'heat-disagreement-*','municipal':'municipal-heat-field-*'}.items()}
sources={}
def read(k,rel):
    b=(roots[k]/rel).read_bytes()
    sources[k+'/'+rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
    return b
def js(k,path): return json.loads(read(k,path))
def jsonl(k,path):return [json.loads(t) for t in read(k,path).splitlines()]
def rows(k,path):return list(csv.DictReader(read(k,path).decode().splitlines()))
def emit(name,header,data):
    with (out/name).open('x',encoding='utf-8',newline='') as f:
        wr=csv.writer(f,lineterminator='\n');wr.writerow(header);wr.writerows(data)
def dump(name,data):
    with (out/name).open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,indent=2,sort_keys=True);f.write('\n')
def read_jma(file):
    h=BeautifulSoup(read('jma',file),'html.parser'); assert '22時00分現在' in ''.join(h.h1.stripped_strings)
    records={}
    def val(s):return s.strip().rstrip(')').strip() if re.fullmatch(r'[+-]?\d+(?:\.\d+)?\s*\)?',s.strip()) else None
    for tr in h.select('tr.mtx'):
        t=[c.get_text(strip=True) for c in tr.find_all('td',recursive=False)]
        if len(t) in (0,2):continue
        assert len(t)==9
        key=tuple(t[:3]); assert key not in records
        records[key]=[val(t[3]),val(t[5]) if val(t[3]) is not None else None]
    return records
mx,mn=read_jma('max.html'),read_jma('min.html'); assert set(mx)==set(mn)
panel={(x['area'],x['municipality'],x['station']):x for x in jsonl('global','japan/stations.jsonl')}
assert set(panel)<=set(mx)
emit('stations.csv',['area','city','station','max_c','max_departure_c','min_c','min_departure_c','seven_day','absolute_top89','departure_top89'],
     [(*k,*mx[k],*mn[k],int(k in panel),panel[k]['selected_10_absolute'] if k in panel else None,panel[k]['selected_10_max_anomaly'] if k in panel else None) for k in sorted(mx)])
g=jsonl('global','global-days.jsonl')
emit('grid-days.csv',['date','eligible_points','top_decile_slots','shared'],[(x['date'],x['n'],x['10']['k'],x['10']['intersections']['AB']) for x in g])
ch=js('global','outcomes/RESULT.json');uk=js('global','uk/RESULT.json')
health=[]
for b in ['5','10']:
    ca=ch['budgets'][b]['rules']
    health.append(['Chicago','1987-1993','1994-2000',1071,b,ca['absolute']['pooled']['diff0'],ca['anomaly']['pooled']['diff0']])
    for reg in uk['regions'].values():
        a=reg['budgets'][b]['rules']
        health.append([reg['source_label'],'1993-1999','2000-2006',reg['eligible'],b,a['A']['contrast'],a['B']['contrast']])
emit('health-contrasts.csv',['region','baseline_years','evaluation_years','warm_days','budget_pct','absolute_contrast','departure_contrast'],health)
cohort=[r for r in rows('forecast','memberships.csv') if r['k']=='4']
rates={(r['date'],r['pref_code']):r for r in rows('forecast','outcome-joined.csv')}
assert len({(r['date'],r['pref_code']) for r in cohort})==len(cohort)==len(rates)
def forecast_record(r):
    s=rates[(r['date'],r['pref_code'])]
    return [r[k] for k in ['date','pref_code','A_selected','B_selected']]+[s[k] for k in ['std','expected','ordinary_prev17']]
emit('forecast-outcomes.csv',['date','pref','absolute_selected','departure_selected','adjusted_transports_per_100k','historical_weekday_expected_per_100k','prev17_alert'],map(forecast_record,cohort))
ties=rows('forecast','tie/conventions.csv')
emit('tie-orders.csv',['order_id','exclusive_per_rule','delta_transports_per_100k'],[(r['convention'],r['exclusive_slots_per_rule'],r['B_minus_A_excess_per_100k']) for r in ties])
mun=js('municipal','recount.json')
for f,h in mun['input_sha256'].items():
    if not f.startswith('../'):
        read('municipal',f)
        assert sources['municipal/'+f]['sha256']==h
dump('municipal.json',{k:v for k,v in mun.items() if k not in ['input_sha256','stress_test']})
receipts={}
for k, f in [('global','uk/RESULT.json'),('global','outcomes/RESULT.json'),('global','grid/ACQUIRED.json'),('global','grid/AUDIT.json'),('global','global-audit.json'),('forecast','forecast/RECEIPT.json'),('forecast','forecast_spot/RESULT.json'),('forecast','normals/receipt.json'),('forecast','japan_health/receipt.json'),('forecast','japan_health/baseline-receipt.json'),('forecast','audit/verified.json')]:
    receipts[k+'/'+f]=js(k,f)
fd=receipts['forecast/japan_health/receipt.json'];base=receipts['forecast/japan_health/baseline-receipt.json'];cpc=receipts['global/grid/ACQUIRED.json'];normal=receipts['forecast/normals/receipt.json'];fc=receipts['forecast/forecast/RECEIPT.json']
dump('provenance.json',{'description':'Hash of original local byte streams used for compact extraction and of the published compact files (not an external attestation). Scope of full source replay is described in README.ja.md.','original_input_records':sources,'compact_sha256':{n:hashlib.sha256((out/n).read_bytes()).hexdigest() for n in names if n!='provenance.json'},'source_details':{'cpc_provider':cpc['source_page'],'cpc_acquisition_response_count':len(cpc['source_receipts']),'cpc_2026_input_end':cpc['time_axis_end_2026'],'japan_forecast_archive_commit':fc['commit'],'japan_normals':{k:normal[k] for k in ['url','sha256','bytes']},'fdma_and_population':fd['sources'],'august_transports':fd['august_national_total'],'chicago':{'source':ch['source'],'sha256':ch['sha256_data']},'uk':{'source_commit':uk['source_commit'],'sha256_source':uk['inputs']['regEngWales.csv']}}})
