"""Десять приложений над одной PostgreSQL: сборка образов, PostgreSQL с журналом всех операторов, запуск сценариев.

Пары «сырой SQL — ORM» в пяти экосистемах. Каждое приложение — короткая программа: сценарии по очереди, перед
каждым и после него запрос-маркер `SELECT 'da-mark begin|end <приложение> <сценарий>'`, на выходе строка JSON
на сценарий. Сколько запросов к таблицам стенда выполнилось между маркерами, стенд считает по журналу PostgreSQL
(log_statement = all), а не со слов приложения.
"""

import json
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {"go": ("go-pgx", "go-gorm"), "java": ("java-jdbc", "java-hibernate"), "csharp": ("cs-dapper", "cs-efcore"),
         "python": ("py-psycopg", "py-sqlalchemy"), "node": ("node-pg", "node-prisma")}
APPS = [a for pair in PAIRS.values() for a in pair]
RAW = {pair[0] for pair in PAIRS.values()}
NET, PG = "data-access-net", "data-access-pg"
PASSWORD = "local-fixture-only"  # пароль одноразовой базы стенда, она живёт только на время прогона
ENV = {"DSN": "host=%s dbname=postgres user=postgres password=%s" % (PG, PASSWORD),
       "JDBC_URL": "jdbc:postgresql://%s/postgres?user=postgres&password=%s" % (PG, PASSWORD),
       "CS": "Host=%s;Database=postgres;Username=postgres;Password=%s" % (PG, PASSWORD),
       "SQLALCHEMY_URL": "postgresql+psycopg://postgres:%s@%s/postgres" % (PASSWORD, PG),
       "DATABASE_URL": "postgresql://postgres:%s@%s/postgres" % (PASSWORD, PG)}


def sh(argv, check=True, timeout=1800, **kw):
    p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, **kw)
    if check and p.returncode:
        raise RuntimeError("command failed: %r\n%s" % (argv, (p.stdout + p.stderr)[-3000:]))
    return p


def image(key):
    i = json.loads((ROOT / "images.json").read_text())[key]
    return "%s@%s" % (i["ref"], i["digest"])


def tag(app):
    return "data-access-%s:dev" % app


def build(app):
    """Сборка с повторами: сбой сети при скачивании зависимостей — не результат опыта."""
    for _ in range(5):
        p = sh(["docker", "build", "-q", "-t", tag(app), str(ROOT / "apps" / app)], check=False)
        if p.returncode == 0:
            return
        time.sleep(10)
    raise RuntimeError("сборка %s не прошла: %s" % (app, p.stderr[-2000:]))


def psql(sql):
    return sh(["docker", "exec", "-i", PG, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q"], input=sql).stdout


def up():
    """PostgreSQL с журналом всех операторов; схема и данные — db/schema.sql (до включения журнала не попадают в счёт:
    счёт идёт только между маркерами)."""
    down()
    sh(["docker", "network", "create", NET])
    sh(["docker", "run", "-d", "--name", PG, "--network", NET, "-e", "POSTGRES_PASSWORD=" + PASSWORD, image("postgres"),
        "-c", "log_statement=all", "-c", "log_line_prefix=@@ %p %a @@ "])
    for _ in range(60):
        if sh(["docker", "exec", PG, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
            break
        time.sleep(1)
    time.sleep(2)  # pg_isready отвечает и на временный сервер инициализации
    for _ in range(30):
        if sh(["docker", "exec", PG, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
            break
        time.sleep(1)
    psql((ROOT / "db" / "schema.sql").read_text())


def down():
    sh(["docker", "rm", "-f", PG], check=False)
    sh(["docker", "network", "rm", NET], check=False)


def run(app):
    """Сценарии приложения: {сценарий: данные из его строки JSON}."""
    argv = ["docker", "run", "--rm", "--network", NET]
    for k, v in ENV.items():
        argv += ["-e", "%s=%s" % (k, v)]
    p = sh(argv + [tag(app)], check=False, timeout=600)
    out = {}
    for line in p.stdout.splitlines():
        if line.startswith("{"):
            d = json.loads(line)
            out[d.pop("scenario")] = d
    if p.returncode:
        raise RuntimeError("%s завершился с кодом %d:\n%s" % (app, p.returncode, (p.stdout + p.stderr)[-3000:]))
    return out


STATEMENT = re.compile(r"LOG:\s+(?:statement|execute [^:]+):\s(.*)", re.S)
PID = re.compile(r"^@@ (\d+) ")
TABLES = re.compile(r"\b(author|book|tag|doc|measure)\b", re.I)
MARK = re.compile(r"'da-mark (begin|end) (\S+) (\S+)'")
BEGIN = re.compile(r"^\s*(begin|start\s+transaction)\b", re.I)
END = re.compile(r"^\s*(commit|rollback|end|abort)\b(?!\s+to\b)", re.I)


def entries():
    """Записи журнала PostgreSQL: строки-продолжения многострочного SQL склеиваются с началом записи."""
    p = sh(["docker", "logs", PG])
    out = []
    for line in (p.stdout + p.stderr).splitlines():
        if line.startswith("@@ "):
            out.append(line)
        elif out:
            out[-1] += "\n" + line
    return out


def statements():
    """{(приложение, сценарий): [SQL]} — операторы между маркерами, только обращения к таблицам стенда.

    Под ключом (приложение, сценарий, "in_tx") — для каждого из этих операторов: был ли у выполнившего его
    соединения (PID) открыт явный транзакционный блок. Состояние каждого соединения ведётся по всему журналу —
    BEGIN/START TRANSACTION открывает блок, COMMIT/ROLLBACK/END закрывает, — поэтому учитывается и блок, открытый до
    начального маркера, и не засчитывается BEGIN другого соединения."""
    seg, cur, open_tx = {}, None, {}
    for e in entries():
        m = STATEMENT.search(e)
        pm = PID.match(e)
        if not m or not pm:
            continue
        pid, sql = pm.group(1), m.group(1).strip()
        mk = MARK.search(sql)
        if mk:
            edge, app, scenario = mk.groups()
            cur = (app, scenario) if edge == "begin" else None
            if edge == "begin":
                seg[cur], seg[cur + ("in_tx",)] = [], []
            continue
        if BEGIN.match(sql):
            open_tx[pid] = True
        elif END.match(sql):
            open_tx[pid] = False
        elif cur and TABLES.search(sql):
            seg[cur].append(sql)
            seg[cur + ("in_tx",)].append(open_tx.get(pid, False))
    return seg
