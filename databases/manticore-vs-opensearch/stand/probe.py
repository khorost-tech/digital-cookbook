"""Пробы статьи: Manticore Search против OpenSearch на одном реальном корпусе.

Движки работают по одному. Реальный корпус — предложения вышедших статей сайта; большой — документы из случайных
предложений того же текста. Запрос — всегда AND: без него Manticore считал бы OR. Времена помечены «~» в проверках.
"""
import collections
import concurrent.futures as cf
import json
import os
import random
import re
import subprocess
import threading
import time
from pathlib import Path

import engines as e

BIG = int(os.environ.get('STAND_BIG', 500_000))    # меньшее значение — только для отладки пробы
CLASS_SIZE = 100
FORMS = [['база данных', 'базы данных', 'базе данных', 'базу данных', 'базами данных'],
         ['поиск', 'поиска', 'поиску', 'поиски', 'поисков'], ['искать', 'ищет', 'искали'],
         ['человек', 'люди', 'людей', 'человека'], ['ребёнок', 'дети', 'ребенка', 'детей'], ['ёлка', 'елка', 'ёлки', 'елки'],
         ['сервер', 'сервера', 'серверов', 'серверах'], ['интернет-магазин', 'интернет-магазина', 'интернет магазин'],
         ['PostgreSQL', 'postgresql'], ['версия 16', 'версии 16', 'версии 17'], ['быстрый', 'быстрая', 'быстрее', 'быстро'],
         ['бежать', 'бег', 'бегут'], ['и', 'в', 'на', 'не', 'для', 'это']]
FILL = 'проект команда система запрос индекс таблица запись нагрузка ошибка результат отчёт клиент заказ товар цена город'.split()
QUERIES = ['база данных', 'базы', 'поиск', 'искать', 'человек', 'люди', 'ребёнок', 'дети', 'ёлка', 'елка', 'серверах',
           'интернет-магазин', 'postgresql', 'версия 16', 'быстрый', 'быстрее', 'бежать', 'поиск сервера', 'для базы данных']
MORPH = {'plain': '', 'stem': "morphology='stem_ru' stopwords='ru'", 'libstem': "morphology='libstemmer_ru'",
         'libstem_stop': "morphology='libstemmer_ru' stopwords='ru'", 'lemma': "morphology='lemmatize_ru_all' stopwords='ru'"}
MC_RECONCILED = "CREATE TABLE %s (t text{extra}) morphology='libstemmer_ru' stopwords='/tmp/stop.txt' stopwords_unstemmed='1'"
OS_RECONCILED = {'settings': {'number_of_shards': 1, 'number_of_replicas': 0, 'refresh_interval': '-1', 'analysis': {
    'tokenizer': {'letters_digits': {'type': 'pattern', 'pattern': '[^\\p{L}\\p{N}]+'}},
    'filter': {'ru_stop': {'type': 'stop', 'stopwords': '_russian_'}, 'ru_stem': {'type': 'stemmer', 'language': 'russian'}},
    'analyzer': {'as_manticore': {'tokenizer': 'letters_digits', 'filter': ['lowercase', 'ru_stop', 'ru_stem']}}}},
    'mappings': {'properties': {'t': {'type': 'text', 'analyzer': 'as_manticore'}, 'n': {'type': 'integer'}}}}
OUT = e.ROOT / 'out'
RANKED = ('rare', 'frequent', 'two_words', 'phrase')
BIG_TOP = ('rare', 'frequent', 'two_words', 'or_five')       # топ-10 на большом корпусе — те же документы, что в замере скорости


def morph_docs(n=1000, seed=7):
    r = random.Random(seed)
    for i in range(1, n + 1):
        words = [r.choice(FILL) for _ in range(r.randint(8, 20))]
        for _ in range(r.randint(1, 4)):
            words.insert(r.randrange(len(words)), r.choice(r.choice(FORMS)))
        yield i, ' '.join(words)


def vocabulary():
    raw = collections.Counter(w.strip('.,:;!?()«»"\'—–[]{}').lower() for s in e.sentences() for w in s.split())
    return [w for w, _ in raw.most_common() if w and re.search(r'\w', w)]


