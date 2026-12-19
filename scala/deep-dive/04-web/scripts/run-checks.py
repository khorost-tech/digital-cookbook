"""Прогон осей статьи 4 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py load         → одна ось, только вывод строки
    python3 scripts/run-checks.py --explore X  → сырые данные оси X без признаков (разведка, ничего не пишет)

Сборка — sbt в контейнере (../sbt.sh): модули web-http4s и web-zio сервиса, компилятор Scala из 01-intro/toolchain.
Сервер и клиент — в разных контейнерах одной сети Docker, по 2 CPU. Каждый опыт — на свежем сервере.
Контейнеры стенда удаляются по литеральным именам. Времена и память помечены «~».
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
NETWORK = 'scala-web-stand'
CLIENT = 'scala-web-client'
STACKS = {'http4s': ('scala-web-http4s', 'web-http4s', 'shop.webce.Main'),
          'zio': ('scala-web-zio', 'web-zio', 'shop.webzio.Main')}
CONTAINERS = [CLIENT, 'scala-web-http4s', 'scala-web-zio']
PROBE = 'JDK 25.0.4.1, Scala 3.9.0, http4s 0.23.38 (Ember, circe 0.14.16), ZIO-HTTP 3.11.6 (zio-json 1.0.0); сервер и клиент по 2 CPU'
JVM = ['-XX:+UseSerialGC', '-Xmx256m']
STREAM_LINES = 2_000_000
LOAD = {'path': '/orders/1', 'concurrency': 64, 'requests': 20000, 'runs': 5}
LOAD_ROUNDS = 4
CP = 'export EXTRA_CP=$(ls service/web-http4s/target/stage/lib/*.jar service/web-zio/target/stage/lib/*.jar | grep -v scala-library | sort -u | tr "\\n" ":"); '
HARNESS = 'java -cp 04-web/out/harness'


def run(argv, cwd=DEEP, check=True):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p.stdout


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def client(script):
    return rows_of(run(['docker', 'exec', CLIENT, 'bash', '-c', 'set -euo pipefail; cd /work; ' + script]))


def remove(*names):
    for n in names:
        assert n in CONTAINERS
        subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True)


def start_server(stack):
    name, module, main = STACKS[stack]
    remove(name)
    run(['docker', 'run', '-d', '--name', name, '--network', NETWORK, '--cpus', '2', '--memory', '1g',
         '-v', '%s:/work' % DEEP, '-w', '/work', IMAGE, 'java', *JVM, '-cp', 'service/%s/target/stage/lib/*' % module, main])
    client('java -cp 04-web/out/harness Client wait http://%s:8080' % name)
    return name


def memory(name):
    status = run(['docker', 'exec', name, 'cat', '/proc/1/status'])
    kb = {l.split(':')[0]: int(l.split()[1]) for l in status.splitlines() if l.startswith(('VmRSS', 'VmHWM'))}
    return {'rss_mib': round(kb['VmRSS'] / 1024, 1), 'hwm_mib': round(kb['VmHWM'] / 1024, 1)}


def prepare():
    run(['./sbt.sh', 'service', 'web-http4s/stage', 'web-zio/stage'])
    run(['./sbt.sh', '01-intro/toolchain', 'scalac/stage'])
    run(['docker', 'network', 'create', NETWORK], check=False)
    remove(*CONTAINERS)
    run(['docker', 'run', '-d', '--name', CLIENT, '--network', NETWORK, '--cpus', '2', '--memory', '2g',
         '-v', '%s:/work' % DEEP, IMAGE, 'sleep', 'infinity'])
    client('rm -rf 04-web/out/harness && mkdir -p 04-web/out/harness '
           '&& javac -d 04-web/out/harness 04-web/harness/Client.java 02-foundations/harness/Compile.java')


def contract_raw():
    out = {}
    for stack in STACKS:
        name = start_server(stack)
        out[stack] = {r['call']: r for r in client('%s Client contract http://%s:8080' % (HARNESS, name))}
        lp = subprocess.run(['docker', 'logs', name], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        log = lp.stdout + lp.stderr
        # Предупреждения библиотек (level=WARN), без предупреждений JDK о Unsafe и нативном доступе.
        out[stack]['_log_warns'] = sorted({l.split('message=')[-1].strip()[:120] for l in log.splitlines() if 'level=WARN' in l})
        remove(name)
    return out


def view(id_, customer, total, lines):
    return {'id': id_, 'customer': customer, 'state': 'Created', 'totalCents': total, 'lines': lines}


ALICE = view(1, 'alice', 7200, [{'sku': 'sku-1', 'qty': 2, 'priceCents': 1500}, {'sku': 'sku-2', 'qty': 1, 'priceCents': 4200}])
BOB = lambda id_: view(id_, 'bob', 750, [{'sku': 'sku-9', 'qty': 3, 'priceCents': 250}])
JSON, H_TEXT, Z_TEXT = 'application/json', 'text/plain; charset=UTF-8', 'text/plain'
TEN = ''.join('event %d\n' % i for i in range(10))
# Ожидаемый ответ на каждый запрос для каждого стека: статус, Content-Type целиком, тело (JSON — по содержанию, текст — точно).
EXPECTED = {
    'get_existing':    {'http4s': (200, JSON, ALICE), 'zio': (200, JSON, ALICE)},
    'get_missing':     {'http4s': (404, JSON, {'error': 'order not found'}), 'zio': (404, JSON, {'error': 'order not found'})},
    'get_bad_id':      {'http4s': (404, H_TEXT, 'Not found'), 'zio': (404, '', '')},
    'post_valid':      {'http4s': (201, JSON, BOB(2)), 'zio': (201, JSON, BOB(2))},
    'post_malformed':  {'http4s': (400, JSON, {'error': 'malformed json'}), 'zio': (400, JSON, {'error': 'malformed json'})},
    'post_wrong_type': {'http4s': (400, JSON, {'error': 'malformed json'}), 'zio': (400, JSON, {'error': 'malformed json'})},
    'post_invalid':    {'http4s': (422, JSON, {'error': 'order has no lines'}), 'zio': (422, JSON, {'error': 'order has no lines'})},
    'delete_existing': {'http4s': (404, H_TEXT, 'Not found'), 'zio': (404, '', '')},
    'unknown_path':    {'http4s': (404, H_TEXT, 'Not found'), 'zio': (404, '', '')},
    'pitfall_text':    {'http4s': (200, JSON, 'hello'), 'zio': (200, Z_TEXT, 'hello')},
    'events_bad_n':    {'http4s': (404, H_TEXT, 'Not found'), 'zio': (200, Z_TEXT, TEN)},
    'events_too_many': {'http4s': (400, JSON, {'error': 'n must be at most 5000000'}), 'zio': (400, JSON, {'error': 'n must be at most 5000000'})},
    'events_overflow_n': {'http4s': (404, H_TEXT, 'Not found'), 'zio': (200, Z_TEXT, TEN)},
    'post_trailing':   {'http4s': (400, JSON, {'error': 'malformed json'}), 'zio': (201, JSON, BOB(3))},
    'duplicate_route': {'http4s': (200, H_TEXT, 'first'), 'zio': (200, Z_TEXT, 'second')},
}


def _no_duplicate_keys(pairs):
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError('повторный ключ')
    return dict(pairs)


def strict_equal(a, b):
    """Равенство JSON с различением типов: true не равно 1, 1 не равно 1.0."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))
    return a == b


