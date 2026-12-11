"""Пробы статьи 06, одноузловая часть: PostgreSQL-совместимый вход YDB 26.2.1.14 против PostgreSQL 16.

Узлы — compose.yaml этого каталога: ydbpg (YDB с pgwire) и pg (PostgreSQL 16, он же клиент psql).
Каждый запрос сначала выполняется на PostgreSQL — эталон: там он обязан пройти, — затем на YDB.
Опыты: включение PG-синтаксиса, матрица типовых конструкций, конструкции, которые YDB принимает, но
выполняет иначе, и перенос базы штатным путём pg_dump → ydb tools pg-convert → psql.
"""
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]           # databases/ydb/06-operations
YDB = ['-h', 'ydbpg', '-U', 'stand', '-d', 'local']
PG = ['-h', 'localhost', '-U', 'postgres']
SHOWN = 'docker compose exec pg psql -X -q -A -t -h ydbpg -U stand -d local'   # те же флаги, что у psql()
FLAGS_NO_PG = 'enable_temp_tables,enable_table_pg_types'


def compose(*args, env=None, check=True, timeout=600):
    import os
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout, env=dict(os.environ, **(env or {})))


def psql(target, script=None, file=None, db=None, timeout=300):
    """psql в контейнере pg: target — YDB или PG; скрипт на stdin или файл из stand/sql (/sql в контейнере)."""
    args = ['docker', 'compose', 'exec', '-T', 'pg', 'psql', '-X', '-q', '-A', '-t', *target]
    if db:
        args += ['-d', db]
    if file:
        args += ['-f', '/sql/' + file]
    p = subprocess.run(args, cwd=ROOT, input=script if script is not None else '', capture_output=True, text=True,
                       timeout=timeout)
    return {'rc': p.returncode, 'out': [l for l in p.stdout.splitlines() if l.strip()],
            'err': [l.strip() for l in p.stderr.splitlines() if l.strip()]}


def errors(r):
    """Строки ошибок и предупреждений без обёрток YQL («Type annotation», «At function» …)."""
    wrap = ('Type annotation', 'Pre type annotation', 'At function', 'At tuple', 'At lambda', 'Query invalidated')
    return [re.sub(r'^<main>(:\d+:\d+)?: ', '', l) for l in r['err']
            if ('Error:' in l or 'ERROR:' in l or 'Fatal:' in l or 'WARNING:' in l or 'Warning:' in l
                or 'server closed' in l) and not any(w in l for w in wrap)]


def healthy(container, timeout=900):
    deadline = time.time() + timeout
    while time.time() < deadline:
        p = subprocess.run(['docker', 'inspect', '-f', '{{.State.Health.Status}}', container],
                           capture_output=True, text=True)
        if p.stdout.strip() == 'healthy':
            return True
        time.sleep(3)
    return False


def up(flags=None):
    """Свежий узел YDB (диски в памяти) и PostgreSQL; готов, когда pgwire отвечает на SELECT 1
    (под эмуляцией узел изредка зависает на раннем запросе — тогда перезапуск)."""
    env = {'PG_FLAGS': flags} if flags else {}
    compose('up', '-d', '--force-recreate', 'ydbpg', 'pg', env=env)
    for attempt in range(3):
        if not healthy('ydb06-ydbpg-1'):
            raise RuntimeError('узел YDB не поднялся')
        time.sleep(10)
        for _ in range(20):
            try:
                r = psql(YDB, 'SELECT 1;', timeout=60)
            except subprocess.TimeoutExpired:
                break
            if r['rc'] == 0 or any('PG syntax is disabled' in l for l in r['err']):
                compose('exec', '-T', 'pg', 'sh', '-c', 'mkdir -p /tmp/sync && rm -f /tmp/sync/*')
                return attempt
            time.sleep(5)
        compose('restart', 'ydbpg', env=env)
    raise RuntimeError('pgwire не ответил')


def connect():
    """Без enable_pg_syntax pgwire пускает, но запрос отвергает; с флагом — версия PostgreSQL в ответе."""
    up(FLAGS_NO_PG)
    off = psql(YDB, 'SELECT 1;')
    restarts = up()
    on = psql(YDB, 'SELECT 1 AS one;\nSHOW server_version;')
    ref = psql(PG, 'SHOW server_version;')
    return {'without_flag': {'rc': off['rc'], 'errors': errors(off)}, 'with_flag': on, 'pg_version': ref['out'],
            'restarts~': restarts}


