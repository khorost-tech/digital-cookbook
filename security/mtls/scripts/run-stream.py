"""Ось stream: долгий gRPC-stream поверх mTLS после истечения сертификата клиента.

Клиент orders выпускает себе сертификат на 5 с, открывает Watch (сообщение
каждые 0,5 с) и раз в секунду вызывает Check через тот же ClientConn; опрос
30 с. Сервер — grpc-go с MaxConnectionAge и MaxConnectionAgeGrace или без них.

    python3 scripts/run-stream.py
    python3 scripts/run-stream.py age-grace
"""

import re
import subprocess

from common import outcome, run
from stack import bench, start

DUR, AGE, GRACE = "30s", "10s", "5s"
# вариант: (опции сервера, срок сертификата клиента)
VARIANTS = {
    "noage": ([], "5s"),
    "age": (["-max-age", AGE], "5s"),
    "age-grace": (["-max-age", AGE, "-grace", GRACE], "5s"),
    "age-grace-valid": (["-max-age", AGE, "-grace", GRACE], "1h"),
}
WHAT = {"noage": "MaxConnectionAge и Grace по умолчанию (бесконечны), сертификат клиента на 5 с",
        "age": "MaxConnectionAge 10 с, Grace по умолчанию (бесконечен), сертификат клиента на 5 с",
        "age-grace": "MaxConnectionAge 10 с, MaxConnectionAgeGrace 5 с, сертификат клиента на 5 с",
        "age-grace-valid": "контроль: MaxConnectionAge 10 с, MaxConnectionAgeGrace 5 с, сертификат клиента на 1 ч"}
# окно GOAWAY: 10 с ± 10% плюс шаг Check (1 с) и запас 0,5 с. Окно обрыва — GOAWAY + Grace 5 с
# + до 1 с, которую grpc-go ждёт перед закрытием TCP, + шаг Watch; данные идут не дольше 1,1 × 10 + 5 с.
GOAWAY = (9.0, 12.5)
CUT = (13.5, 17.5)
LAST_DATA = 16.5


def server_lifetime():
    """Самое долгое соединение по журналу grpc-server, с."""
    logs = subprocess.run(["docker", "logs", "grpc-server"], capture_output=True, text=True).stderr
    return max([float(x) for x in re.findall(r"закрыто через ([\d.]+) с", logs)] or [0.0])


def measure(v):
    opts, ttl = VARIANTS[v]
    start("grpc", opts)
    r = bench("stream", "-pki", "/out/pki", "-url", "grpc-server:8443", "-ttl", ttl, "-dur", DUR)
    life = server_lifetime()
    full = r["stream_end"] == "клиент: срок опроса вышел"
    cut = (r["stream_end"].startswith("Unavailable") and CUT[0] <= r["stream_end_s"] <= CUT[1]
           and r["last_tick_s"] <= LAST_DATA)
    goaway = GOAWAY[0] <= r["first_check_fail_s"] <= GOAWAY[1]
    fresh_rejected = not r["fresh_conn_ok"]
    if v == "noage":
        ok = (full and r["ticks_after_expiry"] >= 45 and r["checks_fail"] == 0 and r["checks_ok_after_expiry"] >= 20
              and fresh_rejected and r["expired_seen"])
    elif v == "age":
        ok = full and goaway and r["checks_ok_after_expiry"] >= 2 and fresh_rejected and r["expired_seen"]
    elif v == "age-grace":
        ok = cut and goaway and fresh_rejected and r["expired_seen"]
    else:
        ok = cut and r["checks_fail"] == 0 and r["fresh_conn_ok"]
    end = "дожил до конца опроса" if full else "оборван на %.1f с (%s)" % (r["stream_end_s"], r["stream_end"])
    checks = ("все %d прошли" % r["checks_ok"] if r["checks_fail"] == 0 else
              "прошло %d, первый отказ на %.0f с (%s)" % (r["checks_ok"], r["first_check_fail_s"], ", ".join(sorted(r["check_fail_classes"]))))
    return {"probe": WHAT[v], "server_opts": opts, "client_ttl": ttl, "duration": DUR,
            "stream_full": full, "stream_cut_in_window": cut, "goaway_in_window": goaway,
            "stream_end": r["stream_end"], "expired_seen": r["expired_seen"], "fresh_conn_ok": r["fresh_conn_ok"],
            "check_fail_classes~": sorted(r["check_fail_classes"]), "fresh_conn_class~": r["fresh_conn_class"],
            "first_check_error~": r["first_check_error"], "fresh_conn_error~": r["fresh_conn_error"], "fresh_attempts~": r["fresh_attempts"],
            "server_conn_lifetime_s~": life,
            "cert_expiry_s~": r["cert_expiry_s"], "ticks~": r["ticks"], "ticks_after_expiry~": r["ticks_after_expiry"],
            "last_tick_s~": r["last_tick_s"], "stream_end_s~": r["stream_end_s"], "checks_ok~": r["checks_ok"],
            "checks_fail~": r["checks_fail"], "checks_ok_after_expiry~": r["checks_ok_after_expiry"],
            "first_check_fail_s~": r["first_check_fail_s"],
            "outcome": outcome(ok),
            "detail": "сертификат клиента истёк на %.1f с; stream: %s, последнее сообщение на %.1f с, после истечения сертификата %d; соединение на сервере прожило %.1f с; Check по тому же ClientConn: %s; новое соединение: %s" % (
                r["cert_expiry_s"], end, r["last_tick_s"], r["ticks_after_expiry"], life, checks,
                "пустило" if r["fresh_conn_ok"] else "отказ (%s)" % r["fresh_conn_class"])}


if __name__ == "__main__":
    run("stream", measure, VARIANTS)