def latency_queries():
    """По CLASS_SIZE запросов на класс: только слова без ё и цифр длиной от пяти букв, детерминированно."""
    stop = set((OUT / 'lucene-stop.txt').read_text().split())
    pattern = re.compile('^[а-я]{5,}$')

    class good:
        match = staticmethod(lambda w: pattern.match(w) and w not in stop)
    sents = [[w.strip('.,:;!?()«»"\'—–').lower() for w in s.split()] for s in e.sentences()]
    freq = collections.Counter(w for s in sents for w in s if good.match(w))
    r = random.Random(11)
    rare = sorted(w for w, c in freq.items() if 2 <= c <= 5)
    frequent = [w for w, _ in freq.most_common(CLASS_SIZE)]
    runs2, runs3 = [], []
    for s in sents:
        for a, b, c in zip(s, s[1:], s[2:]):
            if good.match(a) and good.match(b) and good.match(c):
                runs3.append('%s %s %s' % (a, b, c))
                runs2.append('%s %s' % (a, c))
    return {'rare': r.sample(rare, CLASS_SIZE), 'frequent': frequent, 'two_words': r.sample(sorted(set(runs2)), CLASS_SIZE),
            'phrase': r.sample(sorted(set(runs3)), CLASS_SIZE), 'sorted': frequent,
            'or_five': [' '.join(r.sample(frequent, 5)) for _ in range(CLASS_SIZE)], 'facet': frequent}


def timed_restart(engine):
    t = time.time()
    restart(engine)
    return time.time() - t


def os_body(cls, q, size=10, total=False):
    operator = 'or' if cls == 'or_five' else 'and'
    query = {'match_phrase': {'t': q}} if cls == 'phrase' else {'match': {'t': {'query': q, 'operator': operator}}}
    body = {'size': size, '_source': False, 'query': query}
    if total:
        body['track_total_hits'] = True
    if cls == 'sorted':
        body['sort'] = [{'n': 'desc'}]
    if cls == 'facet':
        body['aggs'] = {'by_n': {'terms': {'field': 'n', 'size': 10}}}
    return body


def mc_body(table, cls, q, size=10):
    operator = 'or' if cls == 'or_five' else 'and'
    query = {'match_phrase': {'t': q}} if cls == 'phrase' else {'match': {'t': {'query': q, 'operator': operator}}}
    body = {'table': table, 'limit': size, '_source': {'excludes': ['t', 'n']}, 'query': query}    # как _source: false
    if cls == 'sorted':
        body['sort'] = [{'n': 'desc'}]
    if cls == 'facet':
        body['aggs'] = {'by_n': {'terms': {'field': 'n', 'size': 10}}}
    return body


def ok(r):
    """Успешный поиск: не ошибка HTTP, поиск завершён (OpenSearch: timed_out — false), hits.hits — список, hits.total есть.
    Ошибки в задержку не идут — они считаются отдельно."""
    return (isinstance(r, dict) and 'http_error' not in r and not r.get('error') and r.get('timed_out') is not True
            and isinstance(r.get('hits'), dict) and isinstance(r['hits'].get('hits'), list) and 'total' in r['hits'])


def exact(r):
    """Точное число найденных названо явно: relation eq у OpenSearch, total_relation eq у Manticore."""
    if not ok(r):
        return False
    t = r['hits']['total']
    return (t.get('relation') == 'eq') if isinstance(t, dict) else r['hits'].get('total_relation') == 'eq'


def timed(fn, items, clients=1, check=ok):
    """Время каждого успешного ответа, общее время и число неуспешных."""
    def one(x):
        t = time.perf_counter()
        r = fn(x)
        return (time.perf_counter() - t) * 1000, check(r)
    start = time.perf_counter()
    if clients == 1:
        res = [one(x) for x in items]
    else:
        with cf.ThreadPoolExecutor(clients) as ex:
            res = list(ex.map(one, items))
    return [t for t, good in res if good], time.perf_counter() - start, sum(1 for _, good in res if not good)


def pct(times):
    if not times:
        raise RuntimeError('в проходе нет ни одного успешного ответа')
    s = sorted(times)
    return {str(p): round(s[min(len(s) - 1, int(len(s) * p / 100))], 2) for p in (50, 95, 99)}


