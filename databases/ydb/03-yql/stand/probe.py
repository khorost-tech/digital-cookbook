"""Пробы статьи 03: YQL и обработка запросов. Один узел YDB 26.2.1.14 (compose.yaml в корне стенда).

Клиента нет: все запросы идут через YDB CLI внутри контейнера узла — теми же командами, что в
листингах статьи. Для каждого запроса сохраняется статус, результат (JSON по строке) или текст
ошибки, план (--explain) и статистика чтения (--stats basic: строки и партиции по таблицам).
"""
import json
import re
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # databases/ydb
BASE = ['docker', 'compose', 'exec', '-T', 'ydb', '/ydb', '-e', 'grpc://localhost:2136', '-d', '/local']
SHOWN = 'docker compose exec ydb /ydb -e grpc://localhost:2136 -d /local'
COUNTERS = 'http://127.0.0.1:18765/counters/counters=coordinator/json'
BATCH = 30


def compose(*args, check=True, timeout=None):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout)


def clean(text):
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)


def cli(args, timeout=180):
    p = subprocess.run(BASE + args, cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       timeout=timeout)
    return p.returncode, clean(p.stdout + p.stderr)


def status(rc, out):
    m = re.search(r'^Status: (\w+)', out, re.M)
    return m.group(1) if m else ('SUCCESS' if rc == 0 else 'CLIENT_ERROR')


def sql(q, *extra):
    """Запрос с результатом в JSON: статус, строки, текст вывода (ошибки и предупреждения)."""
    rc, out = cli(['sql', '-s', q, '--format', 'json-unicode', *extra])
    rows = [json.loads(l) for l in out.splitlines() if l.startswith('{')]
    return {'status': status(rc, out), 'rows': rows, 'out': out}


def must(q):
    r = sql(q)
    if r['status'] != 'SUCCESS':
        raise RuntimeError('%s: %s' % (q[:60], r['out'][-600:]))
    return r


def shown(q, *extra):
    return SHOWN + ' sql ' + ' '.join(extra) + (' ' if extra else '') + "-s '" + q + "'"


def explain(q):
    """План: операторы и сам листинг (вывод --explain построчно) с командой, которая его дала."""
    rc, out = cli(['sql', '--explain', '-s', q])
    if rc:
        raise RuntimeError('explain %s: %s' % (q[:60], out[-600:]))
    lines = [l.rstrip() for l in out.splitlines() if l.strip()]
    ops = re.findall(r'(TablePointLookup|TableRangeScan|TableFullScan|TableLookup|HashShuffle|'
                     r'InnerJoin \(\w+\)|Filter)', out)
    return {'ops': ops, 'cmd': shown(q, '--explain'), 'lines': lines}


STAGES = '^ *(ResultSet|└──[A-Z<]|PhysicalStageId|Tasks|OutputRows|Table: )'


def analyze(q):
    """Исполненный план из --stats full, суженный grep до стадий, соединений между ними и строк: времени нет."""
    rc, out = cli(['sql', '--stats', 'full', '-s', q])
    if rc:
        raise RuntimeError('analyze %s: %s' % (q[:60], out[-600:]))
    lines = [l.rstrip() for l in out.splitlines() if re.search(STAGES, l)]
    return {'cmd': shown(q, '--stats full') + " | grep -E '" + STAGES + "'", 'lines': lines}


def stats(q, *extra):
    """Чтение по таблицам из --stats basic: {таблица: [строк, партиций]}. Время в статистике не берётся."""
    rc, out = cli(['sql', '-s', q, '--stats', 'basic', *extra])
    if rc:
        raise RuntimeError('stats %s: %s' % (q[:60], out[-600:]))
    tables, name, path = {}, None, []
    for line in out.split('Statistics:', 1)[-1].splitlines():
        line = line.strip()
        if line.endswith('{'):
            path.append(line[:-1].strip())
        elif line == '}':
            path.pop()
        elif line.startswith('name:'):
            name = line.split('"')[1].replace('/local/', '')
            tables.setdefault(name, [0, 0])
        elif line.startswith('rows:') and name and path[-1:] == ['reads']:   # только чтение, не updates
            tables[name][0] += int(line.split()[1])
        elif line.startswith('partitions_count:') and name:
            tables[name][1] = max(tables[name][1], int(line.split()[1]))
    return tables


def planned():
    with urllib.request.urlopen(COUNTERS, timeout=30) as resp:
        body = json.load(resp)
    return sum(s['value'] for s in body['sensors'] if s['labels'].get('sensor') == 'TxPlanned')


LAST = {}


