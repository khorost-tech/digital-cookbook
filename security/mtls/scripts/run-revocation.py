"""Ось revocation: принимает ли сервер отозванный сертификат — по умолчанию, с CRL и с просроченным CRL.

    python3 scripts/run-revocation.py
    python3 scripts/run-revocation.py go-crl
"""

from common import outcome, run
from stack import bench, start

CERT = {"go": ["-cert", "/out/pki/server.pem", "-key", "/out/pki/server.key"],
        "java": ["--cert", "/out/pki/server.pem", "--key", "/out/pki/server.key"]}
CRL = {
    "go": lambda f: ["-crl", "/out/pki/%s.pem" % f, "-crl-issuer", "/out/pki/issuing.pem"],
    "java": lambda f: ["--crl", "/out/pki/%s.pem" % f],
}
VARIANTS = ["go-default", "go-crl", "go-crl-stale", "java-default", "java-crl", "java-crl-stale"]
# что ожидаем: (отозванный принят, неотозванный orders принят)
EXPECT = {"default": (True, True), "crl": (False, True), "crl-stale": (False, False)}


def measure(v):
    kind, mode = v.split("-", 1)
    opts = CERT[kind] + ([] if mode == "default" else CRL[kind]("crl" if mode == "crl" else "crl-stale"))
    start(kind, opts)
    r = bench("probe", "-pki", "/out/pki", "-url", "https://%s-server:8443/" % kind, "revoked", "orders")
    revoked_ok, orders_ok = r["revoked"]["class"] == "accepted", r["orders"]["class"] == "accepted"
    what = {"default": "без проверки отзыва", "crl": "проверка по CRL выпускающего CA",
            "crl-stale": "проверка по CRL с nextUpdate в прошлом"}[mode]
    return {"probe": "%s-server, %s; клиенты revoked и orders" % (kind, what), "server": kind, "check": mode,
            "results": {k: r[k]["class"] for k in ("revoked", "orders")},
            "errors": {k: r[k].get("error", "") for k in ("revoked", "orders") if r[k].get("error")},
            "revoked_accepted": revoked_ok, "orders_accepted": orders_ok,
            "outcome": outcome((revoked_ok, orders_ok) == EXPECT[mode]),
            "detail": "revoked: %s; orders: %s" % (r["revoked"]["class"], r["orders"]["class"])}


if __name__ == "__main__":
    run("revocation", measure, VARIANTS)
