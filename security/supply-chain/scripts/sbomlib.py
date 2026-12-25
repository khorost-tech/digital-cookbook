"""Разбор SBOM: purl компонентов из CycloneDX и SPDX."""

import json
import os
import re

from stack import HERE


def cdx_purls(path):
    with open(path) as f:
        d = json.load(f)
    return [c.get("purl", "") for c in d.get("components", [])]


def spdx_purls(path):
    with open(path) as f:
        d = json.load(f)
    out = []
    for p in d.get("packages", []):
        for r in p.get("externalRefs", []):
            if r.get("referenceType") == "purl":
                out.append(r["referenceLocator"])
    return out


def norm(purl):
    """purl без квалификаторов и подпути: pkg:golang/github.com/x/y@v1.2.3."""
    return re.split(r"[?#]", purl)[0]


def go_modules(purls):
    """Модули Go из purl, без stdlib и главного модуля (версия (devel))."""
    mods = set()
    for p in map(norm, purls):
        if not p.startswith("pkg:golang/"):
            continue
        body = p[len("pkg:golang/"):]
        name, _, ver = body.rpartition("@") if "@" in body else (body, "", "")
        if name in ("stdlib", "orders") or not ver or "devel" in ver:
            continue  # стандартная библиотека и главный модуль — не зависимости
        mods.add("%s@%s" % (name.replace("%2F", "/"), ver))
    return mods


def gomod_requires():
    """Все require из app/go.mod — прямые и косвенные."""
    mods = set()
    with open(os.path.join(HERE, "app", "go.mod")) as f:
        for line in f:
            m = re.match(r"\s*([\w./-]+) (v[\w.+-]+)", line)
            if m and "." in m.group(1).split("/")[0]:
                mods.add("%s@%s" % (m.group(1), m.group(2)))
    return mods


def kinds(purls):
    """Число компонентов по типу purl: golang, deb, pypi и т. д."""
    out = {}
    for p in purls:
        k = p[4:].split("/", 1)[0] if p.startswith("pkg:") else "без purl"
        out[k] = out.get(k, 0) + 1
    return out


def packages(purls):
    """Пакеты: компоненты с purl, кроме самого образа (pkg:oci, его кладёт SPDX)."""
    return [p for p in purls if p and not p.startswith("pkg:oci/")]
