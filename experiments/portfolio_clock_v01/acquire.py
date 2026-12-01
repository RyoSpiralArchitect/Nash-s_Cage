"""Single frozen public World Bank workbook; minimal project projection (no personal columns).

Only an explicitly specified private directory under repo/.tmp may contain raw XLSX.
A failed normalization is recoverable without another network call: --replay-raw
reads the download from the same private directory but requires a *new* public dir.
Only complete, verified projections have receipt.json status COMPLETE.
"""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
from statistics import median
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
URL = 'https://search.worldbank.org/api/v3/projects/all.xlsx'
CATALOG = 'https://datacatalog.worldbank.org/search/dataset/0037800/world-bank-projects-operations'
CAP = 64 * 1024 ** 2
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
KEYS = {'id': 'Project ID', 'boardapprovaldate': 'Board Approval Date',
        'countryshortname': 'Country', 'status': 'Project Status',
        'curr_total_commitment': 'Total IBRD, IDA and Grant Commitment', 'loan_effective_date': 'Loan Effective Date'}
NULLS = {'', 'n/a', 'na', 'not available', 'unknown', 'null', 'none', '..'}


def unique_write(path, body):
    with path.open('x', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(body, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + '\n')


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(path):
    h = sha256()
    with path.open('rb') as f:
        while chunk := f.read(1024 ** 2): h.update(chunk)
    return h.hexdigest()


def require(condition, message):
    if not condition: raise ValueError(message)


def normalize_date(v, kind):
    v = v.strip()
    if v.casefold() in NULLS: return None, 'missing_date'
    try:
        if kind == 'n' and re.fullmatch(r'[1-9][0-9]{0,5}(?:\.0+)?', v):
            n = int(Decimal(v)); require(n >= 61, 'ambiguous early Excel date')
            return date(1899, 12, 30) + timedelta(days=n), None
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:T00:00:00(?:\.0+)?Z)?', v):
            return date.fromisoformat(v[:10]), None
    except (ValueError, OverflowError): pass
    return None, 'invalid_date'


def normalize_amount(v):
    v = v.strip()
    if v.casefold() in NULLS: return None, 'missing_amount'
    if ',' in v:
        if not re.fullmatch(r'-?\d{1,3}(?:,\d{3})+(?:\.\d+)?', v): return None, 'invalid_amount'
        v = v.replace(',', '')
    try:
        n = Decimal(v)
        if not n.is_finite() or n.adjusted() > 24 or n.adjusted() < -15: return None, 'invalid_amount'
        if n < 0: return None, 'negative_amount'
        if n == n.to_integral_value(): return int(n), 'zero_amount' if not n else 'positive_amount'
        return format(n, 'f'), 'fractional_amount'
    except (InvalidOperation, ValueError): return None, 'invalid_amount'


def text_of(cell, strs):
    kind = cell.get('t', 'n')
    require(cell.find(NS + 'f') is None, 'formula in selected data column')
    if kind == 'inlineStr': return ''.join(t.text or '' for t in cell.iter(NS+'t')), 's'
    value = cell.findtext(NS + 'v', default='')
    if kind == 's' and value:
        i = int(value); require(0 <= i < len(strs), 'bad string index'); return strs[i], 's'
    require(kind in ('s','n','str','d'), 'unexpected cell type: '+kind)
    return value, kind


