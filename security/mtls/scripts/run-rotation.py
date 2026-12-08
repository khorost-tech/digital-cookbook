"""Ось rotation: замена серверного сертификата под потоком запросов.

Сертификат v1 живёт 20 с; на 5-й секунде 30-секундной нагрузки его файлы
заменяются на v2 (1 ч). Каждый запрос — новое рукопожатие клиентом orders.

    python3 scripts/run-rotation.py
    python3 scripts/run-rotation.py go-reload
"""

import time

from common import outcome, run
from stack import bench, start

TTL, DUR, SWAP = "20s", "30s", "5s"
FILES = {"go": ["-cert", "/out/work/%s/server.pem", "-key", "/out/work/%s/server.key"],
         "java": ["--cert", "/out/work/%s/server.pem", "--key", "/out/work/%s/server.key"]}
# вариант: (сервер, опции перечитывания, рваная замена, ожидаем ошибки, ожидаем переход на v2)
VARIANTS = {
    "go-static": ("go", [], False, True, False),
    "go-reload": ("go", ["-reload", "keep"], False, False, True),
    "go-reload-torn-naive": ("go", ["-reload", "naive"], True, True, True),
    "go-reload-torn-keep": ("go", ["-reload", "keep"], True, False, True),
    "java-static": ("java", [], False, True, False),
    "java-reload": ("java", ["--reload"], False, False, True),
}
WHAT = {"go-static": "Go, сертификат загружен при старте (tls.Config.Certificates)",
        "go-reload": "Go, GetCertificate перечитывает файлы при изменении",
        "go-reload-torn-naive": "Go, перечитывание без запасной пары; замена неатомарная (сертификат, 0,5 с, ключ)",
        "go-reload-torn-keep": "Go, перечитывание с прежней парой при ошибке; замена неатомарная",
        "java-static": "Java, KeyStore загружен в SSLContext при старте",
        "java-reload": "Java, свой X509KeyManager перечитывает файлы при изменении"}


def measure(v):
    kind, opts, torn, want_errors, want_switch = VARIANTS[v]
    # свой каталог на вариант и прогон: удалять общий каталог с хоста нельзя —
    # контейнер через bind-mount Docker Desktop может ещё видеть его прежним
    work = "/out/work/%s-%d" % (v, time.time())
    v1 = bench("server-cert", "-pki", "/out/pki", "-dir", work, "-ttl", TTL)
    bench("server-cert", "-pki", "/out/pki", "-dir", work + "/next", "-ttl", "1h")
    start(kind, [f % work.rsplit("/", 1)[1] if "%s" in f else f for f in FILES[kind]] + opts)
    r = bench("load", "-pki", "/out/pki", "-dir", work, "-url", "https://%s-server:8443/" % kind,
              "-dur", DUR, "-swap-at", SWAP, *(["-torn"] if torn else []))
    had_errors = r["errors"] > 0
    ok = had_errors == want_errors and r["switched"] == want_switch
    return {"probe": WHAT[v], "server": kind, "torn": torn, "ttl_v1": TTL, "duration": DUR, "swap_at": SWAP,
            "v1_not_after~": v1["not_after"], "requests~": r["requests"], "errors~": r["errors"],
            "error_kinds": sorted(r["error_classes"]), "error_counts~": r["error_classes"],
            "had_errors": had_errors, "switched": r["switched"], "first_new_ms~": r["first_new_ms"],
            "first_error_ms~": r["first_error_ms"], "last_error_ms~": r["last_error_ms"],
            "outcome": outcome(ok),
            "detail": "%d запросов, ошибок %d (%s), переход на v2: %s%s" % (
                r["requests"], r["errors"], ", ".join(sorted(r["error_classes"])) or "—",
                "да" if r["switched"] else "нет",
                ", первый новый на %d мс" % r["first_new_ms"] if r["first_new_ms"] >= 0 else "")}


if __name__ == "__main__":
    run("rotation", measure, VARIANTS)
