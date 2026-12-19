"""Прогон осей статьи 9 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py retry        → одна ось, только вывод строки

Сборка — sbt 1.13.0 в сборочном контейнере серии, проект app/ (модули ce и zio). Каждая проба — своя JVM в контейнере
4 CPU, 2 ГБ. Контейнеры и сеть — с литеральными именами scala-ops-*, удаляются по имени, в том числе при сбое.
Времена и опоздания, меняющиеся от запуска к запуску, помечены «~».
"""
import hashlib
import json
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
W = '/work/09-ops'
BUILD_IMAGE = 'scala-stand-build:local'
JDK = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
SBT, PROBE_C, SERVER, CLIENT = 'scala-ops-sbt', 'scala-ops-probe', 'scala-ops-srv', 'scala-ops-client'
CONTAINERS = [SBT, PROBE_C, SERVER, CLIENT]
NETWORK = 'scala-ops-net'
PROBE = ('Scala 3.9.0, JDK 25.0.4.1, Cats Effect 3.7.1, http4s 0.23.38, ciris 3.15.2, cats-retry 4.0.0, otel4s 1.1.0, '
         'ZIO 2.1.27, ZIO-HTTP 3.11.6; пробы — 4 CPU, 2 ГБ')
STEP_TIMEOUT, PROBE_TIMEOUT, REMOVE_TIMEOUT = 900, 120, 60
TRACING_ROUNDS = 3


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


def cleanup():
    remove(*CONTAINERS)
    p = run(['docker', 'network', 'rm', NETWORK], check=False, timeout=REMOVE_TIMEOUT)
    if p.returncode and 'not found' not in p.stderr:
        raise SystemExit('docker network rm → %d: %s' % (p.returncode, p.stderr.strip()))


def rows_of(text):
    return [json.loads(l) for l in text.splitlines() if l.startswith('{')]


def prepare():
    if run(['docker', 'image', 'inspect', BUILD_IMAGE], check=False).returncode:
        run(['docker', 'build', '-q', '-t', BUILD_IMAGE, '-f', str(DEEP / 'Dockerfile.build'), str(DEEP)])
    remove(SBT)
    try:
        run(['docker', 'run', '--rm', '--name', SBT, '-v', '%s:/work' % DEEP, '-w', W + '/app', '-v', 'scala-stand-cache:/root/.cache',
             '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt', BUILD_IMAGE, 'sbt', '-batch', 'clean', 'ce/stage', 'zio/stage'])
    finally:
        remove(SBT)


def probe(module, main, env=(), flags=()):
    """Зонд в своём контейнере; срок — PROBE_TIMEOUT, по нему контейнер удаляется и проба падает."""
    remove(PROBE_C)
    argv = ['docker', 'run', '--rm', '--name', PROBE_C, '--cpus', '4', '--memory', '2g', '-v', '%s:/work' % DEEP, '-w', W + '/app']
    for e in env:
        argv += ['-e', e]
    try:
        return run(argv + [JDK, 'java', *flags, '-cp', module + '/target/stage/lib/*', main], check=False, timeout=PROBE_TIMEOUT)
    finally:
        remove(PROBE_C)


def one(module, main, env=(), flags=()):
    return rows_of(probe(module, main, env, flags).stdout)[0]


# ---------------------------------------------------------------- конфигурация

def config():
    ok = ['PORT=80', 'DB_URL=postgres://app:hunter2@db/shop', 'API_TOKEN=supersecret']
    bad = ['PORT=abc']
    def ce(mode, env=()):
        p = run_arg('ce', 'shop.ops.Conf', mode, env)
        return rows_of(p.stdout)[0], p.returncode
    def zi(env=()):
        p = probe('zio', 'shop.opsz.Conf', env)
        return rows_of(p.stdout)[0], p.returncode
    (typed_bad, typed_rc), (typed_ok, _) = ce('typed', bad), ce('typed', ok)
    naive, naive_rc = ce('naive', bad)
    (z_bad, z_rc), (z_ok, _) = zi(bad), zi(ok)
    sha = hashlib.sha1(b'supersecret').hexdigest()[:7]
    return {'actual': {'ciris_accumulates_all': len(typed_bad['messages']) == 3 and 'cannot be converted to Int' in typed_bad['messages'][0],
                       'zio_accumulates_all': all(k in z_bad['message'] for k in ('Invalid data at PORT', 'DB_URL', 'API_TOKEN')),
                       'naive_stops_at_first': naive['ok'] is False and 'abc' in naive['error'] and 'DB_URL' not in naive['error'] and 'API_TOKEN' not in naive['error'],
                       'exit_code_1_on_error': (typed_rc, z_rc, naive_rc) == (1, 1, 1),
                       'ciris_secret_is_short_hash': 'supersecret' not in typed_ok['rendered'] and 'Secret(%s)' % sha in typed_ok['rendered'],
                       'zio_secret_redacted': 'supersecret' not in z_ok['rendered'] and '<redacted>' in z_ok['rendered'],
                       'unmasked_field_printed_as_is': 'hunter2' in typed_ok['rendered'] and 'hunter2' in z_ok['rendered']},
            'ciris_messages': typed_bad['messages'], 'naive_error': naive['error'], 'zio_message': z_bad['message'],
            'exit_codes': {'ciris': typed_rc, 'zio': z_rc, 'naive': naive_rc},
            'ciris_rendered': typed_ok['rendered'], 'zio_rendered': z_ok['rendered']}


