"""Стенд vector-databases/hybrid: PostgreSQL и Weaviate в compose, hbench (Go),
переранжирование и контроль метрик (Python) и RRF на Java — в контейнерах.

Прогоны (top-100 на запрос) лежат в out/runs — их читают и Go, и Python, и Java.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET = os.path.normpath(os.path.join(HERE, "..", "dataset", "data"))
OUT = os.path.join(HERE, "out")
RUNS = os.path.join(OUT, "runs")
PROJECT = "vdb-hybrid"
NETWORK = PROJECT + "_default"

with open(os.path.join(HERE, "images.json"), encoding="utf-8") as f:
    IMAGES = json.load(f)


def image(key):
    i = IMAGES[key]
    return "%s@%s" % (i["ref"], i["digest"])


def sh(*argv, capture=False):
    p = subprocess.run(argv, stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if p.returncode != 0:
        sys.exit("команда упала (%d): %s\n%s" % (p.returncode, " ".join(argv), p.stderr[-3000:]))
    return p.stdout


def check_dataset():
    for corpus in ("fiqa", "quora"):
        for f in ("corpus.jsonl", "corpus.f32", "queries.f32", "queries.jsonl", "qrels/test.tsv"):
            if not os.path.exists(os.path.join(DATASET, corpus, f)):
                sys.exit("нет %s/%s/%s — сначала соберите стенд dataset" % (DATASET, corpus, f))


def build():
    os.makedirs(RUNS, exist_ok=True)
    sh("docker", "run", "--rm", "-v", os.path.join(HERE, "go") + ":/src", "-v", OUT + ":/out",
       "-v", "vdb-gomod:/go/pkg/mod", "-v", "vdb-gocache:/root/.cache/go-build", "-w", "/src", image("golang"),
       "go", "build", "-o", "/out/hbench", "./cmd/hbench")
    sh("docker", "build", "-q", "-t", "vdb-hybrid-rerank", os.path.join(HERE, "rerank"))


def up():
    check_dataset()
    for attempt in range(5):
        p = subprocess.run(["docker", "compose", "-p", PROJECT, "-f", os.path.join(HERE, "compose.yml"), "up", "-d", "--wait"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            break
        time.sleep(5 * (attempt + 1))
    else:
        sys.exit("compose up не удался:\n" + p.stderr[-2000:])
    build()


def hbench(*args):
    out = sh("docker", "run", "--rm", "--network", NETWORK, "-v", DATASET + ":/data:ro", "-v", OUT + ":/out",
             image("golang"), "/out/hbench", *args, capture=True)
    return json.loads(out.strip().splitlines()[-1])


def python(script, *args):
    """rerank.py или evaluate.py в контейнере с моделью и pytrec_eval."""
    out = sh("docker", "run", "--rm", "-v", DATASET + ":/data:ro", "-v", OUT + ":/out", "vdb-hybrid-rerank",
             "python", "/app/" + script, *args, capture=True)
    return json.loads(out.strip().splitlines()[-1])


def java_rrf(corpus):
    """RRF на Java по прогонам pg-fts и pg-vector → out/runs/<корпус>-java-rrf.tsv."""
    java = os.path.join(HERE, "java")
    jar = os.path.join(java, "target", "hybrid-java-1.jar")
    for attempt in range(5):
        p = subprocess.run(["docker", "run", "--rm", "-v", java + ":/p", "-v", "vdb-m2:/root/.m2", "-w", "/p",
                            image("maven"), "mvn", "-q", "-B", "package"], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True)
        if p.returncode == 0 and os.path.exists(jar):
            break
    else:
        sys.exit("сборка Java не удалась:\n" + p.stdout[-3000:])
    sh("docker", "run", "--rm", "-v", java + ":/p", "-v", OUT + ":/out", "-w", "/p", image("maven"),
       "java", "-cp", "target/hybrid-java-1.jar", "vdb.Rrf", "/out/runs/%s-pg-fts.tsv" % corpus,
       "/out/runs/%s-pg-vector.tsv" % corpus, "/out/runs/%s-java-rrf.tsv" % corpus)


def same_runs(a, b):
    """Сколько запросов с одинаковой выдачей в двух прогонах (и сколько всего)."""
    def read(name):
        out = {}
        with open(os.path.join(RUNS, name + ".tsv"), encoding="utf-8") as f:
            for line in f:
                q, d, _ = line.rstrip("\n").split("\t")
                out.setdefault(q, []).append(d)
        return out
    ra, rb = read(a), read(b)
    return sum(1 for q in ra if ra[q] == rb.get(q)), len(ra)


def command(*args):
    return "hbench " + " ".join(args)
