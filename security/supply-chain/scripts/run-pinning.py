"""Ось pinning: что ломает сборку, а что проходит молча — go.mod, go.sum, тег против дайджеста.

Сборки — в контейнере Go с копией app/ и пустым кешем модулей (модули
тянутся заново, go.sum проверяется по-настоящему).

    python3 scripts/run-pinning.py           → варианты readonly, checksum, tag
"""

import os
import re
import shutil
import subprocess

from common import outcome, run
from stack import OUT, image, tool

R = "registry:5000/orders"


def gobuild(src, *flags):
    """go build в копии app/: (код, последняя строка вывода, изменился ли go.mod)."""
    before = open(os.path.join(src, "go.mod")).read()
    p = subprocess.run(["docker", "run", "--rm", "-v", src + ":/src", "-w", "/src", "-e", "GOMODCACHE=/tmp/mod",
                        "-e", "GOFLAGS=" + " ".join(flags), image("golang"), "go", "build", "-o", "/tmp/orders", "."],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = [l for l in p.stdout.strip().splitlines() if l.strip()]
    # главная строка ошибки, а не справочный хвост вывода go
    key = next((l for l in lines if "checksum mismatch" in l or "no required module" in l), lines[-1] if lines else "")
    return p.returncode, key.strip()[:300], open(os.path.join(src, "go.mod")).read() != before


def copy_app(name):
    dst = os.path.join(OUT, "pin", name)
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(os.path.join(os.path.dirname(OUT), "app"), dst)
    return dst


def measure(v):
    if v == "readonly":
        # из go.mod убран require модуля, который импортирует код
        res = {}
        for mode in ("readonly", "mod"):
            src = copy_app("readonly-" + mode)
            gm = os.path.join(src, "go.mod")
            text = open(gm).read()
            open(gm, "w").write(re.sub(r"\n\s*github.com/google/uuid v[^\n]*", "", text, count=1))
            res[mode] = gobuild(src, "-mod=" + mode)
        ok = res["readonly"][0] != 0 and res["mod"][0] == 0 and res["mod"][2] and not res["readonly"][2]
        return {"probe": "из go.mod удалён require github.com/google/uuid, импорт в коде остался; go build -mod=readonly и -mod=mod",
                "readonly_fails": res["readonly"][0] != 0, "readonly_error": res["readonly"][1],
                "mod_builds": res["mod"][0] == 0, "mod_rewrote_gomod": res["mod"][2],
                "outcome": outcome(ok),
                "detail": "-mod=readonly: %s; -mod=mod: %s, go.mod переписан: %s" % (
                    "отказ" if res["readonly"][0] else "собрал", "собрал" if res["mod"][0] == 0 else "отказ", res["mod"][2])}
    if v == "checksum":
        src = copy_app("checksum")
        gs = os.path.join(src, "go.sum")
        text = open(gs).read()
        # хеш модуля pgx в go.sum подменён — как будто модуль в прокси подменили после первой сборки
        bad = re.sub(r"(github.com/jackc/pgx/v5 v[\d.]+ h1:)(\S)", lambda m: m.group(1) + ("A" if m.group(2) != "A" else "B"), text, count=1)
        open(gs, "w").write(bad)
        code, last, _ = gobuild(src, "-mod=readonly")
        ok = code != 0 and "checksum mismatch" in last
        return {"probe": "в go.sum подменён хеш github.com/jackc/pgx/v5, кеш модулей пустой; go build -mod=readonly",
                "build_fails": code != 0, "checksum_mismatch": "checksum mismatch" in last, "error": last, "outcome": outcome(ok),
                "detail": "сборка: %s — %s" % ("отказ" if code else "собрал", last[:120])}
    # tag: тег перезаписывается, дайджест — нет
    tool("crane", "copy", R + ":distroless", R + ":pin", "--insecure")
    first = tool("crane", "digest", R + ":pin", "--insecure").stdout.strip()
    tool("crane", "copy", R + ":debian", R + ":pin", "--insecure")
    second = tool("crane", "digest", R + ":pin", "--insecure").stdout.strip()
    old = tool("crane", "manifest", "%s@%s" % (R, first), "--insecure", check=False)
    ok = first != second and old.returncode == 0
    return {"probe": "orders:pin ← orders:distroless, затем orders:pin ← orders:debian; crane digest и crane manifest по старому дайджесту",
            "tag_digest_changed": first != second, "old_digest_still_resolves": old.returncode == 0,
            "outcome": outcome(ok),
            "detail": "дайджест тега сменился: %s; старый дайджест по-прежнему отдаёт тот же манифест: %s" % (first != second, old.returncode == 0)}


if __name__ == "__main__":
    run("pinning", measure, ["readonly", "checksum", "tag"])