def process(path):
    ids = set(); output = []; counts = Counter(); statuses = Counter(); by_year = defaultdict(Counter); groups = Counter()
    all_dates = []; total_amt = Decimal(0); rowno = 0; title = None; header = {}; selected = {}
    effective = Counter(); lags = []; effective_years = defaultdict(Counter)
    with ZipFile(path) as z:
        infos = z.infolist()
        require(len(infos) < 512 and len({i.filename for i in infos}) == len(infos), 'duplicate or excessive ZIP members')
        require(sum(i.file_size for i in infos) < 512 * 1024**2, 'expanded workbook cap')
        book = ET.fromstring(z.read('xl/workbook.xml')); props = book.find(NS+'workbookPr')
        require(props is None or props.get('date1904', 'false') in ('false','0'), '1904 dates unsupported')
        sheets = [s for s in book.iter(NS+'sheet') if s.get('name') == 'World Bank Projects']
        require(len(sheets)==1, 'missing or ambiguous project sheet')
        targets = [x.get('Target') for x in ET.fromstring(z.read('xl/_rels/workbook.xml.rels')) if x.get('Id') == sheets[0].get(REL)]
        require(len(targets)==1 and re.fullmatch(r'/?(?:xl/)?worksheets/sheet\d+\.xml', targets[0]), 'unexpected workbook sheet path')
        sheet = targets[0].lstrip('/'); sheet = sheet if sheet.startswith('xl/') else 'xl/'+sheet
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            with z.open('xl/sharedStrings.xml') as s:
                for _, si in ET.iterparse(s, events=('end',)):
                    if si.tag == NS+'si':
                        strings.append(''.join(t.text or '' for t in si.iter(NS+'t'))); si.clear()
        with z.open(sheet) as f:
            for _, row in ET.iterparse(f, events=('end',)):
                if row.tag != NS+'row': continue
                n = int(row.attrib['r']); require(n > rowno, 'duplicate or unordered sheet row'); rowno = n
                cells = {}
                for c in row.findall(NS+'c'):
                    col = re.fullmatch(r'([A-Z]+)'+str(n), c.attrib['r']); require(col is not None, 'invalid cell location')
                    col = col[1]
                    if n > 3 and col not in selected: continue
                    require(col not in cells, 'duplicate cell'); cells[col] = text_of(c, strings)
                row.clear()
                if n == 1:
                    title = cells.get('A', ('','s'))[0]; require(title.startswith('World Bank Projects'), 'unexpected title')
                elif n == 2: header = {col:value.strip() for col,(value,_) in cells.items()}
                elif n == 3:
                    for key, label in KEYS.items():
                        found = [col for col, (v,_) in cells.items() if v == key]
                        require(len(found) == 1 and header.get(found[0]) == label, 'missing/ambiguous field '+key)
                        selected[found[0]] = key
                else:
                    require(len(selected) == len(KEYS), 'missing schema')
                    values = {selected[col]:pair for col,pair in cells.items()}
                    ident = values.get('id', ('','s'))[0].strip()
                    require(re.fullmatch(r'P\d{6}', ident) is not None, f'missing or invalid project id at source row {n}')
                    require(ident not in ids, 'duplicate project ID '+ident); ids.add(ident)
                    counts['source_projects'] += 1
                    dt, reason = normalize_date(*values.get('boardapprovaldate', ('','s')))
                    if reason: counts[reason] += 1; continue
                    all_dates.append(dt)
                    if dt < date(1990,1,1): counts['before_window'] += 1; continue
                    if dt >= date(2024,1,1): counts['after_window'] += 1; continue
                    counts['included'] += 1; yr = by_year[dt.year]; yr['included'] += 1
                    amount, why = normalize_amount(values.get('curr_total_commitment', ('','s'))[0]); counts[why] += 1; yr[why] += 1
                    if amount is not None: total_amt += Decimal(amount)
                    group = values.get('countryshortname', ('','s'))[0].strip()
                    if group.casefold() in NULLS: group = ''; counts['missing_geography'] += 1; yr['missing_geography'] += 1
                    if group: groups[group] += 1
                    st = values.get('status', ('','s'))[0].strip() or 'UNKNOWN'; statuses[st] += 1
                    end, er = normalize_date(*values.get('loan_effective_date', ('','s')))
                    category = er or ('after_cutoff' if end > date(2026,12,1) else 'negative_lag' if end < dt else 'valid_pair')
                    effective[category] += 1; effective_years[dt.year][category] += 1
                    if category == 'valid_pair': lags.append((end-dt).days)
                    output.append({'id': ident, 'date': dt.isoformat(), 'country_group': [group] if group else [], 'amount_usd': amount})
    require(len(output)>0 and len(ids)==sum(counts[k] for k in ['included','before_window','after_window','invalid_date','missing_date']), 'coverage mismatch')
    counts.update({k:0 for k in ('duplicate_ids','invalid_date','missing_date','missing_geography','invalid_amount','negative_amount','missing_amount','zero_amount','fractional_amount','positive_amount','before_window','after_window')})
    return sorted(output, key=lambda row:(row['date'],row['id'])), dict(title=title, sheet='World Bank Projects', source_columns=KEYS,
        source_counts=dict(counts), all_valid_dates_min=str(min(all_dates)), all_valid_dates_max=str(max(all_dates)),
        cohort_reported_amount_sum_usd=str(total_amt), cohort_status_counts=dict(statuses), geography_label_counts=dict(groups),
        by_calendar_year={str(y):v for y,v in sorted(by_year.items())},
        exploratory_loan_effectivity=dict(counts={k:effective[k] for k in ('missing_date','invalid_date','after_cutoff','negative_lag','valid_pair')},
            by_board_year={str(y):v for y,v in sorted(effective_years.items())}, median_days=median(lags) if lags else None,
            cutoff='2026-12-01 inclusive',note='Descriptive, not scheduler input. Among date-cohort rows with parseable nonnegative pairs on or before cutoff. Missingness and status mix select the sample; loan effectiveness is not recipient delivery.'),
        dates='Retrospective source board date, may include scheduled and subsequently dropped projects. Not request/date of service.',
        country='One literal source countryshortname grouping (including regional/multi-country labels); empty group becomes per-ID singleton in scheduler.',
        amount='Current World Bank Total IBRD, IDA and Grant Commitment in nominal USD units, not cash, repayments, costs, or recipient outcomes. Integer or exact decimal string, null if missing/invalid/negative. Not used to schedule.',
        status='Contemporary workbook status of retained IDs only, not historical status at board date; QC only.')


