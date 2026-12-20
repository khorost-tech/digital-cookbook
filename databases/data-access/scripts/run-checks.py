"""Прогон осей стенда databases/data-access → fixtures/checks.jsonl.

    python3 scripts/run-checks.py           → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py naive     → одна ось, только вывод строки

Десять приложений (пары «сырой SQL — ORM» в пяти экосистемах) выполняют одни и те же сценарии над одной
PostgreSQL. Данные сценария приложение печатает само; сколько запросов к таблицам стенда оно выполнило и какие —
стенд берёт из журнала PostgreSQL между маркерами сценария.
"""
import json, os, re, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'stand'))
from details import describe  # noqa: E402
import apps  # noqa: E402
ROOT = Path(__file__).resolve().parents[1]
ORM = [p[1] for p in apps.PAIRS.values()]
# авторы с книгами из db/schema.sql в каноническом виде — по id автора, книги по id; шестой автор — тёзка пятого,
# седьмой — без книг. Его же собирает каждое приложение в сценарии list
AUTHORS = {a: 'author-%d' % a for a in range(1, 6)} | {6: 'author-5', 7: 'author-7'}
BOOKS = {a: [((a - 1) * 3 + b, 'book-%d-%d' % (a, b)) for b in (1, 2, 3)] for a in range(1, 7)} | {7: []}
SEED = ';'.join('%d:%s:%s' % (a, AUTHORS[a], ','.join('%d=%s' % bt for bt in BOOKS[a])) for a in sorted(AUTHORS))
RAW = [p[0] for p in apps.PAIRS.values()]


def set_columns(sql):
    """Сколько столбцов присваивает UPDATE: «=» между SET и WHERE."""
    m = re.search(r'\bset\b(.*?)\bwhere\b', sql, re.I | re.S)
    return m.group(1).count('=') if m else 0


def sql_of(seg, app, scenario):
    return [' '.join(s.split()) for s in seg.get((app, scenario), [])]


def explicit_begin(seg, app, scenario):
    """Выполнены ли INSERT сценария соединением с открытым явным транзакционным блоком: True — все, False — ни один,
    "mixed" — часть. Это не «есть ли транзакция»: в autocommit каждый оператор идёт в своей неявной транзакции."""
    flags = [f for s, f in zip(seg.get((app, scenario), []), seg.get((app, scenario, 'in_tx'), []))
             if re.match(r'\s*insert\s+into\s+(?:"?public"?\.)?"?tag\b', ' '.join(s.split()), re.I)]
    if not flags:
        raise RuntimeError('в сценарии %s/%s нет INSERT' % (app, scenario))
    return True if all(flags) else False if not any(flags) else 'mixed'


def inserts(seg, app, scenario):
    return [s for s in sql_of(seg, app, scenario) if re.match(r'\s*insert\s+into\s+(?:"?public"?\.)?"?tag\b', s, re.I)]


def control(out, seg):
    return {'actual': {'probe_statements': {a: len(seg.get((a, 'probe'), [])) for a in apps.APPS},
                       'list_authors': {a: out[a]['list']['authors'] for a in apps.APPS},
                       'list_books_total': {a: out[a]['list']['books_total'] for a in apps.APPS},
                       'list_digest_matches_seed': all(out[a]['list']['digest'] == SEED for a in apps.APPS)}}


def listing(out, seg):
    return {'actual': {'statements': {a: len(seg.get((a, 'list'), [])) for a in apps.APPS},
                       'hibernate_inner_join_fetch_authors': out['java-hibernate']['list_inner']['authors']},
            'sql': {a: sql_of(seg, a, 'list') for a in apps.APPS}, 'sql_hibernate_inner': sql_of(seg, 'java-hibernate', 'list_inner')}


