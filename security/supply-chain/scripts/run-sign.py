"""Ось sign: подпись cosign привязана к дайджесту, не к тегу; keyless — к identity.

Ключевая подпись — без Rekor (локальный registry, офлайн-проверка):
`--tlog-upload=false` при подписи, `--insecure-ignore-tlog` при проверке.
Keyless — проверка публичного образа cosign по сертификату Fulcio и Rekor
(нужен интернет).

    python3 scripts/run-sign.py              → варианты key, keyless
"""

import os
import shutil

from common import outcome, run
from stack import IMAGES, OUT, tool

R = "registry:5000/orders"
KEYLESS = "%s@%s" % (IMAGES["cosign"]["ref"], IMAGES["cosign"]["digest"])
ID, ISSUER = "keyless@projectsigstore.iam.gserviceaccount.com", "https://accounts.google.com"


def cosign(*args, check=False):
    return tool("cosign", *args, check=check, env=("COSIGN_PASSWORD=",), workdir="/out/keys")


def crane(*args):
    return tool("crane", *args, "--insecure").stdout.strip()


def verify(ref, key="/out/keys/cosign.pub"):
    p = cosign("verify", "--key", key, "--insecure-ignore-tlog=true", "--allow-http-registry", ref)
    return p.returncode == 0, (p.stderr.strip().splitlines() or [""])[-1][:200]


def measure(v):
    if v == "keyless":
        good = cosign("verify", KEYLESS, "--certificate-identity", ID, "--certificate-oidc-issuer", ISSUER)
        bad = cosign("verify", KEYLESS, "--certificate-identity-regexp", "^https://github.com/sigstore/cosign/",
                     "--certificate-oidc-issuer", "https://token.actions.githubusercontent.com")
        ok = good.returncode == 0 and bad.returncode != 0
        return {"probe": "cosign verify публичного образа cosign: identity %s, issuer %s; и с identity GitHub Actions" % (ID, ISSUER),
                "right_identity_ok": good.returncode == 0, "wrong_identity_rejected": bad.returncode != 0,
                "wrong_identity_error~": (bad.stderr.strip().splitlines() or [""])[-1][:300],
                "outcome": outcome(ok),
                "detail": "верная identity: %s; чужая identity: %s" % (
                    "проходит" if good.returncode == 0 else "отказ", "отказ" if bad.returncode != 0 else "проходит")}
    keys = os.path.join(OUT, "keys")
    shutil.rmtree(keys, ignore_errors=True)
    os.makedirs(os.path.join(keys, "other"))
    cosign("generate-key-pair", check=True)
    tool("cosign", "generate-key-pair", env=("COSIGN_PASSWORD=",), workdir="/out/keys/other")
    crane("copy", R + ":distroless", R + ":release")
    signed = crane("digest", R + ":release")
    cosign("sign", "--key", "/out/keys/cosign.key", "--tlog-upload=false", "--use-signing-config=false",
           "--allow-http-registry", "--yes", "%s@%s" % (R, signed), check=True)
    by_digest = verify("%s@%s" % (R, signed))
    by_tag = verify(R + ":release")
    other_key = verify("%s@%s" % (R, signed), key="/out/keys/other/cosign.pub")
    # тег release перезаписан другим образом — тем же путём, каким его перезаписал бы чужой push
    crane("copy", R + ":debian", R + ":release")
    moved = crane("digest", R + ":release")
    tag_after = verify(R + ":release")
    digest_after = verify("%s@%s" % (R, signed))
    unsigned = verify("%s@%s" % (R, crane("digest", R + ":debian")))
    res = {"by_digest": by_digest[0], "by_tag": by_tag[0], "other_key": other_key[0],
           "tag_moved": moved != signed, "tag_after_move": tag_after[0], "digest_after_move": digest_after[0],
           "unsigned": unsigned[0]}
    ok = res == {"by_digest": True, "by_tag": True, "other_key": False, "tag_moved": True, "tag_after_move": False,
                 "digest_after_move": True, "unsigned": False}
    return {"probe": "cosign sign --key по дайджесту orders:release в локальном registry, без Rekor; потом тег release перезаписан образом orders:debian",
            **res, "errors~": {"other_key": other_key[1], "tag_after_move": tag_after[1], "unsigned": unsigned[1]},
            "outcome": outcome(ok),
            "detail": "по дайджесту: %s; по тегу: %s; чужим ключом: %s; тег перезаписан → по тегу: %s, по старому дайджесту: %s; неподписанный: %s" % tuple(
                "проходит" if x else "отказ" for x in (res["by_digest"], res["by_tag"], res["other_key"], res["tag_after_move"],
                                                         res["digest_after_move"], res["unsigned"]))}


if __name__ == "__main__":
    run("sign", measure, ["key", "keyless"])