def run(out, private_dir, replay=False):
    out = out.resolve(); private = private_dir.resolve(); tmp = (ROOT/'.tmp').resolve()
    require(tmp in private.parents and private != tmp and private != out and private not in out.parents and out not in private.parents, 'use isolated private subdirectory under repo/.tmp')
    if out.exists(): raise FileExistsError(out)
    if not replay: private.mkdir(parents=True, mode=0o700, exist_ok=False)
    else: require(private.is_dir(), 'private capture missing')
    out.mkdir(parents=True, exist_ok=False); raw = private/'all.xlsx'; capture = private/'download.json'; start=utc()
    try:
        if not replay:
            fd = os.open(raw, os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600)
            with os.fdopen(fd, 'wb') as f:
                # Explicit max-filesize checks transfer length; recent system curl enforces streaming cap too.
                cp=subprocess.run(['curl','--disable','--fail','--silent','--show-error','--max-time','150','--max-filesize',str(CAP),
                    '--proto','=https','--output',str(raw),'--write-out','%{http_code}\\n%header{last-modified}\\n%header{etag}\\n',URL],
                    capture_output=True, text=True, timeout=160)
            headers=cp.stdout.splitlines(); require(cp.returncode == 0 and headers and headers[0]=='200', f'capture failed, curl={cp.returncode}, HTTP={headers[:1]}')
            require(0 < raw.stat().st_size <= CAP, 'raw download size cap')
            unique_write(capture,dict(url=URL, downloaded_utc=utc(), http_status=200, last_modified=headers[1] if len(headers)>1 else None,
                etag=headers[2] if len(headers)>2 else None, bytes=raw.stat().st_size, sha256=digest(raw)))
        source=json.loads(capture.read_text()); require(source['sha256']==digest(raw) and source['bytes']==raw.stat().st_size <= CAP and source['url']==URL,'captured bytes changed')
        rows,quality=process(raw); unique_write(out/'quality.json',quality)
        with (out/'cohort.jsonl').open('x', encoding='utf-8',newline='\n') as f:
            for row in rows: f.write(json.dumps(row,sort_keys=True,separators=(',',':'),ensure_ascii=False)+'\n')
        unique_write(out/'receipt.json',dict(status='COMPLETE',provider='World Bank, Projects & Operations',catalog=CATALOG,
            credit='World Bank, Projects & Operations. This researchers’ filtered and transformed subset is not World Bank advice.',
            license='CC BY 4.0; https://creativecommons.org/licenses/by/4.0/', mode='private-byte-replay' if replay else 'one-GET',
            source=source, started_utc=start, finished_utc=utc(), rows=len(rows), public_files={p:digest(out/p) for p in ['cohort.jsonl','quality.json']},
            private_raw='Not redistributed. Obtain the exact hash-matched bytes to repeat extraction; this live URL can change.'))
    except Exception as e:
        unique_write(out/'failure.json',dict(status='FAILED',error=f'{type(e).__name__}: {e}',start=start,finished_utc=utc(),
             raw_bytes=raw.stat().st_size if raw.exists() else None,raw_sha256=digest(raw) if raw.exists() else None, automatic_retry=False)); raise


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=Path);p.add_argument('--private-dir',required=True,type=Path)
    p.add_argument('--replay-raw',action='store_true');a=p.parse_args();run(a.out,a.private_dir,a.replay_raw)