def naive(out, seg):
    p = out['node-prisma']['naive']
    return {'actual': {'statements': {a: len(seg.get((a, 'naive'), [])) for a in ORM},
                       'books_total': {a: out[a]['naive']['books_total'] for a in ORM},
                       'prisma_compile_error': p['compile_error'], 'prisma_runtime_error': p['runtime_error']},
            'sql': {a: sql_of(seg, a, 'naive') for a in ORM}}


def first_update(seg, a, scenario):
    return next((s for s in sql_of(seg, a, scenario) if re.match(r'\s*update\b', s, re.I)), '')


def update(out, seg):
    ok = lambda after: after == {'name': 'renamed', 'bio': 'bio-1'}
    return {'actual': {'statements': {a: len(seg.get((a, 'update'), [])) for a in ORM},
                       'set_columns': {a: set_columns(first_update(seg, a, 'update')) for a in ORM},
                       'after_ok': {a: ok(out[a]['update']['after']) for a in ORM},
                       'gorm_update_column_set_columns': set_columns(first_update(seg, 'go-gorm', 'update_column')),
                       'gorm_update_column_after_ok': ok(out['go-gorm']['update_column']['after'])},
            'sql': {a: sql_of(seg, a, 'update') for a in ORM}, 'sql_gorm_update_column': sql_of(seg, 'go-gorm', 'update_column')}


# механизм обнаружения конфликта версии у каждого ORM — класс в цепочке причин исключения второго писателя
VERSION_CONFLICT = {'java-hibernate': {'OptimisticLockException', 'StaleObjectStateException'},
                    'cs-efcore': {'DbUpdateConcurrencyException'}, 'py-sqlalchemy': {'StaleDataError'}}


def is_version_conflict(app, chain):
    return bool(chain) and bool(VERSION_CONFLICT[app] & set(chain))


def classifier_controls_ok():
    """Посторонние ошибки не должны сойти за конфликт версии: обёртка без причины, ошибка соединения, пустая цепочка."""
    return (is_version_conflict('java-hibernate', ['RollbackException', 'OptimisticLockException'])
            and not is_version_conflict('java-hibernate', ['RollbackException'])
            and not is_version_conflict('py-sqlalchemy', ['OperationalError'])
            and not is_version_conflict('cs-efcore', ['DbUpdateException', 'NpgsqlException'])
            and not is_version_conflict('cs-efcore', []))


def concurrency(out, seg):
    lu = {a: out[a]['lost_update']['after'] for a in ORM}
    ver = {a: out[a]['version'] for a in ORM}
    detected = {}
    for a in ORM:
        if not ver[a]['supported']:
            detected[a] = None
            continue
        chain = ver[a]['conflict_chain']
        if chain and not is_version_conflict(a, chain):   # посторонняя ошибка — опыт не состоялся
            raise RuntimeError('%s: второй писатель упал не на версии строки: %r' % (a, chain))
        detected[a] = is_version_conflict(a, chain)
    return {'actual': {'lost_update_name_kept': {a: lu[a]['name'] == 'writer-a' for a in ORM},
                       'lost_update_bio_kept': {a: lu[a]['bio'] == 'writer-b' for a in ORM},
                       'version_supported': {a: ver[a]['supported'] for a in ORM},
                       'version_conflict_detected': detected,
                       'version_first_kept_second_rejected': {a: ver[a]['after'] == {'title': 'writer-a', 'body': 'body-0'}
                                                              if ver[a]['supported'] else None for a in ORM},
                       # отрицательный контроль: запись через соединение к закрытому порту — ошибка есть, но не конфликт версии
                       'connection_error_not_conflict': {a: (bool(ver[a]['negative_chain']) and not is_version_conflict(a, ver[a]['negative_chain']))
                                                         if ver[a]['supported'] else None for a in ORM},
                       'classifier_controls_ok': classifier_controls_ok()},
            'conflict_chain': {a: ver[a].get('conflict_chain') for a in ORM},
            'negative_chain': {a: ver[a].get('negative_chain') for a in ORM},
            'sql': {a: sql_of(seg, a, 'lost_update') for a in ORM}, 'sql_version': {a: sql_of(seg, a, 'version') for a in ORM}}


