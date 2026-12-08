"""Стенд security/mtls: сборка mtlsbench и Java-сервера в контейнерах, серверы и пробы в одной сети Docker.

Всё, что видит читатель, запускается контейнерами с закреплёнными образами
(images.json): Go и JDK на хосте не нужны. PKI выпускается заново на каждый
прогон в out/pki; файлы для ротации — в out/work.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "out")
NETWORK = "sec-mtls"

with open(os.path.join(HERE, "images.json"), encoding="utf-8") as f:
    IMAGES = json.load(f)


def image(key):
    i = IMAGES[key]
    return "%s@%s" % (i["ref"], i["digest"])


def sh(*argv, capture=False, check=True):
    p = subprocess.run(argv, stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.exit("команда упала (%d): %s\n%s" % (p.returncode, " ".join(argv), p.stderr[-3000:]))
    return p.stdout


def pull():
    for key in IMAGES:
        for attempt in range(5):  # pull здесь иногда падает с bad record MAC
            if subprocess.run(["docker", "pull", "-q", image(key)], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(5 * (attempt + 1))
        else:
            sys.exit("не удалось скачать " + image(key))


def build():
    os.makedirs(OUT, exist_ok=True)
    if not os.path.exists(os.path.join(OUT, "mtlsbench")):
        sh("docker", "run", "--rm", "-v", os.path.join(HERE, "go") + ":/src", "-v", OUT + ":/out",
           "-v", "sec-gomod:/go/pkg/mod", "-v", "sec-gocache:/root/.cache/go-build", "-w", "/src",
           image("golang"), "go", "build", "-o", "/out/mtlsbench", "./cmd/mtlsbench")
    if not os.path.exists(os.path.join(OUT, "java", "mtls", "MtlsServer.class")):
        sh("docker", "run", "--rm", "-v", os.path.join(HERE, "java") + ":/src", "-v", OUT + ":/out",
           image("temurin"), "javac", "-d", "/out/java", "/src/src/mtls/MtlsServer.java")


def up():
    """Образы скачаны, бинарники собраны, сеть есть, PKI выпущен заново."""
    pull()
    build()
    if subprocess.run(["docker", "network", "inspect", NETWORK], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode != 0:
        sh("docker", "network", "create", NETWORK)
    return bench("pki", "-dir", "/out/pki")


def bench(*args):
    """Одна строка JSON от mtlsbench → dict."""
    out = sh("docker", "run", "--rm", "--network", NETWORK, "-v", OUT + ":/out", image("golang"),
             "/out/mtlsbench", *args, capture=True)
    return json.loads(out.strip().splitlines()[-1])


SERVERS = {
    "go": lambda opts: [image("golang"), "/out/mtlsbench", "serve", "-ca", "/out/pki/root.pem"] + opts,
    "java": lambda opts: [image("temurin"), "java", "-cp", "/out/java", "mtls.MtlsServer", "--ca", "/out/pki/root.pem"] + opts,
    "grpc": lambda opts: [image("golang"), "/out/mtlsbench", "grpc-serve", "-cert", "/out/pki/server.pem",
                          "-key", "/out/pki/server.key", "-ca", "/out/pki/root.pem"] + opts,
}


def start(kind, opts):
    """Сервер kind (go | java) с опциями; ждёт, пока он примет соединение."""
    name = kind + "-server"
    stop(name)
    sh("docker", "run", "-d", "--name", name, "--network", NETWORK, "-v", OUT + ":/out", *SERVERS[kind](opts))
    for _ in range(100):
        p = subprocess.run(["docker", "run", "--rm", "--network", NETWORK, image("golang"), "bash", "-c",
                            "exec 3<>/dev/tcp/%s/8443" % name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if p.returncode == 0:
            return name
        time.sleep(0.3)
    logs = sh("docker", "logs", name, capture=True, check=False)
    sys.exit("сервер %s не поднялся\n%s" % (name, logs[-2000:]))


def stop(name):
    subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def down():
    for n in ("go-server", "java-server", "grpc-server"):
        stop(n)
