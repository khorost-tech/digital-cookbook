"""Пробы статьи 01 на кластере k8s-volga (k8s/storage.yaml, k8s/database.yaml).

Хранилище — девять узлов mirror-3-dc, оператор раскладывает их по зонам az-0..az-2 (под i — в az-(i%3));
кольца статической группы в k8s/storage.yaml выписаны по тем же зонам.
База /Root/stand — вычислительные узлы отдельно. Запросы — CLI ydb внутри пода базы через kubectl exec.
Время здесь не публикуется: PDisk лежат в файлах на NFS.
"""
import json
import os
import subprocess
import threading
import time

NS = 'cookbook-ydb'
KUBECONFIG = os.environ.get('KUBECONFIG_VOLGA', os.path.expanduser('~/Projects/khorost/kubeconfig-volga'))
AZ0 = ('ydb-storage-0', 'ydb-storage-3', 'ydb-storage-6')   # оператор: под i — в зоне az-(i % 3)
AZ0_NODES = (1, 4, 7)                                          # NodeId узла хранения = номер пода + 1
ISOLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'k8s', 'isolate-az0.yaml')
ISOLATION_SECONDS = 60
LABEL = 'cookbook-isolate'                                     # по ней выбирает isolate-az0.yaml: pod-name Cilium в идентичность не берёт


