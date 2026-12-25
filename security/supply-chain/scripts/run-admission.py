"""Ось admission: Sigstore policy-controller допускает в namespace только подписанные образы (Kubernetes).

Нужны kubectl, KUBECONFIG и интернет у кластера. Стенд ставит
policy-controller helm-чартом в cosign-system (только на время прогона,
webhook — лишь для namespace с меткой policy.sigstore.dev/include=true),
пушит в ttl.sh два образа на 1 ч (подписанный ключом стенда и нет) и в конце
удаляет всё: релиз, CRD, политику, namespace'ы.

    python3 scripts/run-admission.py
"""

import json
import os
import secrets
import subprocess
import sys
import time

from common import outcome, run
from stack import sh_retry, HERE, IMAGES, OUT, image, sh, tool

CHART = "0.10.8"
NS, NS_OFF = "cookbook-sec-supply", "cookbook-sec-supply-off"
BUILDER = "sec-supply-builder"


def kubectl(*args, check=True, stdin=None):
    p = subprocess.run(["kubectl", *args], input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.exit("kubectl %s: %s" % (" ".join(args), p.stderr[-2000:]))
    return p


def helm(*args):
    kc = os.path.abspath(os.environ.get("KUBECONFIG", os.path.expanduser("~/.kube/config")))
    sh_retry("docker", "run", "--rm", "-v", kc + ":/kubeconfig:ro", "-e", "KUBECONFIG=/kubeconfig", "--entrypoint", "sh",
       image("helm"), "-c", "helm repo add sigstore https://sigstore.github.io/helm-charts >/dev/null && helm " + " ".join(args))


def cleanup():
    kubectl("delete", "ns", NS, NS_OFF, "--ignore-not-found", "--wait=true", "--timeout=120s", check=False)
    kubectl("delete", "clusterimagepolicy", "cookbook-sec-supply", "--ignore-not-found", check=False)
    subprocess.run(["docker", "run", "--rm", "-v", os.path.abspath(os.environ.get("KUBECONFIG", "")) + ":/kubeconfig:ro",
                    "-e", "KUBECONFIG=/kubeconfig", image("helm"), "uninstall", "policy-controller", "-n", "cosign-system",
                    "--ignore-not-found", "--wait"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    crds = [c for c in kubectl("get", "crd", "-o", "name", check=False).stdout.split() if "sigstore.dev" in c]
    if crds:
        kubectl("delete", *crds, "--ignore-not-found", check=False)
    kubectl("delete", "ns", "cosign-system", "--ignore-not-found", "--wait=true", "--timeout=120s", check=False)


def push(target, ref):
    sh_retry("docker", "buildx", "build", "--builder", BUILDER, "--platform", "linux/amd64", "--target", target,
       "--provenance=false", "--sbom=false", "-t", ref, "--push", os.path.join(HERE, "app"))
    return tool("crane", "digest", ref).stdout.strip()


def admit(ns, name, ref):
    """Под с образом ref: (допущен ли, текст отказа или образ после мутации)."""
    p = kubectl("-n", ns, "run", name, "--image", ref, "--restart=Never", "--command", "--", "/orders", "version", check=False)
    if p.returncode != 0:
        return False, p.stderr.strip()[-400:]
    img = kubectl("-n", ns, "get", "pod", name, "-o", "jsonpath={.spec.containers[0].image}").stdout
    kubectl("-n", ns, "delete", "pod", name, "--wait=false", check=False)
    return True, img


def measure(v):
    cleanup()
    rnd = secrets.token_hex(4)
    base = "ttl.sh/cookbook-sec-supply-" + rnd
    signed_ref, unsigned_ref = base + "-signed:1h", base + "-unsigned:1h"
    v3_ref = base + "-signed-v3:1h"
    keys = os.path.join(OUT, "keys")
    if not os.path.exists(os.path.join(keys, "cosign.key")):
        os.makedirs(keys, exist_ok=True)
        tool("cosign", "generate-key-pair", env=("COSIGN_PASSWORD=",), workdir="/out/keys")
    signed = push("distroless", signed_ref)
    signed3 = push("distroless", v3_ref)
    unsigned = push("debian", unsigned_ref)
    # один и тот же образ в двух репозиториях: cosign 2 — подпись старым форматом
    # (тег sha256-….sig), cosign 3 — по умолчанию новым бандлом через OCI referrers
    tool("cosign2", "sign", "--key", "/out/keys/cosign.key", "--tlog-upload=false", "--new-bundle-format=false", "--yes",
         "%s@%s" % (signed_ref.rsplit(":", 1)[0], signed), env=("COSIGN_PASSWORD=",), workdir="/out/keys")
    tool("cosign", "sign", "--key", "/out/keys/cosign.key", "--tlog-upload=false", "--use-signing-config=false", "--yes",
         "%s@%s" % (v3_ref.rsplit(":", 1)[0], signed3), env=("COSIGN_PASSWORD=",), workdir="/out/keys")
    v3_tags = tool("crane", "ls", v3_ref.rsplit(":", 1)[0]).stdout.split()
    try:
        helm("install", "policy-controller", "sigstore/policy-controller", "--version", CHART, "-n", "cosign-system",
             "--create-namespace", "--wait", "--timeout", "5m")
        with open(os.path.join(keys, "cosign.pub")) as f:
            key = "\n".join("        " + l for l in f.read().strip().splitlines())
        with open(os.path.join(HERE, "k8s", "policy.yaml.tmpl")) as f:
            pol = f.read().replace("{GLOB}", base + "**").replace("{KEY}", key)
        for attempt in range(10):  # webhook CRD готов не сразу после --wait
            if kubectl("apply", "-f", "-", stdin=pol, check=False).returncode == 0:
                break
            time.sleep(5)
        kubectl("create", "ns", NS)
        kubectl("label", "ns", NS, "policy.sigstore.dev/include=true")
        kubectl("create", "ns", NS_OFF)
        time.sleep(10)  # политика доезжает до webhook'а через ConfigMap
        r = {}
        r["signed"] = admit(NS, "signed", signed_ref)
        r["signed_v3"] = admit(NS, "signed-v3", v3_ref)
        r["unsigned"] = admit(NS, "unsigned", unsigned_ref)
        r["unsigned_off"] = admit(NS_OFF, "unsigned", unsigned_ref)
        tool("crane", "copy", unsigned_ref, signed_ref)  # тег подписанного репозитория перезаписан неподписанным образом
        r["moved_tag"] = admit(NS, "moved", signed_ref)
        r["signed_digest_after_move"] = admit(NS, "pinned", "%s@%s" % (signed_ref.rsplit(":", 1)[0], signed))
    finally:
        cleanup()
    with open(os.path.join(OUT, "admission-debug.json"), "w") as f:  # сырые ответы — для разбора отказов
        json.dump(r, f, ensure_ascii=False, indent=1)
    res = {k: x[0] for k, x in r.items()}
    # ревизия после пробы: подпись cosign 3 (новый бандл) policy-controller 0.13.1 не находит
    want = {"signed": True, "signed_v3": False, "unsigned": False, "unsigned_off": True, "moved_tag": False,
            "signed_digest_after_move": True}
    return {"probe": "policy-controller %s (chart %s), ClusterImagePolicy с ключом стенда для %s**; поды через kubectl run" % (
                "v0.13.1", CHART, "ttl.sh/cookbook-sec-supply-<прогон>") + "; подпись — cosign 2 (--new-bundle-format=false) и cosign 3 (по умолчанию)",
            **{"admitted_" + k: v for k, v in res.items()},
            "signed_rewritten_to_digest": "@sha256:" in r["signed"][1],
            "v3_no_sig_tag": not any(t.endswith(".sig") for t in v3_tags),
            "v3_rejected_no_signatures": "no signatures found" in r["signed_v3"][1],
            "messages~": {k: x[1] for k, x in r.items()},
            "outcome": outcome(res == want),
            "detail": "; ".join("%s: %s" % (k, "допущен" if x else "отклонён") for k, x in res.items())}


if __name__ == "__main__":
    run("admission", measure, ["volga"])
