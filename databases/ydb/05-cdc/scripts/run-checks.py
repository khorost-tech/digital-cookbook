"""Прогон осей статьи 05 (топики и CDC) → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py barriers   → одна ось, только вывод строки (пробы идут все)

Один узел YDB 26.2.1.14 (compose.yaml в корне стенда), всё через YDB CLI внутри контейнера:
формат записей changefeed, связь с транзакциями, читатели и коммит, барьеры и граница полноты,
трансфер из changefeed строковой таблицы в колоночную. Метки времени и задержки помечены «~».
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def ok(r):
    return r['status'] == 'SUCCESS'


def errors(r):
    """Все строки ошибки без префикса <main> — первая у отказа схемы лишь обёртка операции."""
    return [l.split('Error: ', 1)[1] for l in r['out'].splitlines() if 'Error: ' in l]


def of(msgs, key):
    return [m for m in msgs if m['record'].get('key') == [key]]


def kind(m):
    r = m['record']
    return ('erase' if 'erase' in r else 'update') + ('+old' if 'oldImage' in r else '') + ('+new' if 'newImage' in r else '')


def records(r):
    x = r['records']
    msgs = x['c1']
    a, b, c = of(msgs, probe.A), of(msgs, probe.B), of(msgs, probe.C)
    initial = [m for m in a[:1] + b[:1]]
    return {'actual': {'topic_partitions_match_table': x['describe']['partitions'] == 4,
                       'initial_scan_delivers_existing': len(initial) == 2 and all(
                           kind(m) == 'update+new' and m['record']['newImage'] == {'bal': 100} for m in initial),
                       'insert_has_new_only': bool(c) and kind(c[0]) == 'update+new' and c[0]['record']['newImage'] == {'bal': 5},
                       'update_has_old_and_new': len(a) == 2 and kind(a[1]) == 'update+old+new'
                       and a[1]['record']['oldImage'] == {'bal': 100} and a[1]['record']['newImage'] == {'bal': 90},
                       'delete_is_erase_with_old': bool(c) and kind(c[-1]) == 'erase+old'
                       and c[-1]['record']['oldImage'] == {'bal': probe.UPDATES},
                       'every_record_has_ts': all(len(m['record'].get('ts', [])) == 2 for m in msgs)},
            'kinds': {'A': [kind(m) for m in a], 'C': sorted({kind(m) for m in c})},
            'listings~': {x['listing']['cmd']: x['listing']['lines']}}


def transactions(r):
    x = r['records']
    msgs = x['c1']
    a, b, c = of(msgs, probe.A), of(msgs, probe.B), of(msgs, probe.C)
    pair = (a[1:2], b[1:2])
    updates = [m['record']['newImage']['bal'] for m in c if 'newImage' in m['record']]
    return {'actual': {'aborted_tx_no_records': x['aborted_status'] != 'SUCCESS' and not of(msgs, probe.D),
                       'cross_shard_tx_same_ts': all(pair) and pair[0][0]['partition'] != pair[1][0]['partition']
                       and pair[0][0]['record']['ts'] == pair[1][0]['record']['ts'],
                       'per_key_order': len({m['partition'] for m in c}) == 1
                       and updates == [5] + list(range(1, probe.UPDATES + 1)),
                       'single_row_txid_max': bool(c) and c[0]['record']['ts'][1] == probe.UINT64_MAX},
            'records': len(msgs), 'c_records': len(c), 'aborted_status': x['aborted_status']}


def consumers(r):
    x = r['records']
    body = lambda ms: sorted(json.dumps(m['record'], sort_keys=True) for m in ms)
    return {'actual': {'second_consumer_reads_all': bool(x['c1']) and body(x['c2']) == body(x['c1']),
                       'committed_reread_empty': x['c1_again'] == [],
                       'uncommitted_reread_same': bool(x['c2']) and body(x['c2_again']) == body(x['c2'])},
            'counts': [len(x['c1']), len(x['c1_again']), len(x['c2']), len(x['c2_again'])]}


def barriers(r):
    x = r['barriers']
    parts = {}
    for m in sorted(x['messages'], key=lambda m: (m['partition'], m['offset'])):
        parts.setdefault(m['partition'], []).append(m['record'])
    monotone, behind, last, data = True, False, {}, []
    for p, recs in parts.items():
        seen = None
        for rec in recs:
            if 'resolved' in rec:
                cur = tuple(rec['resolved'])
                monotone &= seen is None or cur >= seen
                seen = cur
            else:
                data.append(tuple(rec['ts']))
                behind |= seen is not None and tuple(rec['ts']) < seen     # документация: метка раньше барьера
        last[p] = seen
    boundary = min(v for v in last.values() if v) if all(last.values()) and last else None
    return {'actual': {'barriers_in_every_partition': len(parts) == 4 and all(last.values()),
                       'barriers_monotone': monotone,
                       'no_change_behind_barrier': not behind and bool(data),
                       'boundary_covers_writes': boundary is not None and len(data) == x['writes']
                       and all(t < boundary for t in data)},
            'writes': x['writes'], 'data_records': len(data),
            'per_partition~': {str(p): [sum('resolved' in rec for rec in recs), sum('resolved' not in rec for rec in recs)]
                               for p, recs in sorted(parts.items())},
            'boundary_lag_steps~': (max(v for v in last.values() if v)[0] - boundary[0]) if boundary else None}


def transfer(r):
    x = r['transfer']
    gone = x['dst_after_delete']
    flagged = x['dst2_after_delete']
    return {'actual': {'delivered_all': len(x['dst']) == len(x['src']) == 20,
                       'values_match': x['dst'] == x['src'],
                       'own_consumer_added': x['consumers'][1] == x['consumers'][0] + 2,
                       'naive_erase_leaves_null_row': gone == [{'id': x['deleted_key'], 'bal': None}] and x['src_count'] == 19,
                       'erase_flagged': len(flagged) == 1 and flagged[0]['deleted'] is True},
            'consumers': x['consumers'], 'after_delete': {'naive': gone, 'flagged': flagged}, 'waited~': x['waited~']}


def limits(r):
    f = r['limits']['column_feed']
    return {'actual': {'column_changefeed_rejected': f['status'] == 'SCHEME_ERROR',
                       'retention_one_day': r['records']['describe']['retention'] == '1d'},
            'errors': {'column_feed': errors(f)}, 'retention': r['records']['describe']['retention']}


def live(sink):
    return [{'id': s['id'], 'bal': s['bal']} for s in sink if not s['deleted']]


def recovery(r):
    x = r['recovery']
    dead = [s for s in x['sink'] if s['deleted']]
    per_key = {}
    for rec in x['records']:
        per_key.setdefault(rec['key'][0], []).append(tuple(rec['ts']))
    repeats = sum(len(v) - len(set(v)) for v in per_key.values())
    processed = x['applied_before_crash'] + x['second_processed'] + x['third_read']
    return {'actual': {'replay_redelivers': x['replayed'] == x['third_read'] == x['first'] > x['applied_before_crash'] > 0,
                       'second_crash_applies_remainder': x['second_applied'] > 0 and x['third_applied'] > 0
                       and x['applied_before_crash'] + x['second_applied'] + x['third_applied'] == x['first'],
                       'idempotent_sink_matches_source': live(x['sink']) == x['source'],
                       'delete_is_tombstone': dead == [{'id': x['deleted_key'], 'bal': None, 'deleted': True}],
                       'commit_after_apply_reread_empty': x['after_commit'] == 0,
                       'commit_before_apply_loses': x['early'] == x['first'] and x['early_again'] == 0
                       and live(x['sink_early']) != x['source'],
                       'single_row_ts_repeats': repeats > 0,
                       'naive_sink_double_counts': x['naive'] == processed > x['first']},
            'counts': {k: x[k] for k in ('first', 'applied_before_crash', 'replayed', 'second_processed', 'second_applied',
                                         'third_read', 'third_applied', 'after_commit', 'early', 'early_again', 'naive')},
            'ts_repeats~': repeats,
            'ts_guard_matches_source~': live(x['sink_ts']) == x['source'] and any(s['deleted'] for s in x['sink_ts']),
            'source': x['source'], 'sink': x['sink'], 'sink_early': live(x['sink_early']), 'sink_ts~': x['sink_ts']}


def ownership(r):
    o = r['recovery']['ownership']
    key, late = o['key'], o['late']
    row = lambda snap: next((s for s in snap['sink'] if s['id'] == key), None)
    off = lambda snap: {p['part']: p['off'] for p in snap['pos']}[late['partition']]
    return {'actual': {'memory_check_stale_write_regresses': o['mem_applied'] and row(o['mem_before'])['deleted']
                       and row(o['mem_after']) == {'id': key, 'bal': late['bal'], 'deleted': False}
                       and off(o['mem_after']) == late['offset'] < off(o['mem_before']),
                       'tx_check_rejects_stale_owner': o['tx_applied'] is False,
                       'tx_check_state_unchanged': o['tx_after'] == o['tx_before'] and row(o['tx_after'])['deleted']},
            'late~': late, 'memory~': {'before': [row(o['mem_before']), off(o['mem_before'])],
                                       'after': [row(o['mem_after']), off(o['mem_after'])]},
            'tx~': {'before': [row(o['tx_before']), off(o['tx_before'])], 'after': [row(o['tx_after']), off(o['tx_after'])]}}


def completeness(r):
    x = r['completeness']
    p, a = x['paused'], x['resumed']
    keys = sorted(x['keys'])
    covers = lambda b, data: b is not None and len(data) == len(keys) and all(d['ts'] < b for d in data)
    behind = all(p['committed'].get(d['partition'], 0) <= d['offset'] for d in p['data'])
    committed = {str(k): v for k, v in a['committed'].items()}
    idle = sorted(set(committed) - {str(d['partition']) for d in a['data']})
    return {'actual': {'stream_boundary_covers_paused_writes': covers(p['stream_boundary'], p['data']),
                       'sink_misses_rows_under_stream_boundary': len(p['rows']) < len(keys),
                       'transfer_position_behind_data': bool(p['data']) and behind
                       and not covers(p['transfer_boundary'], p['data']),
                       'transfer_boundary_covers_after_resume': covers(a['transfer_boundary'], a['data'])
                       and a['rows'] == keys,
                       'idle_partition_not_confirmed': bool(idle) and all(committed[p] == 0 for p in idle)},
            'writes': len(keys), 'paused_rows': len(p['rows']), 'resumed_rows': len(a['rows']),
            'paused_transfer_boundary': p['transfer_boundary'] is not None, 'idle_partitions': idle,
            'committed_after_resume~': committed, 'waited~': x['waited~']}


AXES = {'records': records, 'recovery': recovery, 'ownership': ownership, 'transactions': transactions, 'consumers': consumers, 'barriers': barriers,
        'transfer': transfer, 'completeness': completeness, 'limits': limits}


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
