"""Пробы статьи 06 на кластере k8s-volga: обновление 26.1.1.22 → 26.2.1.14 под нагрузкой и наблюдаемость.

Кластер пересоздаётся на старой версии из общих манифестов (../k8s), меняется только образ: девять узлов
хранения mirror-3-dc и база /Root/stand на двух вычислительных узлах. Нагрузка — под ydb-client с CLI:
однострочные UPSERT подряд, исход каждой попытки — в журнал пода. Снаружи, с этой машины, опрос: версии
узлов (viewer/json/sysinfo через прокси сервиса), healthcheck базы, готовность подов. Обновление — смена
образа в Storage, затем в Database; поды перезапускает оператор через StatefulSet.
Время здесь не публикуется: PDisk лежат в файлах на NFS.
"""
import hashlib
import json
import os
import re
import subprocess
import threading
import time
from pathlib import Path

NS = 'cookbook-ydb'
KUBECONFIG = os.environ.get('KUBECONFIG_VOLGA', os.path.expanduser('~/Projects/khorost/kubeconfig-volga'))
K8S = Path(__file__).resolve().parents[2] / 'k8s'
REGISTRY = 'cr.yandex/crptqonuodf51kdj7a7d/ydb:'
OLD, NEW = '26.1.1.22', '26.2.1.14'       # 26.1.1.22 — последний минорный выпуск 26.1: с него на 26.2 можно
DB_NODES = 2
CLI = ['/opt/ydb/bin/ydb', '-e', 'grpc://stand-grpc:2135', '-d', '/Root/stand']
STAND = Path(__file__).resolve().parents[1]               # 06-operations
YDBOPS = ('https://github.com/ydb-platform/ydbops/releases/download/v0.0.28/ydbops',
          'accb187cd62566f4a0af0578e5c9c291b35a61314e04a146cf6327608639fc34')   # sha256 из релиза v0.0.28
# kubeconfig в поде ydb-client: ydbops в Kubernetes-режиме требует файл, а токен — сервисного аккаунта ydbops
POD_KUBECONFIG = '''apiVersion: v1
kind: Config
clusters:
- name: in-cluster
  cluster:
    server: https://kubernetes.default.svc
    certificate-authority: /var/run/secrets/kubernetes.io/serviceaccount/ca.crt
users:
- name: ydbops
  user:
    tokenFile: /var/run/secrets/kubernetes.io/serviceaccount/token
contexts:
- name: in-cluster
  context: {cluster: in-cluster, user: ydbops, namespace: cookbook-ydb}
current-context: in-cluster
'''
# аутентификации в кластере стенда нет, а анонимно ydbops не работает: root с пустым паролем из YDB_PASSWORD
YDBOPS_RUN = ('YDB_PASSWORD= /tmp/ydbops -e grpc://ydb-storage-grpc:2135 -d /Root --user root restart --storage '
              '--availability-mode strong --kubeconfig /tmp/kubeconfig --k8s-namespace cookbook-ydb')


def kubectl(*args, timeout=120, check=True, input=None):
    p = subprocess.run(['kubectl', '--kubeconfig', KUBECONFIG, '-n', NS, *args], capture_output=True, text=True,
                       timeout=timeout, input=input, stdin=None if input is not None else subprocess.DEVNULL)
    if check and p.returncode:
        raise RuntimeError('kubectl %s: %s' % (' '.join(args[:3]), (p.stdout + p.stderr)[-800:]))
    return p


def manifest(name, version, nodes=None):
    text = (K8S / name).read_text().replace(REGISTRY + NEW, REGISTRY + version)
    if nodes is not None:
        text = text.replace('  nodes: 1\n', '  nodes: %d\n' % nodes)
    return text


def ready(sts):
    p = kubectl('get', 'statefulset', sts, '-o', 'json', check=False)
    if p.returncode:
        return None
    s = json.loads(p.stdout)
    return {'replicas': s['spec'].get('replicas'), 'ready': s['status'].get('readyReplicas', 0),
            'updated': s['status'].get('updatedReplicas', 0), 'current': s['status'].get('currentRevision'),
            'update': s['status'].get('updateRevision')}


def wait(cond, timeout, step=10):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if cond():
                return True
        except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError, KeyError):
            pass
        time.sleep(step)
    return False


def client(*args, timeout=120, check=True):
    return kubectl('exec', 'ydb-client', '--', *CLI, *args, timeout=timeout, check=check)


def sql(query, timeout=120):
    p = client('sql', '-s', query, '--format', 'json-unicode', timeout=timeout)
    return [json.loads(l.replace('\x1b[K', '').strip()) for l in p.stdout.splitlines()
            if l.replace('\x1b[K', '').strip().startswith('{')]


