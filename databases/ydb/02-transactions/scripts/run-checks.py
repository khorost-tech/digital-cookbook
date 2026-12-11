"""Прогон осей статьи 02 (транзакции) → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py tli        → одна ось, только вывод строки (пробы идут все)

Один узел YDB 26.2.1.14 (compose.yaml в корне стенда), опыты — Go-клиентом (client/): конфликт
интерактивных транзакций, write skew, счётчик под конкуренцией, переводы между шардами, порядок
записей в два шарда, транзакции через координатор.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def verdict(s):
    return s.split(' ', 1)[0]


def control(r):
    before, after = r['modes_before'], r['modes_after']
    return {'actual': {'snapshot_rejected_by_default': verdict(before['snapshot']) == 'error'
                       and "Writes aren't supported for Snapshot Isolation" in before['snapshot'],
                       'snapshot_accepted_after_config': verdict(after['snapshot']) == 'ok',
                       'serializable_accepted': verdict(before['serializable']) == verdict(after['serializable']) == 'ok'}}


def tli(r):
    t = r['tli']
    c, n, w, u = t['read_then_concurrent_write'], t['read_no_concurrent_write'], t['blind_write'], t['update_reads']
    g = t['begin_then_write']
    return {'actual': {'reader_aborted_with_tli': c['a'] == 'tli',
                       'writer_not_blocked': c['b'] == 'ok' and c['b_while_a'],
                       'aborted_write_not_applied': c['final'] == [10, 0],
                       'control_commits': n['a'] == 'ok' and n['final'] == [0, 1],
                       'blind_write_commits': w['a'] == 'ok' and w['b'] == 'ok',
                       'blind_write_last': w['final'][0] == 100,
                       'update_aborted_with_tli': u['a'] == 'tli' and u['final'] == [10, 0],
                       'snapshot_from_first_statement': g['a'] == 'ok' and g['final'] == [11, 0]},
            'cases': {k: {'a': v['a'], 'b': v['b'], 'final': v['final']} for k, v in t.items()},
            'reader_error~': c['a_err'][:200]}


def skew(key):
    def axis(r):
        s = r[key]
        return {'actual': {'both_saw_two': s['seen_a'] == s['seen_b'] == 2, 'first': s['a'], 'second': s['b'],
                           'on_duty_after': s['on_duty_after']},
                'second_error~': s['b_err'][:200]}
    return axis


def counter(key):
    def axis(r):
        c = r[key]
        nr, rt = c['no_retry'], c['retry']
        total = c['workers'] * c['attempts']
        ok = nr['outcomes'].get('ok', 0)
        return {'actual': {'no_lost_updates': nr['final'] == ok,
                           'conflicts_seen': sum(v for k, v in nr['outcomes'].items() if k != 'ok') > 0,
                           'error_kinds': sorted(k for k in nr['outcomes'] if k != 'ok'),
                           'retry_all_applied': rt['final'] == total and rt['outcomes'] == {'ok': total},
                           'retries_happened': rt['calls'] > total},
                'attempts': total, 'committed_no_retry~': ok, 'final_no_retry~': nr['final'],
                'outcomes_no_retry~': nr['outcomes'], 'calls_with_retry~': rt['calls']}
    return axis


def transfer(r):
    t = r['transfer']
    return {'actual': {'four_tablets': t['tablets']['distinct'] == 4,
                       'whole_sums_exact': t['whole_reads'] > 0 and t['whole_off'] == 0,
                       'split_sums_drift': t['split_off'] > 0,
                       'final_sum_exact': t['final'] == t['total'],
                       'all_transfers_committed': t['transfers'] == 400},
            'total': t['total'], 'whole_reads~': t['whole_reads'], 'split_reads~': t['split_reads'],
            'split_off~': t['split_off']}


def order(r):
    o = r['order']
    one, two = o['one_transaction'], o['two_transactions']
    return {'actual': {'two_tablets': o['tablets']['distinct'] == 2,
                       'concurrent_in_most_rounds': min(one['overlapped'], two['overlapped']) * 2 >= one['rounds'],
                       'one_tx_never_mixed': one['mixed'] == 0,
                       'one_tx_no_errors': one['errors'] == 0,
                       'one_tx_no_retries': one['attempts'] == one['writes'],
                       'two_tx_mixed': two['mixed'] > 0},
            'rounds': one['rounds'], 'overlapped_one_tx~': one['overlapped'], 'overlapped_two_tx~': two['overlapped'],
            'mixed_two_tx~': two['mixed'], 'errors_two_tx~': two['errors'],
            'attempts_one_tx~': one['attempts'], 'attempts_two_tx~': two['attempts'], 'writes_two_tx': two['writes']}


def planning(r):
    p = r['planning']
    quiet = p['idle'] + 5
    return {'actual': {'multi_shard_write_planned': p['multi_shard_write'] >= p['batch'],
                       'single_shard_write_not_planned': p['single_shard_write'] <= quiet,
                       'multi_shard_read_not_planned': p['multi_shard_read'] <= quiet,
                       'interactive_same_shard_not_planned': p['interactive_same_shard'] <= quiet,
                       'interactive_cross_shard_planned': p['interactive_cross_shard'] >= p['batch']},
            'batch': p['batch'], 'planned~': {k: v for k, v in p.items() if k != 'batch'}}


AXES = {'control': control, 'tli': tli, 'skew_serializable': skew('skew_serializable'),
        'skew_snapshot': skew('skew_snapshot'), 'counter_serializable': counter('counter_serializable'),
        'counter_snapshot': counter('counter_snapshot'), 'transfer': transfer, 'order': order, 'planning': planning}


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
        row = {'kind': 'checks', 'variant': key, 'probe': 'один узел YDB 26.2.1.14, клиент ydb-go-sdk v3.155.1',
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
