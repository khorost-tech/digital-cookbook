"""Прогон осей статьи 5 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py latency      → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh): модули doobie и quill сервиса, проект conflict/ и компилятор Scala из
01-intro/toolchain. База — Postgres 18.6 с pg_stat_statements, схема и данные — sql/schema.sql, перед каждой пробой
заново. Пробы — в отдельном контейнере с 2 CPU. Контейнеры стенда удаляются по литеральным именам. Времена — «~».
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
JDK = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
PG = 'postgres:18.6@sha256:74935e72241653ca55e0414067e6d8763aceb8a810eb51b452253ec3dcfc4336'
NETWORK = 'scala-data-stand'
DB, CLIENT = 'scala-data-pg', 'scala-data-client'
CONTAINERS = [DB, CLIENT]
PROBE = 'JDK 25.0.4.1, Scala 3.9.0, Doobie 1.0.0-RC12, Quill 4.8.6, Postgres 18.6, pgjdbc 42.7.14; пробы — 2 CPU'
URL = 'jdbc:postgresql://%s:5432/shop' % DB
OVERRIDE = 'set ThisBuild / libraryDependencySchemes += "dev.zio" %% "zio-json" % VersionScheme.Always'
VARIANTS = [('jdbc', 'doobie', 'shop.doobie.JdbcLatency'), ('quill', 'quill', 'shop.quill.Latency'),
            ('doobie', 'doobie', 'shop.doobie.Latency'), ('doobie_autocommit', 'doobie', 'shop.doobie.LatencyAutocommit')]
ROUNDS = 4
HARNESS = 'java -cp 05-data/out/harness'


def run(argv, cwd=DEEP, check=True):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def client(script):
    return rows_of(run(['docker', 'exec', CLIENT, 'bash', '-c', 'set -euo pipefail; cd /work; ' + script]).stdout)


def remove(*names):
    for n in names:
        assert n in CONTAINERS
        subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True)


def reseed():
    with open(ROOT / 'sql/schema.sql') as f:
        p = subprocess.run(['docker', 'exec', '-i', DB, 'psql', '-q', '-v', 'ON_ERROR_STOP=1', '-U', 'postgres', '-d', 'shop'],
                           stdin=f, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit('schema.sql → %d\n%s' % (p.returncode, p.stderr[-2000:]))


def probe(module, main):
    reseed()
    return client("java -cp 'service/%s/target/stage/lib/*' %s 2>/dev/null" % (module, main))


def prepare():
    run(['./sbt.sh', 'service', 'doobie/stage', 'quill/stage'])
    run(['./sbt.sh', '01-intro/toolchain', 'scalac/stage'])
    run(['docker', 'network', 'create', NETWORK], check=False)
    remove(*CONTAINERS)
    run(['docker', 'run', '-d', '--name', DB, '--network', NETWORK, '-e', 'POSTGRES_PASSWORD=postgres', '-e', 'POSTGRES_DB=shop',
         PG, '-c', 'shared_preload_libraries=pg_stat_statements'])
    run(['docker', 'run', '-d', '--name', CLIENT, '--network', NETWORK, '--cpus', '2', '--memory', '2g', '-e', 'DB_URL=' + URL,
         '-v', '%s:/work' % DEEP, JDK, 'sleep', 'infinity'])
    for _ in range(60):
        if run(['docker', 'exec', DB, 'pg_isready', '-U', 'postgres', '-d', 'shop'], check=False).returncode == 0:
            break
        run(['sleep', '1'])
    client('rm -rf 05-data/out/harness && mkdir -p 05-data/out/harness && javac -d 05-data/out/harness 02-foundations/harness/Compile.java')


def check(snippet, module, expect=None):
    cp = 'export EXTRA_CP=$(ls service/%s/target/stage/lib/*.jar | grep -v scala-library | tr "\\n" ":"); ' % module
    r = client('%s%s Compile check scala 05-data/snippets/%s 2>/dev/null' % (cp, HARNESS, snippet))[0]
    return {'outcome': r['outcome'], 'warnings': r['warnings'], 'reason_found': (expect in r['output']) if expect else None,
            'sql': next((l.split('):', 1)[1].strip() for l in r['output'].splitlines() if 'Quill Query' in l), '')}


def errored(c):
    return c['outcome'] == 'error' and c['reason_found'] is not False


def compile_():
    c = {'quill_typo': check('QuillTypo.scala', 'quill', expect='value custmer is not a member'),
         'quill_wrong_type': check('QuillWrongType.scala', 'quill', expect='Values of types Long and String cannot be compared'),
         'quill_dynamic': check('QuillDynamic.scala', 'quill', expect='Dynamic Query Detected'),
         'quill_ok': check('QuillComplete.scala', 'quill'),
         'quill_mapped': check('QuillMappedTypo.scala', 'quill'),
         'doobie_typo': check('DoobieTypo.scala', 'doobie'),
         'doobie_wrong_type': check('DoobieWrongType.scala', 'doobie')}
    return {'actual': {'quill_typo_rejected': errored(c['quill_typo']),
                       'quill_type_mismatch_rejected': errored(c['quill_wrong_type']),
                       'quill_prints_sql_at_compile': c['quill_ok']['outcome'] == 'ok' and c['quill_ok']['sql'].startswith('SELECT'),
                       'quill_dynamic_only_info': c['quill_dynamic']['outcome'] == 'ok' and c['quill_dynamic']['reason_found']
                                                  and c['quill_dynamic']['warnings'] == 0 and c['quill_dynamic']['sql'] == '',
                       'quill_mapped_wrong_column_compiles': c['quill_mapped']['outcome'] == 'ok' and 'custmer' in c['quill_mapped']['sql'],
                       'doobie_typo_compiles': c['doobie_typo']['outcome'] == 'ok',
                       'doobie_wrong_type_compiles': c['doobie_wrong_type']['outcome'] == 'ok'},
            'compile': {k: {f: v[f] for f in ('outcome', 'warnings', 'sql')} for k, v in c.items()}}


def doobie_check():
    r = {x['probe']: x for x in probe('doobie', 'shop.doobie.Main')}['doobie_check']
    qm = {x['probe']: x for x in probe('quill', 'shop.quill.Main')}['quill_mapped']
    return {'actual': {'runtime_typo_fails': r['runtime_typo'] == 'ERROR: column "custmer" does not exist',
                       'analysis_catches_typo': r['analysis_typo_fails'],
                       'analysis_catches_wrong_type': r['analysis_wrong_type_errors'] > 0,
                       'analysis_passes_correct': r['analysis_correct_errors'] == 0,
                       'quill_mapped_column_fails_at_db': qm['fails_at_db'] and 'column' in qm['error'] and 'custmer' in qm['error']},
            'probe': {k: v for k, v in r.items() if k != 'probe'}, 'quill_mapped_error': qm['error']}


def transactions():
    d = {x['probe']: x for x in probe('doobie', 'shop.doobie.Main')}['doobie_tx']
    q = {x['probe']: x for x in probe('quill', 'shop.quill.Main')}['quill_tx']
    ok = lambda t: (t['before'] == 1000 and t['failed'] and t['fail_reason'] == 'out of stock: sku-2' and t['after_failed'] == 1000
                    and t['succeeded'] and t['after_ok'] == 998 and t['sku2'] == [1000, 1000, 997])
    neg = lambda t: t['negative_rejected'] and t['negative_reason'] == 'qty must be positive: sku-1' and t['after_negative'] == 1000
    return {'actual': {'doobie_rolls_back': ok(d), 'quill_rolls_back': ok(q), 'negative_qty_rejected': neg(d) and neg(q)},
            'doobie': {k: v for k, v in d.items() if k != 'probe'}, 'quill': {k: v for k, v in q.items() if k != 'probe'}}


def n_plus_one():
    d = {x['probe']: x for x in probe('doobie', 'shop.doobie.Main')}['doobie_n1']
    q = {x['probe']: x for x in probe('quill', 'shop.quill.Main')}['quill_n1']
    ok = lambda t: (t['orders'] == 100 and t['same_result'] and t['naive_statements'] == 101 and t['join_statements'] == 1
                    and t['empty_orders'] == 1)
    inner_loses = lambda t: t['inner_join_orders'] == t['orders'] - t['empty_orders']
    faster = lambda t: t['join_ms'] * 3 < t['naive_ms']
    strip = lambda t: {k: v for k, v in t.items() if k not in ('probe', 'naive_ms', 'join_ms')}
    return {'actual': {'doobie_n_plus_one_101_vs_1': ok(d), 'quill_n_plus_one_101_vs_1': ok(q),
                       'join_3x_faster': faster(d) and faster(q),
                       'inner_join_loses_empty_order': inner_loses(d) and inner_loses(q)},
            'doobie': strip(d), 'quill': strip(q),
            'ms~': {'doobie': [d['naive_ms'], d['join_ms']], 'quill': [q['naive_ms'], q['join_ms']]}}


def latency():
    runs = {v[0]: [] for v in VARIANTS}
    for r in range(ROUNDS):
        for name, module, main in (VARIANTS if r % 2 == 0 else VARIANTS[::-1]):
            row = probe(module, main)[0]
            runs[name].append({**row, 'round': r})
    med = {k: statistics.median(x['us_per_call'] for x in v) for k, v in runs.items()}
    return {'actual': {'all_stable': all(x['stop'] == 'stable' for v in runs.values() for x in v),
                       'quill_within_1_5x_jdbc': med['quill'] < 1.5 * med['jdbc'],
                       'doobie_2x_jdbc': med['doobie'] >= 2 * med['jdbc'],
                       'autocommit_helps_doobie': med['doobie_autocommit'] < med['doobie'],
                       'doobie_autocommit_still_2x_jdbc': med['doobie_autocommit'] >= 2 * med['jdbc']},
            'rounds': ROUNDS, 'calls_per_batch': 500, 'median~': med, 'runs~': runs}


def conflict():
    plain = run(['./sbt.sh', '05-data/conflict', 'update'], check=False)
    text = plain.stdout + plain.stderr
    over = run(['./sbt.sh', '05-data/conflict', OVERRIDE, 'stage'], check=False)
    libs = sorted(p.name for p in (ROOT / 'conflict/target/stage/lib').glob('zio-json*.jar')) if over.returncode == 0 else []
    reseed()
    rt = client("java -cp '05-data/conflict/target/stage/lib/*' shop.conflict.Main 2>/dev/null")[0] if over.returncode == 0 else \
        {'roundtrip_ok': False, 'detail': '', 'http_ok': False, 'http_status': 0, 'http_body': ''}
    return {'actual': {'update_fails_without_override': plain.returncode != 0 and 'dev.zio:zio-json_3:1.0.0 (early-semver) is selected over 0.7.1' in text,
                       'override_builds': over.returncode == 0,
                       'one_zio_json_on_classpath': libs == ['zio-json_3-1.0.0.jar'],
                       'quill_jsonb_roundtrip_with_override': rt['roundtrip_ok'],
                       'http_json_in_same_process': rt['http_ok']},
            'eviction': next((l.strip().lstrip('[error]').strip() for l in text.splitlines() if 'is selected over' in l), ''),
            'zio_json_jars': libs, 'jsonb_detail': rt['detail'], 'http_status': rt['http_status'], 'http_body': rt['http_body']}


AXES = {'compile': compile_, 'doobie_check': doobie_check, 'transactions': transactions, 'n_plus_one': n_plus_one,
        'latency': latency, 'conflict': conflict}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    try:
        prepare()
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
