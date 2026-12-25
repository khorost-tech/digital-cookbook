"""Ось sbom: состав образа глазами Syft и Trivy — CycloneDX и SPDX, модули Go из бинарника.

    python3 scripts/run-sbom.py               → варианты distroless, debian, python
    python3 scripts/run-sbom.py distroless
"""

import os

from common import outcome, run
from sbomlib import cdx_purls, go_modules, gomod_requires, kinds, norm, packages, spdx_purls
from stack import OUT, tool

SUBJECTS = {"distroless": "orders:distroless (Go-бинарник на distroless/static)",
            "debian": "orders:debian (тот же бинарник на debian:bookworm-slim)",
            "python": "python:3.11-slim-bookworm по дайджесту"}


def measure(v):
    os.makedirs(os.path.join(OUT, "sbom"), exist_ok=True)
    src = "/out/%s.tar" % v
    base = "/out/sbom/%s" % v
    tool("syft", "docker-archive:" + src, "-o", "cyclonedx-json=%s.syft.cdx.json" % base,
         "-o", "spdx-json=%s.syft.spdx.json" % base, "-q")
    tool("trivy", "image", "--input", src, "--format", "cyclonedx", "--output", base + ".trivy.cdx.json", "--quiet")
    host = os.path.join(OUT, "sbom", v)
    raw_syft = cdx_purls(host + ".syft.cdx.json")
    # компоненты без purl у Syft — файлы образа, у Trivy — сам образ и ОС; считаем пакеты
    syft_cdx, syft_spdx = packages(raw_syft), packages(spdx_purls(host + ".syft.spdx.json"))
    trivy_cdx = packages(cdx_purls(host + ".trivy.cdx.json"))
    sg, tg = go_modules(syft_cdx), go_modules(trivy_cdx)
    want = gomod_requires()
    row = {"probe": SUBJECTS[v] + "; syft cyclonedx-json и spdx-json, trivy image --format cyclonedx",
           "syft_components": len(syft_cdx), "trivy_components": len(trivy_cdx),
           "syft_file_components": len(raw_syft) - len(syft_cdx),
           "syft_kinds": kinds(syft_cdx), "trivy_kinds": kinds(trivy_cdx),
           "go_modules_syft": sorted(sg), "go_modules_trivy": sorted(tg),
           "go_modules_equal": sg == tg,
           "syft_cdx_equals_spdx": {norm(p) for p in syft_cdx if p} == {norm(p) for p in syft_spdx if p},
           }
    # ревизия после пробы: пакеты совпадают на образах с Go, на python Syft
    # видит ещё интерпретатор (generic)
    row["counts_equal"] = len(syft_cdx) == len(trivy_cdx)
    row["python_generic_only_in_syft"] = kinds(syft_cdx).get("generic", 0) - kinds(trivy_cdx).get("generic", 0)
    if v == "python":
        ok = row["syft_cdx_equals_spdx"] and not sg and not tg and len(syft_cdx) - len(trivy_cdx) == row["python_generic_only_in_syft"] == 1
    else:
        row["go_modules_match_gomod"] = sg == want
        row["go_modules_gomod"] = sorted(want)
        if v == "distroless":
            ok = row["go_modules_equal"] and row["go_modules_match_gomod"] and row["syft_cdx_equals_spdx"] and kinds(syft_cdx).get("deb", 0) < 10 and row["counts_equal"]
        else:
            ok = row["go_modules_equal"] and row["go_modules_match_gomod"] and row["syft_cdx_equals_spdx"] and kinds(syft_cdx).get("deb", 0) >= 50 and row["counts_equal"]
    row["outcome"] = outcome(ok)
    row["detail"] = "пакетов: syft %d %s, trivy %d %s; модули Go: syft %d, trivy %d, совпадают: %s; CycloneDX = SPDX: %s" % (
        len(syft_cdx), kinds(syft_cdx), len(trivy_cdx), kinds(trivy_cdx), len(sg), len(tg), sg == tg, row["syft_cdx_equals_spdx"])
    return row


if __name__ == "__main__":
    run("sbom", measure, SUBJECTS)
