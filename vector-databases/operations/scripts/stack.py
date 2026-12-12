"""Стенд vector-databases/operations: PostgreSQL и Qdrant в compose, obench (Go),
вторая модель эмбеддингов (Python) и Java-проверка монитора — в контейнерах.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET = os.path.normpath(os.path.join(HERE, "..", "dataset", "data"))
OUT = os.path.join(HERE, "out")
PROJECT = "vdb-operations"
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
    for f in ("corpus.f32", "queries.f32", "gt.i32", "gt.rows"):
        if not os.path.exists(os.path.join(DATASET, "quora", f)):
            sys.exit("нет %s/quora/%s — сначала соберите стенд dataset" % (DATASET, f))


def build():
    os.makedirs(OUT, exist_ok=True)
    sh("docker", "run", "--rm", "-v", os.path.join(HERE, "go") + ":/src", "-v", OUT + ":/out",
       "-v", "vdb-gomod:/go/pkg/mod", "-v", "vdb-gocache:/root/.cache/go-build", "-w", "/src", image("golang"),
       "go", "build", "-o", "/out/obench", "./cmd/obench")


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


def obench(*args):
    out = sh("docker", "run", "--rm", "--network", NETWORK, "-v", DATASET + ":/data:ro", "-v", OUT + ":/out",
             image("golang"), "/out/obench", *args, capture=True)
    return json.loads(out.strip().splitlines()[-1])


def pg_exec(*argv):
    """Команда внутри контейнера PostgreSQL (pg_dump, pg_restore, stat) → stdout."""
    return sh("docker", "exec", "%s-pg-1" % PROJECT, *argv, capture=True)


def model_b():
    """Векторы модели B (all-MiniLM-L6-v2) для первых 100 000 документов → out/model-b."""
    if os.path.exists(os.path.join(OUT, "model-b", "queries.f32")):
        return {"cached": True}
    sh("docker", "build", "-q", "-t", "vdb-operations-embed", os.path.join(HERE, "embed"))
    out = sh("docker", "run", "--rm", "-v", DATASET + ":/data:ro", "-v", OUT + ":/out", "vdb-operations-embed",
             "/data/quora", "/out/model-b", "100000", "200", capture=True)
    return json.loads(out.strip().splitlines()[-1])


def java_canary():
    """Recall контрольного набора Java-клиентом (JDBC + pgvector-java)."""
    java = os.path.join(HERE, "java")
    jar = os.path.join(java, "target", "operations-java-1.jar")
    for attempt in range(5):
        p = subprocess.run(["docker", "run", "--rm", "-v", java + ":/p", "-v", "vdb-m2:/root/.m2", "-w", "/p",
                            image("maven"), "mvn", "-q", "-B", "package", "dependency:copy-dependencies",
                            "-DoutputDirectory=target/lib"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if p.returncode == 0 and os.path.exists(jar):
            break
    else:
        sys.exit("сборка Java не удалась:\n" + p.stdout[-3000:])
    out = sh("docker", "run", "--rm", "--network", NETWORK, "-v", java + ":/p", "-v", DATASET + ":/data:ro", "-w", "/p",
             image("maven"), "java", "-cp", "target/operations-java-1.jar:target/lib/*", "vdb.Canary", "/data/quora",
             "jdbc:postgresql://pg:5432/vdb", capture=True)
    return json.loads([l for l in out.splitlines() if l.startswith("{")][-1])


def command(*args):
    return "obench " + " ".join(args)
