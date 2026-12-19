"""Прогон осей статьи 11 → fixtures/checks.jsonl.

    python3 scripts/run-checks.py              → все оси, фикстура перезаписывается
    python3 scripts/run-checks.py rebalance    → одна ось, только вывод строки

Брокер Kafka 4.3.1 — контейнер scala-streams-kafka, потребители — scala-streams-c1 и c2, у каждого сценария своя тема и группа.
Контейнеры и сеть удаляются по имени, в том числе при сбое. Времена и счётчики, меняющиеся от запуска к запуску, — «~».
"""
import collections, json, shutil, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402
ROOT = Path(__file__).resolve().parents[1]
DEEP = ROOT.parent
OUT = ROOT / 'out'
JDK = 'eclipse-temurin@sha256:8c0a84ea11c8f6ed52600fc19f1040121f2a162998e9f50a5faebbbad9172dcc'
KAFKA_IMAGE = 'apache/kafka:4.3.1'
BUILD_IMAGE = 'scala-stand-build:local'
SBT, KAFKA, C1, C2 = 'scala-streams-sbt', 'scala-streams-kafka', 'scala-streams-c1', 'scala-streams-c2'
CONTAINERS = [SBT, KAFKA, C1, C2]
NETWORK = 'scala-streams-net'
LIBS = {'fs2': ('fs2k', 'shop.stream.Fs2Main'), 'zio': ('ziok', 'shop.stream.ZioMain'), 'pekko': ('pekkok', 'shop.stream.PekkoMain')}
N, PARTITIONS, CRASH = 1000, 4, 325
PROBE = ('Kafka 4.3.1 (KRaft, один брокер), fs2-kafka 3.9.1, zio-kafka 3.8.1, Pekko Connectors Kafka 1.2.0, Spark 4.2.0 на Scala 2.13.18; JDK 25.0.4.1; потребитель — 2 CPU')
STEP, REMOVE = 900, 60


def run(argv, check=True, timeout=STEP):
    p = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode:
        raise SystemExit('%s → %d\n%s%s' % (' '.join(argv), p.returncode, p.stdout[-3000:], p.stderr[-3000:]))
    return p


def remove(*names):
    for n in names:
        assert n in CONTAINERS
        p = subprocess.run(['docker', 'rm', '-f', n], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=REMOVE)
        if p.returncode and 'No such container' not in p.stderr:
            raise SystemExit('docker rm -f %s → %d: %s' % (n, p.returncode, p.stderr.strip()))


def cleanup():
    remove(*CONTAINERS)
    run(['docker', 'network', 'rm', NETWORK], check=False, timeout=REMOVE)


def prepare():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    remove(SBT)
    try:
        run(['docker', 'run', '--rm', '--name', SBT, '-v', '%s:/work' % DEEP, '-w', '/work/11-streams/app', '-v', 'scala-stand-cache:/root/.cache', '-v', 'scala-stand-ivy:/root/.ivy2',
             '-v', 'scala-stand-sbt:/root/.sbt', BUILD_IMAGE, 'sbt', '-batch', 'clean', 'tools/stage', 'fs2k/stage', 'ziok/stage', 'pekkok/stage', 'sparks/stage'])
    finally:
        remove(SBT)
    run(['docker', 'network', 'create', NETWORK], check=False)
    remove(KAFKA)
    run(['docker', 'run', '-d', '--name', KAFKA, '--network', NETWORK, '--cpus', '2', '--memory', '1500m', '-e', 'KAFKA_NODE_ID=1', '-e', 'KAFKA_PROCESS_ROLES=broker,controller',
         '-e', 'KAFKA_CONTROLLER_QUORUM_VOTERS=1@localhost:9093', '-e', 'KAFKA_LISTENERS=PLAINTEXT://:9092,CONTROLLER://:9093', '-e', 'KAFKA_ADVERTISED_LISTENERS=PLAINTEXT://%s:9092' % KAFKA,
         '-e', 'KAFKA_LISTENER_SECURITY_PROTOCOL_MAP=CONTROLLER:PLAINTEXT,PLAINTEXT:PLAINTEXT', '-e', 'KAFKA_CONTROLLER_LISTENER_NAMES=CONTROLLER', '-e', 'KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR=1',
         '-e', 'KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR=1', '-e', 'KAFKA_TRANSACTION_STATE_LOG_MIN_ISR=1', '-e', 'KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS=0', KAFKA_IMAGE])
    deadline = time.monotonic() + 90
    while run(['docker', 'exec', KAFKA, '/opt/kafka/bin/kafka-topics.sh', '--bootstrap-server', 'localhost:9092', '--list'], check=False, timeout=30).returncode:
        if time.monotonic() > deadline:
            raise SystemExit('брокер не поднялся')
        time.sleep(1)