def wait_healthy(timeout=900):
    """Готов, когда healthcheck зелёный и запрос выполняется; после трёх неудач подряд — перезапуск
    контейнера (под эмуляцией узел изредка зависает на раннем запросе)."""
    deadline = time.time() + timeout
    misses = 0
    while time.time() < deadline:
        p = subprocess.run(['docker', 'inspect', '-f', '{{.State.Health.Status}}', 'ydb-ydb-1'],
                           capture_output=True, text=True)
        LAST['health'] = (p.stdout or p.stderr).strip()
        if LAST['health'] == 'healthy':
            time.sleep(10)
            try:
                if sql('SELECT 1 AS ok')['status'] == 'SUCCESS':
                    return True
            except subprocess.TimeoutExpired as e:
                LAST['error'] = str(e)[:300]
            misses += 1
            if misses >= 3:
                LAST['restarts'] = LAST.get('restarts', 0) + 1
                compose('restart', 'ydb', check=False)
                misses = 0
        time.sleep(3)
    return False


# ключи users: i * STEP, i = 0..19999 — равномерно по всему Uint64, по 5000 строк в каждой из четырёх партиций
STEP = 922337203685477
BOUND = 2 ** 62                                     # граница первой из четырёх партиций
USERS = ('CREATE TABLE users (id Uint64 NOT NULL, email Utf8, city Utf8, score Int64, PRIMARY KEY (id)) '
         'WITH (UNIFORM_PARTITIONS = 4, AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)')
FILL_USERS = ('$rows = ListMap(ListFromRange(0ul, 20000ul), ($i) -> (<|id: $i * %dul, '
              'email: "u"u || CAST($i AS Utf8) || "@example.com"u, city: "c"u || CAST($i %% 50ul AS Utf8), '
              'score: CAST($i %% 1000ul AS Int64)|>)); UPSERT INTO users SELECT * FROM AS_TABLE($rows);' % STEP)
ORDERS = ('CREATE TABLE orders (oid Uint64 NOT NULL, uid Uint64, amount Int64, PRIMARY KEY (oid)) '
          'WITH (UNIFORM_PARTITIONS = 4, AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)')
FILL_ORDERS = ('$rows = ListMap(ListFromRange(0ul, 2000ul), ($i) -> (<|oid: $i * 9223372036854775ul, '
               'uid: ($i * 7ul %% 20000ul) * %dul, amount: CAST($i AS Int64)|>)); '
               'UPSERT INTO orders SELECT * FROM AS_TABLE($rows);' % STEP)


def typing():
    must('CREATE TABLE t (id Uint64 NOT NULL, u Uint32, s Utf8, PRIMARY KEY (id))')
    res = {
        'add_int_string': sql('SELECT 1 + "a" AS x'),
        'compare_key_string': sql('SELECT id FROM t WHERE id = "1"'),
        'script': sql('UPSERT INTO t (id, u, s) VALUES (1, 5, "a"u); SELECT 1 + "a" AS x;'),
    }
    res['rows_after_script'] = must('SELECT COUNT(*) AS n FROM t')['rows'][0]['n']
    res['negative_into_unsigned'] = sql('UPSERT INTO t (id, u) VALUES (2, -5)')
    res['fitting_literal'] = sql('UPSERT INTO t (id, u) VALUES (2, 5)')
    res['computed_string_into_utf8'] = sql('UPSERT INTO t (id, s) VALUES (3, "a" || "b")')
    res['literal_string_into_utf8'] = sql('UPSERT INTO t (id, s) VALUES (4, "a")')
    res['invalid_utf8_literal'] = sql('UPSERT INTO t (id, s) VALUES (8, "\\xff")')
    res['computed_utf8_into_utf8'] = sql('UPSERT INTO t (id, s) VALUES (6, "a"u || "b"u)')
    res['cast_string_into_utf8'] = sql('UPSERT INTO t (id, s) VALUES (7, CAST("a" || "b" AS Utf8))')
    res['literal_types'] = must('SELECT FormatType(TypeOf("abc")) AS s, FormatType(TypeOf(1)) AS i, '
                                'FormatType(TypeOf(1u)) AS u')['rows'][0]
    return res


def runtime():
    must('UPSERT INTO t (id, u) VALUES (5, NULL)')
    return {
        'casts': sql('SELECT CAST("x" AS Int32) AS a, CAST(300 AS Uint8) AS b, CAST("12" AS Int32) AS c'),
        'division': sql('SELECT 7 / 2 AS a, 7 / 0 AS b, 7 % 0 AS c, FormatType(TypeOf(7 / 0)) AS t'),
        'unwrap': sql('SELECT Unwrap(CAST("x" AS Int32)) AS a'),
        'eq_null': sql('SELECT id FROM t WHERE u = NULL'),
        'is_null': sql('SELECT id FROM t WHERE u IS NULL'),
    }


