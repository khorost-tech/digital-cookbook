"""Прогон осей статьи 8 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py fat_jar      → одна ось (после подготовки), только вывод строки

Сборка — sbt 1.13.0 в сборочном контейнере стенда (../Dockerfile.build); проекты статьи: pack/ (модули сервиса с
плагинами упаковки и зонды), zinc/ (копии domain и web-http4s для правок), cross/ (кросс-версии). Native image —
GraalVM CE 25.4.4.1.1 (JDK 25.0.4.1), запуск и замеры — Temurin 25.0.4.1, образы — поверх Ubuntu 24.04. Все
контейнеры, сеть и образы стенда — с литеральными именами scala-pack-*, удаляются по имени, в том числе при сбое.
Времена, память и размеры, меняющиеся от запуска к запуску, помечены «~».
"""
import gzip
import hashlib
import io
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
OUT = ROOT / 'out'
W = '/work/08-build'                     # каталог статьи внутри контейнеров (смонтирована вся deep-dive)
BUILD_IMAGE = 'scala-stand-build:local'
JDK = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
GRAAL = 'ghcr.io/graalvm/native-image-community@sha256:603a9397a4803115708ec69d19bb3d161187cfb6d394010bf707d1e84ed8a146'
UBUNTU = 'ubuntu@sha256:534baea6a22c03a63003dbc8dbe78fe34bc0d7e595d9a9dc9834884ff530eb55'
SBT_CONTAINER, SERVER_CONTAINER = 'scala-pack-sbt', 'scala-pack-server'
NATIVE_CONTAINER, JVM_CONTAINER = 'scala-pack-native', 'scala-pack-jvm'
IMG_CONTAINER, CLIENT_CONTAINER = 'scala-pack-img', 'scala-pack-client'
CONTAINERS = [SBT_CONTAINER, SERVER_CONTAINER, NATIVE_CONTAINER, JVM_CONTAINER, IMG_CONTAINER, CLIENT_CONTAINER]
NETWORK = 'scala-pack-net'
IMAGES = ['scala-pack-runtime:local', 'scala-pack-layered-a1:local', 'scala-pack-layered-a2:local',
          'scala-pack-layered-t1:local', 'scala-pack-layered-t2:local', 'scala-pack-fat-t:local', 'scala-pack-native:local',
          'scala-pack-layered-m:local', 'scala-pack-fat-m:local', 'scala-pack-native-m:local', 'scala-pack-preflight:local']
PROBE = ('sbt 1.13.0, Scala 3.9.0, sbt-assembly 2.5.0, sbt-native-packager 1.13.0; JDK 25.0.4.1 (Temurin), '
         'GraalVM CE 25.4.4.1.1; замеры старта — 2 CPU, 2 ГБ, native image — 4 CPU, 6 ГБ')
ROUNDS, LOAD = 6, 1000
JVM_FLAGS = '-XX:+UseSerialGC -Xmx256m'
SERVICES = [('plain', 'walked'), ('web-http4s', 'created'), ('web-zio', 'created')]
STAGE = ROOT / 'pack/web-http4s/target/docker/stage'
STEP_TIMEOUT = 1800
REMOVE_TIMEOUT = 60


def jar(variant, module):
    return '%s/out/%s/%s-assembly-0.1.0-SNAPSHOT.jar' % (W, variant, module)


def run(argv, check=True, timeout=STEP_TIMEOUT, env=None):
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, **(env or {})))
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def remove(*names):
    """Удаляет контейнеры стенда. Отсутствие контейнера — норма; любая другая ошибка или таймаут — сбой стенда."""
    for n in names:
        assert n in CONTAINERS
        try:
            p = subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                               timeout=REMOVE_TIMEOUT)
        except subprocess.TimeoutExpired:
            raise SystemExit('docker rm -f %s: не уложился в %d с — контейнер может остаться' % (n, REMOVE_TIMEOUT))
        if p.returncode and 'No such container' not in p.stderr:
            raise SystemExit('docker rm -f %s → %d: %s — контейнер может остаться' % (n, p.returncode, p.stderr.strip()))


def cleanup():
    remove(*CONTAINERS)
    for argv in (['docker', 'network', 'rm', NETWORK], ['docker', 'image', 'rm', '-f', *IMAGES]):
        p = run(argv, check=False, timeout=REMOVE_TIMEOUT)
        if p.returncode and 'not found' not in p.stderr and 'No such' not in p.stderr:
            raise SystemExit('%s → %d: %s' % (' '.join(argv), p.returncode, p.stderr.strip()))


def sbt(project, *commands, env=None, check=True):
    """sbt -batch в сборочном контейнере; (код выхода, весь вывод). Контейнер именованный — удаляется и по таймауту."""
    remove(SBT_CONTAINER)
    env = env or {}
    argv = ['docker', 'run', '--rm', '--name', SBT_CONTAINER, '-v', '%s:/work' % DEEP, '-w', '%s/%s' % (W, project),
            '-v', 'scala-stand-cache:/root/.cache', '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt']
    for k, v in env.items():
        argv += ['-e', '%s=%s' % (k, v)]
    argv += [BUILD_IMAGE, 'sbt', '-batch', '-Dsbt.io.implicit.relative.glob.conversion=allow', *commands]
    try:
        p = run(argv, check=False)
    finally:
        remove(SBT_CONTAINER)
    if check and p.returncode:
        raise SystemExit('sbt %s → %d\n%s' % (' '.join(commands), p.returncode, (p.stdout + p.stderr)[-4000:]))
    return p.returncode, p.stdout + p.stderr


def daemon(name, image, cpus, memory, workdir, *extra):
    remove(name)
    run(['docker', 'run', '-d', '--name', name, '--cpus', cpus, '--memory', memory, '-v', '%s:/work' % DEEP,
         '-w', workdir, *extra, '--entrypoint', 'sleep', image, 'infinity'])


def ex(name, script, check=True, timeout=STEP_TIMEOUT):
    p = run(['docker', 'exec', name, 'bash', '-c', script], check=False, timeout=timeout)
    if check and p.returncode:
        raise SystemExit('%s: %s → %d\n%s' % (name, script[:200], p.returncode, (p.stdout + p.stderr)[-3000:]))
    return p


def rows_of(text):
    return [json.loads(line) for line in text.splitlines() if line.startswith('{')]


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def host(path):
    """Путь внутри контейнера (/work/08-build/...) → путь на хосте."""
    return ROOT / path[len(W) + 1:]


