"""Ось certmanager: обновление сертификата cert-manager'ом и то, когда его видит приложение (Kubernetes).

Нужны kubectl, KUBECONFIG на кластер с cert-manager (проверено на 1.17) и
право создать namespace. Стенд создаёт cookbook-sec-mtls и удаляет его в
конце; кластерных объектов не создаёт.

Хронология от выпуска сертификата сервера (notBefore первой ревизии):
обновление Secret, смена файла в томе каждого пода, смена серийного номера,
который отдаёт сервер. Опрос — каждые 5 с.

    python3 scripts/run-certmanager.py
"""

import base64
import datetime
import json
import os
import shlex
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scripts.common import END_MARKER, MATCH, fixture, outcome  # noqa: E402
from scripts.stack import HERE  # noqa: E402

NS = "cookbook-sec-mtls"
K8S = os.path.join(HERE, "k8s")
POLL = 5
AFTER_SWITCH = 120  # сколько ещё смотреть на server-static после смены файла
LIMIT = 600


def kubectl(*args, stdin=None, check=True):
    p = subprocess.run(["kubectl", *args], input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.exit("kubectl %s: %s" % (" ".join(args), p.stderr[-2000:]))
    return p.stdout


def listing(cmd_args):
    """Вывод команды и сама команда — для листингов статьи."""
    return {"cmd": shlex.join(["kubectl", *cmd_args]), "out": kubectl(*cmd_args).rstrip("\n")}


def j(*args, **kw):
    """JSON из вывода: kubectl -o json — весь вывод, mtlsbench — последняя строка."""
    out = kubectl(*args, **kw).strip()
    try:
        return json.loads(out)
    except ValueError:
        return json.loads(out.splitlines()[-1])


def setup():
    if subprocess.run(["kubectl", "get", "ns", NS], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        kubectl("delete", "ns", NS, "--wait=true", "--timeout=180s")
    kubectl("create", "ns", NS)
    kubectl("label", "ns", NS, "cookbook.khorost.tech/stand=security-mtls")
    src = [os.path.join(HERE, "go", "go.mod")] + [
        os.path.join(HERE, "go", "cmd", "mtlsbench", f) for f in sorted(os.listdir(os.path.join(HERE, "go", "cmd", "mtlsbench")))]
    kubectl("-n", NS, "create", "configmap", "mtlsbench-src", *["--from-file=" + f for f in src])
    kubectl("apply", "-f", os.path.join(K8S, "10-pki.yaml"))
    kubectl("-n", NS, "wait", "certificate", "--all", "--for=condition=Ready", "--timeout=120s")
    kubectl("apply", "-f", os.path.join(K8S, "20-servers.yaml"))
    for d in ("server-static", "server-reload"):
        kubectl("-n", NS, "rollout", "status", "deploy/" + d, "--timeout=600s")
    kubectl("-n", NS, "wait", "pod/probe", "--for=condition=Ready", "--timeout=600s")


def secret_cert():
    pem = base64.b64decode(kubectl("-n", NS, "get", "secret", "server-tls", "-o", "jsonpath={.data.tls\\.crt}"))
    return j("-n", NS, "exec", "-i", "probe", "--", "sh", "-c", "cat > /tmp/s.crt && /tmp/mtlsbench certinfo -cert /tmp/s.crt",
             stdin=pem.decode())


def file_serial(deploy):
    return j("-n", NS, "exec", "deploy/" + deploy, "--", "/tmp/mtlsbench", "certinfo", "-cert", "/tls/tls.crt")["serial"]


def served(svc):
    return j("-n", NS, "exec", "probe", "--", "/tmp/mtlsbench", "fetch", "-url", "https://%s:8443/" % svc,
             "-ca", "/tls/ca.crt", "-cert", "/tls/tls.crt", "-key", "/tls/tls.key")


def ts(s):
    return datetime.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc).timestamp()


def measure():
    setup()
    first = secret_cert()
    t0 = ts(first["not_before"])
    cert = j("-n", NS, "get", "certificate", "server", "-o", "json")
    renewal_time = ts(cert["status"]["renewalTime"])
    s1 = first["serial"]
    events = {}  # что → секунды от notBefore первой ревизии
    errors = {"server-static": 0, "server-reload": 0}
    timeline = []
    start = time.time()
    while time.time() - start < LIMIT:
        now = time.time() - t0
        sec = secret_cert()["serial"]
        row = {"t": round(now), "secret": sec != s1}
        for d in ("server-static", "server-reload"):
            row[d + ":file"] = file_serial(d) != s1
            f = served(d)
            if f["class"] != "accepted":
                errors[d] += 1
            row[d + ":served"] = f.get("serial") not in ("", s1)
        timeline.append(row)
        for k, v in row.items():
            if k != "t" and v and k not in events:
                events[k] = round(now)
        if "server-reload:served" in events and time.time() - t0 - events["server-reload:file"] > AFTER_SWITCH:
            break
        time.sleep(POLL)
    second = secret_cert()
    lst = [listing(["-n", NS, "get", "certificate", "server"]),
           listing(["-n", NS, "get", "certificaterequest"]),
           listing(["-n", NS, "get", "certificate", "server", "-o",
                    "jsonpath={.spec.duration} {.spec.renewBefore} {.status.notBefore} {.status.renewalTime} {.status.revision}"])]
    kubectl("delete", "ns", NS, "--wait=false")

    renew_s = events.get("secret")
    lag = {d: (events[d + ":file"] - renew_s) if d + ":file" in events and renew_s is not None else None
           for d in ("server-static", "server-reload")}
    static_kept = "server-static:served" not in events and "server-static:file" in events
    reload_switched = "server-reload:served" in events
    uri_ok = second["uris"] == ["spiffe://cookbook.test/ns/cookbook-sec-mtls/sa/server"]
    renewed_on_time = renew_s is not None and abs((t0 + renew_s) - renewal_time) <= 30 and 90 <= renew_s <= 240
    lag_ok = all(v is not None and 0 <= v <= 150 for v in lag.values())
    ok = renewed_on_time and lag_ok and static_kept and reload_switched and uri_ok and errors["server-reload"] == 0
    return {"kind": "certmanager", "variant": "renewal",
            "probe": "Certificate duration 1h, renewBefore 58m; Secret томом в двух подах: без перечитывания и с ним; опрос каждые %d с" % POLL,
            "cmd": "python3 scripts/run-certmanager.py",
            "cert_manager~": "v1.17.2", "renewal_planned_s~": round(renewal_time - t0),
            "renewed_s~": renew_s, "file_lag_s~": lag,
            "reload_served_s~": events.get("server-reload:served"),
            "served_after_file_s~": (events["server-reload:served"] - events["server-reload:file"]) if reload_switched else None,
            "renewed_on_time": renewed_on_time, "file_lag_within_150s": lag_ok,
            "static_kept_old": static_kept, "reload_switched": reload_switched,
            "reload_errors": errors["server-reload"], "static_errors~": errors["server-static"],
            "uri_san": second["uris"], "uri_san_ok": uri_ok, "key_changed": second["serial"] != s1,
            "timeline~": timeline, "listings~": lst,
            "outcome": outcome(ok),
            "detail": "обновление на %s с (план %d), файл в подах через %s с, server-reload отдал новый на %s с, server-static — старый до конца: %s" % (
                renew_s, round(renewal_time - t0), lag, events.get("server-reload:served"), static_kept)}


def main():
    r = measure()
    MATCH.parse_line(json.dumps(r, ensure_ascii=False))
    print(json.dumps({k: r[k] for k in ("variant", "outcome", "detail")}, ensure_ascii=False), flush=True)
    with open(fixture("certmanager"), "w", encoding="utf-8") as f:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
        f.write(END_MARKER + "\n")


if __name__ == "__main__":
    main()
