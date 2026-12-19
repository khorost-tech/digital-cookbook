"""Прогон осей статьи 1 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py startup      → одна ось, только вывод строки

Сборка — sbt в контейнере (../sbt.sh). Замеры — в одном контейнере Temurin JDK 25 с 2 CPU и 2 ГБ памяти:
компиляция javac / scalac / kotlinc внутри JVM (harness/Compile.java) и старт пяти вариантов сервиса
(harness/Startup.java). Времена и память помечены «~».
"""
import json
import statistics
import zipfile
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
OUT = ROOT / 'out'
IMAGE = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
NAME = 'scala-intro-stand'
LIMITS = ['--cpus', '2', '--memory', '2g']
COMPILE_ROUNDS = 4
START_ROUNDS, START_LOAD = 10, 5000
PROBE = 'JDK 25.0.4.1, Scala 3.9.0, Kotlin 2.4.21; контейнер 2 CPU, 2 ГБ'

SOURCES = {
    'java': ['01-intro/twins/java/shop/Domain.java', '01-intro/twins/java/shop/PlainServer.java'],
    'kotlin': ['01-intro/twins/kotlin/shop/Domain.kt', '01-intro/twins/kotlin/shop/PlainServer.kt'],
    'scala': ['service/domain/src/main/scala/shop/Domain.scala', 'service/plain/src/main/scala/shop/plain/Main.scala'],
}
VARIANTS = [('java-plain', 'shop.PlainServer'), ('kotlin-plain', 'shop.PlainServerKt'), ('scala-plain', 'shop.plain.Main'),
            ('scala-ce', 'shop.ce.Main'), ('scala-zio', 'shop.zio.Main')]
CASES = [  # ключ, язык, фрагмент, флаги
    ('java_sealed_switch_expr', 'java', 'JavaSealedSwitchExpr.java', []),
    ('java_sealed_switch_stmt', 'java', 'JavaSealedSwitchStmt.java', []),
    ('java_enum_switch_expr', 'java', 'JavaEnumSwitchExpr.java', []),
    ('java_enum_switch_stmt', 'java', 'JavaEnumSwitchStmt.java', []),
    ('java_complete', 'java', 'JavaComplete.java', []),
    ('java_null', 'java', 'JavaNull.java', []),
    ('kotlin_sealed_when_expr', 'kotlin', 'KotlinSealedWhenExpr.kt', []),
    ('kotlin_sealed_when_stmt', 'kotlin', 'KotlinSealedWhenStmt.kt', []),
    ('kotlin_enum_when_stmt', 'kotlin', 'KotlinEnumWhenStmt.kt', []),
    ('kotlin_complete', 'kotlin', 'KotlinComplete.kt', []),
    ('kotlin_null', 'kotlin', 'KotlinNull.kt', []),
    ('scala_enum_match', 'scala', 'ScalaEnumMatch.scala', []),
    ('scala_sealed_match', 'scala', 'ScalaSealedMatch.scala', []),
    ('scala_enum_match_werror', 'scala', 'ScalaEnumMatch.scala', ['-Werror']),
    ('scala_enum_match_wconf', 'scala', 'ScalaEnumMatch.scala', ['-Wconf:id=E029:e']),
    ('scala_complete', 'scala', 'ScalaComplete.scala', []),
    ('scala_null', 'scala', 'ScalaNull.scala', []),
    ('scala_null_explicit', 'scala', 'ScalaNull.scala', ['-Yexplicit-nulls']),
]
HARNESS = 'java -cp 01-intro/out/harness'
WCONF = '-Wconf:id=E029:e'
DOMAIN = DEEP / 'service/domain/src/main/scala/shop/Domain.scala'
# Правки предметной области сервиса: новый вариант команды и новый вариант отказа.
MUTATIONS = {
    'refund': ('  case Cancel(reason: String)\n', '  case Cancel(reason: String)\n  case Refund(amountCents: Long)\n'),
    'timeout': ('  case Invalid(message: String)\n', '  case Invalid(message: String)\n  case Timeout(seconds: Int)\n'),
}


