"""Ось k8sauth: вход в Vault токеном ServiceAccount — Kubernetes auth (TokenReview) против JWT auth (офлайн).

Нужны kubectl и KUBECONFIG; стенд создаёт namespace cookbook-sec-vault и
ClusterRoleBinding cookbook-sec-vault-tokenreview (system:auth-delegator для
ServiceAccount vault-reviewer) и удаляет их в конце. Vault (в compose) должен
доставать до API-сервера кластера.

    python3 scripts/run-k8sauth.py
"""

import base64
import json
import os
import subprocess
import sys
import time

from common import EXPECTED, outcome, run
from stack import HERE, OUT, bench

NS = "cookbook-sec-vault"
K8S = os.path.join(HERE, "k8s")


def kubectl(*args, check=True):
    p = subprocess.run(["kubectl", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.exit("kubectl %s: %s" % (" ".join(args), p.stderr[-2000:]))
    return p.stdout


def save(name, text):
    d = os.path.join(OUT, "k8s")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "w") as f:
        f.write(text)
    return "/out/k8s/" + name


def cleanup():
    kubectl("delete", "clusterrolebinding", "cookbook-sec-vault-tokenreview", "--ignore-not-found", check=False)
    kubectl("delete", "ns", NS, "--ignore-not-found", "--wait=true", "--timeout=120s", check=False)


def token(sa):
    return save("jwt-" + sa, kubectl("-n", NS, "create", "token", sa, "--audience", "vault", "--duration", "10m").strip())


def tokenreview(jwt):
    """Прямой TokenReview кластера: authenticated true/false."""
    req = json.dumps({"apiVersion": "authentication.k8s.io/v1", "kind": "TokenReview",
                      "spec": {"token": jwt, "audiences": ["vault"]}})
    p = subprocess.run(["kubectl", "create", "-f", "-", "-o", "jsonpath={.status.authenticated}"], input=req,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    return p.stdout.strip() == "true"


def first_false(series, key):
    return next((x["t"] for x in series if not x[key]), None)


def logins(sa_file):
    return {m: bench("k8s-login", "-method", m, "-jwt-file", sa_file) for m in ("kubernetes", "jwt")}


def measure(v):
    cleanup()
    kubectl("create", "ns", NS)
    kubectl("label", "ns", NS, "cookbook.khorost.tech/stand=security-vault")
    kubectl("apply", "-f", os.path.join(K8S, "10-accounts.yaml"))
    try:
        host = kubectl("config", "view", "--raw", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}")
        ca = base64.b64decode(kubectl("config", "view", "--raw", "--minify", "-o",
                                      "jsonpath={.clusters[0].cluster.certificate-authority-data}")).decode()
        issuer = json.loads(kubectl("get", "--raw", "/.well-known/openid-configuration"))["issuer"]
        cfg = bench("k8s-config", "-host", host, "-ca", save("ca.pem", ca),
                    "-reviewer", save("reviewer", kubectl("-n", NS, "create", "token", "vault-reviewer", "--duration", "1h").strip()),
                    "-jwks", save("jwks.json", kubectl("get", "--raw", "/openid/v1/jwks")), "-issuer", issuer)
        app, intruder = token("app"), token("intruder")
        before = {"app": logins(app), "intruder": logins(intruder)}
        with open(os.path.join(OUT, "k8s", "jwt-app")) as f:
            app_jwt = f.read().strip()
        kubectl("-n", NS, "delete", "serviceaccount", "app")
        deleted = time.time()
        # раз в секунду, до 60 с: вход в Vault обоими методами и прямой TokenReview
        series = []
        while time.time() - deleted < 60:
            t = round(time.time() - deleted, 1)
            l = logins(app)
            series.append({"t": t, "kubernetes": l["kubernetes"]["accepted"], "jwt": l["jwt"]["accepted"],
                           "tokenreview": tokenreview(app_jwt)})
            time.sleep(1)
        after = logins(app)
    finally:
        cleanup()
    res = {"app": {m: before["app"][m]["accepted"] for m in ("kubernetes", "jwt")},
           "intruder": {m: before["intruder"][m]["accepted"] for m in ("kubernetes", "jwt")},
           "app_after_sa_deleted": {m: after[m]["accepted"] for m in ("kubernetes", "jwt")}}
    k8s_reject = first_false(series, "kubernetes")
    tr_reject = first_false(series, "tokenreview")
    jwt_always = all(x["jwt"] for x in series)
    # гипотеза пересмотрена после пробы (expected.json → k8sauth.revision_after_probe)
    within = EXPECTED["k8sauth"]["revision_after_probe"]["reject_within_s"]
    ok = (res["app"] == {"kubernetes": True, "jwt": True} and res["intruder"] == {"kubernetes": False, "jwt": False}
          and res["app_after_sa_deleted"] == {"kubernetes": False, "jwt": True}
          and k8s_reject is not None and k8s_reject <= within and jwt_always)
    return {"probe": "роль app: SA app в %s, audience vault; токены kubectl create token на 10 мин; потом SA app удалён" % NS,
            "jwks_keys": cfg["jwks_keys"], **res,
            "kubernetes_rejects_after_delete": k8s_reject is not None, "jwt_accepts_whole_window": jwt_always,
            "kubernetes_first_reject_s~": k8s_reject, "tokenreview_first_reject_s~": tr_reject,
            "kubernetes_accepted_after_delete_s~": max([x["t"] for x in series if x["kubernetes"]], default=None),
            "series~": series,
            "errors~": {"intruder": {m: before["intruder"][m]["error"] for m in ("kubernetes", "jwt")},
                        "after": {m: after[m]["error"] for m in ("kubernetes", "jwt")}},
            "outcome": outcome(ok),
            "detail": "app: %s; intruder: %s; после удаления SA: Kubernetes auth отказ с %s с (TokenReview — с %s с), JWT пускал все %d с" % (
                res["app"], res["intruder"], k8s_reject, tr_reject, 60)}


if __name__ == "__main__":
    run("k8sauth", measure, ["volga"])
