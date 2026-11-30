"""Прогон осей стенда ml-drift в контейнере → fixtures/checks.jsonl.

    python3 scripts/run-checks.py            → все проверки, фикстура перезаписывается
    python3 scripts/run-checks.py model      → одна проверка, только вывод строки
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402
ROOT = Path(__file__).resolve().parents[1]
IMAGES = json.loads((ROOT/'images.json').read_text())
TAG = 'ai-ml-drift:local'
def image(name):
    i = IMAGES[name]; return i['ref']+'@'+i['digest']
def call(argv, **kw):
    p = subprocess.run(argv, text=True, capture_output=True, **kw)
    if p.returncode: raise RuntimeError('command failed: '+repr(argv)+'\n'+p.stdout[-3000:]+'\n'+p.stderr[-3000:])
    return p.stdout
def pull(ref):
    for n in range(4):
        p = subprocess.run(['docker', 'pull', ref], capture_output=True, text=True)
        if p.returncode == 0: return
        print(p.stderr[-1000:], file=sys.stderr); time.sleep(2*(n+1))
    raise RuntimeError('не удалось получить '+ref)
def expected():
    hyp = json.loads((ROOT/'expected.json').read_text()); exp = dict(hyp['checks'])
    for k in sorted(k for k in hyp if k.startswith('revision')): exp.update(hyp[k].get('checks', {}))
    return exp
def prometheus(expect):
    """Метрики по дням — блоками TSDB через promtool, затем PromQL: первый день тревоги против расчёта."""
    blocks = ROOT/'out/tsdb'
    if blocks.exists(): shutil.rmtree(blocks)
    name = 'ml-drift-prometheus'
    subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
    call(['docker', 'run', '--rm', '--network', 'none', '-v', str(ROOT/'out')+':/out', '--entrypoint', 'promtool', image('prometheus'),
          'tsdb', 'create-blocks-from', 'openmetrics', '/out/metrics.om', '/out/tsdb'])
    call(['docker', 'run', '-d', '--name', name, '--network', 'none', '-v', str(blocks)+':/prometheus', image('prometheus'),
          '--config.file=/etc/prometheus/prometheus.yml', '--storage.tsdb.path=/prometheus', '--storage.tsdb.retention.time=10y'])
    try:
        def q(path):
            for _ in range(60):
                p = subprocess.run(['docker', 'exec', name, 'wget', '-qO-', 'http://127.0.0.1:9090' + path], capture_output=True, text=True)
                if p.returncode == 0: return json.loads(p.stdout)
                time.sleep(1)
            raise RuntimeError('Prometheus не ответил')
        start, end = expect['start'] + 75 * 86400, expect['start'] + 120 * 86400
        rule = 'max(model_feature_psi{model="fraud",reference="weekday"}) > %s' % expect['threshold']
        from urllib.parse import quote
        series = q('/api/v1/query_range?query=%s&start=%d&end=%d&step=86400' % (quote('count(model_feature_psi)'), start + 43200, end))
        loaded = sum(len(r['values']) for r in series['data']['result'])
        res = q('/api/v1/query_range?query=%s&start=%d&end=%d&step=86400' % (quote(rule), expect['start'] + 100 * 86400 + 43200, end))
        vals = [int(float(t)) for r in res['data']['result'] for t, _ in r['values']]
        promql_day = (min(vals) - expect['start']) // 86400 if vals else None
    finally:
        subprocess.run(['docker', 'rm', '-f', name], capture_output=True)
    return {'actual': {'samples_loaded': loaded == 45, 'promql_first_alarm_matches_python': promql_day == expect['first_alarm_day']},
            'promql_first_alarm_day': promql_day, 'python_first_alarm_day': expect['first_alarm_day'], 'rule': rule, 'days_loaded': loaded}
def main():
    if not sys.argv[1:]: (ROOT/'fixtures/RUN-COMPLETE').unlink(missing_ok=True)
    if shutil.disk_usage(ROOT).free < int(os.environ.get('MIN_FREE_GB', '2'))*1024**3: raise SystemExit('недостаточно места на хосте')
    for i in IMAGES: pull(image(i))
    if os.environ.get('FRESH') == '1' and (ROOT/'out').exists(): shutil.rmtree(ROOT/'out')
    (ROOT/'out').mkdir(exist_ok=True)
    call(['docker', 'build', '-q', '-t', TAG, str(ROOT)])
    stdout = call(['docker', 'run', '--rm', '--network', 'none', '--memory', '4g', '-v', str(ROOT/'stand')+':/work/stand:ro',
                   '-v', str(ROOT.parent/'ml-dataset/gen')+':/work/dataset:ro', '-v', str(ROOT/'out')+':/work/out',
                   '-w', '/work/stand', TAG, 'python', 'measure.py'])
    (ROOT/'out/measure.json').write_text(stdout)
    data = json.loads([l for l in stdout.splitlines() if l.startswith('{')][-1])
    data['metrics'] = prometheus(data.pop('metrics_expected'))
    exp = expected()
    if sorted(data) != sorted(exp): raise RuntimeError('набор измерений не совпал')
    rows = []
    for key in sys.argv[1:] or list(exp):
        value = data[key]; actual = value.pop('actual')
        row = {'kind': 'checks', 'variant': key, 'probe': 'python, isolated Docker', 'cmd': 'python3 scripts/run-checks.py '+key,
               'actual': actual, 'outcome': 'match' if actual == exp[key] else 'mismatch', 'detail': describe(key, actual, value), **value}
        rows.append(row); print(json.dumps({k: row[k] for k in ('variant', 'outcome', 'detail')}, ensure_ascii=False), flush=True)
    if not sys.argv[1:]:
        (ROOT/'fixtures/checks.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False)+'\n' for r in rows)+'COMPLETE\n')
    if any(r['outcome'] != 'match' for r in rows):
        for r in rows:
            if r['outcome'] != 'match': print('расхождение', r['variant'], json.dumps(r['actual'], ensure_ascii=False), file=sys.stderr)
        raise SystemExit('измерение противоречит гипотезе; фиксируйте revision_after_probe до сессий')
if __name__ == '__main__': main()