def preflight():
    """До длинной серии: сборщик Buildx должен экспортировать OCI и видеть образ из локального хранилища Docker."""
    ctx = OUT / 'preflight'
    ctx.mkdir(parents=True, exist_ok=True)
    (ctx / 'Dockerfile').write_text('FROM %s\n' % UBUNTU)
    run(['docker', 'build', '-q', '-t', 'scala-pack-preflight:local', str(ctx)])
    (ctx / 'Dockerfile').write_text('FROM scala-pack-preflight:local\nLABEL preflight=1\n')
    p = run(['docker', 'buildx', 'build', '-q', '--provenance=false', '--sbom=false',
             '--output', 'type=oci,dest=%s,rewrite-timestamp=true' % (ctx / 'probe.tar'), str(ctx)], check=False)
    if p.returncode:
        raise SystemExit('Buildx не подходит стенду: нужен сборщик с OCI-экспортом, видящий локальные образы '
                         '(драйвер docker с хранилищем containerd, см. README).\n' + p.stderr[-1500:])


def prepare():
    if run(['docker', 'image', 'inspect', BUILD_IMAGE], check=False).returncode:   # сборочный образ статей 1–7
        run(['docker', 'build', '-q', '-t', BUILD_IMAGE, '-f', str(DEEP / 'Dockerfile.build'), str(DEEP)])
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / 'careful').mkdir(parents=True)
    preflight()
    sbt('pack', 'clean', 'plain/assembly', 'web-http4s/assembly', 'web-zio/assembly', 'probe/assembly',
        'web-http4s/package', 'web-http4s/Docker/stage', env={'MERGE': 'careful'})
    for m in ('plain', 'web-http4s', 'web-zio', 'probe'):
        shutil.copy(ROOT / 'pack' / m / 'target/scala-3.9.0' / ('%s-assembly-0.1.0-SNAPSHOT.jar' % m), OUT / 'careful')
    shutil.copy(ROOT / 'pack/web-http4s/target/scala-3.9.0/web-http4s_3-0.1.0-SNAPSHOT.jar', OUT / 'careful')
    shutil.copytree(STAGE, OUT / 'stage')   # раскладка образа по слоям: оси fat_jar и images чистят target
    # Runtime-classpath зондов — для подсчёта источников reference.conf.
    run(['docker', 'run', '--rm', '-v', '%s:/work' % DEEP, '-w', W + '/pack', '-v', 'scala-stand-cache:/root/.cache',
         '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt', '--entrypoint', 'bash', BUILD_IMAGE, '-c',
         'sbt -batch -Dsbt.io.implicit.relative.glob.conversion=allow "export probe/Runtime/fullClasspath" | tail -1 '
         '| tr ":" "\\n" | grep "\\.jar$" > /tmp/cp && mkdir -p ../out/probe-cp && xargs -a /tmp/cp cp -t ../out/probe-cp'])


# ---------------------------------------------------------------- sbt: пакетный режим против клиента сервера

def compiled(text):
    """{проект: число исходников} из строк «compiling N Scala source(s) to .../<проект>/target/...»."""
    out = {}
    for n, proj in re.findall(r'compiling (\d+) Scala sources? to /work/08-build/zinc/(\w+)/target', text):
        out[proj] = out.get(proj, 0) + int(n)
    return out


def fresh_zinc():
    z = OUT / 'zinc'
    if z.exists():
        shutil.rmtree(z)
    (z / 'domain').mkdir(parents=True)
    (z / 'web').mkdir()
    shutil.copy(DEEP / 'service/domain/src/main/scala/shop/Domain.scala', z / 'domain')
    for f in sorted((DEEP / 'service/web-http4s/src/main/scala/shop/webce').glob('*.scala')):
        shutil.copy(f, z / 'web')
    for t in (ROOT / 'zinc').glob('*/target'):
        shutil.rmtree(t)


def timed(script):
    """Команда в контейнере сервера sbt со временем, измеренным внутри контейнера: (мс, вывод)."""
    p = ex(SERVER_CONTAINER, 's=$(date +%%s%%N); %s 2>&1; rc=$?; e=$(date +%%s%%N); echo "@@ms $(( (e-s)/1000000 )) rc $rc"' % script)
    m = re.search(r'@@ms (\d+) rc (\d+)', p.stdout)
    if int(m.group(2)):
        raise SystemExit('%s → %s\n%s' % (script, m.group(2), p.stdout[-3000:]))
    return int(m.group(1)), p.stdout


def sbt_server():
    fresh_zinc()
    daemon(SERVER_CONTAINER, BUILD_IMAGE, '4', '4g', W + '/zinc', '-v', 'scala-stand-cache:/root/.cache',
           '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt')
    batch = 'sbt -batch -Dsbt.io.implicit.relative.glob.conversion=allow'
    clean_ms, clean_out = timed(batch + ' clean web/compile')
    start_ms, start_out = timed('sbt --client -Dsbt.io.implicit.relative.glob.conversion=allow web/compile')
    runs = {'batch': [], 'client': []}
    for r in range(4):
        for kind in (('batch', 'client') if r % 2 == 0 else ('client', 'batch')):
            ms, out = timed((batch if kind == 'batch' else 'sbt --client') + ' web/compile')
            runs[kind].append({'ms': ms, 'compiled': compiled(out)})
    timed('sbt --client shutdown')
    remove(SERVER_CONTAINER)
    med = {k: statistics.median(x['ms'] for x in v) for k, v in runs.items()}
    return {'actual': {'clean_compiles_both': compiled(clean_out) == {'domain': 1, 'web': 4},
                       'noop_compiles_nothing': all(x['compiled'] == {} for v in runs.values() for x in v)
                                                and compiled(start_out) == {},
                       'client_5x_faster_than_batch': med['client'] * 5 <= med['batch']},
            'rounds': 4, 'clean_ms~': clean_ms, 'server_start_ms~': start_ms, 'median_ms~': med, 'runs~': runs}


# ---------------------------------------------------------------- Zinc: что перекомпилируется после правки

