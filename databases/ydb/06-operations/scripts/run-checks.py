"""Прогон осей статьи 06 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py matrix     → одна ось, только вывод строки (пробы идут все)

Одноузловая часть (compose.yaml этого каталога): PostgreSQL-совместимый вход YDB 26.2.1.14 против
PostgreSQL 16 — каждый запрос сначала на PostgreSQL, затем на YDB. Кластерная (k8s-volga, stand/cluster.py):
обновление 26.1.1.22 → 26.2.1.14 под нагрузкой, healthcheck и метрики. Счётчики попыток помечены «~».
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import probe  # noqa: E402
import cluster  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
ACCEPTED = ['create_serial_pk', 'insert_multi', 'insert_returning', 'update_delete', 'cte_window', 'join_group', 'jsonb',
            'generate_series', 'create_index', 'catalog_query', 'extended_protocol']
SAME_RESULT = ['insert_returning', 'cte_window', 'join_group', 'jsonb', 'generate_series', 'catalog_query', 'extended_protocol']


def has(lines, text):
    return any(text in l for l in lines)


def connect(r):
    c = r['connect']
    return {'actual': {'without_flag_rejected': has(c['without_flag']['errors'], 'PG syntax is disabled'),
                       'with_flag_answers': c['with_flag']['rc'] == 0 and c['with_flag']['out'][:1] == ['1'],
                       'reports_postgresql_16': c['with_flag']['out'][1:2] != []
                       and c['with_flag']['out'][1].startswith('PostgreSQL 16') and c['pg_version'][:1] != []
                       and c['pg_version'][0].startswith('16.')},
            'without_flag': c['without_flag']['errors'], 'server_version': c['with_flag']['out'][1:2],
            'pg_version': c['pg_version']}


def matrix(r):
    m = r['matrix']
    accepted = sorted(k for k, v in m.items() if v['ydb']['ok'])
    rejected = sorted(k for k, v in m.items() if not v['ydb']['ok'])
    return {'actual': {'all_pass_on_postgresql': all(v['pg']['ok'] for v in m.values()) and len(m) == len(probe.CASES),
                       'accepted_as_expected': accepted == sorted(ACCEPTED),
                       'rejected_as_expected': rejected == sorted(k for k, _ in probe.CASES if k not in ACCEPTED),
                       'accepted_results_match_postgresql': all(m[k]['ydb']['out'] == m[k]['pg']['out'] and m[k]['pg']['out']
                                                                for k in SAME_RESULT)},
            'cases': len(m), 'accepted': accepted,
            'rejected': {k: m[k]['ydb']['errors'][:2] for k in rejected},
            'results': {k: m[k]['ydb']['out'] for k in SAME_RESULT}}


def semantics(r):
    s = r['semantics']
    pg, y = s['pg'], s['ydb']
    locks = 'Transaction locks invalidated'
    return {'actual': {'savepoint_rolls_back_whole_tx': pg['savepoint']['out'] == ['1|before savepoint']
                       and y['savepoint']['out'] == [] and has(y['savepoint']['errors'], 'no transaction in progress'),
                       'read_committed_aborts_instead_of_lost_update': pg['lost_update']['final'] == ['110']
                       and not pg['lost_update']['a']['errors'] and y['lost_update']['final'] == ['101']
                       and has(y['lost_update']['a']['errors'], locks),
                       'for_update_does_not_block': pg['for_update']['b']['out'] == ['111'] and pg['for_update']['final'] == ['111']
                       and y['for_update']['b']['out'] == ['101'] and y['for_update']['final'] == ['101']
                       and has(y['for_update']['a']['errors'], locks),
                       'advisory_lock_is_noop': pg['advisory']['b']['out'] == ['f'] and y['advisory']['b']['out'] == ['t'],
                       'advisory_lock_silent': y['advisory']['b']['errors'] == [],
                       'text_concat_breaks_connection': pg['concat']['out'] == ['bal: 111', '1']
                       and has(y['concat']['errors'], 'server closed the connection') and '1' not in y['concat']['out']},
            'pg': {k: v.get('final', v.get('out')) for k, v in pg.items()},
            'ydb': {k: v.get('final', v.get('out')) for k, v in y.items()},
            'ydb_errors': {'savepoint': y['savepoint']['errors'], 'lost_update_a': y['lost_update']['a']['errors'],
                           'for_update_a': y['for_update']['a']['errors'], 'advisory_b': y['advisory']['b']['errors'],
                           'concat': y['concat']['errors']},
            'listings~': {s['listing']['cmd']: s['listing']['lines']}}


def migration(r):
    x = r['migration']
    t = x['tables']
    missing = lambda name: t[name]['ydb'] == [] and t[name]['pg'] != []
    commented = '\n'.join(x['commented'])
    return {'actual': {'strict_convert_refuses': x['strict']['rc'] != 0 and has(x['strict']['stderr'], 'set_config'),
                       'constraints_commented_out': x['loose_rc'] == 0 and 'UNIQUE' in commented
                       and 'FOREIGN KEY' in commented and 'nextval' in commented,
                       'stub_key_added': x['stub_column'],
                       'keyed_table_loaded': t['customers']['pg'] == t['customers']['ydb'] == ['50'],
                       'check_table_not_created': missing('orders') and has(x['load_errors'], 'table constraint not supported'),
                       'stub_table_not_created': missing('audit') and has(x['load_errors'], '__ydb_stub_id'),
                       'unique_lost': x['duplicate_email']['ydb']['ok'] and not x['duplicate_email']['pg']['ok'],
                       'serial_default_lost': not x['insert_without_id']['ydb']['ok'] and x['insert_without_id']['pg']['ok']},
            'tables': t, 'commented': x['commented'], 'load_errors': x['load_errors'],
            'strict': x['strict']['stderr'], 'insert_without_id': x['insert_without_id']['ydb']['errors']}


def snaps(c, *phases):
    return [s for s in c['timeline'] if s['phase'] in phases]


def seen(ss, tenant=None):
    """Версии по узлам, собранные по всем опросам: один ответ sysinfo бывает неполным."""
    nodes = {}
    for s in ss:
        for k, v in s.get('versions', {}).items():
            if tenant is None or v['tenant'] == tenant:
                nodes[k] = v['version']
    return nodes


def versions(s, tenant=None):
    return set(seen([s], tenant).values())


def attempts(c, start, end):
    return c['attempts'][c['marks'][start]:c['marks'][end]]


def upgrade(r):
    c = r['cluster']
    total = 9 + cluster.DB_NODES
    before, after = seen(snaps(c, 'before')), seen(snaps(c, 'tail'))
    storage = snaps(c, 'storage')
    st = attempts(c, 'storage_start', 'storage_end')
    ps = c['pod_spec']
    failed, failed_stored = {}, {}
    stored = set(c['failed_stored'])
    for a in attempts(c, 'baseline_start', 'tail_end'):    # те же границы, что у таблицы по фазам: без перезапусков после неё
        if a[1]:
            failed[a[2]] = failed.get(a[2], 0) + 1
            failed_stored[a[2]] = failed_stored.get(a[2], 0) + (a[0] in stored)
    phases = {name: [sum(1 for a in attempts(c, s, e) if a[1] == 0), sum(1 for a in attempts(c, s, e) if a[1])]
              for name, s, e in (('baseline', 'baseline_start', 'storage_start'),
                                 ('storage', 'storage_start', 'storage_end'),
                                 ('between', 'storage_end', 'database_start'),
                                 ('database', 'database_start', 'database_end'),
                                 ('settle', 'database_end', 'good_at'), ('recover', 'good_at', 'recovered_at'),
                                 ('tail', 'recovered_at', 'tail_end'))}
    return {'actual': {'started_all_old': len(before) == total and set(before.values()) == {cluster.OLD},
                       'finished_all_new': len(after) == total and set(after.values()) == {cluster.NEW},
                       'mixed_versions_seen': any(len(versions(s, False)) == 2 for s in storage),
                       'storage_new_database_old_seen': any(versions(s, False) == {cluster.NEW}
                                                            and versions(s, True) == {cluster.OLD} for s in c['timeline']),
                       'storage_one_at_a_time': bool(storage) and c['rolled']['storage']
                       and max(s['storage']['replicas'] - s['storage']['ready'] for s in storage if s['storage']) <= 1,
                       'baseline_without_failures': len(attempts(c, 'baseline_start', 'storage_start')) > 0
                       and all(a[1] == 0 for a in attempts(c, 'baseline_start', 'storage_start')),
                       'storage_rollout_most_attempts_fail': sum(1 for a in st if a[1]) > sum(1 for a in st if a[1] == 0),
                       'status_counts_match_phases': sum(failed.values()) == sum(v[1] for v in phases.values()),
                       'no_readiness_probe': all(ps[k]['readiness'] is None and ps[k]['startup'] is None and not ps[k]['gates']
                                                 for k in ('ydb-storage', 'stand')),
                       'liveness_is_tcp': all(ps[k]['liveness_tcp_port'] == 2135 for k in ('ydb-storage', 'stand')),
                       'rolling_update_strategy': all(ps[k]['strategy'] == 'RollingUpdate' for k in ('ydb-storage', 'stand')),
                       'acked_writes_present': c['acked_missing'] == [] and any(a[1] == 0 for a in c['attempts']),
                       'tail_without_failures': len(attempts(c, 'recovered_at', 'tail_end')) > 0
                       and all(a[1] == 0 for a in attempts(c, 'recovered_at', 'tail_end'))},
            'versions': [cluster.OLD, cluster.NEW], 'nodes': {'storage': 9, 'database': cluster.DB_NODES},
            'phases~': phases, 'listings~': {ps['listing']['cmd']: ps['listing']['lines']},
            'failed~': failed, 'failed_stored~': failed_stored, 'warmup_failures~': sum(1 for a in c['attempts'][:c['marks']['baseline_start']] if a[1]),
            'polls~': len(c['timeline'])}


def red(s, *kinds):
    return any(i[0] in kinds and i[1] == 'RED' for i in s['health']['issues'])


def health(r):
    c = r['cluster']
    statuses = {}
    for s in c['timeline']:
        statuses.setdefault(s['phase'], set()).add(s['health']['status'])
    issues = sorted({'%s %s' % tuple(i) for s in snaps(c, 'storage', 'between', 'database', 'after') for i in s['health']['issues']})
    before, storage = snaps(c, 'before'), snaps(c, 'storage')
    emergency = [s for s in storage if s['health']['status'] == 'EMERGENCY' and red(s, 'STORAGE_GROUP', 'VDISK', 'STORAGE')]
    rollout = snaps(c, 'storage', 'between')             # хранилище ещё обновляется или только что закончило
    emergency_stable = [s for s in rollout if s['health']['status'] == 'EMERGENCY' and red(s, 'STORAGE_GROUP', 'VDISK', 'STORAGE')
                        and s.get('health_pods_stable')]
    return {'actual': {'good_before': bool(before) and all(s['health']['status'] == 'GOOD' for s in before),
                       'emergency_during_storage': bool(emergency),
                       'pods_ready_while_storage_red': bool(emergency_stable),
                       'vdisk_state_unconfirmed_while_pods_ready': any(s.get('vslots_pods_stable')
                                                                       and (s['vslots'].get('not_ready') or s['vslots'].get('error'))
                                                                       for s in rollout),
                       'not_good_after_rollout_done': any(s['health']['status'] != 'GOOD' for s in snaps(c, 'after')),
                       'good_after': c['good_after'],
                       'prometheus_exposed': c['prometheus_metrics'] > 0,
                       'sys_views_show_table': c['partitions'] > 0},
            'statuses~': {k: sorted(v) for k, v in statuses.items()}, 'issues~': issues,
            'emergency_polls~': {'all': len([s for s in rollout if s['health']['status'] == 'EMERGENCY']), 'pods_stable': len(emergency_stable)},
            'vslots~': {'total': max((s['vslots'].get('total', 0) for s in c['timeline'] if 'vslots' in s), default=0),
                        'max_not_ready_in_group': max((max(s['vslots']['not_ready'].values(), default=0)
                                                       for s in storage if s.get('vslots', {}).get('not_ready') is not None),
                                                      default=0),
                        'unanswered_polls': sum(1 for s in storage if s.get('vslots', {}).get('error'))},
            'prometheus_metrics~': c['prometheus_metrics'], 'prometheus_sample': c['prometheus_sample']}


def restart(r):
    c = r['cluster']
    x = c['restart']
    share = lambda name: (lambda a: sum(1 for t in a if t[1]) / len(a) if a else 1.0)(
        attempts(c, name + '_start', name + '_end'))
    count = lambda name: [sum(1 for a in attempts(c, name + '_start', name + '_end') if a[1] == 0),
                          sum(1 for a in attempts(c, name + '_start', name + '_end') if a[1])]
    k8s, cms = count('k8s'), count('cms')
    statuses = {}
    for s in c['timeline']:
        if s['phase'] in ('restart_k8s', 'restart_cms'):
            statuses.setdefault(s['phase'], set()).add(s['health']['status'])
    return {'actual': {'k8s_all_restarted': len(x['k8s']['restarted']) == 9,
                       'k8s_most_attempts_fail': k8s[1] > k8s[0],
                       'cms_completed': x['cms']['result']['rc'] == 0 and x['cms']['result']['completed'],
                       'cms_restarted_what_it_selected': x['cms']['result']['selected'] > 0
                       and sorted(x['cms']['result']['pods']) == x['cms']['restarted']
                       and len(x['cms']['restarted']) == x['cms']['result']['selected'],
                       'cms_lower_failure_share': share('cms') < share('k8s'),
                       'both_recovered': x['k8s']['good'] and x['cms']['good']},
            'attempts~': {'k8s': k8s, 'cms': cms}, 'statuses~': {k: sorted(v) for k, v in statuses.items()},
            'vdisk_polls~': {name: {'answered': sum(1 for s in snaps(c, 'restart_' + name) if 'not_ready' in s.get('vslots', {})),
                                    'unanswered': sum(1 for s in snaps(c, 'restart_' + name) if s.get('vslots', {}).get('error')),
                                    'over_one_in_group': sum(1 for s in snaps(c, 'restart_' + name)
                                                             if max(s.get('vslots', {}).get('not_ready', {}).values(), default=0) > 1)}
                             for name in ('k8s', 'cms')},
            'back_before_phase_end': {k: x[k]['result']['all_back'] for k in ('k8s', 'cms')},
            'cms_waits~': x['cms']['result']['waits'], 'cms_restarting~': x['cms']['result']['restarting'],
            'cms_selected~': x['cms']['result']['selected'], 'cms_log~': x['cms']['result']['log']}


AXES = {'connect': connect, 'matrix': matrix, 'semantics': semantics, 'migration': migration, 'upgrade': upgrade,
        'health': health, 'restart': restart}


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
    results['cluster'] = cluster.measure()
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/raw.json').write_text(json.dumps(results, ensure_ascii=False, indent=1))
    rows = []
    for key in names:
        value = AXES[key](results)
        actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'YDB 26.2.1.14 (pgwire) и PostgreSQL 16.15, psql',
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
