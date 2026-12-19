"""Прогон осей статьи 3 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py cost         → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh): модуль effects сервиса и компилятор Scala из 01-intro/toolchain.
Сценарии — shop.effects.{Ce,Zio,Future}Scenario, цена — shop.effects.Cost, фрагменты — snippets/ через харнесс
статьи 2 (../02-foundations/harness/Compile.java). Времена и память помечены «~».
"""
import json
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
IMAGE = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
NAME = 'scala-effects-stand'
LIMITS = ['--cpus', '2', '--memory', '2g']
PROBE = 'JDK 25.0.4.1, Scala 3.9.0, Cats Effect 3.7.1, ZIO 2.1.27; контейнер 2 CPU, 2 ГБ'
HARNESS = 'java -cp 03-effects/out/harness'
LIB = "'service/effects/target/stage/lib/*'"
CP = 'export EXTRA_CP=$(ls service/effects/target/stage/lib/*.jar | grep -v scala-library | tr "\\n" ":"); '
WCONF = '-Wconf:id=E029:e'
RUNTIMES = ['ce', 'zio', 'virtual', 'platform', 'mixed']
ROUNDS = 4


def run(argv, cwd=DEEP):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p.stdout


def ex(script):
    return run(['docker', 'exec', NAME, 'bash', '-c', 'set -euo pipefail; cd /work; ' + script])


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def check(snippet, *flags, expect=None):
    r = rows_of(ex('%s%s Compile check scala 03-effects/snippets/%s %s 2>/dev/null' % (CP, HARNESS, snippet, ' '.join(flags))))[0]
    return {'outcome': r['outcome'], 'flags': r['flags'], 'reason_found': (expect in r['output']) if expect else None}


def errored(c):
    return c['outcome'] == 'error' and c['reason_found'] is not False


def prepare():
    run(['./sbt.sh', 'service', 'effects/stage'])
    run(['./sbt.sh', '01-intro/toolchain', 'scalac/stage'])
    run(['docker', 'rm', '-f', NAME])
    run(['docker', 'run', '-d', '--name', NAME, *LIMITS, '-v', '%s:/work' % DEEP, IMAGE, 'sleep', 'infinity'])
    ex('rm -rf 03-effects/out && mkdir -p 03-effects/out/harness && javac -d 03-effects/out/harness 02-foundations/harness/Compile.java')


def semantics():
    rows = []
    for main in ('CeScenario', 'ZioScenario', 'FutureScenario'):
        rows += rows_of(ex('java -cp %s shop.effects.%s 2>/dev/null' % (LIB, main)))
    r = {(x['runtime'], x['check']): x for x in rows}
    led = lambda rt, c: r[(rt, c)]['ledger']
    fx = ('ce', 'zio')
    return {'actual': {
        'effects_rerun_on_each_run': all(r[(rt, 'description')]['after_build'] == 0 and led(rt, 'description')['evaluated'] == 2 for rt in fx),
        'future_queued_on_creation_runs_once': r[('future', 'description')]['after_build'] == 0 and r[('future', 'description')]['queued_at_creation'] == 1
                                               and led('future', 'description')['evaluated'] == 1,
        'as_strict_in_ce_lazy_in_zio': r[('ce', 'as_strictness')]['after_build'] == 1 and r[('zio', 'as_strictness')]['after_build'] == 0,
        'release_on_success': all(led(rt, 'success')['acquired'] == led(rt, 'success')['released'] == led(rt, 'success')['reserved'] == 1 for rt in fx + ('future',)),
        'release_on_failure': all(r[(rt, 'failure')]['failed'] and led(rt, 'failure')['acquired'] == led(rt, 'failure')['released'] == 1 for rt in fx),
        'race_loser_cancelled': all(led(rt, 'race')['reserved'] == 1 and led(rt, 'race')['acquired'] == led(rt, 'race')['released'] == 2
                                    and r[(rt, 'race')]['winner'] == 'reserved after 50 ms' for rt in fx),
        'future_race_loser_completes': led('future', 'race')['reserved'] == 2,
        'ce_race_fails_fast': r[('ce', 'race_fail_fast')]['result'] == 'error: warehouse down' and led('ce', 'race_fail_fast')['reserved'] == 0
                              and led('ce', 'race_fail_fast')['released'] == 2,
        'zio_race_waits_for_success': r[('zio', 'race_fail_fast')]['result'] == 'reserved after 200 ms' and led('zio', 'race_fail_fast')['reserved'] == 1,
        'zio_race_first_fails_fast': r[('zio', 'race_first_fail_fast')]['result'] == 'error: warehouse down' and led('zio', 'race_first_fail_fast')['reserved'] == 0,
        'written_before_cancel_stays': all(r[(rt, 'race_written_loser')]['winner'] == 'winner' and led(rt, 'race_written_loser')['cancelled'] == 1
                                           and led(rt, 'race_written_loser')['reserved'] == 1 and led(rt, 'race_written_loser')['released'] == 2 for rt in fx),
        'timeout_returns_after_cleanup': all(r[(rt, 'timeout_slow_cleanup')]['timed_out'] and r[(rt, 'timeout_slow_cleanup')]['returned_after_ms'] >= 150
                                             and led(rt, 'timeout_slow_cleanup')['released'] == 1 for rt in fx),
        'uio_can_die': r[('zio', 'defects')]['uio_die'] == 'die IllegalStateException',
        'partial_catch_dies_with_match_error': r[('zio', 'defects')]['partial_catch'] == 'die MatchError',
        'composite_cause_keeps_fail_and_die': r[('zio', 'defects')]['composite_is_then'] and r[('zio', 'defects')]['composite_failures'] == ['OutOfStock']
                                              and r[('zio', 'defects')]['composite_defects'] == ['IllegalStateException'],
        'simple_formatter_loses_fail': r[('zio', 'defects')]['composite_simple'] == 'die IllegalStateException',
        'timeout_stops_reservation': all(r[(rt, 'timeout')]['timed_out'] and led(rt, 'timeout')['reserved'] == 0 and led(rt, 'timeout')['released'] == 1 for rt in fx),
        'future_timeout_continues': r[('future', 'timeout')]['timed_out'] and led('future', 'timeout')['reserved'] == 1,
        'masked_commit_completes': all(led(rt, 'cancel_masked')['committed'] == 1 for rt in fx),
        'plain_commit_cancelled': all(led(rt, 'cancel_plain')['committed'] == 0 for rt in fx),
        'cancel_waits_for_masked': all(r[(rt, 'cancel_masked')]['cancel_waited_ms'] >= 100 > r[(rt, 'cancel_plain')]['cancel_waited_ms'] for rt in fx)},
        'ledgers': {'%s/%s' % k: v['ledger'] for k, v in sorted(r.items())},
        'flags': {'%s/%s' % k: {f: v[f] for f in ('after_build', 'queued_at_creation', 'failed', 'winner', 'timed_out', 'result', 'uio_die', 'partial_catch',
                                                  'composite_simple', 'composite_failures', 'composite_defects', 'composite_is_then')
                                 if f in v} for k, v in sorted(r.items())},
        'cancel_waited_ms~': {'%s/%s' % k: v['cancel_waited_ms'] for k, v in sorted(r.items()) if 'cancel_waited_ms' in v},
        'returned_after_ms~': {'%s/%s' % k: v['returned_after_ms'] for k, v in sorted(r.items()) if 'returned_after_ms' in v}}