# Типовые конструкции приложения на PostgreSQL. Каждая — отдельный вызов psql с ON_ERROR_STOP;
# состояние накапливается (people, purchases), как в приложении.
CASES = [
    ('create_no_pk', ["CREATE TABLE t0 (a int)"]),
    ('create_serial_pk', ["CREATE TABLE people (id serial PRIMARY KEY, name text NOT NULL, age int, born date DEFAULT CURRENT_DATE)"]),
    ('insert_multi', ["INSERT INTO people (name, age) VALUES ('ann', 30), ('bob', 40), ('cid', 40)"]),
    ('insert_returning', ["INSERT INTO people (name, age) VALUES ('dan', 25) RETURNING id"]),
    ('on_conflict', ["INSERT INTO people (id, name, age) VALUES (1, 'ann', 31) ON CONFLICT (id) DO UPDATE SET age = excluded.age"]),
    ('update_delete', ["UPDATE people SET age = age + 1 WHERE name = 'bob'", "DELETE FROM people WHERE name = 'dan'"]),
    ('cte_window', ["WITH x AS (SELECT name, age FROM people) SELECT name, rank() OVER (ORDER BY age DESC) AS r FROM x ORDER BY r, name"]),
    ('join_group', ["CREATE TABLE purchases (id int PRIMARY KEY, person int, amount numeric)",
                    "INSERT INTO purchases VALUES (1, 1, 10.5), (2, 1, 2), (3, 2, 7)",
                    "SELECT p.name, sum(o.amount) AS s FROM people p JOIN purchases o ON o.person = p.id "
                    "GROUP BY p.name HAVING sum(o.amount) > 5 ORDER BY p.name"]),
    ('jsonb', ["SELECT ('{\"a\": {\"b\": 2}}'::jsonb -> 'a' ->> 'b') AS v"]),
    ('generate_series', ["SELECT count(*) FROM generate_series(1, 10)"]),
    ('create_index', ["CREATE INDEX people_name ON people (name)"]),
    ('catalog_query', ["SELECT relname FROM pg_catalog.pg_class WHERE relkind = 'r' AND relname = 'people'"]),
    # расширенный протокол (Parse/Bind/Execute): безымянный оператор psql \bind; так работают и драйверы, но у них свои режимы
    ('extended_protocol', ["SELECT name FROM people WHERE id = $1 \\bind 1 \\g"]),
    ('foreign_key', ["CREATE TABLE child (id int PRIMARY KEY, pid int REFERENCES people(id))"]),
    ('unique_check', ["CREATE TABLE u (id int PRIMARY KEY, email text UNIQUE, n int CHECK (n > 0))"]),
    ('alter_add_column', ["ALTER TABLE people ADD COLUMN email text"]),
    ('sequence', ["CREATE SEQUENCE s1", "SELECT nextval('s1') AS v"]),
    ('view', ["CREATE VIEW adults AS SELECT name FROM people WHERE age >= 18", "SELECT count(*) FROM adults"]),
    ('temp_table', ["CREATE TEMP TABLE tmp (id int PRIMARY KEY)"]),
    ('truncate', ["TRUNCATE purchases"]),
    ('prepared', ["PREPARE q (int) AS SELECT name FROM people WHERE id = $1", "EXECUTE q(1)"]),
    ('sql_function', ["CREATE FUNCTION two() RETURNS int AS 'SELECT 2' LANGUAGE sql"]),
    ('plpgsql_trigger', ["CREATE FUNCTION trg() RETURNS trigger AS $$ BEGIN RETURN NEW; END $$ LANGUAGE plpgsql",
                         "CREATE TRIGGER t BEFORE INSERT ON people FOR EACH ROW EXECUTE FUNCTION trg()"]),
    ('listen_notify', ["LISTEN ch", "NOTIFY ch, 'x'"]),
    ('copy_stdin', ["COPY people (name, age) FROM STDIN"]),
]
COPY_DATA = 'zed\t33\n\\.\n'


def run_case(target, stmts, name, db=None):
    script = '\\set ON_ERROR_STOP 1\n' + ''.join(s + ('\n' if '\\bind' in s else ';\n') for s in stmts) \
        + (COPY_DATA if name == 'copy_stdin' else '')
    r = psql(target, script, db=db, timeout=180)
    return {'ok': r['rc'] == 0, 'out': r['out'], 'errors': errors(r)}


def matrix():
    psql(PG, 'DROP DATABASE IF EXISTS app;\nCREATE DATABASE app;')
    res = {}
    for name, stmts in CASES:
        res[name] = {'pg': run_case(PG, stmts, name, db='app'), 'ydb': run_case(YDB, stmts, name)}
    return res


def pair(target, a, b, db=None, timeout=180):
    """Два сеанса psql одновременно; порядок шагов задают файлы-флажки в /tmp/sync контейнера pg."""
    compose('exec', '-T', 'pg', 'sh', '-c', 'mkdir -p /tmp/sync && rm -f /tmp/sync/*')
    base = ['docker', 'compose', 'exec', '-T', 'pg', 'psql', '-X', '-q', '-A', '-t', *target] + (['-d', db] if db else [])
    pa = subprocess.Popen(base + ['-f', '/sql/' + a], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)
    pb = subprocess.Popen(base + ['-f', '/sql/' + b], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)
    out = {}
    for name, p in (('a', pa), ('b', pb)):
        try:
            o, e = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill()
            o, e = p.communicate()
        r = {'rc': p.returncode, 'out': [l for l in o.splitlines() if l.strip()],
             'err': [l.strip() for l in e.splitlines() if l.strip()]}
        out[name] = {'out': r['out'], 'errors': errors(r)}
    return out