DOMAIN = OUT / 'zinc/domain/Domain.scala'
ZINC_STEPS = [  # шаг, что ищется, на что заменяется
    ('body', 's"expected $exp cents, got $act"', 's"expected $exp cents, got $act cents"'),
    ('make_inline', '  def describe(r: Rejection): String = r match', '  inline def describe(r: Rejection): String = r match'),
    ('inline_body', 's"expected $exp cents, got $act cents"', 's"expected $exp cents, but got $act cents"'),
    ('unused_public_method', '  def totalCents: Long = lines.map(l => l.qty * l.priceCents).sum\n',
     '  def totalCents: Long = lines.map(l => l.qty * l.priceCents).sum\n  def itemCount: Int = lines.map(_.qty).sum\n'),
    ('new_enum_case', '  case Invalid(message: String)\n', '  case Invalid(message: String)\n  case Timeout(seconds: Int)\n'),
]


def tasty_stamps():
    base = ROOT / 'zinc/web/target/scala-3.9.0/classes'
    return {str(p.relative_to(base)): p.stat().st_mtime_ns for p in base.rglob('*.tasty')}


def warnings(text):
    return sorted({'%s:%s' % (Path(f).name, line) for f, line in re.findall(r'Warning: (/\S+?\.scala):(\d+):', text)})


def zinc():
    fresh_zinc()
    daemon(SERVER_CONTAINER, BUILD_IMAGE, '4', '4g', W + '/zinc', '-v', 'scala-stand-cache:/root/.cache',
           '-v', 'scala-stand-ivy:/root/.ivy2', '-v', 'scala-stand-sbt:/root/.sbt')
    _, first = timed('sbt --client -Dsbt.io.implicit.relative.glob.conversion=allow web/compile')
    steps = {'initial': {'compiled': compiled(first)}}
    _, noop = timed('sbt --client web/compile')
    steps['noop'] = {'compiled': compiled(noop)}
    for name, anchor, repl in ZINC_STEPS:
        src = DOMAIN.read_text()
        if src.count(anchor) != 1:
            raise SystemExit('zinc: нет единственного места для правки %s' % name)
        before = tasty_stamps()
        time.sleep(1.1)                     # отметки времени файлов — с запасом на грубое разрешение
        DOMAIN.write_text(src.replace(anchor, repl))
        ms, out = timed('sbt --client web/compile')
        after = tasty_stamps()
        steps[name] = {'compiled': compiled(out), 'web_tasty_changed': sorted(k for k in after if before.get(k) != after[k]),
                       'warnings': warnings(out), 'inline_trace': 'This location contains code that was inlined from Domain.scala' in out,
                       'ms~': ms}
    timed('sbt --client shutdown')
    remove(SERVER_CONTAINER)
    web = lambda s: steps[s]['compiled'].get('web', 0)
    dom = lambda s: steps[s]['compiled'].get('domain', 0)
    return {'actual': {'noop_compiles_nothing': steps['noop']['compiled'] == {},
                       'body_change_domain_only': dom('body') == 1 and web('body') == 0,
                       'inline_body_recompiles_caller': dom('inline_body') == 1 and web('inline_body') >= 1
                                                        and 'shop/webce/Main.tasty' in steps['inline_body']['web_tasty_changed'],
                       'unused_public_method_domain_only': dom('unused_public_method') == 1 and web('unused_public_method') == 0,
                       'new_case_warns_at_inlined_call_site': web('new_enum_case') >= 1
                                                              and steps['new_enum_case']['warnings'] == ['Domain.scala:67', 'Main.scala:53']
                                                              and steps['new_enum_case']['inline_trace']},
            'steps': steps}


# ---------------------------------------------------------------- кросс-версии

def cross():
    res = {}
    for key, cmd in (('legacy', 'legacy/compile'), ('legacy_unsafe', 'legacyUnsafe/compile'), ('legacy37', 'legacy37/run'),
                     ('mixed', 'mixed/update'), ('pure', 'pure/run')):
        rc, out = sbt('cross', cmd, check=False)
        res[key] = {'rc': rc, 'out': out}
    errline = lambda key, pat: next((l.replace('[error]', '').strip() for l in res[key]['out'].splitlines() if pat in l), '')
    suffixes = sorted(m.strip() for m in re.findall(r'\[error\]\s+(\S+:\S+) _3, _2\.13', res['mixed']['out']))
    return {'actual': {'scala213_over_39_rejected_by_sbt': res['legacy']['rc'] != 0
                       and 'Expected `legacy / scalaVersion` to be 3.9.0 or later, but found 2.13.18' in res['legacy']['out'],
                       'forced_upgrade_breaks_scalac': res['legacy_unsafe']['rc'] != 0
                       and 'Unsupported Scala 3 generic tuple type' in res['legacy_unsafe']['out'],
                       'scala213_over_37_works': res['legacy37']['rc'] == 0 and '\n7200\n' in res['legacy37']['out'],
                       'mixed_suffixes_rejected': res['mixed']['rc'] != 0 and len(suffixes) >= 2 and 'io.circe:circe-core' in suffixes,
                       'single_suffix_works': res['pure']['rc'] == 0 and 'Right(' in res['pure']['out']},
            'legacy_error': errline('legacy', 'Expected `legacy / scalaVersion`'),
            'legacy_unsafe_error': errline('legacy_unsafe', 'Unsupported Scala 3 generic tuple type').split(': ', 1)[-1],
            'mixed_conflicts': suffixes}


# ---------------------------------------------------------------- fat-jar: стратегии слияния

def conflicts(text):
    """Записи, на которых споткнулось слияние, и jar'ы-источники для каждой."""
    out = {}
    for name, target in re.findall(r'Jar name = (\S+), jar org = \S+, entry target = (\S+)', text):
        out.setdefault(target, set()).add(re.sub(r'-[0-9][\w.]*\.jar$', '', name))
    return {k: sorted(v) for k, v in sorted(out.items())}


def jvm_once(expected, cmd, err='/tmp/err'):
    rows = rows_of(ex(JVM_CONTAINER, 'java -cp /tmp/h Startup once %s %s "%s"' % (expected, err, cmd)).stdout)
    return rows[0]


def jvm_container():
    daemon(JVM_CONTAINER, JDK, '2', '2g', W)
    ex(JVM_CONTAINER, 'mkdir -p /tmp/h && javac -d /tmp/h harness/Startup.java')


