"""Человекочитаемый detail строки фикстуры: из измеренного значения, без новых данных."""


def describe(key, a, extra):
    if key == "controls":
        return "сценариев %d; свой объект %d, чужой арендатор %d; RLS на notes: %s" % (
            a["scenarios"], a["own"], a["foreign_tenant"], "включён" if a["rls_enabled"] else "выключен")
    if key == "models":
        return "; ".join("%s: верно %d из %d%s" % (
            name, m["correct"], m["of"], ", ошибки " + ", ".join(m["wrong"]) if m["wrong"] else "")
            for name, m in ((n, a[n]) for n in ("rbac", "abac", "abac_shared", "rebac", "rebac_condition"))) + \
            "; неизвестный субъект или ресурс отклонён всеми: %s" % ("да" if all(m["unknown_denied"] for m in a.values()) else "нет")
    if key == "enforcement":
        h, m, r = a["handler_only"], a["middleware"], a["rls"]
        return ("только обработчик: строк %d, чужого арендатора %d; middleware: editor — %d и %d, без роли %d; "
                "RLS: строк %d, чужого арендатора %d, своего арендатора не своих %d") % (
            h["rows"], h["foreign_tenant"], m["editor_rows"], m["editor_foreign_tenant"], m["no_role_status"],
            r["rows"], r["foreign_tenant"], r["same_tenant_not_own"])
    if key == "tenancy":
        return ("владелец без FORCE %d, с FORCE %d; роль приложения %d; без app.tenant %d; "
                "пул: set_config(..., false) — следующий запрос видит %d, (..., true) — %d; BYPASSRLS %d; "
                "вставка своей строки: %s, чужого арендатора: %s") % (
            a["owner_no_force"], a["owner_force"], a["app_role"], a["missing_setting"],
            a["session_set_leak"], a["local_set_leak"], a["bypassrls_role"],
            "прошла" if a["write_own_allowed"] else "отклонена", "отклонена" if a["write_foreign_rejected"] else "прошла")
    if key == "least_privilege":
        return "роль app: суперпользователь %s, BYPASSRLS %s, владеет таблицей %s" % tuple(
            "да" if a[k] else "нет" for k in ("superuser", "bypassrls", "owns_table"))
    return ""
