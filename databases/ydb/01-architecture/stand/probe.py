"""Одноузловые пробы статьи 01: таблетки, перезапуск, автоделение по размеру, хранилище.

Узел — compose.yaml в корне стенда (local-ydb 26.2.1.14). Запросы — через CLI ydb внутри контейнера,
вывод json-unicode: одна строка JSON на строку результата.
"""
import csv
import io
import json
import os
import random
import string
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # databases/ydb
ROWS = 16000                                         # строк по ~1 КБ — около 16 МБ
SPLIT_MB = 1                                         # порог деления партиции


def compose(*args, check=True):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True, stdin=subprocess.DEVNULL)


def ydb(*args, check=True, timeout=120):
    """CLI ydb внутри контейнера. Таймаут обязателен: сразу после перезапуска узла запрос может не вернуться."""
    try:
        p = subprocess.run(['docker', 'compose', 'exec', '-T', 'ydb', '/ydb', '-e', 'grpc://localhost:2136', '-d', '/local',
                            *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RuntimeError('ydb %s: таймаут %d с' % (' '.join(args[:2]), timeout))
    if check and p.returncode:
        raise RuntimeError('ydb %s: %s' % (' '.join(args[:2]), (p.stderr or p.stdout)[-800:]))
    return p


def sql(query):
    out = ydb('sql', '-s', query, '--format', 'json-unicode').stdout
    rows = []
    for line in out.splitlines():
        line = line.replace('\x1b[K', '').strip()
        if line.startswith('{'):
            rows.append(json.loads(line))
    return rows


LAST = {}


def wait_healthy(timeout=900):
    """Готов, когда healthcheck зелёный и запрос выполняется. Под эмуляцией узел изредка зависает,
    если запрос пришёл слишком рано: пауза после healthcheck, после трёх таймаутов подряд — перезапуск
    контейнера. Число перезапусков — в LAST['restarts'] (в сырых данных, не в фикстуре)."""
    deadline = time.time() + timeout
    misses = 0
    while time.time() < deadline:
        p = subprocess.run(['docker', 'inspect', '-f', '{{.State.Health.Status}}', 'ydb-ydb-1'],
                           capture_output=True, text=True)
        LAST['health'] = (p.stdout or p.stderr).strip()
        if LAST['health'] == 'healthy':
            time.sleep(10)
            try:
                ydb('sql', '-s', 'SELECT 1 AS ok', timeout=60)
                return True
            except RuntimeError as e:
                LAST['error'] = str(e)[:300]
                misses += 1
                if misses >= 3:
                    LAST['restarts'] = LAST.get('restarts', 0) + 1
                    compose('restart', 'ydb', check=False)
                    misses = 0
        time.sleep(3)
    return False


def partitions(table, timeout=180):
    """Партиции таблицы из .sys/partition_stats, когда статистика дошла (TabletId не 0)."""
    deadline = time.time() + timeout
    rows = []
    while time.time() < deadline:
        rows = sql('SELECT PartIdx, TabletId, DataSize, RowCount FROM `.sys/partition_stats` '
                   'WHERE Path = "/local/%s" ORDER BY PartIdx' % table)
        if rows and all(r['TabletId'] for r in rows):
            return rows
        time.sleep(3)
    return rows


def tablet_info(ids):
    rows = sql('SELECT TabletId, Type, Generation, NodeId FROM `.sys/hive_tablets`')
    return {r['TabletId']: r for r in rows if r['TabletId'] in ids}


def split_settled(table, timeout=900):
    """Ждёт, пока каждая партиция станет не больше порога (деление идёт в фоне, под эмуляцией —
    с паузами длиннее минуты). Возвращает итоговые партиции; не дождался — вернёт последние."""
    deadline = time.time() + timeout
    rows = []
    while time.time() < deadline:
        rows = sql('SELECT PartIdx, TabletId, DataSize FROM `.sys/partition_stats` WHERE Path = "/local/%s"' % table)
        if rows and all(r['TabletId'] for r in rows) and max(r['DataSize'] for r in rows) <= SPLIT_MB * 2**20:
            time.sleep(30)   # и ещё раз: статистика партиций приходит с задержкой
            again = sql('SELECT PartIdx, TabletId, DataSize FROM `.sys/partition_stats` WHERE Path = "/local/%s"' % table)
            if len(again) == len(rows) and max(r['DataSize'] for r in again) <= SPLIT_MB * 2**20:
                return again
        time.sleep(10)
    return rows


def load_csv(table):
    rnd = random.Random(42)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['id', 'v'])
    for i in range(ROWS):
        w.writerow([i, ''.join(rnd.choices(string.ascii_letters + string.digits, k=1000))])
    with tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False) as f:
        f.write(buf.getvalue())
        path = f.name
    try:
        subprocess.run(['docker', 'cp', path, 'ydb-ydb-1:/tmp/rows.csv'], check=True, capture_output=True)
    finally:
        os.unlink(path)
    ydb('import', 'file', 'csv', '-p', table, '--header', '/tmp/rows.csv', timeout=900)


