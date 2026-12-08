"""Реестр диверсий стенда security/mtls: каждая проверка обязана краснеть от своей поломки.

Прогон: копия стенда во временном каталоге. Сначала контрольная копия без
диверсий: её набор обязан пройти; иначе «покраснело» у диверсий ничего не
значит. Затем каждая диверсия по одной: применить замену текста, прогнать
набор, ожидать провал. Неприменившаяся диверсия — проваленная проверка, а не
пропуск.

    python3 scripts/sabotage.py            → по строке на диверсию, код 0 — все сработали

Пока ставится маркер (STAND_MARKER_PENDING=1), диверсии, нацеленные на сам
маркер, пропускаются и называются отдельно.
"""

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (имя, файл относительно стенда, было, стало). «Было» с приставкой re: —
# регулярное выражение, заменяется первое совпадение.
SABOTAGES = [
    ("контроль пробы не сошёлся", "fixtures/identity.jsonl",
     r're:("variant": "control".*?"control_ok": )true', r'\g<1>false'),
    ("клиент без доверенного сертификата пущен", "fixtures/identity.jsonl",
     r're:("variant": "go-san".*?"untrusted_rejected": )true', r'\g<1>false'),
    ("истёкший сертификат принят", "fixtures/identity.jsonl",
     r're:("variant": "java-chain".*?"expired": )"[^"]*"', r'\g<1>"accepted"'),
    ("свой сервис не пущен", "fixtures/identity.jsonl",
     r're:("variant": "java-san".*?"orders_accepted": )true', r'\g<1>false'),
    ("цепочка сама отличила billing от orders", "fixtures/identity.jsonl",
     r're:("variant": "go-chain".*?"billing_accepted": )true', r'\g<1>false'),
    ("проверка SAN пустила billing", "fixtures/identity.jsonl",
     r're:("variant": "java-san".*?"billing_accepted": )false', r'\g<1>true'),
    ("Java отказала по identity в рукопожатии", "fixtures/identity.jsonl",
     r're:("variant": "java-san".*?"billing": )"http-403"', r'\g<1>"alert-bad-certificate"'),
    ("по умолчанию отозванный отклонён", "fixtures/revocation.jsonl",
     r're:("variant": "java-default".*?"revoked_accepted": )true', r'\g<1>false'),
    ("CRL не отклонил отозванный", "fixtures/revocation.jsonl",
     r're:("variant": "go-crl".*?"revoked_accepted": )false', r'\g<1>true'),
    ("CRL отклонил неотозванный", "fixtures/revocation.jsonl",
     r're:("variant": "java-crl".*?"orders_accepted": )true', r'\g<1>false'),
    ("просроченный CRL пустил неотозванный", "fixtures/revocation.jsonl",
     r're:("variant": "go-crl-stale".*?"orders_accepted": )false', r'\g<1>true'),
    ("статический сервер перешёл на новый сертификат", "fixtures/rotation.jsonl",
     r're:("variant": "java-static".*?"switched": )false', r'\g<1>true'),
    ("статический сервер без ошибок после истечения", "fixtures/rotation.jsonl",
     r're:("variant": "go-static".*?"had_errors": )true', r'\g<1>false'),
    ("ошибки статического до истечения v1", "fixtures/rotation.jsonl",
     r're:("variant": "go-static".*?"first_error_ms~": )\d+', r'\g<1>1200'),
    ("перечитывание дало ошибки", "fixtures/rotation.jsonl",
     r're:("variant": "java-reload".*?"had_errors": )false', r'\g<1>true'),
    ("рваная замена не сломала наивное перечитывание", "fixtures/rotation.jsonl",
     r're:("variant": "go-reload-torn-naive".*?"had_errors": )true', r'\g<1>false'),
    ("наивное перечитывание сломалось и после замены", "fixtures/rotation.jsonl",
     r're:("variant": "go-reload-torn-naive".*?"last_error_ms~": )\d+', r'\g<1>25000'),
    ("перечитывание с запасной парой сломалось", "fixtures/rotation.jsonl",
     r're:("variant": "go-reload-torn-keep".*?"had_errors": )false', r'\g<1>true'),
    ("stream оборван без MaxConnectionAge", "fixtures/stream.jsonl",
     r're:("variant": "noage".*?"stream_full": )true', r'\g<1>false'),
    ("по открытому соединению после истечения не прошло", "fixtures/stream.jsonl",
     r're:("variant": "noage".*?"checks_ok_after_expiry~": )\d+', r'\g<1>0'),
    ("новое соединение с истёкшим сертификатом пущено", "fixtures/stream.jsonl",
     r're:("variant": "noage".*?"fresh_conn_ok": )false', r'\g<1>true'),
    ("истечение не названо ни в одной ошибке", "fixtures/stream.jsonl",
     r're:("variant": "age".*?"expired_seen": )true', r'\g<1>false'),
    ("MaxConnectionAge без Grace оборвал stream", "fixtures/stream.jsonl",
     r're:("variant": "age", .*?"stream_full": )true', r'\g<1>false'),
    ("GOAWAY вне окна", "fixtures/stream.jsonl",
     r're:("variant": "age-grace".*?"goaway_in_window": )true', r'\g<1>false'),
    ("Grace не оборвал stream в окне", "fixtures/stream.jsonl",
     r're:("variant": "age-grace".*?"stream_cut_in_window": )true', r'\g<1>false'),
    ("данные после бюджета", "fixtures/stream.jsonl",
     r're:("variant": "age-grace-valid".*?"last_tick_s~": )[\d.]+', r'\g<1>16.9'),
    ("соединение прожило дольше закрытия", "fixtures/stream.jsonl",
     r're:("variant": "age-grace".*?"server_conn_lifetime_s~": )[\d.]+', r'\g<1>18.2'),
    ("контроль: Check с действующим сертификатом отказал", "fixtures/stream.jsonl",
     r're:("variant": "age-grace-valid".*?"checks_fail~": )\d+', r'\g<1>3'),
    ("cert-manager обновил не по плану", "fixtures/certmanager.jsonl",
     r're:("renewed_on_time": )true', r'\g<1>false'),
    ("ключ не сменился", "fixtures/certmanager.jsonl",
     r're:("key_changed": )true', r'\g<1>false'),
    ("файл в поде отстал больше 150 с", "fixtures/certmanager.jsonl",
     r're:("file_lag_within_150s": )true', r'\g<1>false'),
    ("статический под отдал новый сертификат", "fixtures/certmanager.jsonl",
     r're:("static_kept_old": )true', r'\g<1>false'),
    ("под с перечитыванием не перешёл", "fixtures/certmanager.jsonl",
     r're:("reload_switched": )true', r'\g<1>false'),
    ("ошибки у пода с перечитыванием", "fixtures/certmanager.jsonl",
     r're:("reload_errors": )0', r'\g<1>3'),
    ("SPIFFE ID не попал в сертификат", "fixtures/certmanager.jsonl",
     r're:("uri_san_ok": )true', r'\g<1>false'),
    ("исход оси — несовпадение", "fixtures/revocation.jsonl",
     r're:("variant": "go-default".*?"outcome": )"match"', r'\g<1>"mismatch"'),
    ("сводка сравнивает шумные поля", "scripts/run-manifest.py",
     'for k, v in value.items() if not k.endswith("~")}', "for k, v in value.items()}"),
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("identity.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "mtls")
    shutil.copytree(HERE, stand, ignore=shutil.ignore_patterns("__pycache__", ".git", "out", "bin", "target"))
    return stand


def run_suite(stand):
    env = dict(os.environ)
    env["STAND_NO_DOCKER"] = "1"
    proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "scripts", "-p", "test_*.py"],
                          cwd=stand, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def main():
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        rc, out = run_suite(make_copy(os.path.join(tmp, "control")))
        if rc != 0:
            print("КОНТРОЛЬНАЯ КОПИЯ НЕ ПРОШЛА — диверсии не значат ничего\n" + out[-3000:])
            return 1
        print("контрольная копия: зелёная")
        pending = os.environ.get("STAND_MARKER_PENDING") == "1"
        skipped = 0
        for i, (name, rel, old, new) in enumerate(SABOTAGES):
            if pending and rel == "fixtures/RUN-COMPLETE":
                print("пропущена (маркер ставится): %s" % name)
                skipped += 1
                continue
            if rel == "scripts/run-manifest.py" and len(glob.glob(os.path.join(HERE, "fixtures", "manifests", "*.json"))) < 2:
                # сравнение сводок ловит её только при двух сессиях; после первой сравнивать не с чем
                print("пропущена (сводка одна, сравнивать не с чем): %s" % name)
                skipped += 1
                continue
            stand = make_copy(os.path.join(tmp, "s%d" % i))
            path = os.path.join(stand, rel)
            with open(path, encoding="utf-8") as f:
                text = f.read()
            if old.startswith("re:"):
                changed, n = re.subn(old[3:], new, text, count=1)
            else:
                changed, n = text.replace(old, new, 1), text.count(old)
            if n == 0:
                print("НЕ ПРИМЕНИЛАСЬ: %s (%s)" % (name, rel))
                failures += 1
                continue
            with open(path, "w", encoding="utf-8") as f:
                f.write(changed)
            rc, _ = run_suite(stand)
            ok = rc != 0
            failures += 0 if ok else 1
            print("%s: %s" % ("покраснело" if ok else "ОСТАЛОСЬ ЗЕЛЁНЫМ", name))
    print("диверсий: %d, не сработало: %d" % (len(SABOTAGES) - skipped, failures))
    if skipped:
        print("пропущено: %d" % skipped)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