def topic(name):
    run(['docker', 'exec', KAFKA, '/opt/kafka/bin/kafka-topics.sh', '--bootstrap-server', 'localhost:9092', '--create', '--topic', name, '--partitions', str(PARTITIONS), '--replication-factor', '1'])


def java(module, main, env, name=C1, timeout=120, memory='1g', flags=()):
    remove(name)
    argv = ['docker', 'run', '--rm', '--name', name, '--network', NETWORK, '--cpus', '2', '--memory', memory, '-v', '%s:/work' % DEEP, '-w', '/work/11-streams']
    for k, v in env.items():
        argv += ['-e', '%s=%s' % (k, v)]
    argv += [JDK, 'java', *flags, '-cp', 'app/%s/target/stage/lib/*' % module, main]
    try:
        return run(argv, check=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise SystemExit('%s %s: не уложился в %d с' % (main, env, timeout))
    finally:
        remove(name)


def seed(name):
    topic(name)
    p = java('tools', 'shop.stream.Seed', {'TOPIC': name, 'KEYS': '100', 'SEQS': '10'})
    if '"seeded":%d' % N not in p.stdout:
        raise SystemExit('seed: ' + p.stdout + p.stderr[-800:])


def journal(name):
    f = OUT / (name + '.log')
    return [l.strip().split(':') for l in f.read_text().splitlines()] if f.exists() else []


def tally(*names):
    rows = [r for name in names for r in journal(name)]
    ids = [(r[0], r[1]) for r in rows]
    return {'total': len(ids), 'distinct': len(set(ids))}


def probe_env(name, mode, **extra):
    return dict(TOPIC=name, GROUP='g-' + name, MODE=mode, SINK='/work/11-streams/out/%s.log' % name, IDLE_MS='12000', RUN_MS='100000', **extra)


def crash_restart(lib, mode):
    name = 'crash-%s-%s' % (lib, mode)
    seed(name)
    module, main = LIBS[lib]
    extra = {'CRASH_BEFORE': '1'} if mode == 'before' else {}
    a = java(module, main, probe_env(name, mode, CRASH_AFTER=str(CRASH), **extra))
    first = tally(name)
    b = java(module, main, probe_env(name, mode))
    t = tally(name)
    return {'crash_exit': a.returncode, 'restart_exit': b.returncode, 'first_run': first, 'after_restart~': t, 'lost': N - t['distinct'], 'duplicates~': t['total'] - t['distinct']}


def generations(group):
    log = run(['docker', 'logs', KAFKA], check=False).stdout
    return sum(1 for l in log.splitlines() if 'Stabilized group %s ' % group in l)


def slow(lib):
    name = 'slow-' + lib
    seed(name)
    module, main = LIBS[lib]
    java(module, main, probe_env(name, 'after', SLEEP_MS='150', MAX_POLL_MS='3000') | {'RUN_MS': '20000', 'IDLE_MS': '30000'})
    return {'processed~': tally(name)['distinct'], 'generations': generations('g-' + name)}


def slow_raw():
    name = 'slow-raw'
    seed(name)
    p = java('tools', 'shop.stream.RawLoop', probe_env(name, 'after', SLEEP_MS='150', MAX_POLL_MS='3000', MAX_POLL_RECORDS='30') | {'RUN_MS': '20000'})
    r = [json.loads(l) for l in p.stdout.splitlines() if l.startswith('{')]
    return {'commit_error': r[0]['commit_error'] if r else 'нет вывода: ' + p.stderr[-200:], 'generations': generations('g-' + name)}


STALL_PARTITION, STALL_OFFSET = 0, 10


def committed(group):
    """Смещения группы по данным брокера: партиция → следующее смещение (0, если фиксаций не было)."""
    p = run(['docker', 'exec', KAFKA, '/opt/kafka/bin/kafka-consumer-groups.sh', '--bootstrap-server', 'localhost:9092', '--describe', '--group', group], check=False, timeout=30)
    out = {}
    for line in p.stdout.splitlines():
        f = line.split()
        if len(f) >= 6 and f[0] == group and f[2].isdigit():
            out[int(f[2])] = int(f[3]) if f[3].isdigit() else 0
    return out


def commit_gap(lib, mode):
    """Запись 0:10 зависает; процесс останавливается снаружи, когда брокер уже показал нужное смещение; перезапуск — без зависания."""
    name = 'gap-%s-%s' % (lib, mode)
    seed(name)
    module, main = LIBS[lib]
    group = 'g-' + name
    box = {}
    def go():
        box['a'] = java(module, main, probe_env(name, mode, SLEEP_MS='100', STALL='%d:%d' % (STALL_PARTITION, STALL_OFFSET)), timeout=150)
    t = threading.Thread(target=go)
    t.start()
    deadline, seen = time.monotonic() + 60, {}
    while time.monotonic() < deadline:
        seen = committed(group)
        if mode == 'unordered' and seen.get(STALL_PARTITION, 0) > STALL_OFFSET:
            break
        if mode != 'unordered' and any(seen.values()):
            time.sleep(8)                                    # время обойти зависшую запись, если режим это позволяет
            seen = committed(group)
            break
        time.sleep(0.3)
    remove(C1)
    t.join()
    def stalled():
        return any((int(r[0]), int(r[1])) == (STALL_PARTITION, STALL_OFFSET) for r in journal(name))
    first, stalled_first = tally(name), stalled()
    b = java(module, main, probe_env(name, mode))
    t2 = tally(name)
    return {'kill_exit': box['a'].returncode, 'restart_exit': b.returncode, 'committed_at_kill~': seen.get(STALL_PARTITION, 0), 'stalled_before_kill': stalled_first, 'stalled_after_restart': stalled(),
            'first_run~': first, 'after_restart~': t2, 'restart_processed~': t2['total'] - first['total'], 'lost~': N - t2['distinct']}


def out_of_order(name):
    last, bad = {}, 0
    for p, o, k, v in journal(name):
        if int(v) < last.get(k, -1):
            bad += 1
        last[k] = max(int(v), last.get(k, -1))
    return bad


def ordering(lib, mode):
    name = 'order-%s-%s' % (lib, mode)
    seed(name)
    module, main = LIBS[lib]
    java(module, main, probe_env(name, mode, JITTER_MS='8'))
    return {'distinct': tally(name)['distinct'], 'out_of_order~': out_of_order(name)}


def handover(name):
    """Разбор повторов по журналам двух потребителей и подтверждённым фиксациям. Событий revoke и assign стенд не пишет."""
    reads, commits = {}, {}
    for c in 'ab':
        for r in journal('%s-%s' % (name, c)):
            reads.setdefault(int(r[0]), []).append((c, int(r[1]), int(r[4])))
        f = OUT / ('%s-%s.commits' % (name, c))
        for l in (f.read_text().splitlines() if f.exists() else []):
            ms, p, o = l.split(':')
            commits.setdefault(int(p), []).append((int(ms), int(o)))
    other, same, shared, runs, at_commit = 0, 0, 0, 0, 0
    for p, rows in reads.items():
        shared += len({c for c, _, _ in rows}) == 2
        by_offset = {}
        for c, o, _ in rows:
            by_offset.setdefault(o, collections.Counter())[c] += 1
        for readers in by_offset.values():                   # A, A, B: один повтор тем же экземпляром и один другим
            same += sum(n - 1 for n in readers.values())
            other += len(readers) - 1
        for c in 'ab':                                       # чтение партиции начинается заново, когда смещение не растёт
            prev = None
            for rc, o, t in rows:
                if rc != c:
                    continue
                if prev is None or o <= prev:
                    runs += 1
                    at_commit += o == 0 or any(co == o and ms <= t for ms, co in commits.get(p, ()))
                prev = o
    return {'partitions_two_consumers~': shared, 'dup_two_consumers~': other, 'dup_same_consumer~': same, 'read_runs~': runs, 'runs_from_commit~': at_commit}


def rebalance(lib):
    name = 'rebalance-' + lib
    seed(name)
    module, main = LIBS[lib]
    res = {}
    def go(n, key):
        env = probe_env(name, 'after', SLEEP_MS='15', TRACE='1') | {'SINK': '/work/11-streams/out/%s-%s.log' % (name, key), 'COMMITS': '/work/11-streams/out/%s-%s.commits' % (name, key)}
        res[key] = java(module, main, env, name=n, timeout=150).returncode
    a = threading.Thread(target=go, args=(C1, 'a'))
    a.start()
    time.sleep(5)
    go(C2, 'b')
    a.join()
    t = tally(name + '-a', name + '-b')
    return {'exit': res, 'after~': t, 'lost': N - t['distinct'], 'duplicates~': t['total'] - t['distinct'], 'generations~': generations('g-' + name), **handover(name)}


SPARK_FLAGS = (ROOT.parent / '07-spark/jvm-opts').read_text().split()


def spark(mode, name, **env):
    p = java('sparks', 'shop.stream.Stream', dict(MODE=mode, TOPIC=name, DIR='/work/11-streams/out/spark-' + name, **env), timeout=240, memory='3g', flags=SPARK_FLAGS)
    rows = [json.loads(l) for l in p.stdout.splitlines() if l.startswith('{')]
    return p, (rows[0] if rows else {})


def spark_file():
    name = 'spark-file'
    seed(name)
    meta = OUT / ('spark-%s/data/_spark_metadata' % name)
    box = {}
    def go():
        box['p'], _ = spark('file', name, RUN_MS='90000', PER_TRIGGER='50')
    t = threading.Thread(target=go)
    t.start()
    deadline = time.monotonic() + 120
    while not (meta.exists() and len([f for f in meta.iterdir() if f.name.isdigit()]) >= 3):
        if time.monotonic() > deadline:
            raise SystemExit('spark file: нет батчей')
        time.sleep(0.2)
    batches_at_kill = len([f for f in meta.iterdir() if f.name.isdigit()])
    remove(C1)                                           # аварийная остановка драйвера в середине потока
    t.join()
    _, _x = spark('drain', name, PER_TRIGGER='50')
    _, c = spark('count', name)
    return {'batches_at_kill~': batches_at_kill, 'rows': c.get('rows'), 'distinct': c.get('distinct')}


def spark_foreach():
    name = 'spark-foreach'
    seed(name)
    sink = '/work/11-streams/out/%s.log' % name
    a, _ = spark('foreach', name, SINK=sink, CRASH_BATCH='2')
    first = tally(name)
    b, _ = spark('foreach', name, SINK=sink)
    t = tally(name)
    return {'crash_exit': a.returncode, 'restart_exit': b.returncode, 'first_run': first, 'after_restart': t, 'lost': N - t['distinct'], 'duplicates': t['total'] - t['distinct']}


def spark_foreach_batch_id():
    name = 'spark-foreach-id'
    seed(name)
    sink = '/work/11-streams/out/%s.log' % name
    a, _ = spark('foreach-batch-id', name, SINK=sink, CRASH_BATCH='2')
    retried = OUT / (name + '.log-2')
    before = retried.stat().st_mtime_ns if retried.exists() else None
    b, _ = spark('foreach-batch-id', name, SINK=sink)
    ids = [tuple(l.split(':')[:2]) for f in sorted(OUT.glob(name + '.log-*')) for l in f.read_text().splitlines()]
    return {'crash_exit': a.returncode, 'restart_exit': b.returncode, 'retried_batch_replaced': before is not None and retried.stat().st_mtime_ns != before, 'total': len(ids), 'distinct': len(set(ids))}


def spark_watermark(mode):
    name = 'spark-' + mode
    topic(name)
    out = []
    for ev in ('2026-01-01T12:00:30', '2026-01-01T12:05:00', '2026-01-01T12:00:40'):
        java('tools', 'shop.stream.Events', {'TOPIC': name, 'EVENTS': ev})
        _, r = spark(mode, name)
        out.append(r)
    return out


def at_least_once():
    r = {lib: crash_restart(lib, 'after') for lib in LIBS}
    return {'actual': {'no_loss_commit_after': all(v['crash_exit'] == 137 and v['restart_exit'] == 0 and v['first_run'] == {'total': CRASH, 'distinct': CRASH} and v['lost'] == 0 for v in r.values()),
                       'duplicates_after_crash': all(v['duplicates~'] >= 1 for v in r.values())},
            'cases': r, 'records': N}


def at_most_once():
    r = {lib: crash_restart(lib, 'before') for lib in ('fs2', 'zio')}
    return {'actual': {'commit_before_loses_record': all(v['crash_exit'] == 137 and v['restart_exit'] == 0 and v['lost'] == 1 and v['duplicates~'] == 0 for v in r.values())}, 'cases': r}


def backpressure():
    raw = slow_raw()
    r = {lib: slow(lib) for lib in LIBS}
    return {'actual': {'raw_loop_kicked_from_group': raw['commit_error'] == 'CommitFailedException',
                       'libraries_stay_in_group': all(v['processed~'] >= 100 and v['generations'] == 1 for v in r.values())},
            'raw': raw, 'cases': r, 'sleep_ms': 150, 'max_poll_ms': 3000, 'run_ms': 20000}


ORDER_CASES = [('fs2', 'partitioned', True), ('zio', 'partitioned', True), ('pekko', 'after', True), ('fs2', 'unordered', False), ('zio', 'unordered', False), ('pekko', 'unordered', False)]


def ordering_axis():
    r = {'%s-%s' % (lib, mode): ordering(lib, mode) for lib, mode, _ in ORDER_CASES}
    ok = [k for k in ('%s-%s' % (l, m) for l, m, kept in ORDER_CASES if kept)]
    bad = [k for k in ('%s-%s' % (l, m) for l, m, kept in ORDER_CASES if not kept)]
    return {'actual': {'complete': all(v['distinct'] == N for v in r.values()),
                       'per_key_order_kept': all(r[k]['out_of_order~'] == 0 for k in ok),
                       'unordered_breaks_order': all(r[k]['out_of_order~'] > 0 for k in bad)}, 'cases': r}


GAP_CASES = [('fs2', 'unordered'), ('zio', 'unordered'), ('pekko', 'unordered'), ('fs2', 'partitioned'), ('zio', 'partitioned'), ('pekko', 'after')]


def commit_gap_axis():
    r = {'%s-%s' % c: commit_gap(*c) for c in GAP_CASES}
    bad = [v for k, v in r.items() if k.endswith('unordered')]
    ok = [v for k, v in r.items() if not k.endswith('unordered')]
    return {'actual': {'unordered_commits_past_stalled': all(v['committed_at_kill~'] > STALL_OFFSET and not v['stalled_before_kill'] for v in bad),
                       'unordered_loses_stalled': all(v['kill_exit'] == 137 and v['restart_exit'] == 0 and v['restart_processed~'] > 0 and not v['stalled_after_restart'] and v['lost~'] == 1 for v in bad),
                       'sequential_keeps_stalled': all(v['kill_exit'] == 137 and v['restart_exit'] == 0 and v['committed_at_kill~'] == STALL_OFFSET and v['first_run~']['total'] >= STALL_OFFSET and not v['stalled_before_kill'] and v['stalled_after_restart'] and v['lost~'] == 0 for v in ok)},
            'stalled': '%d:%d' % (STALL_PARTITION, STALL_OFFSET), 'cases': r}


def rebalance_axis():
    r = {lib: rebalance(lib) for lib in LIBS}
    return {'actual': {'no_loss': all(v['lost'] == 0 and v['exit'] == {'a': 0, 'b': 0} for v in r.values()),
                       'group_rebalanced': all(v['generations~'] >= 2 for v in r.values()),
                       'duplicates_traced': all(v['duplicates~'] >= 1 and v['dup_two_consumers~'] + v['dup_same_consumer~'] == v['duplicates~'] and v['read_runs~'] == v['runs_from_commit~'] for v in r.values())}, 'cases': r}


def spark_file_axis():
    r = spark_file()
    return {'actual': {'killed_midway': 3 <= r['batches_at_kill~'] and r['batches_at_kill~'] < 20,
                       'file_sink_exactly_once': r['rows'] == N and r['distinct'] == N}, **r}


def spark_foreach_axis():
    r, i = spark_foreach(), spark_foreach_batch_id()
    return {'actual': {'crash_after_write': r['crash_exit'] == 137 and r['first_run']['total'] == 300,
                       'foreach_at_least_once': r['restart_exit'] == 0 and r['lost'] == 0 and r['duplicates'] == 100,
                       'batch_id_no_duplicates': i['crash_exit'] == 137 and i['restart_exit'] == 0 and i['retried_batch_replaced'] and i['total'] == N and i['distinct'] == N}, 'batch_id': i, **r}


def spark_watermark_axis():
    w, n = spark_watermark('watermark'), spark_watermark('nowatermark')
    return {'actual': {'late_event_dropped': len(w) == 3 and w[2].get('input_rows') == 1 and w[2].get('dropped') == 1 and '12:00' not in w[2].get('windows', {'12:00': 0}), 'no_watermark_keeps_late': len(n) == 3 and all(x.get('dropped') == 0 for x in n) and n[2].get('input_rows') == 1 and n[2].get('state_rows') == 2 and n[2].get('windows', {}).get('12:00') == 2,
                       'watermark_evicts_state': len(w) == 3 and w[0].get('windows', {}).get('12:00') == 1 and w[0].get('state_rows') == 1 and w[1].get('windows', {}).get('12:05') == 1 and w[1].get('state_rows') == 1 and w[2].get('state_rows') == 1
                       and len(n) == 3 and n[1].get('state_rows') == 2},
            'watermark': w, 'nowatermark': n}


AXES = {'at_least_once': at_least_once, 'at_most_once': at_most_once, 'backpressure': backpressure, 'ordering': ordering_axis, 'commit_gap': commit_gap_axis, 'rebalance': rebalance_axis,
        'spark_exactly_once_file': spark_file_axis, 'spark_foreach': spark_foreach_axis, 'spark_watermark': spark_watermark_axis}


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
        out = [row(k, fn()) for k, fn in AXES.items() if only in (None, k)]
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
