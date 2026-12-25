"""Ось provenance: аттестации BuildKit — SLSA provenance и SBOM, приложенные к образу.

Сборка orders:distroless builder'ом docker-container (BuildKit по дайджесту)
с --provenance=mode=max --sbom=true в OCI-архив; аттестации читаются из
архива.

    python3 scripts/run-provenance.py
"""

import json
import os
import shutil
import subprocess
import tarfile

from common import outcome, run
from sbomlib import gomod_requires
from stack import sh_retry, HERE, IMAGES, OUT, image, sh

BUILDER = "sec-supply-builder"


def builder():
    if subprocess.run(["docker", "buildx", "inspect", BUILDER], stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL).returncode != 0:
        sh("docker", "buildx", "create", "--name", BUILDER, "--driver", "docker-container",
           "--driver-opt", "image=" + image("buildkit"))


def statements(tar):
    d = os.path.join(OUT, "prov")
    shutil.rmtree(d, ignore_errors=True)
    with tarfile.open(tar) as t:
        t.extractall(d)

    def blob(dg):
        with open(os.path.join(d, "blobs", "sha256", dg.split(":")[1]), "rb") as f:
            return json.loads(f.read())
    with open(os.path.join(d, "index.json")) as f:
        idx = blob(json.load(f)["manifests"][0]["digest"])
    out = {}
    for m in idx["manifests"]:
        if (m.get("annotations") or {}).get("vnd.docker.reference.type") != "attestation-manifest":
            continue
        for l in blob(m["digest"])["layers"]:
            t = (l.get("annotations") or {}).get("in-toto.io/predicate-type")
            if t:
                out[t] = blob(l["digest"])["predicate"]
    return out


def measure(v):
    builder()
    os.makedirs(OUT, exist_ok=True)
    tar = os.path.join(OUT, "prov.tar")
    sh_retry("docker", "buildx", "build", "--builder", BUILDER, "--target", "distroless", "--provenance=mode=max", "--sbom=true",
       "--output", "type=oci,dest=" + tar, os.path.join(HERE, "app"))
    st = statements(tar)
    prov, sbom = st.get("https://slsa.dev/provenance/v1"), st.get("https://spdx.dev/Document")
    deps = [x.get("uri", "") for x in prov["buildDefinition"].get("resolvedDependencies", [])] if prov else []
    base = "pkg:docker/gcr.io/distroless/static-debian12@nonroot?digest=" + IMAGES["distroless"]["digest"]
    golang = "pkg:docker/golang@1.27?digest=" + IMAGES["golang"]["digest"]
    mods = set()
    for p in (sbom or {}).get("packages", []):
        for r in p.get("externalRefs", []):
            loc = r.get("referenceLocator", "")
            if loc.startswith("pkg:golang/") and "@" in loc:
                name, _, ver = loc[len("pkg:golang/"):].split("?")[0].rpartition("@")
                if name not in ("stdlib", "orders") and "devel" not in ver:
                    mods.add("%s@%s" % (name.replace("%2F", "/"), ver))
    scanner = [d for d in deps if "buildkit-syft-scanner" in d]
    row = {"probe": "docker buildx build --provenance=mode=max --sbom=true --output type=oci; BuildKit %s" % IMAGES["buildkit"]["ref"],
           "predicate_types": sorted(st), "provenance_v1": prov is not None, "sbom_spdx": sbom is not None,
           "base_digest_in_provenance": any(d.startswith(base) for d in deps),
           "builder_digest_in_provenance": any(d.startswith(golang) for d in deps),
           "sbom_go_modules_match_gomod": mods == gomod_requires(),
           "sbom_scanner_pinned": all("digest=" in d for d in scanner) if scanner else None,
           "sbom_scanner~": scanner, "resolved_dependencies~": deps,
           "build_type~": prov["buildDefinition"].get("buildType") if prov else None}
    ok = row["provenance_v1"] and row["sbom_spdx"] and row["base_digest_in_provenance"] and row["builder_digest_in_provenance"] and row["sbom_go_modules_match_gomod"]
    row["outcome"] = outcome(ok)
    row["detail"] = "аттестации: %s; в provenance дайджесты базы distroless и golang: %s и %s; модули Go в SBOM = go.mod: %s; сканер SBOM по дайджесту: %s" % (
        ", ".join(sorted(st)), row["base_digest_in_provenance"], row["builder_digest_in_provenance"],
        row["sbom_go_modules_match_gomod"], row["sbom_scanner_pinned"])
    return row


if __name__ == "__main__":
    run("provenance", measure, ["buildx"])
