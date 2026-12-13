import json, os, shutil, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from details import describe  # noqa: E402
ROOT = Path(__file__).resolve().parents[1]
IMAGES = json.loads((ROOT/'images.json').read_text())
def image(name):
    i=IMAGES[name]; return i['ref']+'@'+i['digest']
def call(argv, **kwargs):
    p=subprocess.run(argv, text=True, capture_output=True, **kwargs)
    if p.returncode: raise RuntimeError('command failed: '+repr(argv)+'\n'+p.stdout[-3000:]+'\n'+p.stderr[-3000:])
    return p.stdout
def pull(ref):
    for n in range(4):
        p=subprocess.run(['docker','pull',ref],capture_output=True,text=True)
        if p.returncode==0: return
        print(p.stderr[-1000:],file=sys.stderr); time.sleep(2*(n+1))
    raise RuntimeError('не удалось получить '+ref)
def main():
    if not sys.argv[1:]: (ROOT/'fixtures/RUN-COMPLETE').unlink(missing_ok=True)
    host=shutil.disk_usage(ROOT).free
    if host<int(os.environ.get('MIN_FREE_GB','2'))*1024**3: raise SystemExit('недостаточно места на хосте')
    pull(image('busybox'))
    vm=int(call(['docker','run','--rm',image('busybox'),'df','-Pk','/']).splitlines()[1].split()[3])*1024
    if min(host,vm)<int(os.environ.get('MIN_FREE_GB','2'))*1024**3: raise SystemExit('недостаточно свободного места')
    for i in IMAGES:
        if i!='busybox': pull(image(i))
    if os.environ.get('FRESH')=='1' and (ROOT/'out').exists(): shutil.rmtree(ROOT/'out')
    (ROOT/'out').mkdir(exist_ok=True)
    work=ROOT/'out/work'
    if work.exists(): shutil.rmtree(work)
    shutil.copytree(ROOT/'go',work)
    net='sec-authz-models-local'; db='sec-authz-models-db'
    if 'postgres' in IMAGES:
        subprocess.run(['docker','rm','-f',db],capture_output=True)
        subprocess.run(['docker','network','rm',net],capture_output=True)
        call(['docker','network','create',net])
        call(['docker','run','-d','--name',db,'--network',net,'--memory','512m','--tmpfs','/var/lib/postgresql:rw',
              '-e','POSTGRES_PASSWORD=local-fixture-only',image('postgres')])
        for _ in range(60):
            p=subprocess.run(['docker','exec',db,'pg_isready','-U','postgres'],capture_output=True)
            if p.returncode==0: break
            time.sleep(1)
        else: raise RuntimeError('PostgreSQL не готов')
    argv=['docker','run','--rm','--memory','2g','--cpus','2',
          '-v',str(work)+':/work','-v','sec-gomod:/go/pkg/mod','-v','sec-gocache:/root/.cache/go-build',
          '-w','/work']
    if 'postgres' in IMAGES: argv+=['--network',net,'-e','DATABASE_URL=postgres://postgres:local-fixture-only@'+db+':5432/postgres?sslmode=disable']
    argv += [image('golang'),'bash','-euc',(ROOT/'scripts/measure.sh').read_text()]
    try: stdout=call(argv)
    finally:
        if 'postgres' in IMAGES:
            subprocess.run(['docker','rm','-f',db],capture_output=True)
            subprocess.run(['docker','network','rm',net],capture_output=True)
    data=json.loads([l for l in stdout.splitlines() if l.startswith('{')][-1])
    hypotheses=json.loads((ROOT/'expected.json').read_text()); expected=dict(hypotheses['checks'])
    for k in sorted(k for k in hypotheses if k.startswith('revision')): expected.update(hypotheses[k].get('checks',{}))
    if sorted(data)!=sorted(expected): raise RuntimeError('набор измерений не совпал')
    names=sys.argv[1:] or list(expected)
    rows=[]
    for key in names:
        value=data[key]; actual=value.pop('actual')
        row={'kind':'checks','variant':key,'probe':'Go contract, isolated Docker','cmd':'python3 scripts/run-checks.py '+key,
             'actual':actual,'outcome':'match' if actual==expected[key] else 'mismatch','detail':describe(key,actual,value),**value}
        rows.append(row); print(json.dumps({k:row[k] for k in ('variant','outcome','detail')},ensure_ascii=False),flush=True)
    if not sys.argv[1:]:
        (ROOT/'fixtures/checks.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows)+'COMPLETE\n')
    if any(r['outcome']!='match' for r in rows): raise SystemExit('измерение противоречит гипотезе; фиксируйте revision_after_probe до сессий')
if __name__=='__main__': main()
