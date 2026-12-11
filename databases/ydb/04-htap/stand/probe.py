"""Пробы статьи 04: row- и column-таблицы. Один узел YDB 26.2.1.14 (compose.yaml в корне стенда).

Клиента нет: все запросы идут через YDB CLI внутри контейнера узла — теми же командами, что в
листингах статьи. Одни и те же 200 000 строк пишутся в row-таблицу ev_row и column-таблицу ev_col;
дальше — одна аналитика на обеих (план, статистика чтения), размер хранения по колонкам, цена
однострочной и пакетной записи в колоночную таблицу и границы HTAP в 26.2.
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
ROWS = 200000
FILL = 50000                                        # строк в одном пакете заполнения
BATCH = 30                                          # однострочных записей в опыте с порциями
SHARDS = 4


def compose(*args, check=True, timeout=None):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout)


def clean(text):
    return re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)


def cli(args, timeout=300):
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
    """План: операторы, читаемые колонки и сам листинг (вывод --explain построчно) с командой."""
    rc, out = cli(['sql', '--explain', '-s', q])
    if rc:
        raise RuntimeError('explain %s: %s' % (q[:60], out[-600:]))
    lines = [l.rstrip() for l in out.splitlines() if l.strip()]
    ops = re.findall(r'(TablePointLookup|TableRangeScan|TableFullScan|HashShuffle|Pushdown: True|Filter)', out)
    cols = re.findall(r'ReadColumns: \[((?:"[^"]*",?)*)\]', out)
    read = sorted({c.split(' ')[0] for c in re.findall(r'"([^"]*)"', ','.join(cols))})
    return {'ops': ops, 'columns': read, 'cmd': shown(q, '--explain'), 'lines': lines}


def pretty(q):
    """Вывод запроса таблицей CLI — для листинга статьи, с командой."""
    rc, out = cli(['sql', '-s', q])
    if rc:
        raise RuntimeError('%s: %s' % (q[:60], out[-600:]))
    return {'cmd': shown(q), 'lines': [l.rstrip() for l in out.splitlines() if l.strip()]}


def stats(q):
    """Чтение по таблицам из --stats basic: {таблица: [строк, партиций]}. Время в статистике не берётся."""
    rc, out = cli(['sql', '-s', q, '--stats', 'basic'])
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
        elif line.startswith('rows:') and name and path[-1:] == ['reads']:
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


COLUMNS = 'id Uint64 NOT NULL, ts Timestamp NOT NULL, user Uint64, kind Utf8, amount Int64, payload Utf8, PRIMARY KEY (id)'
EV_ROW = ('CREATE TABLE ev_row (%s) WITH (UNIFORM_PARTITIONS = 4, AUTO_PARTITIONING_BY_SIZE = DISABLED, '
          'AUTO_PARTITIONING_BY_LOAD = DISABLED)' % COLUMNS)
EV_COL = ('CREATE TABLE ev_col (%s) PARTITION BY HASH(id) WITH (STORE = COLUMN, '
          'AUTO_PARTITIONING_MIN_PARTITIONS_COUNT = 4)' % COLUMNS)
STEP = 92233720368547                               # ключи i * STEP — по всему Uint64
FILL_ROWS = ('$rows = ListMap(ListFromRange(%dul, %dul), ($i) -> (<|id: $i * ' + str(STEP) + 'ul, '
             'ts: Unwrap(CAST((1767225600ul + $i) * 1000000ul AS Timestamp)), user: $i %% 1000ul, '
             'kind: "k"u || CAST($i %% 5ul AS Utf8), amount: Unwrap(CAST($i %% 997ul AS Int64)), '
             'payload: "payload-"u || CAST($i AS Utf8) || "-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"u|>)); '
             'UPSERT INTO %s SELECT * FROM AS_TABLE($rows);')
ANALYTICS = {
    'group': 'SELECT kind, SUM(amount) AS s, COUNT(*) AS n FROM %s GROUP BY kind ORDER BY kind',
    'filter': 'SELECT kind, SUM(amount) AS s, COUNT(*) AS n FROM %s WHERE user = 7ul GROUP BY kind ORDER BY kind',
    'point': 'SELECT * FROM %s WHERE id = ' + str(STEP) + 'ul',
}


def fill():
    for table, ddl in (('ev_row', EV_ROW), ('ev_col', EV_COL)):
        must(ddl)
        for b in range(0, ROWS, FILL):
            must(FILL_ROWS % (b, b + FILL, table))


def portions(table):
    """Активные порции колоночной таблицы и строки в них."""
    r = must('SELECT COUNT(*) AS n, SUM(Rows) AS rows FROM `%s/.sys/primary_index_portion_stats` '
             'WHERE Activity = 1' % table)['rows'][0]
    return r['n'], r['rows'] or 0


def settle(table, limit, timeout=600):
    """Ждать, пока компакция сведёт активные порции к limit; вернуть (порций, секунд~)."""
    start = time.time()
    while True:
        n, _ = portions(table)
        if n <= limit or time.time() - start > timeout:
            return n, round(time.time() - start)
        time.sleep(15)


COLUMN_SIZES = ('SELECT EntityName, SUM(BlobRangeSize) AS blob, SUM(RawBytes) AS raw, SUM(Rows) AS rows '
                'FROM `ev_col/.sys/primary_index_stats` WHERE Activity = 1 AND EntityType = "COL" '
                'GROUP BY EntityName ORDER BY EntityName')
ROW_SIZE = ('SELECT SUM(DataSize) AS bytes, SUM(RowCount) AS rows FROM `.sys/partition_stats` '
            'WHERE Path = "/local/ev_row"')


def row_size(timeout=600):
    """partition_stats обновляется с задержкой: ждать, пока размер не устоится на двух опросах подряд."""
    start, last = time.time(), None
    while True:
        cur = must(ROW_SIZE)['rows'][0]
        if cur == last and cur['rows'] == ROWS or time.time() - start > timeout:
            return cur
        last = cur
        time.sleep(30)


CHUNKS = ('SELECT TabletId, PortionId, EntityName, ChunkIdx, BlobId, BlobRangeOffset, BlobRangeSize, Rows '
          'FROM `ev_col/.sys/primary_index_stats` WHERE Activity = 1 ORDER BY TabletId, PortionId, BlobRangeOffset')
FIRST_PORTION = ('SELECT EntityName, ChunkIdx, BlobRangeOffset, BlobRangeSize, Rows FROM `ev_col/.sys/primary_index_stats` '
                 'WHERE Activity = 1 ORDER BY TabletId, PortionId, BlobRangeOffset LIMIT 8')


def layout():
    n, waited = settle('ev_col', SHARDS)
    row = row_size()
    return {'portions': n, 'waited~': waited, 'columns': must(COLUMN_SIZES)['rows'], 'row': row,
            'chunks': must(CHUNKS)['rows'],
            'listings': [pretty(COLUMN_SIZES), pretty(ROW_SIZE), pretty(FIRST_PORTION)]}


def plans():
    return {k: {t: dict(explain(q % t), reads=stats(q % t)) for t in ('ev_row', 'ev_col')}
            for k, q in ANALYTICS.items()}


def results():
    return {k: {t: must(q % t)['rows'] for t in ('ev_row', 'ev_col')} for k, q in ANALYTICS.items()}


W_COL = ('CREATE TABLE %s (id Uint64 NOT NULL, v Int64, PRIMARY KEY (id)) PARTITION BY HASH(id) '
         'WITH (STORE = COLUMN, AUTO_PARTITIONING_MIN_PARTITIONS_COUNT = 4)')


def inserted(table):
    """Порции, созданные записью (Kind = INSERTED): {(таблетка, порция): строк}. Неактивные порции из
    представления исчезают, поэтому собирать их нужно опросом сразу после записи."""
    rows = must('SELECT TabletId, PortionId, Rows FROM `%s/.sys/primary_index_portion_stats` '
                'WHERE Kind = "INSERTED"' % table)['rows']
    return {(r['TabletId'], r['PortionId']): r['Rows'] for r in rows}


def writes():
    """Однострочные записи и пакет — в разные свежие таблицы: порции пакета не смешиваются с порциями
    однострочных записей и с результатами их компакции."""
    must(W_COL % 'w_single')
    must(W_COL % 'w_batch')
    must('CREATE TABLE w_row (id Uint64 NOT NULL, v Int64, PRIMARY KEY (id))')
    time.sleep(5)
    res = {'batch': BATCH, 'shards': SHARDS}
    before = planned()
    for i in range(BATCH):
        must('UPSERT INTO w_row (id, v) VALUES (%dul, 1)' % i)
    res['row_single_planned'] = planned() - before
    seen = {}
    before = planned()
    for i in range(BATCH):
        must('UPSERT INTO w_single (id, v) VALUES (%dul, 1)' % i)
        seen.update(inserted('w_single'))
    res['col_single_planned'] = planned() - before
    res['single_inserted'] = sorted(seen.values())
    res['single_active'] = portions('w_single')
    before = planned()
    must('$r = ListMap(ListFromRange(0ul, %dul), ($i) -> (<|id: $i, v: 1l|>)); '
         'UPSERT INTO w_batch SELECT * FROM AS_TABLE($r);' % BATCH)
    res['col_batch_planned'] = planned() - before
    res['batch_inserted'] = [[t, pid, n] for (t, pid), n in sorted(inserted('w_batch').items())]
    n, waited = settle('w_single', SHARDS, timeout=300)
    res['single_settled'] = portions('w_single')
    res['settle_seconds~'] = waited
    return res


def htap_limits():
    res = {
        'mixed_write': sql('UPSERT INTO ev_row (id, ts) VALUES (1ul, CurrentUtcTimestamp()); '
                           'UPSERT INTO ev_col (id, ts) VALUES (1ul, CurrentUtcTimestamp());'),
        'insert_select': sql('INSERT INTO ev_col SELECT * FROM ev_row WHERE id = 5ul'),
        'mixed_read': sql('SELECT COUNT(*) AS n FROM ev_row AS r JOIN ev_col AS c ON r.id = c.id WHERE r.user = 7ul'),
        'global_index': sql('ALTER TABLE ev_col ADD INDEX g GLOBAL SYNC ON (user)'),
        'bloom_index': sql('ALTER TABLE ev_col ADD INDEX b LOCAL USING bloom_filter ON (user)'),
    }
    rc, out = cli(['table', 'query', 'execute', '--tx-mode', 'stale-ro', '-q', 'SELECT COUNT(*) AS n FROM ev_col'])
    res['stale_ro'] = {'status': status(rc, out), 'out': out}
    return res


def measure():
    compose('down', '-v', check=False)
    compose('up', '-d', 'ydb')
    try:
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся: %r' % LAST)
        fill()
        res = {'restarts': dict(LAST), 'plans': plans(), 'results': results()}
        res['layout'] = layout()
        res['writes'] = writes()
        res['htap_limits'] = htap_limits()
        return res
    finally:
        compose('down', '-v', check=False)