class Sampler:
    """Память контейнера потоком docker stats: максимум за время работы."""

    def __init__(self, container):
        self.container, self.peak, self.stop = container, 0.0, threading.Event()
        self.thread = threading.Thread(target=self.run)

    def run(self):
        while not self.stop.is_set():
            self.peak = max(self.peak, memory(self.container))
            self.stop.wait(1)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *a):
        self.stop.set()
        self.thread.join()


def memory(container):
    p = subprocess.run(['docker', 'stats', '--no-stream', '--format', '{{.MemUsage}}', container], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    m = re.match(r'([\d.]+)(\w+)', p.stdout)
    if not m:
        return 0.0
    return float(m.group(1)) * {'B': 1 / 1048576, 'KiB': 1 / 1024, 'MiB': 1, 'GiB': 1024}.get(m.group(2), 1)


def disk(engine, path):
    p = e.compose('--profile', engine, 'exec', '-T', engine, 'du', '-sk', path)
    return int(p.stdout.split()[0]) // 1024


def restart(engine):
    e.compose('--profile', engine, 'restart', engine)
    wait(engine)


def wait(engine):
    url = e.OS if engine == 'opensearch' else e.MC
    for _ in range(300):
        try:
            e.urllib.request.urlopen(url, timeout=3).read()
            return
        except e.urllib.error.HTTPError:
            return
        except OSError:
            time.sleep(1)
    raise RuntimeError('нет ответа: ' + engine)


def durability(engine, write, read_all):
    """Запись по одной строке; на трёхсотой подтверждённой — SIGKILL; после перезапуска — все ли подтверждённые на месте."""
    acked, failed = [], threading.Event()

    def writer():
        i = 0
        while not failed.is_set():
            i += 1
            try:
                write(i)
                acked.append(i)
            except (OSError, RuntimeError, ValueError, e.http.client.HTTPException):
                failed.set()
    th = threading.Thread(target=writer)
    th.start()
    while len(acked) < 300 and th.is_alive():
        time.sleep(0.02)
    e.compose('--profile', engine, 'kill', '-s', 'SIGKILL', engine)
    th.join(timeout=120)
    interrupted = failed.is_set()
    failed.set()
    e.compose('--profile', engine, 'start', engine)
    wait(engine)
    time.sleep(5)
    stored = read_all()
    return {'acked': len(acked), 'interrupted': interrupted, 'lost': sorted(set(acked) - stored)[:20],
            'lost_count': len(set(acked) - stored)}


def opensearch():
    res = {}
    e.up('opensearch')
    S = list(enumerate(e.sentences(), 1))
    vocab = vocabulary()
    e.os_load('real', S)
    res['default'] = {w: e.ids(e.os_search('real', w)) for w in vocab}
    stop = [w for w in vocab if re.fullmatch('[а-яё]+', w)
            and not e.call(e.OS + '/real/_analyze', {'analyzer': 'russian', 'text': w}).get('tokens')]
    OUT.mkdir(exist_ok=True)
    (OUT / 'lucene-stop.txt').write_text('\n'.join(stop) + '\n')
    res['stop_count'] = len(stop)
    e.os_load('recon', S, settings=OS_RECONCILED)
    res['reconciled'] = {w: e.ids(e.os_search('recon', w)) for w in vocab}
    res['ranking'] = {c: {x: (lambda a: {'ids': [int(h['_id']) for h in a['hits']['hits']], 'total': a['hits']['total']['value']})(
        e.call(e.OS + '/recon/_search', os_body(c, x, total=True))) for x in qs} for c, qs in latency_queries().items() if c in RANKED}
    e.os_load('morph', morph_docs())
    res['morph'] = {q: e.ids(e.os_search('morph', q)) for q in QUERIES}
    call_all = [e.call(e.OS + '/' + i, method='DELETE') for i in ('real', 'recon')]
    assert all(c.get('acknowledged') for c in call_all)
    res.update(os_big())
    res['query_model'] = os_model()
    res['durability'] = os_durability()
    return res


def os_big():
    q = latency_queries()
    r = {}
    with Sampler('manticore-vs-os-opensearch-1') as sm:
        t = time.time()
        e.os_load('big', e.scaled(BIG), settings=OS_RECONCILED, extra=lambda i: {'n': i % 1000})
        r['load_seconds'] = time.time() - t
        t = time.time()
        e.call(e.OS + '/big/_forcemerge?max_num_segments=1', method='POST', timeout=3600)
        e.call(e.OS + '/big/_refresh', method='POST')
        r['merge_seconds'] = time.time() - t
    r['load_peak_mib'] = sm.peak
    r['segments'] = len(e.call(e.OS + '/_cat/segments/big?format=json'))
    r['disk_mib'] = disk('opensearch', '/usr/share/opensearch/data')
    r['docs'] = e.call(e.OS + '/big/_count')['count']
    r['counts'] = {c: [e.call(e.OS + '/big/_search', os_body(c, x, size=0, total=True))['hits']['total']['value'] for x in qs]
                   for c, qs in q.items()}
    r['restart_seconds'] = timed_restart('opensearch')
    time.sleep(30)
    r['idle_mib'] = memory('manticore-vs-os-opensearch-1')
    r['floor'] = floor(e.OS)
    fn = lambda c: (lambda x: e.call(e.OS + '/big/_search', os_body(c, x)))
    r.update(passes(q, fn, 'manticore-vs-os-opensearch-1'))
    # Manticore всегда считает всех найденных; OpenSearch по умолчанию останавливает счёт на 10 000 и обход может закончиться раньше
    exact_fn = lambda c: (lambda x: e.call(e.OS + '/big/_search', os_body(c, x, total=True)))
    # вариант b — с точным счётом: каждый его измеренный ответ обязан назвать relation eq, иначе он неуспешный
    r['exact_total'] = {c: abab(fn(c), exact_fn(c), q[c], check_b=exact) for c in ('frequent', 'or_five')}
    # сопоставимая конфигурация: точное число найденных, как всегда считает Manticore
    r['exact'] = passes(q, exact_fn, 'manticore-vs-os-opensearch-1', check=exact, clients=False)
    r['top10_big'] = {c: [[int(h['_id']) for h in exact_fn(c)(x)['hits']['hits']] for x in q[c]] for c in BIG_TOP}
    # та же база при куче 512 МБ: 2 ГБ заданы стендом, движок их не требует
    os.environ['OS_HEAP'] = '512m'
    e.compose('--profile', 'opensearch', 'up', '-d', '--force-recreate', 'opensearch')
    del os.environ['OS_HEAP']
    wait('opensearch')
    time.sleep(30)
    small = {'idle_mib': memory('manticore-vs-os-opensearch-1')}
    small.update(passes(q, fn, 'manticore-vs-os-opensearch-1'))
    r['small_heap'] = small
    e.compose('--profile', 'opensearch', 'up', '-d', '--force-recreate', 'opensearch')
    wait('opensearch')
    time.sleep(10)
    return r


def floor(url):
    """Порог клиента: тот же HTTP-клиент на ответе без поиска, мс."""
    times = timed(lambda _: e.urllib.request.urlopen(url, timeout=10).read(), range(300), check=lambda r: True)[0]
    return pct(times)


def warm(f, qs, check, errors, limit=25):
    """Проходы до устойчивой медианы: три подряд расходятся не больше чем на 5%, или лимит. Причина остановки сохраняется."""
    meds = []
    for _ in range(limit):
        times, _, bad = timed(f, qs, check=check)
        errors.append(bad)
        meds.append(pct(times)['50'])
        if len(meds) >= 3 and abs(meds[-1] - meds[-2]) <= 0.05 * meds[-1] and abs(meds[-2] - meds[-3]) <= 0.05 * meds[-2]:
            return {'medians': meds, 'stable': True}
    return {'medians': meds, 'stable': False}


def passes(q, fn, container, check=ok, clients=True):
    """Прогрев до устойчивости по классам, затем два замера; затем 8 клиентов на смеси классов. Ошибки — отдельно."""
    out, errors = {'warmup': {}, 'single': {}, 'single_repeat': {}}, []
    with Sampler(container) as sm:
        for c, qs in q.items():
            f = fn(c)
            out['warmup'][c] = warm(f, qs, check, errors)
            for key in ('single', 'single_repeat'):
                times, _, bad = timed(f, qs, check=check)
                errors.append(bad)
                out[key][c] = pct(times)
        if clients:
            mix = [(c, x) for c, qs in q.items() for x in qs]
            random.Random(3).shuffle(mix)
            times, total, bad = timed(lambda cx: fn(cx[0])(cx[1]), mix * 3, clients=8, check=check)
            errors.append(bad)
            out['clients8'] = dict(pct(times), mean=round(sum(times) / len(times), 2), rps=round(len(times) / total))
    out['errors'] = sum(errors)
    out['query_peak_mib'] = sm.peak
    return out


def abab(a, b, qs, rounds=4, check=ok, check_b=None):
    """Два варианта вперемежку в порядке ABBA: OpenSearch продолжает ускоряться и после устойчивой медианы,
    и вариант, всегда идущий вторым, получал бы преимущество."""
    out, bad = {'a': [], 'b': []}, 0
    for i in range(rounds):
        for name, f in (('a', a), ('b', b)) if i % 2 == 0 else (('b', b), ('a', a)):
            t, _, n = timed(f, qs, check=check_b if name == 'b' and check_b else check)
            out[name], bad = out[name] + t, bad + n
    return {'a': pct(out['a']), 'b': pct(out['b']), 'errors': bad}


def os_durability():
    e.call(e.OS + '/dur', {'settings': {'number_of_shards': 1, 'number_of_replicas': 0}}, 'PUT')

    def write(i):
        r = e.call('%s/dur/_doc/%d' % (e.OS, i), {'t': 'запись'}, 'PUT', timeout=10)
        if 'result' not in r:
            raise RuntimeError(r)

    def read_all():
        for _ in range(60):
            e.call(e.OS + '/dur/_refresh', method='POST')
            r = e.call(e.OS + '/dur/_search', {'size': 10000, '_source': False, 'query': {'match_all': {}}})
            if 'hits' in r:
                return {int(h['_id']) for h in r['hits']['hits']}
            time.sleep(2)
        raise RuntimeError(r)
    return durability('opensearch', write, read_all)


def os_model():
    e.call(e.OS + '/m', {'settings': {'number_of_shards': 1, 'number_of_replicas': 0, 'analysis': OS_RECONCILED['settings']['analysis']},
                         'mappings': {'properties': {'t': {'type': 'text', 'analyzer': 'as_manticore'}, 'n': {'type': 'integer'},
                                                     'c': {'type': 'keyword'},
                                                     'items': {'type': 'nested', 'properties': {'sku': {'type': 'keyword'}, 'q': {'type': 'integer'}}}}}}, 'PUT')
    for i, t, n, c, it in MODEL_DOCS:
        e.call('%s/m/_doc/%d?refresh=true' % (e.OS, i), {'t': t, 'n': n, 'c': c, 'items': it}, 'PUT')
    s = lambda b: e.call(e.OS + '/m/_search', b)
    hits = lambda r: 'hits' in r and bool(r['hits']['hits'])
    cases = {
        'highlight': lambda: 'highlight' in s({'query': {'match': {'t': 'кластер'}}, 'highlight': {'fields': {'t': {}}}})['hits']['hits'][0],
        'fuzzy': lambda: hits(s({'query': {'match': {'t': {'query': 'кластир', 'fuzziness': 'AUTO'}}}})),
        'phrase_slop': lambda: hits(s({'query': {'match_phrase': {'t': {'query': 'кластер узлов', 'slop': 2}}}})),
        'range_filter': lambda: hits(s({'query': {'bool': {'must': [{'match': {'t': 'кластер'}}], 'filter': [{'range': {'n': {'gte': 10}}}]}}})),
        'terms_agg': lambda: bool(s({'size': 0, 'aggs': {'x': {'terms': {'field': 'c'}}}})['aggregations']['x']['buckets']),
        'sub_agg': lambda: {b['key']: b['a']['value'] for b in s({'size': 0, 'aggs': {'x': {'terms': {'field': 'c'}, 'aggs': {'a': {'avg': {'field': 'n'}}}}}})['aggregations']['x']['buckets']} == {'db': 10.0, 'search': 25.0},
        'nested_docs': lambda: hits(s({'query': {'nested': {'path': 'items', 'query': {'bool': {'must': [{'term': {'items.sku': 'a'}}, {'range': {'items.q': {'gte': 5}}}]}}}}})),
        'computed_field': lambda: s({'size': 1, 'script_fields': {'x': {'script': 'doc["n"].value * 2'}}})['hits']['hits'][0]['fields']['x'][0] > 0,
    }
    return run_cases(cases)


MODEL_DOCS = [(1, 'кластер из трёх узлов держит нагрузку', 5, 'db', [{'sku': 'a', 'q': 7}, {'sku': 'b', 'q': 1}]),
              (2, 'кластер узлов разделён на зоны', 15, 'db', [{'sku': 'a', 'q': 1}, {'sku': 'b', 'q': 7}]),
              (3, 'поиск по таблице без индекса', 25, 'search', [{'sku': 'c', 'q': 3}])]


def run_cases(cases):
    out = {}
    for name, fn in cases.items():
        try:
            out[name] = bool(fn())
        except (KeyError, IndexError, TypeError, AssertionError):
            out[name] = False
    return out


def manticore():
    res = {}
    e.up('manticore')
    e.compose('--profile', 'manticore', 'cp', str(OUT / 'lucene-stop.txt'), 'manticore:/tmp/stop.txt')
    S = list(enumerate(e.sentences(), 1))
    vocab = vocabulary()
    e.mc_load('real', S)
    res['default'] = {w: e.ids(e.mc_search('real', w)) for w in vocab}
    e.mc_load('recon', S, create=MC_RECONCILED.format(extra=''))
    res['reconciled'] = {w: e.ids(e.mc_search('recon', w)) for w in vocab}
    e.mc_load('unst', S, create=e.MC_TABLE + " stopwords_unstemmed='1'")
    res['ranking'] = mc_ranking(S)
    res['word_pod'] = {'default': len(e.ids(e.mc_search('real', 'пода'))), 'unstemmed': len(e.ids(e.mc_search('unst', 'пода')))}
    res['morph'] = {}
    for name, opts in MORPH.items():
        e.mc_load('m_' + name, morph_docs(), create='CREATE TABLE %s (t text) ' + opts)
        res['morph'][name] = {q: e.ids(e.mc_search('m_' + name, q)) for q in QUERIES}
    res['morph_or'] = len(e.ids(e.call(e.MC + '/search', {'table': 'm_libstem_stop', 'limit': 1000, 'options': {'max_matches': 1000},
                                                          'query': {'match': {'t': 'поиск сервера'}}})))
    for t in ('real', 'recon', 'unst', *['m_' + n for n in MORPH]):
        e.sql('DROP TABLE ' + t)
    res.update(mc_big())
    res['query_model'] = mc_model()
    res['durability'] = mc_durability()
    return res


RANKERS = {'default': None, 'bm25': 'bm25', 'bm25f': "expr('10000*bm25f(1.2,0.75)')"}


def mc_ranking(S):
    """Топ-10 реального корпуса при трёх ранкерах; bm25f использует длину поля, для неё нужен index_field_lengths."""
    e.mc_load('rank', S, create=MC_RECONCILED.format(extra='') + " index_field_lengths='1'")
    out = {}
    for name, rk in RANKERS.items():
        out[name] = {}
        for c, qs in latency_queries().items():
            if c not in RANKED:
                continue
            out[name][c] = {}
            for x in qs:
                b = mc_body('rank', c, x)
                if rk:
                    b['options'] = {'ranker': rk}
                out[name][c][x] = [int(h['_id']) for h in e.call(e.MC + '/search', b)['hits']['hits']]
    e.sql('DROP TABLE rank')
    return out


def mc_big():
    q = latency_queries()
    r = {}
    with Sampler('manticore-vs-os-manticore-1') as sm:
        t = time.time()
        e.mc_load('big', e.scaled(BIG), create=MC_RECONCILED.format(extra=', n int') + " index_field_lengths='1'",
                  extra=lambda i: {'n': i % 1000})
        r['load_seconds'] = time.time() - t
        t = time.time()
        e.sql('FLUSH RAMCHUNK big')
        e.sql('OPTIMIZE TABLE big OPTION sync=1, cutoff=1')
        r['merge_seconds'] = time.time() - t
    r['load_peak_mib'] = sm.peak
    status = {x['Variable_name']: x['Value'] for x in e.sql('SHOW TABLE big STATUS')[0]['data']}
    r['segments'] = int(status['disk_chunks'])
    r['docs'] = int(status['indexed_documents'])
    r['disk_mib'] = disk('manticore', '/var/lib/manticore')
    r['counts'] = {}
    for c, qs in q.items():
        r['counts'][c] = []
        for x in qs:
            a = e.call(e.MC + '/search', mc_body('big', c, x, size=1))
            if not ok(a):
                raise RuntimeError('%s %s: %s' % (c, x, a))
            r['counts'][c].append(a['hits']['total'])
            r.setdefault('relations', []).append(a['hits'].get('total_relation', 'eq'))
    r['restart_seconds'] = timed_restart('manticore')
    time.sleep(30)
    r['idle_mib'] = memory('manticore-vs-os-manticore-1')
    r['floor'] = floor(e.MC)
    fn = lambda c: (lambda x: e.call(e.MC + '/search', mc_body('big', c, x)))
    r.update(passes(q, fn, 'manticore-vs-os-manticore-1', check=exact))
    # ранкер по умолчанию proximity_bm25 учитывает близость слов; bm25 — та же формула, что у OpenSearch
    bm25 = lambda c: (lambda x: e.call(e.MC + '/search', dict(mc_body('big', c, x), options={'ranker': 'bm25'})))
    r['bm25'] = passes(q, bm25, 'manticore-vs-os-manticore-1', check=exact)
    r['ranker_abab'] = {c: abab(fn(c), bm25(c), q[c], check=exact) for c in ('frequent', 'or_five')}
    # сопоставимая конфигурация: ранжирование, ближайшее к BM25 Lucene
    bm25f = lambda c: (lambda x: e.call(e.MC + '/search', dict(mc_body('big', c, x), options={'ranker': RANKERS['bm25f']})))
    r['bm25f'] = passes(q, bm25f, 'manticore-vs-os-manticore-1', check=exact, clients=False)
    r['bm25f_abab'] = {c: abab(fn(c), bm25f(c), q[c], check=exact) for c in ('frequent', 'or_five')}
    r['top10_big'] = {name: {c: [[int(h['_id']) for h in f(c)(x)['hits']['hits']] for x in q[c]] for c in BIG_TOP}
                      for name, f in (('default', fn), ('bm25f', bm25f))}
    return r


def mc_durability():
    e.sql('CREATE TABLE dur (t text)')

    def write(i):
        r = e.call(e.MC + '/insert', {'table': 'dur', 'id': i, 'doc': {'t': 'запись'}}, timeout=10)
        if 'created' not in r and 'result' not in r:
            raise RuntimeError(r)

    def read_all():
        for _ in range(60):
            r = e.call(e.MC + '/search', {'table': 'dur', 'limit': 10000, 'options': {'max_matches': 10000}, '_source': {'excludes': ['t']},
                                          'query': {'match_all': {}}})
            if 'hits' in r:
                return {int(h['_id']) for h in r['hits']['hits']}
            time.sleep(2)
        raise RuntimeError(r)
    return durability('manticore', write, read_all)


def mysql(q):
    p = e.compose('--profile', 'manticore', 'exec', '-T', 'manticore', 'mysql', '-h0', '-P9306', '-N', '-B', '-e', q, check=False)
    return p.returncode, p.stdout.splitlines()


def mc_model():
    e.sql("CREATE TABLE m (t text, n int, c string attribute, items json) morphology='libstemmer_ru' min_infix_len='2'")
    for i, t, n, c, it in MODEL_DOCS:
        e.call(e.MC + '/insert', {'table': 'm', 'id': i, 'doc': {'t': t, 'n': n, 'c': c, 'items': it}})
    s = lambda b: e.call(e.MC + '/search', dict({'table': 'm'}, **b))
    hits = lambda r: 'hits' in r and bool(r['hits']['hits'])
    cases = {
        'highlight': lambda: 'highlight' in s({'query': {'match': {'t': 'кластер'}}, 'highlight': {}})['hits']['hits'][0],
        'fuzzy': lambda: hits(s({'query': {'match': {'t': 'кластир'}}, 'options': {'fuzzy': 1}})),
        'phrase_slop': lambda: hits(s({'query': {'query_string': '"кластер узлов"~2'}})),
        'range_filter': lambda: hits(s({'query': {'bool': {'must': [{'match': {'t': 'кластер'}}], 'filter': [{'range': {'n': {'gte': 10}}}]}}})),
        'terms_agg': lambda: bool(s({'limit': 0, 'aggs': {'x': {'terms': {'field': 'c', 'size': 10}}}})['aggregations']['x']['buckets']),
        'sub_agg': lambda: 'a' in s({'limit': 0, 'aggs': {'x': {'terms': {'field': 'c', 'size': 10}, 'aggs': {'a': {'avg': {'field': 'n'}}}}}})['aggregations']['x']['buckets'][0],
        'nested_docs': lambda: [int(h['_id']) for h in s({'query': {'nested': {'path': 'items', 'query': {'bool': {'must': [{'equals': {'items.sku': 'a'}}, {'range': {'items.q': {'gte': 5}}}]}}}}})['hits']['hits']] == [1],
        'computed_field': lambda: s({'limit': 1, 'expressions': {'x': 'n*2'}})['hits']['hits'][0]['_source']['x'] > 0,
    }
    res = run_cases(cases)
    # то же другими средствами Manticore
    any_rows = e.sql("SELECT id, ANY(x.sku='a' AND x.q>=5 FOR x IN items) AS p FROM m WHERE p=1")
    avg_rows = e.sql('SELECT c, AVG(n) AS a FROM m GROUP BY c')
    res['nested_via_any'] = [r['id'] for r in any_rows[0].get('data', [])] == [1]
    res['group_by_avg'] = {r['c']: float(r['a']) for r in avg_rows[0].get('data', [])}
    es = {
        'bulk': e.call(e.MC + '/_bulk', (json.dumps({'index': {'_index': 'esc', '_id': 1}}) + '\n' + json.dumps({'t': 'кластер'}, ensure_ascii=False) + '\n').encode(),
                       ctype='application/x-ndjson'),
        'search': e.call(e.MC + '/esc/_search', {'query': {'match': {'t': 'кластер'}}}),
        'put_mapping': e.call(e.MC + '/esm', {'mappings': {'properties': {'t': {'type': 'text'}}}}, 'PUT'),
        'nested_mapping': e.call(e.MC + '/esn/_mapping', {'properties': {'i': {'type': 'nested'}}}, 'PUT'),
    }
    q = "SELECT id FROM m WHERE MATCH('кластер') ORDER BY id ASC"
    rc, lines = mysql(q)
    http = sorted(int(h['_id']) for h in e.call(e.MC + '/search', {'table': 'm', 'query': {'match': {'t': 'кластер'}}})['hits']['hits'])
    return {'cases': res, 'es': {k: {'ok': not any(x in str(v) for x in ('http_error', "'error'")), 'text': str(v)[:300]} for k, v in es.items()},
            'mysql': {'rc': rc, 'ids': [int(x.strip('| ')) for x in lines if x.strip('| ').isdigit()], 'http_ids': http,
                      'cmd': 'docker compose exec manticore mysql -h0 -P9306 -N -B -e "%s"' % q, 'lines': lines},
            'version': mysql('SELECT VERSION()')[1]}


def images():
    out = {}
    for name in ('manticoresearch/manticore@sha256:647ff5da4de6361eb043417a8f19b9e05041d3cfa1c3566665c07bc872cd15c3', 'opensearchproject/opensearch:3.5.0'):
        p = subprocess.run(['docker', 'image', 'inspect', '--format', '{{.Size}}', name], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        out[name] = int(p.stdout.strip() or 0) // 1048576
    return out


def measure():
    try:
        OUT.mkdir(exist_ok=True)
        cached = OUT / 'opensearch.json'
        if os.environ.get('STAND_REUSE_OS') and cached.exists():    # только для отладки пробы
            ors = json.loads(cached.read_text())
        else:
            ors = opensearch()
            cached.write_text(json.dumps(ors, ensure_ascii=False))
        return {'opensearch': ors, 'manticore': manticore(), 'images': images()}
    finally:
        e.compose('--profile', 'manticore', '--profile', 'opensearch', 'down', '-v', check=False)
