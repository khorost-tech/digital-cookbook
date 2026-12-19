"""Прогон осей статьи 10 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py doubles      → одна ось, только вывод строки

Каждая ось — sbt test одного модуля app/ в сборочном контейнере; итоги тестов читаются из отчётов JUnit XML, которые sbt пишет
для любого фреймворка. Часть тестов намеренно красная: это и есть проверяемый результат. Модуль db поднимает Postgres через
Testcontainers: контейнер sbt получает сокет Docker. Контейнер sbt называется scala-test-sbt и удаляется по имени; контейнеры
Testcontainers убирает Ryuk. Времена помечены «~».
"""
import glob
import json
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
APP = ROOT / 'app'
BUILD_IMAGE = 'scala-stand-build:local'
SBT = 'scala-test-sbt'
CONTAINERS = [SBT]
PROBE = ('Scala 3.9.0 (Spark — 2.13.18), JDK 25.0.4.1, ScalaTest 3.2.20, MUnit 1.3.6, munit-cats-effect 2.2.1, Weaver 0.13.0, zio-test 2.1.27, '
         'ScalaCheck 1.20.0, Mockito 5.24.0, Doobie 1.0.0-RC12, testcontainers-scala 0.44.1, Postgres 18.6, Spark 4.2.0')
STEP_TIMEOUT, REMOVE_TIMEOUT = 900, 60


def run(argv, check=True, timeout=STEP_TIMEOUT):
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def remove(*names):
    for n in names:
        assert n in CONTAINERS
        try:
            p = subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=REMOVE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise SystemExit('docker rm -f %s: не уложился в %d с' % (n, REMOVE_TIMEOUT))
        if p.returncode and 'No such container' not in p.stderr:
            raise SystemExit('docker rm -f %s → %d: %s' % (n, p.returncode, p.stderr.strip()))


def pg_image():
    src = (DEEP / '05-data/scripts/run-checks.py').read_text()      # тот же Postgres, что в статье о доступе к данным
    return 'postgres@' + re.search(r"postgres:18\.6@(sha256:[0-9a-f]{64})", src).group(1)


def suite(module):
    """sbt clean test одного модуля; {набор: {тест: {'ok', 'time', 'text'}}} и stdout. Красные тесты — не сбой пробы."""
    # Старые отчёты и отметки удаляются до запуска: при сбое Docker или sbt они не должны выдать себя за результат.
    for old in (APP / 'target/stamps', APP / module / 'target/stamps', APP / module / 'target/test-reports'):
        if old.exists():
            shutil.rmtree(old)
    remove(SBT)
    argv = ['docker', 'run', '--rm', '--name', SBT, '-v', '%s:/work' % DEEP, '-w', '/work/10-testing/app', '-v', 'scala-stand-cache:/root/.cache',
            '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt', '-v', '/var/run/docker.sock:/var/run/docker.sock',
            '-e', 'TESTCONTAINERS_HOST_OVERRIDE=host.docker.internal', '-e', 'PG_IMAGE=' + pg_image(), BUILD_IMAGE, 'sbt', '-batch', module + '/clean', module + '/test']
    try:
        p = run(argv, check=False)
    finally:
        remove(SBT)
    # Код 1 — sbt отработал и есть красные тесты; всё прочее (125 и др. от Docker) — сбой запуска, а не результат тестов.
    if p.returncode not in (0, 1) or 'Total time:' not in p.stdout + p.stderr:
        raise SystemExit('%s: sbt не отработал, код %d\n%s' % (module, p.returncode, (p.stdout + p.stderr)[-3000:]))
    out = {}
    for f in glob.glob(str(APP / module / 'target/test-reports/*.xml')):
        r = ET.parse(f).getroot()
        tests = {}
        for t in r.findall('testcase'):
            found = [(k, t.find(k)) for k in ('failure', 'error', 'skipped') if t.find(k) is not None]
            status = found[0][0] if found else 'passed'
            text = '' if not found else re.sub(r'\x1b\[[0-9;]*m', '', (found[0][1].text or '') + ' ' + (found[0][1].get('message') or ''))
            tests[t.get('name')] = {'status': status, 'time': float(t.get('time') or 0), 'text': text}
        out[r.get('name')] = tests
    if not out:
        raise SystemExit('%s: нет отчётов JUnit\n%s' % (module, (p.stdout + p.stderr)[-3000:]))
    return out, p.stdout


