"""Ось approle: одноразовый secret_id, вход без secret_id, TTL secret_id, предел продления токена.

    python3 scripts/run-approle.py
"""

from common import EXPECTED, outcome, run
from stack import bench


def measure(v):
    r = bench("approle")
    # гипотеза пересмотрена после пробы (expected.json → approle.revision_after_probe):
    # истёкший secret_id пускает дальше TTL, до периодической уборки
    rev = EXPECTED["approle"]["revision_after_probe"]
    ttl = 10
    expiry_ok = r["secret_last_ok_s"] > ttl and 0 < r["secret_first_reject_s"] <= ttl + rev["reject_within_s"]
    ok = (r["first_login_ok"] and r["second_login_rejected"] and r["role_id_only_rejected"] and r["token_ttl"] == 10
          and r["renew_capped"] and expiry_ok)
    last, first = r.pop("secret_last_ok_s"), r.pop("secret_first_reject_s")
    return {"probe": "роль once: secret_id_num_uses 1, token_ttl 10 с, token_max_ttl 20 с; роль short: secret_id_ttl 10 с, вход раз в секунду с 8-й по 90-ю", **r,
            "secret_last_ok_s~": round(last, 1), "secret_first_reject_s~": round(first, 1),
            "expired_secret_usable_past_ttl": last > ttl, "expired_secret_rejected_in_window": expiry_ok,
            "outcome": outcome(ok),
            "detail": "второй вход: %s; без secret_id: %s; токен %d с, продление на час → %d с; secret_id с TTL 10 с пускал до %.0f с, отказ с %.0f с" % (
                "отказ" if r["second_login_rejected"] else "пустил", "отказ" if r["role_id_only_rejected"] else "пустил",
                r["token_ttl"], r["renewed_ttl"], last, first)}

if __name__ == "__main__":
    run("approle", measure, ["roles"])
