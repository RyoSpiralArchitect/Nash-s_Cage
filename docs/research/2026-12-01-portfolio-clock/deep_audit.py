"""Read-only, post-hoc checks on the sealed project-clock assay.

panel: tally original decisions under several scoring windows; replay only the
original paired settings needed for adverse traces. No parameter changes.
source: read the hash-matched private workbook; publish aggregate diagnostics
only. No network or projection changes. The two outputs are separable.
"""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import gzip
import hashlib
from itertools import groupby, product
import json
from pathlib import Path
from statistics import median
import sys
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[3]
ART = ROOT / 'artifacts/portfolio_clock_v01'
SOURCE = ART / 'source_20261201'
RUN = ART / 'returned-run'
NOTE = Path(__file__).resolve().parent
YEARS = range(1990, 2024)
SETTINGS = set(product(YEARS, (8, 16), (4, 8), (0, 1)))
ARMS = tuple(''.join(bits) for bits in product('01', repeat=3))
EDGES = tuple((a, a[:j]+'0'+a[j+1:]) for a in ARMS for j in range(3) if a[j]=='1') + (('111', '000'),)
HORIZONS = (2, 4, 8, 'end')
END = 60
HEADER = ('year', 'id', 'arrival', 'liquidity', 'slots', 'reverse', 'arm', 'delivered')
KEYS = ('year', 'liquidity', 'slots', 'reverse')
PAIR_KEYS = ('n', 'before', 'after', 'gained', 'lost', 'both', 'neither')
STAGES = ('later_review', 'same_review', 'earlier_review', 'no_review_by_end')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def period(year):
    if year >= 2020:
        return '2020-23'
    start = year // 10 * 10
    return f'{start}-{(start+9)%100:02}'


def fiscal_bin(day):
    if day.month == 6 and 23 <= day.day <= 29:
        return 'Jun23-29'
    if (day.month, day.day) == (6, 30):
        return 'Jun30'
    if day.month == 7 and day.day <= 7:
        return 'Jul01-07'
    return 'other'


def compare(roster, before, after, window):
    """Return counts and membership, treating non-completion as not timely."""
    def timely(delivery, ident):
        t = delivery[ident]
        return t is not None and t <= (END if window == 'end' else roster[ident] + window)

    b = {i for i in roster if timely(before, i)}
    a = {i for i in roster if timely(after, i)}
    gained, lost = a - b, b - a
    n = len(roster)
    return dict(n=n, before=len(b), after=len(a), gained=len(gained), lost=len(lost),
                both=len(a & b), neither=n - len(a | b)), gained, lost


def summarize(tally, row):
    tally.update(row)
    tally['settings'] += 1
    tally['net_positive' if row['after'] > row['before'] else
          'net_negative' if row['after'] < row['before'] else 'net_zero'] += 1
    tally['settings_with_loss'] += bool(row['lost'])
    tally['net_nondecrease_with_loss'] += bool(row['lost'] and row['after'] >= row['before'])


def load_cohort():
    rec = read(SOURCE / 'receipt.json')
    seal = read(ART / 'seal.json')
    for name, expected in rec['public_files'].items():
        path = SOURCE / name
        require(sha(path) == expected == seal['sha256'][str(path.relative_to(ROOT))], 'source digest mismatch')
    path = SOURCE / 'receipt.json'
    require(sha(path) == seal['sha256'][str(path.relative_to(ROOT))], 'source receipt differs from seal')
    items = {}
    with (SOURCE / 'cohort.jsonl').open(encoding='utf-8') as f:
        for line in f:
            r = json.loads(line)
            d = date.fromisoformat(r['date'])
            require(r['id'] not in items and d.year in YEARS, 'duplicate/out-of-period ID')
            items[r['id']] = (d, r['country_group'], r['amount_usd'])
    require(len(items) == rec['rows'], 'source row count differs from receipt')
    return items, rec


def trace_losses(rows, setting, decided, losses):
    # Delay the import: source profiling and endpoint arithmetic do not use the model.
    from engine import simulate
    _, liquidity, slots, reverse = setting
    trace = {}
    for a in ('110', '111'):
        d, info = simulate(rows, shared=1, split=1, rebook=int(a[2]),
                           liquidity=liquidity, slots=slots, reverse=reverse, trace=True)
        require(d == decided[a], f'trace differs from preserved deliveries in {setting} {a}')
        review = {e[2]: (e[0], e[4]) for e in info['events'] if e[1] == 'review_book'}
        moves = Counter(e[0] for e in info['events'] if e[1] == 'pull_forward')
        trace[a] = review, moves, info['weekly']
    out = []
    for ident in sorted(losses):
        old_rev, old_book = trace['110'][0][ident]
        new_rev, new_book = trace['111'][0].get(ident, (None, None))
        stage = (STAGES[3] if new_rev is None else STAGES[0] if new_rev > old_rev else
                 STAGES[1] if new_rev == old_rev else STAGES[2])
        moves = trace['111'][1][old_rev]
        used = trace['111'][2][old_rev][2]
        signature = (new_rev is None or new_rev > old_rev) and moves > 0 and used == slots
        out.append(dict(zip(KEYS, setting)) | dict(
            id=ident, review_stage=stage, fixed_review=old_rev, flex_review=new_rev,
            fixed_booked=old_book, flex_booked=new_book,
            fixed_delivery=decided['110'][ident], flex_delivery=decided['111'][ident],
            flex_pull_forwards_at_fixed_review=moves, flex_used_slots_at_fixed_review=used,
            concurrent_full_shared_slot_signature=signature))
    return out