def passed(t):
    """Только реально выполненный успешный тест: пропуск успехом не считается."""
    return t['status'] == 'passed'


def red(t, cause):
    """Красный по названной причине: посторонняя ошибка подготовки не засчитывается."""
    return t['status'] in ('failure', 'error') and cause in t['text']


def exact(tests, names):
    """В наборе ровно ожидаемые тесты: ни пропавших, ни лишних."""
    return set(tests) == set(names)


def forgotten():
    s, _ = suite('effects')
    P = 'PlantedFailure'
    st, mu, ce, we, zi = (s[k] for k in ('ScalaTestForgotten', 'MUnitForgotten', 'MUnitCeForgotten', 'WeaverForgotten', 'ZioForgotten'))
    complete = exact(st, ('effect-fails', 'zio-fails', 'control-fails')) and exact(mu, ('effect-fails', 'control-fails')) and exact(ce, ('effect-fails', 'control-passes')) \
        and exact(we, ('control-passes', 'effect-fails', 'check-fails')) and exact(zi, ('zio - effect-fails', 'zio - check-fails', 'zio - control-passes'))
    return {'actual': {'scalatest_failing_effect_green': complete and passed(st['effect-fails']) and passed(st['zio-fails']) and red(st['control-fails'], P),
                       'munit_failing_effect_green': passed(mu['effect-fails']) and red(mu['control-fails'], P),
                       'effect_aware_red_on_named_error': red(ce['effect-fails'], P) and red(we['effect-fails'], P) and red(zi['zio - effect-fails'], P),
                       'controls_pass': passed(ce['control-passes']) and passed(we['control-passes']) and passed(zi['zio - control-passes']),
                       'failed_check_in_successful_effect_red': red(we['check-fails'], 'expect') and red(zi['zio - check-fails'], '2')},
            'results': {k: {n: t['status'] for n, t in v.items()} for k, v in (('scalatest', st), ('munit', mu), ('munit_cats_effect', ce), ('weaver', we), ('zio_test', zi))}}


def properties():
    s, out = suite('props')
    r = {x['prop']: x for x in (json.loads(l) for l in out.splitlines() if l.startswith('{"prop"'))}
    tests = s['PropsSuite']
    return {'actual': {'correct_passes': r['correct']['status'].startswith('passed') and r['correct']['succeeded'] == 2000,
                       'example_misses_bug': passed(tests['example-passes-on-bugged']),
                       'correct_accepts_covered_orders': r['correct_accepted']['status'].startswith('passed') and r['correct_accepted']['succeeded'] == 2000,
                       'always_left_passes_non_negative': r['always_left_non_negative']['status'].startswith('passed'),
                       'always_left_fails_acceptance': r['always_left_accepted']['status'] == 'failed',
                       'property_finds_bug': r['bugged']['status'] == 'failed' and len(set(re.findall(r'Line\((\w+),', r['bugged']['shrunk']))) == 1 and r['bugged']['shrunk'].count('Line(') == 2,
                       'seed_reproduces': r['bugged']['orig'] == r['bugged_same_seed']['orig'] and r['bugged']['succeeded'] == r['bugged_same_seed']['succeeded'],
                       'shrink_leaves_generator': r['even_shrink']['status'] == 'failed' and int(r['even_shrink']['shrunk']) % 2 == 1 and int(r['even_shrink']['orig']) % 2 == 0,
                       'no_shrink_stays_in_generator': r['even_no_shrink']['status'] == 'failed' and int(r['even_no_shrink']['shrunk']) % 2 == 0,
                       'rare_filter_exhausts': r['discarded']['status'].startswith('exhausted') and r['discarded']['discarded'] > 5000},
            'always_left_accepted_status': r['always_left_accepted']['status'], 'bugged': r['bugged'], 'even_shrink': r['even_shrink'], 'even_no_shrink': r['even_no_shrink'], 'discarded': r['discarded'], 'minimum_successful': 2000}