def measure():
    compose('down', '-v', check=False)
    compose('up', '-d')
    try:
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся: %r' % LAST)
        res = {'version': ydb('version', check=False).stdout.strip().splitlines()[:1], 'restarts': LAST}
        sql('CREATE TABLE t4 (id Uint64, v Utf8, PRIMARY KEY (id)) '
            'WITH (UNIFORM_PARTITIONS = 4, AUTO_PARTITIONING_BY_SIZE = DISABLED)')
        sql('CREATE TABLE t1 (id Uint64, v Utf8, PRIMARY KEY (id)) WITH (AUTO_PARTITIONING_BY_SIZE = DISABLED)')
        p4, p1 = partitions('t4'), partitions('t1')
        ids4 = {r['TabletId'] for r in p4}
        before = tablet_info(ids4)
        res['tablets'] = {'t4_partitions': len(p4), 't4_tablets': len(ids4), 't1_partitions': len(p1),
                          't1_tablets': len({r['TabletId'] for r in p1}),
                          'types': sorted({t['Type'] for t in before.values()})}
        compose('restart', 'ydb')
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся после перезапуска: %r' % LAST)
        after_ids = {r['TabletId'] for r in partitions('t4')}
        after = tablet_info(after_ids)
        res['restart'] = {'same_ids': after_ids == ids4,
                          'generations_before': sorted(t['Generation'] for t in before.values()),
                          'generations_after': sorted(t['Generation'] for t in after.values())}
        sql('CREATE TABLE s_on (id Uint64, v Utf8, PRIMARY KEY (id)) WITH (AUTO_PARTITIONING_BY_SIZE = ENABLED, '
            'AUTO_PARTITIONING_PARTITION_SIZE_MB = %d, AUTO_PARTITIONING_MAX_PARTITIONS_COUNT = 64)' % SPLIT_MB)
        sql('CREATE TABLE s_off (id Uint64, v Utf8, PRIMARY KEY (id)) WITH (AUTO_PARTITIONING_BY_SIZE = DISABLED)')
        load_csv('s_on')
        load_csv('s_off')
        settled = split_settled('s_on')
        res['split'] = {'on_partitions': len(settled), 'off_partitions': len(partitions('s_off')),
                        'on_rows': sql('SELECT COUNT(*) AS n FROM s_on')[0]['n'],
                        'off_rows': sql('SELECT COUNT(*) AS n FROM s_off')[0]['n'],
                        'on_sizes': [r['DataSize'] for r in settled]}
        groups = sql('SELECT GroupId, ErasureSpecies, StoragePoolId FROM `.sys/ds_groups`')
        res['storage'] = {'erasure': sorted({g['ErasureSpecies'] for g in groups}),
                          'pdisks': sql('SELECT COUNT(*) AS n FROM `.sys/ds_pdisks`')[0]['n'],
                          'groups': len(groups)}
        return res
    finally:
        compose('down', '-v', check=False)
