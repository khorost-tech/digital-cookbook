"""Клиенты двух движков: подъём через compose, HTTP без библиотек, таблица или индекс с настройками поиска."""
import gzip
import http.client
import json
import random
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OS = 'http://127.0.0.1:19200'
MC = 'http://127.0.0.1:19308'
# эквивалент анализатора russian: Snowball и стоп-слова — настройки, на которых результаты совпали при проверке выполнимости
MC_TABLE = "CREATE TABLE %s (t text) morphology='libstemmer_ru' stopwords='ru'"
OS_INDEX = {'settings': {'number_of_shards': 1, 'number_of_replicas': 0, 'refresh_interval': '-1'},
            'mappings': {'properties': {'t': {'type': 'text', 'analyzer': 'russian'}}}}


def compose(*args, check=True, timeout=600):
    return subprocess.run(['docker', 'compose', *args], cwd=ROOT, check=check, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=timeout)


def call(url, body=None, method=None, ctype='application/json', timeout=600):
    data = body if isinstance(body, (bytes, type(None))) else json.dumps(body, ensure_ascii=False).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={'Content-Type': ctype})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as f:
            raw = f.read()
    except urllib.error.HTTPError as e:
        return {'http_error': e.code, 'body': e.read().decode(errors='replace')[:600]}
    return json.loads(raw) if raw else {}


def sql(q, timeout=3600):
    return call(MC + '/sql?mode=raw', ('query=' + urllib.parse.quote(q)).encode(),
                ctype='application/x-www-form-urlencoded', timeout=timeout)


def up(engine):
    """Свежий движок: другой остановлен, тома чистые. Готов, когда отвечает HTTP."""
    compose('--profile', 'manticore', '--profile', 'opensearch', 'down', '-v', check=False)
    compose('--profile', engine, 'up', '-d')
    url = OS if engine == 'opensearch' else MC
    for _ in range(200):
        try:
            urllib.request.urlopen(url, timeout=3).read()
            return
        except urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError('движок не поднялся: ' + engine)


def sentences():
    with gzip.open(ROOT / 'dataset/sentences.txt.gz', 'rt') as f:
        return [l.rstrip('\n') for l in f if l.strip()]


def scaled(n, seed=20261105):
    """Документы большого корпуса: от 5 до 15 случайных предложений реального текста, детерминированно по seed."""
    r = random.Random(seed)
    s = sentences()
    for i in range(1, n + 1):
        yield i, ' '.join(r.choices(s, k=r.randint(5, 15)))


def batches(it, size):
    b = []
    for x in it:
        b.append(x)
        if len(b) == size:
            yield b
            b = []
    if b:
        yield b


def os_load(index, docs, size=2000, settings=None, extra=None):
    call('%s/%s' % (OS, index), method='DELETE')
    r = call('%s/%s' % (OS, index), settings or OS_INDEX, 'PUT')
    if not r.get('acknowledged'):
        raise RuntimeError(r)
    for b in batches(docs, size):
        body = ''.join(json.dumps({'index': {'_id': i}}) + '\n' + json.dumps(dict({'t': t}, **(extra(i) if extra else {})), ensure_ascii=False) + '\n'
                       for i, t in b)
        r = call('%s/%s/_bulk' % (OS, index), body.encode(), ctype='application/x-ndjson')
        if r.get('errors') or 'http_error' in r:
            raise RuntimeError(str(r)[:600])
    call('%s/%s/_refresh' % (OS, index), method='POST')


def mc_load(table, docs, size=2000, create=MC_TABLE, extra=None):
    sql('DROP TABLE IF EXISTS %s' % table)
    r = sql(create % table)
    if r and r[0].get('error'):
        raise RuntimeError(r)
    for b in batches(docs, size):
        body = ''.join(json.dumps({'insert': {'table': table, 'id': i, 'doc': dict({'t': t}, **(extra(i) if extra else {}))}}, ensure_ascii=False) + '\n'
                       for i, t in b)
        r = call(MC + '/bulk', body.encode(), ctype='application/x-ndjson')
        if r.get('errors') or 'http_error' in r:
            raise RuntimeError(str(r)[:600])


def os_search(index, q, size=10000, operator='and'):
    r = call('%s/%s/_search' % (OS, index), {'size': size, '_source': False, 'track_total_hits': True,
                                             'query': {'match': {'t': {'query': q, 'operator': operator}}}})
    return r


def mc_search(table, q, size=10000, operator='and'):
    return call(MC + '/search', {'table': table, 'limit': size, 'options': {'max_matches': max(size, 1)},
                                 'query': {'match': {'t': {'query': q, 'operator': operator}}}})


def ids(r):
    return None if 'hits' not in r else sorted(int(h['_id']) for h in r['hits']['hits'])