def run(argv, cwd=DEEP):
    p = subprocess.run(argv, cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p.stdout


def ex(script):
    return run(['docker', 'exec', NAME, 'bash', '-c', 'set -euo pipefail; cd /work; ' + script])


def rows_of(out):
    return [json.loads(line) for line in out.splitlines() if line.startswith('{')]


def prepare():
    run(['./sbt.sh', 'service', 'plain/stage', 'ce/stage', 'zio/stage'])
    run(['./sbt.sh', '01-intro/toolchain', 'scalac/stage', 'kotlinc/stage', 'kotlinrt/stage'])
    run(['docker', 'rm', '-f', NAME])
    run(['docker', 'run', '-d', '--name', NAME, *LIMITS, '-v', '%s:/work' % DEEP, IMAGE, 'sleep', 'infinity'])
    ex('rm -rf 01-intro/out && mkdir -p 01-intro/out/harness 01-intro/out/stage '
       '&& javac -d 01-intro/out/harness 01-intro/harness/Compile.java 01-intro/harness/Startup.java')
    bytecode = {}
    for lang, src in SOURCES.items():
        out = ex('%s Compile build %s 01-intro/out/build/%s %s 2>/dev/null' % (HARNESS, lang, lang, ' '.join(src)))
        bytecode[lang] = rows_of(out)[0]
    ex('S=01-intro/out/stage; mkdir -p $S/java-plain/lib $S/kotlin-plain/lib '
       '&& cp 01-intro/out/build/java/lib/app.jar $S/java-plain/lib/ '
       '&& cp 01-intro/out/build/kotlin/lib/app.jar 01-intro/toolchain/kotlinrt/target/stage/lib/*.jar $S/kotlin-plain/lib/ '
       '&& for m in plain ce zio; do cp -R service/$m/target/stage $S/scala-$m; done')
    return bytecode


def outcome_of(actual):
    return 'match' if all(actual.values()) else 'mismatch'


def mutated():
    """Копии Domain.scala сервиса с одним новым вариантом → out/mut/<правка>/Domain.scala."""
    src = DOMAIN.read_text()
    for name, (anchor, repl) in MUTATIONS.items():
        if src.count(anchor) != 1:
            raise SystemExit('нет места для правки ' + name)
        d = OUT / 'mut' / name
        d.mkdir(parents=True, exist_ok=True)
        (d / 'Domain.scala').write_text(src.replace(anchor, repl))


def service_case(name, flags):
    out = ex('%s Compile check scala 01-intro/out/mut/%s/Domain.scala %s 2>/dev/null' % (HARNESS, name, ' '.join(flags)))
    r = rows_of(out)[0]
    return {'outcome': r['outcome'], 'flags': r['flags'], 'in_describe': 'def describe(r: Rejection)' in r['output'],
            'in_apply': 'def apply(order: Order' in r['output']}


def exhaustiveness(_):
    res = {}
    for key, lang, src, flags in CASES:
        out = ex('%s Compile check %s 01-intro/snippets/%s %s 2>/dev/null' % (HARNESS, lang, src, ' '.join(flags)))
        r = rows_of(out)[0]
        first = next((l.strip() for l in r['output'].splitlines() if 'rror' in l or 'arning' in l), '')
        res[key] = {'outcome': r['outcome'], 'flags': r['flags'], 'message': first}
    mutated()
    svc = {'refund_default': service_case('refund', []), 'refund_wconf': service_case('refund', [WCONF]),
           'timeout_default': service_case('timeout', []), 'timeout_wconf': service_case('timeout', [WCONF]),
           'original_wconf': None}
    orig = rows_of(ex('%s Compile check scala service/domain/src/main/scala/shop/Domain.scala %s 2>/dev/null' % (HARNESS, WCONF)))[0]
    svc['original_wconf'] = {'outcome': orig['outcome'], 'flags': orig['flags']}
    o = {k: v['outcome'] for k, v in res.items()}
    return {'actual': {'controls_compile_clean': all(o[k] == 'ok' for k in ('java_complete', 'kotlin_complete', 'scala_complete')),
                       'java_switch_expr_errors': o['java_sealed_switch_expr'] == o['java_enum_switch_expr'] == 'error',
                       'java_pattern_switch_stmt_errors': o['java_sealed_switch_stmt'] == 'error',
                       'java_enum_switch_stmt_silent': o['java_enum_switch_stmt'] == 'ok',
                       'kotlin_all_errors': all(o[k] == 'error' for k in ('kotlin_sealed_when_expr', 'kotlin_sealed_when_stmt', 'kotlin_enum_when_stmt')),
                       'scala_default_warns_only': o['scala_enum_match'] == o['scala_sealed_match'] == 'warning',
                       'scala_werror_errors': o['scala_enum_match_werror'] == 'error',
                       'null_java_scala_silent': o['java_null'] == o['scala_null'] == 'ok',
                       'null_kotlin_errors': o['kotlin_null'] == 'error',
                       'null_scala_explicit_errors': o['scala_null_explicit'] == 'error',
                       'scala_wconf_errors': o['scala_enum_match_wconf'] == 'error',
                       'service_original_clean_with_wconf': svc['original_wconf']['outcome'] == 'ok',
                       'service_new_command_compiles': svc['refund_default']['outcome'] == svc['refund_wconf']['outcome'] == 'ok',
                       'service_new_rejection_warns_default': svc['timeout_default']['outcome'] == 'warning',
                       'service_new_rejection_fails_wconf_in_describe': svc['timeout_wconf']['outcome'] == 'error'
                                                                         and svc['timeout_wconf']['in_describe'] and not svc['timeout_wconf']['in_apply']},
            'cases': res, 'service': svc}


def footprint(bytecode):
    stage = OUT / 'stage'
    v = {}
    for name, _ in VARIANTS:
        jars = sorted((stage / name / 'lib').glob('*.jar'))
        sizes = {j.name: j.stat().st_size for j in jars}
        v[name] = {'jars': len(jars), 'bytes': sum(sizes.values()),
                   'largest': sorted(sizes.items(), key=lambda kv: -kv[1])[:3]}
    kotlin_rt = sum(s for n, s in dict((j.name, j.stat().st_size) for j in (stage / 'kotlin-plain/lib').glob('*.jar')).items() if n != 'app.jar')
    scala_lib = (stage / 'scala-plain/lib/scala-library-3.9.0.jar').stat().st_size
    shim = (stage / 'scala-plain/lib/scala3-library_3-3.9.0.jar').stat().st_size
    zio_jars = [j.name for j in (stage / 'scala-zio/lib').glob('*.jar')]
    bc = {k: {f: b[f] for f in ('class_files', 'class_bytes', 'jar_bytes', 'class_majors')} for k, b in bytecode.items()}
    service_majors = {}
    for j in sorted((stage / 'scala-plain/lib').glob('*_3-*.jar')):
        with zipfile.ZipFile(j) as z:
            for n in z.namelist():
                if n.endswith('.class'):
                    h = z.read(n)[:8]
                    service_majors.setdefault(j.name, set()).add(h[6] << 8 | h[7])
    service_majors = {k: sorted(v) for k, v in service_majors.items()}
    return {'actual': {'java_plain_single_jar': v['java-plain']['jars'] == 1,
                       'scala_lib_4x_kotlin_runtime': scala_lib >= 4 * kotlin_rt,
                       'scala3_library_is_shim': shim < 1024,
                       'effect_stacks_double_plain': min(v['scala-ce']['bytes'], v['scala-zio']['bytes']) >= 2 * v['scala-plain']['bytes'],
                       'zio_brings_bouncycastle': any(n.startswith('bcprov') for n in zio_jars),
                       'scala_bytecode_largest': bc['scala']['class_bytes'] > max(bc['java']['class_bytes'], bc['kotlin']['class_bytes']),
                       'bytecode_targets_aligned': all(b['class_majors'] == [69] for b in bc.values())},
            'service_class_majors': service_majors,
            'variants': v, 'kotlin_runtime_bytes': kotlin_rt, 'scala_library_bytes': scala_lib, 'scala3_library_bytes': shim,
            'bytecode': bc}


def compile_time(_):
    runs = {lang: [] for lang in SOURCES}
    order = list(SOURCES)
    for r in range(COMPILE_ROUNDS):
        for lang in (order if r % 2 == 0 else order[::-1]):
            src = ' '.join(SOURCES[lang])
            cold = ex('t0=$(date +%%s%%N); %s Compile build %s /tmp/cold-%s %s >/dev/null 2>&1; t1=$(date +%%s%%N); '
                      'echo "{\\"cold_process_ms\\": $(( (t1-t0)/1000000 ))}"' % (HARNESS, lang, lang, src))
            bench = rows_of(ex('%s Compile bench %s %s 2>/dev/null' % (HARNESS, lang, src)))[0]
            runs[lang].append({**rows_of(cold)[0], **bench, 'round': r})
    med = {lang: {f: statistics.median(x[f] for x in rs) for f in ('cold_process_ms', 'first_ms', 'stable_ms')}
           for lang, rs in runs.items()}
    j, k, s = med['java'], med['kotlin'], med['scala']
    ratio = lambda a, b: max(a, b) / min(a, b)
    return {'actual': {'all_stable': all(x['stop'] == 'stable' for rs in runs.values() for x in rs),
                       'measured_runs_ok': all(x['measured_ok'] == 15 for rs in runs.values() for x in rs),
                       'javac_cold_under_1s': j['cold_process_ms'] < 1000,
                       'scala_kotlin_cold_4x_javac': min(k['cold_process_ms'], s['cold_process_ms']) >= 4 * j['cold_process_ms'],
                       'javac_warm_5x_faster': min(k['stable_ms'], s['stable_ms']) >= 5 * j['stable_ms'],
                       'scala_kotlin_within_2x': ratio(k['cold_process_ms'], s['cold_process_ms']) < 2 and ratio(k['stable_ms'], s['stable_ms']) < 2,
                       'scalac_warmup_5x': s['first_ms'] >= 5 * s['stable_ms']},
            'rounds': COMPILE_ROUNDS,
            'median~': med,
            'runs~': runs}


def startup(_):
    args = ' '.join('%s=%s=01-intro/out/stage/%s/lib' % (n, m, n) for n, m in VARIANTS)
    allrows = rows_of(ex('%s Startup %d %d %s' % (HARNESS, START_ROUNDS, START_LOAD, args)))
    selftest = next(r for r in allrows if r.get('selftest'))
    rs = [r for r in allrows if 'variant' in r]
    by = {n: [r for r in rs if r['variant'] == n] for n, _ in VARIANTS}
    med = {n: {'first_ms': statistics.median(r['first_ms'] for r in xs),
               'rss_first_mb': round(statistics.median(r['rss_first_kb'] for r in xs) / 1024, 1),
               'rss_load_mb': round(statistics.median(r['rss_load_kb'] for r in xs) / 1024, 1),
               'app_classes': statistics.median(r['classes_first']['app'] for r in xs),
               'parsed_classes': statistics.median(r['classes_first']['parsed'] for r in xs),
               'shared_classes': statistics.median(r['classes_first']['shared'] for r in xs),
               'load_ms': statistics.median(r['load_ms'] for r in xs)} for n, xs in by.items()}
    f = lambda n: med[n]['first_ms']
    rss = lambda n: med[n]['rss_first_mb']
    app = lambda n: med[n]['app_classes']
    return {'actual': {'all_valid': all(r['first_valid'] and r['bad'] == 0 for r in rs) and all(len(x) == START_ROUNDS for x in by.values()),
                       'validator_rejects_fakes': selftest['accepts_expected'] and not selftest['accepts_utf16le'] and not selftest['accepts_jsonx'],
                       'validator_rejects_quoted_and_reports_it': not selftest['accepts_quoted'] and selftest['quoted_content_type'] == 'application/json; charset="utf-8"',
                       'content_type_exact': all(r['content_type'] == 'application/json' for r in rs),
                       'plain_under_300ms': max(f('java-plain'), f('kotlin-plain'), f('scala-plain')) < 300,
                       'scala_plain_slower_under_3x': f('java-plain') < f('scala-plain') < 3 * f('java-plain'),
                       'kotlin_faster_than_scala': f('kotlin-plain') < f('scala-plain'),
                       'effect_stacks_3x_plain': min(f('scala-ce'), f('scala-zio')) >= 3 * f('scala-plain'),
                       'effect_stacks_close': max(f('scala-ce'), f('scala-zio')) / min(f('scala-ce'), f('scala-zio')) < 1.5,
                       'effect_stacks_4x_classes': min(app('scala-ce'), app('scala-zio')) >= 4 * app('scala-plain'),
                       'scala_plain_rss_within_25pct': rss('scala-plain') <= 1.25 * rss('java-plain'),
                       'effect_stacks_rss_1_5x': min(rss('scala-ce'), rss('scala-zio')) >= 1.5 * rss('java-plain')},
            'rounds': START_ROUNDS, 'load_requests': START_LOAD,
            'jvm_flags': '-XX:+UseSerialGC -Xmx256m',
            'validator_selftest': selftest,
            'content_types': sorted({r['content_type'] for r in rs}),
            'median~': med,
            'runs~': rs}


AXES = {'exhaustiveness': exhaustiveness, 'footprint': footprint, 'compile_time': compile_time, 'startup': startup}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': outcome_of(a), 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    try:
        bytecode = prepare()
        out = [row(k, fn(bytecode)) for k, fn in AXES.items() if only in (None, k)]
    finally:
        subprocess.run(['docker', 'rm', '-f', NAME], stdin=subprocess.DEVNULL, capture_output=True)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