def typed_errors():
    c = {'zio_unhandled': check('ZioUnhandled.scala', expect='Found:    zio.IO[ReserveError, Unit]'),
         'zio_handled': check('ZioHandled.scala'),
         'zio_partial': check('ZioHandledMissing.scala', expect='It would fail on pattern case: WarehouseDown'),
         'zio_partial_wconf': check('ZioHandledMissing.scala', WCONF, expect='Pattern Match Exhaustivity Error'),
         'ce_untyped': check('CeUntyped.scala')}
    return {'actual': {'zio_unhandled_rejected': errored(c['zio_unhandled']),
                       'zio_handled_compiles': c['zio_handled']['outcome'] == 'ok',
                       'zio_partial_warns': c['zio_partial']['outcome'] == 'warning' and c['zio_partial']['reason_found'],
                       'zio_partial_fails_wconf': errored(c['zio_partial_wconf']),
                       'ce_untyped_compiles': c['ce_untyped']['outcome'] == 'ok'},
            'compile': c}


def cost():
    runs = {rt: [] for rt in RUNTIMES}
    for r in range(ROUNDS):
        order = RUNTIMES if r % 2 == 0 else RUNTIMES[::-1]
        for rt in order:
            row = rows_of(ex('java -Xmx1g -cp %s shop.effects.Cost %s 2>/dev/null' % (LIB, rt)))[0]
            runs[rt].append({**row, 'round': r})
    med = {rt: {f: statistics.median(x[f] for x in rs) for f in ('spawn_join_ns', 'round_trip_ns') if f in rs[0]} for rt, rs in runs.items()}
    for rt in ('ce', 'zio', 'virtual'):
        med[rt]['sleeper_bytes'] = statistics.median(x['sleeper_bytes'] for x in runs[rt])
    sp = lambda rt: med[rt]['spawn_join_ns']
    rt_ = lambda rt: med[rt]['round_trip_ns']
    mem = [med[rt]['sleeper_bytes'] for rt in ('ce', 'zio', 'virtual')]
    light = [sp(x) for x in ('ce', 'zio', 'virtual')]
    return {'actual': {'all_stable': all(x.get('spawn_stop', 'stable') == x['ping_stop'] == 'stable' for rs in runs.values() for x in rs),
                       'platform_spawn_50x': sp('platform') >= 50 * max(light),
                       'fibers_virtual_spawn_within_10x': max(light) / min(light) < 10,
                       'virtual_round_trip_fastest': rt_('virtual') < min(rt_('ce'), rt_('zio')),
                       'mixed_10x_slower_than_virtual': rt_('mixed') >= 10 * rt_('virtual'),
                       'sleepers_under_2kb': max(mem) < 2048,
                       'sleepers_within_3x': max(mem) / min(mem) < 3},
            'rounds': ROUNDS, 'tasks': 100000, 'platform_tasks': 10000, 'round_trips': 20000, 'sleepers': 100000,
            'median~': med, 'runs~': runs}


AXES = {'semantics': semantics, 'typed_errors': typed_errors, 'cost': cost}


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
        subprocess.run(['docker', 'rm', '-f', NAME], stdin=subprocess.DEVNULL, capture_output=True)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