def json_matches(text, want):
    try:
        return strict_equal(json.loads(text, object_pairs_hook=_no_duplicate_keys), want)
    except ValueError:
        return False


# Самопроверка сравнения: подмены типа и повторный ключ отвергаются, точная копия принимается.
COMPARATOR_CASES = {'exact': ('{"id":1}', True), 'bool_for_int': ('{"id":true}', False),
                    'duplicate_key': ('{"id":2,"id":1}', False), 'float_for_int': ('{"id":1.0}', False)}


def as_expected(got, want):
    status, ctype, body = want
    if got['status'] != status or got['content_type'] != ctype:
        return False
    if ctype == JSON:
        return json_matches(got['body'], body)
    return got['body'] == body


def streaming_raw():
    out = {}
    modes = {'http4s': ('events', 'events-per-element', 'events-buffered'), 'zio': ('events', 'events-buffered')}
    for stack in STACKS:
        for mode in modes[stack]:
            name = start_server(stack)
            before = memory(name)
            r = client('%s Client stream http://%s:8080 "/orders/1/%s?n=%d"' % (HARNESS, name, mode, STREAM_LINES))[0]
            after = memory(name)
            out['%s/%s' % (stack, mode)] = {**r, 'hwm_before_mib': before['hwm_mib'], 'hwm_after_mib': after['hwm_mib']}
            remove(name)
    return out


