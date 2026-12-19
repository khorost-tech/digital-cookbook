"""Прогон осей статьи 6 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py fusion       → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh): модуль pekko сервиса (Pekko 1.7.1). Пробы — по одной JVM в контейнере
scala-pekko-probe с 4 CPU, контейнер удаляется по литеральному имени. Кластер шардирования — три узла в одной JVM
на 127.0.0.1. Величины, которые меняются от запуска к запуску (времена, расстановка сущностей), — «~».
"""
import functools
import json
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
JDK = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
PROBE_CONTAINER = 'scala-pekko-probe'
CONTAINERS = [PROBE_CONTAINER]
PROBE = 'JDK 25.0.4.1, Scala 3.9.0, Pekko 1.7.1; пробы — 4 CPU, 2 ГБ'
ROUNDS = 4
TOTAL = 8 * 200_000


def run(argv, cwd=DEEP, check=True):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def remove(*names):
    for n in names:
        assert n in CONTAINERS
        subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True)


def jvm(main, *args):
    remove(PROBE_CONTAINER)
    p = run(['docker', 'run', '--rm', '--name', PROBE_CONTAINER, '--cpus', '4', '--memory', '2g', '-v', '%s:/work' % DEEP, '-w', '/work',
             JDK, 'bash', '-c', "java -cp 'service/pekko/target/stage/lib/*' %s %s 2>/dev/null" % (main, ' '.join(args))])
    return [json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')]


@functools.cache
def probe():
    return {r['probe']: r for r in jvm('shop.pekko.Probe')}


def prepare():
    run(['./sbt.sh', 'service', 'pekko/stage'])


def state():
    r = jvm('shop.pekko.State')[0]
    return {'actual': {'shared_var_loses_updates': r['expected'] == TOTAL and r['shared_var'] < TOTAL,
                       'atomic_exact': r['atomic'] == TOTAL,
                       'actor_exact': r['actor'] == TOTAL},
            'expected': r['expected'], 'atomic': r['atomic'], 'actor': r['actor'], 'shared_var~': r['shared_var']}


def backpressure():
    r = probe()['backpressure']
    return {'actual': {'fused_nothing_in_flight': r['fused_peak_in_flight'] == 0,
                       'async_bounded_by_input_buffer': 0 < r['async_peak_in_flight'] <= 16,
                       'buffer_bounds_in_flight': 1000 < r['buffered_peak_in_flight'] <= 1016,
                       'source_emits_on_demand': 1500 <= r['async_emitted'] <= 1500 + 16,
                       'queue_drops_overflow': 100 <= r['queue_enqueued'] <= 110 and r['queue_enqueued'] + r['queue_dropped'] == 5000,
                       'actor_mailbox_accumulates': r['actor_pending_after_send'] >= 19_000,
                       'mapasync_waits_for_first': r['mapasync_started_while_first_pending'] == 4 and r['mapasync_started_total'] == 5
                                                   and r['mapasync_output'] == '1,2,3,4,5'},
            **{k: v for k, v in r.items() if k not in ('probe', 'actor_pending_after_send', 'queue_enqueued', 'queue_dropped')},
            **{k + '~': r[k] for k in ('queue_enqueued', 'queue_dropped', 'actor_pending_after_send')}}


def stream_failures():
    r = probe()['stream_failures']
    return {'actual': {'default_stops_stream': r['default_elements_before_failure'] == 4 and r['default_failure'] == 'bad element 5',
                       'resume_skips_element': r['resumed_elements'] == 9,
                       'restart_restarts_source': r['restart_starts'] == 4 and r['restart_elements'] == 12,
                       'restart_gives_up_with_error': r['restart_end'] == 'source failed',
                       'completed_source_restarted_too': r['completing_with_backoff_elements'] == 3,
                       'on_failures_restarts_only_after_error': r['completing_on_failures_elements'] == 1},
            **{k: v for k, v in r.items() if k != 'probe'}}


def actor_supervision():
    r = probe()['actor_supervision']
    return {'actual': {'unsupervised_actor_stops': r['no_supervision_terminated'] is True and r['no_supervision'] == 'no reply: TimeoutException',
                       'supervised_actors_stay_alive': r['restart_terminated'] is False and r['resume_terminated'] is False,
                       'restart_resets_state': r['restart'] == '0',
                       'resume_keeps_state': r['resume'] == '12',
                       'ask_times_out': r['ask_silent'] == 'TimeoutException',
                       'work_done_after_ask_timeout': r['late_reply'] == 'TimeoutException' and r['late_done_at_timeout'] == 0
                                                      and r['late_done_after'] == 1},
            **{k: v for k, v in r.items() if k != 'probe'}}


def sharding():
    r = jvm('shop.pekko.Sharding')[0]
    return {'actual': {'some_entities_moved': r['moved_some'] and r['moved'] > 0,
                       'moved_entities_reset': r['moved_some'] and r['moved_reset_to_0'],
                       'other_entities_kept': r['before_all_10'] and r['stayed_keep_10']},
            'entities': r['entities'], 'moved~': r['moved'], 'before~': r['before'], 'after~': r['after']}


def fusion():
    variants = [('cheap', 'fused'), ('cheap', 'async'), ('heavy', 'fused'), ('heavy', 'async'),
                ('heavy', 'mapasync_successful'), ('heavy', 'mapasync_future')]
    runs = {'%s_%s' % v: [] for v in variants}
    for r in range(ROUNDS):
        for kind, mode in (variants if r % 2 == 0 else variants[::-1]):
            row = jvm('shop.pekko.Fusion', kind, mode)[0]
            runs['%s_%s' % (kind, mode)].append({**row, 'round': r})
    med = {k: statistics.median(x['per_s'] for x in v) for k, v in runs.items()}
    return {'actual': {'all_stable': all(x['stop'] == 'stable' for v in runs.values() for x in v),
                       'cheap_fused_5x_async': med['cheap_fused'] >= 5 * med['cheap_async'],
                       'heavy_async_2x_fused': med['heavy_async'] >= 2 * med['heavy_fused'],
                       'mapasync_future_2x_fused': med['heavy_mapasync_future'] >= 2 * med['heavy_fused'],
                       'mapasync_successful_no_faster_than_fused': med['heavy_mapasync_successful'] < 1.3 * med['heavy_fused'],
                       'all_runs_full_work': all(x['full_work'] is True and x['checksum_detects_loss'] is True
                                                 for v in runs.values() for x in v)},
            'rounds': ROUNDS, 'median~': med, 'runs~': runs}


AXES = {'state': state, 'backpressure': backpressure, 'stream_failures': stream_failures,
        'actor_supervision': actor_supervision, 'sharding': sharding, 'fusion': fusion}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    try:
        prepare()
        out = [row(k, fn()) for k, fn in AXES.items() if only in (None, k)]
    finally:
        remove(*CONTAINERS)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