def fat_jar():
    default = {}
    sbt('pack', 'clean', env={'MERGE': 'default'})
    for m in ('plain', 'web-http4s', 'web-zio', 'probe'):
        rc, out = sbt('pack', m + '/assembly', env={'MERGE': 'default'}, check=False)
        default[m] = {'built': rc == 0, 'conflicts': conflicts(out)}
    (OUT / 'naive').mkdir(exist_ok=True)
    sbt('pack', 'clean', 'probe/assembly', 'web-zio/assembly', env={'MERGE': 'naive'})
    for m in ('probe', 'web-zio'):
        shutil.copy(ROOT / 'pack' / m / 'target/scala-3.9.0' / ('%s-assembly-0.1.0-SNAPSHOT.jar' % m), OUT / 'naive')
    jvm_container()
    boot = {}
    for v in ('naive', 'careful'):
        p = ex(JVM_CONTAINER, 'timeout 60 java -cp %s shop.pack.PekkoBoot' % jar(v, 'probe'), check=False)
        boot[v] = (rows_of(p.stdout) or [{}])[0]
    served = {m: jvm_once(e, 'java -jar ' + jar('careful', m)) for m, e in SERVICES}
    naive_zio = ex(JVM_CONTAINER, 'timeout 60 java -jar %s' % jar('naive', 'web-zio'), check=False)
    remove(JVM_CONTAINER)
    refs = {}
    for j in sorted((OUT / 'probe-cp').glob('*.jar')):
        with zipfile.ZipFile(j) as z:
            if 'reference.conf' in z.namelist():
                refs[j.name] = z.read('reference.conf').decode()
    merged = {v: zipfile.ZipFile(host(jar(v, 'probe'))).read('reference.conf').decode() for v in ('naive', 'careful')}
    zio = default['web-zio']['conflicts']
    return {'actual': {'default_builds_plain_and_http4s': default['plain']['built'] and default['web-http4s']['built'],
                       'default_fails_zio_on_unroll_and_netty': not default['web-zio']['built']
                       and zio.get('scala/annotation/unroll.class') == ['scala-library', 'unroll-annotation_3']
                       and 'META-INF/io.netty.versions.properties' in zio,
                       'default_fails_pekko_on_module_info': not default['probe']['built'] and 'module-info.class' in default['probe']['conflicts'],
                       'naive_pekko_fails_at_runtime': boot['naive'].get('ok') is False
                       and boot['naive'].get('root') == 'com.typesafe.config.ConfigException$Missing'
                       and "No configuration setting found for key 'pekko'" in boot['naive'].get('root_message', ''),
                       'naive_keeps_one_reference_conf': sum(merged['naive'] == t for t in refs.values()) == 1 and 'pekko {' not in merged['naive'],
                       'careful_concatenates_all': len(refs) >= 10 and all(t.strip() in merged['careful'] for t in refs.values()),
                       'naive_loses_main_class': naive_zio.returncode == 1 and 'no main manifest attribute' in naive_zio.stderr
                       and b'Main-Class: shop.webzio.Main' not in zipfile.ZipFile(host(jar('naive', 'web-zio'))).read('META-INF/MANIFEST.MF')
                       and b'Main-Class: shop.webzio.Main' in zipfile.ZipFile(host(jar('careful', 'web-zio'))).read('META-INF/MANIFEST.MF'),
                       'careful_all_work': boot['careful'].get('ok') is True and boot['careful'].get('result') == 42
                       and all(served[m] == {'served': True, 'valid': True} for m, _ in SERVICES)},
            'default': default, 'naive_zio_error': naive_zio.stderr.strip().splitlines()[0] if naive_zio.stderr.strip() else '',
            'naive_pekko': boot['naive'], 'careful_pekko': boot['careful'], 'served': served,
            'reference_conf_sources': sorted(refs), 'reference_conf_lines': {k: len(v.splitlines()) for k, v in merged.items()},
            'naive_reference_conf_from': next((k for k, t in refs.items() if t == merged['naive']), '')}


# ---------------------------------------------------------------- native image

def finished(text):
    """(секунды сборки, пиковая RSS сборщика в ГиБ) из вывода native-image."""
    m = re.search(r"Finished generating '\S+' in (?:(\d+)m )?([\d.]+)s", text)
    rss = re.search(r'Peak RSS: ([\d.]+)GiB', text)
    return (int(m.group(1) or 0) * 60 + float(m.group(2)) if m else None, float(rss.group(1)) if rss else None)


def native_build(name, args):
    p = ex(NATIVE_CONTAINER, 'native-image -J-Xmx4g %s -o %s 2>&1' % (args, name), check=False)
    seconds, rss = finished(p.stdout)
    path = OUT / 'native' / name
    return {'built': p.returncode == 0 and path.exists(), 'seconds~': seconds, 'peak_rss_gib~': rss,
            'bytes~': path.stat().st_size if path.exists() else 0}


def metadata_dirs(path):
    with zipfile.ZipFile(path) as z:
        return sorted({'/'.join(n.split('/')[2:4]) for n in z.namelist() if n.startswith('META-INF/native-image/') and n.count('/') >= 4})