def kubectl(*args, timeout=120, check=True):
    p = subprocess.run(['kubectl', '--kubeconfig', KUBECONFIG, '-n', NS, *args],
                       capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    if check and p.returncode:
        # шум проверки версий CLI (curl в образе нет) прячет настоящую ошибку
        err = '\n'.join(l for l in (p.stdout + '\n' + p.stderr).splitlines()
                        if 'curl' not in l and 'version' not in l.lower())
        if not err.strip():
            err = 'код %d; %s' % (p.returncode, (p.stdout + p.stderr)[-300:])
        raise RuntimeError('kubectl %s: %s' % (' '.join(args[:3]), err[-800:]))
    return p


def sql(query, timeout=120, check=True, database='/Root/stand', pod='stand-0'):
    """Запрос к базе стенда; представления хранилища (.sys/ds_*) есть только в корневой базе /Root."""
    p = kubectl('exec', pod, '--', '/opt/ydb/bin/ydb', '-e', 'grpc://localhost:2135', '-d', database,
                'sql', '-s', query, '--format', 'json-unicode', timeout=timeout, check=check)
    rows = [json.loads(l.replace('\x1b[K', '').strip()) for l in p.stdout.splitlines()
            if l.replace('\x1b[K', '').strip().startswith('{')]
    return rows if not check else rows


def db_nodes(n, timeout=600):
    """Число вычислительных узлов базы; ждёт, пока все поды готовы и узлы видны в .sys/nodes."""
    kubectl('patch', 'database', 'stand', '--type', 'merge', '-p', json.dumps({'spec': {'nodes': n}}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        ready = kubectl('get', 'statefulset', 'stand', '-o', 'jsonpath={.status.readyReplicas}', check=False).stdout
        try:
            if int(ready or 0) == n and len(sql('SELECT NodeId FROM `.sys/nodes`', timeout=30)) == n:
                return True
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        time.sleep(10)
    return False


def setup_sql(query, **kw):
    """Служебный запрос (DDL, подсчёты) с повторами: после пересоздания пода базы первые запросы
    изредка обрываются, SchemeShard может быть ещё недоступен. Записи опыта с потерей зоны так не повторяются — это исказило бы счёт."""
    # после уменьшения числа узлов таблетки базы (и SchemeShard) переезжают — до нескольких минут
    for attempt in range(12):
        try:
            return sql(query, **kw)
        except (RuntimeError, subprocess.TimeoutExpired):
            if attempt == 11:
                raise
            time.sleep(15)


def answering(timeout=600):
    """База снова отвечает на запросы: после смены числа узлов оператор пересоздаёт поды базы."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            sql('SELECT 1 AS ok', timeout=30)
            kubectl('exec', 'stand-0', '--', '/opt/ydb/bin/ydb', 'version', '--disable-checks', check=False)
            return True
        except (RuntimeError, subprocess.TimeoutExpired):
            time.sleep(10)
    return False


def storage_ready(timeout=900):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if kubectl('get', 'statefulset', 'ydb-storage', '-o', 'jsonpath={.status.readyReplicas}',
                   check=False).stdout == '9':
            return True
        time.sleep(5)
    return False


def table_tablets(table):
    deadline = time.time() + 300
    while time.time() < deadline:
        rows = sql('SELECT TabletId, NodeId FROM `.sys/partition_stats` WHERE Path = "/Root/stand/%s"' % table)
        # .sys/hive_tablets в отдельной базе нет — узел таблетки берётся из partition_stats
        if rows and all(r['TabletId'] and r['NodeId'] for r in rows):
            return {r['TabletId']: r['NodeId'] for r in rows}
        time.sleep(5)
    return {}


def other_pod(pod):
    return 'stand-1' if pod == 'stand-0' else 'stand-0'


def table_tablets_any_node(table, dead_pod):
    """Узлы таблеток таблицы, запрос — через живой под базы."""
    rows = sql('SELECT TabletId, NodeId FROM `.sys/partition_stats` WHERE Path = "/Root/stand/%s"' % table,
               pod=other_pod(dead_pod), timeout=30)
    return {r['TabletId']: r['NodeId'] for r in rows if r['TabletId'] and r['NodeId']}


def allocated():
    """Занято на всех PDisk: TotalSize − AvailableSize (отдельной колонки занятого места у PDisk нет)."""
    return sum(r['TotalSize'] - r['AvailableSize']
               for r in sql('SELECT TotalSize, AvailableSize FROM `.sys/ds_pdisks`', database='/Root'))


def composition():
    """Состав групп: группа → кольцо (fail realm) → узлы его VDisk."""
    groups = {}
    for r in sql('SELECT GroupId, FailRealm, NodeId FROM `.sys/ds_vslots`', database='/Root'):
        groups.setdefault(r['GroupId'], {}).setdefault(r['FailRealm'], set()).add(r['NodeId'])
    return groups


def zone_is_realm(groups):
    """Узлы az-0 — целое кольцо в каждой группе: изоляция зоны — потеря одного fail realm, а не доменов в разных."""
    return bool(groups) and all(any(nodes == set(AZ0_NODES) for nodes in realms.values()) for realms in groups.values())


def az0_vslots_watch(stop, box):
    """Пока зона изолирована: опрос всех VDisk — неготовы ли все VDisk узлов az-0 и готовы ли все остальные."""
    polls = box.setdefault('polls', [])
    while not stop.is_set():
        if box.get('isolated_at') and 'released_at' not in box:
            try:
                rows = sql('SELECT NodeId, Status FROM `.sys/ds_vslots`', database='/Root', timeout=20)
                zone = [r['Status'] for r in rows if r['NodeId'] in AZ0_NODES]
                rest = [r['Status'] for r in rows if r['NodeId'] not in AZ0_NODES]
                if 'released_at' not in box:
                    polls.append({'t': time.time(), 'zone': len(zone), 'zone_down': sum(s != 'READY' for s in zone),
                              'zone_status': sorted({s for s in zone}),
                                  'rest': len(rest), 'rest_down': sum(s != 'READY' for s in rest)})
            except (RuntimeError, subprocess.TimeoutExpired):
                pass
        time.sleep(3)


def zone_down_span(polls, released_at, zone_vdisks):
    """С первого опроса, где неготовы все VDisk зоны, до снятия изоляции: все ли успешные опросы такие, длина отрезка,
    число опросов и наибольший разрыв между успешными опросами (включая возраст последнего к моменту снятия)."""
    first = next((i for i, p in enumerate(polls) if p['zone'] == zone_vdisks and p['zone_down'] == zone_vdisks), None)
    if first is None:
        return False, 0.0, 0, None
    tail = polls[first:]
    ts = [p['t'] for p in tail] + [released_at]
    return (all(p['zone'] == zone_vdisks and p['zone_down'] == zone_vdisks for p in tail),
            round(released_at - polls[first]['t'], 1), len(tail), round(max(b - a for a, b in zip(ts, ts[1:])), 1))


def acks_in(done, lo, hi):
    """Подтверждения (по времени завершения запроса) внутри [lo, hi] и наибольший промежуток без них, считая края."""
    inside = sorted(t for t in done if lo <= t <= hi)
    ts = [lo] + inside + [hi]
    return len(inside), round(max(b - a for a, b in zip(ts, ts[1:])), 1)


def tcp_open(src, dst, port=19001):
    """Открывается ли TCP-соединение из пода src к поду dst (порт interconnect)."""
    ip = kubectl('get', 'pod', dst, '-o', 'jsonpath={.status.podIP}').stdout
    return kubectl('exec', src, '--', 'timeout', '5', 'bash', '-c', 'echo > /dev/tcp/%s/%d' % (ip, port),
                   check=False, timeout=60).returncode == 0


def links():
    """Связность во время изоляции: зона → сосед, сосед → зона и, для контроля, между подами вне зоны."""
    return {'zone_out': any(tcp_open(p, 'ydb-storage-1') for p in AZ0), 'zone_in': any(tcp_open('ydb-storage-2', p) for p in AZ0),
            'outside': tcp_open('ydb-storage-1', 'ydb-storage-2')}


def links_job(box):
    """Связность — в отдельном потоке, чтобы не останавливать записи: сразу после изоляции и ближе к её концу, до снятия."""
    box['links_start'] = links()
    while time.time() < box['isolated_at'] + ISOLATION_SECONDS - 35:   # проверка 7 соединений, закрытые ждут по 5 с
        time.sleep(1)
    box['links_end'] = links()


def isolate(timeout=240):
    """Метка на поды зоны, политика по ней; возвращает момент, когда для каждого пода зоны TCP заблокирован в обе стороны.
    Cilium применяет новую идентичность на каждом узле Kubernetes отдельно, поэтому проверяется каждый под."""
    kubectl('label', 'pod', *AZ0, '%s=az-0' % LABEL, '--overwrite')
    kubectl('apply', '-f', ISOLATE)
    deadline, pending = time.time() + timeout, list(AZ0)
    while time.time() < deadline:
        pending = [p for p in pending if tcp_open(p, 'ydb-storage-1') or tcp_open('ydb-storage-2', p)]
        if not pending:
            return time.time()
        time.sleep(2)
    raise RuntimeError('политика не заблокировала трафик зоны за %d с' % timeout)


def release():
    kubectl('delete', '-f', ISOLATE, '--ignore-not-found', check=False)
    kubectl('label', 'pod', *AZ0, LABEL + '-', check=False)


def vslots_ready(timeout=600):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            rows = sql('SELECT Status FROM `.sys/ds_vslots`', database='/Root', timeout=30)
            if rows and all(r['Status'] == 'READY' for r in rows):
                return True
        except (RuntimeError, subprocess.TimeoutExpired):
            pass
        time.sleep(10)
    return False


def measure():
    kubectl('exec', 'stand-0', '--', '/opt/ydb/bin/ydb', 'version', '--disable-checks', check=False)
    if not storage_ready() or not db_nodes(1) or not answering():
        raise RuntimeError('кластер на volga не готов')
    res = {}
    for t in ('dis', 'w'):
        sql('DROP TABLE `%s`' % t, check=False)
    # геометрия
    groups = sql('SELECT ErasureSpecies, StoragePoolId FROM `.sys/ds_groups`', database='/Root')
    comp = composition()
    res['geometry'] = {'erasure': sorted({g['ErasureSpecies'] for g in groups}),
                       'zone_is_realm': zone_is_realm(comp),
                       'realms': {str(g): sorted(sorted(n) for n in r.values()) for g, r in sorted(comp.items())},
                       'pdisks': len(sql('SELECT PDiskId FROM `.sys/ds_pdisks`', database='/Root')),
                       'database_nodes': len(sql('SELECT NodeId FROM `.sys/nodes`'))}
    # дезагрегация: 8 партиций, ~20 МБ, затем второй вычислительный узел
    setup_sql('CREATE TABLE dis (id Uint64, v String, PRIMARY KEY (id)) WITH (UNIFORM_PARTITIONS = 8, '
        'AUTO_PARTITIONING_BY_SIZE = DISABLED, AUTO_PARTITIONING_BY_LOAD = DISABLED)')
    for b in range(20):
        for attempt in range(3):   # PDisk на NFS: пачка изредка не укладывается в таймаут
            try:
                sql('UPSERT INTO dis SELECT * FROM AS_TABLE(ListMap(ListFromRange(%dul, %dul), ($i) -> (<|id: $i * '
                    '900000000000000ul, v: String::LeftPad("x", 1000, "y")|>)))' % (b * 1000, (b + 1) * 1000), timeout=300)
                break
            except (RuntimeError, subprocess.TimeoutExpired):
                if attempt == 2:
                    raise
    before = table_tablets('dis')
    scaled = db_nodes(2)
    answering()
    time.sleep(120)   # простаивающие таблетки Hive не переносит сам — проверяем, что они остались на месте
    idle = table_tablets('dis')               # снимок TabletId → NodeId непосредственно перед отказом
    # отказ вычислительного узла, на котором больше всего таблеток таблицы
    nodes = sql('SELECT NodeId, Host FROM `.sys/nodes`')
    old = max(set(idle.values()), key=lambda n: (list(idle.values()).count(n), n))
    host = next(n['Host'] for n in nodes if n['NodeId'] == old)
    pod = host.split('.')[0]
    kubectl('delete', 'pod', pod, '--wait=false')
    killed_at = time.time()
    moved, deadline = {}, time.time() + 600
    while time.time() < deadline:
        try:
            moved = {k: v for k, v in (lambda r: r)(table_tablets_any_node('dis', pod)).items()}
        except (RuntimeError, subprocess.TimeoutExpired):
            moved = {}
        # засчитывается, только когда все партиции отчитались узлом
        if len(moved) == len(before) and old not in set(moved.values()):
            break
        time.sleep(10)
    on_dead = [t for t, n in idle.items() if n == old]
    on_live = {t: n for t, n in idle.items() if n != old}
    res['disaggregation'] = {'scaled': scaled, 'nodes_before': len(set(before.values())),
                             'idle_nodes': len(set(idle.values())), 'same_tablets_idle': set(idle) == set(before),
                             'node_changed_on_scale~': set(idle.values()) != set(before.values()),
                             'snapshot_complete': set(idle) == set(before),
                             'on_dead': len(on_dead), 'on_live': len(on_live),
                             'dead_moved': bool(on_dead) and all(moved.get(t) not in (None, old) for t in on_dead),
                             'live_stayed': all(moved.get(t) == n for t, n in on_live.items()),
                             'killed_pod': pod, 'moved_off_dead_node': bool(moved) and old not in set(moved.values()),
                             'same_tablets_after_kill': set(moved) == set(before),
                             'move_seconds~': round(time.time() - killed_at, 1),
                             'rows': setup_sql('SELECT COUNT(*) AS n FROM dis', pod=other_pod(pod))[0]['n']}
    db_nodes(1)
    answering()
    # потеря зоны az-0 под записью
    setup_sql('CREATE TABLE w (id Uint64, t Timestamp, PRIMARY KEY (id))')
    zone_vdisks = len(sql('SELECT VSlotId FROM `.sys/ds_vslots` WHERE NodeId IN (%s)' % ','.join(map(str, AZ0_NODES)),
                          database='/Root'))   # VDisk узлов зоны во всех группах — до изоляции
    stop, box, acked, failed = threading.Event(), {}, [], []
    watcher = threading.Thread(target=az0_vslots_watch, args=(stop, box))
    watcher.start()
    start = time.time()
    i, checker = 0, None
    try:
        while time.time() - start < 150:
            if i == 15 and 'isolated_at' not in box:
                box['isolated_at'] = isolate()          # отсчёт — с момента, когда трафик зоны действительно заблокирован
                checker = threading.Thread(target=links_job, args=(box,))
                checker.start()
            if ('isolated_at' in box and 'released_at' not in box and 'links_end' in box
                    and time.time() - box['isolated_at'] >= ISOLATION_SECONDS):
                release()
                box['released_at'] = time.time()
            t = time.time()
            try:
                sql('UPSERT INTO w (id, t) VALUES (%dul, CurrentUtcTimestamp())' % i, timeout=30)
                acked.append((i, t, time.time()))          # время начала и время подтверждения
            except (RuntimeError, subprocess.TimeoutExpired):
                failed.append((i, t))
            i += 1
    finally:
        release()
        box.setdefault('released_at', time.time())
        stop.set()
        watcher.join()
        if checker:
            checker.join()
    recovered = vslots_ready()
    answering()
    present = {r['id'] for r in setup_sql('SELECT id FROM w')}
    window = (box['isolated_at'], box['released_at'])
    held, span, polls, poll_gap = zone_down_span(box.get('polls', []), window[1], zone_vdisks)
    down = [p['t'] for p in box.get('polls', []) if p['zone'] == zone_vdisks and p['zone_down'] == zone_vdisks]
    outage = (down[0], down[-1]) if down else (window[0], window[0])   # подтверждённая деградация: все VDisk зоны неготовы
    acked_outage, ack_gap = acks_in([d for _, _, d in acked], *outage)
    res['az_loss'] = {'acked': len(acked), 'failed': len(failed),
                      'acked_present': all(a in present for a, _, _ in acked),
                      'acked_while_isolated': sum(1 for _, _, d in acked if window[0] <= d < window[1]),
                      'outage_seconds': round(outage[1] - outage[0], 1), 'acked_during_outage': acked_outage,
                      'ack_gap': ack_gap, 'poll_gap': poll_gap,
                      'failed_while_isolated': sum(1 for _, t in failed if window[0] <= t < window[1]),
                      'zone_vdisks': zone_vdisks,
                      'all_zone_down_seen': any(p['zone'] == zone_vdisks and p['zone_down'] == zone_vdisks for p in box.get('polls', [])),
                      'zone_down_held': held, 'zone_down_seconds': span, 'zone_down_polls': polls,
                      'rest_ready_throughout': bool(box.get('polls')) and all(p['rest'] > 0 and p['rest_down'] == 0 for p in box['polls']),
                      'polls': len(box.get('polls', [])),
                      'trace': [dict(p, t=round(p['t'] - window[0], 1)) for p in box.get('polls', [])],   # только в out/raw.json
                      'links': [box.get('links_start'), box.get('links_end')],
                      'recovered': recovered, 'isolated_seconds': round(window[1] - window[0], 1)}
    for t in ('dis', 'w'):
        sql('DROP TABLE `%s`' % t, check=False)
    return res
