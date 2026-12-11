"""Прогон осей статьи 03 (YQL и обработка запросов) → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py plans      → одна ось, только вывод строки (пробы идут все)

Один узел YDB 26.2.1.14 (compose.yaml в корне стенда), запросы — YDB CLI внутри контейнера:
строгая типизация и её границы, неявные приведения, планы и объём чтения, вторичные индексы на
чтении и записи, соединения по ключу и не по ключу.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
USERS = 20000
BELOW = sum(1 for i in range(USERS) if i * probe.STEP < probe.BOUND)   # ключей ниже границы первой партиции


def rejected(r, text):
    return r['status'] == 'GENERIC_ERROR' and 'Type annotation' in r['out'] and text in r['out']


def ok(r):
    return r['status'] == 'SUCCESS'


def first_error(r):
    return next((l.strip() for l in r['out'].splitlines() if 'Error:' in l and 'At function' not in l
                 and 'Type annotation' not in l), '')


def typing_compile(r):
    t = r['typing']
    lt = t['literal_types']
    return {'actual': {'add_int_string_rejected': rejected(t['add_int_string'], 'Cannot add type Int32 and String'),
                       'compare_key_string_rejected': rejected(t['compare_key_string'], "Uint64 '==' String"),
                       'script_rejected_whole': rejected(t['script'], 'Cannot add type Int32 and String'),
                       'earlier_upsert_not_applied': t['rows_after_script'] == 0,
                       'negative_into_unsigned_rejected': rejected(t['negative_into_unsigned'],
                                                                   "Failed to convert 'u': Int32 to Optional<Uint32>"),
                       'fitting_literal_accepted': ok(t['fitting_literal']),
                       'computed_string_into_utf8_rejected': rejected(t['computed_string_into_utf8'],
                                                                      "Failed to convert 's': String to Optional<Utf8>"),
                       'literal_string_into_utf8_accepted': ok(t['literal_string_into_utf8']),
                       'invalid_utf8_literal_rejected': rejected(t['invalid_utf8_literal'], 'Utf8'),
                       'computed_utf8_into_utf8_accepted': ok(t['computed_utf8_into_utf8']),
                       'cast_string_into_utf8_accepted': ok(t['cast_string_into_utf8']),
                       'literal_types': [lt['s'], lt['i'], lt['u']]},
            'errors': {k: first_error(t[k]) for k in ('add_int_string', 'compare_key_string',
                                                       'negative_into_unsigned', 'computed_string_into_utf8',
                                                       'invalid_utf8_literal')}}


def typing_runtime(r):
    t = r['runtime']
    c, d = t['casts']['rows'][0], t['division']['rows'][0]
    return {'actual': {'failed_casts_null': c['a'] is None and c['b'] is None and c['c'] == 12,
                       'division_by_zero_null': d['a'] == 3 and d['b'] is None and d['c'] is None,
                       'division_type': d['t'],
                       'unwrap_fails_at_runtime': t['unwrap']['status'] == 'PRECONDITION_FAILED'
                       and 'Failed to unwrap empty optional' in t['unwrap']['out'],
                       'eq_null_finds_nothing': ok(t['eq_null']) and t['eq_null']['rows'] == [],
                       'eq_null_warns': 'code: 4529' in t['eq_null']['out'],
                       'is_null_finds': ok(t['is_null']) and len(t['is_null']['rows']) > 0}}


def implicit_casts(r):
    t = r['implicit']
    o, m = t['overflow']['rows'][0], t['mixed_sign']['rows'][0]
    w = t['widen']['rows'][0]
    cmp = t['compare']['rows'][0]
    return {'actual': {'int32_overflow_wraps': o['a'] == -2147483648,
                       'int64_overflow_wraps': o['b'] == -9223372036854775808,
                       'mixed_sign_goes_negative': m['u'] == 3000000000 and m['p'] < 0,
                       'mixed_sign_only_warns': ok(t['mixed_sign']) and 'code: 1107' in t['mixed_sign']['out'],
                       'unsigned_literal_correct': m['q'] == 3000000001,
                       'widening': [w['a'], w['b']],
                       'sum_type': t['sum_type']['rows'][0]['t'],
                       'mixed_compare_correct': cmp['a'] is True and cmp['b'] is True},
            'mixed_sign': {'u': m['u'], 'p': m['p'], 'q': m['q'], 't': m['t']},
            'listings': {t['mixed_sign']['cmd']: [l.rstrip() for l in t['mixed_sign']['out'].splitlines() if l.strip()]}}


def listings(*plans):
    return {p['cmd']: p['lines'] for p in plans}


def plans(r):
    p = r['plans']
    pt, rg, fu, gr = p['point'], p['range'], p['full'], p['group']
    return {'actual': {'point_lookup': 'TablePointLookup' in pt['ops'],
                       'point_one_row_one_partition': pt['reads']['users'] == [1, 1],
                       'range_scan': 'TableRangeScan' in rg['ops'],
                       'range_one_partition': rg['reads']['users'] == [BELOW, 1],
                       'full_scan_by_column': 'TableFullScan' in fu['ops'],
                       'full_scan_reads_all': fu['reads']['users'] == [USERS, 4],
                       'group_by_shuffles': 'HashShuffle' in gr['ops']},
            'rows': USERS, 'below_bound': BELOW, 'reads': {k: v['reads'] for k, v in p.items()},
            'listings': listings(pt, fu, gr)}


def stage_chain(lines):
    """Исполненный план снизу вверх: стадии ({stage, reads, out}) и соединения между ними."""
    items, cur = [], None
    for line in lines:
        s = line.strip()
        if s.startswith('└──<'):
            items.append(s[4:-1])
        elif s.startswith('└──'):
            cur = {'reads': {}}
            items.append(cur)
        elif s.startswith('Table: '):
            for t in json.loads(s[len('Table: '):]):
                cur['reads'][t['Path'].replace('/local/', '')] = t['ReadRows']['Sum']
        elif s.startswith('OutputRows:'):
            cur['out'] = json.loads(s.split(':', 1)[1])['Sum']
        elif s.startswith('PhysicalStageId:'):
            cur['stage'] = int(s.split(':', 1)[1])
    return [i for i in reversed(items) if isinstance(i, str) or 'stage' in i]


def index_read(r):
    x = r['index_read']
    a, f, c, n, st = x['auto'], x['function'], x['covered'], x['not_covered'], x['auto_stages']
    leaf = next((l for l in st['lines'] if 'TableRangeScan' in l), '')
    idx = 'users/idx_email/indexImplTable'
    cidx = 'users/idx_city/indexImplTable'
    found = c['reads'].get(cidx, [0, 0])[0]
    return {'actual': {'index_chosen_without_view': 'TableLookup' in a['ops'] and 'TableFullScan' not in a['ops'],
                       'index_reads_one_row_each': a['reads'].get(idx, [0])[0] == 1 and a['reads'].get('users', [0])[0] == 1,
                       'function_loses_index': 'TableFullScan' in f['ops'] and f['reads']['users'] == [USERS, 4],
                       'covering_reads_only_index': found > 0 and 'users' not in c['reads'],
                       'not_covering_reads_table_per_row': n['reads'].get(cidx, [0])[0] == found
                       and n['reads'].get('users', [0])[0] == found,
                       'stage_chain': stage_chain(st['lines']),
                       'index_stage_reads_only_key': 'Table: users/idx_email/indexImplTable' in leaf
                       and 'ReadColumns: ["id"]' in leaf},
            'city_rows': found, 'reads': {k: v['reads'] for k, v in x.items() if 'reads' in v},
            'listings': listings(a, c, n, st)}


def index_write(r):
    w = r['index_write']
    b = w['batch']
    return {'actual': {'plain_not_planned': w['w_plain'] < b // 2,
                       'sync_planned': w['w_sync'] >= b,
                       'async_not_planned': w['w_async'] < b // 2,
                       'sync_write_reads_table': w['reads_sync'].get('w_sync', [0])[0] > 0,
                       'plain_write_does_not_read': w['reads_plain'].get('w_plain', [0])[0] == 0,
                       'async_rejected_in_serializable': w['async_serializable']['status'] == 'PRECONDITION_FAILED'
                       and 'code: 2029' in w['async_serializable']['out'],
                       'async_readable_stale_ro': w['async_stale_ro']['status'] == 'SUCCESS'
                       and w['async_stale_ro']['rows'] == [{'id': 7}],
                       'async_not_chosen_automatically': 'TableFullScan' in w['async_auto']['ops']},
            'batch': b, 'planned~': {k: w[k] for k in ('w_plain', 'w_sync', 'w_async')},
            'reads_sync': w['reads_sync'], 'async_error': first_error(w['async_serializable'])}


def joins(r):
    j = r['joins']
    k, c = j['by_key'], j['by_column']
    return {'actual': {'key_join_lookup': 'InnerJoin (Lookup)' in k['ops'],
                       'key_join_reads_few': 0 < k['reads']['users'][0] <= k['reads']['orders'][0]
                       and k['reads']['users'][1] == 1,
                       'column_join_map': 'InnerJoin (Map)' in c['ops'],
                       'column_join_full_scan': c['reads']['users'] == [USERS, 4],
                       'matches': [k['matches'], c['matches']]},
            'reads': {'by_key': k['reads'], 'by_column': c['reads']}, 'listings': listings(k, c)}


AXES = {'typing_compile': typing_compile, 'typing_runtime': typing_runtime, 'implicit_casts': implicit_casts,
        'plans': plans, 'index_read': index_read, 'index_write': index_write, 'joins': joins}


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
