"""Стенд security/supply-chain: инструменты (Syft, Trivy, Grype, cosign, crane) — контейнерами по дайджесту.

Локальный registry — в compose (registry:5000 из сети compose, localhost:5005
с хоста). Образы стенда собираются из app/Dockerfile: orders:distroless и
orders:debian; третий объект — публичный python:3.11-slim-bookworm по
дайджесту. Для SBOM и скана образы выгружаются в docker-archive (out/*.tar),
чтобы инструменты читали одно и то же без сети.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "out")
PROJECT = "sec-supply"
NETWORK = PROJECT + "_default"
REG = "localhost:5005"

with open(os.path.join(HERE, "images.json"), encoding="utf-8") as f:
    IMAGES = json.load(f)


def image(key):
    i = IMAGES[key]
    return "%s@%s" % (i["ref"], i["digest"])


def sh(*argv, capture=False, check=True, env=None):
    p = subprocess.run(argv, stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.PIPE,
                       text=True, env=env)
    if check and p.returncode != 0:
        sys.exit("команда упала (%d): %s\n%s" % (p.returncode, " ".join(argv), p.stderr[-3000:]))
    return p.stdout


def sh_retry(*argv, tries=4):
    """Команда с сетью (buildx, push): здесь бывают обрывы TLS — повтор с паузой."""
    for attempt in range(tries):
        p = subprocess.run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            return
        time.sleep(5 * (attempt + 1))
    sys.exit("команда упала (%d) после %d попыток: %s\n%s" % (p.returncode, tries, " ".join(argv), p.stderr[-3000:]))


def tool(key, *args, check=True, env=(), workdir="/out"):
    """Инструмент в контейнере, в сети compose, с out/ и кешами баз уязвимостей."""
    argv = ["docker", "run", "--rm", "--network", NETWORK, "-v", OUT + ":/out", "-w", workdir,
            "-v", "sec-trivy-cache:/root/.cache/trivy", "-v", "sec-grype-cache:/root/.cache/grype"]
    for e in env:
        argv += ["-e", e]
    # обязательный вызов при обрыве сети повторяется; ожидаемый отказ (check=False) — нет
    for attempt in range(4 if check else 1):
        p = subprocess.run(argv + [image(key), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0 or not check:
            return p
        time.sleep(5 * (attempt + 1))
    sys.exit("%s %s упал (%d):\n%s" % (key, " ".join(args), p.returncode, p.stderr[-3000:]))


def pull():
    for key in IMAGES:
        for attempt in range(6):  # pull здесь иногда падает с bad record MAC
            if subprocess.run(["docker", "pull", "-q", image(key)], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL).returncode == 0:
                break
            time.sleep(3 * (attempt + 1))
        else:
            sys.exit("не удалось скачать " + image(key))


def digest(ref):
    return sh("docker", "buildx", "imagetools", "inspect", ref, "--format", "{{json .Manifest.Digest}}",
              capture=True).strip().strip('"')


def build():
    """orders:distroless и orders:debian в локальном registry и в out/*.tar; python — в out/python.tar."""
    os.makedirs(OUT, exist_ok=True)
    for t in ("distroless", "debian"):
        tag = "%s/orders:%s" % (REG, t)
        sh("docker", "build", "-q", "--target", t, "-t", tag, os.path.join(HERE, "app"))
        sh("docker", "push", "-q", tag)
        if not os.path.exists(os.path.join(OUT, t + ".tar")):
            sh("docker", "save", "-o", os.path.join(OUT, t + ".tar"), tag)
    if not os.path.exists(os.path.join(OUT, "python.tar")):
        sh("docker", "tag", image("python"), "stand/python:3.11-slim")
        sh("docker", "save", "-o", os.path.join(OUT, "python.tar"), "stand/python:3.11-slim")


def up():
    pull()
    for attempt in range(5):
        p = subprocess.run(["docker", "compose", "-p", PROJECT, "-f", os.path.join(HERE, "compose.yml"), "up", "-d", "--wait"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            break
        time.sleep(5)
    else:
        sys.exit("compose up не удался:\n" + p.stderr[-2000:])
    build()


def down():
    pass