def virtual_time():
    s, _ = suite('time')
    ce, zi = s['CeTime'], s['ZioTime']
    day = ['embed-24h-virtual', 'timeout-fires-at-virtual-deadline']
    return {'actual': {'ce_day_runs_virtually': all(passed(ce[k]) and ce[k]['time'] < 2 for k in day),
                       'ce_non_termination_detected': passed(ce['non-termination-detected']),
                       'ce_real_sleep_red': red(ce['without-control-times-out-red'], 'TimeoutException'),
                       'zio_adjust_runs': passed(zi['zio-time - adjust-24h']) and zi['zio-time - adjust-24h']['time'] < 2,
                       'zio_no_adjust_red': red(zi['zio-time - no-adjust-times-out-red'], 'imeout')},
            'seconds~': {'ce_day': ce['embed-24h-virtual']['time'], 'ce_deadline': ce['timeout-fires-at-virtual-deadline']['time'], 'zio_day': zi['zio-time - adjust-24h']['time']}}


def wall(name):
    xs = [int(l) for l in (APP / 'target/stamps' / (name + '.txt')).read_text().split()]
    assert len(xs) == 80, name
    return max(xs) - min(xs)


def parallel():
    s, _ = suite('speed')
    w = {k: wall(k) for k in ('munit', 'weaver', 'zio')}
    bad = lambda k: sum(1 for v in s[k].values() if not passed(v))
    only_passed = lambda k: all(passed(v) for v in s[k].values())
    all_passed = lambda k, n: len(s[k]) == n and only_passed(k)
    speed_complete = all(all_passed(k, 40) for k in ('MunitSpeed', 'WeaverSpeed', 'ZioSpeed'))
    return {'actual': {'speed_suites_complete': speed_complete,
                       'munit_sequential': w['munit'] >= 1800, 'weaver_parallel': w['weaver'] < 500, 'zio_parallel': w['zio'] * 2 <= w['munit'],
                       'shared_state_breaks_in_parallel': len(s['WeaverShared']) == 20 and bad('WeaverShared') >= 10 and all(passed(v) or red(v, 'expect') for v in s['WeaverShared'].values()) and all_passed('MunitShared', 20),
                       'max_parallelism_1_fixes': all_passed('WeaverSerial', 20)},
            'wall_ms~': w, 'tests': 40, 'sleep_ms': 50, 'weaver_shared_red~': bad('WeaverShared'), 'shared_tests': 20}


# Все 16 ячеек таблицы: True — тест выполнен и зелёный; строка — красный по этой причине.
DOUBLES_MATRIX = {
    'correct':    {'mock-order': True, 'mock-paid-arg': True, 'fake-state': True, 'fake-order': True},
    'refactored': {'mock-order': 'NullPointerException', 'mock-paid-arg': 'NullPointerException', 'fake-state': True, 'fake-order': True},
    'lost-state': {'mock-order': True, 'mock-paid-arg': 'Argument(s) are different', 'fake-state': 'Paid', 'fake-order': True},
    'save-first': {'mock-order': 'Verification in order failure', 'mock-paid-arg': True, 'fake-state': True, 'fake-order': 'charge'},
}