def implicit():
    must('UPSERT INTO t (id, u) VALUES (10, 3000000000u)')
    big = 'SELECT u, u + 1 AS p, u + 1u AS q, FormatType(TypeOf(u + 1)) AS t FROM t WHERE id = 10'
    return {
        'overflow': sql('SELECT 2147483647 + 1 AS a, 9223372036854775807l + 1 AS b'),
        'mixed_sign': dict(sql(big), cmd=shown(big)),
        'widen': sql('SELECT FormatType(TypeOf(1 + 1l)) AS a, FormatType(TypeOf(1 + 1.5)) AS b'),
        'compare': sql('SELECT -1 < 1u AS a, 1 = 1u AS b'),
        'sum_type': sql('SELECT FormatType(TypeOf(SUM(u))) AS t FROM t'),
    }


def plans():
    must(USERS)
    must(FILL_USERS)
    queries = {
        'point': 'SELECT * FROM users WHERE id = %dul' % STEP,
        'range': 'SELECT * FROM users WHERE id < %dul' % BOUND,
        'full': 'SELECT * FROM users WHERE email = "u5@example.com"u',
        'group': 'SELECT city, COUNT(*) AS n FROM users GROUP BY city',
    }
    return {k: dict(explain(q), reads=stats(q)) for k, q in queries.items()}


def index_read():
    must('ALTER TABLE users ADD INDEX idx_email GLOBAL SYNC ON (email)')
    must('ALTER TABLE users ADD INDEX idx_city GLOBAL SYNC ON (city) COVER (score)')
    queries = {
        'auto': 'SELECT * FROM users WHERE email = "u5@example.com"u',
        'function': 'SELECT * FROM users WHERE Unicode::ToLower(email) = "u5@example.com"u',
        'covered': 'SELECT city, score FROM users WHERE city = "c7"u',
        'not_covered': 'SELECT city, email FROM users WHERE city = "c7"u',
    }
    res = {k: dict(explain(q), reads=stats(q)) for k, q in queries.items()}
    res['auto_stages'] = analyze(queries['auto'])
    return res


def index_write():
    for t in ('w_plain', 'w_sync', 'w_async'):
        must('CREATE TABLE %s (id Uint64 NOT NULL, v Utf8, PRIMARY KEY (id))' % t)
    must('ALTER TABLE w_sync ADD INDEX i GLOBAL SYNC ON (v)')
    must('ALTER TABLE w_async ADD INDEX i GLOBAL ASYNC ON (v)')
    time.sleep(5)
    res = {'batch': BATCH}
    for t in ('w_plain', 'w_sync', 'w_async'):
        before = planned()
        for i in range(1, BATCH + 1):
            must('UPSERT INTO %s (id, v) VALUES (%dul, "v%d"u)' % (t, i, i))
        res[t] = planned() - before
    res['reads_plain'] = stats('UPSERT INTO w_plain (id, v) VALUES (1ul, "x"u)')
    res['reads_sync'] = stats('UPSERT INTO w_sync (id, v) VALUES (1ul, "x"u)')
    res['async_serializable'] = sql('SELECT id FROM w_async VIEW i WHERE v = "v7"u')
    rc, out = cli(['table', 'query', 'execute', '--tx-mode', 'stale-ro', '--format', 'json-unicode',
                   '-q', 'SELECT id FROM w_async VIEW i WHERE v = "v7"u'])
    res['async_stale_ro'] = {'status': status(rc, out),
                             'rows': [json.loads(l) for l in out.splitlines() if l.startswith('{')]}
    res['async_auto'] = explain('SELECT id FROM w_async WHERE v = "v7"u')
    return res


def joins():
    must(ORDERS)
    must(FILL_ORDERS)
    queries = {
        'by_key': 'SELECT o.oid, u.email FROM orders AS o JOIN users AS u ON u.id = o.uid '
                  'WHERE o.oid < 92233720368547750ul',
        'by_column': 'SELECT o.oid, u.email FROM orders AS o JOIN users AS u ON u.score = o.amount '
                     'WHERE o.oid < 92233720368547750ul',
    }
    return {k: dict(explain(q), reads=stats(q), matches=len(must(q)['rows'])) for k, q in queries.items()}


def measure():
    compose('down', '-v', check=False)
    compose('up', '-d', 'ydb')
    try:
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся: %r' % LAST)
        return {'restarts': dict(LAST), 'typing': typing(), 'runtime': runtime(), 'implicit': implicit(),
                'plans': plans(), 'index_read': index_read(), 'index_write': index_write(), 'joins': joins()}
    finally:
        compose('down', '-v', check=False)
