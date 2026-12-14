"""Ось dynamic: креды PostgreSQL от Vault — lease, продление, отзыв и уже открытое соединение.

    python3 scripts/run-dynamic.py             → варианты default, terminate, restricted, nogrant, emergency, emergency_soft
    python3 scripts/run-dynamic.py restricted
"""

from common import outcome, run
from stack import bench

VARIANTS = {"default": "false", "terminate": "true", "restricted": "true", "nogrant": None, "emergency": "true", "emergency_soft": "false"}


def measure(v):
    if v == "nogrant":
        r = bench("dynamic-nogrant")
        ok = r["creds_rejected"] and r["permission_denied_on_orders"] and r["roles_left"] == 0
        err = r.pop("error")
        return {"probe": "db/creds/app-nogrant: Vault ходит в базу ролью vault_bare только с CREATEROLE", **r, "error~": err,
                "outcome": outcome(ok),
                "detail": "креды не выданы: %s; осталось ролей: %d" % (
                    "permission denied for table orders" if r["permission_denied_on_orders"] else err[-80:], r["roles_left"])}
    if v.startswith("emergency"):
        r = bench("dynamic-emergency", "-terminate=" + VARIANTS[v])
        noisy = {k + "~": r.pop(k) for k in ("valid_until_left_s", "revoke_ms")}
        ok = (r["before_ok"] and r["before_errors"] == 0 and r["after_ok"] == 0 and r["after_errors_present"]
              and r["new_connect_rejected"] and r["role_dropped"] and r["revoked_long_before_valid_until"] and r["revoke_sync"])
        what = "pg_terminate_backend в revocation_statements" if v == "emergency" else "отзыв по умолчанию (REVOKE, DROP ROLE)"
        return {"probe": "db/creds/%s: креды на 10 минут, пул на 4 соединения и 4 воркера; sys/leases/revoke с sync=true на 3-й секунде; %s" % (r["role"], what),
                **r, **noisy, "outcome": outcome(ok),
                "detail": "до VALID UNTIL оставалось %d с; запросов после возврата синхронного отзыва прошло %d; ошибки: %s; новое подключение: %s; роль удалена: %s" % (
                    noisy["valid_until_left_s~"], r["after_ok"], ", ".join(r["after_error_classes"]),
                    r["new_connect_class"] or "пустило", "да" if r["role_dropped"] else "нет")}
    args = ["-terminate=" + VARIANTS[v]] + (["-role=app-restricted"] if v == "restricted" else [])
    r = bench("dynamic", *args)
    base = r["distinct_users"] and r["first_query_ok"] and r["renew_capped"] and r["new_login_rejected"] and r["role_dropped"]
    if v == "default":
        ok = base and r["open_conn_alive"] and not r["open_query_ok"] and "permission denied" in r["open_query_error"]
    else:
        ok = base and not r["open_conn_alive"] and "terminating connection" in r["open_conn_error"]
    what = {"default": "отзыв по умолчанию (REVOKE, DROP ROLE)", "terminate": "revocation_statements с pg_terminate_backend",
            "restricted": "pg_terminate_backend; Vault ходит в базу ролью vault_mgr (CREATEROLE, GRANT OPTION на orders, pg_signal_backend)"}[v]
    # имя пользователя в тексте ошибки и остаток до max_ttl зависят от прогона — с «~»
    noisy = {k + "~": r.pop(k) for k in ("new_login_error", "open_conn_error", "open_query_error", "renew2_ttl")}
    return {"probe": "db/creds/%s: TTL 20 с, max_ttl 40 с, продление на 10-й и 25-й секунде; %s" % (r["role"], what), **r, **noisy,
            "outcome": outcome(ok),
            "detail": "TTL %d, продления %d и %d; новый вход: %s; открытое соединение: %s; запрос в нём: %s" % (
                r["lease_ttl"], r["renew1_ttl"], noisy["renew2_ttl~"], "отказ" if r["new_login_rejected"] else "пустил",
                "живо" if r["open_conn_alive"] else "разорвано",
                "ok" if r["open_query_ok"] else (noisy["open_query_error~"].split(" (SQLSTATE")[0]))}


if __name__ == "__main__":
    run("dynamic", measure, VARIANTS)