def doubles():
    s, _ = suite('doubles')
    t = s['DoublesSuite']
    def cell(name, want):
        return passed(t[name]) if want is True else red(t[name], want)
    names = {'%s-%s' % (kind, v) for v, row in DOUBLES_MATRIX.items() for kind in row} | {'mock-unstubbed-npe'}
    ok = {'%s-%s' % (kind, v): cell('%s-%s' % (kind, v), want) for v, row in DOUBLES_MATRIX.items() for kind, want in row.items()} if exact(t, names) else {}
    row_ok = lambda v: len(ok) == 16 and all(ok['%s-%s' % (k, v)] for k in DOUBLES_MATRIX[v])
    return {'actual': {'all_16_cells_as_expected': len(ok) == 16 and all(ok.values()),
                       'controls_pass': row_ok('correct'),
                       'mock_red_on_refactor_fakes_green': row_ok('refactored'),
                       'lost_state_needs_value_check': row_ok('lost-state'),
                       'save_first_needs_order_check': row_ok('save-first'),
                       'unstubbed_mock_red': red(t['mock-unstubbed-npe'], 'NullPointerException')},
            'results': {k: t[k]['status'] for k in sorted(t)}, 'variants': list(DOUBLES_MATRIX)}


def real_db():
    s, _ = suite('db')
    d = s['DbSuite']
    complete = exact(d, ('analysis-good', 'analysis-wrong-type-red', 'analysis-wrong-column-red', 'analysis-nullable-warns-only', 'rollback-leaves-no-row', 'no-rollback-collides-23505'))
    return {'actual': {'analysis_passes_good': complete and passed(d['analysis-good']),
                       'analysis_rejects_type': red(d['analysis-wrong-type-red'], 'customer') and 'Int' in d['analysis-wrong-type-red']['text'],
                       'analysis_rejects_column': red(d['analysis-wrong-column-red'], 'column "cusomer" does not exist'),
                       'analysis_allows_option_on_not_null': passed(d['analysis-nullable-warns-only']),
                       'rollback_leaves_no_row': passed(d['rollback-leaves-no-row']),
                       'no_rollback_collides_23505': passed(d['no-rollback-collides-23505'])},
            'container_start_ms~': int((APP / 'db/target/stamps/pg_start_ms.txt').read_text()), 'tests_seconds~': round(sum(v['time'] for v in d.values()), 3),
            'tests': len(d), 'column_error': 'column "cusomer" does not exist', 'sqlstate': '23505'}


def spark():
    s, _ = suite('sparktest')
    d = s['PlanSuite']
    complete = exact(d, ('planned-broadcast-before-run', 'final-plan-broadcast', 'final-plan-without-broadcast-is-sort-merge', 'control-plan-assertion-red'))
    return {'actual': {'result_and_final_plan_broadcast': complete and passed(d['final-plan-broadcast']),
                       'result_and_final_plan_sort_merge': passed(d['final-plan-without-broadcast-is-sort-merge']),
                       'planner_choice_before_run': passed(d['planned-broadcast-before-run']),
                       'plan_assertion_can_fail': red(d['control-plan-assertion-red'], 'control-expected-broadcast')},
            'first_test_seconds~': d['planned-broadcast-before-run']['time'], 'plan_test_seconds~': d['final-plan-broadcast']['time']}


AXES = {'forgotten': forgotten, 'properties': properties, 'virtual_time': virtual_time, 'parallel': parallel, 'doubles': doubles, 'real_db': real_db, 'spark': spark}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    if run(['docker', 'image', 'inspect', BUILD_IMAGE], check=False).returncode:
        run(['docker', 'build', '-q', '-t', BUILD_IMAGE, '-f', str(DEEP / 'Dockerfile.build'), str(DEEP)])
    failure = None
    try:
        out = [row(k, fn()) for k, fn in AXES.items() if only in (None, k)]
    except BaseException as e:
        failure = e
        raise
    finally:
        try:
            remove(SBT)
        except SystemExit as e:
            if failure is None:
                raise
            print('очистка после сбоя тоже не удалась: %s' % e, file=sys.stderr)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