def native():
    (OUT / 'native').mkdir(exist_ok=True)
    daemon(NATIVE_CONTAINER, GRAAL, '4', '6g', W + '/out/native')
    builds = {m: native_build(m, '-jar ' + jar('careful', m)) for m, _ in SERVICES}
    probe = jar('careful', 'probe')
    builds['structural'] = native_build('structural', '-cp %s shop.pack.Structural' % probe)
    builds['boot'] = native_build('boot', '-cp %s shop.pack.PekkoBoot' % probe)
    for name, main in (('structural', 'shop.pack.Structural'), ('boot', 'shop.pack.PekkoBoot')):
        ex(NATIVE_CONTAINER, 'rm -rf ../agent/%s && java -agentlib:native-image-agent=config-output-dir=../agent/%s -cp %s %s'
           % (name, name, probe, main))
        builds[name + '-agent'] = native_build(name + '-agent', '-H:ConfigurationFileDirectories=../agent/%s -cp %s %s'
                                               % (name, probe, main))
    runs = {}
    for b in ('structural', 'structural-agent', 'boot', 'boot-agent'):
        p = ex(NATIVE_CONTAINER, 'timeout 60 ./%s' % b, check=False)
        runs[b] = dict((rows_of(p.stdout) or [{}])[0], exit=p.returncode)
    jvm = {'structural': rows_of(ex(NATIVE_CONTAINER, 'java -cp %s shop.pack.Structural' % probe).stdout)[0]}
    ex(NATIVE_CONTAINER, 'mkdir -p /tmp/h && javac -d /tmp/h ../../harness/Startup.java')
    served = {m: rows_of(ex(NATIVE_CONTAINER, 'java -cp /tmp/h Startup once %s /tmp/err "./%s"' % (e, m)).stdout)[0]
              for m, e in SERVICES}
    remove(NATIVE_CONTAINER)
    agent_types = {n: len(json.loads((OUT / 'agent' / n / 'reachability-metadata.json').read_text()).get('reflection', []))
                   for n in ('structural', 'boot')}
    lib_metadata = {m: metadata_dirs(host(jar('careful', m))) for m in ('web-http4s', 'web-zio')}
    return {'actual': {'services_build_without_own_metadata': all(builds[m]['built'] for m, _ in SERVICES)
                       and all(served[m] == {'served': True, 'valid': True} for m, _ in SERVICES),
                       'libraries_ship_metadata': all(len(v) >= 1 for v in lib_metadata.values()),
                       'structural_type_needs_metadata': jvm['structural'].get('ok') is True and runs['structural'].get('ok') is False
                       and runs['structural'].get('error') == 'java.lang.NoSuchMethodException',
                       'pekko_needs_metadata': runs['boot'].get('ok') is False and runs['boot']['exit'] == 1
                       and runs['boot'].get('props_init', '').startswith('java.lang.IllegalArgumentException: no matching constructor found on class org.apache.pekko.actor.Props$EmptyActor'),
                       'agent_metadata_fixes_both': runs['structural-agent'].get('ok') is True and runs['structural-agent'].get('units') == 3
                       and runs['boot-agent'].get('ok') is True and runs['boot-agent'].get('result') == 42
                       and runs['boot-agent'].get('props_init') == 'ok'},
            'builds': builds, 'runs': runs,
            'agent_reflection_entries': agent_types, 'library_metadata': lib_metadata}


# ---------------------------------------------------------------- старт: JVM, AOT-кеш, native image

def complete_series(rows, names, rounds, load):
    """Ровно одна запись на пару «вариант × раунд», у каждой — полная серия запросов."""
    keys = sorted((r['variant'], r['round']) for r in rows)
    return keys == sorted((n, i) for n in names for i in range(rounds)) and all(r['load'] == load for r in rows)


def startup():
    jvm_container()
    ex(JVM_CONTAINER, 'mkdir -p out/aot')
    aot = {}
    for m, _ in SERVICES:
        ex(JVM_CONTAINER, 'rm -f out/aot/%s.aot && java -cp /tmp/h Startup train 500 "java -XX:AOTCacheOutput=out/aot/%s.aot %s -jar %s"'
           % (m, m, JVM_FLAGS, jar('careful', m)))
        aot[m] = (OUT / 'aot' / ('%s.aot' % m)).stat().st_size
    variants = []
    for m, e in SERVICES:
        variants += ['%s-jvm|%s|java %s -jar %s' % (m, e, JVM_FLAGS, jar('careful', m)),
                     # AOTMode=on: если кеш не подходит (другой classpath, JVM, флаги), JVM не стартует — замер падает.
                     '%s-aot|%s|java -XX:AOTMode=on -XX:AOTCache=out/aot/%s.aot %s -jar %s' % (m, e, m, JVM_FLAGS, jar('careful', m)),
                     '%s-native|%s|out/native/%s' % (m, e, m)]
    rs = rows_of(ex(JVM_CONTAINER, 'java -cp /tmp/h Startup run %d %d %s' % (ROUNDS, LOAD, ' '.join("'%s'" % v for v in variants))).stdout)
    remove(JVM_CONTAINER)
    by = {}
    for r in rs:
        by.setdefault(r['variant'], []).append(r)
    med = {n: {'first_ms': statistics.median(x['first_ms'] for x in xs),
               'rss_first_mb': round(statistics.median(x['rss_first_kb'] for x in xs) / 1024, 1),
               'rss_load_mb': round(statistics.median(x['rss_load_kb'] for x in xs) / 1024, 1),
               'load_ms': statistics.median(x['load_ms'] for x in xs)} for n, xs in by.items()}
    f = lambda n: med[n]['first_ms']
    rss = lambda n: med[n]['rss_load_mb']
    names = [v.split('|')[0] for v in variants]
    return {'actual': {'all_valid': complete_series(rs, names, ROUNDS, LOAD) and all(r['first_valid'] and r['bad'] == 0 for r in rs),
                       'aot_cache_under_0_7_jvm': all(f(m + '-aot') <= 0.7 * f(m + '-jvm') for m, _ in SERVICES),
                       'native_under_0_25_jvm': all(f(m + '-native') <= 0.25 * f(m + '-jvm') for m, _ in SERVICES),
                       'native_rss_under_0_6_jvm': all(rss(m + '-native') <= 0.6 * rss(m + '-jvm') for m, _ in SERVICES)},
            'rounds': ROUNDS, 'load_requests': LOAD, 'jvm_flags': JVM_FLAGS, 'aot_cache_bytes~': aot,
            'median~': med, 'runs~': rs}


# ---------------------------------------------------------------- lazy val старых Scala 3 и sun.misc.Unsafe на JDK 25

UNSAFE_WARNING = 'sun.misc.Unsafe::objectFieldOffset has been called by scala.runtime.LazyVals$'


def old_lazy_classes(path):
    """Классы с lazy val старой схемы (LazyVals.getOffsetStatic → Unsafe.objectFieldOffset), без самого LazyVals."""
    with zipfile.ZipFile(path) as z:
        return sum(1 for n in z.namelist() if n.endswith('.class') and not n.startswith('scala/runtime/LazyVals')
                   and b'getOffsetStatic' in z.read(n))


