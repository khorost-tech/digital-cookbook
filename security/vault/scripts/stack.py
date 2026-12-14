"""Стенд security/vault: Vault и PostgreSQL в compose, vaultbench — в контейнере Go в той же сети.

Vault поднимается в режиме server: `vaultbench init` инициализирует его одним
ключом и распечатывает (ключ и root-токен — в out/vault-init.json, только для
стенда), `vaultbench setup` включает движки, политики и роли.
"""

import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "out")
PROJECT = "sec-vault"
NETWORK = PROJECT + "_default"

with open(os.path.join(HERE, "images.json"), encoding="utf-8") as f:
    IMAGES = json.load(f)


def image(key):
    i = IMAGES[key]
    return "%s@%s" % (i["ref"], i["digest"])


def sh(*argv, capture=False, check=True, stdin=None):
    p = subprocess.run(argv, input=stdin, stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                       stderr=subprocess.PIPE, text=True)
    if check and p.returncode != 0:
        sys.exit("команда упала (%d): %s\n%s" % (p.returncode, " ".join(argv), p.stderr[-3000:]))
    return p.stdout


def compose(*args, capture=False):
    return sh("docker", "compose", "-p", PROJECT, "-f", os.path.join(HERE, "compose.yml"), *args, capture=capture)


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
    if os.path.exists(os.path.join(OUT, "vaultbench")):
        return
    for attempt in range(3):  # модули тянутся из сети
        p = subprocess.run(["docker", "run", "--rm", "-v", os.path.join(HERE, "go") + ":/src", "-v", OUT + ":/out",
                            "-v", "sec-gomod:/go/pkg/mod", "-v", "sec-gocache:/root/.cache/go-build", "-w", "/src",
                            image("golang"), "go", "build", "-o", "/out/vaultbench", "./cmd/vaultbench"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if p.returncode == 0:
            return
        time.sleep(5)
    sys.exit("сборка vaultbench упала:\n" + p.stdout[-3000:])


def bench(*args, check=True):
    """Одна строка JSON от vaultbench → dict."""
    out = sh("docker", "run", "--rm", "--network", NETWORK, "-e", "VAULT_ADDR=http://vault:8200",
             "-v", OUT + ":/out", image("golang"), "/out/vaultbench", *args, capture=True, check=check)
    return json.loads(out.strip().splitlines()[-1])


def up():
    """Vault распечатан и настроен, PostgreSQL готов, vaultbench собран."""
    pull()
    build()
    for attempt in range(5):
        p = subprocess.run(["docker", "compose", "-p", PROJECT, "-f", os.path.join(HERE, "compose.yml"), "up", "-d", "--wait"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if p.returncode == 0:
            break
        time.sleep(5 * (attempt + 1))
    else:
        sys.exit("compose up не удался:\n" + p.stderr[-2000:])
    for _ in range(60):  # Vault отвечает не сразу после старта контейнера
        if subprocess.run(["docker", "run", "--rm", "--network", NETWORK, image("golang"), "bash", "-c",
                           "exec 3<>/dev/tcp/vault/8200"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            break
        time.sleep(1)
    st = bench("init")
    bench("setup")
    return st


def down():
    pass
