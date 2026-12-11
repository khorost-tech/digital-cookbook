"""Пробы статьи 05: топики и CDC. Один узел YDB 26.2.1.14 (compose.yaml в корне стенда).

Клиента нет: таблицы, потоки изменений, читатели и трансфер создаются и читаются через YDB CLI внутри
контейнера узла — теми же командами, что в листингах статьи. Опыты: формат записей changefeed,
связь с транзакциями, читатели и коммит, барьеры и граница полноты, трансфер в колоночную таблицу.
"""
import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # databases/ydb
BASE = ['docker', 'compose', 'exec', '-T', 'ydb', '/ydb', '-e', 'grpc://localhost:2136', '-d', '/local']
SHOWN = 'docker compose exec ydb /ydb -e grpc://localhost:2136 -d /local'
UINT64_MAX = 2 ** 64 - 1
Q = 2 ** 62                                         # ключи i * Q + 1 — по одному в каждой из четырёх партиций
A, B, C, D = (i * Q + 1 for i in range(4))
UPDATES = 20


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


def topic_shown(*args):
    return SHOWN + ' topic ' + ' '.join(args)


def read(path, consumer, commit=True, limit=1000):
    """Чтение топика в json-array: [{partition, offset, record}] — запись changefeed разобрана из body.
    С --limit чтение кончается, когда топик пуст или лимит набран (с --idle-timeout json-array не завершался)."""
    args = ['topic', 'read', path, '--consumer', consumer, '--format', 'json-array', '--commit', '1' if commit else '0',
            '--limit', str(limit)]
    rc, out = cli(args)
    if rc:
        raise RuntimeError('read %s: %s' % (path, out[-600:]))
    i = out.find('[')
    items = json.loads(out[i:out.rindex(']') + 1]) if i >= 0 else []
    return [{'partition': m['partition_id'], 'offset': m['offset'], 'record': json.loads(m['body'])} for m in items]


def describe(path):
    rc, out = cli(['scheme', 'describe', path])
    return {'partitions': int(re.search(r'PartitionsCount: (\d+)', out).group(1)),
            'retention': re.search(r'RetentionPeriod: (\S+)', out).group(1),
            'consumers': len(re.findall(r'^│ (?!ConsumerName)\S', out, re.M))}


def consumer(path, name):
    rc, out = cli(['topic', 'consumer', 'add', path, '--consumer', name])
    if rc:
        raise RuntimeError('consumer %s: %s' % (name, out[-300:]))


TABLE = ('CREATE TABLE %s (id Uint64 NOT NULL, bal Int64, PRIMARY KEY (id)) WITH (UNIFORM_PARTITIONS = 4, '
         'AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)')
FEED = ("ALTER TABLE acc ADD CHANGEFEED f WITH (MODE = 'NEW_AND_OLD_IMAGES', FORMAT = 'JSON', "
        "VIRTUAL_TIMESTAMPS = TRUE, INITIAL_SCAN = TRUE)")
BARRIER_FEED = ("ALTER TABLE bt ADD CHANGEFEED f WITH (MODE = 'UPDATES', FORMAT = 'JSON', "
                "VIRTUAL_TIMESTAMPS = TRUE, RESOLVED_TIMESTAMPS = Interval('PT1S'))")


def records():
    must(TABLE % 'acc')
    must('UPSERT INTO acc (id, bal) VALUES (%dul, 100), (%dul, 100)' % (A, B))
    must(FEED)
    for name in ('c1', 'c2', 'shown', 'proc', 'early'):
        consumer('acc/f', name)
    time.sleep(5)                                   # начальное сканирование идёт в фоне
    must('UPSERT INTO acc (id, bal) VALUES (%dul, 5)' % C)
    must('UPDATE acc SET bal = bal - 10 WHERE id = %dul; UPDATE acc SET bal = bal + 10 WHERE id = %dul;' % (A, B))
    for i in range(1, UPDATES + 1):
        must('UPDATE acc SET bal = %d WHERE id = %dul' % (i, C))
    must('DELETE FROM acc WHERE id = %dul' % C)
    aborted = sql('UPSERT INTO acc (id, bal) VALUES (%dul, 1); SELECT Unwrap(CAST("x" AS Int32)) AS a;' % D)
    time.sleep(5)
    res = {'aborted_status': aborted['status'], 'describe': describe('acc/f')}
    res['c1'] = read('acc/f', 'c1')
    res['c1_again'] = read('acc/f', 'c1')
    res['c2'] = read('acc/f', 'c2', commit=False)
    res['c2_again'] = read('acc/f', 'c2', commit=False)
    args = ('read', 'acc/f', '--consumer', 'shown', '--format', 'newline-delimited', '--limit', '1000')
    rc, out = cli(['topic', *args])
    lines = [l for l in out.splitlines() if l.startswith('{')]
    if rc or len(lines) != len(res['c1']):
        raise RuntimeError('листинг потока: %d строк против %d: %s' % (len(lines), len(res['c1']), out[-300:]))
    res['listing'] = {'cmd': topic_shown(*args), 'lines': lines}
    return res


