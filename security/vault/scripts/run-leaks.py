"""Ось leaks: где остаётся секрет, переданный «по-простому», — без Vault.

Значение секрета — случайная строка стенда, не настоящий пароль. Три способа:
переменная окружения, файл, скопированный в образ и удалённый следующим слоем,
файл на tmpfs-монтировании.

    python3 scripts/run-leaks.py
"""

import io
import json
import os
import secrets
import subprocess
import tarfile

from common import outcome, run
from stack import HERE, OUT, image, sh

NAME = "sec-vault-leak"


def docker(*args, check=True):
    return sh("docker", *args, capture=True, check=check)


def layers_with(tar_path, needle):
    """Сколько слоёв образа (tar внутри docker save) содержат needle в каком-нибудь файле."""
    found = 0
    with tarfile.open(tar_path) as outer:
        for m in outer.getmembers():
            if not m.isfile():
                continue
            data = outer.extractfile(m).read()
            try:
                inner = tarfile.open(fileobj=io.BytesIO(data))
            except tarfile.TarError:
                continue
            for f in inner.getmembers():
                if f.isfile() and needle.encode() in inner.extractfile(f).read():
                    found += 1
                    break
    return found


def measure(v):
    token = "stand-fake-" + secrets.token_hex(8)
    docker("rm", "-f", NAME, check=False)
    # 1. переменная окружения
    docker("run", "-d", "--name", NAME, "-e", "DB_PASSWORD=" + token, image("busybox"), "sleep", "120")
    env_in_inspect = token in docker("inspect", "-f", "{{json .Config.Env}}", NAME)
    child = docker("exec", NAME, "sh", "-c", 'sh -c "echo $DB_PASSWORD"').strip() == token
    environ = token in docker("exec", NAME, "cat", "/proc/1/environ")
    docker("rm", "-f", NAME)
    # 2. файл на tmpfs
    # секрет — через stdin, не в аргументах: команда контейнера видна в inspect
    docker("run", "-d", "--name", NAME, "--mount", "type=tmpfs,destination=/run/secrets", image("busybox"), "sleep", "120")
    sh("docker", "exec", "-i", NAME, "sh", "-c", "cat > /run/secrets/db", stdin=token + "\n")
    tmpfs_readable = docker("exec", NAME, "cat", "/run/secrets/db").strip() == token
    tmpfs_in_inspect = token in docker("inspect", NAME)
    docker("commit", NAME, NAME + ":committed")
    os.makedirs(OUT, exist_ok=True)
    docker("save", "-o", os.path.join(OUT, "tmpfs.tar"), NAME + ":committed")
    tmpfs_in_image = layers_with(os.path.join(OUT, "tmpfs.tar"), token)
    docker("rm", "-f", NAME)
    # 3. файл в образе, «удалённый» следующим слоем
    with open(os.path.join(HERE, "leak", "token.txt"), "w") as f:
        f.write(token + "\n")
    docker("build", "-q", "-t", NAME + ":layer", os.path.join(HERE, "leak"))
    final = subprocess.run(["docker", "run", "--rm", NAME + ":layer", "cat", "/tmp/token.txt"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    docker("save", "-o", os.path.join(OUT, "layer.tar"), NAME + ":layer")
    layer_hits = layers_with(os.path.join(OUT, "layer.tar"), token)
    history = docker("history", "--no-trunc", "--format", "{{.CreatedBy}}", NAME + ":layer")
    docker("rmi", "-f", NAME + ":layer", NAME + ":committed", check=False)
    os.remove(os.path.join(HERE, "leak", "token.txt"))
    for f in ("tmpfs.tar", "layer.tar"):
        os.remove(os.path.join(OUT, f))
    ok = (env_in_inspect and child and environ and tmpfs_readable and not tmpfs_in_inspect and tmpfs_in_image == 0
          and final.returncode != 0 and layer_hits >= 1)
    return {"probe": "случайная строка стенда как пароль: -e DB_PASSWORD; файл на tmpfs; COPY в образ и rm следующим RUN",
            "env_in_inspect": env_in_inspect, "env_inherited_by_child": child, "env_in_proc_environ": environ,
            "tmpfs_readable": tmpfs_readable, "tmpfs_in_inspect": tmpfs_in_inspect, "tmpfs_layers_in_image": tmpfs_in_image,
            "layer_final_fs_has_file": final.returncode == 0, "layer_count_with_secret": layer_hits,
            "history_shows_copy": "COPY token.txt" in history,
            "outcome": outcome(ok),
            "detail": "env: inspect %s, дочерний %s; tmpfs: inspect %s, в образе слоёв %d; слой: файл в итоговой ФС %s, слоёв с секретом %d" % (
                env_in_inspect, child, tmpfs_in_inspect, tmpfs_in_image, final.returncode == 0, layer_hits)}


if __name__ == "__main__":
    run("leaks", measure, ["docker"])