def batch(out, seg):
    act = {'persisted': {a: out[a]['batch']['persisted'] for a in apps.APPS},
           'error_code': {a: out[a]['batch']['error_code'] for a in apps.APPS},
           'insert_statements': {a: len(inserts(seg, a, 'batch')) for a in apps.APPS},
           'explicit_begin': {a: explicit_begin(seg, a, 'batch') for a in apps.APPS},
           'ok_persisted': {a: out[a]['batch_ok']['persisted'] for a in apps.APPS}}
    for sc in ('batch_tx', 'batch_multirow'):
        act[sc] = {a: {'persisted': out[a][sc]['persisted'], 'error_code': out[a][sc]['error_code'],
                       'insert_statements': len(inserts(seg, a, sc)), 'explicit_begin': explicit_begin(seg, a, sc)} for a in RAW}
    # контроли разбора журнала (pgx): BEGIN только у служебного соединения — не засчитывается; блок, открытый
    # соединением записи до начального маркера, — засчитывается
    act['begin_controls'] = {sc: explicit_begin(seg, 'go-pgx', sc) for sc in ('batch_foreign_begin', 'batch_tx_before_marker')}
    return {'actual': act, 'sql': {a: inserts(seg, a, 'batch') for a in apps.APPS}}


def untyped(out, seg):
    u = {a: out[a]['untyped'] for a in apps.APPS}
    return {'actual': {'big_type': {a: x['big_type'] for a, x in u.items()},
                       'big_exact': {a: None if x['big_text'] is None else x['big_text'] == '9007199254740993' for a, x in u.items()},
                       'amount_type': {a: x['amount_type'] for a, x in u.items()}},
            'big_text': {a: x['big_text'] for a, x in u.items()}}


AXES = {'control': control, 'list': listing, 'naive': naive, 'update': update, 'concurrency': concurrency, 'batch': batch, 'untyped': untyped}


def expected():
    hyp = json.loads((ROOT/'expected.json').read_text()); exp = dict(hyp['checks'])
    for k in sorted(k for k in hyp if k.startswith('revision')): exp.update(hyp[k].get('checks', {}))
    return exp


def main():
    if not sys.argv[1:]: (ROOT/'fixtures/RUN-COMPLETE').unlink(missing_ok=True)
    if shutil.disk_usage(ROOT).free < int(os.environ.get('MIN_FREE_GB', '5'))*1024**3: raise SystemExit('недостаточно места на хосте')
    exp = expected()
    names = sys.argv[1:] or list(exp)
    if sorted(exp) != sorted(AXES) and not sys.argv[1:]: raise RuntimeError('набор осей не совпал с гипотезами')
    for a in apps.APPS:
        apps.build(a)
    apps.up()
    try:
        out = {a: apps.run(a) for a in apps.APPS}
        seg = apps.statements()
    finally:
        apps.down()
    rows = []
    for key in names:
        value = AXES[key](out, seg); actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'docker, 10 приложений, PostgreSQL 18, log_statement=all',
               'cmd': 'python3 scripts/run-checks.py ' + key,
               'actual': actual, 'outcome': 'match' if actual == exp[key] else 'mismatch', 'detail': describe(key, actual, value), **value}
        rows.append(row); print(json.dumps({k: row[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False), flush=True)
        if row['outcome'] != 'match': print('расхождение', key, json.dumps(actual, ensure_ascii=False), file=sys.stderr, flush=True)
    if not sys.argv[1:]:
        (ROOT/'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows)+'COMPLETE\n')
    if any(r['outcome'] != 'match' for r in rows):
        raise SystemExit('измерение противоречит гипотезе; фиксируйте revision_* до сессий')


if __name__ == '__main__': main()