def sysinfo():
    p = kubectl('get', '--raw', '/api/v1/namespaces/%s/services/ydb-storage-status:8765/proxy/viewer/json/sysinfo' % NS,
                timeout=60)
    nodes = json.loads(p.stdout).get('SystemStateInfo', [])
    return {str(n['NodeId']): {'version': '.'.join(n.get('Version', '').split('.')[:4]),
                               'tenant': n['NodeId'] >= 50000} for n in nodes}   # роль Tenant приходит не всегда


def health():
    p = client('monitoring', 'healthcheck', '--format', 'json', timeout=60, check=False)
    i = p.stdout.find('{')
    if i < 0:
        return {'status': 'NO_ANSWER', 'issues': []}
    d = json.loads(p.stdout[i:])
    return {'status': d.get('self_check_result', 'UNKNOWN'),
            'issues': sorted({(x.get('type', ''), x.get('status', '')) for x in d.get('issue_log', [])})}


def vslots():
    """Состояние VDisk по группам (.sys/ds_vslots — в корневой базе /Root, запрос через узлы хранения)."""
    p = kubectl('exec', 'ydb-client', '--', '/opt/ydb/bin/ydb', '-e', 'grpc://ydb-storage-grpc:2135', '-d', '/Root',
                'sql', '-s', 'SELECT GroupId, NodeId, Status FROM `.sys/ds_vslots`', '--format', 'json-unicode',
                timeout=60, check=False)
    rows = [json.loads(l.replace('\x1b[K', '').strip()) for l in p.stdout.splitlines()
            if l.replace('\x1b[K', '').strip().startswith('{')]
    if not rows:
        return {'error': True}
    down = {}
    for r in rows:
        if r['Status'] != 'READY':
            down[str(r['GroupId'])] = down.get(str(r['GroupId']), 0) + 1
    return {'total': len(rows), 'not_ready': down}


def ydbops_binary():
    """Бинарник ydbops из релиза v0.0.28 (linux amd64) — в out/, с проверкой sha256 из релиза."""
    path = STAND / 'out' / 'ydbops'
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != YDBOPS[1]:
        path.parent.mkdir(exist_ok=True)
        subprocess.run(['curl', '-sfL', '-o', str(path), YDBOPS[0]], check=True, timeout=600)
    if hashlib.sha256(path.read_bytes()).hexdigest() != YDBOPS[1]:
        raise RuntimeError('sha256 ydbops не совпал с релизом')
    return path


def uids():
    p = kubectl('get', 'pods', '-l', 'app.kubernetes.io/component=storage-node', '-o', 'json')
    return {i['metadata']['name']: i['metadata']['uid'] for i in json.loads(p.stdout)['items']}


def pod_ready(name, old_uid):
    p = kubectl('get', 'pod', name, '-o', 'json', check=False)
    if p.returncode:
        return False
    pod = json.loads(p.stdout)
    return pod['metadata']['uid'] != old_uid and any(
        c['type'] == 'Ready' and c['status'] == 'True' for c in pod['status'].get('conditions', []))


def pods_state():
    """Под хранения → (UID, условие Ready)."""
    p = kubectl('get', 'pods', '-l', 'app.kubernetes.io/component=storage-node', '-o', 'json', check=False)
    if p.returncode:
        return {}
    return {i['metadata']['name']: (i['metadata']['uid'], any(c['type'] == 'Ready' and c['status'] == 'True'
                                                             for c in i['status'].get('conditions', [])))
            for i in json.loads(p.stdout)['items']}


def stable(first, second):
    """На обоих снимках все девять подов Ready и это те же поды: между снимками смены пода не было."""
    return len(first) == 9 and first == second and all(ready for _, ready in first.values())


PROBES_JSONPATH = 'readiness={.spec.containers[0].readinessProbe} liveness={.spec.containers[0].livenessProbe}{"\\n"}'


def pod_spec():
    """Что на самом деле создал оператор: пробы контейнера, readinessGates и стратегия обновления StatefulSet."""
    res = {}
    for pod, sts in (('ydb-storage-0', 'ydb-storage'), ('stand-0', 'stand')):
        spec = json.loads(kubectl('get', 'pod', pod, '-o', 'json').stdout)['spec']
        c = spec['containers'][0]
        res[sts] = {'readiness': c.get('readinessProbe'), 'startup': c.get('startupProbe'), 'gates': spec.get('readinessGates'),
                    'liveness_tcp_port': (c.get('livenessProbe') or {}).get('tcpSocket', {}).get('port'),
                    'strategy': json.loads(kubectl('get', 'statefulset', sts, '-o', 'json').stdout)['spec']['updateStrategy']['type']}
    out = kubectl('get', 'pod', 'ydb-storage-0', '-o', 'jsonpath=' + PROBES_JSONPATH).stdout.splitlines()
    res['listing'] = {'cmd': "kubectl -n %s get pod ydb-storage-0 -o jsonpath='%s'" % (NS, PROBES_JSONPATH), 'lines': out}
    return res


