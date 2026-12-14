"""Ось agent: Vault Agent рисует креды PostgreSQL в файл; два приложения читают их по-разному.

Агент входит по AppRole, креды — роль agent (TTL 20 с, max_ttl 40 с). Оба
приложения работают одновременно 120 с, раз в секунду новое соединение и
запрос: once прочитало файл при старте, reread перечитывает его перед каждым
подключением.

    python3 scripts/run-agent.py
"""

import json
import os
import subprocess

from common import outcome, run
from stack import NETWORK, OUT, PROJECT, bench, compose, image

DUR = "120s"


def app(mode):
    return subprocess.Popen(["docker", "run", "--rm", "--network", NETWORK, "-v", PROJECT + "_secrets:/secrets:ro",
                             "-v", OUT + ":/out", image("golang"), "/out/vaultbench", "app", "-file", "/secrets/db.env",
                             "-mode", mode, "-dur", DUR], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def measure(v):
    os.makedirs(os.path.join(OUT, "agent"), exist_ok=True)
    bench("approle-creds")
    compose("--profile", "agent", "rm", "-sf", "agent")
    subprocess.run(["docker", "volume", "rm", "-f", PROJECT + "_secrets"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    compose("--profile", "agent", "up", "-d", "agent")
    procs = {m: app(m) for m in ("once", "reread")}
    res = {}
    for m, p in procs.items():
        out, err = p.communicate()
        if p.returncode != 0:
            raise SystemExit("приложение %s упало: %s" % (m, err[-2000:]))
        res[m] = json.loads(out.strip().splitlines()[-1])
    logs = compose("--profile", "agent", "logs", "agent", capture=True)
    compose("--profile", "agent", "rm", "-sf", "agent")
    renders = logs.count("rendered")
    once, reread = res["once"], res["reread"]
    ok = once["errors"] > 0 and once["users_seen"] == 1 and reread["errors"] == 0 and reread["users_seen"] >= 2
    return {"probe": "Vault Agent (AppRole, шаблон db/creds/agent: TTL 20 с, max_ttl 40 с) и два приложения по %s: once и reread" % DUR,
            "once_failed": once["errors"] > 0, "reread_errors": reread["errors"], "reread_users_ge_2": reread["users_seen"] >= 2,
            "once~": once, "reread~": reread, "agent_render_lines~": renders,
            "outcome": outcome(ok),
            "detail": "once: %d ошибок из %d, первая на %d с; reread: %d ошибок из %d, сменилось кредов %d" % (
                once["errors"], once["attempts"], once["first_error_s"], reread["errors"], reread["attempts"], reread["users_seen"])}


if __name__ == "__main__":
    run("agent", measure, ["approle"])