def balance(target, db=None):
    return psql(target, 'SELECT bal FROM acc WHERE id = 1;', db=db)['out']


def semantics():
    """Конструкции, которые YDB принимает, но выполняет не так, как PostgreSQL."""
    psql(PG, 'DROP DATABASE IF EXISTS sem;\nCREATE DATABASE sem;')
    res = {}
    for side, target, db in (('pg', PG, 'sem'), ('ydb', YDB, None)):
        psql(target, file='setup.sql', db=db)
        s = {}
        r = psql(target, file='savepoint.sql', db=db)
        s['savepoint'] = {'out': r['out'], 'errors': errors(r)}
        for case in ('lost_update', 'for_update'):
            psql(target, file='reset.sql', db=db)
            s[case] = pair(target, case + '_a.sql', case + '_b.sql', db=db)
            s[case]['final'] = balance(target, db)
        s['advisory'] = pair(target, 'advisory_a.sql', 'advisory_b.sql', db=db)
        r = psql(target, file='concat.sql', db=db)
        s['concat'] = {'out': r['out'], 'errors': errors(r)}
        res[side] = s
    r = psql(YDB, file='savepoint.sql')
    res['listing'] = {'cmd': SHOWN + ' -f /sql/savepoint.sql', 'lines': r['out'] + r['err']}
    return res


def migration():
    """Штатный путь из документации: pg_dump --inserts → ydb tools pg-convert → psql в YDB."""
    psql(PG, 'DROP DATABASE IF EXISTS shop;\nCREATE DATABASE shop;')
    psql(PG, file='shop.sql', db='shop')
    dump = subprocess.run(['docker', 'compose', 'exec', '-T', 'pg', 'pg_dump', '-U', 'postgres', '--inserts',
                           '--column-inserts', '--rows-per-insert=100', '--encoding=utf_8', 'shop'],
                          cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL, check=True).stdout
    (ROOT / 'out').mkdir(exist_ok=True)
    (ROOT / 'out/dump.sql').write_text(dump)
    compose('cp', 'out/dump.sql', 'ydbpg:/tmp/dump.sql')
    convert = lambda *a: subprocess.run(['docker', 'compose', 'exec', '-T', 'ydbpg', '/ydb', 'tools', 'pg-convert',
                                         '-i', '/tmp/dump.sql', *a], cwd=ROOT, capture_output=True, text=True,
                                        stdin=subprocess.DEVNULL)
    strict, loose = convert(), convert('--ignore-unsupported')
    converted = loose.stdout
    load = psql(YDB, converted, timeout=900)
    count = lambda target, t, db=None: psql(target, 'SELECT count(*) FROM %s;' % t, db=db)
    tables = {t: {'pg': count(PG, t, 'shop')['out'], 'ydb': count(YDB, t)['out']} for t in ('customers', 'orders', 'audit')}
    dup = psql(YDB, "INSERT INTO customers (id, name, email) VALUES (51, 'dup', 'c1@example.com');")
    dup_pg = psql(PG, "INSERT INTO customers (id, name, email) VALUES (51, 'dup', 'c1@example.com');", db='shop')
    noid = psql(YDB, "INSERT INTO customers (name) VALUES ('new');")
    noid_pg = psql(PG, "INSERT INTO customers (name) VALUES ('new');", db='shop')
    load_errors = errors(load)
    return {'strict': {'rc': strict.returncode, 'stderr': [l for l in strict.stderr.splitlines() if l.strip()]},
            'loose_rc': loose.returncode,
            'commented': [l for l in loose.stderr.splitlines() if l.startswith('-- ')],
            'stub_column': '__ydb_stub_id' in converted,
            'load_errors': sorted(set(load_errors)), 'tables': tables,
            'duplicate_email': {'ydb': {'ok': dup['rc'] == 0 and not dup['err'], 'errors': errors(dup)},
                                'pg': {'ok': dup_pg['rc'] == 0 and not dup_pg['err'], 'errors': errors(dup_pg)}},
            'insert_without_id': {'ydb': {'ok': noid['rc'] == 0 and not noid['err'], 'errors': errors(noid)},
                                  'pg': {'ok': noid_pg['rc'] == 0 and not noid_pg['err'], 'errors': errors(noid_pg)}}}


def measure():
    compose('down', '-v', check=False)
    try:
        res = {'connect': connect()}
        res['matrix'] = matrix()
        res['semantics'] = semantics()
        res['migration'] = migration()
        return res
    finally:
        compose('down', '-v', check=False)