def all_back(before):
    """Все девять подов хранения — новые (UID сменился) и готовы по Kubernetes. Старый под в Terminating
    ещё виден со старым UID, поэтому снимок сразу после удаления неверен."""
    return all(pod_ready('ydb-storage-%d' % i, before['ydb-storage-%d' % i]) for i in range(9))


def restart_like_statefulset(before):
    """Как RollingUpdate StatefulSet: удалить под, дождаться условия Ready нового (проб готовности оператор не задаёт,
    так что это запущенный контейнер), — следующий, с последнего номера к первому. CMS не спрашивается."""
    for i in reversed(range(9)):
        name = 'ydb-storage-%d' % i
        kubectl('delete', 'pod', name, '--wait=false')
        if not wait(lambda: pod_ready(name, before[name]), 1800, 3):
            raise RuntimeError('под %s не вернулся' % name)
    return {'all_back': all_back(before)}


def reset():
    """Кластер с нуля на старой версии: те же шаги, что в README стенда, с образом OLD и двумя узлами базы."""
    kubectl('delete', 'pod', 'ydb-client', '--ignore-not-found', '--wait=true', timeout=300)
    # класс nfs-csi хранит тома с политикой Retain: данные удаляются здесь, пока поды хранения живы,
    # иначе каждая сессия оставляла бы на NFS девять полных томов
    for i in range(9):
        kubectl('exec', 'ydb-storage-%d' % i, '--', 'rm', '-f', '/data/pdisk', check=False)
    volumes = kubectl('get', 'pvc', '-l', 'ydb.tech/statefulset-name=ydb-storage', '-o',
                      'jsonpath={.items[*].spec.volumeName}').stdout.split()
    kubectl('delete', 'database', 'stand', '--ignore-not-found', '--wait=true', timeout=600)
    kubectl('delete', 'storage', 'ydb-storage', '--ignore-not-found', '--wait=true', timeout=600)
    wait(lambda: not kubectl('get', 'pods', '-l', 'app.kubernetes.io/instance in (ydb-storage,stand)', '-o', 'name').stdout.strip(), 600)
    kubectl('delete', 'pvc', '-l', 'ydb.tech/statefulset-name=ydb-storage', '--wait=true', timeout=600)
    if kubectl('get', 'pvc', '-l', 'ydb.tech/statefulset-name=ydb-storage', '-o', 'name').stdout.strip():
        raise RuntimeError('тома хранилища не удалены')
    for pv in volumes:                                       # освобождённые тома этого стенда: на NFS — пустые каталоги
        subprocess.run(['kubectl', '--kubeconfig', KUBECONFIG, 'delete', 'pv', pv, '--ignore-not-found'],
                       capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    kubectl('delete', 'job', '-l', 'app.kubernetes.io/instance=ydb-storage', '--ignore-not-found', timeout=120)
    kubectl('apply', '-f', '-', input=manifest('storage.yaml', OLD))
    pods = ['ydb-storage-%d' % i for i in range(9)]
    for pod in pods:                                        # PDisk — файл на томе: ydbd его не создаёт
        if not wait(lambda: kubectl('exec', pod, '--', 'truncate', '-s', '16G', '/data/pdisk', check=False).returncode == 0, 900, 5):
            raise RuntimeError('нет пода %s' % pod)
    kubectl('delete', 'pod', '-l', 'app.kubernetes.io/instance=ydb-storage', '--wait=true', timeout=600)
    if not wait(lambda: (ready('ydb-storage') or {}).get('ready') == 9, 1800):
        raise RuntimeError('хранилище не поднялось: %r' % ready('ydb-storage'))
    kubectl('apply', '-f', '-', input=manifest('database.yaml', OLD, DB_NODES))
    if not wait(lambda: (ready('stand') or {}).get('ready') == DB_NODES, 1800):
        raise RuntimeError('база не поднялась: %r' % ready('stand'))
    kubectl('apply', '-f', str(STAND / 'k8s' / 'ydbops.yaml'))
    kubectl('run', 'ydb-client', '--image', REGISTRY + NEW, '--restart=Never',
            '--overrides', json.dumps({'spec': {'serviceAccountName': 'ydbops'}}), '--command', '--', 'sleep', '86400')
    if not wait(lambda: kubectl('get', 'pod', 'ydb-client', '-o', 'jsonpath={.status.phase}').stdout == 'Running', 600, 5):
        raise RuntimeError('клиент не поднялся')
    kubectl('cp', str(ydbops_binary()), 'ydb-client:/tmp/ydbops', timeout=600)
    kubectl('exec', 'ydb-client', '--', 'chmod', '+x', '/tmp/ydbops')
    kubectl('exec', '-i', 'ydb-client', '--', 'sh', '-c', 'cat > /tmp/kubeconfig', input=POD_KUBECONFIG)
    if not wait(lambda: sql('SELECT 1 AS ok') == [{'ok': 1}], 1200):
        raise RuntimeError('база не отвечает')


WORKLOAD = r'''
i=0; : > /tmp/w.log
while [ ! -f /tmp/stop ]; do
  i=$((i+1))
  out=$(/opt/ydb/bin/ydb -e grpc://stand-grpc:2135 -d /Root/stand sql -s "UPSERT INTO up (id, v) VALUES (${i}ul, 1)" 2>&1)
  rc=$?
  st=$(printf '%s' "$out" | grep -o -m1 'Status: [A-Z_]*' | cut -d' ' -f2)
  echo "$i $rc ${st:-OK}" >> /tmp/w.log
done
echo done >> /tmp/w.log
'''


def measure():
    """Пересоздание на OLD, нагрузка, обновление хранилища, затем базы; опрос всё это время."""
    reset()
    spec = pod_spec()
    sql('CREATE TABLE up (id Uint64 NOT NULL, v Int32, PRIMARY KEY (id))')
    timeline, stop = [], threading.Event()
    phase = {'name': 'before'}

    def poll():
        """Запросы цикла идут последовательно и могут занимать десятки секунд: снимки подов до и после запросов
        healthcheck и VDisk показывают, были ли все девять подов готовы и те же самые всё это время."""
        while not stop.is_set():
            snap = {'phase': phase['name']}
            try:
                snap['versions'] = sysinfo()
            except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
                snap['versions_error'] = str(e)[:200]
            before = pods_state()
            try:
                snap['health'] = health()
            except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as e:
                snap['health'] = {'status': 'NO_ANSWER', 'issues': [], 'error': str(e)[:200]}
            middle = pods_state()
            try:
                snap['vslots'] = vslots()
            except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError):
                snap['vslots'] = {'error': True}
            after = pods_state()
            snap['health_pods_stable'] = stable(before, middle)
            snap['vslots_pods_stable'] = stable(middle, after)
            snap['storage'] = ready('ydb-storage')
            snap['database'] = ready('stand')
            timeline.append(snap)
            stop.wait(10)

    kubectl('exec', 'ydb-client', '--', 'rm', '-f', '/tmp/stop')
    worker = subprocess.Popen(['kubectl', '--kubeconfig', KUBECONFIG, '-n', NS, 'exec', 'ydb-client', '--', 'bash', '-c',
                               WORKLOAD], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    poller = threading.Thread(target=poll)
    poller.start()
    try:
        if not wait(lambda: steady(100), 1800, 15):         # после создания база какое-то время оседает
            raise RuntimeError('нагрузка не устоялась')
        marks = {'baseline_start': wl_count()}
        time.sleep(60)
        marks['storage_start'] = wl_count()
        phase['name'] = 'storage'
        kubectl('patch', 'storage', 'ydb-storage', '--type', 'merge', '-p',
                json.dumps({'spec': {'image': {'name': REGISTRY + NEW}}}))
        ok_storage = wait(lambda: rolled('ydb-storage', 9), 3600)
        marks['storage_end'] = wl_count()
        phase['name'] = 'between'
        time.sleep(60)
        marks['database_start'] = wl_count()
        phase['name'] = 'database'
        kubectl('patch', 'database', 'stand', '--type', 'merge', '-p',
                json.dumps({'spec': {'image': {'name': REGISTRY + NEW}}}))
        ok_db = wait(lambda: rolled('stand', DB_NODES), 3600)
        marks['database_end'] = wl_count()
        phase['name'] = 'after'
        good = wait(lambda: health()['status'] == 'GOOD', 1800, 15)
        marks['good_at'] = wl_count()
        phase['name'] = 'recover'
        wait(lambda: steady(100), 1200, 15)              # GOOD ещё не значит, что записи идут
        marks['recovered_at'] = wl_count()
        phase['name'] = 'tail'
        time.sleep(90)
        marks['tail_end'] = wl_count()
        # тот же перезапуск узлов хранения без смены версии: как StatefulSet, затем через CMS (ydbops)
        restart = {}
        for name, run in (('k8s', restart_like_statefulset), ('cms', restart_with_cms)):
            phase['name'] = 'restart_' + name
            marks['%s_start' % name] = wl_count()
            before = uids()
            restart[name] = {'result': run(before)}
            marks['%s_end' % name] = wl_count()
            phase['name'] = 'settle_' + name
            restart[name]['good'] = wait(lambda: health()['status'] == 'GOOD', 1800, 15) and wait(lambda: steady(100), 1200, 15)
            after = uids()
            restart[name]['restarted'] = sorted(k for k in before if after.get(k) != before[k])
            marks['%s_settled' % name] = wl_count()
    finally:
        kubectl('exec', 'ydb-client', '--', 'touch', '/tmp/stop', check=False)
        try:
            worker.wait(timeout=300)
        except subprocess.TimeoutExpired:
            worker.kill()
        stop.set()
        poller.join()
    log = kubectl('exec', 'ydb-client', '--', 'cat', '/tmp/w.log', timeout=300).stdout.splitlines()
    attempts = [l.split() for l in log if l and l != 'done']
    stored = {r['id'] for r in sql('SELECT id FROM up', timeout=600)}
    extras = observe()
    return {'rolled': {'storage': ok_storage, 'database': ok_db}, 'good_after': good, 'marks': marks, 'restart': restart, 'pod_spec': spec,
            'failed_stored': sorted(int(a[0]) for a in attempts if len(a) == 3 and a[1] != '0' and int(a[0]) in stored),
            'attempts': [[int(a[0]), int(a[1]), a[2]] for a in attempts if len(a) == 3],
            'stored': len(stored), 'acked_missing': sorted(int(a[0]) for a in attempts
                                                          if len(a) == 3 and a[1] == '0' and int(a[0]) not in stored),
            'timeline': timeline, **extras}


def steady(n):
    """Последние n попыток нагрузки — все успешные."""
    tail = kubectl('exec', 'ydb-client', '--', 'tail', '-n', str(n), '/tmp/w.log', check=False).stdout.split('\n')
    rows = [l.split() for l in tail if l.strip()]
    return len(rows) == n and all(len(r) == 3 and r[1] == '0' for r in rows)


def restart_with_cms(before):
    """ydbops restart --storage в строгом режиме: узел перезапускается удалением пода, когда CMS разрешает.
    ydbops завершается сразу после удаления последнего пода — конец фазы — когда вернулись все поды."""
    p = kubectl('exec', 'ydb-client', '--', 'sh', '-c', YDBOPS_RUN + ' 2>&1', timeout=7200, check=False)
    back = wait(lambda: all_back(before), 1800, 5)
    lines = [l.split('\t')[-1] for l in p.stdout.splitlines() if '\t' in l]
    progress = [int(m.group(1)) for m in (re.search(r'out of (\d+)', l) for l in lines) if m]
    return {'rc': p.returncode, 'all_back': back, 'completed': any('Restart completed successfully' in l for l in lines),
            'restarting': sum(1 for l in lines if l.startswith('Restarting pod')),
            'pods': [l.split()[2] for l in lines if l.startswith('Restarting pod')],
            'selected': max(progress) if progress else 0,
            'waits': sum(1 for l in lines if 'Wait next' in l),
            'log': [l for l in lines if not l.startswith('Wait next') and 'Refresh maintenance' not in l
                    and 'unparsable versions' not in l][:80]}


def wl_count():
    p = kubectl('exec', 'ydb-client', '--', 'sh', '-c', 'wc -l < /tmp/w.log', check=False)
    return int(p.stdout.strip() or 0)


def rolled(sts, n):
    s = ready(sts)
    return s and s['updated'] == n and s['ready'] == n and s['current'] == s['update']


def observe():
    """Наблюдаемость после обновления: метрики в формате Prometheus и системные представления."""
    prom = kubectl('get', '--raw', '/api/v1/namespaces/%s/services/ydb-storage-status:8765/proxy/counters/counters=utils/prometheus'
                   % NS, timeout=60, check=False).stdout
    metrics = sorted({l.split('{')[0].split(' ')[0] for l in prom.splitlines() if l and not l.startswith('#')})
    parts = sql('SELECT Path, RowCount FROM `.sys/partition_stats` WHERE Path = "/Root/stand/up"')
    return {'prometheus_metrics': len(metrics), 'prometheus_sample': [m for m in metrics if 'Elapsed' in m][:3],
            'partition_rows': sum(p['RowCount'] for p in parts), 'partitions': len(parts)}
