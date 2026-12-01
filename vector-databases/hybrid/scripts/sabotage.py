"""Реестр диверсий стенда vector-databases/hybrid: каждая проверка обязана краснеть от своей поломки.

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
    ('метрики разошлись с trec_eval', "fixtures/control.jsonl",
     r're:("variant": "metrics".*?"agree": )true', r'\g<1>false'),
    ('RRF в SQL и Go разошлись', "fixtures/control.jsonl",
     r're:("variant": "rrf".*?"identical": )true', r'\g<1>false'),
    ('вектор не выше лексики на Quora', "fixtures/quality.jsonl",
     r're:("variant": "quora".*?"vector_beats_lexical": )true', r'\g<1>false'),
    ('BM25 далеко от BEIR', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"bm25_near_beir": )true', r'\g<1>false'),
    ('FTS не ниже BM25', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"fts_below_bm25": )true', r'\g<1>false'),
    ('RRF BM25 + вектор не выше обоих', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"rrf_bm25_above_both": )true', r'\g<1>false'),
    ('RRF FTS + вектор не ниже вектора', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"pg_rrf_below_vector": )true', r'\g<1>false'),
    ('hybrid Weaviate далеко от RRF', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"weaviate_hybrid_near_rrf": )true', r'\g<1>false'),
    ('нормировка FTS не подняла nDCG', "fixtures/quality.jsonl",
     r're:("variant": "fiqa".*?"fts_norm_above_plain": )true', r'\g<1>false'),
    ('реранкинг вектора не дал прироста', "fixtures/rerank.jsonl",
     r're:("variant": "fiqa-vector".*?"gain_ci_above_zero": )true', r'\g<1>false'),
    ('цепочка через вектор не лучше', "fixtures/rerank.jsonl",
     r're:("variant": "chains".*?"vector_chain_better": )true', r'\g<1>false'),
    ('интервал выигрыша RRF не включает ноль', "fixtures/signals.jsonl",
     r're:("variant": "bootstrap".*?"ci_includes_zero": )true', r'\g<1>false'),
    ('BM25 не выигрывает на точных терминах', "fixtures/signals.jsonl",
     r're:("variant": "terms".*?"bm25_wins_more_on_terms": )true', r'\g<1>false'),
    ('RRF зависит от масштаба', "fixtures/signals.jsonl",
     r're:("variant": "scale".*?"rrf_changed": )0', r'\g<1>3'),
    ('сумма скоров не зависит от масштаба', "fixtures/signals.jsonl",
     r're:("variant": "scale".*?"weighted_depends": )true', r'\g<1>false'),
    ('reranker не поднял nDCG', "fixtures/rerank.jsonl",
     r're:("variant": "fiqa".*?"gain_002": )true', r'\g<1>false'),
    ('исход оси — несовпадение', "fixtures/rerank.jsonl",
     r're:("variant": "fiqa".*?"outcome": )"match"', r'\g<1>"mismatch"'),
    # шумные величины лежат в словарях, а не в списках точек, — диверсия на
    # списки здесь не применима
    ("хеш фикстуры в маркере", "fixtures/RUN-COMPLETE", r're:("quality.jsonl": ")[0-9a-f]', r"\g<1>z"),
]


def make_copy(tmp):
    stand = os.path.join(tmp, "hybrid")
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