def load_raw():
    runs = {s: [] for s in STACKS}
    order = list(STACKS)
    for r in range(LOAD_ROUNDS):
        for stack in (order if r % 2 == 0 else order[::-1]):
            name = start_server(stack)
            row = client('%s Client load http://%s:8080 %s %d %d %d' % (HARNESS, name, LOAD['path'], LOAD['concurrency'], LOAD['requests'], LOAD['runs']))[0]
            runs[stack].append({**row, **memory(name), 'round': r})
            remove(name)
    return runs


def check(snippet, expect=None):
    r = client('%s%s Compile check scala 04-web/snippets/%s 2>/dev/null' % (CP, HARNESS, snippet))[0]
    return {'outcome': r['outcome'], 'warnings': r['warnings'], 'reason_found': (expect in r['output']) if expect else None,
            'first_line': next((l.strip() for l in r['output'].splitlines() if 'rror' in l or 'arning' in l), '')}


def compile_raw():
    return {'http4s_type': check('Http4sTypeMismatch.scala', expect='value length is not a member of Long'),
            'zio_type': check('ZioTypeMismatch.scala'),
            'http4s_shadowed': check('Http4sShadowed.scala', expect='Match case Unreachable'),
            'zio_duplicate': check('ZioDuplicate.scala'),
            'zio_endpoint_mismatch': check('ZioEndpointMismatch.scala', expect='Required: View'),
            'zio_endpoint_ok': check('ZioEndpointComplete.scala'),
            'http4s_ok': check('Http4sComplete.scala'),
            'zio_ok': check('ZioComplete.scala')}


RAW = {'contract': contract_raw, 'streaming': streaming_raw, 'load': load_raw, 'compile': compile_raw}


def contract():
    c = contract_raw()
    h, z = c['http4s'], c['zio']
    calls = list(EXPECTED)
    status = {k: [h[k]['status'], z[k]['status']] for k in calls}
    matched = {k: [as_expected(h[k], EXPECTED[k]['http4s']), as_expected(z[k], EXPECTED[k]['zio'])] for k in calls}
    comparator = {k: json_matches(t, {'id': 1}) == ok for k, (t, ok) in COMPARATOR_CASES.items()}
    return {'actual': {'json_compare_strict': all(comparator.values()),
                       'all_calls_as_expected': all(all(v) for v in matched.values()) and set(h) - {'_log_warns'} == set(calls),
                       'bad_id_is_404': status['get_bad_id'] == [404, 404],
                       'wrong_method_is_404_not_405': status['delete_existing'] == [404, 404],
                       'validation_is_422': status['post_invalid'] == [422, 422],
                       'bad_query_param_diverges': status['events_bad_n'] == [404, 200],
                       'trailing_json_diverges': status['post_trailing'] == [400, 201],
                       'duplicate_first_vs_last': h['duplicate_route']['body'] == 'first' and z['duplicate_route']['body'] == 'second',
                       'line_limit_400': status['events_too_many'] == [400, 400],
                       'int_overflow_like_bad_n': status['events_overflow_n'] == status['events_bad_n'] == [404, 200],
                       'zio_logs_duplicate_warning': any('Duplicate routes detected' in w for w in c['zio']['_log_warns']),
                       'circe_codec_quotes_strings': h['pitfall_text']['body'] == '"hello"' and z['pitfall_text']['body'] == 'hello'},
            'matched': matched,
            'log_warns': {s: c[s]['_log_warns'] for s in c},
            'statuses': status,
            'default_404': {s: {'content_type': c[s]['unknown_path']['content_type'], 'body': c[s]['unknown_path']['body']} for s in c},
            'pitfall_text': {s: {'content_type': c[s]['pitfall_text']['content_type'], 'body': c[s]['pitfall_text']['body']} for s in c}}


