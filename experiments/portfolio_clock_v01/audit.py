"""Recount the registered project-clock panel independently of all model code.

Reads the normalized cohort, simulated delivery weeks and published paired counts.
It checks membership/denominators and endpoint arithmetic, not whether the queue
or its resource ledger actually implements the hypothesized policy. Requires only
one eight-arm setting in memory at once; case/arm order inside it is immaterial.
"""
import argparse
import csv
from datetime import date
import gzip
from itertools import product
import json
from pathlib import Path


YEARS = range(1990, 2024)
ARMS = tuple(''.join(bits) for bits in product('01', repeat=3))
COMPARISONS = sorted(
    {(arm, arm[:bit] + '0' + arm[bit + 1:]) for arm in ARMS
     for bit in range(3) if arm[bit] == '1'} | {('111', '000')})
SETTINGS = frozenset(product(YEARS, (8, 16), (4, 8), (0, 1)))
HEADER = ('year', 'id', 'arrival', 'liquidity', 'slots', 'reverse', 'arm', 'delivered')
COUNTS = ('n', 'before', 'after', 'gained', 'lost', 'both', 'neither')


def require(ok, description):
    if not ok:
        raise ValueError(description)


def cohort_index(path):
    by_year = {year: {} for year in YEARS}
    seen = set()
    with Path(path).open(encoding='utf-8') as source:
        for line_no, line in enumerate(source, 1):
            rec = json.loads(line)
            ident = rec['id']; day = date.fromisoformat(rec['date'])
            require(type(ident) is str and ident and ident.strip() == ident,
                    f'bad cohort ID at line {line_no}')
            require(day.year in by_year, f'cohort date outside study: {ident}')
            require(ident not in seen, f'duplicate cohort ID: {ident}')
            seen.add(ident)
            by_year[day.year][ident] = (day - date(day.year, 1, 1)).days // 7
    return by_year


def claimed_counts(path):
    records = json.loads(Path(path).read_text(encoding='utf-8'))['pairs']
    require(isinstance(records, list), 'summary pairs must be an array')
    claimed = {}
    for row in records:
        key = tuple(row[k] for k in ('year', 'liquidity', 'slots', 'reverse'))
        require(all(type(v) is int for v in key) and key in SETTINGS, f'bad summary setting: {key}')
        full = key + (row['comparison'],)
        require(full not in claimed, f'duplicate summary key: {full}')
        require(all(type(row[k]) is int and row[k] >= 0 for k in COUNTS), f'bad count: {full}')
        claimed[full] = tuple(row[k] for k in COUNTS)
    expected = {setting + (a + '-' + b,) for setting in SETTINGS for a, b in COMPARISONS}
    require(set(claimed) == expected, 'missing or extra comparisons/settings in summary')
    return claimed


def audit(cohort_path, panel_path, summary_path):
    by_year = cohort_index(cohort_path)
    claimed = claimed_counts(summary_path)
    completed = set(); row_count = 0; comparison_count = 0
    totals = {k: dict.fromkeys(COUNTS, 0) for k in ('111-110', '111-000')}

    def check_setting(setting, seen, timely):
        nonlocal comparison_count
        expected_ids = by_year[setting[0]].keys()
        for arm in ARMS:
            require(seen[arm] == expected_ids, f'incomplete arm {setting} {arm}')
        for a, b in COMPARISONS:
            key = a + '-' + b
            n = len(expected_ids); ta, tb = timely[a], timely[b]
            gained = len(ta - tb); lost = len(tb - ta)
            both = len(ta & tb); neither = n - len(ta | tb)
            values = n, len(tb), len(ta), gained, lost, both, neither
            require(gained + lost + both + neither == n and len(ta) - len(tb) == gained - lost,
                    f'paired identities inconsistent: {setting} {key}')
            require(claimed[setting + (key,)] == values, f'summary mismatch: {setting} {key} != {values}')
            comparison_count += 1
            if key in totals:
                for k, v in zip(COUNTS, values): totals[key][k] += v
        completed.add(setting)

    def empty_arms():
        return {arm: set() for arm in ARMS}

    current = None; seen = {}; timely = {}
    with gzip.open(panel_path, 'rt', encoding='utf-8', newline='') as source:
        reader = csv.DictReader(source, delimiter='\t', strict=True)
        require(reader.fieldnames and len(reader.fieldnames) == len(HEADER) and
                set(reader.fieldnames) == set(HEADER), f'panel header mismatch: {reader.fieldnames}')
        for rec in reader:
            row_count += 1
            require(None not in rec and None not in rec.values(), f'bad TSV width: {row_count}')
            setting = tuple(int(rec[k]) for k in ('year', 'liquidity', 'slots', 'reverse'))
            require(setting in SETTINGS, f'bad panel setting: {setting}')
            if setting != current:
                if current is not None:
                    check_setting(current, seen, timely)
                require(setting not in completed, f'noncontiguous or duplicated setting: {setting}')
                current = setting; seen = empty_arms(); timely = empty_arms()
            ident, arm = rec['id'], rec['arm']
            require(arm in seen, f'bad arm: {arm}')
            require(ident in by_year[setting[0]], f'unknown case or wrong year: {ident}')
            require(ident not in seen[arm], f'duplicate panel case: {setting} {arm} {ident}')
            seen[arm].add(ident)
            arrival = by_year[setting[0]][ident]
            require(int(rec['arrival']) == arrival, f'wrong arrival week: {ident}')
            if rec['delivered'] != '':
                t = int(rec['delivered'])
                require(arrival <= t <= 60, f'impossible delivery week {t}: {ident}')
                if t <= arrival + 4:
                    timely[arm].add(ident)
    if current is not None:
        check_setting(current, seen, timely)
    # An empty cohort-year produces no panel rows; the summary must still retain
    # its eight settings and explicitly report zero for every endpoint.
    for setting in SETTINGS - completed:
        require(not by_year[setting[0]], f'missing setting: {setting}')
        check_setting(setting, empty_arms(), empty_arms())
    n = sum(map(len, by_year.values()))
    require(n > 0 and row_count == 64 * n, 'empty cohort or unexpected panel row count')
    return dict(status='PASS', unique_cases=n, panel_rows=row_count,
                settings=len(completed), comparisons=comparison_count,
                sums_over_repeated_settings_not_independent_cases=totals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cohort', 'panel', 'summary'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.cohort, args.panel, args.summary), sort_keys=True))
