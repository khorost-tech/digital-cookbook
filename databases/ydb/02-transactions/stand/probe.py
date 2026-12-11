"""Пробы статьи 02: транзакции. Один узел YDB 26.2.1.14 (compose.yaml в корне стенда).

Опыты выполняет Go-клиент (client/, сервис txclient в compose): ему нужны интерактивные транзакции,
которых нет в CLI. Каждая команда клиента печатает строку JSON — она и попадает в сырые данные.
"""
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]          # databases/ydb
HERE = Path(__file__).resolve().parents[1]          # 02-transactions


def compose(*args, check=True, timeout=None):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout)


def ydb(*args, timeout=120):
    p = compose('exec', '-T', 'ydb', '/ydb', '-e', 'grpc://localhost:2136', '-d', '/local', *args,
                check=False, timeout=timeout)
    if p.returncode:
        raise RuntimeError('ydb %s: %s' % (' '.join(args[:2]), (p.stderr or p.stdout)[-800:]))
    return p.stdout


def client(*args, timeout=1800):
    """Команда Go-клиента; результат — последняя строка JSON его вывода."""
    p = compose('run', '--rm', 'txclient', *args, check=False, timeout=timeout)
    lines = [l for l in p.stdout.splitlines() if l.startswith('{')]
    if p.returncode or not lines:
        raise RuntimeError('txclient %s: %s' % (' '.join(args), (p.stderr or p.stdout)[-800:]))
    return json.loads(lines[-1])


LAST = {}


def wait_healthy(timeout=900):
    """Готов, когда healthcheck зелёный и запрос выполняется; после трёх таймаутов подряд — перезапуск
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
                ydb('sql', '-s', 'SELECT 1 AS ok', timeout=60)
                return True
            except (RuntimeError, subprocess.TimeoutExpired) as e:
                LAST['error'] = str(e)[:300]
                misses += 1
                if misses >= 3:
                    LAST['restarts'] = LAST.get('restarts', 0) + 1
                    compose('restart', 'ydb', check=False)
                    misses = 0
        time.sleep(3)
    return False


def enable_snapshot_rw():
    """Динамическая конфигурация из dynconfig.yaml: запись в snapshot isolation."""
    subprocess.run(['docker', 'cp', str(HERE / 'dynconfig.yaml'), 'ydb-ydb-1:/tmp/dynconfig.yaml'], check=True,
                   capture_output=True)
    ydb('admin', 'config', 'replace', '-f', '/tmp/dynconfig.yaml')
    time.sleep(5)


def measure():
    compose('down', '-v', check=False)
    compose('build', 'txclient', timeout=900)
    compose('up', '-d', 'ydb')
    try:
        if not wait_healthy():
            raise RuntimeError('узел YDB не поднялся: %r' % LAST)
        res = {'restarts': LAST, 'modes_before': client('modes')}
        enable_snapshot_rw()
        res['modes_after'] = client('modes')
        res['tli'] = client('tli')
        res['skew_serializable'] = client('skew', 'serializable')
        res['skew_snapshot'] = client('skew', 'snapshot')
        res['counter_serializable'] = client('counter', 'serializable')
        res['counter_snapshot'] = client('counter', 'snapshot')
        res['transfer'] = client('transfer')
        res['order'] = client('order')
        res['planning'] = client('planning')
        return res
    finally:
        compose('down', '-v', check=False)
