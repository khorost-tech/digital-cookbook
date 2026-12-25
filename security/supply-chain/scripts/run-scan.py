"""Ось scan: Trivy и Grype на одних образах; Grype по образу и по SBOM.

Множества сравниваются по паре (уязвимость, пакет); идентификатор GHSA
сводится к CVE, если сканер его указал. Абсолютные числа зависят от базы
уязвимостей на день прогона — с «~».

    python3 scripts/run-scan.py              → distroless, debian, python
"""

import json
import os

from common import EXPECTED, outcome, run
from stack import OUT, tool

SUBJECTS = ("distroless", "debian", "python")


def trivy_set(v):
    p = tool("trivy", "image", "--input", "/out/%s.tar" % v, "--scanners", "vuln", "--format", "json", "--quiet")
    d = json.loads(p.stdout)
    out = set()
    for r in d.get("Results", []) or []:
        for x in r.get("Vulnerabilities", []) or []:
            out.add((x["VulnerabilityID"], x["PkgName"]))
    return out, d.get("Trivy", {}).get("Version", "")


def grype_set(src):
    p = tool("grype", src, "-o", "json", "-q")
    d = json.loads(p.stdout)
    out = set()
    for m in d.get("matches", []):
        vid = m["vulnerability"]["id"]
        if not vid.startswith("CVE-"):
            for r in m.get("relatedVulnerabilities", []):
                if r["id"].startswith("CVE-"):
                    vid = r["id"]
                    break
        out.add((vid, m["artifact"]["name"]))
    return out, d.get("descriptor", {}).get("db", {}).get("status", {}).get("built", "")


def measure(v):
    t, _ = trivy_set(v)
    g, gdb = grype_set("docker-archive:/out/%s.tar" % v)
    sbom = "/out/sbom/%s.syft.cdx.json" % v
    if not os.path.exists(os.path.join(OUT, "sbom", v + ".syft.cdx.json")):
        tool("syft", "docker-archive:/out/%s.tar" % v, "-o", "cyclonedx-json=" + sbom, "-q")
    gs, _ = grype_set("sbom:" + sbom)
    union, inter = t | g, t & g
    jac = len(inter) / len(union) if union else 1.0
    t_ids, g_ids = {x[0] for x in t}, {x[0] for x in g}
    row = {"probe": "trivy image --input и grype docker-archive: одного образа (%s); grype sbom: по CycloneDX от Syft" % v,
           "trivy~": len(t), "grype~": len(g), "both~": len(inter), "only_trivy~": len(t - g), "only_grype~": len(g - t),
           "jaccard~": round(jac, 3), "grype_sbom~": len(gs), "grype_db_built~": gdb,
           "sets_differ": t != g, "jaccard_at_least_min": jac >= EXPECTED["scan"]["revision_after_probe"]["jaccard_min"],
           "grype_sbom_equals_image": gs == g,
           "many_findings": len(t | g) >= 20,
           "examples_only_trivy~": sorted(t - g)[:5], "examples_only_grype~": sorted(g - t)[:5]}
    if v == "distroless":
        ok = row["grype_sbom_equals_image"] and len(union) < 20
    else:
        # ревизия после пробы: различаются, но сходятся (Жаккар ≥ jaccard_min)
        ok = row["sets_differ"] and row["jaccard_at_least_min"] and row["grype_sbom_equals_image"] and row["many_findings"]
    row["outcome"] = outcome(ok)
    row["detail"] = "trivy %d, grype %d, общих %d (Жаккар %.2f); grype по SBOM %d — как по образу: %s" % (
        len(t), len(g), len(inter), jac, len(gs), gs == g)
    return row


if __name__ == "__main__":
    run("scan", measure, SUBJECTS)
