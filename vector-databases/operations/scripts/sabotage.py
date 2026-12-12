"""Реестр диверсий стенда vector-databases/operations: каждая проверка обязана краснеть от своей поломки.

Прогон: копия стенда во временном каталоге. Сначала контрольная копия без
диверсий: её набор обязан пройти; иначе «покраснело» у диверсий ничего не
значит. Затем каждая диверсия по одной: применить замену текста, прогнать
набор (без Docker: STAND_NO_DOCKER=1), ожидать провал. Неприменившаяся диверсия — проваленная
проверка, а не пропуск.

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
    ('CONCURRENTLY дал ошибки', "fixtures/rebuild.jsonl",
     r're:("variant": "pg-concurrently".*?"no_errors": )true', r'\g<1>false'),
    ('CONCURRENTLY заблокировал запросы', "fixtures/rebuild.jsonl",
     r're:("variant": "pg-concurrently".*?"not_blocked": )true', r'\g<1>false'),
    ('обычный REINDEX не блокировал', "fixtures/rebuild.jsonl",
     r're:("variant": "pg-plain".*?"blocked": )true', r'\g<1>false'),
    ('алиас не переключился', "fixtures/rebuild.jsonl",
     r're:("variant": "qdrant".*?"switched": )true', r'\g<1>false'),
    ('восстановление pg изменило recall', "fixtures/backup.jsonl",
     r're:("variant": "pg".*?"same_recall": )true', r'\g<1>false'),
    ('снапшот не быстрее pg_restore', "fixtures/backup.jsonl",
     r're:("variant": "qdrant".*?"faster_than_pg_restore": )true', r'\g<1>false'),
    ('монитор тревожит без регрессий', "fixtures/monitor.jsonl",
     r're:("variant": "canary".*?"quiet_without_regressions": )true', r'\g<1>false'),
    ('монитор пропустил регрессию', "fixtures/monitor.jsonl",
     r're:("variant": "canary".*?"all_caught": )true', r'\g<1>false'),
    ('Java посчитала другой recall', "fixtures/monitor.jsonl",
     r're:("variant": "java".*?"same": )true', r'\g<1>false'),
    ('запрос чужой моделью работает', "fixtures/model.jsonl",
     r're:("variant": "a-vs-b".*?"cross_model_useless": )true', r'\g<1>false'),
    ('перекодированные не потерялись', "fixtures/model.jsonl",
     r're:("variant": "a-vs-b".*?"recoded_lost": )true', r'\g<1>false'),
    ('исход оси — несовпадение', "fixtures/backup.jsonl",
     r're:("variant": "pg".*?"outcome": )"match"', r'\g<1>"mismatch"'),
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("rebuild.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "operations")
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