def unsafe():
    jvm_container()
    res = {}
    for mode, flag in (('default', ''), ('deny', '--sun-misc-unsafe-memory-access=deny ')):
        for m, e in SERVICES:
            r = jvm_once(e, 'java %s-jar %s' % (flag, jar('careful', m)), err='/tmp/err-%s-%s' % (m, mode))
            err = ex(JVM_CONTAINER, 'cat /tmp/err-%s-%s' % (m, mode)).stdout
            res['%s-%s' % (m, mode)] = dict(r, warning=UNSAFE_WARNING in err,
                                            cause='UnsupportedOperationException: objectFieldOffset' in err)
        for main in ('PekkoBoot', 'Lazy'):
            p = ex(JVM_CONTAINER, 'timeout 60 java %s-cp %s shop.pack.%s' % (flag, jar('careful', 'probe'), main), check=False)
            row = (rows_of(p.stdout) or [{}])[0]
            res['%s-%s' % (main.lower(), mode)] = {'ok': row.get('ok'), 'exit': p.returncode, 'warning': UNSAFE_WARNING in p.stderr,
                                                   'root': row.get('root', ''), 'root_message': row.get('root_message', '')}
    remove(JVM_CONTAINER)
    lib = sorted((OUT / 'stage').glob('*/opt/docker/lib/*.jar'))
    per_jar = {j.name: old_lazy_classes(j) for j in lib}
    with zipfile.ZipFile(host(jar('careful', 'probe'))) as z:
        holder = z.read('shop/pack/Lazy$Holder.class')
    up = lambda k: res[k].get('served') is True and res[k].get('valid') is True
    libs = ('web-http4s', 'web-zio')
    return {'actual': {'plain_silent': up('plain-default') and not res['plain-default']['warning'],
                       'library_stacks_warn': all(up(m + '-default') and res[m + '-default']['warning'] for m in libs)
                       and res['pekkoboot-default']['ok'] is True and res['pekkoboot-default']['warning'],
                       'deny_breaks_library_stacks': all(res[m + '-deny'].get('served') is False and res[m + '-deny']['cause'] for m in libs)
                       and res['pekkoboot-deny']['ok'] is False
                       and 'java.lang.UnsupportedOperationException: objectFieldOffset' in res['pekkoboot-deny']['root_message'],
                       'own_scala39_code_survives_deny': up('plain-deny') and res['lazy-deny']['ok'] is True
                       and b'VarHandle' in holder and b'getOffsetStatic' not in holder,
                       'old_lazy_vals_in_libraries': sum(1 for n in per_jar.values() if n) >= 5
                       and per_jar['domain.domain-0.1.0-SNAPSHOT.jar'] == 0 and per_jar['web-http4s.web-http4s-0.1.0-SNAPSHOT.jar'] == 0},
            'runs': res, 'http4s_jars': len(per_jar), 'http4s_jars_with_old_lazy_vals': {k: v for k, v in per_jar.items() if v}}


# ---------------------------------------------------------------- образы: слои, воспроизводимость, размер, пользователь

def build_image(tag, context, dockerfile=None, rewrite=False):
    if rewrite:
        argv = ['docker', 'buildx', 'build', '-q', '--no-cache', '--build-arg', 'SOURCE_DATE_EPOCH=0',
                '--output', 'type=docker,name=%s,rewrite-timestamp=true' % tag]
    else:
        argv = ['docker', 'build', '-q', '--no-cache', '-t', tag]
    if dockerfile:
        argv += ['-f', str(dockerfile)]
    run(argv + [str(context)])
    return json.loads(run(['docker', 'image', 'inspect', tag, '--format', '{{json .RootFS.Layers}}']).stdout)


def oci(name, context, dockerfile=None):
    """Образ в OCI-архив (gzip, SOURCE_DATE_EPOCH, rewrite-timestamp, без аттестаций): дайджест манифеста и сжатые слои."""
    dest = OUT / 'oci' / (name + '.tar')
    dest.parent.mkdir(exist_ok=True)
    argv = ['docker', 'buildx', 'build', '-q', '--no-cache', '--provenance=false', '--sbom=false', '--build-arg', 'SOURCE_DATE_EPOCH=0',
            '--output', 'type=oci,dest=%s,rewrite-timestamp=true,compression=gzip,force-compression=true' % dest]
    if dockerfile:
        argv += ['-f', str(dockerfile)]
    run(argv + [str(context)])
    with tarfile.open(dest) as t:
        blob = lambda digest: json.loads(t.extractfile('blobs/sha256/' + digest.split(':')[1]).read())
        desc = json.loads(t.extractfile('index.json').read())['manifests'][0]
        while desc['mediaType'].endswith('image.index.v1+json'):
            desc = blob(desc['digest'])['manifests'][0]
        manifest = blob(desc['digest'])
    return {'manifest': desc['digest'], 'layers': [{'digest': l['digest'], 'size': l['size']} for l in manifest['layers']]}


def shadow_lastchg(archive, user):
    """Поле «дата смены пароля» (номер дня от эпохи) пользователя в /etc/shadow из слоёв OCI-архива."""
    with tarfile.open(archive) as t:
        blob = lambda digest: t.extractfile('blobs/sha256/' + digest.split(':')[1]).read()
        desc = json.loads(t.extractfile('index.json').read())['manifests'][0]
        for layer in json.loads(blob(desc['digest']))['layers']:
            with tarfile.open(fileobj=io.BytesIO(gzip.decompress(blob(layer['digest'])))) as lt:
                for n in lt.getnames():
                    if n.endswith('etc/shadow'):
                        for line in lt.extractfile(n).read().decode().splitlines():
                            if line.startswith(user + ':'):
                                return int(line.split(':')[2])
    raise SystemExit('images: нет записи %s в /etc/shadow' % user)


def changed(a, b):
    """Номера слоёв (с 1), чьи дайджесты различаются, и их сжатый размер во втором образе."""
    idx = [i for i, (x, y) in enumerate(zip(a['layers'], b['layers'])) if x['digest'] != y['digest']]
    if len(a['layers']) != len(b['layers']):
        raise SystemExit('images: разное число слоёв')
    return {'layers': [i + 1 for i in idx], 'compressed_bytes~': sum(b['layers'][i]['size'] for i in idx)}


def native_same_way(jar_path, dest):
    """native image одним и тем же способом: один каталог, одно имя JAR и результата; бинарник — в dest/app."""
    build = OUT / 'native-build'
    if build.exists():
        shutil.rmtree(build)
    build.mkdir()
    shutil.copy(jar_path, build / 'app.jar')
    remove(NATIVE_CONTAINER)
    try:
        run(['docker', 'run', '--rm', '--name', NATIVE_CONTAINER, '--cpus', '4', '--memory', '6g', '-v', '%s:/work' % DEEP,
             '-w', W + '/out/native-build', '--entrypoint', 'native-image', GRAAL, '-J-Xmx4g', '-jar', 'app.jar', '-o', 'app'])
    finally:
        remove(NATIVE_CONTAINER)
    dest.mkdir(exist_ok=True)
    shutil.copy(build / 'app', dest / 'app')
    return dest / 'app'