def streaming():
    s = streaming_raw()
    # Сколько кусков выдаёт цепочка fs2 до HTTP-сервера — без сервера, в клиентском контейнере.
    probe = client("java -cp 'service/web-http4s/target/stage/lib/*' shop.webce.ChunkProbe 2>/dev/null")[0]
    stacks = list(STACKS)
    ok = lambda k: s[k]['status'] == 200 and s[k]['sha256_match']
    grow = lambda k: s[k]['hwm_after_mib'] - s[k]['hwm_before_mib']
    return {'actual': {'all_complete': all(ok(k) for k in s),
                       'same_bytes': len({s[k]['bytes'] for k in s}) == 1,
                       'stream_is_chunked': all(s['%s/events' % x]['chunked'] for x in stacks),
                       'per_element_10x_slower': s['http4s/events-per-element']['total_ms'] >= 10 * s['http4s/events']['total_ms'],
                       'chunked_streams_within_3x': max(s['http4s/events']['total_ms'], s['zio/events']['total_ms'])
                                                    / min(s['http4s/events']['total_ms'], s['zio/events']['total_ms']) < 3,
                       'fs2_per_element_chunk_per_line': probe['per_element_chunks'] == probe['lines'] and probe['chunked_chunks'] == -(-probe['lines'] // 4096)
                                                          and probe['per_element_bytes'] == probe['chunked_bytes'],
                       'buffered_grows_peak_more': all(grow('%s/events-buffered' % x) > grow('%s/events' % x) + 50 for x in stacks)},
            'lines': STREAM_LINES, 'bytes': s['http4s/events']['bytes'], 'chunk_probe': probe,
            'raw~': s}


def load():
    runs = load_raw()
    med = {st: {f: statistics.median(x[f] for x in rs) for f in ('rps', 'p50_ms', 'p99_ms', 'rss_mib', 'hwm_mib')} for st, rs in runs.items()}
    rps = [med[s]['rps'] for s in med]
    return {'actual': {'first_response_as_expected': all(x['first_status'] == 200 and json_matches(x['first_body'], ALICE) for rs in runs.values() for x in rs),
                       'all_match_first': all(x['bad'] == 0 for rs in runs.values() for x in rs),
                       'all_stable': all(x['stop'] == 'stable' for rs in runs.values() for x in rs),
                       'throughput_within_2x': max(rps) / min(rps) < 2,
                       'memory_under_heap_plus_200mib': all(med[s]['hwm_mib'] < 256 + 200 for s in med)},
            'concurrency': LOAD['concurrency'], 'requests_per_run': LOAD['requests'], 'runs': LOAD['runs'], 'rounds': LOAD_ROUNDS,
            'jvm_flags': ' '.join(JVM), 'median~': med,
            'runs~': {st: [{k: v for k, v in x.items() if k != 'first_body'} for x in rs] for st, rs in runs.items()}}


def compile_():
    c = compile_raw()
    probe = client("java -cp 'service/web-zio/target/stage/lib/*' shop.webzio.EndpointProbe 2>/dev/null")[0]
    spec = json.loads(probe['openapi'])
    codes = {p: {m: sorted(v['responses']) for m, v in ms.items()} for p, ms in spec['paths'].items()}
    return {'actual': {'http4s_param_type_checked': c['http4s_type']['outcome'] == 'error' and c['http4s_type']['reason_found'],
                       'zio_handler_signature_checked': c['zio_type']['outcome'] == 'error',
                       'http4s_shadowed_route_warns': c['http4s_shadowed']['outcome'] == 'warning' and c['http4s_shadowed']['reason_found'],
                       'zio_duplicate_route_silent': c['zio_duplicate']['outcome'] == 'ok',
                       'controls_compile': c['http4s_ok']['outcome'] == c['zio_ok']['outcome'] == 'ok',
                       'zio_endpoint_output_checked': c['zio_endpoint_mismatch']['outcome'] == 'error' and c['zio_endpoint_mismatch']['reason_found'],
                       'zio_endpoint_openapi_compiles': c['zio_endpoint_ok']['outcome'] == 'ok',
                       'zio_endpoint_404_in_response_and_openapi': probe['found']['status'] == 200 and json_matches(probe['found']['body'], {'id': 1, 'customer': 'alice'})
                                                                  and probe['missing']['status'] == 404 and json_matches(probe['missing']['body'], {'error': 'order not found'})
                                                                  and codes.get('/orders/{id}', {}).get('get') == ['200', '404']},
            'endpoint_probe': {'found_status': probe['found']['status'], 'missing_status': probe['missing']['status'], 'openapi_codes': codes},
            'compile': c}


AXES = {'contract': contract, 'streaming': streaming, 'load': load, 'compile': compile_}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    args = sys.argv[1:]
    explore = args[:1] == ['--explore']
    if explore:
        args = args[1:]
    only = args[0] if args else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    try:
        prepare()
        if explore:
            print(json.dumps(RAW[only](), ensure_ascii=False))
            return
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