SINK = ('CREATE TABLE %s (id Uint64 NOT NULL, bal Int64, ts_step Uint64, ts_tx Uint64, deleted Bool, '
        'PRIMARY KEY (id))')
POS = 'CREATE TABLE %s (part Int64 NOT NULL, off Int64, owner Int64, PRIMARY KEY (part))'
NAIVE = 'UPSERT INTO naive SELECT 0ul AS id, COALESCE(MAX(n), 0ul) + 1ul AS n FROM naive'   # «+1 на запись»


def row(table, rec, cond=None):
    """UPSERT строки приёмника по записи changefeed; удаление — надгробие deleted = true, а не строка с NULL.
    С cond строка берётся из pos WHERE cond — запись проходит, только если условие на позицию истинно."""
    key, ts = rec['key'][0], rec['ts']
    bal = 'CAST(NULL AS Int64)' if 'erase' in rec else 'CAST(%d AS Int64)' % rec['newImage']['bal']
    values = '%dul AS id, %s AS bal, %dul AS ts_step, %dul AS ts_tx, %s AS deleted' % (
        key, bal, *ts, 'true' if 'erase' in rec else 'false')
    return 'UPSERT INTO %s SELECT %s%s;' % (table, values, ' FROM pos WHERE ' + cond if cond else '')


def apply_ts(rec, stored):
    """Защита от повторов по метке: запись с меткой не новее сохранённой пропускается. Неверна —
    метки однострочных транзакций повторяются (опыт это показывает)."""
    key, ts = rec['key'][0], tuple(rec['ts'])
    if key in stored and stored[key] >= ts:
        return False
    must(row('sink_ts', rec))
    stored[key] = ts
    return True


def apply(m, owner):
    """Одна транзакция: проверка, что партиция за этим экземпляром и сохранённая позиция меньше смещения,
    строка приёмника и новая позиция. Повтор и запись устаревшего экземпляра не меняют ничего."""
    cond = 'part = %d AND owner = %d AND off < %d' % (m['partition'], owner, m['offset'])
    r = must('SELECT COUNT(*) AS n FROM pos WHERE %s; %s UPDATE pos SET off = %d WHERE %s;'
             % (cond, row('sink', m['record'], cond), m['offset'], cond))
    return r['rows'][0]['n'] == 1


def apply_mem(m, pos):
    """Прежний вариант: позиция сверяется со словарём в памяти, в транзакцию входят только записи."""
    if m['offset'] <= pos.get(m['partition'], -1):
        return False
    must(row('sink_mem', m['record']) + ' UPSERT INTO pos_mem (part, off) VALUES (%d, %d);' % (m['partition'], m['offset']))
    pos[m['partition']] = m['offset']
    return True


def claim(owner):
    """Новый экземпляр забирает партиции: записи прежнего владельца с этого момента отклоняются."""
    must('UPDATE pos SET owner = %d' % owner)


def commit(path, name):
    """Читателю подтверждаются только позиции, уже записанные в pos вместе с результатом."""
    for r in must('SELECT part, off FROM pos WHERE off >= 0')['rows']:
        rc, out = cli(['topic', 'consumer', 'offset', 'commit', path, '--consumer', name,
                       '--partition', str(r['part']), '--offset', str(r['off'] + 1)])
        if rc:
            raise RuntimeError('offset commit: %s' % out[-300:])


def snapshot(sink, pos):
    return {'sink': must('SELECT id, bal, deleted FROM %s ORDER BY id' % sink)['rows'],
            'pos': must('SELECT part, off FROM %s ORDER BY part' % pos)['rows']}