def differing_bytes(a, b):
    x, y = Path(a).read_bytes(), Path(b).read_bytes()
    return abs(len(x) - len(y)) + sum(1 for p, q in zip(x, y) if p != q)


def stage_and_jars(env=None):
    """Чистая сборка образа по слоям и jar'ов web-http4s; sha256 jar'ов."""
    sbt('pack', 'clean', 'web-http4s/package', 'web-http4s/assembly', 'web-http4s/Docker/stage',
        env=dict({'MERGE': 'careful'}, **(env or {})))
    t = ROOT / 'pack/web-http4s/target/scala-3.9.0'
    return {'jar': sha256(t / 'web-http4s_3-0.1.0-SNAPSHOT.jar'), 'assembly': sha256(t / 'web-http4s-assembly-0.1.0-SNAPSHOT.jar')}


def diff(a, b):
    return [i for i, (x, y) in enumerate(zip(a, b)) if x != y] + list(range(min(len(a), len(b)), max(len(a), len(b))))


def dir_bytes(path):
    return sum(p.stat().st_size for p in Path(path).rglob('*') if p.is_file())


def images():
    p = run(['docker', 'run', '--rm', '-v', '%s:/s' % (OUT / 'stage'), JDK, 'bash', '-c',
             'jdeps --ignore-missing-deps --print-module-deps --multi-release 25 --class-path "/s/2/opt/docker/lib/*:/s/4/opt/docker/lib/*" '
             '/s/2/opt/docker/lib/*.jar /s/4/opt/docker/lib/*.jar'])
    modules = p.stdout.strip().splitlines()[-1]
    run(['docker', 'build', '-q', '-t', 'scala-pack-runtime:local', '--build-arg', 'MODULES=' + modules,
         '-f', str(ROOT / 'docker/Dockerfile.runtime'), str(ROOT / 'docker')])
    # Без управления отметками времени: две чистые сборки одного и того же.
    jars = [{'jar': sha256(OUT / 'careful/web-http4s_3-0.1.0-SNAPSHOT.jar'), 'assembly': sha256(OUT / 'careful/web-http4s-assembly-0.1.0-SNAPSHOT.jar')}]
    a1 = build_image('scala-pack-layered-a1:local', OUT / 'stage')
    jars.append(stage_and_jars())
    a2 = build_image('scala-pack-layered-a2:local', STAGE)
    # С SOURCE_DATE_EPOCH и rewrite-timestamp: ещё две чистые сборки.
    t1 = build_image('scala-pack-layered-t1:local', STAGE, rewrite=True)
    o1 = oci('layered-1', STAGE)
    jars.append(stage_and_jars())
    t2 = build_image('scala-pack-layered-t2:local', STAGE, rewrite=True)
    o2 = oci('layered-2', STAGE)
    layers = {'deps_bytes~': dir_bytes(STAGE / '2'), 'app_bytes~': dir_bytes(STAGE / '4')}
    ctx = OUT / 'ctx-fat'
    ctx.mkdir(exist_ok=True)
    shutil.copy(ROOT / 'pack/web-http4s/target/scala-3.9.0/web-http4s-assembly-0.1.0-SNAPSHOT.jar', ctx / 'app.jar')
    build_image('scala-pack-fat-t:local', ctx, ROOT / 'docker/Dockerfile.fatjar', rewrite=True)
    fat = oci('fat', ctx, ROOT / 'docker/Dockerfile.fatjar')
    fat_jar_bytes = (ctx / 'app.jar').stat().st_size
    # Native image исходного fat-jar — дважды одним способом: разница между ними — сама пересборка, без правки.
    orig_jar = OUT / 'app-orig.jar'
    shutil.copy(ctx / 'app.jar', orig_jar)
    nctx, nctx2 = OUT / 'ctx-native', OUT / 'ctx-native-2'
    native_same_way(orig_jar, nctx)
    native_same_way(orig_jar, nctx2)
    build_image('scala-pack-native:local', nctx, ROOT / 'docker/Dockerfile.native')
    nat = oci('native', nctx, ROOT / 'docker/Dockerfile.native')
    nat2 = oci('native-2', nctx2, ROOT / 'docker/Dockerfile.native')
    # Правка кода: копия domain и web-http4s сервиса с другим текстом отказа.
    mut = OUT / 'svc-mut'
    if mut.exists():
        shutil.rmtree(mut)
    for m in ('domain', 'web-http4s'):
        shutil.copytree(DEEP / 'service' / m / 'src', mut / m / 'src')
    d = mut / 'domain/src/main/scala/shop/Domain.scala'
    src = d.read_text()
    anchor = '"order has no lines"'         # текст ошибки, видимый через POST /orders
    if src.count(anchor) != 1:
        raise SystemExit('images: нет места для правки')
    d.write_text(src.replace(anchor, '"order has no order lines"'))
    stage_and_jars({'SVC': W + '/out/svc-mut'})
    build_image('scala-pack-layered-m:local', STAGE, rewrite=True)
    om = oci('layered-mut', STAGE)
    shutil.copy(ROOT / 'pack/web-http4s/target/scala-3.9.0/web-http4s-assembly-0.1.0-SNAPSHOT.jar', ctx / 'app.jar')
    build_image('scala-pack-fat-m:local', ctx, ROOT / 'docker/Dockerfile.fatjar', rewrite=True)
    fat_m = oci('fat-mut', ctx, ROOT / 'docker/Dockerfile.fatjar')
    mctx = OUT / 'ctx-native-mut'
    native_same_way(ctx / 'app.jar', mctx)
    build_image('scala-pack-native-m:local', mctx, ROOT / 'docker/Dockerfile.native')
    nat_m = oci('native-mut', mctx, ROOT / 'docker/Dockerfile.native')
    compressed = lambda o: sum(l['size'] for l in o['layers'])
    lastchg = shadow_lastchg(OUT / 'oci/layered-2.tar', 'demiourgos728')
    today = int(time.time() // 86400)
    change = {'layered': changed(o2, om), 'fat': changed(fat, fat_m), 'native': changed(nat, nat_m)}
    rebuild = {'layers': changed(nat, nat2)['layers'], 'compressed_bytes~': changed(nat, nat2)['compressed_bytes~'],
               'binary_identical': sha256(nctx / 'app') == sha256(nctx2 / 'app'),
               'differing_bytes~': differing_bytes(nctx / 'app', nctx2 / 'app'),
               'edit_differing_bytes~': differing_bytes(nctx / 'app', mctx / 'app')}
    size = lambda tag: int(run(['docker', 'image', 'inspect', tag, '--format', '{{.Size}}']).stdout)
    sizes = {'fat': size('scala-pack-fat-t:local'), 'layered': size('scala-pack-layered-t2:local'),
             'native': size('scala-pack-native:local'), 'runtime': size('scala-pack-runtime:local'), 'ubuntu': size(UBUNTU), 'jdk': size(JDK)}
    uid = {k: run(['docker', 'run', '--rm', '--entrypoint', 'id', t, '-u']).stdout.strip()
           for k, t in (('fat', 'scala-pack-fat-t:local'), ('layered', 'scala-pack-layered-t2:local'), ('native', 'scala-pack-native:local'))}
    served = {}
    OLD_MSG, NEW_MSG = 'order has no lines', 'order has no order lines'
    run(['docker', 'network', 'create', NETWORK], check=False)
    try:
        remove(CLIENT_CONTAINER)
        run(['docker', 'run', '-d', '--name', CLIENT_CONTAINER, '--network', NETWORK, '-v', '%s:/work' % DEEP, '-w', W,
             '--entrypoint', 'sleep', JDK, 'infinity'])
        ex(CLIENT_CONTAINER, 'mkdir -p /tmp/h && javac -d /tmp/h harness/Startup.java')
        for k, t, msg in (('fat', 'scala-pack-fat-t:local', OLD_MSG), ('layered', 'scala-pack-layered-t2:local', OLD_MSG), ('native', 'scala-pack-native:local', OLD_MSG),
                          ('fat_edit', 'scala-pack-fat-m:local', NEW_MSG), ('layered_edit', 'scala-pack-layered-m:local', NEW_MSG), ('native_edit', 'scala-pack-native-m:local', NEW_MSG)):
            remove(IMG_CONTAINER)
            run(['docker', 'run', '-d', '--name', IMG_CONTAINER, '--network', NETWORK, t])
            url = 'http://%s:8080/orders' % IMG_CONTAINER
            get = rows_of(ex(CLIENT_CONTAINER, 'java -cp /tmp/h Startup check %s/1 created' % url).stdout)[0]
            post = rows_of(ex(CLIENT_CONTAINER, 'java -cp /tmp/h Startup reject %s "%s"' % (url, msg)).stdout)[0]
            served[k] = {'get': get, 'reject': post, 'message': msg}
            remove(IMG_CONTAINER)
    finally:
        remove(IMG_CONTAINER, CLIENT_CONTAINER)
        run(['docker', 'network', 'rm', NETWORK], check=False)
    return {'actual': {'jars_reproducible': jars[0] == jars[1] == jars[2],
                       'layers_differ_without_timestamp_control': len(diff(a1, a2)) >= 2 and a1[:2] == a2[:2],
                       'layers_identical_with_rewrite_timestamp': t1 == t2 and o1['layers'] == o2['layers'],
                       'manifest_identical_with_rewrite_timestamp': o1['manifest'] == o2['manifest'],
                       'code_change_touches_app_layer_only': change['layered']['layers'] == [len(o2['layers'])]
                       and change['layered']['compressed_bytes~'] * 50 < o2['layers'][-2]['size'],
                       'fat_jar_change_ships_whole_jar': change['fat']['layers'] == [len(fat['layers'])],
                       'native_change_ships_whole_binary': change['native']['layers'] == [len(nat['layers'])],
                       'native_rebuild_changes_same_layer': rebuild['layers'] == change['native']['layers'] and not rebuild['binary_identical'],
                       'useradd_layer_records_build_day': today - 1 <= lastchg <= today,
                       'jlink_three_modules': modules == 'java.base,java.management,jdk.unsupported',
                       'fat_root_others_unprivileged': uid == {'fat': '0', 'layered': '1001', 'native': '1001'},
                       'all_images_serve': all(v['get'] == {'valid': True, 'status': 200} for v in served.values()),
                       'code_change_visible_through_api': all(v['reject'] == {'valid': True, 'status': 422} for v in served.values())},
            'jdeps_modules': modules, 'jar_sha256': jars[0],
            'layers_a': {'count': len(a1), 'differing': diff(a1, a2)}, 'layers_rewrite': {'count': len(t1), 'differing': diff(t1, t2)},
            'manifest_digests~': [o1['manifest'], o2['manifest']], 'useradd_lastchg~': lastchg, 'native_rebuild': rebuild,
            'code_change': change, 'layer_counts': {'layered': len(o2['layers']), 'fat': len(fat['layers']), 'native': len(nat['layers'])},
            'compressed_bytes~': {'layered': compressed(o2), 'fat': compressed(fat), 'native': compressed(nat),
                                  'layered_deps': o2['layers'][-2]['size']},
            'stage_bytes~': layers, 'fat_jar_bytes~': fat_jar_bytes, 'native_bytes~': (nctx / 'app').stat().st_size,
            'image_bytes~': sizes, 'uid': uid, 'served': served}


AXES = {'sbt_server': sbt_server, 'zinc': zinc, 'cross': cross, 'fat_jar': fat_jar, 'native': native, 'startup': startup,
        'unsafe': unsafe, 'images': images}


def row(key, data):
    a = data['actual']
    return {'kind': 'checks', 'variant': key, 'probe': PROBE, 'cmd': 'python3 scripts/run-checks.py ' + key,
            'actual': a, 'outcome': 'match' if all(a.values()) else 'mismatch', 'detail': describe(key, a),
            **{k: v for k, v in data.items() if k != 'actual'}}


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    if only and only not in AXES:
        raise SystemExit(__doc__)
    failure = None
    try:
        prepare()
        out = []
        for k, fn in AXES.items():
            # native строит бинарники, нужные startup: при запуске одной оси он идёт первым.
            if only in (None, k) or (k == 'native' and only == 'startup'):
                r = row(k, fn())
                if only in (None, k):
                    out.append(r)
    except BaseException as e:
        failure = e
        raise
    finally:
        try:
            cleanup()
        except SystemExit as e:
            if failure is None:
                raise
            print('очистка после сбоя тоже не удалась: %s' % e, file=sys.stderr)
    for r in out:
        print(json.dumps({k: r[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False))
    if only is None:
        (ROOT / 'fixtures').mkdir(exist_ok=True)
        (ROOT / 'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in out) + 'COMPLETE\n')


if __name__ == '__main__':
    main()
