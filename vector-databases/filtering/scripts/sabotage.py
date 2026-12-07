"""Реестр диверсий стенда vector-databases/filtering: каждая проверка обязана краснеть от своей поломки.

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
    ('темы вне пределов', "fixtures/topics.jsonl",
     r're:("variant": "sizes".*?"in_range": )true', r'\g<1>false'),
    ('чужая тема не труднее для pgvector', "fixtures/topics.jsonl",
     r're:("variant": "pg".*?"other_drops_01": )true', r'\g<1>false'),
    ('чужая тема не медленнее', "fixtures/topics.jsonl",
     r're:("variant": "pg".*?"other_slower": )true', r'\g<1>false'),
    ('Qdrant падает иначе, чем pgvector', "fixtures/topics.jsonl",
     r're:("variant": "qdrant".*?"drop_like_pg": )true', r'\g<1>false'),
    ('Qdrant по чужой теме медленнее', "fixtures/topics.jsonl",
     r're:("variant": "qdrant".*?"time_flat": )true', r'\g<1>false'),
    ('Java вернула другую выдачу', "fixtures/topics.jsonl",
     r're:("variant": "java".*?"identical": )true', r'\g<1>false'),
    ('после DELETE recall ниже 0,9', "fixtures/churn.jsonl",
     r're:("variant": "pg".*?"recall_after_delete_09": )true', r'\g<1>false'),
    ('VACUUM не ускорил', "fixtures/churn.jsonl",
     r're:("variant": "pg".*?"vacuum_faster": )true', r'\g<1>false'),
    ('вставка обратно не вернула recall', "fixtures/churn.jsonl",
     r're:("variant": "qdrant".*?"reinsert_restores": )true', r'\g<1>false'),
    ('частичный индекс не использован', "fixtures/tenants.jsonl",
     r're:("variant": "pg".*?"uses_partial": )true', r'\g<1>false'),
    ('графы арендаторов хуже общего', "fixtures/tenants.jsonl",
     r're:("variant": "qdrant".*?"recall_not_worse": )true', r'\g<1>false'),
    ('арендаторы строятся дольше общего', "fixtures/tenants.jsonl",
     r're:("variant": "qdrant".*?"build_faster": )true', r'\g<1>false'),
    ('счётчик расхождений слеп', "fixtures/consistency.jsonl",
     r're:("variant": "dual-vs-outbox".*?"counter_ok": )true', r'\g<1>false'),
    ('беспорядок не испортил копию', "fixtures/consistency.jsonl",
     r're:("variant": "ordering".*?"naive_breaks": )true', r'\g<1>false'),
    ('перезапуск не потерял версии', "fixtures/consistency.jsonl",
     r're:("variant": "ordering".*?"restart_breaks": )true', r'\g<1>false'),
    ('версии в PostgreSQL не уберегли копию', "fixtures/consistency.jsonl",
     r're:("variant": "ordering".*?"durable_ok": )true', r'\g<1>false'),
    ('защита версией пропустила устаревшее', "fixtures/consistency.jsonl",
     r're:("variant": "ordering".*?"guarded_ok": )true', r'\g<1>false'),
    ('outbox оставил расхождения', "fixtures/consistency.jsonl",
     r're:("variant": "dual-vs-outbox".*?"outbox_zero": )true', r'\g<1>false'),
    ('двойная запись не разошлась', "fixtures/consistency.jsonl",
     r're:("variant": "dual-vs-outbox".*?"dual_diverges_per_crash": )true', r'\g<1>false'),
    ('исход оси — несовпадение', "fixtures/tenants.jsonl",
     r're:("variant": "pg".*?"outcome": )"match"', r'\g<1>"mismatch"'),
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("topics.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "filtering")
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
