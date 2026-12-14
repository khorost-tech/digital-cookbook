"""Ось transit: шифрование как сервис — версии ключа, rewrap, минимальная версия, экспорт.

    python3 scripts/run-transit.py
"""

from common import outcome, run
from stack import bench


def measure(v):
    r = bench("transit")
    ok = (r["v1_prefix"] == "vault:v1" and r["v2_prefix"] == "vault:v2" and r["old_decrypts"]
          and r["rewrap_prefix"] == "vault:v2" and r["rewrap_decrypts"] and r["min_version_rejects"] and r["export_rejected"])
    return {"probe": "transit/keys/exp aes256-gcm96: encrypt, rotate, encrypt, decrypt v1, rewrap, min_decryption_version=2, export", **r,
            "outcome": outcome(ok),
            "detail": "%s → rotate → %s; v1 расшифровывается: %s; rewrap → %s; min_decryption_version=2 отклоняет v1: %s; экспорт отклонён: %s" % (
                r["v1_prefix"], r["v2_prefix"], r["old_decrypts"], r["rewrap_prefix"], r["min_version_rejects"], r["export_rejected"])}


if __name__ == "__main__":
    run("transit", measure, ["keys"])
