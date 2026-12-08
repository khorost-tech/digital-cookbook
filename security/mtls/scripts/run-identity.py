"""Ось identity: кого пускает сервер с RequireAndVerifyClientCert — с проверкой SPIFFE ID и без неё.

    python3 scripts/run-identity.py            → фикстура fixtures/identity.jsonl
    python3 scripts/run-identity.py go-san     → один вариант, без записи
"""

from common import outcome, run
from stack import bench, start

ORDERS = "spiffe://cookbook.test/ns/shop/sa/orders"
CLIENTS = ["none", "foreign", "expired", "billing", "orders"]
UNTRUSTED = ["none", "foreign", "expired"]
CERT = {"go": ["-cert", "/out/pki/server.pem", "-key", "/out/pki/server.key"],
        "java": ["--cert", "/out/pki/server.pem", "--key", "/out/pki/server.key"]}
ALLOW = {"go": ["-allow", ORDERS], "java": ["--allow", ORDERS]}
VARIANTS = ["control", "go-chain", "go-san", "java-chain", "java-san"]



def measure(v):
    if v == "control":
        # проба сама по себе: свой клиент пускается, клиент без сертификата — нет
        start("go", CERT["go"])
        r = bench("probe", "-pki", "/out/pki", "-url", "https://go-server:8443/", "none", "orders")
        ok = r["orders"]["class"] == "accepted" and r["none"]["class"] != "accepted"
        return {"probe": "go-server без проверки identity; клиенты none и orders", "results": {k: x["class"] for k, x in r.items()},
                "control_ok": ok, "outcome": outcome(ok),
                "detail": "orders: %s, none: %s" % (r["orders"]["class"], r["none"]["class"])}
    kind, mode = v.split("-")
    start(kind, CERT[kind] + (ALLOW[kind] if mode == "san" else []))
    r = bench("probe", "-pki", "/out/pki", "-url", "https://%s-server:8443/" % kind, *CLIENTS)
    cls = {k: r[k]["class"] for k in CLIENTS}
    orders_ok = cls["orders"] == "accepted" and r["orders"].get("peer") == ORDERS
    untrusted_rejected = all(cls[c] != "accepted" for c in UNTRUSTED)
    billing_accepted = cls["billing"] == "accepted"
    expect_billing = mode == "chain"
    ok = orders_ok and untrusted_rejected and billing_accepted == expect_billing
    return {"probe": "%s-server, %s; клиенты %s" % (kind, "только цепочка" if mode == "chain" else "цепочка + SPIFFE ID = orders",
                                                    ", ".join(CLIENTS)),
            "server": kind, "check": mode, "results": cls,
            "errors": {k: r[k].get("error", "") for k in CLIENTS if r[k].get("error")},
            "orders_accepted": orders_ok, "untrusted_rejected": untrusted_rejected,
            "billing_accepted": billing_accepted, "outcome": outcome(ok),
            "detail": "; ".join("%s: %s" % (k, cls[k]) for k in CLIENTS)}


if __name__ == "__main__":
    run("identity", measure, VARIANTS)
