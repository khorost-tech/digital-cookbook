"""Прогон осей статьи 04 (row- и column-таблицы) → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py plans      → одна ось, только вывод строки (пробы идут все)

Один узел YDB 26.2.1.14 (compose.yaml в корне стенда), запросы — YDB CLI внутри контейнера:
одни данные в row- и column-таблице, размер хранения по колонкам, одна аналитика на обеих (план,
статистика чтения, результат), цена однострочной и пакетной записи в колоночную таблицу, границы
HTAP в 26.2. Размеры зависят от того, как компакция разрезала порции, — они помечены «~».
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MATCHES = sum(1 for i in range(probe.ROWS) if i % 1000 == 7)      # строк с user = 7


def ok(r):
    return r['status'] == 'SUCCESS'


WRAPPERS = ('Type annotation', 'At function', 'Execution, code', 'Execution of node')


def first_error(r):
    """Первая содержательная строка ошибки — без обёрток «Type annotation», «Execution» и «At function»."""
    return next((l.strip() for l in r['out'].splitlines() if 'Error:' in l
                 and not any(w in l for w in WRAPPERS)), '')


def layout(r):
    x = r['layout']
    cols = {c['EntityName']: c for c in x['columns']}
    data = {k: c for k, c in cols.items() if k in ('id', 'ts', 'user', 'kind', 'amount', 'payload')}
    blob = sum(c['blob'] for c in data.values())
    raw = sum(c['raw'] for c in data.values())
    chunks = x['chunks']
    first = [c for c in chunks if (c['TabletId'], c['PortionId']) == (chunks[0]['TabletId'], chunks[0]['PortionId'])]
    portions = {(c['TabletId'], c['PortionId']) for c in chunks}
    return {'actual': {'column_smaller_than_row': blob * 2 < x['row']['bytes'],
                       'portion_holds_every_column': {c['EntityName'] for c in first} == set(cols),
                       'chunks_share_blobs': len({c['BlobId'] for c in first}) < len(first),
                       'chunks_more_than_portions': len(chunks) > len(portions),
                       'payload_compressed': data['payload']['blob'] * 3 < data['payload']['raw'],
                       'key_barely_compressed': data['id']['blob'] >= data['id']['raw'] * 0.9,
                       'every_column_all_rows': all(c['rows'] == probe.ROWS for c in data.values())
                       and x['row']['rows'] == probe.ROWS},
            'rows': probe.ROWS, 'portions~': x['portions'], 'waited~': x['waited~'],
            'chunks~': {'chunks': len(chunks), 'blobs': len({c['BlobId'] for c in chunks}), 'portions': len(portions),
                        'first_portion_chunks': len(first), 'first_portion_blobs': len({c['BlobId'] for c in first})},
            'sizes~': {'columns': {k: [c['blob'], c['raw']] for k, c in data.items()}, 'column_blob': blob,
                       'column_raw': raw, 'row': x['row']['bytes']},
            'listings~': {l['cmd']: l['lines'] for l in x['listings']}}


def listings(*plans):
    return {p['cmd']: p['lines'] for p in plans}


def plans(r):
    p = r['plans']
    g, f, pt = p['group'], p['filter'], p['point']
    return {'actual': {'row_point_lookup': 'TablePointLookup' in pt['ev_row']['ops'],
                       'column_key_is_range_scan': 'TableRangeScan' in pt['ev_col']['ops']
                       and 'TablePointLookup' not in pt['ev_col']['ops'],
                       'column_filter_pushdown': 'Pushdown: True' in f['ev_col']['ops'],
                       'row_filter_not_pushed': 'Pushdown: True' not in f['ev_row']['ops']
                       and 'Filter' in f['ev_row']['ops'] and 'TableFullScan' in f['ev_row']['ops'],
                       'group_by_shuffles': ['HashShuffle' in g[t]['ops'] for t in ('ev_row', 'ev_col')],
                       'reads_query_columns_only': [g[t]['columns'] == ['amount', 'id', 'kind']
                                                    for t in ('ev_row', 'ev_col')]},
            'columns': {k: {t: v[t]['columns'] for t in v} for k, v in p.items()},
            'listings': listings(*(p[k][t] for k in ('group', 'filter', 'point') for t in ('ev_row', 'ev_col')))}


def reads(r):
    p, res = r['plans'], r['results']
    f, pt = p['filter'], p['point']
    return {'actual': {'same_results': all(res[k]['ev_row'] == res[k]['ev_col'] for k in ('group', 'filter', 'point'))
                       and sum(x['n'] for x in res['filter']['ev_row']) == MATCHES,
                       'row_filter_reads_all': f['ev_row']['reads']['ev_row'] == [probe.ROWS, probe.SHARDS],
                       'column_filter_reads_matches': f['ev_col']['reads']['ev_col'][0] == MATCHES,
                       'point_one_row': [pt[t]['reads'][t][0] == 1 for t in ('ev_row', 'ev_col')]},
            'matches': MATCHES, 'reads': {k: {t: v[t]['reads'][t] for t in v} for k, v in p.items()},
            'group_result': res['group']['ev_col']}


def writes(r):
    w = r['writes']
    b, s = w['batch'], w['shards']
    single = w['single_inserted']
    batch = [n for _, _, n in w['batch_inserted']]
    per_tablet = {}
    for t, _, _ in w['batch_inserted']:
        per_tablet[t] = per_tablet.get(t, 0) + 1
    settled_n, settled_rows = w['single_settled']
    return {'actual': {'column_single_planned': w['col_single_planned'] >= b,
                       'single_inserted_seen': len(single) >= b * 0.9,
                       'single_inserted_one_row_each': bool(single) and set(single) == {1},
                       'row_single_not_planned': w['row_single_planned'] < b // 2,
                       'column_batch_one_tx': w['col_batch_planned'] <= 3,
                       'batch_inserted_per_shard': 0 < len(per_tablet) <= s and max(per_tablet.values()) == 1
                       and sum(batch) == b,
                       'compaction_merges': settled_n <= s and settled_rows == b},
            'batch': b, 'shards': s,
            'planned~': {k: w[k] for k in ('row_single_planned', 'col_single_planned', 'col_batch_planned')},
            'portions~': {'single_inserted': len(single), 'single_active': w['single_active'][0],
                          'batch_inserted': len(batch), 'batch_rows': sorted(batch),
                          'batch_per_tablet': sorted(per_tablet.values()), 'settled': settled_n},
            'settle_seconds~': w['settle_seconds~']}


def htap_limits(r):
    h = r['htap_limits']
    return {'actual': {'mixed_write_rejected': h['mixed_write']['status'] == 'PRECONDITION_FAILED'
                       and 'use both row-oriented and column-oriented tables are disabled' in h['mixed_write']['out'],
                       'insert_select_rejected': h['insert_select']['status'] == 'PRECONDITION_FAILED'
                       and 'use both row-oriented and column-oriented tables are disabled' in h['insert_select']['out'],
                       'mixed_read_allowed': ok(h['mixed_read']) and h['mixed_read']['rows'] == [{'n': MATCHES}],
                       'global_index_rejected': not ok(h['global_index']),
                       'bloom_index_accepted': ok(h['bloom_index']),
                       'stale_ro_column_rejected': h['stale_ro']['status'] != 'SUCCESS'},
            'errors': {k: first_error(h[k]) for k in ('mixed_write', 'global_index', 'stale_ro')}}


AXES = {'layout': layout, 'plans': plans, 'reads': reads, 'writes': writes, 'htap_limits': htap_limits}


def expected():
    hyp = json.loads((ROOT / 'expected.json').read_text())
    exp = dict(hyp['checks'])
    for k in sorted(k for k in hyp if k.startswith('revision')):
        exp.update(hyp[k].get('checks', {}))
    return exp


def main():
    if not sys.argv[1:]:
        (ROOT / 'fixtures/RUN-COMPLETE').unlink(missing_ok=True)
    exp = expected()
    names = sys.argv[1:] or list(exp)
    if sorted(exp) != sorted(AXES) and not sys.argv[1:]:
        raise RuntimeError('набор осей не совпал с гипотезами')
    results = probe.measure()
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/raw.json').write_text(json.dumps(results, ensure_ascii=False, indent=1))
    rows = []
    for key in names:
        value = AXES[key](results)
        actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'один узел YDB 26.2.1.14, YDB CLI в контейнере узла',
               'cmd': 'python3 scripts/run-checks.py ' + key, 'actual': actual,
               'outcome': 'match' if actual == exp[key] else 'mismatch', 'detail': describe(key, actual), **value}
        rows.append(row)
        print(json.dumps({k: row[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False), flush=True)
        if row['outcome'] != 'match':
            print('расхождение', key, json.dumps(actual, ensure_ascii=False), file=sys.stderr, flush=True)
    if not sys.argv[1:]:
        (ROOT / 'fixtures/checks.jsonl').write_text(
            ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows) + 'COMPLETE\n')
    if any(r['outcome'] != 'match' for r in rows):
        raise SystemExit('измерение противоречит гипотезе; фиксируйте revision_* до сессий')


if __name__ == '__main__':
    main()