def panel_audit():
    cohort, src = load_cohort()
    rec = read(RUN / 'receipt.json')
    require(rec['seal_sha256'] == sha(ART / 'seal.json'), 'run sealed for a different input')
    engine_path = 'experiments/portfolio_clock_v01/engine.py'
    require(sha(ROOT / engine_path) == read(ART / 'seal.json')['sha256'][engine_path],
            'trace engine differs from the frozen version')
    for name in ('panel.tsv.gz', 'summary.json'):
        require(sha(RUN / name) == rec['outputs'][name], f'mismatched run file: {name}')
    original = read(RUN / 'summary.json')
    require(original['real_project_ids'] == len(cohort), 'run/cohort size mismatch')
    published = {tuple(r[k] for k in KEYS) + (r['comparison'],): {k: r[k] for k in PAIR_KEYS}
                 for r in original['pairs']}
    require(len(published) == len(original['pairs']) == len(SETTINGS) * len(EDGES), 'summary shape')
    roster = {y: {} for y in YEARS}
    work = {}
    for i, (d, group, _) in cohort.items():
        roster[d.year][i] = (d-date(d.year, 1, 1)).days//7
        work[i] = json.dumps(['group', group] if group else ['unknown', i], ensure_ascii=False)
    windows = defaultdict(Counter)
    settings = []
    strata = defaultdict(Counter)
    edges = defaultdict(Counter)
    adverse = []
    reviewed_settings = 0
    gains, losses = set(), set()
    seen = set()
    row_count = 0
    with gzip.open(RUN / 'panel.tsv.gz', 'rt', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t', strict=True)
        require(tuple(reader.fieldnames or ()) == HEADER, 'panel schema')
        for s, block in groupby(reader, key=lambda r: tuple(int(r[k]) for k in KEYS)):
            require(s in SETTINGS - seen, f'bad setting or duplicate block {s}')
            seen.add(s)
            at = roster[s[0]]
            outcomes = {a: {} for a in ARMS}
            for r in block:
                row_count += 1
                i, a = r['id'], r['arm']
                require(None not in r and None not in r.values(), 'malformed TSV')
                require(a in outcomes and i in at and i not in outcomes[a], 'duplicate/unknown arm or ID')
                arrive = int(r['arrival'])
                t = int(r['delivered']) if r['delivered'] else None
                require(arrive == at[i] and (t is None or arrive <= t <= END), 'invalid event clock')
                outcomes[a][i] = t
            require(all(m.keys() == at.keys() for m in outcomes.values()), 'incomplete condition')
            for a, b in EDGES:
                row, _, _ = compare(at, outcomes[b], outcomes[a], 4)
                c = a+'-'+b
                require(row == published[s + (c,)], f'recount mismatch: {s} {c}')
                summarize(edges[c], row)
            for h in HORIZONS:
                b, a = outcomes['110'], outcomes['111']
                row, gain, loss = compare(at, b, a, h)
                summarize(windows[str(h)], row)
                settings.append(dict(zip(KEYS, s)) | dict(window=h, **row))
                if h != 4:
                    continue
                for key in (period(s[0]), f'cash{s[1]}/slots{s[2]}/reverse{s[3]}'):
                    summarize(strata[key], row)
                gains.update(gain)
                losses.update(loss)
                if loss:
                    reviewed_settings += 1
                    rows = [(i, t, work[i]) for i, t in sorted(at.items())]
                    adverse.extend(trace_losses(rows, s, outcomes, loss))
    require(seen == SETTINGS and row_count == original['case_arm_rows'] == len(cohort)*64,
            'not the complete saved panel')
    require(len(adverse) == windows['4']['lost'], 'missing adverse traces')
    require(reviewed_settings == windows['4']['settings_with_loss'], 'loss condition mismatch')
    stages = Counter(a['review_stage'] for a in adverse)
    late = Counter(a['flex_delivery']-a['fixed_delivery'] for a in adverse if a['flex_delivery'] is not None)
    return dict(
        claim='retrospective descriptive audit of unchanged F0 decisions; not real effects',
        input_sha256=dict(cohort=src['public_files']['cohort.jsonl'], panel=rec['outputs']['panel.tsv.gz'],
                          summary=rec['outputs']['summary.json'], seal=rec['seal_sha256']),
        case_arm_rows=row_count, unique_cohort_ids=len(cohort), by_window=windows,
        by_setting=settings, main_four_week_strata=strata, all_four_week_edges=edges,
        four_week_unique_ids=dict(gained=len(gains), lost=len(losses), gained_and_lost=len(gains & losses)),
        loss_traces=dict(settings_replayed=reviewed_settings, stage_counts={s: stages[s] for s in STAGES},
                         flex_delivered_after_deadline=sum(late.values()), flex_not_delivered_at_end=len(adverse)-sum(late.values()),
                         change_in_delivery_week_if_delivered=dict(sorted(late.items())),
                         concurrent_full_shared_slot_signature=sum(a['concurrent_full_shared_slot_signature'] for a in adverse),
                         adverse=adverse))


def source_rows(raw, ids):
    # Exact captured workbook schema, no public enriched rows and no download.
    from acquire import NS, text_of, normalize_date
    columns = {'id', 'boardapprovaldate', 'status', 'loan_effective_date'}
    selected = {}
    strs = []
    with ZipFile(raw) as z:
        with z.open('xl/sharedStrings.xml') as f:
            for _, e in ET.iterparse(f, events=('end',)):
                if e.tag == NS+'si':
                    strs.append(''.join(t.text or '' for t in e.iter(NS+'t')))
                    e.clear()
        with z.open('xl/worksheets/sheet1.xml') as f:
            for _, row in ET.iterparse(f, events=('end',)):
                if row.tag != NS+'row':
                    continue
                n = int(row.attrib['r'])
                if n < 3:
                    row.clear()
                    continue
                values = {}
                for c in row.findall(NS+'c'):
                    col = c.attrib['r'].rstrip('0123456789')
                    if n == 3:
                        key, _ = text_of(c, strs)
                        if key in columns:
                            require(key not in selected.values(), 'ambiguous source column')
                            selected[col] = key
                    elif col in selected:
                        values[selected[col]] = text_of(c, strs)
                row.clear()
                if n == 3:
                    require(set(selected.values()) == columns, 'raw schema drift')
                    continue
                i = values.get('id', ('', 's'))[0].strip()
                if i in ids:
                    d, _ = normalize_date(*values['boardapprovaldate'])
                    e, reason = normalize_date(*values.get('loan_effective_date', ('', 's')))
                    status = values.get('status', ('', 's'))[0].strip() or 'UNKNOWN'
                    yield i, d, status, e, reason


def source_audit(raw):
    items, rec = load_cohort()
    require(sha(raw) == rec['source']['sha256'], 'only captured raw workbook allowed')
    seen = set()
    metrics = defaultdict(Counter)
    lags = defaultdict(list)
    dates = defaultdict(Counter)
    for ident, board, status, end, why in source_rows(raw, items):
        d, _, amount = items[ident]
        require(ident not in seen and d == board, 'duplicate raw ID or unstable date')
        seen.add(ident)
        timing = why or ('after_cutoff' if end > date(2026,12,1) else
                         'negative_lag' if end < d else 'valid_pair')
        for group in ('all', 'status:'+status, period(d.year), period(d.year)+'/'+status):
            m = metrics[group]
            m['n'] += 1
            m['amount_missing'] += amount is None
            m['amount_zero'] += amount == 0
            m[timing] += 1
            if timing == 'valid_pair':
                lags[group].append((end-d).days)
        for key in ('all', period(d.year)):
            stamp = dates[key]
            b = fiscal_bin(d)
            stamp[b+'|all'] += 1
            stamp[b+'|'+status] += 1
            stamp[b+'|weekend'] += d.weekday() >= 5
    q = read(SOURCE/'quality.json')
    require(seen == items.keys(), 'missing retained raw ID')
    for k, v in q['cohort_status_counts'].items():
        require(metrics['status:'+k]['n'] == v, 'status margins')
    for k, v in q['exploratory_loan_effectivity']['counts'].items():
        require(metrics['all'][k] == v, 'effectivity margins')
    require(metrics['all']['amount_missing'] == q['source_counts']['missing_amount'], 'amount margins')
    require(median(lags['all']) == q['exploratory_loan_effectivity']['median_days'], 'median margin')
    require(dates['all']['Jun30|all'] == read(NOTE/'HEAPING.json')['june_30_ids'], 'calendar audit margin')
    return dict(claim='observed source fields only, not time to payout or recipient protection',
                raw_sha256=rec['source']['sha256'], source_projection_sha256=rec['public_files']['cohort.jsonl'],
                status_as_of=q['title'], period_rule='calendar-year groups, not World Bank fiscal year',
                dates=dates, data={key: dict(counts=metric,
                                           median_valid_lag_days=median(lags[key]) if lags[key] else None)
                                   for key, metric in sorted(metrics.items())})


if __name__ == '__main__':
    sub_dir = ROOT/'experiments/portfolio_clock_v01'
    sys.path.insert(0, str(sub_dir))
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command', required=True)
    p = sub.add_parser('panel')
    p.add_argument('--out', required=True, type=Path)
    p = sub.add_parser('source')
    p.add_argument('--raw', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    args = cli.parse_args()
    result = panel_audit() if args.command == 'panel' else source_audit(args.raw)
    with args.out.open('x', encoding='utf-8', newline='\n') as f:
        json.dump(result, f, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False)
        f.write('\n')
    print(f'PASS {args.command}: {args.out}')