def recovery():
    """Два сбоя обработчика (до подтверждения и посреди повторного применения), подтверждение после
    записи, обратный порядок как контроль потери и поздняя запись старого экземпляра."""
    for t in ('sink', 'sink_ts', 'sink_early', 'sink_mem'):
        must(SINK % t)
    must(POS % 'pos')
    must(POS % 'pos_mem')
    must('UPSERT INTO pos (part, off, owner) VALUES (0, -1, 0), (1, -1, 0), (2, -1, 0), (3, -1, 0)')
    must('CREATE TABLE naive (id Uint64 NOT NULL, n Uint64, PRIMARY KEY (id))')
    claim(1)
    crashed = read('acc/f', 'proc', commit=False)
    n = len(crashed)
    half = crashed[:n // 2]
    old_pos, stored = {}, {}
    for m in half:                                  # первый экземпляр: половина записей, сбой до подтверждения
        apply(m, 1)
        old_pos[m['partition']] = m['offset']
        apply_ts(m['record'], stored)
        must(NAIVE)
    claim(2)
    replay = read('acc/f', 'proc', commit=False)
    part = replay[:n * 3 // 4]
    applied2 = 0
    for m in part:                                  # второй: повторное чтение, сбой на трёх четвертях
        applied2 += apply(m, 2)
        must(NAIVE)
    claim(3)
    final = read('acc/f', 'proc', commit=False)
    stored = {r['id']: (r['ts_step'], r['ts_tx']) for r in must('SELECT id, ts_step, ts_tx FROM sink_ts')['rows']}
    applied3 = 0
    for m in final:                                 # третий: применяет оставшееся, затем подтверждает
        applied3 += apply(m, 3)
        apply_ts(m['record'], stored)
        must(NAIVE)
    commit('acc/f', 'proc')
    after_commit = read('acc/f', 'proc', commit=False)
    early = read('acc/f', 'early', commit=True)     # обратный порядок: подтвердил, применил половину, упал
    for m in early[:len(early) // 2]:
        must(row('sink_early', m['record']))
    early_again = read('acc/f', 'early', commit=True)
    res = {'first': n, 'applied_before_crash': len(half), 'replayed': len(replay), 'second_processed': len(part),
           'second_applied': applied2, 'third_read': len(final), 'third_applied': applied3,
           'after_commit': len(after_commit), 'early': len(early), 'early_again': len(early_again),
           'records': [m['record'] for m in final],
           'source': must('SELECT id, bal FROM acc ORDER BY id')['rows'],
           'sink': must('SELECT id, bal, deleted FROM sink ORDER BY id')['rows'],
           'sink_ts': must('SELECT id, bal, deleted FROM sink_ts ORDER BY id')['rows'],
           'sink_early': must('SELECT id, bal, deleted FROM sink_early ORDER BY id')['rows'],
           'naive': must('SELECT n FROM naive WHERE id = 0ul')['rows'][0]['n'], 'deleted_key': C}
    res['ownership'] = stale(crashed, len(half), old_pos)
    return res


def stale(crashed, done, old_pos):
    """Первый экземпляр не умер, а завис; после смены владельца он пишет позднее сообщение —
    обновление ключа C, который в источнике уже удалён."""
    late = next((m for m in crashed[done:] if m['record']['key'] == [C] and 'newImage' in m['record']), None)
    if late is None:
        raise RuntimeError('нет позднего обновления ключа C после половины')
    must('UPSERT INTO sink_mem SELECT * FROM sink')
    must('UPSERT INTO pos_mem SELECT part, off, owner FROM pos')
    tx_before = snapshot('sink', 'pos')
    mem_before = snapshot('sink_mem', 'pos_mem')
    res = {'late': {'partition': late['partition'], 'offset': late['offset'], 'bal': late['record']['newImage']['bal']},
           'tx_applied': apply(late, 1), 'mem_applied': apply_mem(late, dict(old_pos))}
    res.update({'tx_before': tx_before, 'tx_after': snapshot('sink', 'pos'),
                'mem_before': mem_before, 'mem_after': snapshot('sink_mem', 'pos_mem'), 'key': C})
    return res


def barriers():
    must(TABLE % 'bt')
    must(BARRIER_FEED)
    consumer('bt/f', 'c')
    writes = [(k * Q + 1 + j) for j in range(2) for k in range(4)]
    for i, key in enumerate(writes):
        must('UPSERT INTO bt (id, bal) VALUES (%dul, %d)' % (key, i))
    time.sleep(3)
    return {'writes': len(writes), 'messages': read('bt/f', 'c', commit=False, limit=120)}


LAMBDA_NAIVE = """$naive = ($msg) -> {
    $j = Yson::ParseJson($msg._data);
    return [<| id: Unwrap(Yson::ConvertToUint64($j.key[0])), bal: Yson::ConvertToInt64($j.newImage.bal) |>];
};"""
LAMBDA_FLAGGED = """$flagged = ($msg) -> {
    $j = Yson::ParseJson($msg._data);
    return [<| id: Unwrap(Yson::ConvertToUint64($j.key[0])), bal: Yson::ConvertToInt64($j.newImage.bal),
               deleted: Yson::Contains($j, "erase") |>];
};"""


def wait_rows(q, want, timeout=180):
    start = time.time()
    while True:
        rows = must(q)['rows']
        if want(rows) or time.time() - start > timeout:
            return rows, round(time.time() - start)
        time.sleep(3)


def transfer():
    must(TABLE % 'src')
    must("ALTER TABLE src ADD CHANGEFEED f WITH (MODE = 'NEW_IMAGE', FORMAT = 'JSON')")
    must('CREATE TABLE dst (id Uint64 NOT NULL, bal Int64, PRIMARY KEY (id)) PARTITION BY HASH(id) WITH (STORE = COLUMN)')
    must('CREATE TABLE dst2 (id Uint64 NOT NULL, bal Int64, deleted Bool, PRIMARY KEY (id)) PARTITION BY HASH(id) '
         'WITH (STORE = COLUMN)')
    before = describe('src/f')['consumers']
    must(LAMBDA_NAIVE + '\nCREATE TRANSFER tr FROM `src/f` TO dst USING $naive WITH (FLUSH_INTERVAL = Interval("PT1S"));')
    must(LAMBDA_FLAGGED + '\nCREATE TRANSFER tr2 FROM `src/f` TO dst2 USING $flagged WITH (FLUSH_INTERVAL = Interval("PT1S"));')
    res = {'consumers': [before, describe('src/f')['consumers']]}
    keys = [k * Q + 1 + j for j in range(5) for k in range(4)]
    for i, key in enumerate(keys):
        must('UPSERT INTO src (id, bal) VALUES (%dul, %d)' % (key, i * 10))
    full = lambda rows: rows[0]['n'] == len(keys)
    _, w1 = wait_rows('SELECT COUNT(*) AS n FROM dst', full)
    _, w2 = wait_rows('SELECT COUNT(*) AS n FROM dst2', full)
    res['src'] = must('SELECT id, bal FROM src ORDER BY id')['rows']
    res['dst'] = must('SELECT id, bal FROM dst ORDER BY id')['rows']
    must('DELETE FROM src WHERE id = %dul' % keys[0])
    gone, w3 = wait_rows('SELECT id, bal, deleted FROM dst2 WHERE id = %dul' % keys[0], lambda r: r and r[0]['deleted'])
    res['deleted_key'] = keys[0]
    res['dst_after_delete'] = wait_rows('SELECT id, bal FROM dst WHERE id = %dul' % keys[0],
                                        lambda r: r and r[0]['bal'] is None)[0]
    res['dst2_after_delete'] = gone
    res['src_count'] = must('SELECT COUNT(*) AS n FROM src')['rows'][0]['n']
    res['waited~'] = [w1, w2, w3]
    return res


LAMBDA_SKIP = """$rows = ($msg) -> {
    $j = Yson::ParseJson($msg._data);
    return IF(Yson::Contains($j, "resolved"), [],
              [<| id: Unwrap(Yson::ConvertToUint64($j.key[0])), bal: Yson::ConvertToInt64($j.newImage.bal) |>]);
};"""


def committed(path, name):
    """Подтверждённая позиция читателя по партициям — из topic consumer describe --partition-stats."""
    rc, out = cli(['topic', 'consumer', 'describe', path, '--consumer', name, '--partition-stats'])
    lines = out.splitlines()
    cols = [c.strip() for c in next(l for l in lines if 'Committed offset' in l).split('│')]
    i = cols.index('Committed offset')
    return {int(c[1]): int(c[i]) for c in ([x.strip() for x in l.split('│')] for l in lines if re.match(r'^│ \d', l))}


def boundary(msgs, below=None):
    """Минимум по партициям последнего барьера. С below — в каждой партиции только барьеры до первого изменения,
    которое читатель ещё не подтвердил: партицию без изменений трансфер не подтверждает, но и ждать в ней нечего."""
    last, open_ = {}, set()
    for m in sorted(msgs, key=lambda m: (m['partition'], m['offset'])):
        p = m['partition']
        if 'resolved' not in m['record']:
            if below is not None and m['offset'] >= below.get(p, 0):
                open_.add(p)
        elif p not in open_:
            last[p] = tuple(m['record']['resolved'])
    return list(min(last.values())) if len(last) == 4 else None


def state(name):
    msgs = read('cs/f', 'watch', commit=False, limit=5000)
    pos = committed('cs/f', name)
    data = [m for m in msgs if 'resolved' not in m['record']]
    return {'data': [{'partition': m['partition'], 'offset': m['offset'], 'ts': m['record']['ts'],
                      'id': m['record']['key'][0]} for m in data],
            'stream_boundary': boundary(msgs), 'transfer_boundary': boundary(msgs, pos), 'committed': pos,
            'rows': [r['id'] for r in must('SELECT id FROM cd ORDER BY id')['rows']]}


def completeness():
    """Граница полноты потока (барьеры у отдельного читателя) против границы приёмника (барьеры ниже
    подтверждённой позиции читателя трансфера): трансфер на паузе, записи, затем возобновление."""
    must(TABLE % 'cs')
    must("ALTER TABLE cs ADD CHANGEFEED f WITH (MODE = 'NEW_IMAGE', FORMAT = 'JSON', "
         "VIRTUAL_TIMESTAMPS = TRUE, RESOLVED_TIMESTAMPS = Interval('PT1S'))")
    must('CREATE TABLE cd (id Uint64 NOT NULL, bal Int64, PRIMARY KEY (id)) PARTITION BY HASH(id) WITH (STORE = COLUMN)')
    must(LAMBDA_SKIP + '\nCREATE TRANSFER tc FROM `cs/f` TO cd USING $rows WITH (FLUSH_INTERVAL = Interval("PT1S"));')
    rc, out = cli(['scheme', 'describe', 'cs/f'])
    names = re.findall(r'^│ (?!ConsumerName)(\S+)', out, re.M)
    if len(names) != 1:
        raise RuntimeError('читатель трансфера: %r' % names)
    consumer('cs/f', 'watch')
    must('ALTER TRANSFER tc SET (STATE = "PAUSED")')
    keys = [k * Q + 1 + j for j in range(2) for k in range(4)]
    for i, key in enumerate(keys):
        must('UPSERT INTO cs (id, bal) VALUES (%dul, %d)' % (key, i))
    time.sleep(5)
    paused = state(names[0])
    must('ALTER TRANSFER tc SET (STATE = "ACTIVE")')
    start = time.time()
    while True:
        resumed = state(names[0])
        b = resumed['transfer_boundary']
        if (b and len(resumed['data']) == len(keys) and all(d['ts'] < b for d in resumed['data'])) \
                or time.time() - start > 300:
            break
        time.sleep(5)
    return {'keys': keys, 'paused': paused, 'resumed': resumed, 'waited~': round(time.time() - start)}


def limits():
    must('CREATE TABLE ce (id Uint64 NOT NULL, v Int64, PRIMARY KEY (id)) PARTITION BY HASH(id) WITH (STORE = COLUMN)')
    return {'column_feed': sql("ALTER TABLE ce ADD CHANGEFEED f WITH (MODE = 'UPDATES', FORMAT = 'JSON')")}


def measure():
    compose('down', '-v', check=False)
    compose('up', '-d', 'ydb')
    try:
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся: %r' % LAST)
        return {'restarts': dict(LAST), 'records': records(), 'recovery': recovery(), 'barriers': barriers(),
                'transfer': transfer(), 'completeness': completeness(), 'limits': limits()}
    finally:
        compose('down', '-v', check=False)
