"""Прогон осей статьи 01 (архитектура) → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py split      → одна ось, только вывод строки

Один узел YDB 26.2.1.14 (compose.yaml в корне стенда): таблетки DataShard на партицию, перезапуск узла,
автоделение по размеру, группы хранения.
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


def bucket(n, edges):
    if n < edges[0]:
        return '<%d' % edges[0]
    for lo, hi in zip(edges, edges[1:]):
        if n < hi:
            return '%d-%d' % (lo, hi - 1)
    return '>=%d' % edges[-1]


def control(r):
    s = r['split']
    return {'actual': {'rows_loaded_split_on': s['on_rows'] == probe.ROWS, 'rows_loaded_split_off': s['off_rows'] == probe.ROWS},
            'cli_version': r['version']}


def tablets(r):
    t = r['tablets']
    return {'actual': {'four_partitions': t['t4_partitions'] == 4, 'tablet_per_partition_4': t['t4_tablets'] == t['t4_partitions'],
                       'one_partition': t['t1_partitions'] == 1, 'tablet_per_partition_1': t['t1_tablets'] == 1,
                       'tablet_types': t['types']}}


def restart(r):
    x = r['restart']
    return {'actual': {'same_tablet_ids': x['same_ids'],
                       'generation_increased': all(a > b for a, b in zip(x['generations_after'], x['generations_before']))},
            'generations': {'before': x['generations_before'], 'after': x['generations_after']}}


def split(r):
    s = r['split']
    limit = probe.SPLIT_MB * 2**20
    total = sum(s['on_sizes'])
    return {'actual': {'every_partition_under_threshold': max(s['on_sizes']) <= limit,
                       'partitions_at_least_data_over_threshold': s['on_partitions'] >= total // limit,
                       'split_off_partitions': s['off_partitions']},
            'split_on_partitions~': s['on_partitions'], 'largest_partition_mb~': round(max(s['on_sizes']) / 2**20, 2),
            'data_mb~': round(total / 2**20, 1), 'rows': probe.ROWS, 'threshold_mb': probe.SPLIT_MB}


def storage(r):
    s = r['storage']
    return {'actual': {'erasure': s['erasure'], 'pdisks': s['pdisks']}, 'groups~': s['groups']}


def geometry(r):
    g = r['cluster']['geometry']
    return {'actual': {'erasure': g['erasure'], 'pdisks': g['pdisks'], 'database_nodes': g['database_nodes'],
                       'zone_is_realm_in_every_group': g['zone_is_realm']},
            'realms': g['realms']}


def disaggregation(r):
    d = r['cluster']['disaggregation']
    return {'actual': {'scaled_to_two': d['scaled'], 'snapshot_before_kill_complete': d['snapshot_complete'],
                       'dead_node_tablets_moved': d['dead_moved'], 'other_tablets_stayed': d['live_stayed'],
                       'same_tablets_after_node_loss': d['same_tablets_after_kill'], 'rows_intact': d['rows'] == 20000},
            'move_seconds~': d['move_seconds~'], 'node_changed_on_scale~': d['node_changed_on_scale~'],
            'idle_nodes~': d['idle_nodes'], 'tablets_on_dead_node~': d['on_dead'], 'tablets_on_other_node~': d['on_live'],
            'tablets': d['on_dead'] + d['on_live']}


def az_loss(r):
    a = r['cluster']['az_loss']
    links = [l or {} for l in a['links']]
    return {'actual': {'isolation_blocks_zone_traffic': all(l and not l['zone_out'] and not l['zone_in'] for l in links),
                       'traffic_outside_zone_open': all(l.get('outside') for l in links),
                       'isolation_lasted_full_period': a['isolated_seconds'] >= cluster.ISOLATION_SECONDS,
                       'all_zone_vdisks_not_ready': a['all_zone_down_seen'],
                       'zone_down_until_release': a['zone_down_held'] and a['zone_down_seconds'] >= 30 and a['zone_down_polls'] >= 5,
                       'observation_gaps_within_10s': a['poll_gap'] is not None and a['poll_gap'] <= 10,
                       'other_vdisks_ready_throughout': a['rest_ready_throughout'],
                       'writes_acked_during_confirmed_outage': a['acked_during_outage'] > 0,
                       'ack_gaps_within_10s': a['outage_seconds'] >= 30 and a['ack_gap'] <= 10,
                       'acked_writes_present': a['acked_present'], 'recovered': a['recovered']},
            'acked~': a['acked'], 'failed~': a['failed'], 'acked_while_isolated~': a['acked_while_isolated'],
            'failed_while_isolated~': a['failed_while_isolated'], 'isolated_seconds~': a['isolated_seconds'],
            'zone_vdisks': a['zone_vdisks'], 'zone_down_seconds~': a['zone_down_seconds'],
            'zone_down_polls~': a['zone_down_polls'], 'polls~': a['polls'],
            'outage_seconds~': a['outage_seconds'], 'acked_during_outage~': a['acked_during_outage'],
            'ack_gap_seconds~': a['ack_gap'], 'poll_gap_seconds~': a['poll_gap']}


AXES = {'control': control, 'tablets': tablets, 'restart': restart, 'split': split, 'storage': storage,
        'geometry': geometry, 'disaggregation': disaggregation, 'az_loss': az_loss}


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
    if any(k in names for k in ('geometry', 'disaggregation', 'az_loss')):
        results['cluster'] = cluster.measure()
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/raw.json').write_text(json.dumps(results, ensure_ascii=False, indent=1))
    rows = []
    for key in names:
        value = AXES[key](results)
        actual = value.pop('actual')
        where = 'кластер на k8s-volga, mirror-3-dc' if key in ('geometry', 'disaggregation', 'az_loss') else 'один узел YDB 26.2.1.14'
        row = {'kind': 'checks', 'variant': key, 'probe': where,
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