def run_arg(module, main, arg, env=()):
    remove(PROBE_C)
    argv = ['docker', 'run', '--rm', '--name', PROBE_C, '--cpus', '4', '--memory', '2g', '-v', '%s:/work' % DEEP, '-w', W + '/app']
    for e in env:
        argv += ['-e', e]
    try:
        return run(argv + [JDK, 'java', '-cp', module + '/target/stage/lib/*', main, arg], check=False, timeout=PROBE_TIMEOUT)
    finally:
        remove(PROBE_C)


# ---------------------------------------------------------------- сервер, клиент, сигналы

def network():
    run(['docker', 'network', 'create', NETWORK], check=False)
    remove(CLIENT)
    run(['docker', 'run', '-d', '--name', CLIENT, '--network', NETWORK, '-v', '%s:/work' % DEEP, '-w', W, '--entrypoint', 'sleep', JDK, 'infinity'])
    p = run(['docker', 'exec', CLIENT, 'bash', '-c', 'mkdir -p /tmp/h && javac -d /tmp/h harness/Probe.java'])
    return p


def client(*args, background=False):
    argv = ['docker', 'exec', CLIENT, 'java', '-cp', '/tmp/h', 'Probe', *args]
    if background:
        return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return run(argv, timeout=PROBE_TIMEOUT).stdout


def server(module, main, env=(), flags=()):
    remove(SERVER)
    argv = ['docker', 'run', '-d', '--name', SERVER, '--network', NETWORK, '--cpus', '4', '--memory', '2g', '-v', '%s:/work' % DEEP, '-w', W + '/app']
    for e in env:
        argv += ['-e', e]
    run(argv + [JDK, 'java', *flags, '-cp', module + '/target/stage/lib/*', main])


def stop(seconds):
    t0 = time.monotonic()
    run(['docker', 'stop', '-t', str(seconds), SERVER], timeout=seconds + 60)
    ms = (time.monotonic() - t0) * 1000
    code = int(run(['docker', 'inspect', '-f', '{{.State.ExitCode}}', SERVER]).stdout)
    return ms, code


def events():
    p = run(['docker', 'logs', SERVER], check=False)
    return [r for r in rows_of(p.stdout) if 'event' in r]


def at(evs, name, id_=''):
    xs = [e['at_ms'] for e in evs if e['event'] == name and e.get('id', '') == id_]
    return xs[-1] if xs else None


def await_event(name, id_, seconds=15):
    """Ждать события в журнале сервера; False — не дождались."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if at(events(), name, id_) is not None:
            return True
        time.sleep(0.02)
    return False


URL = 'http://%s:8080' % SERVER
MAINS = {'ce': 'shop.ops.Shutdown', 'zio': 'shop.opsz.Shutdown'}


def drain_case(module, drain):
    server(module, MAINS[module], ['DRAIN_MS=%d' % drain])
    client('wait', URL + '/slow?ms=0')
    rid = 'inflight-%s-%d' % (module, drain)
    slow = client('get', '%s/slow?ms=3000&id=%s' % (URL, rid), background=True)
    started = await_event('handler_start', rid)      # сигнал — только когда запрос уже в обработчике
    ms, code = stop(30)
    out, _ = slow.communicate(timeout=PROBE_TIMEOUT)
    evs = events()
    remove(SERVER)
    resp = rows_of(out)[0]
    return {'response': {k: resp[k] for k in ('status', 'body')}, 'response_ms~': resp['ms'], 'exit': code, 'stop_ms~': round(ms),
            'started_before_signal': started, 'cancelled': at(evs, 'handler_cancelled', rid) is not None,
            'handler_end': at(evs, 'handler_end', rid), 'server_closed': at(evs, 'server_closed'),
            'after_server_close': at(evs, 'after_server_close'), 'pool_close': at(evs, 'pool_close'),
            'order': [e['event'] for e in evs if e['event'] in ('handler_end', 'handler_cancelled', 'server_closed', 'after_server_close', 'pool_close')
                      and e.get('id', '') in ('', rid)]}


def shutdown():
    network()
    res = {'%s_%s' % (m, name): drain_case(m, d) for m in ('ce', 'zio') for name, d in (('long', 10000), ('short', 500))}
    remove(CLIENT)
    both = lambda f: f('ce') and f('zio')
    ce, zi = res['ce_long'], res['zio_long']
    return {'actual': {'request_started_before_signal': all(v['started_before_signal'] for v in res.values()),
                       'long_drain_completes': both(lambda m: res[m + '_long']['response']['status'] == 200 and res[m + '_long']['response']['body'] == 'done'
                                                    and not res[m + '_long']['cancelled']),
                       'short_drain_cuts': both(lambda m: res[m + '_short']['response']['status'] == 0 and res[m + '_short']['cancelled']),
                       'exit_143': all(v['exit'] == 143 for v in res.values()),
                       'pool_closes_after_handler': both(lambda m: res[m + '_long']['pool_close'] >= res[m + '_long']['handler_end']),
                       'ce_later_resource_closes_during_drain': ce['after_server_close'] < ce['handler_end'] <= ce['server_closed'] <= ce['pool_close'],
                       'zio_scope_resources_after_server_layer': zi['handler_end'] <= zi['server_closed'] <= zi['after_server_close']
                       and zi['server_closed'] <= zi['pool_close']},
            'cases': {k: {f: x for f, x in v.items() if f not in ('handler_end', 'server_closed', 'after_server_close', 'pool_close')} for k, v in res.items()},
            'ce_long_close_before_end_ms~': res['ce_long']['handler_end'] - res['ce_long']['after_server_close'],
            'zio_long_close_after_end_ms~': res['zio_long']['after_server_close'] - res['zio_long']['handler_end']}


def hang_case(module, main, seconds, env=(), flags=()):
    remove(SERVER)
    run(['docker', 'network', 'create', NETWORK], check=False)
    server(module, main, env, flags)
    deadline = time.monotonic() + 30
    while not any(e['event'] == 'ready' for e in events()):
        if time.monotonic() > deadline:
            raise SystemExit('finalizer: нет ready')
        time.sleep(0.1)
    ms, code = stop(seconds)
    started = any(e['event'] == 'finalizer_start' for e in events())
    remove(SERVER)
    return {'exit': code, 'stop_ms~': round(ms), 'finalizer_started': started}


def finalizer():
    res = {'ce_default': hang_case('ce', 'shop.ops.HangFinal', 5),
           'ce_limit': hang_case('ce', 'shop.ops.HangFinal', 5, flags=['-Dcats.effect.shutdown.hook.timeout=1s']),
           'zio_default': hang_case('zio', 'shop.opsz.HangFinal', 5),
           'zio_limit': hang_case('zio', 'shop.opsz.HangFinal', 5, env=['GRACE_MS=1000'])}
    return {'actual': {'default_hangs_until_kill': all(res[k]['exit'] == 137 and res[k]['stop_ms~'] >= 5000 for k in ('ce_default', 'zio_default')),
                       'limit_exits_on_time': all(res[k]['exit'] == 143 and res[k]['stop_ms~'] < 4000 for k in ('ce_limit', 'zio_limit')),
                       'finalizer_started': all(v['finalizer_started'] for v in res.values())},
            'docker_stop_timeout_s': 5, 'cases': res}


# ---------------------------------------------------------------- файберы

def fiber_leak():
    c, z = one('ce', 'shop.ops.Leak'), one('zio', 'shop.opsz.Leak')
    grew = lambda x: x['later'] >= x['at_cancel'] + 20
    still = lambda x: x['later'] <= x['at_cancel'] + 1
    return {'actual': {'ce_start_survives_parent': grew(c['start']), 'ce_background_stops': still(c['background']), 'ce_supervisor_stops': still(c['supervisor']),
                       'zio_fork_stops': still(z['fork']), 'zio_fork_daemon_survives': grew(z['fork_daemon'])},
            'ce~': c, 'zio~': z}


def starvation():
    p = probe('ce', 'shop.ops.Starve', flags=['-Dcats.effect.cpu.starvation.check.initialDelay=0s', '-Dcats.effect.cpu.starvation.check.interval=200ms'])
    lines = (p.stdout + p.stderr).splitlines()
    c = {r['mode']: r for r in rows_of(p.stdout)}
    z = {r['mode']: r for r in rows_of(probe('zio', 'shop.opsz.Starve').stdout)}
    warn = sum(1 for l in p.stderr.splitlines() if "Your app's responsiveness" in l)
    both = lambda f: f(c) and f(z)
    return {'actual': {'controls_keep_timer': both(lambda x: x['sleep']['timer_fires'] >= 100 and x['blocking']['timer_fires'] >= 100),
                       'delay_stalls_timer': both(lambda x: x['delay']['max_gap_ms'] >= 1000 and x['delay']['max_gap_ms'] >= 20 * x['blocking']['max_gap_ms']),
                       'delay_slows_work': both(lambda x: x['delay']['total_ms'] >= 1.8 * x['blocking']['total_ms']),
                       'ce_warns': warn >= 1},
            'workers': c['sleep']['workers'], 'calls': c['sleep']['calls'], 'warning': next((l.split('] ', 1)[1][:90] for l in lines if "Your app's responsiveness" in l), ''),
            'ce~': c, 'zio~': z, 'warnings~': warn}


def diagnostics():
    runs = {m: [one('ce', 'shop.ops.Traced', flags=['-Dcats.effect.tracing.mode=' + m]) for _ in range(TRACING_ROUNDS)] for m in ('full', 'cached', 'none')}
    frames = {m: rs[0]['user_frames'] for m, rs in runs.items()}
    med = {m: statistics.median(r['median_ms'] for r in rs) for m, rs in runs.items()}
    remove(SERVER)
    run(['docker', 'network', 'create', NETWORK], check=False)
    server('ce', 'shop.ops.Parked')
    deadline = time.monotonic() + 30
    while not any(e['event'] == 'ready' for e in events()):
        if time.monotonic() > deadline:
            raise SystemExit('diagnostics: нет ready')
        time.sleep(0.1)
    run(['docker', 'kill', '-s', 'USR1', SERVER])
    time.sleep(1.5)
    log = run(['docker', 'logs', SERVER]).stderr
    remove(SERVER)
    named = sum(1 for l in log.splitlines() if 'shop.ops.Parked$.waitingForever(Parked.scala:' in l)
    z = one('zio', 'shop.opsz.Dump')
    return {'actual': {'full_shows_all_user_frames': frames['full'] == ['stepOne', 'stepTwo', 'stepThree'],
                       'none_loses_frames': 'stepOne' not in frames['none'],
                       'full_5x_cached': med['full'] >= 5 * med['cached'],
                       'fiber_dump_names_code': named == 5,
                       'zio_lists_roots_and_trace': z['root_fibers'] >= 5 and 'stepThree' in z['user_frames']},
            'rounds': TRACING_ROUNDS, 'frames': frames, 'median_ms~': med, 'dump_waiting_fibers': named, 'zio_user_frames': z['user_frames']}


def context():
    c, s = one('ce', 'shop.ops.Ctx'), one('ce', 'shop.ops.Spans')
    return {'actual': {'mdc_loses_context': c['mdc']['foreign'] + c['mdc']['empty'] > c['n'] / 2,
                       'io_local_keeps_context': c['io_local'] == {'same': c['n'], 'foreign': 0, 'empty': 0},
                       'otel_all_children_in_trace': s['traces'] == s['n'] == s['roots'] and s['children_with_parent_in_trace'] == s['children'] == 6 * s['n'],
                       'otel_request_trees_intact': s['valid_trees'] == s['n'] and s['spans_per_trace'] == [7]},
            'n': c['n'], 'mdc~': c['mdc'], 'io_local': c['io_local'], 'spans': s}


def retry():
    c, z = one('ce', 'shop.ops.Retries'), one('zio', 'shop.opsz.Retries')
    both = lambda f: f(c) and f(z)
    quick = lambda x, ok: x['entered'] is True and 150 <= x['elapsed_ms'] < 600 and x['finished'] is False and ok(x)
    waits = lambda x: x['entered'] is True and x['elapsed_ms'] >= 900 and x['finished'] is True
    ce_timed = lambda x: x['error'] == 'TimeoutException'
    zio_timed = lambda x: x['result'] == 'none'
    schedule = [20, 40, 80, 160, 320]
    return {'actual': {'attempts_limited': both(lambda x: x['transient_attempts'] == 6),
                       'schedule_shape_exact': both(lambda x: x['computed_ms'] == schedule and x['gives_up'] is True),
                       'observed_pauses_not_below_schedule': both(lambda x: len(x['gaps_ms']) == 5 and all(g >= d for g, d in zip(x['gaps_ms'], schedule))),
                       'fatal_not_retried': both(lambda x: x['fatal_attempts'] == 1),
                       'timeout_cuts_retries': both(lambda x: 2 <= x['timeout_attempts'] <= 5 and x['timeout_elapsed_ms'] < 1000)
                       and c['timeout_error'] == 'TimeoutException' and z['timeout_result'] == 'none',
                       'deadline_stops_async_and_interruptible': all(quick(c['active'][k], ce_timed) and quick(z['active'][k], zio_timed) for k in ('sleep', 'interruptible')),
                       'deadline_waits_for_blocking': waits(c['active']['blocking']) and waits(z['active']['blocking'])
                       and c['active']['blocking']['error'] == 'none' and z['active']['blocking']['result'] == 'none'},
            'ce~': c, 'zio~': z, 'attempts': c['transient_attempts'], 'computed_ms': c['computed_ms'], 'ce_blocking_error': c['active']['blocking']['error'], 'zio_blocking_result': z['active']['blocking']['result']}


def terminal(evs, rid):
    return {'started': at(evs, 'handler_start', rid), 'ended': at(evs, 'handler_end', rid), 'cancelled': at(evs, 'handler_cancelled', rid)}


HANDLER_MS = 1500


def cancel_case(module):
    server(module, MAINS[module])
    client('wait', URL + '/slow?ms=0')
    rid = 'abort-' + module
    ab = client('abort', SERVER, '8080', '/slow?ms=%d&id=%s' % (HANDLER_MS, rid), '400', background=True)
    await_event('handler_start', rid)
    out, _ = ab.communicate(timeout=PROBE_TIMEOUT)
    close_start = rows_of(out)[0]['close_start_ms']
    time.sleep(2.5)                                  # обработчик на 1500 мс успевает либо закончиться, либо быть отменённым
    dis = terminal(events(), rid)
    remove(SERVER)
    server(module, MAINS[module], ['LIMIT=1'])
    client('wait', URL + '/slow?ms=0')
    lid = 'limit-' + module
    got = rows_of(client('get', '%s/slow?ms=%d&id=%s' % (URL, HANDLER_MS, lid)))[0]
    time.sleep(2)
    lim = terminal(events(), lid)
    remove(SERVER)
    return {'started_before_close': dis['started'] is not None and dis['started'] < close_start,
            'disconnect_ended': dis['ended'] is not None, 'disconnect_cancelled': dis['cancelled'] is not None,
            # Конечное событие по времени: доработал ли обработчик весь срок, отменён ли после начала закрытия сокета и до естественного конца.
            'ended_full_duration': dis['ended'] is not None and dis['ended'] - dis['started'] >= HANDLER_MS - 50 and dis['ended'] >= close_start,
            'cancelled_in_reaction_to_close': dis['cancelled'] is not None and close_start <= dis['cancelled'] < dis['started'] + HANDLER_MS - 100,
            'ended_after_start_ms~': None if dis['ended'] is None else dis['ended'] - dis['started'],
            'cancelled_after_close_ms~': None if dis['cancelled'] is None else dis['cancelled'] - close_start,
            'limit_status': got['status'], 'limit_ms~': got['ms'], 'limit_started': lim['started'] is not None, 'limit_ended': lim['ended'] is not None,
            'limit_cancelled': lim['cancelled'] is not None,
            'limit_cancelled_on_time': lim['cancelled'] is not None and 150 <= lim['cancelled'] - lim['started'] < 800}


def cancel():
    network()
    c, z = cancel_case('ce'), cancel_case('zio')
    remove(CLIENT)
    limited = lambda x: x['limit_status'] == 503 and x['limit_started'] and x['limit_cancelled'] and x['limit_cancelled_on_time'] and not x['limit_ended']
    return {'actual': {'request_started_before_disconnect': c['started_before_close'] and z['started_before_close'],
                       'ce_disconnect_runs_to_end': c['ended_full_duration'] and not c['disconnect_cancelled'],
                       'zio_disconnect_interrupts': z['cancelled_in_reaction_to_close'] and not z['disconnect_ended'],
                       'timeout_503_and_cancel': limited(c) and limited(z)},
            'ce': c, 'zio': z}


AXES = {'config': config, 'shutdown': shutdown, 'finalizer': finalizer, 'fiber_leak': fiber_leak, 'starvation': starvation,
        'diagnostics': diagnostics, 'context': context, 'retry': retry, 'cancel': cancel}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    failure = None
    try:
        prepare()
        out = [row(k, fn()) for k, fn in AXES.items() if only in (None, k)]
    except BaseException as e:
        failure = e
        raise
    finally:
        try:
            cleanup()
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
